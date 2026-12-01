"""The shipped RMC model specs: every yaml validates, discovery classifies each
one correctly, and the BYOP flows work end to end on the mock provider."""
from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from pigeon.classify import build_prompt
from pigeon.modelspecs import ModelSpec

MODELSPECS = sorted((Path(__file__).parent.parent / "modelspecs").glob("*.yaml"))


@pytest.mark.parametrize("path", MODELSPECS, ids=lambda p: p.stem)
def test_shipped_spec_validates(path):
    spec = ModelSpec.model_validate(yaml.safe_load(path.read_text()))
    assert spec.name
    assert spec.mode == "signal"


def test_fixed_classifiers_are_discoverable(client, auth):
    body = client.get("/v1/modelspecs", headers=auth).json()
    ids = {m["id"] for m in body["modelspecs"]}
    for classifier in (
        "mila-suicide-prevention",
        "ncii-prompt-guard",
        "roblox-pii-classifier",
    ):
        assert classifier in ids, classifier
    pii = next(m for m in body["modelspecs"] if m["id"] == "roblox-pii-classifier")
    assert {lbl["id"] for lbl in pii["labels"]} == {
        "privacy_asking_for_pii",
        "privacy_giving_pii",
        "directing_users_off_platform",
    }


def test_byop_bases_are_not_listed_directly(client, auth):
    body = client.get("/v1/modelspecs", headers=auth).json()
    ids = {m["id"] for m in body["modelspecs"]}
    for base in ("sea-lion-guard", "gpt-oss-safeguard", "cope-b-s1"):
        assert base not in ids, base


@pytest.mark.parametrize("base", ["sea-lion-guard", "gpt-oss-safeguard", "cope-b-s1"])
def test_byop_policy_flow_on_new_bases(client, auth, base):
    created = client.post(
        "/v1/policies",
        headers=auth,
        json={
            "name": f"{base}-harassment",
            "base": base,
            "policyText": "Flag content that harasses a person.",
        },
    )
    assert created.status_code == 200, created.text

    resp = client.post(
        "/v1/classify",
        headers=auth,
        json={"model": f"{base}-harassment", "input": {"text": "stop harassing people"}},
    )
    assert resp.status_code == 200, resp.text
    result = resp.json()["results"][0]
    assert result["label"] == "verdict"
    assert result["score"] > 0.5


def test_system_template_carries_policy():
    spec = ModelSpec.model_validate(
        yaml.safe_load(
            (Path(__file__).parent.parent / "modelspecs" / "gpt-oss-safeguard.yaml").read_text()
        )
    )
    messages = build_prompt(spec, text="some content", policy="No harassment.")
    assert messages[0]["role"] == "system"
    assert "No harassment." in messages[0]["content"]
    assert "{{policy}}" not in messages[0]["content"]
    assert messages[1] == {"role": "user", "content": "some content"}
