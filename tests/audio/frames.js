const assert = require('node:assert/strict')
const events = []
global.currentFrame = 0
global.sampleRate = 24000
global.AudioWorkletProcessor = class {
 constructor() { this.port = {postMessage: event => events.push(event)} }
}
let work
global.registerProcessor = (_, Type) => { work = new Type() }
require('../../static/audio.js')

const send = data => work.port.onmessage({data})
const init = (session, previousSession) => send({kind:'session.init', session, previousSession})
function stats(session) {
 send({kind:'playback.stats', session})
 assert.equal(events.at(-1).kind, 'playback.stats')
 return events.at(-1)
}
function block(input, expected) {
 const output = new Float32Array(expected.length)
 work.process([[new Float32Array(expected.length).fill(input)]], [[output]])
 assert.deepEqual([...output], expected.map(sample => sample / 32768))
 global.currentFrame += output.length
}
function silent(input = 0, length = 8) { block(input, Array(length).fill(0)) }
const quantum = 192
const confirmation = sampleRate * .04
function release() {
 for (let n = 0; n < sampleRate * .24; n += quantum) silent(0, quantum)
}
function speak() {
 for (let n = 0; n < confirmation; n += quantum) silent(.1, quantum)
 release()
}
function packet(session, samples, end = false, clause = 7) {
 send({kind:'pcm', session, turn:1, clause, audio:Int16Array.from(samples), end})
}

// Binding is explicit, even when a tagged packet has the same turn number.
speak()
packet('A', [-1000])
send({turn:1, audio:Int16Array.of(500)})
block(0, [500, 0])
assert.equal(stats(undefined).rejectedPackets, 1)
init('A', null)
assert.equal(stats('A').turn, 0)
speak()
packet('A', [])
silent()
assert.equal(stats('A').underruns, 0)
packet('A', [0, 1, 0, 5000, -5000])
packet('A', [0, -1200, 2, 0])
const start = currentFrame
block(0, [0, 1])
assert.equal(stats('A').queueSamples, 7)
init('A', null) // duplicate while the head is partially consumed
block(0, [0, 5000, -5000, 0, -1200, 2])
block(0, [0, 0, 0])
silent(0, 3)
let snapshot = stats('A')
assert.deepEqual([snapshot.firstSample, snapshot.lastNonSilentSample, snapshot.queueSamples,
                  snapshot.renderedSamples, snapshot.underruns, snapshot.sampleRate],
                 [start+3, start+7, 0, 9, 1, 24000])
const first = events.find(e => e.session === 'A' && e.kind === 'first')
assert.deepEqual([first.frame, first.offset, first.clause], [start+2, 1, 7])
packet('A', [-300, 0], true)
block(0, [-300, 0, 0, 0])
silent()
assert.equal(stats('A').underruns, 1)
packet('A', [600, 0], false, 8)
send({kind:'pcm', session:'A', turn:1, clause:8, end:true})
block(0, [600, 0])
silent()
assert.equal(stats('A').underruns, 1)

// Replace a partially drained reply during onset confirmation.
packet('A', Array(20).fill(400), false, 9)
for (let i = 0; i < 4; i++) block(.1, [400, 400])
init('B', 'A')
init('A', null) // delayed first bind
init('C', 'A') // obsolete predecessor
const before = events.length
send({kind:'playback.stats', session:'A'})
send({threshold:.9, session:'A'})
assert.equal(events.length, before)
assert.equal(stats('B').renderedSamples, 0)
const resetFrame = currentFrame
speak()
const onset = events.find(e => e.session === 'B' && e.kind === 'speech_start')
assert.deepEqual([onset.turn, onset.frame, onset.offset], [1, resetFrame+confirmation-quantum, 0])
assert.equal(events.filter(e => e.kind === 'mic' && e.frame === onset.frame)
                   .reduce((count,e) => count + e.a.length, 0), confirmation)
packet('A', [400])
send({turn:1, audio:Int16Array.of(800)})
const beforeCut = confirmation - quantum
packet('B', Array(2 * beforeCut).fill(-700))
init('B', 'A')
for (let n = 0; n < beforeCut; n += quantum) block(.1, Array(quantum).fill(-700))
snapshot = stats('B')
assert.equal(snapshot.rejectedPackets, 2)
assert.equal(snapshot.queueSamples, beforeCut)
const cutFrame = currentFrame
silent(.1, quantum)
const cut = events.find(e => e.session === 'B' && e.kind === 'speech_start' && e.cut)
assert.deepEqual([cut.frame, cut.offset, cut.turn], [cutFrame, 0, 2])
assert.deepEqual([cut.interrupted.turn, cut.interrupted.renderedSamples,
                  cut.interrupted.lastNonSilentSample, cut.interrupted.firstSilentSample,
                  cut.interrupted.queueSamples], [1, beforeCut, cutFrame-1, cutFrame, beforeCut])
assert.equal(stats('B').queueSamples, 0)
assert.deepEqual(events.filter(e => e.kind === 'first').map(e => [e.session, e.turn]),
                 [[null, 1], ['A', 1], ['B', 1]])

// Queue capacity uses the real sample rate and reports refused samples.
release()
const capacity = 60 * sampleRate
send({session:'B', turn:2, audio:new Int16Array(capacity)})
send({session:'B', turn:2, audio:Int16Array.of(600)})
assert.equal(events.at(-1).kind, 'playback.overflow')
assert.equal(events.at(-1).refusedSamples, 1)
assert.equal(stats('B').queueSamples, capacity)
assert.equal(stats('B').rejectedPackets, 2)
init('C', 'B')
snapshot = stats('C')
assert.deepEqual([snapshot.turn, snapshot.firstSample, snapshot.lastNonSilentSample,
                  snapshot.queueSamples, snapshot.rejectedPackets, snapshot.underruns],
                 [0, null, null, 0, 0, 0])
console.log('PASS: session isolation, exact render frames, queue accounting and synchronous cuts')
