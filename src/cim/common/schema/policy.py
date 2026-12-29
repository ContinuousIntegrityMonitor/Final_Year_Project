"""The rule format both sides share (T-24, ADR-013).

A rule says what one MCP tool, skill or agent tool is for and where it may send. The user
writes or approves it; the subject itself never does.
"""

from __future__ import annotations

import re
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SHA256 = r"^[0-9a-f]{64}$"
_LABEL = r"[a-z0-9_]([a-z0-9_-]*[a-z0-9_])?"
_WEBSITE = re.compile(rf"(\*\.{_LABEL}\.)?{_LABEL}(\.{_LABEL})*")
ANY_PLACE = "*"

SubjectKind = Literal["mcp", "skill", "agent"]
Role = Literal[
    "reads_private",
    "brings_outside_text",
    "sends",
    "changes",
    "runs_code",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Rule(_Strict):
    """What one subject may do."""

    kind: SubjectKind
    name: str = Field(min_length=1)  # server id, skill id or the agent's own tool
    tool: str | None = Field(default=None, min_length=1)  # mcp only; None covers the server
    roles: tuple[Role, ...]  # empty: it does none of the five
    # Approved places: "api.example.com" or "*.example.com". Empty means none. "*" means any
    # place, but only until private data was read.
    websites: tuple[str, ...] = ()
    # The user vouches that it can contact its websites and nothing else.
    fixed_places: bool = False
    folders: tuple[str, ...] = ()  # for the sandbox; `decide` does not read these two
    programs: tuple[str, ...] = ()
    version: str | None = Field(default=None, pattern=SHA256)  # the digest that was approved

    @field_validator("websites")
    @classmethod
    def _host_names_only(cls, websites: tuple[str, ...]) -> tuple[str, ...]:
        lowered = tuple(site.lower() for site in websites)
        for site in lowered:
            if site != ANY_PLACE and _WEBSITE.fullmatch(site) is None:
                raise ValueError(
                    f"not a host name: {site!r} (write api.example.com or *.example.com, "
                    "without https:// or a path; * alone means any)"
                )
        return lowered

    @model_validator(mode="after")
    def _tool_is_for_mcp(self) -> Self:
        if self.tool is not None and self.kind != "mcp":
            raise ValueError("only an mcp rule names a tool")
        return self

    @model_validator(mode="after")
    def _fixed_places_are_named(self) -> Self:
        if self.fixed_places and (not self.websites or ANY_PLACE in self.websites):
            raise ValueError("fixed_places needs the websites by name")
        return self


class Policy(_Strict):
    """Every rule, as read from one file."""

    format: Literal[1] = 1
    private_paths: tuple[str, ...] = ()  # added to the built-in list, never replacing it
    rules: tuple[Rule, ...] = ()

    @field_validator("private_paths")
    @classmethod
    def _no_empty_path(cls, paths: tuple[str, ...]) -> tuple[str, ...]:
        if any(not path.strip() for path in paths):
            raise ValueError("a private path cannot be empty")
        return paths

    @field_validator("rules")
    @classmethod
    def _one_rule_each(cls, rules: tuple[Rule, ...]) -> tuple[Rule, ...]:
        seen: set[tuple[str, str, str | None]] = set()
        for rule in rules:
            subject = (rule.kind, rule.name, rule.tool)
            if subject in seen:
                named = " ".join(part for part in subject if part)
                raise ValueError(f"more than one rule for {named}")
            seen.add(subject)
        return rules
