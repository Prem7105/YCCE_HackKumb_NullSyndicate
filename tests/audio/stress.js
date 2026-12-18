const assert = require('node:assert/strict')
const {performance} = require('node:perf_hooks')
const {fixture, noise, student, tutor, reply, begin, blockSize} = require('./fixture')

const overflow = new Int16Array(60*sampleRate+1).fill(-30000)
const sizes = [1, 7, 32, 63, 64, 127, 128, 192, 256, 513]
const actions = ['pcm','pcm','pcm','pcm','close','end','end','duplicate','empty',
 'old','future','foreign','malformed','overflow','render','render','render',
 'gap','interrupt','interrupt','reset']

function generate(seed) {
 const random = noise(seed)
 const pick = list => list[Math.floor((random()+1)*list.length/2)]
 return Array.from({length:48}, () => [pick(actions),pick([0,1,2,3]),pick(sizes)])
}

// Independent oracle: expand accepted PCM into a flat sample timeline. A marker
// closes its last sample index, independently of the worklet's linked queue.
function replay(steps) {
 const f = fixture()
 let session = 'one', serial = 0, turn = 0, generation = 0
 let samples, cursor, clauses, active, audible, previous
 const receipts = []
 function expect(kind,clause,frame,offset) {
  receipts.push([kind,session,turn,clause,frame,offset])
 }
 function check() {
  const actual = []
  for(const e of f.events) {
   assert.equal(e.session, session, 'event session')
   if (e.kind === 'first' || e.kind.startsWith('playback.') && e.kind !== 'playback.overflow') {
    actual.push([e.kind,e.session,e.turn,e.clause,e.frame,e.offset])
   }
  }
  assert.deepEqual(actual,receipts,'receipt sequence')
  f.events.length = receipts.length = 0
  const w = f.work
  assert.equal(w.turn,turn,'turn')
  assert.equal(w.queueSamples,samples.length-cursor,'queue depth')
  assert.equal(w.renderedSamples,cursor,'rendered count')
  assert(w.entries >= 0 && w.entries <= 8192 && w.clauses.size <= 8192)
  assert.equal(w.head === null,cursor === samples.length,'queue head')
  assert.equal(w.tail === null,cursor === samples.length,'queue tail')
 }
 function nextTurn(reset) {
  if (reset) {
   session = 'session-'+(++serial)
   f.bind(session)
   turn = 0
  } else if (active) expect('playback.cut',active.id,currentFrame,0)
  const cut = f.block(.1,640)
  assert(cut.every(v=>v===0),'cut output')
  turn++
  generation++
  samples = []
  clauses = new Map()
  cursor = 0
  active = previous = null
  audible = false
  assert.equal(f.last('speech_start').turn,turn)
  assert(f.block(0,3840).every(v=>v===0),'speech output')
  assert.equal(f.last('speech_end').turn,turn)
  check()
 }
 function finish(c) {
  if (c.started && !c.truncated) expect('playback.complete',c.id,c.frame,c.offset)
  if (active === c) active = null
 }
 function render(length) {
  const frame = currentFrame
  const output = f.block(0,length)
  for(let i=0;i<length;i++) {
   const item = samples[cursor]
   assert.equal(output[i],item ? item.value/32768 : 0,'rendered sample')
   if (!item) continue
   const c = item.clause
   if (item.value) {
    if (!audible) expect('first',c.id,frame,i)
    if (!c.started) expect('playback.start',c.id,frame,i)
    c.started = audible = true
    active = c
   }
   c.frame = frame
   c.offset = i
   cursor++
   if (c.closed && cursor === c.limit) finish(c)
  }
  check()
 }
 nextTurn(false)
 for (const [op,id,length] of steps) {
  if (op === 'interrupt' || op === 'reset') { nextTurn(op === 'reset'); continue }
  if (op === 'gap' || op === 'render') {
   render(op === 'gap' ? samples.length-cursor+length : length)
   continue
  }
  const value = 256+generation*16+id
  const d = {kind:'pcm',turn,clause:id,audio:new Int16Array(length).fill(value)}
  if (length>1) d.audio[0] = 0
  switch(op) {
   case 'end': delete d.audio; d.end=true; break
   case 'close': d.end=true; break
   case 'duplicate':
    if (previous) f.send(previous)
    check()
    continue
   case 'empty': d.audio=new Int16Array(); break
   case 'overflow': d.audio=overflow; break
   case 'malformed':
    Object.assign(d,[{clause:-1},{end:'true'},{turn:String(turn)},{audio:new Uint8Array(8)}][id])
    break
   case 'foreign': d.session=serial>1 ? 'session-'+(serial-1) : 'old'; break
   case 'old': d.turn--; break
   case 'future': d.turn++; break
  }
  if (['old','future','foreign','malformed'].includes(op) && d.audio instanceof Int16Array) {
   d.audio.fill(-value)
  }
  f.send(d)
  if (d.end === true) previous = d
  if (['end','close','pcm','overflow'].includes(op)) {
   if (!clauses.has(id)) clauses.set(id,{id,limit:0})
   const c = clauses.get(id)
   if (!c.closed) {
    if (op === 'overflow') c.truncated = true
    else if (d.audio) {
     for(const value of d.audio) samples.push({value,clause:c})
     c.limit = samples.length
    }
    c.closed = d.end || c.truncated
    if (c.closed && c.limit <= cursor) finish(c)
   }
  }
  check()
 }
 render(samples.length-cursor+1)
}

