const assert = require('node:assert/strict')
const events = []
global.currentFrame = 0
global.sampleRate = 16000
global.AudioWorkletProcessor = class {
 constructor() { this.port = {postMessage: e => events.push(e)} }
}
let work
global.registerProcessor = (_, Type) => { work = new Type() }
require('../../static/audio.js')

const send = data => work.port.onmessage({data})
let session, turn = 0
function bind(next) {
 send({kind:'session.init', previousSession:session ?? null, session:next})
 session = next
 turn = 0
}
function pcm(clause, values, end = false) {
 send({kind:'pcm', session, turn, clause, audio:values && Int16Array.from(values), end})
}
function block(values, input = 0) {
 const output = new Float32Array(values.length)
 work.process([[new Float32Array(values.length).fill(input)]], [[output]])
 assert.deepEqual([...output], values.map(v => v / 32768))
 currentFrame += output.length
}
function onset(previous = 0) {
 for (let n = 0; n < sampleRate * .04 - 128; n += 128) block(Array(128).fill(previous), .1)
 const frame = currentFrame
 block(Array(128).fill(0), .1)
 turn++
 return frame
}
function endSpeech() { for (let n = 0; n < sampleRate * .24; n += 128) block(Array(128).fill(0)) }
function receipts() {
 return events.filter(e => ['first','playback.start','playback.complete','playback.cut'].includes(e.kind))
              .map(e => [e.kind,e.session,e.turn,e.clause,e.frame,e.offset])
}
function clear() { events.length = 0 }

// Legacy audio has turn timing but no invented clause identity.
onset()
endSpeech()
const legacyFrame = currentFrame
send({turn, audio:Int16Array.of(-300)})
block([-300])
assert.deepEqual(receipts(), [['first',null,1,null,legacyFrame,0]])
clear()

bind('A')
onset()
endSpeech()
const firstBlock = currentFrame
pcm(1, [])
pcm(1, [0, 98, 99, 100]) // 98/32768 is below the meaningful threshold.
pcm(1, [-150, 0], true)
pcm(1, [999]) // Already explicitly closed, still queued.
pcm(2, [0, -300, 0])
assert.deepEqual(receipts(), [])
block([0, 98, 99])
const transition = currentFrame
block([100, -150, 0, 0, -300, 0, 0])
block([0, 0])
pcm(2, [-301, 0])
const resumed = currentFrame
block([-301, 0, 0])
block([0])
assert.equal(receipts().filter(e => e[0] === 'playback.complete').length, 1)
pcm(2, undefined, true)
pcm(2, undefined, true)
pcm(2, [888])
pcm(3, [0, -1, 0], true)
pcm(4, [], true)
pcm(4, [666])
pcm(-1, [444])
pcm('5', [555])
pcm(5, [777])
pcm(5, undefined, true) // Marker arrives while PCM is queued.
const finalBlock = currentFrame
block([0, -1, 0, 777, 0])
assert.deepEqual(receipts(), [
 ['first','A',1,1,firstBlock,2], ['playback.start','A',1,1,firstBlock,2],
 ['playback.complete','A',1,1,transition,2], ['playback.start','A',1,2,transition,4],
 ['playback.complete','A',1,2,resumed,1],
 ['playback.start','A',1,5,finalBlock,3], ['playback.complete','A',1,5,finalBlock,3]
])
clear()

// Interrupt a partially drained clause with another marked clause behind it.
pcm(6, Array(sampleRate * .08).fill(700), true)
pcm(7, [800], true)
const started = currentFrame
const firstCut = onset(700)
assert.deepEqual(receipts(), [
 ['playback.start','A',1,6,started,0], ['playback.cut','A',1,6,firstCut,0]
])
const cutIndex = events.findIndex(e => e.kind === 'playback.cut')
assert.deepEqual([events[cutIndex+1].kind, events[cutIndex+1].turn], ['speech_start',2])
endSpeech()
send({kind:'pcm', session, turn:1, clause:6, end:true})
block([0])
assert.equal(receipts().length, 2)
clear()
const secondStart = currentFrame
pcm(1, [-222])
block([-222])
const secondCut = onset() // Queue starvation while waiting for an end marker.
endSpeech()
onset() // Before any turn 3 PCM.
endSpeech()
assert.deepEqual(receipts(), [
 ['first','A',2,1,secondStart,0], ['playback.start','A',2,1,secondStart,0],
 ['playback.cut','A',2,1,secondCut,0]
])

// Reset with an open clause and queued audio. Reuse the same numeric IDs.
bind('B')
onset()
endSpeech()
pcm(1, [500, 500])
block([500])
clear()
bind('C')
onset()
endSpeech()
send({kind:'pcm', session:'B', turn:1, clause:1, end:true})
send({kind:'pcm', session:'B', turn:1, clause:1, audio:Int16Array.of(999)})
pcm(1, [-444])
const newStart = currentFrame
block([-444, 0])
send({kind:'session.init', previousSession:'B', session:'C'})
pcm(1, undefined, true)
assert.deepEqual(receipts(), [
 ['first','C',1,1,newStart,0], ['playback.start','C',1,1,newStart,0],
 ['playback.complete','C',1,1,newStart,0]
])
clear()

// A rejected chunk truncates only its clause, even if its prefix was accepted.
pcm(2, [600])
send({kind:'pcm', session, turn, clause:2, audio:new Int16Array(sampleRate * 60), end:true})
pcm(2, undefined, true)
pcm(2, [999])
pcm(3, [700], true)
const afterOverflow = currentFrame
block([600, 700, 0])
assert.equal(events.filter(e => e.kind === 'playback.overflow').length, 1)
assert.deepEqual(receipts(), [
 ['playback.start','C',1,2,afterOverflow,0],
 ['playback.start','C',1,3,afterOverflow,1], ['playback.complete','C',1,3,afterOverflow,1]
])
clear()

// A late marker for the prior clause must leave the currently audible clause interruptible.
pcm(4, [400])
pcm(5, [500])
const sharedBlock = currentFrame
block([400, 500])
pcm(4, undefined, true)
const transitionCut = onset()
assert.deepEqual(receipts(), [
 ['playback.start','C',1,4,sharedBlock,0], ['playback.start','C',1,5,sharedBlock,1],
 ['playback.complete','C',1,4,sharedBlock,0], ['playback.cut','C',1,5,transitionCut,0]
])
console.log('PASS: exact clause receipts, terminal states, session isolation and legacy playback')
