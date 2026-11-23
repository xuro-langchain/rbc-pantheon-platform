"""How long the gate waits for an experiment's runs and scores. These tests use no network and do not sleep."""
from types import SimpleNamespace

import pytest

import experiments

CLIENT = SimpleNamespace(read_project=lambda project_name: SimpleNamespace(id="project", start_time=None))
ARRIVING = [{}, {"a": {"check_a": 1}}, {"a": {"check_a": 1}, "b": {}}, {"a": {"check_a": 1}, "b": {"check_a": 0}}]


@pytest.fixture
def polls(monkeypatch):
    """Each query finds one more step of an experiment whose two runs arrive and are scored one at a time."""
    steps = iter(ARRIVING)
    monkeypatch.setattr(experiments, "root_scores", lambda client, project_id, since: next(steps))
    monkeypatch.setattr(experiments.time, "sleep", lambda seconds: None)
    return steps


def test_the_gate_waits_for_the_expected_runs_and_their_scores(polls):
    assert experiments.collect_scores(CLIENT, "experiment", ["check_a"], expected=2) == (2, {"check_a": {"a": 1, "b": 0}})


def test_the_gate_stops_when_the_wait_ends(polls, monkeypatch):
    monkeypatch.setattr(experiments, "WAIT_SECONDS", -1)
    assert experiments.collect_scores(CLIENT, "experiment", ["check_a"], expected=2) == (0, {})


def test_with_no_expected_number_the_runs_that_arrived_are_all(polls):
    next(polls)   # One run has arrived, and it has its score.
    assert experiments.collect_scores(CLIENT, "experiment", ["check_a"], expected=None) == (1, {"check_a": {"a": 1}})


def test_the_last_decision_for_a_fingerprint(monkeypatch):
    """The newest experiment with the fingerprint gives the decision. An experiment that the gate did not mark gives none."""
    marked = [{"fingerprint": "abc"}, {"fingerprint": "abc", "gate": "blocked"}, {"fingerprint": "abc", "gate": "passed"}]
    monkeypatch.setattr(experiments, "newest_first", lambda client, dataset_id: [SimpleNamespace(metadata=marks) for marks in marked])
    assert experiments.last_decision(CLIENT, "dataset", "abc") == "blocked"
    assert experiments.last_decision(CLIENT, "dataset", "other") is None
