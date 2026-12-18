const assert=require('node:assert/strict')
const vm=require('node:vm')
const fs=require('node:fs')
const path=require('node:path')
async function check() {
 const {assess,summary,rows,csv,groups}=await import('./trials.js')
 assert.equal(groups.echo.length,5)
 assert.equal(groups.commands.length,13)
 for(const volume of ['normal','low'])assert.equal(groups.commands.filter(t=>t.volume===volume&&t.expected===1).length,6)
 assert.ok(groups.people.every(t=>t.truth==='other'))
 const early={...groups.commands[0],condition:'short',id:1,cues:[],events:[{turn:2,candidateOnsetFrame:123}]}
 assess(early,'auto')
 assert.equal(early.falseStarts,1)
 assert.equal(early.misses,0)
 assert.equal(rows([early],{},'fixture')[0].truth,'silence')
 const delayed={...early,cues:[{frame:128,turn:1}],events:[{turn:2,candidateOnsetFrame:123}]}
 assess(delayed,'auto')
 assert.equal(delayed.falseStarts,1)
 assert.equal(delayed.misses,1)
 const t={id:1,expected:2,truth:'target',condition:'rapid',mode:'normal',tutor:true,invalid:null,
  detector:'neural',rejected:5,lang:'und',fallbacks:[],events:[{detectionMs:64,softwareMs:0,
  estimateMs:12,cut:{stale:0},candidateOnsetFrame:3200,acceptedOnsetFrame:4224,firstSilentSample:4224}]}
 assess(t,'auto')
 assert.equal(t.misses,1)
 const quiet={...t,id:2,expected:0,truth:'silence',events:[{detectionMs:40,cut:{stale:2},softwareMs:-8}]}
 assess(quiet,'false')
 const excluded={...t,id:3,events:[{detectionMs:600,softwareMs:700,cut:{stale:0}}]}
 assess(excluded,'invalid')
 const trials=[t,quiet,excluded]
 assert.deepEqual(summary(trials),{metrics:[[2,52,64,64],[1,0,0,0],[1,12,12,12]],valid:2,falseStarts:1,misses:1})
 const raw=rows(trials,{sha:'a'.repeat(40)},'test')
 assert.equal(raw.length,5)
 assert.equal(raw[0].rejected_packets,5)
 assert.equal(raw[1].rejected_packets,0)
 assert.equal(raw[1].accepted,false)
 assert.equal(raw[1].stale_rendered_samples,null)
 assert.equal(raw[2].truth,'silence')
 assert.ok(raw.every(r=>!r.calibrated && r.physical_onset_ms===null && r.tutor_silence_ms===null))
 assert.equal(csv(trials,raw).split('\r\n').length,raw.length+1)
 assert.deepEqual(summary([]).metrics[0],[0,null,null,null])
 const replies=[]
 let Tap
 const ctx={currentFrame:0,AudioWorkletProcessor:class{constructor(){this.port={postMessage:d=>replies.push(d)}}},
            registerProcessor:(_,klass)=>{Tap=klass}}
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'tap.js'),'utf8'),ctx)
 const tap=new Tap()
 function block(indices=[]) {
  const x=new Float32Array(128),y=new Float32Array(128)
  for (const i of indices) x[i]=.125
  tap.process([[x]],[[y]])
  assert.deepEqual(x,y)
  ctx.currentFrame+=128
 }
 block([0,12,13,14])
 tap.port.onmessage({data:{id:1,frame:13}})
 for (let i=0;i<7;i++) block()
 assert.equal(replies.length,0)
 block([12,13])
 assert.equal(replies[0].count,3)
 for (let i=0;i<256;i++) block()
 tap.port.onmessage({data:{id:2,frame:0}})
 assert.equal(replies[1].count,null)
 console.log('PASS: labeling, rapid misses, redaction, valid-only percentiles, exact output tap and expired observation')
}
check().catch(e=>{console.error(e);process.exitCode=1})
