"""Tests for the gate's waits. They use no network and do not sleep."""
import pytest
from langsmith import APIConnectionError
from langsmith.utils import LangSmithRateLimitError, LangSmithUserError

import patience


class Busy:
    """A call that LangSmith refuses a number of times before it answers."""

    def __init__(self, refusals: int, refusal: Exception = LangSmithRateLimitError("Rate limit exceeded.")):
        self.refusals, self.refusal, self.calls = refusals, refusal, 0

    def __call__(self):
        self.calls += 1
        if self.calls <= self.refusals:
            raise self.refusal
        return "answer"


@pytest.fixture
def waits(monkeypatch):
    slept = []
    monkeypatch.setattr(patience.time, "sleep", slept.append)
    return slept


def test_a_busy_call_is_made_again(waits):
    call = Busy(refusals=3)
    assert patience.patiently(call) == "answer"
    assert call.calls == 4 and len(waits) == 3


def test_an_error_of_the_newer_calls_is_made_again(waits):
    """`client.runs.query` raises errors from a second set, which has no class in common with the first."""
    call = Busy(refusals=1, refusal=APIConnectionError(request=None))   # The error needs no request here.
    assert patience.patiently(call) == "answer"
    assert call.calls == 2


def test_each_wait_is_random_under_a_limit_that_doubles(waits):
    patience.patiently(Busy(refusals=7))
    limits = [min(patience.LONGEST_WAIT, patience.FIRST_LIMIT * 2 ** attempt) for attempt in range(7)]
    assert all(0 <= wait <= limit for wait, limit in zip(waits, limits))
    assert len(set(waits)) == len(waits)   # No two waits are the same, so gates do not ask together.


def test_it_stops_after_the_last_attempt(waits):
    with pytest.raises(LangSmithRateLimitError):
        patience.patiently(Busy(refusals=patience.ATTEMPTS))


def test_a_wrong_request_is_not_made_again(waits):
    def wrong():
        raise LangSmithUserError("bad request")
    with pytest.raises(LangSmithUserError):
        patience.patiently(wrong)
    assert waits == []


class TransportError(Exception):
    """Stands for an HTTP client's own error. The gate knows these by name."""


class ReadTimeout(TransportError):
    pass


def agent(failures: list[Exception]):
    """An entrypoint that raises each of `failures` in turn, and then answers."""
    calls = []

    def target(inputs: dict) -> dict:
        calls.append(inputs)
        if len(calls) <= len(failures):
            raise failures[len(calls) - 1]
        return {"memo": inputs["borrower"]}
    return target, calls


def test_a_run_that_a_timeout_cut_off_is_made_one_more_time():
    target, calls = agent([ReadTimeout("The read operation timed out")])
    assert patience.once_more_if_cut_off(target)({"borrower": "B001"}) == {"memo": "B001"}
    assert len(calls) == 2


def test_a_timeout_under_another_error_counts():
    wrapped = RuntimeError("the sandbox step failed")
    wrapped.__cause__ = ReadTimeout("The read operation timed out")
    target, calls = agent([wrapped])
    assert patience.once_more_if_cut_off(target)({"borrower": "B001"}) == {"memo": "B001"}


def test_a_second_timeout_is_the_result():
    target, calls = agent([ReadTimeout("first"), ReadTimeout("second")])
    with pytest.raises(ReadTimeout, match="second"):
        patience.once_more_if_cut_off(target)({"borrower": "B001"})
    assert len(calls) == 2


def test_an_error_of_the_agent_is_not_run_again():
    target, calls = agent([ValueError("the memo has no recommendation")])
    with pytest.raises(ValueError):
        patience.once_more_if_cut_off(target)({"borrower": "B001"})
    assert len(calls) == 1


def test_the_entrypoint_keeps_its_name_and_its_one_argument():
    """LangSmith reads the target's arguments to decide what to pass it."""
    import inspect
    target, _ = agent([])
    assert list(inspect.signature(patience.once_more_if_cut_off(target)).parameters) == ["inputs"]
