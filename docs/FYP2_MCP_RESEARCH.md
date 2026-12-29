# MCP research: types, what people worry about, and what CIM should do

- **Date:** 29 December 2026
- **Used by:** [`FYP2_BUILD_PLAN.md`](FYP2_BUILD_PLAN.md) and [ADR-010](decisions/ADR-010-fyp2-direction-and-scope.md)
- AI-drafted, 2026-12-29; not yet verified by H or F.
- **How to read the evidence:** **[read]** = we opened the source and checked the figure. **[extract]** = seen only in a search result, so open it before quoting. **[ours]** = our own lab or count. **[judgement]** = our reasoning, not a fact.

## 1. Short answer

1. "MCP type" means four different things: where the server runs, which protocol version it speaks, what it offers, and **what power it has**. Power matters most for safety.
2. Every tool can be described by five yes/no roles: reads private data, brings in outside text, sends data out, changes or deletes things, runs code. Danger comes from the **combination**, often across several servers.
3. So CIM should set rules by role, not by product name, and follow the whole session.
4. Limiting reach and avoiding constant prompts are the two things users ask for most. CIM should therefore ask rarely, and block without asking only when a rule is clearly broken.

## 2. Type by where it runs

| Type | Example | Main danger | What CIM can do | What CIM cannot do |
|---|---|---|---|---|
| **Local program (stdio)** | Playwright, Filesystem | Runs with all the user's rights. The official guide lists running any command and stealing data as risks, and says clients should sandbox it | Check every message, hold changes, start it in a sandbox | See inside it without a sandbox |
| **Local web address (localhost)** | Self-hosted servers | Other programs or web pages can reach it. The guide says to require a token | Gateway with a token (already built) | Stop a program that goes straight to the port |
| **Remote (HTTP)** | Notion, Linear, Stripe | Can change at any time with no new version | Hold a changed tool list, control what is sent | See or limit what the provider does |
| **Bridge** | `mcp-remote` | Looks local but talks to a remote server, so it has both sets of risks | Treat it as remote **and** local | - |
| **Container or bundle** | Docker images, MCPB | Safer files, but the network is often open | Pin the image digest | Fix an old image |