function randomized() {
 for (let seed=1;seed<=1024;seed++) {
  let steps = generate(seed)
  try { replay(steps) } catch (original) {
   // Greedy reduction runs only on failure. Each action is relative to the current turn.
   for(let i=steps.length-1;i>=0;i--) {
    const shorter = steps.filter((_,index)=>index!==i)
    try { replay(shorter) } catch (error) {
     if (error.message.split('\n')[0]===original.message.split('\n')[0]) steps=shorter
    }
   }
   console.error('Replay seed',seed,'reduced steps',JSON.stringify(steps))
   throw original
  }
 }
 console.log('PASS: 1,024 playback seeds (1..1024), 48 randomized actions each')
}

function neuralFixture() {
 const f = fixture()
 f.send({kind:'vad.config',mode:'neural'})
 f.ready()
 return f
}

function delayedScores() {
 const results = []
 for (const delay of [10,30,60,90,120,300,Infinity]) {
  const f = neuralFixture()
  const due = []
  // Two milliseconds per callback makes each requested delivery time exact.
  for(let now=0;now<800;now+=2) {
   if (due[0]?.time===now) f.score(due.shift().window,.95)
   f.block(.004,32)
   if (now % 32 === 30 && f.work.neural.phase==='ready') {
    due.push({window:f.last('vad.window'),time:now+2+delay})
   }
  }
  const s = f.stats()
  const reason = delay<=60 ? null : delay===90 ? 'persistent-lag' : 'score-timeout'
  assert.equal(s.fallbackReason,reason)
  assert.equal(s.effectiveMode,reason ? 'adaptive' : 'neural')
  assert.equal(f.of('vad.fallback').length,reason ? 1 : 0)
  assert.equal(f.of('speech_start').length,delay<=90 ? 1 : 0)
  const onset = f.last('speech_start')
  if (onset) {
   assert.equal(onset.frame,16*(64+delay))
   assert.equal(onset.missingCandidateSamples,0)
  }
  results.push([delay, s.effectiveMode, s.fallbackReason, onset?.frame/16 || '-'])
  if (reason) {
   assert.equal(s.pendingWindows,0)
   f.run(5,student)
   assert.equal(f.last('speech_start').turn,delay===90 ? 2 : 1)
  }
 }
 console.log('Score delay ms, mode, reason, simulated onset ms',results)
}

