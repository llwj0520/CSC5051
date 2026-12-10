### Table 5b - exp5b: TVR ablation under write faults (tier 3-5 write tasks, fault on the first write, runs where it fired)

| Fault | Variant | TSR % | DAR % | LLM calls | Tool calls | BER % |
|---|---|---|---|---|---|---|
| Timeout (post-write) | TVR | 100.0 | 0.0 | 4.07 | 5.37 | 0.0 |
| Timeout (post-write) | w/o Triage (M1) | 100.0 | 0.0 | 4.07 | 5.37 | 0.0 |
| Timeout (post-write) | w/o Verify (M2) | 100.0 | 0.0 | 5.07 | 5.37 | 0.0 |
| Timeout (post-write) | w/o Fail-fast (M3) | 100.0 | 0.0 | 4.07 | 5.37 | 0.0 |
| Timeout (post-write) | + Idempotency key (M4) | 100.0 | 0.0 | 4.07 | 5.37 | 0.0 |
| Partial write (500) | TVR | 0.0 | 0.0 | 2.47 | 4.57 | 0.0 |
| Partial write (500) | w/o Triage (M1) | 0.0 | 0.0 | 2.47 | 4.57 | 0.0 |
| Partial write (500) | w/o Verify (M2) | 0.0 | 0.0 | 6.17 | 6.63 | 6.7 |
| Partial write (500) | w/o Fail-fast (M3) | 0.0 | 0.0 | 2.47 | 4.57 | 0.0 |
| Partial write (500) | + Idempotency key (M4) | 0.0 | 0.0 | 2.47 | 4.57 | 0.0 |
