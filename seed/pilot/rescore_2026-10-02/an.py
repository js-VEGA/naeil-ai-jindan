import json,csv,collections,itertools
import numpy as np
H=json.load(open('/home/claude/work24_poc/data/human_labels.json'))
R1={r['task_id']:r for r in csv.DictReader(open('/home/claude/work24_poc/data/llm_labels_claude_run1.csv',encoding='utf-8-sig'))}
rows={r['task_id']:r for r in csv.DictReader(open('/home/claude/work24_poc/data/pilot_tasks.csv',encoding='utf-8-sig'))}
ids=sorted(rows)
runs={i:{x['task_id']:x for x in json.load(open(f'out_run{i}.json'))} for i in range(1,7)}
runs[0]={t:{'label':R1[t]['label'],'role':R1[t]['role'],'confidence':R1[t]['confidence']} for t in ids}
def lab(r,t): return r[t]['label']
def exp(l): return None if l=='과업아님' else (0 if l=='E0' else 1)
def kappa(a,b,cats):
    n=len(a); po=sum(x==y for x,y in zip(a,b))/n
    pe=sum((a.count(c)/n)*(b.count(c)/n) for c in cats); return (po-pe)/(1-pe) if pe<1 else float('nan')
hum={t:H[t]['label'] for t in ids}
print('human dist',collections.Counter(hum.values()))
for i in range(0,7):
    print('run',i,collections.Counter(lab(runs[i],t) for t in ids))
# agreement with human
def vs_h(i):
    ts=[t for t in ids if lab(runs[i],t)!='과업아님']
    a=[hum[t] for t in ts]; b=[lab(runs[i],t) for t in ts]
    ab=[int(x!='E0') for x in a]; bb=[int(x!='E0') for x in b]
    return len(ts),np.mean([x==y for x,y in zip(ab,bb)]),kappa(ab,bb,[0,1]),np.mean([x==y for x,y in zip(a,b)]),kappa(a,b,['E0','E1','E2'])
for i in range(0,7):
    n,ag,k,ag3,k3=vs_h(i); print(f'run{i} vs human n={n} bin agree {ag:.3f} kappa {k:.2f} | 3class agree {ag3:.3f} kappa {k3:.2f}')
# stability: runs 1-3 (v0.2 named)
def pair(i,j,binary=True):
    ts=[t for t in ids if lab(runs[i],t)!='过业아님' and lab(runs[j],t)!='과업아님'] if False else [t for t in ids if lab(runs[i],t)!='과업아님' and lab(runs[j],t)!='과업아님']
    f=(lambda l:int(l!='E0')) if binary else (lambda l:l)
    a=[f(lab(runs[i],t)) for t in ts]; b=[f(lab(runs[j],t)) for t in ts]
    return np.mean([x==y for x,y in zip(a,b)]),kappa(a,b,[0,1] if binary else ['E0','E1','E2'])
for grp,name in [((1,2,3),'v0.2 named'),((0,5),'v0.1 named run1 vs run5'),((4,6),'masked v0.2 vs v0.1')]:
    for i,j in itertools.combinations(grp,2):
        print(name,i,j,'bin',pair(i,j),'3c',pair(i,j,False))
# all-3-same ratio for runs 1-3
def allsame(rs,binary):
    f=(lambda l:int(l!='E0')) if binary else (lambda l:l)
    ts=[t for t in ids if all(lab(runs[i],t)!='과업아님' for i in rs)]
    return np.mean([len({f(lab(runs[i],t)) for i in rs})==1 for t in ts]),len(ts)
print('runs1-3 all-same binary',allsame((1,2,3),True),'3class',allsame((1,2,3),False))
print('runs0,1,2,3 all-same binary',allsame((0,1,2,3),True),'3class',allsame((0,1,2,3),False))
# mode of runs 1-3 vs human
def mode(t,rs):
    c=collections.Counter(lab(runs[i],t) for i in rs); l,n=c.most_common(1)[0]
    return l if n>=2 else 'TIE'