function failures() {
 const f = neuralFixture()
 f.run(8)
 const [one,two] = f.of('vad.window')
 f.score(two,.99)
 for(const invalid of [NaN,Infinity,-Infinity,-1,1.01]) f.score(one,invalid)
 f.score(one,.99)
 f.score(one,.91)
 f.score(two,.99)
 assert.equal(f.stats().rejectedScores,7)
 f.block()
 assert.equal(f.of('speech_start').length,1)
 for(const mode of ['fixed','adaptive','neural']) {
  f.send({kind:'vad.config',mode})
  if (mode==='neural') f.ready()
  f.block(student)
 }
 for(let i=0;i<12;i++) {
  const epoch = f.last('vad.init').epoch
  const code = i%2 ? 'inference' : 'initialization'
  f.send({kind:'vad.error',epoch,code})
  f.send({kind:'vad.error',epoch,code})
  assert.equal(f.stats().fallbackReason,code)
  assert.equal(f.stats().effectiveMode,'adaptive')
  f.send({kind:'vad.config',mode:'neural'})
  f.send({kind:'vad.ready',epoch})
  f.score(one,.98)
  assert.equal(f.stats().modelReady,false)
  f.ready()
  assert.equal(f.stats().effectiveMode,'neural')
 }
 assert.equal(f.of('vad.fallback').length,12)
 f.block(0,512*5)
 assert.equal(f.stats().fallbackReason,'backlog')
 f.run(30)
 assert.equal(f.of('speech_end').length,1)
 f.run(5,student)
 assert.deepEqual(f.of('speech_start').map(e=>e.turn),[1,2])
 const gap = neuralFixture()
 gap.run(4)
 const old = gap.last('vad.window')
 gap.score(old,.98)
 gap.block()
 gap.run(1250,null)
 gap.block()
 gap.ready('vad.reset')
 gap.score(old,.96)
 assert.equal(gap.stats().rejectedScores,1)
 assert.equal(gap.stats().pendingWindows,0)
 gap.run(4)
 const stale = gap.last('vad.window')
 gap.bind('replacement')
 gap.ready('vad.reset')
 gap.score(stale,.9)
 assert.equal(gap.stats().rejectedScores,1)
 assert.equal(gap.stats().preRollSamples,0)
 for(let i=0;i<2;i++) {
  gap.run(4,student)
  gap.score(gap.last('vad.window'),.99)
 }
 gap.block()
 assert.equal(gap.last('speech_start').turn,1)
 assert.equal(gap.last('speech_start').session,'replacement')
 console.log('PASS: malformed, missing and repeated scores, detector switches, retry, gap and reset')
}

function rapidNeuralTurns() {
 const f = neuralFixture()
 function window(high) {
  f.run(4,high ? .12 : 0)
  f.score(f.last('vad.window'),high ? .95 : .03)
 }
 window(true)
 window(true)
 for(let i=0;i<8;i++) window(false) // 256 ms below release
 const boundary = currentFrame
 window(true)
 window(true)
 f.block()
 assert.equal(f.of('speech_end').length,1,'release after eight low windows')
 assert.equal(f.last('speech_end').decisionFrame,boundary)
 assert.equal(f.of('speech_start').length,2,'second 64 ms interruption')
 const second = f.last('speech_start')
 assert.equal(second.candidateOnsetFrame,boundary)
 const mic = f.of('mic')
 assert.equal(mic.filter(e=>e.turn===1).reduce((n,e)=>n+e.a.length,0),boundary)
 assert.equal(mic.find(e=>e.turn===2).a.length,1024+128)
}

function backingStore() {
 const f = fixture()
 begin(f)
 const big = new Int16Array(2*sampleRate*60)
 big[99] = 1234
 reply(f,big.subarray(99,100))
 assert.equal(f.work.head.audio.buffer.byteLength,2,'one sample must not pin the full backing store')
 assert.equal(f.block()[0],1234/32768)
}

function microphoneCycles() {
 const f = fixture()
 f.send({kind:'vad.config',mode:'neural'})
 f.run(500)
 f.run(5,student)
 assert.equal(f.stats().effectiveMode,'adaptive')
 assert.equal(f.of('vad.window').length,0)
 f.ready()
 for(let i=0;i<8;i++) {
  f.run(4)
  f.score(f.last('vad.window'),.01)
 }
 f.block()
 assert.equal(f.of('speech_start').length,1)
 assert.equal(f.of('speech_end').length,1)
 assert.equal(f.last('speech_end').decisionFrame,currentFrame-blockSize)
 let epoch = f.last('vad.init').epoch
 for(let i=0;i<128;i++) {
  f.run(3,null)
  f.block()
  const reset = f.last('vad.reset')
  assert.equal(reset.epoch,++epoch)
  assert.equal(f.stats().preRollSamples,blockSize)
  f.ready('vad.reset')
  f.run(4)
  const w = f.last('vad.window')
  assert.equal(w.epoch,epoch)
  assert.equal(w.sequence,0)
  f.score(w,.01)
  f.block()
  assert.equal(f.stats().pendingWindows,0)
 }
 assert.equal(f.of('vad.reset').length,128)
 assert.equal(f.of('vad.fallback').length,0)
 f.events.length=0
 // Ten minutes of silence, keeping only one callback's event history.
 for(let i=0;i<600*sampleRate/512;i++) {
  f.block(0,512)
  f.score(f.last('vad.window'),.01)
  assert.equal(f.work.neural.pending.length,1)
  assert(f.events.every(e=>e.kind==='vad.window' || e.kind==='level'))
  f.events.length=0
 }
 const s = f.stats()
 assert.equal(s.preRollSamples,3200)
 assert.equal(s.effectiveMode,'neural')
 assert.equal(s.rejectedScores+s.droppedWindows,0)
 assert.equal(s.turn,1)
 console.log('PASS: delayed initialization, 128 microphone reconnects and 600 simulated idle seconds')
}

