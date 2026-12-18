'use strict'
// Presentation only. Observes text the application already renders and mirrors it into
// data attributes for CSS. Never touches audio, VAD, the socket, HUD methods or handlers.
;(() => {
  const body = document.body
  const watch = (nodes,fn,options={childList:true,characterData:true,subtree:true}) => {
    const observer = new MutationObserver(fn)
    for (const node of nodes) observer.observe(node,options)
    fn()
    return observer
  }

  // Voice state comes from #status, #activity and #vad. The level canvas mixes input and
  // output RMS (Math.max in main.js), so the orb never claims a speaker-specific amplitude.
  const failure = /denied|not found|no microphone|fail|error|unable|suspended|closed|disconnected|invalid|use localhost|set sarvam|restart/i
  const labels = {offline:'Offline',connecting:'Connecting',listening:'Listening',hearing:'Hearing you',thinking:'Thinking',
    speaking:'Speaking',interrupted:'Interrupted',reconnecting:'Reconnecting',muted:'Muted',error:'Needs attention',
    replay:'Replay',live:'Live'}
  function derive() {
    const status = el('status').textContent.trim(), activity = el('activity').textContent.trim()
    if (/^Reconnecting/.test(status)) return 'reconnecting'
    if (/^Connecting/.test(status)) return 'connecting'
    if (status === 'Failed') return 'error'
    if (status === 'Muted') return 'muted'
    if (status === 'Live' || status === 'Replay') {
      if (/^Provider/.test(activity)) return 'error'
      if (/^Interrupted/.test(activity)) return 'interrupted'
      if (/^Thinking/.test(activity)) return 'thinking'
      if (/^(Speaking|Reply started)/.test(activity)) return 'speaking'
      if (el('vad').textContent.trim() === 'Speech') return 'hearing'
      if (/^(Listening|Connection restored)/.test(activity)) return 'listening'
      if (failure.test(activity)) return 'error'
      return status === 'Replay' ? 'replay' : 'live'
    }
    return failure.test(activity) ? 'error' : 'offline'
  }
  watch(['status','activity','vad'].map(el),() => {
    const state = derive()
    if (body.dataset.voice === state) return
    body.dataset.voice = state
    el('orbStateText').textContent = labels[state]
  })

  // Reply language pill mirrors #language; hidden until a concrete language is known.
  const names = {'hi-IN':'हिन्दी','mr-IN':'मराठी','en-IN':'English'}
  watch([el('language')],() => {
    const value = el('language').textContent.trim(), pill = el('orbLang')
    pill.textContent = names[value] || value
    pill.hidden = !value || value === '—' || value === 'Auto'
  })

  // Viva tally chips repeat the real aggregate counts in #score. No totals, no history.
  const tally = el('vivaTally'), score = el('score')
  watch([score],() => {
    const m = /Independent (\d+) · Assisted (\d+) · Unresolved (\d+) · Ungraded (\d+)/.exec(score.textContent)
    tally.hidden = !m
    score.classList.toggle('visually-hidden',!!m)
    if (!m) return tally.replaceChildren()
    tally.replaceChildren(...['Independent','Assisted','Unresolved','Ungraded'].map((name,i) => {
      const chip = element('span','','tally '+name.toLowerCase())
      chip.append(name+' ',element('b',m[i+1]))
      return chip
    }))
  })

  // Transcript: separate a genuine barge-in from a provider failure; both keep their text.
  // Only newly added rows are inspected, so long transcripts never trigger a full rescan.
  const tag = row => {
    if (row.matches?.('article.interruption') && !row.dataset.note)
      row.dataset.note = /^Ⅱ Provider/.test(row.querySelector('b')?.textContent || '') ? 'provider' : 'barge-in'
  }
  el('log').querySelectorAll('article').forEach(tag)
  new MutationObserver(records => { for (const r of records) r.addedNodes.forEach(tag) }).observe(el('log'),{childList:true})

  // Binary search markers: name the cells the renderer already labels low / mid / high.
  watch([el('card')],() => {
    for (const cell of el('card').querySelectorAll('.cell')) {
      // The renderer appends exactly "low", "mid", "high" or a " / " list as the cell's last text.
      const text = cell.lastChild?.nodeType === 3 ? cell.lastChild.textContent.trim() : ''
      if (/^(low|mid|high)( \/ (low|mid|high))*$/.test(text)) cell.dataset.mark = text.split(' / ').join(' ')
      else delete cell.dataset.mark
    }
  },{childList:true})

  // Full view of the real lesson element: Fullscreen API, else an overlay.
  const lesson = el('lesson'), expand = el('lessonExpand'), label = expand.querySelector('span')
  // While the overlay covers the page, everything behind it leaves the tab order.
  // Alt shortcuts still reach mute, end and start because main.js clicks them directly.
  const behind = () => [...document.querySelectorAll('.skip-link,.app-nav,.app-header,.workspace>*,.session-dock')].filter(n => n !== lesson)
  const setExpanded = on => {
    expand.setAttribute('aria-pressed',String(on))
    label.textContent = on ? 'Exit full view' : 'Full view'
    body.classList.toggle('lesson-full',on)
    const overlay = on && lesson.classList.contains('is-expanded')
    for (const node of behind()) node.inert = overlay
  }
  const closeOverlay = () => { lesson.classList.remove('is-expanded'); setExpanded(false); expand.focus() }
  expand.onclick = () => {
    if (document.fullscreenElement === lesson) return document.exitFullscreen()
    if (lesson.classList.contains('is-expanded')) return closeOverlay()
    const overlay = () => { lesson.classList.add('is-expanded'); setExpanded(true); lesson.focus() }
    if (lesson.requestFullscreen && document.fullscreenEnabled) lesson.requestFullscreen().catch(overlay)
    else overlay()
  }
  document.addEventListener('fullscreenchange',() => {
    setExpanded(document.fullscreenElement === lesson)
    if (!document.fullscreenElement && document.activeElement === body) expand.focus()
  })
  document.addEventListener('keydown',e => {
    if (e.key === 'Escape' && lesson.classList.contains('is-expanded') && !document.querySelector('dialog[open]')) closeOverlay()
  })

  // Dock: collapsible metrics and its measured height for content padding.
  const dock = document.querySelector('.session-dock'), toggle = el('hudToggle')
  toggle.onclick = () => toggle.setAttribute('aria-expanded',String(dock.classList.toggle('hud-open')))
  // Keep the class and aria-expanded in step even if another script toggles the class.
  new MutationObserver(() => {
    const open = String(dock.classList.contains('hud-open'))
    if (toggle.getAttribute('aria-expanded') !== open) toggle.setAttribute('aria-expanded',open)
  }).observe(dock,{attributes:true,attributeFilter:['class']})
  let height = 0
  new ResizeObserver(() => {
    const next = Math.ceil(dock.getBoundingClientRect().height)
    if (next !== height) document.documentElement.style.setProperty('--dock-h',(height = next)+'px')
  }).observe(dock)

  // Navigation: proxies click the real controls; section links only mark the current item.
  const links = document.querySelectorAll('.nav-link')
  for (const link of links) link.addEventListener('click',e => {
    if (link.dataset.proxy) { e.preventDefault(); el(link.dataset.proxy).click(); return }
    for (const other of links) other.removeAttribute('aria-current')
    link.setAttribute('aria-current','true')
    const target = document.querySelector(link.getAttribute('href'))
    if (target?.tagName === 'DETAILS') target.open = true
  })
})()
