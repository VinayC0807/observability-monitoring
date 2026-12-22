# LGTM + OpenTelemetry Kubernetes Lab (Killercoda)

This repository deploys a complete learning stack without S3/GCS:

- **L**oki: logs, local filesystem storage
- **G**rafana: UI, data sources, Explore
- **T**empo: traces, local filesystem storage
- **M**imir: metrics, monolithic mode + filesystem storage
- **OpenTelemetry Operator**: automatic Python instrumentation injection
- **OpenTelemetry Collector**: agent DaemonSet + gateway Deployment
- **Grafana Alloy**: Kubernetes container log collection and Loki shipping
- **Prometheus**: scrapes app + Kubernetes metrics and remote-writes to Mimir
- **kube-state-metrics + node-exporter**: Kubernetes / node metrics

> This is a single-cluster, single-replica learning setup. Filesystem-backed Loki/Tempo/Mimir are NOT production durability or HA. Do not use this design for production. Helm chart values and service names can change; scripts pin chart versions and verify resources. Resource quotas in Killercoda vary. Install in stages.

## Architecture

```text
FastAPI checkout (Python)
  |-- OTel Operator injects Python auto-instrumentation (traces)
  |-- /metrics exposes bounded Prometheus app metrics
  v
OTel Collector Agent (DaemonSet) -> OTel Collector Gateway (Deployment) -> Tempo
                                                         |
Prometheus scrapes /metrics + kube-state-metrics + node-exporter
  |                                                      |
  +-------------------- remote_write ------------------> Mimir
                                                         |
Alloy DaemonSet -> Loki                                 |
                                                         v
                                                     Grafana
```

All telemetry stays in-cluster. No object storage is configured.

## 0. Prerequisites

Killercoda Kubernetes playground with:
- `kubectl`, `helm`, `curl`
- ability to create ClusterRoles/CRDs/DaemonSets
- outbound access to container registries and Helm repositories

```bash
kubectl get nodes
kubectl get storageclass
kubectl get pods -A
helm version
```

If there is no default StorageClass, this lab's filesystem-backed charts may not get PVCs. For a disposable lab, configure chart persistence off where supported or use the cluster's available local-path storage. Do not silently assume PVCs exist.

## 1. Clone/copy repository and configure image

Build the application image from `app/`. The image must be accessible to the Kubernetes nodes.

```bash
docker build -t YOUR_REGISTRY/checkout-otel:0.1.0 ./app
docker push YOUR_REGISTRY/checkout-otel:0.1.0
```

Edit `k8s/app.yaml` and replace `YOUR_REGISTRY/checkout-otel:0.1.0`.

If Killercoda does not provide Docker, use a remote builder (GitHub Actions / Docker Hub build) or a registry-supported build environment. Do not use `localhost` image references unless the cluster nodes share that image cache.

## 2. Install namespaces and cert-manager / OTel Operator

```bash
kubectl create namespace observability
kubectl create namespace demo
```

Install cert-manager (required by the OTel Operator webhook):

```bash
helm repo add jetstack https://charts.jetstack.io
helm repo update
helm upgrade --install cert-manager jetstack/cert-manager \
  --namespace cert-manager --create-namespace \
  --set crds.enabled=true \
  --wait
```

Install OpenTelemetry Operator:

```bash
helm repo add open-telemetry https://open-telemetry.github.io/opentelemetry-helm-charts
helm repo update
helm upgrade --install opentelemetry-operator open-telemetry/opentelemetry-operator \
  --namespace opentelemetry-operator-system --create-namespace \
  --set manager.collectorImage.repository=otel/opentelemetry-collector-k8s \
  --wait
```

Wait for CRDs:

```bash
kubectl get crd | grep opentelemetry
kubectl get pods -n opentelemetry-operator-system
```

## 3. Install backend stack (no S3/GCS)

Add Grafana charts:

```bash
helm repo add grafana https://grafana.github.io/helm-charts
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm repo update
```

The values files in `helm/` are deliberately small, monolithic and filesystem-backed. Review them against the chart version before install:

```bash
helm show values grafana/loki --version 6. form
```

Install Loki, Tempo, Mimir, Grafana and Prometheus using the commands in `scripts/02-install-backends.sh`. The Mimir chart is installed in monolithic mode with filesystem storage. If the current chart rejects a value, inspect `helm show values grafana/mimir-distributed --version <version>` and the official chart docs; do not replace it with object storage for this exercise.

