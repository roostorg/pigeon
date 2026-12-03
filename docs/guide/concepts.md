# Concepts

Pigeon turns an open-weight safety model into something a product can call like a hosted moderation API. Adding an open model should cost about the same as adding a hosted one. You write a small recipe, not a per-model integration package.

## The model spec

A **model spec** is a small YAML file that describes one model: where it runs, how to prompt it, and how to turn its raw output into a score. Specs live in `PIGEON_MODELSPECS_DIR` and are imported into Pigeon's per-org catalog. The spec carries the prompt, wire format, and response-parsing logic, so callers never see any of that. They send input and get back a normalized list of `{label, score}` results.

See [Model Specs](model-specs.md) for the full schema.

## What Pigeon does

Pigeon exposes a small HTTP surface. The three calls a consumer cares about are:

- **Discover** (`GET /v1/modelspecs`): lists the signals an org can use. Fixed-label classifiers fan out to one signal per label; policy-bound custom models appear as a single `verdict` signal.
- **Classify** (`POST /v1/classify`): input in, normalized `[{label, score}]` out. The caller never sees prompts, wire formats, or response paths.
- **Policy management** (`POST /v1/policies`): author a policy against a policy-steerable base to mint a versioned custom model. This is the "build a custom model from an open-weight base" path.

The full set of endpoints is in the [API Reference](../api/).

## Model kinds

Every spec resolves to one of three kinds, which determines how it shows up as a signal and whether it takes a policy:

| Kind | Model spec | Signals | Policy |
| --- | --- | --- | --- |
| `classifier` | `format: classifier`, fixed `labels` | one per label | none |
| `byop` | `format: chat`, `policy_argument: true` | one per bound policy | pre-bound (Coop) or per-call (Osprey) |
| `completion` | `mode: completion` | none (not a signal) | n/a |

**BYOP** stands for "bring your own policy." A policy-steerable base (such as CoPE-B or Shieldstral) can judge arbitrary natural-language policies, so you do not need a separate fine-tuned model per rule. There are two ways to supply the policy:

- **Pre-bound** (the Coop path): author the policy once with [`POST /v1/policies`](../api/policies.md). This mints a versioned custom model; callers then classify against it by name and send no policy.
- **Per-call** (the Osprey path): call the base directly and pass `policy` in the classify request. Nothing is seeded ahead of time; the policy travels with each call.

A **`completion`** model is a generative (completion-style) model rather than a scorer. Pigeon's spec format distinguishes it from `signal`-mode models. A completion model is not surfaced in Coop's signal catalog. It is intended for Osprey or other non-Coop consumers that want completion output rather than a `{label, score}` verdict.

## Providers

A Pigeon **provider** is the inference backend seam, selected by `PIGEON_PROVIDER`: `mock`, `live` (LiteLLM, for an external inference provider or a self-hosted OpenAI-compatible endpoint), or `local` (in-process transformers). All three run the same model specs and the same `/v1/classify` contract, so you can develop against `mock` and switch to real inference without touching your rules or signals. Note that Pigeon's `provider` seam is distinct from an industry *inference provider*, the hosted service that serves a model; the `live` provider is how Pigeon reaches one. See [Providers](providers.md).

## Organizations

Each **organization** in Pigeon has its own catalog of enabled model specs and its own policies, and authenticates with bearer tokens. A master token administers orgs and tokens. See [Authentication & Organizations](authentication.md).
