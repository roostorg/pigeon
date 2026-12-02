# Policies

A **policy** is a short natural-language description of what to flag. A policy-following (BYOP) base judges content against whatever policy you give it, so one hosted model can enforce many rules without a separate fine-tuned model for each. A fixed-label classifier does not take a policy; its categories are baked into the model.

## RMC policy packs

You do not have to write policies from scratch. The ROOST Model Community publishes **policy packs**: natural-language policies for common safety areas, meant to be adapted and used with policy-following models.

Browse them at [roostorg/model-community `resources/policy-packs`](https://github.com/roostorg/model-community/tree/main/resources/policy-packs) (CC BY 4.0), covering areas such as terrorist and violent extremist content and teen safety. New packs are contributed by the community over time.

Treat a pack as a starting point, not a drop-in. Wording that scores well on one model can over-fire or under-fire on another, and score thresholds need a calibration pass per model. Plan for a short round of evaluation against your own content before trusting a policy's scores.

## Supplying a policy

There are two ways to give a base its policy, and they suit different consumers:

- **Per call (runtime policy).** Send the policy text in the `policy` field of each [classify](../api/classify.md) request. Nothing is stored ahead of time; the policy travels with the call. This is the natural fit for Osprey, where a rule carries its own policy.
- **Pre-bound.** Author the policy once with [`POST /v1/policies`](../api/policies.md). This mints a versioned custom model the org then classifies against by name, sending no `policy`. This is the natural fit for Coop, where a policy becomes a stable, versioned signal.

See [Concepts](concepts.md#model-kinds) for how these two paths map to model kinds, and the [Policies API](../api/policies.md) for the endpoints.

## Writing a policy

A good policy is specific about what crosses the line and what does not. Keep it to the behavior you want flagged; a long policy with many examples can lead some models to match the examples rather than the intent. Because models differ, expect to adjust wording per model rather than reuse one phrasing everywhere, and confirm the result against a small labeled sample.
