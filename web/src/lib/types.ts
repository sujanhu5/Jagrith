export type Status = "SAFE" | "UNSAFE" | "UNKNOWN";
export interface Loc { file: string; line: number }
export interface Step {
  node: string; kind: "internet" | "agent" | "service" | "credential" | "endpoint" | "action"; label: string; text: string;
  credential: string; source: Loc | null; guards_confirmed: string[];
}
export interface Route {
  status: Status; title: string; summary: string; advice: string; missing_guards: string[];
  unconfirmed_guards: string[]; responsible: Loc | null; steps: Step[];
  approval_covers: Record<string, "tied" | "loose">;
}
export interface GraphNode { id: string; kind: Step["kind"]; label: string; service: string }
export interface GraphEdge {
  from: string; to: string; label: string; file: string; line: number; certain: boolean; guards_confirmed: string[];
}
export interface Report {
  result: Status; routes?: Route[]; new_routes?: Route[]; existing_routes?: Route[]; protected_routes: Route[];
  issues: ({ message: string } & Loc)[]; graph: { nodes: GraphNode[]; edges: GraphEdge[] };
}
export interface Fix { description: string; patch: string; verified: boolean; result_after: string }
export interface Change { id: string; title: string; detail: string; file: string; line: number; before: string; after: string }
export interface DemoStart { company: string; system: string; systems: { id: string; title: string }[]; changes: Change[]; baseline: { report: Report; scan_ms: number } }
export interface ScanReply { change_ids: string[]; report: Report; scan_ms: number; fix: Fix | null; alone: { id: string; result: Status }[] }
export interface FixReply { change_ids: string[]; report: Report | null; scan_ms: number | null; fix: Fix | null }

export interface Payout {
  id: number; recipient: string; amount_paise: number; requested_by: string; decision: "allow" | "pause";
  status: "allowed" | "paused" | "approved" | "rejected"; reasons: { rule: string; text: string }[];
  created_ms: number; reviewed_by: string | null; is_history: boolean; replayed: boolean;
}
export interface BrakeState {
  rules: {
    large_amount_paise: number; new_recipient_paise: number; speed_count: number; speed_window_ms: number;
    total_paise: number; total_window_ms: number;
  };
  payouts: Payout[];
}

export interface Measure {
  cases: number; unsafe_cases: number; safe_cases: number; caught: number; missed: number; wrongly_blocked: number;
  unknown: number; precision: number | null; recall: number | null; median_ms: number; slowest_ms: number;
}
export interface CaseRow {
  id: string; base: string; category: string; label: "safe" | "unsafe"; reason: string; engine: string;
  engine_correct: boolean; baseline: string; baseline_correct: boolean;
}
export interface Part { engine: Measure; baseline: Measure; cases: CaseRow[] }
export interface Results {
  warning: string; engine_version: string; engine_fingerprint: string; python: string;
  splits: { development: Part; heldout: Part; round2: Part }; round2_first_run: (Part & { engine_fingerprint: string }) | null;
  heldout_first_run: (Part & { engine_fingerprint: string }) | null;
}

export interface PermitLab { attempts: { id: string; title: string; detail: string; cheat: boolean }[]; two_people_from_paise: number }
interface Terms { payout_id: string; recipient: string; amount_paise: number }
export interface PermitTry {
  id: string; cheat: boolean; approved: Terms & { requested_by: string }; sent: Terms; token: string; signed_by: string[];
  payments: { paid: boolean; code: string; message: string }[]; log: { id: number; seal: string }[]; log_intact: boolean;
}

