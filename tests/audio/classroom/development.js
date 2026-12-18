// Offline paired development signals. No recordings, identities or acoustic estimates.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const {execFileSync} = require('node:child_process')
const {createHash} = require('node:crypto')
const {fixture,noise,tutor,begin,reply} = require('../fixture')
const root = path.resolve(__dirname,'../../..')
const worker = fs.readFileSync(path.join(root,'static/vad-worker.js'),'utf8')
const seed = 42, length = 16384, warm = 2048
const reference = tutor(length)
const ref = i => (reference[i] || 0)/32768
const git = (...args) => execFileSync('git',['--no-optional-locks',...args],{cwd:root,encoding:'utf8'}).trim()
const hash = data => createHash('sha256').update(data).digest('hex')

function identity() {
 const files = ['static/audio.js','static/vad-worker.js','static/models/manifest.json',
                'static/models/silero_vad.onnx','static/models/ort.wasm.min.mjs',
                'static/models/ort-wasm-simd-threaded.wasm','static/models/ort-wasm-simd-threaded.mjs',
                'tests/audio/fixture.js','tests/audio/classroom/development.js']
 const digests = Object.fromEntries(files.map(name=>[name,hash(fs.readFileSync(path.join(root,name)))]))
 const sha = git('rev-parse','HEAD')
 const dirty = Boolean(git('status','--porcelain'))
 const version = hash(JSON.stringify([sha,digests,process.version])).slice(0,16)
 const run_id = 'dev-'+(dirty ? 'dirty-' : 'clean-')+version
 return {sha,dirty,run_id,digests,node:process.version,seed,source:'synthetic',
         calibrated:false,device:'offline Node, no device',tutor_active_at_onset:true,
         sample_rate:sampleRate,duration_frames:length,stimulus_offset_frames:warm,
         scheduling:'worker score before next 128-frame block',purpose:'development only'}
}

// Harmonic bursts with varying pitch, envelope and two spectral peaks.
// These are signal proxies for exercising VAD, never human speech.
function voiced(i,pitch) {
 if (i<0) return 0
 const t=i/sampleRate, phase=2*Math.PI*pitch*t+.8*Math.sin(25*t)
 let sum=0
 for (let k=1;k<=16;k++) {
  const hz=k*pitch
  const weight=.8*Math.exp(-(((hz-550-100*Math.sin(33*t))/170)**2))+
               .5*Math.exp(-(((hz-1550)/230)**2))+.5/k
  sum+=weight*Math.sin(k*phase)
 }
 return .09*sum*Math.min(1,i/120)*(.6+.4*Math.sin(36*t))
}
function signals() {
 const random = noise(seed)
 const cases = []
 function add(name,truth,generate) {
  const samples = Float32Array.from({length},(_,i)=>i<warm ? 0 : generate(i-warm,i))
  assert.ok(samples.every(x=>Math.abs(x)<1),name+' clipping')
  cases.push({name,truth,samples})
 }
 add('fan','silence',i=>.018*Math.sin(i*.047)+.01*random())
 add('keys','silence',i=>.5*random()*Math.exp(-(i%1680)/62))
 add('claps','silence',i=>.7*random()*Math.exp(-(i%4100)/315))
 add('impulses','silence',i=>i%1211===0 ? .97 : 0)
 add('rising','silence',i=>(.004+.12*i/(length-warm))*random())
 add('echo','silence',(_,t)=>.27*ref(t-643))
 add('long-echo','silence',(_,t)=>.3*ref(t-3100))
 add('reverb','silence',(_,t)=>.26*ref(t-512)+.17*ref(t-830)+.09*ref(t-1092))
 add('quiet','target',i=>.24*voiced(i,138))
 for (const ms of [24,48,96,240]) add('command-'+ms,'target',i=>i<ms*16 ? voiced(i,138) : 0)
 add('voiced','target',i=>voiced(i,138))
 add('competing','other',i=>voiced(i,187)*.72)
 add('overlap','overlap',i=>voiced(i,138)+voiced(i,187)*.72)
 return cases
}

// Use the real worker queue, recurrent state and inference. Inject only the
// already-loaded local WASM session so no browser fetch or mock score is needed.
function bridge(ort,session) {
 let resolve
 const self = {postMessage:d=>resolve(d)}
 const context = vm.createContext({self,ort,session,Float32Array,BigInt64Array,performance})
 vm.runInContext(worker,context)
 vm.runInContext('runtime=ort; model=session',context)
 return d=>new Promise((yes,no)=>{
  resolve=e=>e.kind==='vad.error' ? no(Error(e.code)) : yes(e)
  self.onmessage({data:d})
 })
}

