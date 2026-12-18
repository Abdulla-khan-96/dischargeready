import { useState, type FormEvent } from "react";
import type { InsurerQuery, Submission } from "../types/tracker";

interface DraftingPanelProps {
  submissions: Submission[];
  queries: InsurerQuery[];
  canDraft: boolean;
  busy: boolean;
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

export function DraftingPanel({
  submissions,
  queries,
  canDraft,
  busy,
  onCreateDraft,
  onUpdateSubmission,
  onCreateQuery,
  onDraftQueryReply,
  onUpdateQuery,
}: DraftingPanelProps) {
  const [subDrafts, setSubDrafts] = useState<Record<string, string>>({});
  const [newQueryText, setNewQueryText] = useState("");
  const [queryDrafts, setQueryDrafts] = useState<Record<string, string>>({});

  async function handleAddQuery(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const trimmed = newQueryText.trim();
    if (!trimmed) return;
    await onCreateQuery(trimmed);
    setNewQueryText("");
  }

  return (
    <div className="extraction-section">
      <div className="subpanel">
        <div className="subpanel-header">
          <div>
            <h3>Submission Pack Drafts ({submissions.length})</h3>
            <p className="muted">
              Nothing is sent automatically. Staff must edit, review, and explicitly approve before
              marking as sent (simulated via mock insurer connector).
            </p>
          </div>
          {canDraft && (
            <div className="item-actions">
              <button
                type="button"
                className="btn-secondary"
                disabled={busy}
                onClick={() => void onCreateDraft("preauth_request")}
              >
                + Draft Pre-Auth Pack
              </button>
              <button
                type="button"
                className="btn-primary"
                disabled={busy}
                onClick={() => void onCreateDraft("discharge_request")}
              >
                + Draft Discharge Pack
              </button>
            </div>
          )}
        </div>

        {submissions.length === 0 ? (
          <p className="muted">No submission drafts created yet.</p>
        ) : (
          <div className="draft-list">
            {submissions.map((sub) => {
              const currentText = subDrafts[sub.id] ?? sub.draft_text;
              const isSent = sub.status === "sent";
              return (
                <div key={sub.id} className="draft-card">
                  <div className="subpanel-header">
                    <div className="detail-title-row">
                      <strong>{sub.submission_type.replace("_", " ").toUpperCase()}</strong>
                      <span className={`pill ${isSent ? "ok" : sub.status === "approved" ? "info" : "warn"}`}>
                        {sub.status}
                      </span>
                      <span className="pill neutral">Rule: {sub.rule_set_version}</span>
                      {sub.external_ref && (
                        <span className="pill ok">Receipt: {sub.external_ref}</span>
                      )}
                    </div>
                    <span className="subtext">{new Date(sub.created_at).toLocaleString()}</span>
                  </div>
                  <textarea
                    className="draft-textarea"
                    rows={7}
                    readOnly={isSent || !canDraft}
                    value={currentText}
                    onChange={(e) =>
                      setSubDrafts((prev) => ({ ...prev, [sub.id]: e.target.value }))
                    }
                  />
                  {!isSent && canDraft && (
                    <div className="draft-actions">
                      <button
                        type="button"
                        className="btn-secondary"
                        disabled={busy}
                        onClick={() =>
                          void onUpdateSubmission(sub.id, { draft_text: currentText })
                        }
                      >
                        Save Draft
                      </button>
                      <button
                        type="button"
                        className="btn-primary"
                        disabled={busy}
                        onClick={() =>
                          void onUpdateSubmission(sub.id, {
                            draft_text: currentText,
                            approve: true,
                            mark_sent: true,
                          })
                        }
                      >
                        Approve &amp; Mark as Sent (Mock)
                      </button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className="subpanel">
        <div className="subpanel-header">
          <div>
            <h3>Insurer Queries &amp; Reply Drafts ({queries.length})</h3>
            <p className="muted">
              Incoming insurer messages are treated strictly as untrusted data. Replies require
              explicit staff approval before marking as replied.
            </p>
          </div>
        </div>

        {canDraft && (
          <form className="stack-form" onSubmit={(e) => void handleAddQuery(e)}>
            <label>
              <span>Log Insurer Query (Synthetic)</span>
              <textarea
                className="draft-textarea"
                rows={2}
                placeholder="e.g. Please confirm the final bill total and implant serial number."
                value={newQueryText}
                onChange={(e) => setNewQueryText(e.target.value)}
              />
            </label>
            <div>
              <button
                type="submit"
                className="btn-secondary"
                disabled={busy || !newQueryText.trim()}
              >
                Add Insurer Query
              </button>
            </div>
          </form>
        )}

        {queries.length === 0 ? (
          <p className="muted">No insurer queries logged for this case.</p>
        ) : (
          <div className="draft-list">
            {queries.map((q) => {
              const currentReply = queryDrafts[q.id] ?? q.draft_reply ?? "";
              const isReplied = q.status === "replied";
              return (
                <div key={q.id} className="draft-card">
                  <div className="subpanel-header">
                    <div className="detail-title-row">
                      <span className={`pill ${isReplied ? "ok" : q.status === "drafted" ? "info" : "warn"}`}>
                        {q.status}
                      </span>
                      <span className="subtext">
                        Received {new Date(q.received_at).toLocaleString()}
                      </span>
                    </div>
                    {!isReplied && canDraft && (
                      <button
                        type="button"
                        className="btn-secondary btn-compact"
                        disabled={busy}
                        onClick={() => void onDraftQueryReply(q.id)}
                      >
                        Draft Source-Linked Reply
                      </button>
                    )}
                  </div>
                  <div className="query-box">
                    <strong>Insurer query (untrusted):</strong> {q.query_text}
                  </div>
                  {(q.draft_reply !== null || queryDrafts[q.id] !== undefined) && (
                    <>
                      <textarea
                        className="draft-textarea"
                        rows={5}
                        readOnly={isReplied || !canDraft}
                        value={currentReply}
                        onChange={(e) =>
                          setQueryDrafts((prev) => ({ ...prev, [q.id]: e.target.value }))
                        }
                      />
                      {!isReplied && canDraft && (
                        <div className="draft-actions">
                          <button
                            type="button"
                            className="btn-secondary"
                            disabled={busy}
                            onClick={() =>
                              void onUpdateQuery(q.id, { draft_reply: currentReply })
                            }
                          >
                            Save Reply Draft
                          </button>
                          <button
                            type="button"
                            className="btn-primary"
                            disabled={busy || !currentReply.trim()}
                            onClick={() =>
                              void onUpdateQuery(q.id, {
                                draft_reply: currentReply,
                                approve: true,
                                mark_sent: true,
                              })
                            }
                          >
                            Approve &amp; Mark Replied (Mock)
                          </button>
                        </div>
                      )}
                    </>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
