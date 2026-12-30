'''Experimental source-clock retrieval. Ranked witnesses are not event detections.'''
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
import re
import sqlite3
import numpy as np

# Fixed ordinary function words, not fitted to benchmark queries.
STOP_WORDS=frozenset('a an the it he she we you they i to of in for on or at is was are be and that this with my your me so had has have but then as do did what there'.split())

def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf8')

def digest(value):
    return sha256(canonical(value)).hexdigest()

def rat(value):
    return [value.numerator, value.denominator]

@dataclass(frozen=True)
class Witness:
    id: str
    modality: str
    start: Fraction
    end: Fraction
    payload_json: str

    def __post_init__(self):
        if not self.id or self.modality not in ('speech','visual','audio') or not isinstance(self.start,Fraction) or not isinstance(self.end,Fraction):
            raise ValueError('Invalid witness')
        d=json.loads(self.payload_json)
        if not isinstance(d,dict) or canonical(d).decode()!=self.payload_json:
            raise ValueError('Payload must be canonical object')
        if self.start>self.end or (self.modality=='visual' and self.start!=self.end):
            raise ValueError('Invalid temporal extent')
        if self.modality=='speech' and (self.end<=self.start or not isinstance(d.get('text'),str) or not d['text'].strip()):
            raise ValueError('Speech must have nonempty text and interval')
        if self.modality=='visual':
            if not re.fullmatch('[a-f0-9]{64}',d.get('image_sha256','')):
                raise ValueError('Unbound image')
            if type(d.get('pts')) is not int or type(d.get('origin_us')) is not int or type(d.get('stream_index')) is not int:
                raise ValueError('Unbound media clock')
            tb=Fraction(*d['time_base'])
            if tb<=0 or d['pts']*tb*1000-Fraction(d['origin_us'],1000)!=self.start:
                raise ValueError('PTS mismatch')

    def record(self):
        return {'id':self.id,'modality':self.modality,'start_ms':rat(self.start),'end_ms':rat(self.end),
                'point':self.start==self.end,'payload':json.loads(self.payload_json)}

@dataclass(frozen=True)
class WitnessIndex:
    source_id: str
    scope: tuple
    rows: tuple

    def __post_init__(self):
        if not re.fullmatch('sha256:[a-f0-9]{64}',self.source_id) or len(self.scope)!=2:
            raise ValueError('Invalid source')
        a,b=self.scope
        if type(a) is not int or type(b) is not int or not 0<=a<b:
            raise ValueError('Invalid scope')
        if not isinstance(self.rows,tuple) or len({r.id for r in self.rows})!=len(self.rows):
            raise ValueError('Duplicate or mutable rows')
        if any(not a<=r.start<b or r.end>b for r in self.rows):
            raise ValueError('Out of scope')
        if self.rows!=tuple(sorted(self.rows,key=lambda r:(r.start,r.end,r.id))):
            raise ValueError('Unsorted rows')

    @property
    def key(self):
        return digest({'schema':'chomp-semantic-witness/1','source_id':self.source_id,'scope_ms':self.scope,
                       'rows':[r.record() for r in self.rows]})

    def allowed(self, scope=None):
        if scope is None:scope=self.scope
        a,b=scope
        if not self.scope[0]<=a<b<=self.scope[1]:raise ValueError('Invalid search scope')
        # Full interval containment; point membership is half-open.
        return {r.id:r for r in self.rows if a<=r.start<b and r.end<=b}

def checked_exclusions(index,exclude):
    if not isinstance(exclude,(tuple,list,set,frozenset)):
        raise ValueError('Exclusion IDs must be an explicit collection')
    all_rows=index.allowed()
    if any(not isinstance(k,str) or k not in all_rows for k in exclude):
        raise ValueError('Unknown exclusion witness')
    return frozenset(exclude)

