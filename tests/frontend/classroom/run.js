'use strict'
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const assert = require('node:assert/strict')

class FakeElement {
  constructor(tag='div') { this.tagName=tag; this.children=[]; this.dataset={}; this.attrs={}; this.hidden=false; this.disabled=false; this.textContent=''; this.className=''; this.scrollTop=0; this.gain={value:1}; this.classList={toggle(){}} }
  append(...nodes) { this.children.push(...nodes) }
  replaceChildren(...nodes) { this.children=[...nodes] }
  setAttribute(k,v) { this.attrs[k]=v }
  getAttribute(k) { return this.attrs[k] }
  contains(node) { return this === node || this.children.some(c => c.contains?.(node)) }
  focus() { document.activeElement = this }
  setPointerCapture(id) { this.pointer=id }
  hasPointerCapture(id) { return this.pointer===id }
  releasePointerCapture() { this.pointer=null }
}
const elements = new Map(), listeners = {window:{},document:{}}
function el(id) { if (!elements.has(id)) elements.set(id,new FakeElement()); return elements.get(id) }
const timers = new Map(); let nextTimer=0
const document = {hidden:false,activeElement:null,getElementById:el,createElement:tag=>new FakeElement(tag),addEventListener:(k,fn)=>listeners.document[k]=fn}
const window = {addEventListener:(k,fn)=>listeners.window[k]=fn}
const visuals=[]
const context = vm.createContext({document,window,URL,setTimeout:fn=>{const id=++nextTimer; timers.set(id,fn); return id},clearTimeout:id=>timers.delete(id),Visuals:{restoreContext:(...args)=>visuals.push(args),reset:()=>{}}})
const root = path.resolve(__dirname,'../../..')
vm.runInContext(fs.readFileSync(path.join(root,'static/classroom-ui/classroom.js'),'utf8')+'\nglobalThis.Classroom=Classroom',context)
const C=context.Classroom, sent=[], closes=[]
C.connect((s,fields)=>sent.push({event:'context.select',session:s.id,...fields}),(s,msg)=>closes.push(msg))
const checks=[]
function test(name,fn) { try { fn(); checks.push(name); process.stdout.write('ok '+checks.length+' '+name+'\n') } catch(e) { process.stderr.write('FAIL '+name+'\n'); throw e } }
function session(id='s1',enabled=true) {
  const port=[]; const track={enabled:true}; const s={id,strict:true,ready:true,turn:4,stream:{getAudioTracks:()=>[track]},
    inputGate:{gain:{value:1}},node:{port:{postMessage:d=>port.push(d)}},ws:{send:d=>sent.push(d)}}
  C.begin(s,enabled); return {s,port,track}
}
function snap(s,revision,active='g1',more={}) {
  return {kind:'snapshot',session:s.id,turn:s.turn,state:{session:s.id,turn:s.turn,revision:10+revision,visible:more.visible,
    context:{v:1,revision,active_id:active,language:more.language||'hi-IN',threads:more.threads||[
      {id:'c1',label:'Circuit A',domain:'circuits'},{id:'c2',label:'Circuit B',domain:'circuits'},{id:'g1',label:'Graph A',domain:'graph'}],
      sources:more.sources||[]}}}
}
function ack(s,seq,mode='hold',held=false,status='ready') { C.state(s,{kind:'classroom.state',session:s.id,v:1,seq,mode,held,status}) }
function click(id,index=0) { const row=el(id).children[index]; row.children.find(c=>c.tagName==='button')?.onclick() }
function timersRun() { const run=[...timers.values()]; timers.clear(); run.forEach(fn=>fn()) }

