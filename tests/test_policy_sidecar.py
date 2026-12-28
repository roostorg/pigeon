"""Unit tests for the sidecar scoring path on the live provider: endpoint
validation, redirect refusal, and response guarding. Uses httpx.MockTransport."""
from __future__ import annotations

import httpx
import pytest
import yaml

from pigeon.modelspecs import ModelSpec
from pigeon.providers.inference_calls import InferenceError
from pigeon.providers.litellm_provider import LiteLLMProvider

_SPEC = yaml.safe_load(
    """
name: policylm
version: "1"
model:
  id: musubilabs/policylm-1.7b
  runtime: endpoint
  endpoint: http://127.0.0.1:8901
serving: sidecar
mode: signal
format: chat
policy_argument: true
input_types: [text]
parser:
  type: verdict
labels: [verdict]
"""
)


def _mf(endpoint: str = "http://127.0.0.1:8901") -> ModelSpec:
    spec = dict(_SPEC)
    spec["model"] = dict(spec["model"], endpoint=endpoint)
    return ModelSpec.model_validate(spec)


def _provider(handler) -> LiteLLMProvider:
    return LiteLLMProvider(transport=httpx.MockTransport(handler))


async def test_sidecar_happy_path_posts_policy_and_content():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = request.content
        return httpx.Response(200, json={"score": 0.87})

    score = await _provider(handler).run_policy_sidecar(
        _mf(), text="stop harassing people", policy="Flag harassment."
    )
    assert score == 0.87
    assert seen["url"].endswith("/score")
    assert b"Flag harassment." in seen["body"]


async def test_sidecar_rejects_blocked_endpoint():
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("must not be called")

    # Build a valid spec, then point it at a blocked host. ModelSpec's endpoint
    # validator runs at construction but not on assignment (no validate_assignment),
    # so this reaches run_policy_sidecar's own validate_inference_endpoint() guard
    # rather than failing in model_validate.
    mf = _mf()
    mf.model.endpoint = "https://metadata.google.internal"
    with pytest.raises(ValueError):
        await _provider(handler).run_policy_sidecar(mf, text="x", policy="p")


async def test_sidecar_does_not_follow_redirects():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://169.254.169.254/score"})

    with pytest.raises(InferenceError) as failure:
        await _provider(handler).run_policy_sidecar(_mf(), text="x", policy="p")
    assert failure.value.status == 502


async def test_sidecar_missing_score_is_bad_gateway():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "ok"})

    with pytest.raises(InferenceError) as failure:
        await _provider(handler).run_policy_sidecar(_mf(), text="x", policy="p")
    assert failure.value.status == 502


async def test_sidecar_non_numeric_score_is_bad_gateway():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"score": "high"})

    with pytest.raises(InferenceError) as failure:
        await _provider(handler).run_policy_sidecar(_mf(), text="x", policy="p")
    assert failure.value.status == 502


async def test_sidecar_score_is_clamped():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"score": 1.7})

    score = await _provider(handler).run_policy_sidecar(_mf(), text="x", policy="p")
    assert score == 1.0


async def test_local_provider_also_routes_through_sidecar():
    # The local provider shares the same sidecar helper, so PIGEON_PROVIDER=local can
    # front a serving=sidecar text model alongside in-process Shieldstral.
    from pigeon.providers.transformers_provider import TransformersProvider

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url).endswith("/score")
        return httpx.Response(200, json={"score": 0.42})

    provider = TransformersProvider(sidecar_transport=httpx.MockTransport(handler))
    score = await provider.run_policy_sidecar(_mf(), text="x", policy="p")
    assert score == 0.42
