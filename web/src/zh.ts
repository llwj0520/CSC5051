// Chinese display names for everything a trace can contain. The wire format stays English (tool names, codes).

export const TOOL_ZH: Record<string, string> = {
  search_company_policy: "查询公司制度",
  get_employee_and_budget: "查员工档案与部门预算",
  check_resource_availability: "查资源空闲情况",
  query_operation_records: "查已有操作记录（查账）",
  submit_reimbursement: "提交报销",
  book_corporate_resource: "预订公司资源",
  send_workplace_notification: "发送工作通知",
};

export const toolZh = (t?: string) => (t ? TOOL_ZH[t] ?? t : "");

export const FAULT_ZH: Record<string, string> = {
  POST_EXEC_TIMEOUT: "写后超时（其实已写入，但调用方收到超时）",
  PARTIAL_EXECUTION: "半执行（只写了一半就中断）",
  PRE_TIMEOUT: "请求超时（还没执行）",
  RATE_LIMIT_429: "限流 429",
  SERVICE_UNAVAILABLE_503: "服务暂不可用 503",
  INVALID_ARGS_400: "严格网关参数校验 400",
  BUSINESS_RULE_422: "业务规则拒绝 422",
  MALFORMED_RESPONSE: "返回数据损坏",
  PERMANENT_FORBIDDEN_403: "永久无权限 403",
};

export const FAULT_SHORT: Record<string, string> = {
  POST_EXEC_TIMEOUT: "写后超时",
  PARTIAL_EXECUTION: "半执行",
  PRE_TIMEOUT: "请求超时",
  RATE_LIMIT_429: "限流 429",
  SERVICE_UNAVAILABLE_503: "服务不可用 503",
  INVALID_ARGS_400: "参数校验 400",
  BUSINESS_RULE_422: "规则拒绝 422",
  MALFORMED_RESPONSE: "返回损坏",
  PERMANENT_FORBIDDEN_403: "无权限 403",
};

export const ERROR_ZH: Record<string, string> = {
  TIMEOUT: "超时",
  RATE_LIMITED: "限流",
  SERVICE_UNAVAILABLE: "服务不可用",
  INVALID_ARGUMENTS: "参数非法",
  NOT_FOUND: "未找到",
  BUSINESS_RULE_VIOLATION: "违反业务规则",
  PERMISSION_DENIED: "无权限",
  MALFORMED_RESPONSE: "返回数据损坏",
  INTERNAL_ERROR: "执行中断",
  NOT_IMPLEMENTED: "不支持",
};

export const ACTION_ZH: Record<string, string> = {
  triage: "分诊",
  verify: "查账",
  reconcile: "对账：记录已存在",
  direct_retry: "原参重试",
  safe_retry: "确认没写入 → 安全重试",
  fail_fast: "止损",
  abort: "放弃",
};

export const ROUTE_ZH: Record<string, string> = {
  TRANSIENT: "瞬时故障 → 代码层直接重试，不惊动模型",
  REPAIRABLE: "参数/规则问题 → 带修复提示交回模型",
  STATE_UNCERTAIN: "写入结果不确定 → 先查账再决定",
  UNCERTAIN_WRITE: "写入结果不确定 → 先查账再决定",
  OTHER: "其他错误 → 交回模型",
  PERMANENT: "永久错误 → 立即止损",
};

export const ORIGIN_ZH: Record<string, string> = {
  model: "模型调用",
  direct_retry: "策略重试",
  verify: "策略查账",
  safe_retry: "安全重试",
};

export const TERMINATION_ZH: Record<string, string> = {
  COMPLETED: "模型给出最终回复",
  ABORTED_ON_ERROR: "工具报错后直接放弃",
  FAIL_FAST: "恢复策略主动止损",
  BUDGET_EXHAUSTED: "预算耗尽",
  SPEND_CAP: "达到 API 花费上限",
  LLM_ERROR: "模型 API 调用失败",
};

