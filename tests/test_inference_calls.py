from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from pigeon.inference_config import InferenceBinding, InferenceConfig
from pigeon.main import create_app
from pigeon.modelspecs import ModelSpec
from pigeon.providers import inference_calls
from pigeon.providers.inference_calls import InferenceCalls, InferenceError
from pigeon.providers.litellm_provider import LiteLLMProvider


def _request() -> httpx.Request:
    return httpx.Request("POST", "https://inference.example.test")


def _status(status: int, **headers: str) -> httpx.Response:
    return httpx.Response(status, headers=headers, request=_request())


@pytest.mark.parametrize("status", [429, 502, 503, 504])
async def test_retries_transient_statuses_with_exponential_full_jitter(monkeypatch, status):
    seen = []
    budgets = []

    def jitter(low, high):
        seen.append((low, high))
        return 0

    async def attempt(remaining):
        budgets.append(remaining)
        if len(budgets) < 3:
            _status(status).raise_for_status()
        return "ok"

    monkeypatch.setattr(inference_calls.random, "uniform", jitter)
    assert await InferenceCalls(max_retries=2).run(attempt) == "ok"
    assert seen == [(0, 0.25), (0, 0.5)]
    assert 0 < budgets[2] <= budgets[1] <= budgets[0] <= 30


@pytest.mark.parametrize("failure, status", [
    (_status(401), 502),
    (_status(500), 502),
    (httpx.ReadTimeout("upstream may have received the request"), 504),
])
async def test_does_not_retry_permanent_or_ambiguous_failures(failure, status):
    calls = 0

    async def attempt(_):
        nonlocal calls
        calls += 1
        if isinstance(failure, httpx.Response):
            failure.raise_for_status()
        raise failure

    with pytest.raises(InferenceError) as error:
        await InferenceCalls().run(attempt)
    assert (error.value.status, calls) == (status, 1)


@pytest.mark.parametrize("retry_after", [
    "60",
    format_datetime(datetime.now(timezone.utc) + timedelta(minutes=5), usegmt=True),
])
async def test_does_not_retry_before_retry_after_even_with_attempts_left(retry_after):
    calls = 0

    async def attempt(_):
        nonlocal calls
        calls += 1
        _status(429, **{"Retry-After": retry_after}).raise_for_status()

    with pytest.raises(InferenceError) as error:
        await InferenceCalls(timeout_s=0.1).run(attempt)
    assert (error.value.status, calls) == (503, 1)


async def test_retry_after_releases_worker_slot_and_exhaustion_is_bounded(monkeypatch):
    executor = InferenceCalls(max_retries=1, max_concurrency=1)
    attempts = 0
    waits = []

    async def failing_attempt(_):
        nonlocal attempts
        attempts += 1
        _status(429, **{"Retry-After": "1"}).raise_for_status()

    async def other_request(_):
        return "ok"

    async def backoff(delay):
        waits.append(delay)
        assert await executor.run(other_request) == "ok"

    monkeypatch.setattr(inference_calls.asyncio, "sleep", backoff)
    with pytest.raises(InferenceError) as error:
        await executor.run(failing_attempt)
    assert (error.value.status, attempts, waits) == (503, 2, [1.0])


async def test_deadline_cancels_in_flight_work_without_retrying():
    executor = InferenceCalls(timeout_s=0.02)
    attempts = 0

    async def hanging_attempt(_):
        nonlocal attempts
        attempts += 1
        await asyncio.Future()

    with pytest.raises(InferenceError) as error:
        await executor.run(hanging_attempt)
    assert (error.value.status, attempts) == (504, 1)


async def test_global_queue_time_counts_against_the_binding_deadline_and_slots_recover():
    executor = InferenceCalls(max_concurrency=1)
    started = asyncio.Event()
    release = asyncio.Event()

    async def hold(_):
        started.set()
        await release.wait()

    async def succeed(_):
        return "ok"

    async def must_not_run(_):
        pytest.fail("the worker slot is still held")

    holder = asyncio.create_task(executor.run(hold))
    try:
        await started.wait()
        binding = InferenceBinding("org", "model", InferenceConfig(timeout_s=0.02))
        with pytest.raises(InferenceError) as error:
            await executor.run(must_not_run, binding=binding)
        assert error.value.status == 504
    finally:
        release.set()
        await holder
    assert await executor.run(succeed, binding=binding) == "ok"


async def test_binding_limit_is_shared_by_model_and_isolated_by_org():
    executor = InferenceCalls(max_concurrency=2)
    config = InferenceConfig(max_concurrency=1)
    binding = InferenceBinding("org-one", "model", config)
    other_org = InferenceBinding("org-two", "model", config)
    started = asyncio.Event()
    queued = asyncio.Event()

    async def hold(_):
        started.set()
        await asyncio.Future()

    async def same_binding():
        queued.set()
        return await executor.run(succeed, binding=InferenceBinding("org-one", "model", config))

    async def succeed(_):
        return "ok"

    holder = asyncio.create_task(executor.run(hold, binding=binding))
    second = asyncio.create_task(same_binding())
    try:
        await started.wait()
        await queued.wait()
        assert await asyncio.wait_for(executor.run(succeed, binding=other_org), 1) == "ok"
        assert not second.done()
    finally:
        holder.cancel()
        with pytest.raises(asyncio.CancelledError):
            await holder
        assert await second == "ok"


