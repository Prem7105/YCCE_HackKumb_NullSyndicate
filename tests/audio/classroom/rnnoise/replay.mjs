import {Stream} from '/rn/stream.mjs'
import {Converter} from '/rn/filter.mjs'

const now=()=>performance.now()
export const rms=x=>Math.sqrt(x.reduce((a,b)=>a+b*b,0)/x.length)
export function stats(x) {
  if (!x.length) return null
  const sorted=x.slice().sort((a,b)=>a-b)
  const q=p=>sorted[Math.ceil(p*sorted.length)-1]
  return {n:x.length,mean:x.reduce((a,b)=>a+b,0)/x.length,p50:q(.5),p95:q(.95),p99:q(.99),max:q(1)}
}
function lag(raw,filtered) {
  let best=-Infinity,offset=null
  for (let k=0;k<=640;k++) {
    let xy=0,yy=0
    for (let i=0;i<raw.length-640;i++) {
      xy+=raw[i]*filtered[i+k]
      yy+=filtered[i+k]**2
    }
    const score=xy/Math.sqrt(yy)
    if (score>best) { best=score; offset=k }
  }
  return offset===null ? null : offset/16
}

function speech(x) {
  // Locate first active 10 ms chunk relative to this public clip's RMS.
  const threshold=rms(x)*.3
  let start=0
  while (start+160<x.length && rms(x.subarray(start,start+160))<threshold) start+=160
  return x.slice(start,start+16000)
}
function fixtures(clips) {
  const trials=[]
  for (let j=0;j<3;j++) {
    const target=clips[j], other=clips[3+j], n=25600, onset=5120
    let seed=834+j
    const random=()=>((seed=Math.imul(1664525,seed)+1013904223>>>0)/2147483648-1)
    const fan=new Float32Array(n), keyboard=fan.slice(), clap=fan.slice()
    let low=0
    for (let i=0;i<n;i++) {
      low=.93*low+.07*random()
      fan[i]=low+.09*Math.sin(2*Math.PI*(90+15*j)*i/16000)+.025*random()
      keyboard[i]=Math.exp(-(i%2367)/100)*(random()+.7*Math.sin(.9*i))
      clap[i]=Math.exp(-(i%7901)/340)*random()
    }
    function mix(name,parts,hasTarget=false) {
      const x=new Float32Array(n)
      for (const [wave,level,pos=0] of parts) {
        const scale=level/rms(wave)
        for (let i=0;i<wave.length && i+pos<n;i++) x[i+pos]+=wave[i]*scale
      }
      const peak=x.reduce((a,b)=>Math.max(a,Math.abs(b)),1)
      if (peak>1) for (let i=0;i<n;i++) x[i]/=peak
      trials.push({name,j,x,onset:hasTarget?onset:null})
    }
    const student=[target,.035,onset]
    const leakage=[.003,.012,.04][j]
    const echo=[[other,leakage,onset],[other,.45*leakage,onset+496],
      [other,.2*leakage,onset+1170],[fan,.001]]
    mix('tutor leakage',echo)
    mix('double-talk',[...echo,student],true)
    const weak=[[other,[.0004,.0009,.0018][j],2048],[other,.0002,2458],[fan,.001]]
    mix('weak leakage',weak)
    mix('late double-talk',[...weak,student],true)
    mix('fan',[[fan,.025]])
    mix('clapping',[[clap,.035]])
    mix('keyboard',[[keyboard,.024]])
    mix('conversation',[[other,.016,1000],[clips[3+(j+1)%3],.012,4600]])
    mix('competing speech',[[other,.035,onset],student],true)
    mix('quiet',[[target,.002,onset],[fan,.001]],true)
    mix('short fragment',[[target.slice(0,[2400,3360,4800][j]),.035,onset]],true)
    for (const [index,word] of clips.slice(6).entries())
      mix('command '+(index+1),[[word,[.035,.008,.004][j],onset],[fan,[0,.002,.004][j]]],true)
    mix('clean',[student],true)
    mix('noisy',[student,[fan,.035],[keyboard,.012]],true)
  }
  return trials
}

class Detector {
  worker=new Worker('/vad-worker.js')
  epoch=0
  inference=[]
  transport=[]
  dropped=0
  peak=0

