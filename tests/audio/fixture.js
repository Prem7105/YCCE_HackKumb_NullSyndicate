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
  work.process(signal===null ? [[]] : [[input]],[[output]])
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
 return {work,events,send,block,run,of,last,bind,ready,score,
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

module.exports = {blockSize, fixture, noise, student, tutor, reply, begin, leakage}
