import { useState, type FormEvent } from "react";
import { DOC_TYPE_OPTIONS, type CaseDetail, type User } from "../types/tracker";
import {
  formatBytes,
  formatDuration,
  formatSlaLabel,
  formatStatusLabel,
} from "../utils/format";
import { ExtractedFieldsPanel } from "./ExtractedFieldsPanel";
import { DraftingPanel } from "./DraftingPanel";

interface CaseDetailViewProps {
  caseDetail: CaseDetail;
  users: User[];
  activeActorId: string;
  canDraft: boolean;
  busy: boolean;
  onUpdateCase: (payload: {
    owner_id?: string;
    status?: string;
    note?: string;
  }) => Promise<void>;
  onUploadDocument: (docType: string, file: File) => Promise<void>;
  onOpenDocument: (docId: string, pageNumber?: number) => Promise<void>;
  onRetryExtraction: (docId: string) => Promise<void>;
  onRerunChecks: () => Promise<void>;
  onUpdateExtractedField: (fieldId: string, value: string, note: string) => Promise<void>;
  onToggleChecklistItem: (
    itemId: string,
    nextStatus: "missing" | "satisfied" | "waived"
  ) => Promise<void>;
  onCreateDraft: (submissionType: "preauth_request" | "discharge_request") => Promise<void>;
  onUpdateSubmission: (
    submissionId: string,
    payload: { draft_text?: string; approve?: boolean; mark_sent?: boolean }
  ) => Promise<void>;
  onCreateQuery: (queryText: string) => Promise<void>;
  onDraftQueryReply: (queryId: string) => Promise<void>;
  onUpdateQuery: (
    queryId: string,
    payload: { draft_reply?: string; approve?: boolean; mark_sent?: boolean }
  ) => Promise<void>;
}

