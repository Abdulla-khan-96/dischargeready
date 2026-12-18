import { useState, type FormEvent } from "react";
import type { CreateCasePayload, User } from "../types/tracker";

interface CreateCaseModalProps {
  users: User[];
  activeActorId: string;
  busy: boolean;
  onClose: () => void;
  onCreate: (payload: CreateCasePayload) => Promise<void>;
}

export function CreateCaseModal({
  users,
  activeActorId,
  busy,
  onClose,
  onCreate,
}: CreateCaseModalProps) {
  const [patientName, setPatientName] = useState("");
  const [syntheticMrn, setSyntheticMrn] = useState("");
  const [dob, setDob] = useState("1960-01-15");
  const [memberId, setMemberId] = useState("");
  const [ownerId, setOwnerId] = useState(activeActorId);
  const [initialStatus, setInitialStatus] = useState<
    "admitted" | "preauth_preparing" | "discharge_ordered"
  >("admitted");

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    await onCreate({
      patient_name: patientName,
      synthetic_mrn: syntheticMrn,
      dob,
      insurer_member_id: memberId,
      owner_id: ownerId || null,
      actor_id: activeActorId,
      initial_status: initialStatus,
    });
  }

  return (
    <div className="modal-backdrop">
      <div className="modal">
        <div className="panel-header">
          <h3>New Synthetic Cataract Case</h3>
          <button type="button" className="btn-link" onClick={onClose}>
            Close
          </button>
        </div>
        <p className="subtext">Synthetic data only. Never enter real patient details.</p>
        <form className="stack-form" onSubmit={(e) => void handleSubmit(e)}>
          <label>
            <span>Synthetic Patient Name</span>
            <input
              required
              placeholder="e.g. Kiran Patel (Synthetic)"
              value={patientName}
              onChange={(e) => setPatientName(e.target.value)}
            />
          </label>
          <label>
            <span>Synthetic MRN</span>
            <input
              required
              placeholder="e.g. SYN-MRN-2001"
              value={syntheticMrn}
              onChange={(e) => setSyntheticMrn(e.target.value)}
            />
          </label>
          <label>
            <span>Date of Birth</span>
            <input required type="date" value={dob} onChange={(e) => setDob(e.target.value)} />
          </label>
          <label>
            <span>Synthetic Policy / Member ID</span>
            <input
              required
              placeholder="e.g. SYN-POL-8801"
              value={memberId}
              onChange={(e) => setMemberId(e.target.value)}
            />
          </label>
          <label>
            <span>Owner</span>
            <select value={ownerId} onChange={(e) => setOwnerId(e.target.value)}>
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} ({u.role})
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>Initial Status</span>
            <select
              value={initialStatus}
              onChange={(e) =>
                setInitialStatus(
                  e.target.value as "admitted" | "preauth_preparing" | "discharge_ordered"
                )
              }
            >
              <option value="admitted">Admitted</option>
              <option value="preauth_preparing">Preauth Preparing</option>
              <option value="discharge_ordered">Discharge Ordered</option>
            </select>
          </label>
          <div className="modal-actions">
            <button type="button" className="btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={busy}>
              Create Case
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
