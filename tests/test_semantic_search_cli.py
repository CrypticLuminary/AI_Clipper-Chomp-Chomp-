from fractions import Fraction as F
from pathlib import Path
import subprocess,sys
import numpy as np
import pytest
from chomp.semantic_retrieval import Witness,WitnessIndex,VectorBank,canonical
from chomp.semantic_search_cli import persist_index,load_index,save_bank,load_bank,lexical_query,QuerySession
def test_index_and_bank_readback(tmp_path):
    x=WitnessIndex('sha256:'+'a'*64,(0,100),(Witness('T1','speech',F(0),F(5),canonical({'text':'pizza lunch'}).decode()),))
    out=persist_index(x,tmp_path/'index');j,m=load_index(out);assert j.key==x.key
    assert lexical_query(out,j,m,'pizza')['hits'][0]['witness']['id']=='T1'
    session=QuerySession(out,'lexical')
    try:
        assert session.query('pizza')['hits'][0]['witness']['id']=='T1'
        assert session.query('missing')['status']=='no_lexical_match'
    finally:session.close()
    fp={'model_sha256':'x','preprocess_sha256':'y'}
    b=VectorBank.from_array(j,'text_dense',fp,('T1',),[[1,0]])
    saved=save_bank(out,j,b);assert saved.key==b.key
    assert load_bank(out,j,'text_dense').query(j,'pizza',[1,0],fp)['found'] is None
    with (out/'text_dense.f32').open('ab') as f:f.write(b'x')
    with pytest.raises(ValueError):load_bank(out,j,'text_dense')
def test_cli_help_without_models():
    r=subprocess.run([sys.executable,'-B','-m','chomp.semantic_search_cli','--help'],capture_output=True,text=True,timeout=10)
    assert r.returncode==0 and 'acquire' in r.stdout
