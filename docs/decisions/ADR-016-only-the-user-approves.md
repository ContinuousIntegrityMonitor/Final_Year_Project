# ADR-016: only the user can approve a rule

- **Date:** 29 December 2026
- **Status:** Proposed. Shared code and a contract change, so it needs Fasih's approval before merge.
- **Task:** T-24 part 2 and T-34, stage 6 of [`FYP2_BUILD_PLAN.md`](../FYP2_BUILD_PLAN.md)
- **Code:** `src/cim/common/approval.py`, `src/cim/common/wording.py`, `src/cim/approval/`

## Problem

The agent drafts the rules, and it runs on the same account as the user. It can edit files, open a terminal, click a button and add records to the store. So a file, a "yes" in a terminal or a token in a page does not prove that a person said yes.

## Decision

1. **The rules file is only a proposal.** `<store>.rules.toml` may be written by anyone. What is in force comes from the user's signed answers in the evidence store.
2. **A passphrase signs each answer.** It makes an Ed25519 key (scrypt, about 64 MB). Only the public key is saved. CIM can check an answer but cannot make one.
3. **Answers are numbered.** An old answer added again is refused, and a missing one is noticed: CIM then holds everything.
4. **An answer covers the exact rule and version.** A changed tool, server or skill is asked about again. The version comes from what CIM sees, never from the file.
5. **Narrower applies at once, wider asks.** Fewer websites, folders or programs is narrower. Any change of roles asks, because roles are warnings: a rule without "sends" is held less often. A rule taken out of the file stays in force until the user takes it back.
6. **CIM writes the sentences.** They are fixed. Names from outside are quoted, with hidden characters written out. The page also says what a rule claims the tool does *not* do, because a missing role is the dangerous mistake.
7. **The page is separate from the dashboard.** `cim rules review` opens it on a free local port, only while it is needed. It has no script. Nothing is chosen in advance and there is no "approve all".
8. **Starting afresh needs the passphrase too.** After a new chat was opened, the user can end the mark that private data was read ([ADR-013](ADR-013-shared-rules-and-session-mark.md)). If more private data was read while the page was open, the user must look again.
9. **The same signature covers a changed MCP version.** `cim mcp-approve` asks for the passphrase. In the store, a version that says "approved" counts only when it was the first one seen or the user signed exactly it for that server and part. An older signed version cannot be put back.
10. **The agent may write the rules file.** The hook no longer guards it, because writing it changes nothing.

## Options considered

| Option | Why not |
|---|---|
| A question in the terminal | An agent can open a terminal of its own |
| A button on the dashboard, with a token | Any program on the computer can read the page and its token |
| A secret file that signs | The agent can read the same files |
| A passphrase checked by CIM, without signatures | The agent can skip the check and write the record itself |
| A confirmation on a phone | Stronger, but needs an account, a service and the internet |

## Limits

- **An agent on the same account can still win** by replacing the whole store with a new one and its own passphrase, by changing CIM's code, or by watching the user type. CIM's own Linux user (stage 8) closes most of this. `cim verify-chain --expect-tip` shows a replaced store.
- **The first passphrase is not protected.** Until the user sets one, the agent can set its own. The user must set it before the agent is first used. If CIM says a passphrase is already set, or refuses the right one, the store cannot be trusted.
- If the newest answers are cut off the end of the store while CIM is not running, only `--expect-tip` notices. An approval that was taken back could return this way.
- The mark itself is not signed. An agent with a shell can still end it without the page, until stage 8.
- The page ends the mark of one session: the one named by `CIM_SESSION` in the terminal where it was opened, or "default".
- If the browser saves the passphrase, an agent that controls that browser can approve. The page asks the user not to save it.
- A forgotten passphrase cannot be recovered. A new store is needed.
- A user can still approve a bad rule.
- Folders and programs are shown, and the page says that CIM does not check them yet. The exception is a program in a rule for the agent's own commands: the hook never holds it.
- A version that somebody approved before stage 6 has no signature, so CIM asks about it again.
- `cryptography` becomes a direct dependency. It was already installed through `mcp`.
