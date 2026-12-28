from __future__ import annotations

import pytest
from resilience import Deadline, RetryPolicy, retry


class Flaky:
    def __init__(self, *errors: Exception) -> None:
        self.errors = list(errors)
        self.timeouts: list[float] = []

    async def __call__(self, timeout: float) -> str:
        self.timeouts.append(timeout)
        if self.errors:
            raise self.errors.pop(0)
        return "ok"


async def run(call: Flaky, policy: RetryPolicy | None = None, seconds: float = 60) -> list[float]:
    slept: list[float] = []

    async def sleep(delay: float) -> None:
        slept.append(delay)

    result = await retry(
        call,
        policy=policy or RetryPolicy(),
        deadline=Deadline.after(seconds),
        retry_on=lambda e: isinstance(e, ConnectionError),
        sleep=sleep,
    )
    assert result == "ok"
    return slept


async def test_a_transient_error_is_retried_after_a_jittered_wait() -> None:
    call = Flaky(ConnectionError(), ConnectionError())
    first, second = await run(call)
    assert len(call.timeouts) == 3
    assert 0 <= first <= 0.1 and 0 <= second <= 0.2


async def test_an_error_that_is_not_retryable_is_raised_at_once() -> None:
    call = Flaky(ValueError("bad input"))
    with pytest.raises(ValueError, match="bad input"):
        await run(call)
    assert len(call.timeouts) == 1


async def test_the_last_error_is_raised_when_attempts_run_out() -> None:
    call = Flaky(*(ConnectionError(str(i)) for i in range(5)))
    with pytest.raises(ConnectionError, match="2"):
        await run(call)
    assert len(call.timeouts) == 3


async def test_attempts_share_one_deadline() -> None:
    call = Flaky(ConnectionError())
    await run(call, RetryPolicy(attempt_timeout=10, base_delay=0), seconds=5)
    assert all(t <= 5 for t in call.timeouts)

    spent = Flaky(ConnectionError("real cause"))
    with pytest.raises(ConnectionError, match="real cause"):
        await run(spent, seconds=0)
    assert len(spent.timeouts) == 1


def test_backoff_stops_growing_at_the_maximum() -> None:
    policy = RetryPolicy(base_delay=1, max_delay=3)
    assert max(policy.delay(20) for _ in range(200)) <= 3
