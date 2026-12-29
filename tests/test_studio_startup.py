from html.parser import HTMLParser
from pathlib import Path

import pytest

from chomp.clipcontrol import ClipControl
from chomp.local_runtime import installed, PAIRS
from chomp.studio.campaign_import import extract
from chomp.studio.campaign import check
from tools import start_studio


def test_caption_switch_is_opt_in_and_campaign_aware():
    class Controls(HTMLParser):
        def handle_starttag(self,tag,attrs):
            values = dict(attrs)
            if values.get("id") in ("captions","edit-captions"):
                controls.append(values)

    controls = []
    page = Path(__file__).resolve().parents[1]/"chomp/studio/static/index.html"
    Controls().feed(page.read_text(encoding="utf-8"))
    assert len(controls)==2
    assert all(row["role"]=="switch" and "checked" not in row for row in controls)
    assert ClipControl.parse({}).captions is False
    profile=extract("Captions must be included.")["profile"]
    with pytest.raises(ValueError,match="captions"):
        check(profile,ClipControl(),None)
    check(profile,ClipControl(captions=True),None)


def test_portable_launcher_finds_installed_model_pairs(tmp_path,monkeypatch):
    portable = tmp_path/"portable"
    existing = tmp_path/"installed"
    for key in ("CHOMP_STORY_MODELS","CHOMP_LLAMA_SERVER","CHOMP_YOLOX","CHOMP_STUDIO_MINILM"):
        monkeypatch.setenv(key,"")
    monkeypatch.setenv("PATH","")
    monkeypatch.setattr(start_studio,"ROOTS",(portable,existing))
    folder = existing/"models/story"
    folder.mkdir(parents=True)
    for pair in PAIRS.values():
        for name in pair:
            (folder/name).touch()
    (existing/"llama").mkdir()
    (existing/"llama/llama-server.exe").touch()
    start_studio.discover()
    assert installed()=={"runtime": True, "models":{"4b":True,"9b":True}}
    (folder/"mmproj-F16.gguf").unlink()
    assert installed()["models"]=={"4b":True,"9b":False}
