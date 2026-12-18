import {replay} from './replay.mjs'
import {Stream} from '/rn/stream.mjs'
import {start,stop} from './app.mjs'

const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))
function assert(value,msg) { if (!value) throw Error(msg) }

async function until(predicate) {
  for (let i=0;i<150;i++) {
    if (predicate()) return
    await sleep(40)
  }
  throw Error('condition timed out')
}

// Test-only worker entry point. Exercise the same integrity and timeout checks.
function inject(fault) {
  const code=`
    import '${location.origin}/rn/worker.mjs'
    const fetchAsset=self.fetch.bind(self)
    self.fetch=async (path,opts)=>{
      if (!path.endsWith('.wasm')) return fetchAsset(new URL(path,'${location.origin}'),opts)
      if ('${fault}'==='missing') return new Response(null,{status:404})
      const body=await (await fetchAsset(new URL(path,'${location.origin}'),opts)).arrayBuffer()
      new Uint8Array(body)[50000]^=1
      return new Response(body)
    }
  `
  return URL.createObjectURL(new Blob([code],{type:'text/javascript'}))
}

export async function safety() {
  const checks=[]
  for (const [fault,reason] of [['missing','missing'],['corrupt','integrity']]) {
    const url=inject(fault)
    const stream=new Stream(()=>{}, {factory:()=>new Worker(url,{type:'module'})})
    try {
      assert(!await stream.start('asset') && stream.state.includes(reason),fault+' '+stream.state)
      checks.push(stream.state)
    } finally {stream.stop();URL.revokeObjectURL(url)}
  }
  const script=URL.createObjectURL(new Blob([`
    onmessage=({data:d})=>{
      if (d.kind==='init') postMessage({...d,kind:'ready'})
      else if (d.session==='crash') throw Error('test crash')
    }
  `],{type:'text/javascript'}))
  const sample=new Float32Array(160).fill(.02)
  let raw=0,frames=0
  const stream=new Stream((x,m)=>{
    if (m) frames++
    else {assert(x.every(v=>v===sample[0]),'bypass changed');raw++}
  })
  const normal=stream.factory
  try {
    stream.factory=()=>new Worker(script)
    for (const [fault,reason] of [['crash','worker error'],['stall','frame timeout']]) {
      assert(await stream.start(fault),'fault worker start')
      stream.push(sample)
      await until(()=>stream.state.includes(reason))
      checks.push(stream.state)
    }
    assert(raw===2,'bypass count')
    stream.factory=normal
    assert(await stream.start('recovered'),'reinitialize')
    stream.push(new Float32Array(640))
    await until(()=>frames===4)
    checks.push('fresh worker after failure')
    for (let i=0;i<10;i++) {
      const loading=stream.start('toggle'+i)
      stream.stop()
      assert(!await loading,'superseded init')
    }
    assert(await stream.start('next'),'repeated init')
    stream.push(sample)
    await until(()=>frames===5)
    checks.push('rapid toggles and repeated init')
  } finally { stream.stop();URL.revokeObjectURL(script) }
  try {
    const track=await start()
    assert(track,'fake microphone unavailable')
    document.querySelector('#enhance').click()
    await until(()=>document.querySelector('#model').textContent==='ready' &&
      document.querySelectorAll('output')[1].value!=='—')
    track.stop()
    track.dispatchEvent(new Event('ended'))
    assert(document.querySelector('#enhance').disabled &&
      document.querySelector('#model').textContent==='Disabled','track ended')
    checks.push('fake microphone levels and simulated disconnect')
  } finally { stop() }
  return checks
}

async function soak() {
  const frame=Float32Array.from({length:160},(_,i)=>.025*Math.sin(Math.PI*i/16))
  let count=0
  const stream=new Stream(()=>{})
  try {
    assert(await stream.start('soak'),'soak init')
    const initial=stream.bytes
    let peak=initial
    await new Promise((resolve,reject)=>{
      stream.output=(pcm,m)=>{
        if (!m) return reject(Error('soak '+stream.state+' at '+count))
        peak=Math.max(peak,stream.bytes)
        if (++count===6000) return resolve()
        queueMicrotask(()=>stream.push(frame))
      }
      stream.push(frame)
    })
    return {frames:count,initial,peak,final:stream.bytes}
  } finally {stream.stop()}
}

export async function run() {
  const result=await replay()
  result.checks=await safety()
  result.soak=await soak().catch(e=>({error:e.message}))
  return result
}