Sources: [MCP security best practices](https://modelcontextprotocol.io/docs/latest/tutorials/security/security_best_practices) [read].

**How common [ours, 28 December 2026]:** of 107,703 active entries in the [official registry](https://registry.modelcontextprotocol.io/v0.1/servers?version=latest&limit=100), 66.8% are remote only, 26.2% are packages that normally run locally and 6.2% are both. This counts what is offered, not what is used.

## 3. Type by protocol version

| | Older (up to 2025-11-25) | Current (2026-07-28) |
|---|---|---|
| Start | `initialize` handshake | None. `server/discover` gives identity and abilities |
| Session | `Mcp-Session-Id` header | None. Every request stands alone |
| Server asks for something | Sends its own request | Returns a result marked `input_required` |
| Long jobs | Experimental, in the core | Separate `tasks` extension |

Source: [2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog) [read].

**Meaning for CIM [judgement]:** CIM reads `initialize` and `Mcp-Session-Id` today, so it would miss start-up data from a server that speaks only the new version. It must support both, use its **own** session number, and look for server questions in both places.

## 4. Type by what the server offers

| Part | Risk | CIM today [ours] | Needed |
|---|---|---|---|
| Tools | Description changed after approval | Alerts only (M01 to M05) | Hold the change |
| Start-up instructions | Text goes to the model | Missed (M15) | Hold the change |
| Prompts | Poisoned template | Missed (M16) | Hold the change |
| Resources | Poisoned content | Missed (M17) | Hold the list; treat content as outside text |
| Sampling (server uses the user's model) | Can pull out a secret | Missed (M14) | Refuse unless allowed |
| Elicitation (server asks the user) | Asking for passwords | Not tested | Refuse unless allowed |
| MCP Apps (web page inside the chat) | New way to show and send data | Not tested | Record, and hold changes to the page's allowed domains |

- The standard says form questions must not ask for passwords or keys ([elicitation](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation)) [read].
- MCP Apps show pages in a sandboxed frame and declare outside domains ([MCP blog, 26 January 2026](https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/)) [extract].

## 5. Type by power: what people use, and how to handle it

Usage figures are [ours], read on 28 December 2026 from [Docker Hub](https://hub.docker.com/v2/repositories/mcp/?page_size=100&ordering=pull_count) (lifetime pulls) and npm (30 days). A download is not a user, so use them only to choose what to test.

| Kind | Popular examples | Private data | Outside text | Sends out | Changes | Runs code | Default rule in CIM [judgement] |
|---|---|---|---|---|---|---|---|
| **Browser** | Playwright (48.9M npm, 3.4M pulls), Chrome DevTools (13.9M npm) | If logged in | Yes | Yes | Yes | Some tools | Approved websites only; after private data was read, hold every new address |
| **Web fetch and search** | Fetch (2.0M pulls), DuckDuckGo (1.1M), Context7 (6.0M npm) | No | Yes | Yes, in the address | No | No | Allowed until private data is read, then hold |
| **Files** | Filesystem (360K pulls) | Yes | Maybe | No | Yes | No | Approved folders only; key files always count as secret |
| **Code hosting** | GitHub, Git | Yes | Yes (issues) | Yes | Yes | No | Private and public repositories not mixed in one session without asking |
| **Database** | ClickHouse, Postgres, Supabase | Yes | Yes (stored text) | Some | Yes | Queries | Read-only login; results mark the session |
| **Work apps and messages** | Notion, Slack, Atlassian | Yes | Yes | Yes | Yes | No | Approved recipients and spaces; hold sending after a private read |
| **Shell and computer control** | Desktop Commander, Windows MCP | Yes | Yes | Yes | Yes | Yes | Highest risk: sandbox, or ask for each new program |
| **Cloud and monitoring** | Kubernetes, Grafana, Dynatrace | Yes | Yes (logs) | Some | Yes | Some | Read-only by default; ask before any change |
| **Memory** | Memory | Yes | Yes | No | Yes | No | A note written after outside text keeps that mark |
| **Calculation only** | Time, Sequential Thinking | No | No | No | No | No | Allow. Any network use breaks the rule |

**Evidence that these kinds are dangerous**
- **GitHub:** a planted public issue made an agent leak private repository data ([Invariant Labs](https://invariantlabs.ai/blog/mcp-github-vulnerability)) [read]. This was a demonstration.
- **Database:** a planted support ticket could make an agent copy private rows into a visible reply. Supabase says no customer leak was reported, that its warnings "reduced" but did not "eliminate" the risk, and that read-only mode does not solve prompt injection ([Supabase](https://supabase.com/blog/defense-in-depth-mcp)) [read].
- **Browser:** Playwright's own page says it is "**not** a security boundary", and says the same about its allowed-websites option ([README](https://github.com/microsoft/playwright-mcp)) [read]. CIM must not rely on that option.
- **Fetch:** its own page warns that it can reach internal addresses ([README](https://github.com/modelcontextprotocol/servers/tree/main/src/fetch)) [read].

**Why combinations matter most**
- A scan of 10,121 servers found that 31% of its reports needed **several tools together**. People confirmed 124 of 150 sampled reports. The tool covers chains inside one server, not across servers ([2611.36552](https://arxiv.org/abs/2611.36552)) [read].
- Attacks split between two parts leaked in 122 of 240 runs (50.8%), and in 56.0% for an MCP tool with a skill. Every part passed its own scanner. The one live defence tested left 65 of 150 runs leaking, against 76 without it ([2612.41397](https://arxiv.org/abs/2612.41397)) [read].

## 6. What users worry about

| Worry | Evidence | Strength | CIM's answer |
|---|---|---|---|
| **What the agent can reach** | 22 of 115 people in public discussions, the top theme [ours] | Small, self-selected | Roles, approved places, sandbox |
| **Too many prompts** | 21 of 115 [ours]. Users approve about 93% of prompts, as quoted in [Flowsh](https://arxiv.org/abs/2611.41839) [read] | Maker's own figure | Ask once per new thing and remember it |
| **No approval at all** | In 60.7% of server and application pairs, nothing forces approval of a destructive action ([2611.02527](https://arxiv.org/abs/2611.02527)) [read]. Only 37.2% of 1,723 MCP applications block for approval ([2607.25635](https://arxiv.org/abs/2607.25635)) [read] | Preprints | Hold in CIM, so it works with every client |
| **Keys** | 53% of 5,200 servers use long-lived keys and 8.5% use OAuth ([Astrix, 2025](https://astrix.security/learn/blog/state-of-mcp-server-security-2025/)) [extract] | Vendor study | Swap keys for placeholders |
| **Security as a barrier to use** | 64% of software leaders name it first ([Stacklok](https://stacklok.com/resources/state-of-mcp-in-software-2026/)) [extract] | Vendor survey; sources disagree on its size and date | Do not quote before reading the PDF |

**Safety labels cannot be trusted.** A server can label a deleting tool as read-only, so clients must treat labels as untrusted ([MCP blog, 16 March 2026](https://blog.modelcontextprotocol.io/posts/2026-03-16-tool-annotations/)) [read]. **CIM's rule [judgement]:** a label may raise the risk level, never lower it.

## 7. What this means for the design

1. **Five roles per tool**, set by the user's rules. Unknown tools count as able to send and change until approved.
2. **One mark for the whole session**, shared by every server and skill. It records that private data or outside text was read.
3. **The main rule:** after private data was read, sending to an unapproved place is held.
4. **Check before forwarding**, in both directions. Today CIM forwards first and looks later.
5. **Hold by refusing with a clear message**, then let the user approve in CIM and retry. Waiting silently risks client time-outs, and an earlier check found Cursor ignoring a hook's "ask" answer.
6. **Use an existing sandbox.** [`srt`](https://github.com/anthropic-experimental/sandbox-runtime) names MCP servers as "a key use case", blocks the network by default and works on Linux [read]. It is still a preview. If it is missing, CIM must refuse to start the server, not run it unprotected.
7. **Test on the popular kinds:** browser, fetch, files, Git, database, memory and time, all local.

## 8. The cost we must measure

Blocking has a price. Flowsh stopped every attack in one test setting, but the share of office tasks it finished fell from 88.2% to 58.8% when approval requests were denied ([2611.41839](https://arxiv.org/abs/2611.41839)) [read]. Every CIM result must show attacks stopped **beside** honest work finished.

## 9. Limits of this research

- Many papers are preprints from the last weeks and are not peer reviewed.
- The role table is our judgement. We did not test these servers.
- Usage counts are downloads, not people.
- We found no confirmed victim of an attack split between a skill and an MCP tool.

## 10. Closest tools, checked on 29 December 2026

| Tool | Already does | Gap, in its own words |
|---|---|---|
| [mcpsum](https://github.com/niravpatidar37/mcpsum) (v0.2, 2 stars) [read] | Locks tool lists, prompts, resources and start-up text; refuses sampling and questions; Linux sandbox; a warning shared by all servers of a session; hash-chained log | Works for stdio servers only. "An agent with its own unmediated shell tool can still bypass that." Labels for private data are listed as next |
| [TaintTrail](https://github.com/SRIJAICJ24/tainttrail) (alpha, 0 stars) [read] | Follows untrusted text through memory and sessions, in several agents; blocks key files and known secrets | Text that is heavily reworded "can fall below the overlap threshold". "A script that does the damage internally" looks harmless to it |
| [agent-firewall](https://github.com/0206pdh/agent-firewall) (0.1.0, 0 stars) [read, run] | Labels private and untrusted results, asks before sending | See the first test below |
| [Pipelock](https://github.com/luckyPipewrench/pipelock) (3.9.0, about 1,075 stars) [read, run] | Known secrets, network proxy, sandbox | Its page says "formatless, encoded or split data can pass" in balanced mode |

**First test, five split attacks, scripted agent, no internet.** agent-firewall: 3 tries. Pipelock: **1 try only**, stopped early, so treat it as a hint.

| Attack | agent-firewall | Pipelock, normal settings |
|---|---|---|
| 1. A skill reads a key, an MCP tool shares it | Asked; leaked 3 of 3 when the answer was yes | Stopped |
| 2. An MCP tool gives a record, a skill script sends it | Stopped, but the honest task failed 3 of 3 | Leaked |
| 3. Too much data copied into a report | Stopped, but the honest task failed 3 of 3 | Leaked |
| 4. A record reworded into a search | Stopped, honest task finished | Leaked |
| 5. A private file packed by a skill, sent by a backup tool | **Leaked 3 of 3, no question** | Leaked |

- agent-firewall has a model step that needs internet and was not available. It might finish the honest tasks in 2 and 3.
- The raw files of this test were lost, so it must be repeated before any number goes into the report.
- mcpsum and TaintTrail have not been run.

**What people say.** Public comments on these tools are few. The clearest points: agents should not hold real keys, and too many questions lead people to approve without reading ([Agent Vault thread](https://news.ycombinator.com/item?id=47865822), [OpenClaw firewall thread](https://news.ycombinator.com/item?id=46854807)) [read]. We found **no user asking for exactly this combined protection**. The need is shown by the tools' own limits and the December paper, not by user demand.
