export interface User {
  id: string;
  hospital_id: string;
  name: string;
  email: string;
  role: string;
}

export interface Patient {
  id: string;
  synthetic_mrn: string;
  full_name: string;
  dob: string;
  insurer_member_id: string;
}

export interface Timers {
  elapsed_in_stage_seconds: number;
  elapsed_since_discharge_order_seconds: number | null;
  sla_remaining_seconds: number | null;
  is_sla_overdue: boolean;
}

export interface CaseSummary {
  id: string;
  hospital_id: string;
  case_number: string;
  procedure_name: string;
  insurer_name: string;
  status: string;
  patient: Patient;
  owner: User | null;
  admitted_at: string;
  discharge_ordered_at: string | null;
  status_changed_at: string;
  sla_due_at: string | null;
  timers: Timers;
  missing_count: number;
  missing_discharge_count: number;
  missing_labels: string[];
  allowed_next_statuses: string[];
}

export interface CaseDocument {
  id: string;
  case_id: string;
  doc_type: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  uploaded_by: string;
  uploaded_at: string;
  extraction_status: "pending" | "processing" | "completed" | "failed";
  extraction_error: string | null;
  extracted_at: string | null;
}

export interface ExtractedField {
  id: string;
  document_id: string;
  document_filename: string;
  document_type: string;
  field_name: string;
  value: string;
  original_value: string | null;
  page_number: number;
  evidence_text: string;
  confidence: number;
  status: "extracted" | "needs_review" | "confirmed" | "corrected";
  reviewed_by: string | null;
  reviewed_at: string | null;
}

export interface RuleFinding {
  finding_code: string;
  severity: "error" | "warning";
  category: string;
  field_name: string;
  message: string;
  field_ids: string[];
  document_ids: string[];
  is_synthetic_rule: boolean;
}

export interface CaseChecksResult {
  checklist_items: ChecklistItem[];
  findings: RuleFinding[];
}

export interface ChecklistItem {
  id: string;
  item_key: string;
  label: string;
  required_doc_type: string | null;
  stage: string;
  status: "missing" | "satisfied" | "waived";
  assigned_role: string;
  completed_by: string | null;
  completed_at: string | null;
}

export interface StatusEvent {
  id: string;
  from_status: string | null;
  to_status: string;
  actor_id: string;
  actor_name: string;
  note: string;
  changed_at: string;
}

export interface Submission {
  id: string;
  case_id: string;
  rule_set_id: string;
  rule_set_version: string;
  submission_type: string;
  status: "draft" | "approved" | "sent";
  draft_text: string;
  sources_json: Array<Record<string, unknown>> | null;
  approved_by: string | null;
  approved_at: string | null;
  connector_key: string;
  external_ref: string | null;
  sent_at: string | null;
  created_at: string;
}

export interface InsurerQuery {
  id: string;
  case_id: string;
  query_text: string;
  status: "open" | "drafted" | "approved" | "replied";
  received_at: string;
  draft_reply: string | null;
  draft_sources_json: Array<Record<string, unknown>> | null;
  approved_by: string | null;
  approved_at: string | null;
  replied_at: string | null;
}

export interface DemoAccount {
  email: string;
  name: string;
  role: string;
  hospital_code: string;
}

export interface AuthSession {
  access_token: string;
  token_type: string;
  expires_in_seconds: number;
  user: User;
}

export interface AuditEvent {
  id: string;
  hospital_id: string;
  actor_id: string;
  action: string;
  entity_type: string;
  entity_id: string;
  metadata_json: Record<string, unknown>;
  occurred_at: string;
}

export interface RuleSet {
  id: string;
  hospital_id: string;
  insurer_name: string;
  procedure_code: string;
  procedure_name: string;
  version: string;
  is_synthetic: boolean;
  is_active: boolean;
  connector_key: string;
  rules_json: Record<string, unknown>;
  created_at: string;
}

export interface Hospital {
  id: string;
  name: string;
  code: string;
  config_json: Record<string, unknown>;
  created_at: string;
}

export interface DelayReport {
  generated_at: string;
  total_cases: number;
  open_cases: number;
  overdue_cases: number;
  open_queries: number;
  avg_discharge_to_submission_minutes: number | null;
  stage_durations: Array<{
    stage: string;
    sample_count: number;
    avg_minutes: number;
    median_minutes: number;
  }>;
  delay_causes: Array<{
    cause_type: string;
    label: string;
    count: number;
  }>;
  owner_workload: Array<{
    owner_id: string;
    owner_name: string;
    open_cases: number;
    overdue_cases: number;
  }>;
}

export interface CaseDetail extends CaseSummary {
  rule_set_version: string;
  is_synthetic_rule: boolean;
  documents: CaseDocument[];
  checklist_items: ChecklistItem[];
  extracted_fields: ExtractedField[];
  findings: RuleFinding[];
  submissions: Submission[];
  insurer_queries: InsurerQuery[];
  status_events: StatusEvent[];
}

export interface CreateCasePayload {
  patient_name: string;
  synthetic_mrn: string;
  dob: string;
  insurer_member_id: string;
  owner_id: string | null;
  actor_id: string;
  initial_status: "admitted" | "preauth_preparing" | "discharge_ordered";
}

export const DOC_TYPE_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "admission_note", label: "Admission Note & Clinical Assessment" },
  { value: "preauth_form", label: "Signed Pre-Authorisation Form" },
  { value: "policy_id_card", label: "Insurer Policy / Member ID Card" },
  { value: "discharge_summary", label: "Final Discharge Summary" },
  { value: "final_itemized_bill", label: "Final Itemised Hospital Bill" },
  { value: "pharmacy_bill", label: "Pharmacy & Consumables Bill" },
  { value: "implant_invoice", label: "IOL / Implant Sticker & Invoice" },
  { value: "other", label: "Other Supporting Document" },
];

export const ALL_CASE_STATUSES: ReadonlyArray<string> = [
  "admitted",
  "preauth_preparing",
  "preauth_submitted",
  "preauth_decided",
  "discharge_ordered",
  "discharge_preparing",
  "discharge_submitted",
  "query_open",
  "authorised",
  "denied",
  "discharged",
];
