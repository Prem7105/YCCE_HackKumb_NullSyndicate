const assert = require('node:assert/strict')
const {fixture, begin, reply, student} = require('./fixture')

const audio = new Int16Array(4096).fill(4096)
const flush = {kind:'playback.flush', turn:1, reason:'provider_failure'}
const silent = out => assert(out.every(v=>v===0), 'audio after cancellation')
const playing = out => assert(out.every(v=>v===.125), 'valid audio interrupted')

function playback() {
 const f = fixture()
 begin(f)
 reply(f,audio)
 return f
}

function oneCut(f,frame) {
 assert.deepEqual(f.of('playback.cut'), [
  {kind:'playback.cut',session:'one',turn:1,clause:1,frame,offset:0}
 ])
}

// A partial head, a continuation and a different queued clause are all invalid.
{
 const f = playback()
 reply(f,audio,1,true)
 f.send({kind:'pcm',turn:1,clause:2,audio,end:true})
 playing(f.block(0,97))
 assert.equal(f.stats().queueSamples,3*audio.length-97)
 const frame = currentFrame
 f.send(flush)
 oneCut(f,frame)
 assert.equal(f.stats().queueSamples,0)
 assert.equal(f.work.head,null)
 assert.equal(f.work.tail,null)
 silent(f.block())
 f.send(flush)
 reply(f,audio)
 reply(f,undefined,1,true)
 f.send({turn:1,audio})
 for (let i=0;i<100;i++) silent(f.block())
 const s = f.stats()
 assert.equal(s.renderedSamples,97)
 assert.equal(s.lastNonSilentSample,frame-1)
 assert.equal(s.rejectedPackets,3)
 assert.equal(s.underruns,0)
 assert.equal(f.of('playback.complete').length,0)
 oneCut(f,frame)

 f.run(5,student)
 f.run(30)
 assert.equal(f.last('speech_end').turn,2)
 reply(f,audio,2,true)
 playing(f.block())
 f.send(flush)
 playing(f.block(0,audio.length-128))
 assert.deepEqual(f.of('first').map(e=>e.turn),[1,2])
 assert.equal(f.last('playback.complete').turn,2)
 oneCut(f,frame)
}

// Never issue a receipt for unheard audio, even after rendering leading zeros.
for (const queued of [false,true]) {
 const f = fixture()
 begin(f)
 if (queued) {
  reply(f,new Int16Array(128))
  reply(f,audio)
  silent(f.block())
 }
 f.send(flush)
 reply(f,audio,1,true)
 silent(f.block())
 assert.equal(f.stats().queueSamples,0)
 assert.equal(f.stats().rejectedPackets,1)
 assert(!f.events.some(e=>['first','playback.start','playback.cut','playback.complete'].includes(e.kind)))
}

{
 const f = playback()
 playing(f.block(0,audio.length))
 silent(f.block())
 assert(f.stats().playbackStarved)
 const frame = currentFrame
 f.send(flush)
 reply(f,audio,1,true)
 silent(f.block())
 oneCut(f,frame)
 assert.equal(f.stats().playbackStarved,false)
 assert.equal(f.stats().underruns,1)
}

// Session two also has turn 1. Neither a stale control nor a barge-in
// acknowledgement naming this new turn may cancel its audio.
{
 const f = playback()
 f.bind('two')
 begin(f)
 reply(f,audio)
 playing(f.block())
 for (const invalid of [{session:'one'},{session:undefined},{turn:'1'},{turn:2},
                        {turn:undefined},{reason:'barge_in'},{reason:undefined}]) {
  f.send({...flush,...invalid})
  playing(f.block())
 }
 assert.equal(f.of('playback.cut').length,0)
}

// Exercise both orderings at the exact boundary of local onset.
for (const externalFirst of [true,false]) {
 const f = playback()
 f.run(4,student)
 const frame = currentFrame
 if (externalFirst) f.send(flush)
 silent(f.block(student))
 f.send(flush)
 oneCut(f,frame)
 const onset = f.last('speech_start')
 assert.equal(onset.turn,2)
 assert.equal(onset.candidateOnsetFrame,frame-512)
 assert(f.events.indexOf(f.last('playback.cut')) < f.events.indexOf(onset))
 const count = f.of('mic').length
 f.send({...flush,turn:2})
 for (let i=0;i<6;i++) silent(f.block(student))
 assert.equal(f.of('mic').length,count+6)
 assert(f.last('mic').a.some(v=>v!==0))
 f.run(30)
 assert.equal(f.last('speech_end').decisionFrame,currentFrame)
 assert.equal(f.last('speech_end').turn,2)
 assert.equal(f.of('speech_start').length,2)
 oneCut(f,frame)
}

// Pending inference stays valid across a provider failure.
{
 const f = playback()
 f.send({kind:'vad.config',mode:'neural'})
 f.ready()
 f.run(4,student)
 const w = f.last('vad.window')
 f.send(flush)
 f.score(w,.99)
 for (let i=0;i<4;i++) silent(f.block(student))
 f.score(f.last('vad.window'),.99)
 silent(f.block())
 assert.equal(f.stats().effectiveMode,'neural')
 assert.equal(f.last('speech_start').turn,2)
 assert.equal(f.last('speech_start').candidateOnsetFrame,w.startFrame)
 assert.equal(f.of('vad.reset').length,0)
}

console.log('PASS: provider failure, silence, stale controls, late PCM, starvation, barge-in races and live VAD')
