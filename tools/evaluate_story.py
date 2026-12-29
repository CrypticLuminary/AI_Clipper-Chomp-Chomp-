"""Reproduce reference-vs-alternative tests without using labels for clip generation."""
import argparse
import json
from pathlib import Path

from chomp.batch import split_pauses
from chomp.signals import read_transcript
from chomp.story_ranker import DialogueRanker


def evaluate(model, transcript, spans):
    lines = [s.text for s in split_pauses(read_transcript(transcript, 10**10))]
    comparisons = []
    for start, split, end in spans:
        if not 0 < start <= split < end < len(lines)-1:
            raise ValueError("Each reference needs a line before and after the inclusive indices")
        alternatives = [lines[start:end+1], lines[start:split+1], lines[split+1:end+1],
                        lines[start-1:end], lines[start+1:end+2], lines[start-1:end+2]]
        scores = model.scores(alternatives)
        comparisons.append({"indices": [start,split,end], "scores": scores.tolist(),
                            "preferred": (scores[0] > scores[1:]).tolist()})
    return comparisons


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("minilm",type=Path)
    cli.add_argument("references",type=Path,help="JSON list with transcript paths and spans")
    cli.add_argument("--checkpoint",type=Path,
                     default=Path(__file__).resolve().parents[1]/"chomp/assets/story-dialogue-v1.json")
    args = cli.parse_args()
    ranker = DialogueRanker(args.minilm).load(args.checkpoint)
    for row in json.loads(args.references.read_text(encoding="utf-8-sig")):
        path = args.references.parent / row["transcript"]
        results = evaluate(ranker,path,row["spans"])
        print(json.dumps({"transcript":path.name, "events":len(results),
                          "wins": [sum(column) for column in zip(*(r["preferred"] for r in results))],
                          "details":results}))


if __name__ == "__main__":
    main()
