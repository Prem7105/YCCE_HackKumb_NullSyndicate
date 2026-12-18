// Optional Node profile. Use --expose-gc for heap snapshots between batches.
const assert = require('node:assert/strict')
const {fixture} = require('../fixture')
const f = fixture()
const input = [[new Float32Array(128)]], output = [[new Float32Array(128)]]
const period = 128*1e6/sampleRate
let seq = 0, window, reset
f.work.port.postMessage = (event,transfer) => {
 const e = structuredClone(event,{transfer})
 if (e.kind==='vad.window') window=e
 if (e.kind==='vad.reset') reset=e
}
const hold = held=>f.send({kind:'classroom.set',mode:'hold',held,v:1,seq:++seq})
hold(false)
f.send({kind:'vad.config',mode:'neural'})
f.send({kind:'vad.ready',epoch:f.work.neural.epoch})
const cycles = 5000
const times = {press:new Float64Array(cycles),release:new Float64Array(cycles),
               closed:new Float64Array(cycles),window:new Float64Array(cycles)}
function batch(record) {
 for (let i=0;i<cycles;i++) {
  let start = performance.now()
  hold(true)
  if (record) times.press[i]=(performance.now()-start)*1000
  for (let j=0;j<15;j++) {
   start = performance.now()
   f.work.process(input,output)
   const elapsed = performance.now()-start
   currentFrame+=128
   if (record && j===3) times.window[i]=elapsed*1000
   if (record && j===14) times.closed[i]=elapsed*1000
   if (j===3) {
    assert.ok(window)
    f.score(window,.01)
    window=null
    start = performance.now()
    hold(false)
    if (record) times.release[i]=(performance.now()-start)*1000
    f.send({kind:'vad.ready',epoch:reset.epoch})
    reset=null
   }
  }
  assert.equal(f.work.neural.pending.length+f.work.preCount+f.work.entries,0)
 }
}
function memory() {
 if (!global.gc) return null
 global.gc()
 const {heapUsed,arrayBuffers} = process.memoryUsage()
 return {heapUsed,arrayBuffers}
}
batch(false)
const before = memory()
batch(true)
const after = memory()
console.log('Two 600 s synthetic batches, post-GC process bytes',before,after)
console.log('Node microseconds, p50 p95 p99 max, >=',period,'us')
for (const [name,values] of Object.entries(times)) {
 values.sort()
 console.log(name,...[.5,.95,.99,1].map(p=>values[Math.ceil(p*cycles)-1].toFixed(2)),
             values.filter(t=>t>=period).length)
}
assert.equal(f.work.turn,0)
assert.equal(f.work.neural.metrics.resetCount,cycles*2)
assert.equal(f.work.neural.metrics.timeoutCount,0)
assert.equal(f.work.neural.metrics.maxPendingWindows,1)
assert.equal(f.work.neural.phase,'ready')
assert.equal(f.work.micOpen,false)
