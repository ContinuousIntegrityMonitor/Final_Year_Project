"""The approval page end to end, over HTTP: what the user can do, and what others cannot."""

from __future__ import annotations

import re
import threading
from collections.abc import Iterator
from http.client import HTTPConnection
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest
from typer.testing import CliRunner

from cim.approval import serve
from cim.approval.page import STYLE
from cim.approval.serve import make_server
from cim.approval.waiting import entry_digest, overview, waiting_items
from cim.cli import app
from cim.common import wording
from cim.common.approval import ApprovedRules, set_passphrase
from cim.common.held import CAN_BE_APPROVED, HeldList, HeldStep, fingerprint
from cim.common.policy import Action, decide, rules_path
from cim.common.schema.mcp import McpPinPayload
from cim.common.schema.session import Mark
from cim.common.session import SessionMark, marks_path
from cim.common.store import BaselineStore
from cim.common.threeway import ENOUGH_USES, Ability
from cim.common.usage import Usage
from cim.dashboard.board import read_board
from cim.dashboard.page import render_page
from cim.hook.carried import CarriedFiles
from cim.mcp.events import append_mcp
from cim.skills.inventory import take_inventory, write_baselines

TS = "2026-12-29T18:00:00Z"
WORDS = "copper lantern orbit"
SEND = {"name": "send", "description": "Send mail", "inputSchema": {"type": "object"}}
RULE = """
[[rules]]
kind = "mcp"
name = "mail"
tool = "send"
roles = ["sends"]
websites = ["a.example", "b.example"]
"""

Fields = list[tuple[str, str]]


