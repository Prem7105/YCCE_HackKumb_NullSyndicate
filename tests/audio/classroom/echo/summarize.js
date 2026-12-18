// Usage: node summarize.js baseline.json candidate.json ...
'use strict'
const fs=require('node:fs')
const assert=require('node:assert/strict')
const files=process.argv.slice(2)
assert(files.length>=2,'pass the baseline first, then at least one candidate')
const inputs=files.map(p=>JSON.parse(fs.readFileSync(p,'utf8').replace(/^\uFEFF/,'')))
const baseline=inputs[0].rows
const count=(a,p)=>a.filter(p).length
const cut=r=>r.control.cut!==null
const quantiles=values=>{
 const a=values.sort((x,y)=>x-y)
 return a.length?[.5,.95,.99,1].map(q=>a[Math.ceil(q*a.length)-1]):null
}
function summarize(rows){
 const ok=rows.filter(r=>r.accepted)
 const controls=count(rows,cut)
 const before=count(rows,r=>cut(baseline[r.i]))
 return {n:rows.length,controls,relativeReduction:before?(before-controls)/before:null,
  credited:ok.length,lost:count(rows,r=>baseline[r.i].accepted&&!r.accepted),
  gained:count(rows,r=>!baseline[r.i].accepted&&r.accepted),
  delayed:count(ok,r=>baseline[r.i].accepted&&r.target.hits[0].at>baseline[r.i].target.hits[0].at),
  internalMs:quantiles(ok.map(r=>r.target.hits[0].delay)),
  insertionMs:quantiles(ok.map(r=>(r.target.hits[0].at-r.onset)/16)),
  softwareMs:quantiles(ok.map(r=>r.target.hits[0].software).filter(Number.isFinite))}
}
for(const [i,{rows,background,frames,rate}] of inputs.entries()){
 assert.equal(rows.length,150)
 assert.equal(background.length,50)
 assert.equal(rate,16000)
 assert.equal(frames,24064)
 for(const [j,{control,target,accepted,...meta}] of rows.entries()){
  assert.equal(meta.i,j)
  for(const [k,v] of Object.entries(meta))assert.equal(v,baseline[j][k])
 }
 const trials=[...rows.flatMap(r=>[r.control,r.target]),...background]
 const sums={}
 for(const key of ['stale','fallbacks','gaps','dropped'])sums[key]=trials.reduce((n,r)=>n+r[key],0)
 const groups={}
 for(const field of ['split','type','db','gain']){
  for(const key of new Set(rows.map(r=>r[field])))groups[field+'='+key]=summarize(rows.filter(r=>r[field]===key))
 }
 console.log(JSON.stringify({file:files[i],...sums,seconds:trials.length*frames/rate,
  backgroundStarts:background.reduce((n,r)=>n+r.hits.length,0),all:summarize(rows),groups}))
}
