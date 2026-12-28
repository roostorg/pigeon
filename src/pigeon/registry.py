from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional, cast

from .inference_config import InferenceConfig
from .modelspecs import ModelSpec
from .schemas import LabelSpec, ModelCatalogEntry, ModelSpecSummary
from .store import StoreProtocol

ModelKind = Literal["classifier", "byop", "completion"]


@dataclass
class Resolved:
    modelspec: ModelSpec
    version: str
    bound_policy: Optional[str]
    credential_ref: Optional[str] = None
    call_config: InferenceConfig | None = None


def _call_config(binding: dict | None) -> InferenceConfig | None:
    config = (binding or {}).get("call_config")
    return InferenceConfig.model_validate(config) if config is not None else None


def _titlecase(label: str) -> str:
    return label.replace("_", " ").replace("-", " ").strip().title()


class Registry:
    """Turns per-org modelspecs + policies into the signal list a consumer sees,
    and resolves a model reference ("name" or "name@version") to something callable."""

    def __init__(self, store: StoreProtocol):
        self.store = store

    def ensure_defaults(self, org_id: str) -> None:
        """Seed the org catalog if empty, then bind every spec when unbound."""
        self.store.ensure_org_catalog(org_id)
        if not self.store.enabled_bindings(org_id):
            for row in self.store.modelspec_versions(org_id):
                self.store.enable(org_id, row["name"], row["version"])

    def list_signals(self, org_id: str) -> list[ModelSpecSummary]:
        self.ensure_defaults(org_id)
        summaries: list[ModelSpecSummary] = []

        # Fixed-label classifiers are exposed directly. BYOP bases are exposed only through
        # bound policies (below); completion models are Osprey-only and not signals.
        for binding in self.store.enabled_bindings(org_id):
            name = binding["model_name"]
            mf = self.store.get_modelspec(org_id, name, binding["spec_version"])
            if mf is not None and mf.kind == "classifier":
                summaries.append(self._classifier_summary(mf))

        for pol in self.store.latest_policies(org_id):
            base = self.store.get_modelspec(org_id, pol["base"], pol.get("base_version"))
            if base is None:
                continue
            binding = self.store.get_binding(org_id, pol["base"])
            if binding and binding.get("endpoint"):
                base = base.model_copy(deep=True)
                base.model.endpoint = binding["endpoint"]
            summaries.append(
                ModelSpecSummary(
                    id=pol["name"],
                    version=str(pol["version"]),
                    kind="byop",
                    base=pol["base"],
                    modelId=base.model.id,
                    inputTypes=list(base.input_types),
                    labels=[LabelSpec(id="verdict", display=pol["display"])],
                )
            )
        return summaries

    def list_models(self, org_id: str) -> list[ModelCatalogEntry]:
        """List every available model spec in the org catalog (not just Coop signals)."""
        self.ensure_defaults(org_id)
        enabled = {
            row["model_name"]: row
            for row in self.store.enabled_bindings(org_id)
        }
        # Latest version per name (modelspec_versions is ordered by created_at).
        latest_by_name: dict[str, ModelSpec] = {}
        versions_by_name: dict[str, list[str]] = {}
        for row in self.store.modelspec_versions(org_id):
            spec = self.store.get_modelspec(org_id, row["name"], row["version"])
            if spec is not None:
                latest_by_name[spec.name] = spec
                versions_by_name.setdefault(spec.name, []).append(spec.version)

        entries: list[ModelCatalogEntry] = []
        for name in sorted(latest_by_name):
            spec = latest_by_name[name]
            binding = enabled.get(name)
            if binding is not None:
                pinned = self.store.get_modelspec(
                    org_id, name, binding["spec_version"]
                )
                if pinned is not None:
                    spec = pinned
            entries.append(
                ModelCatalogEntry(
                    id=spec.name,
                    version=spec.version,
                    versions=versions_by_name.get(name, [spec.version]),
                    kind=cast(ModelKind, spec.kind),
                    modelId=spec.model.id,
                    modelCardUrl=spec.model_card_url,
                    runtime=spec.model.runtime,
                    inputTypes=list(spec.input_types),
                    enabled=binding is not None,
                    endpoint=binding.get("endpoint") if binding else None,
                    credentialRef=binding.get("credential_ref") if binding else None,
                    labels=list(spec.labels),
                    callConfig=_call_config(binding),
                )
            )
        return entries

    def _classifier_summary(self, mf: ModelSpec) -> ModelSpecSummary:
        labels = [LabelSpec(id=lbl, display=_titlecase(lbl)) for lbl in mf.labels]
        return ModelSpecSummary(
            id=mf.name,
            version=mf.version,
            kind="classifier",
            modelId=mf.model.id,
            inputTypes=list(mf.input_types),
            labels=labels,
        )

    def resolve(self, org_id: str, model_ref: str) -> Resolved:
        self.store.ensure_org_catalog(org_id)
        name, _, version = model_ref.partition("@")

        pol = self.store.get_policy(org_id, name, int(version) if version.isdigit() else None)
        if pol is not None:
            base = self.store.get_modelspec(org_id, pol["base"], pol.get("base_version"))
            if base is None:
                raise KeyError(
                    f"base model spec '{pol['base']}' not found for policy '{name}'"
                )
            binding = self.store.get_binding(org_id, pol["base"])
            if binding and binding.get("endpoint"):
                base = base.model_copy(deep=True)
                base.model.endpoint = binding["endpoint"]
            return Resolved(
                modelspec=base,
                version=str(pol["version"]),
                bound_policy=pol["policy_text"],
                credential_ref=binding.get("credential_ref") if binding else None,
                call_config=_call_config(binding),
            )

        binding = self.store.get_binding(org_id, name)
        mf = self.store.get_modelspec(
            org_id, name, version or (binding or {}).get("spec_version")
        )
        if mf is None:
            raise KeyError(f"unknown model '{name}'")
        if version and mf.version != version:
            raise KeyError(f"unknown model '{model_ref}'")
        if binding and binding.get("endpoint"):
            mf = mf.model_copy(deep=True)
            mf.model.endpoint = binding["endpoint"]
        return Resolved(
            modelspec=mf,
            version=mf.version,
            bound_policy=None,
            credential_ref=binding.get("credential_ref") if binding else None,
            call_config=_call_config(binding),
        )
