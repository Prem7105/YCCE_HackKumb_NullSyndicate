'use strict'
const el = id => document.getElementById(id)
const show = (id,value) => { el(id).textContent = value }
function element(tag,text='',className='') {
  const node = document.createElement(tag)
  node.textContent = text
  node.className = className
  return node
}
function download(name,data,type) {
  const a = document.createElement('a')
  const url = URL.createObjectURL(new Blob([data],{type:type+';charset=utf-8'}))
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url),2000)
}
async function copyText(button,text) {
  try {
    await navigator.clipboard.writeText(text)
    button.textContent = 'Copied'
  } catch { button.textContent = 'Select and copy manually' }
}
const HUD = (() => {
  let log = [], samples = [], visualSkews = [], stats = {}, levels = [], timeouts = 0, interruptions = 0
  let session, turn, end, started, timer
  const ms = n => Math.round(n)+' ms'
  const canvas = el('levels'), pen = canvas.getContext('2d')
  function level(value) {
    if (value == null) levels = []
    else levels.push(Math.min(52,Math.max(0,value*360)))
    if (levels.length > 80) levels.shift()
    pen.clearRect(0,0,500,56)
    pen.fillStyle = '#712ab4'
    levels.forEach((h,i) => pen.fillRect(494-(levels.length-i-1)*6,28-h/2,3,h))
  }
  function detail(values) {
    Object.assign(stats,values)
    show('stats',JSON.stringify(stats,null,2))
  }
  // Only measured fields are shareable. Never serialize arbitrary messages.
  function record(event,d={}) {
    if (!/^[a-zA-Z. _-]{1,48}$/.test(event)) return
    const row = {event,session,turn:d.turn ?? turn,ms:performance.now()}
    // Public diagnostics are bounded codes/status, never provider messages.
    if (Number.isInteger(d.status) && d.status >= 100 && d.status <= 599) row.status = d.status
    for (const field of ['code','stage','reason','error_type']) {
      if (typeof d[field] === 'string' && /^[a-zA-Z0-9_.-]{1,64}$/.test(d[field])) row[field] = d[field]
    }
    for (const k of ['clause','frame','offset','revision','ttfa_ms','cutoff_ms','cut','commit','visible','audible','skew',
      'turns','local_bypass','llm_calls','cancelled_calls','retried_calls','total_tokens','unknown_usage','server_ms','since_speech_end_ms','render_ttfa_ms','input_queue','output_queue','stale_dropped','rejected_receipts','probability','inferenceMs','scoreAgeSamples','pendingWindows','droppedWindows','rejectedScores','referenceMatchBlocks','echoGuard','modelReady','queueDepth','queueSamples','rejectedPackets','underruns','renderedSamples','firstSilentSample','lastNonSilentSample','candidateOnsetFrame','acceptedOnsetFrame','detectionDelaySamples','detectionDelayMs','acceptedOnsetToSilenceMs','cutoffEstimateMs','staleSamples','input_tokens','output_tokens','cost','stt_ms','llm_ms','tts_ms','sequence']) {
      if (Number.isFinite(d[k]) || typeof d[k] === 'boolean') row[k] = d[k]
    }
    for (const k of ['firstSilentSample','lastNonSilentSample']) {
      if (Number.isSafeInteger(d.interrupted?.[k]) && d.interrupted[k] >= 0) row[k] = d.interrupted[k]
      else if (d.interrupted?.[k] === null) row[k] = null
    }
    if (event.startsWith('scene.')) row.scene = [session,row.turn,d.clause].join('/')
    for (const k of ['lang','detected','source','provider','route','mode','effectiveMode','requestedMode','fallbackReason']) {
      if (typeof d[k] === 'string' && /^[\w .-]{1,40}$/.test(d[k])) row[k] = d[k]
    }
    if (event === 'scene.paint' && Number.isFinite(d.skew)) {
      row.abs_skew_ms = Math.abs(d.skew)
      visualSkews.push(row.abs_skew_ms)
      if (visualSkews.length > 200) visualSkews.shift()
      const sorted = visualSkews.slice().sort((a,b)=>a-b)
      const quantile = p => { const i=p*(sorted.length-1), j=Math.floor(i); return sorted[j]+(i-j)*(sorted[Math.ceil(i)]-sorted[j]) }
      detail({lastPaintSkewMs:d.skew,visualP50Ms:quantile(.5),visualP95Ms:quantile(.95),visualSamples:sorted.length,visualSource:'rAF paint proxy'})
    }
    if (event === 'packet.drop' || event === 'scene.drop') detail({[event]:(stats[event] || 0)+1})
    if (log.length >= 20000) log.shift()
    log.push(row)
  }
  function usage(value) {
    if (!value || typeof value !== 'object') return
    const counters = {}
    for (const k of ['turns','local_bypass','llm_calls','cancelled_calls','retried_calls']) if (Number.isSafeInteger(value[k]) && value[k]>=0) counters[k]=value[k]
    const providers = Object.create(null)
    for (const [name,counts] of Object.entries(value.providers || {})) {
      if (!/^[\w.-]{1,40}$/.test(name) || !counts || typeof counts !== 'object') continue
      const clean = {}
      for (const k of ['input_tokens','output_tokens','total_tokens','unknown_usage']) {
        if (counts[k] === null || Number.isSafeInteger(counts[k]) && counts[k]>=0) clean[k] = counts[k]
      }
      providers[name] = clean
      record('usage.provider',{...clean,provider:name,source:'server counters'})
    }
    detail({usage:{...counters,providers}})
    record('usage.counters',{...counters,source:'server counters'})
  }
  function reset(id,replay) {
    session = id
    log = []
    samples = []
    visualSkews = []
    stats = {}
    timeouts = interruptions = turn = 0
    end = started = null
    level(null)
    begin(0)
    show('cut','—')
    show('timing','Waiting for audio timing')
    detail({input:replay?'Replay':'Microphone',staleSamples:null,queueDepth:null,staleRenderedSamplesSource:'Unavailable without independent output measurement',sttFinalServerMs:null,llmFirstClauseServerMs:null,ttsFirstPcmServerMs:null,usage:null})
    record('session.open',{mode:stats.input})
  }
  function begin(t) {
    if (end && started == null) { interruptions++; record('reply.interrupted') }
    turn = t
    end = started = null
    clearTimeout(timer)
    show('ttfa','—')
    summary()
  }
  function summary() {
    const a = samples.slice().sort((x,y) => x-y)
    function quantile(p) {
      if (!a.length) return '—'
      const i = p*(a.length-1), j = Math.floor(i)
      return ms(a[j]+(i-j)*(a[Math.ceil(i)]-a[j]))
    }
    show('ttfaP50',quantile(.5))
    show('ttfaP95',quantile(.95))
    show('ttfaCount',a.length+' sample'+(a.length === 1 ? '' : 's'))
    show('summary','Recent browser output TTFA · '+a.length+'/20 · p50 '+quantile(.5)+' · p95 '+quantile(.95)+' · timeouts '+timeouts+' · interrupted '+interruptions)
  }
  function seconds(d) { return (d.frame+(d.offset ?? 0))/16000 }
  function output(ctx,d) {
    const ts = ctx.getOutputTimestamp?.()
    return ts?.performanceTime && Number.isFinite(seconds(d)) ?
      ts.performanceTime+1000*(seconds(d)-ts.contextTime) : null
  }
  function speechEnd(ctx,d) {
    if (!Number.isFinite(seconds(d))) { show('timing','VAD frame unavailable'); return }
    end = {sec:seconds(d),at:performance.now()-1000*(ctx.currentTime-seconds(d))}
    timer = setTimeout(() => {
      if (started != null) return
      timeouts++
      end = null
      show('ttfa','Timeout')
      record('reply.timeout')
      summary()
    },15000)
  }
  function first(ctx,d) {
    const audible = output(ctx,d)
    if (!end || started != null) return audible
    started = performance.now()
    clearTimeout(timer)
    const source = audible == null ? 'buffer estimate' : 'output timestamp'
    const n = audible == null ? 1000*(seconds(d)-end.sec+ctx.baseLatency+(ctx.outputLatency || 0)) : audible-end.at
    if (Number.isFinite(n) && n >= 0) {
      show('ttfa',ms(n)+(audible == null ? ' est.' : ' output'))
      show('timing','TTFA · '+source+' from VAD end (browser clock)')
      record('first',{...d,audible,ttfa_ms:n,source})
      if (audible != null) {
        samples.push(n)
        if (samples.length > 20) samples.shift()
        summary()
      }
    }
    return audible
  }
  function cancelReply() {
    clearTimeout(timer)
    if (end && started == null) { interruptions++; show('ttfa','Cancelled'); summary() }
    end = null
    record('reply.cancelled')
  }
  function cutoff(d,ctx) {
    const verified = d.verified === true && Number.isFinite(d.cutoff_ms) && d.cutoff_ms >= 0
    show('cut',verified ? ms(d.cutoff_ms)+' verified' : '—')
    if (verified) record('cutoff',d)
    else if (ctx && Number.isSafeInteger(d.acceptedOnsetFrame) && d.acceptedOnsetFrame >= 0 &&
             Number.isSafeInteger(d.interrupted?.firstSilentSample) && d.interrupted.firstSilentSample >= 0) {
      const detectionSamples = Number.isSafeInteger(d.detectionDelaySamples) ? d.detectionDelaySamples :
        Number.isSafeInteger(d.candidateOnsetFrame) ? d.acceptedOnsetFrame-d.candidateOnsetFrame : null
      const detectionDelayMs = detectionSamples != null && detectionSamples >= 0 ? detectionSamples/16 : null
      const acceptedOnsetToSilenceMs = Math.max(0,d.interrupted.firstSilentSample-d.acceptedOnsetFrame)/16
      const cutoffEstimateMs = acceptedOnsetToSilenceMs+1000*((ctx.baseLatency || 0)+(ctx.outputLatency || 0))
      if (Number.isFinite(cutoffEstimateMs)) {
        show('cut',ms(cutoffEstimateMs)+' est. from accepted onset')
        detail({detectionDelayMs,acceptedOnsetToSilenceMs,cutoffEstimateMs,
          cutoffSource:'Output buffer estimate from accepted VAD onset; includes browser latency estimate',
          detectionDelaySource:'Candidate to accepted VAD onset'})
        record('cutoff',{...d,detectionDelayMs,acceptedOnsetToSilenceMs,cutoffEstimateMs,
          cutoff_ms:cutoffEstimateMs,source:'accepted onset estimate'})
      }
    }
  }
  el('save').onclick = () => download('session.json',JSON.stringify({clock:'performance.now (ms)',log},null,2),'application/json')
  el('saveVisual').onclick = () => {
    // Member 05's visual_sync.py consumes a normalized event array on a single browser clock.
    const kinds = {'vad.speech_start':'vad.speech_start','cutoff':'vad.cutoff','visual.expected':'visual.expected','playback.start':'playback.start','playback.cut':'playback.cut','server.playback.cut':'playback.cut','playback.complete':'playback.complete','scene.paint':'visual.paint'}
    const timing = ['candidateOnsetFrame','acceptedOnsetFrame','firstSilentSample','lastNonSilentSample',
      'detectionDelaySamples','detectionDelayMs','acceptedOnsetToSilenceMs','cutoffEstimateMs']
    const events = log.filter(row=>kinds[row.event] && (row.event==='vad.speech_start' || row.event==='cutoff' || Number.isSafeInteger(row.clause))).map(row=>({
      kind:kinds[row.event],session:row.session,turn:row.turn,clause:row.clause,
      frame:row.frame,offset:row.offset,clock_id:'browser-'+row.session,
      time_ms:row.event==='playback.start' ? (row.audible ?? null) : row.event==='scene.paint' ? (row.visible ?? null) : row.ms,
      source:row.event==='scene.paint' ? 'rAF paint proxy' : row.event==='playback.start' ? (row.audible == null ? 'unavailable' : 'output timestamp estimate') : (row.source || 'browser event'),
      ...Object.fromEntries(timing.filter(k=>Number.isFinite(row[k]) || row[k] === null).map(k=>[k,row[k]]))
    }))
    download('visual-evidence.json',JSON.stringify(events,null,2),'application/json')
  }
  return {reset,begin,record,level,detail,usage,speechEnd,first,cutoff,cancelReply,stop(){clearTimeout(timer);level(null)}}
})()
