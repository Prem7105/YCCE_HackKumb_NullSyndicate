import {steps,assess,rows,csv,summary,groups} from './trials.js'
const $=id=>document.getElementById(id)
const show=(id,value)=>{if ($(id).textContent!==String(value)) $(id).textContent=value}
const fmt=(x,unit='',n=1)=>Number.isFinite(x) ? x.toFixed(n)+unit : '—'
const bool=x=>x==null ? 'Unknown' : x ? 'On':'Off'
const valid=n=>Number.isSafeInteger(n) && n>=0
const ms=frames=>frames/16
const step=()=>steps[$('test').selectedIndex]
const notice=(text,warn=false)=>{show('notice',text);$('notice').classList.toggle('warn',warn)}
const labels={aec:'Echo cancellation',ns:'Noise suppression',agc:'Auto gain',device:'Device sample rate',
 infer:'Inference',rtt:'Worker round trip',pending:'Pending / peak windows',dropped:'Dropped windows',
 queue:'Playback queue',rejected:'Rejected packets',cuts:'Interruptions',fallback:'Last fallback',
 delay:'Detection delay',software:'Software cut',estimate:'Output estimate',stale:'Stale samples · 64 ms',
 outputRms:'Rendered RMS',referenceRms:'Aligned reference RMS',lag:'Reference delay',correlation:'Correlation',
 residual:'Residual RMS',tail:'Playback tail',fit:'Echo check',accepted:'Last acceptance',
 floor:'Noise floor',threshold:'Energy onset',neuralOn:'Neural onset',matches:'Matched blocks'}
