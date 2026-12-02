# New session prompt: connect Osprey to Pigeon (pilot PoC)

Paste everything below into a fresh Claude Code session started in ~/ROOST/osprey.

---

Connect Osprey to Pigeon for the pilot-platform PoC: an SML UDF that scores content
against Pigeon-served open-model policies, usable in Osprey rules.

START BY READING:
- /Users/julietshen/.claude/projects/-Users-julietshen-ROOST-coop/memory/project_open_model_poc_branch_map.md
  (full PoC state: Coop side is done; this lives in the coop session's memory,
  which an osprey-rooted session does not load automatically — read the file)
- osprey/AGENTS.md (authoritative: uv, docker compose, protobuf, test commands)
- pigeon/tests/test_api.py — especially test_byop_runtime_policy_osprey_path:
  Pigeon already has the Osprey-flavored API (POST /v1/classify with a base
  model + policy text supplied at request time, no pre-registration needed)
- pigeon/scratch/README.md (the end-to-end pilot PoC this extends)

CRITICAL NAME COLLISION — DO NOT CONFUSE:
- osprey_coordinator/src/pigeon/, osprey_worker/src/osprey/worker/lib/pigeon/,
  and proto/osprey/rpc/pigeon/ are an UNRELATED internal gRPC framework that
  predates ROOST's Pigeon (health/metrics/middleware plumbing). Do not modify
  it, do not import from it, and name the new integration to avoid ambiguity
  (e.g. "pigeon_models" or "open_model" plugin, not "pigeon").

WHERE THINGS ARE:
- Pigeon repo: ~/ROOST/pigeon, currently on branch store-migrations-pool
  (DB-backed orgs/tokens, Docker packaging, GET /v1/models catalog). The
  scratch-poc branch holds the pilot harness: 94 compiled policies,
  seed.py, per-policy routing, latency results. Dev mode: PIGEON_ENV=development
  PIGEON_PROVIDER=mock uv run pigeon → port 8900, auth "Bearer dev-token".
  PIGEON_PROVIDER=router serves real models (Shieldstral weights are already
  in the HF cache; load ~14s; ~230ms/classify on this M4 Max).
- Osprey repo: ~/ROOST/osprey on main with a DIRTY working tree (modified
  example_rules/main.sml, untracked files) — leave unrelated changes alone,
  work on a new branch.
- Coop side of the PoC is complete and pushed to coop-embargo (do NOT push
  coop to origin): 94 policies as Coop rule subcategories via the coop-pigeon
  plugin, 173 enforcement rules, verified live. Osprey is the second consumer.

THE WORK:
1. Investigate Osprey's UDF/plugin system first (pluggy-based; the
   Bluesky/ATProto example plugins show the pattern) and how example_rules
   call UDFs. Produce a short plan before coding.
2. Build a UDF plugin that calls Pigeon's /v1/classify over HTTP:
   - decide with me: runtime-policy per call (model=<base>, policy=<text> —
     the path Pigeon's own tests call "the Osprey path") vs pre-bound policy
     signals (model=<policy-id>, what Coop uses; the 94 pilot policies are
     already seeded on the scratch-poc pigeon DB). Lay out trade-offs
     (latency, rule ergonomics, where policy text lives vs SML) and ask.
   - config via env (PIGEON_URL, PIGEON_TOKEN); timeouts + clear errors;
     one HTTP call per (content, policy) — note Osprey is sync rule eval,
     so per-call latency budget matters (we measured 230ms real / <1ms mock).
3. Write example SML rules for pilot-platform comments using the UDF: score a
   policy, apply a label above threshold (mirror the Coop tiering: ≥0.9
   act, ≥0.6 review-ish label). Validate with osprey-cli push-rules --dry-run
   (the osprey-validate skill / osprey-rule agents can help).
4. Verify: pigeon running with mock provider + the seeded pilot policies
   (git checkout scratch-poc in pigeon, or re-seed: uv run python
   scratch/seed.py), then run an event through Osprey locally (docker
   compose; AGENTS.md has the commands) and show the label applied.
5. If time: measure per-event latency through Osprey with mock and with
   PIGEON_PROVIDER=router (real Shieldstral), and append results to
   pigeon/scratch/latency-results.md for the PoC write-up.

CONVENTIONS / CONSTRAINTS:
- osprey/AGENTS.md governs; uv for Python, work one increment at a time,
  verify each increment (pytest + osprey-cli dry-run) before committing.
- Commit on a feature branch in osprey; do NOT push anywhere without asking
  me (osprey origin is public).
- Check in with me at design forks — especially the runtime-policy vs
  pre-bound decision in step 2 before coding it.
- Docker backing services for coop may be running; osprey has its own
  compose stack. Don't tear down coop's containers.

GOAL FOR THE SESSION: the design decision resolved, a working Pigeon UDF
plugin with example pilot rules, validated end to end locally (event in →
Pigeon score → SML rule fires → label applied), committed on an osprey branch.
