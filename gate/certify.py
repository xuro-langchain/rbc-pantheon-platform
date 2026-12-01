"""The certification gate. Each agent's CI runs this script at a pinned platform release.

    python gate/certify.py --agent-repo .                      Run the gate.
    python gate/certify.py --agent-repo . --certify            On main. A pass becomes the certified baseline.
    python gate/certify.py --agent-repo . --experiment NAME    Apply the gate to an existing experiment.
    python gate/certify.py --agent-repo . --force              Do a full run in all conditions.
    python gate/certify.py --agent-repo . --agent-file FILE    Certify a second agent in the same repository.
    python gate/certify.py --agent-repo . --base COMMIT        Do nothing if the change since COMMIT cannot affect the agent.

The gate does these steps:

1. It runs the agent on each example in its certification dataset. An agent whose
   file has no `entrypoint` is certified on a Harbor suite instead: the suite is the
   dataset, a trial is a run, and the verifier's checks are the scores. Harbor
   records each job in LangSmith as an experiment, so the steps after this one are the same.
2. It waits for the platform's evaluators. They are bound to the dataset, so
   LangSmith scores each run with them and an agent's repository cannot remove them.
3. It applies policy.yaml for the agent's risk tier.
4. It compares the scores with the last certified experiment.
5. It runs the Harbor suites that the agent's registration lists. Each trial must get the full reward.
6. It writes the evidence record. Exit code 1 blocks the merge.
7. On main, it marks a build that it certifies for the first time as approved for Production
   or as awaiting approval. The agent's tier decides which (refer to release.py).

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

from checks import harbor_check, harbor_experiment, job_stats, run_suite, score_check
from evidence import summary
from experiments import certified_baseline, collect_scores, last_decision, mark, passed_with
from fingerprint import PLATFORM, fingerprint, fingerprint_at
from patience import once_more_if_cut_off, patiently
from release import certified_marks

# On a pull request, GITHUB_SHA is a temporary merge commit. The workflow puts the commit of the branch in GATE_COMMIT.
FULL_COMMIT = os.environ.get("GATE_COMMIT") or os.environ.get("GITHUB_SHA", "local")
COMMIT = FULL_COMMIT[:7]
# On a pull request, GITHUB_REF_NAME is `<number>/merge`, and GITHUB_HEAD_REF is the name of the branch.
BRANCH = os.environ.get("GITHUB_HEAD_REF") or os.environ.get("GITHUB_REF_NAME") or "local"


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

    @property
    def on_harbor(self) -> bool:
        """Is this agent certified on a Harbor suite, with no dataset run of its own?"""
        return "entrypoint" not in self.agent

    @property
    def more_suites(self) -> list[str]:
        """The Harbor suites that the gate runs after the main experiment."""
        suites = self.registered["harbor"]
        return suites[1:] if self.on_harbor else suites

    # Checks come from three places: the policy, the agent's registration, and the agent's repository.
    # The policy and the registration can add hard and soft checks. The repository can add soft checks only.
    # No place can remove a check.
    @property
    def hard(self) -> list[str]:
        return self.policy["hard_fail"] + self.registered["hard_fail"]

    @property
    def soft(self) -> list[str]:
        return self.policy["soft_fail"] + self.registered["soft_fail"] + self.agent.get("soft_fail", [])


def load_subject(repo: pathlib.Path, agent_file: str) -> Subject:
    agent = yaml.safe_load((repo / agent_file).read_text())
    registry = json.loads((PLATFORM / "registry.lock.json").read_text())
    if agent["agent"] not in registry:
        sys.exit(f"{agent['agent']} is not registered with the platform.")
    # A registration can set the dataset version. Then the agent's team proposes a new one to the platform repository.
    pinned = registry[agent["agent"]].get("dataset_tag")
    if pinned:
        if agent.get("dataset_tag", pinned) != pinned:
            sys.exit(f"{agent['agent']}: {agent_file} has dataset_tag {agent['dataset_tag']}, and the platform's registration "
                     f"has {pinned}. To change the version, open a pull request on the registration in the platform repository.")
        agent["dataset_tag"] = pinned
    policy = yaml.safe_load((PLATFORM / "policy/policy.yaml").read_text())
    return Subject(repo, agent, registry[agent["agent"]], policy)


def imported(reference: str):
    """The object that a `module:name` reference in agent.yaml points to."""
    module, name = reference.split(":")
    return getattr(importlib.import_module(module), name)


def run_agent(client: Client, subject: Subject, print_: str) -> tuple[str, int]:
    """Run the agent on its certification dataset. Return the name of the experiment and its number of runs."""
    agent, registered = subject.agent, subject.registered
    examples = patiently(lambda: list(client.list_examples(dataset_id=registered["dataset_id"], as_of=agent["dataset_tag"])))
    experiment = evaluate(
        once_more_if_cut_off(imported(agent["entrypoint"])), data=examples, evaluators=imported(agent["evaluators"]),
        num_repetitions=subject.tier["repetitions"], max_concurrency=8,
        # The branch is in the name, so that a person can tell the experiments of one dataset apart.
        experiment_prefix=f"{agent['agent']}-{BRANCH.replace('/', '-')}-{COMMIT}",
        metadata={"git_sha": COMMIT, "git_ref": BRANCH,
                  "pr": os.environ.get("PR_NUMBER", ""), "policy_version": subject.policy["version"],
                  "dataset_tag": agent["dataset_tag"], "tier": registered["tier"], "fingerprint": print_},
    )
    return experiment.experiment_name, len(examples) * subject.tier["repetitions"]


def run_on_harbor(client: Client, subject: Subject, print_: str) -> tuple[str, int]:
    """Run the agent's first Harbor suite, one time for each repetition.

    Return the name of the experiment and its number of runs. A trial is a run.
    """
    job = run_suite(subject.repo, subject.registered["harbor"][0], attempts=subject.tier["repetitions"])
    experiment = job and harbor_experiment(client, subject.registered["dataset_id"], job)
    if experiment is None:
        sys.exit("The Harbor suite made no experiment in LangSmith. Look at the job log.")
    mark(client, experiment, {"fingerprint": print_, "policy_version": subject.policy["version"], "git_sha": COMMIT})
    return experiment.name, job_stats(job)["n_trials"]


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
    return [stored.get(f"harbor:{suite}") or harbor_check(subject.repo, suite) for suite in subject.more_suites]


def nothing_to_decide(client: Client, subject: Subject, repo: pathlib.Path, base: str, print_: str) -> bool:
    """Is the agent the same as it was at the base commit?

    Git does not have the base commit after a forced push. Then the gate's last decision answers:
    if the gate blocked this fingerprint before, the change brought nothing new to decide.
    A fingerprint that passed before goes on, because main must certify it.
    """
    at_base = fingerprint_at(repo, base, subject.policy, subject.registered)
    if at_base is not None:
        return at_base == print_
    return last_decision(client, subject.registered["dataset_id"], print_) == "blocked"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent-repo", default=".")
    parser.add_argument("--agent-file", default="agent.yaml")
    parser.add_argument("--certify", action="store_true")
    parser.add_argument("--experiment")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--base", help="A commit. If the change since it cannot affect the agent, the gate does not run.")
    args = parser.parse_args()

    repo = pathlib.Path(args.agent_repo).resolve()
    sys.path[:0] = [str(repo), str(repo / "src")]   # The agent's entrypoint and evaluators are imported from here.
    subject = load_subject(repo, args.agent_file)
    dataset_id = subject.registered["dataset_id"]
    client = Client()

    # Get an experiment: the one named, one that already passed with this fingerprint, or a new full run.
    print_ = fingerprint(repo, subject.policy, subject.registered)
    # Two agents can share a repository. A change to one must not put the other's decision on the pull request.
    if args.base and nothing_to_decide(client, subject, repo, args.base, print_):
        print(f"{subject.agent['agent']}: this change cannot affect the agent. The gate did not run.")
        return
    carried = None if args.force or args.experiment else passed_with(client, dataset_id, print_)
    run = run_on_harbor if subject.on_harbor else run_agent
    name, expected = args.experiment or carried, None   # For an existing experiment, the number of runs is not known.
    if name is None:
        name, expected = run(client, subject, print_)
    evidence = "re-gated" if args.experiment else "carried forward" if carried else "full run"

    # Decide.
    runs, scores = collect_scores(client, name, subject.hard + subject.soft, expected)
    baseline = certified_baseline(client, dataset_id)
    checks, reported = apply_policy(subject, runs, scores, (baseline or {}).get("scores", {}))
    experiment = patiently(client.read_project, project_name=name)
    harbor = harbor_checks(subject, experiment)
    checks += harbor
    all_arrived = bool(runs) and (expected is None or runs >= expected)
    passed = all_arrived and all(check["pass"] for check in checks)
    # A change passes the gate on its pull request, and its evidence is carried forward on main.
    # So a caller deploys when an experiment is certified for the first time, not when the evidence is a full run.
    newly_certified = passed and args.certify and (experiment.metadata or {}).get("certified") != "true"

    # Record the decision: on the experiment, and in the evidence record.
    marks = {"gate": "passed" if passed else "blocked", "harbor": json.dumps(harbor),
             "blocked_by": json.dumps([check["key"] for check in checks if not check["pass"]])}
    if passed and args.certify:
        marks |= {"certified": "true", "scores": json.dumps({check["key"]: check["score"] for check in checks})}
    if newly_certified:
        # The experiment can be from a pull request. The build to deploy is this commit on main.
        marks |= certified_marks(subject.tier["approval"], FULL_COMMIT)
    mark(client, experiment, marks)

    record = {
        "agent": subject.agent["agent"], "tier": subject.registered["tier"],
        "decision": "certified" if passed else "blocked", "newly_certified": newly_certified,
        "git_sha": COMMIT, "pr": os.environ.get("PR_NUMBER") or None,
        "fingerprint": print_, "evidence": evidence,
        "policy_version": subject.policy["version"], "platform_ref": os.environ.get("PANTHEON_REF", "local"),
        "dataset": {"id": dataset_id, "tag": subject.agent.get("dataset_tag")},
        "experiment": {"name": experiment.name, "id": str(experiment.id), "url": experiment.url},
        "baseline": baseline and {"name": baseline["name"], "id": baseline["id"]},
        "runs": runs, "expected_runs": expected, "repetitions": subject.tier["repetitions"],
        "checks": checks, "reported": reported,
        "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    pathlib.Path("evidence.json").write_text(json.dumps(record, indent=2) + "\n")
    pathlib.Path("evidence.md").write_text(summary(record))
    print(summary(record))
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
