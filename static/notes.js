const Notes = (() => {
  const labels = {
    en:'Topic|Concepts|Visuals and formulas|Examples|Doubts|Mistakes and corrections|Viva|Bookmarks|Revision|Incomplete|Independent|Assisted|Unresolved|Ungraded',
    hi:'विषय|अवधारणाएँ|चित्र और सूत्र|उदाहरण|शंकाएँ|गलतियाँ और सुधार|मौखिक परीक्षा|बुकमार्क|दोहराव|अधूरा|स्वतंत्र|सहायता से|अनसुलझा|बिना अंक',
    mr:'विषय|संकल्पना|आकृत्या आणि सूत्रे|उदाहरणे|शंका|चुका आणि दुरुस्त्या|तोंडी परीक्षा|खुणा|उजळणी|अपूर्ण|स्वतंत्र|मदतीने|न सुटलेले|गुणांकन नाही'
  }
  const grades = ['independent','assisted','unresolved','ungraded']
  let rows, snapshot, job, language, topic, duration, sessionDate, sessionId, archives = []
  function reset(preserveArchives=false) {
    if (!preserveArchives) archives = []
    clearTimeout(job)
    el('preview').close()
    show('markdown','')
    rows = []
    sessionId = null
    topic = 'Open lesson'; duration = '00:00'; sessionDate = new Date().toLocaleString()
    snapshot = {}
    language = 'en'
    el('practice').hidden = false
    el('mode').disabled = true
    show('modeStatus','Start a session to enable available learning modes.')
    el('question').hidden = true
    show('feedback','')
    show('question','')
    show('score','')
    el('hint').disabled = true
    el('mode').value = 'tutor'
  }
  function update(data) {
    if (data.confirmed !== true || !Number.isInteger(data.turn) ||
        (snapshot.revision != null && !(data.revision > snapshot.revision))) return
    snapshot = data
    if (['tutor','viva','teach-back','revision'].includes(data.mode)) {
      el('practice').hidden = false
      el('mode').value = data.mode
    }
    show('question',typeof data.question === 'string' ? data.question : '')
    el('hint').disabled = !data.question || data.mode !== 'viva'
    const counts = grades.map(g => results().filter(r => r.status === g).length)
    const [independent,assisted,unresolved,ungraded] = counts
    show('score','Independent '+independent+'/'+(independent+assisted+unresolved)+' graded · Assisted '+assisted+' · Unresolved '+unresolved+' · Ungraded '+ungraded)
  }
  function addRow(row) {
    if (!Number.isSafeInteger(row?.turn)) return
    const kind = row.prompt ? 'prompt' : row.incomplete ? 'interrupted' : 'completed'
    const prior = rows.find(r=>r.session === sessionId && r.turn === row.turn && r.clause === row.clause && r.kind === kind)
    if (prior) {
      for (const key of ['text','caption','prompt']) if (!prior[key] && typeof row[key] === 'string') prior[key] = row[key]
      return
    }
    rows.push({...row,session:sessionId,kind})
  }
  function confirmed(state) {
    if (Array.isArray(state.completed)) for (const row of state.completed) {
      const existing = rows.find(r => r.session === sessionId && r.turn === row.turn && r.clause === row.clause && r.kind === 'completed')
      if (existing && typeof row.text === 'string') {
        existing.text ||= row.text
        if (typeof row.formula === 'string') existing.caption ||= row.formula
        if (row.calculation && Number.isFinite(row.calculation.value) && typeof row.calculation.unit === 'string') {
          const inputs = row.calculation.inputs && typeof row.calculation.inputs === 'object' ? Object.entries(row.calculation.inputs).filter(([name,q])=>Number.isFinite(q?.value) && typeof q.unit === 'string').map(([name,q])=>name+' = '+q.value+' '+q.unit) : []
          existing.verified = [...inputs,row.calculation.value+' '+row.calculation.unit,...(Array.isArray(row.calculation.steps) ? row.calculation.steps.filter(x=>typeof x==='string') : [])].join(' · ')
        }
      }
    }
    for (const [target,source] of [['bookmarks','bookmarks'],['doubts','pending_doubts'],['mistakes','learning']]) {
      if (Array.isArray(state[source])) snapshot[target] = state[source].filter(item => Number.isInteger(item?.turn))
    }
    if (state.notes && typeof state.notes === 'object') {
      for (const name of ['formulas','examples','mistakes','doubts','bookmarks']) {
        if (Array.isArray(state.notes[name])) snapshot[name] = state.notes[name].filter(row=>Number.isInteger(row?.turn))
      }
    }
    if (state.viva && typeof state.viva === 'object') snapshot.viva = Array.isArray(state.viva) ? state.viva : state.viva.history
    snapshot.counts = state.viva?.counts
    snapshot.mode = state.mode
    if (typeof state.topic === 'string' && state.topic.trim()) snapshot.lessonTopic = state.topic
    if (Array.isArray(state.topics)) snapshot.lessonTopics = state.topics.filter(t=>typeof t==='string' && t.trim())
    snapshot.misconceptions = state.misconceptions
    snapshot.revisionTopics = state.revision_topics
    if (el('preview').open) render()
  }
  function results() {
    return Array.isArray(snapshot.viva) ? [...new Map(snapshot.viva.filter(r=>r && (grades.includes(r.status) || r.status === 'pending')).map(r=>[r.id ?? JSON.stringify([r.turn,r.question]),r])).values()] : []
  }
  function build() {
    const titles = labels[el('locale').value].split('|')
    const sections = titles.slice(0,10).map(() => [])
    function add(i,r,text) {
      if (!Number.isInteger(r?.turn) || typeof text !== 'string' || !text.trim()) return
      const safe = text.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/[\r\n]+/g,' ').replace(/([\\*_`[\]])/g,'\\$1')
      sections[i].push('- [T'+r.turn+(r.clause == null ? '' : '.'+r.clause)+'] '+safe)
    }
    add(0,snapshot,snapshot.summary)
    for (const row of rows) {
      if (row.prompt) add(0,row,row.prompt)
      else if (row.incomplete) add(9,row,titles[9])
      else {
        add(1,row,row.text)
        add(2,row,row.caption)
        if(row.verified) add(3,row,'Verified calculation · '+row.verified)
      }
    }
    // Confirmed snapshot lists contain delivered material only. Never read answer keys.
    for (const [i,name] of ['topics','concepts','formulas','examples','doubts','mistakes','viva','bookmarks','revisionTasks'].entries()) {
      if (!Array.isArray(snapshot[name]) || name === 'viva') continue
      for (const r of snapshot[name]) {
        if (!r || r.completed === false || r.delivered === false) continue
        if (r.clause != null && !rows.some(x => !x.incomplete && x.turn === r.turn && x.clause === r.clause)) continue
        add(i,r,name === 'mistakes' ? [r.original,r.correction].filter(Boolean).join(' → ') : r.text)
      }
    }
    for (const r of results()) {
      add(6,r,[r.status === 'pending' ? ({en:'Awaiting answer',hi:'उत्तर शेष',mr:'उत्तर बाकी'})[el('locale').value] : titles[10+grades.indexOf(r.status)],r.question || r.prompt,r.original,r.feedback,r.correction,r.used_hint ? 'Hint used' : null].filter(Boolean).join(' · '))
    }
    if (Array.isArray(snapshot.lessonTopics)) sections[0].push(...snapshot.lessonTopics.map(t=>'- '+t.replace(/[&<>]/g,'')))
    const confirmedState = []
    if (snapshot.misconceptions && typeof snapshot.misconceptions === 'object') for (const [concept,corrected] of Object.entries(snapshot.misconceptions)) {
      if (typeof corrected === 'boolean') confirmedState.push('- '+concept.replace(/[<>]/g,'')+' · '+(corrected ? 'Corrected' : 'Unresolved'))
    }
    sections[5].push(...confirmedState)
    if (Array.isArray(snapshot.revisionTopics)) sections[8].push(...snapshot.revisionTopics.filter(t=>typeof t==='string').map(t=>'- '+t.replace(/[<>]/g,'')))
    if (snapshot.counts && grades.every(g=>Number.isSafeInteger(snapshot.counts[g]) && snapshot.counts[g]>=0)) sections[6].unshift('- '+grades.map((g,i)=>titles[10+i]+': '+snapshot.counts[g]).join(' · '))
    return '# Aaroh — '+(snapshot.lessonTopic || topic)+'\n\n'+sessionDate+' · '+duration+' · '+language+(snapshot.mode ? ' · '+snapshot.mode : '')+'\n\n'+sections.map((list,i) => list.length ?
      '## '+titles[i]+'\n'+[...new Set(list)].join('\n') : '').filter(Boolean).join('\n\n')+'\n'
  }
  function render() {
    clearTimeout(job)
    for (const id of ['copy','download','print']) el(id).disabled = true
    show('copy','Copy')
    job = setTimeout(() => {
      show('markdown',[...archives,build()].join('\n\n---\n\n'))
      for (const id of ['copy','download','print']) el(id).disabled = false
    },0)
  }
  el('notes').onclick = () => {
    el('locale').value = language
    render()
    el('preview').showModal()
  }
  el('locale').onchange = render
  el('download').onclick = () => download('aaroh.md',el('markdown').textContent,'text/markdown')
  el('copy').onclick = () => copyText(el('copy'),el('markdown').textContent)
  el('print').onclick = () => window.print()
  reset()
  return {reset,archive(){if(rows.length || snapshot.viva?.length) archives.push(build()); rows=[]; snapshot={}},update,confirmed,metadata(t,d){topic=t;duration=d},session(id){sessionId=id},add:addRow,hasCompleted(turn){return rows.some(row=>row.session===sessionId && row.turn===turn && row.kind==='completed')},lang(code){language = labels[code?.slice(0,2)] ? code.slice(0,2) : 'en'}}
})()
