const assert = require('node:assert/strict')
global.sampleRate = 16000
let Duplex
global.AudioWorkletProcessor = class { constructor() { this.port = {} } }
global.registerProcessor = (_, type) => { Duplex = type }
require('../../static/audio.js')

const blockSize = 128
function fixture() {
 global.currentFrame = 0
 const work = new Duplex(), events = []
 let session = 'one'
 work.port.postMessage = event => events.push(event)
 const send = data => work.port.onmessage({data:{session,...data}})
 const of = kind => events.filter(e => e.kind === kind)
 const last = kind => of(kind).at(-1)
 function block(signal = 0, size = blockSize) {
  const input = Float32Array.from({length:size}, (_,i) =>
   typeof signal === 'function' ? signal(currentFrame+i) : signal)
  const output = new Float32Array(size)
  work.process([[input]],[[output]])
  global.currentFrame += size
  return output
 }
 function run(count,signal) {
  for (let i=0; i<count; i++) block(signal)
 }
 function bind(next) {
  send({kind:'session.init', previousSession:session, session:next})
  session = next
 }
 function ready(control = 'vad.init') {
  send({kind:'vad.ready', epoch:last(control).epoch})
 }
 function score(w, probability) {
  const {session,epoch,sequence,startFrame,endFrame} = w
  send({kind:'vad.score',session,epoch,sequence,startFrame,endFrame,probability,inferenceMs:2})
 }
 send({kind:'session.init', previousSession:null})
 return {send,block,run,of,last,bind,ready,score,
         stats(){ send({kind:'playback.stats'}); return last('playback.stats') }}
}

function noise(seed) {
 return () => {
  seed = (Math.imul(seed,1664525)+1013904223) >>> 0
  return seed / 2147483648 - 1
 }
}
function student(i) {
 return .1*Math.sin(2*Math.PI*i*370/sampleRate) + .035*Math.sin(2*Math.PI*i*757/sampleRate)
}
function tutor(length) {
 const random = noise(123)
 let filtered = 0
 return Int16Array.from({length}, (_,i) => {
  filtered = filtered*.85 + .15*random()
  return Math.round(32767*(.26*Math.sin(i*.081)+.25*filtered+.105*Math.sin(i*.179)))
 })
}
function reply(f,audio,turn=1,end=false) {
 f.send({kind:'pcm',turn,clause:1,audio,end})
}
function begin(f) {
 f.run(5,student)
 f.run(30)
 assert.equal(f.last('speech_end').turn,1)
}
function leakage(audio, start, delay, gain, overlap = () => 0) {
 const random = noise(9876)
 return i => {
  const relative = i-start
  return gain*(audio[relative-delay] || 0)/32768 + .0007*random() + overlap(relative)
 }
}

// Reuse the same signals and ground truth when comparing detector revisions.
function development() {
 const leaks = []
 for (const delay of [256, 643, 1280, 1920]) {
  const f = fixture()
  begin(f)
  const audio = tutor(16000)
  reply(f,audio)
  f.run(100,leakage(audio,currentFrame,delay,.24))
  leaks.push(f.of('speech_start').length-1)
 }
 const fan = fixture(), random = noise(47)
 fan.run(420, () => .004*random())
 const ramp = currentFrame
 fan.run(550, i => (.004+.032*Math.min(1,(i-ramp)/24000))*random())
 const click = fixture()
 click.block(i=>i===21 ? 1 : 0,640)
 const quiet = fixture()
 begin(quiet)
 quiet.run(500)
 reply(quiet,tutor(16000))
 quiet.run(6,i=>.25*student(i))
 const mixed = fixture()
 begin(mixed)
 const audio = tutor(16000)
 reply(mixed,audio)
 const onset = currentFrame+6400
 mixed.run(60,leakage(audio,currentFrame,643,.24,i=>i>=6400 ? .25*student(i) : 0))
 return {leaks, fanStarts:fan.of('speech_start').length, impulseStarts:click.of('speech_start').length,
         quietDelay:quiet.of('speech_start')[1]?.detectionDelaySamples,
         mixedDelay:mixed.of('speech_start')[1]?.acceptedOnsetFrame-onset}
}
const observed = development()
console.log('Development traces (delays in samples)',observed)
assert.deepEqual(observed,{leaks:[0,0,0,0],fanStarts:0,impulseStarts:0,quietDelay:640,mixedDelay:640})

