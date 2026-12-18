// One 16 kHz worklet owns both VAD and the playback queue.
class Duplex extends AudioWorkletProcessor{
 constructor(){
  super();this.q=[];this.pre=[];this.turn=0;this.high=this.low=0;this.threshold=.025
  this.talking=false;this.started=false;this.pos=0
  this.port.onmessage=({data:d})=>{
   if(d.threshold)this.threshold=d.threshold
   if(d.audio?.length && this.turn>0 && d.turn===this.turn && !this.talking)this.q.push(d.audio)
  }
 }
 emit(kind,extra={}){this.port.postMessage({kind,turn:this.turn,frame:currentFrame,...extra})}
 process(inputs,outputs){
  const x=inputs[0][0],y=outputs[0][0]
  if(!x)return true
  let sum=0;const pcm=new Int16Array(x.length)
  for(let i=0;i<x.length;i++){sum+=x[i]*x[i];pcm[i]=Math.round(Math.max(-1,Math.min(1,x[i]))*32767)}
  const rms=Math.sqrt(sum/x.length)
  if(currentFrame%2048===0)this.emit('level',{rms})
  if(!this.talking){
   this.pre.push(pcm);if(this.pre.length>25)this.pre.shift()
   this.high=rms>this.threshold?this.high+1:0
   if(this.high>=5){
    // Without a reply-end marker, a drained queue can still receive more PCM.
    const cut=this.turn>0
    this.turn++;this.talking=true;this.low=0;this.q.length=0;this.pos=0;this.started=false
    this.emit('speech_start',{cut})
    for(const a of this.pre)this.emit('mic',{a})
    this.pre.length=0
    return true // The worklet output is zero-initialized for this render block.
   }
  }else{
   this.emit('mic',{a:pcm})
   this.low=rms<this.threshold*.7?this.low+1:0
   if(this.low>=30){this.emit('speech_end');this.talking=false;this.high=0}
  }
  for(let i=0;i<y.length&&this.q.length;i++){
   const a=this.q[0];y[i]=a[this.pos++]/32768
   if(!this.started&&Math.abs(y[i])>.003){this.started=true;this.emit('first',{offset:i})}
   if(this.pos===a.length){this.q.shift();this.pos=0}
  }
  return true
 }
}
registerProcessor('duplex',Duplex)
