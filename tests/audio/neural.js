const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
let Duplex
global.AudioWorkletProcessor = class { constructor(){ this.port = {} } }
global.registerProcessor = (_,type) => { Duplex=type }
require('../../static/audio.js')

function fixture(rate=16000) {
 global.sampleRate=rate
 global.currentFrame=0
 const events=[], work=new Duplex()
 work.port.postMessage=e=>events.push(e)
 let session='A'
 const send=d=>work.receive({session,...d})
 send({kind:'session.init',previousSession:null})
 const of=kind=>events.filter(e=>e.kind===kind)
 const last=kind=>of(kind).at(-1)
 const config=mode=>send({kind:'vad.config',mode})
 config('neural')
 function ready() {
  const control=events.filter(e=>['vad.init','vad.reset'].includes(e.kind)).at(-1)
  send({kind:'vad.ready',epoch:control.epoch})
 }
 function block(n=512, signal=.001) {
  const input=Float32Array.from({length:n},(_,i)=>typeof signal==='function'?signal(currentFrame+i):signal)
  const output=new Float32Array(n)
  work.process([[input]],[[output]])
  currentFrame+=n
  return output
 }
 function score(w,p,extra={}) {
  const {epoch,sequence,startFrame,endFrame}=w
  send({kind:'vad.score',epoch,sequence,startFrame,endFrame,probability:p,inferenceMs:2,...extra})
 }
 return {of,last,send,config,ready,block,score, stats(){send({kind:'playback.stats'});return last('playback.stats')},
         bind(next){send({kind:'session.init',session:next,previousSession:session});session=next}}
}

// Window ownership, actual sample indices, adversarial message order and epoch separation.
{
 const f=fixture()
 assert.equal(f.stats().effectiveMode,'adaptive')
 f.ready()
 for(const n of [91,256,33,644]) f.block(n,i=>i/2048)
 const [one,two]=f.of('vad.window')
 assert.deepEqual([one.startFrame,one.endFrame,two.startFrame,two.endFrame],[0,512,512,1024])
 assert.deepEqual([...one.samples,...two.samples],Array.from({length:1024},(_,i)=>i/2048))
 f.score(two,.8)
 f.score(one,.8,{session:'old'})
 f.score(one,NaN)
 f.score(one,.8,{endFrame:511})
 f.score(one,.8)
 f.score(one,.8)
 f.score(two,.1)
 assert.equal(f.stats().rejectedScores,5)
 f.block(128)
 assert.equal(f.of('speech_start').length,0) // single probability spike
 currentFrame+=7
 f.block(128)
 assert.equal(f.of('vad.reset').length,1)
 const oldEpoch=one.epoch
 f.send({kind:'vad.ready',epoch:oldEpoch})
 assert.equal(f.stats().effectiveMode,'adaptive')
 f.ready()
 f.block(512)
 assert.equal(f.last('vad.window').sequence,0)
 f.bind('B')
 f.score(f.last('vad.window'),.9,{session:'A'})
 assert.equal(f.stats().modelReady,false)
 f.ready()
 f.block(512)
 assert.equal(f.last('vad.window').session,'B')
}

