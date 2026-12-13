from __future__ import annotations

from pathlib import Path
from typing import Optional

from .errors import DuplicateError
from .protocol import StoreProtocol
from .sql import (
    DEFAULT_POOL_MAX,
    DEFAULT_POOL_MIN,
    DEFAULT_POOL_TIMEOUT,
    PostgresStore,
    SqliteStore,
)

# Back-compat alias used across the codebase and tests.
Store = SqliteStore

__all__ = [
    "DuplicateError",
    "PostgresStore",
    "SqliteStore",
    "Store",
    "StoreProtocol",
    "create_store",
]


def create_store(
    *,
    backend: str = "sqlite",
    db_path: Optional[Path] = None,
    database_url: Optional[str] = None,
    seed_dir: Optional[Path] = None,
    seed: bool = True,
    pool_min: int = DEFAULT_POOL_MIN,
    pool_max: int = DEFAULT_POOL_MAX,
    pool_timeout: float = DEFAULT_POOL_TIMEOUT,
) -> StoreProtocol:
    """Build the configured store implementation."""
    if backend == "sqlite":
        if db_path is None:
            raise ValueError("db_path is required when backend is sqlite")
        return SqliteStore(db_path, seed_dir=seed_dir, seed=seed)
    if backend == "postgres":
        if not database_url:
            raise ValueError("database_url is required when backend is postgres")
        return PostgresStore(
            database_url,
            seed_dir=seed_dir,
            seed=seed,
            pool_min=pool_min,
            pool_max=pool_max,
            pool_timeout=pool_timeout,
        )
    raise ValueError(f"unsupported store backend '{backend}'")
