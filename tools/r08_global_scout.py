"""R08 offline global motion compensation; execution requires --run."""
import argparse, hashlib, json, math, subprocess, sys
from pathlib import Path
from time import perf_counter
import numpy as np
import cv2
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from r02_boundary_graph_replay import hit, metrics

W,H,FPS=320,180,6

def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def remaining(deadline):
    n=deadline-perf_counter()
    if n<1:raise TimeoutError('R08 wall deadline reached')
    return n

def gray(source,duration,deadline):
    count=math.ceil(duration*FPS/1000);assert count<=1081
    t=perf_counter();p=subprocess.run(['ffmpeg','-hide_banner','-nostdin','-v','error','-xerror','-threads','2','-i',str(source),'-map','0:v:0','-an','-sn','-dn','-filter_threads','1','-vf',f'fps={FPS}:start_time=0:round=up,scale={W}:{H}:flags=area,format=gray','-frames:v',str(count),'-threads:v','1','-f','rawvideo','-pix_fmt','gray','pipe:1'],capture_output=True,check=True,timeout=remaining(deadline))
    frames=np.frombuffer(p.stdout,dtype=np.uint8).reshape(-1,H,W);assert 0<len(frames)<=count
    return frames,perf_counter()-t

def residual(prev,cur,hann):
    dxdy,response=cv2.phaseCorrelate(prev.astype(np.float32),cur.astype(np.float32),hann)
    dx,dy=dxdy
    if response<.10 or abs(dx)>40 or abs(dy)>25 or not np.isfinite([dx,dy,response]).all():return None,'unreliable_translation'
    matrix=np.float32([[1,0,dx],[0,1,dy]])
    warped=cv2.warpAffine(prev,matrix,(W,H),flags=cv2.INTER_LINEAR)
    mask=cv2.warpAffine(np.ones((H,W),dtype=np.uint8),matrix,(W,H),flags=cv2.INTER_NEAREST)>0
    d=np.abs(cur.astype(np.float32)-warped.astype(np.float32))/255
    # reshape to tile rows,columns,inner pixel rows,columns
    m=mask.reshape(6,30,10,32).transpose(0,2,1,3); a=d.reshape(6,30,10,32).transpose(0,2,1,3)
    n=m.sum((2,3)); valid=n>=.75*960
    if valid.sum()<45:return None,'insufficient_tiles'
    vals=((a*m).sum((2,3))[valid]/n[valid]); median=float(np.median(vals))
    if median>.15 or np.mean(vals>.12)>.60:return None,'broad_change'
    return max(0,float(np.percentile(vals,95))-median),'ok'

def peaks(frames,deadline):
    from collections import Counter
    t=perf_counter();hann=cv2.createHanningWindow((W,H),cv2.CV_32F);scores=[];veto=Counter()
    for i in range(1,len(frames)):
        if i%60==0:remaining(deadline)
        value,reason=residual(frames[i-1],frames[i],hann);scores.append(np.nan if value is None else value);veto[reason]+=1
    scores=np.asarray(scores); candidates=[]
    for i,value in enumerate(scores):
        if not np.isfinite(value):continue
        baseline=np.concatenate((scores[max(0,i-90):max(0,i-2)],scores[i+3:i+91]));baseline=baseline[np.isfinite(baseline)]
        if len(baseline)<24:continue
        med=np.median(baseline);mad=np.median(np.abs(baseline-med));z=float((value-med)/max(1.4826*mad,1/255))
        if z>=4:candidates.append((z,round((i+1)*1000/FPS)))
    return sorted(candidates,key=lambda z:(-z[0],z[1])),dict(veto),perf_counter()-t

def valid(r):return 6000<=r['end_ms']-r['start_ms']<=45000

def route(raw,candidates):
    stock=sorted((r for r in raw if r['shortlist_rank'] is not None),key=lambda r:r['shortlist_rank']);assert len(stock)==8
    variant=stock.copy();kept=stock[:6];used={r['candidate_id'] for r in stock};chosen=[]
    for z,at in candidates:
        if len(chosen)==2:break
        if any(abs(at-r['anchor_ms'])<8000 for r in kept) or any(abs(at-x['peak_grid_ms'])<8000 for x in chosen):continue
        pool=[r for r in raw if r['lane']=='visual' and valid(r) and r['candidate_id'] not in used and abs(r['anchor_ms']-at)<=2500 and all(abs(r['anchor_ms']-k['anchor_ms'])>=8000 for k in kept)]
        if not pool:continue
        r=min(pool,key=lambda r:(abs(r['anchor_ms']-at),r['global_rank'],r['candidate_id']));slot=6+len(chosen);new={**r,'shortlist_rank':slot+1}
        chosen.append({'peak_grid_ms':at,'z':z,'displaced':variant[slot]['candidate_id'],'new':r['candidate_id'],'slot':slot+1});variant[slot]=new;kept.append(new);used.add(r['candidate_id'])
    return stock,variant,chosen

def menu(raw,r):
    pool=[x for x in raw if x['lane']==r['lane'] and set(x['core_ids'])==set(r['core_ids']) and valid(x)]
    base=(r['start_ms'],r['end_ms']); out=[base]
    for sign in (1,-1):
        for x in sorted(pool,key=lambda x:(sign*(x['end_ms']-x['start_ms']),x['global_rank'],x['candidate_id'])):
            span=(x['start_ms'],x['end_ms'])
            if span not in out:out.append(span);break
    return out

