# Coop

[Coop](https://github.com/roostorg/coop) consumes Pigeon through the **pre-bound policy** path: a policy is authored once and surfaces as a Coop signal, which Coop's rules and reviewers use like any other signal.

## The integration package

The Coop plugin lives alongside the service at [`integrations/pigeon-coop`](https://github.com/roostorg/pigeon/tree/prototype/integrations/pigeon-coop) and publishes as [`@roostorg/pigeon-coop`](https://www.npmjs.com/package/@roostorg/pigeon-coop) when that directory changes. It targets `@roostorg/coop-types` `^3.0.0`.

## How it works

1. **Discover.** The plugin calls [`GET /v1/modelspecs`](../api/modelspecs.md#discover) to list the signals the org can use. Fixed-label classifiers fan out to one signal per label; policy-bound custom models appear as a single `verdict` signal.
2. **Author policies.** For a policy-steerable base, a policy is authored with [`POST /v1/policies`](../api/policies.md#author-a-policy), minting a versioned custom model.
3. **Classify.** Coop sends content to [`POST /v1/classify`](../api/classify.md) referencing the custom model by name. The policy is held server-side, so Coop sends no policy with each request; the normalized `{label, score}` result becomes the signal value.

Because the policy is pre-bound, Coop's signal catalog stays declarative: one signal per policy, resolved by name.

> The contracts and flows are working end to end against the mock provider; hardening, real inference, persistence, and UI are ongoing. See the repository for current status.
