from dataclasses import replace
from unittest.mock import patch
import pytest
from chomp.clipcontrol import ClipControl
from chomp.studio.campaign import check, validate
from chomp.studio.campaign_import import extract
from chomp.studio.jobs import Manager

URL = "https://www.youtube.com/watch?v=abcdefghijk"


def test_bulk_queue_preflight_priority_and_dedup(tmp_path):
    m = Manager(tmp_path)
    spec = dict(confirmed=True, rights_ref="test",youtube_download=True,requirements={"mode":"EXACT","clips":500})
    with patch("chomp.studio.jobs.Thread"):
        with pytest.raises(ValueError):
            m.start_many(dict(spec,sources=[URL, "bad"]))
        assert not m.waiting
        jobs=m.start_many(dict(spec,sources=[URL,"https://youtu.be/abcdefghijk"]+
                        [f"https://youtu.be/{i:011d}" for i in range(498)]))
        assert len(jobs)==len(m.waiting)==499
        first=m.start(dict(spec,source=URL,priority="high"))
        assert m.waiting[0]==first["id"]
        with pytest.raises(ValueError,match="500"):
            m.start_many(dict(spec,sources=[URL]))
        m.cancel(first["id"])
        assert m.waiting[0]==jobs[0]["id"]


def test_source_and_time_require_human_confirmation():
    result=extract("Source "+URL+"\nUse only 02:46:29.500 to 02:48:09\nDeliver 250 clips")
    profile=validate(result["profile"])
    policy=ClipControl(clips=250,source_start_ms=9989500,source_end_ms=10089000)
    source=profile["sources"][0]
    with pytest.raises(ValueError,match="confirmed"):
        check(profile,policy,URL)
    source["rights_state"]="confirmed"
    with pytest.raises(ValueError,match="interval"):
        check(profile,policy,URL)
    source["intervals"][0]["boundary_state"]="confirmed"
    check(profile,policy,URL)
    with pytest.raises(ValueError,match="interval"):
        check(profile,replace(policy,source_start_ms=9989499),URL)
    with pytest.raises(ValueError,match="conflicting"):
        check(extract("Allowed range 01:30-02:45")["profile"],policy,URL)

