# Preloaded safety models: how it would work, and whether it's feasible

A plain-language companion to the engineering draft (`rmc-preloaded-models.md`). Written for a mixed audience.

## The idea in one paragraph

Pigeon is ROOST's service for running open safety models. It answers one question all day, over an ordinary web connection: "does this piece of content break this rule, and how confident are you?" Anything can ask it that question: Coop (ROOST's review tool), Osprey (ROOST's real-time rules engine), or a platform's own systems. The ROOST Model Community (RMC) has eleven models from eight partners: Mistral, OpenAI, Roblox, Zentropi, Mila, Musubi Labs, AI Singapore, and Hugging Face. Today, using any one of them requires specialist setup work that every adopter repeats from scratch. "Preloaded" means Pigeon ships with all of them already set up: a catalog you browse, not a kit you assemble. Pair that with ready-made policy packs and a platform goes from "installed Pigeon" to "working safety signals" in an afternoon.

## How it would work

**For the adopter, the experience is:**

1. Install Pigeon (one Docker command; the packaging already exists).
2. Open the catalog. All eleven RMC models are listed with their documentation, what languages they cover, whether they handle images, how fast they are, and what kinds of rules they judge well.
3. Pick models and a policy pack (starter rule sets the Model Community publishes for common safety areas). Pigeon loads the rules into the chosen models.
4. Connect your tools. In Coop, every policy appears in the rule builder as something you can write enforcement rules against: auto-action at high confidence, route to a review queue at medium confidence. In Osprey, ROOST's real-time rules engine, the same models and policies are callable from streaming rules that react the moment content arrives. And because Pigeon is an ordinary web service, a platform's own systems, or tools that aren't ROOST's at all, can ask it the same questions. One catalog serves all of them, and a policy authored once can drive every consumer.

**Behind the scenes, three things make that possible:**

- **A recipe per model.** Each model needs to be asked questions in its own format and answers in its own shape. Pigeon stores that knowledge as a small "model spec" file, written once by people who know the model, shipped with the product. This is the heart of preloading: the specialist work moves into the product instead of being redone by every adopter.
- **A download-and-serve plan per model.** Small models (1 to 3 billion parameters) download on demand or at install time and run on the adopter's own machine. Large models ship as a ready-made configuration that stands up a proper model server next to Pigeon. Nothing is bundled into giant downloads; weights are fetched once and cached.
- **Default enablement.** A new organization sees the whole catalog turned on with sensible defaults, rather than an empty list.

## Is it feasible?

Short answer: yes. Most of the machinery already exists and has been demonstrated end to end. The remaining work is mostly authoring and packaging, not invention.

**What is already built and proven (from the pilot-platform proof of concept and current Pigeon):**

- The spec mechanism works today. Pigeon already ships three model specs and imports them automatically on first boot; the catalog endpoint with model documentation links is merged.
- The full pipeline has run for real. The pilot platform's 94 policies were compiled, loaded into Pigeon, surfaced in Coop's rule builder, and drove live enforcement: a violating comment was auto-hidden with strike points, review queues filled by policy area, and image content triggered rules through the same path.
- A real model ran through the whole chain on a laptop. Shieldstral (3B parameters) judged policies at about 230ms per call on a MacBook, no GPU server, no cloud.
- The policy-pack pattern is demonstrated: the pilot harness that turned a policy document into 94 working signals is exactly the flow a published policy pack would use.

**What is real work, but well-understood:**

- Writing the eight missing specs. Each is a few days of work including testing against the actual model, and benefits from partner review. The one surprise we hit (PolicyLM needing a newer library version than Pigeon uses, solved with a small wrapper) is the typical shape of this work: annoying, not hard.
- A "pull" command and install-time download option, plus ready-made server configurations for the two large models. Standard packaging work, weeks not months across the list.
- The Osprey connection. Coop's connection is built and verified; Osprey's is scoped but not yet built. The groundwork is in place on Pigeon's side (the request style Osprey needs, where a rule supplies its own policy text, already exists and is covered by Pigeon's tests), so the remaining work is the Osprey-side plug-in and example rules.

**What needs honest caveats:**

- **Two of the eleven don't fit yet.** Roblox's Sentinel is a software library, not a servable model, and the voice safety classifier needs audio support Pigeon doesn't have. Ship nine, mark two as coming.
- **Scale changes the hardware story.** Our measurements show the bottleneck isn't any single model call; it's that checking one comment against 94 policies means 94 calls. On a laptop that's about 22 seconds per comment: fine for a pilot or a low-volume community, not for a large platform's traffic. Production volume needs either a GPU server that batches requests (published numbers: 22 to 35ms per message for PolicyLM on common GPUs) or a model built to judge many policies in one call (Zentropi's CoPE-B-S1 does exactly this). Preloading should carry that guidance on each model's catalog entry so adopters pick the right deployment for their size.
- **Real-time use raises the bar further.** Osprey evaluates rules while content is in flight, so it needs answers in tens of milliseconds, not hundreds. That doesn't change feasibility, it changes which catalog entries say "suitable for real-time": the small fast models, the one-call-many-policies model, or GPU-served deployments. The catalog labeling each model for pipeline use (Coop), real-time use (Osprey), or both is part of the preload work.
- **Thresholds need tuning per model.** Real models score differently than placeholders; our test showed a borderline case scoring below the generic action threshold. The policy packs should ship with per-model starting thresholds, derived from evaluation runs, and adopters should expect a calibration pass. This is normal practice, not a defect.
- **Maintenance is a commitment.** Models update; specs must track versions, and the catalog needs an owner. The natural governance is already in place: the Model Community decides who is in the catalog, Pigeon maintains how each one runs.

**What it costs an adopter to run:**

- Pilot / small community: one ordinary server or even a laptop; small models only; no GPU.
- Production at moderate scale: one cloud GPU (the class used in the published PolicyLM numbers) serving the whole catalog's text models.
- Large scale or strict latency: a batching model server, or the one-call-many-policies model, which is the configuration the preload work should make the default recommendation.

## Bottom line

Preloading is less a new system than a packaging decision: move the per-model expertise into the product, pair it with the policy packs the community already publishes, and label each model with honest deployment guidance. Every load-bearing piece has already run end to end at least once. The open questions are ownership questions (where specs live, how updates roll out), not technical unknowns.

It also widens who ROOST can serve. Coop and Osprey are the showcase integrations, but a preloaded Pigeon is useful to any platform that can call a web service, including ones that keep their existing review tools. That makes it a standalone on-ramp to the Model Community, not just a feature of ROOST's own stack.
