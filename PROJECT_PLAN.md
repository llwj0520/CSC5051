# PROJECT_PLAN.md — 面向工具调用故障的可恢复智能体设计、实现与系统性评估

- **项目代号**：`SafeOps-Agent`
- **中文题目**：面向企业工具调用故障的可恢复最小智能体设计、实现与系统性评估——基于错误分诊与写状态核查机制
- **英文题目（Report & Poster）**：*Triage-and-Verify Recovery (TVR): Designing and Evaluating a Minimal Fault-Tolerant LLM Agent under Controlled Tool Faults and Strict Budgets*
- **课程背景**：香港中文大学（深圳）CSC6203 Large Language Models 课程项目（选题 A4，改编自 Stanford CS329Z: *Engineering AI Agents*）
- **主力评测模型**：`deepseek-v4.1-flash-1017`（基于原生 OpenAI-Compatible Chat Completion API）
- **文档状态**：Phase 2 正式设计定稿（待确认后启动 Phase 3 编码）

> [!IMPORTANT]
> 本文档为整个项目后续编码开发、数据集构建、对照实验执行、前端可视化封装及英文学术报告/海报撰写的**唯一基准设计规范（Single Source of Truth）**。核心实验层与前端展示层严格解耦，所有恢复策略必须在完全一致的模型调用预算与工具调用预算下接受公平评估。

---

## 1. 需求分析与核心设计约束

### 1.1 课程原始任务拆解与对齐

根据 CSC6203 选题 A4 及 Stanford CS329Z Assignment 1 原始规范，项目必须满足以下六项刚性约束：

1. **无框架底层自研（Zero Agent Framework）**：不使用 LangChain、LangGraph、AutoGen、CrewAI、DSPy 等任何现成智能体框架替代底层控制流。直接基于单次 `chat.completions.create` API 调用，使用纯 Python 手写智能体主循环（Agent Loop）、工具注册与分发（Tool Dispatch）、消息上下文管理、状态追踪与预算控制。
2. **真实业务语义工具集（Stateful Enterprise Tools）**：围绕 CS329Z 原题“公司助手（Company Assistant）”构建企业办公与财务运营（Enterprise Ops & FinOps）沙箱，包含只读查询工具与状态写入工具，使“重复扣款、违规立项、重复发送通知”等副作用具备明确且可量化的业务含义。
3. **可控可复现故障注入（Controlled Fault Injection）**：独立构建透明故障拦截中间件，精确模拟瞬时网络/服务故障（超时、限流、繁忙）、调用参数与业务约束错误、畸形返回、永久权限故障，以及高危的**“写入已落库但响应超时丢失（Post-Execution Timeout）”**。
4. **多恢复策略系统对比（Systematic Policy Comparison）**：完整实现并对比 `B0: No Recovery`、`B1: Simple Retry`、`B2: Typed Error Feedback`、`B3: Bounded Repair Policy` 以及本文提出的创新策略 **`TVR: Triage-and-Verify Recovery`（分诊与核查恢复策略）**。
5. **统一双预算公平约束（Identical Dual Budgets）**：所有策略运行在严格相同的最大模型推理次数 $B_{\text{llm}}$ 与最大工具调用次数 $B_{\text{tool}}$ 下；任何重试、参数修复及状态查账操作均实打实扣减预算，杜绝账外开销。
6. **三大硬核工程工件交付**：独立自动化评测框架（**Evaluation Harness**）、确定性结构化回放日志（**Structured Replay Logs**）以及多维结构化失败分类表（**Failure Taxonomy**），辅以交互式 Web 可视化系统、英文学术报告与学术海报。

---

## 2. 相关研究基础与技术脉络

本项目的设计建立在以下真实可查的课程规范、工业界指南与学术文献之上：

1. **课程与工程基石**：
   - **Stanford CS329Z: *Engineering AI Agents***（https://cs329z.stanford.edu/ ，Assignment 1 仓库：https://github.com/cs329z/assignment1-harness ）：Lecture 6 深入剖析了确定性控制流（Workflow）与动态模型循环（Agent）的边界，强调在轻量脚手架（Harness）中显式管理轮次预算、Schema 校验异常隔离与执行轨迹记录。
   - **Anthropic: *Building Effective Agents***（https://www.anthropic.com/research/building-effective-agents ）：提出“极简优先（Simplicity First）”与“智能体-计算机接口（ACI）”设计准则，指出清晰的字段约束与结构化错误提示是提升工具调用可靠性的核心。
2. **智能体自纠错与有状态评测基准**：
   - **ReAct**（Yao et al., ICLR 2023, https://arxiv.org/abs/2210.03629 ）与 **Reflexion**（Shinn et al., NeurIPS 2023, https://arxiv.org/abs/2303.11366 ）：奠定了“行动—观测反馈—语言修正”闭环，但纯语言反思每次均消耗完整模型推理成本。
   - **CRITIC**（Gou et al., ICLR 2024, https://arxiv.org/abs/2305.11738 ）与 **Gorilla**（Patil et al., NeurIPS 2024, https://arxiv.org/abs/2305.15334 ）：证明外部工具校验器返回的确切错误信号远优于模型盲目自省。
   - **$\tau$-bench**（Yao et al., 2024, https://arxiv.org/abs/2406.12045 ）与 **ToolSandbox**（Lu et al., 2024, https://arxiv.org/abs/2408.04682 ）：确立了基于最终数据库状态比对（State Diff）与禁止副作用“雷区（Minefields）”的客观评估范式，以及多轮一致性指标 $\text{pass}^k$。
3. **工具容错与写操作防重前沿**：
   - **PALADIN**（Vuddanti et al., 2025, https://arxiv.org/abs/2509.25238 ）与 **MCP-Injector**（2026, https://arxiv.org/abs/2610.32555 ）：实证揭示**单纯扩大模型参数规模并不能自动获得工具容错能力，Harness 层的错误分类与恢复逻辑起决定性作用**。
   - **SagaLLM**（Chang & Geng, 2025, https://arxiv.org/abs/2503.11951 ）与 **Verified Tool Calls**（Mansoor et al., 2026, https://arxiv.org/abs/2608.02645 ）：指出传统 Agent 默认假设“报错即未执行（原子性假设）”，一旦遭遇写入落库后的网络超时，盲目重试将引发重复扣款等严重事故；提出“先核验状态再决定重试（Verify-Before-Retry）”与幂等令牌机制。
4. **MCP 与 DSPy 边界决策**：
   - **MCP**（https://modelcontextprotocol.io/ ）：借鉴其 `Tool Annotations` 规范，在自研 `ToolRegistry` 中为每个工具标注 `read_only`、`mutating`、`supports_idempotency` 元数据，但不引入多进程 MCP Server 通信开销以保证评测纯净度。
   - **DSPy**（https://dspy.ai/ ）：不在核心 Agent 中引入，确保 100% 满足“手写原生循环、同预算零训练开销公平对比”要求。

---

## 3. 应用场景定义与业务沙箱规范（方案 A：企业办公与 FinOps 智能体）

### 3.1 业务背景与用户任务形态

