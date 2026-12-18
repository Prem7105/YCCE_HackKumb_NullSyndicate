// Test-only preload. Never imported by the browser. Reuse the exact renderer,
// worker scores and release logic, varying only the reference matcher.
'use strict'
const api=require('../../fixture')
const original=api.fixture
const costs=new Float64Array(250000)
let count=0, peak=0
const mode=process.env.ECHO_PROBE||'0'
if(!['0','1','nlms','window'].includes(mode))throw Error('Use ECHO_PROBE=0, 1, nlms or window')
const enabled=mode!=='0'
function attach(ref) {
 const originalMatch=ref.likelyLeakage
 const remainder=new Float32Array(128)
 // Fit a second delayed copy or a memoryless saturation term after removing
 // the first reference projection. Reject low variance and unstable gains.
 function fit(x,norm,lag,second,limit) {
  let aa=0,ab=0,bb=0,ay=0,by=0
  for(let i=0;i<128;i++){
   const a=ref.pcm[(currentFrame+i-lag)&ref.mask]/32768
   const b=second===0?a*Math.abs(a):ref.pcm[(currentFrame+i-second)&ref.mask]/32768
   aa+=a*a; ab+=a*b; bb+=b*b; ay+=a*x[i]; by+=b*x[i]
  }
  const det=aa*bb-ab*ab
  if(det<=1e-5*aa*bb)return false
  const g=(ay*bb-by*ab)/det,h=(by*aa-ay*ab)/det
  if(Math.abs(g)>.65||Math.abs(h)>.65||g===0)return false
  if(second===0 && (g*h>=0||Math.abs(h)>Math.abs(g)))return false
  if(second!==0 && Math.abs(g)+Math.abs(h)>.72)return false
  const error=Math.max(0,norm-g*ay-h*by)
  if(error>=Math.min(norm*.055,128*limit*limit))return false
  ref.delay=lag
  ref.residualRms=Math.sqrt(error/128)
  ref.reason=second===0?'probe-saturation':'probe-second-path'
  ref.matches++
  return true
 }
 ref.likelyLeakage=function(x,norm,onset,search){
  if(originalMatch.call(this,x,norm,onset,search))return true
  const lag=this.bestDelay
  if(!search||x.length!==128||lag==null||this.reason!=='independent-energy'||
     Math.abs(this.correlation)<.78||this.referenceRms<.004)return false
  const limit=Math.min(.006,onset)
  if(fit(x,norm,lag,0,limit))return true
  for(let delta=-2;delta<=2;delta++){
   const j=lag+delta
   if(delta&&j>=128&&j<=this.maxDelay&&fit(x,norm,lag,j,limit))return true
  }
  const gain=this.correlation*Math.sqrt(norm/128)/this.referenceRms
  for(let i=0;i<128;i++)remainder[i]=x[i]-gain*this.pcm[(currentFrame+i-lag)&this.mask]/32768
  const coarse=this.bestLag(remainder,128,this.maxDelay,4)
  if(coarse===null)return false
  const second=this.bestLag(remainder,Math.max(128,coarse-4),Math.min(this.maxDelay,coarse+4),1)
  return second!==null&&fit(x,norm,lag,second,limit)
 }
}
api.fixture=function(){
 const f=original()
 if(mode==='window')windowFit(f.work)
 else if(mode==='nlms')adaptive(f.work.reference)
 else if(enabled)attach(f.work.reference)
 const render=f.work.process
 f.work.process=function(inputs,outputs){
  const t=performance.now()
  const ok=render.call(this,inputs,outputs)
  const us=(performance.now()-t)*1000
  if(count<costs.length)costs[count++]=us
  peak=Math.max(peak,us)
  return ok
 }
 return f
}
process.on('exit',()=>{
 const a=costs.subarray(0,count).sort()
 console.error(JSON.stringify({mode,enabled,count,callbackUs:[.5,.95,.99].map(q=>a[Math.ceil(q*count)-1]),peak,rssKiB:process.resourceUsage().maxRSS}))
})

