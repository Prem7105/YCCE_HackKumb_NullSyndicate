import test from 'node:test'
import assert from 'node:assert/strict'
import {Stream} from '../../../../static/classroom-audio/rnnoise/stream.mjs'
import {Converter} from '../../../../static/classroom-audio/rnnoise/filter.mjs'

class Manual {
  sent=[]
  postMessage(d,transfer=[]) { this.sent.push(structuredClone(d,{transfer})) }
  terminate() { this.closed=true }
  reply(d) { this.onmessage({data:d}) }
  ready() { this.reply({...this.sent[0],kind:'ready'}) }
}
function fixture(options={}) {
  const received=[]
  const s=new Stream((x,m)=>received.push({x:x.slice(),enhanced:!!m}),
    {factory:()=>new Manual(),...options})
  async function ready(session='first') {
    const pending=s.start(session)
    s.worker.ready()
    assert.equal(await pending,true)
    return s.worker
  }
  return {s,ready,received}
}
const wave=n=>Float32Array.from({length:n},(_,i)=>Math.sin(.12*i))
const joined=received=>Float32Array.from(received.flatMap(v=>Array.from(v.x)))

test('off by default, initialization timeout, raw fallback and recovery',async()=>{
  const {s,received,ready}=fixture({initMs:15})
  s.push(wave(128))
  assert.equal(await s.start('timeout'),false)
  assert.match(s.state,/init timeout/)
  s.push(wave(128))
  assert.equal(received.length,2)
  assert(received.every(r=>!r.enhanced))
  await ready()
  s.stop()
})

test('128 sample blocks preserve order across 160 sample boundaries and transfers',async()=>{
  const {s,ready,received}=fixture()
  const w=await ready(),x=wave(640)
  for (let i=0;i<x.length;i+=128) s.push(x.subarray(i,i+128))
  assert.equal(w.sent.length,2)
  for (let i=1;i<=4;i++) {
    assert.equal(w.sent[i].sequence,i-1)
    w.reply(w.sent[i])
  }
  assert.deepEqual(joined(received),x)
  assert.equal(s.queue.length,0)
  s.stop()
})

test('session, sequence, old worker and epoch isolation after partial and busy reset',async()=>{
  const {s,ready,received}=fixture()
  const old=await ready()
  s.push(wave(288))
  const w=await ready('other')
  assert(old.closed)
  s.push(new Float32Array(160))
  old.reply(old.sent[1])
  const next=w.sent[1]
  w.reply({...next,session:'first'})
  w.reply({...next,epoch:next.epoch-1})
  w.reply({...next,sequence:7})
  assert.equal(s.stale,4)
  assert.equal(received.length,0)
  w.reply(next)
  assert.deepEqual(joined(received),new Float32Array(160))
  s.stop()
})

test('queue overflow retains raw timing, never sends a second outstanding frame',async()=>{
  const {s,ready,received}=fixture()
  const w=await ready(),x=wave(160*9+97)
  s.push(x)
  assert.equal(s.peak,8)
  assert.equal(w.sent.length,2)
  assert(w.closed)
  assert.equal(s.dropped,9)
  assert.match(s.state,/overflow/)
  assert.deepEqual(joined(received),x)
  s.stop()
})

test('processing deadline returns pending raw frames and partial tail once',async()=>{
  const {s,ready,received}=fixture({frameMs:15})
  const w=await ready(),x=wave(600)
  s.push(x)
  await new Promise(resolve=>setTimeout(resolve,40))
  assert.match(s.state,/frame timeout/)
  w.reply(w.sent[1])
  assert.deepEqual(joined(received),x)
  s.stop()
})

test('3 ms round trip delay, continuity, passband gain and stopband rejection',()=>{
  const filter=new Converter(),x=wave(1600),mid=new Float32Array(480),out=x.slice()
  const high=new Float32Array(480),alias=new Float32Array(160),down=new Converter()
  for (let i=0;i<x.length;i+=160) {
    filter.up(x.subarray(i,i+160),mid)
    filter.down(mid,out.subarray(i,i+160))
    for (let k=0;k<480;k++) high[k]=Math.sin(2*Math.PI*k*10500/48000)
    down.down(high,alias)
  }
  assert(out.every((v,i)=>i<128 || Math.abs(v-x[i-48])<.0002))
  assert(alias.every(v=>Math.abs(v)<.0001))
})
