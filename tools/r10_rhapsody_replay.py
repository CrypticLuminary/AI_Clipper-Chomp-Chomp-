"""R10 RHAPSODY-inspired adaptation, no actual model or dataset. Explicit --run."""
import argparse, hashlib, json, math, re, time
from collections import Counter
from itertools import combinations
from pathlib import Path
from r02_boundary_graph_replay import hit, metrics

QUERY='arguments confrontations strong reactions quotable lines personality moments drama tension unexpected turns relationships flirting interactions between cast'
STOP=set('the an and are was were have has had who what when where why how you your they their them this that these those for with but from into about not just then like all can could should would will been being her his him our ours out there here'.split())
ACK=re.compile(r'^\s*(yes|yeah|yep|no|nope|correct|actually)\b',re.I)
N=100

def terms(text):return re.findall(r'[^\W_]+',text.casefold())
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def sha(b):return hashlib.sha256(b).hexdigest()
def edges(duration):return [i*duration//N for i in range(N+1)]
def overlap(a,b,x,y):return max(0,min(b,y)-max(a,x))
def bin_for(a,b,bounds):
    values=[overlap(a,b,x,y) for x,y in zip(bounds,bounds[1:])]
    return max(range(N),key=lambda i:(values[i],-i)) if max(values)>0 else None

def documents(speech,bounds):
    docs=[[] for _ in range(N)]; fallback=0; assigned=0
    for s in speech:
        words=s.get('words') or []
        if not words:
            i=bin_for(s['start_ms'],s['end_ms'],bounds)
            if i is not None:docs[i].extend(terms(s['text']));fallback+=1
        for w in words:
            i=bin_for(w['start_ms'],w['end_ms'],bounds)
            if i is not None:docs[i].extend(terms(w['text']));assigned+=1
    return docs,{'timed_words_assigned':assigned,'segment_fallbacks':fallback,'nonempty_bins':sum(bool(x) for x in docs)}

def bm25(docs,query):
    # Independent Okapi implementation; same conventional defaults as official baseline dependency.
    if not any(docs):return [0.]*len(docs)
    counts=[Counter(d) for d in docs];vocab=Counter(t for d in counts for t in d);n=len(docs);avg=sum(map(len,docs))/n
    idf={t:math.log(n-v+.5)-math.log(v+.5) for t,v in vocab.items()};floor=.25*(sum(idf.values())/len(idf));idf={t:floor if v<0 else v for t,v in idf.items()}
    scores=[]
    for d,c in zip(docs,counts):
        norm=1.5*(1-.75+.75*len(d)/avg)
        scores.append(sum(idf.get(t,0)*c[t]*2.5/(c[t]+norm) for t in set(query) if c[t]))
    return scores

def percentiles(values):
    n=len(values);return [(sum(x<v for x in values)+.5*(sum(x==v for x in values)-1))/max(1,n-1) for v in values]

def audio_scores(obs,bounds):
    vals=[]; observed=[]
    for a,b in zip(bounds,bounds[1:]):
        rows=[o['strength'] for o in obs if o['modality']=='acoustic_measurement' and overlap(a,b,o['start_ms'],o['end_ms'])]
        vals.append(max(rows,default=0));observed.append(bool(rows))
    return vals,observed

def linked(a,b):
    if not 0<=b['start_ms']-a['end_ms']<=1500:return False
    shared={t for t in terms(a['text']) if len(t)>=3 and t not in STOP}&{t for t in terms(b['text']) if len(t)>=3 and t not in STOP}
    return bool(shared or (a['text'].rstrip().endswith('?') and ACK.match(b['text'])))

def chain(r,speech,bounds):
    a=r['anchor_ms'];dist=lambda s:0 if s['start_ms']<=a<s['end_ms'] else min(abs(s['start_ms']-a),abs(s['end_ms']-a))
    indices=sorted(range(len(speech)),key=lambda i:(dist(speech[i]),speech[i]['start_ms'],i))
    if not indices or dist(speech[indices[0]])>500:return None
    i=indices[0]; ids=[i]
    if i>0 and linked(speech[i-1],speech[i]):ids.insert(0,i-1)
    if i+1<len(speech) and linked(speech[i],speech[i+1]):ids.append(i+1)
    x=min(speech[j]['start_ms'] for j in ids);y=max(speech[j]['end_ms'] for j in ids);bins=[k for k,(lo,hi) in enumerate(zip(bounds,bounds[1:])) if overlap(x,y,lo,hi)]
    if not bins or not 0<=x<y<=bounds[-1]:return None
    return {'utterance_indices':ids,'span':[x,y],'bins':bins,'complete':r['start_ms']<=x<y<=r['end_ms']}

def valid(r,duration):return 0<=r['start_ms']<r['end_ms']<=duration and 6000<=r['end_ms']-r['start_ms']<=45000

def pool_features(raw,speech,bounds,text,audio):
    speech=sorted(speech,key=lambda s:(s['start_ms'],s['end_ms']))
    tp=percentiles(text);ap=percentiles(audio); rows=[]
    for r in raw:
        if r['lane']!='dialogue' or not valid(r,bounds[-1]):continue
        c=chain(r,speech,bounds);row={**r,'chain':c}
        if c and c['complete']:
            row['text_score']=max(text[i] for i in c['bins']);row['fusion_score']=max((tp[i]+ap[i])/2 for i in c['bins']);row['anchor_bin']=bin_for(r['anchor_ms'],r['anchor_ms']+1,bounds)
        rows.append(row)
    return rows

def route(stock,pool,score):
    ids={r['candidate_id'] for r in stock}; chosen=[]; anchors=[r['anchor_ms'] for r in stock if r['lane']!='dialogue']; bins=set(); out=[]
    eligible=sorted((r for r in pool if r.get('text_score',0)>3 and r.get('anchor_bin') is not None),key=lambda r:(-r[score],r['global_rank'],r['candidate_id']))
    # Maintain every original ID at most once; untouched stock ranks cannot be displaced across slots.
    for s in stock:
        if s['lane']!='dialogue':out.append(s);continue
        new=next((r for r in eligible if (r['candidate_id']==s['candidate_id'] or r['candidate_id'] not in ids) and r['candidate_id'] not in chosen and r['anchor_bin'] not in bins and all(abs(r['anchor_ms']-a)>=8000 for a in anchors)),None)
        if new:
            out.append({**new,'shortlist_rank':s['shortlist_rank']});chosen.append(new['candidate_id']);bins.add(new['anchor_bin']);anchors.append(new['anchor_ms'])
        else:out.append(s)
    assert len(out)==len(stock) and len({r['candidate_id'] for r in out})==len(stock)
    return out

def menu(raw,r,duration):
    p=[x for x in raw if x['lane']==r['lane'] and set(x['core_ids'])==set(r['core_ids']) and valid(x,duration)];out=[(r['start_ms'],r['end_ms'])]
    for sign in (1,-1):
        for x in sorted(p,key=lambda x:(sign*(x['end_ms']-x['start_ms']),x['global_rank'],x['candidate_id'])):
            span=(x['start_ms'],x['end_ms'])
            if span not in out:out.append(span);break
    return out

def plan(root):
    t=time.perf_counter(); trace_bytes=(root/'stock-trace.json').read_bytes();transcript_bytes=(root/'fixture-transcript.json').read_bytes();trace=json.loads(trace_bytes);speech=json.loads(transcript_bytes)['segments'];duration=trace['identity']['duration_ms'];bounds=edges(duration)
    docs,counts=documents(speech,bounds);text=bm25(docs,terms(QUERY));audio,observed=audio_scores(trace['observations'],bounds);pool=pool_features(trace['raw'],speech,bounds,text,audio)
    stock=sorted((r for r in trace['raw'] if r['shortlist_rank'] is not None),key=lambda r:r['shortlist_rank']);assert len(stock)==8
    a=route(stock,pool,'text_score');b=route(stock,pool,'fusion_score');menus={r['candidate_id']:menu(trace['raw'],r,duration) for r in stock+a+b}
    return {'fixture':root.name,'source_id':trace['identity']['source_id'],'trace_sha256':sha(trace_bytes),'transcript_sha256':sha(transcript_bytes),'duration_ms':duration,'counts':counts,'acoustic_observed_bins':sum(observed),'scores':{'bm25':text,'acoustic':audio,'acoustic_observed':observed},'eligible_pool':pool,'pool_counts':{'raw_dialogue_valid':len(pool),'chain_found':sum(r['chain'] is not None for r in pool),'chain_complete':sum(bool(r['chain'] and r['chain']['complete']) for r in pool),'linked_multi_turn_complete':sum(bool(r['chain'] and r['chain']['complete'] and len(r['chain']['utterance_indices'])>1) for r in pool),'text_admissible':sum(r.get('text_score',0)>3 for r in pool)},'stock':stock,'text':a,'fusion':b,'menus':menus,'elapsed_ms':(time.perf_counter()-t)*1000}

def score(plan,root):
    raw=(root/'labels.json').read_bytes();assert sha(raw)==read(root/'label-freeze.json')['sha256'];events=json.loads(raw)['events'];out={}; trace_bytes=(root/'stock-trace.json').read_bytes();assert sha(trace_bytes)==plan['trace_sha256']; obs={o['id']:o for o in json.loads(trace_bytes)['observations']}; chain_by_id={r['candidate_id']:r['chain'] for r in plan['eligible_pool']}
    for arm in ('stock','text','fusion'):
        rows=plan[arm];m=metrics(rows,events);menu_hits={e['id']:[] for e in events if e['label']=='positive'}
        for e in events:
            if e['label']!='positive':continue
            for r in rows:
                for a,b in plan['menus'][r['candidate_id']]:
                    if 6000<=b-a<=45000 and hit(e,{**r,'start_ms':a,'end_ms':b})=='both_edges':menu_hits[e['id']].append([r['candidate_id'],a,b])
        direct={e['id']:[] for e in events if e['label']=='positive'}; chain_reach={k:[] for k in direct}
        for e in events:
            if e['label']!='positive':continue
            lo,hi=e['core_ms']
            for r in rows:
                for key in r['core_ids']:
                    o=obs[key]
                    if overlap(lo,hi,o['start_ms'],o['end_ms']):direct[e['id']].append({'candidate_id':r['candidate_id'],'observation_id':key,'modality':o['modality'],'duration_valid':valid(r,plan['duration_ms'])})
                c=chain_by_id.get(r['candidate_id'])
                if c and overlap(lo,hi,*c['span']):chain_reach[e['id']].append({'candidate_id':r['candidate_id'],'span':c['span'],'complete':c['complete']})
        out[arm]={'direct':direct,'direct_count':sum(bool(v) for v in direct.values()),'duration_valid_direct_count':sum(any(x['duration_valid'] for x in v) for v in direct.values()),'chain_reach':chain_reach,'preferred':m,'menu_hits':menu_hits,'menu_complete':sum(bool(v) for v in menu_hits.values()),'any_overlap_pairs':sum(overlap(a['start_ms'],a['end_ms'],b['start_ms'],b['end_ms'])>0 for a,b in combinations(rows,2)),'changed_slots':sum(x['candidate_id']!=y['candidate_id'] for x,y in zip(rows,plan['stock']))}
    return out

def b_diagnostic(repo):
    t=time.perf_counter();p=repo/'outputs'/'user-acceptance-20261229-B'/'runs'/'f18178e42200cf42f77c2324'; files=sorted(p.glob('candidate_*.edit.json'));assert len(files)==10;speech=read(p/'transcript.json')['segments']; duration=read(files[0])['source_duration_ms'];bounds=edges(duration);docs,counts=documents(speech,bounds);scores=bm25(docs,terms(QUERY));rows=[]
    for f in files:
        r=read(f);a,b=r['source_start_ms'],r['source_end_ms']; idx=[i for i,(x,y) in enumerate(zip(bounds,bounds[1:])) if overlap(a,b,x,y)];rows.append({'clip':f.name[:12],'score':max(scores[i] for i in idx),'span':[a,b]})
    return {'text_counts':counts,'scores':sorted(rows,key=lambda r:(-r['score'],r['clip'])),'elapsed_ms':(time.perf_counter()-t)*1000,'scope':'known unlabelled B outputs, text only; no proposal selection'}

def main():
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('--run',action='store_true');a=p.parse_args()
    if not a.run:print('R10 plan only; explicit --run required');return
    repo=Path(__file__).resolve().parents[1];out=repo/'outputs'/'r10-rhapsody';out.mkdir(exist_ok=False);roots=[a.root/'r02-1-checkpoint',a.root/'r02-2-checkpoint'/'irl'];plans=[plan(r) for r in roots];b=b_diagnostic(repo);content=json.dumps({'plans':plans,'B':b},indent=2).encode();(out/'manifest.json').write_bytes(content);(out/'freeze.json').write_text(json.dumps({'sha256':sha(content)}));results=[score(p,r) for p,r in zip(plans,roots,strict=True)];(out/'results.json').write_text(json.dumps(results,indent=2));print(json.dumps([{'fixture':p['fixture'],'pool_counts':p['pool_counts'],'counts':p['counts'],'acoustic_observed_bins':p['acoustic_observed_bins'],'elapsed_ms':p['elapsed_ms'],'results':r} for p,r in zip(plans,results)],indent=2))
    print(json.dumps(b,indent=2))
if __name__=='__main__':main()