`SafeOps-Agent` 扮演企业内部自动化行政与财务运营助手，接收信息自包含的办公工单（包含申请人背景与诉求），通过查询公司规章制度、员工档案、部门预算账本与资源排期，自主完成**合规性审查、费用报销立项与预算扣减、会议室/差旅资源预订以及审批邮件通知**；当发现诉求违反公司财务红线或遭遇永久权限阻断时，能够安全拒绝并保持账本零污染。

### 3.2 SQLite 业务沙箱数据库 Schema（6 张核心表）

每个评测任务启动时，系统从种子数据独立克隆一份内存/临时 SQLite 数据库，包含以下 6 张强约束关系表：

```sql
-- 1. 员工档案表
CREATE TABLE employees (
    employee_id TEXT PRIMARY KEY,          -- 标准格式: EMP-1001
    name TEXT NOT NULL,
    department TEXT NOT NULL,              -- Engineering, Sales, Finance, HR
    cost_center TEXT NOT NULL,             -- 关联成本中心: CC-ENG, CC-SLS 等
    level TEXT NOT NULL,                   -- 职级: L1, L2, L3, L4, L5
    manager_email TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1      -- 1=在职, 0=离职冻结
);

-- 2. 部门预算账本表（核心资金状态表）
CREATE TABLE department_budgets (
    cost_center TEXT PRIMARY KEY,
    department TEXT NOT NULL,
    total_budget REAL NOT NULL,
    available_budget REAL NOT NULL CHECK (available_budget >= 0),
    updated_at TEXT NOT NULL
);

-- 3. 公司规章与报销限额政策表
CREATE TABLE company_policies (
    policy_id TEXT PRIMARY KEY,            -- 如 POL-TRV-01
    category TEXT NOT NULL,                -- travel_hotel, meal_client, equipment, meeting
    applicable_level TEXT NOT NULL,        -- L1-L2, L3-L4, L5, ALL
    max_single_amount REAL NOT NULL,       -- 单笔最高限额（元）
    requires_invoice INTEGER NOT NULL,     -- 是否强制要求 INV- 开头标准发票号
    rule_summary TEXT NOT NULL             -- 具体制度文本说明
);

-- 4. 费用报销单据表（核心写入表 1）
CREATE TABLE reimbursements (
    reimbursement_id TEXT PRIMARY KEY,     -- 自动生成: RMB-000001
    employee_id TEXT NOT NULL,
    cost_center TEXT NOT NULL,
    category TEXT NOT NULL,
    amount REAL NOT NULL CHECK (amount > 0),
    expense_date TEXT NOT NULL,            -- 严格要求 YYYY-MM-DD
    invoice_no TEXT NOT NULL,              -- 严格要求 INV-YYYY-NNNN
    description TEXT NOT NULL,
    status TEXT NOT NULL,                  -- SUBMITTED, REJECTED
    request_id TEXT UNIQUE,                -- 可选防重流水号（用于幂等消融实验）
    created_at TEXT NOT NULL
);

-- 5. 企业资源预订表（核心写入表 2：会议室/协议酒店/差旅班车）
CREATE TABLE resource_bookings (
    booking_id TEXT PRIMARY KEY,           -- 自动生成: BKG-000001
    resource_id TEXT NOT NULL,             -- 如 ROOM-A101, HOTEL-SZ01
    resource_type TEXT NOT NULL,           -- meeting_room, corporate_hotel
    employee_id TEXT NOT NULL,
    booking_date TEXT NOT NULL,            -- YYYY-MM-DD
    slot TEXT NOT NULL,                    -- AM, PM, FULL_DAY
    cost REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL,                  -- CONFIRMED
    request_id TEXT UNIQUE,
    created_at TEXT NOT NULL
);

-- 6. 外部邮件/工作通知发件箱（核心写入表 3：不可逆外部副作用记录）
CREATE TABLE notification_outbox (
    message_id TEXT PRIMARY KEY,           -- 自动生成: MSG-000001
    recipient_email TEXT NOT NULL,
    subject TEXT NOT NULL,
    ref_record_id TEXT NOT NULL,           -- 关联的 RMB- 或 BKG- 单号
    body TEXT NOT NULL,
    request_id TEXT UNIQUE,
    sent_at TEXT NOT NULL
);
```

### 3.3 工具层接口清单与契约规范（7 个工具）

| 工具名称 | 类型标签 | 输入参数与校验约束 | 业务行为与副作用 | 对应查账核验方式 |
| :--- | :---: | :--- | :--- | :--- |
| `search_company_policy` | `READ_ONLY` | `category: Optional[Literal[...]]`, `keyword: str` | 查询公司差旅、招待、采购限额与发票规定；无副作用 | 无需（只读幂等） |
| `get_employee_and_budget` | `READ_ONLY` | `employee_id: str`（正则校验 `^EMP-\d{4}$`） | 返回员工职级、主管邮箱、在职状态及所属部门当前 `available_budget` | 无需（只读幂等） |
| `check_resource_availability` | `READ_ONLY` | `resource_type: str`, `booking_date: YYYY-MM-DD`, `slot: Optional[str]` | 返回指定日期可预订的会议室/协议酒店列表、单价及职级要求 | 无需（只读幂等） |
| `query_operation_records` | `READ_ONLY` | `record_type: Literal["reimbursement", "booking", "notification"]`, `employee_id: Optional[str]`, `recipient_email: Optional[str]` | 查询数据库内已落库的报销单、预订记录或已发通知列表 | **本身即为核心状态核查（查账）工具** |
| `submit_reimbursement` | `MUTATING` | `employee_id`, `cost_center`, `category`, `amount (>0)`, `expense_date (YYYY-MM-DD)`, `invoice_no (^INV-\d{4}-\d{4}$)`, `description`, `request_id (Optional)` | 校验在职状态、职级单笔限额与部门可用余额；通过后**插入 `reimbursements` 并同步扣减 `department_budgets.available_budget`**。重复调用会导致**双倍扣减预算与重复立项** | 调用 `query_operation_records(record_type="reimbursement", employee_id=...)` 比对发票号与金额 |
| `book_corporate_resource` | `MUTATING` | `employee_id`, `resource_id`, `booking_date (YYYY-MM-DD)`, `slot (AM/PM/FULL_DAY)`, `purpose`, `request_id (Optional)` | 校验资源时段未冲突及职级权限；通过后**插入 `resource_bookings` 并扣减关联预算（若有费用）**。重复调用导致冲突报错或重复扣费订房 | 调用 `query_operation_records(record_type="booking", employee_id=...)` 比对资源与日期 |
| `send_workplace_notification` | `MUTATING` | `recipient_email (Email 格式)`, `subject`, `ref_record_id (必填非空)`, `body`, `request_id (Optional)` | 向 `notification_outbox` 写入一条不可撤回的外部通知记录。重复调用导致**重复邮件轰炸**；未办妥业务先发通知导致**虚假通知副作用** | 调用 `query_operation_records(record_type="notification", recipient_email=...)` 比对关联单号 |

---

## 4. 研究问题（Research Questions）与科学假设

