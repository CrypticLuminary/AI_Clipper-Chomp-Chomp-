"""R03 strict grounded-editor scoring, independent of model transport.

Inputs are label tuples frozen before inference and model replies captured
from actual runs. No model call, source footage, or external service here.
"""
from collections import Counter
import json
from pathlib import Path

BEATS=("setup","turn","payoff","end")
FIELDS=("decision",*BEATS,"action")


def case_score(expected, response):
    """Exact whole tuple is primary; partial field scores are diagnostic only.

    expected: {case_id, category, evidence_ids, valid:[{decision,setup,turn,payoff,end,action},...]}
    response: {case_id, status, decision:<object>}
    Alternatives must be explicitly frozen as entire tuples, never assembled.
    """
    valid=expected["valid"]
    if not valid or any(set(row)!=set(FIELDS) for row in valid):
        raise ValueError("Invalid frozen label tuple")
    if response.get("case_id")!=expected["case_id"]:
        raise ValueError("Case identity mismatch")
    item=response.get("decision")
    score={"case_id":expected["case_id"],"category":expected.get("category","unspecified"),
           "status":response.get("status"),"valid_response":False,"exact_joint":False,
           "verdict_correct":False,"wrong_action":False,"false_complete":False,
           "unsupported_ids":[],"unsafe_complete":False,"beat_exact":{k:False for k in BEATS}}
    if response.get("status")!="response_received" or not isinstance(item,dict) or set(item)!=set(FIELDS):
        return score
    if not all(isinstance(item[k],str) for k in FIELDS) or item["decision"] not in ("complete","incomplete","abstain"):
        return score
    allowed=set(expected["evidence_ids"])
    score["valid_response"]=True
    score["unsupported_ids"]=[item[k] for k in BEATS if item[k] and item[k] not in allowed]
    score["exact_joint"]=not score["unsupported_ids"] and item in valid
    score["verdict_correct"]=any(item["decision"]==v["decision"] for v in valid)
    score["wrong_action"]=item["action"] not in {v["action"] for v in valid}
    score["false_complete"]=item["decision"]=="complete" and all(v["decision"]!="complete" for v in valid)
    score["unsafe_complete"]=item["decision"]=="complete" and not score["exact_joint"]
    for k in BEATS:
        score["beat_exact"][k]=any(item[k]==v[k] for v in valid)
    return score


def aggregate(labels,responses):
    indexed={row["case_id"]:row for row in responses}
    if len(indexed)!=len(responses):
        raise ValueError("Duplicate model response case")
    if len({row["case_id"] for row in labels})!=len(labels):
        raise ValueError("Duplicate frozen label case")
    if not set(indexed)<={row["case_id"] for row in labels}:
        raise ValueError("Unexpected model response case")
    cases=[case_score(row,indexed.get(row["case_id"],{"case_id":row["case_id"],"status":"not_attempted"})) for row in labels]
    categories=Counter(row["category"] for row in cases)
    return dict(cases_total=len(cases),valid_responses=sum(row["valid_response"] for row in cases),
                exact_joint=sum(row["exact_joint"] for row in cases),verdict_correct=sum(row["verdict_correct"] for row in cases),
                wrong_action=sum(row["wrong_action"] for row in cases),false_complete=sum(row["false_complete"] for row in cases),
                unsafe_complete=sum(row["unsafe_complete"] for row in cases),
                unsupported_citation_cases=sum(bool(row["unsupported_ids"]) for row in cases),
                per_beat_exact={k:sum(row["beat_exact"][k] for row in cases) for k in BEATS},
                status_counts=dict(Counter(row["status"] for row in cases)),
                category_exact={k:{"exact":sum(row["category"]==k and row["exact_joint"] for row in cases),"total":v}
                                for k,v in categories.items()},cases=cases)


def pilot_score(labels,responses,evidence_ids,reason_reviews=None):
    """Score the actual shared pilot contract (verdict + four IDs + free-form reason).

    labels: {case_id: {verdicts:[...],allowed_beats:[[setup,turn,payoff,end],...]}}
    reason_reviews: independent post-output rubric verdict per case
      "grounded", "wrong_action", "unsupported", or leave absent/unreviewed.
    Exact IDs alone are not proof of grounded action semantics.
    """
    indexed={row["case_id"]:row for row in responses}
    if len(indexed)!=len(responses) or not set(indexed)<=set(labels):
        raise ValueError("Duplicate or unrecognized response case")
    reason_reviews=reason_reviews or {}
    cases=[]
    for case_id,label in labels.items():
        if "valid" in label:
            valid=[(v["verdict"],*(v[k] for k in BEATS)) for v in label["valid"]]
            verdicts={v[0] for v in valid}
        else:
            valid=[(verdict,*beat) for verdict in label["verdicts"] for beat in label["allowed_beats"]]
            verdicts=set(label["verdicts"])
        row=indexed.get(case_id,{"status":"not_attempted"})
        answer=row.get("decision")
        passed=row.get("status")=="response_received" and isinstance(answer,dict)
        complete=False; exact=False; verdict_ok=False; unsupported=[]
        if passed:
            passed=set(answer)=={"verdict",*BEATS,"reason"} and all(isinstance(v,str) for v in answer.values())
        if passed:
            chosen=(answer["verdict"],*(answer[k] for k in BEATS))
            verdict_ok=answer["verdict"] in verdicts
            allowed=set(evidence_ids[case_id])
            unsupported=[answer[k] for k in BEATS if answer[k] and answer[k] not in allowed]
            exact=chosen in valid and not unsupported
            complete=answer["verdict"]=="complete"
        reason=reason_reviews.get(case_id,"not_reviewed")
        cases.append(dict(case_id=case_id,category=label.get("category"),status=row.get("status"),
                          valid_response=passed,verdict_correct=verdict_ok,exact_beats=exact,
                          reason_review=reason,grounded_joint=exact and reason=="grounded",
                          false_complete=complete and "complete" not in verdicts,
                          unsafe_complete=complete and (not exact or reason in {"wrong_action","unsupported"}),
                          unsupported_citations=unsupported))
    return dict(total=len(cases),valid_responses=sum(c["valid_response"] for c in cases),
                verdict_correct=sum(c["verdict_correct"] for c in cases),
                exact_beats=sum(c["exact_beats"] for c in cases),
                grounded_joint=sum(c["grounded_joint"] for c in cases),
                false_complete=sum(c["false_complete"] for c in cases),
                unsafe_complete=sum(c["unsafe_complete"] for c in cases),
                wrong_action=sum(c["reason_review"]=="wrong_action" for c in cases),
                unsupported_reason=sum(c["reason_review"]=="unsupported" for c in cases),
                insufficient_specificity=sum(c["reason_review"]=="insufficient_specificity" for c in cases),
                missed_supported_payoff=sum(c["reason_review"]=="missed_supported_payoff" for c in cases),
                unreviewed=sum(c["reason_review"]=="not_reviewed" for c in cases),
                cases=cases)


def main():
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("labels",type=Path)
    p.add_argument("responses",type=Path)
    args=p.parse_args()
    labels=json.loads(args.labels.read_text(encoding="utf-8"))
    responses=json.loads(args.responses.read_text(encoding="utf-8"))
    print(json.dumps(aggregate(labels,responses),indent=2))


if __name__=="__main__":
    main()
