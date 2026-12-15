"""Provider parameter support and conservative generation-setting mapping."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from importlib.resources import files
from typing import Any

from app.schemas.model_settings import ModelGenerationSettings

DEFAULT_OLLAMA_CONTEXT_WINDOW = 65536

# Provider metadata fills gaps in the pinned LiteLLM catalog. Verified against
# https://ollama.com/api/show on 2026-10-22; values are model-specific, not a
# universal reasoning ladder. Ollama's false value is represented as "none".
_OLLAMA_REASONING = {
    "deepseek-v4.1-flash": ["none", "low", "high", "max"],
    "deepseek-v4.1-flash:cloud": ["none", "low", "high", "max"],
    "deepseek-v4.1-flash:1017-cloud": ["none", "low", "high", "max"],
    "gpt-oss:120b": ["low", "medium", "high"],
    "gpt-oss:120b-cloud": ["low", "medium", "high"],
}


# First-party Ollama Cloud capacity absent from the pinned LiteLLM catalog.
# https://ollama.com/library/deepseek-v4.1-flash
_OLLAMA_CLOUD_CONTEXT = dict.fromkeys(
    (
        "deepseek-v4.1-flash",
        "deepseek-v4.1-flash:cloud",
        "deepseek-v4.1-flash:1017-cloud",
    ),
    1_000_000,
)


def known_ollama_proxied_cloud_context(model: str) -> int | None:
    """Return verified capacity only for an explicitly cloud-tagged model."""
    if not (model.endswith(":cloud") or model.endswith("-cloud")):
        return None
    return _OLLAMA_CLOUD_CONTEXT.get(model)


# Explicit tool contracts verified with Ollama /api/show and the publisher pages:
# https://ollama.com/library/deepseek-v4.1-flash
# https://ollama.com/library/gpt-oss:120b-cloud
# Do not infer tool support from reasoning support for arbitrary models.
_OLLAMA_TOOL_CALLING = frozenset(
    {
        "deepseek-v4.1-flash",
        "deepseek-v4.1-flash:cloud",
        "deepseek-v4.1-flash:1017-cloud",
        "gpt-oss:120b",
        "gpt-oss:120b-cloud",
    }
)


@lru_cache(maxsize=1)
def _gateway_reasoning_catalog() -> dict[str, Any]:
    """Pinned public provider metadata; discovery adds no network wait to turns."""
    return json.loads(
        files("app.services").joinpath("model_reasoning_catalog.json").read_text()
    )["models"]


def mandatory_adaptive_thinking(provider: str, model: str) -> bool:
    """Use the pinned publisher contract, including native Anthropic aliases.

    Opus 5.5's migration contract requires adaptive thinking and forbids legacy
    budgets or disabling it. Gateway metadata applies to the same native model.
    https://platform.claude.com/docs/en/models/opus-5-5/migration-guide
    """
    model = model.removeprefix(f"{provider}/")
    if provider == "openrouter":
        return model.startswith("anthropic/") and bool(
            _gateway_reasoning_catalog().get(model, {}).get("mandatory")
        )
    if provider == "anthropic":
        return any(
            key.removeprefix("anthropic/").replace(".", "-") == model
            and contract.get("mandatory")
            for key, contract in _gateway_reasoning_catalog().items()
            if key.startswith("anthropic/")
        )
    return False


@lru_cache(maxsize=256)
def model_capabilities(provider: str, model: str) -> dict[str, Any]:
    """Read conservative model capabilities from local LiteLLM metadata."""
    import litellm

    from app.services.model_harness_policy import SPECIALIST_MODELS

    adapter = {
        "custom_openai": "openai",
        "ollama_local": "ollama_chat",
        "ollama": "ollama_chat",
    }.get(provider, provider)
    try:
        parameters = set(
            litellm.get_supported_openai_params(
                model=model, custom_llm_provider=adapter
            )
            or []
        )
    except Exception:
        parameters = set()
    # Custom endpoints have no verified model contract. Explicit options can
    # be authored, but a familiar model name does not establish verification.
    known = provider != "custom_openai"
    try:
        info = litellm.get_model_info(model=model, custom_llm_provider=adapter)
    except Exception:
        info = {}
    # Gateway metadata often knows the model reasons but omits its levels.
    # Prefer the underlying publisher's declared contract in that case.
    if provider == "openrouter" and "/" in model:
        publisher, native_model = model.split("/", 1)
        if publisher in {"openai", "anthropic"}:
            try:
                native_info = litellm.get_model_info(
                    model=(
                        native_model.replace(".", "-")
                        if publisher == "anthropic"
                        else native_model
                    ),
                    custom_llm_provider=publisher,
                )
                info = {
                    **native_info,
                    **{key: value for key, value in info.items() if value is not None},
                }
            except Exception:
                pass
    # Claude 3.7's provider alias is missing from some pinned catalogs.
    if provider == "anthropic" and model == "claude-3-7-sonnet-latest":
        try:
            info = litellm.get_model_info(
                model="claude-3-7-sonnet-20250219", custom_llm_provider="anthropic"
            )
        except Exception:
            pass
        if info.get("supports_reasoning") is not True:
            # The legacy 3.7 contract uses an explicit thinking token budget;
            # a missing catalog row does not mean it is a non-reasoning model.
            # https://platform.claude.com/docs/en/build-with-claude/extended-thinking
            info = {
                **info,
                "supports_reasoning": True,
                "supports_legacy_thinking": True,
            }
            parameters.add("thinking")
    reasoning = (
        known
        and info.get("supports_reasoning") is True
        and "reasoning_effort" in parameters
    )
    efforts: list[str] = []
    if reasoning:
        from litellm.litellm_core_utils.reasoning_effort_capability import (
            resolve_supported_reasoning_efforts,
        )

        # Use the pinned adapter's declared levels/flags, including special
        # variants. A reasoning flag alone does not prove a universal ladder.
        declared = resolve_supported_reasoning_efforts(info, deployment_is_mapped=True)
        allowed = {"none", "minimal", "low", "medium", "high", "xhigh", "max"}
        efforts = [level for level in (declared or ()) if level in allowed]
        if provider == "anthropic" and info.get("supports_adaptive_thinking"):
            # "minimal" is normalized to low by the adapter, not a distinct
            # native effort. Advertise the levels the model actually receives.
            efforts = [level for level in efforts if level != "minimal"]
    native_efforts = (
        _OLLAMA_REASONING.get(model) if provider in {"ollama", "ollama_local"} else None
    )
    if native_efforts:
        efforts = list(native_efforts)
        reasoning = True
    if provider == "custom_openai":
        # An OpenAI-compatible endpoint has no discoverable universal contract.
        # Permit explicit bounded settings without claiming model verification;
        # defaults still send no reasoning option at all.
        efforts = ["none", "minimal", "low", "medium", "high", "xhigh", "max"]
    gateway = (
        _gateway_reasoning_catalog().get(model) if provider == "openrouter" else None
    )
    if gateway is not None:
        supported = gateway.get("supported_efforts", [])
        levels = ["none", "minimal", "low", "medium", "high", "xhigh", "max"]
        efforts = (
            levels
            if supported is None
            else [level for level in levels if level in supported]
        )
        if gateway.get("mandatory"):
            efforts = [level for level in efforts if level != "none"]
        reasoning = True
    mandatory_adaptive = mandatory_adaptive_thinking(provider, model)
    if mandatory_adaptive:
        if not efforts and provider == "anthropic":
            # A stale/missing SDK row must not erase this already pinned
            # publisher contract. Preserve SDK levels whenever it has them;
            # never infer a ladder for arbitrary native models.
            native_model = model.removeprefix("anthropic/")
            contract: dict[str, Any] = next(
                (
                    row
                    for key, row in _gateway_reasoning_catalog().items()
                    if key.startswith("anthropic/")
                    and key.removeprefix("anthropic/").replace(".", "-") == native_model
                    and row.get("mandatory")
                ),
                {},
            )
            supported = contract.get("supported_efforts") or []
            efforts = [
                level
                for level in ("low", "medium", "high", "xhigh", "max")
                if level in supported
            ]
        efforts = [level for level in efforts if level not in {"none", "minimal"}]
        reasoning = True
    prescribed_vision = model == SPECIALIST_MODELS.get(provider, {}).get("vision")
    # These reviewed native IDs accept image input on Chat Completions, but
    # function calling requires Responses (or a particular reasoning setting).
    # https://developers.openai.com/api/docs/models/gpt-6.1-sol
    # https://developers.openai.com/api/docs/models/gpt-6-sol
    prompted_sol = provider == "openai" and model in {"gpt-6-sol", "gpt-6.1-sol"}
    vision = (
        True
        if prescribed_vision or prompted_sol
        else info.get("supports_vision") if known else None
    )
    vision_chat = vision is True and info.get("mode") in {"chat", "responses"}
    image_descriptions = prescribed_vision or prompted_sol or vision_chat
    return {
        "requires_responses_for_tools": prompted_sol,
        "image_descriptions": image_descriptions,
        "prompted_image_description": prompted_sol
        or (
            vision_chat
            and not prescribed_vision
            and info.get("supports_function_calling") is not True
        ),
        "reasoning_efforts": efforts,
        "thinking_enabled": provider in {"ollama", "ollama_local"}
        and not native_efforts,
        "max_tokens": "max_tokens" in parameters
        or "max_completion_tokens" in parameters,
        "temperature": "temperature" in parameters and not reasoning,
        "top_p": "top_p" in parameters and not reasoning,
        "verbosity": "verbosity" in parameters,
        "thinking_budget": not mandatory_adaptive
        and (
            gateway.get("supports_max_tokens") is True
            if gateway is not None
            else (
                provider == "anthropic"
                or (provider == "openrouter" and model.startswith("anthropic/"))
            )
            and info.get("supports_reasoning") is True
            and info.get("supports_legacy_thinking") is not False
            and "thinking" in parameters
        ),
        "context_window": provider == "ollama_local",
        "verified": gateway is not None
        or bool(native_efforts)
        or (known and info.get("supports_reasoning") is not None),
        "output_limit": info.get("max_output_tokens"),
        "native_context": (
            _OLLAMA_CLOUD_CONTEXT.get(model)
            if provider == "ollama"
            else (
                known_ollama_proxied_cloud_context(model)
                if provider == "ollama_local"
                else None
            )
        )
        or (info.get("max_input_tokens") if known else None),
        "tool_calling": (
            True
            if provider in {"ollama", "ollama_local"} and model in _OLLAMA_TOOL_CALLING
            else info.get("supports_function_calling") if known else None
        ),
        "vision": vision,
    }


def validate_model_settings(
    provider: str, model: str, value: dict[str, Any] | None
) -> dict[str, Any]:
    """Reject unsupported options and values exceeding deployment ceilings."""
    settings = ModelGenerationSettings.model_validate(value or {}).model_dump(
        exclude_none=True
    )
    if not settings:
        return {}
    capabilities = model_capabilities(provider, model)
    for key in settings:
        if key in {
            "request_timeout",
            "idle_timeout",
            "model_request_limit",
            "tool_call_limit",
            "turn_token_limit",
            "turn_timeout",
        }:
            continue
        if key == "reasoning_effort":
            if settings[key] not in capabilities["reasoning_efforts"]:
                raise ValueError(
                    "Reasoning effort is not supported for this provider/model"
                )
        elif not capabilities.get(key):
            raise ValueError(f"{key} is not supported for this provider/model")
    output_limit = capabilities.get("output_limit")
    if (
        settings.get("max_tokens")
        and isinstance(output_limit, int)
        and output_limit > 0
        and settings["max_tokens"] > output_limit
    ):
        raise ValueError(
            f"Output limit cannot exceed this model's {output_limit} tokens"
        )
    if provider == "ollama_local" and any(
        k in settings for k in ("max_tokens", "context_window")
    ):
        verified_cloud_context = known_ollama_proxied_cloud_context(model)
        if (
            verified_cloud_context
            and settings.get("context_window", 0) > verified_cloud_context
        ):
            raise ValueError(
                f"Context cannot exceed this model's {verified_cloud_context} tokens"
            )
        context = settings.get(
            "context_window",
            int(
                os.getenv(
                    "INTEGRAL_NATIVE_OLLAMA_NUM_CTX",
                    str(verified_cloud_context or DEFAULT_OLLAMA_CONTEXT_WINDOW),
                )
            ),
        )
        output = settings.get(
            "max_tokens", int(os.getenv("INTEGRAL_NATIVE_OLLAMA_NUM_PREDICT", "8192"))
        )
        if context < output + 1024:
            raise ValueError(
                "Local context must leave at least 1024 tokens beyond the effective output limit"
            )
    from app.config import settings as deployment

    if (
        settings.get("request_timeout", 0)
        > deployment.INTEGRAL_NATIVE_MODEL_REQUEST_TIMEOUT_SECONDS
    ):
        raise ValueError("Request timeout exceeds the deployment ceiling")
    if (
        settings.get("idle_timeout", 0)
        > deployment.INTEGRAL_NATIVE_MODEL_IDLE_TIMEOUT_SECONDS
    ):
        raise ValueError("Idle timeout exceeds the deployment ceiling")
    for key, ceiling in {
        "model_request_limit": deployment.INTEGRAL_NATIVE_TURN_REQUEST_LIMIT,
        "turn_token_limit": deployment.INTEGRAL_NATIVE_TURN_TOKEN_LIMIT,
        "turn_timeout": deployment.INTEGRAL_HARNESS_CHAT_TURN_TIMEOUT_SECONDS,
    }.items():
        if settings.get(key, 0) > ceiling:
            raise ValueError(f"{key} exceeds the deployment ceiling")
    return settings


def provider_model_options(settings: dict[str, Any]) -> dict[str, Any]:
    """Map validated generation options and exclude host-only budgets."""
    parsed = ModelGenerationSettings.model_validate(settings)
    result = parsed.model_dump(
        exclude_none=True,
        exclude={
            "model_request_limit",
            "tool_call_limit",
            "turn_token_limit",
            "turn_timeout",
            "context_window",
            "request_timeout",
            "idle_timeout",
            "thinking_budget",
            "thinking_enabled",
        },
    )
    if parsed.thinking_budget is not None:
        result["thinking"] = {
            "type": "enabled",
            "budget_tokens": parsed.thinking_budget,
        }
    return result
