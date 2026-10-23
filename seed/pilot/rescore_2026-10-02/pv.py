exec(open('an.py').read().split("print('=== job-level')")[0].split("print('human dist'")[0])
import numpy as np
from scipy.stats import spearmanr
base={}
for r in csv.DictReader(open('/home/claude/work24_poc/data/baseline_all.csv',encoding='utf-8-sig')):
    base[r['jobCd']]=float(r['baseline'])
job2cd={rows[t]['job']:t.split('-')[0] for t in ids}
js=sorted(job2cd)
def jr(getlab):
    d=collections.defaultdict(list)
    for t in ids:
        l=getlab(t)
        if l!='과업아님': d[rows[t]['job']].append(int(l!='E0'))
    return np.array([np.mean(d[j]) for j in js])
L=jr(lambda t:lab(runs[0],t)); Hh=jr(lambda t:hum[t]); B=np.array([base[job2cd[j]] for j in js])
rng=np.random.default_rng(0)
def perm(a,b,n=200000):
    r0=spearmanr(a,b)[0]; c1=c2=0
    # rank-based fast
    from scipy.stats import rankdata
    ra,rb=rankdata(a),rankdata(b)
    ra=(ra-ra.mean()); 
    cnt1=cnt2=0
    for _ in range(n):
        p=rng.permutation(len(rb)); r=np.corrcoef(ra,rb[p])[0,1]
        if r>=r0-1e-12: cnt1+=1
        if abs(r)>=abs(r0)-1e-12: cnt2+=1
    return r0,cnt1/n,cnt2/n
def boot(a,b,n=5000):
    out=[]
    for _ in range(n):
        i=rng.integers(0,len(a),len(a))
        if len(set(a[i]))<2 or len(set(b[i]))<2: continue
        out.append(spearmanr(a[i],b[i])[0])
    return np.percentile(out,[2.5,97.5])
for name,a,b in [('LLM-human',L,Hh),('human-baseline',Hh,B),('LLM-baseline',L,B)]:
    print(name,perm(a,b,50000),boot(a,b))
