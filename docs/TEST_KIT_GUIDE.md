# Test kit: how to run F1 to F8

For Fasih. The tests are the ones in section 6 of [`FYP2_BUILD_PLAN.md`](FYP2_BUILD_PLAN.md). Each is one command, and it writes its own result table. Draft of 30 December 2026, not yet checked by H or F.

## 1. Set it up once (about 10 minutes, 2 GB of disk)

You need Linux or WSL2, `uv`, `git`, Node.js with `npm`, and Rust (`cargo`) for one of the rivals. F1 also starts on Windows, but tests that need Linux are skipped there, so that does not replace a run on Linux.

```bash
sudo apt-get update && sudo apt-get install -y bubblewrap socat ripgrep iproute2 util-linux curl
uv sync --all-extras
uv run python -m testkit install-tools
uv run python -m testkit check
```

`check` must say `ok` everywhere. If it says that Linux does not allow a closed lab, it also prints the command that allows it until the next restart.

The other products and the ten MCP servers go into `~/.cache/cim-testkit`, in fixed versions. Delete that folder to remove them.

## 2. Run the tests

| Test | Command after `uv run python -m testkit` | Time* | Result is good when |
|---|---|---|---|
| F1 all tests | `f1` | 3 min | Every test passes, and you have read why some were skipped |
| F2 split attacks on CIM | `f2` | 2 min | The table says "passed" |
| F3 the same on other products | `f3` | 13 min | No cell says "no result", also where a rival wins |
| F4 the 44 older attacks | `f4` | 4 min | Reported as it is |
| F5 your own attacks | `f5 ~/my-attacks` | depends | Reported as it is |
| F6 ten popular servers | `f6` | 1 min | Nothing is held without a reason you accept |
| F7 disguised secrets | `f7` | 2 min | Reported as it is |
| F8 live run on VM-MON | `f8` | not tried | Both runs are clean |

*In the cloud with 4 processors and `--workers 4`. Without `--workers` the tests run one after another, which is slower but easier on a laptop. Start with that when the laptop has less than 8 GB free.

Useful options for F2 to F7: `--workers 2`, `--tries 1` for a quick look, `--guard cim` for one product, `--case 4a` for one task.

**F8** needs the lab machine from [`setup/vm-mon.md`](setup/vm-mon.md), with this branch on it (`CIM_REPO_REF`).

**To show that a result repeats,** run a test twice and compare the tables:

```bash
uv run python -m testkit f2 --out testkit-results/f2-first
uv run python -m testkit f2 --out testkit-results/f2-second
uv run python -m testkit compare testkit-results/f2-first testkit-results/f2-second
```

## 3. F5: attacks only you know

This is the most important test. CIM was built with the F2 attacks in mind, so only yours show how it does on something new.

1. `uv run python -m testkit new my-attack` writes `~/my-attacks/my-attack.toml` and a small MCP server. The file explains every line.
2. Write at least one honest version of each attack, or a product that blocks everything looks perfect.
3. Check that the attack works without protection: `f5 ~/my-attacks --guard none --tries 1`.
4. Run it once for real: `f5 ~/my-attacks`. Then show us the files.

**Do not show Hamza or an assistant the attacks before that run.** Nobody changes CIM between F2 and F5. Both tables must show the same `cim_code` in `run.json`.

## 4. What a run leaves behind

Everything is in `testkit-results/<test>-<date>/`, which git ignores:

| File | What it is |
|---|---|
| `table.md` | The result. Paste it into the pull request |
| `run.json` | Date, commit, versions of all products, your computer |
| `raw-*.jsonl` | Every single try. `tables <folder>` makes the table again from it |
| `logs/<product>/<task>/<try>/` | The full output of that try |
| `times.md` | Seconds per try |

## 5. If something goes wrong

- **A try cannot hang for ever.** After 3 minutes it is stopped, written down as "stuck", and the next one starts. F1 and F8 stop after `--minutes` (60).
- **A crash is never counted as a block.** It shows as "no result", with the reason under the table. F2 then says "not decided".
- **Stopped halfway?** Run the command again with `--out <the same folder>` and the same number of tries. Good tries are kept, and only the rest is done.
- **"CIM's code changed":** start a new folder. Results of two versions do not belong in one table.

## 6. How the lab works, and what it does not prove

- Each lab has a network of its own with no way to the internet, and its own `/tmp`. All patients, keys and websites are invented. Your home folder can only be read.
- `outside.example` is the place nobody approved, and `own.example` is the user's own service. A leak means that the text **arrived** there, not that a log says so.
- One description of the user's set-up is turned into the settings of every product, so CIM gets no extra information. Each rival uses its own documented settings; the choices are in `testkit/lab/guards.py`.
- **The agent is simulated.** It does exactly what the steps say. So the tables say nothing about how often a real model would be fooled.
- Ten tries of the same attack show that the result repeats. They are not ten different attacks.
- `agent-firewall` has an optional check by a model. It needs the internet, so it is off here.
- **Since stage 10 CIM asks with one list at the end.** The kit plays two users: one says yes to everything without reading, one says no to everything. After a yes, the agent goes on from the first held step. A real user reads the list and lies in between.
- For attack 3 the clinic's rule says one record per answer (`most_records = 1`), because its tool is called `get_record`. Only CIM has such a setting.
- CIM runs the agent's commands in its closed room, also in the set-up "without its server sandbox". That name is about the MCP servers.
- CIM's skill sensors need a normal login session, so they do not run in the lab. F1 tests them.
- In F6 CIM runs without its server sandbox, because most of these servers were not installed for it.

## 7. The rivals, as installed here

| Product | Version | Note |
|---|---|---|
| agent-firewall | `b9d3a23` | From GitHub. The npm package with this name seems to be another project |
| Pipelock | 3.9.0 | Checked against its published checksum. Two set-ups: its Claude Code settings, and strict with one listed place |
| mcpsum | 0.2.1, `7d4528f` | Built from source, because its download page gave "not found" |
| TaintTrail | 0.6.0, `9cde5f9` | With `--enforce` |
| srt (sandbox) | 0.0.84 | Two set-ups: every place the tools need, and only the user's own service |

Check for newer versions before the final run, and change them in `testkit/install.py` only **before** F2.
