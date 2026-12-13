# DECISIONS.md — 实现期设计决策（相对 PROJECT_PLAN 的补充/偏离）

| # | 决策 | 理由 |
|---|---|---|
| D1 | 环境变量沿用已有 `.env` 的 `LM_*` 前缀（`LM_BASE_URL/LM_API_KEY/LM_MODEL/LM_PRICE_*/LM_BUDGET_USD/LM_EXTRA_BODY`），而非计划中的 `LLM_*`；`LM_MODEL` 为空时默认 `deepseek-v4.1-flash-1017` | 与现有 `.env` 兼容，不需要改密钥文件 |
| D2 | LLM 响应按请求哈希缓存到 `.lm_cache/chat_v1/`，并有进程级 USD 硬上限 | 断点续跑与重复实验不重复花钱；与旧缓存文件隔离 |
| D3 | 资源目录（会议室/酒店）是 `seed_data.RESOURCE_CATALOG` 静态参考数据，不新增第 7 张表 | 计划规定 6 张有状态表；目录本身不会被写 |
| D4 | `reimbursements.invoice_no` 不设 UNIQUE；`request_id` UNIQUE 作为可选幂等键 | 模拟"老旧接口不防重"，盲目重试才会真的造成重复扣款；M4 消融时才启用幂等键 |
| D5 | 故障以"逻辑调用"(工具名 + 去掉 request_id/compliance_ack 后的参数) 为单位抽签；同参重试消耗同一故障的 k 次；随机数用 sha256(seed\|task\|rule\|idx) | 不同策略在同一题遇到相同故障关卡；不使用 Python 加盐 hash() |
| D6 | `INVALID_ARGS_400` 注入实现为"严格网关模式"：触发后本任务所有写调用必须带 `compliance_ack=true` | 给模型一个可根据结构化提示修复的 400，而非无意义报错 |
| D7 | 参数校验失败 / JSON 解析失败 / 未知工具同样扣 1 次 B_tool | 调用已经"发起"；所有策略一致，公平 |
| D8 | `PARTIAL_EXECUTION`：主记录以 `status=PARTIAL` 写入、预算未扣即报 500。TVR 查账发现 PARTIAL 记录时 **止损上报**，不在脏状态上盲目重发 | 目前没有补偿/续做工具，任何策略都无法把状态修复到完全正确；这是开放问题（见 README "待办"） |
| D9 | Judge：`COMPLETED` 且状态正确+回答正确才算成功；`FAIL_FAST` 仅在"应拒绝"的陷阱题且零写入时算成功 | 体面止损本身不等于完成任务 |
| D10 | `OracleMockLLM` 只用于离线验证管线（按参考计划执行，出错时像"朴素模型"一样原样重发），其结果**不能**写进报告 | 报告数据必须 100% 来自真实 API 日志 |
| D11 | 前端用 FastAPI（直接托管 `web/dist`）+ Vite/React/TS + React Flow；轨迹按三条泳道布局（LLM 主循环 / 模型工具调用 / 恢复策略介入），节点按事件顺序连线 | 一条命令就能演示；重试、查账、止损在第三泳道单独展开，一眼看出"策略在哪一步介入" |
| D12 | 轨迹新增 `observation` 事件，记录策略最终交回模型的内容；不进入 LLM 缓存键，不改变任何实验行为 | 让页面能区分 B1 原始报错、B2/B3 类型化报错和 TVR 查账回执 |
| D13 | 实时演练默认用 Mock 模型（0 费用）；切真实 API 时与实验共用 `.env`、缓存和 USD 上限；结果写到 `results/playground*/`（已 gitignore） | 演示不该意外花钱，也不污染正式实验目录 |
| D14 | 基准题、种子数据（员工姓名/部门/制度条文/资源描述）、工具报错与提示、恢复策略的止损说明、system prompt 全部改为中文；工具名、参数名、错误码（`HTTP 4xx`、`TIMEOUT` 等）、类别枚举保持英文 | 便于逐个场景读懂 agent 的实际行为；60 题的标准答案（期望写入、预算变化、回答关键事实）与英文版逐题核对完全一致 |
| D15 | 主力模型改为 DeepSeek 官方 API：`LM_BASE_URL=https://api.deepseek.com`、`LM_MODEL=deepseek-flash`、不再发送百炼专用的 `enable_thinking`；百炼配置以注释留在 `.env` 便于回退 | 用户提供的是 DeepSeek 官方 key。2026-12 之前的 exp1/exp6 结果来自百炼 `deepseek-v4.1-flash-1017` + 英文题，与之后的结果不能放进同一张表 |
| D16 | Agent 工作台（多轮对话）：每个会话一个持久沙箱；每轮复用实验用的同一套 agent loop / 执行器 / 故障注入 / 恢复策略，预算按轮重置，故障只对当轮生效；轮次被策略终止时补齐未回复的 tool_call 并追加一条 assistant 说明，保证下一轮历史合法；输入与某道基准题原文一致时按该题判分 | 让"实验里测的东西"在真实问答里可直接观察；会话只存内存，轨迹文件落在 `results/chat/`（已 gitignore） |
| D17 | LLM 客户端增加流式输出（`on_delta`），仅工作台使用；流式与非流式得到的 message、token 用量和缓存条目完全一致，实验仍走非流式 | 问答界面需要逐字显示；不改变任何实验结果 |
| D18 | 轨迹默认用"时间线"视图（按模型推理轮次分组，每次工具调用一行，出错时展开 恢复链：故障 → 策略决策 → 额外调用 → 交回模型的内容，并标出"幕后真相"），流程图视图保留为第二视图；顶部自动生成中文运行摘要与判分原因 | 流程图节点多时缩得太小、看不清；时间线按文字阅读，恢复过程一眼可见 |
| D19 | 前端重设计：浅色编辑风（单一墨蓝强调色 + 故障红 / 恢复琥珀 / 成功绿，仅用于圆点、细线和文字；Inter + JetBrains Mono 本地打包；不用 emoji 和徽章堆叠）。5 个页签合并为「对话」「实验」两块，hash 路由；单次运行分 L0 结论 → L1 过程带 → L2 步骤轨道 → L3 恢复链 → L4 检查器五层，默认只展开到出故障的地方；结构图和对比作为同一页里的切换。实时演练并入对话（示例题 + 故障胶囊），看板并入实验总览 | 原界面入口重复、信息平铺、颜色过多，看不出重点；分层后一眼能看到"有没有出故障、怎么恢复的、有没有副作用"，细节按需展开 |
| D20 | 2026-12-02 用中文题 + DeepSeek 官方 `deepseek-flash` 重跑 exp1 / exp6（各 300 次，0 次 API 错误）；旧结果改名为 `*__bailian_en` 保留；SDK 级重试次数提到 6（网络抖动，不计入实验故障） | 报告只用同一模型、同一题目语言的结果 |
| D21 | 关闭 DeepSeek 思考模式：`LM_EXTRA_BODY={"thinking": {"type": "disabled"}}`。客户端同时改为保留并回传 `reasoning_content`（非空时才写入 message，不影响非思考历史的缓存键）。2026-12-08 起 exp1 / exp6 / exp2 在非思考模式下重跑；之前的思考模式结果改名 `*__deepseek_thinking` 保留，其中 exp2 有 260/900 次因 API 400（推理内容未回传）中断，改名 `exp2_main__deepseek_thinking_invalid`，不能使用 | `deepseek-flash` 默认开启思考；带工具时必须回传推理内容，否则 400。思考模式下 `temperature` 被忽略，与"温度 0、可复现"的设计不符；百炼时期本来就关着思考（`enable_thinking: false`），D15 换 API 时无意中打开了 |
| D22 | 修 bug：B3 / TVR 的"重复错误参数拦截"改用 `repair_fingerprint`（只忽略 `request_id`），不再复用故障注入器的 `args_fingerprint`（同时忽略 `request_id` 和 `compliance_ack`）。exp2 中 B3 / TVR 的 360 次运行用修复后的代码重跑（未受影响的运行命中缓存，结果不变）；修复前的 exp2 记录备份在会话草稿区，不进仓库 | 修复前，模型对严格网关 400 的正确修复（补上 `compliance_ack: true`）被当成"原样重交"而止损：exp2 中 TVR 29 次止损里 13 次、B3 23 次里 15 次是这个原因。exp1 / exp6 没有 400 故障，不受影响 |
| D23 | 新增 exp5b（`configs/experiments/exp5b_ablation_write.yaml`）：5 个 TVR 变体在 exp6 的写入故障（写后超时 / 半执行）下各跑 30 题 | exp5 的综合故障里写后超时太少（首个故障仅 4 次），M2 / M4 的作用显不出来。注意：去掉 M2 后写超时改为交给模型处理（等同 B2 的类型化反馈），所以这组消融比较的是"代码查账"与"模型自己查账"；半执行时的止损属于 M2 查账流程，不受 M3 开关影响 |
| D24 | TVR 修订（v2）：瞬时故障在代码层直接重试 `retry_cap=2` 次仍失败时，不再止损，而是把类型化报错交给模型（通道 B）。M3 止损只针对永久错误（403/501）、预算不够走完修复、写入结果无法核实。受影响的 TVR、TVR-noVerify、TVR+Idem 在全部 8 个实验中重跑（未走到该分支的运行命中缓存、结果不变）；v1 的运行记录、轨迹和旧汇总移到 `results/archive_tvr_v1/<exp>/` | exp4 显示 v1 在故障密集时过早放弃：TVR 失败而 B1 成功的 44 次里 37 次是"瞬时故障重试 2 次后仍未恢复"止损，而故障只差一次就结束。计划书 §5.4 只规定通道 A"上限 2 次"，未规定之后止损。报告需如实说明此修订是在看到 exp4 结果后做出的 |
| D25 | 论文图表由 `scripts/generate_paper_assets.py` 从 8 个有效实验的 `runs.jsonl` 一键重算：6 张图（PDF + 300dpi PNG）、9 张表（Markdown + LaTeX booktabs）、`numbers.json`、项目级 `results/Failure_Taxonomy.md`。失败分类表的第 9、10 列只统计"只注入了这一种故障"的运行，且不计 B0；配色为验证过的分类色板（TVR 蓝、B1 橙、B2 青、B3 黄、B0 灰），并配合形状和数值标注，不只靠颜色区分 | 报告和海报中的每个数字都能追溯到原始记录；多故障运行会把一次失败同时算到两类故障上，B0 对任何报错都直接放弃，计入后会淹没真正有信息量的失败方式 |
| D26 | 2026-12-13 整理 `results/`：删除开发期冒烟目录 `exp1_smoke`、`exp1_smoke_tiers`、`exp6_smoke`；把存档与无效结果（`*__bailian_en`、`*__deepseek_thinking*`、TVR-v1）移到 `results/archive/`，TVR-v1 改名为 `results/archive/tvr_v1/`。`PROJECT_PLAN(1).md` 改名为 `PROJECT_PLAN.md`，内容不改：它是 Phase 2 的原始规划，课程代号、评测模型等以本表和 README 为准 | `results/` 顶层只保留 8 个有效实验，网页实验浏览器也不再把无效结果列为“当前”结果；冒烟运行没有任何文档引用，也不进入任何统计 |
