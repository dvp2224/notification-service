# Design

## Architecture

```
                       ┌─────────────────────────────────────────┐
                       │              FastAPI app                 │
                       │                                           │
  HTTP  ─────────────▶ │  API routers  ──▶  Services  ──▶  Repos   │──▶  Database
                       │  (controllers)    (business     (SQLAlchemy         (Postgres /
                       │                    logic)         async ORM)        SQLite)
                       │                       │                             ▲
                       └───────────────────────┼─────────────────────────────┘
                                                │ enqueue(notification_id, priority)
                                                ▼
                                  ┌───────────────────────────┐
                                  │   In-memory priority queue │
                                  │  (asyncio.PriorityQueue)   │
                                  └──────────────┬─────────────┘
                                                 │ dequeue
                                                 ▼
                                  ┌───────────────────────────┐
                                  │   Worker pool (N asyncio   │
                                  │   tasks, same process)     │
                                  │                             │
                                  │  process_notification():    │
                                  │   circuit breaker ─▶ mocked │
                                  │   provider (email/sms/push) │
                                  │   on failure: backoff retry │
                                  │   (re-enqueue after delay)  │
                                  └───────────────────────────┘
```

Everything runs in a single process for this demo: the API, the queue, and
the worker pool share one asyncio event loop. Each has its own DB session per
unit of work (one per HTTP request, one per dequeued notification), so
there's no session-sharing across concurrent tasks.

On startup, the app also re-enqueues any notification rows still `pending`
from a previous run — the DB, not the in-memory queue, is the durable source
of truth, so a process crash/restart doesn't lose queued work.

## Database Schema

```
notification_requests                notifications
──────────────────────                ──────────────────────────
id (PK)                               id (PK)
user_id                               request_id (FK → notification_requests.id)
idempotency_key   ─┐ unique per       user_id
template_name       │ (user_id,       channel          (email | sms | push)
created_at          │ idempotency_key)  priority         (critical | high | normal | low)
                     ┘                status           (pending | sent | delivered | failed | skipped)
                                       subject
                                       rendered_body
                                       template_vars    (JSON, for audit/debugging)
                                       attempts
                                       max_retries
                                       last_error
                                       attempts_log     (JSON array, one entry per attempt)
                                       created_at / updated_at
                                       sent_at / delivered_at

user_preferences                      templates
──────────────────────                ──────────────────────────
id (PK)                               name (PK)
user_id                               channel (nullable — generic if unset)
channel           ─┐ unique per       subject_template
opted_in            ┘ (user_id, channel)  body_template
updated_at                            created_at
```

**Why split `notification_requests` from `notifications`?** A single POST
can target multiple channels; each channel has its own independent delivery
lifecycle (a push notification can succeed while SMS is still retrying). The
request row is the idempotency + audit anchor; each channel gets its own
row so `GET /notifications/:id` and history queries operate on a single,
unambiguous delivery.

**Why a JSON `attempts_log` instead of a separate attempts table?** Retries
cap at 3, so the array never grows unbounded, and it avoids a join for what
is essentially a small audit trail. A dedicated table would be the right
call if attempt history needed independent querying (e.g., "show me every
failed attempt across all users today").

## Failures and Retries

- A provider call failure raises `ProviderError`, caught by
  `NotificationService.process_notification`.
- Each failure is logged into `attempts_log` and `last_error`.
- If `attempts < max_retries` (default 3): the notification stays `pending`
  and a background task re-enqueues it after
  `base_delay * 2^(attempt-1)` seconds (2s, 4s, 8s by default) — exponential
  backoff, capped at 3 tries per the spec.
- If retries are exhausted: status becomes `failed` permanently.
- **Circuit breaker**: each channel has an independent breaker
  (`app/services/circuit_breaker.py`). After 5 consecutive failures for a
  channel, it opens and fails fast (no provider call, immediate retry
  scheduling) for a cooldown window, then allows one half-open trial call.
  This protects against hammering a channel that's fully down and wasting
  retry budget/latency on calls almost certain to fail.
- **Crash recovery**: any row left `pending` in the DB is re-queued at
  startup, so an in-flight retry isn't lost if the process restarts.
- **Preference opt-outs** are not a "failure" — they short-circuit before
  the notification ever reaches the queue, recorded as `skipped` with a
  clear `last_error` reason for visibility.

## Idempotency

`idempotency_key` (optional, per request) is unique per `user_id` at the
`notification_requests` table level. Before creating anything,
`create_request` checks for an existing request with the same
`(user_id, idempotency_key)`; if found, it returns the original result
verbatim (HTTP 200 + `idempotent_replay: true`) instead of re-sending. This
is deliberately request-level, not channel-level: retrying the exact same
logical request should never produce a second wave of sends, even partial.

## Rate Limiting

A per-user sliding-window limiter (`SlidingWindowRateLimiter`) allows up to
100 notification-deliveries per hour per user. It's in-process memory for
this demo, guarded by an `asyncio.Lock`. Budget is consumed per resolved
channel-delivery, not per API call, and only for channels that will actually
be attempted (opted-out/skipped channels are free).

**Production note**: in-memory limiting only works correctly on a single
instance. Horizontally scaled deployments would move this to Redis
(`INCR` + `EXPIRE`, or a sorted set keyed by timestamp) so the limit holds
across all instances.

## How This Would Scale

The current design deliberately uses in-process, single-instance primitives
(per the assignment's "in-memory implementation for demo purposes" allowance)
to keep the demo self-contained. Getting to 1000+ notifications/sec and
multi-instance deployment would mean:

1. **Queue**: replace `asyncio.PriorityQueue` with a real broker (SQS,
   RabbitMQ with priority queues, or Redis Streams/sorted sets for priority
   ordering). Multiple worker processes/pods consume from it instead of an
   in-process pool — decouples API throughput from delivery throughput.
2. **Rate limiting & idempotency**: move both to Redis so they're consistent
   across API instances (`SETNX`/`INCR` with TTL).
3. **Database**: Postgres with proper connection pooling (PgBouncer),
   read replicas for the history/analytics endpoints, and an index review as
   volume grows (already indexed: `user_id`, `channel`, `status`,
   `created_at` ordering for history queries).
4. **Horizontal scaling**: the API and worker tiers become independently
   scalable deployments (e.g. separate Kubernetes deployments/HPA targets)
   once the queue is externalized — workers no longer need to share a
   process with the API.
5. **Circuit breaker & rate limiter state**: currently per-process dicts;
   would move to a shared store (Redis) for consistent behavior across
   instances, same as above.

## Trade-offs

| Decision | Trade-off |
|---|---|
| Worker runs in-process with the API | Simpler for a demo (one process, one `docker run`), but couples API and delivery throughput and doesn't survive an API restart cleanly beyond the DB-backed requeue. Production would split these. |
| `create_all` instead of Alembic | Faster to get running locally; no migration history/rollback story. Acceptable for a take-home; not for a real production service. |
| Rate limiter / circuit breaker / idempotency check are in-process | Correct on one instance, not correct across a fleet. Explicitly called out above and in the README as the first thing to swap for Redis in production. |
| `attempts_log` as JSON instead of a table | Cheaper for the common case (≤3 attempts, no cross-notification querying needed); would need revisiting if attempt-level analytics became a requirement. |
| Fan-out per channel at write time (N rows per request) | Slightly more writes per request, but keeps every status/retry independent and query paths (`GET /notifications/:id`, history, analytics) simple — no need to unpack a "channels" JSON column to answer "did the SMS ever deliver?". |
