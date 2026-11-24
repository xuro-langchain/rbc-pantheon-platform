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
    full_marks = sum(score == 1 for score in by_run.values())
    regressed = baseline is not None and mean is not None and baseline - mean > max_regression
    if not by_run:
        why = "no run has a score"
    elif len(by_run) < runs:
        why = f"only {len(by_run)} of {runs} runs have a score"
    elif kind == "hard" and full_marks < runs:
        why = f"{full_marks} of {runs} runs passed, and every run must pass"
    elif kind == "soft" and mean < required:
        why = f"the mean is {mean}, and the floor is {required}"
    elif kind == "soft" and regressed:
        why = f"the mean is {mean}, which is more than {max_regression} below the certified baseline of {baseline}"
    else:
        why = None
    return {"key": key, "kind": kind, "score": mean, "required": required, "baseline": baseline,
            "scored": len(by_run), "of": runs, "full_marks": full_marks, "pass": why is None, "why": why,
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


def job_stats(job: pathlib.Path) -> dict:
    """The statistics of a Harbor job, from its result.json. A job here has one evaluation."""
    return next(iter(json.loads((job / "result.json").read_text())["stats"]["evals"].values()))


def harbor_check(repo: pathlib.Path, suite: str) -> dict:
    """One Harbor suite as a check. The suite passes if each trial gets the full reward."""
    job = run_suite(repo, suite)
    stats = job_stats(job) if job else None
    trials = stats["n_trials"] if stats else 0
    graded = trials - stats["n_errors"] if stats else 0
    exact = stats["metrics"][0]["reward"] if stats and stats["metrics"] else None
    reward = round(exact, 3) if exact is not None else None   # As a dataset check shows its mean.
    if not trials:
        why = "the suite ran no trials"
    elif graded < trials:
        why = f"only {graded} of {trials} trials were graded"
    elif exact != 1.0:
        why = f"the mean reward is {reward}, and every trial must get the full reward"
    else:
        why = None
    return {"key": f"harbor:{suite}", "kind": "hard", "score": reward, "required": 1.0, "baseline": None,
            "scored": graded, "of": trials, "pass": why is None, "why": why, "failed_runs": []}
