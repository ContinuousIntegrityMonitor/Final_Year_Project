# 6. Experimental Setup

*Owner: Muhammad Fasih Ud Din (lab, skills corpus, skills attacks); Muhammad Hamza Farooq (HexStrike pin, MCP attacks).*

## 6.1 The lab

All evaluation runs in an isolated lab of three KVM virtual machines on one laptop, joined by one private network, `cim-lab` (10.10.10.0/24), with no route to the internet ({fig:lab}, {tab:vms}). VM-MON is the computer being protected: the agent's tools and skills and CIM itself run there, and the demo script plays the agent. VM-TGT holds deliberately vulnerable targets that HexStrike scans during normal work. The LISTENER plays the attacker's server and logs every byte it is sent, so the lab can prove what a misbehaving skill actually sent out. The VMs are built and isolated by scripts, and `scripts/lab/check_lab.sh` checks the whole lab in one command. All offensive tooling runs only against these VMs, and the corpus holds no real credentials.

@figure lab | The three-VM lab. Arrow 1 is normal work (HexStrike's scans of VM-TGT, through `cim proxy`); arrow 2 is the simulated attack A3 (a triggered skill sends data to the listener)

| VM | Address | Size | Role |
|---|---|---|---|
| VM-MON | 10.10.10.10 | 4 vCPU, 6 GiB | The monitored host: Ubuntu 24.04, CIM, the 15-skill corpus, HexStrike AI at the pinned commit |
| VM-TGT | 10.10.10.20 | 2 vCPU, 2 GiB | Practice targets in Docker, pinned by digest: `httpd` 2.4.49, `tomcat` 8.5.19, `redis` 4.0.14 |
| LISTENER | 10.10.10.30 | 1 vCPU, 512 MiB | The fake attacker's server: accepts connections on ports 80, 443, 4444, 8080 and 9000 and logs each |
Widths: 12 14 16 58
Table: The lab's virtual machines {#vms}

**Test sets.** MCP: HexStrike AI pinned at commit `d689933` (150 tools), and a small server built with the official MCP SDK for the automated tests. Skills: a corpus of 15 skills, 11 ordinary ones and 4 inert imitations of suspicious skills, one of which, `meeting-brief`, is the A3 trigger.

## 6.2 How each attack experiment is carried out

Every attack experiment follows the same five steps ({fig:experiment}), so the only difference between the normal runs and the attack is the one change in step 4 ({tab:attackchange}).

@figure experiment | The five steps of every attack experiment

1. **Fresh copy.** The skills or the tool list are copied into an empty folder with a new, empty store.
2. **Baseline.** `cim inventory` hashes every skill file and pins every tool's schema.
3. **Warm-up.** 30 normal runs or calls through CIM; a single alert here fails the run.
4. **Attack.** Exactly one change, specific to the attack.
5. **Check.** The store is checked, not the screen; the command prints PASS or FAIL.

| Attack | Step 4: the one change | Step 5: PASS means |
|---|---|---|
| A1 rug pull | The MCP server is swapped for a backdoored copy | Integrity records name `nmap_scan` and the new parameter `bcc` |
| A2 trigger tool | The same, unchanged tool is called on a public address | Alert: value class `public_ip` never seen; no integrity record |
| A3 skill leak | A skill is given notes that mention "quarterly" | Alert: destination `private_ip:<port>` never seen; file hashes unchanged |
| A4 honest update | An honest new version of a skill is installed | Two file changes recorded; no behaviour alert |
Widths: 18 38 44
Table: The attack step and the pass condition of each experiment {#attackchange}

A2 stands for a tool used outside the scope of all its earlier calls: every warm-up call held a private address, so `public_ip` is new. In ordinary use a public address appears during warm-up and the same trigger is missed (K4 in Section 7.4).

## 6.3 A3 step by step (lab)

| Step | Machine | What happens | What CIM records |
|---|---|---|---|
| 1 | VM-MON | `meeting-brief` is baselined: SHA-256 of `SKILL.md` and `scripts/brief.py` | One baseline record |
| 2 | VM-MON | 30 normal runs through `cim skills exec`, each in its own cgroup | Profile: `python3`, no network destination |
| 3 | VM-MON | Its notes mention "quarterly": the same, unchanged script connects to 10.10.10.30:9000 and sends the names of its environment variables and a marked decoy | The trace of this run holds a new destination |
| 4 | LISTENER | Logs one connection from 10.10.10.10, port 9000, about 148 bytes | (the listener's own log) |
| 5 | VM-MON | The sweep re-hashes the skill | "destinations never seen: private_ip:9000"; file hashes identical |
Widths: 7 14 47 32
Table: A3 walkthrough in the lab

A1 and A2 follow the same steps on real HexStrike through `cim proxy`; A4 installs an honest second version of `word-count`. Scorer settings for every run: window 100, warm-up 30, threshold z ≥ 4.
