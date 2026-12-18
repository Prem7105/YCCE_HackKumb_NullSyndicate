const assert = require('node:assert/strict')
const {fixture,begin,reply,student} = require('../fixture')
const {Personalized,limit} = require('./personalized')

const block = new Int16Array(128).fill(1234)
const target = key => ({...key,decision:'target',overlap:false})
const proof = g => ({session:g.session,epoch:g.epoch,adult:true,consent:true,compatible:true})
const clean = g => {
 assert.equal(g.used,0)
 assert.equal(g.key,null)
 assert.ok(g.buffer.every(x=>x===0))
}
function mock() {
 return {
  request(key) {
   assert.ok(Object.isFrozen(key))
   assert.deepEqual(Object.keys(key),['session','epoch','turn','candidate','onset','deadline'])
   this.key=key
  },
  cancel(key) { assert.equal(this.key,key); this.key=null }
 }
}
function setup(ms=64,adapter=mock()) {
 const g=new Personalized(adapter,ms)
 g.enable('one',1)
 assert.ok(g.enroll(proof(g)))
 return g
}
function request(g,onset=0) {
 assert.equal(g.begin(onset),true)
 for (let i=0;i<8;i++) g.collect(onset+128*i,block,i===7)
 assert.equal(g.state,'verifying')
 return g.adapter.key
}

{
 const g=new Personalized(mock())
 assert.equal(g.state,'disabled')
 assert.equal(g.begin(0),false)
 g.enable('one',1)
 assert.equal(g.state,'awaiting-enrollment')
 for (const change of [{consent:false},{adult:false},{compatible:false},{epoch:-1},{session:'old'}]) {
  assert.equal(g.enroll({...proof(g),...change}),false)
  assert.equal(g.begin(0),false)
 }
 const obsolete=proof(g)
 g.forget()
 assert.equal(g.enroll(obsolete),false)
 assert.ok(g.enroll(proof(g)))
 assert.ok(g.begin(10))
 assert.equal(g.state,'candidate')
 assert.equal(g.begin(11),false)
 assert.equal(g.decide(target(g.key),10),false)
 g.collect(10,block)
 g.collect(139,block)
 assert.equal(g.state,'manual')
 clean(g)
 g.disable()
 assert.equal(g.enrolled,false)
 assert.equal(g.begin(1000),false)
}
console.log('PASS: opt-in only, stale enrollment, gap and disable')

// Exercise the real tutor renderer in a disposable fixture. Only this local
// test sink can cut it. No new worklet command or browser bridge is installed.
function playing() {
 const f=fixture()
 begin(f)
 f.send({kind:'classroom.set',v:1,seq:1,mode:'hold',held:false})
 reply(f,new Int16Array(16384).fill(2400))
 f.block(null)
 const mic=f.of('mic').length
 return {f, render() {
  assert.ok(f.block(null).every(x=>x===2400/32768))
  assert.equal(f.of('playback.cut').length,0)
  assert.equal(f.of('mic').length,mic)
  assert.equal(f.of('speech_start').length,1)
 }}
}

for (const outcome of ['target','other','uncertain','unavailable','mixed','unknown-overlap',
                        'timeout','missing-enrollment','worker-failure']) {
 const {f,render}=playing()
 const g=setup(128)
 const origin=currentFrame
 if (outcome==='missing-enrollment') g.forget()
 assert.equal(g.begin(origin),outcome!=='missing-enrollment')
 const expected=Int16Array.from({length:24*128},(_,i)=>i-1024)
 for (let i=0;i<20;i++) {
  g.collect(currentFrame,expected.subarray(i*128,(i+1)*128),i===7)
  render()
  if (i===7) assert.equal(g.adapter.key,undefined)
 }
 const key=g.adapter.key
 if (outcome==='worker-failure') g.workerFailed('one',g.epoch)
 else if (outcome==='timeout') {
  while (currentFrame<origin+limit) {render();g.tick(currentFrame)}
 } else if (outcome!=='missing-enrollment') {
  const message=target(key)
  if (outcome==='mixed') message.overlap=true
  else if (outcome==='unknown-overlap') delete message.overlap
  else message.decision=outcome
  assert.ok(g.decide(message,currentFrame))
 }
 assert.equal(f.of('playback.cut').length,0)
 let commits=0
 const received=new Int16Array(expected.length)
 const sink=pcm=>{
  commits++
  assert.equal(pcm.length,currentFrame-origin)
  received.set(pcm)
  f.work.cancelPlayback()
 }
 assert.equal(g.commit('one',1,currentFrame,sink),outcome==='target')
 assert.equal(g.decide(target(key),currentFrame),false)
 assert.equal(g.commit('one',1,currentFrame,sink),false)
 clean(g)
 if (outcome==='target') {
  assert.equal(g.state,'accepted')
  assert.equal(commits,1)
  assert.equal(f.of('playback.cut').length,1)
  assert.ok(f.block(null).every(x=>x===0))
  // Simulate the first live samples immediately following the borrowed prefix.
  received.set(expected.subarray(20*128),20*128)
  assert.ok(received.every((x,i)=>x===expected[i]),'missing or duplicated onset')
  assert.equal(g.rearm(),false)
  continue
 }
 const state = {other:'other',uncertain:'uncertain',mixed:'uncertain','unknown-overlap':'uncertain',
                timeout:'timed-out','missing-enrollment':'awaiting-enrollment'}
 assert.equal(g.state,state[outcome] || 'manual')
 assert.equal(commits,0)
 render()
 // An actual hold press still requires ordinary speech confirmation.
 g.manual()
 f.send({kind:'classroom.set',v:1,seq:2,mode:'hold',held:true})
 f.run(4,student)
 assert.equal(f.of('playback.cut').length,0)
 f.block(student)
 assert.equal(f.of('playback.cut').length,1)
 assert.equal(f.last('speech_start').turn,2)
}
console.log('PASS: real fixture playback, synthetic prefix continuity, overlap and manual fallback')

