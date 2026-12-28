from __future__ import annotations

import io
import warnings
from typing import Any, Optional

import httpx

from ..inference_config import InferenceBinding
from ..modelspecs import ModelSpec
from .inference_calls import InferenceCalls
from .sidecar import score_policy_via_sidecar

_MEDIA_MAX_BYTES = 10_000_000
_MEDIA_TIMEOUT_S = 30.0

"""In-process provider: loads a policy-adaptive classifier (Shieldstral) locally via
transformers on MPS/CUDA/CPU and scores in a single forward pass. Mirrors the reference
loader in ROOST/vibecheck/eval/models/shieldstral.py: the continuous score is the softmax
over the max single-token yes/no logits at the final position. No text is generated.

Requires the optional `local` extra (torch, transformers>=5.0). Models load lazily and are
cached per model id; a single local model instance is the bottleneck, so calls run
sequentially in practice."""


def _single_token_yesno_ids(tok) -> tuple[list[int], list[int]]:
    ids: dict[str, set[int]] = {"yes": set(), "no": set()}
    for word in ("yes", "no"):
        for variant in (word, word.capitalize(), word.upper()):
            for prefix in ("", " "):
                enc = tok.encode(prefix + variant, add_special_tokens=False)
                if len(enc) == 1:
                    ids[word].add(enc[0])
    if not ids["yes"] or not ids["no"]:
        raise ValueError("tokenizer has no single-token yes/no variants")
    return sorted(ids["yes"]), sorted(ids["no"])


def _extract_image_url(messages: list[dict]) -> Optional[str]:
    """Return the first image_url carried in an OpenAI-style content-part message, if any."""
    for message in messages:
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for part in content:
            if isinstance(part, dict) and part.get("type") == "image_url":
                url = (part.get("image_url") or {}).get("url")
                if url:
                    return url
    return None


def _to_processor_messages(messages: list[dict]) -> list[dict]:
    """Normalize messages to the content-part form AutoProcessor expects: str content
    becomes a single text part, and image_url parts become bare {"type": "image"} markers
    (the actual image is passed to the processor via `images=[...]`)."""
    out: list[dict] = []
    for message in messages:
        content = message["content"]
        if isinstance(content, str):
            parts: list[dict] = [{"type": "text", "text": content}]
        else:
            parts = []
            for part in content:
                if part.get("type") == "image_url":
                    parts.append({"type": "image"})
                else:
                    parts.append({"type": "text", "text": part.get("text", "")})
        out.append({"role": message["role"], "content": parts})
    return out


async def _fetch_image(
    url: str,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    max_bytes: Optional[int] = None,
) -> Any:
    """Download and decode an image for the multimodal path.

    The URL was validated by validate_media_url(); redirects are not followed
    so a redirect cannot route the fetch to a host that validation rejected.
    The body is streamed and aborted at max_bytes (defaulting to the module cap).
    Decoding is also bounded by a pixel budget so a small compressed payload
    cannot expand into an oversized bitmap. All fetch/decode failures raise
    ValueError, which /v1/classify maps to a 422.
    """
    from PIL import Image, UnidentifiedImageError

    cap = max_bytes if max_bytes is not None else _MEDIA_MAX_BYTES
    buf = io.BytesIO()
    try:
        async with httpx.AsyncClient(
            timeout=_MEDIA_TIMEOUT_S, follow_redirects=False, transport=transport
        ) as client:
            async with client.stream("GET", url) as resp:
                if resp.is_redirect:
                    raise ValueError("image URL redirected; redirects are not followed")
                resp.raise_for_status()
                content_type = (
                    resp.headers.get("content-type", "").split(";")[0].strip().lower()
                )
                if content_type and not content_type.startswith("image/"):
                    raise ValueError(f"media URL returned '{content_type}', not an image")
                declared = resp.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > cap:
                    raise ValueError(f"image exceeds {cap} bytes")
                received = 0
                async for chunk in resp.aiter_bytes():
                    received += len(chunk)
                    if received > cap:
                        raise ValueError(f"image exceeds {cap} bytes")
                    buf.write(chunk)
    except httpx.HTTPError as exc:
        raise ValueError(f"could not fetch image: {exc.__class__.__name__}") from exc
    buf.seek(0)
    try:
        # The byte cap bounds compressed size, not decoded pixels; promote Pillow's
        # decompression-bomb warning to an error so a small payload cannot expand
        # into an oversized bitmap. OSError covers truncated/corrupt decodes.
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            return Image.open(buf).convert("RGB")
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
    ) as exc:
        raise ValueError("media is not a decodable image") from exc


