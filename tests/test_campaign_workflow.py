"""Synthetic, abbreviated cases based on the eight supplied campaign examples."""
import pytest

from chomp.studio.campaign import validate, check
from chomp.studio.campaign_import import extract, import_page
from chomp.clipcontrol import ClipControl


@pytest.mark.parametrize("brief,expected,review",[
    ("Emiru or ExtraEmily central. Include #fortnitecreative #uefn. English text.",{"hashtags":["#fortnitecreative","#uefn"]},"language"),
    ("BWW logo throughout. Include #bwwpartner.",{"hashtags":["#bwwpartner"]},"branding"),
    ("JBL watermark throughout. Include #Clix.",{"hashtags":["#Clix"]},"branding"),
    ("Source https://youtu.be/abcdefghijk\nStream from 2:46:29 onward. TikTok only.",{"range":[9989000,None]},"platform"),
    ("Instagram Reels only. Include #LaurenHamden and @LaurenHamden.",{"mentions":["@LaurenHamden"]},"account"),
    ("Include #Lacy. AI is allowed. AI is prohibited.",{"hashtags":["#Lacy"]},"uses of AI"),
    ("Creator footage including hook. Include #Fortnite. No logos.",{"hashtags":["#Fortnite"]},"originality"),
    ("Yugi central. Include #Yugi2x. 250k views. No AI-generated videos.",{"hashtags":["#Yugi2x"]},"payout"),
])
def test_campaign_examples(brief,expected,review):
    result=extract(brief)
    profile=validate(result["profile"])
    settings={row["field"]:row["value"] for row in result["settings"]}
    assert all(settings.get(k)==v for k,v in expected.items())
    assert any(review in s for s in profile["unresolved_questions"])
    if "Lacy" in brief:
        with pytest.raises(ValueError,match="conflicting"):
            check(profile,ClipControl(),None)


def test_public_link_settings_and_source(monkeypatch):
    from contextlib import contextmanager
    class Page:
        def getheader(self,*a):
            return "text/html"
        def read(self,n):
            return b"""<p>Source <a href="https://youtu.be/abcdefghijk">recording</a></p>
            <p>Clips minimum 15 seconds. Maximum duration 45 seconds.</p>
            <p>Video resolution 1080x1920. Original audio only. Use upper captions.</p>
            <p>Must show streamer on top. Deliver 20 clips.</p>"""
    @contextmanager
    def fetch(url, timeout):
        yield Page(),url
    monkeypatch.setattr("chomp.studio.campaign_import.open_media",fetch)
    result=import_page("https://example.com/campaign?token=private")
    profile=validate(result["profile"])
    assert "private" not in str(profile)
    settings = {s["field"]:s["value"] for s in result["settings"]}
    assert settings==dict(duration=[15,45],aspect="9:16",resolution=1080,layout="facecam-gameplay",
                          count=20,source="https://www.youtube.com/watch?v=abcdefghijk",
                          audio="original",effects=False,captions=True,position="upper")

