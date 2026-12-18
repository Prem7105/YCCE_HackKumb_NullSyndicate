// Eligibility on an aligned 16 kHz clock, independent of wall time and output devices.
const assert = require('node:assert/strict')
const {Personalized,rate,limit} = require('./personalized')
const collections = [64,128,256,500,1000]
const inferences = [10,20,40,80,150,300,1200]
const samplesPerMs = rate/1000, quantum=128, blockMs=quantum/samplesPerMs
const align = ms => Math.ceil(ms/blockMs)*blockMs
const pcm = new Int16Array(quantum).fill(50)

// Collection begins at candidate onset. Wait for both collection and two
// positive neural windows before dispatch. Bridge delays apply each way.
function simulate(collection,inference,scoreDelay,bridge) {
 const confirmed = align(64+scoreDelay)
 const dispatch = Math.max(align(collection),confirmed)
 const eligibility = align(dispatch+bridge+inference+bridge)
 let due=null, key=null, committed=null
 const g = new Personalized({
  request(k) {
   key=k
   assert.equal(g.used,dispatch*samplesPerMs)
   due=g.used+(2*bridge+inference)*samplesPerMs
  },
  cancel() {}
 },collection)
 g.enable('test',1)
 g.enroll({session:'test',epoch:g.epoch,consent:true,adult:true,compatible:true})
 assert.ok(g.begin(0))
 for (let frame=0;frame<limit;frame+=quantum) {
  const end=frame+quantum
  g.collect(frame,pcm,end>=confirmed*samplesPerMs)
  if (due!==null && end>=due) {
   g.decide({...key,decision:'target',overlap:false},end)
   g.commit('test',1,end,prefix=>{
    assert.equal(prefix.length,end)
    committed=end/samplesPerMs
   })
   break
  }
 }
 assert.equal(committed,eligibility<300 ? eligibility : null)
 assert.equal(g.state,committed===null ? 'timed-out' : 'accepted')
 assert.equal(g.used,0)
 return eligibility
}

for (const [scoreDelay,bridge,expected] of [[8,8,12],[60,16,8]]) {
 const matrix=collections.map(c=>inferences.map(i=>simulate(c,i,scoreDelay,bridge)))
 const fits=matrix.flat().filter(v=>v<300).length
 assert.equal(fits,expected)
 console.log('PASS: simulated eligibility ms, score delay and one-way bridge ms',
             scoreDelay,bridge,'under 300 ms',fits,'/ 35')
 if (bridge===8 && require.main===module) {
  console.log('inference ms',inferences.join(' '))
  collections.forEach((c,i)=>console.log('collection ms',c,matrix[i].join(' ')))
 }
}
