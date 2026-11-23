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
change (refer to fingerprint.py).

The script reads its LangSmith and model settings from the environment. In CI,
the secrets set them. On a laptop, use `uv run --env-file .env`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib
import json
import os
import pathlib
import sys
from dataclasses import dataclass

import yaml
from langsmith import Client, evaluate

from checks import harbor_check, score_check
from evidence import summary
from experiments import certified_baseline, collect_scores, mark, passed_with
from fingerprint import PLATFORM, fingerprint


@dataclass
class Subject:
    """The agent that the gate certifies, and the rules that apply to it."""
    repo: pathlib.Path
    agent: dict        # The agent repository's agent.yaml.
    registered: dict   # The agent's entry in the platform's registry.
    policy: dict       # The platform's policy.yaml.

    @property
    def tier(self) -> dict:
        return self.policy["tiers"][self.registered["tier"]]

    # Checks come from three places: the policy, the agent's registration, and the agent's repository.
    # Each place can add checks. None can remove a check.
    @property
    def hard(self) -> list[str]:
        return self.policy["hard_fail"] + self.registered["hard_fail"]

    @property
    def soft(self) -> list[str]:
        return self.policy["soft_fail"] + self.registered["soft_fail"] + self.agent.get("soft_fail", [])


def load_subject(repo: pathlib.Path) -> Subject:
    agent = yaml.safe_load((repo / "agent.yaml").read_text())
    registry = json.loads((PLATFORM / "registry.lock.json").read_text())
    if agent["agent"] not in registry:
        sys.exit(f"{agent['agent']} is not registered with the platform.")
    policy = yaml.safe_load((PLATFORM / "policy/policy.yaml").read_text())
    return Subject(repo, agent, registry[agent["agent"]], policy)


def imported(reference: str):
    """The object that a `module:name` reference in agent.yaml points to."""
    module, name = reference.split(":")
    return getattr(importlib.import_module(module), name)


def run_agent(client: Client, subject: Subject, commit: str, print_: str) -> str:
    """Run the agent on its certification dataset. Return the name of the experiment."""
    agent, registered = subject.agent, subject.registered
    examples = client.list_examples(dataset_id=registered["dataset_id"], as_of=agent["dataset_tag"])
    experiment = evaluate(
        imported(agent["entrypoint"]), data=examples, evaluators=imported(agent["evaluators"]),
        num_repetitions=subject.tier["repetitions"], max_concurrency=8,
        experiment_prefix=f"{agent['agent']}-{commit}",
        metadata={"git_sha": commit, "git_ref": os.environ.get("GITHUB_REF_NAME", "local"),
                  "pr": os.environ.get("PR_NUMBER", ""), "policy_version": subject.policy["version"],
                  "dataset_tag": agent["dataset_tag"], "tier": registered["tier"], "fingerprint": print_},
    )
    return experiment.experiment_name


def apply_policy(subject: Subject, runs: int, scores: dict, baseline_scores: dict) -> tuple[list[dict], dict]:
    """Return the checks on the scores, and the mean of each score that no check uses."""
    tier = subject.tier
    checks = [score_check(key, "hard", scores.get(key, {}), runs, required=1.0, baseline=baseline_scores.get(key))
              for key in subject.hard]
    checks += [score_check(key, "soft", scores.get(key, {}), runs, required=tier["floor"],
                           baseline=baseline_scores.get(key), max_regression=tier["max_regression"])
               for key in subject.soft]
    gated = subject.hard + subject.soft
    reported = {key: round(sum(by_run.values()) / len(by_run), 3)
                for key, by_run in sorted(scores.items()) if key not in gated}
    return checks, reported


def harbor_checks(subject: Subject, experiment) -> list[dict]:
    """One check for each registered Harbor suite.

    A suite runs one time for each experiment. A stored result is used again only if it graded trials.
    """
    stored = {check["key"]: check for check in json.loads((experiment.metadata or {}).get("harbor", "[]"))
              if check["of"]}
    return [stored.get(f"harbor:{suite}") or harbor_check(subject.repo, suite)
            for suite in subject.registered.get("harbor", [])]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent-repo", default=".")
    parser.add_argument("--certify", action="store_true")
    parser.add_argument("--experiment")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    repo = pathlib.Path(args.agent_repo).resolve()
    sys.path[:0] = [str(repo), str(repo / "src")]   # The agent's entrypoint and evaluators are imported from here.
    subject = load_subject(repo)
    dataset_id = subject.registered["dataset_id"]
    commit = os.environ.get("GITHUB_SHA", "local")[:7]
    client = Client()

    # Get an experiment: the one named, one that already passed with this fingerprint, or a new full run.
    print_ = fingerprint(repo, subject.policy, subject.registered)
    carried = None if args.force or args.experiment else passed_with(client, dataset_id, print_)
    name = args.experiment or carried or run_agent(client, subject, commit, print_)
    evidence = "re-gated" if args.experiment else "carried forward" if carried else "full run"

    # Decide.
    runs, scores = collect_scores(client, name, subject.hard + subject.soft)
    baseline = certified_baseline(client, dataset_id)
    checks, reported = apply_policy(subject, runs, scores, (baseline or {}).get("scores", {}))
    experiment = client.read_project(project_name=name)
    harbor = harbor_checks(subject, experiment)
    checks += harbor
    passed = bool(runs) and all(check["pass"] for check in checks)

    # Record the decision: on the experiment, and in the evidence record.
    marks = {"gate": "passed" if passed else "blocked", "harbor": json.dumps(harbor)}
    if passed and args.certify:
        marks |= {"certified": "true", "scores": json.dumps({check["key"]: check["score"] for check in checks})}
    mark(client, experiment, marks)

    record = {
        "agent": subject.agent["agent"], "tier": subject.registered["tier"],
        "decision": "certified" if passed else "blocked",
        "git_sha": commit, "pr": os.environ.get("PR_NUMBER") or None,
        "fingerprint": print_, "evidence": evidence,
        "policy_version": subject.policy["version"], "platform_ref": os.environ.get("PANTHEON_REF", "local"),
        "dataset": {"id": dataset_id, "tag": subject.agent["dataset_tag"]},
        "experiment": {"name": experiment.name, "id": str(experiment.id), "url": experiment.url},
        "baseline": baseline and {"name": baseline["name"], "id": baseline["id"]},
        "runs": runs, "repetitions": subject.tier["repetitions"],
        "checks": checks, "reported": reported,
        "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    pathlib.Path("evidence.json").write_text(json.dumps(record, indent=2) + "\n")
    pathlib.Path("evidence.md").write_text(summary(record))
    print(summary(record))
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
