const Visuals = (() => {
  const snippet = [
    'int low = 0, high = a.length - 1;',
    'while (low <= high) {',
    '  int mid = low + (high - low) / 2;',
    '  if (a[mid] == target) return mid;',
    '  if (a[mid] < target) low = mid + 1;',
    '  else high = mid - 1;',
    '}',
    'return -1;'
  ]
  const waiting = new Map()
  const key = d => JSON.stringify([d.session,d.turn,d.clause])
  let session, turn, active, last, paint
  function reset(id, t, freeze = false) {
    cancelAnimationFrame(paint)
    paint = null
    waiting.clear()
    session = id
    turn = t
    last = -1
    active = null
    if (freeze && el('card').dataset.scene === 'true') {
      el('paused').hidden = false
      el('card').querySelector('.active')?.classList.remove('active')
    } else {
      el('paused').hidden = true
      delete el('card').dataset.scene
      show('step','VOICE LESSON')
      show('title','Ask a STEM question')
      el('card').replaceChildren(element('p','Speak in Hindi, Marathi or a mix with English. Diagrams and formulas appear with the explanation.'))
    }
  }
  function valid(d) {
    return d.session === session && d.turn === turn && Number.isSafeInteger(d.clause) && d.clause >= 0
  }
  function drop(d) {
    HUD.record('scene.drop',d)
    return false
  }
  function queueScene(d) {
    if (!valid(d) || !el('visual').checked) return drop(d)
    if (active && key(d) === key(active)) {
      if (active.drawn) return drop(d)
      HUD.record('visual.expected',d)
      return draw(d)
    }
    if (d.clause <= last) return drop(d)
    const prior = waiting.get(key(d))
    if (prior) {
      if (prior.kind === d.kind) return drop(d)
      // Prefer a structured scene, retaining its plain card if validation fails.
      const visual = prior.kind === 'visual' ? prior : d
      const card = prior.kind === 'card' ? prior : d
      waiting.set(key(d),{...visual,fallback:card})
      return true
    }
    if (waiting.size >= 32) return drop(d)
    HUD.record('visual.expected',d)
    waiting.set(key(d),d)
    return true
  }
  function onPlaybackStart(d, audible) {
    if (!valid(d) || d.clause <= last) return false
    cancelAnimationFrame(paint)
    paint = null
    last = d.clause
    active = {...d,audible}
    const pending = waiting.get(key(d))
    for (const [k,v] of waiting) if (v.clause <= last) waiting.delete(k)
    if (pending && !draw(pending) && pending.fallback) draw(pending.fallback)
    return true
  }
  function onPlaybackCut(d) {
    if (d && (!active || key(d) !== key(active))) return
    reset(session,turn,true)
    last = Infinity
  }
  function complete(d) {
    if (!active || key(d) !== key(active)) return null
    const caption = active.caption || ''
    if (paint != null) {
      cancelAnimationFrame(paint)
      paint = null
      HUD.record('scene.paint_skipped',d)
    }
    active = null
    return caption
  }
  function caption(d) {
    return active && key(d) === key(active) ? active.caption || '' : ''
  }
  function code(s) {
    const lines = s.snippet === 'binary_search' ? snippet : s.lines
    if ((s.snippet && s.snippet !== 'binary_search') || !Array.isArray(lines) ||
        !lines.length || lines.length > 60 || lines.some(l => typeof l !== 'string' || l.length > 256) ||
        (s.line != null && (!Number.isInteger(s.line) || s.line < 1 || s.line > lines.length))) throw Error()
    const box = element('div','','code'), top = element('div',s.snippet ? 'Java' : String(s.title || 'Code').slice(0,160),'codeTop')
    const copy = element('button','Copy'), block = element('code')
    copy.onclick = () => copyText(copy,lines.join('\n'))
    top.append(copy)
    lines.forEach((l,i) => {
      const row = element('div','',s.line === i+1 ? 'active' : '')
      const tokens = l.split(/(\/\/.*$|\b(?:int|while|if|else|return|const|let|def|for|in)\b|\b\d+(?:\.\d+)?\b)/g)
      tokens.forEach((token,index) => row.append(index%2 ? element('span',token,token.startsWith('//') ? 'comment' : /^\d/.test(token) ? 'number' : 'keyword') : document.createTextNode(token)))
      block.append(row)
    })
    box.append(top,block)
    return box
  }
  function array(s,box) {
    const {values:a,low,high,target} = s
    if (!Array.isArray(a) || !a.length || a.length > 16 || !Number.isFinite(target) ||
        a.some((n,i) => !Number.isFinite(n) || (i && n < a[i-1])) ||
        !Number.isInteger(low) || !Number.isInteger(high) || low < 0 || low > a.length || high < -1 || high >= a.length || low > high+1) throw Error()
    const mid = low > high ? null : low + Math.floor((high-low)/2)
    if (s.mid !== undefined && s.mid !== mid) throw Error()
    const cells = element('div','','array')
    a.forEach((v,i) => {
      const cell = element('div',i,'cell' + (i < low || i > high ? ' dim' : ''))
      cell.append(element('b',v,i === mid ? 'mid' : ''))
      const labels = ['low','mid','high'].filter((_,j) => [low,mid,high][j] === i)
      if (mid !== null && labels.length) cell.append('↑ ',labels.join(' / '))
      cells.append(cell)
    })
    const comparison = mid === null ? 'Empty range · target absent' : s.result === 'searching' && s.next_low == null && s.next_high == null ? 'Compare index '+mid+' (value '+a[mid]+') with target' : a[mid] === target ? 'Found at index '+mid :
      a[mid] < target ? a[mid]+' < '+target+' → next low = '+(mid+1) :
      a[mid]+' > '+target+' → next high = '+(mid-1)
    const caption = 'Target '+target+' · '+comparison
    box.append(cells,element('strong',caption))
    if (s.snippet || s.lines) box.append(code(s))
    return caption
  }
  function validMatrixRows(raw) {
    if (!Array.isArray(raw) || !raw.length || raw.length > 12) return null
    const rows = []
    let cols = null
    for (const row of raw) {
      if (!Array.isArray(row) || !row.length || row.length > 12) return null
      if (cols === null) cols = row.length
      else if (row.length !== cols) return null
      const cells = row.map(v => {
        if (v == null || !['string', 'number', 'boolean'].includes(typeof v)) return null
        const s = String(v).trim()
        return s.length <= 80 ? s : null
      })
      if (cells.some(c => c === null)) return null
      rows.push(cells)
    }
    return rows
  }
  function splitMatrixRow(body) {
    const clean = body.trim()
    if (!clean) return null
    let parts
    if (clean.includes(',')) parts = clean.split(',').map(x => x.trim()).filter(Boolean)
    else if (/\s{2,}|\t/.test(clean)) parts = clean.split(/\s{2,}|\t+/).map(x => x.trim()).filter(Boolean)
    else parts = clean.split(/\s+/).filter(Boolean)
    return parts.length >= 2 && parts.length <= 12 ? parts : null
  }
  function parseInlineMatrix(line) {
    // Nested literal: prefix [[a, b], [c, d]] suffix
    const nested = /^([^\[\]]*?)\[\[\s*(.+?)\s*\]\](.*)$/s.exec(line.trim())
    if (nested) {
      const rawRows = nested[2].split(/\]\s*,\s*\[/)
      if (rawRows.length >= 2 && rawRows.length <= 12) {
        const rows = rawRows.map(splitMatrixRow)
        if (rows.every(Boolean) && rows.every(r => r.length === rows[0].length)) {
          return { prefix: nested[1].trim(), rows, delim: 'bracket', suffix: nested[3].trim() }
        }
      }
    }
    // Semicolon literal: prefix [1 -2; 3 4] suffix or |1 2; 3 4| suffix
    const semi = /^([^\[\]|]*?)([\[|])\s*([^\]|]+;[^\]|]+)\s*([\]|])(.*)$/.exec(line.trim())
    if (semi && ((semi[2] === '[' && semi[4] === ']') || (semi[2] === '|' && semi[4] === '|'))) {
      const rawRows = semi[3].split(';').map(r => r.trim()).filter(Boolean)
      if (rawRows.length >= 2 && rawRows.length <= 12) {
        const rows = rawRows.map(splitMatrixRow)
        if (rows.every(Boolean) && rows.every(r => r.length === rows[0].length)) {
          return { prefix: semi[1].trim(), rows, delim: semi[2] === '|' ? 'pipe' : 'bracket', suffix: semi[5].trim() }
        }
      }
    }
    return null
  }
  function parseMultilineMatrix(lines, start) {
    const first = /^(.*?)\s*([\[(|])\s*(.+?)\s*([\]|)])$/.exec(lines[start].trim())
    if (!first) return null
    const pairs = { '[': ']', '(': ')', '|': '|' }
    const open = first[2], close = first[4]
    if (pairs[open] !== close) return null
    const rows = [], firstCells = splitMatrixRow(first[3])
    if (!firstCells) return null
    rows.push(firstCells)
    let end = start
    for (let i = start + 1; i < lines.length && rows.length < 12; i++) {
      const m = new RegExp('^\\s*\\' + open + '\\s*(.+?)\\s*\\' + close + '\\s*$').exec(lines[i].trim())
      if (!m) break
      const cells = splitMatrixRow(m[1])
      if (!cells || cells.length !== firstCells.length) break
      rows.push(cells)
      end = i
    }
    if (rows.length < 2) return null
    return { prefix: first[1].trim(), rows, delim: open === '|' ? 'pipe' : open === '(' ? 'paren' : 'bracket', suffix: '', end }
  }
  function buildMatrixElement(rows, delim = 'bracket', prefix = '', suffix = '') {
    const scroll = element('div', '', 'matrix-scroll')
    scroll.tabIndex = 0
    scroll.setAttribute('role', 'region')
    scroll.setAttribute('aria-label', `${rows.length} by ${rows[0].length} matrix`)
    const expr = element('div', '', 'matrix-equation')
    if (prefix) expr.append(element('span', prefix, 'matrix-affix'))
    const frame = element('span', '', 'matrix-frame')
    frame.dataset.delim = delim
    const table = element('table', '', 'matrix-grid')
    const tbody = element('tbody')
    for (const row of rows) {
      const tr = element('tr')
      for (const cell of row) {
        const td = element('td', cell)
        if (/^[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:\/\d+(?:\.\d+)?)?$/.test(cell.replace('−', '-'))) td.className = 'num'
        tr.append(td)
      }
      tbody.append(tr)
    }
    table.append(tbody)
    frame.append(table)
    expr.append(frame)
    if (suffix) expr.append(element('span', suffix, 'matrix-affix'))
    scroll.append(expr)
    return scroll
  }
  function renderFormulaBox(text, explicitMatrix = null) {
    const box = element('div', '', 'formula')
    const structured = explicitMatrix ? validMatrixRows(explicitMatrix) : null
    if (structured) {
      if (text) box.append(element('div', text, 'formula-prose'))
      box.append(buildMatrixElement(structured, 'bracket'))
      return box
    }
    const inlineAll = parseInlineMatrix(text)
    if (inlineAll) {
      box.append(buildMatrixElement(inlineAll.rows, inlineAll.delim, inlineAll.prefix, inlineAll.suffix))
      return box
    }
    const lines = text.split(/\r?\n/)
    let hasMatrix = false
    const parts = []
    for (let i = 0; i < lines.length; i++) {
      const block = parseMultilineMatrix(lines, i)
      if (block) {
        hasMatrix = true
        parts.push({ type: 'matrix', ...block })
        i = block.end
        continue
      }
      const lineInline = parseInlineMatrix(lines[i])
      if (lineInline) {
        hasMatrix = true
        parts.push({ type: 'matrix', ...lineInline })
        continue
      }
      if (lines[i].trim()) parts.push({ type: 'line', text: lines[i] })
    }
    if (!hasMatrix) return element('div', text, 'formula')
    for (const part of parts) {
      if (part.type === 'matrix') box.append(buildMatrixElement(part.rows, part.delim, part.prefix, part.suffix))
      else box.append(element('div', part.text, 'formula-prose'))
    }
    return box
  }
  function draw(d) {
    if (!el('visual').checked) return false
    const s = d.scene || {}, box = document.createDocumentFragment()
    let caption = '', diagram
    try {
      if (d.kind === 'card' && typeof d.text === 'string' && /^\s*@|@(?:flow|graph|map)\[/i.test(d.text)) {
        if (d.clause < 1 || typeof LessonDiagrams === 'undefined') return drop(d)
        diagram = LessonDiagrams.parse(d.text)
        box.append(LessonDiagrams.render(diagram))
        caption = diagram.caption
      } else if (s.type === 'array') caption = array(s,box)
      else if (s.type === 'code') {
        box.append(code(s))
        caption = s.title || 'Code'
      } else if (s.type === 'matrix') {
        const rows = validMatrixRows(s.matrix)
        if (!rows) return drop(d)
        const note = typeof s.explanation === 'string' && s.explanation.trim() ? s.explanation.trim() : ''
        box.append(renderFormulaBox(note, rows))
        caption = (note ? note + ' ' : '') + rows.map(r => '[ ' + r.join('  ') + ' ]').join('\n')
      } else {
        const text = s.type === 'formula' ? s.expression : d.text || s.explanation
        if (typeof text !== 'string' || !text.trim() || text.length > 2048) return drop(d)
        box.append(renderFormulaBox(text, s.matrix))
        caption = text
        if (s.type === 'formula' && Array.isArray(s.steps)) {
          const steps = s.steps.filter(t=>typeof t==='string' && t.length<=180).slice(0,16)
          if (steps.length) {
            const list=element('ol','','formulaSteps')
            steps.forEach(t=>list.append(element('li',t)))
            box.append(list)
            caption += ' · '+steps.join(' · ')
          }
        }
      }
    } catch { return drop({...d,reason:'invalid_scene'}) }
    active.drawn = true
    active.caption = String(s.caption || caption).slice(0,2048)
    el('paused').hidden = true
    const total = s.total_steps ?? s.total
    show('step',diagram?.label || (Number.isInteger(s.step) ? 'STEP '+s.step+(Number.isInteger(total) && total >= s.step ? ' OF '+total : '') : 'LESSON'))
    show('title',String(diagram?.title || s.title || 'Key idea').slice(0,160))
    el('lesson').scrollTop = 0
    el('card').replaceChildren(box)
    el('card').dataset.scene = 'true'
    if (d.restored === true) return true
    const commit = performance.now(), audible = active.audible
    HUD.record('scene.commit',{...d,commit,audible})
    paint = requestAnimationFrame(() => {
      paint = null
      if (document.hidden || !valid(d) || last !== d.clause) { HUD.record('scene.paint_skipped',d); return drop(d) }
      const visible = performance.now()
      HUD.record('scene.paint',{...d,commit,audible,visible,skew:audible == null ? null : visible-audible,source:'rAF proxy'})
    })
    return true
  }
  function clear() {
    const prior = last, playing = active
    reset(session,turn)
    last = prior
    if (playing) active = {...playing,caption:'',drawn:false}
  }
  function restoreContext(scene,id,t) {
    // The snapshot's visible scene is authoritative; rendering has no audio side effects.
    if (!scene || typeof scene !== 'object' || !['array','code','formula','matrix'].includes(scene.type)) return false
    const previous = {session,turn,last,active,waiting:new Map(waiting)}
    cancelAnimationFrame(paint)
    paint = null
    waiting.clear()
    session = id; turn = t; last = 0
    active = {kind:'visual',session:id,turn:t,clause:0,scene,restored:true,audible:null}
    if (draw(active)) return true
    ;({session,turn,last,active} = previous)
    waiting.clear()
    for (const [key,value] of previous.waiting) waiting.set(key,value)
    return false
  }
  return {clear,reset,queueScene,onPlaybackStart,onPlaybackCut,complete,caption,restoreContext}
})()
