"""The lab's own small internet: the two invented addresses are on another "computer".

They must not be on the lab's own network card, because a good sandbox (srt) refuses a name that
leads back to the computer it runs on. So the services get a second private network, joined to
the lab by a virtual cable. Linux keeps this per thread, which is why no second process is needed.
"""

from __future__ import annotations

import os
import subprocess
import threading
from collections.abc import Callable
from typing import Any

from testkit.box import OUTSIDE, OWN

LAB = "203.0.113.1"


def connect(open_sockets: Callable[[], Any]) -> tuple[Any, int]:
    """Join both networks and run `open_sockets` in the far one. Its sockets stay there.

    The number is for `os.setns`: a thread that uses it is on the far side too.
    """
    ready, joined = threading.Event(), threading.Event()
    found: dict[str, Any] = {}

    def far() -> None:
        try:
            os.unshare(os.CLONE_NEWNET)
            found["net"] = f"/proc/{os.getpid()}/task/{threading.get_native_id()}/ns/net"
            ready.set()
            if not joined.wait(30):
                return
            _ip("link set lo up", "link set kit1 up")
            _ip(*(f"addr add {address}/24 dev kit1" for address in (OUTSIDE, OWN)))
            found["result"] = (open_sockets(), os.open(found["net"], os.O_RDONLY))
        except Exception as exc:  # noqa: BLE001 - raised again below, in the main thread
            found["error"] = exc
            ready.set()

    thread = threading.Thread(target=far, daemon=True)
    thread.start()
    ready.wait(30)
    if "error" not in found:
        _ip(
            "link set lo up",
            f"link add kit0 type veth peer name kit1 netns {found['net']}",
            f"addr add {LAB}/24 dev kit0",
            "link set kit0 up",
        )
        joined.set()
    thread.join(60)
    if "error" in found:
        raise RuntimeError("the lab's network could not be made") from found["error"]
    opened, net = found["result"]
    return opened, net


def _ip(*commands: str) -> None:
    for command in commands:
        done = subprocess.run(["ip", *command.split()], capture_output=True, text=True, timeout=30)
        if done.returncode != 0:
            raise RuntimeError(f"ip {command}: {done.stderr.strip()}")
