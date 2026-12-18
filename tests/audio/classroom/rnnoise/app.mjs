import {Stream} from '/rn/stream.mjs'
import {rms,replay,stats} from './replay.mjs'

const el=id=>document.getElementById(id)
const mic=el('mic'),toggle=el('enhance'),compare=el('replay')
let current

function meter(index) {
  const bar=document.querySelectorAll('meter')[index]
  const text=document.querySelectorAll('output')[index]
  const levels=[]
  return {
    add(x) {
      levels.push(Math.max(-96,20*Math.log10(rms(x))))
      if (levels.length>240) levels.shift()
    },
    clear() { levels.length=0 },
    draw() {
      bar.value=levels.at(-1)??-96
      text.value=levels.length?bar.value.toFixed(1):'—'
      return levels.length?levels.slice().sort((a,b)=>a-b)[Math.floor(levels.length/10)].toFixed(1):'—'
    }
  }
}
const original=meter(0),enhanced=meter(1)

function render() {
  const s=current?.stream
  const m=current?.metrics
  if (s?.state!=='ready') enhanced.clear()
  el('floor').textContent=original.draw()+' / '+enhanced.draw()+' dBFS'
  el('model').textContent=s?.state??'Disabled'
  el('queue').textContent=s?[s.queue.length,s.peak,s.dropped+(current.gaps||0)].join(' / '):'—'
  el('speed').textContent=s?.state==='ready' && m?
    m.ms.toFixed(2)+' / '+m.roundTrip.toFixed(2)+' ms':'—'
}

export function stop(message='Microphone off') {
  const s=current
  current=null
  if (s) {
    clearInterval(s.interval)
    s.stream.stop()
    if (s.tap) { s.tap.port.onmessage=null; s.tap.disconnect() }
    s.source?.disconnect()
    s.media?.getTracks().forEach(t=>t.stop())
    s.ctx?.close()
  }
  mic.textContent='Start microphone'
  compare.disabled=toggle.checked=false
  toggle.disabled=true
  el('status').textContent=message
  el('rates').textContent='—'
  original.clear()
  render()
}

export async function start() {
  if (current) return
  const s=current={stream:new Stream((pcm,m)=>{
    if (m) {
      enhanced.add(pcm)
      s.metrics={ms:m.ms,roundTrip:m.roundTrip}
    }
  })}
  compare.disabled=true
  mic.textContent='Stop microphone'
  el('status').textContent='Requesting microphone…'
  try {
    const ctx=s.ctx=new AudioContext({sampleRate:16000})
    if (ctx.sampleRate!==16000) throw Error('16 kHz context required')
    await ctx.resume()
    await ctx.audioWorklet.addModule('/rn/tap.mjs')
    if (current!==s) return
    const media=await navigator.mediaDevices.getUserMedia({audio:{
      channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:false}})
    if (current!==s) { media.getTracks().forEach(t=>t.stop()); return }
    s.media=media
    const track=media.getAudioTracks()[0]
    const disconnect=()=>{ if (current===s) stop('Microphone disconnected') }
    track.onended=disconnect
    media.oninactive=disconnect
    const tap=s.tap=new AudioWorkletNode(ctx,'rn-tap',{processorOptions:{}})
    tap.onprocessorerror=disconnect
    tap.port.onmessage=({data:d})=>{
      if (s!==current) return
      if (d.gap) return disconnect()
      if (d.drops!==(s.gaps||0)) {
        s.gaps=d.drops
        s.stream.fail('capture gap')
      }
      original.add(d.pcm)
      s.stream.push(d.pcm)
      tap.port.postMessage(d.pcm,[d.pcm.buffer])
    }
    s.source=ctx.createMediaStreamSource(media)
    s.source.connect(tap).connect(ctx.destination)
    s.interval=setInterval(render,150)
    toggle.disabled=false
    el('status').textContent='Capturing · output muted'
    el('rates').textContent=(track.getSettings().sampleRate??'unknown')+' → '+ctx.sampleRate+' → 48000 Hz'
    return track
  } catch(e) { if (s===current) stop(e.message) }
}
mic.onclick=()=>current?stop():start()
window.addEventListener('pagehide',()=>stop())
toggle.onchange=async()=>{
  const s=current
  if (!s) return
  s.metrics=null
  if (toggle.checked) await s.stream.start('mic')
  else s.stream.stop()
  render()
}

function show({rows,summary,invalid}) {
  const table=document.createElement('table')
  const header=table.createTHead().insertRow()
  for (const label of ['Condition','Trials','False starts','Misses','Median eligibility (ms)']) {
    const th=document.createElement('th')
    th.textContent=label
    header.append(th)
  }
  const body=table.createTBody()
  for (const name of new Set(rows.map(r=>r.name))) {
    const group=rows.filter(r=>r.name===name)
    const pair=fn=>['raw','rn'].map(k=>fn(group.map(r=>r[k]))).join(' → ')
    const tr=body.insertRow()
    for (const v of [name,group.length,pair(a=>a.reduce((n,v)=>n+v.falseStarts,0)),
      pair(a=>a.filter(v=>v.miss).length),
      pair(a=>stats(a.map(v=>v.eligibleMs).filter(Number.isFinite))?.p50.toFixed(1)??'—')])
      tr.insertCell().textContent=v
  }
  const note=document.createElement('p')
  note.textContent='Original → RNNoise. Starts during speech overlap may be caused by either voice. '+
    'Clean signal lag '+summary.cleanLagMs.p50+' ms. Retried trials '+invalid.length+'.'
  el('results').replaceChildren(note,table)
}
compare.onclick=async()=>{
  mic.disabled=compare.disabled=true
  el('results').replaceChildren()
  const status=el('progress')
  status.textContent='Loading audio…'
  try {
    show(await replay((n,total,name)=>{status.textContent=(n+1)+' / '+total+' · '+name}))
    status.textContent='Comparison complete'
  } catch(e) { status.textContent=e.message }
  finally { mic.disabled=compare.disabled=false }
}
