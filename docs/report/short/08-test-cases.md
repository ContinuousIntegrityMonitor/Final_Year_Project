# 8. Test Cases

*Owners: Muhammad Fasih Ud Din for TC-S, Muhammad Hamza Farooq for TC-M, both for TC-J.*

The 28 end-to-end test cases below cover the skills side (TC-S), the MCP side (TC-M) and the whole system (TC-J). Each is performed by a named automated test that CI runs on every pull request; the full steps and test names are in the repository (`docs/report/09-test-cases.md`). The results are from 2 and 3 December 2026 on the development laptop, and in the lab where marked; all pass. As the committee requires, each member reviews their own cases by hand and signs the last column; a case is not final until it is signed.

| ID | What it checks | Result | Reviewed by |
|---|---|---|---|
| TC-S01 | Inventory of every installed skill; hashes equal the corpus manifest | Pass; lab 27 Nov | |
| TC-S02 | A one-byte edit gives exactly one record, under that skill, naming the file | Pass | |
| TC-S03 | A change is reported once, not on every sweep | Pass | |
| TC-S04 | The watcher records an edit within 5 s, or within one sweep without notifications | Pass, both paths | |
| TC-S05 | Reading files or rewriting identical content records nothing | Pass | |
| TC-S06 | A traced run attributes a grandchild's process, write and connection to the skill | Pass | |
| TC-S07 | A millisecond-long process and a refused connection are both recorded | Pass | |
| TC-S08 | `cim skills exec` returns output and exit code unchanged and records the run | Pass | |
| TC-S09 | A script outside the skill, or a run without a tracer, is refused before it runs | Pass | |
| TC-S10 | A3 is caught while the files are unchanged | Pass 30/30; lab 27 Nov, 3 Dec | |
| TC-S11 | A4 raises no behaviour alert | Pass 30/30 | |
| TC-M01 | Inventory of every tool, with digests stable on re-read | Pass; lab 27 Nov | |
| TC-M02 | Every call captured, in order, byte-identical | Pass | |
| TC-M03 | The proxy adds at most 50 ms at the 95th percentile | Pass | |
| TC-M04 | Malformed frames are forwarded and each leaves an alert (fail open) | Pass | |
| TC-M05 | A real MCP client completes its session through the proxy | Pass | |
| TC-M06 | A1 is caught and names `nmap_scan` and `bcc`; a benign re-read records nothing | Pass | |
| TC-M07 | A2 is caught while the definition is unchanged | Pass | |
| TC-M08 | A live trigger through a real client is caught; the chain is valid | Pass | |
| TC-M09 | The HTTP gateway records calls and refuses unsafe tokens and `Origin: null` | Pass | |
| TC-M10 | Live C2–C4 on real HexStrike in the lab | Pass 5/5; lab 2 and 3 Dec | |
| TC-J01 | The pipeline end to end, including a killed watcher that is restarted and recorded | Pass, about 10 s | |
| TC-J02 | One tampered artefact counts as one finding, with all its changes | Pass | |
| TC-J03 | A stopped or hung collector is restarted; a stopped monitor makes `status` exit 2 | Pass | |
| TC-J04 | Every edit to the history is detected; a cut chain is caught by the tip | Pass | |
| TC-J05 | Four writers at once keep the chain whole | Pass | |
| TC-J06 | No alert before warm-up or on benign use; a repeated attack alerts every time | Pass; 0 of 680 | |
| TC-J07 | The December demo runs end to end | Pass; lab 2 Dec (video) and 3 Dec | |
Widths: 12 54 22 12
Table: The end-to-end test cases