**Important:** Mimir's supported Helm chart is `mimir-distributed`; for a local lab configure its monolithic target and filesystem storage. Chart versions can change values and component names. This repository uses a pinned version in the install script as a starting point; validate with `helm template` before applying.

## 4. Configure data backends and Prometheus remote_write

Mimir receives Prometheus remote_write at:

`http://mimir.observability.svc.cluster.local:9009/api/v1/push`

Grafana queries Mimir through:

`http://mimir.observability.svc.cluster.local:9009/prometheus`

The install script prints actual services. If the release service differs, update `helm/prometheus-values.yaml` and `grafana/datasources.yaml`.

## 5. Deploy OTel Collector agent + gateway

```bash
kubectl apply -f otel/collector.yaml
kubectl rollout status daemonset/otel-agent -n observability
kubectl rollout status deployment/otel-gateway -n observability
```

The **agent DaemonSet** is the node-local OTLP receiver. It forwards to the gateway. The gateway exports traces to Tempo. The app is annotated for Python auto-instrumentation and points to the agent's OTLP HTTP receiver on port 4318. Python auto-instrumentation uses OTLP HTTP/protobuf by default; do not point it at the gRPC 4317 receiver. The Instrumentation resource is installed in `observability`, and the Deployment annotation references `observability/python-auto-instrumentation`.

## 6. Deploy Python Instrumentation CR and app

```bash
kubectl apply -f otel/python-instrumentation.yaml
kubectl apply -f k8s/app.yaml
kubectl rollout status deployment/checkout -n demo
```

The OpenTelemetry Operator injects the Python instrumentation runtime into the pod. The application source does not manually create spans or initialize the SDK. FastAPI and Requests libraries are instrumented automatically in both checkout and inventory, so the downstream HTTP request can be followed across service boundaries.

The app still exposes a small `/metrics` endpoint with explicit, bounded-cardinality business/service metrics. This is intentional: automatic tracing and application SLI metrics solve different problems.

## 7. Deploy Alloy for logs

```bash
kubectl apply -f alloy/alloy.yaml
kubectl rollout status daemonset/alloy -n observability
```

Alloy discovers pod logs and sends them to Loki. It parses JSON fields but keeps `trace_id` as a structured metadata field rather than a Loki index label, avoiding high-cardinality index labels.

## 8. Validate the complete pipeline

```bash
kubectl get pods -A
kubectl get svc -n observability
kubectl port-forward -n demo svc/checkout 8080:8000
```

In another terminal:

```bash
curl -s localhost:8080/healthz
curl -s localhost:8080/checkout
curl -s localhost:8080/simulate/error
curl -s 'localhost:8080/simulate/slow?seconds=1.5'
curl -s localhost:8080/metrics | head
```

Validation order:
1. `kubectl logs` shows application JSON logs.
2. Prometheus targets show checkout and Kubernetes targets UP.
3. Mimir query API returns `up` and `http_server_requests_total`.
4. Loki Explore returns checkout logs.
5. Tempo search shows FastAPI server and Requests client spans for `/checkout`.
6. Grafana data sources all show "Save & test" success.

## 9. Generate traffic

```bash
for i in $(seq 1 100); do curl -s localhost:8080/checkout >/dev/null; done
for i in $(seq 1 20); do curl -s localhost:8080/simulate/error >/dev/null; done
for i in $(seq 1 10); do curl -s 'localhost:8080/simulate/slow?seconds=1.5' >/dev/null; done
```

## 10. Security and production gaps

This lab intentionally uses unauthenticated in-cluster endpoints and filesystem storage. Before production, add:
- object storage for Loki/Mimir/Tempo and retention/lifecycle policies
- HA/distributed deployment and zone-aware replication
- TLS/mTLS, authentication, network policies and secrets management
- resource sizing, PVC sizing, backups and restore tests
- tenant isolation, RBAC and datasource credentials
- sampling strategy, cardinality budgets and telemetry cost controls
- alert routing, on-call integration, SLO ownership and runbook reviews

## Teardown

```bash
kubectl delete namespace demo observability
helm uninstall opentelemetry-operator -n opentelemetry-operator-system
helm uninstall cert-manager -n cert-manager
```
