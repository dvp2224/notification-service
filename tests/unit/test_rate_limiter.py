import pytest

from app.services.rate_limiter import RateLimitExceeded, SlidingWindowRateLimiter


@pytest.mark.asyncio
async def test_allows_up_to_limit():
    limiter = SlidingWindowRateLimiter(max_events=3, window_seconds=60)
    for _ in range(3):
        await limiter.check_and_consume("user-1")


@pytest.mark.asyncio
async def test_rejects_over_limit():
    limiter = SlidingWindowRateLimiter(max_events=2, window_seconds=60)
    await limiter.check_and_consume("user-1")
    await limiter.check_and_consume("user-1")
    with pytest.raises(RateLimitExceeded):
        await limiter.check_and_consume("user-1")


@pytest.mark.asyncio
async def test_limits_are_tracked_per_user():
    limiter = SlidingWindowRateLimiter(max_events=1, window_seconds=60)
    await limiter.check_and_consume("user-1")
    await limiter.check_and_consume("user-2")


@pytest.mark.asyncio
async def test_batch_count_respects_remaining_budget():
    limiter = SlidingWindowRateLimiter(max_events=5, window_seconds=60)
    await limiter.check_and_consume("user-1", count=3)
    with pytest.raises(RateLimitExceeded):
        await limiter.check_and_consume("user-1", count=3)
    # But the remaining budget is still usable.
    await limiter.check_and_consume("user-1", count=2)