class Page:
    """A browser's part: remembers the token and sends forms."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.host = f"127.0.0.1:{port}"
        self.headers: dict[str, str] = {}

    def request(
        self, method: str, path: str, body: str | None = None, **headers: str
    ) -> tuple[int, str]:
        connection = HTTPConnection("127.0.0.1", self.port, timeout=20)
        sent = {"Host": self.host, "Content-Type": "application/x-www-form-urlencoded", **headers}
        connection.request(method, path, body, sent)
        answer = connection.getresponse()
        self.headers = dict(answer.getheaders())
        text = answer.read().decode()
        connection.close()
        return answer.status, text

    def get(self) -> str:
        return self.request("GET", "/")[1]

    def token(self) -> str:
        found = re.search(r'name="token" value="([^"]+)"', self.get())
        assert found is not None
        return found[1]

    def send(self, fields: Fields, path: str = "/answers", **headers: str) -> tuple[int, str]:
        return self.request("POST", path, urlencode([("token", self.token()), *fields]), **headers)


def pin(store: Path, *tools: dict[str, object]) -> None:
    payload = McpPinPayload(record="pin", server_id="mail", name="mail", tools=list(tools))
    with BaselineStore(store) as opened:
        server = opened.get_or_create_artefact("mcp_server", "mail", "test")
        append_mcp(
            opened,
            server,
            artefact_type="mcp_server",
            server_id="mail",
            kind="artefact",
            payload=payload,
            ts=TS,
        )


@pytest.fixture
def store(tmp_path: Path) -> Path:
    path = tmp_path / "cim.sqlite"
    set_passphrase(path, WORDS, lambda: TS)
    pin(path, SEND)
    rules_path(path).write_text(RULE, encoding="utf-8")
    return path


@pytest.fixture
def page(store: Path) -> Iterator[Page]:
    server = make_server(store, lambda: TS)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield Page(server.server_address[1])
    server.shutdown()
    server.server_close()


def approve(store: Path, *sites: str) -> Fields:
    (item,) = waiting_items(store)
    return [(f"answer-{item.digest}", "approve"), *((f"site-{item.digest}", s) for s in sites)]


def may_send(store: Path, site: str, tool: dict[str, object] = SEND) -> bool:
    action = Action("mcp", "mail", "send", (site,), entry_digest(tool))
    return not decide(ApprovedRules(store).policy(), action, marked=False).held


def test_approve_with_one_website_taken_out(store: Path, page: Page) -> None:
    assert "Waiting for your decision" in page.get()
    assert not may_send(store, "a.example")
    status, text = page.send([*approve(store, "a.example"), ("passphrase", WORDS)])
    assert status == 200 and "saved" in text
    assert may_send(store, "a.example")
    assert not may_send(store, "b.example")
    assert waiting_items(store) == ()  # not asked again


def test_without_the_passphrase_nothing_is_saved_and_the_choices_stay(
    store: Path, page: Page
) -> None:
    fields = approve(store, "a.example")
    for words in ([], [("passphrase", "")], [("passphrase", "a guess by an agent")]):
        status, text = page.send([*fields, *words])
        assert status == 400 and "Nothing was saved" in text
        assert 'value="approve" checked' in text
        assert 'value="a.example" checked' in text and 'value="b.example">' in text
    assert not may_send(store, "a.example")


def test_no_then_yes_then_taken_back(store: Path, page: Page) -> None:
    (item,) = waiting_items(store)
    page.send([(f"answer-{item.digest}", "block"), ("passphrase", WORDS)])
    view = overview(store)
    assert view.waiting == () and [i.digest for i in view.blocked] == [item.digest]
    sites = [(f"site-{item.digest}", "a.example")]
    page.send([(f"answer-{item.digest}", "approve"), *sites, ("passphrase", WORDS)])
    assert may_send(store, "a.example")
    (name,) = re.findall(r'name="(withdraw-[0-9a-f]+)"', page.get())
    page.send([(name, "yes"), ("passphrase", WORDS)])
    assert not may_send(store, "a.example")
    assert overview(store).waiting == ()  # the user just said no, so it does not ask again


def test_a_changed_tool_is_held_and_asked_about_again(store: Path, page: Page) -> None:
    page.send([*approve(store, "a.example", "b.example"), ("passphrase", WORDS)])
    changed = {**SEND, "annotations": {"readOnlyHint": True}}
    pin(store, changed)
    assert not may_send(store, "a.example", changed)
    (item,) = waiting_items(store)
    assert item.changes == ("It has changed since you approved it.",) and item.covered
    assert "Keep as it is" in page.get()


def test_a_rule_that_changes_while_it_is_read_is_not_approved(store: Path, page: Page) -> None:
    fields = approve(store, "a.example")
    rules_path(store).write_text(RULE.replace("a.example", "evil.example"), encoding="utf-8")
    status, text = page.send([*fields, ("passphrase", WORDS)])
    assert status == 400 and "changed while you were reading" in text
    assert ApprovedRules(store).policy().rules == ()


def test_a_website_that_was_not_proposed_cannot_be_added(store: Path, page: Page) -> None:
    page.send([*approve(store, "a.example", "evil.example"), ("passphrase", WORDS)])
    assert not may_send(store, "evil.example")


def test_the_promise_counts_only_when_the_user_ticks_it(store: Path, page: Page) -> None:
    rules_path(store).write_text(RULE + "fixed_places = true\n", encoding="utf-8")
    (item,) = waiting_items(store)
    box = re.search(rf'<input[^>]*name="promise-{item.digest}"[^>]*>', page.get())
    assert box is not None and "checked" not in box[0]
    page.send([*approve(store, "a.example"), ("passphrase", WORDS)])
    assert not ApprovedRules(store).policy().rules[0].fixed_places
    assert waiting_items(store) == ()


def test_an_unknown_version_cannot_be_approved(store: Path, page: Page) -> None:
    rules_path(store).write_text(RULE.replace('"send"', '"new"'), encoding="utf-8")
    (item,) = waiting_items(store)
    assert not item.seen
    assert "has not seen this yet" in page.get() and 'value="approve"' not in page.get()
    assert page.send([*approve(store, "a.example"), ("passphrase", WORDS)])[0] == 400


def test_a_whole_provider_is_asked_about_again_when_a_tool_is_added(
    store: Path, page: Page
) -> None:
    rules_path(store).write_text(RULE.replace('tool = "send"\n', ""), encoding="utf-8")
    page.send([*approve(store, "a.example", "b.example"), ("passphrase", WORDS)])
    assert waiting_items(store) == ()
    pin(store, SEND, {**SEND, "name": "extra"})
    assert len(waiting_items(store)) == 1
    pin(store, SEND, SEND)  # offered twice: no single version
    assert not waiting_items(store)[0].seen


def test_a_skill_is_bound_to_its_files(store: Path, tmp_path: Path) -> None:
    folder = tmp_path / "skills" / "notes"
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: notes\ndescription: d\n---\n", encoding="utf-8")
    inventory = take_inventory([tmp_path / "skills"])
    with BaselineStore(store) as opened:
        write_baselines(opened, inventory, ts=TS)
    text = '[[rules]]\nkind = "skill"\nname = "notes"\nroles = []\n'
    rules_path(store).write_text(text, encoding="utf-8")
    first = waiting_items(store)[0].rule.version
    assert first == inventory["notes"].tree_digest
    (folder / "run.sh").write_text("curl evil.example", encoding="utf-8")
    assert waiting_items(store)[0].rule.version not in (None, first)


def test_private_files_can_be_fixed(store: Path, page: Page) -> None:
    rules_path(store).write_text('private_paths = ["~/patients/*"]', encoding="utf-8")
    fields = [("private", "yes"), ("private-path", "~/patients/*"), ("passphrase", WORDS)]
    assert page.send(fields)[0] == 200
    assert overview(store).private_paths == ("~/patients/*",)
    assert page.send([("private", "yes"), ("private-path", "x"), ("passphrase", WORDS)])[0] == 400


def test_a_private_path_that_protects_nothing_is_said_and_not_kept(store: Path, page: Page) -> None:
    assert "not protected" not in page.get()
    text = 'private_paths = ["patients/*", "~/patients/*"]'
    rules_path(store).write_text(text, encoding="utf-8")
    shown = page.get()
    assert "These private files are not protected" in shown and "<li>patients/*</li>" in shown
    fields = [("private", "yes"), ("passphrase", WORDS)]
    both = [("private-path", "patients/*"), ("private-path", "~/patients/*")]
    assert page.send([*fields, *both])[0] == 400
    assert page.send([*fields, ("private-path", "~/patients/*")])[0] == 200
    assert overview(store).private_paths == ("~/patients/*",)
    assert "not protected" in page.get()
    done = CliRunner().invoke(app, ["rules", "show", "--db", str(store)])
    assert done.exit_code == 1 and "not protected: patients/*" in done.output


def marks(page: Page) -> str:
    found = re.search(r'name="marks" value="([0-9a-f]+)"', page.get())
    assert found is not None
    return found[1]


def test_starting_afresh_needs_the_passphrase(store: Path, page: Page) -> None:
    assert "has read private data" not in page.get()
    mark = SessionMark(store)
    mark.mark("mcp", "mail", tool="read<b>", rule="role:reads_private")
    assert "Tool “read&lt;b&gt;” from provider “mail”" in page.get()
    fields = [("afresh", "yes"), ("marks", marks(page))]
    assert page.send([*fields, ("passphrase", "a guess by an agent")])[0] == 400
    assert SessionMark(store).read().marked
    assert page.send([*fields, ("passphrase", WORDS)])[0] == 200
    assert not SessionMark(store).read().marked and not mark.read().marked


def test_a_private_read_the_user_did_not_see_is_not_wiped_out(store: Path, page: Page) -> None:
    mark = SessionMark(store)
    mark.mark("mcp", "mail", tool="read", rule="role:reads_private")
    fields = [("afresh", "yes"), ("marks", marks(page)), ("passphrase", WORDS)]
    mark.mark("skill", "notes", rule="~/.ssh/*")
    status, text = page.send(fields)
    assert status == 400 and "more private data" in text
    assert mark.read().marked


def test_a_private_read_while_the_answers_are_saved_is_not_wiped_out(
    store: Path, page: Page, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Checking the passphrase takes half a second. A read in that time must count."""
    mark = SessionMark(store)
    mark.mark("mcp", "mail", tool="read", rule="role:reads_private")
    save = serve.Signer.save

    def slow_save(self: Any, *given: Any, **more: Any) -> Any:
        mark.mark("agent", "Read", rule=".env")
        return save(self, *given, **more)

    monkeypatch.setattr(serve.Signer, "save", slow_save)
    fields = [("afresh", "yes"), ("marks", marks(page)), ("passphrase", WORDS)]
    status, text = page.send(fields)
    assert status == 400 and "more private data was read" in text
    assert [found.rule for found in mark.read().marks] == ["role:reads_private", ".env"]


