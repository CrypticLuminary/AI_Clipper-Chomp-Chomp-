"""Optional COCO YOLOX-S evidence. A change in a track is not an editorial verdict."""
from pathlib import Path


class Detector:
    def __init__(self, path: Path):
        import numpy as np
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        self.session = ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
        inp = self.session.get_inputs()[0]
        if inp.shape[1:] != [3, 640, 640] or self.session.get_outputs()[0].shape[1:] != [8400, 85]:
            raise ValueError("Use an undecoded COCO YOLOX-S ONNX export (640 input, 8400 x 85 output)")
        self.name = inp.name
        grids, strides = [], []
        for step in (8, 16, 32):
            side = 640 // step
            grids.append(np.indices((side, side))[::-1].reshape(2, -1).T)
            strides.extend([step] * (side * side))
        self.grid = np.vstack(grids)
        self.stride = np.array(strides)[:, None]

    def detect(self, frame):
        import cv2
        import numpy as np

        h, w = frame.shape[:2]
        ratio = 640 / max(h, w)
        rw, rh = int(w * ratio), int(h * ratio)
        padded = np.full((640, 640, 3), 114, dtype=np.float32)
        padded[:rh, :rw] = cv2.resize(frame, (rw, rh))
        raw = self.session.run(None, {self.name: padded.transpose(2, 0, 1)[None]})[0][0]
        score = raw[:, 4] * raw[:, 5:].max(axis=1)
        keep = score >= .35
        if not keep.any():
            return []
        rows = raw[keep]
        size = np.exp(rows[:, 2:4]) * self.stride[keep]
        xy = (rows[:, :2] + self.grid[keep]) * self.stride[keep] - size / 2
        boxes = np.column_stack([xy, size]) / [rw, rh, rw, rh]
        indices = cv2.dnn.NMSBoxes(boxes.tolist(), score[keep].tolist(), .35, .45)
        return [[int(rows[i, 5:].argmax()), round(float(score[keep][i]), 3),
                 *map(float, boxes[i].round(4))] for i in np.asarray(indices).flatten()[:20]]


def displacement(before, after):
    """Nearest same-class box movement, weighted toward large subjects."""
    def change(box):
        label, _, x, y, w, h = box
        shifts = [abs(x - xx) + abs(y - yy) + abs(w - ww) + abs(h - hh)
                  for other, _, xx, yy, ww, hh in before if label == other]
        return min(1., min(shifts, default=.15) * min(1., (w * h) ** .5 * 3))
    return max(map(change, after), default=0.) if before else 0.


def disruptions(frames):
    """A visible subject briefly leaves its established position, then returns."""
    def similar(a, b):
        label, _, x, y, w, h = a
        other, _, xx, yy, ww, hh = b
        if label != other:
            return False
        area = max(0, min(x+w, xx+ww) - max(x, xx))*max(0, min(y+h, yy+hh) - max(y, yy))
        return area >= .35*(w*h + ww*hh)
    for i in range(5, len(frames)-3):
        t, boxes = frames[i]
        if frames[i+3][0] - frames[i-5][0] > 5000:
            continue
        for previous in frames[i-1][1]:
            if previous[1] < .5 or previous[4]*previous[5] < .035 or any(similar(previous, b) for b in boxes):
                continue
            def present(row):
                return any(similar(previous, b) for b in row[1])
            if all(map(present, frames[i-5:i-1])) and any(map(present, frames[i+1:i+4])):
                stable = 1
                while i-stable-1 >= 0 and stable < 24 and present(frames[i-stable-1]):
                    stable += 1
                yield t, previous[0], stable
                break
