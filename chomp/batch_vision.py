"""Source-clock observations and model contact sheets for completed recordings."""
from pathlib import Path
from .artifacts import artifact_key, write_json, digest_file
import json
from .visual_evidence import FrameMap, crop_detail, record_packet, spare_slot
from .evidence_clock import enabled, coordinate, frame_receipt, native_sample, degraded_receipt


def scan(path, source_id, scope, cache, tick, weights=None):
    import av
    import numpy as np

    left, right = scope
    sparse = right - left > 900_000 and not weights
    clock_enabled = enabled()
    version = "batch-vision/4-clock4" if clock_enabled else "batch-vision/4"
    key = artifact_key([version, source_id, scope, digest_file(weights) if weights else None])
    dest = cache / "batch-vision" / (key + ".json")
    cache_error = None
    if dest.is_file():
        try:
            cached = json.loads(dest.read_text(encoding="utf-8"))
            if clock_enabled and (not isinstance(cached, dict) or not isinstance(cached.get("frames"), list)
                                  or cached.get("source_clock", {}).get("source_id") != source_id):
                raise ValueError("Experimental cache receipt invalid")
            return cached
        except InterruptedError:
            raise
        except Exception as exc:
            if not clock_enabled:
                raise
            cache_error = type(exc).__name__
    from .yolox import Detector, displacement
    detector = Detector(weights) if weights else None
    rows, last, previous = [], None, []
    clock_rows, missing_pts, decoded = [], 0, 0
    clock_errors, rounding_disagreements = [], 0
    previous_coordinate, previous_native = None, None
    duplicate_ids, duplicate_count, regression_count = set(), 0, 0
    rounded_end_excluded = None
    with av.open(str(path)) as container:
        origin = container.start_time or 0
        origin_present = container.start_time is not None
        stream = container.streams.video[0]
        stream_index = stream.index
        stream.thread_type = "AUTO"
        if sparse:
            stream.codec_context.skip_frame = "NONKEY"
        if left:
            container.seek(origin + left * 1000)
        target = left
        for frame in container.decode(stream):
            decoded += 1
            if frame.pts is None:
                missing_pts += 1
                continue
            # Shadow must preserve the stock floating projection and target decisions.
            at = round(frame.time * 1000 - origin / 1000)
            clock_valid = False
            if clock_enabled:
                try:
                    exact = coordinate(frame.pts, frame.time_base, origin)
                    if previous_coordinate is not None:
                        if exact < previous_coordinate:
                            regression_count += 1
                        elif exact == previous_coordinate:
                            duplicate_count += 1
                            if len(duplicate_ids) < 1024:
                                for pts, tb in (previous_native, (frame.pts, frame.time_base)):
                                    duplicate_ids.add(native_sample(source_id, stream_index, origin, pts, tb, [])["observation_id"])
                    previous_coordinate, previous_native = exact, (frame.pts, frame.time_base)
                    rounding_disagreements += at != round(exact)
                    clock_valid = True
                except InterruptedError:
                    raise
                except Exception as exc:
                    if not clock_errors:
                        clock_errors.append(type(exc).__name__)
            if at >= right:
                if clock_valid and left <= exact < right:
                    rounded_end_excluded = {"pts": frame.pts, "time_base": [frame.time_base.numerator, frame.time_base.denominator],
                                            "canonical_ms": [exact.numerator, exact.denominator], "stock_at_ms": at}
                break
            if at < target:
                continue
            if len(rows) % 100 == 0:
                tick("sampling_video", source_ms=at)
            requested_target = target
            target = at + 450 if sparse else target + 500
            pixels = frame.reformat(width=64, height=36, format="gray").to_ndarray().astype("int16")
            motion = 0 if last is None else float(np.abs(pixels - last).mean())
            boxes = detector.detect(frame.to_ndarray(format="bgr24")) if detector else []
            rows.append([at, round(motion, 3), round(displacement(previous, boxes), 4), boxes])
            if clock_valid:
                try:
                    sample = native_sample(source_id, stream_index, origin, frame.pts, frame.time_base, [requested_target])
                    sample.update(source_size=[frame.width, frame.height], stock_at_ms=at,
                                  exact_in_scope=left <= exact < right,
                                  motion_proxy=rows[-1][1], detector_displacement_proxy=rows[-1][2])
                    clock_rows.append(sample)
                except InterruptedError:
                    raise
                except Exception as exc:
                    if not clock_errors:
                        clock_errors.append(type(exc).__name__)
            last, previous = pixels, boxes
    result = {"sampling": "keyframes" if sparse else "approx_2fps", "frames": rows,
              "detector": "YOLOX-S" if detector else None}
    if clock_enabled:
        result["source_clock"] = {"schema": "chomp-scan-clock/1", "source_id": source_id,
            "state": "degraded" if clock_errors else "available", "errors": clock_errors,
            "stream_index": stream_index, "origin_us": origin, "origin_present": origin_present, "observations": clock_rows,
            "decoded_frames": decoded, "missing_pts_frames": missing_pts, "coverage": "sampled_points_only",
            "stock_rounding_disagreements": rounding_disagreements,
            "observed_pts_regressions": regression_count, "observed_duplicate_pts": duplicate_count,
            "ambiguous_presentation_ids": sorted(duplicate_ids), "ambiguity_id_limit_reached": len(duplicate_ids)>=1024,
            "scan_limit": "stock_early_end_assumes_monotonicity", "cache_read_error": cache_error,
            "rounded_end_excluded_native_point": rounded_end_excluded,
            "identity_scope": "presentation_coordinate_not_pixel_identity"}
    try:
        write_json(dest, result)
    except InterruptedError:
        raise
    except Exception as exc:
        if not clock_enabled:
            raise
        result["source_clock"]["cache_write_error"] = type(exc).__name__
    return result


