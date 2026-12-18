// Single credit to the worker. Keep originals until success for ordered bypass.
export class Stream {
  constructor(output, {factory=()=>new Worker(new URL('./worker.mjs',import.meta.url),
      {type:'module'}),initMs=5000,frameMs=75}={}) {
    Object.assign(this,{output,factory,initMs,frameMs})
  }
  epoch=0
  state='disabled'
  queue=[]
  partial=new Float32Array(160)
  used=0
  dropped=0
  stale=0
  peak=0
  spare=new Float32Array(160)

  start(session) {
    this.stop()
    this.session=session
    this.state='loading'
    this.sequence=0
    const start=performance.now(), epoch=this.epoch
    return new Promise(resolve=>{
      this.resolve=resolve
      try {
        const worker=this.worker=this.factory()
        worker.onerror=worker.onmessageerror=e=>{
          e.preventDefault?.()
          if (this.worker===worker) this.fail('worker error')
        }
        worker.onmessage=({data:d})=>{
          const now=performance.now()
          if (worker!==this.worker || epoch!==d.epoch || session!==d.session) {
            this.stale++
            return
          }
          if (d.kind==='error') return this.fail(d.reason)
          if (d.kind==='ready' && this.state==='loading') {
            if (now-start>this.initMs) return this.fail('init timeout')
            clearTimeout(this.timer)
            this.initTime=now-start
            this.bytes=d.bytes
            this.state='ready'
            resolve(true)
            return
          }
          const item=this.queue[0]
          if (!item || d.kind!=='frame' || item.sequence!==d.sequence) {
            this.stale++
            return
          }
          if (now-item.time>this.frameMs) return this.fail('frame timeout')
          clearTimeout(this.timer)
          this.queue.shift()
          this.spare=d.pcm
          this.bytes=d.bytes
          this.output(d.pcm,{ms:d.ms,roundTrip:now-item.sent,total:now-item.time,raw:item.pcm})
          if (this.queue.length && worker===this.worker) this.send()
        }
        this.timer=setTimeout(()=>this.fail('init timeout'),this.initMs)
        worker.postMessage({kind:'init',session,epoch})
      } catch { this.fail('worker unavailable') }
    })
  }
  stop() {
    clearTimeout(this.timer)
    this.resolve?.(false)
    this.resolve=null
    if (this.worker) {
      // Gracefully release live allocations. Terminate a hung instance immediately.
      if (this.state==='ready' && !this.queue.length)
        this.worker.postMessage({kind:'dispose',session:this.session,epoch:this.epoch})
      else this.worker.terminate()
    }
    this.worker=null
    if (!this.spare.length) this.spare=new Float32Array(160)
    this.epoch++
    this.dropped+=this.queue.length
    this.queue.length=this.used=0
    this.state='disabled'
  }
  fail(reason) {
    const pending=this.queue.slice(), tail=this.partial.slice(0,this.used)
    this.stop()
    this.state='bypass: '+reason
    for (const item of pending) this.output(item.pcm,null)
    if (tail.length) this.output(tail,null)
  }
  send() {
    const item=this.queue[0], pcm=this.spare
    pcm.set(item.pcm)
    item.sent=performance.now()
    const remaining=this.frameMs-item.sent+item.time
    if (remaining<=0) return this.fail('frame timeout')
    this.timer=setTimeout(()=>this.fail('frame timeout'),Math.ceil(remaining))
    this.worker.postMessage({kind:'frame',session:this.session,epoch:this.epoch,
      sequence:item.sequence,pcm},[pcm.buffer])
  }
  push(block) {
    for (let i=0;i<block.length;) {
      if (this.state!=='ready') return this.output(block.subarray(i),null)
      const n=Math.min(block.length-i,160-this.used)
      this.partial.set(block.subarray(i,i+n),this.used)
      i+=n
      this.used+=n
      if (this.used!==160) continue
      if (this.queue.length===8) {
        this.dropped++
        this.fail('overflow')
        continue
      }
      this.queue.push({pcm:this.partial.slice(),time:performance.now(),sequence:this.sequence++})
      this.used=0
      this.peak=Math.max(this.peak,this.queue.length)
      if (this.queue.length===1) this.send()
    }
  }
}