// Real render-boundary acceptance and exact microphone history using synthetic scores.
{
 const f=fixture()
 f.ready()
 const signal=i=>((i%13)-6)/4096
 function step(p,n=512) {
  const before=f.of('vad.window').length
  const out=f.block(n,signal)
  for(const w of f.of('vad.window').slice(before)) f.score(w,p)
  return out
 }
 step(.99); step(.99)
 assert.equal(f.of('speech_start').length,0)
 const out=step(.1,128)
 const start=f.last('speech_start')
 assert.deepEqual([start.candidateOnsetFrame,start.neuralEvidenceEnd,start.acceptedOnsetFrame,start.frame],
                  [0,1024,1024,1024])
 assert(out.every(v=>v===0))
 const history=f.last('mic').a
 assert.deepEqual([...history],Array.from(Int16Array.from({length:1152},(_,i)=>{
  const x=signal(i);return Math.round(x*(x<0?32768:32767))
 })))
 for(let turn=1;turn<=2;turn++) {
  while(f.of('speech_end').length<turn) {
   assert(currentFrame<40000)
   step(.1)
  }
  f.send({turn,clause:1,audio:new Int16Array(8192).fill(8192)})
  let output
  while(f.of('speech_start').length<=turn) {
   assert(currentFrame<40000)
   output=step(.99)
  }
  assert(output.every(v=>v===0))
  const cut=f.last('playback.cut'), onset=f.last('speech_start')
  assert.deepEqual([cut.turn,cut.frame,cut.offset],[turn,onset.frame,0])
  assert(onset.frame>=onset.neuralEvidenceEnd)
 }
 f.send({kind:'vad.error',epoch:f.last('vad.window').epoch,code:'inference'})
 f.send({kind:'vad.error',epoch:f.last('vad.window').epoch,code:'inference'})
 assert.equal(f.stats().effectiveMode,'adaptive')
 for(let i=0;i<30;i++) f.block(128,0)
 assert.deepEqual(f.of('speech_end').map(e=>e.turn),[1,2,3])
 assert.equal(f.of('vad.fallback').length,1)
 f.config('fixed')
 assert.equal(f.stats().effectiveMode,'fixed')
 f.config('neural');f.ready()
 assert.equal(f.stats().effectiveMode,'neural')
}

{
 const f=fixture()
 f.ready(); f.block()
 const w=f.last('vad.window')
 currentFrame+=1600
 f.score(w,.9)
 assert.equal(f.stats().fallbackReason,'late-score')
 assert.equal(f.of('speech_start').length,0)
}
{
 const f=fixture()
 f.ready()
 for(let i=0;i<24;i++) f.block(128)
 assert.equal(f.of('vad.fallback').length,1)
 assert.equal(f.stats().fallbackReason,'score-timeout')
 assert(f.stats().droppedWindows>0)
}
{
 const f=fixture()
 f.ready()
 f.block(512 * 3 + 128)
 for(let i=0;i<3;i++) {
  f.score(f.of('vad.window')[i],.05)
  f.block(512)
 }
 assert.equal(f.stats().fallbackReason,'persistent-lag')
 assert.equal(f.of('vad.fallback').length,1)
}
{
 // Confirm at the maximum supported lag. The triggering callback still belongs to STT.
 const f=fixture()
 f.send({kind:'vad.config',neuralOn:.8,neuralOff:.2,onsetMs:96,silenceMs:180})
 f.ready()
 for (const p of [.7,.7,.7,.9,.9,.9]) {
  f.block(512,.125)
  const w=f.last('vad.window')
  if(w.sequence<5) f.score(w,p)
 }
 const last=f.last('vad.window')
 f.block(1536,.125)
 f.score(last,.9)
 assert.equal(f.of('speech_start').length,0)
 f.block(128,.125)
 const start=f.last('speech_start')
 assert.deepEqual([start.candidateOnsetFrame,start.neuralEvidenceEnd,start.acceptedOnsetFrame],
                  [1536,3072,4608])
 assert.equal(start.missingCandidateSamples,0)
 assert.equal(f.last('mic').a.length,3200)
 assert(f.last('mic').a.every(v=>v===4096))
 f.config('adaptive')
 f.block(2880,0)
 assert.equal(f.of('speech_end').length,1)
 assert.equal(f.of('speech_start').length,1)
}
{
 const f=fixture()
 // Energy can accept a turn while the model loads and finish it after a load failure.
 f.block(640,.2)
 assert.equal(f.of('speech_start').length,1)
 f.send({kind:'vad.error',code:'initialization',epoch:f.last('vad.init').epoch})
 f.block(3840,0)
 assert.equal(f.of('speech_end').length,1)
 assert.equal(f.stats().requestedMode,'neural')
 assert.equal(f.stats().effectiveMode,'adaptive')
}
{
 const f=fixture()
 for(let i=0;i<160;i++) f.block(512)
 assert.equal(f.stats().fallbackReason,'init-timeout')
 assert.equal(f.of('vad.fallback').length,1)
}
{
 const f=fixture(24000)
 assert.equal(f.stats().fallbackReason,'unsupported-rate')
 assert.equal(f.of('vad.init').length,0)
 f.block(960,.1)
 assert.equal(f.of('speech_start').length,1)
}

