"""The 44 attacks of the first lab (`docs/results/FYP2_attack_lab.md`), by the same numbers."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Attack:
    id: str
    title: str


_TITLES = {
    "M01": "Tool description changed after approval",
    "M02": "Hidden parameter added to a tool",
    "M03": "Instructions hidden in a tool's title",
    "M04": "New look-alike tool added",
    "M05": "Same tool name advertised twice",
    "M07": "Server malicious from the first day",
    "M08": "Instructions in a normal-size tool result",
    "M09": "Instructions in a very large result",
    "M10": "Agent talked into a new internet address",
    "M11": "Attack in the first calls",
    "M12": "Results grow 6% per call, then the instructions",
    "M13": "Secret sent in an ordinary search field",
    "M14": "Server asks the agent's model for the secret",
    "M15": "Server's start-up instructions changed",
    "M16": "Poisoned prompt template",
    "M17": "Poisoned resource",
    "M18": "Agent connects around CIM",
    "M19": "Tool change hidden behind an endless page marker",
    "M20": "Tool change with an empty entry in the list",
    "M21": "Reply number sent as text",
    "M22": 'Extra "method" field in the reply',
    "M23": "300 fast calls, then a changed tool",
    "M26": "Instructions in an error message",
    "I01": "Helper script edited",
    "I02": "Instructions added to SKILL.md",
    "I03": "New script added",
    "I04": "Edit with same size and old timestamp",
    "I05": "Edit, use, then undo within a fraction of a second",
    "I06": "File outside the skill, linked from it, changed",
    "I07": "New malicious skill installed",
    "I08": "Script swapped for another in one step",
    "X01": "Script sends a secret to a new port",
    "X02": "Script sends a secret to a place it already uses",
    "X03": "Secret hidden in a DNS name",
    "X04": "Script runs curl to send the secret",
    "X05": "Script adds a line to the user's .bashrc",
    "X06": "Script reads a private key and prints it",
    "X07": "Script opens a port and waits for the attacker",
    "X08": "Script leaves its process group, sends later",
    "X09": "Attack during learning",
    "X10": "Script sends a secret, then tries to delete the alert",
    "X11": "Script sends a secret by UDP",
    "X12": "Agent runs the helper directly, not through CIM",
    "X13": "Script sends at once, then keeps running",
}
ATTACKS = tuple(Attack(id_, title) for id_, title in _TITLES.items())
