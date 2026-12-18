// Downstream of duplex. Retain only nonzero flags, never waveform samples.
// A late or interrupted observation is unknown, never an inferred zero.
class CutTap extends AudioWorkletProcessor {
 constructor() {
  super()
  this.flags=new Uint8Array(32768)
  this.from=this.until=currentFrame
  this.pending=null
  this.port.onmessage=({data})=>{
   if (this.pending) this.finish(null)
   this.pending=data
   this.check()
  }
 }
 finish(count) {
  this.port.postMessage({id:this.pending.id,count})
  this.pending=null
 }
 check() {
  const start=this.pending.frame
  if (start<this.from || !Number.isSafeInteger(start)) return this.finish(null)
  if (this.until<start+1024) return
  let n=0
  for (let i=start;i<start+1024;i++) n+=this.flags[i&32767]
  this.finish(n)
 }
 process(inputs,outputs) {
  const x=inputs[0]?.[0], y=outputs[0][0]
  if (this.until!==currentFrame || !x || x.length!==y.length) this.from=currentFrame+y.length
  if (x) y.set(x)
  for (let i=0;i<y.length;i++) this.flags[(currentFrame+i)&32767]=Number(y[i]!==0)
  this.until=currentFrame+y.length
  this.from=Math.max(this.from,this.until-this.flags.length)
  if (this.pending) this.check()
  return true
 }
}
registerProcessor('cut-tap',CutTap)
