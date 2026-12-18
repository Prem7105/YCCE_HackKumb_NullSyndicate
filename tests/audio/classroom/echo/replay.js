// Offline public speech replay. Run fetch.ps1 once, then node replay.js [--held].
// Only the room paths, noise and worker delivery schedule are simulated.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const {fixture,noise,begin,reply} = require('../../fixture')
const {bridge} = require('../development')
const held = process.argv.includes('--held')
const seed = held ? 731 : 42
const digits = [2,5,7]
function clip(speaker,digit) {
 const b=fs.readFileSync(path.join(__dirname,[digit,speaker,held?2:12].join('_')+'.wav'))
 assert.deepEqual([20,22,24,34].map(i=>i===24?b.readUInt32LE(i):b.readUInt16LE(i)),[1,1,8000,16])
 const start=b.indexOf('data')+8
 assert.ok(start>=44)
 const n=b.readUInt32LE(start-4)/2
 const pcm=Array.from({length:n},(_,i)=>b.readInt16LE(start+2*i))
 const peak=Math.max(...pcm.map(Math.abs))
 return Float32Array.from({length:n*2},(_,i)=>{
  const k=i>>1
  return (i%2?(pcm[k]+(pcm[k+1]||0))/2:pcm[k])/peak
 })
}
const voices=digits.map(d=>clip(held?'george':'nicolas',d))
const tutor=Int16Array.from(digits.flatMap(d=>[...clip(held?'theo':'jackson',d)]),x=>Math.round(x*28000))
const gaps=tutor.slice()
for(let i=0;i<gaps.length;i+=3840) gaps.fill(0,i+1792,i+3072)
const tests=[]
function echo(name,lag,gain,options={}) {
 tests.push({name,lag,gain,audio:tutor,...options})
}
for (const ms of [10,20,40,80,120,150,160,200,250,300,400,500]) {
 const lag = ms*16-(held && ms>10 && ms<500 ? 13 : 0)
 for (const gain of [.09,.27,.53]) echo(ms+'-'+gain,lag,gain)
}
const delay=held?907:643
echo('reflections',delay,.28,{taps:[[327,.12],[1277,.07]]})
echo('room',delay,.25,{taps:Array.from({length:14},(_,i)=>[171+i*287,.11*.82**i])})
echo('volume',delay,.28,{volume:true})
echo('lowpass',delay,.32,{filter:true})
echo('distortion',delay,.36,{distort:true})
echo('intermittent',delay,.31,{audio:gaps})
echo('fan',delay,.31,{fan:true})
echo('drained',8000,.33,{audio:tutor.slice(0,6016)})
const controls=tests.length
const onset=4096
for(const [i,voice] of voices.entries()) {
 for(const [name,gain,level] of [['command',0,.42],['quiet',0,.11],['mixed',.27,.42],['softMix',.27,.11]]) {
  echo(name+i,640,gain,{group:name,voice,level})
 }
}
echo('rapid',640,0,{group:'rapid',voice:voices[0],level:.42,repeat:true})
const environment=[],colored=[]
for (let i=0;i<4;i++) {
 const white=noise(seed+i)
 const magnitude=held?1.09:1
 for (const [name,fn] of Object.entries({
  quiet:()=>.004*white(), fan:t=>.016*Math.sin(t*.044)+.012*white(),
  rising:t=>(.006+.08*t/32000)*white(), keys:t=>.53*white()*Math.exp(-(t%1860)/87),
  claps:t=>.72*white()*Math.exp(-(t%6800)/355), startup:()=>.067*white(),
  reconnect:()=>.074*white(), sustained:t=>.052*white()+.014*Math.sin(.07*t)
 })) {
  environment.push({name:name+i,input:Float32Array.from({length:32000},(_,t)=>magnitude*fn(t)),gap:name==='reconnect'})
 }
 // Tonal fan and ringing keys challenge a broadband-only onset check.
 const random=noise(seed+100+i)
 for (const [name,fn] of Object.entries({
  fanRamp:t=>(.006+.075*t/32000)*(Math.sin(t*(.033+i*.003))+.35*random()),
  keyRing:t=>.34*(.8*Math.sin(t*(.4+i*.08))+.2*random())*Math.exp(-(t%2304)/286)
 })) colored.push({name:name+i,input:Float32Array.from({length:32000},(_,t)=>magnitude*fn(t))})
}
async function run(mode,ask,test) {
 const f=fixture()
 if(test.audio) begin(f)
 f.events.length=0
 if(ask) {
  f.send({kind:'vad.config',mode})
  f.send(await ask(f.last('vad.init')))
 }
 const start=currentFrame
 const length=test.input?.length || (test.repeat?64000:Math.ceil((test.audio.length+14400)/128)*128)
 const output=new Float32Array(length),rand=noise(seed)
 let stopped=false, stale=0, origin=0, play=0, cursor=f.events.length
 const hits=[],cuts=[]
 function queue() {
  reply(f,test.audio,f.work.turn,true)
  stopped=false
  play++
 }
 if(test.audio) queue()
 function mic(frame) {
  const t=frame-start
  if(test.input) return test.input[t]
  const k=t-test.lag
  let x=(output[k]||0)
  if(test.filter) x=.6*x+.3*(output[k-1]||0)+.1*(output[k-2]||0)
  if(test.distort) x=Math.tanh(1.8*x)/1.8
  x*=test.volume && t%3200<1600 ? .085 : test.gain
  if(test.taps) for(const [d,g] of test.taps) x+=g*(output[k-d]||0)
  if(test.fan) x+=.004*Math.sin(t*.049)+.002*rand()
  if(test.voice) x+=test.level*(test.voice[t-origin-onset]||0)
  return x
 }
 for(let t=0;t<length;t+=128) {
  if(test.repeat && play===1 && f.last('speech_end') && t>=onset+test.voice.length) {
   origin=t
   queue()
  }
  const block=f.block(test.gap && t>=8192 && t<9216?null:mic)
  output.set(block,t)
  while(cursor<f.events.length) {
   const e=f.events[cursor++]
   if(e.kind==='vad.reset'||e.kind==='vad.window') f.send(await ask(e))
   if(e.kind==='speech_start') hits.push({time:e.acceptedOnsetFrame-start-origin,delay:e.detectionDelaySamples/16,play})
   if(e.kind==='playback.cut') {
    stopped=true
    cuts.push(play)
   }
  }
  if(stopped) for(const sample of block) if(sample!==0) stale++
 }
 assert.equal(stale,0)
 assert.equal(f.of('vad.fallback').length,0)
 return {hits,cuts,seconds:length/16000,peak:f.stats().maxPendingWindows}
}
async function main() {
 const ort=(await import('../../../../static/models/ort.wasm.min.mjs')).default
 ort.env.wasm.numThreads=1
 const model=await ort.InferenceSession.create(fs.readFileSync(path.resolve(__dirname,'../../../../static/models/silero_vad.onnx')),{executionProviders:['wasm']})
 try {
  for(const mode of ['adaptive','neural']) {
   const trial=t=>run(mode,mode==='neural'?bridge(ort,model):null,t)
   const responses={},delays=[],latencies=[]
   let peak=0
   for(const batch of [tests.slice(0,controls),environment,colored]) {
    let starts=0,cuts=0,seconds=0
    const errors=[]
    for(const test of batch) {
     const r=await trial(test)
     if(r.hits.length) errors.push(test.name+'='+r.hits.length+'/'+r.cuts.length)
     starts+=r.hits.length
     cuts+=r.cuts.length
     seconds+=r.seconds
     peak=Math.max(peak,r.peak)
    }
    const label=batch===environment?'synthetic':batch===colored?'tonal':'echo'
    console.log(mode,label,JSON.stringify({n:batch.length,starts,cuts,seconds:+seconds.toFixed(3),perMin:+(starts*60/seconds).toFixed(2),errors}))
    if(process.argv.includes('--check') && label==='echo') {
     assert.ok(errors.every(e=>/^(room|reflections|lowpass|distortion|fan)=/.test(e)))
    }
   }
   // Exclude an apparent success if the same path triggered without a student.
   const control=await trial({audio:tutor,lag:640,gain:.27})
   for(const test of tests.slice(controls)) {
    const r=await trial(test)
    for(let play=1;play<=(test.repeat?2:1);play++) {
     const hit=r.hits.find(h=>h.play===play)
     const ok=hit && r.cuts.includes(play) && hit.time>onset && hit.time<=onset+test.voice.length+1536 &&
       (!test.gain || !control.hits.some(e=>e.time<=hit.time))
     responses[test.group]??=0
     if(ok) {
      responses[test.group]++
      delays.push(hit.delay)
      latencies.push((hit.time-onset)/16)
     }
    }
   }
   function percentiles(a) {
    a.sort((a,b)=>a-b)
    return [(a[(a.length-1)>>1]+a[a.length>>1])/2,a[Math.ceil(a.length*.95)-1]]
   }
   console.log(mode,held?'held':'dev',JSON.stringify({responses,total:delays.length,delay:percentiles(delays),fromClip:percentiles(latencies),peak,stale:0}))
   if(process.argv.includes('--check')) assert.equal(delays.length,14,'missed interruption')
  }
 } finally {await model.release()}
}
main().catch(e=>{console.error(e);process.exitCode=1})