function loadingTimeout() {
 const f = fixture()
 f.send({kind:'vad.config',mode:'neural'})
 f.run(750,null)
 assert.equal(f.stats().fallbackReason,'init-timeout','worker init deadline while input is absent')
 f.run(5,student)
 assert.equal(f.of('speech_start').length,1)
}

function stalledInference() {
 const f = neuralFixture()
 f.block(.1,512)
 f.run(125,null)
 assert.equal(f.stats().pendingWindows,0,'unanswered windows during microphone loss')
 assert.equal(f.stats().effectiveMode,'adaptive')
 f.run(5,student)
 assert.equal(f.last('speech_start').detectionDelaySamples,640)
}

// Keep only the energy evidence newer than a contradictory neural decision.
function fallbackEvidence() {
 const f = neuralFixture()
 function contradict(talking) {
  const level = talking ? 0 : .1
  for(let i=0;i<12;i++) {
   f.block(level,512)
   f.score(f.last('vad.window'),talking ? .95 : .01)
  }
  const boundary = currentFrame
  f.block(level,128)
  f.send({kind:'vad.error',epoch:f.last('vad.init').epoch,code:'inference'})
  f.block(level,128)
  assert.equal(f.work.talking,talking,'stale energy at fallback')
  assert.equal(f.stats().effectiveMode,'adaptive')
  return boundary
 }
 const start = contradict(false)
 f.run(3,.1)
 assert.equal(f.last('speech_start').candidateOnsetFrame,start)
 assert.equal(f.last('speech_start').missingCandidateSamples,0)
 f.send({kind:'vad.config',mode:'neural'})
 f.ready()
 const quiet = contradict(true)
 f.run(28)
 assert.equal(f.last('speech_end').decisionFrame,quiet+3840)
}

function echoTrials(enabled) {
 const audio = tutor(16000)
 const falseStarts = [], misses = [], latencies = []
 function trial(name,leak,voice,blocks=12,threshold) {
  const f = fixture()
  begin(f)
  f.send({kind:'vad.config',mode:'fixed',threshold,echoGuard:enabled})
  reply(f,audio)
  const start = currentFrame
  const ref = t => (audio[t] || 0)/32768
  const random = noise(253)
  // Both sources enter together for positives so a previous cut cannot mask a miss.
  // A detection in a mixture does not identify which source caused it.
  const onset = 32*blockSize
  const input = frame => {
   const t = frame-start
   if (t<onset && voice) return 0
   return leak(t,ref,random) + (voice ? voice(t-onset) : 0)
  }
  f.run(voice ? 32+blocks : 100,input)
  const event = f.of('speech_start')[1]
  if (!voice) {
   if (event) falseStarts.push(name)
  } else if (!event) misses.push(name)
  else latencies.push((event.acceptedOnsetFrame-start-onset)/16)
  if (event) {
   assert.equal(f.of('playback.cut').length,1)
   assert.equal(f.last('playback.cut').frame,event.frame)
  }
  return Boolean(event)
 }
 const echo = (delay,gain) => (t,ref)=>gain*ref(t-delay)
 for(const delay of [128,320,643,1280,1920,2400,3200]) {
  for(const gain of [.08,.23,.5]) trial('echo-'+delay+'-'+gain,echo(delay,gain))
 }
 trial('changing',(t,ref)=>.22*ref(t-(t<4800?512:961)))
 trial('reverb',(t,ref)=>.25*ref(t-512)+.14*ref(t-912)+.09*ref(t-1037))
 trial('tail',(t,ref)=>t<4000 ? 0 : .55*Math.exp(-(t-4000)/4500)*ref(t-3000))
 trial('fan',(t,ref,random)=>.015*Math.sin(t*.047)+.007*random())
 trial('impulse',t=>t===904 ? 1 : 0)
 trial('keys',(t,ref,random)=>.6*random()*Math.exp(-(t%1440)/48))
 const none = ()=>0
 for(const scale of [.4,1,2]) {
  for(const [label,leak] of [['clean',none],['mixed',echo(640,.25)],['moving',(t,ref)=>.24*ref(t-(t<4608?512:1024))]]) {
   trial(label+'-'+scale,leak,t=>scale*student(t))
  }
 }
 trial('24ms',none,student,3)
 trial('40ms',none,student,5)
 trial('48ms',echo(640,.25),student,6)
 trial('quiet-alone',none,t=>.075*student(t),10,.004)
 const quiet = trial('quiet-mixed',echo(640,.24),t=>.075*student(t),10,.004)
 console.log('Synthetic guard',enabled,'false starts',falseStarts.length,'misses',misses,
             'hits',latencies.length,'delay range ms',Math.min(...latencies),Math.max(...latencies))
 assert(quiet,'independent residual above manual onset threshold')
 assert.deepEqual(misses,['24ms'])
 if (enabled) assert(falseStarts.every(name=>['echo-3200-0.23','echo-3200-0.5','reverb','tail'].includes(name)))
 return falseStarts.length
}

