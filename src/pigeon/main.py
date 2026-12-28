from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api import build_router
from .auth import make_auth
from .credentials import CredentialCipher
from .providers.base import ProviderClient
from .providers.inference_calls import InferenceCalls
from .providers.mock import MockProvider
from .registry import Registry
from .settings import Settings
from .store import create_store


def _make_provider(settings: Settings) -> ProviderClient:
    if settings.provider not in {"live", "local"}:
        return MockProvider()
    calls = InferenceCalls(
        settings.inference_timeout_s,
        settings.inference_max_retries,
        settings.inference_max_concurrency,
    )
    if settings.provider == "live":
        from .providers.litellm_provider import LiteLLMProvider

        return LiteLLMProvider(media_max_bytes=settings.media_max_bytes, calls=calls)
    from .providers.transformers_provider import TransformersProvider

    return TransformersProvider(media_max_bytes=settings.media_max_bytes, calls=calls)


# Applied only to the admin UI document; /docs loads Swagger assets from a CDN.
# style-src needs 'unsafe-inline' because the toast library injects a <style> tag.
_UI_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self' data:; connect-src 'self'; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


def _resolve_ui_dist() -> Optional[Path]:
    env_dir = os.environ.get("PIGEON_UI_DIST_DIR")
    candidates = [
        Path(env_dir) if env_dir else None,
        Path.cwd() / "ui" / "dist",
        Path(__file__).resolve().parents[2] / "ui" / "dist",
    ]
    for candidate in candidates:
        if candidate is not None and (candidate / "index.html").is_file():
            return candidate.resolve()
    return None


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings.from_env()
    store = create_store(
        backend=settings.db_backend,
        db_path=settings.db_path,
        database_url=settings.database_url,
        seed_dir=settings.modelspecs_dir,
        seed=True,
        pool_min=settings.db_pool_min,
        pool_max=settings.db_pool_max,
        pool_timeout=settings.db_pool_timeout,
    )
    registry = Registry(store)
    provider = _make_provider(settings)
    if not store.list_api_tokens() and settings.bootstrap_tokens:
        store.seed_tokens_from_map(settings.bootstrap_tokens, settings.token_pepper)
    if settings.seed_modelspecs:
        for org in store.list_orgs():
            store.seed_from_directory(settings.modelspecs_dir, org["id"])
    get_auth = make_auth(settings, store)
    credential_cipher = (
        CredentialCipher(settings.credential_key) if settings.credential_key else None
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            store.close()

    app = FastAPI(title="Pigeon", version="0.1.0", lifespan=lifespan)

    @app.middleware("http")
    async def _security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    app.include_router(
        build_router(
            registry,
            provider,
            get_auth,
            settings.token_pepper,
            credential_cipher=credential_cipher,
            master_token=settings.master_token,
            secure_cookies=settings.environment == "production",
        )
    )

    ui_dist = _resolve_ui_dist()
    if ui_dist is not None:
        assets_dir = ui_dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="ui-assets")

        index_html = ui_dist / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path.startswith("v1/") or full_path == "v1":
                raise HTTPException(status_code=404, detail="Not Found")
            return FileResponse(
                index_html, headers={"Content-Security-Policy": _UI_CSP}
            )

    return app
