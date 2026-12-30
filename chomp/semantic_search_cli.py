'''Operator-only semantic search CLI; no Studio integration or automatic selection.

Primary environment: acquire/build-index/text_dense. Local CPU Torch environment:
image_dense. Model files are explicit, offline and hash pinned; no downloads.
'''
from pathlib import Path
from fractions import Fraction
import argparse
import hashlib
import json
import os
import sqlite3
import time
import numpy as np

from .artifacts import write_json,digest_file
from .semantic_retrieval import Witness,WitnessIndex,VectorBank,LexicalSearch,canonical,digest
from .semantic_media_acquisition import AcquisitionSpec,acquire,witness_index_from_acquisition

CLIP_FILES={
 'config.json':'b575ef3c36f2a057fa19e221650105052d61cc9c1a972ec15019c6261ec98770',
 'merges.txt':'f526393189112391ce6f9795d4695f704121ce452c3aad1f5335cc41337eba85',
 'model.safetensors':'99d28a652e6ec46629ab7047a0ac82c69b1fe11e0ce672c43af65d3a9a3fc05d',
 'preprocessor_config.json':'910e70b3956ac9879ebc90b22fb3bc8a75b6a0677814500101a4c072bd7857bd',
 'special_tokens_map.json':'f8c0d6c39aee3f8431078ef6646567b0aba7f2246e9c54b8b99d55c22b707cbf',
 'tokenizer.json':'b556ac8c99757ffb677208af34bc8c6721572114111a6e0aaf5fa69ff0b8d842',
 'tokenizer_config.json':'34b7336e4bee12e0a9730eaf5189f582ef3c3eea5027f65730e5717256755aad',
 'vocab.json':'5047b556ce86ccaf6aa22b3ffccfc52d391ea4accdab9c2f2407da5b742d4363'}
def read(path):return json.loads(path.read_text(encoding='utf8'))

def persist_lexical(index,path):
    if path.exists():raise FileExistsError(path)
    lex=LexicalSearch(index)
    try:
        lex.db.commit()
        with sqlite3.connect(path) as dst:lex.db.backup(dst)
        dst.close()
    finally:lex.close()

def persist_index(index,output):
    out=Path(output).resolve()
    if out.exists():raise FileExistsError(out)
    out.mkdir(parents=True)
    file=out/'witness-index.json'
    write_json(file,{'schema':'chomp-search-witness-index/1','source_id':index.source_id,'scope_ms':index.scope,
                     'index_key':index.key,'rows':[r.record() for r in index.rows]},exclusive=True)
    db=out/'lexical.sqlite';persist_lexical(index,db)
    with sqlite3.connect(f'{db.as_uri()}?mode=ro',uri=True) as con:
        n=con.execute('SELECT count(*) FROM speech').fetchone()[0]
        if n!=sum(r.modality=='speech' for r in index.rows):raise ValueError('Lexical row readback mismatch')
    write_json(out/'index-complete.json',{'schema':'chomp-search-index/1','index_key':index.key,'witness_sha256':digest_file(file),
               'lexical_sha256':digest_file(db),'scope_ms':index.scope,'source_id':index.source_id,'lexical_count':n},exclusive=True)
    return out

def load_index(output):
    out=Path(output).resolve();m=read(out/'index-complete.json');p=out/'witness-index.json'
    if m['schema']!='chomp-search-index/1' or digest_file(p)!=m['witness_sha256']:
        raise ValueError('Index manifest drift')
    x=read(p);rows=[]
    for r in x['rows']:
        rows.append(Witness(r['id'],r['modality'],Fraction(*r['start_ms']),Fraction(*r['end_ms']),canonical(r['payload']).decode()))
    index=WitnessIndex(x['source_id'],tuple(x['scope_ms']),tuple(rows))
    if index.key!=x['index_key'] or index.key!=m['index_key'] or index.source_id!=m['source_id'] or list(index.scope)!=m['scope_ms']:
        raise ValueError('Index identity mismatch')
    return index,m

def save_bank(output,index,bank):
    out=Path(output).resolve();p=out/(bank.lane+'.f32')
    if bank.source_key!=index.key:raise ValueError('Bank source mismatch')
    with p.open('xb') as f:f.write(bank.payload)
    write_json(out/(bank.lane+'-complete.json'),{'schema':'chomp-search-bank/1','index_key':index.key,'bank_key':bank.key,
              'lane':bank.lane,'ids':bank.ids,'dimensions':bank.dimensions,'fingerprint':json.loads(bank.model_json),
              'vector_sha256':digest_file(p)},exclusive=True)
    return load_bank(out,index,bank.lane)