async def test_classifier_retries_post_without_fetching_media_again(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request.method)
        if request.method == "GET":
            assert "authorization" not in request.headers
            return httpx.Response(200, content=b"test-image", headers={"content-type": "image/png"})
        assert request.headers["authorization"] == "Bearer test-key"
        assert request.content == b"test-image"
        return httpx.Response(503) if len(calls) == 2 else httpx.Response(200, json=[])

    monkeypatch.setattr(inference_calls.random, "uniform", lambda *_: 0)
    mf = ModelSpec.model_validate({
        "name": "test-model", "version": "1", "format": "classifier",
        "model": {"id": "test-model", "runtime": "endpoint",
                  "endpoint": "https://inference.example.test"},
    })
    provider = LiteLLMProvider(transport=httpx.MockTransport(handler))
    assert await provider.run_classifier(
        mf, text=None, media_url="https://media.example.test/image.png", api_key="test-key"
    ) == []
    assert calls == ["GET", "POST", "POST"]


async def test_litellm_disables_sdk_retries_and_distinguishes_gateway_timeout(monkeypatch):
    import openai

    attempts = []

    def handle(request):
        attempts.append(request.url.path)
        if len(attempts) < 3:
            return httpx.Response(504, json={"error": {"message": "test gateway timeout"}})
        return httpx.Response(200, json={
            "id": "test-response", "object": "chat.completion", "created": 1,
            "model": "test-model", "choices": [{
                "index": 0, "finish_reason": "stop",
                "message": {"role": "assistant", "content": "0.5"},
            }],
        })

    monkeypatch.setattr(inference_calls.random, "uniform", lambda *_: 0)
    mf = ModelSpec.model_validate({
        "name": "test-model", "version": "1",
        "model": {"id": "test-model", "runtime": "endpoint",
                  "endpoint": "https://retry-count.example.test/v1"},
        "format": "chat",
    })
    messages = [{"role": "user", "content": "test input"}]
    original_init = openai.AsyncOpenAI.__init__
    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http_client:
        def init_with_mock_transport(self, *args, **kwargs):
            original_init(self, *args, **dict(kwargs, http_client=http_client))

        monkeypatch.setattr(openai.AsyncOpenAI, "__init__", init_with_mock_transport)
        no_retry = LiteLLMProvider(calls=InferenceCalls(max_retries=0))
        with pytest.raises(InferenceError) as error:
            await no_retry.run_chat(mf, messages, api_key="test-key")
        assert error.value.status == 504
        assert attempts == ["/v1/chat/completions"]

        one_retry = LiteLLMProvider(calls=InferenceCalls(max_retries=1))
        assert await one_retry.run_chat(mf, messages, api_key="test-key") == "0.5"
        assert attempts == ["/v1/chat/completions"] * 3


def test_binding_config_persists_and_is_used_by_direct_and_bound_policy_requests(
    settings, auth, monkeypatch
):
    attempts = []

    def handler(request):
        attempts.append(request)
        if len(attempts) % 2:
            return httpx.Response(503, text="private upstream details")
        return httpx.Response(200, json={"score": 0.75})

    monkeypatch.setattr(inference_calls.random, "uniform", lambda *_: 0)
    monkeypatch.setattr(
        "pigeon.providers.litellm_provider.LiteLLMProvider",
        lambda **kw: LiteLLMProvider(**kw, transport=httpx.MockTransport(handler)),
    )
    live_settings = replace(settings, provider="live", inference_max_retries=0)
    enable = "/v1/modelspecs/policylm/enable"
    config = {"timeout_s": 2, "max_retries": 1, "max_concurrency": 1}
    with TestClient(create_app(live_settings)) as client:
        bad = client.post(enable, headers=auth, json={
            "version": "1", "call_config": {"max_retries": True, "unknown": 1},
        })
        assert bad.status_code == 422
        assert client.post(enable, headers=auth, json={
            "version": "1", "call_config": config,
        }).status_code == 200
        assert client.post("/v1/policies", headers=auth, json={
            "name": "test-policy", "base": "policylm", "policyText": "test criterion",
        }).is_success

    with TestClient(create_app(live_settings)) as client:
        assert client.post(enable, headers=auth, json={"version": "1"}).status_code == 200
        models = client.get("/v1/models", headers=auth).json()["models"]
        assert next(model for model in models if model["id"] == "policylm")["callConfig"] == config
        for model in ("policylm", "test-policy"):
            result = client.post("/v1/classify", headers=auth, json={
                "model": model, "input": {"text": "test text"},
                **({"policy": "test criterion"} if model == "policylm" else {}),
            })
            assert result.status_code == 200, result.text
        assert len(attempts) == 4
        assert client.post(enable, headers=auth, json={
            "version": "1", "call_config": {},
        }).status_code == 200
        result = client.post("/v1/classify", headers=auth, json={
            "model": "test-policy", "input": {"text": "test text"},
        })
        assert result.status_code == 503
        assert result.json() == {"detail": "inference provider temporarily unavailable"}
        assert len(attempts) == 5