function silence(output) {
 assert(output.every(sample => sample === 0), 'Unexpected sample after cut')
}
function assertCut(f,turn,frame) {
 const cut = f.last('playback.cut')
 assert.deepEqual([cut.session,cut.turn,cut.clause,cut.frame,cut.offset],['one',turn,1,frame,0])
 const start = f.last('speech_start')
 assert.equal(start.turn,turn+1)
 assert.equal(start.interrupted.firstSilentSample,frame)
 assert.equal(f.stats().queueSamples,0)
 assert(!f.of('playback.complete').some(e=>e.turn===turn))
}

// A single extreme sample in one long callback, then brief and sustained inputs.
{
 const f = fixture()
 f.block(i=>i===42 ? -1 : 0,640)
 f.run(3,student)
 assert.equal(f.stats().candidateSamples,384)
 f.block()
 assert.equal(f.stats().rejectedImpulses,1)
 assert.equal(f.of('speech_start').length,0)
 f.run(5,student)
 assert.equal(f.last('speech_start').detectionDelaySamples,640)
 assert.equal(f.of('speech_start').length,1)
}

// Pending samples, digital silence and a long network gap have separate observable states.
{
 const f = fixture()
 begin(f)
 const audio = tutor(256)
 const initial = f.stats().noiseFloor
 reply(f,new Int16Array(6400))
 reply(f,audio)
 assert(!f.stats().playbackActive)
 f.run(50,.002)
 const idle = f.stats()
 assert.equal(idle.queueSamples,256)
 assert.equal(idle.outputRms,0)
 assert(idle.noiseFloor < initial)
 const first = currentFrame
 const rendered = f.block(.002)
 const power = rendered.reduce((total,v)=>total+v*v,0)
 assert.equal(f.stats().outputRms,Math.sqrt(power/blockSize))
 assert(f.stats().playbackActive)
 assert.equal(f.last('playback.start').frame,first)
 const floor = f.stats().noiseFloor
 f.block(.002)
 f.run(16,.005)
 const tail = f.stats()
 assert(!tail.playbackActive && tail.playbackTail && tail.playbackStarved)
 assert.equal(tail.noiseFloor,floor)
 f.run(200,.002)
 assert(!f.stats().playbackTail && f.stats().playbackStarved)
 assert(f.stats().noiseFloor < floor)
 assert.equal(f.of('playback.complete').length,0)
 reply(f,Int16Array.of(2200))
 assert.equal(f.block()[0],2200/32768)
 assert.equal(f.of('playback.start').length,1)
 f.run(150)
 f.run(4,student)
 const frame = currentFrame
 silence(f.block(student))
 assertCut(f,1,frame)
 reply(f,audio,1,true)
 for (let i=0;i<30;i++) silence(f.block())
 reply(f,audio,1,true)
 reply(f,audio,3,true)
 silence(f.block())
 reply(f,new Int16Array(1024).fill(-8192),2,true)
 for(let i=0;i<4;i++) assert(f.block(student).every(v=>v===-.25))
 silence(f.block(student))
 assertCut(f,2,currentFrame-blockSize)
 assert.equal(f.of('playback.cut').length,2)
 assert.equal(f.of('speech_start').length,3)
}

// A matched, attenuated reference should leave an independent voice interruptible.
for(const guard of [false,true]) {
 const f = fixture()
 begin(f)
 f.send({kind:'vad.config',echoGuard:guard})
 const audio = tutor(16000)
 reply(f,audio)
 const input = leakage(audio,currentFrame,643,.24)
 f.run(40,input)
 assert.equal(f.stats().echoGuard,guard)
 assert.equal(f.of('playback.cut').length,guard ? 0 : 1)
 if(guard) {
  assert(f.stats().referenceMatchBlocks>0)
  f.run(5,i=>input(i)+student(i))
  assertCut(f,1,currentFrame-blockSize)
 }
}

