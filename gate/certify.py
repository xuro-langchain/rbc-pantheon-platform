"""The certification gate. Each agent's CI runs this script at a pinned platform release.

    python gate/certify.py --agent-repo .                      Run the gate.
    python gate/certify.py --agent-repo . --certify            On main. A pass becomes the certified baseline.
    python gate/certify.py --agent-repo . --experiment NAME    Apply the gate to an existing experiment.
    python gate/certify.py --agent-repo . --force              Do a full run in all conditions.

The gate does these steps:

1. It runs the agent on each example in its certification dataset.
2. It waits for the platform's evaluators. They are bound to the dataset, so
   LangSmith scores each run with them and an agent's repository cannot remove them.
3. It applies policy.yaml for the agent's risk tier.
4. It compares the scores with the last certified experiment.
5. It runs the Harbor suites that the agent's registration lists. Each trial must get the full reward.
6. It writes the evidence record. Exit code 1 blocks the merge.

A full run uses model calls. The gate does a full run only when the result can
change. If an experiment with the same fingerprint has passed, the gate uses
that evidence again.

The script is plain Python. GitHub Actions, GitLab, Jenkins or a laptop can run it.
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
import tempfile
import time

import yaml
from langsmith import Client, evaluate

PLATFORM = pathlib.Path(__file__).resolve().parents[1]
WAIT_SECONDS = int(os.environ.get("GATE_WAIT_SECONDS", 900))   # How long to wait for LangSmith to score the runs.


def load_env(repo: pathlib.Path) -> None:
    """Read the agent repository's .env file. In CI there is no file, and the secrets supply the same names."""
    env = repo / ".env"
    for line in env.read_text().splitlines() if env.exists() else []:
        key, _, value = line.partition("=")
        if key.strip() and not key.startswith("#") and value.strip():
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def resolve(ref: str):
    module, name = ref.split(":")
    return getattr(importlib.import_module(module), name)


def fingerprint(repo: pathlib.Path, policy: dict, registered: dict) -> str:
    """A hash of all the inputs that can change the gate's result.

    All tracked files in the agent's repository are inputs, except the paths
    that the policy lists under cannot_affect_behaviour. The platform owns that
    list, so a repository cannot reduce what the gate measures.

    A Harbor suite is an input only if the agent's registration lists it.
    """
    tracked = subprocess.run(["git", "ls-files"], cwd=repo, capture_output=True, text=True).stdout.split()
    inert = policy["cannot_affect_behaviour"]
    suites = registered.get("harbor", [])

    def is_input(f: str) -> bool:
        if f.startswith("harbor/tasks/"):
            return f.split("/")[2] in suites
        return not any(fnmatch.fnmatch(f, g) for g in inert)

    mine = [f for f in sorted(tracked) if (repo / f).is_file() and is_input(f)]
    theirs = ["policy/policy.yaml",
              *sorted(str(f.relative_to(PLATFORM)) for f in (PLATFORM / "evaluators").rglob("*.py"))]
    digest = hashlib.sha256()
    for root, paths in ((repo, mine), (PLATFORM, theirs)):
        for path in paths:
            digest.update(path.encode() + (root / path).read_bytes())
    digest.update(json.dumps(registered, sort_keys=True).encode())   # Only this agent's registration.
    for var in ("MODEL", "MODEL_ID"):   # A different model changes behaviour, wherever it is set.
        digest.update(os.environ.get(var, "").encode())
    return digest.hexdigest()[:16]


def same_fingerprint(client: Client, dataset_id: str, print_: str) -> str | None:
    """The name of an experiment that passed the gate with this fingerprint, if there is one."""
    experiments = sorted(client.list_projects(reference_dataset_id=dataset_id),
                         key=lambda e: e.start_time, reverse=True)
    for exp in experiments:
        meta = exp.metadata or {}
        if meta.get("fingerprint") == print_ and meta.get("gate") == "passed":
            return exp.name
    return None


def collect_scores(client: Client, experiment: str, required: list[str]) -> tuple[int, dict[str, dict]]:
    """Return the number of runs in the experiment, and {feedback key: {run id: score}}.

    The scores come from each run's feedback statistics. LangSmith runs the bound evaluators after
    each run arrives, so poll until each required key has a score for each run, or until the wait time ends.
    """
    deadline = time.time() + WAIT_SECONDS
    while True:
        runs = list(client.list_runs(project_name=experiment, is_root=True))
        scores: dict[str, dict] = {}
        for run in runs:
            for key, stats in (run.feedback_stats or {}).items():
                if stats.get("avg") is not None:
                    scores.setdefault(key, {})[str(run.id)] = float(stats["avg"])
        if all(len(scores.get(key, {})) == len(runs) for key in required) or time.time() > deadline:
            return len(runs), scores
        time.sleep(15)