test('older backend hides topic panel',()=>{const {s}=session('old',false); assert.equal(el('classroomContext').hidden,true); C.close(s)})
const {s,port,track}=session()
test('supported context waits for snapshot',()=>assert.equal(el('classroomContext').hidden,false))
test('snapshot initializes active thread and language',()=>{assert.equal(C.snapshot(s,snap(s,3)),true); assert.equal(el('classroomTopics').children.length,3); assert.equal(el('classroomLanguageValue').textContent,'Confirmed reply: हिन्दी')})
test('two problems share domain without sharing identity',()=>assert.deepEqual(el('classroomTopics').children.slice(0,2).map(r=>r.children[1].textContent),['circuits','circuits']))
test('selection sends current numeric turn and revision',()=>{click('classroomTopics',0); assert.equal(sent.at(-1).event,'context.select'); assert.equal(sent.at(-1).thread_id,'c1'); assert.equal(sent.at(-1).context_revision,3); assert.equal(sent.at(-1).turn,4); assert.equal(s.classContext.active_id,'g1')})
test('pending selection prevents duplicates',()=>{const n=sent.length; click('classroomTopics',1); assert.equal(sent.length,n)})
test('wrong session snapshot ignored',()=>assert.equal(C.snapshot(s,{...snap(s,4,'c1'),session:'other',state:{...snap(s,4,'c1').state,session:'other'}}),false))
test('older snapshot ignored',()=>assert.equal(C.snapshot(s,snap(s,2,'c1')),false))
test('new snapshot confirms switch',()=>{assert.equal(C.snapshot(s,snap(s,4,'c1',{visible:{type:'formula',expression:'x = 1'}})),true); assert.equal(s.classContext.active_id,'c1'); assert.equal(visuals.length,1)})
test('duplicate snapshot ignored',()=>assert.equal(C.snapshot(s,snap(s,4,'c2')),false))
test('A to B to A round trip',()=>{click('classroomTopics',1); C.snapshot(s,snap(s,5,'c2')); click('classroomTopics',0); C.snapshot(s,snap(s,6,'c1')); assert.equal(s.classContext.active_id,'c1')})
test('busy error retains context and requests caller refresh',()=>{click('classroomTopics',2); assert.equal(C.error(s,{code:'context_busy'}),true); assert.equal(s.classContext.active_id,'c1'); assert.equal(s.contextPending,null)})
test('stale error retains context',()=>{assert.equal(C.error(s,{code:'context_stale'}),true); assert.equal(s.classContext.revision,6)})
test('capture disables switching',()=>{s.speechActive=true; C.busy(s); const n=sent.length; click('classroomTopics',2); assert.equal(sent.length,n); s.speechActive=false; C.busy(s)})
test('invalid thread ID rejected',()=>assert.equal(C.snapshot(s,snap(s,7,'evil!')),false))
test('missing sources stay empty',()=>assert.equal(el('classroomSources').children.length,0))
test('malicious source label remains text',()=>{C.snapshot(s,snap(s,7,'c1',{sources:[{source_id:'reviewed-a',source_label:'<script>alert(1)</script>',source_url:null}]})); assert.equal(el('classroomSources').children[0].textContent,'<script>alert(1)</script>'); assert.equal(el('classroomSources').children[0].tagName,'span')})
test('unsafe URL stays plain text',()=>{C.snapshot(s,snap(s,8,'c1',{sources:[{source_id:'reviewed-a',source_label:'Source',source_url:'javascript:alert(1)'}]})); assert.equal(el('classroomSources').children[0].tagName,'span')})
test('approved HTTPS reviewed URL links safely',()=>{C.snapshot(s,snap(s,9,'c1',{sources:[{source_id:'reviewed-a',source_label:'Source',source_url:'https://example.org/source'}]})); assert.equal(el('classroomSources').children[0].rel,'noopener noreferrer')})
test('duplicate reviewed source appears once',()=>{C.snapshot(s,snap(s,10,'c1',{sources:[{source_id:'same',source_label:'Source',source_url:null},{source_id:'same',source_label:'Source',source_url:null}]})); assert.equal(el('classroomSources').children.length,1)})
test('new native snapshot updates language and sources at same context revision',()=>{const packet=snap(s,10,'c1',{language:'mr-IN',sources:[{source_id:'fresh',source_label:'Fresh source',source_url:null}]}); packet.state.revision=21; assert.equal(C.snapshot(s,packet),true); assert.equal(s.classContext.active_id,'c1'); assert.equal(el('classroomLanguageValue').textContent,'Confirmed reply: मराठी'); assert.equal(el('classroomSources').children[0].textContent,'Fresh source')})
test('same context revision cannot confirm pending switch',()=>{click('classroomTopics',2); const packet=snap(s,10,'c1',{language:'hi-IN'}); packet.state.revision=22; assert.equal(C.snapshot(s,packet),true); assert.equal(s.contextPending.id,'g1'); C.error(s,{code:'context_stale'})})
test('clause change clears sources',()=>{C.clause(s); assert.equal(el('classroomSources').children.length,0)})
test('language preference leaves active thread alone',()=>{el('lang').value='mr-IN'; C.language(s); assert.equal(s.classContext.active_id,'c1'); assert.match(el('classroomLanguageMode').textContent,/Manual/)})
test('readable language labels cover English, Hindi and Marathi',()=>{
  for (const [code,label] of [['en-IN','English'],['hi-IN','हिन्दी'],['mr-IN','मराठी']]) {
    el('lang').value = code
    const packet = snap(s,10,'c1',{language:code})
    packet.state.revision = 30 + ['en-IN','hi-IN','mr-IN'].indexOf(code)
    assert.equal(C.snapshot(s,packet),true)
    assert.equal(el('classroomLanguageMode').textContent,'Manual preference: '+label)
    assert.equal(el('classroomLanguageValue').textContent,'Confirmed reply: '+label)
  }
})
test('Problem selected clears transiently without erasing warnings or errors',()=>{
  click('classroomTopics',2)
  const p = snap(s,11,'g1'); p.state.revision = 35
  assert.equal(C.snapshot(s,p),true)
  assert.equal(el('classroomFeedback').textContent,'Problem selected')
  timersRun()
  assert.equal(el('classroomFeedback').textContent,'')
  assert.equal(C.error(s,{code:'context_stale'}),true)
  timersRun()
  assert.match(el('classroomFeedback').textContent,/Problem list changed/)
})
test('focus and scroll position survive speech start, end and refresh',()=>{
  el('classroom').scrollTop = 48
  el('classroomTopics').scrollTop = 24
  const btn = el('classroomTopics').children[0].children.find(c=>c.tagName==='button')
  btn.focus()
  s.speechActive = true; C.busy(s)
  assert.equal(el('classroom').scrollTop,48)
  assert.equal(el('classroomTopics').scrollTop,24)
  assert.equal(s.restoreFocusThread,'c1')
  document.activeElement = document.body
  s.speechActive = false; C.busy(s)
  assert.equal(document.activeElement.dataset.threadId,'c1')
  assert.equal(document.activeElement.disabled,false)
})
test('unrelated revision does not settle a pending switch',()=>{
  click('classroomTopics',0)
  const newer=snap(s,14,'g1'); newer.state.revision = 40
  assert.equal(C.snapshot(s,newer),true)
  assert.equal(s.contextPending?.id,'c1')
  const confirmed=snap(s,15,'c1'); confirmed.state.revision = 41
  assert.equal(C.snapshot(s,confirmed),true)
  assert.equal(s.contextPending,null)
  assert.equal(el('classroomFeedback').textContent,'Problem selected')
  timersRun()
})
test('wrong turn and previous connection are ignored',()=>{
  const wrong=snap(s,16); wrong.state.revision = 45
  assert.equal(C.snapshot(s,{...wrong,turn:3}),false)
  assert.equal(C.snapshot({...s},wrong),false)
})
test('unsolicited and expired capabilities stay hidden',()=>{
  ack(s,0,'normal')
  assert.equal(s.holdSupported,false)
  const old=session('old',false)
  C.query(old.s); timersRun(); ack(old.s,0,'normal')
  assert.equal(old.s.holdSupported,false)
  assert.equal(old.s.inputGate.gain.value,1)
  C.close(old.s)
  C.begin(s,true)
})
test('query uses local port',()=>{C.query(s); assert.equal(port.at(-1).kind,'classroom.query'); assert.equal(sent.at(-1).event,'context.select')})
test('initial negotiation is independent of context capability',()=>{ack(s,0,'normal',false); assert.equal(s.holdSupported,true); assert.equal(el('classroomHold').hidden,false)})
test('hold mode stays gated until ACK',()=>{el('classroomToggle').onclick(); assert.equal(port.at(-1).kind,'classroom.set'); assert.equal(s.inputGate.gain.value,0); assert.equal(s.holdMode,false)})
test('hold ACK confirms closed capture',()=>{ack(s,1,'hold',false); assert.equal(s.holdMode,true); assert.equal(s.inputGate.gain.value,0)})
test('press keeps browser gate shut until ACK',()=>{el('classroomPress').onpointerdown({pointerId:1,preventDefault(){}}); assert.equal(port.at(-1).held,true); assert.equal(s.inputGate.gain.value,0)})
test('release before press ACK sends later sequence immediately',()=>{el('classroomPress').onpointerup({pointerId:1,preventDefault(){}}); assert.equal(port.at(-1).held,false); assert.equal(port.at(-1).seq,3)})
test('late press ACK cannot reopen capture',()=>{ack(s,2,'hold',true); assert.equal(s.inputGate.gain.value,0); ack(s,3,'hold',false); assert.equal(s.inputGate.gain.value,0)})
test('duplicate ACK does not alter state',()=>{ack(s,3,'hold',true); assert.equal(s.inputGate.gain.value,0)})
test('keyboard repeat ignored',()=>{const n=port.length; el('classroomPress').onkeydown({key:' ',repeat:true,preventDefault(){}}); assert.equal(port.length,n)})
test('keyboard press and release',()=>{el('classroomPress').onkeydown({key:' ',repeat:false,preventDefault(){}}); ack(s,4,'hold',true); assert.equal(s.inputGate.gain.value,1); el('classroomPress').onkeyup({key:' ',preventDefault(){}}); assert.equal(s.inputGate.gain.value,0); ack(s,5,'hold',false)})
test('keyboard focus loss releases capture',()=>{el('classroomPress').onkeydown({key:' ',repeat:false,preventDefault(){}}); ack(s,6,'hold',true); el('classroomPress').onblur(); assert.equal(s.inputGate.gain.value,0); ack(s,7,'hold',false)})
test('blur releases active capture',()=>{el('classroomPress').onkeydown({key:'Enter',repeat:false,preventDefault(){}}); ack(s,8,'hold',true); listeners.window.blur(); assert.equal(s.inputGate.gain.value,0); ack(s,9,'hold',false)})
test('visibility loss releases active capture',()=>{el('classroomPress').onkeydown({key:'Enter',repeat:false,preventDefault(){}}); ack(s,10,'hold',true); document.hidden=true; listeners.document.visibilitychange(); assert.equal(s.inputGate.gain.value,0); ack(s,11,'hold',false); document.hidden=false})
test('pointer cancellation releases capture',()=>{el('classroomPress').onpointerdown({pointerId:2,preventDefault(){}}); ack(s,12,'hold',true); el('classroomPress').onpointercancel(); assert.equal(s.inputGate.gain.value,0); ack(s,13,'hold',false)})
test('accessible speech toggle starts and stops',()=>{el('classroomSpeakToggle').onclick(); assert.equal(port.at(-1).held,true); ack(s,14,'hold',true); assert.equal(el('classroomSpeakToggle').getAttribute('aria-pressed'),'true'); el('classroomSpeakToggle').onclick(); assert.equal(port.at(-1).held,false); ack(s,15,'hold',false)})
test('mute overrides hold',()=>{el('classroomPress').onkeydown({key:' ',repeat:false,preventDefault(){}}); ack(s,16,'hold',true); C.mute(s); track.enabled=false; assert.equal(s.inputGate.gain.value,0); ack(s,17,'hold',false)})
test('muted status survives acknowledgment and playback',()=>{
  C.busy(s)
  assert.match(el('classroomHoldStatus').textContent,/muted/)
  assert.equal(el('classroomPress').disabled,true)
})
test('unmute does not reopen hold',()=>{track.enabled=true; C.unmute(s); assert.equal(s.inputGate.gain.value,0)})
test('normal listening survives focus loss',()=>{el('classroomToggle').onclick(); ack(s,18,'normal',false); assert.equal(s.inputGate.gain.value,1); listeners.window.blur(); assert.equal(s.inputGate.gain.value,1); el('classroomToggle').onclick(); ack(s,19,'hold',false)})
test('busy configuration does not claim protection',()=>{s.speechActive=false; el('classroomToggle').onclick(); ack(s,20,'hold',false,'busy'); assert.equal(s.inputGate.gain.value,0); assert.equal(el('classroomHold').dataset.state,'busy')})
test('frozen worker causes safe stop',()=>{el('classroomToggle').onclick(); timersRun(); assert.equal(s.inputGate.gain.value,0); assert.equal(closes.length,1)})
test('disconnect closes browser input',()=>{C.close(s); assert.equal(s.inputGate.gain.value,0); assert.equal(el('classroom').hidden,true)})
test('reconnect with hold selected starts closed',()=>{const {s:newS}=session('new'); assert.equal(C.preferred(),true); assert.equal(newS.holdMode,true); C.close(newS)})
test('reconnect and intentional interruption keep playback independent',()=>{
  const {s,port}=session('interrupt',false)
  C.query(s); ack(s,0,'normal')
  assert.equal(el('classroomToggle').getAttribute('aria-pressed'),'false')
  ack(s,1)
  s.playing={clause:3}; s.busy=true; C.busy(s)
  const button=el('classroomPress')
  button.onpointerdown({pointerId:3,preventDefault(){}})
  assert.equal(port.at(-1).held,true)
  assert.equal(button.disabled,false)
  ack(s,2,'hold',true)
  assert.equal(s.inputGate.gain.value,1)
  button.onlostpointercapture()
  assert.equal(port.at(-1).held,false)
  assert.equal(s.inputGate.gain.value,0)
  assert.equal(s.playing.clause,3)
  ack(s,3)
  el('classroomSpeakToggle').onclick(); ack(s,4,'hold',true)
  C.close(s)
  assert.equal(port.at(-1).held,false)
  assert.equal(s.inputGate.gain.value,0)
})
test('busy and mismatched acknowledgments never reopen input',()=>{
  const {s}=session('retry')
  C.query(s); ack(s,0,'normal'); ack(s,1,'normal',false,'busy')
  C.mute(s); C.unmute(s); C.busy(s)
  assert.equal(s.inputGate.gain.value,0)
  assert.equal(el('classroomHold').dataset.state,'busy')
  el('classroomToggle').onclick(); ack(s,2,'normal')
  assert.equal(s.inputGate.gain.value,0)
  timersRun()
  assert.equal(s.holdFailed,true)
  ack(s,2); assert.equal(s.inputGate.gain.value,0)
  C.close(s)
})
test('disconnect mid-transition retains closed preference',()=>{
  const {s}=session('pending')
  C.query(s); ack(s,0,'normal'); ack(s,1)
  el('classroomToggle').onclick(); ack(s,2,'normal')
  el('classroomToggle').onclick(); C.close(s)
  assert.equal(C.preferred(),true)
  const next=session('unsupported')
  C.query(next.s); timersRun()
  assert.equal(next.s.inputGate.gain.value,0)
  assert.match(closes.at(-1),/unavailable/)
  C.close(next.s)
})
test('no classroom packet entered WebSocket',()=>assert.equal(sent.some(x=>x?.kind?.startsWith('classroom.')),false))
console.log(`${checks.length} classroom checks passed`)
