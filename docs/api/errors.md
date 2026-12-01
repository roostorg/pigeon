# Errors

Pigeon uses standard HTTP status codes. Errors return a JSON body with a `detail` string:

```json
{ "detail": "model spec version already exists" }
```

| Status | Meaning |
| --- | --- |
| `401` | Missing or invalid bearer token. |
| `404` | The resource does not exist: an unknown model, a pinned `name@version` that was not found, or a missing policy, org, or token. |
| `409` | A conflict: a model spec `(name, version)` or an organization already exists. |
| `422` | The request is malformed or semantically invalid: bad YAML, a non-BYOP base passed to `POST /v1/policies`, an image sent to a text-only model, or missing required fields. |

Authentication applies to every endpoint except `GET /health`. Admin endpoints additionally require the master token; calling them with an org token fails authorization.
