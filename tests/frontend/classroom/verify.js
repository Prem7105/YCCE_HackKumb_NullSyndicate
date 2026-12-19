'use strict'
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

// Functions executed in the fixture page use the real DOM and dispatchers.
function inspectPage() {
  window.check = (ok,message) => { if (!ok) throw Error(message+' at '+innerWidth) }
  window.checkLayout = () => {
    const ids = Array.from(document.querySelectorAll('[id]'),n=>n.id)
    check(new Set(ids).size===ids.length,'duplicate ID')
    check(window.initialIds.every(id=>el(id) || (id==='empty' && el('log').children.length)),'missing ID')
    const rect = id=>el(id).getBoundingClientRect()
    const orb=rect('orb'), stage=rect('stage')
    check(orb.width>0 && orb.height>0 && orb.left>=stage.left && orb.right<=stage.right &&
      orb.top>=stage.top && orb.bottom<=stage.bottom,'orb outside stage '+JSON.stringify({orb:orb.toJSON(),stage:stage.toJSON()}))
    const grid=getComputedStyle(document.querySelector('.workspace')).gridTemplateAreas
    check(innerWidth>=1024 || grid.includes('stage'),'stage grid '+grid)
    check(innerWidth>=1024 || grid.includes('classroom')!==el('classroom').hidden,'classroom grid '+grid)
    if (el('classroom').hidden) check(!rect('classroom').height,'empty row')
    else check(rect('classroom').top>=stage.bottom,'stage overlap')
    if (innerWidth<1024) check(stage.bottom<=rect('lesson').top && rect('lesson').bottom<=rect('transcript').top &&
      rect('transcript').bottom<=rect('practice').top,'mobile order')
    else check(rect('transcript').right<=rect('lesson').left && rect('transcript').top>=stage.bottom,
      'desktop split workspace')
    check(document.documentElement.scrollWidth<=innerWidth,'horizontal overflow')
    for (const id of ['mute','stop','go','lang','hudToggle']) {
      if (el(id).hidden) continue
      const r=rect(id)
      const parent=id==='hudToggle'?document.querySelector('.session-dock'):el('stage')
      const inFlow=getComputedStyle(parent).position==='static'
      check(r.width>0 && r.left>=0 && r.right<=innerWidth &&
        r.bottom<=(inFlow ? document.documentElement.scrollHeight : innerHeight)+1,'control '+id)
    }
  }
  window.initialIds=Array.from(document.querySelectorAll('[id]'),n=>n.id)
  check(initialIds.length===136,'initial IDs')
  check(!!document.querySelector('.dashboard-sidebar .brand') && !!el('textQuestionForm') &&
    !!el('workspaceDivider'),'connected dashboard')
  for (const selector of ['.levels-well','#stage .orb','#stage .stage-copy','.lang-field #lang']) {
    check(document.querySelectorAll(selector).length===1,selector)
  }
  checkLayout()
}

async function initial(evaluate) {
  await evaluate('('+inspectPage+')()')
  const assets=await evaluate('Array.from(document.querySelectorAll("link[rel=stylesheet],script[src]"),n=>n.getAttribute("href")||n.getAttribute("src"))')
  assert.deepEqual(assets,['design-tokens.css','styles.css','design-visuals.css','lesson-diagrams.css','design-learning.css',
    'design-session.css','design-classroom.css','dashboard.css','hud.js','lesson-diagrams.js','visuals.js','notes.js','classroom-ui/classroom.js','main.js','dashboard.js','aurora.js'])
}