def load_bank(output,index,lane):
    if lane not in ('text_dense','image_dense'):raise ValueError('Invalid dense lane')
    out=Path(output).resolve();m=read(out/(lane+'-complete.json'));p=out/(lane+'.f32')
    if m['schema']!='chomp-search-bank/1' or m['index_key']!=index.key or m['lane']!=lane or digest_file(p)!=m['vector_sha256']:
        raise ValueError('Bank manifest drift')
    b=VectorBank(index.key,lane,canonical(m['fingerprint']).decode(),tuple(m['ids']),m['dimensions'],p.read_bytes())
    if b.key!=m['bank_key']:raise ValueError('Bank identity mismatch')
    allowed=index.allowed();modality='speech' if lane=='text_dense' else 'visual'
    if any(k not in allowed or allowed[k].modality!=modality for k in b.ids):
        raise ValueError('Bank row binding mismatch')
    return b

def lexical_query(output,index,meta,text,limit=3,phrase=False):
    file=Path(output).resolve()/'lexical.sqlite'
    if digest_file(file)!=meta['lexical_sha256']:raise ValueError('Lexical file drift')
    lex=LexicalSearch.__new__(LexicalSearch);lex.index=index
    lex.db=sqlite3.connect(f'{file.as_uri()}?mode=ro',uri=True)
    try:return lex.query(text,limit=limit,phrase=phrase)
    finally:lex.close()

class TextEncoder:
    def __init__(self,root):
        from .evolution_memory import MiniLM,MINILM_WEIGHTS,MINILM_TOKENIZER
        self.enc=MiniLM(Path(root),8)
        self.fingerprint={**self.enc.fingerprint,'model_sha256':MINILM_WEIGHTS,
             'preprocess_sha256':digest({'tokenizer':MINILM_TOKENIZER,'max_length':256,'pooling':'masked mean L2'})}
    def rows(self,rows):
        return self.enc.encode([json.loads(r.payload_json)['text'] for r in rows])
    def query(self,text):return self.enc.encode([text])[0]

class ImageEncoder:
    '''Research-only cached official CLIP, MIT code/model card deployment caution.'''
    def __init__(self,root):
        os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',CUDA_VISIBLE_DEVICES='')
        import torch,transformers,PIL
        from transformers import CLIPModel,CLIPConfig,CLIPProcessor
        from safetensors.torch import load_file
        root=Path(root)
        if any(digest_file(root/f)!=h for f,h in CLIP_FILES.items()):raise ValueError('CLIP pinned files differ')
        if torch.version.cuda is not None:raise ValueError('Use verified CPU Torch environment')
        torch.set_num_threads(4)
        self.torch=torch
        self.proc=CLIPProcessor.from_pretrained(str(root),local_files_only=True,use_fast=False)
        self.model=CLIPModel(CLIPConfig.from_json_file(str(root/'config.json')))
        weights=load_file(str(root/'model.safetensors'),device='cpu')
        for k in set(weights)-set(self.model.state_dict()):
            if k not in ('text_model.embeddings.position_ids','vision_model.embeddings.position_ids'):raise ValueError('Unexpected tensor')
            z=weights[k]
            if not torch.equal(z.reshape(-1),torch.arange(z.numel(),dtype=z.dtype)):raise ValueError('Invalid position IDs')
            del weights[k]
        self.model.load_state_dict(weights,strict=True);del weights;self.model.eval()
        self.fingerprint={'model_sha256':CLIP_FILES['model.safetensors'],
          'preprocess_sha256':digest({'files':CLIP_FILES,'processor':self.proc.image_processor.to_dict(),'transformers':transformers.__version__,'PIL':PIL.__version__}),
          'model':'openai/clip-vit-base-patch32','revision':'d2bce4bc6684fb94eb627c995ba3164d618ef0f7','torch':torch.__version__}
    def rows(self,rows):
        from PIL import Image
        vectors=[]
        with self.torch.inference_mode():
            for a in range(0,len(rows),8):
                images=[]
                for r in rows[a:a+8]:
                    d=json.loads(r.payload_json);p=Path(d['file'])
                    if digest_file(p)!=d['image_sha256']:raise ValueError('Source-bound JPEG changed')
                    with Image.open(p) as im:images.append(im.convert('RGB'))
                z=self.proc(images=images,return_tensors='pt')['pixel_values']
                vectors.append(self.model.get_image_features(pixel_values=z).cpu().numpy())
        return np.concatenate(vectors)
    def query(self,text):
        with self.torch.inference_mode():
            t=self.proc(text=[text],return_tensors='pt',padding=True,truncation=True,max_length=77)
            return self.model.get_text_features(**t).cpu().numpy()[0]

def dense_encoder(lane,root):
    if lane=='text_dense':return TextEncoder(root)
    if lane=='image_dense':return ImageEncoder(root)
    raise ValueError('Unknown dense lane')

def build_dense(output,lane,model_root):
    index,_=load_index(output);modality='speech' if lane=='text_dense' else 'visual'
    rows=[r for r in index.rows if r.modality==modality]
    if not rows:raise ValueError('No indexed evidence for lane')
    encoder=dense_encoder(lane,model_root)
    bank=VectorBank.from_array(index,lane,encoder.fingerprint,[r.id for r in rows],encoder.rows(rows))
    return save_bank(output,index,bank)

