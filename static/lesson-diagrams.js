// Diagram cards are data. Session and playback eligibility belong to Visuals.
const LessonDiagrams = (() => {
  const titles = {flow:'Flowchart', map:'Mind map', graph:'Connected graph'}
  function check(ok, reason) {
    if (!ok) throw new Error(reason)
  }

  // First mention defines a node. Later mentions must use its exact NFC name.
  function parse(text) {
    if (typeof text !== 'string') return null
    check(text.length <= 4096, 'size')
    if (!/^\s*@|@(?:flow|map|graph)\[/i.test(text)) return null
    check(text.length <= 180, 'size')
    const match = /^@(flow|map|graph)\[([^\[\]|]+)\]$/u.exec(text)
    check(match && !/(?:javascript|vbscript|data) *:/i.test(text), 'syntax')
    const kind = match[1], [heading,...paths] = match[2].split(';')
    function label(raw, limit) {
      const value = raw.normalize('NFC').replace(/^ +| +$/g,'')
      check(value.length <= limit && /^[\p{L}\p{N}][\p{L}\p{N}\p{M} ?.,()+/%=²°−-]*$/u.test(value), 'label')
      return value
    }
    const title = label(heading,48), nodes = [], edges = []
    function id(raw) {
      const name = label(raw,32)
      if (!nodes.includes(name)) nodes.push(name)
      check(nodes.length <= 8, 'nodes')
      return nodes.indexOf(name)
    }
    for (const path of paths) {
      const [start,...steps] = path.split('>')
      check(steps.length, 'path')
      let a = id(start)
      for (const step of steps) {
        const parts = step.split(':')
        check(parts.length === 1 || (parts.length === 2 && kind !== 'map'), 'edge')
        const b = id(parts.pop()), tag = parts.length ? label(parts[0],12) : ''
        check(a !== b && !edges.some(e => e.a === a && e.b === b), 'duplicate_or_self')
        edges.push({a,b,tag})
        check(edges.length <= 10, 'edges')
        a = b
      }
    }
    check(nodes.length >= 3, 'nodes')
    const children = nodes.map((_,i) => edges.filter(e => e.a === i).map(e => e.b))
    const parents = nodes.map((_,i) => edges.filter(e => e.b === i).map(e => e.a))
    const seen = new Set([0])
    for (const i of seen) {
      for (const j of [...children[i], ...(kind === 'graph' ? parents[i] : [])]) seen.add(j)
    }
    check(seen.size === nodes.length, 'disconnected')
    if (kind === 'map') check(parents.every((p,i) => p.length === (i ? 1 : 0)), 'tree')
    const relations = edges.map(({a,b,tag}) => nodes[a] + (tag ? ' — ' + tag : '') + ' → ' + nodes[b])
    return {title,kind,nodes,edges,children,parents,relations,label:titles[kind],caption:[title,...relations].join(' · ')}
  }

  // Allocate one row per leaf, a ring for networks,
  // or topological ranks for processes. Return edges use the outside gutters.
  function layout(g, heights, folded = new Set(), width = 148, narrow = false) {
    const {kind,nodes,children,edges} = g
    heights = heights.map(() => Math.max(...heights))
    const pos = [], colors = [], routes = [], pad = 22
    let w, h
    const put = (i,x,y,level) => { pos[i] = {x,y,level,w:width,h:heights[i]} }
    const outline = kind === 'map' && narrow
    if (outline) {
      // Keep the hierarchy legible in a phone-sized viewport without shrinking type.
      let y = pad, depth = 0
      function place(i,d,color) {
        colors[i] = color
        depth = Math.max(depth,d)
        put(i,pad+width/2+d*32,y+heights[i]/2,d)
        y += heights[i]+16
        if (!folded.has(i)) children[i].forEach((j,k) => place(j,d+1,d ? color : k+1))
      }
      place(0,0,0)
      w = width+2*pad+depth*32
      h = y-16+pad
    } else if (kind === 'map') {
      let y = pad, depth = 0
      function place(i,d,color) {
        depth = Math.max(depth,d)
        colors[i] = color
        const kids = folded.has(i) ? [] : children[i]
        kids.forEach((j,k) => place(j,d+1,d ? color : k+1))
        const center = kids.length ? (pos[kids[0]].y + pos[kids.at(-1)].y)/2 : y + heights[i]/2
        if (!kids.length) y += heights[i]+24
        put(i,pad+width/2+d*(width+48),center,d)
      }
      place(0,0,0)
      w = 2*pad + width + depth*(width+48)
      h = y-24+pad
    } else {
      const ring = kind === 'graph'
      const rows = []
      if (ring) {
        const count = Math.ceil(nodes.length/2)
        for (let r=0; r<count; r++) rows.push([r,...(nodes.length-1-r === r ? [] : [nodes.length-1-r])])
      } else {
        // Ignore DFS back edges only for ranking. Keep all of them for drawing.
        const pending = new Set(), visited = new Set(), order = [], back = new Set()
        function visit(i) {
          visited.add(i)
          pending.add(i)
          for (const j of children[i]) {
            if (pending.has(j)) back.add(i+':'+j)
            else if (!visited.has(j)) visit(j)
          }
          pending.delete(i)
          order.push(i)
        }
        visit(0)
        const depth = nodes.map(() => 0)
        for (const i of order.reverse()) {
          for (const j of children[i]) {
            if (!back.has(i+':'+j)) depth[j] = Math.max(depth[j],depth[i]+1)
          }
        }
        depth.forEach((d,i) => (rows[d] ||= []).push(i))
      }
      const gap = ring ? (edges.some(e => e.tag) ? 132 : narrow ? 42 : 74) : 24
      const levels = []
      rows.forEach((row,r) => row.forEach(i => levels[i]=r))
      const external = edges.filter(({a,b}) => ring ? Math.abs(levels[b]-levels[a]) > 1 : levels[b]-levels[a] !== 1)
      const margin = pad + Math.ceil(external.length/2)*14
      w = margin*2 + Math.max(...rows.map(row => row.length))*(width+gap)-gap
      h = pad + (external.length ? 24 : 0)
      rows.forEach((row,r) => {
        const height = Math.max(...row.map(i => heights[i]))
        row.forEach((i,k) => put(i,w/2+(k-(row.length-1)/2)*(width+gap),h+height/2,r))
        h += height
        if (r+1 < rows.length) h += external.length ? 92 : edges.some(e => e.tag) ? 74 : 56
      })
      h += pad + (external.length ? 24 : 0)
    }

    let lane = 0
    const ports = new Map()
    function port(i,side,k) {
      const key = i+side
      if (!ports.has(key)) ports.set(key,[])
      ports.get(key).push(k)
    }
    edges.forEach(({a,b},k) => {
      const p = pos[a], q = pos[b]
      if (!p || !q) return
      let from = 'bottom', to = 'top', outside = false
      if (kind === 'map' || (kind === 'graph' && p.level === q.level)) {
        from = q.x > p.x ? 'right' : 'left'
        to = from === 'right' ? 'left' : 'right'
      } else if (kind === 'graph' && p.level-q.level === 1) {
        from = 'top'
        to = 'bottom'
      } else if (q.level-p.level !== 1) {
        outside = true
        if (q.level < p.level) { from = 'top'; to = 'bottom' }
      }
      routes[k] = {from,to,outside}
      port(a,from,k)
      port(b,to,k)
    })
    function point(i,side,k) {
      const p = pos[i], list = ports.get(i+side)
      const offset = list.indexOf(k)-(list.length-1)/2
      if (side === 'left' || side === 'right') return [p.x+(side==='left'?-1:1)*p.w/2,p.y+offset*10]
      return [p.x+offset*14,p.y+(side==='top'?-1:1)*p.h/2]
    }
    routes.forEach((route,k) => {
      const {a,b} = edges[k], {from,to,outside} = route
      const [x,y] = point(a,from,k), [u,v] = point(b,to,k)
      const mx = (x+u)/2, my = (y+v)/2
      let d = 'M'+x+' '+y, label = [mx,my]
      if (outline) {
        const p = pos[a], q = pos[b]
        const rail = p.x-width/2+22
        d = 'M'+rail+' '+(p.y+p.h/2)+' V'+q.y+' H'+(q.x-width/2)
      } else if (outside) {
        const rail = 12+Math.floor(lane/2)*14, side = lane++%2 ? w-rail : rail
        const dy = from === 'top' ? -20 : 20
        d += ' V'+(y+dy)+' H'+side+' V'+(v-dy)+' H'+u+' V'+v
        label = [(side+x)/2,y+dy]
      } else if (from === 'right' || from === 'left') {
        d += ' C'+mx+' '+y+' '+mx+' '+v+' '+u+' '+v
      } else {
        d += ' C'+x+' '+my+' '+u+' '+my+' '+u+' '+v
      }
      Object.assign(route,{d,label})
    })
    return {w,h,pos,routes,colors}
  }

  function html(tag,name,text='') {
    const n = document.createElement(tag)
    n.className = 'ld-'+name
    n.textContent = text
    return n
  }
  function button(name,text,hint) {
    const n = html('button',name,text)
    n.type = 'button'
    if (hint) n.setAttribute('aria-label',hint)
    return n
  }
  function svg(tag,attrs) {
    const n = document.createElementNS('http://www.w3.org/2000/svg',tag)
    for (const [key,value] of Object.entries(attrs)) n.setAttribute(key,value)
    return n
  }
  let count = 0
  const palette = ['#1955ad','#1769ae','#067566','#7746a3','#a74619','#a02460','#4753af','#46691e']
  function render(g) {
    const view = html('aaroh-diagram',g.kind)
    view.setAttribute('role','group')
    view.setAttribute('aria-label',g.title)
    const bar = html('div','bar'), scroll = html('div','scroll'), frame = html('div','frame')
    const plane = html('div','plane'), layer = svg('svg',{'aria-hidden':'true'})
    const focus = html('div','focus'), details = html('details','details'), list = html('ul','list')
    const fold = button('fold',''), percent = html('span','scale')
    const down = button('zoom','−','Zoom out'), up = button('zoom','+','Zoom in')
    const reset = button('reset','Reset','Reset view'), fit = button('fit','Fit','Fit to view')
    scroll.tabIndex = 0
    scroll.setAttribute('role','region')
    scroll.setAttribute('aria-label','Scrollable diagram')
    focus.setAttribute('aria-live','polite')
    bar.append(down,percent,up,fit,reset)
    plane.append(layer)
    frame.append(plane)
    scroll.append(frame)
    details.append(html('summary','summary','All connections ('+g.edges.length+')'),list)
    view.append(bar,scroll,focus,fold,details)
    let selected = -1, zoom = 1, auto = true, shape
    const folded = new Set()
    const nodes = g.nodes.map((name,i) => {
      const n = button('node',name)
      const degree = g.children[i].length
      n.dataset.role = g.kind === 'map' ? (i ? 'branch':'root') : g.kind === 'graph' ? 'vertex'
        : degree > 1 ? 'decision' : !degree ? 'end' : !i ? 'start' : 'process'
      n.onclick = () => select(i === selected ? -1 : i)
      plane.append(n)
      return n
    })
    const markerId = 'ld-tip-'+(++count)
    const tip = svg('marker',{id:markerId,markerWidth:10,markerHeight:10,refX:9,refY:5,
                              orient:'auto',markerUnits:'userSpaceOnUse'})
    tip.append(svg('path',{d:'M0 0 L10 5 L0 10 Z',fill:'context-stroke'}))
    const defs = svg('defs',{})
    defs.append(tip)
    layer.append(defs)
    const wires = g.edges.map(({tag},k) => {
      const path = svg('path',{fill:'none',class:'ld-line'})
      if (g.kind !== 'map') path.setAttribute('marker-end','url(#'+markerId+')')
      layer.append(path)
      const chip = html('span','tag',tag)
      plane.append(chip)
      list.append(html('li','item',g.relations[k]))
      return {path,chip}
    })
    function select(index) {
      selected = index
      const near = new Set([index]), lines = []
      wires.forEach(({path,chip},k) => {
        const {a,b} = g.edges[k], on = a === index || b === index
        if (on) {
          near.add(a)
          near.add(b)
          lines.push((a === index ? 'Out · ' : 'In · ')+g.relations[k])
        }
        for (const item of [path,chip]) {
          item.classList.toggle('ld-on',on)
          item.classList.toggle('ld-soft',index >= 0 && !on)
        }
      })
      nodes.forEach((n,i) => {
        n.setAttribute('aria-pressed',String(i === index))
        n.classList.toggle('ld-soft',index >= 0 && !near.has(i))
      })
      focus.replaceChildren(...(lines.length ? lines : ['Select a node to trace its connections.']).map(s => html('div','relation',s)))
      fold.hidden = !(g.kind === 'map' && index > 0 && g.children[index].length)
      fold.textContent = folded.has(index) ? 'Expand branch' : 'Collapse branch'
      fold.setAttribute('aria-expanded',String(!folded.has(index)))
    }
    fold.onclick = () => {
      if (folded.has(selected)) folded.delete(selected)
      else folded.add(selected)
      draw()
      select(selected)
      nodes[selected].focus()
    }
    view.onkeydown = e => {
      if (e.key === 'Escape') {
        select(-1)
        return
      }
      if (!nodes.includes(e.target) || !/^Arrow(Up|Down|Left|Right)$/.test(e.key)) return
      e.preventDefault()
      const visible = nodes.filter(n => !n.hidden), dir = /Left|Up/.test(e.key) ? -1 : 1
      visible[(visible.indexOf(e.target)+dir+visible.length)%visible.length].focus()
    }
    function scale(value,automatic=false) {
      auto = automatic
      zoom = Math.min(2,Math.max(.4,value))
      plane.style.transform = 'scale('+zoom+')'
      frame.style.width = Math.ceil(shape.w*zoom)+'px'
      frame.style.height = Math.ceil(shape.h*zoom)+'px'
      percent.textContent = Math.round(zoom*100)+'%'
      down.disabled = zoom <= .4
      up.disabled = zoom >= 2
    }
    function fitView() {
      scale(Math.min(1,scroll.clientWidth/shape.w,scroll.clientHeight/shape.h))
      scroll.scrollTo(0,0)
    }
    up.onclick = () => scale(zoom+.15)
    down.onclick = () => scale(zoom-.15)
    reset.onclick = () => { scale(1); scroll.scrollTo(0,0) }
    fit.onclick = fitView
    function draw() {
      const compact = scroll.clientWidth < 410
      const narrow = g.kind === 'map' ? scroll.clientWidth < 600 : compact
      const width = g.kind === 'map' ? 160 : compact ? Math.max(106,Math.min(132,Math.floor((scroll.clientWidth-50)/2))) : 152
      nodes.forEach(n => {
        n.hidden = false
        n.style.width = width+'px'
        n.style.height = 'auto'
      })
      shape = layout(g,nodes.map(n => n.offsetHeight),folded,width,narrow)
      const {w,h,pos,colors,routes} = shape
      plane.style.width = w+'px'
      plane.style.height = h+'px'
      layer.setAttribute('viewBox','0 0 '+w+' '+h)
      const taken = []
      nodes.forEach((n,i) => {
        const p = pos[i]
        n.hidden = !p
        if (!p) return
        taken.push(p)
        n.style.left = p.x+'px'
        n.style.top = p.y+'px'
        n.style.height = p.h+'px'
        n.style.setProperty('--ld-color',palette[colors[i] ?? i])
        n.classList.toggle('ld-folded',folded.has(i))
      })
      wires.forEach(({path,chip},k) => {
        const route = routes[k]
        path.style.display = route ? '' : 'none'
        chip.hidden = !route || !chip.textContent
        if (!route) return
        path.setAttribute('d',route.d)
        if (g.kind === 'map') path.style.setProperty('--ld-wire',palette[colors[g.edges[k].b]])
      })
      // Keep crowded edge labels in the text key instead of covering another label.
      const sizes = wires.map(({chip}) => ({w:chip.offsetWidth,h:chip.offsetHeight}))
      const overflow = []
      wires.forEach(({chip},k) => {
        if (chip.hidden) return
        const [x,y] = routes[k].label, size = sizes[k]
        if (x-size.w/2 < 2 || x+size.w/2 > w-2 || taken.some(p =>
          Math.abs(x-p.x)*2 < size.w+p.w+6 && Math.abs(y-p.y)*2 < size.h+p.h+6)) {
          chip.hidden = true
          overflow.push(g.relations[k])
        } else {
          taken.push({x,y,...size})
          chip.style.left = x+'px'
          chip.style.top = y+'px'
        }
      })
      key.textContent = overflow.join(' · ')
      key.hidden = !overflow.length
      if (auto) scale(Math.max(.9,Math.min(1,scroll.clientWidth/w)),true)
      else scale(zoom)
    }
    const key = html('div','key')
    scroll.after(key)
    select(-1)
    view.mount = () => {
      draw()
      let width = scroll.clientWidth
      const observer = new ResizeObserver(() => {
        if (view.isConnected && width !== scroll.clientWidth) {
          width = scroll.clientWidth
          draw()
        }
      })
      observer.observe(scroll)
      return () => observer.disconnect()
    }
    return view
  }
  if (typeof customElements !== 'undefined') {
    customElements.define('aaroh-diagram',class extends HTMLElement {
      connectedCallback() { this.cleanup = this.mount?.() }
      disconnectedCallback() { this.cleanup?.(); this.cleanup = null }
    })
  }
  return {parse,layout,render}
})()
if (typeof module !== 'undefined') module.exports = LessonDiagrams
