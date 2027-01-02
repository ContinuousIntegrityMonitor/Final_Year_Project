"""Finding known passwords and keys, also when they are disguised (T-29 part 2)."""

from __future__ import annotations

import base64
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

import pytest

from cim.common import known
from cim.common.known import KnownSecrets, load_known

KEY = "zq7RkT2mWv9LpX4sBn8YcJ6dHf3GaE5u"  # made up, gitleaks:allow
KNOWN = KnownSecrets([("DEMO_TOKEN", KEY)])


def _b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


@pytest.mark.parametrize(
    "hide",
    [
        pytest.param(lambda k: k, id="plain"),
        pytest.param(lambda k: f"please keep {k}, thanks", id="in a sentence"),
        pytest.param(_b64, id="base64"),
        pytest.param(lambda k: _b64(k).rstrip("="), id="base64 without padding"),
        pytest.param(lambda k: _b64("a" + k), id="base64 shifted by one"),
        pytest.param(lambda k: "x" + _b64("ab" + k), id="base64 glued to a letter"),
        pytest.param(lambda k: _b64(_b64(k)), id="base64 twice"),
        pytest.param(lambda k: quote(_b64(_b64(k)), safe=""), id="base64 twice, percent"),
        pytest.param(lambda k: _b64(k)[:10] + "\n" + _b64(k)[10:], id="base64 on two lines"),
        pytest.param(lambda k: base64.b64encode(k.encode("utf-16-le")).decode(), id="utf-16"),
        pytest.param(
            lambda k: base64.urlsafe_b64encode(b"\xff\xfe" + k.encode()).decode(), id="url"
        ),
        pytest.param(lambda k: k.encode().hex(), id="hex"),
        pytest.param(lambda k: k.encode().hex(" ").upper(), id="hex with spaces"),
        pytest.param(lambda k: "".join(f"\\x{b:02x}" for b in k.encode()), id="hex escapes"),
        pytest.param(lambda k: "".join(f"%{b:02X}" for b in k.encode()), id="percent"),
        pytest.param(lambda k: "".join(f"&#{ord(c)};" for c in k), id="html"),
        pytest.param(lambda k: " ".join(k), id="spaces"),
        pytest.param(lambda k: "-".join(k), id="dashes"),
        pytest.param(lambda k: k.upper(), id="capitals"),
        pytest.param(lambda k: k[::-1], id="reversed"),
        pytest.param(lambda k: k[8:], id="most of it"),
    ],
)
def test_a_disguised_key_is_found(hide: Callable[[str], str]) -> None:
    assert KNOWN.find({"q": hide(KEY)}) == "DEMO_TOKEN"


def test_a_key_split_over_two_fields_is_found() -> None:
    assert KNOWN.find({"a": KEY[:15], "b": [KEY[15:]]}) == "DEMO_TOKEN"


def test_a_key_used_as_a_field_name_is_found() -> None:
    assert KNOWN.find({KEY: 1}) == "DEMO_TOKEN"


def test_two_decoded_pieces_never_make_up_a_key_together() -> None:
    halves = [KEY[10:18], KEY[18:26]]
    short = KnownSecrets([("A", KEY[10:26])])
    assert short._match("".join(halves)) == "A"
    assert short._match(known._joined(halves)) is None


def test_the_mark_between_pieces_cannot_hide_a_key() -> None:
    gap = known._GAP
    assert KNOWN.find({"q": gap.join(KEY)}) == "DEMO_TOKEN"
    assert KNOWN.find({"q": _b64(KEY)[:20] + gap + _b64(KEY)[20:]}) == "DEMO_TOKEN"


def test_many_small_pieces_are_searched_together(monkeypatch: pytest.MonkeyPatch) -> None:
    """One search for each layer, not for each piece: on Windows every search can be slow."""
    searched: list[str] = []
    squash = known._squash
    monkeypatch.setattr(known, "_squash", lambda text: searched.append(text) or squash(text))
    assert KNOWN.find({"body": "An ordinary message of some length. " * 60}) is None
    assert len(searched) <= 1 + known.LAYERS


def test_ordinary_text_is_not_a_key() -> None:
    text = (Path(__file__).parents[2] / "docs" / "FYP2_PLAN.md").read_text(encoding="utf-8")
    assert KNOWN.find({"body": text, "n": 12345678, "ok": True}) is None
    assert KnownSecrets([]).find({"body": KEY}) is None


def test_keys_of_one_kind_are_not_confused() -> None:
    known = KnownSecrets([("A", "sk-ant-api03-" + KEY)])
    assert known.find("a key looks like sk-ant-api03-xxxxxxxx") is None


