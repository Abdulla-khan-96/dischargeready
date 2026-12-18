import type { CaseSummary, User } from "../types/tracker";
import { ALL_CASE_STATUSES } from "../types/tracker";
import { formatDuration, formatSlaLabel, formatStatusLabel } from "../utils/format";

interface StatusBoardProps {
  cases: CaseSummary[];
  users: User[];
  selectedCaseId: string | null;
  statusFilter: string;
  ownerFilter: string;
  missingOnly: boolean;
  onStatusFilterChange: (value: string) => void;
  onOwnerFilterChange: (value: string) => void;
  onMissingOnlyChange: (value: boolean) => void;
  onSelectCase: (caseId: string) => void;
}

export function StatusBoard({
  cases,
  users,
  selectedCaseId,
  statusFilter,
  ownerFilter,
  missingOnly,
  onStatusFilterChange,
  onOwnerFilterChange,
  onMissingOnlyChange,
  onSelectCase,
}: StatusBoardProps) {
  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>Case Status Board</h2>
          <p className="muted">Showing {cases.length} synthetic cataract case(s)</p>
        </div>

        <div className="filters">
          <label className="filter-field">
            <span>Status</span>
            <select value={statusFilter} onChange={(e) => onStatusFilterChange(e.target.value)}>
              <option value="">All statuses</option>
              {ALL_CASE_STATUSES.map((st) => (
                <option key={st} value={st}>
                  {formatStatusLabel(st)}
                </option>
              ))}
            </select>
          </label>

          <label className="filter-field">
            <span>Owner</span>
            <select value={ownerFilter} onChange={(e) => onOwnerFilterChange(e.target.value)}>
              <option value="">All owners</option>
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name}
                </option>
              ))}
            </select>
          </label>

          <label className="checkbox-filter">
            <input
              type="checkbox"
              checked={missingOnly}
              onChange={(e) => onMissingOnlyChange(e.target.checked)}
            />
            <span>Missing items only</span>
          </label>
        </div>
      </div>

      {cases.length === 0 ? (
        <div className="empty-state">No cases match the current filters.</div>
      ) : (
        <div className="table-wrap">
          <table className="case-table">
            <thead>
              <tr>
                <th>Case</th>
                <th>Patient (Synthetic)</th>
                <th>Status</th>
                <th>Owner</th>
                <th>Missing for Discharge / Pre-Auth</th>
                <th>Stage Time</th>
                <th>Since Discharge Order</th>
                <th>Synthetic SLA</th>
              </tr>
            </thead>
            <tbody>
              {cases.map((c) => {
                const isSelected = c.id === selectedCaseId;
                return (
                  <tr
                    key={c.id}
                    className={isSelected ? "selected-row" : ""}
                    onClick={() => onSelectCase(c.id)}
                  >
                    <td>
                      <strong>{c.case_number}</strong>
                      <div className="subtext">{c.insurer_name}</div>
                    </td>
                    <td>
                      <div>{c.patient.full_name}</div>
                      <div className="subtext">{c.patient.synthetic_mrn}</div>
                    </td>
                    <td>
                      <span className={`badge status-${c.status}`}>
                        {formatStatusLabel(c.status)}
                      </span>
                    </td>
                    <td>{c.owner ? c.owner.name : "Unassigned"}</td>
                    <td>
                      {c.missing_count === 0 ? (
                        <span className="pill ok">All complete</span>
                      ) : (
                        <div>
                          <span className="pill warn">
                            {c.missing_discharge_count} discharge / {c.missing_count} total missing
                          </span>
                          <div className="subtext">
                            {c.missing_labels.slice(0, 2).join(", ")}
                            {c.missing_labels.length > 2
                              ? ` +${c.missing_labels.length - 2} more`
                              : ""}
                          </div>
                        </div>
                      )}
                    </td>
                    <td>{formatDuration(c.timers.elapsed_in_stage_seconds)}</td>
                    <td>{formatDuration(c.timers.elapsed_since_discharge_order_seconds)}</td>
                    <td>
                      <span
                        className={`pill ${
                          c.timers.sla_remaining_seconds === null
                            ? "neutral"
                            : c.timers.is_sla_overdue
                              ? "danger"
                              : "info"
                        }`}
                      >
                        {formatSlaLabel(
                          c.timers.sla_remaining_seconds,
                          c.timers.is_sla_overdue
                        )}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
