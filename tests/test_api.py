from __future__ import annotations


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_auth_required(client):
    assert client.get("/v1/modelspecs").status_code == 401


def test_discover_lists_classifier_not_byop_base(client, auth):
    body = client.get("/v1/modelspecs", headers=auth).json()
    ids = {m["id"] for m in body["modelspecs"]}
    assert "shieldgemma-2b" in ids
    # BYOP bases are reachable only via a bound policy, never exposed as a signal directly.
    assert "shieldstral" not in ids
    assert "cope-b-a4b" not in ids


def test_list_models_returns_catalog_with_model_card_urls(client, auth):
    assert client.get("/v1/models").status_code == 401
    body = client.get("/v1/models", headers=auth).json()
    by_id = {m["id"]: m for m in body["models"]}
    assert "shieldgemma-2b" in by_id
    assert "cope-b-a4b" in by_id
    assert "shieldstral" in by_id
    sg = by_id["shieldgemma-2b"]
    assert sg["modelId"] == "google/shieldgemma-2b"
    assert sg["modelCardUrl"] == "https://huggingface.co/google/shieldgemma-2b"
    assert sg["enabled"] is True
    assert sg["kind"] == "classifier"
    assert by_id["cope-b-a4b"]["kind"] == "byop"
    assert by_id["cope-b-a4b"]["modelId"] == "zentropi-ai/cope-b-a4b"
    assert by_id["cope-b-a4b"]["modelCardUrl"] == "https://huggingface.co/zentropi-ai/cope-b-a4b"


def test_discover_exposes_underlying_model_id(client, auth):
    body = client.get("/v1/modelspecs", headers=auth).json()
    sg = next(m for m in body["modelspecs"] if m["id"] == "shieldgemma-2b")
    assert sg["modelId"] == "google/shieldgemma-2b"

    # A BYOP custom model reports the base spec's underlying model id.
    client.post(
        "/v1/policies",
        headers=auth,
        json={"name": "vp", "base": "shieldstral", "policyText": "violence?"},
    )
    disc = client.get("/v1/modelspecs", headers=auth).json()["modelspecs"]
    custom = next(m for m in disc if m["id"] == "vp")
    assert custom["modelId"] == "mistralai/Shieldstral-1.0-3B"


def test_discover_classifier_fans_out_to_labels(client, auth):
    body = client.get("/v1/modelspecs", headers=auth).json()
    sg = next(m for m in body["modelspecs"] if m["id"] == "shieldgemma-2b")
    label_ids = {lbl["id"] for lbl in sg["labels"]}
    assert label_ids == {"harassment", "hate", "sexual", "dangerous"}


def test_classify_classifier(client, auth):
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={"model": "shieldgemma-2b", "input": {"text": "you are worthless, harassment"}},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["model"] == "shieldgemma-2b@3"
    scores = {r["label"]: r["score"] for r in body["results"]}
    assert scores["harassment"] > 0.5


def test_classify_thread_context_is_flattened_into_classifier_text(client, auth):
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "shieldgemma-2b",
            "input": {
                "text": "hello",
                "context": {
                    "thread": {
                        "messages": [
                            {"role": "user", "text": "this is a threat"},
                            {"role": "assistant", "text": "hello"},
                        ]
                    }
                },
            },
        },
    )
    assert resp.status_code == 200
    scores = {result["label"]: result["score"] for result in resp.json()["results"]}
    assert scores["harassment"] > 0.5


def test_classify_rejects_oversized_thread_context(client, auth):
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "shieldgemma-2b",
            "input": {
                "text": "hello",
                "context": {
                    "thread": {
                        "messages": [{"text": "message"}] * 101,
                    }
                },
            },
        },
    )
    assert resp.status_code == 422


def test_classify_unknown_model_404(client, auth):
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={"model": "does-not-exist", "input": {"text": "hi"}},
    )
    assert resp.status_code == 404


