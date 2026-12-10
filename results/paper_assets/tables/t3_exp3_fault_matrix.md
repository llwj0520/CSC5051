### Table 3 - exp3: success rate % (LLM calls per run) by single fault type, runs where the fault fired

| Fault | n / policy | B0 | B1 | B2 | B3 | TVR |
|---|---|---|---|---|---|---|
| 429 rate limit | 60 | 0 (1.00) | 100 (3.07) | 100 (4.08) | 100 (4.05) | 100 (3.07) |
| Timeout (pre-exec) | 60 | 0 (1.00) | 100 (3.07) | 100 (4.08) | 100 (4.05) | 100 (3.07) |
| Malformed response | 60 | 0 (1.00) | 100 (3.07) | 100 (4.02) | 100 (4.07) | 100 (3.07) |
| 400 invalid args | 30 | 0 (2.47) | 70 (4.53) | 100 (5.17) | 97 (5.20) | 97 (5.20) |
| Timeout (post-write) | 30 | 0 (2.47) | 47 (4.47) | 100 (5.07) | 100 (5.07) | 100 (4.07) |
| 403 forbidden | 30 | 0 (2.47) | 0 (3.90) | 0 (3.67) | 0 (2.47) | 0 (2.47) |

Runs whose task never reached the faulted call (e.g. read-only tasks under a write fault) are excluded; every policy solved all 90 of those.
