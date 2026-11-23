"""The fingerprint: a hash of all the inputs that can change the gate's result.

The gate uses it to decide whether a full run is necessary. If an experiment
with the same fingerprint has passed, the gate uses that evidence again.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import pathlib
import subprocess

PLATFORM = pathlib.Path(__file__).resolve().parents[1]


def agent_inputs(repo: pathlib.Path, policy: dict, registered: dict) -> list[str]:
    """The tracked files in the agent's repository that can change the result.

    All tracked files count, except the paths that the policy lists under
    cannot_affect_behaviour. The platform owns that list, so a repository cannot
    reduce what the gate measures. A Harbor suite counts only if the agent's
    registration lists it.
    """
    tracked = subprocess.run(["git", "ls-files"], cwd=repo, capture_output=True, text=True).stdout.split()
    inert = policy["cannot_affect_behaviour"]
    suites = registered.get("harbor", [])

    def is_input(path: str) -> bool:
        if path.startswith("harbor/tasks/"):
            return path.split("/")[2] in suites
        return not any(fnmatch.fnmatch(path, pattern) for pattern in inert)

    return [path for path in sorted(tracked) if (repo / path).is_file() and is_input(path)]


def platform_inputs() -> list[str]:
    """The policy and all the platform's evaluators."""
    evaluators = sorted(str(path.relative_to(PLATFORM)) for path in (PLATFORM / "evaluators").rglob("*.py"))
    return ["policy/policy.yaml", *evaluators]


def fingerprint(repo: pathlib.Path, policy: dict, registered: dict) -> str:
    digest = hashlib.sha256()
    for root, paths in ((repo, agent_inputs(repo, policy, registered)), (PLATFORM, platform_inputs())):
        for path in paths:
            digest.update(path.encode() + (root / path).read_bytes())
    digest.update(json.dumps(registered, sort_keys=True).encode())   # Only this agent's registration.
    for variable in ("MODEL", "MODEL_ID"):   # A different model changes behaviour, wherever it is set.
        digest.update(os.environ.get(variable, "").encode())
    return digest.hexdigest()[:16]