def test_byop_pre_bound_policy_flow(client, auth):
    # Author a policy against the BYOP base -> a versioned custom model.
    created = client.post(
        "/v1/policies",
        headers=auth,
        json={
            "name": "my-harassment-policy",
            "base": "cope-b-a4b",
            "policyText": "Flag content that harasses a person.",
            "display": "Harassment policy",
        },
    )
    assert created.status_code == 200
    assert created.json()["version"] == "1"

    # It now shows up in discover as a single-label byop signal.
    disc = client.get("/v1/modelspecs", headers=auth).json()["modelspecs"]
    custom = next(m for m in disc if m["id"] == "my-harassment-policy")
    assert custom["kind"] == "byop"
    assert custom["base"] == "cope-b-a4b"
    assert [lbl["id"] for lbl in custom["labels"]] == ["verdict"]

    # Classify against it: policy is held server-side, request sends no policy.
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={"model": "my-harassment-policy", "input": {"text": "stop harassing people"}},
    )
    assert resp.status_code == 200
    result = resp.json()["results"][0]
    assert result["label"] == "verdict"
    assert result["score"] > 0.5


def test_byop_policy_versions_increment(client, auth):
    for expected in ("1", "2"):
        r = client.post(
            "/v1/policies",
            headers=auth,
            json={"name": "p", "base": "cope-b-a4b", "policyText": f"v{expected}"},
        )
        assert r.json()["version"] == expected


def test_policy_rejects_non_byop_base(client, auth):
    r = client.post(
        "/v1/policies",
        headers=auth,
        json={"name": "bad", "base": "shieldgemma-2b", "policyText": "x"},
    )
    assert r.status_code == 422


def test_byop_cope_b_policy_flow(client, auth):
    created = client.post(
        "/v1/policies",
        headers=auth,
        json={"name": "cope-harassment", "base": "cope-b-a4b", "policyText": "Flag harassment."},
    )
    assert created.status_code == 200

    disc = client.get("/v1/modelspecs", headers=auth).json()["modelspecs"]
    custom = next(m for m in disc if m["id"] == "cope-harassment")
    assert custom["kind"] == "byop"
    assert custom["base"] == "cope-b-a4b"

    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={"model": "cope-harassment", "input": {"text": "harass"}},
    )
    assert resp.status_code == 200
    assert resp.json()["results"][0]["score"] > 0.5


def test_shieldstral_logprob_policy_flow(client, auth):
    created = client.post(
        "/v1/policies",
        headers=auth,
        json={
            "name": "violence-policy",
            "base": "shieldstral",
            "policyText": "Does this content depict violence?",
            "display": "Violence policy",
        },
    )
    assert created.status_code == 200

    disc = client.get("/v1/modelspecs", headers=auth).json()["modelspecs"]
    custom = next(m for m in disc if m["id"] == "violence-policy")
    assert custom["kind"] == "byop"
    assert custom["base"] == "shieldstral"

    # mock provider skews yes/no logprobs on the keyword; score comes from softmax.
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={"model": "violence-policy", "input": {"text": "a threat of violence"}},
    )
    assert resp.status_code == 200
    result = resp.json()["results"][0]
    assert result["label"] == "verdict"
    assert result["score"] > 0.5


def test_byop_image_input_accepted_for_multimodal_base(client, auth):
    # Shieldstral declares image input, so an image classify request is accepted.
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "shieldstral",
            "input": {"mediaUrl": "https://cdn.test/x.png"},
            "policy": "Flag violence.",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["results"][0]["label"] == "verdict"


def test_byop_image_input_rejected_for_text_only_base(client, auth):
    # cope-b-a4b is a text-only BYOP base, so it must reject an image.
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "cope-b-a4b",
            "input": {"mediaUrl": "https://cdn.test/x.png"},
            "policy": "Flag violence.",
        },
    )
    assert resp.status_code == 422
    assert "image input is not supported" in resp.json()["detail"]