for (const [id,label] of Object.entries(labels)) {
 const item=document.createElement('div'),dt=document.createElement('dt'),dd=document.createElement('dd')
 dt.textContent=label
 dd.id=id
 item.append(dt,dd)
 $('metrics').append(item)
}
const trials=[]
let running=null
const buttons=[...document.querySelectorAll('[data-run]')]
// Only scalar worklet observations may enter Details JSON.
function diagnostics(d) {
 if (!d) return null
 const {micRms,outputRms,referenceRms,delaySamples,correlation,residualRms,echoReason,windowEcho,
        playbackTail,noiseFloor,onsetThreshold,neuralOn,acceptance,probability}=d
 return {micRms,outputRms,referenceRms,delaySamples,correlation,residualRms,echoReason,windowEcho,
         playbackTail,noiseFloor,onsetThreshold,neuralOn,acceptance,probability}
}
let current=null,active=null,build=null,index=0,clipBytes=null,clipCustom=false,starting=false
// Details export only. Never record the actual session token or audio.
const traceEcho=new URLSearchParams(location.hash.slice(1)).get('echoTrace')==='1'
let traceSession=0
function ratio(d) {
 return d?.micRms>1e-7 && Number.isFinite(d.residualRms) ? (d.residualRms/d.micRms)**2 : null
}
function observe(s,d) {
 const history=active?.echoTrace
 if(!history)return
 // At most 64 snapshots per trial. Preserve the most recent 16 s at 4 Hz.
 if(history.length===64)history.shift()
 history.push({sessionIndex:s.traceSession,turn:d.turn,frame:d.frame,outputRms:d.outputRms,
  playbackActive:d.playbackActive,playbackTail:d.playbackTail,queueSamples:d.queueSamples,
  inputGaps:d.inputDiscontinuities,droppedWindows:d.droppedWindows,rejectedScores:d.rejectedScores,
  scoreAgeSamples:d.scoreAgeSamples,workerQueueMs:d.workerQueueMs,probability:d.probability,
  candidateOnsetFrame:d.candidateOnsetFrame,fit:diagnostics(d.diagnostics),
  residualEnergyFraction:ratio(d.diagnostics)})
}
const run=crypto.randomUUID().slice(0,12)
const canRoute=typeof AudioContext.prototype.setSinkId==='function'
const synthetic=navigator.webdriver // automated test results must never be exported as physical evidence
const canvas=$('wave'), pen=canvas.getContext('2d')
function waveform(s) {
 const w=canvas.width,h=canvas.height
 pen.clearRect(0,0,w,h)
 pen.strokeStyle='#ffffff18'
 pen.lineWidth=1
 pen.beginPath()
 for (let i=0;i<w;i+=40) {pen.moveTo(i,0);pen.lineTo(i,h)}
 for (let i=1;i<6;i++) {pen.moveTo(0,h*i/6);pen.lineTo(w,h*i/6)}
 pen.stroke()
 const a=s?.samples
 let sum=0
 if (a) s.analyser.getFloatTimeDomainData(a)
 pen.strokeStyle='#68e8be'
 pen.lineWidth=2
 pen.beginPath()
 for (let i=0;i<(a?.length||2);i++) {
  const x=a?.[i]||0
  sum+=x*x
  pen.lineTo(i*w/((a?.length||2)-1),h/2-Math.max(-1,Math.min(1,x*3))*h*.46)
 }
 pen.stroke()
 const rms=a ? Math.sqrt(sum/a.length):null
 const db=rms ? 20*Math.log10(rms):null
 show('rms','RMS '+fmt(rms,'',4))
 show('db',!a?'— dBFS':!rms?'−∞ dBFS':fmt(db,' dBFS'))
 $('level').style.width=(db==null?0:Math.min(100,Math.max(0,(db+72)/.72)))+'%'
}
function send(s,d,transfer) {
 if (s===current && s.node) s.node.port.postMessage({session:s.id,...d},transfer)
}
function ui() {
 const s=current, ready=s?.ready, hold=s?.state?.mode==='hold', state=s?.state
 const settled=ready && !s.waiting
 const stats=s?.stats,settings=s?.settings
 const live=s?.talking
 const retry=s?.failed && $('vad').value==='neural'
 show('power',s?'Stop microphone':'Start microphone')
 $('power').classList.toggle('stop',!!s)
 show('status',!s?'Mic off':starting?'Starting':ready?'Mic live':'Connecting')
 $('status').classList.toggle('on',!!ready)
 show('identity',s?'Session '+s.id.slice(0,8)+'  /  Turn '+s.turn:'Session —  /  Turn —')
 show('gate',!s?'Gate offline':!settled?'Waiting for gate':!hold?'Hands-free · open':
  s.locked?'Closed · release to reset':state.held?'Hold · open':'Hold · closed')
 show('ack',!state && !s?.waiting?'No acknowledgement':s.waiting?'Pending #'+s.waiting.seq:'ACK #'+state.seq+' · '+state.status)
 show('speaking',live?'Speech active':ready?'Idle':'Offline')
 show('playing',s?.playing?'Playing':s?.queued?'Queued':s?.blocked?'Flushed · new turn needed':'Idle')
 show('rate',s?.ctx? s.ctx.sampleRate.toLocaleString('en-US')+' Hz':'— Hz')
 show('model',!s?'Offline':retry?'Failed':$('vad').value==='adaptive'?'Off':s.model?'Ready':'Loading')
 show('effective',!ready?'—':s.model?'Neural':'Adaptive')
 show('prob',fmt(s?.probability,'',3))
 const fit=stats?.diagnostics
 const metrics={aec:bool(settings?.echoCancellation),ns:bool(settings?.noiseSuppression),
  outputRms:fmt(fit?.outputRms,'',4),referenceRms:fmt(fit?.referenceRms,'',4),
  lag:fit?.delaySamples==null?'—':fmt(ms(fit.delaySamples),' ms',2),correlation:fmt(fit?.correlation,'',3),
  residual:fmt(fit?.residualRms,'',4),tail:bool(fit?.playbackTail),fit:fit?.echoReason??'—',
  accepted:s?.last?.diagnostics?.acceptance??'—',matches:stats?.referenceMatchBlocks??'—',
  floor:fmt(fit?.noiseFloor,'',4),threshold:fmt(fit?.onsetThreshold,'',4),neuralOn:fmt(fit?.neuralOn,'',2),
  agc:bool(settings?.autoGainControl),device:fmt(settings?.sampleRate,' Hz',0),
  infer:fmt(s?.inference,' ms'),rtt:fmt(s?.rtt,' ms'),pending:stats?stats.pendingWindows+' / '+stats.maxPendingWindows:'—',
  dropped:stats?stats.droppedWindows:'—',queue:stats?fmt(ms(stats.queueSamples),' ms'):'—',
  rejected:stats?.rejectedPackets??'—',cuts:s?.interruptions??'—',fallback:s?.fallback??'None',
  delay:fmt(s?.last?.detectionMs,' ms'),software:fmt(s?.last?.softwareMs,' ms'),
  estimate:fmt(s?.last?.estimateMs,' ms'),stale:s?.observing?'Checking…':s?.lastCut?.stale??'—'}
 for (const [id,value] of Object.entries(metrics)) show(id,value)
 $('input').disabled=!!s
 $('output').disabled=!canRoute || !!s
 $('reconnect').disabled=!settled || !!active && active.condition!=='reconnect'
 $('mode').disabled=!!active || !!s && (!settled || live || state?.held)
 for (const id of ['guard','vad']) $(id).disabled=!!active || !!s && !settled
 $('fail').disabled=!s?.model || !settled || !!active && active.condition!=='failure'
 $('retry').disabled=!retry || !settled
 $('talk').disabled=!(s?.press || settled && hold && !state.held)
 $('talk').classList.toggle('active',!!s?.press)
 $('talk').setAttribute('aria-pressed',String(!!s?.press))
 $('play').disabled=!settled || live || !!s?.queued || !!s?.observing || !s?.pcm
 $('flush').disabled=!settled || !s.queued
 $('clip').disabled=!!active || !!s?.queued
 $('trial').disabled=!settled || !!s?.press || live || !!s?.observing || !!s?.finishing || !build
 show('trial',active?'Finish trial':'Begin trial')
 $('test').disabled=!!active
 $('prev').disabled=!!active || $('test').selectedIndex===0
 $('next').disabled=!!active || $('test').selectedIndex===steps.length-1
 for (const button of buttons) {
  button.hidden=!!running
  button.disabled=!settled||!!active||!build||!s.pcm||!!s.queued||!!s.press
 }
 $('saveRun').disabled=!trials.length||!!running||!!active
 $('cancelRun').hidden=!running
 document.querySelector('.layout').inert=!!running
 $('guided').classList.toggle('running',!!running)
 if (active) show('trialStatus','In progress · '+Math.floor((performance.now()-active.started)/1000)+' s · '+
   active.events.length+' starts · '+active.cuts.length+' cuts')
}
async function devices() {
 if (!navigator.mediaDevices) return notice('Open this page on 127.0.0.1 in Chrome.',true)
 const list=await navigator.mediaDevices.enumerateDevices().catch(()=>[])
 for (const [id,kind] of [['input','audioinput'],['output','audiooutput']]) {
  const el=$(id), selected=el.value
  el.replaceChildren(new Option(id==='output' && !canRoute?'System routing only':'System default',''))
  for (const d of list.filter(d=>d.kind===kind && d.deviceId && d.deviceId!=='default')) {
   el.add(new Option(d.label || 'Device '+el.length,d.deviceId))
  }
  el.value=selected
  if (el.selectedIndex<0) el.selectedIndex=0
 }
}
function mute(s) { if (s.gain) s.gain.gain.value=0 }
function stop(message='Microphone stopped.',problem=false,preserve=false) {
 const s=current
 if (!s) return
 mute(s)
 current=null
 starting=false
 clearInterval(s.clock)
 clearInterval(s.meter)
 clearTimeout(s.deadline)
 clearTimeout(s.watch)
 s.worker?.terminate()
 s.stream?.getTracks().forEach(t=>t.stop())
 s.ctx.close().catch(()=>{})
 if (active && !preserve) {
  active.invalid='session_stopped'
  saveTrial(s)
 }
 waveform(null)
 ui()
 notice(message,problem)
 devices()
}
function unsafe(s,reason) {
 if (s===current) stop(reason+' Capture stopped. Restart explicitly.',true)
}
function gate(s,mode,held=false) {
 if (s!==current) return
 mute(s)
 const query=!mode
 const seq=query?0:++s.seq
 s.waiting={seq,mode:mode||'normal',held}
 clearTimeout(s.deadline)
 s.deadline=setTimeout(()=>unsafe(s,'Gate acknowledgement timed out.'),2000)
 send(s,query?{kind:'classroom.query'}:{kind:'classroom.set',v:1,seq,mode,held})
 ui()
}
function acknowledge(s,d) {
 const pending=s.waiting
 if (!pending || d.seq<pending.seq) return
 if (d.v!==1 || d.status!=='ready' || d.seq!==pending.seq || d.mode!==pending.mode || d.held!==pending.held)
  return unsafe(s,'Incompatible or busy gate.')
 clearTimeout(s.deadline)
 s.state=d
 s.waiting=null
 if (!d.seq) return gate(s,$('mode').value)
 if (!d.held) s.locked=false
 if (!s.ready) {
  s.ready=true
  const track=s.stream.getAudioTracks()[0]
  if (track.readyState!=='live') return unsafe(s,'Microphone disconnected.')
  track.enabled=true
  configure(s)
  s.clock=setInterval(()=>send(s,{kind:'playback.stats'}),250)
  s.meter=setInterval(()=>{if (!document.hidden) waveform(s)},80)
  if (active?.condition==='reconnect') active.reconnected=true
 }
 if(active?.controls)active.controls.push({seq:d.seq,mode:d.mode,held:d.held,status:d.status})
 // Once closed is confirmed, exercise the real worklet gate with live input.
 s.gain.gain.value=1
 if (!d.held) notice(d.mode==='hold'?'Hold confirmed. The input meter remains live. Focus Hold to talk and use Space, or press and hold.':'Hands-free confirmed. Speech can interrupt the tutor.')
 ui()
}
function press(token) {
 const s=current
 if (!s?.ready || s.press || s.waiting || s.state.mode!=='hold' || s.state.held || document.hidden) return
 s.press=token
 gate(s,'hold',true)
}
function release(token) {
 const s=current
 if (!s?.press || token!=null && s.press!==token) return
 s.press=null
 gate(s,'hold',false)
}
const talk=$('talk')
talk.onpointerdown=e=>{
 if (e.button!==0 || !e.isPrimary) return
 e.preventDefault()
 talk.focus({preventScroll:true})
 talk.setPointerCapture(e.pointerId)
 press(e.pointerId+1)
}
for (const type of ['pointerup','pointercancel','lostpointercapture']) window.addEventListener(type,e=>release(e.pointerId+1),true)
talk.oncontextmenu=e=>e.preventDefault()
talk.onkeydown=e=>{
 if (['Space','Enter'].includes(e.code)) {e.preventDefault();if (!e.repeat) press(e.code)}
}
window.addEventListener('keyup',e=>release(e.code),true)
talk.onblur=window.onblur=()=>release()
document.addEventListener('visibilitychange',()=>release())
window.onpagehide=()=>stop()

