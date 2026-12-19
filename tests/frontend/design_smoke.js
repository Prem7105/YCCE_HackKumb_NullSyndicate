// Dependency-free QA smoke, using the repository's Chromium executable convention.
// Node 22+ for built-in fetch/WebSocket. No API keys or real media needed.
// node tests/frontend/design_smoke.js --static-only
// node tests/frontend/design_smoke.js --chrome "/path/to/chromium"
// node tests/frontend/design_smoke.js --chrome "/path/to/chromium" --url http://127.0.0.1:8000
'use strict'
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const http = require('node:http')
const { spawn, spawnSync } = require('node:child_process')
const root = path.resolve(__dirname, '../../static')
const requiredIds = [
  'topicButton','topic','status','timer','settings','practice','mode','hint','modeStatus',
  'question','score','feedback','lesson','step','paused','title','card','transcript',
  'latest','log','empty','activity','notice','landingIntro','landingStart','levels','lang','go','mute','stop','vad',
  'detectorHud','detected','language','ttfa','ttfaP50','ttfaP95','ttfaCount','cut','count','details','notes','panel',
  'providerLive','ttfaP50Live','ttfaP95Live','sttLive','llmLive','ttsLive','vadLive','softwareCutLive','cutLive','inputLive','outputLive',
  'sttStatus','llmStatus','ttsStatus','contextStatus','retrievalStatus','neuralStatus','holdStatus','echoStatus',
  'subject','terms','apply','ack','confirmed','threshold','visual','device','detector',
  'retryVad','bench','clip','play','summary','timing','stats','save','saveVisual',
  'preview','locale','copy','download','print','markdown'
]
const viewports = [[360,800],[768,1024],[1024,768],[1366,768],[1440,900],[720,450]]
const results = []
let phase = 'static'
function record(name,status,detail='') {
  results.push({phase,name,status,detail})
  console.log(status.toUpperCase()+': '+phase+' / '+name+(detail ? ' — '+detail : ''))
}
async function check(name,fn) {
  try { const note = await fn(); record(name,'pass',typeof note==='string' ? note : '') }
  catch(e) { record(name,'fail',String(e.message || e).slice(0,800)) }
}
function flags() {
  const args = process.argv.slice(2), out = {staticOnly:false,chrome:process.env.CHROME_BIN,url:null}
  for (let i=0;i<args.length;i++) {
    if (args[i]==='--static-only') out.staticOnly=true
    else if (args[i]==='--chrome' || args[i]==='--url') {
      if (!args[i+1] || args[i+1].startsWith('--')) throw Error('Missing argument: '+args[i])
      out[args[i].slice(2)]=args[++i]
    } else throw Error('Unknown flag: '+args[i])
  }
  if (out.staticOnly && out.url) throw Error('--static-only does not use --url')
  if (out.url) {
    const u = new URL(out.url)
    if (u.protocol!=='http:' || !['127.0.0.1','localhost','[::1]'].includes(u.hostname) ||
        u.username || u.password || u.pathname!=='/' || u.search || u.hash)
      throw Error('Only a local HTTP app root is accepted')
  }
  return out
}
// The static parser is intentionally narrow: actual rendered DOM is checked
// separately. Quoted attributes in the project HTML follow this convention.
const attr = (tag,name) => tag.match(new RegExp('(?:^|\\s)'+name+'\\s*=\\s*(["\'])(.*?)\\1','i'))?.[2]
const has = (tag,name) => new RegExp('(?:^|\\s)'+name+'(?:\\s|=|/?>)','i').test(tag)
async function staticChecks() {
  const html=fs.readFileSync(path.join(root,'index.html'),'utf8').replace(/<!--[\s\S]*?-->/g,'')
  const tags=html.match(/<[a-z][^>]*>/gi)||[]
  const ids=tags.map(s=>attr(s,'id')).filter(Boolean)
  const byId=id=>tags.find(t=>attr(t,'id')===id)||''
  const scripts=tags.filter(t=>/^<script\b/i.test(t)).map(t=>attr(t,'src')).filter(Boolean)
  const css=tags.filter(t=>/^<link\b/i.test(t)&&attr(t,'rel')==='stylesheet').map(t=>attr(t,'href')).filter(Boolean)
  await check('required IDs and uniqueness',()=>{
    assert.deepEqual(requiredIds.filter(id=>!ids.includes(id)),[])
    assert.equal(ids.length,new Set(ids).size,'duplicate IDs')
    return requiredIds.length+' preserved IDs'
  })
  await check('literal JS element references',()=>{
    const refs=new Set()
    for(const file of ['main.js','hud.js','visuals.js','notes.js']) {
      const code=fs.readFileSync(path.join(root,file),'utf8')
      for(const m of code.matchAll(/\b(?:el|show)\(\s*['"]([^'"]+)['"]/g))refs.add(m[1])
    }
    assert.deepEqual([...refs].filter(x=>!ids.includes(x)),[],'JS references missing ID')
  })
  await check('local asset references and syntax',()=>{
    assert(css.includes('styles.css'),'missing core stylesheet')
    for(const file of ['main.js','hud.js','visuals.js','notes.js'])assert(scripts.includes(file),'missing '+file)
    for(const file of [...scripts,...css]){
      assert(!/^(?:[a-z]+:|\/\/)/i.test(file),'network-dependent asset '+file)
      const dest=path.resolve(root,file.split(/[?#]/)[0])
      assert(dest.startsWith(root+path.sep)&&fs.statSync(dest).isFile(),'missing '+file)
    }
    for(const file of [...scripts,'audio.js','vad-worker.js']){
      const run=spawnSync(process.execPath,['--check',path.resolve(root,file)],{encoding:'utf8'})
      assert.equal(run.status,0,'syntax check failed: '+file+' '+run.stderr)
    }
  })
  await check('initial state contract',()=>{
    for(const id of ['go','lang','settings','details','notes'])assert(!has(byId(id),'hidden')&&!has(byId(id),'disabled'),id+' must be reachable idle')
    for(const id of ['stop','mute','question','paused','latest'])assert(has(byId(id),'hidden'),id+' visible before session')
    for(const id of ['mode','hint','apply','retryVad','play'])assert(has(byId(id),'disabled'),id+' enabled before ready')
  })
  await check('semantic controls and regional language options',()=>{
    for(const id of ['go','stop','mute','settings','details','notes','hint','apply','save','saveVisual','print'])
      assert(/^<button\b/i.test(byId(id)),id+' lost native button semantics')
    for(const id of ['panel','preview'])assert(/^<dialog\b/i.test(byId(id))&&attr(byId(id),'aria-label'),id+' missing named dialog')
    assert.equal(attr(byId('log'),'role'),'log');assert.equal(attr(byId('log'),'tabindex'),'0')
    assert.equal(attr(byId('status'),'role'),'status')
    assert(/value=["']hi-IN["']/.test(html)&&/value=["']mr-IN["']/.test(html))
    assert(/हिन्दी/.test(html)&&/मराठी/.test(html))
    assert(/value=["']viva["']/.test(html)&&/value=["']teach-back["']/.test(html))
  })
  await check('benchmark chooser has a specific explicit label',()=>{
    const clip=byId('clip')
    const labels=html.match(/<label\b[^>]*>[\s\S]*?<\/label>/gi)||[]
    const associated=labels.some(label=>attr(label.match(/^<label\b[^>]*>/i)[0],'for')==='clip' ||
      (label.match(/<[a-z][^>]*>/gi)||[]).some(t=>attr(t,'id')==='clip'))
    assert(associated||attr(clip,'aria-label')||attr(clip,'aria-labelledby'),
      '#clip has no explicit label/aria-label/aria-labelledby for the benchmark WAV purpose')
  })
}
// Read-only local static harness, matching the repository's headless Chromium
// smoke pattern. No WebSocket server, no real microphone or provider calls.
function serve() {
  const types={'.html':'text/html; charset=utf-8','.css':'text/css; charset=utf-8',
    '.js':'text/javascript; charset=utf-8','.mjs':'text/javascript; charset=utf-8',
    '.wasm':'application/wasm','.onnx':'application/octet-stream','.png':'image/png',
    '.svg':'image/svg+xml','.woff2':'font/woff2'}
  const server=http.createServer((req,res)=>{
    if(req.url?.startsWith('/api/sessions')){
      res.setHeader('Content-Type','application/json')
      res.end(JSON.stringify({sessions:[],stats:{total_sessions:0,total_events:0}}))
      return
    }
    if(req.url==='/api/cache/stats'){
      res.setHeader('Content-Type','application/json')
      res.end(JSON.stringify({entries:0}))
      return
    }
    if(req.url==='/ready'){
      res.setHeader('Content-Type','application/json')
      res.end(JSON.stringify({status:'configured'}))
      return
    }
    let f
    try {
      const name=decodeURIComponent(new URL(req.url,'http://localhost').pathname)
      f=path.resolve(root,name==='/'?'index.html':'.'+name)
      if(!f.startsWith(root+path.sep)||!fs.statSync(f).isFile())throw Error()
    }catch{res.writeHead(404).end();return}
    res.setHeader('Content-Type',types[path.extname(f)]||'application/octet-stream')
    fs.createReadStream(f).pipe(res)
  })
  // Refuse upgrades explicitly. This harness never forwards speech.
  server.on('upgrade',(_req,socket)=>socket.end('HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\n\r\n'))
  return new Promise((resolve,reject)=>{
    server.once('error',reject)
    server.listen(0,'127.0.0.1',()=>resolve({server,url:'http://127.0.0.1:'+server.address().port+'/'}))
  })
}
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
async function poll(fn,timeout=5000) {
  const end=Date.now()+timeout
  let last
  do {try{last=await fn();if(last)return last}catch(e){last=e};await sleep(50)}while(Date.now()<end)
  throw Error('Timed out waiting for browser: '+String(last||'no result'))
}
function connectCDP(url) {
  return new Promise((resolve,reject)=>{
    const socket=new WebSocket(url), pending=new Map(), handlers=new Map();let seq=0
    const fail=e=>{for(const p of pending.values()){clearTimeout(p.timer);p.reject(e)}pending.clear()}
    socket.addEventListener('open',()=>resolve({
      on(method,fn){handlers.set(method,fn)},
      send(method,params={}){return new Promise((yes,no)=>{
        const id=++seq
        const timer=setTimeout(()=>{pending.delete(id);no(Error('CDP timeout: '+method))},10000)
        pending.set(id,{resolve:yes,reject:no,timer})
        socket.send(JSON.stringify({id,method,params}))
      })},
      close(){socket.close()}
    }),{once:true})
    socket.addEventListener('message',event=>{
      const m=JSON.parse(event.data)
      if(m.id&&pending.has(m.id)){
        const p=pending.get(m.id);pending.delete(m.id);clearTimeout(p.timer)
        if(m.error)p.reject(Error(m.error.message));else p.resolve(m.result)
      }else if(m.method)handlers.get(m.method)?.(m.params)
    })
    socket.addEventListener('error',()=>{const e=Error('CDP connection failed');fail(e);reject(e)})
    socket.addEventListener('close',()=>fail(Error('CDP disconnected')))
  })
}
async function browserChecks(opts) {
  const exe=opts.chrome||(process.platform==='win32'?'C:/Program Files/Google/Chrome/Application/chrome.exe':'chromium')
  const version=spawnSync(exe,['--version'],{encoding:'utf8',timeout:4000})
  if(version.status!==0){
    record('browser execution','skip','Chromium executable unavailable: '+exe+'; supply --chrome or CHROME_BIN')
    return
  }
  if(typeof WebSocket!=='function'||typeof fetch!=='function'){
    record('browser execution','skip','Node 22+ required for native CDP WebSocket/fetch');return
  }
  const profile=fs.mkdtempSync(path.join(os.tmpdir(),'aaroh-qa-'))
  let local,child,cdp,exit
  try{
    local=opts.url?null:await serve()
    const url=opts.url||local.url
    const args=['--headless=new','--remote-debugging-port=0','--remote-debugging-address=127.0.0.1',
      '--user-data-dir='+profile,'--no-first-run','--no-default-browser-check','--disable-background-networking',
      '--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','about:blank']
    if(process.env.CHROME_NO_SANDBOX==='1')args.push('--no-sandbox') // explicit CI-only override
    child=spawn(exe,args,{stdio:'ignore'})
    exit=new Promise(resolve=>{child.once('exit',resolve);child.once('error',resolve)})
    const port=await poll(()=>{const f=path.join(profile,'DevToolsActivePort');return fs.existsSync(f)&&fs.readFileSync(f,'utf8').split('\n')[0]},12000)
    const target=await poll(async()=>{const r=await fetch('http://127.0.0.1:'+port+'/json/list');return (await r.json()).find(t=>t.type==='page')},8000)
    cdp=await connectCDP(target.webSocketDebuggerUrl)
    const errors=[]
    cdp.on('Runtime.exceptionThrown',p=>errors.push(p.exceptionDetails.text+': '+(p.exceptionDetails.exception?.description||'')))
    cdp.on('Runtime.consoleAPICalled',p=>{if(p.type==='error')errors.push(p.args.map(x=>x.value||x.description||'').join(' '))})
    cdp.on('Network.responseReceived',p=>{
      if(p.response.status>=400&&!p.response.url.endsWith('/favicon.ico'))
        errors.push('HTTP '+p.response.status+' '+p.response.url)
    })
    cdp.on('Network.loadingFailed',p=>{if(!p.canceled)errors.push('network '+p.type+' '+p.errorText)})
    cdp.on('Log.entryAdded',p=>{if(p.entry.level==='error'&&!p.entry.url?.endsWith('/favicon.ico'))errors.push(p.entry.text)})
    for(const m of ['Page','Runtime','Network','Log'])await cdp.send(m+'.enable')
    const evaluate=async expression=>{
      const r=await cdp.send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true,userGesture:true})
      if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text)
      return r.result.value
    }
    const press=async(key,code,number)=>{
      for(const type of ['keyDown','keyUp'])await cdp.send('Input.dispatchKeyEvent',{type,key,code,windowsVirtualKeyCode:number,nativeVirtualKeyCode:number,
        ...(type==='keyDown' && key==='Enter' ? {text:'\r',unmodifiedText:'\r'} : {})})
    }
    const frame=()=>evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))')
    console.log('Browser: '+version.stdout.trim()+' | '+(local?'offline static harness':'local app; idle only'))
    for(const [width,height] of viewports){
      phase=width+'x'+height+(width===720?' reflow proxy (not browser zoom)':'')
      errors.length=0
      await cdp.send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false})
      await cdp.send('Emulation.setEmulatedMedia',{media:'screen',features:[{name:'prefers-reduced-motion',value:'reduce'}]})
      await cdp.send('Page.navigate',{url})
      await poll(()=>evaluate('document.readyState==="complete" && location.href.startsWith('+JSON.stringify(url)+')'))
      await frame()
      await check('DOM controls and idle state',async()=>{
        const r=await evaluate('('+function(ids){
          const e=id=>document.getElementById(id)
          return {missing:ids.filter(id=>!e(id)&&id!=='empty'),unique:new Set([...document.querySelectorAll('[id]')].map(x=>x.id)).size===document.querySelectorAll('[id]').length,
            idle:!e('go').hidden&&!e('go').disabled&&e('stop').hidden&&e('mute').hidden&&e('mode').disabled&&e('hint').disabled,
            status:e('status').textContent,unknown:['ttfa','ttfaP50','ttfaP95','cut'].every(id=>/^(?:—|-|\s*|pending|not measured|unavailable)$/i.test(e(id).textContent.trim()))}
        }.toString()+')('+JSON.stringify(requiredIds)+')')
        assert.deepEqual(r.missing,[]);assert(r.unique&&r.idle&&r.unknown,'idle controls or timing placeholders changed: '+JSON.stringify(r))
      })
      await check('landing action reaches the existing Start control',async()=>{
        const r=await evaluate('('+function(){
          const landing=document.getElementById('landingIntro')
          const start=document.getElementById('landingStart')
          const go=document.getElementById('go')
          const original=go.onclick
          let pressed=0
          go.onclick=()=>pressed++
          start.click()
          go.onclick=original
          return {visible:!!landing.getClientRects().length,pressed,button:start.type}
        }.toString()+')()')
        assert(r.visible&&r.pressed===1&&r.button==='button',JSON.stringify(r))
      })
      await check('single-page workspace has connected navigation',async()=>{
        const r=await evaluate('('+function(){
          const ids=['stage','lesson','transcript','practice']
          return {rail:!!document.querySelector('.dashboard-sidebar'),
            brand:!!document.querySelector('.dashboard-sidebar .brand'),
            panels:ids.map(id=>({id,visible:!!document.getElementById(id).getClientRects().length})),
            actions:['go','mute','stop','notes','settings','hudToggle'].every(id=>!!document.getElementById(id)),
            desktopFit:innerWidth<1024 || [document.querySelector('.app-header'),...ids.map(id=>document.getElementById(id)),document.querySelector('.session-dock')]
              .every(node=>node.getBoundingClientRect().bottom<=innerHeight+1)}
        }.toString()+')()')
        assert(r.rail&&r.brand&&r.actions&&r.desktopFit&&r.panels.every(p=>p.visible),JSON.stringify(r))
      })
      await check('stylesheet loaded',async()=>{
        const r=await evaluate('Array.from(document.querySelectorAll("link[rel=stylesheet]")).map(e=>({href:e.getAttribute("href"),loaded:!!e.sheet}))')
        assert(r.length&&r.every(x=>x.loaded),JSON.stringify(r))
      })
      async function overflow(label){
        await check(label,async()=>{
          const r=await evaluate('('+function(){
            const d=document.documentElement,w=d.clientWidth
            const wide=[...document.querySelectorAll('button,select,input')].filter(e=>{
              if(!e.getClientRects().length||getComputedStyle(e.closest('.dashboard-sidebar')||e).visibility==='hidden')return false
              const r=e.getBoundingClientRect();return r.width>0&&(r.left < -1 || r.right > w+1)
            }).map(e=>e.id||e.textContent.trim().slice(0,40))
            return {client:w,scroll:d.scrollWidth,wide}
          }.toString()+')()')
          assert(r.scroll<=r.client+1,JSON.stringify(r));assert.deepEqual(r.wide,[],'controls outside horizontal viewport')
        })
      }
      await overflow('idle horizontal overflow')
      await check('keyboard reaches primary controls and settings',async()=>{
        // Native Tab events, not a DOM focus simulation.
        const seen=new Set()
        if(await evaluate('!!document.querySelector(".skip-link")')){
          await press('Tab','Tab',9)
          assert(await evaluate('document.activeElement.matches(".skip-link")'),'skip link not first keyboard target')
          await press('Enter','Enter',13)
          assert(await evaluate('document.activeElement.id==="lesson"'),'skip link did not focus lesson')
        }
        for(let i=0;i<48;i++){
          await press('Tab','Tab',9)
          const r=await evaluate('('+function(){
            const e=document.activeElement,s=getComputedStyle(e)
            return {id:e.id,tag:e.tagName,visible:!!e.getClientRects().length,
              focus:s.outlineStyle!=='none'&&parseFloat(s.outlineWidth)>0||s.boxShadow!=='none'}
          }.toString()+')()')
          if(r.id){seen.add(r.id);assert(r.visible,'hidden keyboard target '+r.id);assert(r.focus,'no computed focus indicator '+r.id)}
          if(['go','settings','notes','lang'].every(x=>seen.has(x)))break
        }
        assert(['go','settings','notes','lang'].every(x=>seen.has(x)),'unreachable controls: '+[...seen].join(','))
      })
      await check('settings modal keyboard and focus restoration',async()=>{
        await evaluate('document.getElementById("settings").focus()')
        await press('Enter','Enter',13)
        assert(await evaluate('document.getElementById("panel").open'))
        for(let i=0;i<12;i++){
          await press('Tab','Tab',9)
          assert(await evaluate('document.activeElement===document.body || document.getElementById("panel").contains(document.activeElement)'),'focus escaped modal')
        }
        await press('Escape','Escape',27)
        assert(await evaluate('!document.getElementById("panel").open && document.activeElement.id==="settings"'),'Escape or focus restoration failed')
      })
      await check('reduced-motion preference and no perpetual animation',async()=>{
        const r=await evaluate('({preference:matchMedia("(prefers-reduced-motion: reduce)").matches,perpetual:document.getAnimations().filter(a=>a.effect?.getTiming().iterations===Infinity&&a.playState==="running").length})')
        assert(r.preference&&r.perpetual===0,JSON.stringify(r))
      })
      await check('contrast on key text/control samples',async()=>{
        // Basic solid-color sampling; gradient/image backgrounds are unknown.
        const r=await evaluate('('+function(){
          function rgba(v){const m=v.match(/^rgba?\(([^)]+)\)$/);if(!m)return null;const n=m[1].split(/[, ]+/).filter(Boolean).map(Number);return n.length===3?[...n,1]:n}
          function l(c){return c.slice(0,3).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((a,v,i)=>a+v*[.2126,.7152,.0722][i],0)}
          return ['status','activity','notice','go','modeStatus','empty'].map(id=>{
            const e=document.getElementById(id);if(!e)return {id,ratio:null}
            const style=getComputedStyle(e),fg=rgba(style.color);let bg
            for(let n=e;n;n=n.parentElement){const s=getComputedStyle(n),c=rgba(s.backgroundColor)
              if(s.backgroundImage!=='none')return {id,ratio:null}
              if(c?.[3]===1){bg=c;break}if(c&&c[3]>0)return {id,ratio:null}
            }
            const threshold=parseFloat(style.fontSize)>=24||(parseFloat(style.fontSize)>=18.66&&parseInt(style.fontWeight)>=700)?3:4.5
            return {id,threshold,ratio:fg?.[3]===1&&bg?(Math.max(l(fg),l(bg))+.05)/(Math.min(l(fg),l(bg))+.05):null}
          })
        }.toString()+')()')
        const measured=r.filter(x=>x.ratio!==null)
        assert(measured.length,'no solid-background contrast samples')
        assert.deepEqual(measured.filter(x=>x.ratio<x.threshold),[],'contrast below threshold')
        return 'sampled '+measured.length+'; manual background review '+r.filter(x=>x.ratio===null).map(x=>x.id).join(',')
      })
      await check('notes preview and print document',async()=>{
        await evaluate('document.getElementById("notes").click()')
        await poll(()=>evaluate('document.getElementById("preview").open && !document.getElementById("print").disabled'))
        assert(await evaluate('document.getElementById("markdown").textContent.includes("Aaroh")'))
        if(local){
          await evaluate('document.getElementById("markdown").textContent="START-NOTES\\n"+Array.from({length:180},(_,i)=>"Synthetic pagination step "+i).join("\\n")+"\\nEND-NOTES"')
          await cdp.send('Emulation.setEmulatedMedia',{media:'print'})
          const top=await evaluate('document.getElementById("preview").getBoundingClientRect().top+scrollY')
          assert(top>=-1,'long notes begin above the printable page: '+top)
        }
        const pdf=await cdp.send('Page.printToPDF',{printBackground:true})
        assert(Buffer.from(pdf.data,'base64').subarray(0,4).toString()==='%PDF','invalid PDF data')
        await cdp.send('Emulation.setEmulatedMedia',{media:'screen',features:[{name:'prefers-reduced-motion',value:'reduce'}]})
        await press('Escape','Escape',27)
        assert(await evaluate('!document.getElementById("preview").open'))
        return 'generated PDF in memory; native print dialog/pagination manual'
      })
      await check('HUD shows measured browser P50 and P95 with sample count',async()=>{
        const r=await evaluate('('+function(){
          const get=id=>document.getElementById(id).textContent
          HUD.reset('qa-landing-hud',false)
          let delay=100
          const ctx={currentTime:1,baseLatency:0,outputLatency:0,
            getOutputTimestamp:()=>({performanceTime:performance.now()+delay,contextTime:1})}
          HUD.speechEnd(ctx,{frame:16000})
          HUD.first(ctx,{frame:16000})
          HUD.begin(2)
          delay=300
          HUD.speechEnd(ctx,{frame:16000})
          HUD.first(ctx,{frame:16000})
          return {p50:parseFloat(get('ttfaP50')),p95:parseFloat(get('ttfaP95')),
            liveP50:parseFloat(get('ttfaP50Live')),liveP95:parseFloat(get('ttfaP95Live')),
            count:get('ttfaCount'),source:get('summary')}
        }.toString()+')()')
        assert(r.p50>=150&&r.p50<=250&&r.p95>=250&&r.p95<=350&&
          r.p50===r.liveP50&&r.p95===r.liveP95&&r.count==='2 samples'&&
          r.source.includes('browser output TTFA'),JSON.stringify(r))
      })
      await check('live pipeline displays measured stages and honest capability state',async()=>{
        const r=await evaluate('('+function(){
          const get=id=>document.getElementById(id).textContent
          HUD.reset('qa-pipeline',false)
          HUD.capabilities({context_v1:true})
          HUD.begin(1)
          HUD.stage('stt.connected',{})
          HUD.stage('stt.final',{since_speech_end_ms:120})
          HUD.stage('llm.first_token',{since_speech_end_ms:420,provider:'gemini'})
          HUD.stage('tts.first_pcm',{elapsed_ms:85})
          HUD.measure('software_cut_ms',12)
          HUD.stage('retrieval.finished',{status:'miss'})
          return {provider:get('providerLive'),stt:get('sttLive'),llm:get('llmLive'),tts:get('ttsLive'),
            cut:get('softwareCutLive'),context:get('contextStatus'),retrieval:get('retrievalStatus'),input:get('inputLive')}
        }.toString()+')()')
        assert(r.provider==='STT connected'&&r.stt==='120 ms'&&r.llm==='420 ms'&&r.tts==='85 ms'&&
          r.cut==='12 ms'&&r.context==='Available'&&r.retrieval==='miss'&&r.input==='—',JSON.stringify(r))
      })
      await check('Stats control reveals the measured HUD',async()=>{
        const r=await evaluate('('+function(){
          const toggle=document.getElementById('hudToggle')
          toggle.click()
          const visible=!!document.getElementById('ttfaP50').getClientRects().length
          const expanded=toggle.getAttribute('aria-expanded')
          toggle.click()
          return {visible,expanded,closed:toggle.getAttribute('aria-expanded')}
        }.toString()+')()')
        assert(r.visible&&r.expanded==='true'&&r.closed==='false',JSON.stringify(r))
      })
      if(local){
        await check('synthetic local transcript scroll and Devanagari preservation',async()=>{
          const r=await evaluate('('+function(){
            const s={terms:[],start:null}
            const log=document.getElementById('log')
            const hi='हिन्दी में Dijkstra समझाइए।',mr='मराठीत eigenvalue समजावून सांगा।'
            for(let i=0;i<45;i++)logLine(s,'QA fixture',i%2?hi:mr)
            log.scrollTop=0
            log.dispatchEvent(new Event('scroll'))
            const before=log.scrollHeight>log.clientHeight&&!document.getElementById('latest').hidden
            document.getElementById('latest').click()
            return {hi:log.textContent.includes(hi),mr:log.textContent.includes(mr),before,
              atEnd:log.scrollHeight-log.scrollTop-log.clientHeight<45}
          }.toString()+')()')
          assert(r.hi&&r.mr&&r.before&&r.atEnd,JSON.stringify(r))
          return 'synthetic UI only; actual font/glyph rendering manual'
        })
        await check('synthetic visual receipt and paused state',async()=>{
          const r=await evaluate('('+function(){
            const d={kind:'visual',session:'qa-fixture',turn:1,clause:1,scene:{type:'array',title:'QA binary search',values:[1,3,5,7,9],target:7,low:0,high:4}}
            Visuals.reset(d.session,d.turn)
            const queued=Visuals.queueScene(d)
            const started=Visuals.onPlaybackStart(d,null) // no fake audible timestamp
            const drawn=document.getElementById('card').dataset.scene==='true'
            Visuals.onPlaybackCut(d)
            return {queued,started,drawn,paused:!document.getElementById('paused').hidden,lateRejected:!Visuals.queueScene(d)}
          }.toString()+')()')
          assert(Object.values(r).every(Boolean),JSON.stringify(r))
        })
        await overflow('populated UI horizontal overflow')
      }else record('synthetic UI fixture','skip','not injected into running app')
      await check('no unexpected browser errors',()=>assert.deepEqual([...new Set(errors)],[]))
    }
    if(local){
      phase='offline connection fixture'
      await check('displayed code preserves blank lines, indentation and Copy',async()=>{
        const r=await evaluate('('+function(){
          const lines=['def binary_search(a, target):','','    return -1']
          Visuals.reset('code-fixture',1)
          const d={kind:'visual',session:'code-fixture',turn:1,clause:1,
            scene:{type:'code',title:'Python binary search',lines,line:3}}
          const queued=Visuals.queueScene(d)
          Visuals.onPlaybackStart(d,null)
          const rows=el('card').querySelectorAll('.code code > div')
          return {queued,blank:rows[1]?.textContent==='',indent:rows[2]?.textContent==='    return -1',
                  highlight:rows[2]?.classList.contains('active'),copy:el('card').querySelector('.codeTop button')?.textContent==='Copy'}
        }.toString()+')()')
        assert(Object.values(r).every(Boolean),JSON.stringify(r))
      })
      await check('redacted export preserves failure codes without private messages',async()=>{
        const r=await evaluate('('+function(){
          const original=download;let exported
          try{
            download=(_name,text)=>{exported=JSON.parse(text)}
            HUD.record('error',{code:'provider_timeout',stage:'tts',status:429,reason:'provider_failure',error_type:'ReadTimeout',
                                text:'private transcript',api_key:'private credential'})
            el('save').click()
          }finally{download=original}
          const row=exported.log.findLast(x=>x.event==='error' && x.code==='provider_timeout')
          return !!row && row.stage==='tts' && row.status===429 && row.reason==='provider_failure' && row.error_type==='ReadTimeout' &&
                 !JSON.stringify(exported).includes('private')
        }.toString()+')()')
        assert(r,'diagnostic lost or private content exported')
      })
      await check('render timing and per-call session export',async()=>{
        const r=await evaluate('('+function(){
          const original=download
          let data
          try {
            download=(_,text)=>{data=JSON.parse(text)}
            HUD.reset('fixture',false)
            HUD.begin(1)
            HUD.question('private question')
            HUD.speechEnd({currentTime:1},{frame:16000})
            HUD.first({baseLatency:.01,outputLatency:.03},{frame:17600})
            HUD.stage('stt.final',{since_speech_end_ms:42})
            const call={provider:'fixture',model:'test',status:'ok',usage:{input_tokens:8,output_tokens:2,total_tokens:10}}
            const row={session_id:'fixture',turn_id:1,completion_status:'ok',route:'chat',
              attempts:[call,{...call,retry:true}]}
            HUD.ledger([row,row])
            HUD.begin(2)
            HUD.ledger([{...row,turn_id:2,local_bypass:true,attempts:[]}])
            el('save').click()
            const [first,second]=data.usage.questions
            const ok=first.render_ms===100 && first.output_estimate_ms===140 && first.stt_final_ms===42 &&
              data.usage.totals.total_tokens===20 && first.calls.length===2 && first.calls[1].retry &&
              second.tokens.total_tokens===0 && !JSON.stringify(data).includes('private question')
            HUD.begin(3)
            HUD.ledger([{...row,turn_id:3,attempts:[{...call,usage:{input_tokens:3}}]}])
            el('save').click()
            const partial=data.usage.totals.total_tokens===null && data.usage.totals.input_tokens===19
            HUD.reset('new',false)
            HUD.ledger([row])
            el('save').click()
            return ok && partial && data.usage.questions.length===0
          } finally { download=original }
        }.toString()+')()')
        assert(r,'incorrect latency, duplicate counts, unknown totals or session leak')
      })
      await check('speaker updates, mute state and failure announcements',async()=>{
        const r=await evaluate('('+function(){
          const s={terms:[],start:null},track={enabled:true}
          const article=logLine(s,'You','partial','partial')
          logLine(s,'You','final','',article)
          const student=article.dataset.speaker==='student' && article.className===''
          const tutor=logLine(s,'Aaroh (completed)','done').dataset.speaker==='tutor'
          current={stream:{getAudioTracks:()=>[track]}}
          el('mute').click()
          const muted=!track.enabled && el('mute').getAttribute('aria-pressed')==='true'
          el('mute').click()
          const unmuted=track.enabled && el('mute').getAttribute('aria-pressed')==='false'
          current=null
          show('activity','Connection failed')
          const announced=el('activity').getAttribute('role')==='status' && el('activity').getAttribute('aria-live')==='polite'
          return {student,tutor,muted,unmuted,announced}
        }.toString()+')()')
        assert(Object.values(r).every(Boolean),JSON.stringify(r))
      })
      await check('vocabulary confirmations require correlated provider evidence',async()=>{
        const r=await evaluate('('+function(){
          const topic=document.getElementById('topic').textContent
          const s={ready:true,strict:true,id:'qa-session',turn:1,terms:['old'],pending:{revision:2,terms:['flux'],topic},termsConfirmed:true}
          const ack={kind:'ack',session:s.id,revision:2,terms:['flux']}
          for(const packet of [{kind:'ack',session:s.id},{...ack,revision:1},{...ack,session:'wrong'},
            {...ack,terms:['different']},{...ack,revision:true}])receive(s,packet)
          const rejected=s.terms[0]==='old' && s.pending?.revision===2
          receive(s,ack)
          const accepted=s.terms[0]==='flux' && s.pending===null
          s.pending={revision:3,terms:['new'],topic}
          receive(s,{kind:'error',session:s.id,revision:2,code:'terms_rejected'})
          const staleFailureIgnored=s.pending?.revision===3
          receive(s,{kind:'error',session:s.id,code:'provider_timeout'})
          const unrelatedIgnored=s.pending?.revision===3
          receive(s,{kind:'error',session:s.id,revision:3,code:'terms_rejected'})
          return {rejected,accepted,staleFailureIgnored,unrelatedIgnored,preserved:s.terms[0]==='flux' && s.pending===null}
        }.toString()+')()')
        assert(Object.values(r).every(Boolean),JSON.stringify(r))
      })
      await cdp.send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false})
      await cdp.send('Page.navigate',{url})
      await poll(()=>evaluate('document.readyState==="complete"'))
      await check('session start, rejected local WebSocket and end recovery',async()=>{
        // Fake browser media only; this server rejects all upgrades and cannot
        // send audio to a provider. Expected upgrade errors are not counted as
        // unexpected idle-console errors from the viewport checks.
        await evaluate('document.getElementById("go").focus()')
        await press('Enter','Enter',13)
        await poll(()=>evaluate('/Reconnecting|Failed/.test(document.getElementById("status").textContent)'),12000)
        assert(await evaluate('!document.getElementById("stop").hidden && document.getElementById("mode").disabled'),
          'connection error lacks usable end control or enables modes')
        await evaluate('document.getElementById("stop").click()')
        await poll(()=>evaluate('document.getElementById("status").textContent==="Offline" && !document.getElementById("go").hidden'))
        return 'fake microphone and rejected local socket; no real provider'
      })
    }else record('offline connection fixture','skip','not run against live app')
    phase='browser manual'
    record('actual 200% browser zoom, glyph appearance, printed page layout','unverified','720x450 is a reflow proxy only')
    record('active voice, error/reconnect, viva, teach-back and calibrated latency','unverified','use integrated mock/backend tests and live consented checklist')
  }catch(e){record('browser harness','fail',String(e.message||e))}
  finally{
    if(cdp)cdp.close()
    if(child){child.kill();await Promise.race([exit,sleep(1500)])}
    if(local)await new Promise(resolve=>local.server.close(resolve))
    try{fs.rmSync(profile,{recursive:true,force:true})}catch{}
  }
}
async function main(){
  const opts=flags()
  await staticChecks()
  if(opts.staticOnly)record('all browser-only checks','skip','explicit --static-only')
  else {phase='browser startup';await browserChecks(opts)}
  const counts=Object.fromEntries(['pass','fail','skip','unverified'].map(s=>[s,results.filter(r=>r.status===s).length]))
  console.log('QA summary: '+JSON.stringify(counts))
  process.exitCode=counts.fail?1:(!opts.staticOnly&&counts.skip?2:0)
}
main().catch(e=>{console.error(e);process.exitCode=1})
