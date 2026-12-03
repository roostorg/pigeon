# Integrations

Pigeon is a service that consumers call over HTTP, so anything that can make an authenticated request can use it. It is not coupled to any one tool: a platform's own backend, a batch job, a notebook, or a non-ROOST trust-and-safety tool can all consume the same catalog, policies, and classify API.

Coop and Osprey are the two first-party reference consumers, and they span the integration space:

- [Coop](coop.md): the review-pipeline consumer. It uses **pre-bound policies**, where a policy is authored once and becomes a stable model id surfaced as a Coop signal. It is latency-tolerant (hundreds of milliseconds to seconds). The Coop plugin is built and verified against the mock provider.
- [Osprey](osprey.md): the real-time consumer. It uses **per-call policies** (the policy text travels with each classify call) or shared pre-bound ids. Its per-event latency budget is tight (tens of milliseconds). The Pigeon-side path it needs exists and is tested; the Osprey-side plugin and example rules are scoped but not yet built.

Both talk to the same [`/v1/classify`](../api/classify.md) endpoint; they differ mainly in where the policy lives. See [Concepts](../guide/concepts.md#model-kinds) for the pre-bound vs. per-call distinction.
