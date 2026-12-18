const assert = require('node:assert/strict')
const {fixture,begin,reply} = require('../fixture')

// Simultaneous packet delivery isolates queueing and media content from wall
// time. A later clause in an already audible turn gets playback.start only.
let cases = 0
for (const mode of ['idle','neural','playing']) {
 for (const size of [80,512,4096]) {
  for (const ms of [0,20,50,100,150]) {
   const f = fixture()
   begin(f)
   if (mode==='neural') {
    f.send({kind:'vad.config',mode:'neural'})
    f.ready()
   }
   const initial = currentFrame
   if (mode==='playing') {
    reply(f,new Int16Array(448).fill(3000),1,true)
    f.block()
   }
   const queued = currentFrame
   const backlog = f.stats().queueSamples
   const lead = ms*16
   const audio = new Int16Array(lead+300)
   audio.fill(1200,lead)
   if (lead) audio[lead-1] = 98 // under the .003 threshold
   audio[lead] = 99
   for (let i=0;i<audio.length;i+=size) {
    f.send({kind:'pcm',turn:1,clause:2,audio:audio.slice(i,i+size),end:i+size>=audio.length})
   }
   const expected = queued+backlog+lead
   for (let i=0;i<backlog+audio.length;i+=128) {
    const y = f.block()
    if (mode==='neural' && f.stats().pendingWindows) f.score(f.last('vad.window'),.01)
    if (i<=backlog+lead && i+128>backlog+lead) assert.equal(y[backlog+lead-i],99/32768)
   }
   const s = f.stats()
   const event = f.last('playback.start')
   assert.equal(event.clause,2)
   assert.equal(event.frame+event.offset,expected)
   assert.equal(s.firstQueuedFrame,initial)
   assert.equal(s.firstRenderFrame,initial)
   assert.equal(s.leadingSamples,backlog ? 0 : lead)
   assert.equal(s.firstSample,backlog ? initial : expected)
   assert.equal(f.of('first').length,1)
   assert.equal(s.fallbackReason,null)
   assert.equal(s.queueSamples,0)
   cases++
  }
 }
}
{
 const f = fixture()
 begin(f)
 const initial = currentFrame
 reply(f,new Int16Array(80))
 f.run(5)
 assert.equal(f.of('first').length,0)
 reply(f,Int16Array.of(1000),1,true)
 f.block()
 const s = f.stats()
 assert.equal(s.leadingSamples,80)
 assert.equal(s.firstSample-s.firstRenderFrame,640)
 assert.equal(s.underruns,1)
 assert.equal(s.firstQueuedFrame,initial)
}
console.log('PASS:',cases,'playback combinations, exact threshold and starvation accounting')
