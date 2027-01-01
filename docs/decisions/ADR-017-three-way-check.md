# ADR-017: the three-way check

- **Date:** 29 December 2026
- **Status:** Proposed, tested only in a cloud container. Shared code, so it needs Fasih's approval before merge.
- **Task:** T-24 part 3, stage 7 of [`FYP2_BUILD_PLAN.md`](../FYP2_BUILD_PLAN.md)
- **Code:** `src/cim/common/threeway.py`, `declared.py`, `usage.py`, and `src/cim/mcp/declared.py`. Used by `src/cim/mcp/sending.py` (mode `enforce`) and the approval page

## Problem

The shared rules (ADR-013) know only what the user approved. They cannot tell a tool that openly asks for more from one that does something nobody mentioned, and they do not look at folders or programs. A tool that is bad from its first day (lab attacks M07, M11 and X09) is missed because CIM learned from the tool itself.

## Decision

1. **Compare abilities, not names.** An ability is a website, a folder, a program or one of the five roles.
2. **The table has eight rows, not four.** The first version of `FYP2_PLAN.md` section 2 left out three cases:

   | Said | Declared | Seen | What CIM does |
   |---|---|---|---|
   | No | Yes | Any | Tell the user before the first use. If it happens anyway, hold it |
   | No | No | Yes | Block, strongest warning |
   | Yes | No | Yes | Allow, with a note |
   | Yes | Yes | No | Offer to remove |
   | Yes | No | No | Offer to remove *(added)* |
   | Yes | Yes | Yes | Allow *(added)* |
   | No | No | No | Nothing *(added)* |

3. **A declaration never allows anything.** `judge` starts from `decide` and can only hold more. Otherwise a bad tool would simply declare everything.
4. **Labels only add.** `readOnlyHint` never cancels "deletes files". The MCP library itself says not to trust these labels. A label that is absent counts as "says nothing".
5. **Fixed word lists read the description.** No model. A missed word leads to a stronger warning, not a weaker one. "Never sends data" does not count as declaring that it sends.
6. **Roles are never offered for removal.** They are warnings: without `sends`, the session rule holds less.
7. **An offer needs 30 uses** of the same approved version, the same number as the behaviour profiles.
8. **Only items of the rules file are saved** (`<store>.run/usage.sqlite`), never the website or folder that was really used. So the shared contract does not change.
9. **What CIM cannot see is not called unused.** `create_issue` contacts GitHub, but its arguments never say so.
10. **A rule without folders sets no limit on folders**, and the same for programs. The approval page says first that the tool uses files. After that, what it declares is allowed and what it hides is blocked. A rule that does name folders holds every other one. Websites are stricter: a rule without websites allows none (ADR-013).
11. **What a tool declares is read from the approved tool list in the store**, once for each version. If that list cannot be found, CIM uses the milder words, because it cannot say that the maker kept quiet.
12. **The reasons of ADR-013 and ADR-015 come first.** The refusal says "neither the user nor the tool's maker mentioned" only when no more serious reason applies.
13. **The approval page shows both results:** what the tool declares and the rule leaves out, before approval; and what was approved but never used, after 30 uses. The user removes it by making the rule in the file narrower.

## Options considered

| Option | Why not |
|---|---|
| Add the website to each behaviour record | Changes the contract and stores where private work goes |
| Read absent labels as the protocol's worst case | Warns about every tool without labels, all 150 of HexStrike's |
| Let a model read the description | It can be talked into things by the text it reads. It may add a second opinion later (T-32) |

## Limits

- **An MCP server can still act unseen.** CIM sees the arguments of a call, not what the server does with them. Blocking row 2 for a server's own connections needs the sandbox of stage 8.
- **Skill records have no website names and no file reads**, only that something was contacted. A second, wrong website looks the same as the approved one until Fasih's side records more.
- For a skill, this check runs on a finished run. Stopping it beforehand needs his check before the script starts, or the sandbox.
- A bad tool that declares an ability gets a hold and a question, not the strongest warning. The user can still say yes.
- The word lists are English only. How often they are right has not been measured.
- A relative path is not checked, because only the server knows where it starts.
- A hidden folder is noticed only in an argument whose name says that it is a file or folder.
- A server whose tools do not list their arguments is blocked when a call names a folder that its rule does not.
- An offer can be wrong when a use was not counted: uses are saved about half a second after the call, so that no message waits for the disk, and the last ones are lost if CIM is stopped by force before that. So the page says "CIM has not seen it do so", not "never".
- An offer may name the last website of a rule with `fixed_places`. Removing it must also remove `fixed_places`, or the rules file is refused.
