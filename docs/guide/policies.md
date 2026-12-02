# Policies

In trust and safety, a **policy** is "the set of rules and guidelines that a platform uses to govern the conduct of its users" ([TSPA, Policy Development](https://www.tspa.org/curriculum/ts-fundamentals/policy/policy-development/)). Platforms usually express this in two forms: user-facing community standards, and internal enforcement guidelines that tell a reviewer how to apply a rule to a specific piece of content.

Both of those forms are written for **people**: users reading what is allowed, and reviewers deciding a case. A policy can also be written for a **machine**: the same underlying rule, phrased so a model can apply it automatically to content at scale. These are not separate policies but two audiences for one intent, and a given rule often needs both a human-readable statement and a model-facing phrasing. Keeping them aligned is what lets automated enforcement match the standard people actually wrote down.

A policy in Pigeon is that machine-facing form made executable: a short natural-language rule a policy-following (BYOP) base judges content against. The same base judges whatever policy you give it, so one hosted model can enforce many rules without a separate fine-tuned model for each. A fixed-label classifier does not take a policy; its categories are baked into the model.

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

Writing a policy means balancing tensions that trust and safety practitioners know well ([TSPA, Policy Development](https://www.tspa.org/curriculum/ts-fundamentals/policy/policy-development/)): specificity against brevity, and false positives (removing legitimate content) against false negatives (missing real abuse). A policy also has to be feasible to apply; as TSPA puts it, "if a policy cannot be feasibly implemented, it will have no real impact."

For a model-applied policy those tensions are concrete. Be specific about what crosses the line and what does not, but keep the policy to the behavior you want flagged: a long policy with many examples can lead some models to match the examples rather than the intent. Because models differ, expect to adjust wording per model rather than reuse one phrasing everywhere, and confirm the result against a small labeled sample. And treat it as ongoing rather than one-time; revisit the wording and thresholds as user behavior and products change.
