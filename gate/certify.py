"""The certification gate. Every agent's CI runs this, pinned to a platform release.

It runs the agent over its certification dataset, waits for the platform's
standard evaluators (bound to the dataset, so an agent repo cannot drop them),
applies policy.yaml for the agent's tier, compares with the last certified
experiment, and writes an evidence record. Exit code 1 blocks the merge.

    python gate/certify.py --agent-repo .               # run and gate
    python gate/certify.py --agent-repo . --certify     # on main: a pass becomes the baseline
    python gate/certify.py --agent-repo . --experiment NAME   # re-gate an existing experiment

A full run costs model calls, so it only happens when something that can change
the result has changed: the agent's code, prompt, tools, data, dependencies or
evals, the policy, or the standard evaluators. A change confined to paths the
policy lists as unable to affect behaviour carries the existing evidence forward.

Plain Python, so it runs the same from GitHub Actions, GitLab, Jenkins or a laptop.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import hashlib
import importlib
import json
import os
import pathlib
import subprocess
import sys
import time

import yaml
from langsmith import Client, evaluate

PLATFORM = pathlib.Path(__file__).resolve().parents[1]
WAIT_SECONDS = 900


def load_env(repo: pathlib.Path) -> None:
    """Local runs read the repo's .env; in CI the same names come from secrets."""
    env = repo / ".env"
    for line in env.read_text().splitlines() if env.exists() else []:
        key, _, value = line.partition("=")
        if key.strip() and not key.startswith("#") and value.strip():
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def resolve(ref: str):
    module, name = ref.split(":")
    return getattr(importlib.import_module(module), name)


def fingerprint(repo: pathlib.Path, policy: dict, registered: dict) -> str:
    """A hash of everything that can change the gate's result.

    Every tracked file in the agent repo counts, except the paths the policy
    lists as unable to affect behaviour. The platform owns that list, so a repo
    cannot shrink what gets measured.
    """
    tracked = subprocess.run(["git", "ls-files"], cwd=repo, capture_output=True, text=True).stdout.split()
    inert = policy["cannot_affect_behaviour"]
    mine = [f for f in sorted(tracked) if not any(fnmatch.fnmatch(f, g) for g in inert)]
    theirs = ["policy/policy.yaml",
              *sorted(str(f.relative_to(PLATFORM)) for f in (PLATFORM / "evaluators").rglob("*.py"))]
    digest = hashlib.sha256()
    for root, paths in ((repo, mine), (PLATFORM, theirs)):
        for path in paths:
            digest.update(path.encode() + (root / path).read_bytes())
    digest.update(json.dumps(registered, sort_keys=True).encode())  # this agent's registration only
    for var in ("MODEL", "MODEL_ID"):  # a model swap is a behaviour change, wherever it is set
        digest.update(os.environ.get(var, "").encode())
    return digest.hexdigest()[:16]


def same_fingerprint(client: Client, dataset_id: str, print_: str) -> str | None:
    """An experiment that already passed the gate for this exact fingerprint."""
    experiments = sorted(client.list_projects(reference_dataset_id=dataset_id),
                         key=lambda e: e.start_time, reverse=True)
    for exp in experiments:
        meta = exp.metadata or {}
        if meta.get("fingerprint") == print_ and meta.get("gate") == "passed":
            return exp.name
    return None


def collect_scores(client: Client, run_ids: list, required: list[str]) -> dict[str, dict]:
    """{feedback key: {run id: score}}. Bound evaluators score server-side, so poll for the required keys."""
    deadline = time.time() + WAIT_SECONDS
    while True:
        scores: dict[str, dict] = {}
        for i in range(0, len(run_ids), 100):
            for fb in client.list_feedback(run_ids=run_ids[i:i + 100]):
                if fb.score is not None:
                    scores.setdefault(fb.key, {})[str(fb.run_id)] = float(fb.score)
        if all(len(scores.get(k, {})) == len(run_ids) for k in required) or time.time() > deadline:
            return scores
        time.sleep(15)


def certified_baseline(client: Client, dataset_id: str) -> dict | None:
    """The most recent experiment this gate certified."""
    experiments = sorted(client.list_projects(reference_dataset_id=dataset_id),
                         key=lambda e: e.start_time, reverse=True)
    for exp in experiments:
        if (exp.metadata or {}).get("certified") == "true":
            return {"name": exp.name, "id": str(exp.id), "scores": json.loads(exp.metadata["scores"])}
    return None