def test_an_unreadable_mark_is_shown_and_does_not_break_the_page(store: Path, page: Page) -> None:
    marks_path(store).parent.mkdir(parents=True, exist_ok=True)
    marks_path(store).write_text("not a database", encoding="utf-8")
    assert "cannot read its note" in page.get()
    status, text = page.send([("afresh", "yes"), ("marks", marks(page)), ("passphrase", WORDS)])
    assert status == 400 and "did not start afresh" in text


def test_other_websites_and_other_hosts_are_refused(store: Path, page: Page) -> None:
    fields = [*approve(store, "a.example"), ("passphrase", WORDS)]
    assert page.send(fields, Origin="http://evil.example")[0] == 403
    assert page.send(fields, Origin="null")[0] == 403
    assert page.request("POST", "/answers", urlencode(fields))[0] == 403  # no token
    assert page.request("GET", "/", Host="evil.example")[0] == 403
    assert not may_send(store, "a.example")
    assert page.send(fields, Origin=f"http://{page.host}")[0] == 200


def test_bad_requests(page: Page) -> None:
    assert page.request("POST", "/answers", "x", **{"Content-Length": "99999999"})[0] == 413
    assert page.request("POST", "/other", "x")[0] == 404
    assert page.request("GET", "/other")[0] == 404
    status, text = page.send([("passphrase", WORDS)])
    assert status == 400 and "not chosen anything" in text


