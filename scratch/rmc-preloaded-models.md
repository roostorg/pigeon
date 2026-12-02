# Preloaded RMC models in Pigeon

Draft for the Pigeon PRD. "Preloaded" means an adopter installs Pigeon and the ROOST Model Community catalog is already there: every RMC model is listed, documented, and runnable without writing a prompt template, a parser, or a serving config.

Pigeon is a standalone service with a plain HTTP API (catalog, policies, classify), deliberately not coupled to any ROOST tool. Anything that can make a web request can consume a preloaded catalog: a platform's own backend, a batch job, a notebook, or a non-ROOST trust and safety tool. Coop and Osprey are the two first-party consumers and reference integrations, and usefully they span the integration space between them:

- **Coop** consumes pre-bound policy signals: policies are authored into Pigeon ahead of time, each becomes a stable model id, and the coop-pigeon plugin surfaces them as rule subcategories. Classification happens in Coop's item pipeline, which tolerates latency in the hundreds of milliseconds to seconds.
- **Osprey** consumes models from inside synchronous SML rule evaluation on a real-time event stream. Its natural call pattern is the runtime-policy path Pigeon already exposes (model = a BYOP base, policy text supplied in the request), with pre-bound policy ids as the alternative. Its per-event latency budget is tens of milliseconds, which makes model choice and serving shape stricter than Coop's.

A third-party consumer picks whichever pattern fits: pre-bound policies for stable, versioned signals, or runtime policies for calls that carry their own policy text. Preloading is what makes the standalone story credible: without ROOST tools attached, the catalog, model cards, and policy packs are still a complete product.

Pigeon's spec format already distinguishes `mode: signal` (exposed to Coop as signals) from completion-style models. Preloading keeps that distinction: every RMC spec declares the call patterns and latency classes it serves, rather than naming specific consumer tools.

## Why

Pigeon's value is the wrapping layer between open safety models and the platforms that use them. Each RMC model has its own prompt format, scoring semantics, modalities, and serving requirements. Today that knowledge gets rediscovered by every adopter (writing the Shieldstral and PolicyLM templates was real work in the pilot-platform PoC). Preloading moves that work into Pigeon once, done by people who know the models, so adopters start from a working catalog instead of a blank one.

## What "preloaded" means, by layer

### 1. Specs: the catalog ships with RMC in it

Pigeon already auto-imports `modelspecs/*.yaml` on first boot and lists them at `GET /v1/models` with model-card URLs and enabled toggles. Preloading RMC means shipping a maintained spec for each RMC model:

| Partner | Model | Spec status | Notes |
| --- | --- | --- | --- |
| Mistral | Shieldstral-1.0-3B | shipped | multimodal (text + image), 12 languages, BYOP |
| Zentropi | CoPE-B-A4B | shipped | BYOP |
| Zentropi | CoPE-B-S1 | to write | scores many policies per call; SGLang serving |
| Musubi Labs | PolicyLM-1.7B | to write | small/fast; schema-conditioned categories |
| Mila | Suicide-Prevention-Output-Guardrail | to write | purpose-built guardrail |
| Hugging Face | NCII Prompt Guard | to write | small classifier |
| AI Singapore | SEA-LION-Guard-v2 | to write | Southeast Asian languages |
| OpenAI | gpt-oss-safeguard | to write | endpoint-scale only |
| Roblox | roblox-pii-classifier-v2 | to write | small classifier |
| Roblox | voice-safety-classifier-v3 | deferred | audio input, new modality for classify |
| Roblox | Sentinel | deferred | a library (embedding similarity), not servable weights |

Each spec encodes: the Hugging Face model id, prompt template, parser and score normalization, input modalities, languages validated, BYOP vs fixed taxonomy, license, `model_card_url`, and the recommended runtime. Specs are versioned through the existing immutable (name, version) store rows.

Governance: the model-community repo and its eligibility criteria decide who is in the catalog. Pigeon owns how each model is served, so specs live with the serving code. Joining RMC includes a spec PR to Pigeon; leaving RMC retires the spec in the next release.

### 2. Weights and serving: a ladder, chosen per model

Preloading weights is not one behavior. Three tiers:

