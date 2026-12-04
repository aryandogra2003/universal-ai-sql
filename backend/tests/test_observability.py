from httpx import AsyncClient

from app.core.rate_limit import RateLimiter


async def test_request_id_is_generated_or_propagated(client: AsyncClient):
    generated = await client.get("/api/health")
    assert len(generated.headers["x-request-id"]) == 32
    echoed = await client.get("/api/health", headers={"X-Request-ID": "abc-123"})
    assert echoed.headers["x-request-id"] == "abc-123"
    # Unsafe values are replaced, not reflected.
    unsafe = await client.get("/api/health", headers={"X-Request-ID": "bad id\nInjected: 1"})
    assert unsafe.headers["x-request-id"] != "bad id\nInjected: 1"


async def test_metrics_endpoint(client: AsyncClient):
    await client.get("/api/health")
    body = (await client.get("/metrics")).text
    assert 'http_requests_total{method="GET",route="/api/health",status="200"}' in body
    assert "http_request_duration_seconds_bucket" in body


async def test_login_rate_limit(app, client: AsyncClient):
    app.state.login_limiter = RateLimiter(limit=3)
    body = {"email": "nobody@example.com", "password": "wrong-password"}
    codes = [(await client.post("/api/auth/login", json=body)).status_code for _ in range(4)]
    assert codes == [401, 401, 401, 429]
    blocked = await client.post("/api/auth/login", json=body)
    assert int(blocked.headers["retry-after"]) >= 1
