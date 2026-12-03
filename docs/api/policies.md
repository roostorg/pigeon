# Policies

A **policy** authored against a policy-steerable (BYOP) base mints a versioned custom model the org can classify against by name. This is the "build a custom model from an open-weight base" path, used by Coop. All endpoints are scoped to the calling org.

For what a policy is, where to get one (the RMC policy packs), and when to pre-bind versus supply per call, see the [Policies guide](../guide/policies.md). This page is the HTTP reference for the pre-bound path.

## Author a policy

`POST /v1/policies`

```json
{
  "name": "my-harassment-policy",
  "base": "cope-b-a4b",
  "policyText": "Flag harassment.",
  "display": "Harassment policy"
}
```

| Field | Type | Description |
| --- | --- | --- |
| `name` | string | Identifier for the custom model. |
| `base` | string | A BYOP (`policy_argument: true`) base spec. |
| `policyText` | string | The policy the base judges content against. |
| `display` | string | Optional display name; defaults to `name`. |

Response:

```json
{ "id": "my-harassment-policy", "version": "1", "base": "cope-b-a4b", "display": "Harassment policy" }
```

Re-authoring the same `name` increments the version. Classify against it by name, sending no `policy` (the policy is held server-side):

```bash
curl -s localhost:8900/v1/classify -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"model":"my-harassment-policy","input":{"text":"stop harassing people"}}'
```

- `422`: the `base` is not a policy-steerable (BYOP) model spec.

## List policies

`GET /v1/policies`

Returns the org's latest policies:

```json
{ "policies": [ { "id": "my-harassment-policy", "version": "1", "base": "cope-b-a4b", "display": "Harassment policy" } ] }
```

## Delete a policy

`DELETE /v1/policies/{name}`

Deletes all versions of a policy. Returns `204`.

- `404`: no policy with that name exists.
