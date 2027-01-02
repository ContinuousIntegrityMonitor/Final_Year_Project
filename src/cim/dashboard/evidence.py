"""What CIM compared for one tool or skill: the numbers behind "same as before" or "unusual".

Everything comes from the chained `behaviour` and `alert` records. CIM stores a score only when it
raises an alert, so for a quiet use the same shared scorer is run again over the same earlier uses.
Where an alert did store a score, the stored one is shown. Nothing is written.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import ValidationError

from cim.common.schema.skills import SkillBehaviourPayload
from cim.common.scorer import Observation, ScorerConfig, score
from cim.mcp.alert import MCP_SCORER, kept_out
from cim.mcp.alert import observation_of as tool_observation
from cim.skills.alert import DRIFT_CODE, FAILED_CODE, SKILL_SCORER
from cim.skills.alert import observation_of as skill_observation

Key = tuple[Literal["tool", "skill"], str, str]  # kind, provider ("" for a skill), name
INTERNET = frozenset({"public_ip", "domain"})


@dataclass(frozen=True)
class Recorded:
    """One measure as an alert stored it."""

    values: tuple[str, ...]
    score_milli: int
    threshold_milli: int


@dataclass(frozen=True)
class Measure:
    """One thing CIM compares, for the use it judged."""

    feature: str
    numeric: bool
    score_milli: int
    threshold_milli: int
    new: tuple[str, ...] = ()  # values never seen in the earlier uses

    @property
    def over(self) -> bool:
        return self.score_milli >= self.threshold_milli


@dataclass(frozen=True)
class Evidence:
    usual: tuple[Observation, ...]  # the newest uses that count as usual, oldest first
    left_out: int = 0  # uses that do not count as usual, because they raised an alert
    unchecked: int = 0  # uses that CIM could not judge
    judged: Observation | None = None  # the newest use with an alert, or else the newest one
    judged_ts: str = ""
    prior: tuple[Observation, ...] = ()  # the uses it was compared with
    warmed_up: bool = False  # there were enough of them to judge
    alerted: bool = False
    measures: tuple[Measure, ...] = ()

    def uses_with(self, feature: str) -> dict[str, int]:
        """In how many usual uses each value appeared, most often first."""
        times: dict[str, int] = {}
        for use in self.usual:
            for value in use.categorical.get(feature, frozenset()):
                times[value] = times.get(value, 0) + 1
        return dict(sorted(times.items(), key=lambda item: (-item[1], item[0])))

    def places(self) -> dict[str, int]:
        """In how many usual uses each kind of address was contacted, whatever the port."""
        times = {"internet": 0, "private_ip": 0, "unix_socket": 0}
        for use in self.usual:
            kinds = {item.partition(":")[0] for item in use.categorical.get("destinations", ())}
            for kind in {"internet" if kind in INTERNET else kind for kind in kinds}:
                times[kind] = times.get(kind, 0) + 1
        return times


@dataclass
class _Track:
    uses: list[tuple[int, str, dict[str, Any]]] = field(default_factory=list)
    alerts: dict[int, Mapping[str, Recorded]] = field(default_factory=dict)
    left_out: set[int] = field(default_factory=set)
    unchecked: set[int] = field(default_factory=set)


class Collector:
    """Fed with the records in chain order, while the board reads them anyway."""

    def __init__(self) -> None:
        self._tracks: dict[Key, _Track] = {}

    def use(self, record_id: int, ts: str, payload: dict[str, Any]) -> None:
        key = _key(payload)
        if key is not None:
            self._tracks.setdefault(key, _Track()).uses.append((record_id, ts, payload))

    def alert(self, payload: dict[str, Any], scores: Mapping[str, Recorded]) -> None:
        key, judged = _key(payload), payload.get("observation_record_id")
        if key is None or not isinstance(judged, int) or isinstance(judged, bool):
            return
        track = self._tracks.setdefault(key, _Track())
        if payload.get("code") == FAILED_CODE:
            track.unchecked.add(judged)
        elif payload.get("code") in (DRIFT_CODE, "mcp_behaviour_drift"):
            track.alerts[judged] = scores
            if key[0] == "skill" or kept_out(payload):
                track.left_out.add(judged)

    def evidence(self) -> dict[Key, Evidence]:
        return {
            key: _weigh(track, _skill_use, SKILL_SCORER)
            if key[0] == "skill"
            else _weigh(track, tool_observation, MCP_SCORER)
            for key, track in self._tracks.items()
        }


def _key(payload: dict[str, Any]) -> Key | None:
    skill = payload.get("skill_id")
    if isinstance(skill, str):
        return "skill", "", skill
    server, tool = payload.get("server_id"), payload.get("tool_id")
    if isinstance(server, str) and isinstance(tool, str):
        return "tool", server, tool
    return None


def _skill_use(payload: dict[str, Any]) -> Observation | None:
    try:
        return skill_observation(SkillBehaviourPayload.model_validate(payload))
    except ValidationError:
        return None  # a skills payload this version does not understand


def _weigh(
    track: _Track, read: Callable[[dict[str, Any]], Observation | None], config: ScorerConfig
) -> Evidence:
    def counted(before: int | None) -> tuple[Observation, ...]:
        """The newest `window` uses that raised no alert, as the scorer picks them."""
        found: list[Observation] = []
        for record_id, _ts, payload in reversed(track.uses):
            if len(found) == config.window:
                break
            if record_id in track.left_out or (before is not None and record_id >= before):
                continue
            use = read(payload)
            if use is not None:
                found.append(use)
        return tuple(reversed(found))

    usual = counted(None)
    left_out, unchecked = len(track.left_out), len(track.unchecked)
    for record_id, ts, payload in reversed(track.uses):
        if record_id in track.unchecked or (track.alerts and record_id not in track.alerts):
            continue
        judged = read(payload)
        if judged is None:
            continue
        prior = counted(record_id)
        return Evidence(
            usual=usual,
            left_out=left_out,
            unchecked=unchecked,
            judged=judged,
            judged_ts=ts,
            prior=prior,
            warmed_up=len(prior) >= config.warmup,
            alerted=record_id in track.alerts,
            measures=_measures(prior, judged, config, track.alerts.get(record_id, {})),
        )
    return Evidence(usual=usual, left_out=left_out, unchecked=unchecked)


def _measures(
    prior: Sequence[Observation],
    judged: Observation,
    config: ScorerConfig,
    recorded: Mapping[str, Recorded],
) -> tuple[Measure, ...]:
    found = []
    for feature, rule in config.rules.items():
        numeric = rule.kind == "numeric"
        alone = ScorerConfig({feature: rule}, config.window, config.warmup)
        result = score(prior, judged, alone)
        new = result.drifted[0].values if result.drifted and not numeric else ()
        points, limit = result.composite_milli, rule.threshold_milli
        if feature in recorded:
            stored = recorded[feature]
            points, limit = stored.score_milli, stored.threshold_milli
            new = () if numeric else stored.values
        found.append(Measure(feature, numeric, points, limit, new))
    return tuple(found)
