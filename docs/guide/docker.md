# Docker

Pigeon ships a Docker Compose setup for the development service (mock provider). The host port defaults to **`127.0.0.1:8900`** (not all interfaces).

```bash
cp .env.example .env   # if you have not already
docker compose up --build
```

Compose loads app settings from `.env`. It only overrides three values inside the container (`PIGEON_HOST=0.0.0.0`, the model-specs directory, and the SQLite path on the data volume), so a native-oriented `.env` still works. Change provider, tokens, pepper, and other settings in `.env`, not in `compose.yaml`.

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
