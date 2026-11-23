"""The evidence record as Markdown, for the pull request comment and the job summary."""
from __future__ import annotations

HOW = {
    "full run": "a full run",
    "re-gated": "an existing experiment, gated again",
    "carried forward": "carried forward, because nothing that affects behaviour changed",
}


def rule(check: dict) -> str:
    """What a check requires, in words."""
    if check["key"].startswith("harbor:"):
        return "every trial gets the full reward"
    return "every run passes" if check["kind"] == "hard" else f"the mean is at least {check['required']}"


def result(check: dict) -> str:
    """What a check measured, in the terms of its rule."""
    if check["score"] is None:
        return "no score"
    if check["kind"] == "hard" and "full_marks" in check:
        return f"{check['full_marks']} of {check['of']} runs"
    return f"mean {check['score']}"


def summary(record: dict) -> str:
    certified = record["decision"] == "certified"
    failed = [check for check in record["checks"] if not check["pass"]]
    lines = [f"### {'✅' if certified else '⛔'} {record['agent']}: {record['decision']}", ""]
    if certified:
        lines += ["Every check that decides passed.", ""]
    elif not record["runs"]:
        lines += ["**Blocked:** the experiment has no runs.", ""]
    elif record["runs"] < (record["expected_runs"] or 0):
        lines += [f"**Blocked:** only {record['runs']} of {record['expected_runs']} runs arrived in LangSmith.", ""]
    for check in failed:
        lines += [f"**Blocked by `{check['key']}`:** {check.get('why') or 'the check did not pass'}.", ""]
    lines += [
        f"Tier {record['tier']} · policy {record['policy_version']} · [experiment]({record['experiment']['url']}) · "
        f"dataset `{record['dataset']['tag'] or 'Harbor suite'}` · {record['runs']} runs "
        f"({record['repetitions']} for each example)", "",
        f"The evidence is {HOW[record['evidence']]}. Fingerprint `{record['fingerprint']}`.", "",
        "| Check that decides | Rule | Result | Certified baseline | |",
        "|---|---|---|---|---|",
    ]
    for check in record["checks"]:
        baseline = "—" if check["baseline"] is None else check["baseline"]
        lines.append(f"| `{check['key']}` | {rule(check)} | {result(check)} | {baseline} | {'✅' if check['pass'] else '⛔'} |")
    if record["reported"]:
        lines += ["", "| Also measured, not part of the decision | Mean |", "|---|---|"]
        lines += [f"| `{key}` | {score} |" for key, score in record["reported"].items()]
    return "\n".join(lines) + "\n"