def check(key: str, kind: str, by_run: dict, runs: int, required: float, prior: float | None,
          max_regression: float) -> dict:
    mean = round(sum(by_run.values()) / len(by_run), 3) if by_run else None
    complete = len(by_run) == runs  # a check that did not score every run is not evidence
    if kind == "hard":
        passed = complete and mean == 1.0
    else:
        regressed = prior is not None and mean is not None and prior - mean > max_regression
        passed = complete and mean is not None and mean >= required and not regressed
    return {"key": key, "kind": kind, "score": mean, "required": required, "baseline": prior,
            "scored": len(by_run), "pass": passed,
            "failed_runs": [run for run, score in by_run.items() if score < 1][:5]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--agent-repo", default=".")
    ap.add_argument("--certify", action="store_true")
    ap.add_argument("--experiment")
    ap.add_argument("--force", action="store_true", help="run the agent even if this fingerprint already passed")
    args = ap.parse_args()

    repo = pathlib.Path(args.agent_repo).resolve()
    sys.path[:0] = [str(repo), str(repo / "src")]
    load_env(repo)
    policy = yaml.safe_load((PLATFORM / "policy/policy.yaml").read_text())
    agent = yaml.safe_load((repo / "agent.yaml").read_text())
    registry = json.loads((PLATFORM / "registry.lock.json").read_text())
    if agent["agent"] not in registry:
        sys.exit(f"{agent['agent']} is not registered with the platform.")
    registered = registry[agent["agent"]]
    tier = policy["tiers"][registered["tier"]]
    # The standard set, what the agent's registration adds, and what its repo adds. Nobody can drop a check.
    hard = policy["hard_fail"] + registered["hard_fail"]
    soft = policy["soft_fail"] + registered["soft_fail"] + agent.get("soft_fail", [])
    sha = os.environ.get("GITHUB_SHA", "local")[:7]

    client = Client()
    print_ = fingerprint(repo, policy, registered)
    carried = None if args.force or args.experiment else same_fingerprint(client, registered["dataset_id"], print_)
    if args.experiment or carried:
        name = args.experiment or carried
    else:
        examples = client.list_examples(dataset_id=registered["dataset_id"], as_of=agent["dataset_tag"])
        name = evaluate(
            resolve(agent["entrypoint"]), data=examples, evaluators=resolve(agent["evaluators"]),
            num_repetitions=tier["repetitions"], max_concurrency=4,
            experiment_prefix=f"{agent['agent']}-{sha}",
            metadata={"git_sha": sha, "git_ref": os.environ.get("GITHUB_REF_NAME", "local"),
                      "pr": os.environ.get("PR_NUMBER", ""), "policy_version": policy["version"],
                      "dataset_tag": agent["dataset_tag"], "tier": registered["tier"],
                      "fingerprint": print_},
        ).experiment_name
    run_ids = [str(r.id) for r in client.list_runs(project_name=name, is_root=True)]
    scores = collect_scores(client, run_ids, hard + soft)

    baseline = certified_baseline(client, registered["dataset_id"])
    prior = (baseline or {}).get("scores", {})
    checks = [check(k, "hard", scores.get(k, {}), len(run_ids), 1.0, prior.get(k), 0) for k in hard]
    checks += [check(k, "soft", scores.get(k, {}), len(run_ids), tier["floor"], prior.get(k),
                     tier["max_regression"]) for k in soft]
    reported = {k: round(sum(v.values()) / len(v), 3) for k, v in sorted(scores.items())
                if k not in hard + soft}
    passed = bool(run_ids) and all(c["pass"] for c in checks)

    exp = client.read_project(project_name=name)
    record = {
        "agent": agent["agent"], "tier": registered["tier"],
        "decision": "certified" if passed else "blocked",
        "git_sha": sha, "pr": os.environ.get("PR_NUMBER") or None,
        "fingerprint": print_,
        "evidence": "carried forward" if carried else "re-gated" if args.experiment else "full run",
        "policy_version": policy["version"], "platform_ref": os.environ.get("PANTHEON_REF", "local"),
        "dataset": {"id": registered["dataset_id"], "tag": agent["dataset_tag"]},
        "experiment": {"name": exp.name, "id": str(exp.id), "url": exp.url},
        "baseline": baseline and {"name": baseline["name"], "id": baseline["id"]},
        "runs": len(run_ids), "repetitions": tier["repetitions"],
        "checks": checks, "reported": reported,
        "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    marks = {"gate": "passed" if passed else "blocked"}
    if passed and args.certify:
        marks |= {"certified": "true", "scores": json.dumps({c["key"]: c["score"] for c in checks})}
    client.update_project(exp.id, metadata={**(exp.metadata or {}), **marks})
    pathlib.Path("evidence.json").write_text(json.dumps(record, indent=2) + "\n")
    pathlib.Path("evidence.md").write_text(summary(record))
    print(summary(record))
    sys.exit(0 if passed else 1)


def summary(r: dict) -> str:
    icon = "✅" if r["decision"] == "certified" else "⛔"
    how = {"full run": "Full run.",
           "re-gated": "An existing experiment, gated again.",
           "carried forward": "Nothing that affects behaviour changed, so the evidence for this fingerprint "
                              "is carried forward."}[r["evidence"]]
    lines = [f"### {icon} {r['agent']}: {r['decision']} (tier {r['tier']}, policy {r['policy_version']})", "",
             f"{how} Fingerprint `{r['fingerprint']}`.", "",
             f"[Experiment]({r['experiment']['url']}) · dataset `{r['dataset']['tag']}` · "
             f"{r['runs']} runs ({r['repetitions']}× repetitions)", "",
             "| check | kind | score | required | certified baseline | runs scored | |",
             "|---|---|---|---|---|---|---|"]
    for c in r["checks"]:
        base = "—" if c["baseline"] is None else c["baseline"]
        lines.append(f"| `{c['key']}` | {c['kind']} fail | {c['score']} | {c['required']} | {base} | "
                     f"{c['scored']}/{r['runs']} | {'✅' if c['pass'] else '⛔'} |")
    for key, score in r["reported"].items():
        lines.append(f"| `{key}` | reported | {score} | — | — | | |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