  reset(done,fail) {
    const id={session:'paired',epoch:++this.epoch}
    const pending=new Map(), scores=this.scores=[]
    this.pending=pending
    this.partial=new Float32Array(512)
    this.used=this.seq=0
    this.id=id
    return new Promise((resolve,reject)=>{
      const error=e=>{reject(e);fail(e)}
      this.worker.onerror=()=>error(Error('Silero worker'))
      this.worker.onmessage=({data:d})=>{
        const t=now()
        if (d.session!==id.session || d.epoch!==id.epoch) return
        if (d.kind==='vad.ready') return resolve()
        if (d.kind==='vad.error') return error(Error(d.code))
        if (d.sequence!==scores.length || !pending.has(d.sequence)) return error(Error('score order'))
        this.inference.push(d.inferenceMs)
        this.transport.push(t-pending.get(d.sequence))
        pending.delete(d.sequence)
        scores.push({p:d.probability,end:d.endFrame,time:t})
        done()
      }
      this.worker.postMessage({...id,kind:'vad.init'})
    })
  }
  push(x) {
    for (let i=0;i<x.length;) {
      const n=Math.min(512-this.used,x.length-i)
      this.partial.set(x.subarray(i,i+n),this.used)
      i+=n
      this.used+=n
      if (this.used<512) continue
      if (this.pending.size>=4) {
        this.dropped++
        throw Error('Silero overflow')
      }
      const sequence=this.seq++,startFrame=sequence*512
      this.pending.set(sequence,now())
      this.peak=Math.max(this.peak,this.pending.size)
      this.worker.postMessage({...this.id,kind:'vad.window',sequence,startFrame,
        endFrame:startFrame+512,samples:this.partial})
      this.used=0
    }
  }
  result(onset,arrivals) {
    const probabilities=this.scores.map(s=>s.p)
    let high=0,low=0,talking=false
    const starts=[]
    for (const s of this.scores) {
      if (talking) {
        low=s.p<=.35 ? low+1 : 0
        if (low>=8) { talking=false; high=0 }
      } else {
        high=s.p>=.6 ? high+1 : 0
        if (high>=2) {
          starts.push(s)
          talking=true
          low=0
        }
      }
    }
    const hit=onset===null ? null : starts.find(s=>s.end>onset)
    return {starts:starts.length,falseStarts:starts.filter(s=>onset===null || s.end<=onset).length,
      miss:onset!==null && !hit,evidenceMs:hit?(hit.end-onset)/16:null,
      eligibleMs:hit?hit.time-arrivals.get(onset):null,
      estimatedMs:hit?(hit.end-onset)/16+hit.time-arrivals.get(hit.end-128):null,
      probabilities:stats(probabilities)}
  }
}

function trial(ctx,stream,paths,{x,onset,name,j},metrics) {
  return new Promise((resolve,reject)=>{
    const arrivals=new Map(),filtered=new Float32Array(x.length)
    let count=0,received=0,node,source
    const timeout=setTimeout(()=>fail(Error('replay timeout '+name+' '+stream.state)),12000)
    function finish() {
      clearTimeout(timeout)
      if (node) node.port.onmessage=null
      node?.disconnect()
      source?.disconnect()
    }
    function fail(e) {finish(); stream.stop(); reject(e)}
    function done() {
      if (!paths.every(p=>p.scores.length===x.length/512)) return
      finish()
      for (const [i,path] of paths.entries()) for (const s of path.scores)
        metrics.delivery[i].push(s.time-arrivals.get(s.end-128))
      resolve({name,variant:j+1,lagMs:name==='clean'?lag(x,filtered):null,
        raw:paths[0].result(onset,arrivals),rn:paths[1].result(onset,arrivals)})
    }
    stream.output=(pcm,m)=>{
      if (!m) return fail(Error(name+' '+j+' block '+received/128+' '+stream.state))
      if (count>0) metrics.warm.push(m.ms)
      metrics.compute.push(m.ms)
      metrics.rtt.push(m.roundTrip)
      metrics.overhead.push(m.roundTrip-m.ms)
      metrics.total.push(m.total)
      metrics.heap.add(stream.bytes)
      filtered.set(pcm,count)
      count+=pcm.length
      try { paths[1].push(pcm) } catch(e) { fail(e) }
    }
    async function begin() {
      const ready=await Promise.all([stream.start(name+j),...paths.map(p=>p.reset(done,fail))])
      if (!ready[0]) throw Error(stream.state)
      metrics.init.push(stream.initTime)
      metrics.heap.add(stream.bytes)
      const buffer=ctx.createBuffer(1,x.length,16000)
      buffer.copyToChannel(x,0)
      source=ctx.createBufferSource()
      source.buffer=buffer
      const start=Math.ceil(ctx.currentTime*125+12)*128
      node=new AudioWorkletNode(ctx,'rn-tap',{processorOptions:{start,count:x.length}})
      node.onprocessorerror=()=>fail(Error('render error'))
      node.port.onmessage=({data:d})=>{
        const t=now()
        try {
          if (d.gap || d.drops || d.frame!==start+received || d.pcm.length!==128)
            throw Error('render discontinuity '+JSON.stringify([d.gap,d.drops,d.frame,start+received]))
          arrivals.set(received,t)
          metrics.blocks++
          paths[0].push(d.pcm)
          stream.push(d.pcm)
          received+=d.pcm.length
          node.port.postMessage(d.pcm,[d.pcm.buffer])
        } catch(e) { fail(e) }
      }
      source.connect(node).connect(ctx.destination)
      source.start(start/16000)
    }
    begin().catch(fail)
  })
}