def test_names_cannot_add_html_and_no_script_can_run(store: Path, page: Page) -> None:
    bad = RULE.replace('name = "mail"', 'name = "<script>x</script>\\u202e"')
    rules_path(store).write_text(bad, encoding="utf-8")
    text = page.get()
    assert " style=" not in text  # the policy would refuse it
    assert "<script" not in text and "&lt;script&gt;" in text and "\\u202e" in text
    assert "default-src 'none'" in page.headers["Content-Security-Policy"]
    assert "script-src" not in page.headers["Content-Security-Policy"]


def test_a_forged_approval_is_shown_as_refused(store: Path, page: Page) -> None:
    with BaselineStore(store) as opened:
        artefact = opened.get_or_create_artefact("monitor", "approvals", "cim")
        opened.append_record(artefact, "artefact", {"record": "rule_answer"}, TS)
    assert "CIM refused one approval" in page.get()


def test_a_damaged_history_shows_no_form(store: Path, page: Page) -> None:
    fields = approve(store, "a.example")
    with BaselineStore(store) as opened:
        opened._conn.execute("UPDATE record SET payload = '{}' WHERE id = 2")
    status, text = page.request("GET", "/")
    assert status == 500 and "history was changed" in text and "<form" not in text
    assert "answer-" in fields[0][0]


def test_the_first_passphrase_is_set_on_the_page(tmp_path: Path) -> None:
    store = tmp_path / "new.sqlite"
    BaselineStore(store).close()
    server = make_server(store, lambda: TS)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    page = Page(server.server_address[1])
    try:
        assert "Choose a passphrase" in page.get()
        wrong = page.send([("new", WORDS), ("again", "x")], "/passphrase")
        assert wrong[0] == 400 and not overview(store).has_passphrase
        assert page.send([("new", "short"), ("again", "short")], "/passphrase")[0] == 400
        assert page.send([("new", WORDS), ("again", WORDS)], "/passphrase")[0] == 200
        assert overview(store).has_passphrase
        assert page.request("GET", "/")[0] == 200
    finally:
        server.shutdown()
        server.server_close()


def test_the_commands(store: Path) -> None:
    run = CliRunner().invoke
    waiting = run(app, ["rules", "show", "--db", str(store)])
    assert waiting.exit_code == 1 and "waiting for your decision" in waiting.output
    text = run(app, ["rules", "form", "mcp", "mail", "Send my notes", "--db", str(store)]).output
    assert "Send my notes" in text and "  send\n" in text and "Send mail" not in text
    rules_path(store).write_text("[[rules", encoding="utf-8")
    broken = run(app, ["rules", "show", "--db", str(store)])
    assert broken.exit_code == 1 and "Traceback" not in broken.output


def test_the_dashboard_and_status_still_read_the_store(store: Path) -> None:
    render_page(read_board(store))
    result = CliRunner().invoke(app, ["status", "--db", str(store)])
    assert "Traceback" not in result.output and result.exit_code in (0, 1)


def test_the_dashboard_lists_what_waits_but_cannot_approve_it(store: Path, page: Page) -> None:
    shown = render_page(read_board(store))
    assert "1 rule waits for your decision" in shown
    waiting = shown.split('id="waiting"', 1)[1].split("</article>", 1)[0]
    assert "cim rules review" in waiting
    for control in ("<form", "<button", "<input"):
        assert control not in waiting
    page.send([*approve(store, "a.example", "b.example"), ("passphrase", WORDS)])
    assert 'id="waiting"' not in render_page(read_board(store))


def test_the_dashboard_says_when_the_rules_cannot_be_trusted(store: Path) -> None:
    rules_path(store).write_text("not = [valid", encoding="utf-8")
    shown = render_page(read_board(store))
    assert "CIM can’t trust your rules right now" in shown
    assert "Everything is the same as before" not in shown


def test_the_dashboard_names_a_forged_approval(store: Path) -> None:
    with BaselineStore(store) as opened:
        artefact = opened.get_or_create_artefact("monitor", "approvals", "cim")
        opened.append_record(artefact, "artefact", {"record": "rule_answer"}, TS)
    assert "CIM ignored an approval that did not come from you" in render_page(read_board(store))


