#!/usr/bin/env bash
# Review chart versions and `helm template` output before running.
set -euo pipefail
helm upgrade --install loki grafana/loki -n observability -f helm/loki-values.yaml
helm upgrade --install tempo grafana/tempo -n observability -f helm/tempo-values.yaml
kubectl apply -f mimir/mimir-k8s.yaml
helm upgrade --install prometheus prometheus-community/prometheus -n observability -f helm/prometheus-values.yaml --force-conflicts
helm upgrade --install grafana grafana/grafana -n observability \
  --set persistence.enabled=false \
  --set resources.requests.cpu=100m \
  --set resources.requests.memory=128Mi \
  --set resources.limits.cpu=500m \
  --set resources.limits.memory=512Mi \
  --force-conflicts
kubectl get pods,svc -n observability
