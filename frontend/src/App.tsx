import { useCallback, useEffect, useState } from "react";
import {
  createCase,
  fetchCaseDetail,
  fetchCases,
  fetchUsers,
  getDocumentUrl,
  rerunChecks,
  updateCase,
  updateChecklistItem,
  uploadDocument,
} from "./api/client";
import { CaseDetailView } from "./components/CaseDetailView";
import { CreateCaseModal } from "./components/CreateCaseModal";
import { StatusBoard } from "./components/StatusBoard";
import type { CaseDetail, CaseSummary, CreateCasePayload, User } from "./types/tracker";

export function App() {
  const [users, setUsers] = useState<User[]>([]);
  const [activeActorId, setActiveActorId] = useState<string>("");
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [selectedCase, setSelectedCase] = useState<CaseDetail | null>(null);

  const [statusFilter, setStatusFilter] = useState<string>("");
  const [ownerFilter, setOwnerFilter] = useState<string>("");
  const [missingOnly, setMissingOnly] = useState<boolean>(false);

  const [showCreateModal, setShowCreateModal] = useState<boolean>(false);
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const loadBoard = useCallback(async () => {
    const list = await fetchCases({
      status: statusFilter || undefined,
      ownerId: ownerFilter || undefined,
      missingOnly,
    });
    setCases(list);
    setSelectedCaseId((prev) => {
      if (prev && list.some((c) => c.id === prev)) return prev;
      return list[0]?.id ?? null;
    });
  }, [statusFilter, ownerFilter, missingOnly]);

  const loadDetail = useCallback(async (caseId: string | null) => {
    if (!caseId) {
      setSelectedCase(null);
      return;
    }
    const detail = await fetchCaseDetail(caseId);
    setSelectedCase(detail);
  }, []);

  useEffect(() => {
    let active = true;
    async function init() {
      try {
        const userList = await fetchUsers();
        if (!active) return;
        setUsers(userList);
        if (userList[0]) {
          setActiveActorId(userList[0].id);
        }
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load users");
        }
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    void loadBoard().catch((err: unknown) => {
      setError(err instanceof Error ? err.message : "Failed to load cases");
    });
  }, [loadBoard]);

  useEffect(() => {
    void loadDetail(selectedCaseId).catch((err: unknown) => {
      setError(err instanceof Error ? err.message : "Failed to load case detail");
    });
  }, [selectedCaseId, loadDetail]);

  // Refresh timers every 30 seconds while dashboard is open
  useEffect(() => {
    const timer = window.setInterval(() => {
      void loadBoard();
      if (selectedCaseId) {
        void loadDetail(selectedCaseId);
      }
    }, 30000);
    return () => window.clearInterval(timer);
  }, [loadBoard, loadDetail, selectedCaseId]);

  async function refreshAll(targetCaseId: string | null) {
    await loadBoard();
    await loadDetail(targetCaseId);
  }

  async function handleCreateCase(payload: CreateCasePayload) {
    setBusy(true);
    setError(null);
    try {
      const created = await createCase(payload);
      setShowCreateModal(false);
      setSelectedCaseId(created.id);
      await refreshAll(created.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create case");
    } finally {
      setBusy(false);
    }
  }

  async function handleUpdateCase(payload: {
    owner_id?: string;
    status?: string;
    note?: string;
  }) {
    if (!selectedCase || !activeActorId) return;
    setBusy(true);
    setError(null);
    try {
      await updateCase(selectedCase.id, {
        ...payload,
        actor_id: activeActorId,
      });
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update case");
    } finally {
      setBusy(false);
    }
  }

  async function handleUploadDocument(docType: string, file: File) {
    if (!selectedCase || !activeActorId) return;
    setBusy(true);
    setError(null);
    try {
      await uploadDocument(selectedCase.id, docType, activeActorId, file);
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload document");
    } finally {
      setBusy(false);
    }
  }

  async function handleOpenDocument(docId: string) {
    if (!selectedCase) return;
    setError(null);
    try {
      const { url } = await getDocumentUrl(selectedCase.id, docId);
      window.open(url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to get document link");
    }
  }

  async function handleRerunChecks() {
    if (!selectedCase) return;
    setBusy(true);
    setError(null);
    try {
      await rerunChecks(selectedCase.id);
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run checks");
    } finally {
      setBusy(false);
    }
  }

  async function handleToggleChecklistItem(
    itemId: string,
    nextStatus: "missing" | "satisfied" | "waived"
  ) {
    if (!selectedCase || !activeActorId) return;
    setBusy(true);
    setError(null);
    try {
      await updateChecklistItem(selectedCase.id, itemId, nextStatus, activeActorId);
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update checklist item");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="app-shell">
      <div className="synthetic-banner">
        SYNTHETIC DATA ONLY — DEMO ENVIRONMENT · Not affiliated with any hospital or insurer.
      </div>

      <header className="topbar">
        <div>
          <h1>DischargeReady</h1>
          <p className="muted">Cashless Pre-Authorisation &amp; Discharge Tracker (Milestone 1)</p>
        </div>

        <div className="topbar-actions">
          <label className="actor-select">
            <span>Acting As (M1 Staff Switcher)</span>
            <select
              value={activeActorId}
              onChange={(e) => setActiveActorId(e.target.value)}
            >
              {users.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name} ({u.role})
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="btn-primary"
            disabled={!activeActorId}
            onClick={() => setShowCreateModal(true)}
          >
            + New Synthetic Case
          </button>
        </div>
      </header>

      {error && (
        <div className="error-banner" role="alert">
          <span>{error}</span>
          <button type="button" className="btn-link" onClick={() => setError(null)}>
            Dismiss
          </button>
        </div>
      )}

      <main className="main-content">
        <StatusBoard
          cases={cases}
          users={users}
          selectedCaseId={selectedCaseId}
          statusFilter={statusFilter}
          ownerFilter={ownerFilter}
          missingOnly={missingOnly}
          onStatusFilterChange={setStatusFilter}
          onOwnerFilterChange={setOwnerFilter}
          onMissingOnlyChange={setMissingOnly}
          onSelectCase={setSelectedCaseId}
        />

        {selectedCase && (
          <CaseDetailView
            caseDetail={selectedCase}
            users={users}
            activeActorId={activeActorId}
            busy={busy}
            onUpdateCase={handleUpdateCase}
            onUploadDocument={handleUploadDocument}
            onOpenDocument={handleOpenDocument}
            onRerunChecks={handleRerunChecks}
            onToggleChecklistItem={handleToggleChecklistItem}
          />
        )}
      </main>

      {showCreateModal && activeActorId && (
        <CreateCaseModal
          users={users}
          activeActorId={activeActorId}
          busy={busy}
          onClose={() => setShowCreateModal(false)}
          onCreate={handleCreateCase}
        />
      )}
    </div>
  );
}
