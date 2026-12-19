'use strict'
const Dashboard = (() => {
  const shell = document.querySelector('.shell')
  const view = document.getElementById('dashboardView')
  const viewBody = document.getElementById('dashboardViewBody')
  const title = document.getElementById('dashboardViewTitle')
  const savedKey = 'aaroh.saved.lessons.v1'
  const layoutKey = 'aaroh.workspace.layout.v1'
  const widthKey = 'aaroh.workspace.width.v1'
  let sessionId = null
  let history = []

  function node(tag,text='',className='') {
    const item = document.createElement(tag)
    item.textContent = text
    item.className = className
    return item
  }
  function setting(key,fallback='') {
    try { return localStorage.getItem(key) || fallback } catch { return fallback }
  }
  function remember(key,value) {
    try { localStorage.setItem(key,value) } catch { /* Private mode may disallow storage. */ }
  }
  function saved() {
    try {
      const rows = JSON.parse(setting(savedKey,'[]'))
      return Array.isArray(rows) ? rows.filter(row => row && typeof row.text === 'string').slice(-30) : []
    } catch { return [] }
  }
  function openView(name) {
    title.textContent = name
    viewBody.replaceChildren()
    if (!view.open) view.showModal()
  }
  async function getJSON(path) {
    const response = await fetch(path,{credentials:'same-origin',cache:'no-store'})
    if (!response.ok) throw Error('Service unavailable ('+response.status+')')
    return response.json()
  }
  function shortId(id) { return id ? 'AR-'+id.slice(0,5).toUpperCase() : '—' }
  function sessionName(row) { return row.active_topic?.trim() || 'STEM session' }
  function recentRows() {
    const list = document.getElementById('recentSessions')
    list.replaceChildren()
    if (!history.length) { list.append(node('small','No saved sessions yet')); return }
    for (const row of history.slice(0,5)) {
      const button = node('button',sessionName(row))
      button.type = 'button'
      button.append(node('small',shortId(row.id)+' · '+(row.language || 'Auto')+' · '+new Date(row.updated_at).toLocaleDateString()))
      button.onclick = () => showHistory(row.id)
      list.append(button)
    }
  }
  async function refreshStatus() {
    try {
      const data = await getJSON('/api/sessions?limit=50')
      history = Array.isArray(data.sessions) ? data.sessions : []
      document.getElementById('dbStatus').textContent = 'Available'
      recentRows()
    } catch {
      document.getElementById('dbStatus').textContent = 'Unavailable'
      document.getElementById('recentSessions').textContent = 'Session history unavailable'
    }
    try {
      await getJSON('/api/cache/stats')
      document.getElementById('cacheStatus').textContent = 'Local cache'
    } catch { document.getElementById('cacheStatus').textContent = 'Unavailable' }
    try {
      const response = await fetch('/ready',{cache:'no-store'})
      const state = await response.json()
      document.getElementById('sideProvider').textContent = response.ok ? 'Verified' : state.status === 'configured' ? 'Awaiting voice' : 'Unavailable'
    } catch { document.getElementById('sideProvider').textContent = 'Unavailable' }
  }
  function filters() {
    const bar = node('div','','history-filters')
    const search = document.createElement('input')
    search.type = 'search'
    search.placeholder = 'Search sessions'
    search.setAttribute('aria-label','Search sessions')
    const subject = document.createElement('select')
    subject.setAttribute('aria-label','Filter by subject')
    for (const value of ['',...new Set(history.map(row=>row.active_topic).filter(Boolean))]) {
      const option = node('option',value || 'All subjects')
      option.value = value
      subject.append(option)
    }
    const language = document.createElement('select')
    language.setAttribute('aria-label','Filter by language')
    for (const [value,label] of [['','All languages'],['en-IN','English'],['hi-IN','Hindi'],['mr-IN','Marathi']]) {
      const option = node('option',label)
      option.value = value
      language.append(option)
    }
    const list = node('div')
    function draw() {
      list.replaceChildren()
      const rows = history.filter(row =>
        (!subject.value || row.active_topic === subject.value) &&
        (!language.value || row.language === language.value) &&
        (sessionName(row)+' '+row.id).toLocaleLowerCase().includes(search.value.toLocaleLowerCase()))
      if (!rows.length) list.append(node('p','No matching sessions'))
      for (const row of rows) {
        const item = node('div','','history-row')
        item.append(node('strong',sessionName(row)),
          node('small',shortId(row.id)+' · '+(row.language || 'Auto')+' · '+row.turns+' turns · '+new Date(row.updated_at).toLocaleString()))
        const detail = node('button','View summary')
        detail.onclick = () => showHistory(row.id)
        item.append(detail)
        list.append(item)
      }
    }
    for (const control of [search,subject,language]) control.oninput = draw
    bar.append(search,subject,language)
    viewBody.append(bar,list)
    draw()
  }
  async function showHistory(id) {
    openView('Session history')
    viewBody.append(node('p','Loading saved session…'))
    try {
      const row = await getJSON('/api/sessions/'+encodeURIComponent(id))
      viewBody.replaceChildren()
      viewBody.append(node('h3',sessionName(row)),
        node('p',shortId(row.id)+' · '+(row.language || 'Auto')+' · '+row.turns+' turns · '+row.status),
        node('p','Saved topic metadata and event types are available. Completed conversation text and live topic state are not stored for resumption.'))
      const events = node('ol')
      for (const event of row.events || []) events.append(node('li',event.event_type+' · turn '+(event.turn ?? '—')))
      viewBody.append(events)
      const back = node('button','All sessions')
      back.onclick = historyView
      const remove = node('button','Delete session')
      remove.onclick = async () => {
        if (!confirm('Delete this saved session record permanently?')) return
        try {
          await fetch('/api/sessions/'+encodeURIComponent(id),{method:'DELETE',credentials:'same-origin'}).then(response => {
            if (!response.ok) throw Error('Deletion failed')
          })
          await refreshStatus()
          historyView()
        } catch { viewBody.append(node('p','Deletion failed. Try again.')) }
      }
      viewBody.append(back,remove)
    } catch { viewBody.replaceChildren(node('p','Saved session unavailable.')) }
  }
  async function historyView() {
    await refreshStatus()
    openView('Session history')
    if (document.getElementById('dbStatus').textContent !== 'Available') {
      viewBody.append(node('p','SQLite session history is unavailable.'))
      return
    }
    filters()
  }
  async function analyticsView() {
    openView('Analytics')
    const data = [
      ['Browser TTFA P50',document.getElementById('ttfaP50Live').textContent],
      ['Browser TTFA P95',document.getElementById('ttfaP95Live').textContent],
      ['Samples',document.getElementById('ttfaCount').textContent],
      ['Current input tokens',document.getElementById('inputLive').textContent],
      ['Current output tokens',document.getElementById('outputLive').textContent],
      ['Provider',document.getElementById('providerLive').textContent],
    ]
    const list = node('dl','','analytics-list')
    for (const [name,value] of data) list.append(node('dt',name),node('dd',value))
    viewBody.append(list)
    try {
      const summary = await getJSON('/api/sessions?limit=1')
      viewBody.append(node('p','Saved sessions '+summary.stats.total_sessions+' · Recorded session events '+summary.stats.total_events))
    } catch { viewBody.append(node('p','Historical session analytics unavailable.')) }
    const insight = node('details')
    insight.append(node('summary','System insights'))
    for (const [name,id] of [
      ['Speech recognition','sttStatus'],['Chat','llmStatus'],['Speech output','ttsStatus'],
      ['Context memory','contextStatus'],['Reviewed retrieval','retrievalStatus'],
      ['Neural VAD','neuralStatus'],['Hold mode','holdStatus'],['EchoGuard','echoStatus'],
    ]) insight.append(node('p',name+' · '+document.getElementById(id).textContent))
    viewBody.append(insight)
  }
  function savedView() {
    openView('Saved lessons')
    const rows = saved()
    if (!rows.length) { viewBody.append(node('p','Save a completed lesson card to find it here.')); return }
    for (const row of rows.slice().reverse()) {
      const item = node('div','','history-row')
      item.append(node('strong',row.title),node('small',new Date(row.savedAt).toLocaleString()))
      const open = node('button','Open')
      open.onclick = () => { openView(row.title); viewBody.append(node('p',row.text,'view-summary')) }
      const remove = node('button','Remove')
      remove.onclick = () => {
        if (!confirm('Remove this saved lesson?')) return
        remember(savedKey,JSON.stringify(saved().filter(savedRow => savedRow.id !== row.id)))
        savedView()
      }
      item.append(open,remove)
      viewBody.append(item)
    }
  }
  function setLayout(value) {
    const layout = ['conversation','split','lesson'].includes(value) ? value : 'split'
    shell.dataset.layout = layout
    document.getElementById('layoutSelect').value = layout
    for (const button of document.querySelectorAll('[data-layout]')) button.setAttribute('aria-pressed',String(button.dataset.layout === layout))
    remember(layoutKey,layout)
  }
  document.getElementById('layoutSelect').onchange = event => setLayout(event.target.value)
  for (const button of document.querySelectorAll('[data-layout]')) button.onclick = () => setLayout(button.dataset.layout)
  setLayout(setting(layoutKey,'split'))
  const preferredWidth = Number(setting(widthKey,'48'))
  if (preferredWidth >= 30 && preferredWidth <= 70) shell.style.setProperty('--conversation-width',preferredWidth+'%')
  const divider = document.getElementById('workspaceDivider')
  function resize(clientX) {
    const bounds = document.querySelector('.workspace').getBoundingClientRect()
    const percent = Math.min(70,Math.max(30,100*(clientX-bounds.left)/bounds.width))
    shell.style.setProperty('--conversation-width',percent+'%')
    remember(widthKey,String(Math.round(percent)))
  }
  divider.onpointerdown = event => {
    divider.setPointerCapture(event.pointerId)
    divider.onpointermove = move => resize(move.clientX)
    divider.onpointerup = () => { divider.onpointermove = null }
    divider.onpointercancel = () => { divider.onpointermove = null }
  }
  divider.onkeydown = event => {
    if (!['ArrowLeft','ArrowRight'].includes(event.key)) return
    event.preventDefault()
    const width = Number(setting(widthKey,'48')) + (event.key === 'ArrowRight' ? 2 : -2)
    shell.style.setProperty('--conversation-width',Math.min(70,Math.max(30,width))+'%')
    remember(widthKey,String(Math.min(70,Math.max(30,width))))
  }
  document.getElementById('sidebarCollapse').onclick = () => {
    shell.classList.toggle('sidebar-collapsed')
    const expanded = !shell.classList.contains('sidebar-collapsed')
    document.getElementById('sidebarCollapse').setAttribute('aria-expanded',String(expanded))
    remember('aaroh.sidebar.collapsed',String(!expanded))
  }
  if (setting('aaroh.sidebar.collapsed') === 'true') document.getElementById('sidebarCollapse').click()
  document.getElementById('sidebarMobile').onclick = () => shell.classList.toggle('sidebar-open')
  for (const button of document.querySelectorAll('.side-nav button')) button.onclick = () => {
    shell.classList.remove('sidebar-open')
    const selected = button.dataset.view
    for (const item of document.querySelectorAll('.side-nav button')) item.setAttribute('aria-current',item === button ? 'page' : 'false')
    if (selected === 'history') historyView()
    if (selected === 'notes') document.getElementById('notes').click()
    if (selected === 'analytics') analyticsView()
    if (selected === 'saved') savedView()
    if (selected === 'settings') document.getElementById('settings').click()
    if (selected === 'live' && view.open) view.close()
  }
  document.getElementById('sideNew').onclick = () => {
    if (!document.getElementById('stop').hidden) document.getElementById('stop').click()
    document.getElementById('go').click()
    shell.classList.remove('sidebar-open')
  }
  document.getElementById('profileButton').onclick = () => {
    openView('Profile')
    viewBody.append(node('p','Guest workspace on this browser. Google sign-in is unavailable until server-side account authorization is configured and verified.'))
  }
  document.getElementById('saveLesson').onclick = () => {
    const card = document.getElementById('card')
    const text = card.textContent.trim()
    if (!card.dataset.scene || !text || !sessionId || !Notes.hasCompleted(current?.turn)) {
      document.getElementById('saveLesson').textContent = 'Finish a lesson first'
      return
    }
    const rows = saved()
    rows.push({id:crypto.randomUUID(),title:document.getElementById('title').textContent.slice(0,100),text:text.slice(0,10000),savedAt:new Date().toISOString()})
    remember(savedKey,JSON.stringify(rows.slice(-30)))
    document.getElementById('saveLesson').textContent = 'Saved'
  }
  document.getElementById('chatSearchButton').onclick = () => {
    const input = document.getElementById('chatSearch')
    input.hidden = !input.hidden
    if (!input.hidden) input.focus()
    else { input.value = ''; input.dispatchEvent(new Event('input')) }
  }
  document.getElementById('chatSearch').oninput = event => {
    const query = event.target.value.toLocaleLowerCase()
    for (const row of document.querySelectorAll('#log article')) row.hidden = !row.textContent.toLocaleLowerCase().includes(query)
  }
  for (const button of document.querySelectorAll('[data-lesson]')) button.onclick = () => {
    for (const item of document.querySelectorAll('[data-lesson]')) item.setAttribute('aria-current',item === button ? 'page' : 'false')
    const mode = button.dataset.lesson
    if (['viva','teach-back','revision'].includes(mode)) {
      const selector = document.getElementById('mode')
      if (!selector.disabled) { selector.value = mode; selector.dispatchEvent(new Event('change')) }
      else document.getElementById('modeStatus').textContent = 'Start a session to use '+mode+'.'
      document.getElementById('practice').scrollIntoView({block:'nearest'})
    } else if (mode === 'code') {
      const code = document.querySelector('#card .code')
      if (code) code.scrollIntoView({block:'nearest'})
      else document.getElementById('step').textContent = 'Ask for a code implementation to open the code view.'
    } else document.getElementById('lesson').scrollIntoView({block:'nearest'})
  }
  function session(id) {
    sessionId = id
    const copy = document.getElementById('copySession')
    copy.textContent = shortId(id)
    copy.disabled = false
    document.getElementById('textSend').disabled = false
    refreshStatus()
  }
  function ended() {
    sessionId = null
    const copy = document.getElementById('copySession')
    copy.textContent = 'Session —'
    copy.disabled = true
    document.getElementById('textSend').disabled = true
    refreshStatus()
  }
  document.getElementById('copySession').onclick = () => copyText(document.getElementById('copySession'),sessionId)
  document.getElementById('textQuestionForm').onsubmit = event => {
    event.preventDefault()
    const input = document.getElementById('textQuestion')
    const question = input.value.trim()
    if (sessionId && submitTypedQuestion(question)) input.value = ''
  }
  refreshStatus()
  setInterval(() => { if (!document.hidden) refreshStatus() },30000)
  return {session,ended,refreshStatus}
})()