// Seven-tap, lag-centred NLMS. Update only on dominated blocks. Classify
// using pre-update error, so fitting the current block cannot erase an onset.
function adaptive(ref){
 const match=ref.likelyLeakage,reset=ref.reset
 const weights=new Float64Array(7)
 let anchor=null
 ref.reset=function(){weights.fill(0);anchor=null;reset.call(this)}
 ref.likelyLeakage=function(x,norm,onset,search){
  const base=match.call(this,x,norm,onset,search)
  const lag=this.bestDelay
  if(!search||x.length!==128||lag==null||lag<131||lag>this.maxDelay-3||
     this.referenceRms<.004||Math.abs(this.correlation)<.8||
     (!base&&this.reason!=='independent-energy'))return base
  const fresh=anchor===null||Math.abs(anchor-lag)>3
  if(fresh){
   if(Math.abs(this.correlation)<.94)return base
   anchor=lag
   weights.fill(0)
   weights[3]=this.correlation*Math.sqrt(norm/128)/this.referenceRms
  }
  let energy=0
  for(let i=0;i<128;i++){
   let e=x[i]
   for(let j=0;j<7;j++)e-=weights[j]*this.pcm[(currentFrame+i-anchor+3-j)&this.mask]/32768
   energy+=e*e
  }
  if(energy<.16*norm && energy<128*Math.min(onset,.018)**2){
   for(let i=0;i<128;i++){
    const at=currentFrame+i-anchor+3
    let error=x[i],power=.001
    for(let j=0;j<7;j++){
     const r=this.pcm[(at-j)&this.mask]/32768
     power+=r*r
     error-=weights[j]*r
    }
    const scale=.18*error/power
    for(let j=0;j<7;j++)weights[j]=Math.max(-.65,Math.min(.65,weights[j]+scale*this.pcm[(at-j)&this.mask]/32768))
   }
  }
  if(base||fresh||energy>=.08*norm||energy>=128*Math.min(.007,onset)**2)return base
  this.reason='probe-nlms'
  this.residualRms=Math.sqrt(energy/128)
  this.matches++
  return true
 }
}

// Independent window experiment. Estimate one gain from a coarse correlation
// over the 32 ms already used by Silero. Only accept a noise-like residual.
// No lookahead. Fail open on gaps, partial windows and near-silent references.
function windowFit(work){
 const ref=work.reference,det=work.neural,tick=det.tick
 const buf=new Float32Array(512)
 det.tick=function(x,talking,energy,matched,rms,reference){
  if(x.length===128&&this.used%128===0&&this.phase==='ready'){
   buf.set(x,this.used)
   if(!talking&&this.used===384&&reference.enabled&&reference.recent()&&
      explains(buf,ref)){
    this.unmatchedPeak=0
    matched=true
   }
  }
  return tick.call(this,x,talking,energy,matched,rms,reference)
 }
}
function explains(x,r){
 const start=currentFrame-384
 let lag=null,best=0,energy=0
 for(let i=0;i<512;i++)energy+=x[i]*x[i]
 if(energy<.003**2*512)return false
 // 8192 samples of history must also cover the preceding three blocks.
 const max=Math.min(r.maxDelay,r.pcm.length-384)
 for(let pass=0;pass<2;pass++){
  const lo=pass?Math.max(128,lag-4):128
  const hi=pass?Math.min(max,lag+4):max
  best=0
  for(let d=lo;d<=hi;d+=pass?1:4){
   let p=0,c=0
   for(let i=0;i<512;i+=pass?1:17){
    const v=r.pcm[(start+i-d)&r.mask]/32768
    p+=v*v;c+=x[i]*v
   }
   if(p>.0001&&c*c>best*p){lag=d;best=c*c/p}
  }
  if(!best)return false
 }
 if(best<.44*energy)return false
 let p=0,c=0
 for(let i=0;i<512;i++){
  const v=r.pcm[(start+i-lag)&r.mask]/32768
  p+=v*v;c+=x[i]*v
 }
 const gain=c/p
 if(Math.abs(gain)>.65)return false
 let error=0,adj=0,previous=0
 for(let i=0;i<512;i++){
  const v=x[i]-gain*r.pcm[(start+i-lag)&r.mask]/32768
  error+=v*v;adj+=v*previous;previous=v
 }
 return error<.003**2*512 || Math.abs(adj)<.12*error
}
