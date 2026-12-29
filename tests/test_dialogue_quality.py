from chomp.batch import Cut, LAUNCH, dialogue_risk, dialogue_score, schedule
from chomp.dialogue import edge_warnings, windows
from chomp.models import TranscriptSegment


def test_launch_requires_performance_context_and_exchange_brief():
    brief = "Prefer interactions"
    intro = "Welcome our guest for a verse over this beat. Take it away!"
    lead = Cut(0,18000,8000,100,"story","intro")
    other = Cut(20000,40000,26000,80,"story","discussion")
    assert dialogue_risk(intro,brief) == LAUNCH
    assert schedule([dialogue_score(lead,intro,brief),other],1) == [other]
    assert dialogue_risk(intro + " She won.",brief) != LAUNCH
    assert dialogue_score(lead,intro,"Prefer interactions and music") == lead
    assert dialogue_score(lead,"Will you marry me? Let's do it!",brief) == lead


def test_quiet_reaction_remains_available_and_music_is_exempt():
    clip = Cut(0,20000,16000,100,"story","long reaction")
    lines = [TranscriptSegment(0,3000,"Really?"),TranscriptSegment(16000,20000,"Yes!")]
    ranked = dialogue_score(clip,"Really? Yes!","Prefer interactions",lines)
    assert ranked.value < clip.value
    assert schedule([ranked],1) == [ranked]
    assert (ranked.start,ranked.end) == (clip.start,clip.end)
    for brief in ("Prefer quiet reactions and interactions","Prefer music and interactions",
                  "Prefer interactions and visual payoffs"):
        assert dialogue_score(clip,"Really? Yes!",brief,lines) == clip
    lines.insert(1,TranscriptSegment(8000,10000,"Are you sure?"))
    assert dialogue_score(clip,"Really? Are you sure? Yes!","Prefer interactions",lines) == clip


def test_gap_compares_only_sorted_overlapping_speech_inside_cut():
    clip = Cut(30000,50000,38000,100,"story","answer")
    lines = [TranscriptSegment(60000,61000,"After."),
             TranscriptSegment(29000,32000,"What?"),
             TranscriptSegment(0,1000,"Before.")]
    assert dialogue_score(clip,"What?","Prefer exchanges",lines) == clip
    lines.insert(0,TranscriptSegment(47000,52000,"Yes."))
    assert dialogue_score(clip,"What? Yes.","Prefer exchanges",lines).value == 79
    lines.append(TranscriptSegment(31000,48000,"I was wondering."))
    assert dialogue_score(clip,"What? I was wondering. Yes.","Prefer exchanges",lines) == clip


def test_short_hesitation_warns_without_disallowing_the_cut():
    lines = [(0,2500,"What happened?"),(2600,5000,"I thought"),(5700,8200,"we were done.")]
    data = [TranscriptSegment(*v) for v in lines]
    assert edge_warnings(data,0,5000)
    assert edge_warnings(data,5700,8200)
    assert windows(dict(enumerate(lines)),{"E":{"turn_id":1}},(4500,5500),5000)
    assert not edge_warnings(data[:2]+[TranscriptSegment(6800,8200,"another topic.")],0,5000)
    assert not edge_warnings([TranscriptSegment(0,5000,"I thought.")]+data[2:],0,5000)