function configure(s) {
 if (!s?.ready) return
 s.failed=false
 send(s,{kind:'vad.config',mode:$('vad').value,echoGuard:$('guard').checked})
 send(s,{kind:'playback.stats'})
}
function fail(s) {
 if (s!==current || s.epoch==null || s.failed) return
 s.failed=true
 s.worker?.terminate()
 s.worker=null
 s.model=false
 s.windows.clear()
 send(s,{kind:'vad.error',epoch:s.epoch,code:'bridge_error'})
 ui()
}
function bridge(s,d) {
 if (d.kind==='vad.stop') {
  if (s.epoch!==d.epoch) return
  s.worker?.terminate()
  s.worker=null
  s.model=false
  s.epoch=null
  s.windows.clear()
  s.probability=s.inference=s.rtt=null
  return
 }
 if (d.kind==='vad.window') {
  if (!s.worker || d.epoch!==s.epoch || !s.model) return
  if (s.windows.size>=8) return fail(s)
  s.windows.set(d.sequence,performance.now())
  try { s.worker.postMessage(d,[d.samples.buffer]) } catch { fail(s) }
  return
 }
 if (d.epoch<=s.latest) return
 s.epoch=s.latest=d.epoch
 s.windows.clear()
 s.model=false
 s.probability=s.inference=s.rtt=null
 try {
  if (!s.worker) {
   const worker=s.worker=new Worker('/vad-worker.js')
   worker.onmessageerror=worker.onerror=()=>{if(worker===s.worker) fail(s)}
   worker.onmessage=({data:r})=>{
    if (s!==current || worker!==s.worker || r.epoch!==s.epoch || r.session!==s.id) return
    if (r.kind==='vad.score') {
     if (!s.windows.has(r.sequence)) return
     s.rtt=performance.now()-s.windows.get(r.sequence)
     s.windows.delete(r.sequence)
     s.probability=r.probability
     s.inference=r.inferenceMs
    } else if (r.kind==='vad.ready') {
     s.model=true
     if (active?.condition==='failure' && active.fallbacks.length) active.recovered=true
    } else if (r.kind!=='vad.error') return
    send(s,r)
   }
  }
  s.worker.postMessage(d)
 } catch { fail(s) }
}

