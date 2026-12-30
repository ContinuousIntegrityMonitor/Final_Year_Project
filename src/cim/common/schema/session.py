"""One session mark: which source gave the session private data (T-24, ADR-013)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from cim.common.schema.policy import SubjectKind


class Mark(BaseModel):
    """Never holds what was read, only who read it and which rule noticed."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    ts: str
    kind: SubjectKind
    name: str = Field(min_length=1)
    tool: str | None = None
    rule: str = Field(min_length=1, max_length=200)  # such as "role:reads_private" or "~/.ssh/*"