class QuerySession:
    '''Open immutable bank and load encoder once for repeated local queries.'''
    def __init__(self,output,lane,model_root=None):
        self.output=Path(output);self.index,self.meta=load_index(output);self.lane=lane;self.lex=None
        if lane=='lexical':
            file=self.output.resolve()/'lexical.sqlite'
            if digest_file(file)!=self.meta['lexical_sha256']:raise ValueError('Lexical file drift')
            self.lex=LexicalSearch.__new__(LexicalSearch);self.lex.index=self.index
            self.lex.db=sqlite3.connect(f'{file.as_uri()}?mode=ro',uri=True)
        else:
            if model_root is None:raise ValueError('Explicit pinned encoder path required')
            self.bank=load_bank(output,self.index,lane);self.enc=dense_encoder(lane,model_root)
            if canonical(self.enc.fingerprint).decode()!=self.bank.model_json:raise ValueError('Encoder fingerprint drift')
    def query(self,text,limit=3,phrase=False):
        if self.lex is not None:return self.lex.query(text,limit=limit,phrase=phrase)
        return self.bank.query(self.index,text,self.enc.query(text),self.enc.fingerprint,limit=limit)
    def close(self):
        if self.lex is not None:self.lex.close();self.lex=None

def query(output,lane,text,model_root=None,limit=3,phrase=False):
    session=QuerySession(output,lane,model_root)
    try:return session.query(text,limit,phrase)
    finally:session.close()

def main():
    p=argparse.ArgumentParser(description='Experimental local semantic search (not clip selector)')
    sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('acquire');a.add_argument('source',type=Path);a.add_argument('output',type=Path)
    a.add_argument('--end-ms',type=int,required=True);a.add_argument('--backend',choices=('cpu','nvdec','nvdec_native'),required=True)
    a.add_argument('--allow-cpu-fallback',action='store_true');a.add_argument('--audio-stream',type=int,default=0)
    a.add_argument('--asr',choices=('none','cpu','cuda'),default='none');a.add_argument('--timeout-seconds',type=int,default=1200)
    a=sub.add_parser('index');a.add_argument('acquisition',type=Path);a.add_argument('output',type=Path);a.add_argument('--visual-only',action='store_true');a.add_argument('--research-allow-unverified-nvdec',action='store_true')
    a=sub.add_parser('dense');a.add_argument('index',type=Path);a.add_argument('lane',choices=('text_dense','image_dense'));a.add_argument('--model-root',type=Path,required=True)
    a=sub.add_parser('query');a.add_argument('index',type=Path);a.add_argument('lane',choices=('lexical','text_dense','image_dense'));a.add_argument('text')
    a.add_argument('--model-root',type=Path);a.add_argument('--limit',type=int,default=3);a.add_argument('--phrase',action='store_true');a.add_argument('--repeat-query',action='append',default=[])
    x=p.parse_args()
    if x.command=='acquire':
        spec=AcquisitionSpec(x.end_ms,x.backend,x.audio_stream,x.allow_cpu_fallback,x.timeout_seconds);asr=None
        if x.asr!='none':
            from .asr import LocalTranscriber
            from .media import decode_audio_window
            os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',DATASETS_OFFLINE='1')
            if x.asr=='cuda':os.environ['CHOMP_ASR_GPU_RUNTIME']='1'
            tr=LocalTranscriber('small',x.asr,None,quiet_gain=False)
            # The actual provider is checked when called, not merely requested.
            def transcribe(pcm,**kwargs):
                if tr.device!=x.asr or tr.engine.model.device!=x.asr:raise ValueError('Requested ASR device unavailable')
                return tr.transcribe_pcm(pcm,**kwargs)
            asr=(decode_audio_window,transcribe,{'model':'small','requested_device':x.asr,'fingerprint':tr.fingerprint,'actual_device_checked_per_chunk':True})
        m=acquire(x.source,x.output,spec,asr=asr)
        result={'status':'complete','source_id':m['source_id'],'visual':m['visual'],'asr_status':m['asr_status'],'frames':len(m['frames'])}
    elif x.command=='index':
        i=witness_index_from_acquisition(x.acquisition,require_asr=not x.visual_only,research_allow_unverified_nvdec=x.research_allow_unverified_nvdec);out=persist_index(i,x.output);result={'index':str(out),'index_key':i.key,'rows':len(i.rows)}
    elif x.command=='dense':
        b=build_dense(x.index,x.lane,x.model_root);result={'bank_key':b.key,'dimension':b.dimensions,'rows':len(b.ids)}
    else:
        session=QuerySession(x.index,x.lane,x.model_root)
        try:
            results=[session.query(q,x.limit,x.phrase) for q in [x.text,*x.repeat_query]]
            result=results if x.repeat_query else results[0]
        finally:session.close()
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))
if __name__=='__main__':main()
