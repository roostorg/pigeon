# Hosting a Model

Pigeon does not hold a model's weights (except the in-process `local` provider). Hosting a model *with* Pigeon means making an open-weight model callable through [`/v1/classify`](../api/classify.md): you describe it in a [model spec](model-specs.md) and tell Pigeon where its inference runs. A consumer then calls it by name and gets a normalized `{label, score}` back, without knowing where or how it runs.

Three steps: choose where inference runs, write the spec, make it available. Then call it.

## 1. Choose where inference runs

This is the hosting decision, and it maps directly to a [provider](providers.md):

| Where it runs | Provider | Good for |
| --- | --- | --- |
| A server you run yourself (vLLM, Ollama, TGI) | `live` | control over hardware, data residency, cost |
| An external inference provider (a managed API) | `live` | avoiding the ops of running a server |
| In-process, loaded by Pigeon | `local` | development and single-node setups, no separate server |

The first two both use the `live` provider; they differ only in whether you or someone else runs the server. `local` loads the weights inside the Pigeon process via transformers. See [Providers](providers.md) for `PIGEON_PROVIDER` and the runtime details.

## 2. Write the model spec

The [model spec](model-specs.md) points Pigeon at that runtime and says how to prompt the model and parse its output. The two fields that encode the hosting choice are `model.runtime` and `model.endpoint`.

A policy-steerable (BYOP) base served by a self-hosted vLLM:

```yaml
name: my-base
version: "1"
model:
  id: owner/model
  runtime: vllm
  endpoint: http://localhost:8000/v1
format: chat
policy_argument: true
input_types: [text]
labels: [verdict]
prompt:
  user: "{{policy}}\n\nContent: {{content}}"
parser:
  type: verdict
```

To run the same model on an external inference provider instead, keep the spec and change `endpoint` (and `runtime` if needed) to point at that API. To run it in-process, drop `endpoint` and start Pigeon with `PIGEON_PROVIDER=local`. A fixed-label classifier uses `format: classifier` and lists its `labels`; see [Model Specs](model-specs.md) for the full schema and both example shapes.

## 3. Make it available to an organization

A spec has to be in an [org's](authentication.md) catalog before it can be called. Two ways:

- **At startup:** drop the YAML in `PIGEON_MODELSPECS_DIR` (default `modelspecs/`). It is imported the first time an org bootstraps its catalog. Set `PIGEON_SEED_MODELSPECS=1` to import newly added specs into existing orgs too.
- **At runtime:** `POST /v1/modelspecs/import` registers a spec into the calling org, then `POST /v1/modelspecs/{name}/enable` pins the org to a version and can override the endpoint per org. See [the Model Specs API](../api/modelspecs.md).

For a BYOP base, you can optionally bind a policy with [`POST /v1/policies`](../api/policies.md) to mint a reusable custom model, or supply the policy per call. Either way the base above is now hostable as many policies without a separate model each.

## Policies to use with the model

A policy-following (BYOP) base takes a natural-language **policy**: a short description of what to flag. The same base judges whatever policy you give it, so one hosted model can enforce many rules without a separate fine-tuned model for each. A fixed-label classifier does not take a policy; its categories are baked into the model.

You do not have to write policies from scratch. The ROOST Model Community publishes **policy packs**: natural-language policies for common safety areas, meant to be adapted and used with policy-following models. Browse them at [roostorg/model-community `resources/policy-packs`](https://github.com/roostorg/model-community/tree/main/resources/policy-packs) (CC BY 4.0), covering areas such as terrorist and violent extremist content and teen safety.

Treat a pack as a starting point, not a drop-in. Wording that works for one model can over-fire or under-fire on another, and score thresholds need a calibration pass per model. Supply the policy per call (the `policy` field below) or bind it ahead of time with [`POST /v1/policies`](../api/policies.md).

## 4. Call it

```bash
curl -s http://localhost:8900/v1/classify \
  -H "Authorization: Bearer $TOKEN" \
  -H "content-type: application/json" \
  -d '{"model": "my-base", "input": {"text": "..."}, "policy": "Flag harassment."}'
```

Develop against `PIGEON_PROVIDER=mock` first (deterministic, no network), then switch the provider to run real inference against the same spec.

## Credentials

If the runtime needs an API key (most external inference providers do), the `live` provider passes it through from the environment, the same way [LiteLLM](https://docs.litellm.ai/) reads endpoint keys. A self-hosted or loopback endpoint usually needs none. See [Running Pigeon](running.md) for environment configuration.