def requests(r,duration):
    a,b=max(0,r['start_ms']),min(duration,r['end_ms']);assert a<b
    times=[]
    for t in [r['anchor_ms']+d for d in (-500,0,500,1000)]+[a+((b-a)*q)//4 for q in (0,1,2,3)]:
        t=min(b-1,max(a,t))
        if t not in times:times.append(t)
        if len(times)==4:break
    return sorted(times)

def capture(source,rows,duration,output,deadline):
    # Same production source-clock sheet decoder, with explicit CPU bound.
    from chomp.batch_vision import sheet
    remaining(deadline);t=perf_counter()
    lookup={r['candidate_id']:requests(r,duration) for r in rows};times=sorted(set().union(*(set(v) for v in lookup.values())))
    assert len(times)<=40
    f,images=sheet(source,times,duration,individual=True)
    by_id={r['candidate_id']:r for r in rows}; captured={}
    for key,reqs in lookup.items():
        r=by_id[key];hits=[]
        for row in f.trace['frames'].values():
            if set(reqs)&set(row['requested_ms']) and r['start_ms']<=row['at_ms']<r['end_ms']:
                data=images[row['image_index']];sha=hashlib.sha256(data).hexdigest();dest=output/(sha+'.png')
                if not dest.exists():dest.write_bytes(data)
                hits.append({'at_ms':row['at_ms'],'requested_ms':[t for t in row['requested_ms'] if t in reqs],'sha256':sha,'image':dest.name})
        captured[key]={'requests':reqs,'frames':hits,'shortfall':4-len(hits)};assert len(hits)<=4
    remaining(deadline);return captured,perf_counter()-t

def plan(root,output,deadline):
    t=perf_counter();trace=read(root/'stock-trace.json');duration=trace['identity']['duration_ms'];source=root/'fixture.mp4';sha=digest(source);assert 'sha256:'+sha==trace['identity']['source_id'];hash_s=perf_counter()-t
    frames,decode_s=gray(source,duration,deadline);ranks,veto,score_s=peaks(frames,deadline);stock,variant,chosen=route(trace['raw'],ranks)
    menus={r['candidate_id']:menu(trace['raw'],r) for r in stock+variant}
    capture_rows=list({r['candidate_id']:r for r in stock+variant}.values());captures,still_s=capture(source,capture_rows,duration,output,deadline)
    return {'fixture':root.name,'sha256':sha,'duration_ms':duration,'grid_frames':len(frames),'qualifying_peaks':len(ranks),'veto':veto,'stock':stock,'variant':variant,'chosen':chosen,'menus':menus,'captures':captures,'runtime':{'hash_s':hash_s,'decode_s':decode_s,'score_s':score_s,'stills_s':still_s}}

def evaluate(data,root):
    raw=(root/'labels.json').read_bytes();assert hashlib.sha256(raw).hexdigest()==read(root/'label-freeze.json')['sha256'];events=json.loads(raw)['events']; result={}
    for arm in ('stock','variant'):
        rows=data[arm]; result[arm]={'preferred':metrics(rows,events),'image_count':sum(len(data['captures'][r['candidate_id']]['frames']) for r in rows),'positive':{}}
        for e in events:
            if e['label']!='positive':continue
            lo,hi=e['core_ms']; menu_hits=[];still_hits=[];anchors=[]
            for r in rows:
                key=r['candidate_id'];
                if lo<=r['anchor_ms']<hi:anchors.append(key)
                for a,b in data['menus'][key]:
                    if 6000<=b-a<=45000 and hit(e,{**r,'start_ms':a,'end_ms':b})=='both_edges':menu_hits.append([key,a,b])
                for f in data['captures'][key]['frames']:
                    if lo<=f['at_ms']<hi:still_hits.append({'candidate_id':key,**f})
            result[arm]['positive'][e['id']]={'anchor_hits':anchors,'menu_hits':menu_hits,'still_in_core':still_hits}
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--run',action='store_true');args=p.parse_args()
    if not args.run:print('R08 plan only; explicit --run required');return
    cv2.setNumThreads(1);deadline=perf_counter()+120
    output=Path(__file__).resolve().parents[1]/'outputs'/'r08-global-scout';output.mkdir(exist_ok=False)
    roots=[args.root/'r02-1-checkpoint',args.root/'r02-2-checkpoint'/'irl'];manifest=[plan(r,output,deadline) for r in roots]
    content=json.dumps(manifest,indent=2).encode();(output/'manifest.json').write_bytes(content);(output/'freeze.json').write_text(json.dumps({'sha256':hashlib.sha256(content).hexdigest()}))
    result=[evaluate(d,r) for d,r in zip(manifest,roots,strict=True)];(output/'results.json').write_text(json.dumps(result,indent=2));print(json.dumps([{'fixture':d['fixture'],'chosen':d['chosen'],'runtime':d['runtime'],'result':r} for d,r in zip(manifest,result)],indent=2))
if __name__=='__main__':main()

