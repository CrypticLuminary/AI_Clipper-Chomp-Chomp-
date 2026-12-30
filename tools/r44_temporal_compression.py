"""R44 label-blind descriptor partition; stdlib only."""
import argparse, json, hashlib, math, time
from pathlib import Path
from bisect import bisect_left
from tools.r17_candidate_pipeline import Evidence

ROOT=Path(__file__).resolve().parents[1]
R12=ROOT/'outputs/r12-fresh-20261230'
R17=ROOT/'outputs/r17-evidence'
OUT=ROOT/'outputs/r44-temporal-compression'
DOC=ROOT/'docs/r44-temporal-compression-prereg.md'
FIELDS=('raw_mae','raw_changed_fraction','histogram_distance')
FREEZE_HASH='5434ff2e1d9be2a15a557a2fc2e3686675491ec98d9cedf66e8b6daf29eb07db'
def read(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def digest(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def require(x,msg):
    if not x: raise ValueError(msg)
def dump(p,x):
    require(not p.exists(),f'refuse overwrite {p}')
    p.write_text(json.dumps(x,indent=2,allow_nan=False),encoding='utf-8')

def grid(duration):
    g=list(range(0,duration+1,1000))
    if g[-1]!=duration: g[-1]=duration
    return g

def vectors(index,g):
    n=len(g)-1; mass=[0]*n; sums=[[0.]*len(FIELDS) for _ in range(n)]
    rows=sorted((r for r in index['observations'] if r['modality']=='visual'),key=lambda r:r['start_ms'])
    prev=0
    for r in rows:
        a,b=r['start_ms'],r['end_ms']
        require(0<=a<b<=g[-1] and a>=prev,'overlapping/invalid visual interval')
        prev=b
        d=r['detail']
        require(d.get('source_clock')=='derivative_media_pts','visual time provenance')
        require(abs(d['from_source_ms']-a)<=1 and abs(d['to_source_ms']-b)<=1,'visual PTS mismatch')
        x=[d[k] for k in FIELDS]
        require(all(isinstance(v,(int,float)) and math.isfinite(v) and v>=0 for v in x),'nonfinite descriptor')
        for j in range(max(0,bisect_left(g,a)-1),min(n,bisect_left(g,b)+1)):
            w=max(0,min(b,g[j+1])-max(a,g[j]))
            mass[j]+=w
            for k,v in enumerate(x): sums[j][k]+=w*v
    weights=[w if w>=.5*(g[j+1]-g[j]) else 0 for j,w in enumerate(mass)]
    require(sum(w>0 for w in weights)>=.95*n,'insufficient visual coverage')
    total=sum(weights)
    raw=[[v/mass[j] if mass[j] else 0. for v in row] for j,row in enumerate(sums)]
    mu=[sum(w*x[k] for w,x in zip(weights,raw))/total for k in range(len(FIELDS))]
    sd=[math.sqrt(sum(w*(x[k]-mu[k])**2 for w,x in zip(weights,raw))/total) for k in range(len(FIELDS))]
    vals=[[((x[k]-mu[k])/sd[k] if sd[k]>0 and w else 0.) for k in range(len(FIELDS))] for x,w in zip(raw,weights)]
    return vals,[w/1000 for w in weights],{'observed_bins':sum(w>0 for w in weights),'all_bins':n,'observed_ms':sum(mass),'weighted_ms':total,'mu':mu,'sd':sd,'feature_fields':FIELDS}

def solve(g,vals,w,K=60):
    n=len(w); prefixw=[0.]; prefixq=[0.]; prefixx=[[0.]*len(FIELDS)]
    for x,h in zip(vals,w):
        prefixw.append(prefixw[-1]+h);prefixq.append(prefixq[-1]+h*sum(v*v for v in x))
        prefixx.append([a+h*b for a,b in zip(prefixx[-1],x)])
    def cost(a,b):
        h=prefixw[b]-prefixw[a]
        return max(0.,prefixq[b]-prefixq[a]-sum((x-y)**2 for x,y in zip(prefixx[b],prefixx[a]))/h) if h else 0.
    options={b:[(a,cost(a,b)) for a in range(max(0,b-9),b) if 3000<=g[b]-g[a]<=9000] for b in range(1,n+1)}
    dp=[math.inf]*(n+1);dp[0]=0.;back=[]
    for k in range(K):
        nd=[math.inf]*(n+1);pred=[-1]*(n+1)
        for b,opts in options.items():
            for a,c in opts:
                v=dp[a]+c
                if v<nd[b]:nd[b]=v;pred[b]=a
        dp=nd;back.append(pred)
    require(math.isfinite(dp[n]),'no feasible partition')
    ids=[n]
    for pred in reversed(back):ids.append(pred[ids[-1]])
    ids.reverse();require(ids[0]==0 and len(ids)==K+1,'DP reconstruction')
    uniform=[round(k*n/K) for k in range(K+1)]
    for arm in (ids,uniform):require(len(set(arm))==K+1 and all(3000<=g[b]-g[a]<=9000 for a,b in zip(arm,arm[1:])),'segment budget')
    return [g[i] for i in uniform],[g[i] for i in ids],{'uniform':sum(cost(a,b) for a,b in zip(uniform,uniform[1:])),'linear_kernel_dp':dp[n]}

def menu(edges):
    return sorted({(a,b) for j,a in enumerate(edges) if a is not None for b in edges[j+1:] if b is not None and 6000<=b-a<=45000})
def snap(edges,t):
    i=bisect_left(edges,t);near=edges[max(0,i-1):i+1]
    if not near:return None
    v=min(near,key=lambda x:(abs(x-t),x))
    return v if abs(v-t)<=1000 else None
def thin(rows,n):
    require(0<=n<=len(rows),'invalid match')
    return [rows[(2*j+1)*len(rows)//(2*n)] for j in range(n)] if n else []

def run():
    t0=time.perf_counter()
    require(not OUT.exists(),'output already exists')
    mf=R12/'exploratory-freeze/nomination-manifest.json';require(digest(mf)==FREEZE_HASH,'R12 freeze hash')
    stock={r['key']:r for r in read(mf)['sources']}
    f=R17/'candidate-freeze.json'; rows=read(f)['sources']
    require(set(stock)=={r['key'] for r in rows} and len(rows)==5,'source set mismatch')
    result={}
    for r in rows:
        key=r['key']; p=Path(r['index_path'])
        require(digest(p)==r['index_sha256'],'index digest mismatch')
        index=read(p);srow=stock[key];mp=Path(srow['metadata_path'])
        require(digest(mp)==srow['metadata_sha256'],'source metadata hash')
        src=read(mp)['source'];require(index['source_id']==src['source_id'] and index['duration_ms']==src['duration_ms'] and index['source_sha256']==src['source_id'].removeprefix('sha256:'),'source binding')
        for lane,receipt in index['lanes'].items():require(digest(R17/f'{key}-{lane}.json')==receipt['sha256'],'lane receipt hash')
        t=time.perf_counter();g=grid(index['duration_ms']);x,w,coverage=vectors(index,g)
        feature_s=time.perf_counter()-t;t=time.perf_counter()
        u,k,cost=solve(g,x,w); dp_s=time.perf_counter()-t;t=time.perf_counter()
        ev=Evidence(index); arms={}
        for name,bounds in [('uniform',u),('linear_kernel_dp',k)]:
            snapped=[snap(ev.edge_times,b) for b in bounds]
            arms[name]={'boundaries_ms':bounds,'snapped_ms':snapped,'raw':menu(bounds),'safe':menu(snapped)}
        for field in ('raw','safe'):
            cap=min(len(a[field]) for a in arms.values())
            for a in arms.values():a[field+'_matched']=thin(a[field],cap)
        result[key]={'source_id':src['source_id'],'duration_ms':index['duration_ms'],'index_sha256':digest(p),'metadata_sha256':digest(mp),'coverage':coverage,'partition_cost':cost,'timing_s':{'feature_aggregation':feature_s,'partition_dp':dp_s,'menu_generation':time.perf_counter()-t},'arms':arms}
        print(key,coverage['observed_bins'],cost,[(a,len(v['raw']),len(v['safe'])) for a,v in arms.items()],flush=True)
    OUT.mkdir()
    payload={'schema':'chomp-r44-partitions/1','prereg_sha256':digest(DOC),'producer_sha256':digest(__file__),'r17_freeze_sha256':digest(f),'r12_manifest_sha256':FREEZE_HASH,'timing_s':time.perf_counter()-t0,'sources':result}
    dump(OUT/'frozen-partitions.json',payload)
    print('freeze SHA256',digest(OUT/'frozen-partitions.json'))
if __name__=='__main__':run()

