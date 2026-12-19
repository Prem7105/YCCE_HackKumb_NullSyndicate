const assert=require('node:assert/strict'),events=[]
global.currentFrame=0
global.sampleRate=16000
global.AudioWorkletProcessor=class{constructor(){this.port={postMessage:d=>events.push(d)}}}
global.registerProcessor=(_,T)=>global.work=new T()
require('./static/audio.js')
function render(v){
 let out=new Float32Array(128)
 work.process([[new Float32Array(128).fill(v)]],[[out]])
 global.currentFrame+=128;return out
}
function block(v){return render(v)[0]}
function push(turn){work.port.onmessage({data:{turn,audio:new Int16Array(32000).fill(9000)}})}
for(let i=0;i<6;i++)block(.1)
for(let i=0;i<32;i++)block(0)
push(1);assert(block(0)>0)
for(let i=0;i<4;i++)block(.12)
assert.equal(block(.12),0)
push(1)
for(let i=0;i<35;i++)assert.equal(block(0),0)
push(1);assert.equal(block(0),0)
push(2);assert(block(0)>0)
assert.equal(events.filter(x=>x.kind==='first').length,2)
assert(events.some(x=>x.kind==='speech_start'&&x.cut))
console.log('PASS: interruption clears queued samples and rejects late packets')

// A separate session with distinguishable PCM samples for each reply.
global.work=new work.constructor()
global.currentFrame=0
events.length=0
const old=4096,next=-8192,latest=12288
function packet(turn,sample,length=128){
 work.port.onmessage({data:{turn,audio:new Int16Array(length).fill(sample)}})
}
function expectBlock(input,sample){
 const frame=currentFrame,output=render(input)
 for(let i=0;i<output.length;i++)
  assert.equal(output[i],sample/32768,`output at frame ${frame+i}`)
}
function endSpeech(){
 for(let i=0;i<30;i++)expectBlock(0,0)
 assert.equal(events.at(-1).kind,'speech_end')
}
function onset(turn,previousSample=0){
 for(let i=0;i<4;i++)expectBlock(.12,previousSample)
 const frame=currentFrame
 expectBlock(.12,0)
 const start=events.find(e=>e.frame===frame && e.kind==='speech_start')
 assert.equal(start?.turn,turn)
 assert.equal(start.cut,turn>1)
}
packet(0,old)
packet(1,old)
expectBlock(0,0)
onset(1)
endSpeech()

// Supersede turn 1 before its first PCM, then try both sides of speech_end.
onset(2)
packet(1,old)
packet(2,next)
endSpeech()
packet(1,old)
packet(3,latest)
expectBlock(0,0)

// Exactly half of the first chunk has played when onset discards both chunks.
packet(2,next,0)
packet(2,next,128*10)
packet(2,-6000)
expectBlock(0,next)
onset(3,next)
const preRoll=events.filter(e=>e.kind==='mic' && e.turn===3)
assert.deepEqual(preRoll.flatMap(e=>Array.from(e.a)),
                 [...Array(2*128).fill(0),...Array(5*128).fill(Math.round(.12*32767))])
packet(2,next)
endSpeech()
packet(2,next)
packet(3,latest)
expectBlock(0,latest)
expectBlock(0,0)
packet(3,latest)
expectBlock(0,latest)

// Interrupt during the next queue gap. Neither superseded turn can resume.
onset(4)
packet(3,latest)
endSpeech()
packet(2,next)
packet(3,latest)
packet(5,old)
expectBlock(0,0)
packet(4,0,17)
packet(4,-16000,111)
const resumed=render(0)
for(let i=0;i<resumed.length;i++)assert.equal(resumed[i],i<17?0:-16000/32768)
packet(4,-16000)
expectBlock(0,-16000)
assert.deepEqual(events.filter(e=>e.kind==='first').map(e=>[e.turn,e.offset]),
                 [[2,0],[3,0],[4,17]])
console.log('PASS: all samples, pre-roll and first events across consecutive interruptions')

// A typed question advances the same output turn without inventing a VAD event.
global.work=new work.constructor()
global.currentFrame=0
events.length=0
work.port.onmessage({data:{kind:'session.init',session:'typed',previousSession:null}})
work.port.onmessage({data:{kind:'text.turn',session:'typed',turn:1}})
work.port.onmessage({data:{kind:'pcm',session:'typed',turn:1,clause:0,audio:new Int16Array(128).fill(old)}})
expectBlock(0,old)
work.port.onmessage({data:{kind:'text.turn',session:'typed',turn:2}})
work.port.onmessage({data:{kind:'pcm',session:'typed',turn:1,clause:0,audio:new Int16Array(128).fill(old)}})
work.port.onmessage({data:{kind:'pcm',session:'typed',turn:2,clause:0,audio:new Int16Array(128).fill(next)}})
expectBlock(0,next)
assert.equal(events.filter(e=>e.kind==='speech_start').length,0)
assert(events.some(e=>e.kind==='playback.cut'&&e.turn===1))
console.log('PASS: typed turn cuts old audio and rejects stale PCM without speech events')