function switchTopics() {
  const {s,port,sent,base}=fixtureSession
  checkLayout()
  check(port[0].kind==='session.init' && port.findIndex(d=>d.kind==='classroom.query')>0,'query ordering')
  const context=base.state.context
  const circuit={type:'formula',expression:'12 V / 4 Ω = 3 A'}
  const code={type:'code',title:'Python',lines:['v = 12','print(v / 4)'],line:2}
  const viva={active_question:'4:1',prompt:'What is current?',hint_available:true,answer:'private-key',
    counts:{independent:1,assisted:0,unresolved:0,ungraded:0},history:[{id:'3:1',turn:3,status:'independent',question:'Earlier question'}]}
  const threads=[...context.threads.slice(0,2),{id:'py',domain:'code',label:'Python'},
    ...['विद्युत प्रवाह आणि प्रतिरोध ','गणितीय समीकरण ','Long topic '].map((label,i)=>({id:'extra'+i,label:label.repeat(2),domain:'physics'}))]
  const sources=['Source one','Source two'].map((source_label,i)=>({source_id:'ref'+i,source_label,source_url:i?'https://example.org/':null}))
  let revision=14
  function snapshot(active_id,visible) {
    receive(s,{...base,state:{...base.state,revision,visible,mode:'viva',viva,
      context:{...context,threads,active_id,sources,revision:revision++}}})
    checkLayout()
    check(el('classroomTopics').children.length===6,'six distinct problems')
    check(el('classroomSources').children.length===2,'sources')
  }
  snapshot('c1',circuit)
  const delayed={kind:'playback.complete',session:s.id,turn:4,clause:0,frame:4800}
  s.clauses.set(0,{...delayed,state:'started',text:'Earlier concept'})
  check(el('card').innerText.includes(circuit.expression),'Circuit A')
  const start=sent.length, messages=port.length
  for (const [id,scene] of [['py',code],['c2',{type:'formula',expression:'9 V / 3 Ω = 3 A'}],['c1',circuit],['py',code],['extra0',null]]) {
    const n=sent.length
    el('classroomTopics').children[threads.findIndex(t=>t.id===id)].querySelector('button').click()
    const packet=JSON.parse(sent[n])
    check(sent.length===n+1 && packet.event==='context.select' && packet.thread_id===id &&
      packet.session===s.id && packet.turn===4 && packet.context_revision===revision-1,'selection payload')
    snapshot(id,scene)
    check(!el('hint').disabled && el('question').innerText===viva.prompt &&
      el('score').textContent.includes('Independent 1') && !document.body.innerText.includes(viva.answer),'viva')
    if (scene===code) {
      worklet(s,delayed)
      check(el('card').querySelector('code .active')?.textContent===code.lines[1],'highlight')
    }
    else if (scene) check(el('card').innerText.includes(scene.expression),'quantities')
    else check(!el('card').dataset.scene && !el('card').querySelector('code'),'stale null scene')
  }
  const events=sent.slice(start).map(x=>JSON.parse(x).event)
  check(events.filter(e=>e==='playback.complete').length===1 && events.filter(e=>e==='snapshot').length===1 &&
    events.length===7 && port.length===messages && s.turn===4,'side effects')
  const panel=el('classroom')
  check(panel.scrollWidth<=panel.clientWidth+1,'panel overflow '+panel.scrollWidth+'/'+panel.clientWidth)
  for(const button of panel.querySelectorAll('button')) {
    const box=button.getBoundingClientRect()
    check(box.width>=44 && box.height>=44,'touch target '+button.textContent+' '+box.width+'x'+box.height)
  }
  check(el('classroomSources').firstChild.getBoundingClientRect().right<=el('classroomSources').lastChild.getBoundingClientRect().left ||
    el('classroomSources').firstChild.getBoundingClientRect().bottom<=el('classroomSources').lastChild.getBoundingClientRect().top,'source overlap')
}