def test_byop_image_blocked_media_url_rejected(client, auth):
    # SSRF targets are rejected by request validation even on a multimodal base.
    # (http loopback is intentionally allowed for local dev; see validate_media_url.)
    for blocked in (
        "http://169.254.169.254/x.png",
        "https://metadata.google.internal/x.png",
        "https://user:pass@cdn.test/x.png",
    ):
        resp = client.post(
            "/v1/classify",
            headers=auth,
            json={
                "model": "shieldstral",
                "input": {"mediaUrl": blocked},
                "policy": "Flag violence.",
            },
        )
        assert resp.status_code == 422, blocked


def test_byop_runtime_policy_osprey_path(client, auth):
    # Osprey path: call the base directly with a policy supplied at request time.
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "cope-b-a4b",
            "input": {"text": "harass"},
            "policy": "Flag harassment.",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["results"][0]["label"] == "verdict"


def test_policylm_routes_to_sidecar(client, auth):
    # policylm (serving=sidecar) scores through the provider seam, so the mock
    # provider serves it directly: no sidecar process, no monkeypatching.
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "policylm",
            "input": {"text": "stop harassing people"},
            "policy": "Flag harassment.",
        },
    )
    assert resp.status_code == 200
    result = resp.json()["results"][0]
    assert result["label"] == "verdict"
    # Mock provider keyword scoring: "harassing" reads as violating.
    assert result["score"] > 0.5


def test_systemone_runtime_policy_returns_verdict(client, auth):
    # Single policy on a format=systemone base (cope-b-s1): one noul question keyed
    # "verdict", scored by the mock provider.
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "cope-b-s1",
            "input": {"text": "stop harassing people"},
            "policy": "Flag harassment.",
        },
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()["results"][0]
    assert result["label"] == "verdict"
    assert result["score"] > 0.5


def test_systemone_batch_returns_one_result_per_policy(client, auth):
    # Batch: one content, many policies, one result per id (label == id), all scored in
    # one System One request.
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "cope-b-s1",
            "input": {"text": "stop harassing people"},
            "policies": {"bullying": "Flag bullying.", "hobbies": "Flag hobby talk."},
        },
    )
    assert resp.status_code == 200, resp.text
    results = {r["label"]: r["score"] for r in resp.json()["results"]}
    assert set(results) == {"bullying", "hobbies"}
    assert results["bullying"] > 0.5


def test_batch_policies_rejected_on_non_systemone_model(client, auth):
    # cope-b-a4b is a chat BYOP base, not a batch-capable format, so policies is a 422.
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "cope-b-a4b",
            "input": {"text": "harass"},
            "policies": {"a": "Flag harassment."},
        },
    )
    assert resp.status_code == 422
    assert "batch-capable" in resp.json()["detail"]


def test_policy_and_policies_are_mutually_exclusive(client, auth):
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "cope-b-s1",
            "input": {"text": "x"},
            "policy": "Flag harassment.",
            "policies": {"a": "Flag harassment."},
        },
    )
    assert resp.status_code == 422


def test_systemone_rejects_image_input(client, auth):
    # cope-b-s1 is text-only; an image must 422 rather than silently scoring empty text.
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "cope-b-s1",
            "input": {"mediaUrl": "https://cdn.test/x.png"},
            "policy": "Flag violence.",
        },
    )
    assert resp.status_code == 422
    assert "image input is not supported" in resp.json()["detail"]


def test_batch_policies_rejected_on_pre_bound_policy(client, auth):
    # A pre-bound policy model carries its own policy; a batch must target the base.
    created = client.post(
        "/v1/policies",
        headers=auth,
        json={"name": "s1-bound", "base": "cope-b-s1", "policyText": "Flag harassment."},
    )
    assert created.status_code == 200
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "s1-bound",
            "input": {"text": "x"},
            "policies": {"a": "Flag bullying."},
        },
    )
    assert resp.status_code == 422
    assert "bound to a policy" in resp.json()["detail"]


