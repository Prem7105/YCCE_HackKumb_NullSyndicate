// Optional real browser probe. Synthetic input and muted output, no device access.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const http = require('node:http')
const os = require('node:os')
const path = require('node:path')
const {spawn} = require('node:child_process')

async function probe() {
 const ctx = new AudioContext({sampleRate:16000,latencyHint:'interactive'})
 await ctx.audioWorklet.addModule('/audio.js')
 const node = new AudioWorkletNode(ctx,'duplex',{outputChannelCount:[1]})
 const worker = new Worker('/vad-worker.js')
 const source = ctx.createConstantSource(), mute = ctx.createGain()
 mute.gain.value = source.offset.value = 0
 source.connect(node).connect(mute).connect(ctx.destination)
 source.start()
 await ctx.resume()
 const send = d => node.port.postMessage({session:'probe',...d})
 let seq = 0, epoch = null
 const hold = held => send({kind:'classroom.set',v:1,mode:'hold',held,seq:++seq})
 const waiting = new Map(), pending = new Map()
 const wait = kind => new Promise(resolve => waiting.set(kind,resolve))
 const scores = [], rows = []
 let fail
 const failed = new Promise((_,reject)=>{fail=reject})
 const run = async () => {
  worker.onerror = () => fail(Error('Worker error'))
  node.onprocessorerror = () => fail(Error('Processor error'))
  worker.onmessage = ({data:d}) => {
   if (d.epoch!==epoch) return
   if (d.kind==='vad.error') return fail(Error(d.code))
   if (d.kind==='vad.score' && pending.has(d.sequence)) {
    scores.push([performance.now()-pending.get(d.sequence),d.workerQueueMs,d.inferenceMs])
    pending.delete(d.sequence)
   }
   node.port.postMessage(d)
   if (d.kind==='vad.ready') waiting.get('ready')?.(d)
  }
  node.port.onmessage = ({data:d}) => {
   const now = performance.now()
   if (d.kind==='vad.fallback') return fail(Error(d.reason))
   if (d.kind==='vad.window') {
    pending.set(d.sequence,now)
    worker.postMessage(d,[d.samples.buffer])
   } else if (['vad.init','vad.stop','vad.reset'].includes(d.kind)) {
    epoch = d.kind==='vad.stop' ? null : d.epoch
    pending.clear()
    worker.postMessage(d)
   }
   waiting.get(d.kind)?.({d,now,context:ctx.currentTime})
   waiting.delete(d.kind)
  }
  send({kind:'session.init',previousSession:null})
  hold(false)
  for (const mode of ['idle','neural']) {
   for (const size of [512,4096]) {
    for (const lead of [0,20,50,100,150]) {
     const pcm = new Int16Array(lead*16+512)
     pcm.fill(1200,lead*16)
     const encoded = []
     for (let i=0;i<pcm.length;i+=size) {
      encoded.push(btoa(String.fromCharCode(...new Uint8Array(pcm.slice(i,i+size).buffer))))
     }
     source.offset.value = .15
     hold(true)
     const {d:{turn}} = await wait('speech_start')
     hold(false)
     source.offset.value = 0
     if (mode==='neural') {
      send({kind:'vad.config',mode:'neural'})
      await wait('ready')
      hold(true)
      await new Promise(resolve=>setTimeout(resolve,160))
     }
     const first = wait('first'), complete = wait('playback.complete')
     let post, before, decode = 0
     const arrival = performance.now()
     for (const [i,b64] of encoded.entries()) {
      const start = performance.now()
      const audio = new Int16Array(Uint8Array.from(atob(b64),c=>c.charCodeAt(0)).buffer)
      decode += performance.now()-start
      if (!i) before = ctx.currentTime
      node.port.postMessage({kind:'pcm',session:'probe',turn,clause:1,audio,
                             end:i===encoded.length-1},[audio.buffer])
      if (!i) post = performance.now()
     }
     const {d,now,context} = await first
     await complete
     send({kind:'playback.stats'})
     const {d:s} = await wait('playback.stats')
     if (s.leadingSamples!==lead*16 || s.firstSample!==d.frame+d.offset ||
         !Number.isSafeInteger(s.firstQueuedFrame) || !Number.isSafeInteger(s.firstRenderFrame) ||
         s.turn!==turn || (mode==='neural' && s.effectiveMode!=='neural')) throw Error('Timing mismatch')
     rows.push({mode,size,lead,decode,arrivalToEvent:now-arrival,postToEvent:now-post,
                toQueue:s.firstQueuedFrame-Math.round(before*ctx.sampleRate),
                toRender:s.firstRenderFrame-s.firstQueuedFrame,
                toFirst:s.firstSample-s.firstRenderFrame,
                toCallback:Math.round(context*ctx.sampleRate)-d.frame,
                age:s.scoreDeliveryAgeSamples,init:s.workerInitMs})
     if (mode==='neural') {
      hold(false)
      send({kind:'vad.config',mode:'adaptive'})
     }
    }
   }
  }
  return {rows,scores}
 }
 try { return await Promise.race([run(),failed]) }
 finally { worker.terminate(); await ctx.close() }
}