function capabilities() {
  const {s,port,base}=fixtureSession
  Classroom.close(s)
  for(const [context,hold] of [[false,false],[true,false],[false,true],[true,true]]) {
    const fresh={...s,inputGate:{gain:{value:1},connect(){},disconnect(){}},id:'reconnected-'+context+hold}
    current=fresh
    Classroom.begin(fresh,context)
    Classroom.query(fresh)
    if(context) Classroom.snapshot(fresh,{...base,session:fresh.id,state:{...base.state,session:fresh.id}})
    const ack=(seq,mode='hold',held=false)=>worklet(fresh,{kind:'classroom.state',session:fresh.id,v:1,seq,mode,held,status:'ready'})
    if(hold) ack(0,'normal')
    check(el('classroom').hidden===!(context||hold) && el('classroomContext').hidden===!context &&
      el('classroomHold').hidden===!hold,'capabilities')
    checkLayout()
    if(hold) {
      el('classroomToggle').click(); ack(1)
      checkLayout()
      const press=el('classroomPress')
      press.focus()
      press.dispatchEvent(new KeyboardEvent('keydown',{key:' ',bubbles:true}))
      check(document.activeElement===press && port.at(-1).held,'keyboard focus during press')
      ack(2,'hold',true)
      check(fresh.inputGate.gain.value===1,'confirmed opening')
      press.dispatchEvent(new KeyboardEvent('keyup',{key:' ',bubbles:true}))
      check(fresh.inputGate.gain.value===0 && !port.at(-1).held,'release')
      ack(3); el('classroomToggle').click(); ack(4,'normal')
    }
    Classroom.close(fresh)
    checkLayout()
  }
  // Obsolete AudioContext statechange must not cancel automatic reconnect during hold-to-talk.
  let fired = 0
  const staleCtx = {
    state: 'running',
    onstatechange: null,
    close() { this.state = 'closed'; fired++ },
  }
  const drop = {
    ...s,
    id: 'reconnect-hold',
    ready: true,
    strict: true,
    terms: [],
    clauses: new Map(),
    texts: new Map(),
    reported: new Set(),
    windows: new Map(),
    ctx: staleCtx,
    inputGate: { gain: { value: 1 }, connect(){}, disconnect(){} },
    outputGate: { gain: { value: 1 }, connect(){}, disconnect(){} },
    ws: { readyState: 1, send(){}, close(){} },
    node: { disconnect(){}, port: { postMessage(){} } },
    stream: { getAudioTracks: () => [{ enabled: true, stop(){} }], getTracks: () => [{ stop(){} }] },
  }
  const onStateChange = () => { if (current === drop && staleCtx.state !== 'running') closeSession(drop, 'Audio suspended. Start again.') }
  staleCtx.onstatechange = onStateChange
  current = drop
  Classroom.begin(drop, false)
  Classroom.query(drop)
  worklet(drop, { kind: 'classroom.state', session: drop.id, v: 1, seq: 0, mode: 'normal', held: false, status: 'ready' })
  el('classroomToggle').click()
  worklet(drop, { kind: 'classroom.state', session: drop.id, v: 1, seq: 1, mode: 'hold', held: false, status: 'ready' })
  retryConnection(drop, { code: 1006 })
  check(fired === 1 && staleCtx.onstatechange === null, 'old ctx handler not detached')
  check(reconnectTimer !== null && attempts === 1 && recovery !== null, 'reconnect timer missing after retryConnection')
  // Simulate a stale handler firing after retryConnection cleared current and scheduled reconnectTimer.
  onStateChange()
  closeSession(drop, 'Audio suspended. Start again.')
  check(reconnectTimer !== null && attempts === 1 && recovery !== null, 'stale closeSession cleared reconnect state')
  endSession()
  check(Classroom.preferred() === true, 'hold preference lost across reconnect cleanup')
  // Verify teardown of the mock fixture session itself succeeds cleanly.
  current = s
  s.ctx.state = 'running'
  closeSession(s)
  check(current === null && s.windows.size === 0, 'mock session teardown failed')
}

