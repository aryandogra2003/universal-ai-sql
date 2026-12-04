"""Prometheus metrics, exposed at GET /metrics."""

from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency",
    ["method", "route"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60),
)
LLM_REQUESTS = Counter("llm_requests_total", "LLM API calls", ["provider", "outcome"])
LLM_TOKENS = Counter("llm_tokens_total", "LLM tokens", ["provider", "kind"])
QUERIES = Counter("nl_queries_total", "Natural-language questions answered", ["status"])
QUERY_LATENCY = Histogram(
    "nl_query_duration_seconds",
    "End-to-end question latency",
    buckets=(0.5, 1, 2, 5, 10, 20, 30, 60, 120),
)
