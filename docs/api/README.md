# API Reference

Pigeon exposes a small HTTP API. Every endpoint except `GET /health` requires an `Authorization: Bearer <token>` header; the token scopes the request to one [organization](../guide/authentication.md). The admin endpoints require the **master token**.

## Endpoints

| Method & path | Auth | Purpose |
| --- | --- | --- |
| `GET /health` | none | Liveness check. Returns `{"status": "ok"}`. |
| `GET /v1/modelspecs` | org | [Discover](modelspecs.md#discover) the org's signals. |
| `POST /v1/modelspecs` | org | [Register](modelspecs.md#register-a-spec) a model spec into the org. |
| `POST /v1/modelspecs/import` | org | [Import](modelspecs.md#import-specs) one or more specs from YAML. |
| `POST /v1/modelspecs/{name}/enable` | org | [Enable](modelspecs.md#enable-a-version) a version for the org. |
| `PUT /v1/modelspecs/{name}/binding/call-config` | org | [Update call settings](modelspecs.md#import-or-update-call-settings) for an enabled model. |
| `POST /v1/modelspecs/{name}/binding/call-config/import` | org | [Import call settings from YAML](modelspecs.md#import-or-update-call-settings). |
| `GET /v1/modelspecs/{name}/export` | org | [Export](modelspecs.md#export-a-spec) a spec as YAML. |
| `POST /v1/classify` | org | [Classify](classify.md) content. |
| `GET /v1/policies` | org | [List policies](policies.md#list-policies). |
| `POST /v1/policies` | org | [Author a policy](policies.md#author-a-policy) → custom model. |
| `DELETE /v1/policies/{name}` | org | [Delete a policy](policies.md#delete-a-policy). |
| `POST /v1/admin/orgs` | master | [Create an organization](admin.md#create-an-organization). |
| `GET /v1/admin/orgs` | master | [List organizations](admin.md#list-organizations). |
| `POST /v1/admin/orgs/{org_id}/tokens` | master | [Create a token](admin.md#create-a-token). |
| `GET /v1/admin/orgs/{org_id}/tokens` | master | [List tokens](admin.md#list-tokens). |
| `DELETE /v1/admin/orgs/{org_id}/tokens/{token_id}` | master | [Revoke a token](admin.md#revoke-a-token). |

See [Errors](errors.md) for the status codes Pigeon returns.
