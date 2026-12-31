"""No real network, identity or model required for these boundaries."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest

from app.services import synergy_vocabulary as v

PUBLIC = (("barcode scanner", "barcode reader"),)
ENV = "INTEGRAL_SYNERGY_PUBLIC_TERMS"
pytestmark = pytest.mark.asyncio


async def test_public_terms_require_both_grants(monkeypatch):
    provider = AsyncMock()
    monkeypatch.setattr(v, "classify", provider)
    for config in ("", "null", "[]", "{}", "invalid", '{"x":"y"}'):
        monkeypatch.setenv(ENV, config)
        assert await v.evaluate(PUBLIC[0], PUBLIC) == "withheld"
    monkeypatch.setenv(ENV, json.dumps(dict(PUBLIC)))
    assert await v.evaluate(("private text", PUBLIC[0][1]), PUBLIC) == "withheld"
    assert await v.evaluate(PUBLIC[0], ()) == "withheld"
    provider.assert_not_awaited()


@pytest.mark.parametrize(
    "fault",
    [
        "none",
        "host",
        "model",
        "timeout",
        "substitution",
        "incomplete",
        "redirect",
        "extra",
        "malformed",
        "uncertain",
    ],
)
async def test_no_substitution_or_retry(monkeypatch, fault):
    monkeypatch.setenv(ENV, json.dumps(dict(PUBLIC)))
    calls = []

    def reply(req):
        assert req.url.host == "127.0.0.1" and req.url.port == 11434
        assert "authorization" not in req.headers
        if req.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": v.ROUTE,
                            "remote_host": (
                                "https://example.invalid"
                                if fault == "host"
                                else v.ORIGIN
                            ),
                            "remote_model": "other" if fault == "model" else v.MODEL,
                        }
                    ]
                },
            )
        assert req.url.path == "/api/chat"
        calls.append(req)
        data = json.loads(req.content)
        assert data["model"] == v.ROUTE
        assert json.loads(data["messages"][1]["content"]) == {
            "offered": PUBLIC[0][0],
            "requested": PUBLIC[0][1],
        }
        if fault == "timeout":
            raise httpx.ReadTimeout("unavailable")
        if fault == "redirect":
            return httpx.Response(307, headers={"Location": "https://example.invalid"})
        answer = {"relation": "uncertain" if fault == "uncertain" else "equivalent"}
        if fault == "extra":
            answer["execute"] = True
        return httpx.Response(
            200,
            json={
                "model": "other" if fault == "substitution" else v.MODEL,
                "done": True,
                "done_reason": "length" if fault == "incomplete" else "stop",
                "message": {
                    "role": "assistant",
                    "content": (
                        "invalid" if fault == "malformed" else json.dumps(answer)
                    ),
                },
            },
        )

    original = httpx.AsyncClient

    def local(**options):
        assert not options["trust_env"] and not options["follow_redirects"]
        return original(transport=httpx.MockTransport(reply), **options)

    monkeypatch.setattr(v.httpx, "AsyncClient", local)
    assert await v.evaluate(PUBLIC[0], PUBLIC) == {
        "none": "equivalent",
        "uncertain": "uncertain",
    }.get(fault, "withheld")
    assert len(calls) == (0 if fault in {"host", "model"} else 1)
