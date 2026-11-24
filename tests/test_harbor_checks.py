"""A Harbor suite as a check of the gate. These tests run no suite and use no network."""
import json
import pathlib
from types import SimpleNamespace

import certify
import checks


def test_a_suite_that_does_not_run_fails(monkeypatch):
    monkeypatch.setattr(checks, "run_suite", lambda repo, suite: None)   # harbor/run.sh made no job: no such suite.
    check = checks.harbor_check(pathlib.Path("."), "no-such-suite")
    assert (check["pass"], check["why"]) == (False, "the suite ran no trials")


def test_a_stored_result_is_used_again_only_if_it_graded_trials(monkeypatch):
    ran = []
    monkeypatch.setattr(certify, "harbor_check", lambda repo, suite: ran.append(suite))
    stored = [{"key": "harbor:starter", "of": 5}, {"key": "harbor:uploads", "of": 0}]   # The uploads job graded nothing.
    experiment = SimpleNamespace(metadata={"harbor": json.dumps(stored)})
    certify.harbor_checks(SimpleNamespace(repo=None, more_suites=["starter", "uploads"]), experiment)
    assert ran == ["uploads"]
