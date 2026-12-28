"""Unit tests for the System One format on the live provider: request shape, auth from
env, batch scoring, and response guarding. Uses httpx.MockTransport."""
from __future__ import annotations

import json

import httpx
import pytest
import yaml

from pigeon.modelspecs import ModelSpec
from pigeon.providers.inference_calls import InferenceError
from pigeon.providers.litellm_provider import LiteLLMProvider

_SPEC = yaml.safe_load(
    """
name: cope-b-s1
version: "1"
model:
  id: zentropi-ai/cope-b-s1
  runtime: endpoint
  endpoint: https://api.example.test/v1/systemone
mode: signal
format: systemone
policy_argument: true
input_types: [text]
labels: [verdict]
"""
)


def _mf(endpoint: str = "https://api.example.test/v1/systemone") -> ModelSpec:
    spec = dict(_SPEC)
    spec["model"] = dict(spec["model"], endpoint=endpoint)
    return ModelSpec.model_validate(spec)


def _provider(handler) -> LiteLLMProvider:
    return LiteLLMProvider(transport=httpx.MockTransport(handler))


async def test_system_one_builds_one_question_per_policy_and_maps_noul():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(
            200,
            json={"answers": {"bullying": {"noul": 0.97}, "hate": {"noul": 0.02}}},
        )

    scores = await _provider(handler).run_system_one(
        _mf(),
        content="you are worthless",
        policies={"bullying": "Flag bullying.", "hate": "Flag hate."},
    )
    assert scores == {"bullying": 0.97, "hate": 0.02}
    assert seen["url"] == "https://api.example.test/v1/systemone"
    assert seen["body"]["model"] == "zentropi-ai/cope-b-s1"
    assert set(seen["body"]["questions"]) == {"bullying", "hate"}
    assert seen["body"]["questions"]["bullying"]["type"] == "noul"
    assert "Flag bullying." in seen["body"]["questions"]["bullying"]["instructions"]
    assert seen["body"]["state"] == {"content": "you are worthless"}
    # No key in env -> no Authorization header (self-host / loopback case).
    assert seen["auth"] is None


async def test_system_one_sends_bearer_only_to_allowed_hosts(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("PIGEON_SYSTEMONE_API_KEY", "secret-token")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"answers": {"v": {"noul": 0.5}}})

    # Default allowlist covers the known hosted backends.
    await _provider(handler).run_system_one(
        _mf("https://api.parasail.io/v1/systemone"), content="x", policies={"v": "p"}
    )
    assert seen["auth"] == "Bearer secret-token"

    # Any other endpoint (org-registered spec, /enable override) never sees the key.
    await _provider(handler).run_system_one(_mf(), content="x", policies={"v": "p"})
    assert seen["auth"] is None

    # Operators can extend the allowlist for self-hosted backends with auth.
    monkeypatch.setenv("PIGEON_SYSTEMONE_KEY_HOSTS", "api.example.test")
    await _provider(handler).run_system_one(_mf(), content="x", policies={"v": "p"})
    assert seen["auth"] == "Bearer secret-token"


async def test_system_one_drops_nan_and_bool_answers():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b'{"answers": {"a": {"noul": NaN}, "b": {"noul": true}, "c": {"noul": 0.4}}}',
            headers={"content-type": "application/json"},
        )

    scores = await _provider(handler).run_system_one(
        _mf(), content="x", policies={"a": "p", "b": "p", "c": "p"}
    )
    assert scores == {"c": 0.4}


async def test_system_one_clamps_and_drops_unanswered():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"answers": {"a": {"noul": 1.4}, "b": {"noul": -0.2}}},
        )

    scores = await _provider(handler).run_system_one(
        _mf(), content="x", policies={"a": "p", "b": "p", "c": "p"}
    )
    # a clamped to 1.0, b clamped to 0.0, c unanswered -> absent.
    assert scores == {"a": 1.0, "b": 0.0}


async def test_system_one_missing_answers_is_bad_gateway():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"usage": {"input_tokens": 1}})

    with pytest.raises(InferenceError) as failure:
        await _provider(handler).run_system_one(_mf(), content="x", policies={"a": "p"})
    assert failure.value.status == 502


async def test_system_one_rejects_blocked_endpoint():
    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("must not be called")

    # Build a valid spec first, then swap the endpoint: assignment skips pydantic
    # validation, so this exercises the provider's own validate_inference_endpoint.
    mf = _mf()
    mf.model.endpoint = "https://metadata.google.internal"
    with pytest.raises(ValueError):
        await _provider(handler).run_system_one(mf, content="x", policies={"a": "p"})