export async function replay(progress=()=>{}) {
  const ctx=new AudioContext({sampleRate:16000})
  const stream=new Stream(()=>{}),paths=[new Detector(),new Detector()]
  try {
    await ctx.resume()
    if (ctx.sampleRate!==16000) throw Error('16 kHz context required')
    await ctx.audioWorklet.addModule('/rn/tap.mjs')
    const clips=await Promise.all(['spk1_snt3','spk1_snt4','spk1_snt5','spk2_snt1','spk2_snt2','spk2_snt3',
      'yes_1000ms','no_1000ms'].map(async id=>{
      const r=await fetch('/assets/'+id+'.wav')
      if (!r.ok) throw Error('Run lab.py prepare')
      return speech((await ctx.decodeAudioData(await r.arrayBuffer())).getChannelData(0))
    }))
    const metrics={init:[],compute:[],warm:[],rtt:[],overhead:[],total:[],heap:new Set(),blocks:0,delivery:[[],[]]}
    const rows=[],cases=fixtures(clips),invalid=[]
    for (const c of cases) {
      progress(rows.length,cases.length,c.name)
      for (let attempt=1;;attempt++) {
        try {
          rows.push(await trial(ctx,stream,paths,c,metrics))
          break
        } catch(e) {
          if (attempt>=4 || !/overflow|frame timeout|render discontinuity/.test(e.message)) throw e
          invalid.push({name:c.name,variant:c.j+1,reason:e.message,
            missingWindows:paths.map(p=>c.x.length/512-p.scores.length)})
        }
      }
    }
    const filter=new Converter(),input=clips[0].slice(0,16000),out=input.slice(),scratch=new Float32Array(480)
    for (let i=0;i<input.length;i+=160) {
      filter.up(input.subarray(i,i+160),scratch)
      filter.down(scratch,out.subarray(i,i+160))
    }
    const paired=rows.filter(r=>r.raw.eligibleMs!==null && r.rn.eligibleMs!==null)
    const summary={blocks:metrics.blocks,blockSize:128,sampleRate:ctx.sampleRate,
      coldMs:metrics.init[0],restartMs:stats(metrics.init.slice(1)),computeMs:stats(metrics.warm),
      rtf:stats(metrics.compute).mean/10,workerRoundTripMs:stats(metrics.rtt),
      transportMs:stats(metrics.overhead),queuedToReturnMs:stats(metrics.total),
      queuePeak:stream.peak,dropped:stream.dropped,heapBytes:[...metrics.heap],
      filterMs:lag(input,out),cleanLagMs:stats(rows.map(r=>r.lagMs).filter(Number.isFinite)),
      pairedDeltaMs:stats(paired.map(r=>r.rn.eligibleMs-r.raw.eligibleMs))}
    for (const [i,key] of ['raw','rn'].entries()) {
      const path=paths[i],values=rows.map(r=>r[key]),delays=values.map(v=>v.eligibleMs).filter(Number.isFinite)
      summary[key]={falseStarts:values.reduce((n,v)=>n+v.falseStarts,0),misses:values.filter(v=>v.miss).length,
        eligibleMs:stats(delays),overBudget:delays.filter(d=>d>=300).length,
        evidenceMs:stats(values.map(v=>v.evidenceMs).filter(Number.isFinite)),
        estimatedMs:stats(values.map(v=>v.estimatedMs).filter(Number.isFinite)),
        sileroMs:stats(path.inference),sileroRttMs:stats(path.transport),
        deliveryMs:stats(metrics.delivery[i]),peak:path.peak,dropped:path.dropped}
    }
    return JSON.parse(JSON.stringify({summary,invalid,rows},(_,v)=>typeof v==='number'?+v.toFixed(5):v))
  } finally {
    stream.stop()
    paths.forEach(p=>p.worker.terminate())
    await ctx.close()
  }
}
