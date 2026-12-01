import httpx
import pytest
from pydantic import SecretStr

from app.api import health as health_module
from app.core.config import Settings, get_settings
from app.main import create_app


def make_client(settings: Settings) -> httpx.AsyncClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.fixture
def unreachable_settings() -> Settings:
    # Port 9 (discard) is not listening, so both checks fail fast.
    return Settings(
        _env_file=None,
        database_url="postgresql://x:x@127.0.0.1:9/x",
        renderer_url="http://127.0.0.1:9",
    )


async def test_health_reports_degraded_when_dependencies_are_down(unreachable_settings):
    async with make_client(unreachable_settings) as client:
        resp = await client.get("/api/health")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["checks"]["database"]["status"] == "unavailable"
    assert body["checks"]["renderer"]["status"] == "unavailable"


async def test_health_reports_ok_when_dependencies_are_up(unreachable_settings, monkeypatch):
    async def ok(_url: str) -> health_module.DependencyCheck:
        return health_module.DependencyCheck(status="ok", latency_ms=1)

    monkeypatch.setattr(health_module, "check_database", ok)
    monkeypatch.setattr(health_module, "check_renderer", ok)

    async with make_client(unreachable_settings) as client:
        body = (await client.get("/api/health")).json()

    assert body["status"] == "ok"


async def test_health_never_exposes_api_key():
    secret = "sk-ant-test-secret-value"
    settings = Settings(
        _env_file=None,
        anthropic_api_key=SecretStr(secret),
        database_url="postgresql://x:x@127.0.0.1:9/x",
        renderer_url="http://127.0.0.1:9",
    )
    async with make_client(settings) as client:
        resp = await client.get("/api/health")

    assert secret not in resp.text
    assert resp.json()["config"]["server_key_configured"] is True
