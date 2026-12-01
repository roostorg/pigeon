from __future__ import annotations

import os
from typing import Any, Optional

import httpx

from ..modelspecs import ModelSpec
from ..urls import validate_inference_endpoint, validate_media_url

# System One asks each policy as a yes/no (noul) question; the answer is a probability.
_SYSTEM_ONE_INSTRUCTIONS = (
    "Does the content meet the criteria described in the following policy?\n\n"
)
_SYSTEM_ONE_CRITERIA = {
    "true": "The content meets the policy's criteria.",
    "false": "The content does not meet the policy's criteria.",
}
# Env var holding the bearer token for the System One endpoint (Parasail / Zentropi /
# self-host). Consistent with how LiteLLM reads endpoint keys from the environment.
_SYSTEM_ONE_KEY_ENV = "PIGEON_SYSTEMONE_API_KEY"

# LiteLLM model-name prefixes per runtime. See https://docs.litellm.ai/docs/providers
_RUNTIME_PREFIX = {
    "ollama": "ollama_chat",
    "vllm": "openai",  # vLLM serves an OpenAI-compatible endpoint
    "hf-inference": "huggingface",
    "endpoint": "openai",  # any OpenAI-compatible base URL
}


def _litellm_model(mf: ModelSpec) -> str:
    prefix = _RUNTIME_PREFIX.get(mf.model.runtime, "openai")
    return f"{prefix}/{mf.model.id}"


class LiteLLMProvider:
    """Live provider. Chat/completion goes through LiteLLM; fixed-label classifiers hit an
    HF-style text-classification endpoint directly (LiteLLM targets generative APIs)."""

    def __init__(
        self,
        timeout_s: float = 30.0,
        media_max_bytes: int = 10_000_000,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self._timeout = timeout_s
        self._media_max_bytes = media_max_bytes
        # Test seam: lets unit tests serve HTTP paths via httpx.MockTransport.
        self._transport = transport

    async def run_chat(self, mf: ModelSpec, messages: list[dict]) -> str:
        import litellm

        kwargs: dict[str, Any] = {
            "model": _litellm_model(mf),
            "messages": messages,
            "temperature": 0,
            "timeout": self._timeout,
        }
        if mf.model.endpoint:
            kwargs["api_base"] = validate_inference_endpoint(mf.model.endpoint)
        response = await litellm.acompletion(**kwargs)
        return response.choices[0].message.content or ""

    async def run_chat_top_logprobs(
        self, mf: ModelSpec, messages: list[dict]
    ) -> list[tuple[str, float]]:
        import litellm

        kwargs: dict[str, Any] = {
            "model": _litellm_model(mf),
            "messages": messages,
            "temperature": 0,
            "max_tokens": 1,
            "logprobs": True,
            "top_logprobs": 20,
            "timeout": self._timeout,
        }
        if mf.model.endpoint:
            kwargs["api_base"] = validate_inference_endpoint(mf.model.endpoint)
        response = await litellm.acompletion(**kwargs)
        entries = response.choices[0].logprobs.content[0].top_logprobs
        return [(entry.token, entry.logprob) for entry in entries]

    async def run_classifier(
        self, mf: ModelSpec, *, text: Optional[str], media_url: Optional[str]
    ) -> Any:
        url = mf.model.endpoint
        if not url:
            raise ValueError(
                f"classifier model spec '{mf.name}' requires model.endpoint"
            )
        url = validate_inference_endpoint(url)
        async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=False) as client:
            if media_url is not None:
                safe_media = validate_media_url(media_url)
                media = await client.get(safe_media)
                media.raise_for_status()
                # Cap downloaded media to avoid unbounded memory use.
                if len(media.content) > self._media_max_bytes:
                    raise ValueError(
                        f"mediaUrl response exceeds {self._media_max_bytes} bytes"
                    )
                response = await client.post(
                    url,
                    content=media.content,
                    headers={
                        "Content-Type": media.headers.get(
                            "content-type", "application/octet-stream"
                        )
                    },
                )
            else:
                response = await client.post(url, json={"inputs": text or ""})
            response.raise_for_status()
            return response.json()

    async def run_policy_sidecar(
        self, mf: ModelSpec, *, text: Optional[str], policy: Optional[str]
    ) -> float:
        endpoint = mf.model.endpoint
        if not endpoint:
            raise ValueError(f"model '{mf.name}': serving=sidecar requires model.endpoint")
        url = validate_inference_endpoint(endpoint).rstrip("/") + "/score"
        async with httpx.AsyncClient(
            timeout=self._timeout, follow_redirects=False, transport=self._transport
        ) as client:
            response = await client.post(
                url, json={"policy": policy or "", "content": text or ""}
            )
            response.raise_for_status()
            body = response.json()
        score = body.get("score") if isinstance(body, dict) else None
        if not isinstance(score, (int, float)):
            raise ValueError(f"model '{mf.name}': sidecar returned no numeric score")
        return min(1.0, max(0.0, float(score)))

    async def run_system_one(
        self, mf: ModelSpec, *, content: Optional[str], policies: dict[str, str]
    ) -> dict[str, float]:
        endpoint = mf.model.endpoint
        if not endpoint:
            raise ValueError(f"model '{mf.name}': format=systemone requires model.endpoint")
        url = validate_inference_endpoint(endpoint)
        questions = {
            pid: {
                "type": "noul",
                "instructions": _SYSTEM_ONE_INSTRUCTIONS + (ptext or ""),
                "criteria": _SYSTEM_ONE_CRITERIA,
            }
            for pid, ptext in policies.items()
        }
        payload = {
            "model": mf.model.id,
            "questions": questions,
            "state": {"content": content or ""},
        }
        headers = {}
        key = os.environ.get(_SYSTEM_ONE_KEY_ENV)
        if key:
            headers["Authorization"] = f"Bearer {key}"
        async with httpx.AsyncClient(
            timeout=self._timeout, follow_redirects=False, transport=self._transport
        ) as client:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            body = response.json()
        answers = body.get("answers") if isinstance(body, dict) else None
        if not isinstance(answers, dict):
            raise ValueError(f"model '{mf.name}': System One response had no answers")
        scores: dict[str, float] = {}
        for pid in policies:
            answer = answers.get(pid)
            noul = answer.get("noul") if isinstance(answer, dict) else None
            if isinstance(noul, (int, float)):
                scores[pid] = min(1.0, max(0.0, float(noul)))
        return scores
