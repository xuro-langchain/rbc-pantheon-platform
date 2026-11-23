"""What the gate reads from LangSmith experiments, and the marks that it writes on them.

The gate keeps its state on the experiment itself, in the experiment's metadata:
`fingerprint`, `gate` (passed or blocked), `blocked_by`, `certified`, `scores` and `harbor`.
The release marks of a certified build are there too (refer to release.py).
"""
from __future__ import annotations

import asyncio
import datetime as dt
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


def query_runs(client: Client, project_id, selects: list[str], days: int = 90, limit: int | None = None,
               since: dt.datetime | None = None, **filters) -> list:
    """The runs of a project, newest first. Each run has the fields in `selects`.

    The runs are those that started after `since`. Without `since`, they are those from the last `days` days.
    The query has a start time, because without one it returns only the last day.
    `filters` are the other arguments of `client.runs.query`, for example `is_root=True`.
    """
    since = since or dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)

    async def query() -> list:
        runs = []
        async for run in client.runs.query(project_ids=[str(project_id)], min_start_time=since, selects=selects,
                                           page_size=min(limit or 1000, 1000), **filters):
            runs.append(run)
            if len(runs) == limit:
                break
        return runs

    return patiently(lambda: asyncio.run(query()))


def scores_of(run) -> dict[str, float]:
    """The mean of each score on a run that was queried with FEEDBACK_STATS: {feedback key: score}."""
    return {key: float(stats.avg) for key, stats in (run.feedback_stats or {}).items() if stats.avg is not None}


def root_scores(client: Client, project_id, **window) -> dict[str, dict[str, float]]:
    """Each root run of a project, with its scores: {run id: {feedback key: score}}.

    LangSmith computes a run's feedback statistics, so one query returns all the scores.
    `window` is `days` or `since`, as in `query_runs`.
    """
    runs = query_runs(client, project_id, ["ID", "FEEDBACK_STATS"], is_root=True, **window)
    return {str(run.id): scores_of(run) for run in runs}


def passed_with(client: Client, dataset_id: str, fingerprint: str) -> str | None:
    """The name of an experiment that passed the gate with this fingerprint, if there is one."""
    for experiment in newest_first(client, dataset_id):
        marks = experiment.metadata or {}
        if marks.get("fingerprint") == fingerprint and marks.get("gate") == "passed":
            return experiment.name
    return None


def last_decision(client: Client, dataset_id: str, fingerprint: str) -> str | None:
    """The gate's newest decision for this fingerprint: "passed", "blocked", or None if it made no decision."""
    for experiment in newest_first(client, dataset_id):
        marks = experiment.metadata or {}
        if marks.get("fingerprint") == fingerprint and marks.get("gate"):
            return marks["gate"]
    return None


def latest_certified(experiments: list):
    """The latest experiment that the gate certified, if there is one. `experiments` are newest first."""
    return next((e for e in experiments if (e.metadata or {}).get("certified") == "true"), None)


def certified_baseline(client: Client, dataset_id: str) -> dict | None:
    """The latest experiment that the gate certified, with its scores."""
    experiment = latest_certified(newest_first(client, dataset_id))
    return experiment and {"name": experiment.name, "id": str(experiment.id),
                           "scores": json.loads(experiment.metadata["scores"])}


def collect_scores(client: Client, experiment: str, required: list[str],
                   expected: int | None) -> tuple[int, dict[str, dict]]:
    """Return the number of runs in the experiment, and {feedback key: {run id: score}}.

    The scores come from each run's feedback statistics. LangSmith runs the bound
    evaluators after each run arrives. Poll until `expected` runs have arrived and each
    required key has a score for each run, or until the wait time ends. If `expected`
    is None, the number of runs is not known, and the runs that have arrived are taken as all.
    """
    project = patiently(client.read_project, project_name=experiment)
    deadline = time.time() + WAIT_SECONDS
    while True:
        # Ask from the start of the experiment. A carried-forward experiment can be older than the default window.
        by_run = root_scores(client, project.id, since=project.start_time)
        scores: dict[str, dict] = {}
        for run, run_scores in by_run.items():
            for key, score in run_scores.items():
                scores.setdefault(key, {})[run] = score
        arrived = expected is None or len(by_run) >= expected
        scored = all(len(scores.get(key, {})) == len(by_run) for key in required)
        if (arrived and scored) or time.time() > deadline:
            return len(by_run), scores
        time.sleep(random.uniform(10, 20))   # Gates that started together do not ask together.


def mark(client: Client, experiment, marks: dict) -> None:
    """Add marks to an experiment. The other marks stay as they are.

    An update writes the whole metadata. So this function reads the metadata again first:
    a person can approve the build in the registry app while the gate runs.
    """
    current = patiently(client.read_project, project_id=experiment.id).metadata or {}
    patiently(client.update_project, experiment.id, metadata={**current, **marks})
