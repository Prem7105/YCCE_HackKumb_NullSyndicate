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
  let cacheHits = 0, cacheMisses = 0, ttsAvoided = 0, sttCombined = 0, retrievalResolved = false
  const ms = n => Math.round(n)+' ms'
  const canvas = el('levels'), pen = canvas.getContext('2d')
  // One entry per question. A snapshot replaces its earlier copy (including retries).
  const turns = new Map(), prompts = new Map()
  function question(text) {
    // Never include the spoken question in session.json.
    prompts.set(turn, text.slice(0,120))
    if (prompts.size > 64) prompts.delete(prompts.keys().next().value)
    renderUsage()
  }
  const fields = ['input_tokens','output_tokens','total_tokens','cached_tokens','reasoning_tokens']
  const count = n => Number.isSafeInteger(n) && n >= 0 ? n : null
  const display = n => n == null ? '—' : n.toLocaleString('en-IN')
  const duration = n => Number.isFinite(n) ? ms(n) : '—'
  const label = s => typeof s === 'string' && /^[a-zA-Z0-9._:/-]{1,100}$/.test(s) ? s : '—'
  const meter = document.querySelector('.live-meter')
  const report = document.querySelector('.turn-report')
  meter.onclick = () => el('details').click()
  const live = (id,value) => { el(id).textContent = value }
  new MutationObserver(() => live('holdStatus',el('classroomHoldStatus').textContent || 'Unavailable'))
    .observe(el('classroomHoldStatus'),{childList:true,characterData:true,subtree:true})
  function capabilities(features) {
    live('contextStatus',features?.context_v1 === true ? 'Available' : 'Disabled')
    live('retrievalStatus',features?.context_v1 === true ? 'Awaiting query' : 'Unavailable')
  }
  function sumUsage(rows) {
    const calls = rows.flatMap(r => r.calls)
    const complete = rows.length && rows.every(r => r.reported)
    return Object.fromEntries(fields.map(k => [k,complete && calls.every(c => c[k] != null)
      ? calls.reduce((sum,c) => sum+c[k],0) : null]))
  }
  function ledger(rows) {
    if (!Array.isArray(rows)) return
    for (const r of rows) {
      if (r?.session_id !== session || !count(r.turn_id) || r.turn_id > turn) continue
      const row = turns.get(r.turn_id)
      if (!row || (row.reported && r.completion_status === 'pending')) continue
      if (row.calls.length && !Array.isArray(r.attempts)) continue
      row.route = label(r.route)
      if (r.turn_id === turn) live('routeLive',r.local_bypass === true ? 'Local' : retrievalResolved ? 'RAG + LLM' : 'LLM')
      row.status = label(r.completion_status)
      row.calls = (Array.isArray(r.attempts) ? r.attempts : []).filter(a => a && typeof a === 'object').map(a => ({
        provider:label(a.provider),model:label(a.model),status:label(a.status),retry:a.retry === true,
        ...Object.fromEntries(fields.map(k => [k,count(a.usage?.[k])]))
      }))
      row.reported = row.status !== 'pending' && (row.calls.length > 0 || (r.local_bypass === true && Array.isArray(r.attempts)))
    }
    renderUsage()
  }
  function measure(key,value) {
    const row = turns.get(turn)
    if (!row || row[key] != null || !Number.isFinite(value) || value < 0) return
    row[key] = Math.round(value*100)/100
    const target = {stt_final_ms:'sttLive',first_token_ms:'llmLive',tts_first_chunk_ms:'ttsLive',
      detection_ms:'vadLive',software_cut_ms:'softwareCutLive',cut_estimate_ms:'cutLive'}[key]
    if (target) live(target,duration(value))
    renderUsage()
  }
  function stage(name,metrics) {
    const key = {'stt.final':'stt_final_ms','llm.first_token':'first_token_ms',
      'llm.first_clause':'first_clause_ms','pcm.received':'server_pcm_ms'}[name]
    if (key) measure(key,metrics.since_speech_end_ms)
    if (name === 'tts.first_pcm') measure('tts_first_chunk_ms',metrics.elapsed_ms)
    if (name === 'stt.connected') {
      live('providerLive','STT connected')
      live('sttStatus','Connected')
    }
    if (name === 'llm.started') live('llmStatus',label(metrics.provider)+' active')
    if (name === 'llm.first_token') live('llmStatus',label(metrics.provider)+' responding')
    if (name === 'tts.started') live('ttsStatus','Sarvam active')
    if (name === 'tts.first_pcm') live('ttsStatus','PCM received')
    if (name === 'retrieval.finished') live('retrievalStatus',label(metrics.status))
    if (name === 'retrieval.finished' && metrics.status === 'resolved') {
      retrievalResolved = true
      if (el('routeLive').textContent === 'LLM') live('routeLive','RAG + LLM')
    }
    if (name === 'optimizations.configured') {
      live('knowledgeLive',metrics.knowledge_cache === true ? 'Ready' : 'Disabled')
      live('ttsCacheLive',metrics.tts_audio_cache === true ? 'Ready' : 'Disabled')
      live('sttBatchLive',metrics.stt_pcm_batch === true ? '0' : 'Disabled')
    }
    if (name === 'knowledge.cache.hit' || name === 'knowledge.cache.miss' ||
        name === 'tts.cache.hit' || name === 'tts.cache.miss') {
      const hit = name.endsWith('.hit')
      if (hit) cacheHits++; else cacheMisses++
      live(name.startsWith('knowledge') ? 'knowledgeLive' : 'ttsCacheLive',hit ? 'Hit' : 'Miss')
      live('cacheRatioLive',Math.round(100*cacheHits/(cacheHits+cacheMisses))+'% ('+(cacheHits+cacheMisses)+')')
      if (name === 'tts.cache.hit') live('ttsAvoidedLive',String(++ttsAvoided))
    }
    if (name === 'stt.end.sent' && Number.isSafeInteger(metrics.pcm_chunks) &&
        Number.isSafeInteger(metrics.pcm_writes) && metrics.pcm_chunks >= metrics.pcm_writes) {
      sttCombined += metrics.pcm_chunks-metrics.pcm_writes
      live('sttBatchLive',String(sttCombined))
    }
    if (name === 'provider.failed') {
      const service = label(metrics.stage)
      const failure = label(metrics.code)
      live('providerLive',service+' '+failure)
      const target = service.startsWith('tts') ? 'ttsStatus' :
        ['chat','llm','generation'].includes(service) ? 'llmStatus' :
        service === 'stt' ? 'sttStatus' : null
      if (target) live(target,failure)
    }
  }
  function failure(stage,code) {
    const service = label(stage)
    if (!['stt','tts','chat','llm','generation'].includes(service)) return
    const failureCode = label(code)
    live('providerLive',service+' '+failureCode)
    live(service === 'stt' ? 'sttStatus' : service === 'tts' ? 'ttsStatus' : 'llmStatus',failureCode)
  }
  function fileUsage() {
    const rows = [...turns.values()]
    return {session,totals:sumUsage(rows),call_count:rows.reduce((n,r)=>n+r.calls.length,0),
      questions:rows.map(r => ({...r,tokens:sumUsage([r])}))}
  }
  function renderUsage() {
    const rows = [...turns.values()], latest = turns.get(turn), totals = sumUsage(rows)
    const known = rows.flatMap(r => r.calls).map(c => c.total_tokens).filter(n => n != null)
    const shown = totals.total_tokens == null && known.length
      ? display(known.reduce((a,b) => a+b,0))+' reported' : display(totals.total_tokens)
    meter.textContent = 'Render '+duration(latest?.render_ms)+' · '+shown+' tokens'
    live('inputLive',display(totals.input_tokens))
    live('outputLive',display(totals.output_tokens))
    report.querySelector('strong').textContent = 'Session · '+rows.length+' questions · '+rows.reduce((n,r)=>n+r.calls.length,0)+' calls'
    const tokens = u => 'In '+display(u.input_tokens)+' · Out '+display(u.output_tokens)+' · Total '+display(u.total_tokens)
    report.querySelector('p').textContent = tokens(totals)+' · Cached '+display(totals.cached_tokens)+' · Reasoning '+display(totals.reasoning_tokens)
    const list = report.querySelector('ol')
    if (!el('panel').open) return
    const items = rows.slice(-64).reverse().map(r => {
      const li = element('li')
      li.append(element('b','Q'+r.turn+' · '+r.route+' · '+r.status),
        element('div',prompts.get(r.turn) || ''),
        element('div',tokens(sumUsage([r]))),
        element('small','From speech end · STT final '+duration(r.stt_final_ms)+' · First token '+duration(r.first_token_ms)+
          ' · First clause '+duration(r.first_clause_ms)+' · Server PCM '+duration(r.server_pcm_ms)),
        element('small','Render '+duration(r.render_ms)+' · Output estimate '+duration(r.output_estimate_ms)+
          ' · TTS request to PCM '+duration(r.tts_first_chunk_ms)),
        element('small','VAD detection '+duration(r.detection_ms)+' · Software cut '+duration(r.software_cut_ms)+' · Cut estimate '+duration(r.cut_estimate_ms)))
      for (const [i,c] of r.calls.entries()) li.append(element('div',
        '#'+(i+1)+' '+c.provider+' / '+c.model+(c.retry?' · retry':'')+' · '+c.status+' · '+tokens(c)+
        ' · Cached '+display(c.cached_tokens)+' · Reasoning '+display(c.reasoning_tokens)))
      return li
    })
    list.replaceChildren(...items)
  }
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
    if (values.modelReady === true) live('neuralStatus','Ready')
    if (values.modelReady === false) live('neuralStatus','Unavailable')
    if (typeof values.echoGuard === 'boolean') live('echoStatus',values.echoGuard ? 'Active' : 'Inactive')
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
    if (Number.isSafeInteger(counters.local_bypass)) live('llmAvoidedLive',String(counters.local_bypass))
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
    prompts.clear()
    turns.clear()
    session = id
    log = []
    samples = []
    visualSkews = []
    stats = {}
    timeouts = interruptions = turn = 0
    cacheHits = cacheMisses = ttsAvoided = sttCombined = 0
    retrievalResolved = false
    end = started = null
    level(null)
    begin(0)
    for (const id of ['sttLive','llmLive','ttsLive','vadLive','softwareCutLive','cutLive']) live(id,'—')
    for (const id of ['routeLive','knowledgeLive','ttsCacheLive','sttBatchLive','llmAvoidedLive','ttsAvoidedLive','cacheRatioLive']) live(id,'—')
    live('providerLive','Connecting')
    for (const id of ['sttStatus','llmStatus','ttsStatus','contextStatus','retrievalStatus','neuralStatus','echoStatus']) live(id,'Waiting')
    show('cut','—')
    show('timing','Waiting for audio timing')
    detail({input:replay?'Replay':'Microphone',staleSamples:null,queueDepth:null,staleRenderedSamplesSource:'Unavailable without independent output measurement',sttFinalServerMs:null,llmFirstClauseServerMs:null,ttsFirstPcmServerMs:null,usage:null})
    record('session.open',{mode:stats.input})
  }
  function begin(t) {
    if (end && started == null) { interruptions++; record('reply.interrupted') }
    turn = t
    retrievalResolved = false
    if (turn) live('routeLive','—')
    for (const id of ['sttLive','llmLive','ttsLive','vadLive','softwareCutLive','cutLive']) live(id,'—')
    if (turn) turns.set(turn,{turn,route:'—',status:'pending',calls:[],reported:false})
    renderUsage()
    show('cut','—')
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
    live('ttfaP50Live',quantile(.5))
    live('ttfaP95Live',quantile(.95))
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
    measure('render_ms',1000*(seconds(d)-end.sec))
    const source = audible == null ? 'buffer estimate' : 'output timestamp'
    const n = audible == null ? 1000*(seconds(d)-end.sec+ctx.baseLatency+ctx.outputLatency) : audible-end.at
    if (Number.isFinite(n) && n >= 0) {
      measure('output_estimate_ms',n)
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
    if (verified) live('cutLive',duration(d.cutoff_ms)+' verified')
    if (verified) record('cutoff',d)
    else if (ctx && Number.isSafeInteger(d.acceptedOnsetFrame) && d.acceptedOnsetFrame >= 0 &&
             Number.isSafeInteger(d.interrupted?.firstSilentSample) && d.interrupted.firstSilentSample >= 0) {
      const detectionSamples = Number.isSafeInteger(d.detectionDelaySamples) ? d.detectionDelaySamples :
        Number.isSafeInteger(d.candidateOnsetFrame) ? d.acceptedOnsetFrame-d.candidateOnsetFrame : null
      const detectionDelayMs = detectionSamples != null && detectionSamples >= 0 ? detectionSamples/16 : null
      const acceptedOnsetToSilenceMs = Math.max(0,d.interrupted.firstSilentSample-d.acceptedOnsetFrame)/16
      measure('detection_ms',detectionDelayMs)
      measure('software_cut_ms',acceptedOnsetToSilenceMs)
      const cutoffEstimateMs = acceptedOnsetToSilenceMs+1000*(ctx.baseLatency+ctx.outputLatency)
      if (Number.isFinite(cutoffEstimateMs)) {
        measure('cut_estimate_ms',cutoffEstimateMs)
        show('cut',ms(cutoffEstimateMs)+' est. from accepted onset')
        detail({detectionDelayMs,acceptedOnsetToSilenceMs,cutoffEstimateMs,
          cutoffSource:'Output buffer estimate from accepted VAD onset; includes browser latency estimate',
          detectionDelaySource:'Candidate to accepted VAD onset'})
        record('cutoff',{...d,detectionDelayMs,acceptedOnsetToSilenceMs,cutoffEstimateMs,
          cutoff_ms:cutoffEstimateMs,source:'accepted onset estimate'})
      }
    }
  }
  el('save').onclick = () => download('session.json',JSON.stringify({clock:'performance.now (ms)',log,usage:fileUsage()},null,2),'application/json')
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
  return {question,ledger,renderUsage,measure,stage,failure,capabilities,reset,begin,record,level,detail,usage,speechEnd,first,cutoff,cancelReply,stop(){clearTimeout(timer);level(null);live('providerLive','Offline')}}
})()
