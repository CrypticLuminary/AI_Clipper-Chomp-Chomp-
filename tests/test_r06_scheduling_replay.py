from tools.r06_scheduling_replay import Budget,breadth_order,regions,staged,sticky,timing_for


def test_breadth_order_complete_and_cross_region():
    order=breadth_order(37)
    assert sorted(order)==list(range(37))
    assert len(regions(order[:7],37))==4


def test_budget_caps_and_timeout_counting():
    b=Budget(2,10)
    assert b.call(4,10,0,"scout")
    assert b.call(8,10,1,"scout") is False
    assert b.calls==2 and b.elapsed==10 and b.timeouts==1
    assert b.call(1,20,2,"scout") is None


def example():
    obs=dict(scene_count=37,calls_cap=76,reasoning_cap_s=2400,observed_judged=17,
             observed_switch_elapsed_s=45,switch_cold_proxy_s=8,
             scene_prep_proxy={"p50":5,"p90":20},judge_prep_proxy={"p50":2,"p90":10},
             **{"4b_first_scout_s":10,"4b_first_judge_s":10,"4b_first_scene_prep_s":5,
                "4b_cold_s":5,"4b_first_judge_gap_s":5,
                "9b_scout":{"first":60,"p50":60,"p90":100},"9b_judge":{"first":40,"p50":40,"p90":80}})
    return obs


def test_staged_early_scene_reject_never_escalates_and_max_four():
    obs=example()
    r=staged(obs,timing_for(obs,"p50",1),.5,1.)
    assert r["scout_completed"]==37 and r["calls_used"]<=76 and r["elapsed_s"]<=2400
    assert r["escalated_scenes"]==4 and r["switches"]==1
    assert all(x["scene"]!=0 for x in r["records"] if x["role"]=="9b_judge")


def test_staged_no_uncertain_nomination_no_switch():
    obs=example()
    r=staged(obs,timing_for(obs,"p50",1),0.,1.)
    assert r["nominated_scenes"]==1 and r["judged_scenes"]==1 and not r["switches"]


def test_stress_and_sticky_never_exceed_global_budget():
    obs=example()
    for r in [sticky(obs,timing_for(obs,"p90",1)),staged(obs,timing_for(obs,"p90",2),1.,1.)]:
        assert r["calls_used"]<=76 and r["elapsed_s"]<=2400
        assert r["scout_completed"]<=37 and r["judged_scenes"]<=37


def test_full_nomination_scenario_preserves_call_cap_over_escalation_quota():
    obs=example()
    r=staged(obs,timing_for(obs,"p50",1),1.,1.)
    assert r["scout_completed"]==37 and r["judged_scenes"]==37
    assert r["escalated_scenes"]<=2 and r["calls_used"]<=76