def sheet(path: Path, times, end, *, individual=False, trial=None):
    """One decode per packet. A rounded timestamp identifies a still, not a duration."""
    import av
    import cv2
    import numpy as np
    from fractions import Fraction

    times = sorted(set(times))
    if not times or times[0] >= end or (trial and not individual):
        raise ValueError("Invalid frame sampling plan")
    start = times[0]
    frames = FrameMap()
    samples, canvases = [], []
    detail_source = tail = None
    trace = frames.trace
    trace.update(policy="adaptive-v1" if trial else "stock", requested_ms=times.copy(),
                 decoded_frames=0, frames={})
    with av.open(str(path)) as stream:
        origin = stream.start_time or 0
        offset = Fraction(origin, 1000)
        video = stream.streams.video[0]
        trace.update(origin_us=origin, stream_index=video.index)
        if enabled():
            trace["origin_present"] = stream.start_time is not None
        video.thread_type = "AUTO"
        stream.seek(origin + start * 1000)
        for frame in stream.decode(video=0):
            trace["decoded_frames"] += 1
            if frame.pts is None:
                continue
            tb = frame.time_base
            at = round(frame.pts * tb * 1000 - offset)
            if at >= end:
                break
            if times and at < times[0]:
                continue
            matched = []
            while times and times[0] <= at:
                matched.append(times.pop(0))
            row = {"at_ms": at, "requested_ms": matched, "pts": frame.pts,
                   "time_base": [tb.numerator, tb.denominator], "source_size": [frame.width, frame.height]}
            if not matched:
                # A potential tail replacement. Keep only one decoder frame alive.
                tail = row, frame
                continue
            if individual:
                scale = min(336 / frame.width, 224 / frame.height)
                w, h = max(32, round(frame.width * scale)), max(32, round(frame.height * scale))
                samples.append((row, frame.reformat(width=w, height=h, format="bgr24").to_ndarray()))
                if trial and trial["region"] and trial["anchor"] in matched:
                    detail_source = row, frame
                if len(samples) == 120 or (not times and (
                        not trial or end-at <= 500 or spare_slot(samples, trial["bursts"], end) is None)):
                    break
                continue
            i = len(frames)
            if i % 30 == 0:
                canvas = np.zeros((6 * 162, 5 * 288, 3), dtype=np.uint8)
                canvases.append(canvas)
            y, x = (i % 30 // 5) * 162, (i % 5) * 288
            scale = min(288 / frame.width, 162 / frame.height)
            w, h = max(1, round(frame.width * scale)), max(1, round(frame.height * scale))
            canvas[y:y+h, x:x+w] = frame.reformat(width=w, height=h, format="bgr24").to_ndarray()
            name = f"F{i}"
            frames[name] = [at, at+1]
            trace["frames"][name] = dict(row, image_index=i//30, image_xywh=[x, y, w, h])
            cv2.rectangle(canvas, (x, y), (x+46, y+21), (0, 0, 0), -1)
            cv2.putText(canvas, name, (x+2, y+16), cv2.FONT_HERSHEY_SIMPLEX, .55, (255, 255, 255), 1)
            if not times or len(frames) == 120:
                break

    trace["unmatched_ms"] = times
    if individual:
        detail = None
        if trial:
            # Reallocate only after VFR collisions. Match actual stock canvases, not requests.
            trace.update(stock_images=len(samples), displaced_ms=[])
            if detail_source:
                slot = spare_slot(samples, trial["bursts"], end)
                if slot is not None:
                    detail = crop_detail(detail_source[1], trial["region"], samples[slot][1].shape)
                    if detail:
                        trace["displaced_ms"].extend(samples.pop(slot)[0]["requested_ms"])
            if tail and tail[0]["at_ms"] > samples[-1][0]["at_ms"]:
                slot = spare_slot(samples, trial["bursts"], end)
                if slot is not None:
                    old, canvas = samples.pop(slot)
                    trace["displaced_ms"].extend(old["requested_ms"])
                    h, w = canvas.shape[:2]
                    samples.append((tail[0], tail[1].reformat(width=w, height=h, format="bgr24").to_ndarray()))
        for i, (row, canvas) in enumerate(samples):
            name = f"F{i}"
            frames[name] = [row["at_ms"], row["at_ms"]+1]
            trace["frames"][name] = dict(row, image_index=len(canvases))
            canvases.append(canvas)
            if detail and row is detail_source[0]:
                trace["detail"] = dict(detail[0], frame=name, image_index=len(canvases))
                canvases.append(detail[1])
    images = [cv2.imencode(".png", c)[1].tobytes() for c in canvases]
    record_packet(frames, start, end, images, canvases)
    if enabled():
        try:
            from .artifacts import source_identity
            trace["source_clock"] = frame_receipt(trace, source_identity(path), (start, end))
        except InterruptedError:
            raise
        except Exception as exc:
            trace["source_clock"] = degraded_receipt("chomp-clock/1", exc)
    return frames, images
