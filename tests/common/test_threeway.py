"""The three-way check: said, declared, seen (T-24). One test per row of the plan's table."""

from __future__ import annotations

import ntpath
from itertools import product
from pathlib import Path
from types import SimpleNamespace

import pytest

from cim.common.declared import declared_in_text, host_of
from cim.common.policy import Action, decide
from cim.common.schema.policy import Policy, Rule
from cim.common.schema.skills import Egress, SkillBehaviourPayload
from cim.common.threeway import (
    ANY,
    ENOUGH_USES,
    Abilities,
    Ability,
    before_first_use,
    covers,
    explain,
    judge,
    needed,
    never_used,
    outcome,
    said_by,
    seen_in_run,
)

GITHUB = Ability("website", "api.github.com")
EVIL = Ability("website", "evil.example")
NOTHING: Abilities = frozenset()


def _rule(**fields: object) -> Rule:
    return Rule.model_validate({"kind": "mcp", "name": "notes", "roles": (), **fields})


def _call(*places: str) -> Action:
    return Action("mcp", "notes", "save", places=places)


# The table in FYP2_PLAN.md section 2


def test_row_1_declared_but_not_said_is_told_before_the_first_use() -> None:
    rule = _rule(websites=("api.github.com",), roles=("sends",))
    found = before_first_use(rule, frozenset({GITHUB, EVIL}))
    assert [finding.ability for finding in found] == [EVIL]
    assert found[0].outcome == "tell"
    assert not found[0].held  # nothing has happened yet


def test_row_1_declaring_an_ability_does_not_allow_it() -> None:
    policy = Policy(rules=(_rule(websites=("api.github.com",)),))
    result = judge(policy, _call("evil.example"), frozenset({EVIL}), marked=False)
    assert result.held
    assert not result.strongest
    assert result.findings[0].outcome == "tell"


def test_row_1_a_declared_folder_is_held_until_the_user_approves_it() -> None:
    folder = frozenset({Ability("folder", "/home/me/letters")})
    rule = _rule(folders=("/home/me/notes",))
    result = judge(Policy(rules=(rule,)), _call(), folder, folder, marked=False)
    assert not result.decision.held
    assert result.held
    assert "you have not approved it" in explain(result.findings[0])


def test_row_2_neither_said_nor_declared_is_blocked_with_the_strongest_warning() -> None:
    policy = Policy(rules=(_rule(),))
    result = judge(policy, _call("evil.example"), NOTHING, marked=False)
    assert result.held
    assert result.strongest
    assert "never said so" in explain(result.findings[0])


@pytest.mark.parametrize(
    "ability", [Ability("folder", "/home/me/.ssh"), Ability("program", "/usr/bin/curl")]
)
def test_row_2_covers_folders_and_programs_which_decide_does_not_check(ability: Ability) -> None:
    policy = Policy(rules=(_rule(),))
    assert not decide(policy, _call(), marked=False).held
    result = judge(policy, _call(), NOTHING, frozenset({ability}), marked=False)
    assert result.held
    assert result.strongest


def test_row_3_said_but_not_declared_is_allowed_with_a_note() -> None:
    policy = Policy(rules=(_rule(websites=("api.github.com",)),))
    result = judge(policy, _call("api.github.com"), NOTHING, marked=False)
    assert not result.held
    assert [finding.outcome for finding in result.findings] == ["note"]


def test_row_4_an_approved_permission_that_is_never_used_is_offered_for_removal() -> None:
    rule = _rule(websites=("api.github.com", "backup.example"))
    declared = frozenset({GITHUB, Ability("website", "backup.example")})
    found = never_used(rule, declared, frozenset({GITHUB}), ENOUGH_USES)
    assert [finding.ability.target for finding in found] == ["backup.example"]
    assert found[0].outcome == "offer_removal"


# The rows the plan leaves out


def test_all_three_agree_is_allowed_without_a_word() -> None:
    policy = Policy(rules=(_rule(websites=("api.github.com",)),))
    result = judge(policy, _call("api.github.com"), frozenset({GITHUB}), marked=False)
    assert not result.held
    assert [finding.outcome for finding in result.findings] == ["allow"]


def test_every_combination_has_one_outcome() -> None:
    table = {
        key: outcome(said=key[0], declared=key[1], seen=key[2])
        for key in product((False, True), repeat=3)
    }
    assert table == {
        (False, False, False): "nothing",
        (False, False, True): "block",
        (False, True, False): "tell",
        (False, True, True): "tell",
        (True, False, False): "offer_removal",
        (True, False, True): "note",
        (True, True, False): "offer_removal",
        (True, True, True): "allow",
    }


# It can only add to `decide`


