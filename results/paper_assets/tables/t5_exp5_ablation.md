### Table 5 - exp5: TVR ablation, mixed realistic faults (60 tasks x 2 seeds = 120 runs per variant)

| Variant | TSR % | ΔTSR pp | Tokens / success | ΔTokens | LLM calls | BER % | USER % |
|---|---|---|---|---|---|---|---|
| TVR (M1+M2+M3) | 89.2 | - | 9.7k | - | 2.95 | 0.8 | 1.7 |
| w/o Triage (M1) | 83.3 | -5.8 | 13.0k | +35% | 3.65 | 3.3 | 1.7 |
| w/o Verify (M2) | 88.3 | -0.8 | 11.1k | +15% | 3.26 | 5.0 | 1.7 |
| w/o Fail-fast (M3) | 89.2 | +0.0 | 10.0k | +3% | 3.02 | 2.5 | 1.7 |
| + Idempotency key (M4) | 89.2 | +0.0 | 9.7k | +0% | 2.95 | 0.8 | 1.7 |
