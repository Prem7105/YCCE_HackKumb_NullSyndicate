// Decisions use microphone samples. Only Duplex changes the speech lifecycle.
class EnergyDetector {
 constructor() {
  this.mode = 'adaptive'
  this.threshold = .025
  this.onsetMs = 40
  this.silenceMs = 240
  this.reset()
 }

 reset() {
  this.noiseFloor = .008
  this.rms = 0
  this.clearEvidence()
 }

 clearEvidence() {
  this.candidateFrame = null
  this.high = this.low = this.idle = 0
 }

 configure({mode = this.mode, threshold = this.threshold,
            onsetMs = this.onsetMs, silenceMs = this.silenceMs}) {
  if (!['fixed','adaptive'].includes(mode) || !Number.isFinite(threshold) ||
      threshold <= 0 || threshold > 1 || !Number.isFinite(onsetMs) ||
      onsetMs < 32 || onsetMs > 96 || !Number.isFinite(silenceMs) ||
      silenceMs < 180 || silenceMs > 320) return
  if (this.mode === mode && this.threshold === threshold &&
      this.onsetMs === onsetMs && this.silenceMs === silenceMs) return
  Object.assign(this, {mode, threshold, onsetMs, silenceMs})
  this.clearEvidence()
 }

 get onsetThreshold() {
  if (this.mode === 'fixed') return this.threshold
  const gain = Math.max(.5, Math.min(2, this.noiseFloor / .008))
  return Math.min(1, this.threshold * gain)
 }

 decide(rms, count, talking, playback) {
  this.rms = rms
  const onset = this.onsetThreshold, release = onset * .7
  if (talking) {
   this.low = rms < release ? this.low + count : 0
   return this.low >= Math.ceil(sampleRate * this.silenceMs / 1000) ? 'end' : null
  }
  if (rms > onset) {
   if (!this.high) this.candidateFrame = currentFrame
   this.high += count
   this.idle = 0
   return this.high >= Math.ceil(sampleRate * this.onsetMs / 1000) ? 'start' : null
  }
  this.high = 0
  this.candidateFrame = null
  if (playback || rms >= release) this.idle = 0
  else {
   this.idle = Math.min(sampleRate, this.idle + count)
   if (this.mode === 'adaptive' && this.idle >= sampleRate * .12) {
    const weight = -Math.expm1(-count / sampleRate) // one-second time constant
    this.noiseFloor += weight * (Math.min(rms, .048) - this.noiseFloor)
   }
  }
  return null
 }
}

function writePCM(input, dest, offset) {
 for (let i = 0; i < input.length; i++) {
  const value = input[i]
  dest[offset++] = Math.max(-32768, Math.min(32767, Math.round(value * (value < 0 ? 32768 : 32767))))
  if (offset === dest.length) offset = 0
 }
 return offset
}

class Duplex extends AudioWorkletProcessor {
 constructor() {
  super()
  this.session = null
  this.detector = new EnergyDetector()
  this.pre = new Int16Array(Math.max(1, Math.round(sampleRate * .2)))
  this.resetSession()
  this.port.onmessage = ({data}) => this.receive(data)
 }

 resetSession() {
  this.turn = 0
  this.talking = false
  this.detector.reset()
  this.lastOnset = null
  this.inputEnd = null
  this.levelSamples = 0
  this.preCount = this.preWrite = 0
  this.rejectedPackets = 0
  this.resetPlayback()
 }

