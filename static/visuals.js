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
  function draw(d) {
    if (!el('visual').checked) return false
    const s = d.scene || {}, box = document.createDocumentFragment()
    let caption = ''
    try {
      if (s.type === 'array') caption = array(s,box)
      else if (s.type === 'code') {
        box.append(code(s))
        caption = s.title || 'Code'
      } else {
        const text = s.type === 'formula' ? s.expression : d.text || s.explanation
        if (typeof text !== 'string' || !text.trim() || text.length > 2048) return drop(d)
        box.append(element('div',text,'formula'))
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
    } catch { return drop(d) }
    active.drawn = true
    active.caption = String(s.caption || caption).slice(0,2048)
    el('paused').hidden = true
    const total = s.total_steps ?? s.total
    show('step',Number.isInteger(s.step) ? 'STEP '+s.step+(Number.isInteger(total) && total >= s.step ? ' OF '+total : '') : 'LESSON')
    show('title',String(s.title || 'Key idea').slice(0,160))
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
    if (!scene || typeof scene !== 'object' || !['array','code','formula'].includes(scene.type)) return false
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