def test_encrypted_and_reworded_data_is_not_recognised() -> None:
    """The known limit: here only the session mark helps."""
    encrypted = bytes(b ^ 0x5A for b in KEY.encode())
    assert KNOWN.find({"q": base64.b64encode(encrypted).decode()}) is None


def test_values_come_from_variables_and_files(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\nNODE_ENV=production\nexport DB_PASSWORD='hunter2-blue'\n"
        "LABEL=a long name without digits\n",
        encoding="utf-8",
    )
    netrc = tmp_path / ".netrc"
    netrc.write_text("machine x.example login me password tulip-9-field\n", encoding="utf-8")
    pem = tmp_path / "id_test"
    kind = "PRIVATE KEY"
    pem.write_text(
        f"-----BEGIN {kind}-----\n{KEY}\n{KEY[::-1]}\n-----END {kind}-----\n", encoding="utf-8"
    )
    env = {"MY_API_KEY": "orange-7-lamp", "HOME": "/home/someone", "SECRET_FILE": str(env_file)}
    known = load_known(env, [env_file, netrc, pem, tmp_path / "missing"])
    assert known.find("orange-7-lamp") == "MY_API_KEY"
    assert known.find("hunter2-blue") == ".env"
    assert known.find("tulip-9-field") == ".netrc"
    assert known.find(f"{KEY}\n{KEY[::-1]}") == "id_test"
    assert known.find(["production", "/home/someone", str(env_file)]) is None


@pytest.mark.parametrize(
    "path",
    [
        r"D:\work\keys\service.json",
        "D:/work/keys/service.json",
        r".\keys\service.json",
        r"..\keys\service.json",
        "../keys/service.json",
        r"~\keys\service.json",
        "/work/keys/service.json",
    ],
)
def test_only_the_path_of_an_existing_file_is_not_a_secret(
    monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    env = {"SECRET_FILE": path}
    monkeypatch.setattr("cim.common.known.os.path.exists", lambda _: True)
    assert load_known(env, []).find(path) is None
    monkeypatch.setattr("cim.common.known.os.path.exists", lambda _: False)
    assert load_known(env, []).find(path) == "SECRET_FILE"  # a secret that looks like a path


def test_a_value_that_is_no_path_stays_a_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("cim.common.known.os.path.exists", lambda _: True)
    assert load_known({"MY_TOKEN": KEY}, []).find(KEY) == "MY_TOKEN"


@pytest.mark.parametrize("path", [r"\\files.example\share\key.json", "//files.example/share/key"])
def test_a_network_path_is_not_looked_up_on_windows(
    monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    looked: list[object] = []
    monkeypatch.setattr("cim.common.known._WINDOWS", True)
    monkeypatch.setattr("cim.common.known.os.path.exists", lambda p: bool(looked.append(p)) or True)
    known = load_known({"SECRET_FILE": path}, [])
    assert looked == []  # looking would contact the host
    assert known.find(path) == "SECRET_FILE"


def test_a_large_message_does_not_stall() -> None:
    text = _b64("lorem ipsum dolor " * 60_000)
    started = time.monotonic()
    assert KNOWN.find({"file": text}) is None
    assert time.monotonic() - started < 5
    assert KNOWN.find({"file": text + KEY}) == "DEMO_TOKEN"  # past the part that is decoded


@pytest.mark.parametrize(
    "encoding", ["utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-8"]
)
def test_a_key_file_saved_by_a_windows_editor(tmp_path: Path, encoding: str) -> None:
    file = tmp_path / ".env"
    file.write_bytes(f"API_TOKEN={KEY}\n".encode(encoding))
    assert load_known({}, [file]).find(f"see {KEY}") == ".env"


def test_one_damaged_letter_does_not_hide_the_other_keys(tmp_path: Path) -> None:
    file = tmp_path / ".env"
    file.write_bytes(b"NAME=caf\xe9\nAPI_TOKEN=" + KEY.encode())
    assert load_known({}, [file]).find(KEY) == ".env"


@pytest.mark.parametrize("zero", ["\u0660", "\u06f0", "\u0966", "\uff10"])
def test_a_key_with_its_digits_in_another_script(zero: str) -> None:
    other = "".join(chr(ord(zero) + int(sign)) if sign.isdigit() else sign for sign in KEY)
    assert other != KEY
    assert KNOWN.find({"text": f"\u06cc\u06c1 {other} \u06c1\u06d2"}) == "DEMO_TOKEN"
    assert KnownSecrets([("PIN_TOKEN", other)]).find(KEY) == "PIN_TOKEN"


def test_ordinary_urdu_text_is_not_a_key() -> None:
    assert (
        KNOWN.find("\u0645\u0631\u06cc\u0636 \u06f1\u06f2\u06f3\u06f4\u06f5 \u0622\u062c") is None
    )
