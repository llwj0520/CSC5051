# TVR：工具调用智能体的分诊–核实恢复（Triage-and-Verify Recovery）

CSC5051：不用任何智能体框架，只用 chat-completion API + 手写代码，
构建带恢复机制的最小企业办公智能体，并在受控工具故障（超时、限流、非法参数、403、写后超时…）下
比较 `B0 无恢复 / B1 简单重试 / B2 带类型错误反馈 / B3 有界修复 / TVR 分诊+查账`。项目代号 SafeOps-Agent。

作者：LI Liuwenjie、XU Chenglin（香港中文大学（深圳））

[报告（PDF）](report/main.pdf) · [海报（PDF）](poster/TVR_poster.pdf) · [实验结果与解读](EXPERIMENTS.md) · [实现期决策](DECISIONS.md) · [原始设计规划](PROJECT_PLAN.md) · English version: [README.md](README.md)

![TVR 方法概览](assets/tvr_overview.png)

## 快速开始

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python scripts/demo.py            # 离线演示（不需要 API key）：同一道题、同一个写后超时，B1 重复扣款，TVR 查账后只写一次
.venv/bin/python -m pytest -q               # 单元测试（离线）
cp .env.example .env    # 填 LM_BASE_URL / LM_API_KEY / LM_MODEL（当前用 DeepSeek 官方：https://api.deepseek.com + deepseek-flash）
.venv/bin/python scripts/demo.py --real     # 用 .env 里的真实模型跑同一个演示
```

`demo.py` 可以换题、换故障、换策略，例如 `--task T3-01 --fault INVALID_ARGS_400 --policies B1 B2 B3 TVR`，参数说明见 `--help`。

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

## 前端

```bash
.venv/bin/pip install fastapi uvicorn                 # 后端依赖（pyproject 的 web extra）
cd web && npm install && npm run build && cd ..       # 构建前端到 web/dist
.venv/bin/uvicorn src.api.server:app --port 8000      # 打开 http://localhost:8000
```

开发时可以 `cd web && npm run dev`（:5173，自动把 `/api` 代理到 :8000）。界面是浅色编辑风：一种强调色（墨蓝），只有故障（红）、恢复（琥珀）、成功（绿）三处用颜色，不用 emoji。

**对话**（`#/chat`）——像 Codex 一样直接用中文提需求，agent 用真实模型（DeepSeek，流式输出）多轮对话并真正写入业务数据库。每条回答 = 一行状态（策略 · 轮数 · 工具次数 · token · 耗时）+ 步骤轨道（出故障的轮次自动展开恢复链）+ 正文回复。输入框下的胶囊可选策略、模型、预算，并对下一条消息注入故障；左侧示例题就是 60 道基准题，原文发送会自动判分；「业务数据」抽屉显示本对话数据库的变化（新增行、预算增减、重复行标红）。

**实验**（`#/exp`）——总览页顶部是一句由数据算出的结论，下面是「策略 × 故障场景」矩阵（成功率、重复扣款 / 副作用率、每次成功的 token，每列最优标一个点）；点格子进入该组运行列表，再点进单次运行。实验按「当前（中文题 · DeepSeek）/ 历史（英文题 · 百炼）/ Mock」分组。

**单次运行**分层展示，从结论到细节：

| 层 | 内容 |
|---|---|
| L0 结论 | 一句话说明发生了什么、判定结果与失败原因、LLM / 工具 / token / 耗时、数据库净变化 |
| L1 过程带 | 整个运行的一条横带：每轮一段、每步一个刻度（红 = 故障，琥珀 = 恢复步骤），下方是两条预算消耗线；点刻度跳到对应步骤 |
| L2 步骤轨道 | 每轮模型推理一行；正常轮次收起，出故障的轮次自动展开 |
| L3 恢复链 | 故障 → 分诊 → 查账 / 重试 / 止损 → 交回模型的内容（原始报错、类型化报错或查账回执），并标出"其实已写入"的幕后真相 |
| L4 检查器 | 点任意一步，右侧抽屉显示参数、返回 / 报错 JSON、该步的数据库变化 |

另有「结构图」视图（三泳道流程图：模型 / 模型发起的工具调用 / 恢复策略）、逐步回放，以及「对比」：同题同故障下两个策略按轮次对齐并排，标出"从这里开始不同"。

## 主要结果（中文题 · DeepSeek `deepseek-flash`）

全部 7 个实验加 exp5b 都已用真实模型跑完，共 6,120 次运行。完整结果和解读见 [EXPERIMENTS.md](EXPERIMENTS.md)，下表是 exp2 主实验（混合真实故障，60 题 × 3 个种子，每个策略 180 次）：

| 指标 | B0 | B1 | B2 | B3 | TVR |
|---|---|---|---|---|---|
| 成功率 | 36.7% | 81.1% | 85.6% | 85.6% | **90.0%** |
| 每次成功的 token | 13.4k | 11.2k | 14.9k | 14.5k | **9.8k** |
| 重复写入率（写入题） | 0 | 16.7% | 0 | 0 | **0** |
| 预算耗尽率 | 0 | 6.1% | 10.0% | 8.3% | **1.1%** |

