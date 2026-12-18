import { useState, type FormEvent } from "react";
import type { AuditEvent, Hospital, RuleSet } from "../types/tracker";

interface AdminPanelProps {
  isAdmin: boolean;
  auditEvents: AuditEvent[];
  ruleSets: RuleSet[];
  hospitals: Hospital[];
  busy: boolean;
  onRefresh: () => Promise<void>;
  onCreateRuleVersion: (version: string, insurerName: string, connectorKey: string) => Promise<void>;
  onCreateHospital: (payload: {
    name: string;
    code: string;
    admin_name: string;
    admin_email: string;
    admin_password: string;
    insurer_name: string;
    connector_key: string;
  }) => Promise<void>;
}

export function AdminPanel({
  isAdmin,
  auditEvents,
  ruleSets,
  hospitals,
  busy,
  onRefresh,
  onCreateRuleVersion,
  onCreateHospital,
}: AdminPanelProps) {
  const [ruleVersion, setRuleVersion] = useState("v2-synthetic");
  const [ruleInsurer, setRuleInsurer] = useState("Synthetic Insurer A");
  const [ruleConnector, setRuleConnector] = useState("mock_insurer_a");

  const [hospName, setHospName] = useState("");
  const [hospCode, setHospCode] = useState("");
  const [adminName, setAdminName] = useState("");
  const [adminEmail, setAdminEmail] = useState("");
  const [adminPassword, setAdminPassword] = useState("");

  async function handleRuleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!ruleVersion.trim()) return;
    await onCreateRuleVersion(ruleVersion.trim(), ruleInsurer.trim(), ruleConnector.trim());
  }

  async function handleHospitalSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    await onCreateHospital({
      name: hospName.trim(),
      code: hospCode.trim(),
      admin_name: adminName.trim(),
      admin_email: adminEmail.trim(),
      admin_password: adminPassword,
      insurer_name: "Synthetic Insurer B",
      connector_key: "mock_insurer_b",
    });
    setHospName("");
    setHospCode("");
    setAdminName("");
    setAdminEmail("");
    setAdminPassword("");
  }

  return (
    <section className="panel">
      <div className="panel-header">
        <div>
          <h2>Trust, Audit Log &amp; Configuration (Milestones 4 &amp; 5)</h2>
          <p className="muted">
            Append-only audit trail (no edit/delete API), versioned synthetic rule sets, and
            isolated multi-hospital onboarding.
          </p>
        </div>
        <button type="button" className="btn-secondary" onClick={() => void onRefresh()}>
          Refresh
        </button>
      </div>

      <div className="detail-grid">
        <div className="subpanel">
          <h3>Rule Set Versions ({ruleSets.length})</h3>
          <ul className="doc-list" style={{ marginTop: 10 }}>
            {ruleSets.map((rs) => (
              <li key={rs.id} className="doc-row">
                <div>
                  <div className="item-label">
                    {rs.version} · {rs.insurer_name}
                  </div>
                  <div className="subtext">
                    {rs.procedure_name} · connector: <code>{rs.connector_key}</code>
                    {rs.is_synthetic ? " · SYNTHETIC" : ""}
                  </div>
                </div>
                <span className={`pill ${rs.is_active ? "ok" : "neutral"}`}>
                  {rs.is_active ? "active" : "inactive"}
                </span>
              </li>
            ))}
          </ul>

          {isAdmin && (
            <form className="stack-form" onSubmit={(e) => void handleRuleSubmit(e)}>
              <h4 className="stage-heading">Publish New Synthetic Rule Version</h4>
              <input
                type="text"
                placeholder="Version (e.g. v2-synthetic)"
                value={ruleVersion}
                onChange={(e) => setRuleVersion(e.target.value)}
              />
              <input
                type="text"
                placeholder="Insurer Name"
                value={ruleInsurer}
                onChange={(e) => setRuleInsurer(e.target.value)}
              />
              <input
                type="text"
                placeholder="Connector key (mock_*)"
                value={ruleConnector}
                onChange={(e) => setRuleConnector(e.target.value)}
              />
              <button type="submit" className="btn-primary" disabled={busy}>
                Publish Rule Version
              </button>
            </form>
          )}
        </div>

        {isAdmin && (
          <div className="subpanel">
            <h3>Hospitals ({hospitals.length})</h3>
            <ul className="doc-list" style={{ marginTop: 10 }}>
              {hospitals.map((h) => (
                <li key={h.id} className="doc-row">
                  <div>
                    <div className="item-label">{h.name}</div>
                    <div className="subtext">
                      Code: <code>{h.code}</code>
                    </div>
                  </div>
                </li>
              ))}
            </ul>
            <form className="stack-form" onSubmit={(e) => void handleHospitalSubmit(e)}>
              <h4 className="stage-heading">Onboard Isolated Hospital (Config)</h4>
              <input
                type="text"
                required
                placeholder="Hospital Name"
                value={hospName}
                onChange={(e) => setHospName(e.target.value)}
              />
              <input
                type="text"
                required
                placeholder="Code (e.g. SYN-HOSP-02)"
                value={hospCode}
                onChange={(e) => setHospCode(e.target.value)}
              />
              <input
                type="text"
                required
                placeholder="Admin Name"
                value={adminName}
                onChange={(e) => setAdminName(e.target.value)}
              />
              <input
                type="text"
                required
                placeholder="Admin Email"
                value={adminEmail}
                onChange={(e) => setAdminEmail(e.target.value)}
              />
              <input
                type="password"
                required
                minLength={8}
                placeholder="Admin Password (min 8 chars)"
                value={adminPassword}
                onChange={(e) => setAdminPassword(e.target.value)}
              />
              <button type="submit" className="btn-primary" disabled={busy}>
                Create Isolated Hospital
              </button>
            </form>
          </div>
        )}
      </div>

      <div className="subpanel" style={{ marginTop: 20 }}>
        <h3>Append-Only Audit Log (Latest {auditEvents.length})</h3>
        <div className="table-wrap">
          <table className="fields-table">
            <thead>
              <tr>
                <th>Time</th>
                <th>Action</th>
                <th>Entity</th>
                <th>Metadata</th>
              </tr>
            </thead>
            <tbody>
              {auditEvents.map((ev) => (
                <tr key={ev.id}>
                  <td className="subtext">{new Date(ev.occurred_at).toLocaleString()}</td>
                  <td>
                    <code>{ev.action}</code>
                  </td>
                  <td className="subtext">
                    {ev.entity_type} · {ev.entity_id.slice(0, 8)}
                  </td>
                  <td className="subtext">
                    <code>{JSON.stringify(ev.metadata_json)}</code>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
