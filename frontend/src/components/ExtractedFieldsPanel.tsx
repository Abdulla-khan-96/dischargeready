import { useState, type FormEvent } from "react";
import type { ExtractedField, RuleFinding } from "../types/tracker";

interface ExtractedFieldsPanelProps {
  extractedFields: ExtractedField[];
  findings: RuleFinding[];
  isSyntheticRule: boolean;
  busy: boolean;
  onOpenSourcePage: (docId: string, pageNumber: number) => Promise<void>;
  onUpdateField: (fieldId: string, value: string, note: string) => Promise<void>;
}

const FIELD_LABELS: Readonly<Record<string, string>> = {
  patient_name: "Patient Name",
  dob: "Date of Birth",
  insurer_member_id: "Insurer Member ID",
  admission_date: "Admission Date",
  surgery_date: "Surgery Date",
  discharge_date: "Discharge Date",
  procedure_name: "Procedure",
  diagnosis: "Diagnosis",
  preauth_approved_amount: "Pre-Auth Approved Amount",
  subtotal_amount: "Hospital Subtotal",
  pharmacy_amount: "Pharmacy & Consumables",
  implant_amount: "Implant / IOL Amount",
  final_bill_total: "Final Bill Total",
  implant_serial_number: "IOL Serial Number",
};

function statusPillClass(status: ExtractedField["status"]): string {
  if (status === "needs_review") return "warn";
  if (status === "confirmed" || status === "corrected") return "ok";
  return "info";
}

function statusLabel(status: ExtractedField["status"]): string {
  return status.replace("_", " ");
}

export function ExtractedFieldsPanel({
  extractedFields,
  findings,
  isSyntheticRule,
  busy,
  onOpenSourcePage,
  onUpdateField,
}: ExtractedFieldsPanelProps) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftValue, setDraftValue] = useState<string>("");
  const [draftNote, setDraftNote] = useState<string>("");

  function beginEdit(field: ExtractedField) {
    setEditingId(field.id);
    setDraftValue(field.value);
    setDraftNote("");
  }

  function cancelEdit() {
    setEditingId(null);
    setDraftValue("");
    setDraftNote("");
  }

  async function handleSave(e: FormEvent<HTMLFormElement>, fieldId: string) {
    e.preventDefault();
    const trimmed = draftValue.trim();
    if (!trimmed) return;
    await onUpdateField(fieldId, trimmed, draftNote.trim());
    cancelEdit();
  }

  return (
    <div className="extraction-section">
      <div className="subpanel">
        <div className="subpanel-header">
          <div>
            <h3>Deterministic Check Findings ({findings.length})</h3>
            <p className="muted">
              Amounts, dates, matches, and limits verified by ordinary code
              {isSyntheticRule ? " (synthetic sample rules — not real insurer policy)." : "."}
            </p>
          </div>
        </div>

        {findings.length === 0 ? (
          <p className="muted">
            {extractedFields.length === 0
              ? "No findings yet. Upload typed PDF documents to extract fields and run checks."
              : "No mismatches, conflicts, or rule flags detected on current extracted fields."}
          </p>
        ) : (
          <ul className="finding-list">
            {findings.map((finding, idx) => (
              <li
                key={`${finding.finding_code}-${finding.field_name}-${idx}`}
                className={`finding-row severity-${finding.severity}`}
              >
                <div className="finding-meta">
                  <span className={`pill ${finding.severity === "error" ? "danger" : "warn"}`}>
                    {finding.severity}
                  </span>
                  <span className="pill neutral">{finding.category.replace("_", " ")}</span>
                  <strong>{FIELD_LABELS[finding.field_name] ?? finding.field_name}</strong>
                </div>
                <div className="finding-message">{finding.message}</div>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="subpanel">
        <div className="subpanel-header">
          <div>
            <h3>Extracted Fields &amp; Source Links ({extractedFields.length})</h3>
            <p className="muted">
              Every value links to its uploaded document and page. Confirm or correct flagged values.
            </p>
          </div>
        </div>

        {extractedFields.length === 0 ? (
          <p className="muted">
            No extracted fields yet. Uploaded PDFs are processed asynchronously by the background
            worker.
          </p>
        ) : (
          <div className="table-wrap">
            <table className="fields-table">
              <thead>
                <tr>
                  <th>Field</th>
                  <th>Value &amp; Evidence</th>
                  <th>Source</th>
                  <th>Confidence</th>
                  <th>Status</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {extractedFields.map((field) => {
                  const isEditing = editingId === field.id;
                  return (
                    <tr key={field.id}>
                      <td>
                        <strong>{FIELD_LABELS[field.field_name] ?? field.field_name}</strong>
                      </td>
                      <td>
                        {isEditing ? (
                          <form
                            className="inline-edit-form"
                            onSubmit={(e) => void handleSave(e, field.id)}
                          >
                            <input
                              type="text"
                              value={draftValue}
                              onChange={(e) => setDraftValue(e.target.value)}
                              aria-label={`Edit ${field.field_name}`}
                            />
                            <input
                              type="text"
                              placeholder="Reason/note (optional)"
                              value={draftNote}
                              onChange={(e) => setDraftNote(e.target.value)}
                            />
                            <div className="inline-edit-actions">
                              <button
                                type="submit"
                                className="btn-primary btn-compact"
                                disabled={busy || !draftValue.trim()}
                              >
                                Save
                              </button>
                              <button
                                type="button"
                                className="btn-secondary btn-compact"
                                disabled={busy}
                                onClick={cancelEdit}
                              >
                                Cancel
                              </button>
                            </div>
                          </form>
                        ) : (
                          <>
                            <div className="field-value">{field.value}</div>
                            {field.original_value && field.original_value !== field.value && (
                              <div className="subtext">
                                Original: <del>{field.original_value}</del>
                              </div>
                            )}
                            <div className="evidence-quote" title="Verbatim evidence quote">
                              “{field.evidence_text}”
                            </div>
                          </>
                        )}
                      </td>
                      <td>
                        <button
                          type="button"
                          className="btn-link"
                          onClick={() => void onOpenSourcePage(field.document_id, field.page_number)}
                        >
                          {field.document_filename} · p.{field.page_number}
                        </button>
                      </td>
                      <td>{Math.round(field.confidence * 100)}%</td>
                      <td>
                        <span className={`pill ${statusPillClass(field.status)}`}>
                          {statusLabel(field.status)}
                        </span>
                      </td>
                      <td>
                        {!isEditing && (
                          <div className="item-actions">
                            <button
                              type="button"
                              className="btn-link"
                              disabled={busy}
                              onClick={() => beginEdit(field)}
                            >
                              Edit
                            </button>
                            {field.status !== "confirmed" && field.status !== "corrected" && (
                              <button
                                type="button"
                                className="btn-secondary btn-compact"
                                disabled={busy}
                                onClick={() =>
                                  void onUpdateField(
                                    field.id,
                                    field.value,
                                    "Confirmed against source page"
                                  )
                                }
                              >
                                Confirm
                              </button>
                            )}
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
