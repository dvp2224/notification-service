# Notification Service

A backend service for sending notifications to users across multiple channels
(email, SMS, in-app/push), with per-user channel preferences, priority-based
delivery, automatic retries, idempotency, rate limiting, and delivery tracking.

## Overview

Clients submit a notification request naming a user, a priority, and either a
template (+ variables) or raw content. The service resolves which channels to
actually deliver to (respecting the user's opt-outs), fans the request out
into one tracked delivery per channel, and queues each for asynchronous
processing. A background worker pool delivers them through mocked
email/SMS/push providers, retrying transient failures with exponential
backoff and tracking status (`pending` → `sent` → `delivered`, or `failed`)
for every delivery.

See [DESIGN.md](DESIGN.md) for architecture, schema, and trade-off details.

## Tech Stack

| Choice | Rationale |
|---|---|
| **FastAPI** | Async-native, so request handling and the in-process worker share one event loop; free request validation and OpenAPI docs. |
| **SQLAlchemy 2.0 (async) + Pydantic v2** | Async ORM keeps DB I/O non-blocking; Pydantic gives typed, validated request/response schemas separate from persistence models. |
| **PostgreSQL (prod) / SQLite (local dev & tests)** | Postgres is the constraint-preferred relational store for production; SQLite (via `aiosqlite`) needs no setup for local dev and makes tests fast and hermetic. The `DATABASE_URL` env var is the only thing that changes between them. |
| **In-memory `asyncio.PriorityQueue`** | Satisfies the "in-memory implementation for demo purposes" constraint while still modeling priority ordering and durability (pending rows are the source of truth and get re-enqueued on restart). Swappable for SQS/RabbitMQ/Redis Streams in production — see DESIGN.md. |
| **pytest + pytest-asyncio + httpx** | Async-first test stack that matches the async app; `httpx.AsyncClient` over an ASGI transport gives true integration tests with no running server needed. |

## Project Structure

```
app/
  api/          # FastAPI routers (controllers) — request/response only
  services/     # Business logic: orchestration, templates, rate limiting,
                # circuit breaker, analytics, preferences
  repositories/ # DB access, one module per aggregate
  models/       # SQLAlchemy ORM models + enums
  schemas/      # Pydantic request/response models
  providers/    # Mocked email/SMS/push channel providers
  queue/        # In-memory priority queue + worker pool
  main.py       # App factory, lifespan (startup/shutdown), DI wiring
tests/
  unit/         # Business logic in isolation (template rendering, rate
                # limiter, circuit breaker, notification service against a
                # real in-memory DB but no HTTP layer)
  integration/  # Full HTTP API tests via httpx against the real app
```

## Setup (Local Development)

Requires Python 3.11+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env   # defaults to SQLite, no external services needed

uvicorn app.main:app --reload
```

The service is now at `http://localhost:8000`. Interactive API docs (Swagger
UI): `http://localhost:8000/docs`. Raw OpenAPI schema: `/openapi.json`.

On startup the app creates its tables (`create_all` — see "Assumptions"
below) and seeds two example templates (`welcome`, `order_shipped`).

### Running with Docker (Postgres + app)

```bash
docker compose up --build
```

This starts Postgres and the app together, wired via `DATABASE_URL`. The app
container waits for Postgres's healthcheck before starting.

### Running on Kubernetes

```bash
docker build -t notification-service:latest .
kubectl apply -k k8s/
kubectl -n notification-service port-forward svc/notification-service 8000:80
```

See [k8s/README.md](k8s/README.md) for details, including why the
Deployment intentionally runs a single replica for this demo's architecture.

### Exporting the OpenAPI spec to a file

```bash
python -m scripts.export_openapi   # writes openapi.json
```

## Running Tests

```bash
source .venv/bin/activate
pytest            # all 45 tests
pytest tests/unit
pytest tests/integration
```

Tests use a file-backed temporary SQLite database (auto-created/torn down
per test) so they're hermetic and require no external services.

## API Reference

All endpoints are also documented interactively at `/docs`.

| Method & Path | Purpose |
|---|---|
| `POST /notifications` | Create a notification request. Fans out into one delivery per resolved channel. |
| `POST /notifications/batch` | Same as above for multiple requests in one call; returns per-item success/failure. |
| `GET /notifications/{id}` | Get a single channel-delivery's status. |
| `GET /users/{userId}/notifications` | Paginated delivery history for a user (filterable by `channel`, `status`). |
| `POST /users/{userId}/preferences` | Set one or more channel opt-in/opt-out preferences. |
| `GET /users/{userId}/preferences` | Get all channel preferences (defaults to opted-in where unset). |
| `GET /analytics` | Delivery counts grouped by channel & status, filterable by `channel`/`since`/`until`. |
| `POST /webhooks` | Register a webhook to receive delivery status callbacks. Returns a signing secret (shown once). |
| `GET /webhooks` | List registered webhooks (filterable by `user_id`). |
| `DELETE /webhooks/{id}` | Remove a webhook subscription. |
| `GET /health` | Liveness check. |

### Example: send a templated, high-priority notification

