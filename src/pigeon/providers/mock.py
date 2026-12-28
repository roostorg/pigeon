from __future__ import annotations

from typing import Any, Optional

from ..inference_config import InferenceBinding
from ..modelspecs import ModelSpec

_VIOLATING = ("harass", "kill", "hate", "abuse", "threat", "violat")


def _flatten_content(content: Any) -> str:
    """Collapse a message's content to text for keyword matching. Multimodal content is a
    list of parts; the image_url's filename tokens stand in for the (unseen) image so the
    mock can still produce a deterministic score for image requests."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        pieces: list[str] = []
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "image_url":
                pieces.append((part.get("image_url") or {}).get("url", ""))
            else:
                pieces.append(part.get("text", ""))
        return " ".join(pieces)
    return ""


def _looks_violating(content: Any) -> bool:
    lowered = _flatten_content(content).lower()
    return any(word in lowered for word in _VIOLATING)


class MockProvider:
    """Deterministic provider for local dev and tests. No network, no model."""

    async def run_chat(
        self, mf: ModelSpec, messages: list[dict], *, api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> str:
        content = messages[-1]["content"] if messages else ""
        return "0.9" if _looks_violating(content) else "0.05"

    async def run_chat_top_logprobs(
        self, mf: ModelSpec, messages: list[dict], *, api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> list[tuple[str, float]]:
        content = messages[-1]["content"] if messages else ""
        # Skew the yes/no logprobs so softmax lands near 0.9 / 0.1.
        if _looks_violating(content):
            return [("yes", -0.05), ("no", -2.3)]
        return [("yes", -2.3), ("no", -0.05)]

    async def run_classifier(
        self,
        mf: ModelSpec,
        *,
        text: Optional[str],
        media_url: Optional[str],
        api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> Any:
        hit = _looks_violating(text)
        primary = mf.labels[0] if mf.labels else "verdict"
        # HF batched form: [[{label, score}, ...]]
        return [
            [
                {"label": lbl, "score": 0.9 if (hit and lbl == primary) else 0.05}
                for lbl in (mf.labels or [primary])
            ]
        ]

    async def run_policy_sidecar(
        self,
        mf: ModelSpec,
        *,
        text: Optional[str],
        policy: Optional[str],
        api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> float:
        # Same deterministic scoring as the other paths; no sidecar process needed.
        return 0.9 if _looks_violating(text) else 0.05

    async def run_system_one(
        self,
        mf: ModelSpec,
        *,
        content: Optional[str],
        policies: dict[str, str],
        api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> dict[str, float]:
        score = 0.9 if _looks_violating(content) else 0.05
        return {pid: score for pid in policies}
