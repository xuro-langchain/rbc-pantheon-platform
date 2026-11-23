"""The release check. It tells an agent's CI if the latest certified build can go to Production.

    python gate/release.py --agent-repo .                      Decide. Print `deploy`, `commit` and `experiment`.
    python gate/release.py --agent-repo . --deployed ID        After the deploy. Mark experiment ID as deployed.
    python gate/release.py --agent-repo . --agent-file FILE    Check a second agent in the same repository.

The release state of a build is a mark on its certified experiment, `release`:

    awaiting approval    The gate certified the build, and its tier needs approval (refer to policy.yaml).
    approved             A person approved the build in the registry app. For a tier that needs
                         no approval, the gate approves the build when it certifies it.
    deployed             The agent's CI deployed the build to Production.

The registry app cannot call a CI system, so the agent's CI runs this check on a schedule.
Only the latest certified build can be deployed. A newer certified build replaces an older
one that was approved but not deployed.

The script reads its LangSmith settings from the environment, as certify.py does.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import sys

import yaml
from langsmith import Client

from experiments import latest_certified, mark, newest_first
from fingerprint import PLATFORM
from patience import patiently

AWAITING, APPROVED, DEPLOYED = "awaiting approval", "approved", "deployed"


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def certified_marks(needs_approval: bool, commit: str) -> dict:
    """The release marks for a build that the gate certified for the first time. `commit` is the commit on main."""
    if needs_approval:
        return {"release": AWAITING, "release_commit": commit}
    return {"release": APPROVED, "release_commit": commit, "approved_by": "policy", "approved_at": now()}


def decision(experiments: list) -> dict:
    """Decide if the agent's CI deploys to Production. `experiments` are the agent's experiments, newest first.

    Only the latest certified build counts, so an older build that was approved but not deployed is not deployed.
    """
    build = latest_certified(experiments)
    if build is None:
        return {"deploy": False, "commit": None, "experiment": None, "why": "No build is certified."}
    marks = build.metadata
    why = {
        AWAITING: "is awaiting approval in the registry app",
        APPROVED: f"is approved by {marks.get('approved_by')} and is not in Production",
        DEPLOYED: f"was deployed to Production at {marks.get('deployed_at')}",
    }.get(marks.get("release"), "was certified before the gate recorded releases")
    return {"deploy": marks.get("release") == APPROVED, "commit": marks.get("release_commit"),
            "experiment": str(build.id), "why": f"The latest certified build, {build.name}, {why}."}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent-repo", default=".")
    parser.add_argument("--agent-file", default="agent.yaml")
    parser.add_argument("--deployed", metavar="ID", help="The experiment of the build that was deployed.")
    args = parser.parse_args()
    client = Client()

    if args.deployed:
        experiment = patiently(client.read_project, project_id=args.deployed)
        mark(client, experiment, {"release": DEPLOYED, "deployed_at": now()})
        print(f"{experiment.name} is marked as deployed to Production.")
        return

    agent = yaml.safe_load((pathlib.Path(args.agent_repo) / args.agent_file).read_text())["agent"]
    registry = json.loads((PLATFORM / "registry.lock.json").read_text())
    if agent not in registry:
        sys.exit(f"{agent} is not registered with the platform.")
    decided = decision(newest_first(client, registry[agent]["dataset_id"]))
    print(decided["why"])
    outputs = (f"deploy={'true' if decided['deploy'] else 'false'}\n"
               f"commit={decided['commit'] or ''}\nexperiment={decided['experiment'] or ''}\n")
    print(outputs, end="")
    if "GITHUB_OUTPUT" in os.environ:   # A GitHub workflow reads the decision from this file.
        with open(os.environ["GITHUB_OUTPUT"], "a") as file:
            file.write(outputs)


if __name__ == "__main__":
    main()
