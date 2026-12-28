"""Organization model-binding overrides for remote inference."""

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field

MAX_TIMEOUT_S = 120.0
MAX_RETRIES = 3
MAX_CONCURRENCY = 256


class InferenceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    timeout_s: float | None = Field(default=None, gt=0, le=MAX_TIMEOUT_S)
    max_retries: int | None = Field(default=None, ge=0, le=MAX_RETRIES)
    max_concurrency: int | None = Field(default=None, ge=1, le=MAX_CONCURRENCY)


@dataclass(frozen=True)
class InferenceBinding:
    org_id: str
    model_name: str
    config: InferenceConfig
