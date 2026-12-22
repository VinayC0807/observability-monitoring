#!/usr/bin/env bash
set -euo pipefail
kubectl apply -f k8s/app.yaml
kubectl rollout status deploy/inventory -n demo --timeout=180s
kubectl rollout status deploy/checkout -n demo --timeout=180s
kubectl get pods -n demo -o wide
