from __future__ import annotations

import json
from typing import Optional

from .modelspecs import ModelSpec
from .parsing import (
    parse_chat_verdict,
    parse_classifier_scores,
    resolve_response_path,
    score_from_yesno_logprobs,
)
from .providers.base import ProviderClient
from .registry import Registry
from .schemas import ClassifyContext, ClassifyResult
from .urls import validate_media_url


def _merge_thread_context(
    text: Optional[str], context: Optional[ClassifyContext]
) -> Optional[str]:
    if (
        text is None
        or context is None
        or context.thread is None
        or not context.thread.messages
    ):
        return text

    thread = "\n".join(
        f"{message.role}: {message.text}" if message.role else message.text
        for message in context.thread.messages
    )
    return f"{thread}\n{text}"


def build_prompt(
    mf: ModelSpec,
    text: Optional[str],
    policy: Optional[str],
    media_url: Optional[str] = None,
) -> list[dict]:
    user = mf.prompt.user.replace("{{content}}", text or "").replace(
        "{{policy}}", policy or ""
    )
    messages: list[dict] = []
    if mf.prompt.system:
        messages.append({"role": "system", "content": mf.prompt.system})
    if media_url is not None:
        # Multimodal: the Document being judged is the image. Carry it as an
        # OpenAI-style content part; providers that can see images consume it and
        # the text parts stay the <Instruct>/<Query> framing.
        messages.append(
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user},
                    {"type": "image_url", "image_url": {"url": media_url}},
                ],
            }
        )
    else:
        messages.append({"role": "user", "content": user})
    return messages


def _apply_chat_parser(mf: ModelSpec, content: str) -> dict[str, float]:
    if mf.parser.type == "json":
        data = json.loads(content)
        return parse_classifier_scores(resolve_response_path(data, mf.parser.response_path))
    # verdict: single-value BYOP / safety verdict
    label = mf.labels[0] if mf.labels else "verdict"
    return {label: parse_chat_verdict(content)}


def _apply_classifier_parser(mf: ModelSpec, raw: object) -> dict[str, float]:
    return parse_classifier_scores(resolve_response_path(raw, mf.parser.response_path))


async def _score_via_sidecar(endpoint: str, *, text: Optional[str], policy: Optional[str]) -> float:
    """Proxy a policy-scoring request to an external sidecar (e.g. PolicyLM) that speaks
    {policy, content} -> {score}. Used for models that cannot run in Pigeon's process."""
    import httpx

    url = endpoint.rstrip("/") + "/score"
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, json={"policy": policy or "", "content": text or ""})
        resp.raise_for_status()
        return float(resp.json()["score"])


async def classify(
    *,
    org_id: str,
    model_ref: str,
    text: Optional[str],
    media_url: Optional[str],
    policy: Optional[str],
    registry: Registry,
    provider: ProviderClient,
    context: Optional[ClassifyContext] = None,
) -> tuple[str, list[ClassifyResult]]:
    """Resolve a model reference and return (resolved_version, normalized results)."""
    resolved = registry.resolve(org_id, model_ref)
    mf = resolved.modelspec
    effective_policy = resolved.bound_policy if resolved.bound_policy is not None else policy
    text = _merge_thread_context(text, context)

    if mf.format == "classifier":
        raw = await provider.run_classifier(mf, text=text, media_url=media_url)
        scores = _apply_classifier_parser(mf, raw)
        wanted = mf.labels or list(scores.keys())
        results = [
            ClassifyResult(label=lbl, score=scores[lbl]) for lbl in wanted if lbl in scores
        ]
    else:
        if media_url is not None and "image" not in mf.input_types:
            # A text-only BYOP base cannot see images; fail loudly rather than
            # scoring on empty content.
            raise ValueError(
                f"model '{mf.name}': image input is not supported by this model"
            )
        if media_url is not None:
            media_url = validate_media_url(media_url)
        if mf.serving == "sidecar":
            if not mf.model.endpoint:
                raise ValueError(f"model '{mf.name}': serving=sidecar requires model.endpoint")
            label = mf.labels[0] if mf.labels else "verdict"
            score = await _score_via_sidecar(mf.model.endpoint, text=text, policy=effective_policy)
            return resolved.version, [ClassifyResult(label=label, score=score)]
        messages = build_prompt(mf, text=text, policy=effective_policy, media_url=media_url)
        if mf.parser.type == "logprob_yesno":
            top_logprobs = await provider.run_chat_top_logprobs(mf, messages)
            label = mf.labels[0] if mf.labels else "verdict"
            scores = {label: score_from_yesno_logprobs(top_logprobs)}
        else:
            content = await provider.run_chat(mf, messages)
            scores = _apply_chat_parser(mf, content)
        results = [ClassifyResult(label=lbl, score=score) for lbl, score in scores.items()]

    if not results:
        raise ValueError("model returned no usable labels")
    return resolved.version, results
