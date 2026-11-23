"""The checks that the gate applies. Each check is a dict that goes into the evidence record."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import tempfile

from patience import patiently


def score_check(key: str, kind: str, by_run: dict, runs: int, required: float,
                baseline: float | None = None, max_regression: float = 0) -> dict:
    """A check on one feedback key.

    A hard fail passes only if each run scores 1. A soft fail passes if the mean
    is at or above the floor and has not fallen too far below the certified baseline.
    A check must score all runs. An incomplete check fails.
    """
    mean = round(sum(by_run.values()) / len(by_run), 3) if by_run else None
    complete = len(by_run) == runs
    if kind == "hard":
        passed = complete and mean == 1.0
    else:
        regressed = baseline is not None and mean is not None and baseline - mean > max_regression
        passed = complete and mean is not None and mean >= required and not regressed
    return {"key": key, "kind": kind, "score": mean, "required": required, "baseline": baseline,
            "scored": len(by_run), "of": runs, "pass": passed,
            "failed_runs": [run for run, score in by_run.items() if score < 1][:5]}


def run_suite(repo: pathlib.Path, suite: str, attempts: int = 1) -> pathlib.Path | None:
    """Run one Harbor suite with the agent's own harbor/run.sh. Return the folder of the job, if there is one."""
    jobs = pathlib.Path(tempfile.mkdtemp(prefix="harbor-"))
    subprocess.run(["harbor/run.sh", suite, "agent", "-k", str(attempts)], cwd=repo,
                   env={**os.environ, "HARBOR_JOBS": str(jobs)}, check=False)
    results = list(jobs.glob("*/result.json"))
    return results[0].parent if results else None


def harbor_experiment(client, dataset_id: str, job: pathlib.Path):
    """The LangSmith experiment that Harbor made for a job. Harbor puts the job's name in the experiment's metadata."""
    experiments = patiently(lambda: list(client.list_projects(reference_dataset_id=dataset_id)))
    return next((experiment for experiment in experiments
                 if (experiment.metadata or {}).get("harbor_job_name") == job.name), None)


def harbor_check(repo: pathlib.Path, suite: str) -> dict:
    """One Harbor suite as a check. The suite passes if each trial gets the full reward."""
    job = run_suite(repo, suite)
    stats = next(iter(json.loads((job / "result.json").read_text())["stats"]["evals"].values())) if job else None
    trials = stats["n_trials"] if stats else 0
    graded = trials - stats["n_errors"] if stats else 0
    reward = stats["metrics"][0]["reward"] if stats and stats["metrics"] else None
    return {"key": f"harbor:{suite}", "kind": "hard", "score": reward, "required": 1.0, "baseline": None,
            "scored": graded, "of": trials, "pass": bool(trials) and graded == trials and reward == 1.0,
            "failed_runs": []}