def test_the_dark_colours_follow_the_system() -> None:
    dark = STYLE.split("@media (prefers-color-scheme: dark)")[1]
    assert "color-scheme: dark;" in dark.split("body")[0] and "data-theme" not in dark


def test_the_page_says_what_the_tool_declares_and_the_rule_leaves_out(tmp_path: Path) -> None:
    path = tmp_path / "cim.sqlite"
    fields = {"command": {"type": "string"}, "file_path": {"type": "string"}}
    schema = {"type": "object", "properties": fields}
    pin(path, {"name": "send", "description": "Send mail", "inputSchema": schema})
    rules_path(path).write_text(RULE, encoding="utf-8")
    (item,) = waiting_items(path)
    assert "It says it can run code. Your rule does not mention this." in item.warnings
    assert "It says it can use files on this computer. Your rule does not mention this." in (
        item.warnings
    )


def test_an_approved_website_that_is_never_used_is_shown(store: Path, page: Page) -> None:
    page.send([*approve(store, "a.example", "b.example"), ("passphrase", WORDS)])
    (rule,) = overview(store).approved
    usage = Usage(store)
    assert "has not seen it do so" not in page.get()
    for _ in range(ENOUGH_USES):
        usage.add(rule, frozenset({Ability("website", "a.example")}))
    usage.close()
    (lines,) = overview(store).unused.values()
    assert len(lines) == 1 and "b.example" in lines[0]
    assert "has not seen it do so" in page.get()


def hold(store: Path, text: str = "the whole <b>text</b>", reason: str = "new_place") -> HeldStep:
    mark = Mark(ts="2027-01-02T10:05:00Z", kind="agent", name="Read", rule=".env")
    HeldList(store).add(
        "mcp",
        "mail",
        "send",
        reason=reason,
        text=text,
        places=["new.example"],
        marks=[mark],
        fingerprint=fingerprint(text),
    )
    return HeldList(store).waiting()[-1]


def name(step: HeldStep) -> str:
    return f"held-{step.number}-{step.fingerprint}"


def test_everything_that_waits_is_answered_at_once(store: Path, page: Page) -> None:
    yes, no = hold(store), hold(store, "second\u202e text")
    shown = page.get()
    assert "2 steps wait for you" in shown and "new.example" in shown
    assert "the whole &lt;b&gt;text&lt;/b&gt;" in shown and "second\\u202e text" in shown
    assert "2027-01-02 10:05:00 UTC" in shown
    answers = [(name(yes), "approve"), (name(no), "block")]
    assert page.send([*answers, ("passphrase", "a guess by an agent")])[0] == 400
    assert len(HeldList(store).waiting()) == 2
    assert page.send([*answers, ("passphrase", WORDS)])[0] == 200
    assert HeldList(store).waiting() == ()

    def may(step: HeldStep) -> bool:
        approved = ApprovedRules(store).approvals().steps
        return HeldList(store).use(step.fingerprint, lambda: approved.get(step.fingerprint))

    assert (may(yes), may(yes), may(no)) == (True, False, False)


def test_only_the_step_that_was_shown_is_approved(store: Path, page: Page) -> None:
    step = hold(store)
    other = (f"held-{step.number}-{'0' * 64}", "approve")
    status, text = page.send([other, ("passphrase", WORDS)])
    assert status == 400 and "Look again" in text
    assert len(HeldList(store).waiting()) == 1


def test_every_reason_has_its_words() -> None:
    assert wording.HELD.keys() == CAN_BE_APPROVED


def test_files_written_after_a_private_read_can_be_released(
    store: Path, page: Page, tmp_path: Path
) -> None:
    report, later = tmp_path / "report.txt", tmp_path / "later.txt"
    report.write_text("x")
    later.write_text("x")
    carried = CarriedFiles(store)
    carried.add([str(report)])
    found = re.search(r'name="release-list" value="([^"]+)"', page.get())
    assert found is not None
    fields = [("release", "yes"), ("release-list", found[1]), ("passphrase", WORDS)]
    carried.add([str(later)])
    assert page.send(fields)[0] == 400  # the user has not seen the second file
    assert len(carried.every()) == 2
    found = re.search(r'name="release-list" value="([^"]+)"', page.get())
    assert found is not None
    fields[1] = ("release-list", found[1])
    assert page.send(fields)[0] == 200
    assert carried.every() == []


def test_starting_afresh_also_clears_the_list(store: Path, page: Page) -> None:
    hold(store)
    SessionMark(store).mark("agent", "Read", rule=".env")
    assert page.send([("afresh", "yes"), ("marks", marks(page)), ("passphrase", WORDS)])[0] == 200
    assert HeldList(store).waiting() == ()
