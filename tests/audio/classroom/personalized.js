// Test-only scheduler for a synthetic, local speaker decision. No worklet,
// transport, template or real verifier. All times are absolute 16 kHz frames.
const rate = 16000
const limit = rate*300/1000
const valid = n => Number.isSafeInteger(n) && n>=0
const matches = (a,b) => !!a && !!b && a.session===b.session && a.turn===b.turn &&
 a.epoch===b.epoch && a.candidate===b.candidate

class Personalized {
 constructor(adapter, collectionMs=128) {
  this.required = rate*collectionMs/1000
  if (!valid(this.required) || !this.required || this.required>rate) throw RangeError('Invalid collection')
  this.adapter = adapter
  this.buffer = new Int16Array(limit)
  this.used = this.epoch = this.sequence = 0
  this.disable()
 }

 clear(state) {
  const pending = this.state==='verifying' ? this.key : null
  this.state = state
  this.key = null
  this.buffer.fill(0,0,this.used)
  this.used = 0
  this.confirmed = false
  // Invalidate locally first, including when cancellation races a reply.
  if (pending) {
   try { this.adapter.cancel(pending) } catch { /* Local invalidation is final. */ }
  }
 }

 disable() {
  this.epoch++
  this.session = null
  this.enrolled = false
  this.clear('disabled')
 }

 enable(session,turn) {
  if (typeof session!=='string' || !session || !valid(turn)) throw TypeError('Invalid context')
  this.disable()
  this.session = session
  this.turn = turn
  this.state = 'awaiting-enrollment'
 }

 enroll(proof) {
  // Only simulated consent and compatibility flags. No identity or features.
  if (this.state!=='awaiting-enrollment' || proof?.session!==this.session ||
      proof.epoch!==this.epoch || proof.adult!==true || proof.consent!==true ||
      proof.compatible!==true) return false
  this.enrolled = true
  this.state = 'ready'
  return true
 }

 forget() {
  if (this.state!=='disabled') this.enable(this.session,this.turn)
 }

 manual() {
  if (this.state!=='disabled') this.clear('manual')
 }

 workerFailed(session,epoch) {
  if (!this.session || session!==this.session || epoch!==this.epoch) return
  this.epoch++
  this.enrolled=false
  this.manual()
 }

 // The owner signals a fresh utterance after silence or an explicit retry.
 rearm() {
  if (!this.enrolled || this.key || this.state==='accepted') return false
  this.state = 'ready'
  return true
 }

 newTurn(turn) {
  if (!valid(turn) || turn<=this.turn || this.state==='disabled') return false
  this.turn = turn
  if (this.key) this.manual()
  else if (this.state==='accepted') this.state='ready'
  return true
 }

 begin(onset) {
  if (this.state!=='ready' || !valid(onset) || !valid(onset+limit)) return false
  this.state = 'candidate'
  this.key = Object.freeze({session:this.session,epoch:this.epoch,turn:this.turn,
                            candidate:++this.sequence,onset,deadline:onset+limit})
  return true
 }

 // Must run on the audio clock even without input. No timeout grace period.
 tick(frame) {
  if (!this.key) return false
  if (!valid(frame) || frame<this.key.onset+this.used) {
   this.manual()
   return false
  }
  if (frame>=this.key.deadline) {
   this.clear('timed-out')
   return false
  }
  return true
 }

 // Called with contiguous synthetic PCM. VAD confirmation and collection
 // overlap. The mock only receives a frozen key, never a sample buffer.
 collect(frame,pcm,confirmed=false) {
  if (!this.tick(frame)) return
  if (frame!==this.key.onset+this.used || !(pcm instanceof Int16Array) || !pcm.length) return this.manual()
  const end = frame+pcm.length
  if (!this.tick(end)) return
  this.buffer.set(pcm,this.used)
  this.used+=pcm.length
  if (confirmed===true) this.confirmed=true
  if (this.state!=='candidate' || !this.confirmed || this.used<this.required) return
  this.state='verifying'
  try {
   this.adapter.request(this.key)
  } catch {
   this.manual()
  }
 }

 decide(reply,frame) {
  if (this.state!=='verifying' || !matches(this.key,reply) ||
      !valid(frame) || frame<this.key.onset+this.used || !this.tick(frame)) return false
  switch (reply.decision) {
   case 'target':
    // Mixed or unknown overlap must leave tutor playback running.
    if (reply.overlap===false) {
     this.state='target-pending'
     this.notBefore=frame
    }
    else this.clear('uncertain')
    break
   case 'other': this.clear('other'); break
   case 'uncertain': this.clear('uncertain'); break
   case 'unavailable': this.manual(); break
   default: return false
  }
  return true
 }

 // Only the boundary owner can commit. A target reply by itself cannot cut.
 // The local consumer borrows the prefix synchronously, exactly once.
 commit(session,turn,frame,consume) {
  if (this.state!=='target-pending' || !this.tick(frame)) return false
  if (frame<this.notBefore || session!==this.key.session || turn!==this.key.turn ||
      frame!==this.key.onset+this.used || typeof consume!=='function') {
   this.manual()
   return false
  }
  this.state='accepted'
  this.key=null
  try { consume(this.buffer.subarray(0,this.used)) }
  finally {
   this.buffer.fill(0,0,this.used)
   this.used=0
   this.confirmed=false
  }
  return true
 }
}

module.exports = {Personalized,rate,limit}
