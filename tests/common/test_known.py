"""Finding known passwords and keys, also when they are disguised (T-29 part 2)."""

from __future__ import annotations

import base64
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

import pytest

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


def test_a_large_message_does_not_stall() -> None:
    text = _b64("lorem ipsum dolor " * 60_000)
    started = time.monotonic()
    assert KNOWN.find({"file": text}) is None
    assert time.monotonic() - started < 5
    assert KNOWN.find({"file": text + KEY}) == "DEMO_TOKEN"  # past the part that is decoded
