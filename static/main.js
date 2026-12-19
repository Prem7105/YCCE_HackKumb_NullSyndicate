'use strict'
let current
let reconnectTimer, recovery, attempts = 0
const presets = {
  'Binary search':'binary search, sorted array, midpoint, low, high',
  Electricity:'current, resistance, voltage, Ohm, ampere',
  Mechanics:'velocity, acceleration, force, momentum'
}
function elapsed(s) {
  const n = s.start == null ? 0 : Math.floor((performance.now()-s.start)/1000)
  return [Math.floor(n/60),n%60].map(v => String(v).padStart(2,'0')).join(':')
}
function send(s,event,fields={}) {
  if (s && s === current && s.ws?.readyState === 1)
    s.ws.send(JSON.stringify({event,...(s.strict ? {session:s.id} : {}),...fields}))
}
function logLine(s,who,text,kind='',replace=null) {
  const log = el('log')
  const follow = log.scrollHeight-log.scrollTop-log.clientHeight < 45
  const article = replace || element('article')
  const head = element('div')
  head.append(element('b',who),element('time',elapsed(s)))
  article.className = kind
  const speaker = {'You':'student','You (typed)':'student','Aaroh':'tutor','Aaroh (completed)':'tutor'}[who]
  if (speaker) article.dataset.speaker = speaker
  else delete article.dataset.speaker
  article.replaceChildren(head)
  let rest = String(text)
  // Match literal terms without interpreting transcript text as HTML or a regex.
  while (rest) {
    const lower = rest.toLowerCase()
    let index = rest.length, size = 0
    for (const term of s.terms) {
      const at = lower.indexOf(term.toLowerCase())
      if (at >= 0 && at < index) { index = at; size = term.length }
    }
    article.append(rest.slice(0,index))
    if (size) article.append(element('mark',rest.slice(index,index+size)))
    rest = rest.slice(index+size)
  }
  if (!replace) {
    el('empty')?.remove()
    log.append(article)
  }
  if (follow) log.scrollTop = log.scrollHeight
  el('latest').hidden = follow
  return article
}
function interrupt(s) {
  for (const clause of s.clauses?.values() || []) {
    if (clause.state === 'started') {
      Notes.add({turn:s.turn,clause:clause.clause,incomplete:true})
      clause.state = 'cut'
    }
  }
  if (s.legacyStarted) Notes.add({turn:s.turn,clause:s.playing?.clause,incomplete:true})
  s.legacyStarted = false
  s.playing = null
  Visuals.onPlaybackCut()
}
function closeSession(s,message='Ended',recovering=false) {
  // Late callbacks from an older session (its AudioContext closing, its track ending,
  // a failed start) must not cancel the reconnect already scheduled for the next one.
  if (!s || current !== s) return
  clearTimeout(reconnectTimer)
  reconnectTimer = null
  if (!recovering) { recovery = null; attempts = 0 }
  Classroom.close(s)
  current = null
  interrupt(s)
  Notes.metadata(el('topic').textContent,elapsed(s))
  clearInterval(s.clock)
  clearInterval(s.statsClock)
  clearTimeout(s.stableTimer)
  cancelAnimationFrame(s.meterFrame)
  clearTimeout(s.connectTimeout)
  clearTimeout(s.hintTimer)
  clearTimeout(s.vadRetryTimer)
  s.worker?.terminate()
  s.windows?.clear()
  s.stream?.getTracks().forEach(t => { t.onended = null; t.stop() })
  s.busy = false
  s.speechActive = false
  if (s.node) { s.node.onprocessorerror = null; s.node.port.onmessage = null; s.node.disconnect() }
  s.inputGate?.disconnect()
  s.outputGate?.disconnect()
  s.analyser?.disconnect()
  if (s.ws) { s.ws.onclose = s.ws.onmessage = s.ws.onerror = null; s.ws.close() }
  if (s.ctx) {
    s.ctx.onstatechange = null
    if (s.ctx.state && s.ctx.state !== 'closed') s.ctx.close()
  }
  HUD.stop()
  HUD.record('session.close')
  if (typeof Dashboard !== 'undefined') Dashboard.ended()
  el('status').className = ''
  show('status','Offline')
  show('activity',message)
  show('vad','Off')
  show('detector','Off')
  show('detectorHud','Off')
  el('retryVad').disabled = true
  el('play').onclick = null
  show('notice','Starting sends speech and questions to Sarvam. Use a headset.')
  for (const id of ['go','clip']) el(id).disabled = false
  el('go').hidden = false
  el('stop').hidden = el('mute').hidden = true
  el('mute').setAttribute('aria-pressed','false')
  for (const id of ['apply','play','hint','mode']) el(id).disabled = true
  show('modeStatus','Start a session to enable available learning modes.')
  if (!recovering) el('clip').value = ''
  if (!recovering) el('clip').onchange()
  if (s.pending) show('ack','Update unconfirmed')
}
function retryConnection(s,event={}) {
  if (current !== s) return
  if (s.replay || [1003,1007,1008,1009,1010,4001,4003,4401,4403].includes(event.code)) return closeSession(s,'Connection closed. Start again.')
  if (s.ready) {
    const confirmed = s.termsConfirmed || !s.reconnecting || !recovery
    recovery = {terms:confirmed ? s.terms.slice() : recovery.terms,topic:confirmed ? (s.vocabularyTopic || 'Open lesson') : recovery.topic,lang:el('lang').value,muted:s.stream?.getAudioTracks()[0]?.enabled === false}
    interrupt(s)
    Notes.metadata(el('topic').textContent,elapsed(s))
    Notes.archive()
  }
  recovery ||= {terms:[],topic:'Open lesson',lang:el('lang').value,muted:false}
  closeSession(s,'Connection lost',true)
  if (attempts >= 5) {
    show('status','Failed')
    show('activity','Unable to reconnect after five attempts')
    show('go','Retry connection')
    el('stop').hidden = false
    return
  }
  const delay = 500 * 2 ** attempts++
  show('status','Reconnecting '+attempts+'/5')
  show('activity','Connection lost · starting a fresh session')
  el('go').hidden = el('clip').disabled = true
  el('stop').hidden = false
  reconnectTimer = setTimeout(() => { reconnectTimer = null; start(true) },delay)
}
function ready(s,d) {
  if (s.ready) return
  clearTimeout(s.connectTimeout)
  if (d.session != null) {
    s.id = d.session
    s.strict = true
    HUD.reset(s.id,s.replay)
    Visuals.reset(s.id,0)
  }
  const track = s.stream?.getAudioTracks()[0]
  if (track && track.readyState !== 'live') return closeSession(s,'Microphone disconnected')
  if (s.ctx.state !== 'running') return closeSession(s,'Audio suspended. Start again.')
  s.ready = true
  if (typeof Dashboard !== 'undefined') Dashboard.session(s.id)
  Classroom.begin(s,d.features?.context_v1)
  Notes.session(s.id)
  s.stableTimer = setTimeout(() => { if (current === s && s.ready) { attempts = 0; recovery = null } },10000)
  s.start = performance.now()
  HUD.record('ready',{provider:d.provider})
  HUD.capabilities(d.features)
  HUD.record('visuals',{mode:el('visual').checked ? 'enabled' : 'disabled'})
  s.clock = setInterval(() => show('timer',elapsed(s)),500)
  // Each connection owns a fresh worklet with no previous session.
  if (s.strict) {
    s.node.port.postMessage({kind:'session.init',session:s.id,previousSession:null})
    show('detector','Detecting capabilities')
    show('detectorHud','Checking')
    s.node.port.postMessage({kind:'vad.config',session:s.id,mode:'neural',neuralOn:0.6,neuralOff:0.35})
  } else { show('detector','Legacy energy'); show('detectorHud','Energy') }
  el('threshold').oninput()
  if (s.strict) s.statsClock = setInterval(() => s.node.port.postMessage({kind:'playback.stats',session:s.id}),1000)
  el('lang').onchange()
  if (!s.replay && !s.ctx.createGain) return closeSession(s,'Microphone input control unavailable')
  if (!s.replay) {
    s.inputGate = s.ctx.createGain()
    s.inputGate.gain.value = Classroom.preferred() ? 0 : 1
    s.source.connect(s.inputGate)
    s.inputGate.connect(s.node)
  } else s.source.connect(s.node)
  if (s.strict) Classroom.query(s)
  const gate = s.ctx.createGain?.()
  if (gate?.gain) {
    s.outputGate = gate
    s.node.connect(gate)
    gate.connect(s.ctx.destination)
  } else s.node.connect(s.ctx.destination)
  if (s.ctx.createAnalyser) {
    const analyser = s.ctx.createAnalyser()
    analyser.fftSize = 256
    ;(s.outputGate || s.node).connect(analyser)
    const values = new Float32Array(analyser.fftSize)
    let last = 0
    function sample(t) {
      if (current !== s) { analyser.disconnect(); return }
      if (t-last >= 50) {
        analyser.getFloatTimeDomainData(values)
        const rms = Math.sqrt(values.reduce((sum,n) => sum+n*n,0)/values.length)
        HUD.level(Math.max(rms,s.inputRms || 0))
        last = t
      }
      s.meterFrame = requestAnimationFrame(sample)
    }
    s.analyser = analyser
    s.meterFrame = requestAnimationFrame(sample)
  }
  show('status',s.replay ? 'Replay' : 'Live')
  el('status').className = s.replay ? '' : 'live'
  show('activity',s.replay ? 'WAV replay' : s.reconnecting ? 'Connection restored · fresh session' : 'Listening')
  show('notice',s.replay ? 'No microphone · Run clip in Settings' : s.reconnecting ? 'Previous session notes preserved · new session' : 'Interrupt anytime · Alt + M to mute')
  show('vad','Listening')
  el('mute').hidden = s.replay
  if (s.reconnecting && recovery?.muted && track) { track.enabled = false; show('mute','Unmute mic'); show('status','Muted'); el('status').className = '' }
  if (track?.enabled === false) Classroom.mute(s)
  el('mute').setAttribute('aria-pressed',String(track?.enabled === false))
  el('play').disabled = !s.replay
  el('apply').disabled = false
  s.modes = d.features?.modes === true
  s.hints = d.features?.hints === true
  s.mode = 'tutor'
  el('practice').hidden = false
  el('mode').disabled = !s.modes
  show('modeStatus',s.modes ? 'Choose a mode. Ask for a topic or say next step in Viva.' : 'Learning modes unavailable on this server.')
  if (s.strict) send(s,'snapshot')
  const settings = track?.getSettings()
  const device = settings ? 'Echo cancellation '+(settings.echoCancellation ?? 'unknown')+' · Noise suppression '+(settings.noiseSuppression ?? 'unknown') : 'Replay · no microphone'
  show('device',device)
  HUD.detail({device})
  if (el('terms').value.trim() || el('subject').value !== 'Open lesson') applyTerms()
}
function applyTerms() {
  const s = current
  if (!s?.ready || s.pending) return
  const raw = el('terms').value.trim()
  const terms = raw ? raw.split(',').map(x => x.trim()) : []
  if (terms.length > 50 || terms.some(t => !t || [...t].length > 64)) return show('ack','Use up to 50 nonempty terms of 1–64 characters.')
  if (new Set(terms.map(t => t.toLowerCase())).size !== terms.length) return show('ack','Remove duplicate terms.')
  const topic = el('subject').value
  s.pending = {terms,topic,revision:++s.revision}
  el('apply').disabled = true
  show('ack','Pending · '+(terms.join(', ') || 'clear vocabulary'))
  HUD.record('terms',s.pending)
  send(s,'terms',s.pending)
}
function receive(s,d) {
  if (typeof d?.kind !== 'string') return
  if (d.kind === 'ready') return ready(s,d)
  if (!s.ready && d.kind === 'error') return closeSession(s,d.text || 'Connection failed')
  const answer = ['visual','card','pcm','playback.end','transcript.partial','transcript.final','clause','correction'].includes(d.kind)
  if (!s.ready || ((d.session != null || s.strict) && d.session !== s.id) ||
      ((answer || d.turn != null) && d.turn !== s.turn)) return HUD.record('packet.drop',d)
  if (answer && s.cancelledTurn === d.turn) return HUD.record('packet.drop',d)
  if (d.kind === 'pcm' || d.kind === 'playback.end') {
    if (s.strict && (!Number.isSafeInteger(d.clause) || d.clause < 0 || (d.end != null && typeof d.end !== 'boolean'))) return HUD.record('packet.drop',d)
    const bytes = Uint8Array.from(atob(d.audio ?? ''),c => c.charCodeAt(0))
    const pcm = new Int16Array(bytes.buffer)
    const packet = {kind:'pcm',turn:d.turn,audio:pcm}
    if (d.session != null) packet.session = d.session
    if (d.clause != null) Object.assign(packet,{clause:d.clause,end:d.kind === 'playback.end' || d.end === true})
    s.node.port.postMessage(packet,[pcm.buffer])
    if (!s.pcm && d.kind === 'pcm') {
      s.pcm = true
      HUD.record('pcm.first',d)
      if (s.end != null) HUD.detail({firstPcmAfterVadMs:Math.round(performance.now()-s.end)})
    }
    if (d.text && d.clause != null) clauseText(s,d)
    return
  }
  HUD.record(d.kind,d)
  switch (d.kind) {
    case 'playback.cut':
      if (d.reason === 'provider_failure' && d.turn === s.turn && s.cancelledTurn !== d.turn) {
        s.cancelledTurn = d.turn
        const clause = s.playing?.clause
        // A gain gate silences even legacy worklets while their mic graph stays connected.
        // The current duplex revision also discards the cancelled turn via playback.flush.
        if (s.outputGate) s.outputGate.gain.value = 0
        s.node.port.postMessage({kind:'playback.flush',session:s.id,turn:s.turn,reason:'provider_failure'})
        s.invalid = true
        s.texts.clear()
        if (!s.final) s.partial?.remove()
        s.partial = null
        clearHint(s,'Reply interrupted by provider failure')
        const failureCode = typeof d.code === 'string' && /^[a-z_]{1,48}$/.test(d.code) ? d.code : null
        logLine(s,'Ⅱ Provider interrupted playback',failureCode ? 'Reason: '+failureCode+' · see Details for diagnostics' : 'See Details for diagnostics','interruption')
        HUD.record('server.playback.cut',{...d,clause,source:'provider_failure'})
        HUD.cancelReply()
        if (!s.outputGate) {
          closeSession(s,'Provider interrupted playback · start a fresh session')
          break
        }
        interrupt(s)
        s.busy = false
        el('hint').disabled = true
        show('activity','Provider interrupted reply · ask again')
      }
      // A barge-in notification acknowledges the old turn already cut by the worklet.
      break
    case 'error':
      if (Classroom.error(s,d)) { send(s,'snapshot'); break }
      HUD.failure(d.stage,d.code)
      show('activity',d.text || 'Provider error')
      if (s.hintPending && /hint/.test(d.code || '')) {
        clearHint(s,d.text || 'Hint failed'); send(s,'snapshot')
      }
      if (s.pending && d.session === s.id && Number.isSafeInteger(d.revision) && s.pending.revision === d.revision && /^terms_/.test(d.code || '')) {
        show('ack','Update failed')
        s.pending = null
        el('apply').disabled = false
      } else if (s.pending && d.session === s.id && d.revision == null && /^terms_/.test(d.code || '')) {
        show('ack','Update unconfirmed. Start a fresh session before editing vocabulary again.')
      }
      if (d.fatal) closeSession(s,d.text)
      else if (!s.playing) { s.busy = false; if (s.strict) send(s,'snapshot') }
      break
    case 'ack':
      if (!s.pending || d.session !== s.id || !Number.isSafeInteger(d.revision) || d.revision !== s.pending.revision || (d.event && d.event !== 'terms')) break
      if (d.ok !== false && (!Array.isArray(d.terms) || d.terms.length !== s.pending.terms.length ||
          !d.terms.every((term,index)=>typeof term === 'string' && term === s.pending.terms[index]))) break
      if (d.ok !== false) {
        const topic = typeof d.topic === 'string' ? d.topic : s.pending.topic
        const terms = d.terms.slice()
        if (el('topic').textContent !== topic) invalidate(s)
        show('topic',topic)
        s.terms = terms
        s.vocabularyTopic = topic
        s.termsConfirmed = true
        show('confirmed','Confirmed · '+(terms.join(', ') || 'none'))
        show('count',terms.length+'/50')
      }
      show('ack',d.ok === false ? 'Update rejected' : 'Applied')
      s.pending = null
      el('apply').disabled = false
      break
    case 'transcript.partial':
    case 'transcript.final':
      if (s.final || typeof d.text !== 'string') break
      s.final = d.kind === 'transcript.final'
      s.partial = logLine(s,d.input_source === 'text' ? 'You (typed)' : 'You',d.text,s.final ? '' : 'partial',s.partial)
      show('detected',d.detected || 'Unknown')
      if (d.lang) { show('language',d.lang); Notes.lang(d.lang) }
      if (s.final && d.text.trim()) HUD.question(d.text)
      if (s.final && d.text.trim()) Notes.add({turn:s.turn,prompt:d.text})
      if (s.final && s.end != null) HUD.detail({finalDelayMs:Math.round(performance.now()-s.end)})
      break
    case 'clause': clauseText(s,d); break
    case 'correction': Visuals.clear(); break
    case 'snapshot':
      if (d.state && typeof d.state === 'object') {
        if (d.state.session != null && d.state.session !== s.id ||
            d.state.turn != null && d.state.turn !== s.turn ||
            Number.isSafeInteger(d.state.revision) && d.state.revision <= (s.snapshotRevision ?? -1)) break
        if (Number.isSafeInteger(d.state.revision)) s.snapshotRevision = d.state.revision
        if (d.confirmed === true && d.corrected) Visuals.clear()
        if (s.contextEnabled && d.state.context) Classroom.snapshot(s,d)
        Notes.confirmed(d.state)
        if (typeof d.state.topic === 'string' && d.state.topic.trim()) show('topic',d.state.topic.slice(0,160))
        updateLearning(s,d.state)
        HUD.usage(d.state.usage)
        HUD.ledger(d.state.token_ledger)
        for (const row of Array.isArray(d.state.completed) ? d.state.completed : []) {
          if (row.turn === s.turn && row.text && !s.reported.has(row.clause)) {
            logLine(s,'Aaroh (completed)',row.text)
            s.reported.add(row.clause)
          }
        }
      } else {
        if (d.confirmed === true && d.corrected) Visuals.clear()
        Notes.update(d)
      }
      if (!s.hints) el('hint').disabled = true
      break
    case 'card':
    case 'visual':
      if (d.clause == null && d.kind === 'card' && !s.strict) {
        if (!s.invalid) Visuals.queueScene({...d,session:s.id,clause:0})
      } else if (!s.invalid) {
        if (d.spoken) clauseText(s,{...d,text:d.spoken})
        Visuals.queueScene(d)
      }
      break
    case 'telemetry':
      if (d.metrics && (d.metrics.turn == null || d.metrics.turn === s.turn)) {
        const metrics = Object.fromEntries(Object.entries(d.metrics).filter(([key,value]) => Number.isFinite(value)))
        HUD.detail(metrics)
        HUD.stage(d.event,d.metrics)
        if (d.metrics.token_turn) HUD.ledger([d.metrics.token_turn])
        if (d.metrics.usage) HUD.usage(d.metrics.usage)
        const stage = {'stt.final':'sttFinalServerMs','llm.first_clause':'llmFirstClauseServerMs','pcm.received':'ttsFirstPcmServerMs'}[d.event]
        if (stage && Number.isFinite(d.metrics.since_speech_end_ms)) HUD.detail({[stage]:d.metrics.since_speech_end_ms,serverTimingSource:'Milliseconds since speech end, server clock'})
        if (typeof d.event === 'string') HUD.record('server.'+d.event,{...d.metrics,turn:d.metrics.turn ?? s.turn,server_ms:d.ms,source:'server relative'})
      }
      break
    case 'reset':
      closeSession(s,'Server reset · start a fresh session')
      break
    case 'mode':
      confirmMode(s,d.value)
      send(s,'snapshot')
      break
    case 'usage':
    case 'metrics':
      HUD.detail(Object.fromEntries(['input_tokens','output_tokens','cost','stt_ms','llm_ms','tts_ms','queueDepth']
        .filter(k => Number.isFinite(d[k])).map(k => [k,d[k]])))
  }
}
function submitTypedQuestion(question) {
  const s = current
  const text = String(question || '').trim()
  if (!s?.ready || !s.strict || s.replay || s.speechActive || !text || text.length > 1024 ||
      s.ws?.readyState !== WebSocket.OPEN) return false
  const next = s.turn + 1
  // The worklet owns the output queue. Advance it before the server can send
  // PCM for the typed turn; old packets and old playback are then discarded.
  s.node.port.postMessage({kind:'text.turn',session:s.id,turn:next})
  interrupt(s)
  s.cancelledTurn = null
  s.clauses.clear()
  if (!s.final) s.partial?.remove()
  Object.assign(s,{turn:next,partial:null,final:false,end:null,pcm:false,invalid:false,busy:true})
  s.texts.clear()
  s.reported.clear()
  clearHint(s,'')
  Classroom.busy(s)
  HUD.begin(next)
  HUD.record('text.submitted',{turn:next,inputSource:'text'})
  Visuals.reset(s.id,next,true)
  show('activity','Thinking…')
  send(s,'text.question',{turn:next,text})
  return true
}
function invalidate(s) {
  Visuals.reset(s.id,s.turn)
  s.invalid = true
}
function clauseText(s,d) {
  if (!Number.isSafeInteger(d.clause) || typeof d.text !== 'string') return
  const clause = s.clauses.get(d.clause)
  if (clause?.state === 'started') {
    if (!clause.text) {
      clause.text = d.text
      logLine(s,'Aaroh',d.text)
      s.reported.add(d.clause)
    }
  } else if (s.texts.size < 32) s.texts.set(d.clause,d.text)
}
function detectorMode(s,mode,message='') {
  if (s !== current) return
  if (['fixed','adaptive','neural'].includes(mode)) {
    HUD.detail({detectorMode:mode})
    show('detector',mode)
    show('detectorHud',mode)
    if (mode === 'neural') el('retryVad').disabled = true
    else if (s.strict && s.retryAfterEpoch == null && !s.worker) el('retryVad').disabled = false
  }
  if (message) show('notice',message)
}
function clearVadWindows(s,epoch) {
  s.epoch = epoch
  s.sequence = s.score = -1
  s.windows.clear()
}
function requestNeuralRetry(s) {
  if (s !== current || !s.ready || !s.strict || s.retryAfterEpoch != null || el('retryVad').disabled) return
  // Only a user action authorizes another worker. The worklet owns epoch allocation.
  s.retryAfterEpoch = s.epoch ?? -1
  s.worker?.terminate()
  s.worker = null
  s.workerFailed = true
  clearVadWindows(s,s.epoch)
  el('retryVad').disabled = true
  show('notice','Neural VAD retry requested; waiting for a fresh epoch')
  s.node.port.postMessage({kind:'vad.config',session:s.id,mode:'neural',neuralOn:0.6,neuralOff:0.35})
  s.vadRetryTimer = setTimeout(() => {
    if (current !== s || s.retryAfterEpoch == null) return
    s.retryAfterEpoch = null
    s.node.port.postMessage({kind:'vad.config',session:s.id,mode:'adaptive'})
    show('notice','Neural retry timed out; adaptive energy requested')
    el('retryVad').disabled = false
  },8000)
}
function failVad(s,message,original) {
  if (s !== current) return
  clearTimeout(s.vadRetryTimer)
  s.retryAfterEpoch = null
  s.workerFailed = true
  s.worker?.terminate()
  s.worker = null
  s.windows.clear()
  const error = original || {kind:'vad.error',session:s.id,epoch:s.epoch,code:'bridge_error',message}
  // Keep the worklet informed before explicitly selecting its energy detector.
  s.node.port.postMessage(error)
  s.node.port.postMessage({kind:'vad.config',session:s.id,mode:'adaptive'})
  el('retryVad').disabled = false
  show('detector','Adaptive requested')
  show('detectorHud','Fallback')
  show('notice','Neural VAD unavailable · adaptive energy requested')
}
function createVadWorker(s) {
  if (s.worker || s.workerFailed) return
  try {
    const worker = s.worker = new Worker('vad-worker.js')
    worker.onerror = () => { if (s.worker === worker) failVad(s,'VAD worker failed to load') }
    worker.onmessageerror = () => { if (s.worker === worker) failVad(s,'VAD worker message failed') }
    worker.onmessage = ({data:r}) => {
      if (s !== current || s.worker !== worker || !r || r.session !== s.id ||
          r.epoch !== s.epoch || s.vadStopped) return
      if (r.kind === 'vad.error') return failVad(s,'VAD worker reported an error',r)
      if (r.kind === 'vad.ready') {
        s.node.port.postMessage(r)
        return
      }
      if (r.kind !== 'vad.score' || !s.windows.has(r.sequence) || r.sequence <= s.score ||
          !Number.isFinite(r.probability) || r.probability < 0 || r.probability > 1) return
      s.score = r.sequence
      for (const seq of s.windows) if (seq <= r.sequence) s.windows.delete(seq)
      s.node.port.postMessage(r)
    }
  } catch { failVad(s,'Unable to create VAD worker') }
}
function vadWindow(s,d) {
  if (d.session !== s.id || !Number.isSafeInteger(d.epoch) || d.epoch < 0) return
  if (d.kind === 'vad.init' || d.kind === 'vad.reset') {
    if (s.epoch != null && d.epoch < s.epoch) return
    if (s.workerFailed) {
      // Ignore unsolicited or duplicate init messages after failure.
      if (d.kind !== 'vad.init' || s.retryAfterEpoch == null || d.epoch <= s.retryAfterEpoch) return
      clearTimeout(s.vadRetryTimer)
      s.retryAfterEpoch = null
      s.workerFailed = false
      clearVadWindows(s,d.epoch)
    } else if (d.epoch !== s.epoch || s.vadStopped) clearVadWindows(s,d.epoch)
    s.vadStopped = false
    createVadWorker(s)
    if (!s.worker) return
  } else if (d.kind === 'vad.stop') {
    if (s.epoch == null || d.epoch < s.epoch) return
    if (d.epoch !== s.epoch) clearVadWindows(s,d.epoch)
    s.vadStopped = true
    s.windows.clear()
  } else {
    if (s.vadStopped || d.epoch !== s.epoch || !s.worker ||
        !Number.isSafeInteger(d.sequence) || d.sequence <= s.sequence ||
        !ArrayBuffer.isView(d.samples) || !(d.samples.buffer instanceof ArrayBuffer)) return
    if (s.windows.size >= 8) return failVad(s,'VAD worker backlog')
    s.sequence = d.sequence
    s.windows.add(d.sequence)
  }
  if (!s.worker) return
  try {
    // Only the inference window is transferred. Keep microphone PCM and metadata intact.
    if (d.kind === 'vad.window') s.worker.postMessage(d,[d.samples.buffer])
    else s.worker.postMessage(d)
  } catch { failVad(s,'VAD worker forwarding failed') }
}
function worklet(s,d) {
  if (!s.ready || (d.session != null && d.session !== s.id)) return
  if (d.kind === 'classroom.state') { Classroom.state(s,d); return }
  if (d.kind === 'level') { s.inputRms = d.rms; if (!s.analyser) HUD.level(d.outputRms || d.rms); return }
  if (d.kind === 'playback.stats') {
    const effective = d.effectiveMode || d.mode
    detectorMode(s,effective === 'neural' && d.modelReady !== true ? 'adaptive' : effective)
    const fields = ['queueSamples','rejectedPackets','underruns','renderedSamples','noiseFloor','onsetThreshold','releaseThreshold','probability','inferenceMs','scoreAgeSamples','pendingWindows','droppedWindows','rejectedScores','referenceMatchBlocks','rejectedImpulses','echoGuard','modelReady','playbackActive']
    HUD.detail(Object.fromEntries(fields.filter(k => Number.isFinite(d[k]) || typeof d[k] === 'boolean').map(k => [k,d[k]])))
    if (['neural','adaptive','fixed'].includes(d.requestedMode)) HUD.detail({requestedVadMode:d.requestedMode})
    if (d.fallbackReason === null || typeof d.fallbackReason === 'string' && /^[\w-]{1,64}$/.test(d.fallbackReason)) HUD.detail({fallbackReason:d.fallbackReason})
    HUD.record(d.kind,d)
    return
  }
  if (['vad.init','vad.reset','vad.stop','vad.window'].includes(d.kind)) return vadWindow(s,d)
  if (d.kind === 'vad.fallback') {
    if (Number.isSafeInteger(d.epoch) && (d.epoch < (s.epoch ?? 0) || s.retryAfterEpoch != null && d.epoch <= s.retryAfterEpoch)) return
    clearTimeout(s.vadRetryTimer)
    s.retryAfterEpoch = null
    el('retryVad').disabled = false
    detectorMode(s,d.effectiveMode || d.mode || 'adaptive','Neural VAD fallback · energy detection active')
    return
  }
  if (d.kind === 'speech_start') {
    if (!Number.isSafeInteger(d.turn) || d.turn <= s.turn) return
    const wasCancelled = s.cancelledTurn === s.turn
    const cut = !wasCancelled && (s.playing || s.legacyStarted || (d.interrupted ? d.interrupted.queueSamples > 0 || (d.interrupted.lastNonSilentSample != null && d.frame-d.interrupted.lastNonSilentSample < 2400) : d.cut))
    s.cancelledTurn = null
    if (s.outputGate) s.outputGate.gain.value = 1
    send(s,'speech_start',{turn:d.turn,frame:d.frame,offset:d.offset})
    s.busy = true
    s.speechActive = true
    Classroom.clause(s)
    Classroom.busy(s)
    clearHint(s,'')
    el('hint').disabled = true
    interrupt(s)
    s.clauses.clear()
    if (!s.final) s.partial?.remove()
    Object.assign(s,{turn:d.turn,partial:null,final:false,end:null,pcm:false,invalid:false})
    s.texts.clear()
    s.reported.clear()
    HUD.begin(s.turn)
    HUD.measure('detection_ms',d.detectionDelayMs ?? (d.detectionDelaySamples / 16))
    HUD.record('vad.speech_start',d)
    Visuals.reset(s.id,s.turn,true)
    if (cut) {
      HUD.cutoff(d,s.ctx)
      logLine(s,'Ⅱ Interrupted','','interruption')
    }
    show('activity',cut ? 'Interrupted' : 'Listening')
    show('vad','Speech')
    return
  }
  const receipt = ['playback.start','playback.complete','playback.cut'].includes(d.kind)
  if (receipt && (d.session !== s.id || !Number.isSafeInteger(d.clause) || d.clause < 0 ||
      !Number.isSafeInteger(d.frame) || d.frame < 0 || !Number.isSafeInteger(d.offset ?? 0) || d.offset < 0)) return HUD.record('packet.drop',d)
  if (d.turn !== s.turn) {
    if (d.kind === 'playback.cut' && d.turn === s.turn-1 && s.lastCut !== d.turn) {
      forward(s,d)
      HUD.cutoff(d)
    } else HUD.record('packet.drop',d)
    return
  }
  if (d.kind === 'mic') {
    if (s.ws.readyState === 1) s.ws.send(d.a.buffer)
    return
  }
  if (s.cancelledTurn === d.turn && ['first','playback.start','playback.complete'].includes(d.kind)) return HUD.record('packet.drop',d)
  if (d.kind === 'speech_end') {
    s.speechActive = false
    const timing = Number.isSafeInteger(d.decisionFrame) ? {...d,frame:d.decisionFrame,offset:0} : d
    send(s,'speech_end',{turn:s.turn,frame:d.frame,offset:d.offset,decisionFrame:d.decisionFrame})
    s.end = performance.now()
    HUD.speechEnd(s.ctx,timing)
    HUD.record('vad.speech_end',timing)
    Classroom.busy(s)
    show('vad','Listening')
    show('activity','Thinking…')
  } else if (d.kind === 'first' || d.kind === 'playback.start') {
    if (s.lastCut === s.turn) return HUD.record('packet.drop',d)
    const audible = HUD.first(s.ctx,d)
    show('activity',s.strict ? 'Speaking' : 'Reply started')
    if (d.kind === 'first') {
      if (!s.strict && !s.invalid) {
        s.legacyStarted = true
        Visuals.onPlaybackStart({...d,session:s.id,clause:0},audible)
      }
      return
    }
    if (s.clauses.has(d.clause)) return HUD.record('packet.drop',d)
    Classroom.clause(s)
    s.busy = true
    el('hint').disabled = true
    forward(s,d,audible)
    if (s.playing?.state === 'started') s.playing.caption ||= Visuals.caption(s.playing)
    Visuals.onPlaybackStart(d,audible)
    const text = s.texts.get(d.clause) || d.text
    s.texts.delete(d.clause)
    s.playing = {session:s.id,turn:s.turn,clause:d.clause,text,caption:'',state:'started'}
    s.clauses.set(d.clause,s.playing)
    if (text) { logLine(s,'Aaroh',text); s.reported.add(d.clause) }
  } else if (d.kind === 'playback.complete') {
    const clause = s.clauses.get(d.clause)
    if (clause?.state !== 'started') return HUD.record('packet.drop',d)
    forward(s,d)
    const active = s.playing === clause
    const caption = active ? Visuals.complete(d) : clause.caption
    Notes.add({...clause,turn:s.turn,caption})
    clause.state = 'completed'
    if (active) {
      s.playing = null
      s.busy = false
      show('activity','Listening')
    }
    Classroom.busy(s)
    if (s.strict) send(s,'snapshot')
  } else if (d.kind === 'playback.cut') {
    if (s.lastCut === d.turn || (s.playing && s.playing.clause !== d.clause)) return HUD.record('packet.drop',d)
    forward(s,d)
    HUD.cutoff(d)
    interrupt(s)
    Classroom.busy(s)
    if (s.cancelledTurn !== s.turn) show('activity','Interrupted')
  } else if (d.kind === 'metrics') receive(s,d)
}
function forward(s,d,audible) {
  const {turn,clause,frame,offset=0} = d
  if (d.kind === 'playback.cut') s.lastCut = turn
  // Start and cut are telemetry. Only completion acknowledges delivered content.
  send(s,d.kind,{session:d.session,turn,clause,frame,offset})
  HUD.record(d.kind,{...d,audible})
}
async function start(reconnecting=false) {
  if (current || reconnectTimer) return
  reconnecting = reconnecting === true
  if (!reconnecting) { attempts = 0; recovery = null }
  if (!window.isSecureContext) return show('activity','Use localhost or HTTPS for audio')
  const replay = !reconnecting && !!el('clip').files.length
  const s = current = {replay,reconnecting,id:crypto.randomUUID(),turn:0,speechActive:false,terms:[],revision:0,texts:new Map(),clauses:new Map(),reported:new Set(),windows:new Set(),sequence:-1,score:-1}
  HUD.reset(s.id,replay)
  Notes.reset(reconnecting)
  if (reconnecting && recovery) {
    el('terms').value = recovery.terms.join(', ')
    el('subject').value = Array.from(el('subject').options).some(o=>o.value===recovery.topic) ? recovery.topic : 'Open lesson'
    el('lang').value = recovery.lang
  }
  Visuals.reset(s.id,0)
  el('log').replaceChildren()
  el('latest').hidden = true
  el('clip').disabled = el('go').hidden = true
  el('stop').hidden = false
  show('mute','Mute mic')
  el('mute').setAttribute('aria-pressed','false')
  show('topic','Open lesson')
  show('count','—/50')
  show('ack','')
  show('confirmed','No confirmed terms')
  show('device','')
  show('timer','00:00')
  show('detected','—')
  show('status',replay ? 'Replay' : reconnecting ? 'Reconnecting '+attempts+'/5' : 'Connecting…')
  show('activity',replay ? 'Preparing replay' : reconnecting ? 'Opening fresh session' : 'Allow microphone access')
  try {
    const ctx = s.ctx = new AudioContext({sampleRate:16000,latencyHint:'interactive'})
    await ctx.resume()
    if (current !== s) return
    if (ctx.sampleRate !== 16000 || ctx.state !== 'running') throw Error('16 kHz audio unavailable')
    ctx.onstatechange = () => {
      if (current === s && ctx.state !== 'running') closeSession(s,'Audio suspended. Start again.')
    }
    await ctx.audioWorklet.addModule('audio.js')
    if (current !== s) return
    if (!replay) {
      const stream = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:false,channelCount:1}})
      if (current !== s) return stream.getTracks().forEach(t => t.stop())
      s.stream = stream
      stream.getAudioTracks()[0].onended = () => { if (current === s) closeSession(s,'Microphone disconnected') }
      s.source = ctx.createMediaStreamSource(stream)
    } else {
      s.source = ctx.createGain()
      const silent = ctx.createConstantSource()
      silent.offset.value = 0
      silent.connect(s.source)
      silent.start()
      el('play').onclick = async () => {
        el('play').disabled = true
        try {
          const clip = ctx.createBufferSource()
          clip.buffer = await ctx.decodeAudioData(await el('clip').files[0].arrayBuffer())
          if (current !== s) return
          clip.connect(s.source)
          clip.onended = () => { if (current === s) el('play').disabled = false }
          HUD.record('replay.start')
          clip.start()
        } catch { closeSession(s,'Unable to decode WAV') }
      }
    }
    const node = s.node = new AudioWorkletNode(ctx,'duplex',{outputChannelCount:[1]})
    node.onprocessorerror = () => { if (current === s) closeSession(s,'Audio processor failed') }
    node.port.onmessage = ({data}) => { if (current === s) worklet(s,data) }
    const ws = s.ws = new WebSocket((location.protocol === 'https:' ? 'wss://' : 'ws://')+location.host+'/voice')
    s.connectTimeout = setTimeout(() => retryConnection(s),20000)
    ws.onclose = event => retryConnection(s,event)
    ws.onmessage = ({data}) => {
      if (current !== s) return
      try { receive(s,JSON.parse(data)) }
      catch { HUD.record('error'); show('notice','Invalid server message') }
    }
  } catch (e) {
    closeSession(s,({NotAllowedError:'Microphone permission denied',NotFoundError:'No microphone found'})[e.name] || e.message)
  }
}
el('latest').onclick = () => { el('log').scrollTop = el('log').scrollHeight; el('latest').hidden = true }
el('log').onscroll = () => { el('latest').hidden = el('log').scrollHeight-el('log').scrollTop-el('log').clientHeight < 45 }
el('notes').addEventListener('click',() => { if(current) Notes.metadata(el('topic').textContent,elapsed(current)) },true)
el('go').onclick = () => { if (recovery) { attempts = 0; start(true) } else start() }
function endSession() {
  if (current) return closeSession(current)
  clearTimeout(reconnectTimer)
  reconnectTimer = null; recovery = null; attempts = 0
  el('go').hidden = el('clip').disabled = false
  el('stop').hidden = true
  show('status','Offline'); show('activity','Ended'); show('go','Start live session')
}
el('stop').onclick = endSession
window.addEventListener('pagehide',endSession)
el('mute').onclick = () => {
  const track = current?.stream?.getAudioTracks()[0]
  if (!track) return
  if (track.enabled) Classroom.mute(current)
  track.enabled = !track.enabled
  if (track.enabled) Classroom.unmute(current)
  el('mute').setAttribute('aria-pressed',String(!track.enabled))
  show('mute',track.enabled ? 'Mute mic' : 'Unmute mic')
  show('status',track.enabled ? 'Live' : 'Muted')
  el('status').className = track.enabled ? 'live' : ''
}
el('lang').onchange = () => {
  const value = el('lang').value
  if (current) Classroom.language(current)
  show('language',value === 'auto' ? 'Auto' : value)
  if (current?.ready) {
    send(current,'language',{value})
    if (current.strict && current.contextEnabled && current.classContext) send(current,'snapshot')
    HUD.record('language',{lang:value})
    Notes.lang(value)
  }
}
el('retryVad').onclick = () => { if (current) requestNeuralRetry(current) }
el('threshold').oninput = () => current?.node?.port.postMessage({...(current.strict ? {session:current.id} : {}),threshold:+el('threshold').value})
el('clip').onchange = () => {
  const replay = el('clip').files.length
  show('go',replay ? 'Start replay' : 'Start live session')
  show('status',replay ? 'Replay selected' : 'Offline')
}
el('subject').onchange = () => { el('terms').value = presets[el('subject').value] || '' }
el('apply').onclick = applyTerms
el('visual').onchange = () => {
  if (current) {
    Visuals.clear()
    HUD.record('visuals',{mode:el('visual').checked ? 'enabled' : 'disabled'})
  }
}
Classroom.connect((s,fields)=>send(s,'context.select',fields),(s,message)=>closeSession(s,message))
function clearHint(s,message='') {
  clearTimeout(s.hintTimer)
  s.hintPending = null
  if (message) show('feedback',message)
}
function confirmMode(s,mode) {
  if (!['tutor','viva','teach_back','revision'].includes(mode)) return
  if (s.mode !== mode) {
    clearHint(s)
    s.questionId = null
    s.hintAvailable = false
    show('question','')
    el('question').hidden = true
    el('hint').disabled = true
    show('feedback','')
  }
  s.mode = mode
  el('mode').value = mode === 'teach_back' ? 'teach-back' : mode
  show('modeStatus',mode === 'viva' ? 'Viva active · ask for a topic or say next step. Select Tutor to end Viva.' : 'Confirmed mode · '+el('mode').selectedOptions[0].textContent)
}
function updateLearning(s,state) {
  if (state.mode) confirmMode(s,state.mode)
  const v = state.viva
  if (!v || typeof v !== 'object' || Array.isArray(v)) return
  const id = typeof v.active_question === 'string' && /^\d+:\d+$/.test(v.active_question) ? v.active_question : null
  const prompt = id && typeof v.prompt === 'string' ? v.prompt : ''
  if (id && s.questionId && id !== s.questionId) {
    const [nextTurn,nextClause] = id.split(':').map(Number), [priorTurn,priorClause] = s.questionId.split(':').map(Number)
    if (nextTurn < priorTurn || nextTurn === priorTurn && nextClause < priorClause) return
  }
  if (id !== s.questionId || v.hint_used === true) clearHint(s)
  s.questionId = id
  s.hintAvailable = v.hint_available === true
  show('question',prompt)
  el('question').hidden = !prompt
  const groups = ['independent','assisted','unresolved','ungraded']
  const c = v.counts
  if (c && groups.every(k=>Number.isSafeInteger(c[k]) && c[k]>=0)) {
    show('score','Independent '+c.independent+' · Assisted '+c.assisted+' · Unresolved '+c.unresolved+' · Ungraded '+c.ungraded)
  } else show('score','Viva counts unavailable')
  const item = Array.isArray(v.history) ? v.history.find(r=>r?.id===id) || v.history.at(-1) : null
  const attempt = Array.isArray(item?.attempts) ? item.attempts.at(-1) : null
  if (!s.hintPending) show('feedback',[prompt && !attempt ? 'Awaiting answer' : '',v.hint_used ? 'Hint used' : '',attempt?.status && groups.includes(attempt.status) ? attempt.status : '',typeof item?.feedback === 'string' ? item.feedback : ''].filter(Boolean).join(' · '))
  el('hint').disabled = !s.hints || s.mode !== 'viva' || !id || !s.hintAvailable || !!s.hintPending || s.busy || !s.turn
  el('hint').title = !s.hints ? 'Hints are unavailable on the connected server' : !id ? 'Wait for a delivered viva question' : s.busy ? 'Wait for playback or speech to finish' : v.hint_used ? 'Hint already used on this question' : 'Request a hint for the active question'
}
el('mode').onchange = () => {
  const s = current
  if (!s?.ready || !s.modes) return
  const value = el('mode').value === 'teach-back' ? 'teach_back' : el('mode').value
  el('mode').value = s.mode === 'teach_back' ? 'teach-back' : s.mode
  send(s,'mode',{value})
  show('modeStatus','Mode change requested…')
}
el('hint').onclick = () => {
  const s = current
  if (!s?.ready || !s.hints || s.mode !== 'viva' || !s.questionId || !s.hintAvailable || s.hintPending || s.busy || !s.turn) return
  s.hintPending = s.questionId
  el('hint').disabled = true
  show('feedback','Requesting hint…')
  send(s,'hint',{turn:s.turn,question_id:s.questionId})
  s.hintTimer = setTimeout(() => {
    if (current !== s || !s.hintPending) return
    clearHint(s,'Hint confirmation timed out; checking question state.')
    send(s,'snapshot')
  },20000)
}
for (const id of ['settings','topicButton','details']) el(id).onclick = () => {
  el('panel').showModal()
  HUD.renderUsage()
  el(id === 'details' ? 'summary' : 'subject').scrollIntoView({block:id === 'details' ? 'start' : 'nearest'})
}
document.addEventListener('keydown',e => {
  if (!e.altKey || e.repeat || e.target?.closest?.('input, textarea, select, [contenteditable]')) return
  const id = {KeyM:'mute',KeyE:'stop',KeyS:'go'}[e.code]
  if (id && !el(id).hidden) { e.preventDefault(); el(id).click() }
})