function quietBackground() {
 for(const mode of ['adaptive','fixed','neural']) {
  const f = fixture()
  begin(f)
  f.send({kind:'vad.config',mode})
  if(mode==='neural') f.ready()
  reply(f,tutor(4096))
  const ref = f.work.reference
  const probe = ref.bestLag
  let searches = 0
  ref.bestLag = function(...args) {
   searches++
   return probe.apply(this,args)
  }
  const random = noise(531)
  f.run(4,()=>.015*random())
  assert.equal(searches>0,mode==='neural')
  const previous = searches
  f.block(student)
  assert(searches>previous)
  assert.equal(f.stats().renderedSamples,5*blockSize)
 }
}

function longSession() {
 const f = fixture()
 const w = f.work
 const reference = w.reference.samples
 const start = currentFrame
 function step(high) {
  f.block(high ? .15 : 0,512)
  f.score(f.last('vad.window'), high ? .99 : .01)
  assert.equal(w.neural.pending.length,1)
  assert.equal(w.reference.samples,reference)
  assert.equal(reference.length,4096)
 }
 f.send({kind:'vad.config',mode:'neural'})
 for(let n=0;n<32;n++) {
  f.ready(n===0?'vad.init':'vad.reset')
  step(true)
  step(true)
  for(let turn=1;turn<=64;turn++) {
   step(false)
   assert.equal(f.last('speech_start').turn,turn)
   assert.equal(w.entries,0)
   assert.equal(w.clauses.size,0)
   assert.equal(w.head,null)
   assert.equal(w.audibleClause,null)
   assert.equal(w.renderedSamples,0)
   assert.equal(w.queueSamples,0)
   for(let i=0;i<8;i++) step(false)
   assert.equal(f.last('speech_end').turn,turn)
   assert.equal(f.of('playback.cut').length,turn===1?0:1)
   const value = 1000+n*64+turn
   for (let clause=1;clause<=4;clause++) {
    f.send({kind:'pcm',turn,clause,audio:new Int16Array(4096).fill(value),end:true})
   }
   reply(f,Int16Array.of(-999),turn-1)
   for(let i=0;i<24;i++) step(false)
   step(true)
   step(true)
   assert.equal(f.of('first').length,1)
   assert.equal(f.of('playback.complete').length,3)
   assert.equal(f.of('playback.start').length,4)
   assert.equal(w.renderedSamples,26*512)
   assert.equal(w.queueSamples,6*512)
   assert.equal(w.rejectedPackets,turn)
   assert.equal(w.underruns,0)
   assert.equal(w.clauses.size,4)
   assert.equal(w.entries,1)
   assert(f.events.length<128)
   f.events.length=0
  }
  f.bind('long-'+n)
  assert.equal(w.turn,0)
  assert.equal(w.rejectedPackets,0)
  assert.equal(w.neural.pending.length,0)
  assert.equal(w.clauses.size,0)
  assert.equal(w.tail,null)
  assert.equal(w.lastStream,null)
  assert.equal(w.preCount,0)
  assert(reference.every(v=>v===0))
 }
 console.log('PASS: 2,048 turns, 8,192 clauses, 32 resets, simulated seconds',(currentFrame-start)/sampleRate)
}