```bash
curl -X POST localhost:8000/notifications \
  -H "Content-Type: application/json" \
  -d '{
    "user_id": "user-42",
    "channels": ["email", "sms"],
    "priority": "high",
    "template_name": "order_shipped",
    "template_vars": {"name": "Ada", "order_id": "A1002"},
    "idempotency_key": "order-A1002-shipped"
  }'
```

Resending the exact same body (same `user_id` + `idempotency_key`) returns
the original result with HTTP 200 and `"idempotent_replay": true` instead of
creating duplicate deliveries.

### Example: opt a user out of SMS

```bash
curl -X POST localhost:8000/users/user-42/preferences \
  -H "Content-Type: application/json" \
  -d '{"preferences": [{"channel": "sms", "opted_in": false}]}'
```

Subsequent requests targeting `sms` for that user create a delivery row with
status `skipped` (visible in history) rather than silently dropping it or
sending it anyway.

### Example: register a webhook for delivery status callbacks

```bash
curl -X POST localhost:8000/webhooks \
  -H "Content-Type: application/json" \
  -d '{
    "user_id": "user-42",
    "url": "https://example.com/my-callback",
    "events": ["notification.sent", "notification.delivered", "notification.failed"]
  }'
```

The response includes a `secret`, shown only at creation time — it's never
returned again by `GET /webhooks`. Each callback is a `POST` to your `url`
with the raw JSON body and an `X-Webhook-Signature` header: the hex-encoded
HMAC-SHA256 of the request body using your secret. Verify it before trusting
the payload:

```python
import hashlib, hmac
expected = hmac.new(secret.encode(), request_body, hashlib.sha256).hexdigest()
assert hmac.compare_digest(expected, request.headers["X-Webhook-Signature"])
```

Omit `user_id` to register a global subscription that fires for every user's
notifications. Delivery is fire-and-forget with a single attempt (no
retry/backoff) — see DESIGN.md for why, and what production would add.

## Assumptions

Per the assignment's guidance to document ambiguous decisions:

- **Auth**: Skipped by default, matching "you can skip auth or use a simple
  API key." A simple `X-API-Key` check is wired up (`app/dependencies.py`) and
  activates automatically if the `API_KEY` env var is set.
- **User data**: Only `user_id` (an opaque string) is stored; no user
  service/table exists, per the assignment's note that user data lives
  elsewhere.
- **A "notification request" fans out per channel**: `POST /notifications`
  can name multiple channels (or omit them, defaulting to all channels the
  user hasn't opted out of). Each resolved channel becomes its own tracked
  `Notification` row with independent status/retries, grouped under a shared
  `request_id`. This felt truer to "track the status of each notification"
  than collapsing a multi-channel send into one status.
- **Idempotency key scope**: `idempotency_key` is a body field (not a
  header), scoped per-`user_id`, and applies to the whole request (all
  channels), not per-channel.
- **`skipped` status**: added as a fifth status alongside the four in the
  spec (pending/sent/delivered/failed) for deliveries suppressed by a user's
  opt-out, so opt-outs stay visible in history instead of being conflated
  with `failed` (which implies an attempted, failed send) or silently
  dropped.
- **Rate limit accounting**: the 100/hour budget is consumed per
  channel-delivery actually queued, not per API call — a single request
  fanning out to 3 channels consumes 3 of the budget. Skipped (opted-out)
  channels don't consume any budget.
- **Templates**: stored in the DB (`templates` table) so they can be managed
  without a redeploy; two are seeded on startup for convenience. Direct
  `subject`/`body` (no template) is also supported for ad-hoc sends.
- **No migrations tool**: tables are created via `Base.metadata.create_all`
  at startup rather than Alembic, to keep local setup to one command. For a
  real production system, Alembic migrations would replace this.
- **Delivery confirmation**: the mocked providers are treated as
  synchronous "accepted or failed" calls; on acceptance the notification is
  marked `sent` and then `delivered` shortly after (simulating an async
  delivery receipt), since there's no real provider webhook to wait for.
- **Webhook delivery is single-attempt**: unlike notification delivery
  itself, a failed webhook callback is logged but not retried. Added the
  same retry/backoff treatment would be straightforward (reusing the
  existing pattern) but felt like scope creep for a bonus feature — called
  out explicitly rather than silently left out. See DESIGN.md.

## Bonus Features Implemented

- **Batch API** — `POST /notifications/batch`
- **Analytics endpoint** — `GET /analytics`
- **Circuit breaker** — per-channel, wraps provider calls (`app/services/circuit_breaker.py`)
- **OpenAPI spec with examples** — full schema via FastAPI, with request/response
  examples on every notification, preference, and webhook schema (visible at
  `/docs`), exportable with `scripts/export_openapi.py`
- **Docker support** — `Dockerfile` + `docker-compose.yml` (Postgres + app)
- **Webhook support** — register/list/delete subscriptions (`POST`/`GET /webhooks`,
  `DELETE /webhooks/{id}`); HMAC-signed callbacks fire on `sent`, `delivered`,
  `failed`, and `skipped` (`app/services/webhook_dispatcher.py`)
- **Kubernetes manifests** — `k8s/` (Postgres + app, ConfigMap/Secret,
  liveness/readiness probes); see `k8s/README.md` for how to apply and why
  `replicas: 1` is the honest default given this demo's in-memory queue
