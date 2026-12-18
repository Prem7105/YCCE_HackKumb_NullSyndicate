const el=id=>document.getElementById(id), show=(id,v)=>el(id).textContent=v
const samples=[]
let ctx,stream,node,ws,turn=0,end,first,card='',log=[]
const record=d=>log.push({...d,ms:performance.now()})
function closeSession(){
 stream?.getTracks().forEach(t=>t.stop());node?.disconnect();ws?.close()
 if(ctx&&ctx.state!=='closed')ctx.close()
 el('play').disabled=true;el('apply').disabled=true;show('vad','Offline')
}
el('stop').onclick=()=>{closeSession();show('status','Stopped · reload to restart')}
el('save').onclick=()=>{
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(log,null,2)]))
 a.download='session.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
}
const send=d=>ws.send(JSON.stringify(d))
el('go').onclick=async()=>{
 el('go').disabled=true
 try{
  ctx=new AudioContext({sampleRate:16000,latencyHint:'interactive'});await ctx.resume()
  if(ctx.sampleRate!==16000)throw Error('16 kHz unavailable')
  await ctx.audioWorklet.addModule('audio.js')
  const replay=!!el("clip").files.length
  if(!replay)stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:false,channelCount:1}})
  node=new AudioWorkletNode(ctx,'duplex',{outputChannelCount:[1]})
  const source=replay?ctx.createGain():ctx.createMediaStreamSource(stream)
  if(replay){
   const silent=ctx.createConstantSource();silent.offset.value=0;silent.connect(source);silent.start()
   el('play').onclick=async()=>{
    const file=el('clip').files[0];if(!file)return
    const clip=ctx.createBufferSource()
    clip.buffer=await ctx.decodeAudioData(await file.arrayBuffer());clip.connect(source)
    record({file:file.name});clip.start()
   }
  }else el('clip').disabled=true
  show('status','Connecting…')
  ws=new WebSocket('ws://'+location.host+'/voice')
  ws.onclose=()=>{closeSession();show('status',el('status').textContent+' · closed, reload')}
  el('threshold').oninput=()=>node.port.postMessage({threshold:+el('threshold').value})
  el('threshold').oninput()
  el('apply').onclick=()=>{
   const terms=el('terms').value.split(',').map(s=>s.trim()).filter(Boolean)
   record({terms});send({event:'terms',terms});show('ack','Pending')
  }
  node.port.onmessage=({data:d})=>{
   if(ws.readyState!==1)return
   if(d.kind==='level'){el('meter').value=d.rms;return}
   if(d.kind==='mic'){ws.send(d.a.buffer);return}
   const sec=(d.frame+(d.offset||0))/16000, ts=ctx.getOutputTimestamp?.()
   const output=ts?.performanceTime?ts.performanceTime+1000*(sec-ts.contextTime):null
   record({...d,output})
   if(d.kind==='speech_start'){
    turn=d.turn;first=false;end=null;card='';show('card','');show('ttfa','—');show('vad','Speaking')
    if(d.cut){
     const ms=Math.round((ctx.baseLatency+(ctx.outputLatency||0))*1000)
     record({turn,cut_buffer_estimate_ms:ms});show('cut','~'+ms+' ms')
    }
    send({event:d.kind,turn})
   }else if(d.kind==='speech_end'){
    end=sec;show('vad','Listening');send({event:d.kind,turn})
   }else if(d.kind==='first'&&turn===d.turn&&end!==null){
    const ms=Math.round(1000*(sec-end+ctx.baseLatency+(ctx.outputLatency||0)))
    samples.push(ms);if(samples.length>20)samples.shift()
    const sorted=samples.slice().sort((a,b)=>a-b)
    const quantile=p=>{
     const i=p*(sorted.length-1),j=Math.floor(i)
     return Math.round(sorted[j]+(i-j)*(sorted[Math.ceil(i)]-sorted[j]))
    }
    show('summary','Recent replies · '+samples.length+' / 20 · estimated p50 '+quantile(.5)+' ms · p95 '+quantile(.95)+' ms')
    record({turn,ttfa_ms:ms});show('ttfa',ms+' ms');first=true;show('card',card)
   }
  }
  ws.onmessage=({data})=>{
   const d=JSON.parse(data)
   if(d.kind!=='pcm')record(d)
   if(d.turn!==undefined&&d.turn!==turn)return
   if(d.kind==='ready'){
    el('play').disabled=!replay;show('status',replay?'Benchmark · no microphone':'Connected');show('vad','Listening');el('apply').disabled=false
    el('lang').onchange=()=>send({event:'language',value:el('lang').value})
    el('lang').onchange();source.connect(node);node.connect(ctx.destination)
   }else if(d.kind==='error')show('status',d.text)
   else if(d.kind==='ack')show('ack','Applied')
   else if(d.kind.startsWith('transcript.')){
    show('words',d.text);show('stage',d.kind+' · '+(d.detected||'unknown'));show('language',d.lang)
   }else if(d.kind==='card'){card=d.text;if(first)show('card',card)}
   else if(d.kind==='pcm'){
    const bytes=Uint8Array.from(atob(d.audio),c=>c.charCodeAt(0))
    node.port.postMessage({turn,audio:new Int16Array(bytes.buffer)})
   }
  }
 }catch(e){show('status',e.message);closeSession()}
}
