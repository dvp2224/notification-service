import time

import pytest

from app.services.circuit_breaker import CircuitBreaker, CircuitOpenError


def test_opens_after_threshold_failures():
    breaker = CircuitBreaker(failure_threshold=2, recovery_seconds=60)
    breaker.before_call("email")
    breaker.record_failure("email")
    breaker.before_call("email")
    breaker.record_failure("email")
    with pytest.raises(CircuitOpenError):
        breaker.before_call("email")


def test_closes_after_success():
    breaker = CircuitBreaker(failure_threshold=2, recovery_seconds=60)
    breaker.record_failure("sms")
    breaker.record_success("sms")
    breaker.before_call("sms")  # should not raise


def test_half_opens_after_recovery_window():
    breaker = CircuitBreaker(failure_threshold=1, recovery_seconds=0.05)
    breaker.record_failure("push")
    with pytest.raises(CircuitOpenError):
        breaker.before_call("push")
    time.sleep(0.1)
    breaker.before_call("push")  # half-open: allows a trial call through


def test_channels_are_independent():
    breaker = CircuitBreaker(failure_threshold=1, recovery_seconds=60)
    breaker.record_failure("email")
    with pytest.raises(CircuitOpenError):
        breaker.before_call("email")
    breaker.before_call("sms")  # unaffected
