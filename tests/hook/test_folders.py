"""A command on a whole folder that holds private files (T-24, ADR-014)."""

from __future__ import annotations

import ntpath
from pathlib import Path
from types import SimpleNamespace

import pytest

from cim.common.schema.policy import Policy
from cim.hook.check import _folder_holds


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """Windows' own path rules, also when the tests run on Linux. Every folder exists."""
    paths = SimpleNamespace(**vars(ntpath))
    paths.isdir = paths.exists = lambda _: True
    monkeypatch.setenv("USERPROFILE", r"C:\Users\me")
    monkeypatch.setattr("cim.common.policy._WINDOWS", True)
    monkeypatch.setattr("cim.hook.check.os", SimpleNamespace(path=paths, sep="\\"))


@pytest.mark.usefixtures("windows")
@pytest.mark.parametrize(
    ("folder", "held_by"),
    [
        (r"C:\Users\me", "~/.ssh/*"),
        (r"D:\data", "/data/patients/*"),
        (r"E:\DATA", "/data/patients/*"),
        ("D:\\", "/data/patients/*"),
        (r"D:\work", None),  # another drive than the home folder
        (r"D:\dat", None),
    ],
)
def test_a_folder_on_any_windows_drive(folder: str, held_by: str | None) -> None:
    policy = Policy(private_paths=("/data/patients/*",))
    assert _folder_holds(policy, folder, look_inside=False) == held_by


def test_a_folder_on_this_system(tmp_path: Path) -> None:
    (tmp_path / "data" / "patients").mkdir(parents=True)
    (tmp_path / "data" / "other").mkdir()
    pattern = f"{tmp_path.as_posix()}/data/patients/*"
    policy = Policy(private_paths=(pattern,))
    assert _folder_holds(policy, str(tmp_path / "data"), look_inside=False) == pattern
    assert _folder_holds(policy, str(tmp_path / "data" / "other"), look_inside=False) is None
