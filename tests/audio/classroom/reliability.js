const assert = require('node:assert/strict')
const {fixture, student, begin, reply, tutor} = require('../fixture')
const neural = {kind:'vad.config',mode:'neural'}
function start(ready=true) {
 const f = fixture()
 f.send(neural)
 if (ready) f.ready()
 return f
}
const hold = (f,seq,held) => f.send({kind:'classroom.set',mode:'hold',v:1,seq,held})
const fail = (f,code) => f.send({kind:'vad.error',epoch:f.last('vad.init').epoch,code})

// Use a 1 ms quantum for exact injection times. A transient blocks later
// replies in order, just as a stalled serial worker or bridge would.
function delayed(ms, persistent) {
 const f = start(), due = []
 let previous = 0
 for (let now=0;now<700;now++) {
  while (due.length && due[0].at<=now) f.score(due.shift().w,.95)
  f.block(.004,16)
  if ((now+1)%32===0 && !f.last('vad.fallback')) {
   const w = f.last('vad.window')
   previous = Math.max(previous,now+1+(persistent || !w.sequence ? ms : 5))
   due.push({at:previous,w})
  }
 }
 const s = f.stats()
 const reason = ms>96 ? 'score-timeout' : persistent && ms>64 ? 'persistent-lag' : null
 assert.equal(s.fallbackReason,reason)
 assert.equal(s.effectiveMode,reason ? 'adaptive' : 'neural')
 assert.equal(f.of('vad.fallback').length,Number(!!reason))
 assert.equal(f.of('speech_start').length,Number(ms<=96))
 if (ms<=96) assert.equal(f.last('speech_start').frame/16,persistent ? 64+ms : Math.max(69,32+ms))
 assert.ok(s.maxPendingWindows<=4)
 assert.equal(s.timeoutCount,Number(ms>96))
 assert.equal(s.timeoutDuringGap,ms>96 ? false : null)
 return reason || f.last('speech_start').frame/16
}
const rows = [5,10,20,30,50,60,75,90,96,100,120,150,250,500].map(ms =>
 [ms,delayed(ms,false),delayed(ms,true)])
console.log('PASS: delay ms, transient and persistent outcome (onset ms or fallback)',rows)

// Missing input cannot turn a timely answer into a missed deadline.
for (const gap of [1,125,1250]) {
 const f = start()
 f.run(8,.15)
 const [one,two] = f.of('vad.window')
 f.score(one,.99)
 f.block(null)
 f.score(two,.99)
 f.run(gap,null)
 assert.equal(f.stats().pendingWindows,0)
 assert.equal(f.stats().fallbackReason,null)
 f.block()
 assert.equal(f.stats().inputDiscontinuities,1)
 assert.equal(f.stats().resetCount,1)
 assert.equal(f.stats().lastResetReason,'input-gap')
 f.ready('vad.reset')
 f.score(two,.99)
 f.run(4)
 assert.equal(f.stats().staleScores,1)
 assert.equal(f.stats().effectiveMode,'neural')
 assert.equal(f.of('speech_start').length,0)
 assert.equal(f.last('vad.window').sequence,0)
}
{
 const f = start(false)
 for (let i=0;i<400;i++) { f.block(); f.block(null) }
 assert.equal(f.of('vad.reset').length,0)
 assert.equal(f.stats().timeoutCount,1)
 assert.equal(f.stats().fallbackReason,'init-timeout')
 assert.equal(f.stats().inputDiscontinuities,399)
}
{
 const f = start()
 f.block(-.25)
 f.block(null)
 f.run(4,.25)
 assert.equal(f.of('vad.reset').length,0)
 assert.deepEqual(f.last('vad.window').samples,new Float32Array(512).fill(.25))
 f.run(14,null)
 assert.equal(f.stats().fallbackReason,'score-timeout')
 assert.equal(f.stats().lastFailureAgeSamples,1664)
 assert.equal(f.stats().timeoutDuringGap,true)
 assert.equal(f.stats().lastFailurePending,1)
 assert.equal(f.stats().timeoutCount,1)
 f.run(5,student)
 assert.equal(f.last('speech_start').detectionDelaySamples,640)
}
console.log('PASS: scored and unanswered gaps, initialization deadline and fresh recovery')

