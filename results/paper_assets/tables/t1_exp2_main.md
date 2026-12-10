### Table 1 - exp2: main comparison, mixed realistic faults (60 tasks x 3 seeds = 180 runs per policy)

| Policy | TSR % [95% CI] | pass^3 % | RR % | DAR % | USER % | BER % | LLM calls | Tool calls | Tokens / success | Extra charge ¥ |
|---|---|---|---|---|---|---|---|---|---|---|
| B0 | 36.7 [30.0, 43.9] | 11.7 | 0.0 | 0.0 | 0.6 | 0.0 | 1.84 | 2.08 | 13.4k | 0 |
| B1 | 81.1 [75.0, 86.7] | 68.3 | 70.8 | 16.7 | 10.0 | 6.1 | 3.09 | 4.37 | 11.2k | 6,920 |
| B2 | 85.6 [80.0, 90.6] | 73.3 | 77.9 | 0.0 | 2.2 | 10.0 | 4.12 | 4.26 | 14.9k | 0 |
| B3 | 85.6 [80.0, 90.6] | 73.3 | 77.9 | 0.0 | 2.2 | 8.3 | 4.01 | 4.19 | 14.5k | 0 |
| TVR | 90.0 [85.6, 93.9] | 81.7 | 85.0 | 0.0 | 1.7 | 1.1 | 3.00 | 4.17 | 9.8k | 0 |

TSR CI: 10,000-sample bootstrap over runs. pass^3: task solved under all three seeds. RR: success rate over runs that hit a recoverable fault. DAR: share of write tasks with a duplicated write.
