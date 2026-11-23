"""What the gate reads from LangSmith experiments, and the marks that it writes on them.

The gate keeps its state on the experiment itself, in the experiment's metadata:
`fingerprint`, `gate` (passed or blocked), `certified`, `scores` and `harbor`.
"""
from __future__ import annotations

import json
import os
import random
import time

from langsmith import Client

from patience import patiently

WAIT_SECONDS = int(os.environ.get("GATE_WAIT_SECONDS", 900))   # How long to wait for LangSmith to score the runs.


def newest_first(client: Client, dataset_id: str) -> list:
    experiments = patiently(lambda: list(client.list_projects(reference_dataset_id=dataset_id)))
    return sorted(experiments, key=lambda e: e.start_time, reverse=True)


def passed_with(client: Client, dataset_id: str, fingerprint: str) -> str | None:
    """The name of an experiment that passed the gate with this fingerprint, if there is one."""
    for experiment in newest_first(client, dataset_id):
        marks = experiment.metadata or {}
        if marks.get("fingerprint") == fingerprint and marks.get("gate") == "passed":
            return experiment.name
    return None


def certified_baseline(client: Client, dataset_id: str) -> dict | None:
    """The latest experiment that the gate certified, with its scores."""
    for experiment in newest_first(client, dataset_id):
        marks = experiment.metadata or {}
        if marks.get("certified") == "true":
            return {"name": experiment.name, "id": str(experiment.id), "scores": json.loads(marks["scores"])}
    return None


def collect_scores(client: Client, experiment: str, required: list[str]) -> tuple[int, dict[str, dict]]:
    """Return the number of runs in the experiment, and {feedback key: {run id: score}}.

    The scores come from each run's feedback statistics. LangSmith runs the bound
    evaluators after each run arrives. Poll until each required key has a score for
    each run, or until the wait time ends.
    """
    deadline = time.time() + WAIT_SECONDS
    while True:
        runs = patiently(lambda: list(client.list_runs(project_name=experiment, is_root=True)))
        scores: dict[str, dict] = {}
        for run in runs:
            for key, stats in (run.feedback_stats or {}).items():
                if stats.get("avg") is not None:
                    scores.setdefault(key, {})[str(run.id)] = float(stats["avg"])
        if all(len(scores.get(key, {})) == len(runs) for key in required) or time.time() > deadline:
            return len(runs), scores
        time.sleep(random.uniform(10, 20))   # Gates that started together do not ask together.


def mark(client: Client, experiment, marks: dict) -> None:
    patiently(client.update_project, experiment.id, metadata={**(experiment.metadata or {}), **marks})
