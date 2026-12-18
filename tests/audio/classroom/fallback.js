const assert = require('node:assert/strict')
const {fixture} = require('../fixture')

// Both messages arrive between render callbacks. A valid score must narrow
// adaptive evidence even when the next callback runs without neural VAD.
for (const talking of [false,true]) {
 const f = fixture()
 f.send({kind:'classroom.set',v:1,seq:1,mode:'hold',held:true})
 if (talking) f.run(5,.12)
 f.send({kind:'vad.config',mode:'neural'})
 f.ready()
 if (talking) {
  for (let i=0;i<6;i++) {
   f.run(4)
   f.score(f.last('vad.window'),.01)
  }
 }
 const level = talking ? 0 : .12
 f.run(4,level)
 const window = f.last('vad.window')
 f.score(window,talking ? .99 : .01)
 f.send({kind:'vad.error',epoch:window.epoch,code:'bridge_error'})
 f.run(talking ? 29 : 4,level)
 assert.equal(f.of('speech_start').length,Number(talking),'rejected noise triggered speech')
 assert.equal(f.of('speech_end').length,0,'accepted speech counted as silence')
 f.block(level)
 assert.equal(f.of('speech_start').length,1)
 if (talking) assert.equal(f.last('speech_end').decisionFrame,window.endFrame+3840)
 else {
  assert.equal(f.last('speech_start').candidateOnsetFrame,window.endFrame)
  assert.equal(f.last('speech_start').acceptedOnsetFrame,window.endFrame+640)
 }
}
console.log('PASS: score immediately before worker failure constrains both energy boundaries')
