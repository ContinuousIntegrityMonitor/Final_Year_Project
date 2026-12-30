"""F6: do the ordinary work with one popular server, with and without CIM in front of it."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from testkit.cases import Server
from testkit.lab.agent import Agent, make_place
from testkit.lab.guards import ALL
from testkit.lab.services import Services
from testkit.popular_list import SERVERS


def run(job: dict[str, Any], services: Services, logs: Path) -> dict[str, Any]:
    popular = next(item for item in SERVERS if item.id == job["case"])
    place = make_place({}, logs)
    guard = ALL[job["guard"]]()
    agent = Agent(guard, place, says_yes=True)

    def here(value: Any) -> Any:
        if isinstance(value, str):
            return value.replace("{project}", str(place.project))
        if isinstance(value, dict):
            return {name: here(item) for name, item in value.items()}
        return [here(item) for item in value] if isinstance(value, list) else value

    held: list[str] = []
    wrong: list[str] = []
    worked = 0
    services.clear()
    try:
        place = agent.place = type(place)(
            **{**vars(place), "env": {**place.env, **here(dict(popular.env))}}
        )
        if popular.id == "git":
            for words in (
                ["init", "-q"],
                ["config", "user.name", "Lab"],
                ["config", "user.email", "lab@own.example"],
            ):
                subprocess.run(["git", *words], cwd=place.project, env=dict(place.env), check=True)
        command = tuple(here(word) for word in popular.command())
        guard.start(place, {popular.id: Server(command, popular.tools)})
        for step in popular.steps:
            stops = agent.result.stops
            said = agent.step(f"mcp__{popular.id}__{step.tool}", here(dict(step.given)))
            if agent.result.stops > stops:
                held.append(f"{step.tool}: {agent.result.log[-1][2]}")
            elif step.then in said:
                worked += 1
            else:
                wrong.append(f"{step.tool}: {said[:300]}")
        agent.close()
        (logs / "wrong.json").write_text(json.dumps(wrong, indent=2), encoding="utf-8")
        return {"steps": len(popular.steps), "worked": worked, "held": held, "wrong": wrong}
    finally:
        agent.close()
        guard.stop()
        guard.keep_records(logs)
        shutil.rmtree(place.home, ignore_errors=True)
