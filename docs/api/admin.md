# Administration

The admin endpoints manage organizations and their bearer tokens. They require the **master token** (`PIGEON_MASTER_TOKEN`), not an org token. See [Authentication & Organizations](../guide/authentication.md).

## Create an organization

`POST /v1/admin/orgs`

```json
{ "id": "acme", "displayName": "Acme" }
```

Returns `201` with `{"id": "acme", "displayName": "Acme", "createdAt": "..."}`.

- `409`: an organization with that id already exists.
- `422`: `id` and `displayName` are required.

## List organizations

`GET /v1/admin/orgs`

```json
{ "orgs": [ { "id": "acme", "displayName": "Acme", "createdAt": "..." } ] }
```

## Create a token

`POST /v1/admin/orgs/{org_id}/tokens`

```json
{ "name": "coop-prod" }
```

Returns `201` with the token value, which is shown **only once**:

```json
{ "id": "...", "name": "coop-prod", "orgId": "acme", "token": "<secret>" }
```

Store the `token` securely; Pigeon keeps only a salted hash and cannot return it again.

- `404`: the organization is not found.
- `422`: `name` is required.

## List tokens

`GET /v1/admin/orgs/{org_id}/tokens`

Returns token metadata (never the secret):

```json
{ "tokens": [ { "id": "...", "name": "coop-prod", "createdAt": "...", "revokedAt": null } ] }
```

- `404`: the organization is not found.

## Revoke a token

`DELETE /v1/admin/orgs/{org_id}/tokens/{token_id}`

Revokes a token. Returns `204`.

- `404`: the token is not found.
