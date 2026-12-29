"""Strict Story admission and scheduling on source-clock evidence."""
from itertools import combinations
from pathlib import Path
from random import Random

import pytest

from chomp import batch_director, batch_vision
from chomp.batch import Cut, plan
from chomp.clipcontrol import ClipControl
from chomp.director.provider import Response
from chomp.evolution import EvolutionConfig
from chomp.models import TranscriptSegment
from chomp.story import reviewed_cut


def edit(event, setup, turn, payoff, end, quality=4):
    return dict(event=event, decision="complete", setup=setup, turn=turn, payoff=payoff,
                end=end, quality=quality, story="A prediction comes true and the host reacts.")


def test_mixed_citations_must_cover_the_spoken_turn():
    # Saved 9B review. F14 is 257 ms into a 5.44-second utterance. Snapping
    # formerly stretched this half-second frame selection to 10.88 seconds.
    evidence = {"F12": [150267, 150268], "T8": [150510, 155950],
                "F13": [150517, 150518], "F14": [150767, 150768], "F15": [156900, 156901]}
    speech = [TranscriptSegment(145070, 150510, "Setup."), TranscriptSegment(150510, 155950, "Turn.")]
    event = dict(at=150510, turn_id="T8", interest=4)
    row = edit("E0", "F12", "T8", "F13", "F14")
    args = event, evidence, (114000, 168000), ClipControl(mode="STORY"), speech
    with pytest.raises(ValueError, match="end_before_cited_speech"):
        reviewed_cut(row, *args)
    # A cited ending after the line is legitimate. Preserve the opening speech.
    cut = reviewed_cut(dict(row, end="F15"), *args)
    assert (cut.start, cut.end) == (145070, 156901)


def test_a_short_visual_event_cannot_borrow_speech_to_satisfy_minimum():
    evidence = {"F0": [4500, 4501], "F1": [4800, 4801], "F2": [4900, 4901]}
    event = dict(at=4800, turn_id="F1", interest=4)
    with pytest.raises(ValueError, match="incomplete_within_limits"):
        reviewed_cut(edit("E0", "F0", "F1", "F2", "F2"), event, evidence, (0, 10000),
                     ClipControl(mode="STORY"), [TranscriptSegment(100, 9700, "Unrelated speech.")])


def test_overlapping_speakers_cannot_substitute_for_a_nominated_turn():
    evidence = {"T0": [0, 1000], "T1": [1200, 4000], "T2": [2000, 3000], "T3": [5000, 8000]}
    event = dict(at=2000, turn_id="T2", interest=5)
    with pytest.raises(ValueError, match="changed_event"):
        reviewed_cut(edit("E0", "T0", "T1", "T3", "T3"), event, evidence, (0, 8000),
                     ClipControl(mode="STORY"), [])


def story_plan(monkeypatch, overlap, count):
    # A stronger, long alternative A spans both B and C. A and B cite
    # the same payoff. B+C are the only feasible pair without overlap.
    lines = [TranscriptSegment(i * 2000, i * 2000 + 1800, f"Line {i}.") for i in range(9)]
    replies = iter([
        {"events": [dict(turn=turn, change="The prediction came true.", interest=5)
                    for turn in ("T1", "T2", "T6")]},
        {"edits": [edit("E0", "T0", "T1", "T3", "T7", quality=5),
                   edit("E1", "T0", "T2", "T3", "T3"),
                   edit("E2", "T4", "T6", "T7", "T8")]},
    ])

    class Director:
        fingerprint = {"provider": "fixture"}

        def complete_structured_frames(self, *args, **kwargs):
            return Response("response_received", decision=next(replies))

    monkeypatch.setattr(batch_vision, "scan", lambda *args: dict(frames=[], sampling="test", detector=None))
    req = ClipControl(mode="STORY", clips=count, allow_overlap=overlap, reasoning_calls=2)
    return plan(source=Path("test"), source_id="source", duration=20000, cache=None,
                transcript=lines, observations=[], requirements=req, config=EvolutionConfig(),
                provider=Director(), tick=lambda *args, **kwargs: None)


@pytest.mark.parametrize("overlap, count, expected", [
    (False, 2, [4000, 12000]),
    (False, 1, [2000]),
    (True, 3, [2000, 12000]),
])
def test_strict_scheduling_keeps_feasible_alternatives(monkeypatch, overlap, count, expected):
    records, selected, report = story_plan(monkeypatch, overlap, count)
    assert sorted(c.anchor_ms for c in selected) == expected
    assert len({r["boundary"]["citations"][2][1] for _, r in records}) == len(selected)
    assert report["reasoning"]["calls"] == 2 and report["pool_size"] == 3
    first, second, third = report["story_selection"]
    assert first["payoff_id"] == second["payoff_id"] != third["payoff_id"]
    assert second["status"] == ("shared_beat" if overlap else
                                "selected" if count == 2 else "not_scheduled")


def test_nonoverlap_story_scheduling_matches_exhaustive_search(monkeypatch):
    """Stress exact beat collisions on a deliberately coarse source clock."""
    rng = Random(1219)
    tick = 3000
    monkeypatch.setattr(batch_vision, "scan", lambda *args: dict(frames=[], sampling="test", detector=None))

    def reviewed_pool(provider, source, scope, segments, vision, req, cuts, progress, offer, **kwargs):
        for cut in options.values():
            offer(cut)
        return {}

    monkeypatch.setattr(batch_director, "direct", reviewed_pool)
    for _ in range(1000):
        options = {}
        for _slot in range(8):
            start = rng.randrange(12)
            end = start + rng.randrange(2, 7)
            turn_slot = rng.randrange(start, end)
            payoff_slot = rng.randrange(turn_slot, end)
            turn = turn_slot * tick + 1
            payoff = payoff_slot * tick + 1
            beats = tuple((f"F{t}", t, t+1) for t in (start*tick, turn, payoff, end*tick-1))
            cut = Cut(start*tick, end*tick, turn, rng.randrange(60, 101, 10), "story", "Test", beats)
            if (start, end) not in options or cut.value > options[start, end].value:
                options[start, end] = cut
        count = rng.randrange(1, 6)
        # Each core instant is inside its cut. Disjoint cuts imply distinct beats.
        best = max((len(group), sum(c.value for c in group))
                   for n in range(count + 1) for group in combinations(options.values(), n)
                   if all(a.end <= b.start or b.end <= a.start for a, b in combinations(group, 2)))
        _, selected, _ = plan(source=Path("test"), source_id="source", duration=18*tick, cache=None,
                              transcript=[], observations=[], requirements=ClipControl(mode="STORY", clips=count),
                              config=EvolutionConfig(), provider=object(), tick=lambda *a, **kw: None)
        assert (len(selected), sum(c.score for c in selected)) == best
        assert all(a.end_ms <= b.start_ms or b.end_ms <= a.start_ms
                   for a, b in combinations(selected, 2))
