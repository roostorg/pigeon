from __future__ import annotations

import json
import re
from typing import Optional

from .credentials import CredentialCipher
from .inference_config import InferenceBinding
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


_PLACEHOLDER = re.compile(r"\{\{(content|policy)\}\}")


def _fill_template(template: str, *, text: str, policy: str) -> str:
    """Substitute {{content}} and {{policy}} in a single left-to-right pass.

    Chained str.replace() would re-scan already-substituted text, letting
    user-supplied content containing the literal "{{policy}}" expand the policy
    inside it. A single re.sub pass replaces each placeholder exactly once and
    never rescans the inserted values.
    """
    values = {"content": text, "policy": policy}
    return _PLACEHOLDER.sub(lambda m: values[m.group(1)], template)


def build_prompt(
    mf: ModelSpec,
    text: Optional[str],
    policy: Optional[str],
    media_url: Optional[str] = None,
) -> list[dict]:
    user = _fill_template(mf.prompt.user, text=text or "", policy=policy or "")
    messages: list[dict] = []
    if mf.prompt.system:
        # Some models carry the policy in the system message (gpt-oss-safeguard),
        # so the system template takes the same placeholders as the user template.
        system = _fill_template(mf.prompt.system, text=text or "", policy=policy or "")
        messages.append({"role": "system", "content": system})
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
    policies: Optional[dict[str, str]] = None,
    credential_cipher: Optional[CredentialCipher] = None,
) -> tuple[str, list[ClassifyResult]]:
    """Resolve a model reference and return (resolved_version, normalized results)."""
    resolved = registry.resolve(org_id, model_ref)
    mf = resolved.modelspec
    effective_policy = resolved.bound_policy if resolved.bound_policy is not None else policy
    text = _merge_thread_context(text, context)
    binding = (
        InferenceBinding(org_id, mf.name, resolved.call_config)
        if resolved.call_config is not None else None
    )

    api_key: Optional[str] = None
    if resolved.credential_ref is not None:
        if credential_cipher is None:
            raise ValueError(
                "credential store is not configured (set PIGEON_CREDENTIAL_KEY)"
            )
        ciphertext = registry.store.get_credential_ciphertext(
            org_id, resolved.credential_ref
        )
        if ciphertext is None:
            raise ValueError(
                f"bound credential '{resolved.credential_ref}' not found for organization"
            )
        api_key = credential_cipher.decrypt(org_id, resolved.credential_ref, ciphertext)

    if mf.format == "systemone":
        if media_url is not None and "image" not in mf.input_types:
            raise ValueError(
                f"model '{mf.name}': image input is not supported by this model"
            )
        if policies is not None and resolved.bound_policy is not None:
            raise ValueError(
                f"model '{mf.name}' is bound to a policy; send batch `policies` "
                "to the base model instead"
            )
        # System One is batch-native: one request scores every question in one pass.
        # A single `policy` is just a one-question batch keyed "verdict".
        questions = policies if policies is not None else {"verdict": effective_policy or ""}
        scores = await provider.run_system_one(
            mf, content=text, policies=questions, api_key=api_key, binding=binding
        )
        results = [
            ClassifyResult(label=qid, score=scores[qid])
            for qid in questions
            if qid in scores
        ]
        if not results:
            raise ValueError("model returned no usable scores")
        return resolved.version, results

    if policies is not None:
        # Only a batch-capable format scores many policies in one pass; fanning out N
        # calls on any other format is the same cost, so refuse rather than hide it.
        raise ValueError(
            f"model '{mf.name}': batch `policies` requires a batch-capable "
            "format (systemone)"
        )

    if mf.format == "classifier":
        raw = await provider.run_classifier(
            mf, text=text, media_url=media_url, api_key=api_key, binding=binding
        )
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
            label = mf.labels[0] if mf.labels else "verdict"
            score = await provider.run_policy_sidecar(
                mf, text=text, policy=effective_policy, api_key=api_key, binding=binding
            )
            return resolved.version, [ClassifyResult(label=label, score=score)]
        messages = build_prompt(mf, text=text, policy=effective_policy, media_url=media_url)
        if mf.parser.type == "logprob_yesno":
            top_logprobs = await provider.run_chat_top_logprobs(
                mf, messages, api_key=api_key, binding=binding
            )
            label = mf.labels[0] if mf.labels else "verdict"
            scores = {label: score_from_yesno_logprobs(top_logprobs)}
        else:
            content = await provider.run_chat(mf, messages, api_key=api_key, binding=binding)
            scores = _apply_chat_parser(mf, content)
        results = [ClassifyResult(label=lbl, score=score) for lbl, score in scores.items()]

    if not results:
        raise ValueError("model returned no usable labels")
    return resolved.version, results
