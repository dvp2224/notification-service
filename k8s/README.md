# Kubernetes Manifests

Deploys Postgres + the notification service into a `notification-service`
namespace.

```bash
# build the app image the manifests reference
docker build -t notification-service:latest .

# if using kind/minikube, load the image so the cluster can see it
kind load docker-image notification-service:latest   # or: minikube image load ...

kubectl apply -k k8s/
kubectl -n notification-service port-forward svc/notification-service 8000:80
curl localhost:8000/health
```

Files:

| File | Purpose |
|---|---|
| `namespace.yaml` | The `notification-service` namespace. |
| `postgres-secret.yaml` | DB credentials (placeholder — see the warning in the file). |
| `postgres-pvc.yaml` / `postgres-deployment.yaml` / `postgres-service.yaml` | Single-instance Postgres with persistent storage. |
| `app-configmap.yaml` | Non-secret app config (rate limits, retry/backoff, circuit breaker thresholds). |
| `app-deployment.yaml` | The service itself, wired to Postgres via env vars, with `/health` liveness & readiness probes. |
| `app-service.yaml` | ClusterIP service in front of the app pods. |
| `app-hpa.yaml` | **Not included in `kustomization.yaml` by default** — see the warning at the top of the file. |
| `kustomization.yaml` | Ties the above together for `kubectl apply -k k8s/`. |

## Why `replicas: 1`

This demo's priority queue, rate limiter, circuit breaker, and idempotency
check all live in the app process's memory (see the repo root's
`DESIGN.md`). A second replica would be a second, disconnected copy of all
of that state — duplicate sends past an idempotency key, a rate limit that's
really "100/hour per pod" instead of per user, and so on. `app-hpa.yaml` is
provided to show the *shape* of a scaling config, but it's only actually
correct to apply once the queue/rate-limiter/idempotency store move to a
shared backend (Redis + a real broker), as described in DESIGN.md's "How
This Would Scale" section.