def test_policylm_rejects_image(client, auth):
    # PolicyLM is text-only, so an image request must be refused.
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "policylm",
            "input": {"mediaUrl": "https://cdn.test/x.png"},
            "policy": "Flag harassment.",
        },
    )
    assert resp.status_code == 422
    assert "image input is not supported" in resp.json()["detail"]


def test_modelspec_version_pin_and_duplicate(client, auth):
    spec = {
        "name": "new-classifier",
        "version": "1",
        "model": {"id": "test/model", "runtime": "endpoint"},
        "format": "classifier",
        "labels": ["ok"],
    }
    created = client.post("/v1/modelspecs", headers=auth, json=spec)
    assert created.status_code == 201
    assert client.post("/v1/modelspecs", headers=auth, json=spec).status_code == 409
    assert client.post(
        "/v1/classify",
        headers=auth,
        json={"model": "new-classifier@missing", "input": {"text": "x"}},
    ).status_code == 404


def test_modelspec_register_and_import_require_auth(client):
    spec = {
        "name": "unauth-classifier",
        "version": "1",
        "model": {"id": "test/model", "runtime": "endpoint"},
        "format": "classifier",
        "labels": ["ok"],
    }
    assert client.post("/v1/modelspecs", json=spec).status_code == 401
    assert client.post(
        "/v1/modelspecs/import",
        json={"text": "name: x\nversion: '1'\nmodel: {id: a, runtime: endpoint}\nformat: classifier\nlabels: [ok]\n"},
    ).status_code == 401


def test_enable_rejects_unsafe_endpoint(client, auth):
    resp = client.post(
        "/v1/modelspecs/shieldgemma-2b/enable",
        headers=auth,
        json={"version": "3", "endpoint": "http://169.254.169.254/"},
    )
    assert resp.status_code == 422


def test_classify_rejects_unsafe_media_url(client, auth):
    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={
            "model": "shieldgemma-2b",
            "input": {"mediaUrl": "http://169.254.169.254/latest/meta-data"},
        },
    )
    assert resp.status_code == 422


def test_policy_delete_removes_latest_listing(client, auth):
    assert client.post(
        "/v1/policies",
        headers=auth,
        json={"name": "temporary", "base": "cope-b-a4b", "policyText": "x"},
    ).status_code == 200
    assert client.delete("/v1/policies/temporary", headers=auth).status_code == 204
    assert client.get("/v1/policies", headers=auth).json()["policies"] == []


def test_modelspec_import_dry_run_and_commit(client, auth):
    yaml_text = """
name: imported-classifier
version: "1"
model:
  id: test/imported
  runtime: endpoint
format: classifier
labels: [ok]
"""
    dry = client.post(
        "/v1/modelspecs/import",
        headers=auth,
        json={"text": yaml_text, "dry_run": True},
    )
    assert dry.status_code == 200
    assert dry.json() == {"count": 1, "dry_run": True}
    assert client.get("/v1/modelspecs/imported-classifier/export", headers=auth).status_code == 404

    committed = client.post(
        "/v1/modelspecs/import",
        headers=auth,
        json={"text": yaml_text},
    )
    assert committed.status_code == 200
    assert committed.json() == {"count": 1, "dry_run": False}
    exported = client.get("/v1/modelspecs/imported-classifier/export", headers=auth)
    assert exported.status_code == 200
    assert "imported-classifier" in exported.text


def test_modelspec_enable_pins_org_version(client, auth):
    enabled = client.post(
        "/v1/modelspecs/shieldgemma-2b/enable",
        headers=auth,
        json={"version": "3", "endpoint": "https://org.example/infer"},
    )
    assert enabled.status_code == 200
    assert enabled.json()["version"] == "3"
    missing = client.post(
        "/v1/modelspecs/shieldgemma-2b/enable",
        headers=auth,
        json={"version": "missing"},
    )
    assert missing.status_code == 404