async function connected({evaluate,cdp,width,outputs}) {
  const run=fn=>evaluate('('+fn+')()')
  await run(switchTopics)
  await evaluate("el('hudToggle').click();checkLayout();el('hudToggle').click()")
  if(width===320) console.log('End label width',await evaluate("[el('stop').scrollWidth,el('stop').clientWidth]"))
  const png=await cdp.send('Page.captureScreenshot',{format:'png'})
  fs.writeFileSync(path.join(outputs,'topics-'+width+'.png'),Buffer.from(png.data,'base64'))
  if(width===1366) {
    await run(learning)
    await evaluate("new Promise(resolve=>setTimeout(resolve,50))")
    const notes=await evaluate("el('markdown').textContent")
    for(const term of ['Earlier concept','V = IR','Worked example','Resistance','Earlier question','Bookmark']) assert.ok(notes.includes(term),term)
    assert.ok(!notes.includes('private-key'))
    await cdp.send('Emulation.setEmulatedMedia',{media:'print'})
    assert.equal(await evaluate("el('classroom').getClientRects().length"),0)
    const pdf=await cdp.send('Page.printToPDF',{printBackground:true})
    fs.writeFileSync(path.join(outputs,'notes.pdf'),Buffer.from(pdf.data,'base64'))
    await cdp.send('Emulation.setEmulatedMedia',{media:'screen',features:[{name:'forced-colors',value:'active'},{name:'prefers-reduced-motion',value:'reduce'}]})
    await evaluate("el('preview').close();checkLayout()")
  }
  await run(dashboardControls)
  await run(typedQuestion)
  await run(capabilities)
}
function dashboardControls() {
  const shell=document.querySelector('.shell')
  el('sidebarCollapse').click()
  check(shell.classList.contains('sidebar-collapsed'),'sidebar collapse')
  el('sidebarCollapse').click()
  check(!shell.classList.contains('sidebar-collapsed'),'sidebar expand')
  const layout=el('layoutSelect')
  layout.value='conversation';layout.dispatchEvent(new Event('change'))
  check(shell.dataset.layout==='conversation','conversation layout')
  layout.value='lesson';layout.dispatchEvent(new Event('change'))
  check(shell.dataset.layout==='lesson','lesson layout')
  layout.value='split';layout.dispatchEvent(new Event('change'))
  check(shell.dataset.layout==='split','split layout')
  document.querySelector('[data-view=analytics]').click()
  check(el('dashboardView').open && el('dashboardViewBody').textContent.includes('Browser TTFA P50'),'analytics view')
  document.querySelector('[data-view=live]').click()
  check(!el('dashboardView').open,'return to live')
  document.querySelector('[data-view=saved]').click()
  check(el('dashboardView').open && el('dashboardViewBody').textContent.includes('Save a completed lesson'),'saved view')
  el('dashboardView').close()
  HUD.stage('optimizations.configured',{knowledge_cache:true,tts_audio_cache:true,stt_pcm_batch:true})
  HUD.stage('knowledge.cache.miss',{})
  HUD.stage('knowledge.cache.hit',{})
  HUD.stage('tts.cache.hit',{})
  HUD.stage('stt.end.sent',{pcm_chunks:5,pcm_writes:2})
  check(el('knowledgeLive').textContent==='Hit' && el('ttsCacheLive').textContent==='Hit' &&
    el('sttBatchLive').textContent==='3' && el('ttsAvoidedLive').textContent==='1' &&
    el('cacheRatioLive').textContent==='67% (3)','measured optimization counters')
  checkLayout()
}
function typedQuestion() {
  const {s,port,sent}=fixtureSession
  const previous=s.turn, ports=port.length, messages=sent.length
  check(submitTypedQuestion('Define eigenvalue')===true,'typed question accepted')
  check(s.turn===previous+1 && port.length===ports+1 &&
    port.at(-1).kind==='text.turn' && port.at(-1).turn===s.turn,'worklet turn advanced')
  const packet=JSON.parse(sent[messages])
  check(packet.event==='text.question' && packet.session===s.id &&
    packet.turn===s.turn && packet.text==='Define eigenvalue','typed question wire event')
  receive(s,{kind:'transcript.final',session:s.id,turn:s.turn,text:packet.text,input_source:'text'})
  check(el('log').lastElementChild.dataset.speaker==='student' &&
    el('log').lastElementChild.textContent.includes('You (typed)'),'typed transcript source')
  s.busy=false
  Classroom.busy(s)
}
function learning() {
  const {s}=fixtureSession
  const packet={session:s.id,turn:s.turn}
  receive(s,{...packet,kind:'transcript.partial',text:'Partial'})
  const log=el('log'), row=log.lastElementChild
  check(row.classList.contains('partial'),'partial')
  receive(s,{...packet,kind:'transcript.final',text:'Final'})
  check(log.lastElementChild===row && row.dataset.speaker==='student' && row.querySelector('time') && row.innerText.includes('Final'),'final')
  for(let i=0;i<25;i++) logLine(s,'Aaroh','Line '+i)
  check(log.scrollTop>0,'follow')
  log.scrollTop=0
  logLine(s,'Interrupted','','interruption')
  check(!el('latest').hidden && !log.scrollTop,'manual scroll')
  el('latest').click()
  check(log.scrollTop>0 && el('latest').hidden,'jump')
  Notes.confirmed({misconceptions:{Resistance:false},notes:{formulas:[{turn:4,text:'V = IR'}],
    examples:[{turn:4,text:'Worked example'}],bookmarks:[{turn:4,text:'Bookmark'}]}})
  el('notes').click()
}
module.exports={initial,connected}
