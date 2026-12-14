# Authentication & Organizations

Each **organization** in Pigeon has its own catalog of enabled model specs and its own policies. Requests authenticate with a **bearer token** that maps to one org; a separate **master token** administers orgs and tokens.

## Bearer tokens

Every request except `GET /health` requires an `Authorization: Bearer <token>` header. The token identifies the calling org, and Pigeon scopes the catalog, policies, and classify calls to that org.

```bash
curl -s localhost:8900/v1/modelspecs -H "Authorization: Bearer $TOKEN"
```

Tokens are stored as salted hashes in SQLite. `PIGEON_TOKEN_PEPPER` is the secret mixed in when hashing, so it must stay stable and secret. Tokens may not contain whitespace.

## Development vs production

`PIGEON_ENV` defaults to `production`. In production, Pigeon **requires** `PIGEON_MASTER_TOKEN` and `PIGEON_TOKEN_PEPPER`; it will not start with the development defaults.

Development (`PIGEON_ENV=development`) seeds a `dev-master-token` and a `dev-token` for `dev-org`, so you can call the API immediately.

Generate production secrets with:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Bootstrapping tokens

`PIGEON_TOKENS` is an optional JSON map of bearer token → org id, imported into an **empty** database only; after that, runtime auth uses the hashed tokens in SQLite.

```bash
PIGEON_TOKENS='{"dev-token":"dev-org"}'
```

Keep the single quotes: unquoted, the dotenv parser strips the inner double quotes and the JSON no longer parses. For Docker secrets, point `PIGEON_TOKENS_FILE` at a mounted JSON file instead of inlining `PIGEON_TOKENS`.

## The master token

The master token is used only with the admin organization and token APIs. Create an organization and a token for it:

```bash
curl -X POST localhost:8900/v1/admin/orgs \
  -H "Authorization: Bearer $PIGEON_MASTER_TOKEN" \
  -H 'Content-Type: application/json' -d '{"id":"acme","displayName":"Acme"}'

curl -X POST localhost:8900/v1/admin/orgs/acme/tokens \
  -H "Authorization: Bearer $PIGEON_MASTER_TOKEN" \
  -H 'Content-Type: application/json' -d '{"name":"coop-prod"}'
```

The token value is returned once, at creation. See [the Administration API](../api/admin.md) for the full set of org and token endpoints.

## Token scopes

Tokens carry scopes. A token created without `scopes` (and every token created before scopes existed) gets `*`, full access to its org.

| Scope | Grants |
| --- | --- |
| `classify` | `POST /v1/classify` and listing models (without endpoint or credential bindings) |
| `models:read` / `models:write` | Read or register, import, and enable model specs |
| `policies:read` / `policies:write` | Read or create and delete policies |
| `credentials:manage` | Store, list, and delete upstream credentials, and bind them to models |
| `tokens:manage` | Mint, list, and revoke the org's tokens |

Give each integration only what it needs, for example a classify-only token for a rules engine:

```bash
curl -X POST localhost:8900/v1/tokens -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"name":"osprey-prod","scopes":["classify"],"expiresAt":1798761600}'
```

A token with `tokens:manage` can only mint or revoke tokens whose scopes it holds itself, and the tokens it mints cannot outlive it. `GET /v1/tokens/me` shows the calling token's org and scopes; `GET /v1/tokens` lists the org's tokens with `lastUsedAt` (updated at most once a minute).

## Upstream credentials

Orgs can store their own provider API keys instead of relying on server-wide environment variables. Secrets are encrypted with AES-256-GCM under `PIGEON_CREDENTIAL_KEY` and are never returned by the API.

```bash
curl -X POST localhost:8900/v1/credentials -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"name":"parasail-prod","secret":"sk-..."}'

curl -X POST localhost:8900/v1/modelspecs/cope-b-a4b/enable -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"version":"1","credential_ref":"parasail-prod"}'
```

Posting the same name again rotates the secret. Deleting a credential that an enabled model still uses returns `409`; re-enable the model without `credential_ref` first. Pigeon sends a bound credential as a bearer token to that model's endpoint. Changing `PIGEON_CREDENTIAL_KEY` makes existing credentials undecryptable, so store it as durably as the database.
