// FSDD (CC BY-SA 4.0), commit 26eb9aaf76e81b692f806f9140c2d2777410d7a1.
// Offline-only: node matrix.js /path/to/recordings > results.json
'use strict'
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const {fixture,noise,begin,reply}=require('../../fixture')
const {bridge}=require('../development')
const root=process.argv[2]
const n=24064, rate=16000
function read(name) {
 const b=fs.readFileSync(path.join(root,name+'.wav'))
 assert.equal(b.readUInt32LE(24),8000)
 assert.equal(b.readUInt16LE(22),1)
 assert.equal(b.readUInt16LE(34),16)
 const p=b.indexOf('data')+8
 assert(p>=8)
 const x=Array.from({length:b.readUInt32LE(p-4)/2},(_,i)=>b.readInt16LE(p+2*i))
 const peak=Math.max(...x.map(Math.abs))
 assert(peak>0)
 return Float32Array.from({length:x.length*2},(_,i)=>{
  const k=i>>1
  return (i%2?(x[k]+(x[k+1]||0))/2:x[k])/peak
 })
}
const rms=x=>Math.sqrt(x.reduce((p,y)=>p+y*y,0)/x.length)
function build(i){
 const blind=process.argv.includes('--blind')
 const split=blind?'blind':i<75?'dev':'held'
 const idx=blind?i:i%75, a=idx%10, b=Math.floor(idx/10)+20
 const tutor=read(a+'_'+(blind?'lucas':i<75?'jackson':'theo')+'_'+b)
 const student=read((a+3)%10+'_'+(blind?'yweweler':i<75?'nicolas':'george')+'_'+b)
 const delay=[10,20,40,80,120,160,200,300,400,500][i%10]*16
 const volume=[.2,.4,.6,.8][Math.floor(i/3)%4]
 const type=['direct','reflection','lowpass','distortion','clip','pause','gain','room','fan','drift','multiple'][i%11]
 const onset=[256,4096,10560][i%3]
 const random=noise(2026+i)
 const audio=Int16Array.from({length:n},(_,k)=>type==='pause'&&k%5000<1200?0:Math.round(tutor[k%tutor.length]*volume*32767))
 const ref=k=>(audio[k]||0)/32768
 const echo=Float32Array.from({length:n},(_,k)=>{
  const j=k-delay-(type==='drift'?Math.floor(k/2048):0)
  const x=ref(j)
  switch(type){
   case 'lowpass':return .16*x+.1*ref(j-1)+.05*ref(j-2)
   case 'distortion':return .14*Math.tanh(2.1*x)
   case 'clip':return Math.max(-.08,Math.min(.08,.31*x))
   case 'gain':return (k%4608<2304?.09:.39)*x
   case 'reflection':return .28*x+.11*ref(j-271)
   case 'multiple':return .3*x+.1*ref(j-597)+.08*ref(j-1203)
   case 'room':{
    let v=.28*x
    for(let m=1;m<12;m++)v+=.13*.82**m*ref(j-193*m)
    return v
   }
   case 'fan':return .28*x+.004*Math.sin(k*.044)
   default:return .3*x
  }
 })
 const db=[null,20,10,5,0][Math.floor(i/7)%5]
 const floor=Float32Array.from({length:n},random)
 const level=db===null?0:rms(echo)*10**(-db/20)/rms(floor)
 const gain=i%2?.11:.38
 const mic=Float32Array.from(echo,(x,k)=>x+floor[k]*level)
 const mix=Float32Array.from(mic,(x,k)=>x+gain*(student[k-onset]||0))
 return {audio,mic,mix,meta:{i,split,type,delayMs:delay/16,volume,db,gain,onset,end:onset+student.length}}
}
async function trial(ask,mic,audio){
 const f=fixture()
 if(audio)begin(f)
 f.events.length=0
 f.send({kind:'vad.config',mode:'neural'})
 f.send(await ask(f.last('vad.init')))
 const base=currentFrame
 if(audio)reply(f,audio,1,true)
 let stale=0,cut=null
 const hits=[]
 for(let k=0;k<n;k+=128){
  let cursor=f.events.length
  const out=f.block(i=>mic[i-base])
  while(cursor<f.events.length){
   const e=f.events[cursor++]
   if(e.kind==='vad.reset'||e.kind==='vad.window')f.send(await ask(e))
   if(e.kind==='playback.cut')cut=e.frame+e.offset-base
   if(e.kind==='speech_start')hits.push({at:e.acceptedOnsetFrame-base,delay:e.detectionDelaySamples/16,
     software:e.interrupted?.firstSilentSample==null?null:(e.interrupted.firstSilentSample-e.acceptedOnsetFrame)/16})
  }
  if(cut!==null)for(const x of out)if(x!==0)stale++
 }
 const stats=f.stats()
 return {cut,hits,stale,fallbacks:f.of('vad.fallback').length,gaps:stats.inputDiscontinuities,dropped:stats.droppedWindows}
}
async function main(){
 const ort=(await import('../../../../static/models/ort.wasm.min.mjs')).default
 ort.env.wasm.numThreads=1
 const model=await ort.InferenceSession.create(fs.readFileSync(path.resolve(__dirname,'../../../../static/models/silero_vad.onnx')),{executionProviders:['wasm']})
 const run=(x,y)=>trial(bridge(ort,model),x,y)
 const rows=[],background=[]
 try{
  for(let i=0;i<150;i++){
   const {audio,mic,mix,meta}=build(i)
   const control=await run(mic,audio),target=await run(mix,audio)
   const at=target.hits[0]?.at
   // A false cut in the control at or before this onset makes attribution unsafe.
   const accepted=target.cut!==null&&at>meta.onset&&at<=meta.end+1536&&
     (!control.hits.length||control.hits[0].at>at)
   rows.push({...meta,control,target,accepted})
  }
  for(let i=0;i<50;i++){
   const random=noise(976+i)
   const signal=Float32Array.from({length:n},(_,k)=>{
    const x=random()
    return [.04*x,.02*Math.sin(.035*k)+.008*x,.45*x*Math.exp(-(k%1511)/80),
     .6*x*Math.exp(-(k%4691)/240),(.005+.04*k/n)*x][i%5]
   })
   background.push(await run(signal))
  }
  console.log(JSON.stringify({frames:n,rate,rows,background}))
 }finally{await model.release()}
}
main().catch(e=>{console.error(e);process.exitCode=1})