{
 const f = start()
 f.run(8)
 const [a,b] = f.of('vad.window')
 f.score(b,.99)
 for (const bad of [NaN,Infinity,-1,1.01,null]) f.score(a,bad)
 f.score(a,.01)
 f.score(a,.99)
 // b was delivered out of order and never replayed.
 f.run(14)
 assert.equal(f.stats().rejectedScores,7)
 assert.equal(f.stats().fallbackReason,'score-timeout')
 assert.equal(f.stats().lastFailurePending,4)
 assert.equal(f.of('speech_start').length,0)
}
{
 const f = start(false)
 f.run(3)
 const epoch = f.last('vad.init').epoch
 f.send({kind:'vad.ready',epoch,workerInitMs:11})
 f.run(5)
 const w = f.last('vad.window')
 f.send({kind:'vad.score',epoch,sequence:0,startFrame:w.startFrame,endFrame:w.endFrame,
         probability:.95,inferenceMs:2,workerQueueMs:3})
 f.block()
 const s = f.stats()
 assert.deepEqual([s.workerInitMs,s.initRoundTripSamples,s.workerQueueMs,s.inferenceMs,
                   s.scoreDeliveryAgeSamples,s.scoreAgeSamples],[11,384,3,2,128,256])
}
for (const mode of ['fixed','adaptive','neural']) {
 const f = fixture()
 f.send({kind:'vad.config',mode})
 if (mode==='neural') f.ready()
 for (let i=1;i<=200;i++) {
  hold(f,i*2-1,true)
  f.run(3,student)
  hold(f,i*2,false)
  f.run(4,student)
 }
 assert.equal(f.stats().effectiveMode,mode)
 assert.equal(f.stats().micOpen,false)
 assert.equal(f.stats().classroomMode,'hold')
 assert.equal(f.of('vad.reset').length,0)
 assert.equal(f.of('mic').length,0)
}
{
 const f = start(false)
 hold(f,1,false)
 for (let i=1;i<=16;i++) {
  const epoch = f.last('vad.init').epoch
  fail(f,'initialization')
  f.send({kind:'vad.config',mode:'adaptive'}) // main.js failVad
  f.run(10,student)
  f.send(neural)
  f.send({kind:'vad.ready',epoch})
  assert.equal(f.stats().modelReady,false)
  assert.equal(f.stats().retryCount,i)
  assert.equal(f.stats().lastFailureReason,'initialization')
  assert.equal(f.stats().micOpen,false)
 }
 f.ready()
 hold(f,2,true)
 f.run(4,student)
 const old = f.last('vad.window')
 hold(f,3,false)
 f.ready('vad.reset')
 f.score(old,.95)
 assert.equal(f.stats().lastResetReason,'classroom')
 assert.equal(f.stats().resetCount,1)
 assert.equal(f.stats().staleScores,1)
 assert.equal(f.of('mic').length,0)
 f.bind('replacement')
 const s = f.stats()
 assert.equal(s.micOpen,false)
 assert.deepEqual([s.retryCount,s.staleScores,s.timeoutCount,s.maxPendingWindows],[0,0,0,0])
}
for (const output of [false,true]) {
 const f = fixture()
 if (output) {
  begin(f)
  reply(f,tutor(2048),1,true)
  hold(f,1,false)
 } else f.run(5,student)
 f.send(neural)
 f.ready()
 f.run(4,student)
 fail(f,'inference')
 f.run(32,output ? student : 0)
 assert.equal(f.stats().effectiveMode,'adaptive')
 assert.equal(f.of('playback.complete').length,Number(output))
 assert.equal(f.of('playback.cut').length,0)
 assert.equal(f.of('speech_start').length,1)
 assert.equal(f.of('speech_end').length,1)
}
console.log('PASS: ordering, loss, telemetry, all modes, retry isolation and mid-turn failure')

// Exercise the shipped worker loader offline. Only the ONNX runtime is stubbed.
async function missingModel() {
 const vm = require('node:vm')
 const fs = require('node:fs')
 const path = require('node:path')
 const f = start(false)
 hold(f,1,false)
 const messages = []
 const self = {location:{href:'http://localhost/vad-worker.js'},postMessage:d=>messages.push(d)}
 const runtime = {env:{wasm:{}},InferenceSession:{async create(url) {
  assert.ok(url.endsWith('/models/silero_vad.onnx'))
  throw Error('missing model')
 }}}
 const ctx = vm.createContext({self,URL,performance,testRuntime:runtime})
 vm.runInContext(fs.readFileSync(path.join(__dirname,'../../../static/vad-worker.js'),'utf8'),ctx)
 vm.runInContext('loadRuntime=async()=>testRuntime',ctx)
 self.onmessage({data:f.last('vad.init')})
 await new Promise(resolve=>setImmediate(resolve))
 assert.equal(messages.length,1)
 assert.equal(messages[0].code,'initialization')
 assert.equal(messages[0].message,'missing model')
 f.send(messages[0])
 f.run(750,student)
 assert.equal(f.of('vad.init').length,1)
 assert.equal(f.stats().fallbackReason,'initialization')
 assert.equal(f.stats().micOpen,false)
 assert.equal(f.of('mic').length,0)
 console.log('PASS: missing model, no automatic retry and no capture')
}
missingModel().catch(error=>{console.error(error);process.exitCode=1})