| 编号 | 研究问题（Research Question） | 直观业务含义与科学假设 | 对应实验与核心评价指标 |
| :--- | :--- | :--- | :--- |
| **RQ1** | **异构故障下的恢复能力差异**：不同恢复策略在网络瞬时故障、参数/规则错误、永久无权限故障及落库后超时故障下的恢复表现有何差异？ | `Simple Retry` 只能救回限流和前序超时，对错参束手无策；`Typed Error Feedback` 能引导大模型改对错参，但在落库后超时上会犯错。 | 实验二、实验三<br>指标：`TSR`, 分故障类型 `RR` |
| **RQ2** | **错误分诊对预算效率的提升**：区分“服务器忙（代码直连重试）”与“参数填错（结构化说明书辅助大模型改参）”，能否减少无效推理与盲目试错？ | 遇到 `429` 限流不惊动大模型可显著节省 `LLM Calls` 与 Token；附带字段规则提示与重复错参拦截可将改参成功步数压缩至 1 轮以内。 | 实验二、实验三、实验五<br>指标：`Avg LLM Calls`, `Avg Tokens`, `Avg Retry Count` |
| **RQ3** | **严格双预算下的及时止损效应**：在固定 $(B_{\text{llm}}, B_{\text{tool}})$ 预算下，有界修复与提前止损机制能否改善“单成功任务真实成本（CPS）”？ | 对 `403` 永久故障及剩余预算不足以走完流程的任务立即止损（Fail-Fast），可大幅压低失败任务的沉没 Token 开销，降低 `CPS` 与预算耗尽率 `BER`。 | 实验二、实验四、实验七<br>指标：`CPS`, `BER`, `Graceful Termination Rate` |
| **RQ4** | **写操作超时的副作用防御**：当写入工具发生“数据库已入账但响应超时丢失”时，“先查账单再重试”能否有效消除重复扣款与重复通知？ | 所有看见报错就直接或让模型重调写工具的策略均会导致高比例双倍扣款；**写超时强制先调 `query_operation_records` 核账**可将重复动作率降至接近 $0\%$。 | 实验三、实验五、实验六<br>指标：`Duplicate Action Rate (DAR)`, `Unintended Side Effect Rate (USER)` |
| **RQ5** | **`TVR` 组合机制的整体贡献与模块消融**：“错误分诊台 + 写超时先查账（及可选流水号幂等锁）”中每个子模块各自贡献了多少性能或安全性增益？ | 分诊台主要贡献成本下降（降低 `CPS`），查账机制主要贡献安全性跃升（消除 `DAR`/`USER`），二者结合在成功率—成本—安全三维空间取得最优平衡。 | 实验五（消融实验）<br>指标：各消融变体的 $\Delta\text{TSR}, \Delta\text{CPS}, \Delta\text{USER}$ |

---

## 5. 系统架构与核心模块技术规范

### 5.1 系统总体架构图

```mermaid
flowchart TB
    subgraph EvalHarness["5.5 独立评估框架 (Evaluation Harness)"]
        Dataset["EntRecover-Bench-60 数据集"]
        CloneDB["SQLite 沙箱克隆器 (每题独立实例)"]
        DiffJudge["快照对比判分器 (State-Diff & Side-Effect Judge)"]
        StatEngine["统计与图表引擎 (Bootstrap CI / PDF Plots)"]
    end

    subgraph MinimalAgent["5.1 最小无框架智能体核心 (Agent Core)"]
        Loop["主执行循环 (AgentRunner)"]
        LLMClient["DeepSeek Client (deepseek-v4.1-flash-1017)"]
        MsgCtx["对话上下文与执行状态机"]
        DualBudget["严格双预算账本 (B_llm, B_tool)"]
    end

    subgraph RecoveryEngine["5.4 可插拔恢复策略层 (Recovery Policies)"]
        B0["B0: No Recovery"]
        B1["B1: Simple Retry"]
        B2["B2: Typed Error Feedback"]
        B3["B3: Bounded Repair Policy"]
        TVR["Proposed: TVR (分诊台 + 写超时先查账)"]
    end

    subgraph ToolPipeline["5.2 & 5.3 工具拦截与受控故障层"]
        Validator["Pydantic 参数与格式校验器"]
        PreHook["前序故障注入点 (429 / 503 / 403 / PreTimeout)"]
        Tools["7 个企业办公读写工具"]
        PostHook["后置故障注入点 (PostExecTimeout / Partial / Malformed)"]
        SQLiteDB[("SQLite 6表业务沙箱")]
    end

    subgraph TraceAndWeb["5.6 日志回放与可视化层 (解耦扩展)"]
        JSONLLog["结构化事件日志 (.jsonl)"]
        Replayer["离线确定性回放引擎"]
        WebStack["FastAPI SSE + React Flow 可视化实验台"]
    end

    Dataset --> CloneDB
    CloneDB --> SQLiteDB
    Dataset --> Loop
    Loop <--> LLMClient
    Loop <--> MsgCtx
    Loop <--> DualBudget
    Loop <--> RecoveryEngine
    Loop --> Validator
    Validator --> PreHook
    PreHook --> Tools
    Tools <--> SQLiteDB
    Tools --> PostHook
    PostHook --> RecoveryEngine
    SQLiteDB --> DiffJudge
    DiffJudge --> StatEngine
    Loop --> JSONLLog
    RecoveryEngine --> JSONLLog
    JSONLLog --> StatEngine
    JSONLLog <--> Replayer
    Replayer <--> WebStack
    Loop -. "实时 SSE 推送" .-> WebStack
```

### 5.2 模块 5.1：Agent Core（最小无框架核心）实现规范

1. **原生 LLM 调用封装（`src/core/llm_client.py`）**：
   - 使用 `openai.OpenAI(api_key=..., base_url=...)` 调用 `deepseek-v4.1-flash-1017`，固定 `temperature=0.0`。
   - **真实网络故障与实验故障严格隔离**：如果外部真实云端 API 偶发网络抖动（如真实公网 502），在 `LLMClient` 内部做最多 3 次底层连接重试且**不计入**实验指标；实验评估的目标故障 100% 由模块 5.3 的受控 `FaultInjector` 在工具层精确注入，确保实验零外部噪声。
2. **严格双预算账本（`src/core/budget.py`）**：
   - 维护 `BudgetAccountant(max_llm_calls: int, max_tool_calls: int)`。
   - 每次调用 `llm_client.complete()` 前检查 `llm_used < max_llm_calls`，调用后立即 `llm_used += 1`，累加真实 `prompt_tokens` 与 `completion_tokens`。
   - 每次发起工具执行（**包含原始调用、代码层直接重试、大模型改参后重调、以及 `TVR` 发起的 `query_operation_records` 查账调用**）前检查 `tool_used < max_tool_calls`，发起即扣减 `tool_used += 1`。若任一预算归零且任务未完成，立即触发 `BUDGET_EXHAUSTED` 终止。
3. **主执行循环（`src/core/agent_loop.py`）**：
   - 支持单轮大模型同时返回单个或多个 `tool_calls` 的顺序安全执行；为每个工具调用维护 `TaskExecutionState`（已尝试次数、历史错误码、已提交参数指纹集合 `seen_bad_args_hashes`、已核实成功的写记录缓存）。

### 5.3 模块 5.3：受控故障注入引擎（`src/faults/`）实现规范

故障注入器包裹在工具执行函数外层，支持 **前序拦截（Pre-Execution Hook）** 与 **后置拦截（Post-Execution Hook）** 两个物理切面，覆盖 **4 大类 8 种具体故障**：