function cut(s,d) {
 const c={turn:d.turn,clause:d.clause,frame:d.frame,offset:d.offset,stale:null,kind:'flush'}
 closeExposure(d,d.frame+d.offset)
 s.lastCut=c
 s.queued=s.playing=false
 if (active) active.cuts.push(c)
 s.observing=++s.watchId
 s.cutTurn=d.turn
 s.tap.port.postMessage({id:s.observing,frame:d.frame+d.offset})
 s.watch=setTimeout(()=>{s.observing=null;ui()},1500)
}
function onEvent(s,d) {
 if (s!==current || d.session!==s.id || d.kind==='level') return
 if (d.kind==='mic') {
  if(active){
   active.micPackets++
   if(s.state?.mode==='hold'&&!s.state.held)active.closedPackets++
  }
  return
 }
 if (d.kind==='classroom.state') return acknowledge(s,d)
 if (d.kind==='vad.fallback') {
  s.failed=true
  s.model=false
  s.fallback=d.reason
  if (active && active.fallbacks.length<100) active.fallbacks.push({reason:d.reason,frame:d.frame})
  notice('Neural fallback · '+d.reason+'. Adaptive detection is active. Use Retry neural to recover.',true)
 } else if (d.kind.startsWith('vad.')) return bridge(s,d)
 else if (d.kind==='playback.stats') {
  s.stats=d
  observe(s,d)
  if (active && d.diagnostics) {
   const a=active.echo
   a.polls++
   if (d.diagnostics.playbackTail) a.tailPolls++
   a.peakOutputRms=Math.max(a.peakOutputRms,d.outputRms)
   a.peakMicRms=Math.max(a.peakMicRms,d.rms)
   a.matchedBlocks=active.reconnected?null:d.referenceMatchBlocks-a.initialMatches
   a.broadbandBlocks=active.reconnected?null:d.rejectedBroadbandBlocks-a.initialBroadband
   if (d.diagnostics.correlation!=null && Math.abs(d.diagnostics.correlation)>Math.abs(a.best?.correlation??0))
    a.best={frame:d.frame,...diagnostics(d.diagnostics),probability:d.probability}
  }
  if (s.finishing) {
   if (d.frame>=s.finishing && !s.observing && !s.talking) saveTrial(s)
   else if (s.talking) s.finishing=0
  }
 } else if (d.kind==='playback.cut') cut(s,d)
 else if (d.kind==='playback.start') {
  s.playing=true
  if(active){
   active.played++
   active.playback.push({turn:d.turn,clause:d.clause,start:d.frame+d.offset,end:null})
  }
 }
 else if (d.kind==='playback.complete') {
  closeExposure(d,d.frame+d.offset+1)
  s.playing=s.queued=false
 }
 else if (d.kind==='playback.overflow') {
  s.queued=false
  if (active) active.invalid='overflow'
  notice('Tutor packet exceeded the queue limit.',true)
 } else if (d.kind==='speech_start' && d.turn>s.turn) {
  const c=s.cutTurn===d.interrupted?.turn && s.lastCut?.frame===d.frame ? s.lastCut:null
  if (c) {c.kind='speech';s.interruptions++}
  s.turn=d.turn
  s.talking=true
  s.queued=s.playing=s.blocked=false
  s.cutTurn=null
  const software=c && valid(d.interrupted.firstSilentSample) ? ms(d.interrupted.firstSilentSample-d.acceptedOnsetFrame):null
  const latency=s.ctx.baseLatency+s.ctx.outputLatency
  const event={turn:d.turn,candidateOnsetFrame:d.candidateOnsetFrame,acceptedOnsetFrame:d.acceptedOnsetFrame,
   decisionFrame:null,cut:c,firstSilentSample:c?d.interrupted.firstSilentSample:null,
   lastNonSilentSample:d.interrupted?.lastNonSilentSample??null,probability:d.diagnostics?.probability??null,
   diagnostics:diagnostics(d.diagnostics),neuralEvidenceEnd:d.neuralEvidenceEnd,
   detector:d.neuralEvidenceEnd==null?'adaptive':'neural',detectionMs:ms(d.detectionDelaySamples),
   softwareMs:software,estimateMs:software!=null && Number.isFinite(latency) ? software+1000*latency:null,
   inferenceMs:s.inference,workerRoundTripMs:s.rtt}
  s.last=event
  if (active) {
   if(active.echoTrace) {
    event.sessionIndex=s.traceSession
    event.residualEnergyFraction=ratio(event.diagnostics)
    event.previousStatsFrame=s.stats?.frame??null
    event.scoreDecisionAgeSamples=valid(d.neuralEvidenceEnd)?d.frame-d.neuralEvidenceEnd:null
    // Keep the preceding poll even when a long trial evicts it from history.
    event.previousPoll=active.echoTrace.at(-1)??null
   }
   if (active.events.length<100) active.events.push(event)
   else active.invalid='event_limit'
  }
 } else if (d.kind==='speech_end' && d.turn===s.turn) {
  s.talking=false
  if (s.last) s.last.decisionFrame=d.decisionFrame
  if (s.state?.held) s.locked=true
  if (!running && active?.condition==='rapid' && active.events.length===1) play(s)
  else if (!active && !s.queued) notice('Speech ended. The tutor can now play on this turn.')
 }
 ui()
}
async function decode(s) {
 s.pcm=null
 const bytes=clipBytes
 if (!bytes) return
 try {
  const decoded=await s.ctx.decodeAudioData(bytes.slice(0))
  if (current!==s || clipBytes!==bytes) return
  const pcm=new Int16Array(Math.min(decoded.length,16000*45))
  const x=decoded.getChannelData(0)
  let peak=0
  for (let i=0;i<pcm.length;i++) {
   pcm[i]=Math.round(Math.max(-1,Math.min(1,x[i]))*24000)
   peak=Math.max(peak,Math.abs(pcm[i]))
  }
  if (peak<100) throw Error()
  s.pcm=pcm
  show('clipInfo',(clipCustom?'Local speech clip':'Windows voice · The solar system')+' · '+(pcm.length/16000).toFixed(1)+' s')
 } catch {
  show('clipInfo','Cannot decode this clip. Choose a short, audible local speech clip.')
 }
 ui()
}
function playable(s) {
 if (!s?.ready || s.talking || s.queued || s.observing || !s.pcm) return false
 if (s.turn && !s.blocked) return true
 notice('The production queue needs a completed turn. '+(s.state.mode==='hold'?'Hold the talk button, say “Ready for the next lesson”, then release.':'Say “Ready for the next lesson” and pause.')+' When the turn ends, try again.',true)
 return false
}
function play(s) {
 if (s!==current || !playable(s)) return
 const audio=s.pcm.slice()
 s.queued=true
 send(s,{kind:'pcm',turn:s.turn,clause:++s.clause,audio,end:true},[audio.buffer])
 ui()
}
async function start() {
 if (current) return
 if (!navigator.mediaDevices?.getUserMedia || !window.AudioWorkletNode) return notice('Use a recent Chrome browser on the localhost URL.',true)
 starting=true
 let context
 try { context=new AudioContext({sampleRate:16000,latencyHint:'interactive'}) }
 catch {starting=false;return notice('Could not open a 16 kHz audio context.',true)}
 const s=current={traceSession:++traceSession,ctx:context,id:crypto.randomUUID(),
  windows:new Map(),latest:0,seq:0,turn:0,clause:0,interruptions:0,watchId:0}
 ui()
 notice('Waiting for microphone permission. Audio stays on this device.')
 try {
  const ctx=s.ctx
  await ctx.resume()
  if (s!==current) return
  if (ctx.sampleRate!==16000 || ctx.state!=='running') throw Error('Audio unavailable')
  if ($('output').value) await ctx.setSinkId($('output').value)
  if (s!==current) return
  const stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,
   noiseSuppression:true,autoGainControl:false,...($('input').value?{deviceId:{exact:$('input').value}}:{})}})
  if (s!==current) {stream.getTracks().forEach(t=>t.stop());return}
  s.stream=stream
  const track=stream.getAudioTracks()[0]
  track.enabled=false
  s.settings=track.getSettings()
  track.onended=()=>unsafe(s,'Microphone disconnected.')
  devices()
  await Promise.all([ctx.audioWorklet.addModule('/audio.js'),ctx.audioWorklet.addModule('/tap.js')])
  if (s!==current) return
  const node=s.node=new AudioWorkletNode(ctx,'duplex',{outputChannelCount:[1]})
  const tap=s.tap=new AudioWorkletNode(ctx,'cut-tap',{outputChannelCount:[1]})
  s.gain=ctx.createGain()
  mute(s)
  s.analyser=ctx.createAnalyser()
  s.analyser.fftSize=1024
  s.samples=new Float32Array(1024)
  s.source=ctx.createMediaStreamSource(stream)
  s.source.connect(s.analyser).connect(s.gain).connect(node).connect(tap).connect(ctx.destination)
  node.onprocessorerror=tap.onprocessorerror=()=>unsafe(s,'Audio processor failed.')
  node.port.onmessage=({data})=>onEvent(s,data)
  tap.port.onmessage=({data})=>{
   if (s!==current || data.id!==s.observing) return
   clearTimeout(s.watch)
   s.lastCut.stale=data.count
   s.observing=null
   ui()
  }
  ctx.onstatechange=()=>{if (s.ready && ctx.state!=='running') unsafe(s,'Audio suspended.')}
  starting=false
  send(s,{kind:'session.init',previousSession:null})
  gate(s)
  await decode(s)
 } catch(e) {
  unsafe(s,e.name==='NotAllowedError'?'Device permission denied. Allow microphone access in Chrome.':
   e.name==='NotFoundError'?'Audio device unavailable. Select a different device.':'Audio setup failed ('+e.name+').')
 }
}
$('power').onclick=()=>current?stop():start()
$('reconnect').onclick=()=>{stop('Reconnecting…',false,true);start()}
$('mode').onchange=()=>{if (current?.ready) gate(current,$('mode').value);ui()}
$('vad').onchange=()=>{configure(current);ui()}
$('guard').onchange=()=>{if (current?.ready) send(current,{kind:'vad.config',echoGuard:$('guard').checked})}
$('play').onclick=()=>play(current)
$('flush').onclick=()=>{
 const s=current
 s.blocked=true
 s.queued=s.playing=false
 send(s,{kind:'playback.flush',reason:'provider_failure',turn:s.turn})
 notice('Provider failure sent. Complete another speech turn to play the tutor again.')
 ui()
}
$('retry').onclick=()=>{configure(current);notice('Retry requested. Waiting for a fresh worker epoch.');ui()}
$('fail').onclick=()=>fail(current)
$('clip').onchange=async()=>{
 const file=$('clip').files[0]
 if (!file) return
 if (file.size>12*1024*1024) return notice('Choose a speech clip under 12 MB.',true)
 clipCustom=true
 clipBytes=await file.arrayBuffer()
 show('clipInfo','Local clip · up to 45 seconds · first channel only')
 if (current?.ctx) decode(current)
}
navigator.mediaDevices?.addEventListener('devicechange',devices)