function summarize({rows,scores}) {
 assert.equal(rows.length,20)
 assert.ok(scores.length)
 assert.ok(scores.every(s=>s.every(v=>Number.isFinite(v) && v>=0)))
 assert.ok(rows.filter(r=>r.mode==='neural').every(r=>Number.isFinite(r.init) && Number.isFinite(r.age)))
 const median = values => {
  values.sort((a,b)=>a-b)
  return +((values[(values.length-1)>>1]+values[values.length>>1])/2).toFixed(3)
 }
 for (const mode of ['idle','neural']) {
  const group = rows.filter(r=>r.mode===mode)
  const med = key => median(group.map(r=>r[key]))
  console.log(mode,'10 cases, median ms', {decode:med('decode'),arrivalToEvent:med('arrivalToEvent'),
   postToEvent:med('postToEvent'),postMinusLead:median(group.map(r=>r.postToEvent-r.lead))})
  console.log('Context frame differences (median)',{postToQueue:med('toQueue'),
   queueToRender:med('toRender'),renderToFirst:med('toFirst'),eventBlockToCallback:med('toCallback')})
  console.log('lead ms -> post-to-first notification ms (512 and 4096 sample chunks)',
   [0,20,50,100,150].map(ms=>[ms,...group.filter(r=>r.lead===ms).map(r=>+r.postToEvent.toFixed(2))]))
  if (mode==='neural') console.log('Cold worker init ms',group[0].init,'median delivered age samples',med('age'))
 }
 console.log(scores.length,'scores, median ms [main-worker round trip, worker queue, inference]',
             [0,1,2].map(i=>median(scores.map(s=>s[i]))))
}

async function main() {
 const exe = process.argv[2] || process.env.CHROME_BIN || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
 const root = path.resolve(__dirname,'../../../static')
 const assets = new Set(['/audio.js','/vad-worker.js','/models/silero_vad.onnx','/models/ort.wasm.min.mjs',
                         '/models/ort-wasm-simd-threaded.mjs','/models/ort-wasm-simd-threaded.wasm'])
 let resolve,reject
 const result = new Promise((yes,no)=>{resolve=yes;reject=no})
 const server = http.createServer((req,res)=>{
  res.setHeader('Content-Security-Policy',"default-src 'self'; script-src 'self' 'nonce-probe' 'wasm-unsafe-eval'; worker-src 'self'")
  if (req.url==='/') {
   res.setHeader('Content-Type','text/html')
   res.end('<script nonce="probe">('+probe.toString()+')().catch(e=>({error:String(e)})).then(r=>fetch("/result",{method:"POST",body:JSON.stringify(r)}))</script>')
  } else if (req.url==='/result' && req.method==='POST') {
   let body = ''
   req.on('data',b=>{if (body.length<65536) body+=b})
   req.on('end',()=>{res.end();try {resolve(JSON.parse(body))} catch(e){reject(e)}})
  } else if (assets.has(req.url)) {
   res.setHeader('Content-Type',req.url.endsWith('.wasm') ? 'application/wasm' :
                                  req.url.endsWith('.onnx') ? 'application/octet-stream' : 'text/javascript')
   fs.createReadStream(path.join(root,req.url)).on('error',reject).pipe(res)
  } else { res.writeHead(404);res.end() }
 })
 await new Promise(yes=>server.listen(0,'127.0.0.1',yes))
 const profile = fs.mkdtempSync(path.join(os.tmpdir(),'aaroh-classroom-'))
 const child = spawn(exe,['--headless','--disable-background-networking','--no-first-run',
  '--autoplay-policy=no-user-gesture-required','--user-data-dir='+profile,
  'http://127.0.0.1:'+server.address().port],{windowsHide:true,stdio:'ignore'})
 child.on('error',reject)
 child.on('exit',code=>reject(Error('Browser exited '+code)))
 const timer = setTimeout(()=>reject(Error('Browser probe timeout')),45000)
 try {
  const report = await result
  if (report.error) throw Error(report.error)
  summarize(report)
 } finally {
  clearTimeout(timer)
  child.kill()
  server.closeAllConnections()
  server.close()
  if (child.exitCode===null && child.pid) await new Promise(yes=>child.once('close',yes))
  assert.equal(path.dirname(fs.realpathSync(profile)),fs.realpathSync(os.tmpdir()))
  fs.rmSync(profile,{recursive:true,force:true,maxRetries:8,retryDelay:150})
 }
}
main().catch(error=>{console.error(error);process.exitCode=1})
