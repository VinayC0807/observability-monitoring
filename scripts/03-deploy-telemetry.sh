#!/usr/bin/env bash
set -euo pipefail
kubectl apply -f otel/collector.yaml
kubectl rollout status ds/otel-agent -n observability --timeout=180s
kubectl rollout status deploy/otel-gateway -n observability --timeout=180s
kubectl apply -f otel/python-instrumentation.yaml
kubectl apply -f alloy/alloy.yaml
kubectl rollout status ds/alloy -n observability --timeout=180s
