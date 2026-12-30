import subprocess,sys
def test_persist_fts5_commit_and_readback(tmp_path):
    # Subprocess timeout prevents deadlocked regression from hanging suite.
    script='''from pathlib import Path
from fractions import Fraction as F
from chomp.semantic_retrieval import Witness,WitnessIndex,LexicalSearch,canonical
from tools.r73b_cold_five_minute_index import persist_lexical
import sqlite3,sys
idx=WitnessIndex('sha256:'+'a'*64,(0,10),(Witness('T1','speech',F(0),F(5),canonical({'text':'pizza lunch'}).decode()),))
lex=LexicalSearch(idx)
assert lex.db.in_transaction
path=Path(sys.argv[1]);persist_lexical(lex,path)
assert not lex.db.in_transaction
lex.close()
db=sqlite3.connect(path)
assert db.execute("SELECT id FROM speech WHERE speech MATCH 'pizza'").fetchall()==[('T1',)]
db.close()
'''
    result=subprocess.run([sys.executable,'-B','-c',script,str(tmp_path/'index.sqlite')],capture_output=True,text=True,timeout=10)
    assert result.returncode==0,result.stderr
