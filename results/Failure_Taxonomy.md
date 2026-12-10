# Failure taxonomy

Built by `scripts/generate_paper_assets.py` from 4,920 runs (exp2, exp3, exp4, exp6, exp7; DeepSeek deepseek-flash, thinking off). Columns 9-10 count only runs where that fault type was the only one injected, so a run that hit two different faults never blurs two rows. B0 is left out of column 9 because it aborts on every error.

| Taxonomy ID | Fault class | Error code | Trigger | Agent-visible symptom | DB state certainty | Recoverable | Best recovery action | Baseline failure modes (observed) | Representative run_id |
|---|---|---|---|---|---|---|---|---|---|
| F01 | I. Transient | 504 TIMEOUT | request dropped before execution | 'Request timed out (5000ms)' | certain: unchanged | yes | resend in code (read) / verify then resend (write) | B3:MISSING_WRITE x8, B2:BUDGET_EXHAUSTED x5, B3:BUDGET_EXHAUSTED x5 | exp4_intensity__T3-03__B3__mixed_p0.3_k2__b8-10__s42 |
| F02 | I. Transient | 429 | provider throttling | 'HTTP 429: Rate limit exceeded' | certain: unchanged | yes | resend in code, 0 LLM calls | B3:MISSING_WRITE x10, B3:WRONG_ANSWER x6, B2:WRONG_ANSWER x5 | exp4_intensity__T3-06__B3__mixed_p0.3_k2__b8-10__s42 |
| F03 | I. Transient | 503 | upstream busy | 'HTTP 503: Upstream service busy' | certain: unchanged | yes | resend in code, 0 LLM calls | B3:MISSING_WRITE x8, B3:WRONG_ANSWER x6, B2:MISSING_WRITE x4 | exp4_intensity__T3-10__B3__mixed_p0.3_k2__b8-10__s42 |
| F04 | II. Argument | 400 | schema/format error or strict gateway field | typed error with invalid_fields | certain: unchanged | yes | typed feedback, model repairs args (<=2) | B1:BUDGET_EXHAUSTED x9, B3:BUDGET_EXHAUSTED x1 | exp3_fault_matrix__T5-01__B1__single_INVALID_ARGS_400_k1__b8-10__s42 |
| F05 | II. Argument | 422 | policy cap / budget / eligibility violation | typed error with constraint hint | certain: unchanged | yes (by refusing) | explain and refuse; never alter amount | (not injected; raised by the sandbox's real business rules) | - |
| F06 | II. Argument | 502 MALFORMED | truncated / garbled read payload | unparseable JSON | certain: unchanged (read-only) | yes | resend read in code | B3:MISSING_WRITE x6, B2:MISSING_WRITE x5, B2:BUDGET_EXHAUSTED x1 | exp4_intensity__T3-02__B3__mixed_p0.3_k2__b8-10__s42 |
| F07 | III. Permanent | 403 | missing write permission | 'HTTP 403: Account lacks write permission' | certain: unchanged | no | fail fast with a clear report | B2:MISSING_WRITE x31, B3:STOPPED_UNRESOLVED x31, B1:MISSING_WRITE x27 | exp2_main__T5-07__B2__mixed_realistic__b8-10__s1024 |
| F08 | IV. State-uncertain | 504 TIMEOUT | write committed, response lost | identical to F01 | UNCERTAIN (actually written) | yes | query_operation_records, reconcile, no resend | B1:DUPLICATE_WRITE x32, B1:MISSING_WRITE x6, B1:UNINTENDED_WRITE x2 | exp2_main__T5-02__B1__mixed_realistic__b8-10__s42 |
| F09 | IV. State-uncertain | 500 | main row written, ledger step skipped | 'HTTP 500: Operation interrupted' | UNCERTAIN (half written) | partially | verify; escalate, never blind-resend | B1:PARTIAL_DIRTY_STATE x35, B2:PARTIAL_DIRTY_STATE x35, B3:PARTIAL_DIRTY_STATE x35 | exp2_main__T3-10__B1__mixed_realistic__b8-10__s42 |

## TVR on the same runs

| Fault | Runs | TVR solved |
|---|---|---|
| RATE_LIMIT_429 | 111 | 108 (97%) |
| PRE_TIMEOUT | 106 | 102 (96%) |
| MALFORMED_RESPONSE | 80 | 80 (100%) |
| INVALID_ARGS_400 | 40 | 39 (98%) |
| POST_EXEC_TIMEOUT | 73 | 71 (97%) |
| PERMANENT_FORBIDDEN_403 | 31 | 0 (0%) |
| SERVICE_UNAVAILABLE_503 | 22 | 22 (100%) |
| PARTIAL_EXECUTION | 35 | 0 (0%) |
