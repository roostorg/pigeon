from __future__ import annotations

from typing import Optional

import httpx

from ..inference_config import InferenceBinding
from ..modelspecs import ModelSpec
from ..urls import validate_inference_endpoint
from .inference_calls import InferenceCalls, InferenceError, response_json


async def score_policy_via_sidecar(
    mf: ModelSpec,
    *,
    text: Optional[str],
    policy: Optional[str],
    calls: InferenceCalls,
    binding: InferenceBinding | None = None,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    api_key: Optional[str] = None,
) -> float:
    """Score (policy, text) against a model served by an external sidecar.

    POSTs {policy, content} to `{endpoint}/score` and expects a {score} body. Shared
    by every provider that can front a serving=sidecar spec (live and local) so the
    behavior is identical regardless of which provider is active: the endpoint is
    validated, redirects are refused, and the score is guarded and clamped to [0, 1].
    """
    endpoint = mf.model.endpoint
    if not endpoint:
        raise ValueError(f"model '{mf.name}': serving=sidecar requires model.endpoint")
    url = validate_inference_endpoint(endpoint).rstrip("/") + "/score"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    async with httpx.AsyncClient(
        follow_redirects=False, transport=transport
    ) as client:
        async def attempt(remaining: float) -> object:
            return response_json(await client.post(
                url, json={"policy": policy or "", "content": text or ""},
                headers=headers, timeout=remaining,
            ))

        body = await calls.run(attempt, binding=binding)
    score = body.get("score") if isinstance(body, dict) else None
    if not isinstance(score, (int, float)):
        raise InferenceError(502)
    return min(1.0, max(0.0, float(score)))
