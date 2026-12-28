# Providers

A Pigeon **provider** is the inference backend seam, selected by `PIGEON_PROVIDER`. All three providers run the same model specs and the same [`/v1/classify`](../api/classify.md) contract, so you can develop against `mock` and switch to real inference without touching your rules or signals.

> **"Provider" here is Pigeon's term, not the industry one.** In the industry, an *inference provider* is a service that hosts models and serves them over an API. In Pigeon, a *provider* is the internal seam that reaches inference wherever it runs. The `live` provider is how Pigeon talks to an external inference provider or a server you run yourself; it is not itself a hosting service.

| `PIGEON_PROVIDER` | Backend | Use for |
| --- | --- | --- |
| `mock` (default) | none | tests, wiring, local dev; keyword-based scores, no network |
| `live` | LiteLLM | an external inference provider or self-hosted server over an OpenAI-compatible endpoint: **Ollama**, vLLM, HF TGI, hosted APIs |
| `local` | transformers | in-process models on MPS/CUDA/CPU (needs the `local` extra) |

## `mock`

The default. Deterministic, keyword-based scores with no network and no model. Use it for tests, wiring up a consumer, and local development. The test suite runs entirely against `mock`.

## `live`

Use `live` to reach an external inference provider or a server you run yourself. It routes chat/completion through [LiteLLM](https://docs.litellm.ai/) and HF-style classifiers over HTTP. Point each model spec's `model.endpoint` at the provider or runtime and set the matching `model.runtime` (`ollama`, `vllm`, `hf-inference`, or `endpoint`).

```bash
PIGEON_PROVIDER=live uv run --env-file .env pigeon
```

Verified end to end against **Ollama** on macOS (Apple Silicon): a BYOP `verdict` model spec with `runtime: ollama`, `model.id: <ollama model>`, and `endpoint: http://localhost:11434` scores real content through the full Pigeon path.

## `local`

Use `local` for models you run in-process rather than behind a server. Install the extra and set the provider; models load lazily and are cached per id.

```bash
uv sync --extra local           # torch, transformers>=5.0
PIGEON_PROVIDER=local uv run --env-file .env pigeon
```

Verified end to end with **Shieldstral 1.0-3B** loaded via `AutoModelForImageTextToText` on Apple MPS (bfloat16), scored in a single forward pass. The continuous score is the softmax over the max single-token yes/no logits (parser `logprob_yesno`). The bound policy is the yes/no `<Query>` the model judges (e.g. "Does this content harass a person?").

Shieldstral can also be served OpenAI-compatible via vLLM (`vllm serve mistralai/Shieldstral-1.0-3B --max-model-len 32768`) and reached through the `live` provider on a CUDA GPU.

## Remote call limits

The `live` provider and remote sidecars in either mode share a per-worker limit
on simultaneous outbound attempts. Each inference call has one deadline that
covers waiting for a slot, transport, and retry backoff. Set
[deployment defaults](running.md#environment-variables) or
[per-model binding overrides](../api/modelspecs.md#enable-a-version). These
limits do not apply to mock scoring or in-process Transformers execution.

Pigeon retries upstream `429`, `502`, `503`, and `504` responses and known
connection-establishment failures on direct HTTP calls. It uses exponential
backoff with jitter and honors `Retry-After` when it fits the remaining deadline.
It does not retry transport read timeouts, redirects, authorization failures,
or failed media downloads. Retried requests can count more than once toward
provider billing or quota; set `max_retries` to `0` to opt out.

Exhausted throttling or temporary unavailability returns `503`, timeouts return
`504`, and other upstream transport or protocol failures return `502`.

## Notes and limitations

- The `local` provider runs one model instance sequentially; there is no batching or concurrency control.
- The `live` provider calls LiteLLM directly; a LiteLLM-proxy adapter is a likely next step.
- Specs with `serving: sidecar` score through an external `{policy, content} -> {score}` server at `model.endpoint` (the PolicyLM sidecar in `sidecars/policylm/` is the reference), so models with conflicting runtime requirements never share Pigeon's process.
- Image input on the chat/BYOP path works for bases declaring `image` in `input_types`; other bases return `422` (see [Model Specs](model-specs.md#multimodal-input)). The `local` runtime is text-only.
