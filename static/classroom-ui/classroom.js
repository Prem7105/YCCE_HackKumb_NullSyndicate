/* Optional classroom UI. The socket and audio port remain owned by main.js. */
const Classroom = (() => {
  const byId = id => document.getElementById(id)
  const idOk = value => typeof value === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(value)
  const labelOk = value => typeof value === 'string' && value.trim().length > 0 && [...value].length <= 80
  const localeOk = value => ['en-IN','hi-IN','mr-IN'].includes(value)
  const languageLabels = {'en-IN':'English','hi-IN':'हिन्दी','mr-IN':'मराठी'}
  const formatLanguage = value => languageLabels[value] || value
  let session = null, sendSelect, stopUnsafe, preferredHold = false, feedbackTimer = null, feedbackToken = 0

  function validContext(c) {
    if (!c || c.v !== 1 || !Number.isSafeInteger(c.revision) || c.revision < 0 ||
        (c.active_id !== null && !idOk(c.active_id)) || !localeOk(c.language) ||
        !Array.isArray(c.threads) || c.threads.length > 6 || !Array.isArray(c.sources) || c.sources.length > 2) return false
    const ids = new Set()
    for (const t of c.threads) {
      if (!t || !idOk(t.id) || ids.has(t.id) || !labelOk(t.label) ||
          (t.domain !== null && !idOk(t.domain))) return false
      ids.add(t.id)
    }
    if (c.active_id !== null && !ids.has(c.active_id)) return false
    for (const r of c.sources) {
      if (!r || !idOk(r.source_id) || !labelOk(r.source_label) ||
          (r.source_url !== null && r.source_url !== undefined && typeof r.source_url !== 'string')) return false
    }
    return true
  }
  function approvedUrl(ref) {
    // M1 publishes only reviewed source URLs. Reject ambiguous or local destinations.
    if (!ref.source_url) return null
    try {
      const u = new URL(ref.source_url)
      if (u.protocol !== 'https:' || u.username || u.password || u.port ||
          !u.hostname.includes('.') || /^(localhost|.*\.local|\d+(?:\.\d+){3})$/i.test(u.hostname) ||
          u.href.length > 2048) return null
      return u.href
    } catch { return null }
  }
  function visible() {
    byId('classroom').hidden = !session || (!session.contextEnabled && !session.holdSupported)
    byId('classroomContext').hidden = !session?.contextEnabled
    byId('classroomHold').hidden = !session?.holdSupported
  }
  function input(s,open) {
    if (s?.inputGate) s.inputGate.gain.value = open && s.stream?.getAudioTracks()[0]?.enabled !== false ? 1 : 0
  }
  function captureBusy(s) { return !!(s.speechActive || s.busy || s.playing || s.pending) }
  function feedback(message,error=false,transient=false) {
    clearTimeout(feedbackTimer)
    feedbackTimer = null
    const token = ++feedbackToken
    const node = byId('classroomFeedback')
    node.textContent = message
    node.className = error ? 'classroom-feedback classroom-error' : 'classroom-feedback'
    if (transient && message && !error) {
      feedbackTimer = setTimeout(() => {
        if (token !== feedbackToken || node.className.includes('classroom-error')) return
        node.textContent = ''
        node.className = 'classroom-feedback'
        feedbackTimer = null
      },3000)
    }
  }
  function renderContext(s) {
    if (s !== session || !s.contextEnabled) return
    const c = s.classContext, list = byId('classroomTopics'), panel = byId('classroom')
    const listTop = list.scrollTop, panelTop = panel.scrollTop
    const activeEl = document.activeElement
    const activeThread = activeEl?.dataset?.threadId && list.contains?.(activeEl) ? activeEl.dataset.threadId : null
    const wantFocus = activeThread || (s.restoreFocusThread && (!activeEl || activeEl === document.body || activeEl === panel) ? s.restoreFocusThread : null)
    if (activeThread) s.restoreFocusThread = null
    list.replaceChildren()
    byId('classroomEmpty').hidden = !!c?.threads.length
    let restoreButton = null
    if (c) for (const t of c.threads) {
      const row = document.createElement('div'), title = document.createElement('span'), domain = document.createElement('small')
      row.className = 'classroom-topic'+(captureBusy(s) ? ' classroom-busy' : '')
      row.dataset.threadId = t.id
      row.dataset.state = t.id === c.active_id ? 'active' : s.contextPending?.id === t.id ? 'pending' : captureBusy(s) ? 'busy' : 'ready'
      title.className = 'classroom-topic-title'; title.textContent = t.label
      domain.className = 'classroom-topic-domain'; domain.textContent = t.domain || 'General'
      row.append(title,domain)
      if (t.id === c.active_id) {
        const active = document.createElement('span')
        active.className = 'classroom-topic-current'; active.textContent = 'Current'
        row.setAttribute('aria-current','true'); row.append(active)
      } else {
        const button = document.createElement('button')
        button.className = 'classroom-topic-action'; button.type = 'button'; button.textContent = 'Switch to '+t.label
        button.dataset.threadId = t.id
        button.disabled = captureBusy(s) || !!s.contextPending || !s.ready
        button.onclick = () => select(s,t.id)
        if (wantFocus === t.id) restoreButton = button
        row.append(button)
      }
      list.append(row)
    }
    list.setAttribute('aria-busy',String(!!s.contextPending))
    panel.dataset.state = s.contextPending ? 'pending' : captureBusy(s) ? 'busy' : 'ready'
    language(s)
    const sources = byId('classroomSources'); sources.replaceChildren()
    const renderedSources = new Set()
    if (c && s.sourcesRevision === c.revision) for (const ref of c.sources) {
      if (renderedSources.has(ref.source_id)) continue
      renderedSources.add(ref.source_id)
      const href = approvedUrl(ref), chip = document.createElement(href ? 'a' : 'span')
      chip.className = 'classroom-source'; chip.textContent = ref.source_label
      if (href) { chip.href = href; chip.rel = 'noopener noreferrer'; chip.target = '_blank' }
      sources.append(chip)
    }
    if (Number.isFinite(listTop)) list.scrollTop = listTop
    if (Number.isFinite(panelTop)) panel.scrollTop = panelTop
    if (restoreButton && !restoreButton.disabled) {
      s.restoreFocusThread = null
      restoreButton.focus?.({preventScroll:true})
    } else if (restoreButton && restoreButton.disabled) {
      s.restoreFocusThread = restoreButton.dataset.threadId
    } else if (activeThread && !restoreButton) {
      s.restoreFocusThread = null
    }
  }
  function language(s) {
    if (s !== session) return
    const value = byId('lang').value
    byId('classroomLanguageMode').dataset.mode = value === 'auto' ? 'auto' : 'manual'
    byId('classroomLanguageValue').dataset.state = s.classContext ? 'ready' : 'pending'
    byId('classroomLanguageMode').textContent = value === 'auto' ? 'Automatic preference' : 'Manual preference: '+formatLanguage(value)
    byId('classroomLanguageValue').textContent = s.classContext ? 'Confirmed reply: '+formatLanguage(s.classContext.language) : 'Reply language unconfirmed'
  }
  function select(s,id) {
    if (s !== session || !s.ready || !s.contextEnabled || !s.classContext || !s.classContext.threads.some(t=>t.id===id) ||
        id === s.classContext.active_id || s.contextPending || captureBusy(s)) return
    s.contextPending = {id,revision:s.classContext.revision,turn:s.turn}
    feedback('Switching problem…')
    renderContext(s)
    sendSelect(s,{turn:s.turn,thread_id:id,context_revision:s.classContext.revision})
  }
  function snapshot(s,d) {
    if (s !== session || !s.contextEnabled || !d.state || d.state.session !== s.id ||
        (d.session != null && d.session !== s.id) || (d.turn != null && d.turn !== s.turn) ||
        d.state.turn !== s.turn || !validContext(d.state.context)) return false
    const c = d.state.context
    if (!Number.isSafeInteger(d.state.revision) || d.state.revision <= (s.contextStateRevision ?? -1)) return false
    if (s.classContext && c.revision < s.classContext.revision) return false
    if (s.classContext && c.revision === s.classContext.revision &&
        (c.active_id !== s.classContext.active_id || c.threads.length !== s.classContext.threads.length ||
          c.threads.some((thread,index) => ['id','label','domain'].some(key => thread[key] !== s.classContext.threads[index][key])))) return false
    const prior = s.classContext?.active_id
    s.contextStateRevision = d.state.revision
    s.classContext = c
    s.sourcesRevision = c.revision
    if (prior !== undefined && prior !== c.active_id) byId('classroomSources').replaceChildren()
    if (prior !== undefined && prior !== c.active_id &&
        (!d.state.visible || !Visuals.restoreContext(d.state.visible,s.id,s.turn))) Visuals.reset(s.id,s.turn)
    if (s.contextPending && c.revision > s.contextPending.revision && c.active_id === s.contextPending.id) {
      feedback('Problem selected',false,true)
      s.contextPending = null
    }
    renderContext(s)
    return true
  }
  function error(s,d) {
    if (s !== session || !['context_busy','context_stale'].includes(d.code)) return false
    s.contextPending = null
    feedback(d.code === 'context_busy' ? 'Finish speaking before switching problems.' : 'Problem list changed. Refreshing.',true)
    renderContext(s)
    return true
  }
  function clause(s) {
    if (s !== session || !s.classContext) return
    s.sourcesRevision = -1
    byId('classroomSources').replaceChildren()
  }
  function setStatus(s,message,state) {
    if (s !== session) return
    const muted = s.classMuted || s.stream?.getAudioTracks()[0]?.enabled === false
    if (muted && !s.holdFailed) message = 'Microphone muted'
    byId('classroomHoldStatus').textContent = message
    byId('classroomHold').dataset.state = state
    byId('classroomToggle').setAttribute('aria-pressed',String(s.holdMode))
    byId('classroomToggle').textContent = s.holdMode ? 'Use normal listening' : 'Use hold mode'
    // A focused native button loses keyup when disabled during the opening request.
    const disabled = !s.holdSupported || !s.holdMode || s.holdFailed || muted ||
      (!!s.holdPending && !s.holdPending.held)
    byId('classroomPress').disabled = disabled
    byId('classroomSpeakToggle').disabled = disabled
    byId('classroomSpeakToggle').setAttribute('aria-pressed',String(!!s.holdActive))
    byId('classroomSpeakToggle').textContent = s.holdActive || s.holdPending?.held ? 'Stop speaking' : 'Start speaking'
    byId('classroomToggle').disabled = !s.holdSupported || !!s.holdPending || s.holdFailed || s.holdActive || captureBusy(s)
    byId('classroomPress').setAttribute('aria-pressed',String(!!s.holdActive))
  }
  function request(s,mode,held) {
    if (s !== session || !s.holdSupported || s.holdFailed) return
    if (mode === 'normal') held = false
    input(s,false)
    if (mode === 'hold') preferredHold = true
    s.holdBusy = false
    const seq = ++s.holdSeq
    s.holdPending = {seq,mode,held}
    setStatus(s,held ? 'Preparing microphone…' : 'Closing microphone…','pending')
    s.node.port.postMessage({kind:'classroom.set',session:s.id,v:1,seq,mode,held})
    clearTimeout(s.holdTimer)
    s.holdTimer = setTimeout(() => {
      if (s !== session || s.holdPending?.seq !== seq) return
      input(s,false); s.holdFailed = true; preferredHold = s.holdMode || mode === 'hold'
      setStatus(s,'Control unconfirmed. Restart session.','error')
      stopUnsafe(s,'Classroom control unconfirmed. Restart session.')
    },1500)
  }
  function state(s,d) {
    if (s !== session || s.holdFailed || d.session !== s.id || d.v !== 1 || !Number.isSafeInteger(d.seq) || d.seq < 0 ||
        !['normal','hold'].includes(d.mode) || typeof d.held !== 'boolean' ||
        (d.mode === 'normal' && d.held) || !['ready','busy'].includes(d.status)) return
    if (d.seq === 0 && d.mode === 'normal' && !d.held && d.status === 'ready' && s.queryPending) {
      clearTimeout(s.holdQueryTimer)
      s.queryPending = false
      s.holdSupported = true; s.holdMode = d.mode === 'hold'; s.holdActive = d.held
      visible()
      if (preferredHold) request(s,'hold',false)
      else { input(s,true); setStatus(s,'Normal listening','ready') }
      return
    }
    if (!s.holdPending || d.seq !== s.holdPending.seq) return
    const pending = s.holdPending
    if (d.status === 'ready' && (d.mode !== pending.mode || d.held !== pending.held)) return
    clearTimeout(s.holdTimer); s.holdPending = null
    if (d.status === 'busy') {
      input(s,false)
      s.holdBusy = true
      setStatus(s,'Audio busy. Try again when the reply finishes.','busy')
      return
    }
    s.holdMode = d.mode === 'hold'; s.holdActive = d.held
    preferredHold = s.holdMode
    input(s,!s.classMuted && (d.mode === 'normal' || (d.held && s.pressIntent)))
    setStatus(s,d.mode === 'normal' ? 'Normal listening' : d.held ? 'Microphone open while held' : 'Microphone closed','ready')
  }
  function query(s) {
    if (s !== session || !s.strict || s.replay || !s.inputGate || s.holdSupported || s.queryPending || s.holdFailed) return
    s.queryPending = true
    s.node.port.postMessage({kind:'classroom.query',session:s.id})
    s.holdQueryTimer = setTimeout(() => {
      if (s !== session || s.holdSupported) return
      s.queryPending = false
      if (preferredHold) { input(s,false); s.holdFailed = true; stopUnsafe(s,'Classroom mode unavailable. Restart session.') }
      else { s.holdSupported = false; visible() }
    },1200)
  }
  function mode(s) {
    if (s !== session || !s.holdSupported || s.holdPending || s.holdActive || captureBusy(s)) return
    input(s,false)
    request(s,s.holdMode ? 'normal' : 'hold',false)
  }
  function press(s) {
    if (s !== session || !s.holdMode || s.holdPending || s.holdFailed || s.holdActive ||
        s.classMuted || s.stream?.getAudioTracks()[0]?.enabled === false) return
    s.pressIntent = true; request(s,'hold',true)
  }
  function release(s) {
    if (!s || s !== session) return
    if (!s.holdMode && s.holdPending?.mode !== 'hold') return
    input(s,false); s.pressIntent = false
    if (s.holdMode && (s.holdActive || s.holdPending?.held)) {
      s.holdActive = false
      request(s,'hold',false)
    }
  }
  function mute(s) {
    if (s !== session) return
    s.classMuted = true
    release(s); input(s,false)
    setStatus(s,'Microphone muted','ready')
  }
  function busy(s) {
    if (s !== session) return
    renderContext(s)
    if (!s.holdSupported || s.holdFailed || s.holdPending) return
    if (s.holdBusy) setStatus(s,'Audio busy. Try again when the reply finishes.','busy')
    else setStatus(s,s.holdActive ? 'Microphone open while held' : s.holdMode ? 'Microphone closed' : 'Normal listening','ready')
  }
  function begin(s,enabled) {
    session = s; s.contextEnabled = enabled === true; s.classContext = null; s.contextPending = null; s.contextStateRevision = -1
    s.holdSupported = false; s.holdMode = preferredHold; s.holdActive = false; s.holdPending = null; s.holdSeq = 0; s.holdFailed = false
    s.queryPending = false; s.classMuted = false; s.holdBusy = false; s.pressIntent = false
    if (preferredHold) input(s,false)
    feedback(''); byId('classroomSources').replaceChildren(); visible(); renderContext(s)
  }
  function close(s) {
    if (s !== session) return
    release(s)
    input(s,false); clearTimeout(s.holdTimer); clearTimeout(s.holdQueryTimer); clearTimeout(feedbackTimer); feedbackTimer = null
    s.restoreFocusThread = null
    preferredHold = preferredHold || !!s.holdMode
    session = null; visible(); byId('classroomTopics').replaceChildren(); byId('classroomSources').replaceChildren()
    byId('classroom').dataset.state = 'disconnected'
  }
  function connect(send,unsafe) {
    sendSelect = send; stopUnsafe = unsafe
    const button = byId('classroomPress'), toggle = byId('classroomToggle')
    toggle.onclick = () => mode(session)
    byId('classroomSpeakToggle').onclick = () => { if (session?.holdActive || session?.holdPending?.held) release(session); else press(session) }
    button.onpointerdown = e => { if (button.disabled) return; e.preventDefault(); button.setPointerCapture?.(e.pointerId); press(session) }
    button.onpointerup = e => { e.preventDefault(); release(session); if (button.hasPointerCapture?.(e.pointerId)) button.releasePointerCapture(e.pointerId) }
    button.onpointercancel = button.onlostpointercapture = () => release(session)
    button.onblur = () => release(session)
    button.onkeydown = e => { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); press(session) } }
    button.onkeyup = e => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); release(session) } }
    window.addEventListener('blur',() => release(session))
    document.addEventListener('visibilitychange',() => { if (document.hidden) release(session) })
  }
  function unmute(s) {
    if (s !== session) return
    s.classMuted = false
    input(s,!preferredHold && !s.holdMode && !s.holdPending && !s.holdFailed && !s.holdBusy)
    busy(s)
  }
  return {connect,begin,close,query,state,snapshot,error,clause,language,busy,mute,unmute,release,preferred:()=>preferredHold,gate:input}
})()
