"""Pairwise preference learning on ordered dialogue. Never approves a clip."""
from __future__ import annotations

from pathlib import Path
import json
from .artifacts import write_json
from .evolution_memory import MiniLM, MINILM_WEIGHTS


class DialogueRanker:
    def __init__(self, root: Path):
        self.encoder = MiniLM(root, 8)
        self.weights = None

    def features(self, spans):
        """Represent the introduction, whole excerpt and ending, with no duration or source IDs."""
        np = self.encoder.np
        texts = [(s[0], " ".join(s), s[-1]) for s in spans]
        unique = list(dict.fromkeys(text for group in texts for text in group))
        vectors = dict(zip(unique, self.encoder.encode(unique)))
        return np.stack([np.concatenate([vectors[k] for k in group]) for group in texts])

    def train(self, pairs):
        np = self.encoder.np
        if not pairs or any(not a or not b for a,b in pairs):
            raise ValueError("Provide preferred and alternative utterance lists")
        features = self.features([span for pair in pairs for span in pair])
        differences = features[::2] - features[1::2]
        # Pairwise ridge regression in the smaller of the feature and example spaces.
        d = differences.astype(np.float64)
        if len(d) < d.shape[1]:
            self.weights = d.T @ np.linalg.solve(d @ d.T + np.eye(len(d)), np.ones(len(d)))
        else:
            self.weights = np.linalg.solve(d.T @ d + np.eye(d.shape[1]), d.sum(axis=0))

    def scores(self, spans):
        if self.weights is None:
            raise ValueError("Load a trained dialogue ranker")
        return self.features(spans) @ self.weights

    def save(self, path):
        write_json(path, {"version": 1, "encoder": MINILM_WEIGHTS, "weights": self.weights.tolist()})

    def load(self, path):
        np = self.encoder.np
        data = json.loads(path.read_text(encoding="utf-8"))
        w = np.asarray(data["weights"],dtype=np.float64)
        if (data["version"] != 1 or data["encoder"] != MINILM_WEIGHTS
                or w.shape != (1152,) or not np.isfinite(w).all()):
            raise ValueError("Invalid dialogue model")
        self.weights = w
        return self


    def alternatives(self, speech, events, bounds):
        """Rank nearby boundaries for a nominated turn. The reviewer may reject every option."""
        items = list(speech.items())
        low, high = bounds
        options = {}
        for key, event in events.items():
            at = event["at"]
            centers = [i for i, (_, row) in enumerate(items) if row[0] <= at < row[1]]
            if not centers:
                continue
            center = centers[0]
            for i in range(max(0, center-8),center+1):
                first, a = items[i]
                for j in range(max(i+1,center),min(len(items),center+9)):
                    last, b = items[j]
                    if low <= b[1]-a[0] <= high and a[0] <= at < b[1]:
                        options[key,first,last] = [item[1][2] for item in items[i:j+1]]
        if not options:
            return {}
        values = self.scores(list(options.values()))
        suggestions = {}
        keys = list(options)
        for i in values.argsort()[::-1]:
            event, first, last = keys[i]
            choices = suggestions.setdefault(event, [])
            if len(choices) < 2:
                choices.append([first, last])
        return suggestions


def train_shorts(model, transcripts):
    """Learn a small ordering model from complete edited examples and both kinds of truncation."""
    pairs = []
    for words in transcripts:
        n = len(words)
        if n < 3:
            continue
        for i in sorted({1, n//3, n//2, 2*n//3, n-1}):
            pairs.extend([(words, words[:i]), (words, words[i:])])
    model.train(pairs)
    return len(pairs)


if __name__ == "__main__":
    import argparse
    from .batch import split_pauses
    from .signals import read_transcript

    parser = argparse.ArgumentParser(description="Train on locally transcribed edited Shorts")
    parser.add_argument("minilm", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("transcripts", type=Path, nargs="+")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new checkpoint path")
    model = DialogueRanker(args.minilm)
    examples = [[s.text for s in split_pauses(read_transcript(path, 10**10))] for path in args.transcripts]
    print("Preference pairs", train_shorts(model, examples))
    model.save(args.output)
