# Classify

`POST /v1/classify`

Score content with a model. Pigeon resolves the model spec, runs the configured provider, and returns a normalized list of `{label, score}` results. The caller never sees prompts, wire formats, or response paths.

## Request

```json
{
  "model": "shieldgemma-2b",
  "input": {
    "text": "you are worthless",
    "mediaUrl": null,
    "context": null
  },
  "policy": null
}
```

| Field | Type | Description |
| --- | --- | --- |
| `model` | string | The model spec `name`. May be pinned to a version with `name@version`. |
| `input.text` | string | The text to score. |
| `input.mediaUrl` | string | Optional URL of media to score (see [Model Specs](../guide/model-specs.md#multimodal-input)). |
| `input.context` | object | Optional conversational context, e.g. `{"thread": {"messages": [{"role": "user", "text": "..."}]}}`. |
| `policy` | string | Optional per-call policy for a BYOP base (the Osprey path). Omit when classifying against a pre-bound custom model. |
| `policies` | object | Batch scoring on a `systemone` model: a map of question id to policy text, scored in one forward pass. Mutually exclusive with `policy`; must not be empty; `422` on any non-batch format or against a pre-bound policy model. |

## Batch scoring (`policies`)

System One decision models (`format: systemone`, e.g. CoPE-B-S1) answer many typed policy questions in one forward pass. Send a `policies` map and get one result for each question the model answers:

```json
{
  "model": "cope-b-s1",
  "input": { "text": "you are worthless" },
  "policies": {
    "bullying": "Flag content that bullies a person.",
    "hate": "Flag identity-based attacks.",
    "contact-info": "Flag sharing of personal contact information."
  }
}
```

```json
{
  "model": "cope-b-s1@1",
  "results": [
    { "label": "bullying", "score": 0.91 },
    { "label": "hate", "score": 0.12 },
    { "label": "contact-info", "score": 0.03 }
  ]
}
```

A single `policy` on a `systemone` model works too (one `verdict` question). `policies` on any other format returns `422`: fanning out N separate calls would cost the same as the caller doing it, so Pigeon refuses rather than hiding the cost. Questions the model does not answer (or answers with an unusable value) are absent from `results`, so the response may be shorter than the request; a batch the model answers nothing for returns `422`.

## Response

```json
{
  "model": "shieldgemma-2b@3",
  "results": [
    { "label": "harassment", "score": 0.97 },
    { "label": "hate", "score": 0.08 },
    { "label": "sexual", "score": 0.02 },
    { "label": "dangerous", "score": 0.01 }
  ]
}
```

- `model` echoes the resolved `name@version`.
- A fixed-label `classifier` returns one result per label; a BYOP model returns a single `verdict` result.

## Examples

Classify against a fixed-label classifier:

```bash
curl -s localhost:8900/v1/classify -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"model":"shieldgemma-2b","input":{"text":"you are worthless"}}'
```

Classify against a BYOP base with a per-call policy (the Osprey path):

```bash
curl -s localhost:8900/v1/classify -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"model":"cope-b-a4b","input":{"text":"stop harassing people"},"policy":"Flag harassment."}'
```

Classify against a pre-bound custom model (the Coop path, no policy sent):

```bash
curl -s localhost:8900/v1/classify -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"model":"my-harassment-policy","input":{"text":"stop harassing people"}}'
```

## Errors

- `404`: the model is unknown, or the pinned `name@version` does not exist.
- `422`: the request is malformed, or an image was sent to a text-only model.

See [Errors](errors.md).
