from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


class Event(BaseModel):
    schema_version: int = Field(default=1, ge=1, le=2)
    execution_id: str
    experiment_id: str | None = None
    trace_id: str
    event_id: str = Field(default_factory=lambda: uuid4().hex)
    parent_event_id: str | None = None
    correlation_id: str | None = None
    model_provider: str | None = None
    model_id: str | None = None
    decision_source: Literal["model", "mock", "deterministic"] | None = None
    kind: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    agent_id: str | None = None
    source_agent: str | None = None
    target_agent: str | None = None
    tool_name: str | None = None
    dataset_id: str | None = None
    dataset_version: str | None = None
    dataset_checksum: str | None = None
    context_version: int | None = None
    dependency_ids: list[str] = Field(default_factory=list)
    duration: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    retry_attempt: int = 0
    status: str | None = None
    error: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    summary: dict[str, Any] = Field(default_factory=dict)


class Metric(BaseModel):
    execution_id: str
    metric: str
    score: float | None = Field(default=None, ge=0, le=1)
    status: Literal["PASS", "FAIL", "WARNING", "NOT_APPLICABLE", "INSUFFICIENT_EVIDENCE", "MEASURED_ONLY"]
    coverage: dict = Field(default_factory=dict)
    expected: dict = Field(default_factory=dict)
    actual: dict = Field(default_factory=dict)
    failed_checks: list[str] = Field(default_factory=list)
    evidence_event_ids: list[str] = Field(default_factory=list)
    responsible_agents: list[str] = Field(default_factory=list)
    reason: str = ""
    recommendations: list[str] = Field(default_factory=list)