B0 一遇到报错就停，所以既不会重复写入，也不会耗尽预算。旧的英文题 + 百炼 `deepseek-v4.1-flash-1017` 结果保留在 `results/archive/*__bailian_en/`，不与上表混用。

## 目录

```
benchmarks/   schema.sql（6 表）· seed_data.py · ent_recover_bench_60.jsonl（builder 生成）
configs/      default.yaml（B_llm=8, B_tool=10）· experiments/exp1..exp7
src/core/     types · budget（双预算）· state · llm_client（OpenAI 兼容 + 缓存 + USD 上限）· mock_llm · agent_loop
src/tools/    sandbox（克隆/快照/diff）· registry（pydantic 校验 + JSON schema）· executor（唯一执行入口）· enterprise_tools（7 个工具）
src/faults/   exceptions（9 种故障 + 错误码）· injector（前置/后置钩子、确定性抽签）· profiles
src/policies/ base · baselines（B0–B3）· tvr（M1 分诊 / M2 查账 / M3 止损 / M4 幂等键，可单独开关）
src/harness/  builder · judge（状态 diff 判分）· runner（网格 + 断点续跑 + 并发）· metrics（12 指标 + bootstrap）· taxonomy
src/replay/   logger（每 run 一个 JSONL，可挂实时回调）· replayer（零 API 离线回放）
src/api/      server（FastAPI：实验/轨迹只读接口 + 实时演练 SSE + 工作台多轮对话流式接口，并托管 web/dist）
src/chat/     session（工作台会话：持久沙箱 + 多轮历史 + 每轮独立预算/故障 + 基准题自动判分）
web/          React + TypeScript 前端（对话 / 实验；trace/ 为分层轨迹组件，ui/ 为基础组件，styles/ 为设计变量）
scripts/      demo（单题演示）· run_experiment · run_all_experiments · summarize_results · generate_paper_assets · make_overview_figure · render_figure.sh
tests/        45 个离线测试（含验收测试：写后超时下 B1 写 2 条、TVR 查账后只写 1 条；预算绝不超支）
results/      报告用到的 8 个实验（runs.jsonl + 每次运行的轨迹）和论文图表；archive/ 为存档和无效结果
report/       课程报告的 LaTeX 源文件和 PDF
poster/       海报生成脚本、图和 A2 海报（PPTX、PDF）
assets/       方法概览图和方法流程图（SVG 源文件 + PNG + PDF）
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

## 报告与海报

- 报告：[report/main.pdf](report/main.pdf)（NeurIPS 2024 模板，正文 9 页，后接附录）。重新编译：先运行
  `.venv/bin/python report/make_figures.py`，再运行 `cd report && latexmk -pdf main.tex`。
- 海报：[poster/TVR_poster.pdf](poster/TVR_poster.pdf)（A2）。`poster/build_poster.py` 用
  `results/paper_assets/numbers.json` 里的数字填课程海报模板（需要 `pip install python-pptx lxml Pillow`）；
  作者、学号和邮箱从不提交到仓库的 `poster/authors.json` 读取。
- 方法图：改 `scripts/make_overview_figure.py` 后，依次运行它和 `scripts/render_figure.sh`，重新生成 SVG、PNG 和 PDF。
- 图表一键重算：`.venv/bin/pip install -e ".[analysis]" && .venv/bin/python scripts/generate_paper_assets.py`
  （输出到 `results/paper_assets/` 和 `results/Failure_Taxonomy.md`）。

## 局限

- **只用了一个模型，环境是模拟的。** 全部结果来自 DeepSeek `deepseek-flash`，环境是模拟的 SQLite 企业库。
- **测试集和故障配置是我们自己构造的。** 60 道题由少数几种题型模板生成（例如第 1 层的 12 道都是问报销上限），
  标准答案由无故障时执行参考步骤得到。故障的种类和综合配置里的概率是我们设定的，不是实测；
  每次写入后有 25% 的概率超时，这是有意设高的，会放大查账的作用和 B1 的重复写入率。
  exp3 单独报告了每种故障的结果，可以按别的故障比例重新加权。
- **依赖规范的错误码。** 注入的故障都带标准错误码，分诊靠它判断。真实工具的报错可能不规整（比如笼统地返回 500，
  或者返回 200 却把错误写在正文里）；不认识的错误码会退回到把类型化报错交给模型（即 B2 的做法），
  完全不报错的静默失败则发现不了。
- **半执行只能止损，不能修复。** 没有补偿工具，所以写了一半的记录只能发现并停下（DECISIONS D8）。
- **TVR 修订过一次。** 看过 exp4 之后做了修订（D24）；v1 的结果保存在 `results/archive/tvr_v1/`，两版都有报告。
- **B1 的重复写入率是下限。** 工具会对模型自带 `request_id` 的写请求去重。
- **DeepSeek 常常会自己查记录。** 拿到类型化的超时报错后，模型多数会自己去查，所以 B2、B3 也没有重复写入；
  TVR 在这里的优势是少一轮 LLM 调用、行为确定，而不是更安全。
