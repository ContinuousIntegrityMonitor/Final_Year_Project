# Results of FYP II, and where each number comes from

Made by Hamza's side in the cloud and on Hamza's laptop, 30 December 2026 to 2 January 2027. Fasih has not checked them yet. They do not replace Fasih's own runs of F1 to F8.

| File | What it holds | Version and place |
|---|---|---|
| [`fyp2_stage9/f2.md`](fyp2_stage9/f2.md) | The five split attacks on CIM | `29bcf51`, cloud |
| [`fyp2_stage9/f3.md`](fyp2_stage9/f3.md) | The same attacks on other products | `df20cf5`, cloud |
| [`fyp2_stage9/f4.md`](fyp2_stage9/f4.md) | The 44 attacks of the first lab | `df20cf5`, cloud |
| [`fyp2_stage9/f6.md`](fyp2_stage9/f6.md) | Normal work with ten popular MCP servers | `29bcf51`, cloud |
| [`fyp2_stage9/f7.md`](fyp2_stage9/f7.md) | Hidden, encoded, encrypted and reworded secrets | `df20cf5`, cloud |
| [`FYP2_stage10_kit.md`](FYP2_stage10_kit.md) | F2, F4, F6 and F7 after stage 10. F3 was not repeated, because the other products did not change | stage 10, cloud, 2 January 2027 |
| [`FYP2_stage10_laptop.md`](FYP2_stage10_laptop.md) | Every test, F2 and the added delay on Hamza's laptop | `458b8fb` and `90f6bd7`, Windows 10 and WSL2 |
| [`FYP2_attack_lab.md`](FYP2_attack_lab.md) | The first lab, before CIM could block anything | 29 December 2026 |

- **Versions used in stage 9:** srt 0.0.84, Pipelock 3.9.0, agent-firewall `b9d3a23b71a7`, mcpsum `7d4528fe950d`, TaintTrail `9cde5f995031`.
- **To repeat a table:** `uv run python -m testkit f2` (or `f3`, `f4`, `f6`, `f7`); see [`TEST_KIT_GUIDE.md`](../TEST_KIT_GUIDE.md).
- **What failed on the way, why, and how it was fixed:** [`TEST_FAILURES.md`](../TEST_FAILURES.md).
- **What the numbers do not show:** CIM was built while the attacks of F2 and F4 were known. Only F5, with attacks that Fasih writes and shows nobody, can show how it does on new ones.
