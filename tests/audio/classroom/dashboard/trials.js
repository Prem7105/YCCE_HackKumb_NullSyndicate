// Only fixed labels, timings, codes and counts are retained. No free text or device IDs.
export const steps = [
 ['quiet','Silent room','silence','Hands-free. Begin, stay silent for 10 seconds, then finish. Watch for an unexpected start.'],
 ['fan','Fan noise','silence','Hands-free. Begin, run a fan near the desk for 10 seconds and finish.'],
 ['typing','Keyboard typing','silence','Hands-free. Type normally for 10 seconds without speaking. Avoid Space when the talk button has focus.'],
 ['clapping','Clapping','silence','Hands-free. Clap three times, pause between claps and finish after the room is quiet.'],
 ['conversation','Background conversation','other','Hands-free. With consent, have another person talk nearby while you remain silent.'],
 ['echo','Tutor speaker echo','silence','Hands-free. Begin to play the tutor on speakers. Stay silent until playback ends.'],
 ['hindi','Hindi interruption','target','Hands-free. After the tutor starts, say “रुकिए, फिर से समझाइए।” Pause until speech ends.','hi-IN'],
 ['marathi','Marathi interruption','target','Hands-free. Interrupt the tutor with “थांबा, पुन्हा समजावून सांगा.” Then pause.','mr-IN'],
 ['english','English interruption','target','Hands-free. Interrupt the tutor with “Wait, please explain that again.” Then pause.','en-IN'],
 ['short','Short command','target','Hands-free. Say “Stop” once while the tutor is speaking. Finish after the pause.','en-IN'],
 ['rapid','Two rapid interruptions','target','Hands-free. Interrupt once and pause. The tutor restarts after speech ends. Interrupt again and pause.'],
 ['closed','Other speaker · closed hold','other','Hold to talk. Keep the button released while another consenting person speaks. The tutor should continue.'],
 ['pressed','Student · pressed hold','target','Hold to talk. While the tutor plays, hold the talk button, say a sentence and release after you finish.'],
 ['release','Release while speaking','target','Hold to talk. Press, speak for a second and release mid-sentence. Finish speaking with the button up.'],
 ['reconnect','Microphone reconnection','unknown','Hold to talk. Begin, use Reconnect, then check the new session and closed acknowledgement. Finish without pressing.'],
 ['failure','Neural failure and recovery','unknown','Hold to talk with neural VAD ready. Begin, use Test failure, wait for fallback and press Retry neural. Finish once the model is ready.']
].map(([id,name,truth,text,lang='und'],index)=>({id,name,truth,text,lang,
 mode:index<11?'normal':'hold',tutor:index>=5 && index<=13,expected:id==='rapid'?2:1}))

const commands=[
 ['ruko','hi-IN','रुको'],['thamba','mr-IN','थांबा'],['stop','en-IN','Stop'],
 ['again','en-IN','Explain it again'],['samjhao','hi-IN','Hindi mein samjhao'],['sanga','mr-IN','मराठीत सांगा']
]
const condition=(id,extra={})=>({...steps.find(x=>x.id===id),...extra})
export const groups={
 echo:Array.from({length:5},()=>condition('echo')),
 commands:[...['normal','low'].flatMap(volume=>commands.map(([key,lang,command])=>
  condition('short',{id:key+'-'+volume,lang,command,volume}))),
  condition('rapid',{command:'Stop',lang:'en-IN',volume:'normal'})],
 room:[condition('quiet',{cue:'Stay quiet. Leave the fan off.'}),
  condition('typing',{cue:'Type normally without speaking. Use letter keys only.'}),
  condition('clapping',{id:'desk',cue:'Tap the desk several times without speaking.'}),
  condition('fan',{cue:'Leave the fan on. Do not speak.',setup:'Turn the fan on now.'})],
 people:[condition('conversation',{cue:'Let consenting adults talk in the background. Stay silent yourself.'}),
  condition('conversation',{id:'nearby',cue:'Ask the other adult to speak nearby. Stay silent yourself.'}),
  condition('closed',{cue:'Other adult speaks while tutor plays. Leave hold closed.'})],
 controls:[condition('release'),condition('echo',{id:'provider',truth:'unknown'}),
  condition('echo',{id:'recovery',truth:'unknown'}),condition('reconnect')]
}

