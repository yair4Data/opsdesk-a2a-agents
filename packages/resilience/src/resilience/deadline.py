"""One time budget shared by everything an operation does, retries and waits included."""

import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Deadline:
    at: float  # on the monotonic clock, which wall-clock changes don't move

    @classmethod
    def after(cls, seconds: float) -> "Deadline":
        return cls(time.monotonic() + seconds)

    def remaining(self) -> float:
        """Seconds left, never negative."""
        return max(0.0, self.at - time.monotonic())
