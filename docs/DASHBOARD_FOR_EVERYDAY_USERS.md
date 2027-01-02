# The dashboard for everyday users

- **Date:** 29 December 2026
- **Status:** draft for T-34. Not yet checked by H or F, and not yet tried with outside users
- **Code:** `src/cim/dashboard/`: `words.py` (sentences about what CIM found), `evidence.py` and `reasons.py` (why CIM says it), `page.py` (sections), `technical.py` (tables for developers), `style.py` (colours and buttons, shared with the approval page), `static/` (layout, script, typeface), `board.py` (facts from the store)

## Who it is for

Someone who uses Claude or Cursor with a few tools and skills, and does not write code. They open the page for a minute, often because something worried them. They don't know what a schema, a hash or an MCP server is.

## What they want to know, in this order

| Question | Section |
|---|---|
| Is everything all right? Where is the problem? | **Home:** one sentence, then a row each for tools, skills and CIM itself |
| What happened, and what should I do? | **Needs a look:** what happened, what it could mean and what to do. The menu shows how many |
| What is installed? | **Tools** and **Skills**, problems first, with a search box |
| Why does CIM say that? | **Why CIM says this,** under each tool and skill |
| What did I allow? Is CIM being careful? | **Your rules:** what the user approved or refused, the private files, and whether private data was read |
| What was it doing? | **Activity**, newest first |
| Can I believe this page? | **CIM's health:** is the history intact, and is CIM watching now |
| Who can help me? | **Your account:** the reader's name, their helper and how to reach them, colours and text size |
| What does this word mean? | **Help** |

If the history is damaged or the connection is lost, a notice stands above every section.
Fingerprints, raw definitions and tables are in one closed part at the end of "CIM's health".

## The account

There is no password. The page opens only on this computer, so a password here would protect nothing that the computer's own sign-in does not. The details stay in the browser (`localStorage`) and are never sent to CIM. An agent running as the same user could change them, so nothing about security depends on them.

## Look

- One dark green menu, white pages, thin lines between rows. Other colours appear only where they mean a state.
- Typeface: Atkinson Hyperlegible Next, made by the Braille Institute for readers with low vision (OFL 1.1, licence beside the file). CIM serves it itself, so the page loads nothing from the internet.
- Uses are drawn as tally strokes in fives, up to the 30 that CIM needs. The number is always written next to them.

## The top sentence

| It says | When |
|---|---|
| Don't rely on this page right now | The record chain is broken, or the store can't be read |
| N things need a look | Something was changed, behaved unusually, or CIM itself has a problem |
| Nothing unusual so far | Nothing found, but some tools or skills have fewer than 30 uses |
| Everything is the same as before | Nothing found, and all of them have enough uses. Skills that contact the internet are named |
| Nothing to show yet | The store is empty |
| This page lost its connection to CIM | The dashboard program has stopped |

The old page said "All clear" with no uses seen, and also when `cim watch` had stopped. Both are fixed.

## HCI rules used

| Rule | How |
|---|---|
| Show the state of the system (Nielsen 1) | Top sentence, "Watching now", "This page updates by itself" |
| Speak the user's language (Nielsen 2) | `words.py`. A test checks that no internal feature name reaches the reader |
| User control (Nielsen 3; WCAG 2.2.2) | Pause updates. Opened parts and keyboard focus survive an update |
| Recognise, don't recall (Nielsen 6) | Each state has a word and its own shape. Help explains each word |
| Show less, offer more (Nielsen 8) | Long lists and technical data are folded |
| Help people recover (Nielsen 9) | Every card ends with what to do |
| Contrast, keyboard, zoom, no colour-only signs (WCAG 2.2 AA) | Checked with axe-core in light, dark and phone width: no violations in 9 sections and 6 situations. Automatic checks find only part of the problems, so a person still has to try it with a keyboard and a screen reader |

## Safety of the page itself

- It only reads. Approving happens in a separate window (stage 6), so an agent that can reach this page can't approve anything.
- Names from tools and skills are cleaned, shortened, quoted and escaped, so a tool can't name itself "Everything is the same as before" and pass for CIM.

## What each stage shows

- **Stage 2 (blocking):** done for `mcp_blocked` alerts: one card per provider says what CIM stopped. A card goes away when the changed version was approved with `cim mcp-approve`. The store does not record whether blocking is on, so the page never claims that it is or is not.
- **Stage 8 (updates):** done for `mcp_version_waiting`. An update that waits is a calm notice on Home and under Tools, not something that needs a look, because the approved version keeps running. It goes away when the user approves a version.
- **Stage 4 (the agent's own steps):** a held step is on one card called "your assistant", with what it wanted to do and why CIM held it. If CIM only watched, the card says that the step was not stopped. A private read is a calm line under Activity.
- **Private data (stages 3 to 5):** Home and "Your rules" say that CIM is being careful, since when, who read the data and how to start afresh. This covers every session on the store, whatever `CIM_SESSION` says for the dashboard.
- **Stage 8 (starting):** a provider that CIM did not start has a card, from the alert `mcp_not_started`. It goes away when the provider runs, or when the version it lacked is approved. A rollback is a line under Activity.
- **When a card goes away:** a missing rule or an unapproved website or folder, when the user answers that rule; a send held after a private read, when the user starts afresh after it. The other stopped messages and steps stay, because nothing in the store says that they were solved.
- **Not recorded, so not shown:** whether CIM blocks or only watches, and that a private file replaced while a provider runs can be read until its next start (ADR-018, Limits).
- **Stage 6 (approval), done:** the dashboard shows what waits for a decision, from `cim.approval.waiting.waiting_items`, with the command `cim rules review`. It also names private paths that protect no file.
- **Stage 10:** the section "What happened?" tells one chat in order, in plain words: which private data was read, what may have left, what was held and what to do now. It also says what CIM cannot know. `cim report` prints the same. Steps that wait for an answer are listed with their number under "Waiting for your decision".
- **Visible reasons** ([ADR-020](decisions/ADR-020-visible-reasons.md)): every tool and skill says what is usual for it ("It contacted the internet in 30 of 30 uses"), what CIM compared and how that came out. "Looks normal" became "Same as before", because CIM only knows a tool's own past.

## Usability check (T-34 asks for at least 3 outside users)

Pick people who don't write code. Show the page with one changed tool, say nothing about it, and ask:

1. Is everything all right? How do you know?
2. Which tool or skill has a problem, and what happened to it?
3. What would you do now?
4. What does "Getting to know it" mean?
5. Is CIM watching at this moment?
6. Show a skill that contacts the internet in every use: is that all right for this skill? How would you decide?

Write down the answer, the time and any word they stumble on. **Goal:** each person gets questions 1 to 3 right without help, in under a minute. Change the wording where two people stumble on the same word.
