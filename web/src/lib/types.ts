export type Status = "SAFE" | "UNSAFE" | "UNKNOWN";
export interface Loc { file: string; line: number }
export interface Step {
  node: string; kind: "internet" | "service" | "credential" | "endpoint" | "action"; label: string; text: string;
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
export interface OutsideReply { first: OutsideRun; today: OutsideRun; unseen: OutsideRun }
