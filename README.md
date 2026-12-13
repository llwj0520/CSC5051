# TVR: Triage-and-Verify Recovery for Tool-Using LLM Agents

**A minimal, framework-free fault-tolerant agent, a 60-task benchmark with controlled tool faults, and a harness that
measures recovery, cost and side effects.**

CSC5051 final project (CUHK-Shenzhen) by LI Liuwenjie and XU Chenglin.
[Report (PDF)](report/main.pdf) · [Poster (PDF)](poster/TVR_poster.pdf) · [Results write-up (Chinese)](EXPERIMENTS.md) ·
[Failure taxonomy](results/Failure_Taxonomy.md) · [Figures and tables](results/paper_assets/tables.md) ·
[中文说明](README_zh.md)

<p align="center">
  <img src="assets/tvr_overview.png" alt="TVR overview: (a) a write timeout hides whether the write happened; (b) TVR triages the error, verifies before re-writing, and fails fast; (c) main result" width="100%">
</p>

**(a)** When a write tool times out, the agent cannot tell whether the write happened, and retrying blindly can charge
twice. **(b)** TVR sits between the LLM and its tools. It routes each error by type and tool kind (M1), checks the
records before re-sending a write whose outcome is unknown (M2), and stops early on errors that cannot be fixed (M3).
**(c)** Under the same model and budget, TVR has the highest task success, the fewest tokens per success and no
duplicate writes.

## TL;DR

- **Problem.** Tool calls fail: rate limits, timeouts, bad arguments, missing permissions. Simple recovery either
  retries blindly (duplicate charges when a timed-out write had in fact landed) or hands every error to the LLM
  (more LLM calls, more budget overruns).
- **Method.** TVR is a recovery policy of about 160 lines between the LLM and the tools, with no agent framework:
  - **M1 Triage:** transient errors are retried in code without spending an LLM call. Fixable errors go to the LLM as
    typed feedback.
  - **M2 Verify:** a write that times out is checked with a read-only record query before anything is re-sent.
  - **M3 Fail fast:** the agent stops on permanent errors, or when the budget cannot finish a repair.
- **Result.** On EntRecover-Bench-60 (60 Chinese enterprise-office tasks) with realistic mixed faults, using
  DeepSeek `deepseek-flash`, the same budget for every policy and 180 runs per policy:

  | | TVR | B1 retry | B2 typed feedback | B3 bounded repair |
  |---|---|---|---|---|
  | Task success | **90.0%** | 81.1% | 85.6% | 85.6% |
  | Tokens per success | **9.8k** | 11.2k | 14.9k | 14.5k |
  | Duplicate writes (write tasks) | **0** | 16.7% | 0 | 0 |
  | Budget exhausted | **1.1%** | 6.1% | 10.0% | 8.3% |

  Paired over the same task and seed, TVR wins 17:1 against B1 and 10:2 against B2 and B3 (exact sign test,
  p < 0.001 and p = 0.039).

## Quickstart

Requires Python 3.11 or newer.

```bash
git clone https://github.com/llwj0520/CSC5051.git
cd CSC5051
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

### 1. See TVR at work, offline (no API key, zero cost)

```bash
python scripts/demo.py
```

This runs one task twice: submit a 320 CNY expense claim, with a timeout injected *after* the write has landed. It
runs once with simple retry (B1) and once with TVR. A scripted mock LLM replays the task's reference plan, so the run
needs no network:

```text
=== B1 ===
  model calls    submit_reimbursement  -> ERROR 504 TIMEOUT  [+1 row]   <- hidden from the agent: the write DID land
    [B1] retry #1 in code (no LLM call)
  retry (code)   submit_reimbursement  -> ok  [+1 row]
=== TVR ===
  model calls    submit_reimbursement  -> ERROR 504 TIMEOUT  [+1 row]   <- hidden from the agent: the write DID land
    [TVR] triage: TIMEOUT on this tool -> UNCERTAIN_WRITE
    [TVR] verify: query the operation records before retrying
  verify (TVR)   query_operation_records  -> ok
    [TVR] reconcile: the record exists, so do not submit again

policy  judge  rows written  duplicates  LLM calls  tool calls  tokens
B1      FAIL   2             1           3          3           1086
TVR     PASS   1             0           3          3           1130