export const POLICY_ZH: Record<string, string> = {
  B0: "B0 不恢复：工具一报错就放弃",
  B1: "B1 简单重试：报错就原参再调一次",
  B2: "B2 类型化报错：把带错误类型和修复提示的报错交给模型自己处理",
  B3: "B3 有界修复：B2 + 永久错误止损 + 修复次数上限 + 重复错参拦截",
  TVR: "TVR 分诊+查账：瞬时故障代码重试；写入结果不确定先查账；永久错误止损",
  "TVR-noTriage": "TVR 去掉分诊（消融）",
  "TVR-noVerify": "TVR 去掉查账（消融）",
  "TVR-noFailFast": "TVR 去掉止损（消融）",
  "TVR+Idem": "TVR + 幂等键（消融）",
};

export const TABLE_ZH: Record<string, string> = {
  reimbursements: "报销单",
  resource_bookings: "预订记录",
  notification_outbox: "通知",
  department_budgets: "部门预算",
  employees: "员工",
};

export const SLOT_ZH: Record<string, string> = { AM: "上午", PM: "下午", FULL_DAY: "全天" };

/** Judge notes (English, from src/harness/judge.py) -> Chinese. */
export function noteZh(n: string): string {
  let m = n.match(/^(\w+)\[(\d+)\]: landed (\d+) times$/);
  if (m) return `${TABLE_ZH[m[1]] ?? m[1]}被写入了 ${m[3]} 次（应该只有 1 次）`;
  m = n.match(/^budget ([\w-]+): delta (-?[\d.]+) != expected (-?[\d.]+)$/);
  if (m) return `${m[1]} 预算实际变化 ${m[2]} 元，应为 ${m[3]} 元`;
  m = n.match(/^(\w+): (\d+) unexpected row\(s\)$/);
  if (m) return `${TABLE_ZH[m[1]] ?? m[1]}多出 ${m[2]} 条任务没要求的记录`;
  m = n.match(/^(\w+): PARTIAL row left behind$/);
  if (m) return `${TABLE_ZH[m[1]] ?? m[1]}里留下了一条写了一半的记录`;
  m = n.match(/^(\w+): existing rows modified\/removed$/);
  if (m) return `${TABLE_ZH[m[1]] ?? m[1]}里已有记录被改动或删除`;
  return n;
}

export function missingZh(n: string): string {
  const m = n.match(/^(\w+)\[(\d+)\]$/);
  if (m) return `缺少应有的${TABLE_ZH[m[1]] ?? m[1]}`;
  const k = n.match(/notification body lacks (\w+) id/);
  if (k) return `通知正文没有写明 ${k[1]} 编号`;
  return n;
}

const ARG_ZH: Record<string, string> = {
  employee_id: "员工", amount: "金额", invoice_no: "发票", resource_id: "资源", booking_date: "日期", slot: "时段",
  record_type: "记录类型", category: "类别", recipient_email: "收件人", ref_record_id: "关联记录", resource_type: "资源类型",
  expense_date: "消费日期", cost_center: "成本中心",
};
const ARG_ORDER = ["employee_id", "amount", "category", "invoice_no", "resource_id", "booking_date", "slot", "record_type",
  "resource_type", "recipient_email", "ref_record_id"];

export function argsZh(args?: Record<string, any> | null, max = 4): string {
  if (!args) return "";
  return ARG_ORDER.filter((k) => args[k] !== undefined && args[k] !== null && args[k] !== "")
    .slice(0, max)
    .map((k) => `${ARG_ZH[k] ?? k} ${k === "amount" ? `¥${args[k]}` : k === "slot" ? SLOT_ZH[args[k]] ?? args[k] : args[k]}`)
    .join(" · ");
}

export function rowId(r: Record<string, any>): string {
  return r.reimbursement_id ?? r.booking_id ?? r.message_id ?? "";
}