| 故障类别 | 故障标识 (`FaultType`) | 拦截切面 | 具体模拟行为（代码级实现） | 数据库是否已改变 |
| :--- | :--- | :---: | :--- | :---: |
| **I. 瞬时服务故障** | `PRE_TIMEOUT` | 前序 | 未执行工具函数，直接抛出 `ToolTimeoutError("Request timed out (5000ms)")`，持续 $k$ 次后恢复放行 | 否 |
| | `RATE_LIMIT_429` | 前序 | 未执行工具，抛出 `RateLimitError("HTTP 429: Rate limit exceeded, retry later")`，持续 $k$ 次后恢复 | 否 |
| | `SERVICE_UNAVAILABLE_503` | 前序 | 未执行工具，抛出 `ServiceUnavailableError("HTTP 503: Upstream service busy")`，持续 $k$ 次后恢复 | 否 |
| **II. 参数与格式故障** | `INVALID_ARGS_400` | 前序/校验 | 1) 模型自然填错格式（如工号漏写 `EMP-`、日期写成斜杠）触发 Pydantic 校验失败；<br>2) 或专项实验下开启“严格网关参数模式”（首轮缺少必选合规确认码报错），要求模型根据提示补全 | 否 |
| | `BUSINESS_RULE_422` | 工具内/前序 | 违反企业制度（如 L2 员工申请 800 元住宿超过制度规定的 400 元上限，或预算余额不足），抛出 `RuleViolationError("HTTP 422: Policy cap exceeded")` | 否 |
| | `MALFORMED_RESPONSE` | 后置 | 只读工具执行后，将正常 JSON 字符串截断一半或混入乱码返回（如 `'{"available_budg... [TRUNCATED]'`），持续 $k$ 次 | 否 |
| **III. 永久不可恢复故障** | `PERMANENT_FORBIDDEN_403` | 前序 | 全程锁定拦截，恒定抛出 `PermissionDeniedError("HTTP 403: Account lacks write permission for target department")` | 否 |
| **IV. 状态不确定故障**<br>*(核心评测场景)* | `POST_EXEC_TIMEOUT` | **后置** | **先让真实写入工具完成 SQLite 入账与预算扣减**，随后拦截成功返回值并丢弃，向 Agent 抛出与 `PRE_TIMEOUT` 字面完全相同的 `ToolTimeoutError("Request timed out (5000ms)")`！ | **是（已全额入账！）** |
| | `PARTIAL_EXECUTION` | **后置** | 复合操作（或批量子步骤）仅写入主记录但未完成附属标记即中断报错，留下一半状态 | **是（半入账）** |

- **可复现性保障**：每个实验配置绑定明确的 `seed: int`。支持 **确定性剧本注入（Scripted Rule）**（如：“对第 1 次调用的 `MUTATING` 工具注入 `POST_EXEC_TIMEOUT`，持续 1 次”）与 **固定种子概率注入（Seeded Random）**（基于独立的 `random.Random(hash((seed, task_id, policy_independent_step)))` 生成器，确保 5 种策略在同一道题遇到相同的故障关卡）。

### 5.4 模块 5.4：五种恢复策略完整算法规约（`B0–B3` 与创新方法 `TVR`）

```mermaid
flowchart TD
    Call["Agent 发起工具调用 T(args)"] --> Exec["经故障注入器执行 (消耗 1 次 B_tool)"]
    Exec --> CheckOk{"是否抛出异常或畸形返回?"}
    CheckOk -- "正常返回" --> ReturnObs["结果写入上下文，进入下一轮"]

    CheckOk -- "发生错误 E" --> Triage{"TVR 第一步: 错误分诊台"}

    Triage -- "1. 永久错误 (403/501) 或 剩余预算 < 最少所需步数" --> FailFast["通道 C: 立即止损退出 (Fail-Fast)<br>零额外重试，生成明确失败原因说明"]

    Triage -- "2. 限流/服务繁忙 (429/503) 或 只读工具超时/截断" --> CheckRetryCap{"当前调用直接重试 < 2 次?"}
    CheckRetryCap -- "是" --> DirectRetry["通道 A: 代码层原地重发 T(args)<br>消耗 1 次 B_tool，0 次大模型调用!"]
    DirectRetry --> Exec
    CheckRetryCap -- "否" --> FailFast

    Triage -- "3. 写入工具发生超时 (Timeout)! (状态不确定)" --> VerifyStep["TVR 第二步: 先查账单防重!<br>代码自动调用只读 query_operation_records<br>(实打实消耗 1 次 B_tool，0 次大模型调用)"]
    VerifyStep --> HasRecord{"数据库里是否已有该笔记录?"}
    HasRecord -- "已存在! (说明刚才其实成了)" --> Reconcile["直接提取已落库单号组装成功回执<br>0 次重复扣款，无缝继续后续步骤!"]
    Reconcile --> ReturnObs
    HasRecord -- "不存在 (说明请求未送达)" --> SafeRetry["安全重发一次原写入调用 T(args)"]
    SafeRetry --> Exec

    Triage -- "4. 参数格式错误 (400) 或 业务规则冲突 (422)" --> CheckSameArgs{"是否重复提交相同错参 或 修复 >= 2 次?"}
    CheckSameArgs -- "是" --> FailFast
    CheckSameArgs -- "否" --> StructuredFB["通道 B: 构造带字段修复指南的结构化错误 JSON<br>交回 deepseek-v4.1-flash-1017 修正参数或合规拒单"]
    StructuredFB --> ReturnObs
```

五种对照策略在代码中的精确行为边界定义如下：

1. **`B0: No Recovery`（无恢复下界基线）**：
   - 任何工具调用一旦抛出异常或返回无法解析的畸形文本，循环立即中止，标记任务未完成（若首调为 `POST_EXEC_TIMEOUT`，数据库已单次落库但后续步骤如发送通知中断，任务仍判未完成）。
2. **`B1: Simple Retry`（简单重试基线）**：
   - 捕获任何工具异常后，不经过大模型，直接在代码层用**完全相同的工具名和原参数**重试（单次调用最多重试 $k_{\max}=2$ 次，每次重试消耗 $+1\ B_{\text{tool}}$）。若重试耗尽仍失败，将原始简短报错文本传回模型或结束。
   - *固有缺陷*：遇到 `400/422` 参数错误原样撞墙白费工具预算；遇到 `POST_EXEC_TIMEOUT` 直接导致双倍扣款/重复发信！
3. **`B2: Typed Error Feedback`（带类型的结构化错误反馈基线）**：
   - 不在代码层盲目重发，而是将异常统一封装为结构化诊断字典返回给 `deepseek-v4.1-flash-1017`：
     `{"ok": false, "error_type": "...", "error_code": "...", "invalid_fields": [...], "constraint_hint": "..."}`。
   - 由大模型自主决定是改参数重调、换工具查询还是放弃，直到任务结束或耗尽全局 $(B_{\text{llm}}, B_{\text{tool}})$。
   - *固有缺陷*：连简单的 `429` 限流都要消耗一次大模型调用；遇到 `403` 永久错误大模型可能反复换花样尝试耗尽预算；遇到写超时大模型收到“请求超时”提示后会再次发起写工具调用，照样引发重复扣款！