class TransformersProvider:
    def __init__(
        self,
        media_max_bytes: int = _MEDIA_MAX_BYTES,
        sidecar_transport: Optional[httpx.AsyncBaseTransport] = None,
        calls: InferenceCalls | None = None,
    ) -> None:
        # model id -> (processor, tokenizer, model, device, yes_ids, no_ids)
        self._loaded: dict[str, tuple] = {}
        self._media_max_bytes = media_max_bytes
        # Only used to inject a MockTransport in tests; None uses the real network.
        self._sidecar_transport = sidecar_transport
        self._calls = calls if calls is not None else InferenceCalls()

    def _load(self, model_id: str) -> tuple:
        cached = self._loaded.get(model_id)
        if cached is not None:
            return cached

        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        if torch.backends.mps.is_available():
            device = "mps"
        elif torch.cuda.is_available():
            device = "cuda"
        else:
            device = "cpu"

        # AutoProcessor bundles the tokenizer plus the Pixtral image processor, so the same
        # cached entry serves both the text and the image path.
        processor = AutoProcessor.from_pretrained(model_id)
        tokenizer = processor.tokenizer
        model = (
            AutoModelForImageTextToText.from_pretrained(model_id, dtype=torch.bfloat16)
            .to(device)
            .eval()
        )
        yes_ids, no_ids = _single_token_yesno_ids(tokenizer)
        entry = (processor, tokenizer, model, device, yes_ids, no_ids)
        self._loaded[model_id] = entry
        return entry

    async def run_chat_top_logprobs(
        self, mf: ModelSpec, messages: list[dict], *, api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> list[tuple[str, float]]:
        import torch

        processor, tokenizer, model, device, yes_ids, no_ids = self._load(mf.model.id)

        image_url = _extract_image_url(messages)
        if image_url is not None:
            # Multimodal path: feed the image through the Pixtral encoder alongside the
            # <Instruct>/<Query> text, same single-forward-pass yes/no scoring as text.
            image = await _fetch_image(image_url, max_bytes=self._media_max_bytes)
            prompt = processor.apply_chat_template(
                _to_processor_messages(messages), add_generation_prompt=True
            )
            inputs = processor(text=prompt, images=[image], return_tensors="pt").to(device)
            with torch.inference_mode():
                logits = model(**inputs).logits[0, -1].float()
        else:
            enc = tokenizer.apply_chat_template(
                messages, add_generation_prompt=True, return_tensors="pt"
            )
            input_ids = (enc["input_ids"] if not torch.is_tensor(enc) else enc).to(device)
            with torch.inference_mode():
                logits = model(input_ids=input_ids).logits[0, -1].float()

        z_yes = max(logits[j].item() for j in yes_ids)
        z_no = max(logits[j].item() for j in no_ids)
        # score_from_yesno_logprobs applies softmax over these two values.
        return [("yes", z_yes), ("no", z_no)]

    async def run_chat(
        self, mf: ModelSpec, messages: list[dict], *, api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> str:
        raise NotImplementedError(
            "TransformersProvider is scored via first-token logprobs; use parser "
            "type 'logprob_yesno'."
        )

    async def run_classifier(
        self,
        mf: ModelSpec,
        *,
        text: Optional[str],
        media_url: Optional[str],
        api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> Any:
        raise NotImplementedError(
            "TransformersProvider does not serve HF classifier endpoints."
        )

    async def run_policy_sidecar(
        self,
        mf: ModelSpec,
        *,
        text: Optional[str],
        policy: Optional[str],
        api_key: Optional[str] = None,
        binding: InferenceBinding | None = None,
    ) -> float:
        # Shares the live provider's sidecar helper so one local Pigeon can serve both
        # in-process Shieldstral (images) and a serving=sidecar text model at once.
        return await score_policy_via_sidecar(
            mf,
            text=text,
            policy=policy,
            calls=self._calls,
            binding=binding,
            transport=self._sidecar_transport,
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
        raise NotImplementedError(
            "TransformersProvider does not call remote System One endpoints; use the live provider."
        )
