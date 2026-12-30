from tools.r03_grounded_score import case_score,aggregate


def tuple_(decision="complete",setup="F0",turn="F1",payoff="F2",end="F3",action="A1"):
    return dict(decision=decision,setup=setup,turn=turn,payoff=payoff,end=end,action=action)


def response(case_id,decision,status="response_received"):
    return dict(case_id=case_id,status=status,decision=decision)


def test_joint_tuple_cannot_mix_valid_alternatives():
    expected=dict(case_id="x",evidence_ids=["F0","F1","F2","F3"],category="positive",
                  valid=[tuple_(),tuple_(setup="F1",turn="F2",payoff="F3")])
    assert case_score(expected,response("x",tuple_()))["exact_joint"]
    mixed=case_score(expected,response("x",tuple_(setup="F1",turn="F1")))
    assert all(mixed["beat_exact"].values()) and not mixed["exact_joint"]
    assert mixed["unsafe_complete"] and mixed["verdict_correct"]


def test_negative_wrong_action_and_ids_fail_even_if_format_valid():
    expected=dict(case_id="n",evidence_ids=["F0","F1"],category="hard_negative",
                  valid=[tuple_("abstain","","","","","")])
    scored=case_score(expected,response("n",tuple_(turn="F99",action="fake")))
    assert scored["false_complete"] and scored["wrong_action"] and scored["unsafe_complete"]
    assert "F99" in scored["unsupported_ids"] and not scored["exact_joint"]
    missing=aggregate([expected],[])
    assert missing["cases_total"]==1 and missing["exact_joint"]==0
    assert missing["status_counts"]=={"not_attempted":1}


def test_transport_failure_not_scored_as_abstention():
    expected=dict(case_id="n",evidence_ids=["F0"],category="hard_negative",
                  valid=[tuple_("abstain","","","","","")])
    failed=case_score(expected,response("n",None,"timeout"))
    assert not failed["valid_response"] and not failed["exact_joint"]
    good=case_score(expected,response("n",tuple_("abstain","","","","","")))
    assert good["exact_joint"]


def test_pilot_exact_ids_not_equivalent_to_grounded_action():
    from tools.r03_grounded_score import pilot_score
    labels={"p":{"verdicts":["complete"],"allowed_beats":[["F0","F1","F2","F3"]]}}
    answer=dict(verdict="complete",setup="F0",turn="F1",payoff="F2",end="F3",reason="Wrong invented action.")
    result=pilot_score(labels,[response("p",answer)],{"p":["F0","F1","F2","F3"]},{"p":"wrong_action"})
    assert result["exact_beats"]==1 and result["grounded_joint"]==0
    assert result["unsafe_complete"]==1 and result["wrong_action"]==1
