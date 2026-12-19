'use strict'
// Offline Chromium fixture: real production handlers, no microphone or provider.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const http = require('node:http')
const {spawn,spawnSync} = require('node:child_process')
const staticRoot = path.resolve(__dirname,'../../../static')
const chrome = process.argv[2] || process.env.CHROME_BIN || 'C:/Program Files/Google/Chrome/Application/chrome.exe'
const version = spawnSync(chrome,['--version'],{encoding:'utf8'})
assert.equal(version.status,0,'Chrome unavailable: '+chrome)
const outputs = fs.mkdtempSync(path.join(os.tmpdir(),'aaroh-classroom-view-'))
const profile = fs.mkdtempSync(path.join(os.tmpdir(),'aaroh-classroom-cdp-'))
const server = http.createServer((req,res)=>{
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
  let file
  try {
    const name=decodeURIComponent(new URL(req.url,'http://localhost').pathname)
    file=path.resolve(staticRoot,name==='/'?'index.html':'.'+name)
    if(!file.startsWith(staticRoot+path.sep)||!fs.statSync(file).isFile())throw Error()
  } catch {res.writeHead(404).end();return}
  res.setHeader('Content-Type',({'.html':'text/html','.css':'text/css','.js':'text/javascript'})[path.extname(file)]||'application/octet-stream')
  fs.createReadStream(file).pipe(res)
})
const sleep=ms=>new Promise(r=>setTimeout(r,ms))
async function until(fn,ms=10000) { const end=Date.now()+ms; do {const value=await fn(); if(value)return value;await sleep(40)}while(Date.now()<end);throw Error('Timed out') }
function connect(url) {
  return new Promise((resolve,reject)=>{
    const socket=new WebSocket(url), pending=new Map(), handlers=new Map();let seq=0
    socket.onopen=()=>resolve({
      send(method,params={}) {return new Promise((yes,no)=>{const id=++seq;pending.set(id,{yes,no});socket.send(JSON.stringify({id,method,params}))})},
      on(method,fn){handlers.set(method,fn)},
      close(){socket.close()}
    })
    socket.onmessage=event=>{const m=JSON.parse(event.data);if(m.id&&pending.has(m.id)){const p=pending.get(m.id);pending.delete(m.id);m.error?p.no(Error(m.error.message)):p.yes(m.result)}else if(m.method)handlers.get(m.method)?.(m.params)}
    socket.onerror=reject
  })
}
const fixture = `(() => {
  const sent=[],port=[]
  const track={enabled:true,readyState:'live',getSettings:()=>({}),stop(){}}
  const s={turn:4,terms:[],texts:new Map(),clauses:new Map(),reported:new Set(),windows:new Map(),
    ws:{readyState:1,send:d=>sent.push(d),close(){}},node:{connect(){},disconnect(){},port:{postMessage:d=>port.push(d)}},
    ctx:{state:'running',currentTime:0,sampleRate:24000,createGain:()=>({gain:{value:1},connect(){},disconnect(){}}),close(){this.state='closed'}},
    source:{connect(){}},stream:{getAudioTracks:()=>[track],getTracks:()=>[track]}}
  current=s; Notes.reset()
  receive(s,{kind:'ready',session:'fixture-session',features:{context_v1:true,modes:true,hints:true}})
  Visuals.reset(s.id,s.turn)
  sent.length=0
  el('go').hidden=true; el('stop').hidden=false
  const base={kind:'snapshot',session:s.id,turn:4,state:{session:s.id,turn:4,revision:11,
    context:{v:1,revision:3,active_id:'g1',language:'hi-IN',threads:[
      {id:'c1',label:'Circuit A',domain:'circuits'},
      {id:'c2',label:'Circuit B',domain:'circuits'},
      {id:'g1',label:'Graph A',domain:'graph'}],
      sources:[{source_id:'source1',source_label:'<script>unsafe</script>',source_url:'javascript:alert(1)'}]}}}
  receive(s,base)
  worklet(s,{kind:'classroom.state',session:s.id,v:1,seq:0,mode:'normal',held:false,status:'ready'})
  const after={...base,state:{...base.state,revision:12,completed:[{turn:4,clause:0,text:'Synthetic completed explanation'}]}}
  receive(s,after)
  const count=document.querySelectorAll('#log article').length
  document.getElementById('lang').value='mr-IN'
  document.getElementById('lang').onchange()
  const languageEvents=sent.map(x=>JSON.parse(x).event)
  receive(s,{...base,state:{...base.state,revision:13,context:{...base.state.context,language:'mr-IN'}}})
  receive(s,{...base,state:{...base.state,revision:10,context:{...base.state.context,revision:4,active_id:'c1'}}})
  document.getElementById('mute').hidden=false
  document.getElementById('terms').dispatchEvent(new KeyboardEvent('keydown',{altKey:true,code:'KeyM',bubbles:true}))
  const shortcutsIgnored=track.enabled
  document.getElementById('mute').hidden=false
  window.fixtureSession={s,port,sent,base}
  return {count,contextRevision:s.classContext.revision,active:s.classContext.active_id,
    panels:[!document.getElementById('classroom').hidden,!document.getElementById('classroomHold').hidden],
    sourceTag:document.querySelector('.classroom-source')?.tagName,sourceText:document.querySelector('.classroom-source')?.textContent,
    languageEvents,portMessages:port.length,shortcutsIgnored}
})()`
async function main() {
  let child,cdp
  try {
    await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
    const url='http://127.0.0.1:'+server.address().port+'/'
    child=spawn(chrome,['--headless=new','--remote-debugging-port=0','--remote-debugging-address=127.0.0.1',
      '--user-data-dir='+profile,'--no-first-run','--no-default-browser-check','--disable-background-networking','about:blank'],{stdio:'ignore'})
    const port=await until(()=>{const file=path.join(profile,'DevToolsActivePort');return fs.existsSync(file)&&fs.readFileSync(file,'utf8').split('\n')[0]})
    const target=await until(async()=>{const r=await fetch('http://127.0.0.1:'+port+'/json/list');return (await r.json()).find(t=>t.type==='page')})
    cdp=await connect(target.webSocketDebuggerUrl)
    const errors=[]
    cdp.on('Runtime.exceptionThrown',p=>errors.push(p.exceptionDetails.text))
    cdp.on('Network.responseReceived',p=>{if(p.response.status>=400&&!p.response.url.endsWith('/favicon.ico'))errors.push('HTTP '+p.response.status+' '+p.response.url)})
    cdp.on('Log.entryAdded',p=>{if(p.entry.level==='error'&&!p.entry.url?.endsWith('/favicon.ico'))errors.push(p.entry.text)})
    for(const method of ['Page','Runtime','Network','Log'])await cdp.send(method+'.enable')
    const evaluate=async expression=>{
      const r=await cdp.send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true})
      if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text)
      return r.result.value
    }
    console.log('Screenshots '+outputs)
    const verify = require('./verify')
    for(const [width,height] of [[1024,600],[1093,614],[1280,720],[1366,768],[1536,864],[1024,768],[768,1024],[390,844],[360,800],[320,640],[844,390],[1440,900]]) {
      errors.length=0
      await cdp.send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false})
      await cdp.send('Emulation.setEmulatedMedia',{media:'screen',features:[{name:'prefers-reduced-motion',value:'reduce'}]})
      await cdp.send('Page.navigate',{url:url+'?width='+width})
      await until(()=>evaluate('location.search === "?width='+width+'" && document.readyState === "complete" && typeof Classroom !== "undefined"'))
      async function checkFit(){
        if(width<1024)return
        const bounds=await evaluate(`(() => {
          const dock=document.querySelector('.session-dock').getBoundingClientRect()
          const panels=[...document.querySelectorAll('.workspace > :not([hidden])')]
          return {scroll:document.documentElement.scrollHeight,height:innerHeight,dock:dock.toJSON(),
            panels:panels.map(el=>({id:el.id,rect:el.getBoundingClientRect().toJSON()}))}
        })()`)
        assert.ok(bounds.scroll<=bounds.height && bounds.dock.bottom<=bounds.height+1 &&
          bounds.panels.every(({id,rect})=>rect.top>=0 && rect.height>=(id==='stage'?76:90) && rect.bottom<=bounds.dock.top+1),
          'workspace must fit above controls at '+width+'x'+height+' '+JSON.stringify(bounds))
      }
      await verify.initial(evaluate)
      await checkFit()
      const state=await evaluate(fixture)
      await checkFit()
      assert.deepEqual(state.panels,[true,true]);assert.equal(state.count,1)
      assert.equal(state.contextRevision,3);assert.equal(state.active,'g1')
      assert.equal(state.sourceTag,'SPAN');assert.equal(state.sourceText,'<script>unsafe</script>')
      assert.deepEqual(state.languageEvents,['language','snapshot'])
      assert.equal(state.shortcutsIgnored,true)
      const layout=await evaluate('({overflow:document.documentElement.scrollWidth>innerWidth,scroll:document.documentElement.scrollWidth,wide:[...document.querySelectorAll("*")].filter(x=>getComputedStyle(x).visibility!=="hidden"&&x.getBoundingClientRect().right>innerWidth+2).slice(0,8).map(x=>({tag:x.tagName,id:x.id,right:x.getBoundingClientRect().right})),lang:document.getElementById("classroomLanguageValue").textContent,buttons:[...document.querySelectorAll(".classroom-topic-action")].map(x=>x.textContent),hidden:getComputedStyle(document.getElementById("classroom")).display})')
      assert.equal(layout.overflow,false,'horizontal overflow at '+width+' '+JSON.stringify(layout))
      assert.match(layout.lang,/मराठी/);assert.equal(layout.buttons.length,2);assert.notEqual(layout.hidden,'none')
      assert.deepEqual(errors,[],'browser errors at '+width)
      const png=await cdp.send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false})
      const file=path.join(outputs,`classroom-${width}.png`);fs.writeFileSync(file,Buffer.from(png.data,'base64'))
      console.log('PASS '+width+'x'+height+' visible panel, snapshot ordering, safe source, no overflow: '+file)
      await verify.connected({evaluate,cdp,width,outputs})
      assert.deepEqual(errors,[],'connected browser errors at '+width)
    }
    console.log('Browser: '+version.stdout.trim())
  } finally {
    cdp?.close();if(child)child.kill();await new Promise(resolve=>server.close(resolve))
    try { fs.rmSync(profile,{recursive:true,force:true}) } catch {}
  }
}
main().catch(e=>{console.error(e);process.exitCode=1})
