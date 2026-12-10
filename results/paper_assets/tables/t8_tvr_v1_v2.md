### Table 8 - TVR-v1 (stop after direct retries) vs TVR (hand the error to the model), same runs

| Experiment | Variant | Runs | v1 TSR % | v2 TSR % | Gained | Lost |
|---|---|---|---|---|---|---|
| exp1_clean | TVR | 60 | 100.0 | 100.0 | 0 | 0 |
| exp2_main | TVR | 180 | 90.0 | 90.0 | 0 | 0 |
| exp3_fault_matrix | TVR | 360 | 91.4 | 91.4 | 0 | 0 |
| exp4_intensity | TVR | 300 | 50.3 | 61.7 | 37 | 3 |
| exp5_ablation | TVR | 120 | 89.2 | 89.2 | 0 | 0 |
| exp5_ablation | TVR-noVerify | 120 | 88.3 | 88.3 | 0 | 0 |
| exp5_ablation | TVR+Idem | 120 | 89.2 | 89.2 | 0 | 0 |
| exp5b_ablation_write | TVR | 60 | 50.0 | 50.0 | 0 | 0 |
| exp5b_ablation_write | TVR-noVerify | 60 | 50.0 | 50.0 | 0 | 0 |
| exp5b_ablation_write | TVR+Idem | 60 | 50.0 | 50.0 | 0 | 0 |
| exp6_side_effects | TVR | 60 | 50.0 | 50.0 | 0 | 0 |
| exp7_budget | TVR | 180 | 86.7 | 86.7 | 0 | 0 |
