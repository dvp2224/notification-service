import time
from enum import Enum


class CircuitState(str, Enum):
    closed = "closed"
    open = "open"
    half_open = "half_open"


class CircuitOpenError(Exception):
    pass


class CircuitBreaker:
    """Per-channel circuit breaker guarding calls to the (mocked) provider.

    Opens after `failure_threshold` consecutive failures and fails fast for
    `recovery_seconds`, then allows a single half-open trial call before
    fully closing again on success.
    """

    def __init__(self, failure_threshold: int = 5, recovery_seconds: float = 30.0):
        self.failure_threshold = failure_threshold
        self.recovery_seconds = recovery_seconds
        self._failures: dict[str, int] = {}
        self._opened_at: dict[str, float] = {}
        self._state: dict[str, CircuitState] = {}

    def _get_state(self, key: str) -> CircuitState:
        state = self._state.get(key, CircuitState.closed)
        if state == CircuitState.open:
            if time.monotonic() - self._opened_at.get(key, 0) >= self.recovery_seconds:
                self._state[key] = CircuitState.half_open
                return CircuitState.half_open
        return state

    def before_call(self, key: str) -> None:
        if self._get_state(key) == CircuitState.open:
            raise CircuitOpenError(f"Circuit open for '{key}'")

    def record_success(self, key: str) -> None:
        self._failures[key] = 0
        self._state[key] = CircuitState.closed

    def record_failure(self, key: str) -> None:
        self._failures[key] = self._failures.get(key, 0) + 1
        if self._failures[key] >= self.failure_threshold:
            self._state[key] = CircuitState.open
            self._opened_at[key] = time.monotonic()
