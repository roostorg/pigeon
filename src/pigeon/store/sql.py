"""Unified SQLAlchemy Core store supporting SQLite and PostgreSQL."""

from __future__ import annotations

import json
import math
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from sqlalchemy import (
    URL,
    Engine,
    and_,
    create_engine,
    delete,
    func,
    inspect,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError

from ..inference_config import InferenceConfig
from ..modelspecs import ModelSpec, load_modelspecs
from ..tokens import normalize_scopes, parse_stored_scopes
from .errors import DuplicateError
from .migrations import current_revisions, run_migrations
from .schema import (
    api_tokens,
    modelspec_versions,
    org_credentials,
    org_model_bindings,
    orgs,
    policies,
    ui_sessions,
)

_POLICY_VERSION_RETRIES = 8
# Bounds last_used_at writes to one per token per interval instead of one per request.
_TOKEN_TOUCH_INTERVAL_S = 60.0
DEFAULT_POOL_MIN = 1
DEFAULT_POOL_MAX = 10
DEFAULT_POOL_TIMEOUT = 30.0


def normalize_database_url(url: str) -> str:
    """Normalize libpq/Heroku-style Postgres URLs to SQLAlchemy's psycopg3 dialect."""
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


class SqlStore:
    """SQLAlchemy Core implementation of StoreProtocol for SQLite and PostgreSQL."""

    def __init__(
        self,
        engine: Engine,
        *,
        seed_dir: Optional[Path] = None,
        seed: bool = True,
    ) -> None:
        self._engine = engine
        self._dialect = engine.dialect.name
        self._seed_dir = seed_dir
        self._seed = seed
        self._lock = threading.Lock()
        try:
            run_migrations(self._engine)
        except Exception:
            self._engine.dispose()
            raise

    @property
    def engine(self) -> Engine:
        return self._engine

    def close(self) -> None:
        self._engine.dispose()

    def current_revisions(self) -> list[str]:
        return current_revisions(self._engine)

    def _dialect_insert(self, table):
        if self._dialect == "postgresql":
            return pg_insert(table)
        return sqlite_insert(table)

    def _materialize_global_stash_for_org(self, org_id: str) -> None:
        if self._dialect != "sqlite":
            return
        with self._engine.connect() as conn:
            if "modelspec_versions_global_stash" not in inspect(conn).get_table_names():
                return
            rows = (
                conn.execute(
                    text(
                        "SELECT * FROM modelspec_versions_global_stash "
                        "ORDER BY created_at"
                    )
                )
                .mappings()
                .all()
            )
        if not rows:
            return
        with self._engine.begin() as conn:
            for row in rows:
                spec = ModelSpec.model_validate(json.loads(row["spec_json"]))
                stmt = (
                    self._dialect_insert(modelspec_versions)
                    .values(
                        org_id=org_id,
                        name=spec.name,
                        version=spec.version,
                        spec_json=spec.model_dump_json(),
                        source=row["source"],
                        created_at=row["created_at"],
                    )
                    .on_conflict_do_nothing(
                        index_elements=["org_id", "name", "version"]
                    )
                )
                conn.execute(stmt)

    def create_org(self, org_id: str, display_name: str) -> dict:
        row = {"id": org_id, "display_name": display_name, "created_at": time.time()}
        try:
            with self._engine.begin() as conn:
                conn.execute(orgs.insert().values(**row))
        except IntegrityError as exc:
            raise DuplicateError(f"organization '{org_id}' already exists") from exc
        self.ensure_org_catalog(org_id)
        return row

    def list_orgs(self) -> list[dict]:
        stmt = select(orgs).order_by(orgs.c.id)
        with self._engine.connect() as conn:
            return [dict(r) for r in conn.execute(stmt).mappings().all()]

    def get_org(self, org_id: str) -> Optional[dict]:
        stmt = select(orgs).where(orgs.c.id == org_id)
        with self._engine.connect() as conn:
            row = conn.execute(stmt).mappings().first()
        return dict(row) if row else None

    @staticmethod
    def _token_dict(row) -> dict:
        data = dict(row)
        data["scopes"] = parse_stored_scopes(data.get("scopes"))
        return data

    def create_api_token(
        self,
        org_id: str,
        name: str,
        token_hash: str,
        *,
        scopes: Optional[list[str]] = None,
        description: Optional[str] = None,
        expires_at: Optional[float] = None,
    ) -> dict:
        normalized_scopes = normalize_scopes(scopes)
        row = {
            "id": str(uuid.uuid4()),
            "org_id": org_id,
            "name": name,
            "token_hash": token_hash,
            "scopes": json.dumps(normalized_scopes),
            "description": description,
            "created_at": time.time(),
            "expires_at": expires_at,
            "last_used_at": None,
            "revoked_at": None,
        }
        try:
            with self._engine.begin() as conn:
                conn.execute(api_tokens.insert().values(**row))
        except IntegrityError as exc:
            raise DuplicateError("token could not be created") from exc
        result = dict(row)
        result["scopes"] = normalized_scopes
        return result

    def list_api_tokens(self, org_id: Optional[str] = None) -> list[dict]:
        stmt = select(
            api_tokens.c.id,
            api_tokens.c.org_id,
            api_tokens.c.name,
            api_tokens.c.scopes,
            api_tokens.c.description,
            api_tokens.c.created_at,
            api_tokens.c.expires_at,
            api_tokens.c.last_used_at,
            api_tokens.c.revoked_at,
        ).order_by(api_tokens.c.created_at, api_tokens.c.id)
        if org_id is not None:
            stmt = stmt.where(api_tokens.c.org_id == org_id)
        with self._engine.connect() as conn:
            return [
                self._token_dict(r) for r in conn.execute(stmt).mappings().all()
            ]

    def revoke_api_token(self, org_id: str, token_id: str) -> bool:
        stmt = (
            update(api_tokens)
            .where(
                and_(
                    api_tokens.c.id == token_id,
                    api_tokens.c.org_id == org_id,
                    api_tokens.c.revoked_at.is_(None),
                )
            )
            .values(revoked_at=time.time())
        )
        with self._engine.begin() as conn:
            result = conn.execute(stmt)
            return result.rowcount > 0

    def resolve_api_token(self, token_hash: str) -> Optional[dict]:
        now = time.time()
        stmt = select(api_tokens).where(
            and_(
                api_tokens.c.token_hash == token_hash,
                api_tokens.c.revoked_at.is_(None),
                or_(
                    api_tokens.c.expires_at.is_(None),
                    api_tokens.c.expires_at > now,
                ),
            )
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).mappings().first()
        return self._token_dict(row) if row else None

    def touch_api_token(self, token_id: str) -> None:
        now = time.time()
        stmt = (
            update(api_tokens)
            .where(
                and_(
                    api_tokens.c.id == token_id,
                    or_(
                        api_tokens.c.last_used_at.is_(None),
                        api_tokens.c.last_used_at < now - _TOKEN_TOUCH_INTERVAL_S,
                    ),
                )
            )
            .values(last_used_at=now)
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)

    def upsert_credential(
        self,
        org_id: str,
        name: str,
        ciphertext: str,
        *,
        description: Optional[str] = None,
    ) -> dict:
        now = time.time()
        insert_stmt = self._dialect_insert(org_credentials).values(
            org_id=org_id,
            name=name,
            ciphertext=ciphertext,
            description=description,
            created_at=now,
            updated_at=now,
        )
        upsert_stmt = insert_stmt.on_conflict_do_update(
            index_elements=["org_id", "name"],
            set_={
                "ciphertext": insert_stmt.excluded.ciphertext,
                "description": insert_stmt.excluded.description,
                "updated_at": now,
            },
        ).returning(
            org_credentials.c.org_id,
            org_credentials.c.name,
            org_credentials.c.description,
            org_credentials.c.created_at,
            org_credentials.c.updated_at,
        )
        with self._engine.begin() as conn:
            row = conn.execute(upsert_stmt).mappings().one()
        return dict(row)

    def list_credentials(self, org_id: str) -> list[dict]:
        stmt = (
            select(
                org_credentials.c.org_id,
                org_credentials.c.name,
                org_credentials.c.description,
                org_credentials.c.created_at,
                org_credentials.c.updated_at,
            )
            .where(org_credentials.c.org_id == org_id)
            .order_by(org_credentials.c.name)
        )
        with self._engine.connect() as conn:
            return [dict(r) for r in conn.execute(stmt).mappings().all()]

    def get_credential_ciphertext(self, org_id: str, name: str) -> Optional[str]:
        stmt = select(org_credentials.c.ciphertext).where(
            and_(
                org_credentials.c.org_id == org_id,
                org_credentials.c.name == name,
            )
        )
        with self._engine.connect() as conn:
            return conn.execute(stmt).scalar_one_or_none()

    def delete_credential(self, org_id: str, name: str) -> bool:
        stmt = delete(org_credentials).where(
            and_(
                org_credentials.c.org_id == org_id,
                org_credentials.c.name == name,
            )
        )
        with self._engine.begin() as conn:
            result = conn.execute(stmt)
            return result.rowcount > 0

    def create_ui_session(
        self,
        session_hash: str,
        *,
        kind: str,
        org_id: Optional[str] = None,
        token_id: Optional[str] = None,
        expires_at: float,
    ) -> dict:
        now = time.time()
        row = {
            "session_hash": session_hash,
            "kind": kind,
            "org_id": org_id,
            "token_id": token_id,
            "created_at": now,
            "expires_at": expires_at,
        }
        with self._engine.begin() as conn:
            # Prune expired sessions opportunistically.
            conn.execute(delete(ui_sessions).where(ui_sessions.c.expires_at <= now))
            conn.execute(ui_sessions.insert().values(**row))
        return row

    def resolve_ui_session(self, session_hash: str) -> Optional[dict]:
        now = time.time()
        stmt = select(ui_sessions).where(
            and_(
                ui_sessions.c.session_hash == session_hash,
                ui_sessions.c.expires_at > now,
            )
        )
        with self._engine.connect() as conn:
            sess = conn.execute(stmt).mappings().first()
            if sess is None:
                return None
            data = dict(sess)
            if data["kind"] == "master":
                data["scopes"] = []
                return data
            if not data.get("token_id"):
                return None
            tok_stmt = select(api_tokens).where(
                and_(
                    api_tokens.c.id == data["token_id"],
                    api_tokens.c.org_id == data["org_id"],
                    api_tokens.c.revoked_at.is_(None),
                    or_(
                        api_tokens.c.expires_at.is_(None),
                        api_tokens.c.expires_at > now,
                    ),
                )
            )
            tok = conn.execute(tok_stmt).mappings().first()
            if tok is None:
                return None
            data["scopes"] = parse_stored_scopes(tok["scopes"])
            data["token_expires_at"] = tok["expires_at"]
            return data

    def set_ui_session_org(self, session_hash: str, org_id: Optional[str]) -> bool:
        stmt = (
            update(ui_sessions)
            .where(
                and_(
                    ui_sessions.c.session_hash == session_hash,
                    ui_sessions.c.kind == "master",
                )
            )
            .values(org_id=org_id)
        )
        with self._engine.begin() as conn:
            result = conn.execute(stmt)
            return result.rowcount > 0

    def delete_ui_session(self, session_hash: str) -> bool:
        stmt = delete(ui_sessions).where(ui_sessions.c.session_hash == session_hash)
        with self._engine.begin() as conn:
            result = conn.execute(stmt)
            return result.rowcount > 0

    def seed_tokens_from_map(self, tokens: dict[str, str], pepper: str = "") -> int:
        from ..tokens import hash_token

        count = 0
        for secret, org_id in tokens.items():
            org_stmt = (
                self._dialect_insert(orgs)
                .values(id=org_id, display_name=org_id, created_at=time.time())
                .on_conflict_do_nothing(index_elements=["id"])
            )
            with self._engine.begin() as conn:
                conn.execute(org_stmt)
            self.ensure_org_catalog(org_id)

            token_hash = hash_token(secret, pepper)
            token_stmt = (
                self._dialect_insert(api_tokens)
                .values(
                    id=str(uuid.uuid4()),
                    org_id=org_id,
                    name="bootstrap",
                    token_hash=token_hash,
                    created_at=time.time(),
                    revoked_at=None,
                )
                .on_conflict_do_nothing(index_elements=["token_hash"])
                .returning(api_tokens.c.id)
            )
            with self._engine.begin() as conn:
                if conn.execute(token_stmt).first() is not None:
                    count += 1
        return count

    def latest_policies(self, org_id: str) -> list[dict]:
        latest_subq = (
            select(
                policies.c.name.label("name"),
                func.max(policies.c.version).label("v"),
            )
            .where(policies.c.org_id == org_id)
            .group_by(policies.c.name)
            .subquery()
        )
        stmt = (
            select(policies)
            .join(
                latest_subq,
                and_(
                    policies.c.name == latest_subq.c.name,
                    policies.c.version == latest_subq.c.v,
                ),
            )
            .where(policies.c.org_id == org_id)
            .order_by(policies.c.name)
        )
        with self._engine.connect() as conn:
            return [dict(r) for r in conn.execute(stmt).mappings().all()]

    def get_policy(
        self, org_id: str, name: str, version: Optional[int] = None
    ) -> Optional[dict]:
        stmt = select(policies).where(
            and_(policies.c.org_id == org_id, policies.c.name == name)
        )
        if version is None:
            stmt = stmt.order_by(policies.c.version.desc()).limit(1)
        else:
            stmt = stmt.where(policies.c.version == version)
        with self._engine.connect() as conn:
            row = conn.execute(stmt).mappings().first()
        return dict(row) if row else None

    def ensure_org_catalog(self, org_id: str) -> None:
        self._materialize_global_stash_for_org(org_id)
        if self.modelspec_versions(org_id):
            return
        if not self._seed or self._seed_dir is None:
            return
        self.seed_from_directory(self._seed_dir, org_id)

    def seed_from_directory(self, directory: Path, org_id: str) -> int:
        count = 0
        for spec in load_modelspecs(directory).values():
            if self.register_modelspec(
                org_id, spec, source="yaml", ignore_duplicate=True
            ):
                count += 1
        return count

    def register_modelspec(
        self,
        org_id: str,
        spec: ModelSpec,
        source: str = "api",
        ignore_duplicate: bool = False,
    ) -> bool:
        values = {
            "org_id": org_id,
            "name": spec.name,
            "version": spec.version,
            "spec_json": spec.model_dump_json(),
            "source": source,
            "created_at": time.time(),
        }
        if ignore_duplicate:
            stmt = (
                self._dialect_insert(modelspec_versions)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["org_id", "name", "version"])
                .returning(modelspec_versions.c.version)
            )
            with self._engine.begin() as conn:
                return conn.execute(stmt).first() is not None
        try:
            with self._engine.begin() as conn:
                conn.execute(modelspec_versions.insert().values(**values))
        except IntegrityError as exc:
            raise DuplicateError(
                f"model spec '{spec.name}@{spec.version}' already exists"
            ) from exc
        return True

    def modelspec_versions(
        self, org_id: str, name: Optional[str] = None
    ) -> list[dict]:
        stmt = select(modelspec_versions).where(modelspec_versions.c.org_id == org_id)
        if name is None:
            stmt = stmt.order_by(
                modelspec_versions.c.name, modelspec_versions.c.created_at
            )
        else:
            stmt = stmt.where(modelspec_versions.c.name == name).order_by(
                modelspec_versions.c.created_at
            )
        with self._engine.connect() as conn:
            return [dict(r) for r in conn.execute(stmt).mappings().all()]

    def get_modelspec(
        self, org_id: str, name: str, version: Optional[str] = None
    ) -> Optional[ModelSpec]:
        stmt = select(modelspec_versions.c.spec_json).where(
            and_(
                modelspec_versions.c.org_id == org_id,
                modelspec_versions.c.name == name,
            )
        )
        if version is None:
            stmt = stmt.order_by(modelspec_versions.c.created_at.desc()).limit(1)
        else:
            stmt = stmt.where(modelspec_versions.c.version == version)
        with self._engine.connect() as conn:
            row = conn.execute(stmt).mappings().first()
        if row is None:
            return None
        return ModelSpec.model_validate(json.loads(row["spec_json"]))

    def enable(
        self,
        org_id: str,
        modelspec: str,
        version: Optional[str] = None,
        endpoint: Optional[str] = None,
        credential_ref: Optional[str] = None,
        *,
        call_config: InferenceConfig | None = None,
    ) -> None:
        self.ensure_org_catalog(org_id)
        spec = self.get_modelspec(org_id, modelspec, version)
        if spec is None:
            raise KeyError(f"unknown model spec '{modelspec}@{version}'")
        serialized_config = call_config.model_dump(exclude_none=True) if call_config else None
        insert_stmt = self._dialect_insert(org_model_bindings).values(
            org_id=org_id,
            model_name=modelspec,
            spec_version=spec.version,
            endpoint=endpoint,
            credential_ref=credential_ref,
            call_config=serialized_config or None,
            enabled=True,
        )
        updates = {
            "spec_version": insert_stmt.excluded.spec_version,
            "endpoint": insert_stmt.excluded.endpoint,
            "credential_ref": insert_stmt.excluded.credential_ref,
            "enabled": True,
        }
        # Older clients that repin a version do not send this object.
        if call_config is not None:
            updates["call_config"] = insert_stmt.excluded.call_config
        upsert_stmt = insert_stmt.on_conflict_do_update(
            index_elements=["org_id", "model_name"],
            set_=updates,
        )
        with self._engine.begin() as conn:
            conn.execute(upsert_stmt)

    @staticmethod
    def _binding_dict(row) -> dict:
        data = dict(row)
        data["enabled"] = bool(data["enabled"])
        return data

    def enabled_bindings(self, org_id: str) -> list[dict]:
        stmt = (
            select(org_model_bindings)
            .where(
                and_(
                    org_model_bindings.c.org_id == org_id,
                    org_model_bindings.c.enabled.is_(True),
                )
            )
            .order_by(org_model_bindings.c.model_name)
        )
        with self._engine.connect() as conn:
            return [self._binding_dict(r) for r in conn.execute(stmt).mappings().all()]

    def get_binding(self, org_id: str, name: str) -> Optional[dict]:
        stmt = select(org_model_bindings).where(
            and_(
                org_model_bindings.c.org_id == org_id,
                org_model_bindings.c.model_name == name,
                org_model_bindings.c.enabled.is_(True),
            )
        )
        with self._engine.connect() as conn:
            row = conn.execute(stmt).mappings().first()
        return self._binding_dict(row) if row else None

    def update_binding_call_config(
        self, org_id: str, name: str, call_config: InferenceConfig
    ) -> bool:
        stmt = (
            update(org_model_bindings)
            .where(
                org_model_bindings.c.org_id == org_id,
                org_model_bindings.c.model_name == name,
                org_model_bindings.c.enabled.is_(True),
            )
            .values(call_config=call_config.model_dump(exclude_none=True) or None)
        )
        with self._engine.begin() as conn:
            return conn.execute(stmt).rowcount > 0

    def upsert_policy(
        self, org_id: str, name: str, base: str, policy_text: str, display: str
    ) -> int:
        self.ensure_org_catalog(org_id)
        base_spec = self.get_modelspec(org_id, base)
        if base_spec is None:
            raise KeyError(f"unknown model spec '{base}'")

        if self._dialect == "sqlite":
            with self._lock:
                with self._engine.begin() as conn:
                    return self._insert_next_policy_version(
                        conn,
                        org_id=org_id,
                        name=name,
                        base=base,
                        base_version=base_spec.version,
                        policy_text=policy_text,
                        display=display,
                    )

        last_exc: Optional[BaseException] = None
        for _ in range(_POLICY_VERSION_RETRIES):
            try:
                with self._engine.begin() as conn:
                    conn.execute(
                        text(
                            "SELECT pg_advisory_xact_lock("
                            "hashtext(:org_id), hashtext(:name))"
                        ),
                        {"org_id": org_id, "name": name},
                    )
                    return self._insert_next_policy_version(
                        conn,
                        org_id=org_id,
                        name=name,
                        base=base,
                        base_version=base_spec.version,
                        policy_text=policy_text,
                        display=display,
                    )
            except IntegrityError as exc:
                last_exc = exc
                continue
        raise DuplicateError(
            f"could not allocate policy version for '{name}'"
        ) from last_exc

    @staticmethod
    def _insert_next_policy_version(
        conn,
        *,
        org_id: str,
        name: str,
        base: str,
        base_version: str,
        policy_text: str,
        display: str,
    ) -> int:
        max_ver = conn.execute(
            select(func.coalesce(func.max(policies.c.version), 0)).where(
                and_(policies.c.org_id == org_id, policies.c.name == name)
            )
        ).scalar_one()
        version = int(max_ver) + 1
        conn.execute(
            policies.insert().values(
                org_id=org_id,
                name=name,
                version=version,
                base=base,
                base_version=base_version,
                policy_text=policy_text,
                display=display,
                created_at=time.time(),
            )
        )
        return version

    def delete_policies(self, org_id: str, name: str) -> None:
        stmt = delete(policies).where(
            and_(policies.c.org_id == org_id, policies.c.name == name)
        )
        with self._engine.begin() as conn:
            conn.execute(stmt)


