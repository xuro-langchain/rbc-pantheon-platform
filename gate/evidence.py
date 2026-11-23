"""The evidence record as Markdown, for the pull request comment and the job summary."""
from __future__ import annotations

HOW = {
    "full run": "Full run.",
    "re-gated": "An existing experiment, gated again.",
    "carried forward": "Nothing that affects behaviour changed, so the evidence for this fingerprint "
                       "is carried forward.",
}


def summary(record: dict) -> str:
    icon = "✅" if record["decision"] == "certified" else "⛔"
    lines = [
        f"### {icon} {record['agent']}: {record['decision']} "
        f"(tier {record['tier']}, policy {record['policy_version']})", "",
        f"{HOW[record['evidence']]} Fingerprint `{record['fingerprint']}`.", "",
        f"[Experiment]({record['experiment']['url']}) · dataset `{record['dataset']['tag'] or 'Harbor suite'}` · "
        f"{record['runs']} runs ({record['repetitions']}× repetitions)", "",
        "| check | kind | score | required | certified baseline | scored | |",
        "|---|---|---|---|---|---|---|",
    ]
    for check in record["checks"]:
        baseline = "—" if check["baseline"] is None else check["baseline"]
        lines.append(f"| `{check['key']}` | {check['kind']} fail | {check['score']} | {check['required']} | "
                     f"{baseline} | {check['scored']}/{check['of']} | {'✅' if check['pass'] else '⛔'} |")
    for key, score in record["reported"].items():
        lines.append(f"| `{key}` | reported | {score} | — | — | | |")
    return "\n".join(lines) + "\n"
