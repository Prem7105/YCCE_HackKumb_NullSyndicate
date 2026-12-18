const assert = require('node:assert/strict')
let Duplex
global.AudioWorkletProcessor = class { constructor() { this.port = {} } }
global.registerProcessor = (_, type) => { Duplex = type }
require('../../static/audio.js')

function fixture(rate, sizes) {
 global.sampleRate = rate
 global.currentFrame = 0
 const work = new Duplex(), events = []
 work.port.postMessage = event => events.push(event)
 let index = 0, session
 const send = data => work.port.onmessage({data:{session, ...data}})
 function block(value, length = sizes[index++ % sizes.length]) {
  const input = Float32Array.from({length}, (_, i) =>
   typeof value === 'function' ? value(currentFrame+i) : value)
  const output = new Float32Array(length)
  work.process([[input]], [[output]])
  global.currentFrame += length
  return {input, output}
 }
 function run(value, count) {
  for (let left = count; left > 0;) {
   const n = Math.min(left, sizes[index++ % sizes.length])
   block(value, n)
   left -= n
  }
 }
 function until(kind, value, limit) {
  const from = currentFrame
  while (currentFrame - from < limit) {
   const before = events.length
   block(value)
   const event = events.slice(before).find(e => e.kind === kind)
   if (event) return event
  }
  assert.fail('Missing ' + kind)
 }
 return {events, send, block, run, until,
  stats() { send({kind:'playback.stats'}); return events.at(-1) },
  bind(next) { send({kind:'session.init', previousSession:session ?? null, session:next}); session = next }}
}

function seeded(amplitude) {
 let seed = 12345
 return () => {
  seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0
  return amplitude * (2 * seed / 4294967296 - 1)
 }
}
function encode(x) {
 return Math.round(x < 0 ? Math.max(-1,x)*32768 : Math.min(1,x)*32767)
}
function near(actual, target, granularity) {
 assert(actual >= target && actual < target + granularity, actual + ' outside target ' + target)
}

// Measure from the injected signal boundary through the final input sample used.
for (const [rate,onsetMs,silenceMs] of [[16000,40,240],[24000,40,240],[48000,40,240],
                                         [16000,32,180],[48000,96,320]]) {
 const f = fixture(rate, [64,128,256])
 f.send({kind:'vad.config', onsetMs, silenceMs})
 f.run(seeded(.004), rate)
 const candidate = currentFrame
 const start = f.until('speech_start', .06, rate)
 const delay = currentFrame - candidate
 assert.equal(start.candidateOnsetFrame, candidate)
 assert.equal(start.acceptedOnsetFrame, currentFrame)
 assert.equal(start.detectionDelaySamples, delay)
 near(delay, rate * onsetMs / 1000, 256)
 const quiet = currentFrame
 const end = f.until('speech_end', 0, rate)
 const release = currentFrame - quiet
 near(release, rate * silenceMs / 1000, 256)
 assert.equal(end.decisionFrame, currentFrame)
 const history = f.events.filter(e => e.kind === 'mic' && e.frame === start.frame)
                         .reduce((n,e) => n + e.a.length, 0)
 assert.equal(history, rate * .2)
 console.log(rate, onsetMs+'/'+silenceMs, 'observed ms',
             ...[delay,release,history].map(n => (n*1000/rate).toFixed(2)))
}

// Exact rolling history across wrap, triggering block, live capture and a session reset.
{
 const f = fixture(16000,[64,128,256]), all = []
 f.bind('old')
 f.run(.004, 2900)
 f.bind('new')
 const noise = seeded(.006)
 function capture(value, n) {
  all.push(...Int16Array.from(f.block(value, n).input, encode))
 }
 for (let i=0;i<43;i++) capture(noise, 83)
 assert.equal(f.stats().preRollSamples, 3200)
 for (let i=0;i<5;i++) capture(.15, 128)
 const start = f.events.find(e => e.kind === 'speech_start')
 const history = all.slice(-3200)
 assert.equal(start.preRollSamples, history.length)
 capture(i => i % 2 ? 1.5 : -1.5, 64)
 const mic = f.events.filter(e => e.kind === 'mic')
 assert(f.events.indexOf(start) < f.events.indexOf(mic[0]))
 assert.deepEqual(mic.flatMap(e => [...e.a]), history.concat(all.slice(-64)))
 f.bind('third')
 assert.equal(f.stats().lastOnset, null)
 f.run(-.1, 640)
 const fresh = f.events.filter(e => e.session === 'third' && e.kind === 'mic')
 assert.deepEqual(fresh.flatMap(e => [...e.a]), Array(640).fill(encode(-.1)))
 assert.deepEqual([...mic[0].a], history)
}

