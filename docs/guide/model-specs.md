# Model Specs

A **model spec** is the YAML recipe that describes a single model to Pigeon: where it runs, how to prompt it, and how to turn its raw output into a normalized score. Specs live in `PIGEON_MODELSPECS_DIR` (default `modelspecs/`) and are imported into each organization's catalog.

## Schema

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `name` | string | (required) | The model's identifier, used as `model` in classify requests. |
| `version` | string | (required) | Spec version. `(org, name, version)` rows are immutable once imported. |
| `model.id` | string | (required) | The underlying model id (e.g. a HuggingFace `owner/repo`). |
| `model.runtime` | enum | (required) | `ollama`, `vllm`, `hf-inference`, or `endpoint`. |
| `model.endpoint` | string | (none) | Base URL (chat) or full inference URL (classifier). Used by the `live` provider. |
| `model_card_url` | string | (none) | Public model-card URL, surfaced by discovery for consumer UIs. |
| `mode` | enum | `signal` | `signal` (a moderation signal) or `completion` (Osprey-only). |
| `format` | enum | `chat` | `chat`, `chat-harmony`, `classifier`, or `systemone` (System One decision models, which score many policies per call; see [batch scoring](../api/classify.md#batch-scoring-policies)). |
| `policy_argument` | bool | `false` | `true` makes this a BYOP base that takes a policy. |
| `serving` | enum | (none) | `sidecar` proxies scoring to an external server at `model.endpoint` speaking `{policy, content} -> {score}`, for models that cannot share Pigeon's process (e.g. PolicyLM's `transformers<5` pin). |
| `input_types` | list | `[text]` | `text`, `image`, and/or `audio`. |
| `prompt.system` | string | (none) | Optional system prompt. Takes the same `{{content}}` and `{{policy}}` placeholders as `prompt.user`, for models that carry the policy in the system message (gpt-oss-safeguard). |
| `prompt.user` | string | `{{content}}` | User prompt template. Substitutes `{{content}}` and `{{policy}}`. |
| `parser.type` | enum | `verdict` | How to read the model's output (see below). |
| `parser.response_path` | string | (none) | Dot-path into the response before parsing. |
| `labels` | list | `[]` | Fixed labels (classifiers) or the single verdict label. |
| `languages_validated` | list | `[]` | Languages the model has been validated for. |

### Parser types

The parser turns a provider's raw output into `{label: score}`:

- `classifier`: an HF-style label/score array.
- `json`: a JSON body whose scores `response_path` locates.
- `verdict`: chat text reduced to a single score.
- `logprob_yesno`: the softmax over the model's first-token yes/no logprobs (used by Shieldstral).

## Example: a fixed-label classifier

```yaml
name: shieldgemma-2b
version: "3"
model:
  id: google/shieldgemma-2b
  runtime: hf-inference
  endpoint: https://your-endpoint/...
format: classifier
input_types: [text]
labels: [harassment, hate, sexual, dangerous]
parser:
  type: classifier
```

A classifier fans out to one signal per label. Classifying returns a score for each.

## Example: a BYOP (policy-steerable) base

```yaml
name: cope-b-a4b
version: "1"
model:
  id: zentropi-ai/cope-b-a4b
  runtime: ollama
  endpoint: http://localhost:11434
format: chat
policy_argument: true
input_types: [text]
labels: [verdict]
prompt:
  user: "{{policy}}\n\nContent: {{content}}"
parser:
  type: verdict
```

Because `policy_argument` is `true`, this base accepts a policy. Supply it either per call (the Osprey path, `policy` in the classify request) or pre-bound via [`POST /v1/policies`](../api/policies.md) (the Coop path), which mints a versioned custom model. For the policy text itself, you can adapt a published RMC policy pack rather than writing one from scratch; see [Policies](policies.md).

## Registering and enabling specs at runtime

YAML files are imported automatically the first time an org needs a catalog. You can also manage specs over the API:

- `POST /v1/modelspecs` and `POST /v1/modelspecs/import` register into the caller's org only.
- `POST /v1/modelspecs/{name}/enable` pins the org to a version and may override its endpoint.
- `GET /v1/modelspecs/{name}/export` returns a spec as YAML.

See [the Model Specs API](../api/modelspecs.md) for details.

## Multimodal input

A spec may declare `image` (or `audio`) in `input_types`, and [classify](../api/classify.md) accepts a `mediaUrl`. The `live` provider downloads media up to `PIGEON_MEDIA_MAX_BYTES` (default 10 MB), streaming with a size cap and without following redirects.

On the chat/BYOP path, an image-capable base (Shieldstral) receives the image as an OpenAI-style content part alongside the policy framing. A `mediaUrl` sent to a base that does not declare `image` in `input_types` returns `422`. The in-process `local` runtime is text-only; serve image-capable models via an endpoint runtime.