function saturation() {
 const f=fixture()
 begin(f)
 for(let i=0;i<8192;i++) f.send({kind:'pcm',turn:1,clause:i,audio:Int16Array.of(123)})
 reply(f,Int16Array.of(654))
 f.send({kind:'pcm',turn:1,clause:8192,audio:Int16Array.of(999)})
 assert.equal(f.of('playback.overflow').length,2)
 assert.equal(f.work.clauses.size,8192)
 assert.equal(f.work.entries,8192)
 assert.equal(f.stats().queueSamples,8192)
 f.block(.1,640)
 assert.equal(f.work.entries,0)
 assert.equal(f.work.clauses.size,0)
 assert.equal(f.stats().queueSamples,0)
}

// Time process() only. Allocate like a message receiver but never retain an
// event log. JS structured cloning approximates a port, excluding scheduling.
function benchmark(name) {
 const f = name==='neural' ? neuralFixture() : fixture()
 const playing = name!=='idle' && name!=='neural'
 if (playing) begin(f)
 let window
 f.work.port.postMessage = (data,transfer) => {
  const copy = structuredClone(data,{transfer})
  if (copy.kind==='vad.window') window=copy
 }
 const x = new Float32Array(blockSize), y = new Float32Array(blockSize)
 const inputs = [[x]], outputs = [[y]]
 const audio = tutor(8192), random = noise(730)
 const burst = audio.slice(0,128)
 const silence = new Float32Array(3840)
 const confirmation = new Float32Array(512).fill(.12)
 function prepare(input) {
  f.work.process([[input]],[[new Float32Array(input.length)]])
  currentFrame += input.length
 }
 const times = new Float64Array(5000)
 let position = 0
 for(let iter=-1000;iter<times.length;iter++) {
  if (f.work.talking) {
   prepare(silence)
   position = 0
  }
  if (name==='invalidate') {
   for(let i=0;i<64;i++) reply(f,burst,f.work.turn)
   prepare(confirmation)
   x.fill(.12)
  } else {
   if (playing && !f.work.queueSamples) reply(f,audio,f.work.turn)
   if (name==='double' && !position) {
    prepare(silence.subarray(0,512))
    position = 512
   }
   for(let i=0;i<x.length;i++) {
    const t = position+i
    const echo = t<512 ? 0 : .24*audio[(t-512)%audio.length]/32768
    if (name==='double') x[i]=echo+student(t)
    else if (name==='match') x[i]=echo
    else if (name==='miss') x[i]=.02*random()
    else x[i]=0
   }
   position += x.length
  }
  y.fill(0)
  const start = performance.now()
  f.work.process(inputs,outputs)
  const elapsed = performance.now()-start
  if (iter>=0) times[iter]=elapsed*1000
  currentFrame += x.length
  if (window) {
   f.score(window,.01)
   window=null
  }
  if (name==='invalidate') assert(f.work.talking && !f.work.entries)
 }
 if (name==='double') assert(f.work.turn>100)
 if (name==='match') assert(f.work.reference.matches>=5900)
 if (name==='neural') assert.equal(f.work.neural.stats().effectiveMode,'neural')
 times.sort()
 const percentiles = [50,95,99,100].map(p=>times[Math.ceil(times.length*p/100)-1].toFixed(2))
 return [...percentiles,times.filter(t=>t>=blockSize*1e6/sampleRate).length]
}

randomized()
delayedScores()
failures()
rapidNeuralTurns()
backingStore()
microphoneCycles()
loadingTimeout()
stalledInference()
fallbackEvidence()
saturation()
quietBackground()
longSession()
const off = echoTrials(false)
assert(echoTrials(true)<off)
console.log('Node callback microseconds (16 kHz, 128 frames): median p95 p99 max, >=8ms count')
for(const name of ['idle','playback','match','miss','double','neural','invalidate']) {
 console.log(name,...benchmark(name))
}