async function trial(id,signal,mode,gate,ask) {
 const f = fixture()
 begin(f)
 f.events.length=0
 if (gate!=='normal') {
  f.send({kind:'classroom.set',v:1,mode:'hold',held:false,seq:1})
  if (gate==='pressed') f.send({kind:'classroom.set',v:1,mode:'hold',held:true,seq:2})
 }
 if (mode==='neural') {
  f.send({kind:'vad.config',mode})
  f.send(await ask(f.last('vad.init')))
 }
 const origin=currentFrame
 reply(f,reference,1,true)
 let start=null, firstSilent=null, stale=0, windows=0, peak=0
 for (let i=0;i<length;i+=128) {
  const before=f.events.length
  const out=f.block(frame=>signal.samples[frame-origin])
  for (const e of f.events.slice(before)) {
   if (e.kind==='vad.reset') f.send(await ask(e))
   if (e.kind==='vad.window') {
    windows++
    f.send(await ask(e))
   }
   if (e.kind==='speech_start' && !start) {
    start=e
    assert.equal(e.interrupted.renderedSamples,i)
    assert.equal(e.frame,origin+i)
    assert.equal(f.of('playback.cut').length,1)
   }
  }
  peak=Math.max(peak,f.work.neural.pending.length)
  if (start) {
   for (const x of out) if (x!==0) stale++
   if (firstSilent===null && out.every(x=>x===0)) firstSilent=origin+i
  } else {
   for (let j=0;j<out.length;j++) assert.equal(out[j],ref(i+j))
  }
 }
 const stats=f.stats()
 assert.equal(stale,0)
 assert.equal(f.of('vad.fallback').length,0)
 assert.equal(stats.droppedWindows,0)
 assert.equal(stats.effectiveMode,mode)
 if (gate==='closed') {
  assert.equal(start,null)
  assert.equal(windows+f.of('mic').length,0)
  assert.equal(stats.renderedSamples,length)
 } else if (mode==='neural') assert.ok(windows>0)
 if (start) assert.equal(firstSilent,start.interrupted.firstSilentSample)
 const row = {v:1,sha:id.sha,run_id:id.run_id,trial_id:[mode,gate,signal.name].join('-'),
  condition:gate+'-'+signal.name,lang:'und',snr_db:null,truth:signal.truth,accepted:!!start,
  source:'synthetic',detector:mode,sample_rate:sampleRate,candidate_frame:start?.candidateOnsetFrame ?? null,
  accepted_frame:start?.acceptedOnsetFrame ?? null,first_silent_frame:firstSilent,
  stale_rendered_samples:start ? stale : null,rejected_packets:stats.rejectedPackets,
  calibrated:false,physical_onset_ms:null,accepted_vad_ms:null,tutor_silence_ms:null,invalid_reason:null}
 return {row,peak,windows}
}

function save(id,rows) {
 const dir=path.join(__dirname,'development',id.run_id)
 for (const [name,data] of [['session-manifest.json',id],['results.json',rows]]) {
  const file=path.join(dir,name)
  // Both output names are covered by the repository's existing ignore rules.
  git('check-ignore','-q','--',path.relative(root,file))
  fs.mkdirSync(dir,{recursive:true})
  const json=JSON.stringify(data,null,2)+'\n'
  if (fs.existsSync(file)) assert.equal(hash(fs.readFileSync(file)),hash(json),'existing evidence differs')
  else fs.writeFileSync(file,json,{flag:'wx'})
 }
 console.log('Development export',path.relative(root,dir))
}

async function main() {
 const id=identity()
 const ort=(await import('../../../static/models/ort.wasm.min.mjs')).default
 ort.env.wasm.numThreads=1
 const model=fs.readFileSync(path.join(root,'static/models/silero_vad.onnx'))
 const manifest=require('../../../static/models/manifest.json')
 assert.equal(hash(model),manifest.files['silero_vad.onnx'].sha256)
 const session=await ort.InferenceSession.create(model,{executionProviders:['wasm']})
 const cases=signals(), rows=[]
 let windows=0, peak=0
 try {
  for (const mode of ['adaptive','neural']) {
   for (const gate of ['normal','pressed','closed']) {
    const hits=[],delays=[]
    for (const signal of cases) {
     const result=await trial(id,signal,mode,gate,mode==='neural' ? bridge(ort,session) : null)
     windows+=result.windows
     peak=Math.max(peak,result.peak)
     const row=result.row
     rows.push(row)
     if (row.accepted) {
      hits.push(signal.name)
      assert.ok(row.accepted_frame>=row.candidate_frame)
      delays.push((row.accepted_frame-row.candidate_frame)*1000/sampleRate)
     }
    }
    console.log(mode,gate,'accepted /',cases.length,hits,'detection ms',delays)
   }
  }
 } finally { await session.release() }
 assert.equal(new Set(rows.map(r=>r.trial_id)).size,rows.length)
 assert.deepEqual(identity(),id,'inputs changed during evaluation')
 console.log('PASS: paired synthetic trials',rows.length,{windows,peak,dirty:id.dirty})
 if (process.argv.includes('--export')) save(id,rows)
}
module.exports={bridge}
if (require.main===module) {
 const timeout=setTimeout(()=>{throw Error('Offline development trial stalled')},60000)
 main().catch(error=>{console.error(error);process.exitCode=1}).finally(()=>clearTimeout(timeout))
}