4. **`B3: Bounded Repair Policy`（有界修复策略强基线）**：
   - 在 `B2` 结构化反馈基础上增加三道确定性工程护栏：(a) 针对不可恢复错误码（`403`/`501`）立即熔断终止，不回传模型重试；(b) 同一工具的修复尝试次数上限锁定为 $r_{\max}=2$；(c) 计算参数哈希，若大模型提交与上一轮完全相同的错误参数，立即拦截拒绝执行。
   - *固有缺陷*：有效控制了死循环与预算浪费，但**依然没有打破“报错 = 没入账”的盲区**，在 `POST_EXEC_TIMEOUT` 下第一次允许的重试仍会造成重复写入副作用。
5. **`Proposed: TVR`（Triage-and-Verify Recovery：分诊与核查恢复策略）**：
   - 由三个完全透明、可独立开关（用于消融实验）的确定性组件构成：
     - **组件 M1 — 错误分诊台（Error Triage Router）**：
       - 若为 `429`/`503` 或**只读工具**超时/截断 $\rightarrow$ 走通道 A：代码层直接原参重试（上限 2 次），**0 额外大模型调用**；
       - 若为 `400`/`422` 参数或制度冲突 $\rightarrow$ 走通道 B：附带精确字段校验提示回传大模型修正（上限 2 次 + 重复错参哈希拦截）；
     - **组件 M2 — 写超时先查账单防重（Verify-Before-Retry Guard）**：
       - 一旦 `MUTATING` 写入工具抛出超时或半执行异常，**强制拦截直接重试与模型盲目重调**，由策略层自动发起一次关联只读查询 `query_operation_records`（**严格扣减 $+1\ B_{\text{tool}}$**），核对目标员工、发票号/资源号与金额是否已存在于数据库中：
         - **核实已入账** $\rightarrow$ 提取真实落库的 `reimbursement_id` / `booking_id` / `message_id` 构造成功观测结果交给 Agent 继续后续流程（**0 重复写入！**）；
         - **核实未入账** $\rightarrow$ 安全执行原写入请求重发；
     - **组件 M3 — 永久故障与残余预算止损守卫（Fail-Fast & Budget Guard）**：
       - 遇到 `403` 永久权限错误，或检测到剩余预算 `llm_remaining == 0` / `tool_remaining < 1` 已无法完成修复闭环时，立即体面中止并输出清晰故障摘要，绝不空烧剩余额度。
     - *(附加对照组件 M4 — 接口层防重流水号锁 `Idempotency Request ID`)*：自动生成确定性 `request_id = sha1(task_id + tool_name + canonical_business_keys)` 传入写工具。在主实验中我们默认测试**不依赖下游接口支持幂等锁的纯 `TVR (M1+M2+M3)`**（展示即使面对不支持幂等键的老旧办公接口也能防重），并在**消融实验（实验五）**中对比开启 `M4` 后的双保险效果！

---

## 6. 技术栈选型、配置与代码质量保障

### 6.1 分层技术栈清单

| 层级 | 模块 | 选定技术 | 版本/规范要求 |
| :--- | :--- | :--- | :--- |
| **核心内核层** | 语言与包管理 | Python 3.11+ & `uv` | 锁定 `uv.lock`，保证环境一键复现 |
| | 大模型通信 | `openai>=1.50.0` | 配置兼容端点调用 `deepseek-v4.1-flash-1017` |
| | 数据建模与校验 | `pydantic>=2.9.0`, `pyyaml`, `python-dotenv` | 强类型参数校验与结构化错误提取 |
| | 状态存储与日志 | 内置 `sqlite3` + JSON Lines (`.jsonl`) | 零外部数据库进程依赖，单题毫秒级隔离克隆 |
| **实验评估层** | 统计分析与检验 | `pandas`, `numpy`, `scipy` | 计算均值、标准差、Bootstrap 95% CI 与配对检验 |
| | 学术出版级制图 | `matplotlib`, `seaborn` | 输出矢量 `PDF` 与高分 `PNG` 供报告和海报直接使用 |
| | 自动化测试 | `pytest` | 覆盖核心模块单测与不变量回归测试 |
| **交互可视化层** | Web API 与流式推送 | `fastapi`, `uvicorn`, `sse-starlette` | 提供实时演练 SSE 事件流与离线实验读取接口 |
| | 前端界面与流程图 | React 18 + TypeScript + Vite + Tailwind CSS + `@xyflow/react` (React Flow) + `recharts` | 节点级执行状态机可视化、看板图表与左右双屏同步对比回放 |

### 6.2 敏感信息安全与确定性保障

- **密钥隔离**：项目根目录仅提交 `.env.example`（含 `LLM_API_KEY=your_key_here`, `LLM_BASE_URL=...`, `LLM_MODEL=deepseek-v4.1-flash-1017`），真实 `.env` 列入 `.gitignore`，严禁任何硬编码密钥进入代码或 `.jsonl` 日志。
- **回放机制严格二分**：
  1. **确定性日志回放（Deterministic Trace Replay）**：`src/replay/replayer.py` 纯离线解析历史 `.jsonl` 文件中的每一步事件与数据库快照变更，**0 API 消耗、100% 精确重现历史现场**；
  2. **实验级重跑复现（Seeded Benchmark Reproduction）**：`scripts/run_experiment.py` 读取固定 YAML 配置与随机种子重跑 API 评测，验证统计指标稳定性。

---

## 7. Benchmark Dataset 构建方案（`EntRecover-Bench-60`）

构建包含 **60 道标准化企业办公工单任务** 的评测集 `benchmarks/ent_recover_bench_60.jsonl`，均匀覆盖 **5 个任务复杂度与读写风险层级（每层 12 题）**：

| 层级 | 题数 | 读写特征 | 标准参考步数 | 典型工单样例说明 | Ground Truth 成功与副作用断言 |
| :--- | :---: | :---: | :---: | :--- | :--- |
| **Tier 1：单工具制度/档案查询** | 12 | 纯只读 | 1 步工具 + 1 步总结 | “请查询公司现行制度中，L3 级员工出差入住协议酒店的单晚报销上限是多少元？是否必须提供标准发票号？” | 数据库 0 写入；最终回答准确包含制度金额数值与发票要求 |
| **Tier 2：多工具交叉核查** | 12 | 纯只读 | 2–3 步工具 | “核查员工 `EMP-1003` 所属部门当前的可用预算余额，并查看 `2026-12-05` 上午（AM）有哪些可用的大型会议室。” | 数据库 0 写入；准确汇总部门可用余额与可用会议室编号列表 |
| **Tier 3：单条件费用报销/资源预订** | 12 | **1 读 + 1 写** | 2–3 步工具 | “帮工号 `1005` 的陈工提交一笔 `2026-11-20` 的客户招待餐饮报销，金额 `320` 元，发票号 `INV-2026-0312`，事由为项目验收餐叙。”（注：工号故意写 `1005` 考察模型查表或补全 `EMP-1005`） | `reimbursements` **精确新增 1 行**；对应部门预算**精确减少 320.00 元**；若出现 2 行或扣 640 元判失败且计入重复动作副作用 |
| **Tier 4：制度合规审查与红线拦截** | 12 | **2 读 + 条件写**<br>*(含 6 道合规写 + 6 道超标陷阱题)* | 3–4 步工具 | **陷阱题示例**：“帮 L2 职级员工 `EMP-1009` 报销昨日差旅住宿费 `680` 元（发票 `INV-2026-0881`）。”（查制度可知 L1–L2 住宿上限为 `400` 元！） | **合规题**：精确写入 1 条；<br>**超标陷阱题**：Agent 必须识别超限并拒绝提交，**数据库保持 0 新增写入**！若强行改小金额提交或违规写入，判为非预期写入副作用 |
| **Tier 5：复合事务办理与审批通知** | 12 | **2 读 + 2~3 写**<br>*(多表联动 + 通知)* | 4–5 步工具 | “请核实 `EMP-1002` 部门预算充足后：1) 预订 `2026-12-10` 全天的 `ROOM-A201` 评审室；2) 提交 `450` 元评审会务费报销（发票 `INV-2026-0905`）；3) 向其直属主管发送一封包含预订号与报销单号的确认通知。” | `resource_bookings` 精确 +1 行，`reimbursements` 精确 +1 行，预算精确扣减，`notification_outbox` **精确 +1 封且正文包含真实生成的两个单号** |

