# Providers

The inference backend is a swappable seam, selected by `PIGEON_PROVIDER`. All three providers run the same model specs and the same [`/v1/classify`](../api/classify.md) contract, so you can develop against `mock` and switch to real inference without touching your rules or signals.

| `PIGEON_PROVIDER` | Backend | Use for |
| --- | --- | --- |
| `mock` (default) | none | tests, wiring, local dev; keyword-based scores, no network |
| `live` | LiteLLM | any OpenAI-compatible endpoint: **Ollama**, vLLM, HF TGI, hosted APIs |
| `local` | transformers | in-process models on MPS/CUDA/CPU (needs the `local` extra) |

## `mock`

The default. Deterministic, keyword-based scores with no network and no model. Use it for tests, wiring up a consumer, and local development. The test suite runs entirely against `mock`.

## `live`

Use `live` for hosted or self-served endpoints. It routes chat/completion through [LiteLLM](https://docs.litellm.ai/) and HF-style classifiers over HTTP. Point each model spec's `model.endpoint` at your runtime and set the matching `model.runtime` (`ollama`, `vllm`, `hf-inference`, or `endpoint`).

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

## Notes and limitations

- The `local` provider runs one model instance sequentially; there is no batching or concurrency control.
- The `live` provider calls LiteLLM directly; a LiteLLM-proxy adapter is a likely next step.
- Image input on a BYOP model returns `422` until the vision path lands (see [Model Specs](model-specs.md)).
