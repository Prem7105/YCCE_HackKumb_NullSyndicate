const assert=require('node:assert/strict'),events=[]
global.currentFrame=0
global.AudioWorkletProcessor=class{constructor(){this.port={postMessage:d=>events.push(d)}}}
global.registerProcessor=(_,T)=>global.work=new T()
require('./static/audio.js')
function block(v){
 let out=new Float32Array(128)
 work.process([[new Float32Array(128).fill(v)]],[[out]])
 global.currentFrame+=128;return out[0]
}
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