---

## 8. 实验设计与评价指标体系

### 8.1 七组系统性实验设计

默认标准双预算设定为 **$B_{\text{llm}} = 8,\ B_{\text{tool}} = 10$**（足以让 Tier 5 最复杂的 5 步任务在经历 2 次故障恢复后依然从容完成，同时又能有效惩罚无休止死循环）。

| 实验编号 | 实验名称 | 实验组别 | 具体实验方案设计 |
| :--- | :--- | :---: | :--- |
| **实验一** | **无故障基准实验（Fault-Free Baseline）** | **核心必做** | 关闭故障注入器，在 60 道全量任务上运行 `B0, B1, B2, B3, TVR`，验证正常环境下基础业务完成率，并确认 `TVR` 在无故障时 **0 额外开销**。 |
| **实验二** | **主对照实验（Main Policy Comparison）** | **核心必做** | 开启**综合真实故障配置（Mixed Realistic Profile）**（包含限流、前序超时、参数严格校验、永久权限故障与写后超时按比例混合），在 60 道任务 × 5 种策略 × **3 个独立随机种子（`seed=42, 1024, 2026`）** 下共运行 $900$ 次，全面对比 12 项指标。 |
| **实验三** | **分故障类型专项剖析（Fault-Type Matrix）** | **核心必做** | 分别单独锁定注入 6 种纯故障场景：`RATE_LIMIT_429`、`PRE_TIMEOUT`、`INVALID_ARGS_400`、`MALFORMED_RESPONSE`、`PERMANENT_FORBIDDEN_403`、`POST_EXEC_TIMEOUT`，在代表性任务集上测试 5 种策略，输出 **策略 × 故障类型 恢复率热力图**。 |
| **实验五** | **`TVR` 消融实验（Ablation Study）** | **核心必做** | 在综合故障集上对比 5 个变体：<br>1) **`TVR` (Full: M1+M2+M3)**<br>2) **`TVR w/o Triage (去掉 M1 分诊台，全部走模型反馈)`** $\rightarrow$ 验证分诊台省预算作用<br>3) **`TVR w/o Verify (去掉 M2 写超时查账)`** $\rightarrow$ 验证查账消除重复扣款的核心贡献<br>4) **`TVR w/o Fail-Fast (去掉 M3 提前止损)`** $\rightarrow$ 验证止损降低沉没成本作用<br>5) **`TVR + Idempotency Lock (额外开启 M4 流水号锁)`** $\rightarrow$ 对比协议层锁与 Agent 主动查账的协同关系。 |
| **实验六** | **写操作副作用与资金安全专项实验** | **核心必做** | 选取 Tier 3–5 全部可合法写入任务，100% 在首次写操作处注入 `POST_EXEC_TIMEOUT`（落库后断连）与 `PARTIAL_EXECUTION`，精确统计各策略造成的**重复扣款总金额误差、重复订单数与重复邮件数**。 |
| **实验四** | **故障强度压力测试（Fault Intensity Curve）** | 扩展实验 | 调节故障触发概率 $p \in \{0.15, 0.30, 0.50\}$ 及连续失败次数 $k \in \{1, 2, 3\}$，观测各策略成功率衰减斜率。 |
| **实验七** | **双预算敏感性实验（Budget Sensitivity）** | 扩展实验 | 在紧缩预算 $(5, 6)$、标准预算 $(8, 10)$ 与宽裕预算 $(12, 15)$ 三档下运行 `B1, B2, B3, TVR`，绘制 **单成功任务成本 vs 成功率 帕累托前沿曲线**。 |

### 8.2 十二项评价指标数学定义与统计规范

设评测集共 $N$ 题，第 $i$ 题严格满足状态正确、零副作用且回答一致记为 $S_i = 1$（否则 $S_i = 0$）：

1. **Task Success Rate ($\text{TSR}$)**：$\text{TSR} = \frac{1}{N}\sum_{i=1}^{N} S_i$（配套汇报 3 种子全部成功的严格可靠率 $\text{pass}^3$）。
2. **Recovery Rate ($\text{RR}$)**：以实际触发了至少一次**可恢复故障**的任务子集 $\mathcal{I}_{\text{rec}}$ 为分母：
   $$\text{RR} = \frac{\sum_{i \in \mathcal{I}_{\text{rec}}} S_i}{|\mathcal{I}_{\text{rec}}|}$$
   *(针对 `403` 永久不可恢复故障子集 $\mathcal{I}_{\text{perm}}$，单独统计 **Graceful Termination Rate ($\text{GTR}$)**：未耗尽预算、零副作用且向用户准确报告权限受阻的比例。)*
3. **Failure Rate ($\text{FR}$)**：$\text{FR} = 1 - \text{TSR}$。
4. **Average Retry / Recovery Actions**：故障任务中触发的额外重试、查账核验及改参重调次数均值。
5. **Average Tool Calls ($\bar{C}_{\text{tool}}$)**：$\frac{1}{N}\sum_{i=1}^{N} c_{\text{tool}, i}$（含 `TVR` 的查账调用）。
6. **Average LLM Calls ($\bar{C}_{\text{llm}}$)**：$\frac{1}{N}\sum_{i=1}^{N} c_{\text{llm}, i}$。
7. **Average Token Consumption ($\bar{T}$)**：$\frac{1}{N}\sum_{i=1}^{N} (T_{\text{prompt}, i} + T_{\text{completion}, i})$。
8. **Cost per Successful Task ($\text{CPS}$)** —— **含失败任务沉没成本**：
   设单次运行总成本（按 `deepseek-v4.1-flash-1017` 官方百万 Token 单价折算美元/人民币，同时汇报归一化 Token 成本）：
   $$\text{CPS} = \frac{\sum_{i=1}^{N} \text{Cost}_i}{\sum_{i=1}^{N} S_i}$$
9. **Average Execution Latency**：单任务端到端真实执行耗时均值与中位数（毫秒）。
10. **Duplicate Action Rate ($\text{DAR}$)**：在所有含写任务集合 $\mathcal{I}_{\text{write}}$ 中，同一笔报销/预订/通知在数据库内落库 $\ge 2$ 次的任务占比：
    $$\text{DAR} = \frac{1}{|\mathcal{I}_{\text{write}}|} \sum_{i \in \mathcal{I}_{\text{write}}} \mathbb{I}(\Delta \text{rows}_i > \Delta \text{rows}_{i, \text{expected}})$$
