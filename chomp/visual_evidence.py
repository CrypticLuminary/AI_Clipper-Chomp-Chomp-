"""Allocation and provenance for bounded local video evidence packets."""
from __future__ import annotations

from hashlib import sha256
import os


class FrameMap(dict):
    """The prompt sees only F IDs and intervals. Keep the decode trace local."""

    def __init__(self):
        super().__init__()
        self.trace = {}


def trial_options(req, anchors, bursts):
    """Only opt-in local timeline calls may reallocate the stock image budget."""
    if os.getenv("CHOMP_TRIAL_VISUAL") != "1" or req.dialogue_only:
        return {}
    region = next(((name, box) for name, box in (
        ("HUD", req.protected_hud_roi), ("facecam", req.facecam_roi),
        ("gameplay", req.gameplay_roi)) if box), None)
    return {"trial": {"anchor": next(iter(anchors), None), "bursts": set(bursts), "region": region}}


def gaps(stamps, start, end):
    """Unobserved half-open source intervals. A still supplies only one ms."""
    return [[left, right] for left, right in zip([start, *(t + 1 for t in stamps)], [*stamps, end])
            if left < right]


def spare_slot(samples, protected, end):
    """Trade only a redundant overview frame. Never enlarge the worst gap.

    Removing t increases the sum of squared gap lengths by twice the product
    of the adjacent spacings. Minimize that cost, retaining both endpoints.
    """
    times = [row["at_ms"] for row, _ in samples]
    longest = max((b-a for a, b in zip(times, [*times[1:], end])), default=0)
    eligible = ((i, (b-a)*(c-b)) for i, (a, b, c) in enumerate(zip(times, times[1:], times[2:]), 1)
                if c-a <= longest and protected.isdisjoint(samples[i][0]["requested_ms"]))
    return min(eligible, key=lambda pair: pair[1], default=(None, None))[0]


def crop_detail(frame, region, shape):
    """Fit an original-pixel crop into a canvas no larger than the displaced image."""
    import cv2
    import numpy as np

    name, (x, y, w, h) = region
    if x+w > frame.width or y+h > frame.height:
        return None
    height, width = shape[:2]
    scale = min(width/w, height/h)
    if scale <= min(width/frame.width, height/frame.height):
        return None
    rw, rh = max(1, round(w*scale)), max(1, round(h*scale))
    left, top = (width-rw)//2, (height-rh)//2
    source = frame.to_ndarray(format="bgr24")[y:y+h, x:x+w]
    image = np.zeros(shape, dtype=np.uint8)
    image[top:top+rh, left:left+rw] = cv2.resize(
        source, (rw, rh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
    return {"region": name, "source_xywh": [x, y, w, h], "image_xywh": [left, top, rw, rh]}, image


def record_packet(frames, start, end, images, canvases):
    trace = frames.trace
    trace["unobserved_ms"] = gaps([v[0] for v in frames.values()], start, end)
    trace["images"] = [{"sha256": sha256(image).hexdigest(), "bytes": len(image),
                        "size": [canvas.shape[1], canvas.shape[0]]}
                       for image, canvas in zip(images, canvases, strict=True)]
