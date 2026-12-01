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
import tempfile

PLATFORM = pathlib.Path(__file__).resolve().parents[1]


def agent_inputs(repo: pathlib.Path, policy: dict, registered: dict) -> list[str]:
    """The tracked files in the agent's repository that can change the result.

    All tracked files count, except the paths that the policy lists under
    cannot_affect_behaviour. The platform owns that list, so a repository cannot
    reduce what the gate measures. A Harbor suite counts only if the agent's
    registration lists it.

    Two agents can share a repository. The registration of each one says which
    paths are its own: `paths` (only these count) or `ignores` (these do not count).
    """
    # If git fails, stop. An empty list of files makes a fingerprint that no change can move.
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=repo, capture_output=True, text=True, check=True).stdout
    tracked = [path for path in listed.split("\0") if path]   # NUL separates the paths, so a path can contain a space.
    inert = policy["cannot_affect_behaviour"]
    suites = registered["harbor"]
    own, not_own = registered.get("paths"), registered.get("ignores", [])

    def matches(path: str, patterns: list[str]) -> bool:
        return any(fnmatch.fnmatch(path, pattern) for pattern in patterns)

    def is_input(path: str) -> bool:
        if path.startswith("harbor/tasks/"):
            return path.split("/")[2] in suites
        if matches(path, inert + not_own):
            return False
        return own is None or matches(path, own)

    return [path for path in sorted(tracked) if (repo / path).is_file() and is_input(path)]


def platform_inputs() -> list[str]:
    """The policy, all the platform's evaluators of each kind, and the datasets that the platform keeps as files."""
    kinds = (("evaluators", "*.py"), ("judges", "*.json"), ("trajectory", "*.py"), ("decision-models", "*.json"),
             ("datasets", "*.jsonl"))
    files = sorted(str(path.relative_to(PLATFORM)) for folder, pattern in kinds for path in (PLATFORM / folder).rglob(pattern))
    return ["policy/policy.yaml", *files]


def fingerprint(repo: pathlib.Path, policy: dict, registered: dict) -> str:
    digest = hashlib.sha256()
    for root, paths in ((repo, agent_inputs(repo, policy, registered)), (PLATFORM, platform_inputs())):
        for path in paths:
            digest.update(path.encode() + (root / path).read_bytes())
    digest.update(json.dumps(registered, sort_keys=True).encode())   # Only this agent's registration.
    # A different model or reasoning effort changes behaviour, wherever it is set.
    for variable in ("MODEL", "MAINTAINER_MODEL", "MODEL_REASONING_EFFORT"):
        digest.update(os.environ.get(variable, "").encode())
    return digest.hexdigest()[:16]


def fingerprint_at(repo: pathlib.Path, commit: str, policy: dict, registered: dict) -> str | None:
    """The fingerprint of the repository as it was at a commit. None if git does not have the commit."""
    with tempfile.TemporaryDirectory() as folder:
        added = subprocess.run(["git", "worktree", "add", "--detach", folder, commit], cwd=repo, capture_output=True)
        if added.returncode:
            return None
        try:
            return fingerprint(pathlib.Path(folder), policy, registered)
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", folder], cwd=repo, capture_output=True)
