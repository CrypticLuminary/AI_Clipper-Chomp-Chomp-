"""Count-constrained editing of completed recordings, on the original media clock."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, replace
from statistics import median
import re
from time import perf_counter

from .artifacts import artifact_key
from .models import Candidate, TranscriptSegment
from .signals import final_evidence, nearby_text, contained_speech


@dataclass(frozen=True)
class Cut:
    start: int
    end: int
    anchor: int
    value: float
    method: str
    reason: str
    citations: tuple = ()
    mood: str = "off"
    headline: str | None = None


LYRICS = "Possible lyrics, verify spoken exchange"
INTRO = "Check performance intro for a complete exchange"
LAUNCH = "Performance intro ends on a launch cue. Verify that the payoff is included."


def exchange_brief(instructions):
    if not re.search(r"\b(?:arguments?|confrontations?|disagreements?|interactions?|exchanges?)\b",
                     instructions or "",re.I):
        return False
    return not re.search(r"\b(?:songs?|music|performances?|rap|lyrics?|introductions?)\b",instructions,re.I)


def dialogue_risk(text, instructions):
    """A weak fit for an exchange brief. Keep the option if alternatives run out."""
    if not exchange_brief(instructions):
        return None
    words = set(re.findall(r"[a-z]+",text.lower()))
    if len(words & {"music","lyrics","verse","chorus","melody","cadence","rap","rhymes","beat"}) >= 2:
        if re.search(r"\b(?:introduce|welcome|give it up for|up next)\b",text,re.I):
            if re.search(r"\b(?:let['’]s (?:do it|begin|get started)|take it away|here we go)[!.\s]*$",text,re.I):
                return LAUNCH
            return INTRO
        if len(text.split()) >= 45 and not re.search(r"[?.]",text):
            return LYRICS
    return None


def dialogue_score(cut, spoken, instructions, speech=()):
    risk = dialogue_risk(spoken,instructions)
    # One quality grade is 20 points. Keep every option available for review.
    penalty = {LYRICS: 21, LAUNCH: 21, INTRO: 10}.get(risk,0)
    if (speech and exchange_brief(instructions)
            and not re.search(r"\b(?:visuals?|silent|silence|quiet|pauses?|non[- ]?verbal)\b",instructions,re.I)):
        # One internal gap dominates the exchange. A visual reaction or missing
        # ASR is possible, so never reject or trim the interval on this basis.
        covered = cut.start
        spans = sorted((max(cut.start,s.start_ms),min(cut.end,s.end_ms)) for s in speech
                       if s.start_ms < cut.end and s.end_ms > cut.start and s.text.strip())
        for start, end in spans:
            gap = start - covered
            if covered > cut.start and gap > 8000 and gap * 2 > cut.end - cut.start:
                penalty = max(penalty, 21)
                break
            covered = max(covered, end)
    return replace(cut,value=cut.value-penalty) if penalty else cut


def schedule(options, count, overlap=False):
    """Maximum total utility at the largest feasible cardinality <= count."""
    cuts = sorted(options, key=lambda c: (c.end, c.start, -c.value))
    if not count or not cuts:
        return []
    if overlap:
        # One representative per moment, even when two nearby moments can share context.
        result = []
        for c in sorted(cuts, key=lambda c: -c.value):
            if all(abs(c.anchor - p.anchor) >= min(1500, (p.end-p.start)//3, (c.end-c.start)//3)
                   and (c.start, c.end) != (p.start, p.end) for p in result):
                result.append(c)
                if len(result) == count:
                    break
        if len(result) < count:
            used = {(c.start, c.end) for c in result}
            for c in sorted(cuts, key=lambda c: -c.value):
                if (c.start, c.end) not in used:
                    result.append(c)
                    used.add((c.start, c.end))
                    if len(result) == count:
                        break
        return result
    ends = [c.end for c in cuts]
    prev = [bisect_right(ends, c.start) for c in cuts]
    n = len(cuts)
    old = [0.] * (n + 1)
    trace = []
    for _ in range(count):
        scores = [float("-inf")] * (n + 1)
        chosen = bytearray(n + 1)
        for i, c in enumerate(cuts, 1):
            take = c.value + old[prev[i-1]]
            if take > scores[i-1]:
                scores[i], chosen[i] = take, 1
            else:
                scores[i] = scores[i-1]
        if scores[n] == float("-inf"):
            break
        trace.append(chosen)
        old = scores
    result, i = [], n
    for chosen in reversed(trace):
        while not chosen[i]:
            i -= 1
        result.append(cuts[i-1])
        i = prev[i-1]
    return sorted(result, key=lambda c: -c.value)


def split_pauses(segments):
    """Whisper can put several seconds of silence inside a single utterance."""
    for segment in segments:
        if not segment.words:
            yield segment
            continue
        words = []
        def emit():
            return TranscriptSegment(words[0].start_ms, max(w.end_ms for w in words),
                                     " ".join(w.text.strip() for w in words), segment.speaker_id, tuple(words))
        for word in segment.words:
            if words and (word.start_ms-words[-1].end_ms >= 3000 or
                          (word.start_ms-words[-1].end_ms >= 400 and words[-1].text.rstrip().endswith((".", "?", "!")))):
                yield emit()
                words = []
            words.append(word)
        yield emit()


def speech_cuts(segments, req, root, states, original_ends=()):
    if not segments:
        return
    lefts = [s.start_ms for s in segments]
    low, high = req.bounds
    vectors = None
    queries = ["An unexpected turn, surprise, panic, laughter or a sudden realization.",
               "A question leads to an answer, explanation or discovery.",
               "A challenge, confrontation, mistake or surprising reaction."]
    focus = [*req.preferred_topics, req.instructions.strip()]
    focus = [q for q in focus if q]
    if root:
        try:
            from .evolution_memory import MiniLM
            model = MiniLM(root, 8)
            vectors = model.encode([s.text for s in segments])
            matches = vectors @ model.encode(queries + focus).T
            states["language"] = model.fingerprint
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            vectors = None
            states["language"] = {"state": "failed", "reason": str(exc)}
    for i, first in enumerate(segments):
        # Prefer a natural break or a change of topic. Keep short answers with their question.
        gap = first.start_ms - segments[i-1].end_ms if i else 5000
        opening = min(1., max(0, gap) / 2400)
        if vectors is not None and i:
            opening += max(0., .5 - float(vectors[i] @ vectors[i-1]))
        best = []
        for j in range(i, min(i+32, bisect_right(lefts, first.start_ms+high))):
            last = segments[j]
            length = last.end_ms - first.start_ms
            if length > high or (j > i and last.start_ms - segments[j-1].end_ms > 7000):
                break
            if length < low:
                continue
            block = segments[i:j+1]
            pair = any("?" in s.text for s in block[:-1])
            gap_after = segments[j+1].start_ms - last.end_ms if j+1 < len(segments) else 4000
            closing = min(1., max(0, gap_after) / 1800)
            value = 26 + 6 * opening + 6 * closing + 7 * pair - 9 * last.text.rstrip().endswith("?")
            value -= 18 * abs(length - req.preferred) / high
            # Penalize combining separate conversations across a pause or carrying
            # a finished answer straight into a new question.
            value -= sum(min(8, max(0, b.start_ms-a.end_ms-1700)/320)
                         for a, b in zip(block, block[1:]))
            value += 12 * ("?" in first.text)
            # Avoid dragging an unrelated introduction into a new exchange or
            # ending immediately after its first question.
            if pair:
                question = next(s for s in block[:-1] if "?" in s.text)
                value -= min(10., (question.start_ms-first.start_ms)/1000)
                if last.end_ms-question.end_ms < 3500:
                    value -= 6
            value -= 7 * any("?" in s.text for s in block[2:] if s.start_ms-first.start_ms > 10000)
            value -= 6 * (len(block) == 1)
            if original_ends and last.end_ms not in original_ends:
                value -= 11
            # A short utterance following a pause often belongs to the answer.
            # Avoid cutting right before a single-word reply or a reaction.
            if j+1 < len(segments) and gap_after <= 4000 and len(segments[j+1].text.split()) <= 2:
                value -= 6
            if len(last.text.split()) < 3 and not last.text.rstrip().endswith((".", "!")):
                value -= 5
            if pair and length < min(12000, req.preferred * .6):
                value -= 8
            if length > req.preferred:
                value -= 14 * (length-req.preferred) / req.preferred
            value += min(6, j-i)
            method = "dialogue"
            if vectors is not None:
                sims = matches[i:j+1]
                value += 35 * float(sims[:, :len(queries)].max())
                if focus:
                    value += 60 * max(0., float(sims[:, len(queries):].max()))
                if j+1 < len(segments):
                    value += 7 * max(0., .5 - float(vectors[j] @ vectors[j+1]))
                method = "minilm"
            label = "Question and follow-up" if pair else "Dialogue across sentence boundaries"
            best.append(Cut(first.start_ms, last.end_ms, (first.start_ms + last.end_ms)//2, value,
                            method, label + (". MiniLM ranked the dialogue." if vectors is not None else ".")))
        yield from sorted(best, key=lambda c: -c.value)[:3]


def local_options(req, scope, segments, observations, vision, root, states, original_ends):
    left, right = scope
    low, high = req.bounds
    preferred = min(req.preferred, right-left)
    yield from speech_cuts(segments, req, root, states, original_ends)
    # Contrast each event with its own neighbourhood. Long action sequences need
    # a stronger change than a brief interruption during quiet conversation.
    peaks = {}
    def add(at, strength, kind):
        if left <= at < right:
            bucket = at // max(1500, low//2)
            scores = peaks.setdefault(bucket, {})
            if kind not in scores or scores[kind][0] < strength:
                scores[kind] = (strength, at)

    for obs in observations:
        if obs.modality in ("chat", "audio"):
            add(obs.start_ms, obs.strength, obs.modality)
    frames = vision["frames"]
    for i, (at, motion, shift, _) in enumerate(frames):
        base = median([r[1] for r in frames[max(i-10, 0):i+11]])
        change = max(0, (motion - base) / max(8, base))
        if change > .25:
            add(at, min(1., change/2), "picture")
        if shift >= .25:
            add(at, shift * .45, "objects")
    if vision.get("detector") and vision["sampling"] != "keyframes":
        from .yolox import disruptions
        for at, _, stable in disruptions([(row[0], row[3]) for row in frames]):
            # Abrupt interruptions need a short lead-in and enough time to see recovery.
            length = max(low, min(preferred, 8000))
            a = min(right-length, max(left, at-length//2))
            yield Cut(a, a+length, at, 20 + 1.65*stable, "yolox",
                      f"YOLOX lost and reacquired a subject after {stable} stable samples. Check for occlusion.")
    for group in peaks.values():
        strength, at = max(group.values())
        strength += .3 * (sum(s for s, _ in group.values()) - strength)
        for length, lead in ((preferred, .62), (preferred, .35), (max(low, min(preferred, 8000)), .5)):
            a = min(right-length, max(left, at-round(length*lead)))
            yield Cut(a, a+length, at, 12 + 27*strength - 4*abs(length-preferred)/high, "signal",
                      "Review the context around a change in " + ", ".join(sorted(group)) + ".")
    # Guaranteed feasible packing for an unrestricted source, even with zero signals.
    # Also seed clean runs around excluded speech so filtering cannot strand capacity.
    free = left
    for s in segments:
        if req.excluded_topics and not req.permits_text(s.text):
            yield from reserves(free, s.start_ms, low, preferred, req)
            free = max(free, s.end_ms)
    yield from reserves(free, right, low, preferred, req)


def reserves(left, right, low, preferred, req):
    if right-left < low:
        return
    for length in sorted({low, min(preferred, right-left)}):
        slots = min(req.clips, (right-left)//length)
        if req.allow_overlap:
            slots = min(req.clips, right-left-length+1)
        for k in range(slots):
            start = left + (right-left-length)*k//max(1, slots-1)
            yield Cut(start, start+length, start+length//2, 1 + length/preferred, "reserve",
                      "Count fallback. No strong event confirmed here.")


def _shadow_evidence(source, source_id, scope, vision, segments, transcript, requirements, strict):
    """Optional diagnostics never decide a stock cut or hide selector failure."""
    result = {"evidence_shadow_status": {"state": "available", "errors": []}}
    state = result["evidence_shadow_status"]

    def attempt(stage, fn):
        try:
            return fn()
        except InterruptedError:
            raise
        except Exception as exc:
            # No raw exception text: provider or file details can be sensitive.
            state["state"] = "degraded"
            state["errors"].append({"stage": stage, "error_type": type(exc).__name__})
            return None

    def audio_audit():
        from .evidence_audio import inspect_audio_clock
        audit_scope = (scope[0], min(scope[0] + 5000, scope[1]))
        receipt = inspect_audio_clock(source, source_id, audit_scope, requirements.audio_stream)
        if not isinstance(receipt, dict):
            raise TypeError("Invalid audio receipt")
        artifact_key(receipt)
        return receipt

    audio_clock = attempt("native_audio_clock", audio_audit)
    if audio_clock is not None:
        result["native_audio_clock_audit"] = audio_clock
        if audio_clock.get("coverage_status") == "partial_or_unknown":
            state["state"] = "degraded"
            state["errors"].append({"stage": "native_audio_clock", "error_type": "PartialOrUnknownCoverage"})

    def make_index():
        from .evidence_index import build_index
        index = build_index(source_id, scope, vision, segments, requirements.audio_stream,
                            audio_clock=audio_clock, boundary_speech=transcript)
        view = index.as_dict()
        artifact_key(view)
        return index, view

    index_pair = attempt("observation_index", make_index)
    if index_pair is not None:
        shadow_index, result["observation_index"] = index_pair
        visual_state = result["observation_index"].get("coverage", {}).get("visual", {}).get("state")
        if visual_state in {"partial_or_unknown", "ambiguous_clock_epoch"}:
            state["state"] = "degraded"
            state["errors"].append({"stage": "observation_index", "error_type": "PartialOrAmbiguousVisualClock"})
        if strict:
            def menu():
                from .evidence_constructor import construct_candidates
                lower, upper = max(6000, requirements.bounds[0]), min(45000, requirements.bounds[1])
                if lower > upper:
                    return {"status": "unsupported_shadow_bounds"}
                view = construct_candidates(shadow_index, min_ms=lower, max_ms=upper).as_dict()
                artifact_key(view)
                return view
            candidates = attempt("shadow_constructor", menu)
            if candidates is not None:
                result["shadow_candidate_menu"] = candidates
    return result


def plan(*, source, source_id, duration, cache, transcript, observations, requirements, config,
         provider, tick, weights=None):
    from .batch_vision import scan
    strict = requirements.mode == "STORY"
    if strict and requirements.clips and not provider:
        raise ValueError("Story editing requires a Director model. No draft cuts were substituted.")
    started = perf_counter()
    scope = requirements.source_range(duration)
    states = {"language": {"state": "not_configured"}}
    segments = sorted(split_pauses(contained_speech(transcript, *scope)), key=lambda s: s.start_ms)
    vision = {"frames": []}
    if requirements.dialogue_only:
        if not segments:
            raise ValueError("Dialogue review needs speech in this range. Enable transcription or provide a transcript.")
        states["vision"] = {"state":"disabled_for_dialogue"}
    elif requirements.clips:
        try:
            vision = scan(source, source_id, scope, cache, tick, weights)
            states["vision"] = {"state": "available", "frames": len(vision["frames"]),
                                "sampling": vision["sampling"], "detector": vision["detector"]}
        except InterruptedError:
            raise
        except (ImportError, RuntimeError, ValueError, OSError) as exc:
            states["vision"] = {"state": "failed", "reason": str(exc)}
    from .evidence_clock import enabled
    shadow_report = _shadow_evidence(source, source_id, scope, vision, segments, transcript, requirements, strict) if enabled() else {}
    tick("finding_stories")
    cuts = {}
    ordered = sorted(split_pauses(transcript), key=lambda s: s.start_ms)
    starts = [s.start_ms for s in ordered]
    ends = []
    for s in ordered:
        ends.append(max(s.end_ms, ends[-1] if ends else 0))

    def offer(c):
        requirements.check_span(c.start, c.end, duration)
        key = (c.start, c.end)
        if key in cuts and cuts[key].value >= c.value:
            return
        speech = ordered[bisect_right(ends, c.start):bisect_left(starts, c.end)]
        if requirements.excluded_topics and not requirements.permits_text(" ".join(s.text for s in speech)):
            return False
        # Avoid entering or leaving mid-sentence when there is a clean alternative.
        split = sum(s.start_ms < edge < s.end_ms for s in speech for edge in key)
        if split and c.method != "director":
            c = replace(c, value=c.value - split*6)
        if c.method == "story" and requirements.dialogue_only:
            spoken = " ".join(s.text for s in speech if c.start <= s.start_ms and s.end_ms <= c.end)
            c = dialogue_score(c,spoken,requirements.instructions,speech)
        if key not in cuts or c.value > cuts[key].value:
            cuts[key] = c
            return True
        return False

    if requirements.clips and not strict:
        for c in local_options(requirements, scope, segments, observations, vision, config.embeddings, states,
                               {s.end_ms for s in transcript}):
            offer(c)
    reasoning = {"state": "local_only"}
    if provider and requirements.clips:
        from .batch_director import direct
        if getattr(provider,"dialogue_cache",None):
            provider.source_id = source_id
        initial_hits = getattr(provider,"cache_hits",0)
        reasoning = direct(provider, source, scope, segments, vision, requirements, list(cuts.values()), tick, offer, embeddings=config.embeddings)
        reasoning["cache_hits"] = getattr(provider,"cache_hits",0)-initial_hits
    tick("optimizing_boundaries", candidates=len(cuts))
    options = cuts.values()
    if strict and requirements.allow_overlap:
        # Only shared-context edits need explicit beat exclusion. Disjoint
        # intervals cannot share a cited instant. Keep all their alternatives
        # for the DP, since the top-scoring one may block a second story.
        distinct, used = [], set()
        for cut in sorted(options, key=lambda c: -c.value):
            beats = {cut.anchor, cut.citations[2][1]}
            if not used.intersection(beats):
                distinct.append(cut)
                used.update(beats)
        options = distinct
    chosen = schedule(options, requirements.clips, requirements.allow_overlap)
    records = []
    for cut in chosen:
        evidence, speech = final_evidence(observations, transcript, cut.start, cut.end)
        candidate = Candidate(cut.start, cut.end, cut.anchor, evidence, nearby_text(speech, cut.start, cut.end),
                              ranking_method="batch_" + cut.method, score=round(min(100., max(0., cut.value)), 2),
                              rationale=cut.reason, missing_context=cut.method not in {"director", "story"})
        candidate.validate(duration)
        records.append((candidate, {"candidate_id": artifact_key([source_id, cut.start, cut.end])[:24],
            "candidate": candidate.to_dict(), "boundary": {"start_ms": cut.start, "end_ms": cut.end,
            "method": cut.method, "citations": cut.citations, "mood":cut.mood},
            "judgment": {"title":cut.headline} if cut.headline else None, "decision": "selected"}))
    report = {"schema_version": "chomp-batch/1", "availability": states, "reasoning": reasoning,
              "pool_size": len(cuts), "source_id": source_id, "scope": scope,
              "options": [[c.start, c.end, round(c.value, 2), c.method] for c in cuts.values()],
              "timing": {"batch_seconds": round(perf_counter()-started, 3)}}
    report.update(shadow_report)
    if strict:
        # Local frame/utterance labels may change between review packets.
        # A payoff key tracks identical cited instants, not semantic similarity.
        selected = {(c.start, c.end) for c in chosen}
        eligible = {(c.start, c.end) for c in options}
        report["story_selection"] = [
            {"interval": [c.start, c.end], "turn_ms": c.anchor, "payoff_ms": c.citations[2][1],
             "payoff_id": artifact_key([source_id, "payoff", c.citations[2][1]])[:24],
             "status": "selected" if key in selected else
                       "shared_beat" if key not in eligible else "not_scheduled"}
            for key, c in cuts.items()]
    return records, [c for c, _ in records], report
