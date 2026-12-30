"""Offline R03: actual source-clock frame reach, equal packet image allowance.

Replays current strict timeline scout's planner with frozen R02 motion proxies;
no provider/model execution, no candidate or production scoring changes. Both
fixtures' packets are fixed and decoded before opening either label file.
"""
import argparse
from collections import Counter
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chomp import batch_director
from chomp.batch_vision import sheet
from chomp.clipcontrol import ClipControl
from chomp.director.provider import Response
from chomp.models import TranscriptSegment


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    with path.open("rb") as f:
        from hashlib import file_digest
        return file_digest(f, "sha256").hexdigest()


class NoInference:
    """Only permits the real scout to finish constructing prompts."""
    timeline = True
    fingerprint = {"provider":"offline_no_inference"}
    def complete_structured_frames(self, *args, **kwargs):
        return Response("response_received", decision={"events":[]})


def plan(root, *, legacy_tail=False):
    trace = read(root / "stock-trace.json")
    source = root / "fixture.mp4"
    assert "sha256:" + digest(source) == trace["identity"]["source_id"]
    duration = trace["identity"]["duration_ms"]
    speech = read(root / "fixture-transcript.json")["segments"]
    observations = trace["observations"]
    # Frozen automatic motion/scene_transition share a uniform-luma-difference
    # producer. Their interval-start is the proxy time, NOT a decoded frame PTS.
    # No displacement/YOLOX evidence is available in these R02 traces.
    vision = {"frames":[[o["start_ms"],o["strength"],0,[]] for o in observations
                        if o["modality"] in {"motion","scene_transition"}], "detector":None}
    segments = [TranscriptSegment(s["start_ms"],s["end_ms"],s["text"],s.get("speaker_id")) for s in speech]
    req = ClipControl(mode="STORY",min_ms=6000,max_ms=45000,reasoning_calls=8)
    packets = []
    def options(_req, anchors, bursts):
        packets.append({"visual_anchors":list(anchors),"visual_bursts":sorted(bursts)})
        return {}  # stock: no ROI/detail/tail trial
    def capture(_path, times, end, *, individual=False, **kwargs):
        assert individual and not kwargs
        packets[-1].update(requested=sorted(set(times)),hi=end)
        return {f"F{i}":[t,t+1] for i,t in enumerate(sorted(set(times)))}, []
    # This pass captures requested timestamps and exact speech-ID inclusion,
    # not a real provider packet. Decode timestamps independently below.
    legacy = (patch.object(batch_director,"_scene_count",lambda left,right,width: (right-left+width-1)//width)
              if legacy_tail else nullcontext())
    with legacy, patch.object(batch_director,"trial_options",options), patch.object(batch_director,"sheet",capture):
        report = batch_director.direct(NoInference(),source,(0,duration),segments,vision,req,[],lambda *a,**k:None,lambda *a:False)
    assert len(packets)==len(report["packets"])
    for p,r in zip(packets,report["packets"],strict=True):
        p.update(central=r["central"],context=r["range"],speech_ids=sorted(i for i in r["evidence"] if i.startswith("T")),
                 merged_tail_sample_ms=r.get("merged_tail_sample_ms"))
        lo,hi=p["context"]
        count=min(18,max(8,(hi-lo)//2500))
        overview={lo+j*(hi-lo)//count for j in range(count)}
        anchors=p["visual_anchors"]
        assert set(p["requested"]) == overview | set(p["visual_bursts"])
        # One independent audio-led nomination displaces the weakest visual
        # burst only if well separated from all visual anchors. Keep overview
        # and stronger bursts. No detector, labels, or values from event IDs.
        audio=sorted((o for o in observations if o["modality"]=="acoustic_measurement"),
                     key=lambda o:(-o["strength"],o["start_ms"]))
        at=lambda o:(o["start_ms"]+o["end_ms"])//2
        candidate=next((o for o in audio if p["central"][0]<=at(o)<p["central"][1]
                        and all(abs(at(o)-t)>=4500 for t in anchors)),None) if anchors else None
        burst=lambda t:{max(lo,min(hi-1,t+d)) for d in (-250,0,250)}
        weak=burst(anchors[-1]) if candidate else set()
        keep=overview | set().union(*(burst(t) for t in anchors[:-1])) if candidate else set(p["requested"])
        if p["merged_tail_sample_ms"] is not None:
            keep.add(p["merged_tail_sample_ms"])
        candidates=burst(at(candidate)) if candidate else set()
        p.update(kept_requested=sorted(keep),weak_requested=sorted(weak-keep),
                 proposed_requested=sorted(candidates),audio_anchor=at(candidate) if candidate else None,
                 audio_observation_id=candidate["id"] if candidate else None)
    return source,duration,speech,packets


def realize(source,duration,speech,packets):
    # Single shared decode of all requested instants, then select actual images
    # by original packet membership. Same sheet decoder, same image format;
    # this avoids re-decoding the overlapping 135s windows in both arms.
    times={t for p in packets for t in p["requested"]+p["proposed_requested"]}
    assert len(times)<=120, "Deliberately bounded shared decode"
    started=perf_counter()
    frames,images=sheet(source,times,duration,individual=True)
    elapsed=perf_counter()-started
    rows=list(frames.trace["frames"].values())
    for p in packets:
        hi=p["hi"]
        def matched(requests):
            wanted=set(requests)
            return {r["at_ms"]:r["image_index"] for r in rows if r["at_ms"]<hi and wanted.intersection(r["requested_ms"])}
        stock=matched(p["requested"])
        kept=matched(p["kept_requested"])
        assert set(kept)<=set(stock)
        removable=sorted(set(stock)-set(kept))
        replacement=matched(p["proposed_requested"])
        # Use ACTUAL distinct decoded PTS. If fewer novel frames are available,
        # retain the displaced stock frames. Never inflate the packet allowance.
        new=sorted(set(replacement)-set(stock),key=lambda t:(abs(t-p["audio_anchor"]),t))[:len(removable)] if p["audio_anchor"] is not None else []
        alternative=sorted((set(stock)-set(removable[:len(new)]))|set(new))
        assert len(stock)==len(alternative)
        by_at={r["at_ms"]:r for r in rows}
        p.update(stock_frames=sorted(stock),alternative_frames=alternative,
                 stock_sha256=[sha256(images[stock[t]]).hexdigest() for t in sorted(stock)],
                 alternative_sha256=[sha256(images[by_at[t]["image_index"]]).hexdigest() for t in alternative],
                 removed=removable[:len(new)],inserted=sorted(new))
    return {"fixture":source.parent.name,"source_sha256":digest(source),"duration_ms":duration,
            "decoded_frames":frames.trace["decoded_frames"],"union_requested":len(times),"union_actual_images":len(images),
            "shared_decode_seconds":round(elapsed,3),"packets":packets,"speech":speech}


def evaluate(frozen,root):
    label_bytes=(root/"labels.json").read_bytes()
    label_hash=sha256(label_bytes).hexdigest()
    assert label_hash==read(root/"label-freeze.json")["sha256"]
    labels=json.loads(label_bytes)["events"]
    packets=frozen.pop("packets");speech=frozen.pop("speech")
    by_id={f"T{i}":s for i,s in enumerate(speech)}
    result=[]
    for label in labels:
        core=label.get("core_ms") or label.get("interval_ms") or label.get("window_ms")
        if not core:
            result.append({"id":label["id"],"label":label["label"],"core_unavailable":True});continue
        a,b=core
        def overlaps(o):return o["start_ms"]<b and a<o["end_ms"]
        words={k:sum(overlaps(w) for w in s.get("words",[])) for k,s in by_id.items() if overlaps(s)}
        hit={}
        for i,p in enumerate(packets):
            # Count timed words in fully included, untruncated T IDs; the words
            # inside a >450-char T row are not assumed transmitted verbatim.
            asr={k:words[k] for k in p["speech_ids"] if k in words and len(by_id[k]["text"])<=450}
            truncated=[k for k in p["speech_ids"] if k in words and len(by_id[k]["text"])>450]
            stock=[t for t in p["stock_frames"] if a<=t<b]
            alt=[t for t in p["alternative_frames"] if a<=t<b]
            if stock or alt or asr or truncated:
                hit[str(i+1)]={"central_contains_core_start":p["central"][0]<=a<p["central"][1],
                               "stock_frame_ms":stock,"alternative_frame_ms":alt,
                               "fully_included_speech_ids":asr,"truncated_speech_ids":truncated}
        result.append({"id":label["id"],"label":label["label"],"core_ms":core,"source_timed_words":sum(words.values()),"packets":hit})
    def repeated(field):
        counts=Counter(v for p in packets for v in p[field]);return {"total":sum(counts.values()),"unique":len(counts),"repeated_exposures":sum(counts.values())-len(counts)}
    frozen.update(label_sha256=label_hash,events=result,packet_counts={s:repeated(s) for s in ("stock_frames","alternative_frames","speech_ids")},
                  packets=packets,model_calls=0,production_scoring_changed=False)
    return frozen


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkpoint_parent",type=Path)
    parser.add_argument("--legacy-tail",action="store_true",help="Replay pre-coalescing central scene count for these fixed full-scope fixtures")
    args=parser.parse_args()
    root=args.checkpoint_parent
    fixtures=[root/"r02-1-checkpoint",root/"r02-2-checkpoint"/"irl"]
    results=[realize(*plan(path,legacy_tail=args.legacy_tail)) for path in fixtures]  # Fixed before label access.
    print(json.dumps([evaluate(r,path) for r,path in zip(results,fixtures,strict=True)],indent=2))
