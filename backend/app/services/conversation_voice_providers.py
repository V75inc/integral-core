"""Server-owned conversational voice adapters for resolved workspace credentials."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, TypeAlias

from app.services import openai_voice_protocol

if TYPE_CHECKING:
    from app.services.model_credential_resolver import SpeechCredential


VoiceUpstream: TypeAlias = (
    openai_voice_protocol.VoiceSocket | openai_voice_protocol.OpenAILiveSession
)


@dataclass(frozen=True)
class ConversationVoiceProvider:
    """Open a relay-compatible upstream and declare qualified phone models."""

    open_session: Callable[[str, str], Awaitable[VoiceUpstream]]
    phone_models: frozenset[str]


# Providers enter this table after their media and workspace binding qualify.
# Browser eligibility and phone eligibility are distinct.
_PROVIDERS = MappingProxyType(
    {
        "openai": ConversationVoiceProvider(
            open_session=openai_voice_protocol.open_conversation,
            phone_models=openai_voice_protocol.REALTIME_MODELS,
        )
    }
)


async def open_upstream(credential: "SpeechCredential") -> VoiceUpstream:
    """Select the adapter by the provider of the resolved credential."""
    provider = _PROVIDERS.get(credential.provider)
    if provider is None:
        raise ValueError("Unsupported conversational voice provider")
    return await provider.open_session(credential.model, credential.api_key)


def supports_phone_voice(credential: "SpeechCredential | None") -> bool:
    """Return whether the selected provider and model qualify for phone calls."""
    if credential is None:
        return False
    provider = _PROVIDERS.get(credential.provider)
    return provider is not None and credential.model in provider.phone_models
