from __future__ import annotations

from typing import Any, Optional, Protocol

from ..inference_config import InferenceBinding
from ..modelspecs import ModelSpec


class ProviderClient(Protocol):
    """The seam between Pigeon and inference. Swap LiteLLM for anything else here."""

    async def run_chat(
        self, mf: ModelSpec, messages: list[dict], *, api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> str:
        """Send a chat/completion request; return the assistant message text."""
        ...

    async def run_chat_top_logprobs(
        self, mf: ModelSpec, messages: list[dict], *, api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> list[tuple[str, float]]:
        """Send a chat request scored by first-token logprobs (Shieldstral). Return the
        first generated token's top_logprobs as (token, logprob) pairs."""
        ...

    async def run_classifier(
        self,
        mf: ModelSpec,
        *,
        text: Optional[str],
        media_url: Optional[str],
        api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> Any:
        """Send a text-classification request; return the raw parsed JSON body."""
        ...

    async def run_policy_sidecar(
        self,
        mf: ModelSpec,
        *,
        text: Optional[str],
        policy: Optional[str],
        api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> float:
        """Score (policy, text) via the model's sidecar (serving=sidecar specs).
        Return a score in [0, 1]."""
        ...

    async def run_system_one(
        self,
        mf: ModelSpec,
        *,
        content: Optional[str],
        policies: dict[str, str],
        api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> dict[str, float]:
        """Score one content against many policies in a single System One request
        (format=systemone). Each policy becomes one typed question answered in the same
        forward pass. Return {policy_id: score in [0, 1]} for the ids answered."""
        ...
