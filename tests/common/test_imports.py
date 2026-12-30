"""Import smoke: every cim submodule must import cleanly."""

from __future__ import annotations

import importlib

import pytest

MODULES = [
    "cim",
    "cim.cli",
    "cim.common",
    "cim.common.config",
    "cim.common.policy",
    "cim.common.session",
    "cim.common.chain",
    "cim.common.schema",
    "cim.common.schema.skills",
    "cim.common.schema.mcp",
    "cim.common.known",
    "cim.common.places",
    "cim.common.schema.policy",
    "cim.common.schema.session",
    "cim.common.schema.canonical",
    "cim.common.schema.envelope",
    "cim.common.store",
    "cim.common.store.baseline",
    "cim.mcp",
    "cim.mcp.lab",
    "cim.mcp.framing",
    "cim.mcp.inventory",
    "cim.mcp.proxy",
    "cim.mcp.drift",
    "cim.mcp.envelope",
    "cim.mcp.sending",
    "cim.skills",
    "cim.correlation",
    "cim.scanners",
    "cim.scanners.mcp",
    "cim.scanners.skills",
    "cim.attestation",
    "cim.attestation.hostagent",
    "cim.attestation.verifier",
    "cim.adjudicator",
    "cim.approval",
    "cim.approval.cli",
    "cim.common.approval",
    "cim.common.wording",
    "cim.dashboard",
    "cim.hook",
    "cim.hook.main",
]


@pytest.mark.parametrize("module_name", MODULES)
def test_import_module(module_name: str) -> None:
    mod = importlib.import_module(module_name)
    assert mod is not None


def test_version_string() -> None:
    import cim

    assert cim.__version__