export function CaseDetailView({
  caseDetail,
  users,
  canDraft,
  busy,
  onUpdateCase,
  onUploadDocument,
  onOpenDocument,
  onRetryExtraction,
  onRerunChecks,
  onUpdateExtractedField,
  onToggleChecklistItem,
  onCreateDraft,
  onUpdateSubmission,
  onCreateQuery,
  onDraftQueryReply,
  onUpdateQuery,
}: CaseDetailViewProps) {
  const [nextStatus, setNextStatus] = useState<string>(
    caseDetail.allowed_next_statuses[0] ?? ""
  );
  const [statusNote, setStatusNote] = useState<string>("");
  const [docType, setDocType] = useState<string>("discharge_summary");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);

  const selectedTransition = caseDetail.allowed_next_statuses.includes(nextStatus)
    ? nextStatus
    : (caseDetail.allowed_next_statuses[0] ?? "");

  async function handleStatusSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!selectedTransition) return;
    await onUpdateCase({ status: selectedTransition, note: statusNote });
    setStatusNote("");
  }

  async function handleUploadSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!selectedFile) return;
    await onUploadDocument(docType, selectedFile);
    setSelectedFile(null);
    const input = e.currentTarget.querySelector<HTMLInputElement>('input[type="file"]');
    if (input) input.value = "";
  }

  const preauthItems = caseDetail.checklist_items.filter((i) => i.stage === "preauth");
  const dischargeItems = caseDetail.checklist_items.filter((i) => i.stage === "discharge");

  return (
    <section className="panel detail-panel">
      <div className="detail-header">
        <div>
          <div className="detail-title-row">
            <h2>{caseDetail.case_number}</h2>
            <span className={`badge status-${caseDetail.status}`}>
              {formatStatusLabel(caseDetail.status)}
            </span>
            {caseDetail.is_synthetic_rule && (
              <span className="pill neutral">
                Synthetic Rule ({caseDetail.rule_set_version})
              </span>
            )}
          </div>
          <p className="muted">
            {caseDetail.patient.full_name} · MRN {caseDetail.patient.synthetic_mrn} ·{" "}
            {caseDetail.procedure_name} · {caseDetail.insurer_name}
          </p>
        </div>

        <div className="owner-picker">
          <label>
            <span>Assigned Owner</span>
            <select
              disabled={busy}
              value={caseDetail.owner?.id ?? ""}
              onChange={(e) => {
                if (e.target.value) {
                  void onUpdateCase({ owner_id: e.target.value });
                }
              }}
            >
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} ({u.role})
                </option>
              ))}
            </select>
          </label>
        </div>
      </div>

      <div className="timer-strip">
        <div className="timer-card">
          <span className="timer-label">Time in Current Stage</span>
          <strong>{formatDuration(caseDetail.timers.elapsed_in_stage_seconds)}</strong>
        </div>
        <div className="timer-card">
          <span className="timer-label">Since Discharge Order</span>
          <strong>
            {formatDuration(caseDetail.timers.elapsed_since_discharge_order_seconds)}
          </strong>
        </div>
        <div className="timer-card">
          <span className="timer-label">Synthetic SLA Status</span>
          <strong className={caseDetail.timers.is_sla_overdue ? "text-danger" : ""}>
            {formatSlaLabel(
              caseDetail.timers.sla_remaining_seconds,
              caseDetail.timers.is_sla_overdue
            )}
          </strong>
        </div>
        <div className="timer-card">
          <span className="timer-label">Missing for Discharge</span>
          <strong>
            {caseDetail.missing_discharge_count} item(s) ({caseDetail.missing_count} total)
          </strong>
        </div>
      </div>

      <div className="detail-grid">
        <div className="subpanel">
          <div className="subpanel-header">
            <h3>Missing Items &amp; Checklist</h3>
            <button
              type="button"
              className="btn-secondary"
              disabled={busy}
              onClick={() => void onRerunChecks()}
            >
              Re-run Checks
            </button>
          </div>

          <h4 className="stage-heading">Discharge Readiness</h4>
          <ul className="checklist">
            {dischargeItems.map((item) => (
              <li key={item.id} className={`checklist-row item-${item.status}`}>
                <div>
                  <div className="item-label">{item.label}</div>
                  <div className="subtext">
                    Role: {item.assigned_role}
                    {item.required_doc_type ? ` · Doc: ${item.required_doc_type}` : " · Manual"}
                  </div>
                </div>
                <div className="item-actions">
                  <span className={`pill ${item.status === "missing" ? "warn" : "ok"}`}>
                    {item.status}
                  </span>
                  {item.required_doc_type === null && (
                    <button
                      type="button"
                      className="btn-link"
                      disabled={busy}
                      onClick={() =>
                        void onToggleChecklistItem(
                          item.id,
                          item.status === "satisfied" ? "missing" : "satisfied"
                        )
                      }
                    >
                      {item.status === "satisfied" ? "Mark missing" : "Mark done"}
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>

          <h4 className="stage-heading">Pre-Authorisation</h4>
          <ul className="checklist">
            {preauthItems.map((item) => (
              <li key={item.id} className={`checklist-row item-${item.status}`}>
                <div>
                  <div className="item-label">{item.label}</div>
                  <div className="subtext">
                    Role: {item.assigned_role}
                    {item.required_doc_type ? ` · Doc: ${item.required_doc_type}` : " · Manual"}
                  </div>
                </div>
                <div className="item-actions">
                  <span className={`pill ${item.status === "missing" ? "warn" : "ok"}`}>
                    {item.status}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <div className="subpanel">
          <h3>Documents ({caseDetail.documents.length})</h3>
          <form className="upload-form" onSubmit={(e) => void handleUploadSubmit(e)}>
            <label>
              <span>Document Type</span>
              <select value={docType} onChange={(e) => setDocType(e.target.value)}>
                {DOC_TYPE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>File (PDF, PNG, JPEG, WEBP)</span>
              <input
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,.webp"
                onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
              />
            </label>
            <button type="submit" className="btn-primary" disabled={busy || !selectedFile}>
              Upload Document
            </button>
          </form>

          {caseDetail.documents.length === 0 ? (
            <p className="muted">No documents uploaded yet.</p>
          ) : (
            <ul className="doc-list">
              {caseDetail.documents.map((doc) => (
                <li key={doc.id} className="doc-row">
                  <div>
                    <div className="item-label">
                      {doc.filename}{" "}
                      <span
                        className={`pill ${
                          doc.extraction_status === "completed"
                            ? "ok"
                            : doc.extraction_status === "failed"
                              ? "danger"
                              : "info"
                        }`}
                      >
                        {doc.extraction_status}
                      </span>
                    </div>
                    <div className="subtext">
                      {doc.doc_type} · {formatBytes(doc.size_bytes)} · SHA-256{" "}
                      <code>{doc.sha256.slice(0, 10)}</code>
                    </div>
                    {doc.extraction_error && (
                      <div className="subtext text-danger">{doc.extraction_error}</div>
                    )}
                  </div>
                  <div className="item-actions">
                    {(doc.extraction_status === "failed" ||
                      doc.extraction_status === "completed") && (
                      <button
                        type="button"
                        className="btn-link"
                        disabled={busy}
                        onClick={() => void onRetryExtraction(doc.id)}
                      >
                        Re-extract
                      </button>
                    )}
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => void onOpenDocument(doc.id)}
                    >
                      Open Link
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}

          <hr className="divider" />

          <h3>Advance Status</h3>
          {caseDetail.allowed_next_statuses.length === 0 ? (
            <p className="muted">Case is in terminal state ({caseDetail.status}).</p>
          ) : (
            <form className="status-form" onSubmit={(e) => void handleStatusSubmit(e)}>
              <label>
                <span>Next Status</span>
                <select
                  value={selectedTransition}
                  onChange={(e) => setNextStatus(e.target.value)}
                >
                  {caseDetail.allowed_next_statuses.map((st) => (
                    <option key={st} value={st}>
                      {formatStatusLabel(st)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span>Note (optional)</span>
                <input
                  type="text"
                  placeholder="e.g. Sent pre-auth packet or doctor ordered discharge"
                  value={statusNote}
                  onChange={(e) => setStatusNote(e.target.value)}
                />
              </label>
              <button type="submit" className="btn-primary" disabled={busy}>
                Update Status
              </button>
            </form>
          )}

          <h4 className="stage-heading">Status History</h4>
          <ul className="timeline">
            {caseDetail.status_events.map((ev) => (
              <li key={ev.id}>
                <div>
                  <strong>
                    {ev.from_status ? `${formatStatusLabel(ev.from_status)} → ` : ""}
                    {formatStatusLabel(ev.to_status)}
                  </strong>
                  <span className="subtext">
                    {" "}
                    by {ev.actor_name} · {new Date(ev.changed_at).toLocaleString()}
                  </span>
                </div>
                {ev.note && <div className="subtext">{ev.note}</div>}
              </li>
            ))}
          </ul>
        </div>
      </div>

      <ExtractedFieldsPanel
        extractedFields={caseDetail.extracted_fields}
        findings={caseDetail.findings}
        isSyntheticRule={caseDetail.is_synthetic_rule}
        busy={busy}
        onOpenSourcePage={(docId, pageNumber) => onOpenDocument(docId, pageNumber)}
        onUpdateField={onUpdateExtractedField}
      />

      <DraftingPanel
        submissions={caseDetail.submissions}
        queries={caseDetail.insurer_queries}
        canDraft={canDraft}
        busy={busy}
        onCreateDraft={onCreateDraft}
        onUpdateSubmission={onUpdateSubmission}
        onCreateQuery={onCreateQuery}
        onDraftQueryReply={onDraftQueryReply}
        onUpdateQuery={onUpdateQuery}
      />
    </section>
  );
}