 resetPlayback() {
  this.head = this.tail = null
  this.clauses = new Map()
  this.audibleClause = this.lastStream = null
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
   const v = this.detector
   this.emit('playback.stats', {...this.stats(), mode:v.mode, rms:v.rms, noiseFloor:v.noiseFloor,
             onsetThreshold:v.onsetThreshold, releaseThreshold:v.onsetThreshold * .7,
             onsetMs:v.onsetMs, silenceMs:v.silenceMs, preRollSamples:this.preCount,
             candidateOnsetFrame:v.candidateFrame, lastOnset:this.lastOnset})
  } else if (d.kind === 'vad.config') {
   this.detector.configure(d)
  } else if (!d.kind && d.threshold !== undefined) {
   this.detector.configure({threshold:d.threshold})
  }
 }

 enqueue(d) {
  const audio = d.audio
  const end = d.end === true
  if ((audio !== undefined && !(audio instanceof Int16Array)) ||
      (d.end !== undefined && typeof d.end !== 'boolean')) return
  if (d.clause !== undefined && (this.session === null ||
      !Number.isSafeInteger(d.clause) || d.clause < 0)) return
  const length = audio?.length || 0
  if (!length && !end) return
  let state = null
  if (d.clause !== undefined) {
   state = this.clauses.get(d.clause)
   if (state?.closed) {
    this.rejectedPackets++
    return
   }
   if (!state) {
    // Keep closed IDs as tombstones until turn invalidation. Never evict and reopen one.
    if (this.clauses.size >= 8192) {
     this.emit('playback.overflow', {clause:d.clause, refusedSamples:length, queueSamples:this.queueSamples})
     return
    }
    state = {id:d.clause, started:false, closed:false, truncated:false,
             pending:0, lastFrame:0, lastOffset:0}
    this.clauses.set(d.clause, state)
   }
   if (end) state.closed = true
   if (!length) {
    if (state.pending === 0) this.finishClause(state)
    return
   }
  }
  // Bound both PCM duration and the overhead of tiny chunks and markers.
  if (this.entries >= 8192 || this.queueSamples + length > sampleRate * 60) {
   if (state) {
    state.closed = state.truncated = true
    if (state.pending === 0) this.finishClause(state)
   }
   this.emit('playback.overflow', {clause:d.clause, queueSamples:this.queueSamples, refusedSamples:length})
   return
  }
  if (state) state.pending += length
  const entry = {session:this.session, turn:d.turn, clause:d.clause ?? null,
                 state, audio, end, offset:0, next:null}
  if (this.tail) this.tail.next = entry
  else this.head = entry
  this.tail = entry
  this.entries++
  this.queueSamples += length
 }

 finishClause(state) {
  if (state === this.lastStream) this.active = false
  if (this.audibleClause === state) this.audibleClause = null
  if (state.started && !state.truncated) {
   this.emit('playback.complete', {clause:state.id, frame:state.lastFrame, offset:state.lastOffset})
  }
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

 capture(x, outputLength) {
  if (this.inputEnd !== null && this.inputEnd !== currentFrame) {
   this.detector.clearEvidence()
   this.preCount = 0
  }
  this.inputEnd = currentFrame + x.length
  let sum = 0
  for (let i = 0; i < x.length; i++) sum += x[i] * x[i]
  const rms = Math.sqrt(sum / x.length)
  this.levelSamples += x.length
  const levelPeriod = Math.max(1, Math.round(sampleRate * .128))
  if (this.levelSamples >= levelPeriod) {
   this.levelSamples %= levelPeriod
   this.emit('level', {rms})
  }
  const playback = this.queueSamples > 0 || (this.lastNonSilentSample !== null &&
                   currentFrame - this.lastNonSilentSample < sampleRate * .15)
  const decision = this.detector.decide(rms, x.length, this.talking, playback)
  if (this.talking) {
   const pcm = new Int16Array(x.length)
   writePCM(x, pcm, 0)
   this.emit('mic', {a:pcm})
  } else if (decision !== 'start') {
   this.preWrite = writePCM(x, this.pre, this.preWrite)
   this.preCount = Math.min(this.preCount + x.length, this.pre.length)
  }
  return this.applyDecision(decision, this.detector.candidateFrame, x, outputLength)
 }

 applyDecision(decision, candidateFrame, input, outputLength) {
  if (decision === 'start' && !this.talking) {
   this.startSpeech(outputLength, candidateFrame, input)
   return true
  }
  if (decision === 'end' && this.talking) {
   this.emit('speech_end', {decisionFrame:this.inputEnd})
   this.talking = false
   this.detector.clearEvidence()
  }
  return false
 }

 startSpeech(outputLength, candidateOnsetFrame, input) {
  const cut = this.turn > 0
  const interrupted = cut ? {turn:this.turn, ...this.stats(),
                             firstSilentSample:outputLength ? currentFrame : null} : null
  const audible = this.audibleClause
  this.resetPlayback()
  if (audible) this.emit('playback.cut', {clause:audible.id})
  this.turn++
  this.talking = true
  // Keep the candidate's first syllable even if a large triggering block spans
  // the history window. Samples beyond that window belong to live speech.
  const preceding = Math.min(this.preCount, Math.max(this.pre.length - input.length,
                                                      currentFrame - candidateOnsetFrame))
  const total = preceding + input.length
  this.lastOnset = {candidateOnsetFrame, acceptedOnsetFrame:this.inputEnd,
                    detectionDelaySamples:this.inputEnd - candidateOnsetFrame,
                    preRollSamples:Math.min(this.pre.length, total)}
  this.detector.clearEvidence()
  this.emit('speech_start', {cut, interrupted, ...this.lastOnset})
  const oldest = this.preWrite + this.pre.length - preceding
  const start = oldest % this.pre.length
  const first = Math.min(preceding, this.pre.length - start)
  const history = new Int16Array(total)
  history.set(this.pre.subarray(start, start + first))
  history.set(this.pre.subarray(0, preceding - first), first)
  writePCM(input, history, preceding)
  this.emit('mic', {a:history})
  this.preCount = 0
 }

 render(y) {
  let i = 0
  while (this.head) {
   const entry = this.head
   const state = entry.state
   const length = entry.audio?.length || 0
   if (entry.offset < length) {
    if (i === y.length) break
    const count = Math.min(y.length - i, length - entry.offset)
    const stop = i + count
    this.active = true
    this.starved = false
    this.lastStream = state
    for (; i < stop; i++) {
     const value = entry.audio[entry.offset++] / 32768
     y[i] = value
     if (value !== 0) this.lastNonSilentSample = currentFrame + i
     if ((this.firstSample === null || this.audibleClause !== state) && Math.abs(value) > .003) {
      if (this.firstSample === null) {
       this.firstSample = currentFrame + i
       this.emit('first', {offset:i, clause:entry.clause})
      }
      this.audibleClause = state
      if (state && !state.started) {
       state.started = true
       this.emit('playback.start', {clause:state.id, offset:i})
      }
     }
    }
    this.renderedSamples += count
    this.queueSamples -= count
    if (state) {
     state.pending -= count
     state.lastFrame = currentFrame
     state.lastOffset = stop - 1
     if (state.closed && state.pending === 0) this.finishClause(state)
    }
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
  if (x?.length && this.capture(x, y?.length)) return true
  if (y) this.render(y)
  return true
 }
}
registerProcessor('duplex', Duplex)
