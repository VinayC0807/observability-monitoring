import json
import logging
import os
import random
import time

import requests
from fastapi import FastAPI, Response
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST

SERVICE = os.getenv("SERVICE_NAME", "checkout")
logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("checkout")

# Bounded labels only. Never add user_id, request_id, trace_id, raw URL or exception text.
REQUESTS = Counter(
    "http_server_requests_total", "Completed HTTP requests",
    ["service", "method", "route", "status_class"]
)
DURATION = Histogram(
    "http_server_request_duration_seconds", "HTTP request duration",
    ["service", "route"],
    buckets=(0.05, 0.1, 0.2, 0.3, 0.5, 1, 2.5, 5)
)
IN_FLIGHT = Gauge("http_server_requests_in_flight", "Requests currently being handled", ["service"])
BUSINESS_ERRORS = Counter("checkout_business_errors_total", "Business errors", ["reason"])

app = FastAPI(title="Checkout Observability Demo", version="1.0.0")

@app.middleware("http")
async def metrics_middleware(request, call_next):
    raw_path = request.url.path
    route = raw_path if raw_path in ("/checkout", "/inventory", "/healthz", "/readyz", "/metrics") else "/simulate/{mode}" if raw_path.startswith("/simulate/") else "/other"
    start = time.perf_counter()
    status = 500
    IN_FLIGHT.labels(SERVICE).inc()
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        REQUESTS.labels(SERVICE, request.method, route, f"{status // 100}xx").inc()
        DURATION.labels(SERVICE, route).observe(time.perf_counter() - start)
        IN_FLIGHT.labels(SERVICE).dec()

def log_event(event, **fields):
    logger.info(json.dumps({
        "timestamp": time.time(),
        "service": SERVICE,
        "event": event,
        **fields
    }))

@app.get("/healthz")
def healthz():
    return {"status": "ok"}

@app.get("/readyz")
def readyz():
    return {"ready": True}

@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

@app.get("/inventory")
def inventory():
    time.sleep(random.uniform(0.01, 0.05))
    log_event("inventory_lookup", result="available")
    return {"sku": "LAB-001", "available": True}

@app.get("/checkout")
def checkout():
    # requests instrumentation is injected by OTel Operator; trace context propagates
    # automatically to this downstream HTTP call.
    response = requests.get("http://inventory.demo.svc.cluster.local:8000/inventory", timeout=3)
    response.raise_for_status()
    log_event("checkout_completed", outcome="success")
    return {"checkout": "accepted", "inventory": response.json()}

@app.get("/simulate/error")
def simulate_error():
    BUSINESS_ERRORS.labels("dependency_failure").inc()
    log_event("fault_injected", mode="error")
    return Response('{"error":"simulated failure"}', status_code=500, media_type="application/json")

@app.get("/simulate/slow")
def simulate_slow(seconds: float = 1.0):
    delay = min(max(seconds, 0.0), 5.0)
    time.sleep(delay)
    log_event("fault_injected", mode="slow", delay_seconds=delay)
    return {"slept_seconds": delay}

@app.get("/simulate/cpu")
def simulate_cpu(seconds: float = 1.0):
    duration = min(max(seconds, 0.1), 3.0)
    end = time.perf_counter() + duration
    checksum = 0
    while time.perf_counter() < end:
        checksum = (checksum * 33 + 17) % 10000019
    log_event("fault_injected", mode="cpu", duration_seconds=duration)
    return {"duration_seconds": duration, "checksum": checksum}