// Associate matches with their original windows, including when scores arrive late.
{
 const f = fixture()
 begin(f)
 f.send({kind:'vad.config',mode:'neural'})
 f.ready()
 const audio = tutor(16000)
 reply(f,audio)
 const input = leakage(audio,currentFrame,512,.22)
 for(let i=0;i<8;i++) {
  f.run(4,input)
  f.score(f.last('vad.window'),i===0 ? .1 : .97)
 }
 const onset = currentFrame
 for(let i=0;i<2;i++) {
  f.run(4,frame=>input(frame)+.25*student(frame))
  f.score(f.last('vad.window'),.99)
 }
 assert.equal(f.of('playback.cut').length,0)
 silence(f.block(student))
 assertCut(f,1,onset+1024)
 assert.equal(f.last('speech_start').candidateOnsetFrame,onset)
 assert.equal(f.last('speech_start').detectionDelaySamples,1024)
}

// A quiet tail can remain strongly correlated while Silero still reports speech.
{
 const f = fixture()
 begin(f)
 f.send({kind:'vad.config',mode:'neural'})
 f.ready()
 const audio = tutor(8192)
 for(let i=1024;i<audio.length;i++) audio[i]=Math.round(audio[i]*.025)
 reply(f,audio)
 const start = currentFrame
 const input = i => .25*(audio[i-start-512] || 0)/32768
 for(let i=0;i<8;i++) {
  f.run(4,input)
  f.score(f.last('vad.window'),i===0 ? .05 : .95)
 }
 f.block(input)
 assert.equal(f.of('playback.cut').length,0)
 assert(f.stats().referenceMatchBlocks>=28)
}

// Worker failure during tutor leakage uses current energy evidence and one lifecycle.
{
 const f = fixture()
 begin(f)
 f.send({kind:'vad.config',mode:'neural'})
 f.ready()
 const audio = tutor(16000)
 reply(f,audio)
 const input = leakage(audio,currentFrame,512,.25)
 for(let i=0;i<8;i++) {
  f.run(4,input)
  f.score(f.last('vad.window'),.05)
 }
 const epoch = f.last('vad.init').epoch
 f.send({kind:'vad.error',epoch,code:'inference'})
 f.run(20,input)
 assert.equal(f.stats().effectiveMode,'adaptive')
 assert.equal(f.of('speech_start').length,1)
 const onset = currentFrame
 f.run(4,frame=>input(frame)+student(frame))
 silence(f.block(student))
 assertCut(f,1,onset+512)
 assert.equal(f.of('vad.fallback').length,1)
}

// Timeout, explicit retry, stale epoch and session switches with outstanding inference.
{
 const f = fixture()
 begin(f)
 reply(f,tutor(16000))
 f.send({kind:'vad.config',mode:'neural'})
 f.ready()
 f.run(24)
 assert.equal(f.stats().fallbackReason,'score-timeout')
 const late = f.last('vad.window')
 f.send({kind:'vad.config',mode:'neural'})
 assert(f.last('vad.init').epoch>late.epoch)
 f.ready()
 f.score(late,.99)
 assert.equal(f.stats().rejectedScores,1)
 f.run(4)
 const outstanding = f.last('vad.window')
 f.bind('two')
 f.ready('vad.reset')
 f.score(outstanding,.98)
 const fresh = f.stats()
 assert.equal(fresh.rejectedScores,1)
 assert.equal(fresh.referenceMatchBlocks,0)
 assert(!fresh.playbackActive && !fresh.playbackTail)
 assert.equal(fresh.pendingWindows,0)
 for(let i=0;i<2;i++) {
  f.run(4,student)
  f.score(f.last('vad.window'),.95)
 }
 silence(f.block(student))
 assert.equal(f.last('speech_start').session,'two')
 assert.equal(f.last('speech_start').turn,1)
 assert.equal(f.last('speech_start').preRollSamples,1152)
 assert.equal(f.of('speech_start').length,2)
}
console.log('PASS: rendered reference, background changes, double-talk, starvation, retry and reset')