function progress() {
 const k=$('test').selectedIndex
 show('progress',String(k+1).padStart(2,'0')+' / '+steps.length)
 $('steps').replaceChildren(...steps.map((item,i)=>{
  const bar=document.createElement('i')
  bar.className=i===k?'here':trials.some(t=>t.condition===item.id && !t.invalid)?'done':''
  return bar
 }))
}
function choose(i) {
 $('test').selectedIndex=i
 const item=step()
 $('truth').value=item.truth
 $('review').value='auto'
 show('instruction',item.text)
 show('trialStatus',item.tutor?'Requires a completed speech turn. Begin starts the tutor.':'Begin when ready, then finish to save. Repeat as needed.')
 progress()
 ui()
}
function closeExposure(d,end) {
 const p=active?.playback.at(-1)
 if(p&&p.turn===d.turn&&p.clause===d.clause&&p.end===null)p.end=end
}
function beginTrial(s,item=step()) {
 if (trials.length>=500) return notice('500 trials saved. Export and reload before continuing.',true)
 if (item.mode!==s.state.mode) return notice('Choose '+(item.mode==='hold'?'Hold to talk':'Hands-free')+' in Audio controls, then begin.',true)
 if (s.queued) return notice('Wait for playback to end or flush it before starting a new trial.',true)
 if (item.tutor && !playable(s)) {
  if (!s.pcm) notice('Choose a permitted local tutor clip before this trial.',true)
  return
 }
 if (!s.stats || $('vad').value==='neural' && !s.model && !s.failed)
  return notice('Wait for the detector to report readiness.',true)
 if (item.id==='failure' && !s.model) return notice('Select neural VAD and wait for the model to become ready.',true)
 active={id:++index,condition:item.id,lang:item.lang,expected:item.expected,tutor:item.tutor,mode:item.mode,
  started:performance.now(),detector:s.model?'neural':'adaptive',echoGuard:$('guard').checked,
  events:[],cuts:[],fallbacks:[],played:0,playback:[],baseline:s.stats.rejectedPackets,
  micPackets:0,closedPackets:0,controls:[],initialGaps:s.stats.inputDiscontinuities,
  startedFrame:Math.round(s.ctx.currentTime*s.ctx.sampleRate),baseLatency:s.ctx.baseLatency??null,
  outputLatency:s.ctx.outputLatency??null,
  echo:{polls:0,tailPolls:0,peakOutputRms:0,peakMicRms:0,best:null,matchedBlocks:null,broadbandBlocks:null,
        initialMatches:s.stats.referenceMatchBlocks,initialBroadband:s.stats.rejectedBroadbandBlocks},
  reconnected:false,recovered:false,processing:{echoCancellation:s.settings.echoCancellation,
    noiseSuppression:s.settings.noiseSuppression,autoGainControl:s.settings.autoGainControl,sampleRate:s.settings.sampleRate,
    channelCount:s.settings.channelCount??null,contextRate:s.ctx.sampleRate}}
 if(traceEcho) {
  active.echoTrace=[]
  observe(s,s.stats)
 }
 notice(item.text)
 if (item.tutor) play(s)
 ui()
}
function saveTrial(s) {
 const t=active
 active=null
 s.finishing=0
 t.truth=$('truth').value
 t.durationMs=Math.round(performance.now()-t.started)
 t.endFrame=t.reconnected?null:s.stats?.frame??null
 t.inputDiscontinuities=t.reconnected||s.stats?.inputDiscontinuities==null||t.initialGaps==null?null:
  s.stats.inputDiscontinuities-t.initialGaps
 t.playbackMs=t.playback.length&&t.playback.every(p=>p.end!==null)?
  ms(t.playback.reduce((n,p)=>n+p.end-p.start,0)):null
 delete t.initialGaps
 delete t.started
 t.rejected=t.reconnected ? null:Math.max(0,(s.stats?.rejectedPackets??t.baseline)-t.baseline)
 delete t.baseline
 delete t.echo.initialMatches
 delete t.echo.initialBroadband
 if (t.tutor && !t.played) t.invalid='no_tutor_output'
 if (t.condition==='reconnect' && !t.reconnected) t.invalid='no_reconnect'
 if (t.condition==='failure' && !t.recovered) t.invalid='no_retry_recovery'
 if (t.condition==='reconnect' && t.events.length) t.invalid='mixed_session_events'
 if (t.events.some(e=>e.decisionFrame==null)) t.invalid='incomplete_speech'
 assess(t,$('review').value)
 trials.push(t)
 report()
 progress()
 show('trialStatus','Trial '+t.id+' · '+(t.invalid||t.result)+'. Repeat this step or choose Next.')
 $('review').value='auto'
 ui()
}
$('trial').onclick=()=>{
 const s=current
 if (!active) return beginTrial(s)
 if ($('review').value==='false' && !active.events.length) return notice('There was no speech start to label false.',true)
 // End on a stats barrier after preceding worklet events have been delivered.
 s.finishing=Math.max(1,Math.floor(s.ctx.currentTime*16000))
 send(s,{kind:'playback.stats'})
 ui()
}
for (const item of steps) $('test').add(new Option(item.name,item.id))
$('test').onchange=()=>choose($('test').selectedIndex)
$('prev').onclick=()=>choose($('test').selectedIndex-1)
$('next').onclick=()=>choose($('test').selectedIndex+1)
function row(values) {
 const tr=document.createElement('tr')
 for (const value of values) tr.insertCell().textContent=value
 return tr
}
function report() {
 const info=summary(trials)
 show('count',trials.length+' saved')
 if (trials.length) show('totals',info.valid+' valid · '+(trials.length-info.valid)+' excluded · '+
  info.falseStarts+' false activations · '+info.misses+' missed activations')
 const names=['Detection','Software cut','Output estimate']
 $('summary').replaceChildren(...info.metrics.map(([n,...values],i)=>row([names[i],n,...values.map(x=>fmt(x,' ms'))])))
 $('history').replaceChildren(...trials.slice(-12).reverse().map(t=>{
  const stale=t.cuts.length && t.cuts.every(c=>c.stale!=null)?t.cuts.reduce((n,c)=>n+c.stale,0):'—'
  return row([t.id,t.condition,t.result,t.events.length,t.cuts.length,stale,t.fallbacks.length])
 }))
 for (const id of ['json','detail','csv']) $(id).disabled=!trials.length
}
function download(kind) {
 const runId=(synthetic?'synthetic-':'physical-')+(build.dirty?'dirty-':'clean-')+run
 const data=rows(trials,build,runId)
 if (synthetic) for (const r of data) r.source='synthetic'
 const isCsv=kind==='csv'
 const content=isCsv?csv(trials,data):JSON.stringify(kind==='json'?data:{
  v:1,sha:build.sha,dirty:build.dirty,run_id:runId,source:synthetic?'synthetic':'physical',
  sample_rate:16000,calibrated:false,post_cut_observation_frames:1024,trials},null,2)
 const url=URL.createObjectURL(new Blob([content],{type:isCsv?'text/csv':'application/json'}))
 const a=document.createElement('a')
 a.href=url
 a.download='session-'+runId+'-'+kind+(isCsv?'.csv':'.json')
 a.click()
 setTimeout(()=>URL.revokeObjectURL(url),1000)
}
for (const id of ['json','detail','csv']) $(id).onclick=()=>download(id)
choose(0)
report()
devices()
waveform(null)
fetch('/build.json').then(r=>r.json()).then(b=>{
 build=b
 show('build',b.sha.slice(0,8)+(b.dirty?' · dirty':''))
 ui()
}).catch(()=>notice('Build metadata unavailable. Restart the local server.',true))
fetch('/tutor.wav').then(r=>{if (!r.ok) throw Error();return r.arrayBuffer()}).then(bytes=>{
 if (clipCustom) return
 clipBytes=bytes
 if (current) decode(current)
}).catch(()=>show('clipInfo','Windows voice unavailable. Choose a permitted local speech clip.'))

