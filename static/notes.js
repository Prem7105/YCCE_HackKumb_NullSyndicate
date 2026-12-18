const Notes = (() => {
  const labels = {
    en:'Topic|Concepts|Visuals and formulas|Examples|Doubts|Mistakes and corrections|Viva|Bookmarks|Revision|Incomplete|Independent|Assisted|Unresolved|Ungraded',
    hi:'विषय|अवधारणाएँ|चित्र और सूत्र|उदाहरण|शंकाएँ|गलतियाँ और सुधार|मौखिक परीक्षा|बुकमार्क|दोहराव|अधूरा|स्वतंत्र|सहायता से|अनसुलझा|बिना अंक',
    mr:'विषय|संकल्पना|आकृत्या आणि सूत्रे|उदाहरणे|शंका|चुका आणि दुरुस्त्या|तोंडी परीक्षा|खुणा|उजळणी|अपूर्ण|स्वतंत्र|मदतीने|न सुटलेले|गुणांकन नाही'
  }
  const grades = ['independent','assisted','unresolved','ungraded']
  let rows, snapshot, job, language, topic, duration
  function reset() {
    clearTimeout(job)
    el('preview').close()
    show('markdown','')
    rows = []
    topic = 'Open lesson'; duration = '00:00'
    snapshot = {}
    language = 'en'
    el('practice').hidden = true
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
  function confirmed(state) {
    if (Array.isArray(state.completed)) for (const row of state.completed) {
      const existing = rows.find(r => r.turn === row.turn && r.clause === row.clause && !r.incomplete)
      if (existing && typeof row.text === 'string') {
        existing.text ||= row.text
        if (typeof row.formula === 'string') existing.caption ||= row.formula
      }
    }
    for (const [target,source] of [['bookmarks','bookmarks'],['doubts','pending_doubts'],['mistakes','learning']]) {
      if (Array.isArray(state[source])) snapshot[target] = state[source].filter(item => Number.isInteger(item?.turn))
    }
    if (Array.isArray(state.viva)) snapshot.viva = state.viva
    if (el('preview').open) render()
  }
  function results() {
    return Array.isArray(snapshot.viva) ? snapshot.viva.filter(r => r && grades.includes(r.status)) : []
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
      add(6,r,[titles[10+grades.indexOf(r.status)],r.question,r.original,r.correction].filter(Boolean).join(' · '))
    }
    return '# Aaroh — '+topic+'\n\n'+duration+'\n\n'+sections.map((list,i) => list.length ?
      '## '+titles[i]+'\n'+[...new Set(list)].join('\n') : '').filter(Boolean).join('\n\n')+'\n'
  }
  function render() {
    clearTimeout(job)
    for (const id of ['copy','download','print']) el(id).disabled = true
    show('copy','Copy')
    job = setTimeout(() => {
      show('markdown',build())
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
  return {reset,update,confirmed,metadata(t,d){topic=t;duration=d},add:row => rows.push(row),lang(code){language = labels[code?.slice(0,2)] ? code.slice(0,2) : 'en'}}
})()
