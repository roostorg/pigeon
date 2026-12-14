<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/theme/images/logo.svg" />
  <source media="(prefers-color-scheme: light)" srcset="docs/theme/images/logo-light.svg" />
  <img alt="Pigeon" src="docs/theme/images/logo-light.svg" height="56" />
</picture>

Prototyping open-weight safety models as Coop signals and Osprey rule functions.
This repo is being used to prototype and plan; see [issues] and [discussions] for more!

## Get involved

> [!CAUTION]
> **Pigeon is a prototype!**
> It is not production-ready, and should not be considered usable or stable in any way.

Prototyping is happening under the [`prototype` branch](https://github.com/roostorg/pigeon/tree/prototype). To discuss and help plan what shape Pigeon will eventually take, join us in [#pigeon] in the ROOST Discord server, check the open [issues], or chime in on the [discussions]. We're excited to build this together with the open source community!

[issues]: https://github.com/roostorg/pigeon/issues
[discussions]: https://github.com/roostorg/pigeon/discussions
[#pigeon]: https://discord.gg/JkSpezAnp6

---

Pigeon aims to makes open-weight safety models usable inside [Coop](https://github.com/roostorg/coop)
and [Osprey](https://github.com/roostorg/osprey) with the same effort as adding a hosted API.
A model is described by a **model spec** (a small YAML recipe), not a per-model integration
package. Pigeon is a service: consumers call it over HTTP; it holds the model specs, the
provider credentials, and the response-parsing logic.

It also runs standalone, as a way to manage and send requests to open weights across any
inference provider, without Coop or Osprey.

### Coop integration package

The Coop plugin lives next to the service at
[`integrations/pigeon-coop`](./integrations/pigeon-coop)
and publishes as [`@roostorg/pigeon-coop`](https://www.npmjs.com/package/@roostorg/pigeon-coop)
when that directory changes (see `.github/workflows/publish-coop-integration.yaml`).
It targets `@roostorg/coop-types` `^3.0.0`.

> Status: prototype. The contracts and flows are working end to end against a mock provider;
> the eng team takes it forward from here (hardening, real inference, persistence, UI).

## What it does

- **Discover** (`GET /v1/modelspecs`): lists the signals an org can use. Fixed-label classifiers fan out to one label each; policy-bound BYOP custom models appear as a single verdict signal.
- **Models** (`GET /v1/models`): lists every available model spec in the org catalog (including BYOP bases), with `modelId` and optional `modelCardUrl` from each modelspec's `model_card_url` (an explicit docs/card link, not inferred from `model.id`).
- **Classify** (`POST /v1/classify`): input in, normalized `[{label, score}]` out. The caller never sees prompts, wire formats, or response paths. Accepts `text`, a `mediaUrl` image, or both; a model spec that declares `image` in `input_types` (e.g. Shieldstral) scores the image, while a text-only base returns 422 for `mediaUrl`.
- **Policy management** (`POST /v1/policies`): author a policy against a policy-steerable base (CoPE-B-A4B, Shieldstral, SEA-LION-Guard, gpt-oss-safeguard, …) to mint a versioned custom model. This is the "build a custom model from an open-weight base" path.

## Model kinds

| Kind | model spec | Signals | Policy |
| --- | --- | --- | --- |
| `classifier` | `format: classifier`, fixed `labels` | one per label | none |
| `byop` | `format: chat`, `policy_argument: true` | one per bound policy | pre-bound (Coop) or per-call (Osprey) |
| `completion` | `mode: completion` | not a Coop signal | Osprey-only |

## Quickstart

```bash
uv sync --extra dev
uv run pytest                 # runs against the mock provider, no network

cp .env.example .env
uv run --env-file .env pigeon # serves on http://127.0.0.1:8900
```

Nothing loads `.env` automatically, so pass `--env-file` (or export the variables yourself).
The example file sets `PIGEON_ENV=development`; without it Pigeon runs in production mode.

`uv run pytest` alone exercises the SQLite store; the PostgreSQL store tests are skipped unless
`PIGEON_TEST_DATABASE_URL` points at a reachable Postgres (see [Docker](#docker)). CI
(`.github/workflows/ci.yaml`) runs the full suite against **both** SQLite and a PostgreSQL 16
service on every push and PR to `main`/`prototype`, so the Postgres path is covered there.

### Model spec registry and database

The database is the runtime source of truth for model specs, and the catalog is **per org**.
Default backend is SQLite (`PIGEON_DB_PATH`). Set `PIGEON_DB_BACKEND=postgres` and
`PIGEON_DATABASE_URL` (or only the URL) for PostgreSQL. Both backends share one SQLAlchemy Core
schema (`src/pigeon/store/schema.py`) and store (`src/pigeon/store/sql.py`). Postgres uses a
connection pool (`PIGEON_DB_POOL_MIN` / `PIGEON_DB_POOL_MAX` / `PIGEON_DB_POOL_TIMEOUT`,
defaults 1 / 10 / 30s). Alembic migrations (`src/pigeon/store/alembic/versions/`) are applied
on startup, under an advisory lock on Postgres; databases created before Alembic are stamped
at the baseline revision. After changing `schema.py`, generate a migration with
`uv run alembic revision --autogenerate -m "..."` (the CLI reads `PIGEON_DATABASE_URL` or
`PIGEON_DB_PATH`); the test suite fails if the schema and migrations drift. YAML files in
`PIGEON_MODELSPECS_DIR` are imported into an org the first time it needs a catalog
(org create / bootstrap). Set `PIGEON_SEED_MODELSPECS=1` to import any missing YAML
versions into each existing org later; existing `(org, name, version)` rows are immutable.
`POST /v1/modelspecs` and `POST /v1/modelspecs/import` register into the caller's org only.
`POST /v1/modelspecs/{name}/enable` pins that org to a version and may override its endpoint.

`PIGEON_ENV` defaults to `production`. In production Pigeon requires
`PIGEON_MASTER_TOKEN` and `PIGEON_TOKEN_PEPPER`; use the master token only with the admin
organization/token APIs. `PIGEON_TOKENS` (or `PIGEON_TOKENS_FILE`) is an optional bootstrap
map imported into an empty database; bearer token authentication thereafter uses hashed
tokens in the configured store (SQLite or Postgres). Development defaults to
`dev-master-token` and seeds `dev-token` for `dev-org`.

Create an organization and token with the master token:

```bash
curl -X POST localhost:8900/v1/admin/orgs \
  -H "Authorization: Bearer $PIGEON_MASTER_TOKEN" \
  -H 'Content-Type: application/json' -d '{"id":"acme","displayName":"Acme"}'
curl -X POST localhost:8900/v1/admin/orgs/acme/tokens \
  -H "Authorization: Bearer $PIGEON_MASTER_TOKEN" \
  -H 'Content-Type: application/json' -d '{"name":"coop-prod"}'
```

### Docker

Start the development service (mock provider). The host port defaults to
**127.0.0.1:8900** (not all interfaces):

```bash
cp .env.example .env   # if you have not already
docker compose up --build
```

Compose loads app settings from `.env`. The default `app` service uses SQLite
on the `pigeon-data` volume. For PostgreSQL:

```bash
docker compose --profile postgres up --build db app-pg
```

That starts Postgres and the `app-pg` container with `PIGEON_DB_BACKEND=postgres`.
Change provider, tokens, pepper, etc. in `.env`, not in `compose.yaml`. The DB
is published on **127.0.0.1:5433** by default (`PIGEON_DB_PUBLISH_*`) so it does
not clash with a local Postgres on 5432. Compose DB credentials default to
`pigeon`/`pigeon` for local use only (loopback publish); override
`PIGEON_POSTGRES_USER` / `PASSWORD` / `DB` together. `app-pg` builds its URL from
those vars (or `PIGEON_COMPOSE_DATABASE_URL`) and ignores native
`PIGEON_DATABASE_URL` from `.env` so a host `127.0.0.1` URL cannot break the
container. For host-side store tests against that container:

```bash
PIGEON_TEST_DATABASE_URL=postgresql://pigeon:pigeon@127.0.0.1:5433/pigeon \
  uv run pytest tests/test_postgres_store.py
```

Publish address/port are compose-level (not app env):

```bash
PIGEON_PUBLISH_PORT=8901 docker compose up --build
```

Containers mount `./modelspecs` read-only, run as non-root with a read-only root
filesystem (`cap_drop: ALL`, `no-new-privileges`), and listen on `0.0.0.0`
*inside* the container. Native runs still use `PIGEON_HOST` from `.env`
(default `127.0.0.1`).

Try it (dev token from `.env.example`):

```bash
TOKEN="dev-token"
curl -s localhost:8900/v1/modelspecs -H "Authorization: Bearer $TOKEN"
curl -s localhost:8900/v1/models -H "Authorization: Bearer $TOKEN"


curl -s localhost:8900/v1/classify -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"model":"shieldgemma-2b","input":{"text":"you are worthless"}}'

# Author a policy -> custom model, then classify against it
curl -s localhost:8900/v1/policies -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"name":"my-harassment-policy","base":"cope-b-a4b","policyText":"Flag harassment.","display":"Harassment policy"}'
```

## Providers

The inference backend is a swappable seam, selected by `PIGEON_PROVIDER`. All three run the
same model specs and the same `/v1/classify` contract.

| `PIGEON_PROVIDER` | Backend | Use for |
| --- | --- | --- |
| `mock` (default) | none | tests, wiring, local dev; keyword-based scores, no network |
| `live` | LiteLLM | any OpenAI-compatible endpoint: **Ollama**, vLLM, HF TGI, hosted APIs |
| `local` | transformers | in-process models on MPS/CUDA/CPU (needs the `local` extra) |

### `live` — hosted or self-served endpoints (verified with Ollama)

`live` routes chat/completion through LiteLLM and HF-style classifiers over HTTP. Point each
model spec's `model.endpoint` at your runtime. Verified end to end against **Ollama** on macOS
(Apple Silicon): a BYOP `verdict` model spec with `runtime: ollama`, `model.id: <ollama model>`,
`endpoint: http://localhost:11434` scores real content through the full Pigeon path.

```bash
PIGEON_PROVIDER=live uv run --env-file .env pigeon
```

### `local` — in-process transformers (verified with Shieldstral on MPS)

For models you run in-process rather than behind a server. Install the extra and set the
provider; models load lazily and are cached per id.

```bash
uv sync --extra local           # torch, transformers>=5.0
PIGEON_PROVIDER=local uv run --env-file .env pigeon
```

Verified end to end with **Shieldstral 1.0-3B** loaded via `AutoModelForImageTextToText` on
Apple MPS (bfloat16), scored in a single forward pass — the continuous score is the softmax
over the max single-token yes/no logits (parser `logprob_yesno`). The provider mirrors the
reference loader in `ROOST/vibecheck/eval/models/shieldstral.py`. The bound policy is the yes/no
`<Query>` the model judges (e.g. "Does this content harass a person?").

Shieldstral can also be served OpenAI-compatible via vLLM (`vllm serve mistralai/Shieldstral-1.0-3B
--max-model-len 32768`) and reached through the `live` provider on a CUDA GPU.

**Images:** the `local` provider scores images end to end — Shieldstral's Pixtral encoder sees a
fetched `mediaUrl` and scores it in the same single forward pass as text (verified: a dog photo
scores ~0.56 for "contains a dog" vs ~0.014 for "a car"). The image is streamed under
`PIGEON_MEDIA_MAX_BYTES` (default 10000000), capped to a decoded-pixel budget, and only fetched
for bases that declare `image` in `input_types`; text-only bases return 422. The `live` provider
passes the image through as an OpenAI-style `image_url` part, so an OpenAI-compatible multimodal
endpoint sees it too.

### Sidecar-served models (`serving: sidecar`)

Some models can't run in Pigeon's process. PolicyLM, for example, pins `transformers<5`
(conflicts with Shieldstral's transformers 5), so it runs in its own venv. A model spec with
`serving: sidecar` tells Pigeon to proxy scoring to a standalone server at `model.endpoint` that
speaks a thin `POST /score {policy, content} -> {score}` protocol (see `sidecars/policylm/`).
This is a per-spec routing choice that works under any provider: the `live` and `local` providers
both front sidecar specs through the same validated helper, and `mock` scores them
deterministically. One Pigeon can therefore serve in-process Shieldstral for images and a sidecar
text model (PolicyLM) at the same time.

### System One (`format: systemone`) — native batch policy scoring

CoPE-B-S1's native **System One** protocol answers many typed policy questions in a single
forward pass (up to 26), but it isn't OpenAI-compatible. Rather than a sidecar, Pigeon models it
as the native `format: systemone`: the `live` provider builds the System One request and reads the
noul scores back directly — no second process to run. The bearer token comes from
`PIGEON_SYSTEMONE_API_KEY` (matching how endpoint keys are read elsewhere); `model.endpoint` and
`model.id` are backend-specific (self-hosted SGLang, or hosted Parasail/Zentropi).

Because the forward pass answers many policies at once, `POST /v1/classify` accepts a `policies`
map for **batch scoring** — one request scores a piece of content against many policies natively.
A batch request is only valid for a `systemone` model and 422s on any other format.

## Layout

- `src/pigeon/modelspecs.py` - model spec schema + loader
- `src/pigeon/registry.py` - model specs + policies -> the signal list; model-ref resolution
- `src/pigeon/parsing.py` - response normalization (ported from Coop's `modelClient.ts`)
- `src/pigeon/classify.py` - the classify orchestration
- `src/pigeon/providers/` - the inference seam (`mock`, `litellm_provider`, `transformers_provider`, shared `sidecar` helper)
- `src/pigeon/api.py` - the HTTP endpoints
- `sidecars/` - standalone `POST /score` servers for models Pigeon proxies (`policylm/`)
- `modelspecs/` - maintained specs for RMC models: fixed classifiers (`shieldgemma-2b`, `mila-suicide-prevention`, `ncii-prompt-guard`, `roblox-pii-classifier`) and policy-adaptive bases (`shieldstral`, `cope-b-a4b`, `cope-b-s1`, `sea-lion-guard`, `gpt-oss-safeguard`, `policylm`)

## Future work

- **Multimodal BYOP (images):** image scoring works on the `local` provider (Shieldstral)
  and passes through to multimodal `live` endpoints, but the Coop plugin's eligible inputs
  still advertise text/`STRING` only — wire image inputs through the plugin before advertising
  image signals to Coop. The local image model is also slow under concurrent load (no batching),
  so per-request timeouts can bite when fanning out many image policies.
- Response caching (one model call serving every label) is not yet ported from Coop.
- `chat-harmony` format is declared but not yet implemented.
- Auth is a static token→org map; wire to real per-org credentials.
- `local` provider runs one model instance sequentially; no batching or concurrency control.
- `live` provider calls LiteLLM directly; a LiteLLM-proxy adapter is a likely next step.
