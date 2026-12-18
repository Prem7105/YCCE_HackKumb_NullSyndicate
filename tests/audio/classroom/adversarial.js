// Seeded cross-subsystem tests. The oracle tracks controls, a flat tutor
// stream and a unique PCM tag for each press independently of the worklet.
const assert = require('node:assert/strict')
const {fixture} = require('../fixture')
const overflow = new Int16Array(16000*60+1)
const capacity = new Int16Array(16000*60).fill(2700)
const totals = {seeds:0,starts:0,ends:0,rebinds:0,natural:0,cuts:0,flushRaces:0,
                overflows:0,starved:0,closedRendered:0,staleSamples:0,rejected:0,
                fallbacks:0,retries:0,dropped:0,maxPending:0,maxQueued:0}
function replay(seed) {
 let random = seed
 const pick = n => {
  random = (Math.imul(random,1664525)+1013904223)>>>0
  return Math.floor(random*n/4294967296)
 }
 const f = fixture(), receipts = new Set()
 let session='one', seq=0, turn=0, held=false, open=false, talking=false
 let armedAt, signal, allowed=false, sessionIndex=0, ended=false
 let queued=0, value=0, audible=false, closed=false, cancelled=false
 let epoch, ready=false, lag=0, pending=[], old, tick=0, ack, preVoice=0
 function receipt(key) {
  const id = [session,turn,key].join('/')
  assert.ok(!receipts.has(id),'duplicate '+id)
  receipts.add(id)
 }
 f.work.port.postMessage = e => {
  assert.equal(e.session,session)
  if (e.kind==='classroom.state') {
   assert.equal(e.seq,seq)
   assert.equal(e.held,held)
   assert.equal(e.mode,'hold')
   assert.equal(e.status,'ready')
   assert.equal(ack,null)
   ack=e
   return
  }
  if (e.kind==='speech_start') {
   assert.ok(allowed && open && held && !talking && !audible)
   assert.ok(e.candidateOnsetFrame>=armedAt && e.acceptedOnsetFrame>=armedAt+640)
   assert.equal(e.missingCandidateSamples,0)
   turn++
   talking=true
   queued=0
   closed=cancelled=false
   totals.starts++
  }
  assert.equal(e.turn,turn)
  switch (e.kind) {
   case 'speech_end':
    assert.ok(talking && (ended || !held))
    receipt(e.kind)
    talking=open=false
    totals.ends++
    break
   case 'mic':
    assert.ok(talking && open && held)
    assert.ok(e.a.every(x=>x===0 || x===Math.round(signal*32767)),'foreign press PCM')
    break
   case 'vad.init': case 'vad.reset':
    epoch=e.epoch
    pending=[]
    ready=false
    break
   case 'vad.window':
    assert.ok(ready && open && e.epoch===epoch && e.startFrame>=armedAt)
    assert.ok(e.samples.every(x=>x===signal || x===0 || x===preVoice))
    pending.push({w:e,due:tick+1+lag,p:e.startFrame>=armedAt && allowed && !ended ? .98 : .01})
    break
   case 'vad.fallback':
    assert.equal(e.reason,'score-timeout')
    ready=false
    totals.fallbacks++
    totals.dropped+=f.work.neural.dropped
    break
   case 'first': receipt('first'); break
   case 'playback.start':
    assert.ok(queued>0)
    receipt('start')
    audible=true
    break
   case 'playback.complete': case 'playback.cut':
    assert.ok(audible)
    receipt('terminal')
    assert.equal(e.clause,1)
    if (e.kind==='playback.cut') totals.cuts++
    else assert.ok(closed && queued<=128)
    audible=false
    break
   case 'playback.overflow': totals.overflows++; break
  }
 }
 const send = f.send
 function control(next) {
  ack=null
  if (next!==held) {
   held=open=next
   if (held) {
    armedAt=currentFrame
    signal=(128+seq)/1024
   }
  }
  send({kind:'classroom.set',v:1,mode:'hold',seq:++seq,held:next})
  assert.ok(ack)
  // A duplicate ACK would fail the callback even if the state stayed equal.
  send({kind:'classroom.set',v:1,mode:'hold',seq:seq-pick(2),held:!next})
  send({kind:'classroom.set',v:1,mode:'hold',seq:seq+5,held:!next,session:'obsolete'})
  assert.equal(f.work.micOpen,open)
 }
 function render(x) {
  while (pending[0]?.due<=tick) {
   const {w,p}=pending.shift()
   f.score(w,p)
   old=w
  }
  const wasOpen=open
  const y=f.block(x)
  const n=Math.min(queued,y.length)
  for (let i=0;i<y.length;i++) {
   if (y[i] !== (i<n ? value/32768 : 0)) totals.staleSamples++
  }
  assert.equal(totals.staleSamples,0,'render differs from tutor timeline')
  if (!wasOpen) totals.closedRendered+=n
  queued-=n
  const w=f.work
  assert.equal(w.queueSamples,queued)
  assert.equal(w.micOpen,open)
  assert.equal(w.talking,talking)
  assert.ok(w.neural.pending.length<=4 && w.preCount<=3200 && w.entries<=8192 &&
            w.clauses.size<=8192 && queued<=960000)
  if (!open) assert.equal(w.preCount+w.neural.pending.length,0)
  totals.maxPending=Math.max(totals.maxPending,w.neural.pending.length)
  tick++
 }
 function delayedReady() {
  if (ready) return
  for (let n=pick(6);n;n--) render(-.75)
  send({kind:'vad.ready',epoch})
  ready=true
 }
 function flush(t) {
  send({kind:'playback.flush',reason:'provider_failure',turn:t})
  if (t===turn && t>0) {
   queued=0
   cancelled=true
   assert.equal(audible,false)
  }
 }
 function packet(n,end=false) {
  const audio = new Int16Array(n).fill(value)
  send({kind:'pcm',turn,clause:1,audio,end})
  queued+=n
  closed=end
  totals.maxQueued=Math.max(totals.maxQueued,queued)
 }
 function stalePlayback() {
  const before=f.work.rejectedPackets
  for (const d of [{turn:turn-1},{turn,session:'obsolete'}]) {
   send({kind:'pcm',clause:1,audio:Int16Array.of(-29000),...d})
  }
  assert.equal(f.work.rejectedPackets-before,2)
  totals.rejected+=2
 }
 control(false)
 send({kind:'vad.config',mode:'neural'})
 for (let round=0;round<6;round++) {
  allowed=ended=false
  delayedReady()
  stalePlayback()
  // Release with an outstanding score, sometimes with the input already gone.
  for (let n=pick(4);n;n--) {
   control(true)
   lag=8
   preVoice=-.25
   for (let i=1+pick(7);i;i--) render(preVoice)
   if (pick(2)) render(null)
   old=pending.at(-1)?.w || old
   control(false)
   if (old) f.score(old,.99)
   delayedReady()
  }
  preVoice=0
  control(true)
  control(true)
  lag=pick(8)
  if (old) {
   f.score(old,.99)
   send({kind:'vad.error',epoch:epoch-1,code:'inference'})
  }
  // Inject old-epoch positives that otherwise match two current windows.
  for (let i=0;i<8;i++) {
   render(0)
   if ((i+1)%4===0) f.score({...pending.at(-1).w,epoch:epoch-1},.99)
  }
  assert.equal(talking,false)
  if (pick(7)===0) {
   const previous=session
   session='next'+(++sessionIndex)
   seq=turn=queued=0
   open=held=audible=closed=cancelled=false
   f.bind(session)
   send({kind:'classroom.set',v:1,mode:'hold',seq:200,held:true,session:previous})
   render(-.5)
   totals.rebinds++
   continue
  }
  allowed=true
  armedAt=currentFrame
  const stalled=pick(6)===0
  if (stalled) lag=25
  const prior=turn, race=pick(4)
  // A provider failure may reach the port on either side of confirmation.
  for (let i=0;i<32 && !talking;i++) {
   if (race===0 && prior && i===5) {flush(prior);totals.flushRaces++}
   render(signal)
  }
  assert.ok(talking)
  assert.equal(turn,prior+1)
  if (race===1 && prior) {flush(prior);totals.flushRaces++}
  assert.equal(ready,!stalled)
  if (pick(8)===0) {
   session='next'+(++sessionIndex)
   seq=turn=queued=0
   open=held=talking=audible=closed=cancelled=false
   f.bind(session)
   render(-.5)
   totals.rebinds++
   continue
  }
  if (pick(3)===0) {
   ended=true
   for (let i=0;i<50 && talking;i++) render(0)
   assert.ok(!talking && !open)
   control(true)
   render(-.75)
   totals.natural++
  } else if (pick(2)) render(null)
  control(false)
  control(false)
  assert.equal(talking,false)
  if (stalled) {
   send({kind:'vad.config',mode:'neural'})
   totals.retries++
  }
  value=1000+round*100+pick(100)
  packet(1+pick(125))
  render(-.75)
  assert.ok(f.work.starved && audible)
  totals.starved++
  if (pick(5)===0) {
   send({kind:'pcm',turn,clause:2,audio:overflow})
   assert.equal(f.work.queueSamples,0)
  }
  if (pick(20)===0) {
   value=capacity[0]
   send({kind:'pcm',turn,clause:1,audio:capacity,end:true})
   closed=true
   queued=capacity.length
   assert.equal(f.work.queueSamples,queued)
   totals.maxQueued=Math.max(totals.maxQueued,queued)
   const before=totals.overflows
   send({kind:'pcm',turn,clause:3,audio:Int16Array.of(-2700)})
   assert.equal(totals.overflows,before+1)
  } else packet(pick(3) ? 12000+pick(1600) : 1+pick(500),true)
  render(-.75)
  assert.ok(!cancelled)
 }
 if (audible) flush(turn)
 totals.seeds++
}

const single = process.argv[2] && require.main===module ? Number(process.argv[2]) : null
if (single!==null) assert.ok(Number.isSafeInteger(single) && single>0)
for (let seed=single || 1;seed<=(single || 1024);seed++) {
 try { replay(seed) }
 catch (error) { throw Error('Replay with node tests/audio/classroom/adversarial.js '+seed,{cause:error}) }
}
if (!single) for (const [key,count] of Object.entries(totals)) {
 if (key!=='staleSamples') assert.ok(count>0,key)
}
console.log('PASS: classroom adversarial sequences',totals)
