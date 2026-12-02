"""Unit tests for the multimodal image fetcher: redirect, size, and decode
hardening. Uses httpx.MockTransport so no network is involved."""
from __future__ import annotations

import io

import httpx
import pytest

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

from pigeon.providers import transformers_provider  # noqa: E402
from pigeon.providers.transformers_provider import _fetch_image  # noqa: E402


def _png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), color=(200, 10, 10)).save(buf, format="PNG")
    return buf.getvalue()


def _transport(handler) -> httpx.AsyncBaseTransport:
    return httpx.MockTransport(handler)


async def test_fetch_image_happy_path():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=_png_bytes(), headers={"content-type": "image/png"}
        )

    image = await _fetch_image("https://cdn.test/a.png", transport=_transport(handler))
    assert image.size == (4, 4)


async def test_fetch_image_rejects_redirect():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://169.254.169.254/x"})

    with pytest.raises(ValueError, match="redirect"):
        await _fetch_image("https://cdn.test/a.png", transport=_transport(handler))


async def test_fetch_image_rejects_oversize_body(monkeypatch):
    monkeypatch.setattr(transformers_provider, "_MEDIA_MAX_BYTES", 1024)

    def handler(request: httpx.Request) -> httpx.Response:
        # No content-length; the streamed-size check must catch it.
        return httpx.Response(
            200, content=b"x" * 4096, headers={"content-type": "image/png"}
        )

    with pytest.raises(ValueError, match="exceeds"):
        await _fetch_image("https://cdn.test/a.png", transport=_transport(handler))


async def test_fetch_image_rejects_declared_oversize(monkeypatch):
    monkeypatch.setattr(transformers_provider, "_MEDIA_MAX_BYTES", 1024)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"x",
            headers={"content-type": "image/png", "content-length": "999999"},
        )

    with pytest.raises(ValueError, match="exceeds"):
        await _fetch_image("https://cdn.test/a.png", transport=_transport(handler))


async def test_fetch_image_rejects_non_image_content_type():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=b"<html></html>", headers={"content-type": "text/html"}
        )

    with pytest.raises(ValueError, match="not an image"):
        await _fetch_image("https://cdn.test/a.png", transport=_transport(handler))


async def test_fetch_image_rejects_undecodable_bytes():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=b"not a real png", headers={"content-type": "image/png"}
        )

    with pytest.raises(ValueError, match="not a decodable image"):
        await _fetch_image("https://cdn.test/a.png", transport=_transport(handler))


async def test_fetch_image_http_error_is_value_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    with pytest.raises(ValueError, match="could not fetch image"):
        await _fetch_image("https://cdn.test/a.png", transport=_transport(handler))


async def test_fetch_image_rejects_decompression_bomb(monkeypatch):
    # A small compressed payload that decodes to more pixels than the budget must be
    # rejected: Pillow's bomb warning is promoted to an error inside _fetch_image.
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 64)

    def handler(request: httpx.Request) -> httpx.Response:
        # 100x100 solid image compresses tiny but decodes to 10_000 pixels.
        buf = io.BytesIO()
        Image.new("RGB", (100, 100), color=(0, 0, 0)).save(buf, format="PNG")
        return httpx.Response(
            200, content=buf.getvalue(), headers={"content-type": "image/png"}
        )

    with pytest.raises(ValueError, match="not a decodable image"):
        await _fetch_image("https://cdn.test/a.png", transport=_transport(handler))


async def test_fetch_image_truncated_image_is_value_error():
    # A valid JPEG header followed by a cut-off body raises OSError during decode;
    # _fetch_image must translate that to a 422-mapped ValueError, not a 500.
    full = io.BytesIO()
    Image.new("RGB", (64, 64), color=(10, 200, 10)).save(full, format="JPEG")
    truncated = full.getvalue()[: len(full.getvalue()) // 2]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=truncated, headers={"content-type": "image/jpeg"}
        )

    with pytest.raises(ValueError, match="not a decodable image"):
        await _fetch_image("https://cdn.test/a.jpg", transport=_transport(handler))
