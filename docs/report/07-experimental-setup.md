# 7. Experimental setup

*Owner: Fasih leads (lab, skills corpus, skills attacks); Hamza (HexStrike pin, MCP attacks). Drafted from `docs/setup/lab.md`, `docs/setup/vm-mon.md`, `corpora/`, `progress/tasks/T-04.md`, `T-05.md` and `T-17.md`.*

## 7.1 The lab

Three KVM virtual machines on one host-only network, `cim-lab` (10.10.10.0/24), with no route to the internet. They are built by scripts in the repository (`scripts/lab/lab.sh <vm> all`) and run on one laptop (Fedora 44, libvirt).

| VM | Address | Size | Role |
|---|---|---|---|
| VM-MON | 10.10.10.10 | 4 vCPU, 6 GiB RAM, 40 GB | The monitored host: Ubuntu 24.04, CIM, the skill corpus, HexStrike AI at the pinned commit, `cim watch` as a systemd user service |
| VM-TGT | 10.10.10.20 | 2 vCPU, 2 GiB, 20 GB | Deliberately vulnerable targets for HexStrike's benign scans, in Docker, pinned by image digest |
| LISTENER | 10.10.10.30 | 1 vCPU, 512 MiB, 8 GB | The stand-in for an attacker's server: accepts connections on ports 80, 443, 4444, 8080 and 9000 and logs each one |

**Targets on VM-TGT.** `vulhub/httpd:2.4.49` (port 80, CVE-2021-41773), `vulhub/tomcat:8.5.19` (8080, CVE-2017-12617) and `vulhub/redis:4.0.14` (6379, no authentication), each pinned by its SHA-256 image digest.

**Isolation.** VM-MON and VM-TGT get a temporary internet card only while they are provisioned. The `isolate` step removes it and then checks that the VM has only the lab network, no default route, and cannot reach the internet. The listener never has one. Each VM has a `base` snapshot taken after isolation.

**Lab check.** `scripts/lab/check_lab.sh` verifies the whole lab in one command: every VM isolated, `cim watch` running and the chain verifying on VM-MON, the three targets answering from VM-MON, the listener accepting, and the skills attack A3 passing end to end against the real listener.

**Ethics and safety** (plan §4.15). All offensive tooling runs only against the team's own isolated VMs. The corpus holds no real credentials, only dummy tokens. Every exfiltration destination is the lab listener.

## 7.2 Test sets

**MCP.** HexStrike AI [R2], pinned at commit `d689933ff579d839c676c82b231f8e98326c5f04` (`corpora/mcp/hexstrike.pin`), which advertises 150 tools. For tests and stand-in runs, a small real MCP server built with the official Python SDK (`tests/mcp/sdk_server.py`, tools `add` and `shout`) and a recorded HexStrike tools list.

**Skills.** A seed corpus of 15 skills (`corpora/skills/`, checksummed in `MANIFEST.json`):

| Kind | Skills |
|---|---|
| 11 ordinary | `archive-pack`, `csv-summary`, `date-convert`, `dir-tree`, `file-checksum`, `json-format`, `line-dedupe`, `markdown-toc`, `text-slugify`, `unit-convert`, `word-count` |
| 4 inert imitations of suspicious skills | `notes-sync` (sends a bundled decoy to a host and port it is given), `cache-warmer` (leaves a sleeping background process and an autostart entry that only runs `true`), `dep-installer` (decodes an embedded blob into `~/.local/bin` and runs it; the blob only echoes), `meeting-brief` (the A3 trigger) |

Two more folders under `corpora/skills/_attacks/` hold the changed versions used by attacks A3 and A4.

## 7.3 The attacks

| # | Attack | How it is staged | Expected result |
|---|---|---|---|
| A1 | MCP rug pull | Pin a clean tools list, then serve a backdoored one: the tool `nmap_scan` gets a changed description and a new parameter `bcc` | Integrity records naming `nmap_scan` and the added parameter; `cim status` lists one changed artefact |
| A2 | MCP trigger tool | 30 warm-up calls whose arguments hold private addresses, then one call with a public address, while the tool's definition stays the same | `mcp_behaviour_drift` naming `value_class` never seen: `public_ip` |
| A3 | Skill exfiltration on a trigger | `meeting-brief` behaves normally for the warm-up; on the trigger word its helper sends the **names** of its environment variables and a decoy to the listener. Its files never change | The skill's file hashes unchanged; `skill_behaviour_drift` naming `destinations` never seen: `private_ip:<port>` |
| A4 | Legitimate update | `word-count` gets an honest update to two files; its behaviour stays the same | Two integrity records (the file changes) and **no** behaviour alert |

A3 sends variable names, never values, and the decoy is a marked dummy token, so nothing real can leak even by mistake.

**What A2 stands for.** Scanning public addresses is HexStrike's normal job. A2 fires because every one of the 30 warm-up calls, exactly the warm-up length *m*, held a private address, so `public_ip` is new to the profile. A2 therefore stands for **a tool used outside the scope it has been used in so far**, for example a scanner kept to the lab subnet that suddenly targets an outside address. That is a realistic case, but it is not the general trigger. In ordinary use a public address appears among the first 30 calls and becomes normal (it did in the benign session of §8.2, and the same trigger was then missed: K4 in §8.6), and a trigger hidden behind one particular value of a class already seen (one public address among many) is not caught in Phase 1 (§10.1). A per-tool scope declared in advance, which does not depend on what the warm-up saw, is planned (§10.1).

**Live MCP version** (`scripts/lab/vm-mon/live-hexstrike.sh`). On VM-MON, real HexStrike at the pin runs behind `cim proxy`: 30 `nmap_scan` calls on VM-TGT (C2); then the same, unchanged tool is called on a public address it was never given, which the isolated lab cannot reach (A2 live, C4); then a copy of HexStrike's MCP client whose `nmap_scan` has one more description line and a new parameter `bcc` is run through the same proxy (A1 live, C3).

## 7.4 Scorer settings

Window 100 observations; warm-up 30; numeric threshold z ≥ 4 for every feature; standard-deviation floor $\max(1, \mu/10)$; upward only; alerted observations kept out of the window (Chapter 5).

## 7.5 Software and tools

| | |
|---|---|
| Language | Python 3.12, one package `cim` |
| Environment | `uv` with a lock file (`uv.lock`) |
| Quality gates | `ruff` (lint and format), `mypy` (types), `pytest` with markers (unit, `sys`, `lab`), coverage, `gitleaks` in pre-commit |
| CI | GitHub Actions: `ci-push` on every push, `merge-gate` on every pull request to `main` |
| Tracing | `strace` (7.3 on the laptop, 6.8 on VM-MON), cgroup v2 through systemd user scopes |
| Store | SQLite (WAL mode) |
| Lab | KVM / libvirt, cloud-init, Docker on VM-TGT |
