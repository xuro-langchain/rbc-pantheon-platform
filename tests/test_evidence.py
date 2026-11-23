"""The pull request comment says why the gate blocked. These tests use no network."""
from checks import score_check
from evidence import summary


def record(checks: list[dict], reported: dict | None = None) -> dict:
    return {"agent": "credit-memo", "tier": 1, "decision": "certified" if all(c["pass"] for c in checks) else "blocked",
            "policy_version": "2026.11.1", "fingerprint": "abc", "evidence": "full run", "runs": 4, "repetitions": 2,
            "dataset": {"tag": "cert-2026-11"}, "experiment": {"url": "https://example.com"},
            "checks": checks, "reported": reported or {}}


def test_a_hard_fail_names_the_runs_that_failed():
    check = score_check("policy_applied", "hard", {"a": 1, "b": 1, "c": 0, "d": 1}, runs=4, required=1.0)
    assert "**Blocked by `policy_applied`:** 3 of 4 runs passed, and every run must pass." in summary(record([check]))


def test_a_soft_fail_names_the_floor_or_the_baseline():
    scores = {"a": 1, "b": 1, "c": 1, "d": 0}
    below_floor = score_check("fair_lending", "soft", scores, runs=4, required=0.95)
    assert below_floor["why"] == "the mean is 0.75, and the floor is 0.95"
    regressed = score_check("fair_lending", "soft", scores, runs=4, required=0.7, baseline=1.0, max_regression=0.05)
    assert regressed["why"] == "the mean is 0.75, which is more than 0.05 below the certified baseline of 1.0"


def test_a_check_that_did_not_score_each_run_fails():
    assert score_check("policy_applied", "hard", {"a": 1}, runs=4, required=1.0)["why"] == "only 1 of 4 runs have a score"


def test_a_certified_record_says_so():
    check = score_check("policy_applied", "hard", dict.fromkeys("abcd", 1), runs=4, required=1.0)
    text = summary(record([check], reported={"ratios_correct": 0.875}))
    assert "Every check that decides passed." in text and "| `ratios_correct` | 0.875 |" in text
