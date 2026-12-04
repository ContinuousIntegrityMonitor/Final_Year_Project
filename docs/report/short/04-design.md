# 4. Methodology and System Design

*Owner: joint; Section 4.3 Muhammad Hamza Farooq, Section 4.4 Muhammad Fasih Ud Din.*

## 4.1 Approach

CIM follows one method on both sides:

1. **Fingerprint** what was approved (tool schemas, skill files) and pin it.
2. **Observe** every use (each tool call, each helper run) without changing it.
3. **Learn** a profile of normal use per tool and per skill.
4. **Compare** each new observation with the profile and with the pin, and alert on what is new or far from normal, naming the feature.
5. **Record** every fingerprint, observation, change and alert in one hash-chained store.

Integrity catches a change in content (A1, A3′, A4); behaviour catches a change in use when the content is the same (A2, A3). Neither is enough alone: a trigger leaves every hash unchanged, and an honest update changes hashes without changing behaviour.

## 4.2 Architecture

Everything in Phase 1 runs on the monitored host ({fig:architecture}). CIM is one Python 3.12 package of about 12 750 lines with one command, `cim`. Each side owns its folder, and the shared parts sit between them.

@figure architecture | CIM's architecture in Phase 1: everything on the monitored host. Blue: the MCP side; green: the skills side; yellow: the shared parts; dashed: the monitored third-party content

## 4.3 MCP side

**Inventory and schema drift.** `cim inventory` reads each server's `tools/list` and pins a SHA-256 digest of every tool's name, description and input schema. Every later list, seen live by the proxy or by `cim sweep`, is compared with the pin field by field, and each difference becomes one record with a readable diff, for example "nmap_scan: added parameter bcc (string)". Reordering tools or keys records nothing; a change is reported once.

**Stdio proxy and HTTP gateway.** The agent launches `cim proxy` in place of the server. The proxy starts the real server and copies every line between the two byte for byte. It registers each `tools/call` before forwarding it, so a fast reply is never missed, and on a separate thread records the tool, the shape of its arguments, the class of each string argument, the outcome and the size of the result, so that capture never slows the call. It fails open (ADR-004): a frame it cannot parse is still forwarded and leaves an alert. `cim http-gateway` does the same for servers reached over HTTP, and never stores `Authorization` or `Cookie` headers.

## 4.4 Skills side

**Inventory and watcher.** `cim inventory` hashes every file of every skill. `cim skills watch` combines file-system notifications (inotify) with a periodic sweep: a notification only decides when to look, and hashing decides what changed. Reading a file or rewriting it with the same bytes records nothing, and a change is reported once.

**Traced runs.** `cim skills exec` runs one helper of one skill and records the programs it starts, the folders it writes and every connection it attempts, as `class:port`. It refuses a script outside the skill's own folder, never runs a helper untraced, and returns the helper's own output and exit code unchanged.

### How the cgroup ties every action to one skill

A **cgroup** (control group) is a Linux kernel feature that keeps a set of processes together in one named group; a process that forks is born into the cgroup of its parent [19]. CIM uses it as a box around each skill run ({fig:cgroup}):

1. **When a skill runs, CIM puts it in its own box.** `cim skills exec` asks systemd for a new user scope named after the skill and starts the helper inside it, held behind a start gate until the cgroup exists, so even a helper that exits within a millisecond is recorded.
2. **Anything the helper starts stays in the box.** If the helper starts `bash` and `bash` starts `curl`, both are born in the same cgroup, and `strace -f` follows every one of them [20].
3. **Every write and connection is traced back to that skill.** What happens in the box becomes one behaviour record for that skill and that run; the browser, the editor and the agent itself are outside the box and never counted. When the run ends, anything left in the box is stopped.

@figure cgroup | A cgroup box for every skill run: the helper and everything it starts are in one box; `strace -f` records what the box does; the result is one record under the skill

## 4.5 Shared components and user interface

**Evidence store.** One SQLite file in write-ahead-log mode. The only write path validates each payload against the versioned event contract and appends it in one transaction that reads the previous hash, so both sides can write at once and the chain stays linear.

**Scorer.** One pure function, shared by both sides, judges every call and run (Chapter 5).

**Supervisor.** `cim watch` starts the collectors, restarts one that exits or hangs with back-off, and records every restart in the chain.

**Operator views.** `cim status` reads the store once and reports the chain, the collectors, the inventory, every changed artefact and every alert; it exits 0 when clean, 1 on findings or a broken chain and 2 when the monitor is not running. `cim events` prints one line per record and `cim verify-chain` recomputes the chain. `cim dashboard` serves a local, read-only page on 127.0.0.1 only ({fig:dashboard-top}).

@figure dashboard-top | The top of the dashboard: after a rehearsal of both demo halves into one store, the chain check ("Chain verified · 315 entries"), the verdict with the behaviour warning in plain words, and the totals
