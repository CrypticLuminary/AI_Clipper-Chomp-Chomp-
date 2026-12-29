"""Source-clock observations and model contact sheets for completed recordings."""
from pathlib import Path
from .artifacts import artifact_key, write_json, digest_file
import json


def scan(path, source_id, scope, cache, tick, weights=None):
    import av
    import numpy as np

    left, right = scope
    sparse = right - left > 900_000 and not weights
    version = "batch-vision/4"
    key = artifact_key([version, source_id, scope, digest_file(weights) if weights else None])
    dest = cache / "batch-vision" / (key + ".json")
    if dest.is_file():
        return json.loads(dest.read_text(encoding="utf-8"))
    from .yolox import Detector, displacement
    detector = Detector(weights) if weights else None
    rows, last, previous = [], None, []
    with av.open(str(path)) as container:
        origin = container.start_time or 0
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        if sparse:
            stream.codec_context.skip_frame = "NONKEY"
        if left:
            container.seek(origin + left * 1000)
        target = left
        for frame in container.decode(stream):
            if frame.pts is None:
                continue
            at = round(frame.time * 1000 - origin / 1000)
            if at >= right:
                break
            if at < target:
                continue
            if len(rows) % 100 == 0:
                tick("sampling_video", source_ms=at)
            target = at + 450 if sparse else target + 500
            pixels = frame.reformat(width=64, height=36, format="gray").to_ndarray().astype("int16")
            motion = 0 if last is None else float(np.abs(pixels - last).mean())
            boxes = detector.detect(frame.to_ndarray(format="bgr24")) if detector else []
            rows.append([at, round(motion, 3), round(displacement(previous, boxes), 4), boxes])
            last, previous = pixels, boxes
    result = {"sampling": "keyframes" if sparse else "approx_2fps", "frames": rows,
              "detector": "YOLOX-S" if detector else None}
    write_json(dest, result)
    return result


def sheet(path: Path, times, end):
    """Decode once per packet. Each cell label maps to the actual frame PTS."""
    import av
    import cv2
    import numpy as np

    times = sorted(set(times))
    frames = {}
    canvases = []
    with av.open(str(path)) as stream:
        origin = stream.start_time or 0
        stream.streams.video[0].thread_type = "AUTO"
        stream.seek(origin + times[0] * 1000)
        for frame in stream.decode(video=0):
            if frame.pts is None:
                continue
            at = round(frame.time * 1000 - origin / 1000)
            if at >= end:
                break
            if at < times[0]:
                continue
            i = len(frames)
            if i % 30 == 0:
                canvas = np.zeros((6 * 162, 5 * 288, 3), dtype=np.uint8)
                canvases.append(canvas)
            y, x = (i % 30 // 5) * 162, (i % 5) * 288
            scale = min(288 / frame.width, 162 / frame.height)
            w, h = round(frame.width * scale), round(frame.height * scale)
            canvas[y:y+h, x:x+w] = frame.reformat(width=w, height=h, format="bgr24").to_ndarray()
            name = f"F{i}"
            frames[name] = [at, min(end, at + 1)]
            cv2.rectangle(canvas, (x, y), (x+46, y+21), (0, 0, 0), -1)
            cv2.putText(canvas, name, (x+2, y+16), cv2.FONT_HERSHEY_SIMPLEX, .55, (255, 255, 255), 1)
            while times and times[0] <= at:
                times.pop(0)
            if not times or len(frames) == 120:
                break
    return frames, [cv2.imencode(".png", c)[1].tobytes() for c in canvases]
