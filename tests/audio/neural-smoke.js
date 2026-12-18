// node tests/audio/neural-smoke.js [Chromium executable]
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const http = require('node:http')
const {createHash} = require('node:crypto')
const {spawn} = require('node:child_process')
const root = path.resolve(__dirname, '../../static')
const assets = ['/audio.js','/vad-worker.js', ...['silero_vad.onnx','ort.wasm.min.mjs','ort-wasm-simd-threaded.mjs',
                                      'ort-wasm-simd-threaded.wasm'].map(f => '/models/'+f)]
async function exercise() {
 const worker = new Worker('/vad-worker.js')
 let resolve, reject
 worker.onmessage = ({data}) => data.kind === 'vad.error' ? reject(Error(data.message)) : resolve(data)
 worker.onerror = e => reject(Error(e.message))
 const ask = d => new Promise((yes,no) => {
  resolve=yes; reject=no; worker.postMessage({session:'smoke', ...d})
 })
 const scores = []
 for (const epoch of [1,2]) {
  const ready = await ask({kind:epoch===1?'vad.init':'vad.reset',epoch})
  if (ready.kind !== 'vad.ready') throw Error('Missing readiness')
  for (let sequence=0; sequence<2; sequence++) {
   const score = await ask({kind:'vad.window',epoch,sequence,startFrame:sequence*512,
                            endFrame:(sequence+1)*512,samples:new Float32Array(512)})
   if (score.kind !== 'vad.score') throw Error('Missing inference')
   scores.push(score.probability)
  }
 }
 worker.terminate()

 // Exercise the actual worklet transfer path with a fresh worker and a silent source.
 const context = new AudioContext({sampleRate:16000})
 await context.audioWorklet.addModule('/audio.js')
 const node = new AudioWorkletNode(context,'duplex',{outputChannelCount:[1]})
 const source = context.createConstantSource()
 source.offset.value = 0
 const bridge = new Worker('/vad-worker.js')
 await new Promise((yes,no) => {
  const session = 'bridge'
  node.onprocessorerror = () => no(Error('Worklet processor failed'))
  bridge.onerror = e => no(Error(e.message))
  bridge.onmessage = ({data}) => node.port.postMessage(data)
  node.port.onmessage = ({data}) => {
   switch(data.kind) {
    case 'vad.init':
    case 'vad.reset':
    case 'vad.stop':
     bridge.postMessage(data)
     break
    case 'vad.window':
     bridge.postMessage(data,[data.samples.buffer])
     if (data.sequence >= 3) node.port.postMessage({kind:'playback.stats',session})
     break
    case 'vad.fallback':
     no(Error(data.reason))
     break
    case 'playback.stats':
     if (data.effectiveMode === 'neural' && Number.isFinite(data.probability) &&
         data.rejectedScores === 0 && data.droppedWindows === 0) yes()
     else no(Error('Bridge failed to return a usable score'))
     break
   }
  }
  node.port.postMessage({kind:'session.init',session,previousSession:null})
  node.port.postMessage({kind:'vad.config',session,mode:'neural'})
  source.connect(node).connect(context.destination)
  source.start()
  context.resume().catch(no)
 })
 await context.close()
 bridge.terminate()
 return scores
}
async function main() {
 const manifest = require('../../static/models/manifest.json')
 for (const [file,metadata] of Object.entries(manifest.files)) {
  const bytes = fs.readFileSync(path.join(root,'models',file))
  assert.equal(bytes.length,metadata.bytes,file)
  assert.equal(createHash('sha256').update(bytes).digest('hex'),metadata.sha256,file)
 }
 const exe = process.argv[2] || process.env.CHROME_BIN || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
 const accessed = new Set()
 let resolve, reject
 const result = new Promise((yes,no) => { resolve=yes; reject=no })
 const server = http.createServer((req,res) => {
  // CSP applies to the page AND worker, including their imports and fetches.
  res.setHeader('Content-Security-Policy', "default-src 'self'; script-src 'self' 'nonce-test' 'wasm-unsafe-eval'; connect-src 'self'; worker-src 'self'")
  if (req.url === '/') {
   res.setHeader('Content-Type','text/html')
   res.end('<script nonce="test">('+exercise.toString()+')().then(scores=>({scores}),e=>({error:String(e)})).then(r=>fetch("/result",{method:"POST",body:JSON.stringify(r)}))</script>')
  } else if (req.url === '/result' && req.method === 'POST') {
   let body=''
   req.on('data', chunk => { body += chunk })
   req.on('end', () => { res.end(); try {resolve(JSON.parse(body))} catch(e){reject(e)} })
  } else if (assets.includes(req.url)) {
   accessed.add(req.url)
   res.setHeader('Content-Type', req.url.endsWith('.wasm') ? 'application/wasm' :
                                  req.url.endsWith('.onnx') ? 'application/octet-stream' : 'text/javascript')
   fs.createReadStream(path.join(root,req.url)).on('error',reject).pipe(res)
  } else { res.writeHead(404); res.end() }
 })
 await new Promise(yes => server.listen(0,'127.0.0.1',yes))
 const profile = fs.mkdtempSync(path.join(os.tmpdir(),'aaroh-vad-smoke-'))
 const child = spawn(exe,['--headless','--disable-background-networking','--no-first-run',
                           '--autoplay-policy=no-user-gesture-required',
                           '--user-data-dir='+profile,'http://127.0.0.1:'+server.address().port],
                     {stdio:'ignore', windowsHide:true})
 child.on('error',reject)
 child.on('exit',code => reject(Error('Browser exited: '+code)))
 const timeout = setTimeout(()=>reject(Error('Worker smoke timeout. Loaded: '+[...accessed])),45000)
 try {
  const r = await result
  assert.ifError(r.error ? Error(r.error) : null)
  assert.deepEqual(accessed,new Set(assets))
  assert.equal(r.scores.length,4)
  assert(r.scores.every(p=>Number.isFinite(p) && p>=0 && p<=1))
  assert.notEqual(r.scores[0],r.scores[1])
  assert.deepEqual(r.scores.slice(0,2),r.scores.slice(2))
  console.log('PASS: asset hashes, worklet bridge, local WASM silence probabilities and reset replay',r.scores)
 } finally {
  clearTimeout(timeout)
  child.kill()
  server.closeAllConnections()
  server.close()
  if (child.exitCode===null && child.pid) await new Promise(yes=>child.once('close',yes))
  assert.equal(path.dirname(fs.realpathSync(profile)),fs.realpathSync(os.tmpdir()))
  fs.rmSync(profile,{recursive:true,force:true,maxRetries:8,retryDelay:150})
 }
}
main().catch(error=>{console.error(error);process.exitCode=1})
