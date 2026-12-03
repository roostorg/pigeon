from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .modelspecs import ModelSpec
from .urls import validate_inference_endpoint, validate_media_url

# ---- Discover (GET /v1/modelspecs) ----


class LabelSpec(BaseModel):
    id: str
    display: str
    valueType: Literal["score"] = "score"


class ModelSpecSummary(BaseModel):
    id: str
    version: str
    kind: Literal["classifier", "byop", "completion"]
    base: Optional[str] = None
    # Underlying model id (e.g. a HuggingFace "owner/repo"), so consumers can load
    # the real model card. For BYOP customs this is the base spec's model id.
    modelId: Optional[str] = None
    inputTypes: list[str]
    labels: list[LabelSpec]


class ModelSpecsResponse(BaseModel):
    modelspecs: list[ModelSpecSummary]


# ---- Catalog (GET /v1/models) ----


class ModelCatalogEntry(BaseModel):
    """One available model spec in the caller's org catalog."""

    id: str
    version: str
    kind: Literal["classifier", "byop", "completion"]
    # Underlying model id from the modelspec (provider-specific).
    modelId: str
    # Optional public model-card URL from the modelspec (`model_card_url`), if set.
    modelCardUrl: Optional[str] = None
    runtime: str
    inputTypes: list[str]
    enabled: bool
    labels: list[str] = Field(default_factory=list)


class ModelsResponse(BaseModel):
    models: list[ModelCatalogEntry]


class ModelSpecCreate(ModelSpec):
    model_config = ConfigDict(extra="forbid")


class ModelSpecEnable(BaseModel):
    version: str
    endpoint: Optional[str] = None
    credential_ref: Optional[str] = None

    @field_validator("endpoint")
    @classmethod
    def _validate_endpoint(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return None
        return validate_inference_endpoint(value)


class ModelSpecImport(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)
    dry_run: bool = False


# ---- Classify (POST /v1/classify) ----


class ThreadMessage(BaseModel):
    role: Optional[str] = Field(default=None, max_length=64)
    text: str = Field(min_length=1, max_length=10_000)

    @field_validator("role", "text")
    @classmethod
    def reject_null_bytes(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and "\x00" in value:
            raise ValueError("context values must not contain null bytes")
        return value


class ThreadContext(BaseModel):
    messages: list[ThreadMessage] = Field(default_factory=list, max_length=100)


class ClassifyContext(BaseModel):
    thread: Optional[ThreadContext] = None


class ClassifyInput(BaseModel):
    text: Optional[str] = None
    mediaUrl: Optional[str] = None
    context: Optional[ClassifyContext] = None

    @field_validator("mediaUrl")
    @classmethod
    def _validate_media_url(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return None
        return validate_media_url(value)


class ClassifyRequest(BaseModel):
    model: str
    input: ClassifyInput
    policy: Optional[str] = None
    # Batch scoring: a map of {policy_id: policy_text}. A batch-capable format (System
    # One) scores the content against every policy in one request and returns one result
    # per id (label == the id). Mutually exclusive with `policy`.
    policies: Optional[dict[str, str]] = None

    @field_validator("policies")
    @classmethod
    def _validate_policies(
        cls, value: Optional[dict[str, str]]
    ) -> Optional[dict[str, str]]:
        if value is not None and not value:
            raise ValueError("policies must not be empty when provided")
        return value

    @model_validator(mode="after")
    def _one_policy_form(self) -> "ClassifyRequest":
        if self.policy is not None and self.policies is not None:
            raise ValueError("pass either `policy` or `policies`, not both")
        return self


class ClassifyResult(BaseModel):
    label: str
    score: float


class ClassifyResponse(BaseModel):
    model: str
    results: list[ClassifyResult]


# ---- Policy management (BYOP custom models) ----


class PolicyCreate(BaseModel):
    name: str
    base: str  # base model spec name; must be policy-steerable (BYOP)
    policyText: str
    display: Optional[str] = None


class PolicyResponse(BaseModel):
    id: str  # the custom model id (== name)
    version: str
    base: str
    display: str
