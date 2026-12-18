"""python bench.py mix | score results.json"""
import csv, json, wave, sys, re, math, unicodedata
from pathlib import Path
import numpy as np
suite=list(csv.DictReader(open('suite.tsv',encoding='utf8'),delimiter='\t'))
assert len(suite)==20 and len(set(t for q in suite for t in q['terms'].split(';')))==25
def read(path):
    with wave.open(str(path),'rb') as f:
        if (f.getnchannels(),f.getsampwidth(),f.getframerate())!=(1,2,16000):
            raise ValueError('Expected mono PCM16 at 16 kHz')
        x=np.frombuffer(f.readframes(f.getnframes()),dtype='<i2').astype(float)
        if len(x)==0 or np.std(x)<1: raise ValueError('Empty or silent input')
        return x-x.mean()
def mix():
    rng=np.random.default_rng(42)
    noise=read('noise.wav')
    Path('mixed').mkdir(exist_ok=True)
    for q in suite:
        name=q['id']+'.wav'
        x=read(Path('clean')/name)
        i=int(rng.integers(len(noise)))
        n=np.take(noise,np.arange(len(x))+i,mode='wrap')
        if not np.linalg.norm(n): raise ValueError('Silent noise segment')
        n*=np.linalg.norm(x)/(math.sqrt(10)*np.linalg.norm(n))
        y=x+n
        with wave.open('mixed/'+name,'wb') as f:
            f.setparams((1,2,16000,0,'NONE','NONE'))
            f.writeframes(np.rint(y*30000/max(abs(y))).astype('<i2').tobytes())
def norm(x):
    return ' '+' '.join(re.findall(r'\w+',unicodedata.normalize('NFKC',x).casefold()))+' '
def score(rows):
    if len(rows)!=20 or {r['id'] for r in rows}!={q['id'] for q in suite}: raise ValueError('Need all 20 unique IDs')
    index={r['id']:r for r in rows}
    for mode in ['off','on']:
        hits=0
        for q in suite:
            raw=index[q['id']][mode]
            for t in q['terms'].split(';'):
                hits+=int(norm(t) in norm(raw))
        print(mode,'recall',hits,'/25',hits*4,'%')
    times=[r['ttfa_ms'] for r in rows]
    cuts=[r['cut_ms'] for r in rows if r.get('cut_ms') is not None]
    if any(type(t) not in (int,float) or not math.isfinite(t) or t<0 for t in times+cuts):
        raise ValueError('Invalid or missing latency')
    a,b=np.percentile(times,[50,95],method='linear')
    print('TTFA p50/p95 ms',a,b,'pass',bool(a<900 and b<1500))
    if any(type(r['stale_frames']) is not int or r['stale_frames']<0 for r in rows):
        raise ValueError('Measure stale frames for every trial')
    stale=sum(r['stale_frames'] for r in rows)
    print('interruptions',len(cuts),'max ms',max(cuts,default=None),'stale frames',stale,
          'observed cutoff gate',bool(cuts and max(cuts)<300 and stale==0))
if __name__=='__main__':
    if sys.argv[1:]==['mix']: mix()
    elif sys.argv[1:]==['template']:
        print(json.dumps([dict(id=q['id'],off='',on='',ttfa_ms=None,cut_ms=None,stale_frames=None) for q in suite],indent=2))
    elif len(sys.argv)==3 and sys.argv[1]=='score': score(json.load(open(sys.argv[2],encoding='utf-8-sig')))
    else: raise SystemExit('Use mix, template or score results.json')
