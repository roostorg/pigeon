# Running Pigeon

Pigeon runs from source with [uv](https://docs.astral.sh/uv/). It serves on `http://127.0.0.1:8900` by default.

## Quickstart

```bash
uv sync --extra dev
uv run pytest                 # runs against the mock provider, no network

cp .env.example .env
uv run --env-file .env pigeon # serves on http://127.0.0.1:8900
```

Nothing loads `.env` automatically, so pass `--env-file` (or export the variables yourself). The example file sets `PIGEON_ENV=development`; without it, Pigeon runs in production mode and requires a master token and token pepper (see [Authentication & Organizations](authentication.md)).

## A first request

In development, `.env.example` seeds a `dev-token` for `dev-org`:

```bash
TOKEN="dev-token"

# Discover the signals this org can use
curl -s localhost:8900/v1/modelspecs -H "Authorization: Bearer $TOKEN"

# Classify against a fixed-label classifier
curl -s localhost:8900/v1/classify -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"model":"shieldgemma-2b","input":{"text":"you are worthless"}}'

# Author a policy -> custom model, then classify against it
curl -s localhost:8900/v1/policies -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"name":"my-harassment-policy","base":"cope-b-a4b","policyText":"Flag harassment.","display":"Harassment policy"}'
```

See the [API Reference](../api/) for every endpoint and its request/response shapes.

## Environment variables

Pigeon is configured entirely through environment variables. `.env.example` is the canonical list:

| Variable | Default | Purpose |
| --- | --- | --- |
| `PIGEON_ENV` | `production` | `development` or `production`. Production requires a master token and pepper. |
| `PIGEON_PROVIDER` | `mock` | Inference backend: `mock`, `live`, or `local`. See [Providers](providers.md). |
| `PIGEON_HOST` | `127.0.0.1` | Bind address. Containers should use `0.0.0.0`. |
| `PIGEON_PORT` | `8900` | Bind port. |
| `PIGEON_MODELSPECS_DIR` | `modelspecs` | Directory of model-spec YAML files. |
| `PIGEON_DB_BACKEND` | `sqlite` | Storage backend: `sqlite` or `postgres`. |
| `PIGEON_DB_PATH` | `pigeon.db` | SQLite file for per-org policies and model-spec enablement (`sqlite` backend). |
| `PIGEON_DATABASE_URL` | (none) | `postgres://` connection URL. Required when `PIGEON_DB_BACKEND=postgres`. |
| `PIGEON_DB_POOL_MIN` | `1` | Minimum Postgres pool connections. |
| `PIGEON_DB_POOL_MAX` | `10` | Maximum Postgres pool connections. |
| `PIGEON_DB_POOL_TIMEOUT` | `30.0` | Seconds to wait for a pooled connection. |
| `PIGEON_MASTER_TOKEN` | `dev-master-token` (dev) | Token for the admin org/token APIs. Keep it secret. |
| `PIGEON_TOKEN_PEPPER` | `dev-token-pepper` (dev) | Secret used when hashing bearer tokens. |
| `PIGEON_TOKENS` | `{"dev-token":"dev-org"}` (dev) | Optional bootstrap JSON map of bearer token → org id, imported into an empty database only. |
| `PIGEON_CREDENTIAL_KEY` | `dev-credential-key` (dev) | Secret that encrypts org upstream credentials at rest. Unset disables `/v1/credentials`; production requires 32+ characters. |
| `PIGEON_TOKENS_FILE` | (none) | Path to a JSON tokens file (for Docker secrets) instead of `PIGEON_TOKENS`. |
| `PIGEON_SEED_MODELSPECS` | (none) | Set to `1` to import any missing YAML spec versions into existing orgs on startup. |
| `PIGEON_MEDIA_MAX_BYTES` | `10000000` | Max bytes the `live` provider downloads from a classify `mediaUrl`. |
| `PIGEON_INFERENCE_TIMEOUT_S` | `30` | Remote inference deadline in seconds, including queueing, retries, and backoff (greater than 0, up to 120). |
| `PIGEON_INFERENCE_MAX_RETRIES` | `2` | Default extra attempts after eligible remote failures (0–3). |
| `PIGEON_INFERENCE_MAX_CONCURRENCY` | `16` | Worker-wide cap on simultaneous remote attempts (1–256); individual model bindings can set a lower cap. |

In production, generate secrets with:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Model spec registry and database

SQLite is the runtime source of truth for model specs, and the catalog is **per org**. YAML files in `PIGEON_MODELSPECS_DIR` are imported into an org the first time it needs a catalog (org create / bootstrap). Set `PIGEON_SEED_MODELSPECS=1` to import any missing YAML versions into each existing org later; existing `(org, name, version)` rows are immutable.

See [Model Specs](model-specs.md) for registering and enabling specs at runtime, and [Authentication & Organizations](authentication.md) for tokens and orgs.
