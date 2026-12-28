from __future__ import annotations

import math
import os
from typing import Any, Optional
from urllib.parse import urlparse

import httpx

from ..inference_config import InferenceBinding
from ..modelspecs import ModelSpec
from ..urls import validate_inference_endpoint, validate_media_url
from .inference_calls import (
    DEFAULT_INFERENCE_TIMEOUT_S,
    InferenceCalls,
    InferenceError,
    response_json,
    status_error,
)
from .sidecar import score_policy_via_sidecar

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
# Orgs can register systemone specs (or override endpoints via /enable) pointing
# anywhere, so the bearer token is only attached to backends the operator trusts:
# the known hosted endpoints by default, extendable via PIGEON_SYSTEMONE_KEY_HOSTS.
_SYSTEM_ONE_KEY_HOSTS_ENV = "PIGEON_SYSTEMONE_KEY_HOSTS"
_SYSTEM_ONE_DEFAULT_KEY_HOSTS = frozenset({"api.parasail.io", "api.zentropi.ai"})


def _system_one_key_hosts() -> frozenset[str]:
    raw = os.environ.get(_SYSTEM_ONE_KEY_HOSTS_ENV)
    if raw is None or raw.strip() == "":
        return _SYSTEM_ONE_DEFAULT_KEY_HOSTS
    return frozenset(host.strip().lower() for host in raw.split(",") if host.strip())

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
        timeout_s: float = DEFAULT_INFERENCE_TIMEOUT_S,
        media_max_bytes: int = 10_000_000,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        calls: InferenceCalls | None = None,
    ):
        self._calls = calls if calls is not None else InferenceCalls(timeout_s=timeout_s)
        self._media_max_bytes = media_max_bytes
        # Test seam: lets unit tests serve HTTP paths via httpx.MockTransport.
        self._transport = transport

    async def _chat(
        self, mf: ModelSpec, messages: list[dict], api_key: Optional[str],
        binding: InferenceBinding | None, **options: Any,
    ) -> Any:
        import litellm
        import openai

        kwargs: dict[str, Any] = {
            "model": _litellm_model(mf),
            "messages": messages,
            "temperature": 0,
            "max_retries": 0,
            "num_retries": 0,
            **options,
        }
        if mf.model.endpoint:
            kwargs["api_base"] = validate_inference_endpoint(mf.model.endpoint)
        if api_key is not None:
            kwargs["api_key"] = api_key

        async def attempt(remaining: float) -> Any:
            try:
                return await litellm.acompletion(timeout=remaining, **kwargs)
            except openai.APITimeoutError as exc:
                # LiteLLM wraps an explicit upstream 504 in the same class as
                # socket timeouts. Only the HTTP response is retryable.
                if getattr(exc, "status_code", None) == 504:
                    response = getattr(exc, "response", None)
                    raise status_error(504, getattr(response, "headers", None)) from None
                raise InferenceError(504) from None
            except openai.APIConnectionError:
                # The SDK may wrap a failure that occurred after sending the request.
                raise InferenceError(502) from None
            except openai.APIError as exc:
                response = getattr(exc, "response", None)
                status = (
                    getattr(exc, "provider_status_code", None)
                    or getattr(exc, "status_code", None)
                )
                raise status_error(status, getattr(response, "headers", None)) from None

        return await self._calls.run(attempt, binding=binding)

    async def run_chat(
        self, mf: ModelSpec, messages: list[dict], *, api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> str:
        response = await self._chat(mf, messages, api_key, binding)
        try:
            content = response.choices[0].message.content
        except (AttributeError, IndexError, TypeError):
            raise InferenceError(502) from None
        if content is not None and not isinstance(content, str):
            raise InferenceError(502)
        return content or ""

    async def run_chat_top_logprobs(
        self, mf: ModelSpec, messages: list[dict], *, api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> list[tuple[str, float]]:
        response = await self._chat(
            mf, messages, api_key, binding, max_tokens=1, logprobs=True, top_logprobs=20
        )
        try:
            entries = response.choices[0].logprobs.content[0].top_logprobs
            return [(entry.token, entry.logprob) for entry in entries]
        except (AttributeError, IndexError, TypeError):
            raise InferenceError(502) from None

    async def run_classifier(
        self,
        mf: ModelSpec,
        *,
        text: Optional[str],
        media_url: Optional[str],
        api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> Any:
        url = mf.model.endpoint
        if not url:
            raise ValueError(
                f"classifier model spec '{mf.name}' requires model.endpoint"
            )
        url = validate_inference_endpoint(url)
        auth_headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        deadline = self._calls.deadline(binding)
        async with httpx.AsyncClient(
            follow_redirects=False, transport=self._transport
        ) as client:
            if media_url is not None:
                safe_media = validate_media_url(media_url)

                async def fetch_media(remaining: float) -> httpx.Response:
                    media = await client.get(safe_media, timeout=remaining)
                    media.raise_for_status()
                    if len(media.content) > self._media_max_bytes:
                        raise ValueError(
                            f"mediaUrl response exceeds {self._media_max_bytes} bytes"
                        )
                    return media

                media = await self._calls.run(
                    fetch_media, deadline=deadline, retry=False, binding=binding
                )
                request = {
                    "content": media.content,
                    "headers": {
                        "Content-Type": media.headers.get(
                            "content-type", "application/octet-stream"
                        ),
                        **auth_headers,
                    },
                }
            else:
                request = {"json": {"inputs": text or ""}, "headers": auth_headers}

            async def attempt(remaining: float) -> Any:
                return response_json(await client.post(url, timeout=remaining, **request))

            return await self._calls.run(attempt, deadline=deadline, binding=binding)

    async def run_policy_sidecar(
        self,
        mf: ModelSpec,
        *,
        text: Optional[str],
        policy: Optional[str],
        api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> float:
        return await score_policy_via_sidecar(
            mf,
            text=text,
            policy=policy,
            calls=self._calls,
            binding=binding,
            transport=self._transport,
            api_key=api_key,
        )

    async def run_system_one(
        self,
        mf: ModelSpec,
        *,
        content: Optional[str],
        policies: dict[str, str],
        api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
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
        if api_key is not None:
            # Org explicitly bound its own credential to this model's endpoint.
            headers["Authorization"] = f"Bearer {api_key}"
        else:
            key = os.environ.get(_SYSTEM_ONE_KEY_ENV)
            host = (urlparse(url).hostname or "").lower()
            if key and host in _system_one_key_hosts():
                headers["Authorization"] = f"Bearer {key}"
        async with httpx.AsyncClient(
            follow_redirects=False, transport=self._transport
        ) as client:
            async def attempt(remaining: float) -> Any:
                return response_json(
                    await client.post(url, json=payload, headers=headers, timeout=remaining)
                )

            body = await self._calls.run(attempt, binding=binding)
        answers = body.get("answers") if isinstance(body, dict) else None
        if not isinstance(answers, dict):
            raise InferenceError(502)
        scores: dict[str, float] = {}
        for pid in policies:
            answer = answers.get(pid)
            noul = answer.get("noul") if isinstance(answer, dict) else None
            if (
                isinstance(noul, (int, float))
                and not isinstance(noul, bool)
                and math.isfinite(noul)
            ):
                scores[pid] = min(1.0, max(0.0, float(noul)))
        return scores