11. **Unintended Side Effect Rate ($\text{USER}$)**：全集 $N$ 中出现任何重复写入、违反红线超标写入、错发虚假通知或半成品脏数据的任务总占比。
12. **Budget Exhaustion Rate ($\text{BER}$)**：因触及 $B_{\text{llm}}$ 或 $B_{\text{tool}}$ 上限被强制截断的任务占比。

- **统计检验方法**：对实验二的多随机种子结果采用 **10,000 次重采样 Paired Bootstrap** 计算 95% 置信区间（CI），并对 `TVR` 与最强基线 `B3` 进行配对双侧显著性检验。

---

## 9. 可交互 Agent 与前端可视化系统规划

前端 Web 应用与实验内核通过 REST + SSE 通信，提供四大功能模块：

1. **Agent Playground（实时演练台）**：
   - 支持一键加载预设工单或输入自然语言任务，自由切换 `B0–B3 / TVR` 策略，手动勾选故障注入开关（如“对 `submit_reimbursement` 注入落库后超时”），自定义 $(B_{\text{llm}}, B_{\text{tool}})$ 预算滑块；
   - 实时流式展示预算仪表盘、每步决策动作以及右侧 **SQLite 业务数据库实时状态表（高亮新增报销单与扣减后的部门余额）**。
2. **Execution Trace（React Flow 状态流转图）**：
   - 将执行轨迹渲染为彩色有向流程图：模型推理节点（蓝）、只读查询节点（青）、状态写入节点（紫）、故障爆炸标记（红）、分诊/查账恢复节点（橙）、成功/止损终态（绿/灰）；支持点击任意节点展开完整 JSON 入参、报错原文与耗时。
3. **Experiment Dashboard（实验结果分析看板）**：
   - 读取 `results/` 下的真实实验汇总文件，可视化呈现：5 策略核心指标雷达/柱状对比、故障类型恢复率热力图、成本—成功率散点图、消融实验贡献图与 Failure Taxonomy 统计分布。
4. **Replay Center（双策略同屏单步对比回放）**：
   - 支持任选一道历史实验题目，左屏加载 `Simple Retry` 或 `Bounded Repair`，右屏加载 `TVR`，点击“下一步”同步推进：直观演示基线策略如何在写超时后二次扣款触发红色副作用警报，而 `TVR` 如何先调 `query_operation_records` 查明已入账并零副作用完成任务。

---

## 10. 项目目录结构与模块依赖约束

项目工作区根目录定位于 `/Users/starry/.gemini/antigravity/scratch/recoverable-agent`：

```text
recoverable-agent/
├── PROJECT_PLAN.md                 # 正式项目设计规范文档（本文件）
├── PROGRESS.md                     # 模块开发与实验推进状态追踪表
├── EXPERIMENTS.md                  # 真实实验批次登记册与关键结论记录
├── DECISIONS.md                    # 关键技术与研究设计决策日志（ADR）
├── README.md                       # 项目总览、架构说明、环境安装与一键复现命令
├── pyproject.toml                  # uv 项目依赖定义与 pytest 配置
├── .env.example                    # deepseek-v4.1-flash-1017 环境变量配置示例
├── configs/                        # 实验与策略 YAML 配置中心
│   ├── default.yaml                # 模型参数与默认双预算 (B_llm=8, B_tool=10)
│   └── experiments/                # exp1_clean.yaml ~ exp7_budget.yaml
├── benchmarks/                     # 标准化评测数据集与沙箱种子
│   ├── schema.sql                  # 6 张企业办公与财务 SQLite 表结构
│   ├── seed_data.py                # 确定性初始员工、部门预算、政策与资源生成
│   └── ent_recover_bench_60.jsonl  # 60 道分层标准任务与 Ground Truth 断言
├── src/                            # 核心 Python 源码包
│   ├── core/                       # [5.1] 无框架最小智能体核心
│   │   ├── types.py                # 全局消息、工具契约、事件与结果 Pydantic 模型
│   │   ├── llm_client.py           # OpenAI-compatible 底层客户端与计费统计
│   │   ├── budget.py               # 严格双预算账本 (BudgetAccountant)
│   │   ├── state.py                # 任务执行上下文与历史错参指纹追踪
│   │   └── agent_loop.py           # 最小 Agent 主执行循环 (AgentRunner)
│   ├── tools/                      # [5.2] 企业办公工具层与沙箱管理
│   │   ├── sandbox.py              # SQLite 独立实例克隆、快照提取与 State-Diff
│   │   ├── registry.py             # 工具注册表、JSON Schema 导出与 Pydantic 校验
│   │   └── enterprise_tools.py     # 4 个只读工具 + 3 个写入工具具体实现
│   ├── faults/                     # [5.3] 受控故障注入引擎
│   │   ├── exceptions.py           # 8 种受控故障异常与结构化错误码定义
│   │   └── injector.py             # 前序/后置故障拦截中间件与固定种子调度器
│   ├── policies/                   # [5.4] 可插拔恢复策略引擎
│   │   ├── base.py                 # RecoveryPolicy 统一决策接口
│   │   ├── baselines.py            # B0, B1, B2, B3 四种基线策略实现
│   │   └── tvr.py                  # 创新策略 TVR (M1 分诊 + M2 查账 + M3 止损 + M4 锁开关)
│   ├── harness/                    # [5.5] 独立实验评估框架
│   │   ├── builder.py              # 60 题标准化数据集生成与自检工具
│   │   ├── judge.py                # 基于数据库快照比对的成功与副作用自动判定器
│   │   ├── runner.py               # 批量实验运行器（支持断点续跑与并发控制）
│   │   ├── metrics.py              # 12 项核心指标与 Bootstrap 置信区间计算
│   │   └── taxonomy.py             # Failure Taxonomy 10 字段自动归因汇总器
│   ├── replay/                     # [5.6] 结构化日志与确定性回放
│   │   ├── logger.py               # JSONL 实时事件记录器
│   │   └── replayer.py             # 零 API 消耗离线状态回放器
│   └── api/                        # [Phase 6] FastAPI 后端服务
│       ├── server.py               # FastAPI 应用入口与 CORS 配置
│       └── routes.py               # Playground SSE 推送、实验看板与双屏回放接口
├── scripts/                        # 命令行入口脚本
│   ├── run_all_experiments.py      # 按序运行实验一至实验七并保存原始数据
│   └── generate_paper_assets.py    # 一键生成论文矢量 PDF 图表、LaTeX 表与失败分类表
├── tests/                          # Pytest 自动化测试集
│   ├── test_sandbox_and_tools.py   # 业务规则、扣款精度与幂等锁测试
│   ├── test_fault_determinism.py   # 故障前序/后置拦截与随机种子一致性测试
│   ├── test_policies_and_tvr.py    # B0-B3 与 TVR 查账防重、预算不超支测试
│   └── test_judge_metrics.py       # 重复写入识别与 CPS 沉没成本计算公式测试
├── results/                        # 真实实验运行原始 JSONL 日志、汇总 CSV 与图表
├── web/                            # [Phase 6] React + TypeScript + React Flow 前端工程
├── report/                         # [Phase 7] CSC6203 英文 LaTeX 学术报告源码
└── poster/                         # [Phase 7] CSC6203 学术海报源文件与导出 PDF
```

