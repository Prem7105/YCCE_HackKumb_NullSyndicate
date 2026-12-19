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
  this.impulses = 0
  this.broadbandBlocks = 0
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
      this.onsetMs === onsetMs && this.silenceMs === silenceMs) return true
  Object.assign(this, {mode, threshold, onsetMs, silenceMs})
  this.clearEvidence()
  return true
 }

 get onsetThreshold() {
  if (this.mode === 'fixed') return this.threshold
  const gain = Math.max(.5, Math.min(2, this.noiseFloor / .008))
  return Math.min(1, this.threshold * gain)
 }

 decide(rms, count, talking, playback, matched, peakPower, onset, adjacent) {
  this.rms = rms
  const release = onset * .7
  if (talking) {
   this.low = rms < release ? this.low + count : 0
   return this.low >= Math.ceil(sampleRate * this.silenceMs / 1000) ? 'end' : null
  }
  // An isolated peak can exceed the RMS threshold for an entire long quantum.
  const impulse = count >= 32 && rms > onset && peakPower > rms*rms*count*.8
  if (impulse) this.impulses++
  // A loud broadband burst can span many quanta without a single dominant
  // peak. Only gate adaptive onset, never fixed mode, release or neural scores.
  const broadband = this.mode === 'adaptive' && count >= 64 && rms > onset &&
                    Math.abs(adjacent) < .2*rms*rms*count
  if (broadband) this.broadbandBlocks = increment(this.broadbandBlocks)
  if (rms > onset && !matched && !impulse && !broadband) {
   if (!this.high) this.candidateFrame = currentFrame
   this.high += count
   this.idle = 0
   return this.high >= Math.ceil(sampleRate * this.onsetMs / 1000) ? 'start' : null
  }
  this.high = 0
  this.candidateFrame = null
  if (playback || rms >= onset || (this.mode === 'fixed' && rms >= release)) this.idle = 0
  else {
   this.idle = Math.min(sampleRate, this.idle + count)
   if (this.mode === 'adaptive' && this.idle >= sampleRate * .12) {
    // Follow a gradual rise before the room level crosses the onset gate.
    const seconds = rms > this.noiseFloor ? .35 : 1
    const weight = -Math.expm1(-count / (sampleRate*seconds))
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

// Browser AEC remains primary. Look only for a strongly attenuated copy of
// previously rendered PCM, with very little independent microphone energy.
class PlaybackReference {
 constructor() {
  this.maxDelay = Math.round(sampleRate * .5)
  // Rendered values come from PCM16. Pack two per 32-bit word so a 500 ms
  // path fits the same 16 KiB reference budget at 16 kHz, without decimation.
  this.samples = new Uint32Array(2 ** Math.ceil(Math.log2(this.maxDelay + 1) - 1))
  this.pcm = new Int16Array(this.samples.buffer)
  this.mask = this.pcm.length - 1
  this.enabled = true
  this.reset()
 }

 reset() {
  this.samples.fill(0)
  this.lastAudible = this.delay = null
  this.rms = this.matches = 0
  this.audible = false
  this.clearFit('no-reference')
 }

 clearFit(reason) {
  this.bestDelay = this.correlation = this.residualRms = this.referenceRms = null
  this.reason = reason
 }

 record(output) {
  let sum = 0, last = -1
  for (let i=0; i<output.length; i++) {
   const value = output[i]
   this.pcm[(currentFrame+i) & this.mask] = value*32768
   sum += value*value
   if (Math.abs(value) > .003) last = i
  }
  this.rms = Math.sqrt(sum / output.length)
  this.audible = last >= 0
  if (this.audible) this.lastAudible = currentFrame + last
 }

 recent() {
  return this.lastAudible !== null && currentFrame - this.lastAudible <= this.maxDelay
 }

 diagnostics(micRms, energy, neuralOn, windowEcho = null) {
  return {micRms, outputRms:this.rms, referenceRms:this.referenceRms,
          delaySamples:this.bestDelay, correlation:this.correlation, residualRms:this.residualRms,
          echoReason:this.reason, windowEcho, playbackTail:!this.audible && this.recent(),
          noiseFloor:energy.noiseFloor, onsetThreshold:energy.onsetThreshold, neuralOn}
 }

 // Probe 16 points per lag on a coarse grid, then refine within one grid step.
 bestLag(x, first, last, step) {
  const stride = Math.floor(x.length/16)
  let best = 0, lag = null
  for (let delay=first; delay<=last; delay+=step) {
   let dot = 0, power = 0
   for (let i=0; i<16*stride; i+=stride) {
    const ref = this.pcm[(currentFrame-delay+i) & this.mask]/32768
    dot += x[i]*ref
    power += ref*ref
   }
   if (power > .001 && dot*dot > best*power) {
    best = dot*dot/power
    lag = delay
   }
  }
  return lag
 }

 matchesLag(x, energy, delay, onset) {
  let dot = 0, power = 0, sum = 0
  for (let i=0; i<x.length; i++) {
   const ref = this.pcm[(currentFrame-delay+i) & this.mask]/32768
   dot += ref*x[i]
   power += ref*ref
   sum += ref
  }
  // Require variation, plausible attenuation and a small residual. Even a
  // highly correlated mixture can contain a quiet independent speaker.
  if (!power || !energy) return false
  const residual = Math.max(0, energy - dot*dot/power)
  this.bestDelay = delay
  this.referenceRms = Math.sqrt(power/x.length)
  this.correlation = Math.max(-1, Math.min(1, dot/Math.sqrt(energy*power)))
  this.residualRms = Math.sqrt(residual/x.length)
  if (sum*sum > .8*power*x.length || Math.abs(dot) > .65*power) {
   this.reason = 'implausible-fit'
   return false
  }
  this.reason = 'independent-energy'
  // Never classify residual energy above the configured onset as leakage.
  return residual < .1*energy && residual < Math.min(.008,onset)**2*x.length
 }

 likelyLeakage(x, energy, onset, search) {
  const min = Math.max(x.length, Math.round(sampleRate*.008))
  this.clearFit(!this.enabled ? 'disabled' : !this.recent() ? 'no-reference' : 'no-fit')
  if (this.reason !== 'no-fit' || x.length < 32 || min > this.maxDelay) return false
  if (this.delay === null || this.delay < min || !this.matchesLag(x, energy, this.delay, onset)) {
   // A quiet syllable can still match an established path. Require more
   // signal only when searching for a new delay.
   if (!search || energy < .003**2*x.length) return false
   const step = Math.ceil(sampleRate/4000)
   const coarse = this.bestLag(x, min, this.maxDelay, step)
   if (coarse === null) return false
   const lag = this.bestLag(x, Math.max(min,coarse-step), Math.min(this.maxDelay,coarse+step), 1)
   if (lag === null || !this.matchesLag(x, energy, lag, onset)) return false
   this.delay = lag
  }
  this.reason = 'matched'
  this.matches = increment(this.matches)
  return true
 }
}

// Three 32 ms windows of evidence plus at most 96 ms of worker lag fit the pre-roll.
const WINDOW_SAMPLES = 512
const MAX_SCORE_AGE = 3 * WINDOW_SAMPLES
const MAX_PENDING = 4
const increment = count => Math.min(Number.MAX_SAFE_INTEGER, count+1)
const duration = ms => Number.isFinite(ms) && ms >= 0 ? ms : null

// The render thread only assembles windows and consumes validated worker results.
class NeuralDetector {
 constructor(emit) {
  this.emit = emit
  this.requested = 'adaptive'
  this.epoch = 0
  this.on = .60
  this.off = .35
 }

 resetSession() {
  this.metrics = {maxPendingWindows:0, timeoutCount:0, retryCount:0, resetCount:0,
                  lastResetReason:null, staleScores:0, lastFailureReason:null,
                  lastFailureAgeSamples:null, lastFailurePending:0, timeoutDuringGap:null}
  this.retryPending = false
  this.restart('vad.reset','session')
 }

 restart(kind, reason) {
  this.epoch++
  this.phase = 'off'
  this.reason = null
  this.pending = []
  this.partial = new Float32Array(WINDOW_SAMPLES)
  this.used = this.sequence = 0
  this.matchedSamples = 0
  this.unmatchedPeak = 0
  this.slowScores = 0
  this.probability = this.inferenceMs = this.scoreEnd = null
  this.workerInitMs = this.initRoundTripSamples = null
  this.workerQueueMs = this.scoreDeliveryAgeSamples = null
  this.dropped = this.rejected = 0
  this.after = 0
  this.clearEvidence()
  if (this.requested !== 'neural') return
  if (kind === 'vad.reset') {
   this.metrics.resetCount = increment(this.metrics.resetCount)
   this.metrics.lastResetReason = reason
  } else if (this.retryPending) {
   this.metrics.retryCount = increment(this.metrics.retryCount)
   this.retryPending = false
  }
  this.phase = 'loading'
  this.initFrame = currentFrame
  if (sampleRate !== 16000) this.fail('unsupported-rate')
  else this.emit(kind, {epoch:this.epoch})
 }

 clearEvidence() {
  this.candidate = this.evidenceEnd = null
  this.evidence = null
  this.high = this.low = 0
 }

 discardInput(reason) {
  // Submitted windows leave recurrent state in the worker. A local partial
  // window alone can be overwritten without leaving neural mode for warmup.
  if (this.phase !== 'ready') return
  if (this.sequence) this.restart('vad.reset',reason)
  else this.used = this.matchedSamples = this.unmatchedPeak = 0
 }

 fail(reason) {
  if (this.phase === 'failed') return
  const m = this.metrics
  if (reason === 'init-timeout' || reason === 'score-timeout') m.timeoutCount = increment(m.timeoutCount)
  m.lastFailureReason = reason
  m.lastFailurePending = this.pending.length
  m.lastFailureAgeSamples = this.pending.length ? currentFrame-this.pending[0].endFrame : null
  this.retryPending = true
  this.phase = 'failed'
  this.reason = reason
  this.dropped += this.pending.length
  this.pending.length = 0
  this.used = 0
  this.clearEvidence()
  this.emit('vad.stop', {epoch:this.epoch})
  this.emit('vad.fallback', {epoch:this.epoch, reason})
 }

 configure(mode, on, off) {
  if (on !== this.on || off !== this.off) this.clearEvidence()
  this.on = on
  this.off = off
  if (mode === this.requested) return
  if (this.requested === 'neural') this.emit('vad.stop', {epoch:this.epoch})
  this.requested = mode
  this.restart('vad.init')
 }

 rejectStale() {
  this.rejected = increment(this.rejected)
  this.metrics.staleScores = increment(this.metrics.staleScores)
 }

 receive(d, talking, energy) {
  if (d.epoch !== this.epoch || this.requested !== 'neural') {
   if (d.kind === 'vad.score') this.rejectStale()
   return
  }
  if (d.kind === 'vad.ready' && this.phase === 'loading') {
   this.workerInitMs = duration(d.workerInitMs)
   this.initRoundTripSamples = currentFrame-this.initFrame
   this.phase = 'ready'
   return
  }
  if (d.kind === 'vad.error' && (this.phase === 'loading' || this.phase === 'ready')) {
   if (typeof d.code === 'string' && d.code.length) {
    const known = ['initialization','inference','backlog','discontinuity','bridge_error']
    this.fail(known.includes(d.code) ? d.code : 'worker-error')
   }
   return
  }
  if (d.kind !== 'vad.score') return
  const w = this.pending.find(item => !item.score)
  if (this.phase !== 'ready' || !w || d.sequence !== w.sequence ||
      d.startFrame !== w.endFrame-WINDOW_SAMPLES || d.endFrame !== w.endFrame ||
      !Number.isFinite(d.probability) || d.probability < 0 || d.probability > 1 ||
      !Number.isFinite(d.inferenceMs) || d.inferenceMs < 0) {
   this.rejected = increment(this.rejected)
   return
  }
  if (currentFrame - d.endFrame > MAX_SCORE_AGE) {
   this.rejectStale()
   this.fail('late-score')
   return
  }
  const age = currentFrame-d.endFrame
  w.score = {probability:d.probability, inferenceMs:d.inferenceMs,
             workerQueueMs:duration(d.workerQueueMs), deliveryAge:age}
  // A worker error can clear pending scores before the next render. Exclude
  // contradicted energy now, keeping only evidence newer than this window.
  if (d.startFrame < this.after) return
  if (talking) {
   if (d.probability > this.off) energy.low = Math.min(energy.low, age)
  } else if ((d.probability < this.on || w.matched) && energy.high > age) {
   energy.high = age
   energy.candidateFrame = age ? w.endFrame : null
  }
 }

 checkTimeout(inputGap) {
  if (this.phase === 'loading' && currentFrame-this.initFrame >= sampleRate*5) this.fail('init-timeout')
  // A timely reply waiting for capture cannot be used across a gap. Retire
  // answered windows only. Outstanding requests still have their deadline.
  if (inputGap) {
   while (this.pending[0]?.score) {
    this.pending.shift()
    this.dropped = increment(this.dropped)
   }
  }
  const oldest = this.pending[0]
  if (oldest && currentFrame-oldest.endFrame > MAX_SCORE_AGE) {
   this.metrics.timeoutDuringGap = inputGap
   if (oldest.score) this.rejectStale()
   this.fail('score-timeout')
  }
 }

 tick(input, talking, energy, matched, rms, ref) {
  if (this.phase !== 'ready') return null
  let decision = null
  while (this.pending.length) {
   const w = this.pending[0]
   const age = currentFrame - w.endFrame
   if (!w.score) break
   this.slowScores = age > 2 * WINDOW_SAMPLES ? this.slowScores + 1 : 0
   if (this.slowScores >= 3) {
    this.fail('persistent-lag')
    return null
   }
   this.pending.shift()
   this.probability = w.score.probability
   this.inferenceMs = w.score.inferenceMs
   this.workerQueueMs = w.score.workerQueueMs
   this.scoreDeliveryAgeSamples = w.score.deliveryAge
   this.scoreEnd = w.endFrame
   if (w.endFrame-WINDOW_SAMPLES < this.after) continue
   if (talking) {
    this.low = this.probability <= this.off ? this.low+WINDOW_SAMPLES : 0
    if (this.low >= sampleRate*energy.silenceMs/1000) decision = 'end'
   } else if (this.probability >= this.on && !w.matched) {
    if (!this.high) this.candidate = w.endFrame-WINDOW_SAMPLES
    this.high += WINDOW_SAMPLES
    if (this.high >= sampleRate*energy.onsetMs/1000) decision = 'start'
   } else {
    this.high = 0
    this.candidate = null
   }
   if (decision) { this.evidenceEnd = w.endFrame; this.evidence = w; break }
  }

  for (let i=0; i<input.length;) {
   const count = Math.min(WINDOW_SAMPLES-this.used, input.length-i)
   this.partial.set(count === input.length ? input : input.subarray(i,i+count), this.used)
   this.used += count
   if (matched) this.matchedSamples += count
   else this.unmatchedPeak = Math.max(this.unmatchedPeak,rms)
   i += count
   if (this.used !== WINDOW_SAMPLES) continue
   if (this.pending.length >= MAX_PENDING) {
    this.dropped++
    this.fail('backlog')
    return null
   }
   const endFrame = currentFrame+i, sequence = this.sequence++
   // Bind evidence to the input window, independent of when its score arrives.
   // A pause inside a matched syllable is not independent speech. Require a
   // verified path in this very window and no substantial unmatched block.
   const echo = this.matchedSamples > 0 && this.unmatchedPeak < Math.min(.003,energy.onsetThreshold)
   this.pending.push({endFrame,sequence,score:null,matched:echo,
                      diagnostics:ref.diagnostics(rms,energy,this.on,echo)})
   this.metrics.maxPendingWindows = Math.max(this.metrics.maxPendingWindows,this.pending.length)
   this.matchedSamples = this.unmatchedPeak = 0
   this.emit('vad.window', {epoch:this.epoch, sequence, startFrame:endFrame-WINDOW_SAMPLES, endFrame,
                            samples:this.partial})
   this.partial = new Float32Array(WINDOW_SAMPLES)
   this.used = 0
  }
  return decision
 }

 stats() {
  return {...this.metrics, workerInitMs:this.workerInitMs, initRoundTripSamples:this.initRoundTripSamples,
          workerQueueMs:this.workerQueueMs, scoreDeliveryAgeSamples:this.scoreDeliveryAgeSamples,
          requestedMode:this.requested, effectiveMode:this.phase === 'ready' ? 'neural' :
          this.requested === 'fixed' ? 'fixed' : 'adaptive', modelReady:this.phase === 'ready',
          probability:this.probability, inferenceMs:this.inferenceMs,
          scoreAgeSamples:this.scoreEnd === null ? null : currentFrame-this.scoreEnd,
          pendingWindows:this.pending.length, droppedWindows:this.dropped, rejectedScores:this.rejected,
          fallbackReason:this.reason, neuralOn:this.on, neuralOff:this.off}
 }
}

class Duplex extends AudioWorkletProcessor {
 constructor() {
  super()
  this.session = null
  this.classroomMode = 'normal'
  this.detector = new EnergyDetector()
  this.reference = new PlaybackReference()
  this.neural = new NeuralDetector((kind, extra) =>
   this.emit(kind, extra, kind === 'vad.window' ? [extra.samples.buffer] : undefined))
  this.pre = new Int16Array(Math.max(1, Math.round(sampleRate * .2)))
  this.resetSession()
  this.port.onmessage = ({data}) => this.receive(data)
 }

 resetSession() {
  // Rebinding this processor must never carry a press into a new session.
  this.classroomSeq = 0
  this.held = false
  this.micOpen = this.classroomMode === 'normal'
  this.turn = 0
  this.talking = false
  this.detector.reset()
  this.reference.reset()
  this.neural.resetSession()
  this.inputDiscontinuities = 0
  this.lastOnset = null
  this.inputEnd = null
  this.levelSamples = 0
  this.preCount = this.preWrite = 0
  this.rejectedPackets = 0
  this.clearQueue()
  this.resetTurnStats()
 }

 clearQueue() {
  this.head = this.tail = null
  this.clauses = new Map()
  this.audibleClause = this.lastStream = null
  this.entries = this.queueSamples = 0
  this.active = this.starved = false
 }

 resetTurnStats() {
  this.cancelled = false
  this.firstQueuedFrame = this.firstRenderFrame = this.leadingSamples = null
  this.firstSample = this.lastNonSilentSample = null
  this.renderedSamples = 0
  this.underruns = 0
 }

 cancelPlayback() {
  if (this.cancelled) return
  const audible = this.audibleClause
  this.cancelled = true
  this.clearQueue()
  if (audible) this.emit('playback.cut', {clause:audible.id})
 }

 classroom(d) {
  if (this.session === null || d.session !== this.session) return
  let status = 'ready'
  if (d.kind === 'classroom.set') {
   const {v, seq, mode, held} = d
   if (v !== 1 || !Number.isSafeInteger(seq) || seq <= this.classroomSeq ||
       (mode !== 'normal' && mode !== 'hold') || typeof held !== 'boolean' ||
       (mode === 'normal' && held)) return
   this.classroomSeq = seq
   if (this.talking && mode !== this.classroomMode) status = 'busy'
   else if (mode !== this.classroomMode || held !== this.held) {
    this.classroomMode = mode
    this.held = held
    this.micOpen = mode === 'normal' || held
    // Port callbacks run between render quanta. Do not wait for more input.
    if (this.talking) this.endSpeech(currentFrame, null)
    else this.clearCapture()
   }
  } else if (d.v !== undefined && d.v !== 1) return
  this.port.postMessage({kind:'classroom.state', session:this.session, v:1,
                         seq:this.classroomSeq, mode:this.classroomMode, held:this.held, status})
 }

 clearCapture() {
  this.preCount = this.preWrite = 0
  this.inputEnd = null
  this.detector.clearEvidence()
  this.neural.discardInput('classroom')
 }

 endSpeech(decisionFrame, neuralEvidenceEnd) {
  this.emit('speech_end', {decisionFrame, neuralEvidenceEnd})
  this.talking = false
  if (this.classroomMode === 'hold') {
   // Natural end consumes this press. Another held:true is not a new edge.
   this.micOpen = false
   this.clearCapture()
  } else this.detector.clearEvidence()
 }

 receive(d) {
  if (!d) return
  if (d.kind === 'classroom.query' || d.kind === 'classroom.set') return this.classroom(d)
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
  if (d.kind === 'text.turn') {
   if (!matches || this.talking || !Number.isSafeInteger(d.turn) || d.turn <= this.turn) return
   this.cancelPlayback()
   this.resetTurnStats()
   this.clearCapture()
   this.turn = d.turn
   return
  }
  if (['vad.ready','vad.error','vad.score'].includes(d.kind)) {
   if (d.session === this.session) this.neural.receive(d, this.talking, this.detector)
   else if (d.kind === 'vad.score') this.neural.rejectStale()
   return
  }
  if (!matches) {
   if (packet) this.rejectedPackets++
   return
  }
  if (d.kind === 'playback.flush') {
   // A barge_in acknowledgement carries the NEW turn. Only provider_failure
   // names the current generation to cancel, and requires a bound session.
   if (this.session !== null && this.turn > 0 && d.turn === this.turn &&
       d.reason === 'provider_failure') this.cancelPlayback()
   return
  }
  if (packet) {
   if (this.turn === 0 || d.turn !== this.turn || this.talking || this.cancelled) {
    this.rejectedPackets++
    return
   }
   this.enqueue(d)
  } else if (d.kind === 'playback.stats') {
   const v = this.detector
   const ref = this.reference
   this.emit('playback.stats', {...this.stats(), mode:v.mode, rms:v.rms, noiseFloor:v.noiseFloor,
             firstQueuedFrame:this.firstQueuedFrame, firstRenderFrame:this.firstRenderFrame,
             leadingSamples:this.leadingSamples,
             classroomMode:this.classroomMode, held:this.held, micOpen:this.micOpen,
             inputDiscontinuities:this.inputDiscontinuities,
             outputRms:ref.rms, playbackActive:ref.audible, playbackTail:!ref.audible && ref.recent(),
             playbackStarved:this.active && this.starved, echoGuard:ref.enabled,
             referenceMatchBlocks:ref.matches, rejectedImpulses:v.impulses,
             rejectedBroadbandBlocks:v.broadbandBlocks,
             diagnostics:ref.diagnostics(v.rms,v,this.neural.phase==='ready' ? this.neural.on : null),
             candidateSamples:this.neural.phase === 'ready' ? this.neural.high : v.high,
             onsetThreshold:v.onsetThreshold, releaseThreshold:v.onsetThreshold * .7,
             onsetMs:v.onsetMs, silenceMs:v.silenceMs, preRollSamples:this.preCount,
             candidateOnsetFrame:this.neural.phase === 'ready' ? this.neural.candidate : v.candidateFrame,
             lastOnset:this.lastOnset, ...this.neural.stats()})
  } else if (d.kind === 'vad.config') {
   const {mode=this.neural.requested, neuralOn=this.neural.on, neuralOff=this.neural.off,
          echoGuard=this.reference.enabled} = d
   if (typeof echoGuard !== 'boolean') return
   if (!['neural','fixed','adaptive'].includes(mode) || !Number.isFinite(neuralOn) ||
       !Number.isFinite(neuralOff) || neuralOff < 0 || neuralOn > 1 || neuralOff >= neuralOn) return
   if (!this.detector.configure({...d,mode:mode === 'fixed' ? 'fixed' : 'adaptive'})) return
   this.reference.enabled = echoGuard
   if (mode !== this.neural.requested) this.detector.clearEvidence()
   this.neural.configure(mode, neuralOn, neuralOff)
   if (d.mode === 'neural' && this.neural.phase === 'failed' && sampleRate === 16000) {
    this.neural.restart('vad.init')
   }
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
  if (length && this.firstQueuedFrame === null) this.firstQueuedFrame = currentFrame
  // Only retain the counted PCM, even when a small view arrived on a large buffer.
  const samples = audio && audio.byteLength !== audio.buffer.byteLength ? new Int16Array(audio) : audio
  const entry = {session:this.session, turn:d.turn, clause:d.clause ?? null,
                 state, audio:samples, end, offset:0, next:null}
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

 emit(kind, extra, transfer) {
  this.port.postMessage({kind, session:this.session, turn:this.turn, frame:currentFrame,
                         offset:0, ...extra}, transfer)
 }

 capture(x, outputLength) {
  let sum = 0, peakPower = 0, adjacent = 0
  for (let i = 0; i < x.length; i++) {
   const power = x[i] * x[i]
   sum += power
   if (i) adjacent += x[i]*x[i-1]
   if (power > peakPower) peakPower = power
  }
  const rms = Math.sqrt(sum / x.length)
  this.levelSamples += x.length
  const levelPeriod = Math.max(1, Math.round(sampleRate * .128))
  if (this.levelSamples >= levelPeriod) {
   this.levelSamples %= levelPeriod
   this.emit('level', {rms})
  }
  // Keep level diagnostics live without feeding closed input to either VAD.
  if (!this.micOpen) {
   this.detector.rms = rms
   this.reference.clearFit('closed')
   return false
  }
  if (this.inputEnd !== null && this.inputEnd !== currentFrame) {
   this.inputDiscontinuities = increment(this.inputDiscontinuities)
   this.detector.clearEvidence()
   this.reference.reset()
   this.neural.discardInput('input-gap')
   this.preCount = 0
  }
  this.inputEnd = currentFrame + x.length
  // Below the energy gate a new lag search cannot change the decision.
  // Still check established paths and search at all levels for neural VAD.
  const onset = this.detector.onsetThreshold
  const search = rms > onset || this.neural.phase === 'ready'
  const matched = !this.talking && this.reference.likelyLeakage(x, sum, onset, search)
  if (this.talking) this.reference.clearFit('talking')
  const neuralDecision = this.neural.tick(x, this.talking, this.detector, matched, rms, this.reference)
  const energyDecision = this.detector.decide(rms, x.length, this.talking,
                                              this.reference.recent(), matched, peakPower, onset, adjacent)
  const neural = this.neural.phase === 'ready'
  const decision = neural ? neuralDecision : energyDecision
  const candidate = neural ? this.neural.candidate : this.detector.candidateFrame
  // A neural end is known before this input block. Keep the block for the
  // next turn, whereas an energy end includes the block just measured.
  if (this.talking && !(neural && decision === 'end')) {
   const pcm = new Int16Array(x.length)
   writePCM(x, pcm, 0)
   this.emit('mic', {a:pcm})
  } else if (!decision || (decision === 'end' && this.classroomMode === 'normal')) {
   this.preWrite = writePCM(x, this.pre, this.preWrite)
   this.preCount = Math.min(this.preCount + x.length, this.pre.length)
  }
  const cut = this.applyDecision(decision, candidate, x, outputLength)
  if (decision && this.micOpen) {
   this.neural.after = neural ? currentFrame : this.inputEnd
   this.neural.clearEvidence()
  }
  return cut
 }

 applyDecision(decision, candidateFrame, input, outputLength) {
  if (decision === 'start' && !this.talking) {
   this.startSpeech(outputLength, candidateFrame, input)
   return true
  }
  if (decision === 'end' && this.talking) {
   this.endSpeech(this.neural.phase === 'ready' ? currentFrame : this.inputEnd,
                  this.neural.evidenceEnd)
  }
  return false
 }

 startSpeech(outputLength, candidateOnsetFrame, input) {
  const cut = this.turn > 0
  const interrupted = cut ? {turn:this.turn, ...this.stats(),
                             firstSilentSample:outputLength ? currentFrame : null} : null
  this.cancelPlayback()
  this.resetTurnStats()
  this.turn++
  this.talking = true
  // Keep the candidate's first syllable even if a large triggering block spans
  // the history window. Samples beyond that window belong to live speech.
  const preceding = Math.min(this.preCount, Math.max(this.pre.length - input.length,
                                                      currentFrame - candidateOnsetFrame))
  const total = preceding + input.length
  const acceptedOnsetFrame = this.neural.phase === 'ready' ? currentFrame : this.inputEnd
  this.lastOnset = {candidateOnsetFrame, acceptedOnsetFrame, neuralEvidenceEnd:this.neural.evidenceEnd,
                    detectionDelaySamples:acceptedOnsetFrame - candidateOnsetFrame,
                    missingCandidateSamples:Math.max(0,currentFrame - candidateOnsetFrame - preceding),
                    preRollSamples:Math.min(this.pre.length, total)}
  this.detector.clearEvidence()
  const w = this.neural.evidence
  const diagnostics = w ? w.diagnostics : this.reference.diagnostics(this.detector.rms,this.detector,null)
  diagnostics.acceptance = w ? 'neural-confirmed' : this.detector.mode + '-sustained'
  diagnostics.probability = w ? w.score.probability : null
  this.emit('speech_start', {cut, interrupted, ...this.lastOnset, diagnostics})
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
    const start = i, stop = start + count
    if (this.firstRenderFrame === null) this.firstRenderFrame = currentFrame+i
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
       // Count submitted PCM only. Starvation can insert unqueued silence.
       this.leadingSamples = this.renderedSamples + i - start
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
  this.neural.checkTimeout(!x?.length || (this.inputEnd !== null && this.inputEnd !== currentFrame))
  const cut = x?.length && this.capture(x, y?.length)
  if (y?.length) {
   if (!cut) this.render(y)
   this.reference.record(y)
  }
  return true
 }
}
registerProcessor('duplex', Duplex)
