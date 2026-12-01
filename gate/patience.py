"""Ask LangSmith again when it is busy.

Many gates can run at the same time: one for each open pull request, for each agent.
LangSmith limits how often one key can ask, and a network call can fail. A gate
that stops for one of those reasons reports a failure that is not about the agent.

`patiently` makes the call again after a wait. Each wait is a random time up to a
limit that doubles: 2, 4, 8 ... seconds, to a maximum of 60. The random part
matters. Without it, gates that were stopped together ask again together.
"""
from __future__ import annotations

import functools
import random
import time

from langsmith import APIConnectionError, InternalServerError, RateLimitError
from langsmith.utils import LangSmithAPIError, LangSmithConnectionError, LangSmithRateLimitError

# Not the errors for a wrong request. The SDK has two sets of errors: the first is for the
# older calls, and the second is for `client.runs`, `client.agents` and `client.annotation_queues`.
BUSY = (LangSmithRateLimitError, LangSmithConnectionError, LangSmithAPIError,
        RateLimitError, APIConnectionError, InternalServerError)
ATTEMPTS = 8          # About four minutes in total, at most.
FIRST_LIMIT = 2.0
LONGEST_WAIT = 60.0


def patiently(call, *args, **kwargs):
    """Return call(*args, **kwargs). If LangSmith is busy, wait and call again, up to ATTEMPTS times."""
    for attempt in range(ATTEMPTS):
        try:
            return call(*args, **kwargs)
        except BUSY:
            if attempt == ATTEMPTS - 1:
                raise
            time.sleep(random.uniform(0, min(LONGEST_WAIT, FIRST_LIMIT * 2 ** attempt)))


# The classes of an error that says a connection was cut or timed out. The agent's sandbox and its model are
# reached through HTTP clients that do not share one class, so these are names, looked up in the error's ancestors.
CUT_OFF = {"TimeoutError", "ConnectionError", "TransportError", "TimeoutException", "APIConnectionError", "APITimeoutError"}


def cut_off(error: BaseException | None) -> bool:
    """Did a connection fail, here or in the error that caused this one?"""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if CUT_OFF & {cls.__name__ for cls in type(error).__mro__}:
            return True
        error = error.__cause__ or error.__context__
    return False


def once_more_if_cut_off(target):
    """The agent's entrypoint, run one more time when a connection fails under it.

    The gate runs the agent a hundred times or more, each in a sandbox. One timeout is not a result about the
    agent, and without this it fails a hard check and blocks the build. The second attempt's result stands,
    and so does each other kind of error: an agent that fails by itself must still fail the gate.
    """
    @functools.wraps(target)
    def run(inputs: dict) -> dict:
        try:
            return target(inputs)
        except Exception as error:
            if not cut_off(error):
                raise
            return target(inputs)
    return run