def certified_baseline(client: Client, dataset_id: str) -> dict | None:
    """The latest experiment that this gate certified."""
    experiments = sorted(client.list_projects(reference_dataset_id=dataset_id),
                         key=lambda e: e.start_time, reverse=True)
    for exp in experiments:
        if (exp.metadata or {}).get("certified") == "true":
            return {"name": exp.name, "id": str(exp.id), "scores": json.loads(exp.metadata["scores"])}
    return None


def harbor_check(repo: pathlib.Path, suite: str) -> dict:
    """Run one Harbor suite with the agent's own harbor/run.sh. The suite passes if each trial gets the full reward."""
    jobs = pathlib.Path(tempfile.mkdtemp(prefix="harbor-"))
    subprocess.run(["harbor/run.sh", suite], cwd=repo, env={**os.environ, "HARBOR_JOBS": str(jobs)}, check=False)
    results = list(jobs.glob("*/result.json"))
    stats = next(iter(json.loads(results[0].read_text())["stats"]["evals"].values())) if results else None
    trials = stats["n_trials"] if stats else 0
    graded = trials - stats["n_errors"] if stats else 0
    reward = stats["metrics"][0]["reward"] if stats and stats["metrics"] else None
    return {"key": f"harbor:{suite}", "kind": "hard", "score": reward, "required": 1.0, "baseline": None,
            "scored": graded, "of": trials, "pass": bool(trials) and graded == trials and reward == 1.0,
            "failed_runs": []}


def check(key: str, kind: str, by_run: dict, runs: int, required: float, prior: float | None,
          max_regression: float) -> dict:
    mean = round(sum(by_run.values()) / len(by_run), 3) if by_run else None
    complete = len(by_run) == runs   # A check must score all runs. An incomplete check fails.
    if kind == "hard":
        passed = complete and mean == 1.0
    else:
        regressed = prior is not None and mean is not None and prior - mean > max_regression
        passed = complete and mean is not None and mean >= required and not regressed
    return {"key": key, "kind": kind, "score": mean, "required": required, "baseline": prior,
            "scored": len(by_run), "of": runs, "pass": passed,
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
    # Checks come from three places: the policy, the agent's registration, and the agent's repository.
    # Each place can add checks. None can remove a check.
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
            num_repetitions=tier["repetitions"], max_concurrency=8,
            experiment_prefix=f"{agent['agent']}-{sha}",
            metadata={"git_sha": sha, "git_ref": os.environ.get("GITHUB_REF_NAME", "local"),
                      "pr": os.environ.get("PR_NUMBER", ""), "policy_version": policy["version"],
                      "dataset_tag": agent["dataset_tag"], "tier": registered["tier"],
                      "fingerprint": print_},
        ).experiment_name
    runs, scores = collect_scores(client, name, hard + soft)

    baseline = certified_baseline(client, registered["dataset_id"])
    prior = (baseline or {}).get("scores", {})
    checks = [check(k, "hard", scores.get(k, {}), runs, 1.0, prior.get(k), 0) for k in hard]
    checks += [check(k, "soft", scores.get(k, {}), runs, tier["floor"], prior.get(k),
                     tier["max_regression"]) for k in soft]
    reported = {k: round(sum(v.values()) / len(v), 3) for k, v in sorted(scores.items())
                if k not in hard + soft}
    exp = client.read_project(project_name=name)
    # A Harbor suite runs one time for each experiment. A stored result is used again only if it graded trials.
    stored = {c["key"]: c for c in json.loads((exp.metadata or {}).get("harbor", "[]")) if c["of"]}
    harbor = [stored.get(f"harbor:{suite}") or harbor_check(repo, suite) for suite in registered.get("harbor", [])]
    checks += harbor
    passed = bool(runs) and all(c["pass"] for c in checks)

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
        "runs": runs, "repetitions": tier["repetitions"],
        "checks": checks, "reported": reported,
        "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    marks = {"gate": "passed" if passed else "blocked", "harbor": json.dumps(harbor)}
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
             "| check | kind | score | required | certified baseline | scored | |",
             "|---|---|---|---|---|---|---|"]
    for c in r["checks"]:
        base = "—" if c["baseline"] is None else c["baseline"]
        lines.append(f"| `{c['key']}` | {c['kind']} fail | {c['score']} | {c['required']} | {base} | "
                     f"{c['scored']}/{c['of']} | {'✅' if c['pass'] else '⛔'} |")
    for key, score in r["reported"].items():
        lines.append(f"| `{key}` | reported | {score} | — | — | | |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
