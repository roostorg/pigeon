# Inference

Inference is running a trained model on an input to get an output. For the safety models Pigeon serves, the input is content (and optionally a policy) and the output is a score or verdict. This page explains how a [classify](../api/classify.md) request becomes that score. The work is driven by the model spec, not by the caller. A consumer sends input and gets back a normalized list of `{label, score}` results, without ever seeing prompts, wire formats, or response paths.

Where the inference actually runs is a separate concern from this pipeline. It may be an external **inference provider** (a service that hosts models and serves them over an API), a server you run yourself (Ollama, vLLM, TGI), or an in-process model. Pigeon reaches all of these through one swappable [provider](providers.md) seam, so the pipeline below is identical regardless of where the weights live.

## The pipeline

A `POST /v1/classify` call flows through these stages:

1. **Resolve the model spec.** Pigeon looks up `model` in the caller's org catalog, honoring a pinned `name@version`. For a pre-bound custom model, this also loads the policy that was bound when the policy was authored.
2. **Determine the policy.** A pre-bound model carries its policy server-side; otherwise the `policy` in the request is used (the per-call path). Conversational `context`, if supplied, is flattened into the text.
3. **Dispatch by format.** The spec's `format` selects the path:
   - `classifier` goes to the provider's fixed-label classifier call.
   - `chat` builds a prompt from the spec's template and sends it to the provider's chat call.
4. **Run the model.** The actual inference happens in the selected [provider](providers.md): `mock`, `live` (calls out to an external inference provider or a self-hosted endpoint via LiteLLM), or `local` (in-process transformers). The provider is a swappable seam, and the pipeline is identical regardless of which one runs.
5. **Normalize the output.** The spec's `parser` turns the raw model output into `{label: score}`, with every score clamped to `[0, 1]`.
6. **Return results.** A classifier returns one result per label; a policy-bound (BYOP) model returns a single `verdict`. If nothing usable comes back, the call errors.

## Prompting (chat / BYOP models)

For `format: chat`, Pigeon builds the messages from the spec's [`prompt`](model-specs.md#schema):

- `prompt.system` becomes the system message, if set. It takes the same placeholders as `prompt.user`, so a policy can ride in the system message.
- `prompt.user` is the user message, with `{{content}}` replaced by the input text and `{{policy}}` by the effective policy.

The caller never writes the prompt. A [BYOP](concepts.md#model-kinds) base takes the natural-language policy as `{{policy}}` and the content as `{{content}}`, which is what lets one base judge arbitrary policies.

## Parsing and score normalization

The spec's `parser.type` decides how the raw output is read into `{label: score}`. `parser.response_path` can first walk a dot-path into the response (e.g. `0.results`) before parsing. Every score is clamped to `[0, 1]`.

| `parser.type` | Reads | How the score is produced |
| --- | --- | --- |
| `classifier` | an HF label/score array (`[{label, score}]`, batched `[[...]]`, or `{label: score}`) | each label's score |
| `logprob_yesno` | the first generated token's top logprobs | softmax over the `yes`/`no` logprobs: `exp(yes) / (exp(yes) + exp(no))` (the Shieldstral convention) |
| `verdict` | the chat completion's text | a number is used directly; JSON may carry `{score}`; otherwise a verdict word maps to a score (violating to 1, safe to 0, uncertain to 0.5), the Zentropi convention |
| `json` | a JSON body | label scores read from `response_path`, same shape as `classifier` |

This normalization lives in Pigeon (ported from Coop's model client), so the per-model glue is written once in the spec rather than reimplemented by every consumer.

## Images

A `mediaUrl` is handed to a classifier's provider call for image-capable classifiers. On the chat/BYOP path, image-capable bases receive the image as a content part next to the policy framing; bases without `image` in `input_types` return `422`. See [Model Specs](model-specs.md#multimodal-input).

## Where the model actually runs

The pipeline above is backend-agnostic. Which process runs the weights depends on the provider, along with the latency and loading behavior that come with it. See [Providers](providers.md) for the in-process, endpoint, and mock backends, including the `local` provider's lazy, per-id loading and its sequential, no-batching execution.
