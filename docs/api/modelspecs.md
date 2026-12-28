# Model Specs

Endpoints for discovering and managing an org's [model specs](../guide/model-specs.md). All are scoped to the calling org.

## Discover

`GET /v1/modelspecs`

Lists the signals the org can use. Fixed-label classifiers fan out to one signal per label; policy-bound custom models appear as a single `verdict` signal. BYOP bases are reachable only via a bound policy, never exposed as a signal directly.

```json
{
  "modelspecs": [
    {
      "id": "shieldgemma-2b",
      "modelId": "google/shieldgemma-2b",
      "labels": [
        { "id": "harassment", "display": "harassment" },
        { "id": "hate", "display": "hate" }
      ],
      "...": "..."
    }
  ]
}
```

## Register a spec

`POST /v1/modelspecs`

Registers a single [model spec](../guide/model-specs.md#schema) into the caller's org. Returns the spec with `201`.

- `409`: a spec with that `(name, version)` already exists (rows are immutable).

## Import specs

`POST /v1/modelspecs/import`

Imports one or more specs from a YAML document.

```json
{ "text": "<yaml for one spec or a list of specs>", "dry_run": false }
```

- With `"dry_run": true`, returns `{"count": N, "dry_run": true}` without writing.
- Otherwise returns `{"count": N, "dry_run": false}`.
- `422`: the YAML is invalid or does not match the spec schema.
- `409`: one of the `(name, version)` pairs already exists.

## Enable a version

`POST /v1/modelspecs/{name}/enable`

Pins the org to a specific version of a spec, optionally overriding its endpoint,
credential, or remote inference settings.

```json
{
  "version": "3",
  "endpoint": "https://inference.example.com/v1",
  "credential_ref": null,
  "call_config": { "timeout_s": 10, "max_retries": 1, "max_concurrency": 4 }
}
```

Returns `{"name": "...", "version": "...", "enabled": true}`.

`call_config` is saved on the org’s binding, not on the immutable spec. Policies
using that model inherit it. Omit the object (or send `null`) to leave the existing
settings unchanged. Send an object to replace the overrides; omitted or null
fields use the deployment defaults. Send `{}` to clear all overrides. The catalog
returns the saved overrides as `callConfig` (`null` when unset).

- `timeout_s`: total remote inference budget, in seconds (`0 < timeout_s ≤ 120`).
- `max_retries`: extra attempts on eligible failures (`0–3`; `0` disables retry).
- `max_concurrency`: simultaneous attempts allowed for this org and model per worker (`1–256`, still subject to the worker-wide cap).

- `404`: the spec or version is not found.
- `422`: invalid inference settings or an unknown credential reference.

## Export a spec

`GET /v1/modelspecs/{name}/export`

Returns a spec as YAML (`text/plain`). Pass `?version=` to select a version; otherwise the org's enabled version is used.

- `404`: the spec version is not found.
