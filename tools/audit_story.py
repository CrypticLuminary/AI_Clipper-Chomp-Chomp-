"""Offline audit of automated Studio decisions, deliberately excluding manual revisions."""
from argparse import ArgumentParser
import json
from pathlib import Path

from chomp.artifacts import digest_file
from chomp.studio.jobs import Store, read, safe_path


def audit(manifest, report, reference):
    if not reference.get("source_id") or reference["source_id"] != manifest.get("source_id"):
        raise ValueError("The reference belongs to another recording")
    packets = report["packets"]
    reviewed = [p["central"] for p in packets if p.get("review_status")=="response_received"]
    intervals = []
    for row in manifest["clips"]:
        candidate = row["candidate"]
        intervals.append([candidate["start_ms"], candidate["end_ms"]])
    results = []
    for target in reference["events"]:
        start, setup, turn, payoff, end = target["times_ms"]
        if not 0 <= start <= setup <= turn < payoff <= end <= manifest["duration_ms"]:
            raise ValueError("Expected earliest start, setup, turn, payoff end and latest end in order")

        def covers(span):
            return start <= span[0] <= setup and payoff <= span[1] <= end

        menus, chosen = [], []
        for packet in packets:
            if not packet["central"][0] <= turn < packet["central"][1]:
                continue
            for _, left, _, right in packet.get("windows",{}).values():
                evidence = packet["review_evidence"]
                menus.append([evidence[left][0], evidence[right][1]])
            chosen.extend(r["interval"] for r in packet.get("outcomes",{}).values()
                          if r["status"]=="complete" and "interval" in r)
        results.append(dict(label=target["label"],
                            reviewed=any(a <= turn < b for a,b in reviewed),
                            available=any(map(covers,menus)) if menus else None,
                            chosen=any(map(covers,chosen)),
                            exported=any(map(covers,intervals))))
    return dict(calls=report["calls"],scenes=report["scenes"],reviewed=len(reviewed),
                automatic_intervals=intervals,targets=results)


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--store",type=Path,required=True)
    cli.add_argument("references", type=Path)
    cli.add_argument("jobs",nargs="+")
    args = cli.parse_args()
    store = Store(args.store.resolve())
    reference = read(args.references)
    for job in args.jobs:
        manifest = store.manifest(job)
        evidence = safe_path(store.root,manifest["evolution_evidence"])
        if digest_file(evidence)!=manifest["evolution_artifact_sha256"][evidence.name]:
            raise ValueError("Decision evidence has changed")
        print(json.dumps({"job":job,**audit(manifest,read(evidence)["reasoning"],reference)}))


if __name__=="__main__":
    main()
