# Osprey

[Osprey](https://github.com/roostorg/osprey), ROOST's real-time rules engine, consumes Pigeon from inside synchronous SML rule evaluation on a live event stream. Its natural call pattern is the **per-call (runtime-policy)** path: a rule supplies the policy text with each classify call, so no policy has to be seeded in Pigeon ahead of time. It can also reference **pre-bound policy ids** (the same ones Coop uses), so one authored policy can drive both the review pipeline and the real-time stream.

> **Status.** The Pigeon side of this is in place. The runtime-policy path (`model` = a policy-steerable base, `policy` supplied per request) exists today and is covered by Pigeon's tests. The Osprey-side integration, a UDF plugin and example rules, is scoped but not yet built. This page describes the intended integration pattern.

## How it works

An Osprey rule calls a user-defined function (UDF) that issues one [`POST /v1/classify`](../api/classify.md) per `(content, policy)` and thresholds on the returned score. Each call references a policy-steerable base and carries the policy inline:

```json
{
  "model": "cope-b-a4b",
  "input": { "text": "stop harassing people" },
  "policy": "Flag harassment."
}
```

Pigeon runs the base against the supplied policy and returns a single `verdict` score, which the rule compares against its threshold to decide whether to apply a label or effect.

## Why per-call

- **Nothing to seed.** The policy travels with the rule, so there is no separate authoring step.
- **The rule is self-contained.** The policy text lives next to the threshold and the label it drives.

The trade-off is that the policy text lives in the rule rather than in Pigeon's catalog. For a model-managed catalog shared across consumers, or to share one authored policy with Coop, use [pre-bound policy ids](coop.md) instead.

## Latency

Osprey evaluates rules synchronously, so each classify call sits in the per-event latency budget. That budget is measured in tens of milliseconds, not the hundreds of milliseconds a pipeline like Coop's can absorb. Two things drive the cost: the per-call latency of the chosen model, and the number of policies scored per event (scoring N policies is N calls). For real-time use, prefer small fast models, a model that scores many policies in one call, or batched GPU serving over laptop-class in-process serving. See [Providers](../guide/providers.md).
