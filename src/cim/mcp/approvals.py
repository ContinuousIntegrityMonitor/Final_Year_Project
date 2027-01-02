"""Where blocking mode keeps what is approved (T-29 part 1, ADR-012).

Everything goes into the hash-chained store. Nothing is ever overwritten: approving a changed
version appends a record, and the earlier ones stay readable. Tool lists use the same pin as
watching mode, so a store can move from watching to blocking.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast, get_args

from cim.common.approval import Signer, read_approvals
from cim.common.schema.mcp import McpOfferPayload
from cim.common.store import BaselineStore
from cim.mcp.approved import digests_of, in_force, offer_digest
from cim.mcp.drift import pinned_tools, write_pin
from cim.mcp.events import append_mcp
from cim.mcp.guard import Entries, Part, entry_digest
from cim.mcp.inventory import hashable

PARTS: tuple[Part, ...] = get_args(Part)


@dataclass(frozen=True)
class Offer:
    """A version that waits for the user."""

    part: Part
    entries: dict[str, Any]
    digest: str


class StoreApprovals:
    """The approved and waiting versions of one server."""

    def __init__(self, db: Path, server_id: str, origin: str, now: Callable[[], str]) -> None:
        self._db = db
        self._server_id = server_id
        self._origin = origin
        self._now = now

    def load(self, part: Part) -> dict[str, str] | None:
        if not self._db.exists():
            return None
        with BaselineStore(self._db) as store:
            return self._load(store, part)

    def trust_first(self, part: Part, entries: Entries) -> None:
        self._db.parent.mkdir(parents=True, exist_ok=True)
        with BaselineStore(self._db) as store, store.transaction():
            known = self._load(store, part)
            if known is not None and (part != "prompt_text" or set(entries) <= set(known)):
                return  # another session was first
            self._approve(store, part, dict(entries))

    def hold(self, part: Part, entries: Entries) -> None:
        with BaselineStore(self._db) as store, store.transaction():
            digest = offer_digest(part, dict(entries))
            waiting = self._offers(store).get(part)
            if waiting is not None and (
                waiting.digest == digest
                or (part == "prompt_text" and entries.items() <= waiting.entries.items())
            ):
                return
            if self._load(store, part) == digests_of(part, dict(entries)):
                return
            self._append(store, part, "held", dict(entries))

    def waiting(self) -> list[Offer]:
        """Versions that were held and not approved since, one per part."""
        with BaselineStore(self._db) as store:
            return list(self._offers(store).values())

    def approve(self, offer: Offer, signer: Signer) -> bool:
        """Approve exactly this version. False when something else is waiting by now.

        The signature comes first: a record that says "approved" counts only with one (ADR-016).
        """
        with BaselineStore(self._db) as store:
            waiting = self._offers(store).get(offer.part)
        if waiting is None or waiting.digest != offer.digest:
            return False
        signer.save(offers=[(self._server_id, offer.part, offer.digest)])
        with BaselineStore(self._db) as store, store.transaction():
            self._approve(store, offer.part, offer.entries, by_user=True)
            return True

    # --- inside one transaction -------------------------------------------------------------

    def _load(self, store: BaselineStore, part: Part) -> dict[str, str] | None:
        if part == "tools":
            tools = pinned_tools(store, self._server_id)
            if tools is None:
                return None
            names = [tool.get("name") for tool in tools]
            return {
                str(tool["name"]): entry_digest(tool)
                for tool in tools
                if isinstance(tool.get("name"), str) and names.count(tool["name"]) == 1
            }
        said = [
            payload["entries"]
            for payload in self._payloads(store)
            if payload["part"] == part and payload["status"] == "approved"
        ]
        if not said:
            return None
        signed = read_approvals(self._db).signed_offers(self._server_id, part)
        approved = in_force(part, said, signed)
        return None if approved is None else digests_of(part, approved)

    def _offers(self, store: BaselineStore) -> dict[Part, Offer]:
        found: dict[Part, Offer] = {}
        for payload in self._payloads(store):
            if payload["status"] == "held":
                part = cast(Part, payload["part"])
                entries = payload["entries"]
                if part == "prompt_text" and part in found:
                    entries = {**found[part].entries, **entries}  # one record per prompt
                found[part] = Offer(part, entries, offer_digest(part, entries))
        for part, offer in list(found.items()):
            approved = self._load(store, part) or {}
            entries = offer.entries
            if part == "prompt_text":
                entries = {n: d for n, d in entries.items() if approved.get(n) != d}
            if not entries or digests_of(part, entries) == approved:
                del found[part]
            else:
                found[part] = Offer(part, entries, offer_digest(part, entries))
        return found

    def _payloads(self, store: BaselineStore) -> list[dict[str, Any]]:
        found = []
        for record in store.read_records():
            if record.kind == "artefact" and '"offer"' in record.payload:
                payload = json.loads(record.payload)
                if (
                    payload.get("record") == "offer"
                    and payload.get("server_id") == self._server_id
                    and payload.get("part") in PARTS
                ):
                    found.append(payload)
        return found

    def _approve(
        self, store: BaselineStore, part: Part, entries: dict[str, Any], *, by_user: bool = False
    ) -> None:
        if part == "tools":
            write_pin(
                store,
                server_id=self._server_id,
                origin=self._origin,
                tools=list(entries.values()),
                ts=self._now(),
                approved=by_user,
            )
        else:
            self._append(store, part, "approved", entries)

    def _append(
        self, store: BaselineStore, part: Part, status: str, entries: dict[str, Any]
    ) -> None:
        append_mcp(
            store,
            store.get_or_create_artefact("mcp_server", self._server_id, self._origin),
            artefact_type="mcp_server",
            server_id=self._server_id,
            kind="artefact",
            payload=McpOfferPayload.model_validate(
                {
                    "record": "offer",
                    "server_id": self._server_id,
                    "part": part,
                    "status": status,
                    "entries": hashable(entries),
                }
            ),
            ts=self._now(),
        )
