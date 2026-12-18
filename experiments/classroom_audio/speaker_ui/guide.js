'use strict'
const el=id=>document.getElementById(id)
const near='Stay about 30 cm from the microphone. Speak naturally.'
// condition, prompt, setup, seconds of preparation, seconds of captured audio
const solo=[
 ['enroll','Today we will explore how electricity travels through a wire.',near,4,4],
 ['enroll','A small lamp lights up when the circuit is complete.',near,3,4],
 ['enroll','Changing the resistance changes the current in this circuit.',near,3,4],
 ['near','Can you show me a simple example of a battery and a bulb?',near,3,4],
 ['stop','Stop','Say the command once at normal volume.',2,1.5],
 ['ruko','रुको','Say the command once at normal volume.',2,1.5],
 ['thamba','थांबा','Say the command once at normal volume.',2,1.5],
 ['far','Why does the wire heat up when current flows?','Move about 1 metre from the microphone.',7,4],
 ['noise','What happens if we add another lamp in a series circuit?',
  'Return to 30 cm. Turn on a fan or tap the desk softly while speaking.',7,4],
]
const paired=[
 ['other','Please explain how a resistor works in this circuit.',
  'Second adult only. Sit 30 cm from the mic. The enrolled speaker stays quiet.',8,4],
 ['background','We are discussing a class project about electricity.',
  'Second adult only. Move 2 metres away and speak conversationally. The enrolled speaker stays quiet.',7,4],
 ['overlap','How do we measure voltage across these two points?',
  'Speak together. The enrolled speaker reads this line. The other adult counts from one to ten.',8,4],
]
let live=null, report=null
const show=(phase,cue,instruction)=>{
 el('phase').textContent=phase
 el('cue').textContent=cue
 el('instruction').textContent=instruction
}
const round=n=>n==null?'—':Math.round(n)
function totals(){
 const used=report.checks.filter(c=>c.included)
 const count=(status,truth)=>used.filter(c=>c.status===status&&(!truth||c.trial.truth===truth)).length
 const accepted=count('target'),rejected=count('other')
 const abstained=used.length-accepted-rejected
 report.summary={used:used.length,accepted,rejected,abstained,insufficient:count('insufficient_speech'),
  false_accepts:count('target','other'),false_rejects:count('other','target'),
  far:null,frr:null,reason:'One enrolled voice. Too few participants for calibration.'}
 el('counts').textContent=accepted+' accepted · '+rejected+' rejected · '+abstained+' abstained (including '+
   report.summary.insufficient+' with insufficient speech)'
}
function display(item,score){
 const row=el('rows').insertRow(0)
 const use=row.insertCell()
 if(item.trial){
  const input=document.createElement('input')
  input.type='checkbox';input.checked=true
  input.setAttribute('aria-label','Include '+item.trial.condition)
  input.onchange=()=>{item.included=input.checked;totals()}
  use.append(input)
 }
 const decision=item.status==='insufficient_speech'?'Uncertain · insufficient speech':item.status
 for(const label of [item.trial?.condition??'Enroll',decision,score?.toFixed(3)??'—',
  round(item.collection_ms),round(item.active_s==null?null:item.active_s*1000),round(item.inference_ms),
  round(item.total_ms),item.cpu_rss_mib??'—',item.gpu_peak_mib??'—'])row.insertCell().textContent=label
 totals()
}
function gate(){
 el('start').disabled=!!live||!el('adult').checked||!el('consent').checked
}
function check(s){
 if(live!==s)throw Error('Session ended')
}
async function end(s,reason){
 if(!s||live!==s)return
 live=null
 s.cancel?.()
 s.stream?.getTracks().forEach(t=>t.stop())
 s.node?.port.postMessage(0)
 s.node?.disconnect()
 s.source?.disconnect()
 s.ctx?.close().catch(()=>{})
 el('delete').disabled=el('skip').disabled=true
 el('progress').value=0
 for(const id of ['adult','consent','partner'])el(id).checked=false
 show('Microphone off',reason,'Deleting temporary enrollment…')
 let confirmed=false
 try {
  if(s.key)confirmed=(await fetch('/delete',{method:'POST',headers:{'X-Session':s.key},
   keepalive:true,signal:AbortSignal.timeout(4000)})).ok
 }catch{}finally{s.controller.abort()}
 report.completed=reason==='Guided check complete'
 report.cleanup=confirmed?'confirmed':'connection closed, server cleanup not independently confirmed'
 el('instruction').textContent=(confirmed?'Temporary enrollment deleted. ':'Connection closed. ')+
  (report.checks.length?'Review the checks below and export before restarting.':'Check your microphone and consent before retrying.')
 el('export').disabled=!report.enrollment.length
 el('optin').hidden=false
 gate()
}
async function connect(s){
 const response=await fetch('/start',{method:'POST',signal:s.controller.signal,headers:{
  'X-Adult':el('adult').checked?'yes':'no','X-Consent':el('consent').checked?'yes':'no',
  'X-Partner':report.paired?'yes':'no'}})
 if(!response.ok)throw Error('Cannot start. Close other speaker checks and retry.')
 const reader=response.body.pipeThrough(new TextDecoderStream()).getReader()
 let line=''
 while(!line.includes('\n')){
  const {done,value}=await reader.read()
  if(done)throw Error('Offline service disconnected')
  line+=value
 }
 check(s)
 const {key,...runtime}=JSON.parse(line)
 s.key=key
 report.runtime=runtime
 el('runtime').textContent=runtime.device+' · 16 kHz mono · '+runtime.sha.slice(0,7)
 // An interrupted stream revokes the session on both sides.
 ;(async()=>{
  try{while(!(await reader.read()).done){}}
  catch{}finally{end(s,'Offline service disconnected')}
 })()
}
function capture(s,seconds){
 return new Promise((resolve,reject)=>{
  const start=performance.now()
  const tick=setInterval(()=>{el('progress').value=(performance.now()-start)/(1000*seconds)},80)
  const timeout=setTimeout(()=>s.cancel(),(seconds+4)*1000)
  const clean=()=>{clearInterval(tick);clearTimeout(timeout);s.cancel=null;s.node.port.onmessage=null}
  s.cancel=()=>{clean();reject(Error('Microphone stalled or disconnected'))}
  s.node.port.onmessage=({data})=>{clean();resolve(data)}
  s.node.port.postMessage(seconds*16000)
 })
}
async function run(s){
 const plan=report.paired?solo.concat(paired):solo
 let seq=0,retries=0
 for(let i=0;i<plan.length;){
  const [kind,prompt,setup,prepare,seconds]=plan[i]
  const stage=kind==='enroll'?'Enrollment '+(i+1)+' / 3':'Check '+(i-2)+' / '+(plan.length-3)
  el('skip').disabled=kind==='enroll'
  s.skip=false
  for(let n=prepare;n>0&&!s.skip;n--){
   const tip=retries?'Please retry the same line. Speak clearly, alone and close to the microphone.':setup
   show(stage+' · Get ready in '+n,prompt,tip)
   el('progress').value=0
   await new Promise(resolve=>setTimeout(resolve,1000))
   check(s)
  }
  el('skip').disabled=true
  if(s.skip){report.skipped.push(kind);i++;continue}
  show(stage+' · Speak now',prompt,setup)
  const begin=performance.now()
  const clip=await capture(s,seconds)
  let data
  try{
   check(s)
   show(stage+' · Pause','Checking locally…','No need to speak.')
   const resp=await fetch('/sample',{method:'POST',body:clip,signal:s.controller.signal,
    headers:{'X-Session':s.key,'X-Condition':kind,'X-Seq':String(++seq),'Content-Type':'application/octet-stream'}})
   if(!resp.ok)throw Error('Capture rejected or expired. Check the microphone before retrying.')
   data=await resp.json()
  }finally{clip.fill(0)}
  check(s)
  const {similarity,...item}=data
  item.total_ms=performance.now()-begin
  if(kind==='enroll'){
   report.enrollment.push(item)
   display(item,null)
   if(item.status!=='accepted'){
    if(++retries>=3)throw Error('Enrollment stopped. Check for noise or inconsistent speech.')
    continue
   }
   retries=0
  }else{
   item.included=true
   report.checks.push(item)
   display(item,similarity)
  }
  i++
 }
 await end(s,'Guided check complete')
}
async function start(){
 if(el('start').disabled||live)return
 const s=live={controller:new AbortController()}
 report={kind:'ecapa_shadow',paired:el('partner').checked,calibrated:false,
  enrollment:[],checks:[],skipped:[],unavailable:el('partner').checked?[]:paired.map(p=>p[0])}
 el('rows').replaceChildren();totals()
 el('start').disabled=el('export').disabled=el('optin').hidden=true
 el('delete').disabled=false
 show('Starting','Allow the microphone in Chrome','Sit about 30 cm away and keep this tab visible.')
 try{
  s.ctx=new AudioContext({sampleRate:16000})
  await s.ctx.resume();check(s)
  if(s.ctx.sampleRate!==16000)throw Error('16 kHz capture unavailable')
  await s.ctx.audioWorklet.addModule('/capture.js');check(s)
  const stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,
   noiseSuppression:true,echoCancellation:true,autoGainControl:false}})
  if(live!==s){stream.getTracks().forEach(t=>t.stop());return}
  s.stream=stream
  const track=stream.getAudioTracks()[0]
  track.onended=()=>end(s,'Microphone disconnected')
  track.onmute=()=>end(s,'Microphone unavailable')
  const {sampleRate,channelCount,echoCancellation,noiseSuppression,autoGainControl}=track.getSettings()
  report.input={sampleRate,channelCount,echoCancellation,noiseSuppression,autoGainControl,contextRate:s.ctx.sampleRate}
  await connect(s);check(s)
  s.source=s.ctx.createMediaStreamSource(stream)
  s.node=new AudioWorkletNode(s.ctx,'speaker-clip',{channelCount:1,channelCountMode:'explicit',outputChannelCount:[1]})
  s.node.onprocessorerror=()=>end(s,'Microphone capture failed')
  s.source.connect(s.node).connect(s.ctx.destination)
  await run(s)
 }catch(e){await end(s,e.name==='Error'?e.message:'Could not run the microphone check. Check permissions and the local service.')}
}
el('adult').onchange=el('consent').onchange=gate
el('start').onclick=start
el('delete').onclick=()=>end(live,'Stopped')
el('skip').onclick=()=>{if(live)live.skip=true}
window.addEventListener('pagehide',()=>end(live,'Page closed'))
el('export').onclick=()=>{
 if(live||!report?.enrollment.length)return
 const blob=new Blob([JSON.stringify(report,null,2)],{type:'application/json'})
 const link=document.createElement('a')
 link.href=URL.createObjectURL(blob);link.download='aaroh-speaker-redacted.json';link.click()
 setTimeout(()=>URL.revokeObjectURL(link.href),1500)
}
gate()
