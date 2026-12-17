"""Browser and API clients use the same credential issuance and rotation code."""

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
async def test_browser_cookie_session_lifecycle(
    bind_fresh_graph_context_for_async_tests,
    monkeypatch,
):
    from app.main import app

    monkeypatch.setenv("INTEGRAL_PERF_HEADER_ENABLED", "1")
    origin = "https://fixture.invalid"
    headers = {"Origin": origin, "X-Integral-Browser-Session": "1"}
    login = {
        "email": "browser-fixture@example.com",
        "password": "ordinary-fixture-password",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url=origin) as client:
        signup = await client.post(
            "/api/auth/signup",
            json={**login, "name": "Browser Fixture"},
            headers=headers,
        )
        assert signup.is_success
        assert signup.json()["browser_session"]
        assert "refresh_token" not in signup.json()
        signed_in = await client.post("/api/auth/login", json=login, headers=headers)
        assert signed_in.is_success
        data = signed_in.json()
        assert data["access_token"] and data["browser_renewable"]
        assert "refresh_token" not in data
        cookie = signed_in.headers["set-cookie"].lower()
        assert (
            "httponly" in cookie and "secure" in cookie and "samesite=strict" in cookie
        )
        headers["X-Integral-Browser-Session"] = data["browser_session"]
        refresh = await client.post("/api/auth/refresh", json={}, headers=headers)
        assert refresh.is_success
        renewed = refresh.json()
        assert renewed["browser_session"] == data["browser_session"]
        assert "refresh_token" not in renewed
        auth = {"Authorization": "Bearer " + renewed["access_token"]}
        assert (await client.get("/api/auth/me", headers=auth)).is_success
        logout = await client.post("/api/auth/logout", headers={**headers, **auth})
        assert logout.is_success
        assert "max-age=0" in logout.headers["set-cookie"].lower()
        native = await client.post("/api/auth/login", json=login)
        assert native.is_success
        assert native.json()["refresh_token"] and "browser_session" not in native.json()
        native_refresh = await client.post(
            "/api/auth/refresh", json={"refresh_token": native.json()["refresh_token"]}
        )
        assert native_refresh.is_success
        counter = "X-DB-Round-Trip-Count"
        assert int(native.headers[counter]) == int(signed_in.headers[counter])
        assert int(native_refresh.headers[counter]) == int(refresh.headers[counter])
