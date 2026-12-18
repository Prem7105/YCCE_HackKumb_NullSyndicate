// Local development only. No upload routes or third-party assets.
const http = require('node:http')
const fs = require('node:fs')
const path = require('node:path')
const {execFileSync} = require('node:child_process')
const root = path.resolve(__dirname,'../../../..')
const pages = ['index.html','lab.css','lab.js','trials.js','tap.js']
const assets = ['audio.js','vad-worker.js','models/ort.wasm.min.mjs','models/silero_vad.onnx',
                'models/ort-wasm-simd-threaded.mjs','models/ort-wasm-simd-threaded.wasm']
const types = {html:'text/html; charset=utf-8',css:'text/css',js:'text/javascript',mjs:'text/javascript',
               wasm:'application/wasm',onnx:'application/octet-stream',wav:'audio/wav',json:'application/json'}
function voice() {
 // Original text rendered by the local Windows system voice into memory.
 const program = `
 $ErrorActionPreference='Stop'
 Add-Type -AssemblyName System.Speech
 $v=New-Object System.Speech.Synthesis.SpeechSynthesizer
 $m=New-Object System.IO.MemoryStream
 $v.SetOutputToWaveStream($m)
 $v.Speak("Today we will explore the solar system. The Earth moves around the sun once every year. The moon travels around the Earth. When you look at the night sky, the bright part of the moon is reflecting sunlight. Think about the shapes you have seen this week. How does the moon change from one night to the next?")
 $v.SetOutputToNull()
 $v.Dispose()
 $b=$m.ToArray()
 [Console]::OpenStandardOutput().Write($b,0,$b.Length)`
 const wav=execFileSync('powershell.exe',['-NoProfile','-NonInteractive','-Command',program],
              {windowsHide:true,maxBuffer:8000000,timeout:25000})
 if (wav.toString('ascii',0,4)!=='RIFF') throw Error('No local voice')
 return wav
}
function serve(port=8102) {
 const git=(...args)=>execFileSync('git',['--no-optional-locks',...args],{cwd:root,encoding:'utf8'}).trim()
 const build=JSON.stringify({sha:git('rev-parse','HEAD'),dirty:!!git('status','--porcelain')})
 let wav
 try { wav=voice() } catch { console.warn('Windows voice unavailable. Select a permitted local speech clip in the dashboard.') }
 const server=http.createServer((req,res)=>{
  const host='127.0.0.1:'+server.address().port
  const file=req.url==='/' ? 'index.html' : req.url.slice(1)
  const deny=code=>{res.writeHead(code);res.end()}
  if (req.headers.host!==host || (req.headers.origin && req.headers.origin!=='http://'+host) ||
      (req.headers['sec-fetch-site']==='cross-site' && req.headers['sec-fetch-mode']!=='navigate') ||
      req.method!=='GET') return deny(403)
  res.setHeader('Content-Security-Policy',"default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; worker-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
  res.setHeader('X-Content-Type-Options','nosniff')
  res.setHeader('Cache-Control','no-store')
  res.setHeader('Permissions-Policy','microphone=(self), camera=(), geolocation=(), speaker-selection=(self)')
  res.setHeader('Content-Type',types[file.split('.').at(-1)] || 'application/octet-stream')
  if (file==='build.json') return res.end(build)
  if (file==='tutor.wav' && wav) return res.end(wav)
  const base=pages.includes(file) ? __dirname : assets.includes(file) ? path.join(root,'static') : null
  if (!base) return deny(404)
  fs.createReadStream(path.join(base,file)).on('error',()=>deny(404)).pipe(res)
 })
 server.listen(port,'127.0.0.1',()=>console.log('Audio lab http://127.0.0.1:'+server.address().port+'/'))
 return server
}
if (require.main===module) serve()
module.exports={serve}
