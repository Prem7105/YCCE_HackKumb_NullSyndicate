// No files or inference needed. Replay and actual Silero are in replay.js.
const assert=require('node:assert/strict')
const {fixture,noise,tutor,student,begin,reply}=require('../../fixture')

// Exercise wraparound, the far edge of the history and a fully drained queue.
for (const delay of [3200,8000]) {
 const f=fixture()
 begin(f)
 const audio=tutor(delay===8000?4608:17024)
 const start=currentFrame
 reply(f,audio,1,true)
 const history=f.work.reference.samples
 assert.equal(history.byteLength,16384)
 const mic=i=>.32*(audio[i-start-delay]||0)/32768
 f.run(Math.ceil((delay+audio.length)/128)-1,mic)
 assert.equal(f.of('speech_start').length,1)
 assert.equal(f.of('playback.complete').length,1)
 assert.equal(f.of('playback.cut').length,0)
 assert.equal(f.work.reference.samples,history)
 const d=f.stats().diagnostics
 assert.equal(d.delaySamples,delay)
 assert.equal(d.echoReason,'matched')
 assert.ok(d.correlation>.999 && d.residualRms<.00001 && d.referenceRms>0)
 assert.equal(d.playbackTail,true)
 f.block(mic)
 assert.equal(f.of('speech_start').length,1)
 f.run(64)
 assert.equal(f.stats().diagnostics.delaySamples,null)
}

// A silent quantum in each leaked window used to allow a high score through.
// A real unmatched block must still count, even against that same loud tutor.
{
 const f=fixture()
 begin(f)
 const audio=tutor(16384)
 for(let i=0;i<audio.length;i+=512) audio.fill(0,i+384,i+512)
 f.send({kind:'vad.config',mode:'neural'})
 f.ready()
 reply(f,audio,1,true)
 const base=currentFrame
 function window(mixed,score) {
  f.run(4,i=>{
   const t=i-base
   const signal=mixed && t%512>=384 ? .12*student(i) : 0
   return signal+.28*(audio[t-512]||0)/32768
  })
  const w=f.last('vad.window')
  if(score!=null) f.score(w,score)
  return w
 }
 window(false,.01)
 for(let i=0;i<5;i++) window(false,.97)
 assert.equal(f.of('playback.cut').length,0)
 const origin=currentFrame
 window(true,.92)
 const w=window(true)
 f.run(2)
 const expected=f.work.neural.pending[0].diagnostics.micRms
 f.score(w,.81)
 assert.ok(f.block(0).every(x=>x===0))
 const e=f.last('speech_start')
 assert.equal(e.candidateOnsetFrame,origin)
 assert.equal(e.neuralEvidenceEnd,w.endFrame)
 assert.equal(e.diagnostics.acceptance,'neural-confirmed')
 assert.equal(e.diagnostics.probability,.81)
 assert.equal(e.diagnostics.windowEcho,false)
 assert.ok(expected>.003)
 assert.equal(e.diagnostics.micRms,expected)
 assert.equal(f.of('playback.cut').length,1)
 f.bind('clean')
 assert.equal(f.stats().diagnostics.correlation,null)
 assert.equal(f.stats().referenceMatchBlocks,0)
}

// Independent broadband noise can be loud from the first sample or after a gap.
// Follow it immediately with a short voiced command, without a calibration wait.
for(const mode of ['adaptive','fixed']) {
 const f=fixture(),random=noise(175)
 f.send({kind:'vad.config',mode})
 f.run(48,()=>.09*random())
 if(mode==='fixed') {
  assert.equal(f.of('speech_start').length,1)
  continue
 }
 f.block(null)
 f.run(96,i=>.74*random()*Math.exp(-(i%4096)/355))
 assert.equal(f.of('speech_start').length,0)
 assert.ok(f.stats().rejectedBroadbandBlocks>0)
 f.run(5,i=>.44*student(i))
 assert.equal(f.last('speech_start').detectionDelaySamples,640)
 assert.equal(f.last('speech_start').diagnostics.acceptance,'adaptive-sustained')
}
console.log('PASS: bounded long echo, drain, partial-window pauses, delayed double-talk, noise and onset diagnostics')
