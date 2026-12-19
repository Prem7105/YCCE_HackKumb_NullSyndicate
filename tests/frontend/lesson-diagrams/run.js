'use strict'
const assert = require('node:assert/strict')
const test = require('node:test')
global.LessonDiagrams = require('../../../static/lesson-diagrams.js')
const {parse,layout} = LessonDiagrams
const {simulator,splitResponse} = require('./adapter')
const graph = '@graph[Cycle;Ocean>Vapour>Clouds>Rain>Ocean;Rain>Rivers>Ocean]'
const flow = '@flow[Search;Start>Match?>Yes:Found;Match?>No:Retry>Start]'
const map = '@map[Animals;Animals>Birds>Owl;Animals>Fish]'

test('card grammar, shared destinations, tags and ordinary cards', () => {
  for (const text of ['plain','F = ma','A @ B','[[1,2],[3,4]]',null]) assert.equal(parse(text),null)
  const g = parse(graph)
  assert.deepEqual(g.parents[0],[3,4])
  assert.equal(g.edges.length,6)
  assert.equal(g.caption.includes('@'),false)
  assert.deepEqual(parse(flow).edges[1],{a:1,b:2,tag:'Yes'})
  assert.deepEqual(parse(flow).children[1],[2,3])
  assert.deepEqual(parse('@graph[M;Café>X>Y>Cafe\u0301]').nodes,['Café','X','Y'])
  for (const lang of ['हिंदी','मराठी','Login करो']) assert.equal(parse('@flow[T;A>'+lang+'>B]').nodes[1],lang)
})

test('malformed, truncated, oversized, unsafe and ambiguous cards fail closed', () => {
  const invalid = ['@','@diagram[X;A>B>C]','@flow[;A>B>C]','@flow[A;A>>B]','@map[X;A>B;C>B]',
    '@graph[Title]','@map[X;A>B>C>A]','@map[T;A>B>C;A>C]','@graph[A;A>B;C>D]',
    '@flow[X;A>B;C]','@flow[X;A>B>C;A>B]','@flow[X;A>B>C;C>C]','@graph[T;A>B>C>D>E>F>G>H>I]',
    '@graph[T;A>B>C>D>E>F>G>H>A;A>C;A>D;A>E]','@graph[T;A>B>C;C>no:]',
    '@flow[A;A>B>C]|@graph[X;A>B>C]','@graph[X;A>B>C]'.padEnd(181,' '),
    ...['<script>','<svg onload=alert(1)>','javascript:evil()','\ud800','A\u202e','A\n','A\x00','A\u200b',
      'A'.repeat(33),'#99','A:B:C','A|B'].map(v=>'@flow[T;A>'+v+'>C]')]
  for (let i=1; i<graph.length; i++) invalid.push(graph.slice(0,i))
  for (const raw of invalid) assert.throws(()=>parse(raw),Error,JSON.stringify(raw))
})

test('layouts are deterministic, bounded and distinct, with foldable branches and loop lanes', () => {
  const draw = (s,fold) => layout(parse(s),parse(s).nodes.map(()=>54),fold)
  assert.deepEqual(draw(graph),draw(graph))
  assert(draw(flow).routes.some(r=>r.outside))
  assert(draw(map).pos[0].x < draw(map).pos[1].x)
  assert.equal(draw(map,new Set([1])).pos[2],undefined)
  assert.equal(draw(graph).pos[0].y,draw(graph).pos[4].y)
  for (const s of [graph,map,flow,'@graph[G;A>B>C>D>E>F>G>H>A;A>E;B>G]']) {
    const {pos,w,h,routes} = draw(s)
    assert(routes.every(r=>!r.d.includes('NaN')))
    for (const p of pos) {
      assert(p.x >= p.w/2 && p.y >= p.h/2 && p.x+p.w/2<=w && p.y+p.h/2<=h)
      for (const q of pos) assert(p===q || Math.abs(p.x-q.x)>=p.w || Math.abs(p.y-q.y)>=p.h)
    }
  }
})

test('all split positions keep suffixes separate from spoken text', () => {
  const speech = 'Water returns as rain.'
  for (const raw of [graph,flow,map,graph.slice(0,-1),'@graph['+'A'.repeat(200)]) {
    const input = speech+'|'+raw
    for (let i=0; i<=input.length; i++) {
      assert.deepEqual(splitResponse([input.slice(0,i),input.slice(i)]),{speech,suffix:raw.slice(0,181)})
    }
  }
})

function fixture() {
  const seen = [], errors = []
  let frozen
  const sim = simulator((g,text)=>seen.push(text),()=>{seen.length=0},()=>{frozen=true},e=>errors.push(e))
  sim.reset('a',1)
  const send = (kind,opts) => sim.receive({kind,session:'a',turn:1,clause:1,text:graph,...opts})
  return {sim,seen,send,errors,frozen:()=>frozen}
}
test('before, during, complete, duplicate and stale receipts', () => {
  const {send,seen} = fixture()
  for (const opts of [{session:'b'},{turn:0},{clause:0},{clause:1.1},{turn:NaN}]) assert(!send('card',opts))
  assert(send('card'))
  assert(!send('card'))
  assert.equal(seen.length,0)
  assert(send('playback.start'))
  assert(!send('playback.start'))
  assert.equal(seen.length,1)
  assert(send('playback.complete'))
  assert(!send('card'))
  assert(send('playback.start',{clause:2}))
  assert(send('card',{clause:2,text:map}))
  assert(!send('card',{clause:2}))
  assert.equal(seen.length,2)
})
test('cut, provider failure, rapid speech and replacement session', () => {
  for (const reason of ['barge_in','provider_failure']) {
    const {sim,send,seen,frozen} = fixture()
    send('playback.start')
    send('card')
    assert(send('playback.cut',{reason}))
    assert(frozen() && seen.length===1)
    assert(!send('card',{clause:2}))
    for (const turn of [2,3,4]) assert(send('speech_start',{turn}))
    assert(!send('card',{turn:3}))
    sim.reset('b',1)
    assert.equal(seen.length,0)
    assert(!send('card'))
  }
})
test('invalid diagrams preserve previous view, disabled mode clears pending media', () => {
  const {sim,send,seen,errors} = fixture()
  send('playback.start')
  send('card')
  send('playback.start',{clause:2})
  assert(!send('card',{clause:2,text:'@map[bad'}))
  assert.equal(seen.length,1)
  assert.deepEqual(errors,['syntax'])
  send('card',{clause:3})
  sim.enable(false)
  assert(!send('card',{clause:2}))
  sim.enable(true)
  send('playback.start',{clause:3})
  assert.equal(seen.length,0)
})
