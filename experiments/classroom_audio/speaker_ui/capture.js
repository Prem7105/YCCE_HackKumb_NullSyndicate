// One bounded microphone segment at a time. The output remains silent.
class Clip extends AudioWorkletProcessor {
 constructor() {
  super()
  this.port.onmessage=({data:n})=>{
   this.samples?.fill(0)
   this.samples=Number.isInteger(n)&&n>0&&n<=5*sampleRate ? new Float32Array(n) : null
   this.cursor=0
  }
 }
 process(inputs) {
  const input=inputs[0]?.[0]
  if(this.samples && input) {
   const take=Math.min(input.length,this.samples.length-this.cursor)
   this.samples.set(input.subarray(0,take),this.cursor)
   this.cursor+=take
   if(this.cursor===this.samples.length) {
    this.port.postMessage(this.samples,[this.samples.buffer])
    this.samples=null
   }
  }
  return true
 }
}
registerProcessor('speaker-clip',Clip)