@dataclass(frozen=True)
class VectorBank:
    source_key: str
    lane: str
    model_json: str
    ids: tuple
    dimensions: int
    payload: bytes

    @classmethod
    def from_array(cls,index,lane,fingerprint,ids,vectors):
        ids=tuple(ids); rows=index.allowed()
        modality={'text_dense':'speech','image_dense':'visual'}.get(lane)
        if modality is None or not ids or len(set(ids))!=len(ids) or any(i not in rows or rows[i].modality!=modality for i in ids):
            raise ValueError('Invalid lane row IDs')
        x=np.asarray(vectors,dtype='<f4')
        if x.ndim!=2 or x.shape[0]!=len(ids) or x.shape[1]<=0 or not np.isfinite(x).all():raise ValueError('Invalid vectors')
        n=np.linalg.norm(x,axis=1)
        if not np.isfinite(n).all() or np.any(n<=0):raise ValueError('Zero or invalid vector')
        y=np.ascontiguousarray(x/n[:,None],dtype='<f4')
        if not isinstance(fingerprint,dict) or not fingerprint.get('model_sha256') or not fingerprint.get('preprocess_sha256'):
            raise ValueError('Unbound encoder')
        return cls(index.key,lane,canonical(fingerprint).decode(),ids,y.shape[1],y.tobytes())

    def __post_init__(self):
        if not isinstance(self.payload,bytes) or not isinstance(self.ids,tuple) or len(set(self.ids))!=len(self.ids) or not self.ids or self.dimensions<=0:
            raise ValueError('Invalid bank shape')
        if len(self.payload)!=len(self.ids)*self.dimensions*4:raise ValueError('Invalid bank bytes')
        matrix=self.matrix
        if not np.isfinite(matrix).all() or not np.allclose(np.linalg.norm(matrix,axis=1),1,atol=1e-5):
            raise ValueError('Invalid normalization')

    @property
    def matrix(self):
        return np.frombuffer(self.payload,dtype='<f4').reshape(len(self.ids),self.dimensions)

    @property
    def key(self):
        return digest({'schema':'chomp-semantic-vector/1','source_key':self.source_key,'lane':self.lane,'model':json.loads(self.model_json),
                       'ids':self.ids,'dim':self.dimensions,'vector_sha256':sha256(self.payload).hexdigest()})

    def query(self,index,text,query_vector,fingerprint,scope=None,limit=5,exclude=()):
        if self.source_key!=index.key or canonical(fingerprint).decode()!=self.model_json:
            raise ValueError('Source or query encoder mismatch')
        if type(limit) is not int or not 1<=limit<=100:raise ValueError('Invalid limit')
        if not isinstance(text,str) or not text.strip():raise ValueError('Empty query')
        excluded=checked_exclusions(index,exclude)
        allowed={k:v for k,v in index.allowed(scope).items() if k not in excluded}
        modality={'text_dense':'speech','image_dense':'visual'}[self.lane]
        all_rows=index.allowed()
        if any(i not in all_rows or all_rows[i].modality!=modality for i in self.ids):
            raise ValueError('Bank row identity mismatch')
        q=np.asarray(query_vector,dtype='<f4')
        if q.shape!=(self.dimensions,) or not np.isfinite(q).all():raise ValueError('Invalid query vector')
        norm=np.linalg.norm(q)
        if not np.isfinite(norm) or norm<=0:raise ValueError('Invalid query norm')
        scores=self.matrix@(q/norm)
        order=sorted((i for i,k in enumerate(self.ids) if k in allowed),key=lambda i:(-float(scores[i]),allowed[self.ids[i]].start,self.ids[i]))[:limit]
        result={'lane':self.lane,'status':'ranked_unverified' if order else 'no_indexed_witness','query':text,
                'scope_ms':list(scope or index.scope),'bank_key':self.key,'found':None,
                'hits':[{'rank':r+1,'score':float(scores[i]),'score_kind':'cosine','witness':allowed[self.ids[i]].record()} for r,i in enumerate(order)]}

        if excluded:result['excluded_witness_ids']=sorted(excluded)
        return result

    def query_image_seed(self,index,seed_id,expected_bank_key,*,scope=None,limit=5,exclude=()):
        # No new visual inference, text substitution or cross-model vectors.
        if self.lane!='image_dense' or self.source_key!=index.key or self.key!=expected_bank_key:
            raise ValueError('Image seed bank identity mismatch')
        allowed=index.allowed(scope)
        if seed_id not in self.ids or seed_id not in allowed or allowed[seed_id].modality!='visual':
            raise ValueError('Image seed unavailable in scoped exact bank')
        excluded=checked_exclusions(index,exclude)|{seed_id}
        vector=self.matrix[self.ids.index(seed_id)]
        result=self.query(index,'image-witness:'+seed_id,vector,json.loads(self.model_json),scope=scope,limit=limit,exclude=excluded)
        result.update(query_kind='same_bank_image_seed',seed_witness_id=seed_id,seed_bank_key=self.key,
                      seed_vector_sha256=sha256(vector.tobytes()).hexdigest())
        return result

class LexicalSearch:
    '''Own scoped FTS5 interface. FTS5 bm25 is lower-is-better; no score mixing.'''
    def __init__(self,index):
        self.index=index
        self.db=sqlite3.connect(':memory:')
        try:
            self.db.execute('CREATE VIRTUAL TABLE speech USING fts5(id UNINDEXED, text, tokenize="unicode61")')
            self.db.executemany('INSERT INTO speech VALUES (?,?)',[(r.id,json.loads(r.payload_json)['text']) for r in index.rows if r.modality=='speech'])
        except sqlite3.Error:
            self.db.close();raise

    def close(self):self.db.close()

    def query(self,text,scope=None,limit=5,phrase=False,exclude=()):
        if type(limit) is not int or not 1<=limit<=100 or not isinstance(text,str) or not text.strip():raise ValueError('Invalid query')
        excluded=checked_exclusions(self.index,exclude)
        allowed={k:v for k,v in self.index.allowed(scope).items() if k not in excluded}
        tokens=re.findall(r'[^\W_]+',text,flags=re.UNICODE)
        if not phrase:tokens=[t for t in tokens if t.casefold() not in STOP_WORDS]
        if not tokens:
            result={'lane':'lexical','status':'unsupported_query','found':None,'hits':[]}
            if excluded:result['excluded_witness_ids']=sorted(excluded)
            return result
        expr='"'+' '.join(tokens)+'"' if phrase else ' OR '.join('"'+x+'"' for x in dict.fromkeys(tokens))
        values=self.db.execute('SELECT id,bm25(speech) FROM speech WHERE speech MATCH ? ORDER BY bm25(speech), id',(expr,)).fetchall()
        # Scope filters before truncation. BM25 IDF remains full-source-scope corpus.
        matches=[(i,s) for i,s in values if i in allowed][:limit]
        result={'lane':'lexical','status':'lexical_matches' if matches else 'no_lexical_match','found':None,'query':text,
                'phrase':phrase,'scope_ms':list(scope or self.index.scope),'index_key':self.index.key,
                'hits':[{'rank':r+1,'score':float(s),'score_kind':'fts5_bm25_lower_better','witness':allowed[i].record()} for r,(i,s) in enumerate(matches)]}
        if excluded:result['excluded_witness_ids']=sorted(excluded)
        return result
