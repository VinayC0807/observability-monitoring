# Validation checklist

## Kubernetes
- `kubectl get pods -A`: all workloads Ready.
- `kubectl get endpoints -n observability`: expected backend services have endpoints.
- `kubectl describe pod -n demo <checkout-pod>`: look for injected init container / instrumentation volume.

## Automatic instrumentation
- Checkout pod has Operator-injected Python auto-instrumentation.
- Generate `/checkout` traffic.
- Tempo search should show `checkout` server span and `requests` client span / downstream inventory server span.
- Confirm traceparent propagation by opening a trace and verifying related spans share trace ID.

If no spans:
1. Check Operator webhook and instrumentation CR.
2. Check pod annotations: `instrumentation.opentelemetry.io/inject-python`.
3. Check injected container/init container events and pod logs.
4. Check `OTEL_EXPORTER_OTLP_ENDPOINT` (agent OTLP HTTP receiver on port 4318), agent Service endpoints and Collector logs.
5. Ensure Python instrumentation supports your Python/runtime/library versions.

## Metrics
- Prometheus targets include checkout and node / kube-state-metrics.
- Mimir query `up` returns series.
- Mimir query `http_server_requests_total` returns app metrics.
- Confirm remote_write queue has no persistent errors in Prometheus logs.

## Logs
- Alloy DaemonSet has one Ready pod per node.
- Loki query `{namespace="demo", app="checkout"}` returns logs.
- `trace_id` is parsed as structured metadata, not an indexed label.

## Traces
- Tempo receives OTLP on 4317.
- Search service `checkout`.
- Open a trace and verify checkout → inventory spans.

## Known lab constraints
- The provided app currently creates one FastAPI service image used by both checkout and inventory; service names differ via environment.
- App custom Prometheus metrics are manual, bounded-cardinality metrics. OTel auto-instrumentation is used for traces. This separation is deliberate.
- The Prometheus chart's scrape configuration and service names vary by chart version. Verify the rendered config and targets, then add the checkout scrape job using the chart's supported `serverFiles` values if it is not discovered automatically.
- The Mimir distributed chart's monolithic/filesystem values are version-sensitive. Validate chart templates before deploying; do not treat this local configuration as durable or production supported.