for (const staged of [false,true]) {
 for (const event of ['forget','reconnect','turn','disable','failure','manual','deadline']) {
  const g=setup(), key=request(g)
  if (staged) assert.ok(g.decide(target(key),1024))
  switch (event) {
   case 'forget': g.forget(); break
   case 'reconnect': g.enable('two',0); break
   case 'turn': g.newTurn(2); break
   case 'disable': g.disable(); break
   case 'failure': g.workerFailed('one',key.epoch); break
   case 'manual': g.manual(); break
   case 'deadline': g.tick(limit); break
  }
  const now=event==='deadline' ? limit : 1024
  assert.equal(g.decide(target(key),now),false)
  assert.equal(g.commit('one',1,now,()=>assert.fail('stale cut')),false)
  clean(g)
 }
}
{
 const g=setup(), a=request(g)
 for (const change of [{session:'old'},{candidate:a.candidate+1},{epoch:a.epoch-1},
                        {turn:2},{decision:'invalid'},{candidate:'1'}]) {
  assert.equal(g.decide({...target(a),...change},1024),false)
 }
 assert.equal(g.decide(target(a),1023),false)
 assert.equal(g.decide(target(a),limit),false)
 assert.equal(g.state,'timed-out')
 clean(g)
 assert.ok(g.rearm())
 const b=request(g,limit)
 assert.equal(g.decide(target(a),limit+1024),false)
 assert.ok(g.decide(target(b),limit+1024))
 assert.equal(g.decide({...b,decision:'other'},limit+1024),false)
 assert.equal(g.commit('one',2,limit+1024,()=>assert.fail('wrong turn')),false)
 clean(g)
}
{
 const g=setup(), key=request(g)
 // A decision during a quantum can be applied only after buffering that
 // quantum. Its borrowed view must be cleared when the sink returns.
 assert.ok(g.decide(target(key),1080))
 g.collect(1024,block)
 let borrowed
 assert.ok(g.commit('one',1,1152,prefix=>{
  assert.equal(prefix.length,1152)
  assert.ok(prefix.every(x=>x===1234))
  borrowed=prefix
 }))
 assert.ok(borrowed.every(x=>x===0))
}
{
 const g=setup(), key=request(g)
 assert.ok(g.decide(target(key),1024))
 assert.equal(g.commit('two',1,1024,()=>assert.fail('wrong session')),false)
 clean(g)
}
{
 const g=setup(), key=request(g)
 let reentrant
 g.adapter.cancel=k=>{reentrant=g.decide(target(k),1024)}
 g.manual()
 assert.equal(reentrant,false)
 assert.equal(g.decide(target(key),1024),false)
 clean(g)
}
{
 const g=setup(64,{request(){throw Error('simulated worker loss')},cancel(){}})
 g.begin(0)
 g.collect(0,new Int16Array(1024),true)
 assert.equal(g.state,'manual')
 clean(g)
}
{
 const g=setup()
 const a=request(g)
 g.workerFailed('one',a.epoch)
 assert.equal(g.rearm(),false)
 g.enable('one',1)
 assert.ok(g.enroll(proof(g)))
 const b=request(g,2048)
 g.workerFailed('one',a.epoch)
 assert.ok(g.decide(target(b),3072))
 assert.throws(()=>g.commit('one',1,3072,()=>{throw Error('sink failed')}),/sink failed/)
 clean(g)
}
console.log('PASS: duplicate, out-of-order, deadline, reconnect, deletion and turn races')

{
 const g=setup(), storage=g.buffer
 assert.equal(storage.byteLength,9600)
 let count=0
 for (let i=0;i<1000;i++) {
  const onset=i*limit, key=request(g,onset)
  const time=onset+1024
  assert.equal(g.decide(target(key),time),true)
  const consume=()=>{count++}
  assert.ok(g.commit('one',i+1,time,consume))
  assert.equal(g.commit('one',i+1,time,consume),false)
  assert.equal(g.buffer===storage,true)
  assert.equal(g.newTurn(i+2),true)
  assert.equal(g.newTurn(i+1),false)
  clean(g)
 }
 assert.equal(count,1000)
 assert.ok(g.begin(1000*limit))
 g.collect(1000*limit,new Int16Array(limit+1),true)
 assert.equal(g.state,'timed-out')
 clean(g)
}
console.log('PASS: 1,000 rapid simulated interruptions, fixed storage and oversize rejection')