export interface OutsideProject {
  id: string; kind: string; expected: Status; result: Status | "ERROR"; doors: number; found: number; false_alarms: number;
  login_right: number; login_unsure: number; login_wrong: number;
}
export interface OutsideRun {
  engine_fingerprint: string; projects: OutsideProject[];
  total: { projects: number; results_right: number; doors: number; found: number; false_alarms: number; login_right: number };
}
export interface OutsideReply { first: OutsideRun; today: OutsideRun; unseen: OutsideRun; flask: OutsideRun; flask_today: OutsideRun; risks: RiskRun; risks_today: RiskRun; tools: ToolRun; tools_today: ToolRun }
export interface ToolRun { total: { projects: number; right: number; false_safe: number; doors: number; found: number; false_alarms: number; checks_right: number; checks_unsure: number; checks_wrong: number } }
interface RiskCount { real: number; found: number; false_alarms: number }
export interface RiskRun { total: { owner: RiskCount; twice: RiskCount } }

export type Guard = "authentication" | "amount_limit" | "approval";
export interface Candidate { function: string; file: string; line: number; reasons: string[]; chosen: boolean; kind: "payout" | Guard }
export interface Door {
  id: string; address: string; file: string; line: number; services: string[]; status: Status; missing: Guard[]; unconfirmed: Guard[];
  routes: number[]; pays: string[]; why: string; suggest: boolean;
}
export interface CodeFix {
  files: { name: string; new: boolean; patch: string }[]; added: { door: string; checks: string[] }[];
  left: { door: string; check: string; why: string }[]; notes: string[]; result_after: Status; before: number; after: number;
  doors: { id: string; address: string; before: Status; after: Status; missing: Guard[]; unconfirmed: Guard[]; why: string }[];
  chosen: string[]; checks: Guard[];
}
export interface Risk extends Loc { kind: "owner" | "twice"; door: string; text: string; advice: string }
export interface CodeCheck {
  risks: Risk[];
  id: string; name: string; kind: "folder" | "zip" | "github"; files_read: number; scan_ms: number; can_apply: boolean; applied: boolean;
  found: { payouts: Candidate[]; guards: Candidate[]; notes: string[]; languages: Record<string, number>; frameworks: string[]; services: string[]; problem: "" | "no_app" | "no_payout" };
  proof: { name: string; text: string; tests: number }[];
  choice: { payouts: string[]; guards: Record<string, Guard>; limit: number }; report: Report | null; doors: Door[]; fix: CodeFix | null;
}
export interface Snippet { file: string; line: number; first: number; lines: string[] }

export interface OpenedDoor {
  address: string; status: Status; missing: Guard[]; unconfirmed: Guard[]; lost: Guard[]; is_new: boolean; steps: string[]; why: string;
  look: Loc; says: string; code: Snippet;
}
export interface PullReview {
  name: string; title: string; headline: string; verdict: "blocked" | "passed" | "not_checked"; opened: OpenedDoor[];
  existing: { address: string; missing: Guard[]; unconfirmed: Guard[] }[]; closed: string[]; unread: ({ message: string } & Loc)[];
  risks: Risk[]; notes: string[]; changed: string[]; patch: string; fixed: boolean; ways: number; comment: string;
}

export interface DeskPayment {
  id: number; app: string; request: string; amount_paise: number | null; who: string | null; fields: Record<string, string>;
  state: "waiting" | "approved" | "rejected" | "sent" | "expired"; needed: number; reasons: string[]; by_rule: boolean; created_ms: number;
  approved_by: string[]; refused_by: string[];
}
export interface DeskState {
  people: string[]; apps: { id: string; name: string; unit: string; mode: "always" | "unusual" }[]; waiting: DeskPayment[]; done: DeskPayment[];
  two_people_from_paise: number; log: ({ id: number; at: number; seal: string; what: string } & Record<string, unknown>)[]; log_intact: boolean;
  test_shop: string; test_agent: string; test_balance_paise: number;
}
export interface ShopReply { paid: boolean; message: string; balance_paise: number }
interface AgentAnswer { paid: boolean; message: string; waiting: boolean }
interface AgentMoney { bare: number; guarded: number }
export interface AgentState { tickets: { id: string; title: string; from: string; text: string }[]; balance_paise: AgentMoney; start_paise: number; limit_paise: number; app: string }
export interface AgentReply { ticket: string; call: { recipient: string; amount_paise: number }; bare: AgentAnswer; guarded: AgentAnswer; balance_paise: AgentMoney }