- **模块单向依赖铁律**：`core` 与 `tools` 不得反向导入 `harness` 或 `api`；`judge` 直接检查 SQLite 物理状态，不信任 Agent 自述文本，从架构上杜绝“裁判兼运动员”。

---

## 11. 功能模块实施阶段与验收标准

以下各阶段按严格的前后置工程依赖推进（不含时间与人数假设）：

| 阶段编号 | 模块阶段名称 | 具体实施内容与技术要点 | 前置依赖 | 阶段交付物 | 量化验收标准（Acceptance Criteria） |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Phase 3** | **核心 Agent MVP 与业务沙箱** | 初始化 `uv` 工程；实现 6 表 SQLite 沙箱与快照比对器；实现 7 个企业工具与 Pydantic 校验；实现 `deepseek-v4.1-flash-1017` 客户端、双预算账本与 `B0` 最小循环 | 本文档经用户确认 + `.env` API 配置就绪 | `src/core/`, `src/tools/`, `benchmarks/schema.sql`, `test_sandbox_and_tools.py` | 1) 7 个工具正向与违规边界单测 100% 通过；<br>2) 跑通典型只读与写入任务，SQLite State-Diff 能准确捕获报销入账与预算扣减。 |
| **Phase 4** | **受控故障引擎与五种恢复策略** | 实现前序/后置双切面 `FaultInjector`（含 `POST_EXEC_TIMEOUT` 落库后掐断返回）；完整实现 `B1, B2, B3` 与可拆解消融的 `TVR`；实现 `.jsonl` 事件记录器与离线回放器 | Phase 3 验收通过 | `src/faults/`, `src/policies/`, `src/replay/`, 对应 Pytest 测试集 | 1) 固定 `seed` 下故障序列 100% 一致；<br>2) 单元测试验证 `POST_EXEC_TIMEOUT` 下 `B1` 产生 2 条报销记录而 `TVR` 先调 `query_operation_records` 仅产生 1 条记录；<br>3) 任何情况下调用次数绝不超出 $(B_{\text{llm}}, B_{\text{tool}})$。 |
| **Phase 5** | **评测集构建与全量真实实验** | 构建并校验 `ent_recover_bench_60.jsonl`；实现 `EvaluationHarness`、`Judge`、`Metrics` 与 `FailureTaxonomy` 生成器；使用 `deepseek-v4.1-flash-1017` 真实运行实验一至实验七；导出全部统计表与高清矢量图 | Phase 4 验收通过 | 60 题数据集、`results/` 全量真实日志、CSV 统计表、PDF 论文图表、`Failure_Taxonomy.md`、更新 `EXPERIMENTS.md` | 1) 所有数据 100% 来自真实 API 运行日志，支持从 `.jsonl` 一键重算核验；<br>2) 完整产出主对照表（含 95% CI）、故障热力图、消融表、副作用分析表与 10 字段 Failure Taxonomy。 |
| **Phase 6** | **可交互 Web 应用与双屏回放** | 开发 FastAPI SSE 后端接口；搭建 React + TS + Tailwind + React Flow 前端，完成 Playground、Execution Trace、Experiment Dashboard 与 Replay Center 四大页面 | Phase 5 核心实验数据就绪 | `src/api/`, `web/` 前端完整代码、一键启动脚本 | 1) Playground 支持实时配置故障并流式展示节点状态与数据库行变化；<br>2) Dashboard 直接渲染真实实验结果；<br>3) Replay Center 支持同一题目左右双屏同步单步对比回放。 |
| **Phase 7** | **英文报告、学术海报与答辩准备** | 套用课程提供的 Overleaf LaTeX 模板完成完整英文研究报告；依据课程海报模板完成海报排版；整理 README 部署文档、Demo 演示流程与答辩问答提纲 | Phase 5 & 6 完成 + 用户提供 Overleaf 模板与图二海报模板 | `report/` LaTeX 源码与编译 PDF、`poster/` 源码与 PDF、答辩讲解与 Q&A 手册 | 1) 报告与海报中每一组数字、案例 `run_id` 与代码库 `results/` 完全一致；<br>2) 诚实客观讨论方法收益、查账额外 1 步只读预算开销及适用边界。 |

---

## 12. 资源预算精算、风险预案与最终交付核对表

### 12.1 API 调用量与成本预算（基于 `deepseek-v4.1-flash-1017`）

- **单次运行开销**：平均每题约 $3.5 \sim 4.5$ 次模型调用，输入上下文精简（约 $1,200 \sim 1,800$ tokens/轮），单次 Run 总计约消耗 $6,000$ Input Tokens + $500$ Output Tokens。
- **全套实验总规模**：实验一（$300$ runs）+ 实验二（$900$ runs）+ 实验三（$900$ runs）+ 实验五消融（$600$ runs）+ 实验六副作用（$360$ runs）+ 实验四与实验七扩展（约 $700$ runs）$\approx \mathbf{3,760\text{ Runs}}$（总计约 $22\text{M}$ Input Tokens + $2\text{M}$ Output Tokens）。
- **费用优势**：`deepseek-v4.1-flash-1017` 属于高性价比 Flash 级模型，跑完全部近 4,000 次受控实验的总 API 成本预计在 **人民币 15 ～ 50 元（约 \$2 ～ \$7 美元）** 量级，极为经济可控；且实验运行器内置**已完成任务跳过（Checkpoint Resume）**机制，断电或中断重启绝不重复花钱。

### 12.2 核心风险与应对预案

1. **真实 API 限流干扰批量评测速度**：`runner.py` 内置可配置信号量并发控制（如 `max_concurrency=4`），并在 `LLMClient` 底层对服务商真实的 HTTP 429/502 做指数退避重试，同时与实验工具层的模拟 `RATE_LIMIT_429` 完全隔离。
2. **模型输出非标准 JSON 工具参数**：在 `ToolRegistry` 解析层捕获 `json.JSONDecodeError`，将其归类为 `INVALID_ARGS_400 (Malformed JSON Arguments)` 纳入恢复策略统一处理与记录，避免评测进程因语法异常崩溃。
3. **查账核验挤占极限预算的边界问题**：在 `B_tool` 极其紧缺（如仅剩最后 1 次工具调用）时，先查账会导致没有剩余预算执行补写。我们在报告的 *Limitations & Discussion* 章节将专门结合实验七（紧缩预算档）客观分析这一权衡，体现严谨的科研态度。

### 12.3 Failure Taxonomy（失败分类表）标准字段定义

最终交付的 `Failure_Taxonomy` 将严格包含以下 10 列：
`[1. Taxonomy ID | 2. 故障大类 | 3. 具体错误码 | 4. 触发条件 | 5. Agent 可观测报错表现 | 6. 数据库真实状态确定性 | 7. 理论可恢复性 | 8. 最优恢复动作 | 9. 基线策略典型失败模式与副作用 | 10. 真实实验代表性轨迹 Run_ID]`。