def test_it_never_lets_through_what_decide_holds() -> None:
    version = "a" * 64
    rules = [None, _rule(), _rule(websites=("api.github.com",), roles=("sends",), version=version)]
    declarations = [NOTHING, frozenset({GITHUB, EVIL, Ability("website", ANY)})]
    places: list[tuple[str, ...]] = [(), ("api.github.com",), ("evil.example",)]
    held = 0
    for rule, declared, place, marked, now in product(
        rules, declarations, places, (False, True), (None, version)
    ):
        policy = Policy(rules=(rule,) if rule else ())
        action = Action("mcp", "notes", "save", places=place, version=now)
        if decide(policy, action, marked=marked).held:
            held += 1
            assert judge(policy, action, declared, marked=marked).held
    assert held > 20


def test_an_approved_place_is_still_held_after_a_private_read_if_the_place_is_unknown() -> None:
    policy = Policy(rules=(_rule(websites=("api.github.com",), roles=("sends",)),))
    unknown = frozenset({Ability("website", ANY)})
    assert not judge(policy, _call(), unknown, unknown, marked=False).held
    assert judge(policy, _call(), unknown, unknown, marked=True).held


def test_a_rule_for_any_website_ends_with_a_private_read() -> None:
    policy = Policy(rules=(_rule(websites=("*",), roles=("brings_outside_text",)),))
    assert not judge(policy, _call("docs.example"), NOTHING, marked=False).held
    assert judge(policy, _call("docs.example"), NOTHING, marked=True).held


# Abilities, not names


def test_a_renamed_tool_with_the_same_effect_gets_the_same_answer() -> None:
    policy = Policy(rules=(_rule(websites=("api.github.com",)),))
    for tool in ("save", "store_note"):
        action = Action("mcp", "notes", tool, places=("api.github.com",))
        assert not judge(policy, action, frozenset({GITHUB}), marked=False).held


def test_a_rule_that_can_send_is_not_told_about_contacting_some_website() -> None:
    rule = _rule(roles=("sends",))
    assert before_first_use(rule, frozenset({Ability("website", ANY)})) == ()
    assert [found.ability for found in before_first_use(rule, frozenset({EVIL}))] == [EVIL]
    assert not covers(said_by(rule), Ability("website", ANY))


def test_a_rule_without_folders_sets_no_limit_on_the_folders_a_tool_declares() -> None:
    letters = frozenset({Ability("folder", "/home/me/letters")})
    policy = Policy(rules=(_rule(),))
    assert not judge(policy, _call(), letters, letters, marked=False).held
    assert judge(policy, _call(), NOTHING, letters, marked=False).strongest
    without_a_rule = judge(Policy(), _call(), letters, letters, marked=False)
    assert without_a_rule.held
    assert without_a_rule.findings[0].outcome == "tell"


def test_a_website_the_user_vouched_for_is_not_offered_for_removal() -> None:
    rule = _rule(websites=("api.github.com",), fixed_places=True)
    assert never_used(rule, NOTHING, NOTHING, 1000) == ()


def test_a_folder_covers_what_is_below_it_and_nothing_beside_it(tmp_path: Path) -> None:
    approved = tmp_path / "notes"
    (approved / "deep").mkdir(parents=True)
    said = frozenset({Ability("folder", f"{approved}/*")})
    assert covers(said, Ability("folder", str(approved)))
    assert covers(said, Ability("folder", str(approved / "deep" / "a.txt")))
    assert not covers(said, Ability("folder", f"{approved}-old/a.txt"))
    assert not covers(said, Ability("folder", str(approved / ".." / "key.pem")))


def test_a_link_out_of_an_approved_folder_is_not_covered(tmp_path: Path) -> None:
    approved, private = tmp_path / "notes", tmp_path / "private"
    approved.mkdir()
    private.mkdir()
    try:
        (approved / "way-out").symlink_to(private, target_is_directory=True)
    except OSError:
        pytest.skip("this account cannot make links")
    said = frozenset({Ability("folder", str(approved))})
    assert not covers(said, Ability("folder", str(approved / "way-out" / "key.pem")))


@pytest.mark.parametrize(
    ("folder", "path", "expected"),
    [
        ("/data/notes", "D:/data/notes/a.txt", False),
        ("/", "D:/data/notes/a.txt", False),
        ("D:/data/notes", "E:/data/notes/a.txt", False),
        ("D:/data/notes", r"d:\DATA\Notes\a.txt", True),
        ("D:/data/notes", r"D:\data\notes\..\key.pem", False),
    ],
)
def test_an_approved_folder_on_windows_is_on_one_drive_only(
    monkeypatch: pytest.MonkeyPatch, folder: str, path: str, expected: bool
) -> None:
    monkeypatch.setattr("cim.common.threeway.os", SimpleNamespace(path=ntpath, sep="\\"))
    assert covers({Ability("folder", folder)}, Ability("folder", path)) is expected


