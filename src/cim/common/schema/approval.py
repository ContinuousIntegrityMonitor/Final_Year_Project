"""What the user decided, as signed records in the evidence store (T-24 part 2, ADR-016).

Every record carries a `serial` and an Ed25519 `signature` over everything else in it. Only the
user's passphrase can make the signing key, so a record written by anything else does not count.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, TypeAdapter

from cim.common.schema.policy import SHA256, Rule

HEX_64_BYTES = r"^[0-9a-f]{128}$"

Answer = Literal["approve", "block", "withdraw"]


class _Signed(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    serial: StrictInt = Field(ge=0)  # 0 for the first passphrase, then one higher each time
    signature: str = Field(pattern=HEX_64_BYTES)


class ApproverPayload(_Signed):
    """The public half of the user's key. The first signs itself; a new one is signed by the old."""

    record: Literal["approver"] = "approver"
    salt: str = Field(pattern=SHA256)
    public_key: str = Field(pattern=SHA256)  # also 32 bytes in hex


class RuleAnswerPayload(_Signed):
    """One answer about one rule.

    `rule` is what is in force after "approve"; the user may have taken websites out of what was
    proposed. `proposal` is the digest of what was proposed, so that it is not asked again.
    """

    record: Literal["rule_answer"] = "rule_answer"
    answer: Answer
    rule: Rule
    proposal: str = Field(pattern=SHA256)


class PrivatePathsPayload(_Signed):
    """The user's own private paths. The whole list each time; the newest one counts."""

    record: Literal["private_paths"] = "private_paths"
    paths: tuple[str, ...]


class OfferAnswerPayload(_Signed):
    """The user's yes to one version of what an MCP server offers (stage 2's `Offer`).

    Stage 2's digest does not cover the server or the part, so they are signed with it.
    """

    record: Literal["offer_answer"] = "offer_answer"
    server_id: str = Field(min_length=1)
    part: str = Field(min_length=1)
    digest: str = Field(pattern=SHA256)


class StepAnswerPayload(_Signed):
    """The user's answer about one held step. A yes counts once, for exactly this step.

    `step` is a digest of everything in it, so the record does not repeat what would be sent.
    """

    record: Literal["step_answer"] = "step_answer"
    answer: Literal["approve", "block"]
    step: str = Field(pattern=SHA256)


ApprovalPayload = (
    ApproverPayload
    | RuleAnswerPayload
    | PrivatePathsPayload
    | OfferAnswerPayload
    | StepAnswerPayload
)
_ADAPTER: TypeAdapter[ApprovalPayload] = TypeAdapter(
    Annotated[ApprovalPayload, Field(discriminator="record")]
)


def parse_approval(payload: dict[str, Any]) -> ApprovalPayload:
    """Raises ValueError (pydantic's ValidationError) for anything that is not one of the five."""
    return _ADAPTER.validate_python(payload)