- **Pull on demand** (current behavior). First classify triggers the download and device load. Fine for development; poor first-run experience (measured: 6GB download plus 13.6s load for Shieldstral on an M4 Max).
- **Warm pull.** A `pigeon pull <model>` command plus a `PIGEON_PRELOAD` setting that downloads weights at boot and optionally loads them to the device. Weights live on a volume, not in the image. Right tier for the small models: PolicyLM, NCII Prompt Guard, the PII classifier.
- **Serving sidecars.** Models that should never run in-process (gpt-oss-safeguard, CoPE-B-S1 in its SGLang container, anything needing vLLM continuous batching) ship as compose profiles: the serving container pinned to the model, the Pigeon spec's endpoint already pointing at it.

Weights do not get baked into the Pigeon image. Eleven models is tens of gigabytes; a volume plus checksummed pull beats image-per-model registry sprawl.

### 3. Org enablement and the consumer surfaces

On org creation, RMC specs are enabled by default with sensible settings, so `GET /v1/models` shows the full catalog immediately.

**Coop surface:** the coop-pigeon plugin turns the org's policies into rule subcategories, model cards render on the integration page, and reviewers see which model backs which signal.

**Osprey surface:** an Osprey UDF plugin calls `/v1/classify` from SML rules. Preloading matters twice here: the catalog tells rule authors which bases exist and what they are good at, and the runtime-policy path means an Osprey rule can carry its own policy text against any preloaded BYOP base with no registration step. For shared policies (the same rule meaning in both systems), Osprey references the same pre-bound policy ids Coop uses, so one authored policy drives both the review pipeline and the real-time stream.

**Any other tool:** the same HTTP API with an API token. A platform that uses neither Coop nor Osprey still gets the preloaded catalog, model cards, and policy packs; the consumer-fit metadata reads as call-pattern guidance (pipeline-tolerant vs real-time) rather than tool names.

The latency metadata is load-bearing for Osprey in a way it is not for Coop: a synchronous rule cannot wait 230ms per policy. Preloaded guidance should steer Osprey use toward the small fast models (PolicyLM class), the many-policies-per-call model (CoPE-B-S1), or batched GPU serving, and mark laptop-class in-process serving as Coop-pipeline-only.

### 4. Policy packs: the other half of day one

The model-community repo ships policy packs under `resources/`. Preloaded models without preloaded policies still leaves the hard authoring to the adopter. Pairing them closes the loop: pick a model, pick a policy pack, Pigeon seeds the pack as BYOP policies (the same flow the pilot PoC harness uses for its 94 policies), and the rule builder fills with ready subcategories. This is what makes "install Pigeon, have working safety signals in an afternoon" true.

## Metadata that must ride along

Each preloaded spec carries selection metadata, because the pilot latency work showed that serving shape, not model quality, decides whether per-policy scoring is viable:

- modality (text, image, audio) and languages validated
- latency class (per-call cost, and whether the model scores many policies in one call)
- deployment class (in-process, warm pull, sidecar/endpoint only)
- consumer fit: signal mode for Coop, runtime-policy/completion use for Osprey, or both; plus whether the model is fast enough for synchronous rule evaluation
- license and model-card URL
- recommended policy tiers (high-volume/low-severity vs nuanced vs crisis), seeded from partner guidance and refined by the per-policy evaluation harness

## Sequencing

1. Author the eight missing text-model specs; ship them in `modelspecs/` with the catalog metadata above, including consumer-fit labels.
2. Add `pigeon pull` and `PIGEON_PRELOAD`; document the volume layout in the Docker guide.
3. Ship compose profiles for the sidecar-class models (CoPE-B-S1, gpt-oss-safeguard).
4. Convert one model-community policy pack into a seedable pack as the reference pairing, exercised by both consumers: Coop rules via the plugin and Osprey SML rules via the UDF against the same policy ids.
5. Defer audio (voice-safety-classifier-v3) until classify carries audio input; decide whether Sentinel is a Pigeon runtime or out of scope.

## Open questions

- Where is the canonical home for spec files: Pigeon's repo (serving truth, proposed here) or per-partner folders in model-community with Pigeon vendoring them?
- For Osprey, is the default pattern runtime-policy (policy text lives in SML, maximum rule-author autonomy) or pre-bound policy ids (one authored policy shared with Coop, consistent versioning)? This is the design fork for the Osprey integration session.
- Do preloaded specs auto-update on Pigeon upgrade, or pin until an org opts in to the new version?
- Should the default org enablement include endpoint-only models whose sidecars are not running, shown as "available, needs serving" rather than hidden?