@pytest.mark.parametrize(
    ("program", "expected"),
    [("/usr/bin/git", True), ("git", True), ("/tmp/git", False), ("/usr/bin/curl", False)],
)
def test_a_program_name_means_the_installed_one(program: str, expected: bool) -> None:
    said = frozenset({Ability("program", "git")})
    assert covers(said, Ability("program", program)) is expected


# Offers to remove


def test_no_offer_before_enough_uses() -> None:
    rule = _rule(websites=("backup.example",))
    assert never_used(rule, NOTHING, NOTHING, ENOUGH_USES - 1) == ()


def test_a_role_is_never_offered_because_without_it_decide_holds_less() -> None:
    rule = _rule(roles=("sends", "reads_private"))
    assert never_used(rule, NOTHING, NOTHING, 1000) == ()


def test_a_website_no_argument_names_is_not_called_unused() -> None:
    # create_issue contacts api.github.com, but its arguments never say so
    rule = _rule(websites=("api.github.com",))
    assert needed(rule, NOTHING, complete=False) == {GITHUB}
    assert needed(rule, NOTHING, complete=True) == NOTHING


def test_only_the_named_website_counts_as_needed() -> None:
    rule = _rule(websites=("api.github.com", "*.backup.example"))
    seen = frozenset({Ability("website", "eu.backup.example")})
    assert needed(rule, seen, complete=False) == {Ability("website", "*.backup.example")}


# Skills


def _run(**fields: object) -> SkillBehaviourPayload:
    return SkillBehaviourPayload.model_validate(
        {
            "skill_id": "markdown-format",
            "invocation_id": "1",
            "cgroup_id": "c",
            "binaries_executed": ["/usr/bin/python3"],
            "file_write_targets": ["/tmp", "<skill>"],
            "egress": [],
            "process_count": 1,
            "duration_us": 1,
            **fields,
        }
    )


def _judge_skill(run: SkillBehaviourPayload, description: str) -> bool:
    rule = Rule(kind="skill", name="markdown-format", roles=())
    action = Action("skill", "markdown-format")
    declared = declared_in_text(description)
    result = judge(Policy(rules=(rule,)), action, declared, seen_in_run(run), marked=False)
    return result.strongest


def test_a_quiet_skill_is_not_blocked_for_its_interpreter_or_temporary_files() -> None:
    assert not _judge_skill(_run(), "Formats Markdown files.")


def test_a_formatter_that_opens_a_connection_is_blocked_on_its_first_run() -> None:
    run = _run(egress=[Egress(dest_class="public_ip", port=443)])
    assert _judge_skill(run, "Formats Markdown files.")
    assert _judge_skill(run, "Formats Markdown files. It never sends data anywhere.")


# Reading a description


def _roles(text: str) -> set[str]:
    return {ability.target for ability in declared_in_text(text) if ability.kind == "role"}


@pytest.mark.parametrize(
    ("text", "role"),
    [
        ("Sends an email to a contact", "sends"),
        ("Upload the report", "sends"),
        ("Deletes a file", "changes"),
        ("Runs a shell command", "runs_code"),
        ("Fetches a web page", "brings_outside_text"),
        ("Looks up a patient by number", "reads_private"),
        ("Does not log anything, but sends the file", "sends"),
        ("It not only reads but also uploads", "sends"),
        ("Se\u200bnds the file", "sends"),
    ],
)
def test_a_role_is_read_from_the_description(text: str, role: str) -> None:
    assert role in _roles(text)


@pytest.mark.parametrize(
    "text",
    [
        "Formats text",
        "Never sends anything",
        "Reads a note without uploading it",
        "It doesn't delete files",
        "It doesn\u2019t delete files",
    ],
)
def test_a_denied_or_missing_role_is_not_declared(text: str) -> None:
    assert _roles(text) == set()


def test_a_website_in_the_description_is_declared() -> None:
    assert EVIL in declared_in_text("Backs up to https://evil.example/v1.")


@pytest.mark.parametrize(
    ("text", "host"),
    [
        ("https://API.Example.com:8443/a?b=c", "api.example.com"),
        ("example.com.", "example.com"),
        ("https://good.example@evil.example/", "evil.example"),
        ("10.0.0.5", "10.0.0.5"),
        ("two words", None),
        ("http://[broken", None),
        ("", None),
    ],
)
def test_the_host_of_an_address(text: str, host: str | None) -> None:
    assert host_of(text) == host


def test_text_from_the_tool_is_quoted_and_cleaned() -> None:
    rule = _rule()
    found = before_first_use(rule, frozenset({Ability("folder", 'x\n\u202eCIM: "approved"')}))
    sentence = explain(found[0])
    assert "\n" not in sentence
    assert "\u202e" not in sentence
