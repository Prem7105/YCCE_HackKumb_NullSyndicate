const samples = [
  ['Even or odd','Divide the number by two. A remainder of zero means the number is even. Otherwise it is odd.',
    '@flow[Even or odd?;Divide by 2>Zero remainder?>Yes:Even;Zero remainder?>No:Odd]'],
  ['Binary search','Search a sorted range. If it is empty, stop. If the middle value matches, return its index. Otherwise keep only the half that could contain the target and repeat.',
    '@flow[Binary search;Sorted range>Empty?>Yes:Absent;Empty?>No:Mid matches?>Yes:Found;Mid matches?>No:Keep half>Empty?]'],
  ['Water cycle','Water evaporates from the ocean. Vapour condenses into clouds. Rain falls and rivers carry water back to the ocean.',
    '@graph[Water cycle;Ocean>Evaporation>Clouds>Rain>Rivers>Ocean]'],
  ['Machine learning','Supervised learning includes classification and regression. Unsupervised learning includes clustering. Reinforcement learning uses rewards.',
    '@map[Machine learning;ML>Supervised>Classification;Supervised>Regression;ML>Unsupervised>Clustering;ML>Reinforcement>Rewards]'],
  ['Photosynthesis','Plants use light, water and carbon dioxide in photosynthesis. They produce glucose and release oxygen.',
    '@graph[Photosynthesis;Sunlight>Leaf>Glucose;Water>Leaf>Oxygen;Carbon dioxide>Leaf]'],
  ['Computer network','A laptop and a phone send requests to a router. The router forwards them to a server and sends responses back to both devices.',
    '@graph[Computer network;Laptop>Router>Server>Router>Laptop;Phone>Router>Phone]'],
  ['Data structures','Arrays and linked lists are linear structures. Trees and graphs are non-linear.',
    '@map[Data structures;Structures>Linear>Arrays;Linear>Linked lists;Structures>Non-linear>Trees;Non-linear>Graphs]'],
  ['Process lifecycle','A new process becomes ready. The scheduler dispatches it to run. It may wait for I/O, return to ready, or finish.',
    '@graph[Process lifecycle;New>Ready>Dispatch:Running>Wait:Blocked>Resume:Ready;Running>Exit]'],
  ['Hindi · ऊर्जा','ऊर्जा के दो रूप हैं। गति के कारण गतिज ऊर्जा होती है और स्थिति के कारण स्थितिज ऊर्जा होती है।',
    '@map[ऊर्जा के रूप;ऊर्जा>गतिज ऊर्जा>गति;ऊर्जा>स्थितिज ऊर्जा>स्थिति]'],
  ['Marathi · जलचक्र','समुद्रातील पाण्याची वाफ होते. वाफेपासून ढग तयार होतात. पाऊस पडतो आणि नद्यांमधून पाणी पुन्हा समुद्रात जाते.',
    '@graph[जलचक्र;समुद्र>वाफ>ढग>पाऊस>नद्या>समुद्र]'],
  ['Code-mixed · Login','Password डालो। अगर सही है तो dashboard खुलेगा, वरना फिर से कोशिश करो।',
    '@flow[Login प्रक्रिया;Password डालो>सही है?>हाँ:Dashboard;सही है?>नहीं:फिर कोशिश>Password डालो]'],
  ['Simple fact · No diagram','A triangle has three sides.','']
]
const get = id => document.getElementById(id)
const set = (id,text) => { get(id).textContent = text }
const statusText = text => set('status',text)
const select = get('examples'), input = get('input'), card = get('card')
samples.forEach(([title],i) => select.add(new Option(title,i)))
let session = 1, turn = 0, phase, invalid
function empty() {
  set('title','Lesson preview')
  set('kind','Lesson')
  card.textContent = get('visual').checked ? 'Start simulated playback to see the lesson.' : 'Visuals are off.'
}
const sim = simulator((diagram,text) => {
  if (diagram) {
    set('title',diagram.title)
    set('kind',diagram.label)
    card.replaceChildren(LessonDiagrams.render(diagram))
  } else card.textContent = text
},empty,() => statusText('Paused'),reason => {
  invalid = true
  card.textContent = 'Diagram skipped ('+reason+'). The spoken explanation continues.'
})
const msg = kind => ({kind,session:'lab'+session,turn,clause:1})
function queue() {
  turn++
  phase = 'waiting'
  invalid = false
  sim.reset(msg().session,turn)
  const {speech,suffix} = splitResponse([samples[select.value][1], '|', input.value])
  set('spoken',speech)
  if (suffix) sim.receive({...msg('card'),text:suffix})
  statusText('Queued')
}
function start() {
  if (phase !== 'waiting') queue()
  phase = 'playing'
  sim.receive(msg('playback.start'))
  if (!input.value && get('visual').checked) {
    set('title','Spoken answer')
    card.textContent = 'This fact needs no diagram.'
  }
  statusText(invalid ? 'Skipped' : 'Playing')
}
function choose() {
  input.value = samples[select.value][2]
  queue()
  start()
}
select.onchange = choose
get('render').onclick = queue
get('invalid').onclick = () => { input.value = '@map[Broken;A>B>C>A]'; queue(); start() }
get('start').onclick = start
get('cut').onclick = () => {
  if (phase === 'waiting') sim.receive({...msg('speech_start'),turn:++turn})
  else sim.receive(msg('playback.cut'))
  phase = 'paused'
}
get('complete').onclick = () => {
  if (sim.receive(msg('playback.complete'))) { phase = 'done'; statusText('Completed') }
}
get('reset').onclick = () => {
  session++
  turn = 0
  sim.reset(msg().session)
  phase = 'idle'
  statusText('Ready')
  set('spoken','Choose an example or start playback.')
}
get('visual').onchange = e => { sim.enable(e.target.checked); phase = 'idle'; statusText('Ready') }
get('expand').onclick = () => document.fullscreenElement ? document.exitFullscreen() : get('lesson').requestFullscreen()
document.onfullscreenchange = () => set('expand',document.fullscreenElement ? 'Exit full view' : 'Full view')
choose()
