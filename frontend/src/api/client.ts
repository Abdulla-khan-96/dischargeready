import type {
  AuditEvent,
  AuthSession,
  CaseChecksResult,
  CaseDetail,
  CaseDocument,
  CaseSummary,
  ChecklistItem,
  CreateCasePayload,
  DelayReport,
  DemoAccount,
  ExtractedField,
  Hospital,
  InsurerQuery,
  RuleSet,
  Submission,
  User,
} from "../types/tracker";

const API_BASE = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";
const TOKEN_STORAGE_KEY = "dischargeready_token";

let authToken: string | null = window.sessionStorage.getItem(TOKEN_STORAGE_KEY);

export function setAuthToken(token: string | null): void {
  authToken = token;
  if (token) {
    window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function getAuthToken(): string | null {
  return authToken;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers ?? {});
  if (authToken) {
    headers.set("Authorization", `Bearer ${authToken}`);
  }
  const response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) {
        detail = body.detail;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new Error(detail);
  }
  return (await response.json()) as T;
}

export function fetchDemoAccounts(): Promise<DemoAccount[]> {
  return requestJson<DemoAccount[]>("/auth/demo-accounts");
}

export function login(email: string, password: string): Promise<AuthSession> {
  return requestJson<AuthSession>("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
}

export function fetchCurrentUser(): Promise<User> {
  return requestJson<User>("/auth/me");
}

export function fetchUsers(): Promise<User[]> {
  return requestJson<User[]>("/users");
}

export function fetchCases(filters?: {
  status?: string;
  ownerId?: string;
  missingOnly?: boolean;
}): Promise<CaseSummary[]> {
  const params = new URLSearchParams();
  if (filters?.status) params.set("status", filters.status);
  if (filters?.ownerId) params.set("owner_id", filters.ownerId);
  if (filters?.missingOnly) params.set("missing_only", "true");
  const qs = params.toString();
  return requestJson<CaseSummary[]>(qs ? `/cases?${qs}` : "/cases");
}

export function fetchCaseDetail(caseId: string): Promise<CaseDetail> {
  return requestJson<CaseDetail>(`/cases/${caseId}`);
}

export function createCase(payload: CreateCasePayload): Promise<CaseDetail> {
  return requestJson<CaseDetail>("/cases", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function updateCase(
  caseId: string,
  payload: { owner_id?: string | null; status?: string | null; actor_id: string; note?: string }
): Promise<CaseDetail> {
  return requestJson<CaseDetail>(`/cases/${caseId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function uploadDocument(
  caseId: string,
  docType: string,
  uploadedBy: string,
  file: File
): Promise<CaseDocument> {
  const form = new FormData();
  form.append("doc_type", docType);
  form.append("uploaded_by", uploadedBy);
  form.append("file", file);
  return requestJson<CaseDocument>(`/cases/${caseId}/documents`, {
    method: "POST",
    body: form,
  });
}

export function getDocumentUrl(caseId: string, docId: string): Promise<{ url: string }> {
  return requestJson<{ url: string }>(`/cases/${caseId}/documents/${docId}/url`);
}

export function retryDocumentExtraction(caseId: string, docId: string): Promise<CaseDocument> {
  return requestJson<CaseDocument>(`/cases/${caseId}/documents/${docId}/extract`, {
    method: "POST",
  });
}

export function rerunChecks(caseId: string): Promise<CaseChecksResult> {
  return requestJson<CaseChecksResult>(`/cases/${caseId}/checks`, {
    method: "POST",
  });
}

export function updateExtractedField(
  caseId: string,
  fieldId: string,
  payload: { value: string; actor_id: string; note?: string }
): Promise<ExtractedField> {
  return requestJson<ExtractedField>(`/cases/${caseId}/fields/${fieldId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function updateChecklistItem(
  caseId: string,
  itemId: string,
  status: "missing" | "satisfied" | "waived",
  actorId: string
): Promise<ChecklistItem> {
  return requestJson<ChecklistItem>(`/cases/${caseId}/checklist-items/${itemId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status, actor_id: actorId }),
  });
}

export function createSubmissionDraft(
  caseId: string,
  submissionType: "preauth_request" | "discharge_request"
): Promise<Submission> {
  return requestJson<Submission>(`/cases/${caseId}/drafts`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ submission_type: submissionType }),
  });
}

export function updateSubmission(
  caseId: string,
  submissionId: string,
  payload: { draft_text?: string; approve?: boolean; mark_sent?: boolean }
): Promise<Submission> {
  return requestJson<Submission>(`/cases/${caseId}/submissions/${submissionId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function createInsurerQuery(caseId: string, queryText: string): Promise<InsurerQuery> {
  return requestJson<InsurerQuery>(`/cases/${caseId}/queries`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ query_text: queryText }),
  });
}

export function draftQueryReply(caseId: string, queryId: string): Promise<InsurerQuery> {
  return requestJson<InsurerQuery>(`/cases/${caseId}/queries/${queryId}/draft`, {
    method: "POST",
  });
}

export function updateInsurerQuery(
  caseId: string,
  queryId: string,
  payload: { draft_reply?: string; approve?: boolean; mark_sent?: boolean }
): Promise<InsurerQuery> {
  return requestJson<InsurerQuery>(`/cases/${caseId}/queries/${queryId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function fetchAuditEvents(): Promise<AuditEvent[]> {
  return requestJson<AuditEvent[]>("/audit-events?limit=100");
}

export function fetchRuleSets(): Promise<RuleSet[]> {
  return requestJson<RuleSet[]>("/rule-sets");
}

export function createRuleSet(payload: {
  insurer_name: string;
  procedure_code: string;
  procedure_name: string;
  version: string;
  connector_key: string;
  is_synthetic: boolean;
  rules_json: Record<string, unknown>;
}): Promise<RuleSet> {
  return requestJson<RuleSet>("/rule-sets", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function fetchHospitals(): Promise<Hospital[]> {
  return requestJson<Hospital[]>("/admin/hospitals");
}

export function createHospital(payload: {
  name: string;
  code: string;
  admin_name: string;
  admin_email: string;
  admin_password: string;
  insurer_name: string;
  connector_key: string;
}): Promise<Hospital> {
  return requestJson<Hospital>("/admin/hospitals", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function fetchDelayReport(): Promise<DelayReport> {
  return requestJson<DelayReport>("/reports/delays");
}
