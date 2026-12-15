"""Loopback-only Core browser voice qualification with a synthetic Gateway.

Run using Core's backend virtual environment and set PYTHONPATH=backend.
Configure an isolated LiteLLM Gateway with alias core-voice-fixture,
model openai/gpt-realtime and api_base http://127.0.0.1:19419.
Use VOICE_QA_PROVIDER_KEY for that provider and VOICE_QA_GATEWAY_KEY for
the Gateway. Supply distinct synthetic sk-fixture-* keys to this script.
"""

from __future__ import annotations

import asyncio
import base64
import math
import os
import struct
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.parse import urlencode

import uvicorn
from starlette.applications import Starlette
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect

PROVIDER_KEY = os.environ.get("VOICE_QA_PROVIDER_KEY", "")
GATEWAY_KEY = os.environ.get("VOICE_QA_GATEWAY_KEY", "")
MODEL = "gpt-realtime"
ALIAS = "core-voice-fixture"
TRANSPORT = os.environ.get("VOICE_QA_TRANSPORT", "gateway")
FRONTEND_ORIGIN = "http://127.0.0.1:19416"


def _fixture_credentials() -> None:
    if TRANSPORT not in {"gateway", "direct"}:
        raise SystemExit("VOICE_QA_TRANSPORT must be gateway or direct")
    if os.getenv("TESTING") or os.getenv("test_mode"):
        raise SystemExit("Use the normal Core authentication configuration")
    if (
        not PROVIDER_KEY.startswith("sk-fixture-")
        or not GATEWAY_KEY.startswith("sk-fixture-")
        or PROVIDER_KEY == GATEWAY_KEY
    ):
        raise SystemExit("Set distinct synthetic sk-fixture-* voice keys")


async def _provider(socket: WebSocket) -> None:
    if (
        socket.headers.get("authorization") != f"Bearer {PROVIDER_KEY}"
        or socket.query_params.get("model") != MODEL
    ):
        await socket.close()
        return
    await socket.accept()
    await socket.send_json({"type": "session.created", "session": {"id": "fixture"}})
    pcm = struct.pack(
        "<4800h",
        *(round(3200 * math.sin(i * math.tau * 440 / 24000)) for i in range(4800)),
    )
    delta = base64.b64encode(pcm).decode()
    response_count = 0
    microphone_seen = False
    try:
        while True:
            message = await socket.receive_json()
            kind = message.get("type")
            if kind == "session.update":
                await socket.send_json(
                    {"type": "session.updated", "session": message["session"]}
                )
            elif kind == "response.create":
                response_count += 1
                response_id = f"fixture-response-{response_count}"
                response = {
                    "id": response_id,
                    "metadata": message.get("response", {}).get("metadata"),
                }
                await socket.send_json(
                    {"type": "response.created", "response": response}
                )
                await socket.send_json(
                    {
                        "type": "response.output_audio.delta",
                        "response_id": response_id,
                        "item_id": f"fixture-audio-{response_count}",
                        "content_index": 0,
                        "delta": delta,
                    }
                )
                await socket.send_json(
                    {
                        "type": "response.done",
                        "response": {**response, "status": "completed", "output": []},
                    }
                )
            elif (
                kind == "input_audio_buffer.append"
                and response_count
                and not microphone_seen
            ):
                data = base64.b64decode(message["audio"], validate=True)
                if len(data) > 0 and any(data):
                    microphone_seen = True
                    print("fixture received non-silent microphone PCM", flush=True)
                    await socket.send_json(
                        {"type": "input_audio_buffer.speech_started"}
                    )
                    await socket.send_json(
                        {"type": "input_audio_buffer.speech_stopped"}
                    )
                    await socket.send_json(
                        {
                            "type": "conversation.item.input_audio_transcription.completed",
                            "item_id": "fixture-caller-turn",
                            "transcript": "What is six plus seven?",
                        }
                    )
    except WebSocketDisconnect:
        return


async def _run(data: Path) -> None:
    # Boot the application with real Core authentication and a disposable store.
    os.environ.update(
        DEBUG="true",
        EMAIL_PROVIDER="console",
        INTEGRAL_ENV_FILE=os.devnull,
        FRONTEND_ORIGIN=FRONTEND_ORIGIN,
        JVSPATIAL_DB_TYPE="json",
        JVSPATIAL_DB_PATH=str(data / "graph"),
        JVSPATIAL_LOG_DB_TYPE="json",
        JVSPATIAL_LOG_DB_PATH=str(data / "logs"),
        JVSPATIAL_JWT_SECRET_KEY=token_hex(32),
        INTEGRAL_CREDENTIAL_ENC_KEY=token_hex(32),
        INTEGRAL_PACKAGE_PATHS="",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
        LITELLM_TELEMETRY="False",
    )
    from app.main import app
    from app.services import ai_configuration, openai_voice_protocol

    async def validate_fixture_key(provider, key, base_url=None):
        return (
            (True, "validated")
            if (provider == "openai" and key == PROVIDER_KEY and not base_url)
            else (False, "Only the synthetic provider connection is available.")
        )

    async def connect_fixture(model, api_key, *, protocol):
        if (
            model != MODEL
            or api_key != PROVIDER_KEY
            or protocol != openai_voice_protocol.VoiceWireProtocol.REALTIME
        ):
            raise ValueError("Only the synthetic Realtime profile is available.")
        start = monotonic()
        port, name, key = (
            (19418, ALIAS, GATEWAY_KEY)
            if TRANSPORT == "gateway"
            else (19419, MODEL, PROVIDER_KEY)
        )
        upstream = await connect(
            f"ws://127.0.0.1:{port}/v1/realtime?" + urlencode({"model": name}),
            additional_headers={"Authorization": f"Bearer {key}"},
            max_size=openai_voice_protocol.MAX_EVENT_BYTES,
            open_timeout=10,
            close_timeout=2,
            proxy=None,
        )
        print(
            f"{TRANSPORT} WebSocket accepted in {(monotonic() - start) * 1000:.1f} ms",
            flush=True,
        )
        return upstream

    # Only external provider I/O is substituted. Credential ownership,
    # tickets, workspace authorization, and the full Core relay still run.
    ai_configuration.validate_provider_api_key = validate_fixture_key
    openai_voice_protocol.connect_voice_socket = connect_fixture
    mock = Starlette(routes=[WebSocketRoute("/v1/realtime", _provider)])
    servers = (
        uvicorn.Server(
            uvicorn.Config(mock, host="127.0.0.1", port=19419, access_log=False)
        ),
        uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=19417, access_log=False)
        ),
    )
    await asyncio.gather(*(server.serve() for server in servers))


if __name__ == "__main__":
    _fixture_credentials()
    with TemporaryDirectory(prefix="integral-litellm-voice-") as tmp:
        asyncio.run(_run(Path(tmp)))
