"""Studio acquisition progress uses real state storage, without network/media transfer."""
import io
from types import SimpleNamespace
from unittest.mock import patch

from chomp.artifacts import write_json
from chomp.studio import worker
from chomp.studio.jobs import Store


def run_worker(tmp_path, monkeypatch, callbacks, *, cancel=False):
    store=Store(tmp_path)
    jid="a"*32
    folder=store.folder(jid)
    folder.mkdir(parents=True)
    write_json(folder/"request.json",dict(kind="recording",source="https://example.com/source.mp4",
        rights_ref="fixture",requirements={"mode":"TARGET","clips":1}))
    store.update(jid,status="running",stage="starting")
    written=[]
    original=Store.update
    now=[0.]

    def update(self,job,**fields):
        if fields.get("stage")=="acquiring_media" and "bytes_received" in fields.get("progress",{}):
            written.append(fields["progress"]["bytes_received"])
        return original(self,job,**fields)

    def acquire(*args,progress,**kwargs):
        for clock, n, total, status in callbacks:
            now[0]=clock
            if cancel and n==2:
                (folder/"stop").touch()
            progress({"bytes_received":n,"bytes_total":total,"status":status})
        return SimpleNamespace(path=folder/"fixture.mp4",provenance=lambda:None)

    def recording(*args):
        return {"clips":[],"count_result":{"produced":0},"candidate_count":0},folder/"review.json"

    monkeypatch.setattr(worker,"monotonic",lambda:now[0])
    monkeypatch.setattr(Store,"update",update)
    monkeypatch.setattr(worker,"acquire",acquire)
    monkeypatch.setattr(worker,"recording",recording)
    with patch("sys.stdin",io.StringIO("{}")):
        code=worker.main(tmp_path,jid)
    return code,store.status(jid),written


def test_acquisition_progress_coalesces_only_rapid_snapshots(tmp_path, monkeypatch):
    calls=[(0,0,None,"running"),(.1,1,None,"running"),(.2,2,None,"running"),
           (.6,3,None,"running"),(.7,0,None,"running"),(.8,1,None,"running"),
           (.9,5,None,"completed")]
    code,state,writes=run_worker(tmp_path,monkeypatch,calls)
    assert code==0 and state["status"]=="completed"
    assert writes==[0,3,0,5]


def test_acquisition_progress_never_suppresses_cancel_or_final_known_total(tmp_path, monkeypatch):
    calls=[(0,0,2,"running"),(.1,1,2,"running"),(.2,2,2,"running")]
    code,state,writes=run_worker(tmp_path,monkeypatch,calls,cancel=True)
    assert code==1 and state["status"]=="cancelled"
    assert writes==[0]


def test_acquisition_progress_known_total_and_changed_total(tmp_path, monkeypatch):
    calls=[(0,0,None,"running"),(.1,1,4,"running"),(.2,2,4,"running"),(.3,4,4,"running"),
           (.4,4,4,"completed")]
    code,state,writes=run_worker(tmp_path,monkeypatch,calls)
    assert code==0 and state["status"]=="completed"
    assert writes==[0,1,4,4]
