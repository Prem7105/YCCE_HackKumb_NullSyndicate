// Silent output. Limit outstanding transfers even if the main thread stalls.
class Tap extends AudioWorkletProcessor {
  constructor({processorOptions:{start=0,count=Infinity}}) {
    super()
    this.start=start
    this.left=count
    this.pool=Array.from({length:8},()=>new Float32Array(128))
    this.drops=0
    this.port.onmessage=({data})=>this.pool.push(data)
  }
  process(inputs) {
    if (currentFrame<this.start) return true
    const input=inputs[0][0]
    if (!input?.length) {
      this.port.postMessage({gap:true})
      return false
    }
    const buf=this.pool.pop()
    this.left-=input.length
    if (buf) {
      const pcm=buf.length===input.length ? buf : new Float32Array(input.length)
      pcm.set(input)
      this.port.postMessage({pcm,frame:currentFrame,drops:this.drops},[pcm.buffer])
    } else this.drops++
    return this.left>0
  }
}
registerProcessor('rn-tap',Tap)
