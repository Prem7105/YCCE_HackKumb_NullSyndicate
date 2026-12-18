// One worklet owns both VAD and the playback queue.
class Duplex extends AudioWorkletProcessor {
 constructor() {
  super()
  this.session = null
  this.threshold = .025
  this.pre = new Array(25)
  this.resetSession()
  this.port.onmessage = ({data}) => this.receive(data)
 }

 resetSession() {
  this.turn = 0
  this.talking = false
  this.high = this.low = 0
  this.pre.fill(null)
  this.preCount = this.preWrite = 0
  this.rejectedPackets = 0
  this.resetPlayback()
 }

 resetPlayback() {
  this.head = this.tail = null
  this.entries = this.queueSamples = this.renderedSamples = 0
  this.firstSample = this.lastNonSilentSample = null
  this.active = this.starved = false
  this.underruns = 0
 }

 receive(d) {
  if (!d) return
  if (d.kind === 'session.init') {
   // Fresh, unique session IDs and an explicit predecessor make retries safe.
   if (typeof d.session === 'string' && d.session.length && d.session !== this.session &&
       d.previousSession === this.session) {
    this.session = d.session
    this.resetSession()
   }
   return
  }
  const packet = d.kind === 'pcm' || (!d.kind && d.audio !== undefined)
  const matches = this.session === null ? d.session === undefined : d.session === this.session
  if (!matches) {
   if (packet) this.rejectedPackets++
   return
  }
  if (packet) {
   if (this.turn === 0 || d.turn !== this.turn || this.talking) {
    this.rejectedPackets++
    return
   }
   this.enqueue(d)
  } else if (d.kind === 'playback.stats') {
   this.emit('playback.stats', this.stats())
  } else if (!d.kind && Number.isFinite(d.threshold) && d.threshold > 0) {
   this.threshold = d.threshold
  }
 }

 enqueue(d) {
  const audio = d.audio
  const end = d.end === true
  if (audio !== undefined && !(audio instanceof Int16Array)) return
  const length = audio?.length || 0
  if (!length && !end) return
  // Bound both PCM duration and the overhead of tiny chunks and markers.
  if (this.entries >= 8192 || this.queueSamples + length > sampleRate * 60) {
   this.emit('playback.overflow', {queueSamples:this.queueSamples, refusedSamples:length})
   return
  }
  const entry = {session:this.session, turn:d.turn, clause:d.clause ?? null,
                 audio, end, offset:0, next:null}
  if (this.tail) this.tail.next = entry
  else this.head = entry
  this.tail = entry
  this.entries++
  this.queueSamples += length
 }

 stats() {
  return {firstSample:this.firstSample, lastNonSilentSample:this.lastNonSilentSample,
          queueSamples:this.queueSamples, renderedSamples:this.renderedSamples,
          rejectedPackets:this.rejectedPackets, underruns:this.underruns, sampleRate}
 }

 emit(kind, extra) {
  this.port.postMessage({kind, session:this.session, turn:this.turn, frame:currentFrame,
                         offset:0, ...extra})
 }

 capture(x) {
  let sum = 0
  const pcm = new Int16Array(x.length)
  for (let i = 0; i < x.length; i++) {
   sum += x[i] * x[i]
   pcm[i] = Math.round(Math.max(-1, Math.min(1, x[i])) * 32767)
  }
  const rms = Math.sqrt(sum / x.length)
  if (currentFrame % 2048 === 0) this.emit('level', {rms})
  if (this.talking) {
   this.emit('mic', {a:pcm})
   this.low = rms < this.threshold * .7 ? this.low + 1 : 0
   if (this.low >= 30) {
    this.emit('speech_end')
    this.talking = false
    this.high = 0
   }
   return false
  }

  this.pre[this.preWrite] = pcm
  this.preWrite = (this.preWrite + 1) % this.pre.length
  this.preCount = Math.min(this.preCount + 1, this.pre.length)
  this.high = rms > this.threshold ? this.high + 1 : 0
  return this.high >= 5
 }

 startSpeech(outputLength) {
  const cut = this.turn > 0
  const interrupted = cut ? {turn:this.turn, ...this.stats(),
                             firstSilentSample:outputLength ? currentFrame : null} : null
  this.resetPlayback()
  this.turn++
  this.talking = true
  this.low = 0
  this.emit('speech_start', {cut, interrupted})
  const oldest = this.preWrite + this.pre.length - this.preCount
  for (let i = 0; i < this.preCount; i++) {
   const slot = (oldest + i) % this.pre.length
   this.emit('mic', {a:this.pre[slot]})
   this.pre[slot] = null
  }
  this.preCount = 0
 }

 render(y) {
  let i = 0
  while (this.head) {
   const entry = this.head
   const length = entry.audio?.length || 0
   if (entry.offset < length) {
    if (i === y.length) break
    const count = Math.min(y.length - i, length - entry.offset)
    const stop = i + count
    this.active = true
    this.starved = false
    for (; i < stop; i++) {
     const value = entry.audio[entry.offset++] / 32768
     y[i] = value
     if (value !== 0) this.lastNonSilentSample = currentFrame + i
     if (this.firstSample === null && Math.abs(value) > .003) {
      this.firstSample = currentFrame + i
      this.emit('first', {offset:i, clause:entry.clause})
     }
    }
    this.renderedSamples += count
    this.queueSamples -= count
    if (entry.offset < length) break
   }
   if (entry.end) this.active = false
   this.head = entry.next
   this.entries--
   if (!this.head) this.tail = null
  }
  if (i < y.length && this.active && !this.starved) {
   this.starved = true
   this.underruns++
  }
 }

 process(inputs, outputs) {
  const x = inputs[0]?.[0], y = outputs[0]?.[0]
  if (x?.length && this.capture(x)) {
   this.startSpeech(y?.length)
   return true // Web Audio zeroes the output before each process callback.
  }
  if (y) this.render(y)
  return true
 }
}
registerProcessor('duplex', Duplex)
