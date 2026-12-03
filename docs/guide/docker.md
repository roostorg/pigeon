# Docker

Pigeon ships a Docker Compose setup for the development service (mock provider). The host port defaults to **`127.0.0.1:8900`** (not all interfaces).

```bash
cp .env.example .env   # if you have not already
docker compose up --build
```

Compose loads app settings from `.env`. It only overrides three values inside the container (`PIGEON_HOST=0.0.0.0`, the model-specs directory, and the SQLite path on the data volume), so a native-oriented `.env` still works. Change provider, tokens, pepper, and other settings in `.env`, not in `compose.yaml`.

## Postgres profile

For a production-like setup, the `postgres` profile runs the same app image against Postgres 16:

```bash
docker compose --profile postgres up --build db app-pg
```

Name the services explicitly so the unprofiled SQLite `app` service does not also start. The `db` service publishes on loopback port `5433` by default (avoiding a local Postgres on `5432`), and `app-pg` builds its `PIGEON_DATABASE_URL` from the same `PIGEON_POSTGRES_USER` / `PIGEON_POSTGRES_PASSWORD` / `PIGEON_POSTGRES_DB` variables the `db` service uses; override all three together. See [Running Pigeon](running.md#environment-variables) for the `PIGEON_DB_*` settings.

## Publish address and port

The publish address and port are compose-level settings, not application environment variables:

```bash
PIGEON_PUBLISH_PORT=8901 docker compose up --build
```

## Container hardening

The compose setup:

- stores SQLite in the `pigeon-data` volume
- mounts `./modelspecs` read-only
- runs as non-root with a read-only root filesystem (`cap_drop: ALL`, `no-new-privileges`)
- listens on `0.0.0.0` *inside* the container

Native runs (outside the container) still use `PIGEON_HOST` from `.env` (default `127.0.0.1`).

## Secrets

For Docker secrets, set `PIGEON_TOKENS_FILE` to a mounted JSON file instead of inlining `PIGEON_TOKENS`. See [Authentication & Organizations](authentication.md).
