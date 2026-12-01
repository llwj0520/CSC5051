# SafeOps-Agent — Triage-and-Verify Recovery (TVR)

CSC6203 选题 A4（改编自 Stanford CS329Z）：不用任何智能体框架，只用 chat-completion API + 手写代码，
构建带恢复机制的最小企业办公智能体，并在受控工具故障（超时、限流、非法参数、403、写后超时…）下
比较 `B0 无恢复 / B1 简单重试 / B2 带类型错误反馈 / B3 有界修复 / TVR 分诊+查账`。设计规范见 `PROJECT_PLAN(1).md`，实现期决策见 `DECISIONS.md`。

## 快速开始

```bash
python3 -m venv .venv && .venv/bin/pip install "openai>=1.50" "pydantic>=2.9" pyyaml python-dotenv pytest   # 或 uv sync
cp .env.example .env    # 填 LM_BASE_URL / LM_API_KEY / LM_MODEL
.venv/bin/python -m src.harness.builder                     # 生成 benchmarks/ent_recover_bench_60.jsonl
.venv/bin/python -m pytest -q                               # 单元测试（离线）
```

离线验证整条管线（0 API 成本，结果写到 `results/<exp>_mock/`，不能用于报告）：

```bash
.venv/bin/python scripts/run_experiment.py configs/experiments/exp6_side_effects.yaml --mock
```

真实实验（读取 `.env`，支持断点续跑）：

```bash
.venv/bin/python scripts/run_experiment.py configs/experiments/exp2_main.yaml
.venv/bin/python scripts/summarize_results.py results/exp2_main
.venv/bin/python -m src.replay.replayer results/exp2_main/traces/<run_id>.jsonl --db
```

## 目录

```
benchmarks/   schema.sql（6 表）· seed_data.py · ent_recover_bench_60.jsonl（builder 生成）
configs/      default.yaml（B_llm=8, B_tool=10）· experiments/exp1..exp7
src/core/     types · budget（双预算）· state · llm_client（OpenAI 兼容 + 缓存 + USD 上限）· mock_llm · agent_loop
src/tools/    sandbox（克隆/快照/diff）· registry（pydantic 校验 + JSON schema）· executor（唯一执行入口）· enterprise_tools（7 个工具）
src/faults/   exceptions（9 种故障 + 错误码）· injector（前置/后置钩子、确定性抽签）· profiles
src/policies/ base · baselines（B0–B3）· tvr（M1 分诊 / M2 查账 / M3 止损 / M4 幂等键，可单独开关）
src/harness/  builder · judge（状态 diff 判分）· runner（网格 + 断点续跑 + 并发）· metrics（12 指标 + bootstrap）· taxonomy
src/replay/   logger（每 run 一个 JSONL）· replayer（零 API 离线回放）
scripts/      run_experiment · run_all_experiments · summarize_results
tests/        39 个离线测试（含 Phase 4 验收：写后超时下 B1 写 2 条、TVR 查账后只写 1 条；预算绝不超支）
```

## 一次工具调用的路径

```
model tool_call ─▶ policy.handle_call ─▶ executor.execute
                                          ├ charge B_tool（重试、查账同样扣）
                                          ├ pydantic 校验（400）
                                          ├ injector 前置钩子（429/503/超时/403/严格网关）
                                          ├ 真实 SQLite 工具
                                          └ injector 后置钩子（写后超时 / 半执行 / 返回截断）
              ◀─ 观测（成功 / 原始报错 / 类型化报错 / 对账回执 / 止损）
```

## 待办（框架之外）

- `PARTIAL_EXECUTION` 的恢复语义（补偿或续做工具），见 DECISIONS D8
- `scripts/generate_paper_assets.py`：matplotlib 图（热力图、帕累托、消融）
- `src/api/` FastAPI + SSE 与 `web/` React Flow 前端（Phase 6）
- 用真实模型跑 exp1–exp7，并写 `EXPERIMENTS.md`
