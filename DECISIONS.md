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