// A large triggering block crosses the pre-roll limit without losing candidate speech.
{
 const f = fixture(16000,[128])
 f.run(.1, 128)
 f.block(-.2, 4096)
 const start = f.events.find(e => e.kind === 'speech_start')
 assert.equal(start.preRollSamples, 3200)
 assert.deepEqual(f.events.filter(e => e.kind === 'mic').flatMap(e => [...e.a]),
                  [...Array(128).fill(encode(.1)), ...Array(4096).fill(encode(-.2))])
}

// Adapt to idle noise, freeze on transients and speech, and recover in quieter conditions.
{
 const f = fixture(16000,[128])
 f.run(seeded(.008), 64000)
 const quietFloor = f.stats().noiseFloor
 f.run(seeded(.012), 64000)
 const background = f.stats()
 assert(background.noiseFloor > quietFloor && background.onsetThreshold > .0125)
 f.run(.9, 256)
 assert.equal(f.stats().noiseFloor, background.noiseFloor)
 f.run(0, 128)
 assert.equal(f.stats().candidateOnsetFrame, null)
 assert(!f.events.some(e => e.kind === 'speech_start'))
 f.run(seeded(.002), 64000)
 const quiet = f.stats()
 assert(quiet.noiseFloor < quietFloor)
 const speech = seeded(.001)
 f.run(() => .018 + speech(), 1024)
 assert.equal(f.stats().noiseFloor, quiet.noiseFloor)
 assert.equal(f.events.filter(e => e.kind === 'speech_start').length, 1)
 f.run((quiet.releaseThreshold + quiet.onsetThreshold)/2, 6400)
 assert(!f.events.some(e => e.kind === 'speech_end'))
 f.run(0, 4096)
 assert.equal(f.events.filter(e => e.kind === 'speech_end').length, 1)
 f.send({kind:'vad.config', mode:'fixed'})
 f.run(.018, 1024)
 assert.equal(f.events.filter(e => e.kind === 'speech_start').length, 1)
 f.send({threshold:.014})
 f.send({kind:'vad.config', onsetMs:31, silenceMs:321})
 assert.equal(f.stats().onsetMs, 40)
 assert.equal(f.stats().silenceMs, 240)
 assert.equal(f.stats().onsetThreshold, .014)
 f.run(.018, 640)
 assert.equal(f.events.filter(e => e.kind === 'speech_start').length, 2)
 f.bind('reset')
 assert.equal(f.stats().noiseFloor, .008)
 assert.equal(f.stats().rms, 0)
 f.send({session:'stale',kind:'vad.config',mode:'adaptive'})
 assert.equal(f.stats().mode, 'fixed')
}

// Microphone and cancellation remain live through two tutor replies. Echo cannot train the floor.
{
 const f = fixture(16000,[128])
 f.run(.15, 640)
 for (const turn of [1,2]) {
  f.run(0, 3840)
  const before = f.stats().noiseFloor
  f.send({turn, audio:new Int16Array(9600).fill(8192)})
  f.run(.012, 5120)
  assert.equal(f.stats().noiseFloor, before)
  for (let i=0;i<4;i++) assert(f.block(.12).output.every(v => v === .25))
  assert(f.block(.12).output.every(v => v === 0))
  assert.equal(f.stats().queueSamples, 0)
 }
 assert.deepEqual(f.events.filter(e => e.kind === 'speech_start').map(e => [e.turn,e.cut]),
                  [[1,false],[2,true],[3,true]])
 assert.deepEqual(f.events.filter(e => e.kind === 'speech_end').map(e => e.turn), [1,2])
}
console.log('PASS: adaptive and fixed VAD, measured boundaries, exact PCM history and duplex cuts')
