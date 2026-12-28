"""Retry an async call with exponential backoff and full jitter, inside one deadline."""

import asyncio
import random
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from resilience.deadline import Deadline


@dataclass(frozen=True)
class RetryPolicy:
    attempts: int = 3  # the first try included
    base_delay: float = 0.1
    max_delay: float = 2.0
    attempt_timeout: float = 10.0

    def __post_init__(self) -> None:
        if self.attempts < 1:
            raise ValueError("attempts must be at least 1")

    def delay(self, failures: int) -> float:
        """Seconds to wait after the given number of failures.

        Full jitter: anywhere between 0 and the backoff ceiling, so clients that failed
        together don't come back together.
        """
        ceiling = min(self.max_delay, self.base_delay * 2.0 ** (failures - 1))
        return random.uniform(0, ceiling)


async def retry[T](
    call: Callable[[float], Awaitable[T]],
    *,
    policy: RetryPolicy,
    deadline: Deadline,
    retry_on: Callable[[Exception], bool],
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Await `call(timeout)` until it returns, or its last error can't or mustn't be retried.

    `call` gets the seconds it may take: `attempt_timeout`, or less when the deadline is
    nearer. Enforcing it is the call's job, because only the client library can tell the
    server too. Only retry what is safe to run twice: a read, or a write with an idempotency
    key.
    """
    failures = 0
    while True:
        try:
            return await call(min(policy.attempt_timeout, deadline.remaining()))
        except Exception as e:
            failures += 1
            if failures >= policy.attempts or not retry_on(e):
                raise
            delay = policy.delay(failures)
            if delay >= deadline.remaining():
                raise  # no time left for another try: the real error beats a timeout
        await sleep(delay)