// Optional operator-started batches. No artificial turns or speech decisions.
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))
const frame=s=>Math.round(s.ctx.currentTime*s.ctx.sampleRate)
function promptUser(text,hint='Keep this tab in front.'){
 show('cue',text)
 show('runInfo',hint)
}
async function runGroup(key){
 if(running||active||!current?.ready)return
 const group=groups[key],job=running={key}
 const startIndex=trials.length
 $('guided').scrollIntoView({block:'center'})
 document.activeElement.blur()
 ui()
 const check=()=>{
  if(job!==running||!current||document.hidden)throw Error('Group stopped. Completed attempts are preserved.')
 }
 async function until(fn,timeout=6000,reason='Timed out waiting for the audio device.'){
  const deadline=performance.now()+timeout
  for(;;){
   check()
   if(fn())return
   if(performance.now()>deadline)throw Error(reason)
   await sleep(50)
  }
 }
 async function countdown(text,seconds,finish=()=>false){
  const end=performance.now()+seconds*1000
  promptUser(text)
  await until(()=>{
   const left=Math.ceil((end-performance.now())/1000)
   if(left<=0||finish())return true
   show('runInfo',left+' s remaining · Keep this tab visible.')
   return false
  },(seconds+2)*1000)
 }
 async function barrier(s){
  const prior=s.stats,at=frame(s)
  send(s,{kind:'playback.stats'})
  await until(()=>s.stats!==prior&&s.stats.frame>=at)
 }
 async function idle(s){
  await until(()=>!s.talking&&!s.waiting&&!s.observing,12000,'Still hearing speech. Wait for a pause, then retry this group.')
 }
 async function setup(s,item){
  await idle(s)
  if(s.state.mode!==item.mode){
   $('mode').value=item.mode
   gate(s,item.mode)
   await until(()=>!s.waiting&&s.state.mode===item.mode)
  }
  if(s.failed&&$('vad').value==='neural')configure(s)
  await until(()=>s.stats&&($('vad').value==='adaptive'||s.model||s.failed))
  if(item.tutor&&(!s.turn||s.blocked)){
   const turn=s.turn
   try{
    if(item.mode==='hold'){
     press('warmup')
     await until(()=>!s.waiting&&s.state.held)
    }
    promptUser('Say “Ready for the next lesson” and pause.', 'Warm-up only. Tutor playback needs a completed turn.')
    await until(()=>s.turn>turn&&!s.talking,22000,'No completed warm-up. Check the selected microphone.')
   }finally{release('warmup')}
   await idle(s)
  }
  await barrier(s)
  await idle(s)
 }
 async function audible(s,t,n){
  await until(()=>t.played>=n||!s.queued,4000,'No tutor response. Check the local voice.')
  if(t.played<n)throw Error('No audible tutor clause.')
 }
 async function stopClip(s){
  if(!s.queued)return
  $('flush').onclick()
  await barrier(s)
  await idle(s)
 }
 async function interrupt(s,t,item){
  t.cues=[]
  for(let i=0;i<t.expected;i++){
   if(i)play(s)
   await audible(s,t,i+1)
   promptUser('Listen first…','Wait for the command to appear.')
   await until(()=>!s.playing||frame(s)-t.playback[i].start>=19200)
   if(!s.playing)break
   t.cues.push({frame:frame(s),turn:s.turn})
   promptUser((item.volume==='low'?'Say softly: ':'Say now: ')+item.command,
    item.id==='rapid'?'Pause after each command. The next reply starts automatically.':'Say it once, then pause.')
   await until(()=>!s.playing,7000,'No interruption detected.').catch(e=>{
    if(e.message!=='No interruption detected.')throw e
   })
   const missed=s.playing
   promptUser('Pause now.','Checking the output and waiting for speech to end.')
   if(missed)await stopClip(s)
   await barrier(s)
   await idle(s)
   if(missed||t.events.length!==i+1||!t.events[i].cut)break
  }
 }
 async function control(s,t,item){
  if(item.id==='reconnect'){
   promptUser('Reconnecting the microphone. Stay silent.')
   stop('Reconnecting…',false,true)
   await start()
   await until(()=>current!==s&&current.ready&&!current.waiting&&current.stats&&current.model,10000)
   await countdown('Say “Can you hear me?” Leave hold closed.',4)
   await barrier(current)
   t.checks={fresh:current.id!==s.id,closed:current.state.mode==='hold'&&!current.state.held,
    noCapture:!t.micPackets&&!t.events.length,ready:current.model}
   return
  }
  await audible(s,t,1)
  if(item.id==='release'){
   promptUser('Wait. The lab will press and release hold automatically.')
   await sleep(900);check()
   press('timed')
   await until(()=>!s.waiting&&s.state.held)
   promptUser('Keep saying “one two three four five six seven eight”.','Continue speaking when hold closes.')
   await until(()=>s.talking||!s.playing,9500,'No speech while held.')
   await sleep(800);check()
   const midSpeech=s.talking
   release('timed')
   await until(()=>!s.waiting&&!s.state.held)
   await countdown('Hold closed. Keep speaking.',2)
   t.checks={midSpeech,end:t.events.length===1&&valid(t.events[0].decisionFrame),closed:!s.talking&&!s.state.held,
    noLeak:!t.closedPackets,cut:t.cuts.length===1&&t.cuts[0].kind==='speech'&&t.cuts[0].stale===0}
  }else if(item.id==='provider'){
   await countdown('Listen without speaking. Testing provider failure.',2)
   await barrier(s)
   const before=s.stats
   t.providerTurn=s.turn
   await stopClip(s)
   const after=s.stats
   await countdown('Wait while the lab checks for old playback.',1)
   await barrier(s)
   t.checks={queue:before.queueSamples>0&&after.queueSamples===0,stable:after.renderedSamples===s.stats.renderedSamples,
    cut:t.cuts.length===1&&t.cuts[0].kind==='flush'&&t.cuts[0].stale===0,model:s.model,quiet:!t.events.length}
  }else if(item.id==='recovery'){
   const prior=trials.at(-1)
   await countdown('Listen to the new reply without speaking.',s.pcm.length/16000+2,()=>!s.playing)
   t.checks={newTurn:s.turn>prior.providerTurn,completed:!s.playing&&!t.cuts.length,noSpeech:!t.events.length,model:s.model}
  }
 }
 try{
  for(const [i,item] of group.entries()){
   const s=current
   check()
   show('runStep',(i+1)+' / '+group.length+' · '+item.name)
   promptUser('Please wait. Preparing the next trial.')
   await setup(s,item)
   if(item.setup)await countdown(item.setup,7)
   else if(item.cue)await countdown('Get ready. Wait for the signal.',3)
   $('truth').value=item.truth
   $('review').value='auto'
   beginTrial(s,item)
   const t=active
   if(!t)throw Error('Trial could not start. Check the microphone and tutor clip.')
   t.group=key
   t.volume=item.volume??null
   if(key==='controls')await control(s,t,item)
   else if(item.command)await interrupt(s,t,item)
   else if(item.tutor){
    await audible(s,t,1)
    await countdown(item.cue||'Listen only. Do not speak.',s.pcm.length/16000+3,()=>!s.playing)
    await countdown('Stay quiet for the playback tail.',4)
   }else await countdown(item.cue,10)
   const live=current
   promptUser('Pause now. Saving this trial.')
   await idle(live)
   await barrier(live)
   await idle(live)
   if(active!==t)throw Error('Session ended.')
   saveTrial(live)
   await sleep(300)
  }
  show('runStep','Group complete')
  promptUser('Saved '+(trials.length-startIndex)+' trials.','Choose the next group or export the session. Report any missed prompts or unintended sounds.')
 }catch(error){
  if(active&&current){
   active.invalid='group_interrupted'
   stop('Interrupted attempt preserved.',true)
  }
  show('runStep','Group paused')
  promptUser(error.message,'Saved trials remain available for export.')
 }finally{
  running=null
  ui()
 }
}
for(const button of buttons)button.onclick=()=>runGroup(button.dataset.run)
$('cancelRun').onclick=()=>stop('Group ended.')
$('saveRun').onclick=()=>download('detail')