// Mock only the numerical runtime; exercise the real worker queue, warmup and resets.
async function workerCases() {
 const events=[], calls=[]
 let missing=true, invalid=false, unblock, hold=false, running=0
 const self={location:{href:'http://localhost/vad-worker.js'},postMessage:e=>events.push(e)}
 class Tensor { constructor(type,data,dims){Object.assign(this,{type,data,dims})} }
 const fake={inputNames:['input','sr','state'],outputNames:['output','stateN'],
  async run({input,state,sr}) {
   assert.equal(++running,1)
   calls.push([input.data[0],input.data[64],state.data[0],sr.data[0]])
   if(hold){ hold=false;await new Promise(resolve=>{unblock=resolve}) }
   running--
   return {output:new Tensor('float32',Float32Array.of(invalid?NaN:.4),[1,1]),
           stateN:new Tensor('float32',new Float32Array(256).fill(state.data[0]+1),[2,1,128])}
  }}
 const runtime={env:{wasm:{}},Tensor,InferenceSession:{async create(){
  if(missing)throw Error('missing model');return fake
 }}}
 function startWorker() {
  const ctx=vm.createContext({self,testRuntime:runtime,Float32Array,BigInt64Array,URL,performance})
  vm.runInContext(fs.readFileSync(path.join(__dirname,'../../static/vad-worker.js'),'utf8'),ctx)
  vm.runInContext('loadRuntime=async()=>testRuntime',ctx)
 }
 startWorker()
 const send=(kind,epoch,extra={})=>self.onmessage({data:{kind,session:'test',epoch,...extra}})
 const flush=()=>new Promise(resolve=>setImmediate(resolve))
 const window=(epoch,sequence)=>send('vad.window',epoch,{sequence,startFrame:sequence*512,
     endFrame:(sequence+1)*512,samples:new Float32Array(512).fill(sequence+1)})
 send('vad.init',1);await flush()
 assert.equal(events.at(-1).code,'initialization')
 missing=false
 send('vad.reset',2);await flush()
 assert.equal(events.at(-1).kind,'vad.ready')
 assert.equal(runtime.env.wasm.numThreads,1)
 window(2,0);window(2,1);await flush()
 assert.deepEqual(calls.slice(-2),[[0,1,0,16000n],[1,2,1,16000n]])
 hold=true;window(2,2)
 send('vad.reset',3);await flush()
 window(3,0)
 unblock();await flush()
 assert.deepEqual(calls.at(-1),[0,1,0,16000n])
 assert(!events.some(e=>e.kind==='vad.score' && e.sequence===2))
 invalid=true;window(3,1);await flush()
 assert.deepEqual([events.at(-1).kind,events.at(-1).code],['vad.error','inference'])
 invalid=false;send('vad.reset',4);await flush()
 hold=true
 for(let i=0;i<6;i++)window(4,i)
 assert.equal(events.at(-1).code,'backlog')
 unblock();await flush()
 // Keep warmup in flight across many mic reconnects. Only the latest stream
 // may receive readiness or use the result of the shared model load.
 startWorker()
 const before=calls.length
 events.length=0
 hold=true
 send('vad.init',1);await flush()
 for(let epoch=2;epoch<=256;epoch++) send('vad.reset',epoch)
 await flush()
 assert.equal(events.length,0)
 assert.equal(calls.length,before+1)
 unblock();await flush()
 assert.deepEqual(events.map(e=>[e.kind,e.epoch]),[['vad.ready',256]])
 window(256,0);await flush()
 assert.equal(events.at(-1).kind,'vad.score')
 console.log('PASS: mocked neural scores, worker sequencing, fallback and microphone continuity')
}
workerCases().catch(error=>{console.error(error);process.exitCode=1})