for rs,name in [((1,2,3),'mode v0.2 x3'),((0,5,6),'v0.1 runs0,5,(6 masked) mode')]:
    ts=[t for t in ids if mode(t,rs) not in('과업아님',)]
    ties=[t for t in ts if mode(t,rs)=='TIE']; print(name,'ties',len(ties))
    ts2=[t for t in ts if mode(t,rs)!='TIE']
    a=[int(hum[t]!='E0') for t in ts2]; b=[int(mode(t,rs)!='E0') for t in ts2]
    print(name,'n',len(ts2),'bin agree',np.mean([x==y for x,y in zip(a,b)]),'kappa',kappa(a,b,[0,1]))
    a3=[hum[t] for t in ts2]; b3=[mode(t,rs) for t in ts2]
    print(name,'3c agree',np.mean([x==y for x,y in zip(a3,b3)]),'kappa',kappa(a3,b3,['E0','E1','E2']))
# masked vs named: change rate (run4 vs mode runs1-3), per job exposure ratio
def jobratio(getlab):
    d=collections.defaultdict(list)
    for t in ids:
        l=getlab(t)
        if l!='과업아님': d[rows[t]['job']].append(int(l!='E0'))
    return {j:np.mean(v) for j,v in d.items()}
named=jobratio(lambda t:mode(t,(1,2,3)) if mode(t,(1,2,3))!='TIE' else lab(runs[1],t))
masked=jobratio(lambda t:lab(runs[4],t))
humj=jobratio(lambda t:hum[t])
for j in sorted(named): print(f'{j:10s} named {named[j]:.2f} masked {masked[j]:.2f} human {humj[j]:.2f}')
from scipy.stats import spearmanr
js=sorted(named)
print('rho named-masked',spearmanr([named[j] for j in js],[masked[j] for j in js]))
print('mean diff masked-named',np.mean([masked[j]-named[j] for j in js]))
ch=[t for t in ids if lab(runs[4],t)!='과업아님' and mode(t,(1,2,3))!='TIE' and int(lab(runs[4],t)!='E0')!=int(mode(t,(1,2,3))!='E0')]
print('binary label changes masked vs named',len(ch),[ (rows[t]['job'],lab(runs[4],t),mode(t,(1,2,3))) for t in ch])

print('=== job-level')
base={}
for r in csv.DictReader(open('/home/claude/work24_poc/data/baseline_all.csv',encoding='utf-8-sig')):
    base[r['jobCd']]=float(r['baseline']) if r['baseline'] not in('','nan') else None
job2cd={}
for t in ids: job2cd[rows[t]['job']]=t.split('-')[0]
print({j:base.get(c) for j,c in job2cd.items()})
js=sorted(job2cd)
bl=[base.get(job2cd[j]) for j in js]
def rho(a,b):
    return spearmanr(a,b)[0]
hv=[humj[j] for j in js]
print('human vs baseline',rho(hv,bl))
for i in range(0,7):
    jr=jobratio(lambda t:lab(runs[i],t))
    v=[jr[j] for j in js]
    print('run',i,'LLM-human rho %.2f'%rho(v,hv),'LLM-baseline rho %.2f'%rho(v,bl))
# mode runs1-3
jr=jobratio(lambda t:mode(t,(1,2,3)) if mode(t,(1,2,3))!='TIE' else lab(runs[1],t))
v=[jr[j] for j in js]; print('mode123 LLM-human %.2f LLM-baseline %.2f'%(rho(v,hv),rho(v,bl)))
# v0.1 named vs masked
for a,b in[(5,6),(0,6),(1,4),(2,4),(3,4)]:
    print('pair',a,b,pair(a,b),pair(a,b,False))
# systematic disagreement: tasks where all of runs 1-3 differ from human binary
dis=[t for t in ids if all(lab(runs[i],t)!='과업아님' for i in (1,2,3)) and int(mode(t,(1,2,3))!='E0')!=int(hum[t]!='E0')]
print('systematic binary disagreements (mode123 vs human):',len(dis))
import collections as C
print(C.Counter(rows[t]['job'] for t in dis))