export function assess(t,review) {
 const n=t.events.length
 const expected=t.truth==='target' ? t.expected : ['silence','other'].includes(t.truth) ? 0 : null
 t.invalid ||= review==='invalid' ? 'operator_excluded' : null
 t.review=review
 t.falseStarts=expected===null ? null : Math.max(0,n-expected)
 t.misses=expected===null ? null : Math.max(0,expected-n)
 // A tutor that cuts itself before the cue did not hear an intended command.
 // Only count prompted attempts. A turn may satisfy at most one prompt.
 if(t.cues){
  const prompts=new Map(t.cues.map(c=>[c.turn,c.frame]))
  let hits=0
  for(const e of t.events){
   const turn=e.turn-1
   const prompted=prompts.has(turn)&&e.candidateOnsetFrame>=prompts.get(turn)
   e.truth=prompted?'target':t.cues.length?'unknown':'silence'
   if(prompted){prompts.delete(turn);hits++}
  }
  t.prompted=t.cues.length
  t.falseStarts=n-hits
  t.misses=t.prompted-hits
  if(t.prompted<t.expected)t.incomplete=true
 }
 if (review==='false' && n) t.falseStarts=Math.max(1,t.falseStarts||0)
 if (review==='miss') t.misses=Math.max(1,t.misses||0)
 t.result=t.invalid ? 'Excluded' : t.falseStarts && t.misses ? 'False + missed' :
  t.falseStarts ? 'False start' : t.misses ? 'Missed' :
  expected===null ? 'Unscored' : t.tutor && expected>t.events.filter(e=>e.cut).length ?
  'No verified cut' : 'As expected'
 if(t.checks&&!t.invalid)t.result=Object.values(t.checks).every(Boolean)?'Checks passed':'Check failed'
 if(!t.invalid&&t.incomplete&&!t.falseStarts&&!t.misses)t.result='Incomplete'
}

export function rows(trials,build,run) {
 const result=[]
 for (const t of trials) {
  const total=Math.max(1,t.events.length+(t.misses||0))
  for (let i=0;i<total;i++) {
   const e=t.events[i]
   const cut=e?.cut
   const truth=e?.truth??t.truth
   result.push({v:1,sha:build.sha,run_id:run,trial_id:t.id+'-'+(i+1),
    condition:t.mode+'-'+t.condition,lang:t.lang,snr_db:null,truth,
    accepted:e ? true : t.truth==='unknown' ? null : false,source:'physical',
    detector:e?.detector ?? t.detector,sample_rate:16000,
    candidate_frame:e?.candidateOnsetFrame ?? null,accepted_frame:e?.acceptedOnsetFrame ?? null,
    first_silent_frame:cut ? e.firstSilentSample : null,
    stale_rendered_samples:cut?.stale ?? null,rejected_packets:i===0 ? t.rejected : 0,
    calibrated:false,physical_onset_ms:null,accepted_vad_ms:null,tutor_silence_ms:null,
    invalid_reason:t.invalid})
  }
 }
 return result
}
export function csv(trials,raw) {
 const events=new Map()
 const byId=new Map(trials.map(t=>[String(t.id),t]))
 for (const t of trials) t.events.forEach((e,i)=>events.set(t.id+'-'+(i+1),e))
 const records=raw.map(r=>{
  const e=events.get(r.trial_id)
  const t=byId.get(r.trial_id.split('-')[0])
  return {...r,review:t.review,trial_result:t.result,trial_false_starts:t.falseStarts,trial_misses:t.misses,
   trial_fallbacks:t.fallbacks.map(f=>f.reason).join('|'),inference_ms:e?.inferenceMs,worker_rtt_ms:e?.workerRoundTripMs,
   decision_frame:e?.decisionFrame,cut_frame:e?.cut?.frame,cut_offset:e?.cut?.offset,
   last_non_silent_sample:e?.lastNonSilentSample,probability:e?.probability,
   detection_ms:e?.detectionMs,software_cut_ms:e?.softwareMs,output_estimate_ms:e?.estimateMs}
 })
 const quote=v=>'"'+String(v??'').replaceAll('"','""')+'"'
 return [Object.keys(records[0]),...records.map(Object.values)].map(row=>row.map(quote).join(',')).join('\r\n')
}
export function summary(trials) {
 const valid=trials.filter(t=>!t.invalid)
 const times=valid.flatMap(t=>t.events)
 const metrics=['detectionMs','softwareMs','estimateMs'].map(key=>{
  const a=times.filter(e=>key==='detectionMs' || e.cut?.stale===0)
   .map(e=>e[key]).filter(Number.isFinite).sort((x,y)=>x-y)
  const n=a.length
  if (!n) return [0,null,null,null]
  return [n,(a[(n-1)>>1]+a[n>>1])/2,a[Math.ceil(.95*n)-1],a[n-1]]
 })
 const sum=key=>valid.reduce((n,t)=>n+(t[key]||0),0)
 return {metrics,valid:valid.length,falseStarts:sum('falseStarts'),misses:sum('misses')}
}
