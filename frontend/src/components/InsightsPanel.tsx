import type { DelayReport } from "../types/tracker";
import { formatStatusLabel } from "../utils/format";

interface InsightsPanelProps {
  report: DelayReport | null;
  onRefresh: () => Promise<void>;
}

export function InsightsPanel({ report, onRefresh }: InsightsPanelProps) {
  if (!report) {
    return (
      <section className="panel">
        <p className="muted">Loading delay insights...</p>
      </section>
    );
  }

  const maxStageMin = Math.max(1, ...report.stage_durations.map((s) => s.avg_minutes));
  const maxCauseCount = Math.max(1, ...report.delay_causes.map((c) => c.count));

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>Delay Causes &amp; Time per Stage (Milestone 6)</h2>
          <p className="muted">
            Hospital-scoped operational view generated at{" "}
            {new Date(report.generated_at).toLocaleString()}.
          </p>
        </div>
        <button type="button" className="btn-secondary" onClick={() => void onRefresh()}>
          Refresh Report
        </button>
      </div>

      <div className="timer-strip">
        <div className="timer-card">
          <span className="timer-label">Open Cases</span>
          <strong>
            {report.open_cases} / {report.total_cases}
          </strong>
        </div>
        <div className="timer-card">
          <span className="timer-label">Past Synthetic SLA</span>
          <strong className={report.overdue_cases > 0 ? "text-danger" : ""}>
            {report.overdue_cases}
          </strong>
        </div>
        <div className="timer-card">
          <span className="timer-label">Open Insurer Queries</span>
          <strong>{report.open_queries}</strong>
        </div>
        <div className="timer-card">
          <span className="timer-label">Avg Discharge Prep (min)</span>
          <strong>
            {report.avg_discharge_to_submission_minutes !== null
              ? `${report.avg_discharge_to_submission_minutes} min`
              : "—"}
          </strong>
        </div>
      </div>

      <div className="detail-grid">
        <div className="subpanel">
          <h3>Average Time per Stage (minutes)</h3>
          <div className="bar-list">
            {report.stage_durations.map((s) => (
              <div key={s.stage} className="bar-row">
                <div className="bar-label-line">
                  <span>
                    {formatStatusLabel(s.stage)}{" "}
                    <span className="subtext">({s.sample_count} case(s))</span>
                  </span>
                  <strong>
                    avg {s.avg_minutes}m · med {s.median_minutes}m
                  </strong>
                </div>
                <div className="bar-track">
                  <div
                    className="bar-fill"
                    style={{ width: `${Math.min(100, (s.avg_minutes / maxStageMin) * 100)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="subpanel">
          <h3>Top Delay Causes</h3>
          {report.delay_causes.length === 0 ? (
            <p className="muted">No active delay causes detected.</p>
          ) : (
            <div className="bar-list">
              {report.delay_causes.map((c, i) => (
                <div key={`${c.cause_type}-${c.label}-${i}`} className="bar-row">
                  <div className="bar-label-line">
                    <span>{c.label}</span>
                    <strong>{c.count}</strong>
                  </div>
                  <div className="bar-track">
                    <div
                      className="bar-fill warn"
                      style={{ width: `${Math.min(100, (c.count / maxCauseCount) * 100)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}

          <h4 className="stage-heading">Owner Workload</h4>
          <table className="fields-table">
            <thead>
              <tr>
                <th>Owner</th>
                <th>Open</th>
                <th>Overdue SLA</th>
              </tr>
            </thead>
            <tbody>
              {report.owner_workload.map((o) => (
                <tr key={o.owner_id}>
                  <td>{o.owner_name}</td>
                  <td>{o.open_cases}</td>
                  <td className={o.overdue_cases > 0 ? "text-danger" : ""}>{o.overdue_cases}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
