"""R07 deterministic research replay; no production imports except prior replay metrics."""
import argparse, hashlib, json, re
from itertools import combinations
from pathlib import Path
from time import perf_counter
from r02_boundary_graph_replay import metrics, hit

STOP=set('a an the i you he she it we they me him her them us my your our their is am are was were be been being do does did have has had can could would should will shall who what where when why how which that this these those of to for on in at by with and or but so no yes yeah not just really like'.split())
ACK=re.compile(r'^\s*(yes|yeah|yep|no|nope|correct|actually)\b',re.I)
def terms(s): return set(re.findall(r"[a-z]{3,}",s.lower()))-STOP
def read(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def closure(a,b,segments,duration,minimum=6000,maximum=45000):
    original=(a,b); reasons=[]
    speech=sorted((s for s in segments if s['text'].strip()),key=lambda s:(s['start_ms'],s['end_ms']))
    for side in ('left','right'):
        edge=a if side=='left' else b
        candidates=[]
        for s in speech:
            start,end=s['start_ms'],s['end_ms']; words=s.get('words') or []
            if not start<edge<end: continue
            before=any(w['end_ms']<=edge for w in words)
            after=any(w['start_ms']>=edge for w in words)
            if not (before and after): continue
            target=start if side=='left' else end
            if abs(edge-target)>3000: continue
            x,y=(target,b) if side=='left' else (a,target)
            if 0<=x<y<=duration and y-x<=maximum:
                candidates.append((abs(edge-target),target))
        if candidates:
            _,target=min(candidates)
            if side=='left': a=target
            else: b=target
            reasons.append(f'clipped_{side}_utterance')
    enclosed=[i for i,s in enumerate(speech) if a<=s['start_ms']<s['end_ms']<=b and b-s['end_ms']<=500]
    if enclosed:
        i=max(enclosed,key=lambda i:(speech[i]['end_ms'],i)); q=speech[i]
        if i+1<len(speech) and q['text'].rstrip().endswith('?'):
            z=speech[i+1]; start,end=z['start_ms'],z['end_ms']; gap=start-b
            relevant=bool(ACK.match(z['text']) or terms(q['text'])&terms(z['text']))
            if 0<=gap<=1500 and 0<end-start<=5000 and b<end<=duration and end-a<=maximum and relevant:
                b=end;reasons.append('adjacent_question_response')
    if not (0<=a<b<=duration and minimum<=b-a<=maximum): return original,[]
    return (a,b),reasons

def choose(rows,speech,duration,mins=6000,maxs=45000):
    t=perf_counter(); out=[]; changes=[]
    for r in rows:
        a,b=r['start_ms'],r['end_ms']; (x,y),why=closure(a,b,speech,duration,mins,maxs)
        out.append({**r,'start_ms':x,'end_ms':y})
        if why: changes.append({'id':r['candidate_id'],'stock':[a,b],'variant':[x,y],'reasons':why,'extra_ms':(y-x)-(b-a)})
    return out,changes,(perf_counter()-t)*1000

def overlap_stats(rows):
    ious=[]
    for a,b in combinations(rows,2):
        ins=max(0,min(a['end_ms'],b['end_ms'])-max(a['start_ms'],b['start_ms'])); union=max(a['end_ms'],b['end_ms'])-min(a['start_ms'],b['start_ms']);ious.append(ins/union)
    return {'pairs_overlap':sum(x>0 for x in ious),'pairs_iou_ge_0_7':sum(x>=.7 for x in ious)}
def main(root,repo):
    sets=[]
    for path in [root/'r02-1-checkpoint',root/'r02-2-checkpoint'/'irl']:
        trace=read(path/'stock-trace.json'); stock=sorted((r for r in trace['raw'] if r['shortlist_rank'] is not None),key=lambda r:r['shortlist_rank']); assert len(stock)==trace['budget']; speech=read(path/'fixture-transcript.json')['segments']; variant,changes,ms=choose(stock,speech,trace['identity']['duration_ms']); sets.append((path,stock,variant,changes,ms))
    p=repo/'outputs'/'user-acceptance-20261229-B'/'runs'/'f18178e42200cf42f77c2324'; speech=read(p/'transcript.json')['segments']; stock=[]
    for f in sorted(p.glob('candidate_*.edit.json')):
        v=read(f);stock.append({'candidate_id':f.name[:12],'start_ms':v['source_start_ms'],'end_ms':v['source_end_ms']})
    assert len(stock)==10; variant,changes,ms=choose(stock,speech,v['source_duration_ms'],v['requirements']['min_ms'],v['requirements']['max_ms'])
    report={'B':{'changes':changes,'stock_overlap':overlap_stats(stock),'variant_overlap':overlap_stats(variant),'elapsed_ms':ms,'extra_ms':sum(c['extra_ms'] for c in changes)}}
    # All choices fixed now: only here open labels, verify freeze hashes.
    for path,stock,variant,changes,ms in sets:
        raw=(path/'labels.json').read_bytes(); assert hashlib.sha256(raw).hexdigest()==read(path/'label-freeze.json')['sha256']; events=json.loads(raw)['events']; menu=[*stock,*variant]
        menu_complete=[e['id'] for e in events if e['label']=='positive' and any(6000<=r['end_ms']-r['start_ms']<=45000 and hit(e,r)=='both_edges' for r in menu)]
        report[path.name]={'stock':metrics(stock,events),'variant':metrics(variant,events),'menu_complete':menu_complete,'changes':changes,'extra_ms':sum(c['extra_ms'] for c in changes),'elapsed_ms':ms,'stock_overlap':overlap_stats(stock),'variant_overlap':overlap_stats(variant)}
    print(json.dumps(report,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);args=p.parse_args();main(args.root,Path(__file__).resolve().parents[1])