class SqliteStore(SqlStore):
    """SQLite-backed SqlStore (default for local dev and single-node runs)."""

    def __init__(
        self,
        path: Path,
        seed_dir: Optional[Path] = None,
        seed: bool = True,
    ) -> None:
        engine = create_engine(
            URL.create("sqlite", database=str(path)),
            connect_args={"check_same_thread": False},
        )
        super().__init__(engine, seed_dir=seed_dir, seed=seed)


class PostgresStore(SqlStore):
    """PostgreSQL-backed SqlStore using SQLAlchemy's QueuePool and psycopg3."""

    def __init__(
        self,
        database_url: str,
        seed_dir: Optional[Path] = None,
        seed: bool = True,
        *,
        pool_min: int = DEFAULT_POOL_MIN,
        pool_max: int = DEFAULT_POOL_MAX,
        pool_timeout: float = DEFAULT_POOL_TIMEOUT,
    ) -> None:
        if pool_min < 1:
            raise ValueError("pool_min must be at least 1")
        if pool_max < pool_min:
            raise ValueError("pool_max must be >= pool_min")
        if pool_timeout <= 0 or math.isnan(pool_timeout) or math.isinf(pool_timeout):
            raise ValueError("pool_timeout must be a positive finite number")

        engine = create_engine(
            normalize_database_url(database_url),
            pool_size=pool_min,
            max_overflow=pool_max - pool_min,
            pool_timeout=pool_timeout,
            pool_pre_ping=True,
        )
        super().__init__(engine, seed_dir=seed_dir, seed=seed)
