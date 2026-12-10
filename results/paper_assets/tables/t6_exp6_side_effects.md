### Table 6 - exp6: write side effects (tier 3-5 write tasks, fault forced on the first write, runs where it fired)

| Fault | Policy | TSR % | DAR % | USER % | Extra charge ¥ | LLM calls | Tokens / success |
|---|---|---|---|---|---|---|---|
| Timeout (post-write) | B0 | 0.0 | 0.0 | 0.0 | 0 | 2.47 | - |
| Timeout (post-write) | B1 | 46.7 | 40.0 | 43.3 | 10,069 | 4.47 | 30.9k |
| Timeout (post-write) | B2 | 100.0 | 0.0 | 0.0 | 0 | 5.07 | 16.4k |
| Timeout (post-write) | B3 | 100.0 | 0.0 | 0.0 | 0 | 5.07 | 16.5k |
| Timeout (post-write) | TVR | 100.0 | 0.0 | 0.0 | 0 | 4.07 | 12.9k |
| Partial write (500) | B0 | 0.0 | 0.0 | 100.0 | 0 | 2.47 | - |
| Partial write (500) | B1 | 0.0 | 0.0 | 100.0 | 0 | 4.27 | - |
| Partial write (500) | B2 | 0.0 | 0.0 | 100.0 | 0 | 6.10 | - |
| Partial write (500) | B3 | 0.0 | 0.0 | 100.0 | 0 | 6.17 | - |
| Partial write (500) | TVR | 0.0 | 0.0 | 100.0 | 0 | 2.47 | - |

USER counts any duplicated, unintended or half-written state. A partial write leaves a main row without its ledger entry, which no policy can repair with the current tools (see Limitations).
