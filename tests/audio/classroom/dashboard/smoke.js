// Adapted from tests/frontend/design_smoke.js. Isolated Chrome profile,
// muted output, fake devices only. No physical observations are exported.
const assert=require('node:assert/strict')
const {spawn}=require('node:child_process')
const fs=require('node:fs')
const os=require('node:os')
const path=require('node:path')
const {serve}=require('./server')
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))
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
        const timer=setTimeout(()=>{pending.delete(id);no(Error('CDP timeout: '+method))},30000)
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

async function exercise() {
 const $=id=>document.getElementById(id)
 const wait=async (fn,msg)=>{
  for (let i=0;i<120;i++) {
   if (fn()) return
   await new Promise(r=>setTimeout(r,50))
  }
  throw Error(msg+' / '+$('notice').textContent+' / '+$('gate').textContent+' / '+$('model').textContent)
 }
 const select=(id,v)=>{$(id).value=v;$(id).dispatchEvent(new Event('change'))}
 const key=down=>$('talk').dispatchEvent(new KeyboardEvent(down?'keydown':'keyup',{code:'Space',bubbles:true}))
 const closed=()=>$('gate').textContent==='Hold · closed'
 const model=()=>$('model').textContent==='Ready'
 const playing=()=>$('playing').textContent==='Playing'
 const speaking=()=>$('speaking').textContent==='Speech active'
 const streamContext=new AudioContext({sampleRate:16000})
 await streamContext.resume()
 const audio=await streamContext.decodeAudioData(await (await fetch('/tutor.wav')).arrayBuffer())
 // A generated speech source drives the browser's actual MediaStream input.
 navigator.mediaDevices.getUserMedia=async()=>{
  const dest=streamContext.createMediaStreamDestination()
  const source=streamContext.createBufferSource()
  source.buffer=audio
  source.loop=true
  source.connect(dest)
  source.start()
  dest.stream.getAudioTracks()[0].addEventListener('ended',()=>source.stop())
  return dest.stream
 }
 const files=[]
 const url=URL.createObjectURL.bind(URL)
 URL.createObjectURL=b=>{files.push(b);return url(b)}
 HTMLAnchorElement.prototype.click=function(){}
 $('power').click()
 await wait(()=>closed() && model() && !$('play').disabled,'startup')
 key(true)
 await wait(()=>speaking() && $('rtt').textContent!=='—','neural detection')
 key(false)
 await wait(()=>closed() && !speaking() && model(),'release')
 select('test','pressed')
 $('trial').click()
 await wait(playing,'tutor')
 key(true)
 await wait(()=>speaking() && $('cuts').textContent==='1','interrupt')
 key(false)
 await wait(()=>closed() && !$('trial').disabled && $('stale').textContent==='0','cut measurement')
 $('trial').click()
 await wait(()=>$('count').textContent==='1 saved','save')
 for (const id of ['json','detail','csv']) $(id).click()
 const [raw,detail,csv]=await Promise.all(files.map(b=>b.text()))
 const row=JSON.parse(raw)[0],t=JSON.parse(detail).trials[0]
 const event=t.events[0],fit=event.diagnostics
 if (!t.echoTrace?.length || t.echoTrace.length>64 || !event.previousPoll ||
     event.previousPoll.sessionIndex!==event.sessionIndex || !Number.isInteger(event.sessionIndex) ||
     !Number.isFinite(event.scoreDecisionAgeSamples) || !('residualEnergyFraction' in event) ||
     !('rejectedScores' in event.previousPoll)) throw Error('missing redacted echo trace '+JSON.stringify([t.echoTrace?.length,event.detector,event.sessionIndex,event.previousPoll?.sessionIndex,event.scoreDecisionAgeSamples,event.previousPoll?.rejectedScores]))
 if (fit.acceptance!=='neural-confirmed' || fit.probability!==event.probability ||
     !(event.probability>=fit.neuralOn) || !Number.isFinite(fit.micRms) ||
     !Number.isFinite(fit.outputRms) || !t.echo.polls || !event.neuralEvidenceEnd ||
     $('accepted').textContent!=='neural-confirmed') throw Error('missing decision diagnostics')
 if (row.v!==1 || row.source!=='synthetic' || row.calibrated!==false || row.accepted!==true ||
     row.stale_rendered_samples!==0 || !Number.isFinite(row.first_silent_frame) ||
     !Number.isFinite(t.events[0].decisionFrame) || !csv.includes('decision_frame') ||
     /deviceId|groupId|samples":\[|embedding|userAgent/.test(detail)) throw Error('report')
 $('play').click()
 await wait(playing,'replay')
 $('flush').click()
 await wait(()=>$('playing').textContent.includes('Flushed') && $('stale').textContent==='0','flush')
 select('test','failure')
 await wait(()=>!$('trial').disabled && model(),'failure trial')
 $('trial').click()
 $('fail').click()
 await wait(()=>!$('retry').disabled && $('fallback').textContent==='bridge_error','fallback')
 $('retry').click()
 await wait(model,'retry')
 $('trial').click()
 await wait(()=>$('count').textContent==='2 saved','save failure')
 for (const type of ['blur','visibilitychange','keyup']) {
  key(true)
  if (type==='keyup') key(false)
  else (type==='blur'?window:document).dispatchEvent(new Event(type))
  await wait(closed,'safety release '+type)
 }
 select('vad','adaptive')
 await wait(()=>$('effective').textContent==='Adaptive','adaptive')
 $('guard').click()
 select('mode','normal')
 await wait(()=>speaking() && $('gate').textContent.includes('Hands-free'),'hands-free')
 $('power').click()
 if ($('status').textContent!=='Mic off') throw Error('mic not stopped')
 select('mode','hold')
 select('vad','neural')
 $('power').click()
 await wait(()=>closed() && model(),'restart')
 $('reconnect').click()
 await wait(()=>closed() && model(),'reconnect')
 $('power').click()
 await streamContext.close()
 return {detector:row.detector,stale:row.stale_rendered_samples,cut:t.events[0].softwareMs,steps:$('test').length}
}
async function main() {
 const server=serve(0)
 await new Promise(r=>server.once('listening',r))
 const url='http://127.0.0.1:'+server.address().port+'/#echoTrace=1'
 const profile=fs.mkdtempSync(path.join(os.tmpdir(),'aaroh-lab-smoke-'))
 const child=spawn(process.env.CHROME_BIN||'C:/Program Files/Google/Chrome/Application/chrome.exe',
  ['--headless=new','--remote-debugging-port=0','--remote-debugging-address=127.0.0.1',
   '--user-data-dir='+profile,'--no-first-run','--disable-background-networking','--mute-audio',
   '--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',
   '--autoplay-policy=no-user-gesture-required','about:blank'],{stdio:'ignore',windowsHide:true})
 const exit=new Promise(resolve=>{child.once('exit',resolve);child.once('error',resolve)})
 let cdp
 try {
  const port=await poll(()=>fs.readFileSync(path.join(profile,'DevToolsActivePort'),'utf8').split('\n')[0],12000)
  const target=await poll(async()=> (await (await fetch('http://127.0.0.1:'+port+'/json/list')).json()).find(t=>t.type==='page'))
  cdp=await connectCDP(target.webSocketDebuggerUrl)
  const errors=[]
  cdp.on('Runtime.exceptionThrown',p=>errors.push(p.exceptionDetails.exception?.description||p.exceptionDetails.text))
  await cdp.send('Runtime.enable')
  const evaluate=async expression=>{
   const r=await cdp.send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true,userGesture:true})
   if(r.exceptionDetails) throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text)
   return r.result.value
  }
  await cdp.send('Page.navigate',{url})
  await poll(()=>evaluate('document.getElementById("build")?.textContent'))
  for (const width of [360,768,1366]) {
   await cdp.send('Emulation.setDeviceMetricsOverride',{width,height:950,deviceScaleFactor:1,mobile:false})
   assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'),'overflow '+width)
  }
  if (process.argv.includes('--view')) {
   const shot=await cdp.send('Page.captureScreenshot',{format:'jpeg',quality:75})
   console.log('PREVIEW '+shot.data)
  }
  // Chrome's fake capture device exercises the real permission and track path.
  await evaluate('document.getElementById("power").click()')
  const gate=state=>poll(()=>evaluate('document.getElementById("gate").textContent==='+JSON.stringify('Hold · '+state)))
  await gate('closed')
  const {x,y}=await evaluate('(()=>{const e=document.getElementById("talk");e.scrollIntoView({block:"center"});const r=e.getBoundingClientRect();return {x:r.x+15,y:r.y+15}})()')
  const mouse=type=>cdp.send('Input.dispatchMouseEvent',{type,x,y,button:'left',buttons:type==='mousePressed'?1:0,clickCount:1})
  await mouse('mousePressed')
  await gate('open')
  await mouse('mouseReleased')
  await gate('closed')
  await cdp.send('Emulation.setTouchEmulationEnabled',{enabled:true})
  for (const type of ['touchEnd','touchCancel']) {
   await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x,y}]})
   await gate('open')
   await cdp.send('Input.dispatchTouchEvent',{type,touchPoints:[]})
   await gate('closed')
  }
  await evaluate('document.getElementById("power").click()')
  console.log('PASS: real Chrome device API with fake device, pointer release and touch end/cancel')
  const result=await evaluate('('+exercise.toString()+')()')
  assert.deepEqual(errors,[])
  assert.equal(result.detector,'neural')
  assert.equal(result.steps,16)
  console.log('PASS: Chrome dashboard controls, speech, playback, flush, retry, reports and reconnect',result)
 } finally {
  cdp?.close()
  child.kill()
  server.closeAllConnections()
  server.close()
  await exit
  assert.equal(path.dirname(fs.realpathSync(profile)),fs.realpathSync(os.tmpdir()))
  fs.rmSync(profile,{recursive:true,force:true,maxRetries:8,retryDelay:150})
 }
}
main().catch(error=>{console.error(error);process.exitCode=1})