(offline mock: the LLM replays the task's reference plan, so token counts are estimates)
```

### 2. Use a real model

Any OpenAI-compatible chat-completions endpoint works:

```bash
cp .env.example .env    # set LM_BASE_URL, LM_API_KEY, LM_MODEL (default: DeepSeek, https://api.deepseek.com)
python scripts/demo.py --real
python scripts/demo.py --real --task T3-01 --fault INVALID_ARGS_400 --policies B1 B2 B3 TVR
```

| Option | Values |
|---|---|
| `--task` | `T1-01` … `T5-12`: tiers 1–5, 12 tasks each, listed in [benchmarks/ent_recover_bench_60.jsonl](benchmarks/ent_recover_bench_60.jsonl) |
| `--fault` | `none`, `RATE_LIMIT_429`, `SERVICE_UNAVAILABLE_503`, `PRE_TIMEOUT`, `MALFORMED_RESPONSE`, `INVALID_ARGS_400`, `BUSINESS_RULE_422`, `PERMANENT_FORBIDDEN_403`, `POST_EXEC_TIMEOUT`, `PARTIAL_EXECUTION` |
| `--policies` | `B0` `B1` `B2` `B3` `TVR`, and the ablations `TVR-noTriage` `TVR-noVerify` `TVR-noFailFast` `TVR+Idem` |
| `--budget` | LLM-call and tool-call caps, default `8 10` |

`LM_BUDGET_USD` in `.env` puts a hard cap on spending. LLM responses are cached on disk in `.lm_cache/`, so
re-running the same task costs nothing.

### 3. Use TVR with your own tools

TVR needs three things from a tool:

- **Its kind**, read-only or mutating.
- **Typed errors**, so that triage can tell a 429 from a 403.
- **For writes, a way to check whether the write already happened.**

The example below is how the benchmark declares its expense tool:

```python
from src.core.types import ToolKind
from src.tools.registry import ToolSpec

def verify_reimbursement(args):
    """TVR-M2: which records to query, and how to recognise this write among them."""
    query = {"record_type": "reimbursement", "employee_id": args["employee_id"]}
    match = lambda rec: rec["invoice_no"] == args["invoice_no"] and abs(rec["amount"] - args["amount"]) < 0.005
    return query, match

registry.register(ToolSpec(
    "submit_reimbursement", ToolKind.MUTATING, "Create an expense claim and charge the department budget.",
    ReimbursementArgs, submit_reimbursement,            # pydantic args model, implementation
    business_keys=("employee_id", "invoice_no", "amount"),
    verify=verify_reimbursement,
))
```

To plug in your own tools, follow these steps:

1. Raise the error classes in [src/faults/exceptions.py](src/faults/exceptions.py) from your tools, for example
   `RateLimitError`, `ToolTimeoutError`, `InvalidArgsError` or `PermissionDeniedError`.
2. Provide a read-only `query_operation_records` tool. M2 calls it to check whether a write landed.
3. Pass `make_policy("TVR")` to `AgentRunner`. [src/harness/runner.py](src/harness/runner.py) (`run_single`) shows the
   full wiring: sandbox, budget, executor, policy and agent loop.

The policy itself is in [src/policies/tvr.py](src/policies/tvr.py).

## Reproduce the experiments

All 6,120 runs behind the paper are already in `results/`: one JSONL trace per run plus a `runs.jsonl` per
experiment. You can rebuild every figure and table from them without calling any API:

```bash
pip install -e ".[analysis]"
python scripts/generate_paper_assets.py     # -> results/paper_assets/ and results/Failure_Taxonomy.md
```

To run an experiment again, or run it on another model, change `.env` and run:

```bash
python scripts/run_experiment.py configs/experiments/exp2_main.yaml            # resumes if interrupted
python scripts/run_experiment.py configs/experiments/exp6_side_effects.yaml --mock --limit 5   # offline pipeline check
python -m src.replay.replayer results/exp6_side_effects/traces/exp6_side_effects__T3-01__TVR__write_side_effects_POST_EXEC_TIMEOUT_k1__b8-10__s42.jsonl --db
```

| Experiment | Question | Runs | Key finding |
|---|---|---|---|
| exp1 clean | Does recovery cost anything when nothing fails? | 300 | All policies reach 100% at identical cost. |
| exp2 main | Mixed realistic faults, 3 seeds | 900 | TVR is best on success, tokens and budget overruns (table above). |
| exp3 fault matrix | One fault type at a time | 1,800 | TVR matches the best baseline on every fault type except 400 (97% vs 100%, one run). On transient faults it is as cheap as B1: 3.07 LLM calls vs about 4.05 for B2/B3. |
| exp4 intensity | Fault rate p and burst length k | 1,200 | TVR ties B1 on success (10:8 paired) with fewer budget overruns at every setting and no duplicates. It beats B2 31:2 and B3 62:3. |
| exp5 / 5b ablation | Which module matters? | 900 | Without triage, success drops 5.8 pp and tokens rise 35%. Without verification, tokens rise 15%. |
| exp6 side effects | A timeout after a write lands | 300 | B1 succeeds on 47% of tasks and charges twice on 40%. TVR succeeds on 100% with no duplicates, using 22% fewer tokens than B2/B3. |
| exp7 budget | Tight, default and loose budgets | 720 | TVR reaches 75.0 / 91.7 / 93.3%. It is highest at the default and loose budgets and 1.7 pp below B1 at the tightest. Paired over all budgets it wins 14:2 against B1, 8:1 against B2 and 7:0 against B3. |

Total spend for every real run was 5.4k API calls, about 18M input and 1M output tokens: roughly US$3–7 at DeepSeek
prices.

## Web UI

The web UI has a chat workbench, where you talk to the agent, inject faults and watch the recovery chain. It also has
an experiment browser and step-by-step replay.

```bash
pip install -e ".[web]"
cd web && npm install && npm run build && cd ..
uvicorn src.api.server:app --port 8000      # open http://localhost:8000
```

## Report and poster

- [report/main.pdf](report/main.pdf) is the course report (NeurIPS 2024 style: 9 pages of main text, then the
  appendix). To rebuild it, run `python report/make_figures.py` and then `cd report && latexmk -pdf main.tex`.
- [poster/TVR_poster.pdf](poster/TVR_poster.pdf) is the A2 poster. `poster/build_poster.py` fills the course template
  with the numbers in `results/paper_assets/numbers.json` (it needs `pip install python-pptx lxml Pillow`). Author
  names, student IDs and emails are read from an optional, untracked `poster/authors.json`.

## Repository layout

```text
benchmarks/    EntRecover-Bench-60 tasks, SQLite schema and seed data
src/core/      agent loop, LLM client (OpenAI-compatible, cache, spend cap), budgets, mock LLM
src/tools/     SQLite sandbox, tool registry, the single executor, 7 enterprise tools
src/faults/    9 fault types, deterministic injector, fault profiles
src/policies/  baselines B0-B3 and TVR (each module can be switched off)
src/harness/   benchmark builder, state-diff judge, runner (grid, resume, concurrency), metrics, taxonomy
src/replay/    per-run JSONL traces and an offline replayer
src/api/, web/ FastAPI backend and React frontend
configs/       default budgets and the experiment grids exp1-exp7
scripts/       demo, run_experiment, run_all_experiments, summarize_results, generate_paper_assets,
               make_overview_figure, render_figure.sh
tests/         45 offline tests
results/       the 8 experiments behind the report (runs and traces), paper figures and tables;
               archive/ keeps superseded runs (TVR-v1, early English tasks, thinking-mode runs)
report/        LaTeX source and PDF of the course report
poster/        poster generator, figures and the A2 poster (PPTX, PDF)
assets/        the overview and method figures (SVG source, PNG, PDF)
```

## Limitations

- **One model, synthetic environment.** All results use one model (DeepSeek `deepseek-flash`) on a synthetic SQLite
  office environment.
- **A benchmark and fault mix we built ourselves.** The 60 tasks are generated from a few templates (all 12 tier-1
  tasks, for example, ask for a reimbursement cap), and their ground truth comes from running a reference plan on a
  fault-free sandbox. The fault types and the rates in the mixed profile were set by us, not measured on a real
  system. The 25% chance of a timeout after each write is deliberately high, which magnifies both the value of
  verification and B1's duplicate rate. exp3 reports each fault type on its own, so the results can be re-weighted for
  another fault mix.
- **Clean error codes.** Every injected fault carries a standard error code, and triage relies on it. Real tools can be
  vaguer (a generic 500, or an error inside a 200 response). Unknown codes fall back to typed feedback to the LLM, as
  in B2, and a failure that raises no error at all goes unnoticed.
- **Half-executed writes.** These are detected and stopped, but not repaired. No policy recovers them, because there is
  no compensation tool.
- **TVR was revised once.** It was revised after exp4: exhausted transient retries now go to the LLM instead of
  stopping. The v1 results are kept in `results/archive/tvr_v1/`, and both versions are reported.
- **B1's duplicate rate is a lower bound.** The tools de-duplicate writes that carry a model-supplied `request_id`.
- **DeepSeek often checks records on its own.** After a typed timeout error, DeepSeek usually queries the records
  itself, so B2 and B3 also avoid duplicates. TVR's advantage there is cost (one LLM round less) and determinism,
  not safety.

Design decisions are logged in [DECISIONS.md](DECISIONS.md). [PROJECT_PLAN.md](PROJECT_PLAN.md) is the original
design spec (Chinese), kept as written; where it differs from the final project (course code, model), DECISIONS.md
and this README apply.

## License

[MIT](LICENSE)
