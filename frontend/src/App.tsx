import { useCallback, useEffect, useState } from "react";
import {
  createCase,
  createHospital,
  createInsurerQuery,
  createRuleSet,
  createSubmissionDraft,
  draftQueryReply,
  fetchAuditEvents,
  fetchCaseDetail,
  fetchCases,
  fetchCurrentUser,
  fetchDelayReport,
  fetchHospitals,
  fetchRuleSets,
  fetchUsers,
  getAuthToken,
  getDocumentUrl,
  login,
  rerunChecks,
  retryDocumentExtraction,
  setAuthToken,
  updateCase,
  updateChecklistItem,
  updateExtractedField,
  updateInsurerQuery,
  updateSubmission,
  uploadDocument,
} from "./api/client";
import { AdminPanel } from "./components/AdminPanel";
import { CaseDetailView } from "./components/CaseDetailView";
import { CreateCaseModal } from "./components/CreateCaseModal";
import { InsightsPanel } from "./components/InsightsPanel";
import { LoginView } from "./components/LoginView";
import { StatusBoard } from "./components/StatusBoard";
import type {
  AuditEvent,
  CaseDetail,
  CaseSummary,
  CreateCasePayload,
  DelayReport,
  Hospital,
  RuleSet,
  User,
} from "./types/tracker";

type TabKey = "cases" | "insights" | "admin";

export function App() {
  const [currentUser, setCurrentUser] = useState<User | null>(null);
  const [authChecking, setAuthChecking] = useState<boolean>(Boolean(getAuthToken()));
  const [activeTab, setActiveTab] = useState<TabKey>("cases");

  const [users, setUsers] = useState<User[]>([]);
  const [cases, setCases] = useState<CaseSummary[]>([]);
  const [selectedCaseId, setSelectedCaseId] = useState<string | null>(null);
  const [selectedCase, setSelectedCase] = useState<CaseDetail | null>(null);

  const [delayReport, setDelayReport] = useState<DelayReport | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [ruleSets, setRuleSets] = useState<RuleSet[]>([]);
  const [hospitals, setHospitals] = useState<Hospital[]>([]);

  const [statusFilter, setStatusFilter] = useState<string>("");
  const [ownerFilter, setOwnerFilter] = useState<string>("");
  const [missingOnly, setMissingOnly] = useState<boolean>(false);

  const [showCreateModal, setShowCreateModal] = useState<boolean>(false);
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const canDraft =
    currentUser !== null &&
    (currentUser.role === "desk_executive" ||
      currentUser.role === "supervisor" ||
      currentUser.role === "admin");
  const canViewReports =
    currentUser !== null &&
    (currentUser.role === "supervisor" || currentUser.role === "admin");
  const isAdmin = currentUser?.role === "admin";

  // Restore session on reload
  useEffect(() => {
    if (!getAuthToken()) {
      setAuthChecking(false);
      return;
    }
    let active = true;
    void fetchCurrentUser()
      .then((user) => {
        if (active) setCurrentUser(user);
      })
      .catch(() => {
        setAuthToken(null);
        if (active) setCurrentUser(null);
      })
      .finally(() => {
        if (active) setAuthChecking(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const loadBoard = useCallback(async () => {
    if (!currentUser) return;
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
  }, [currentUser, statusFilter, ownerFilter, missingOnly]);

  const loadDetail = useCallback(
    async (caseId: string | null) => {
      if (!currentUser || !caseId) {
        setSelectedCase(null);
        return;
      }
      const detail = await fetchCaseDetail(caseId);
      setSelectedCase(detail);
    },
    [currentUser]
  );

  const loadReports = useCallback(async () => {
    if (!canViewReports) return;
    const report = await fetchDelayReport();
    setDelayReport(report);
  }, [canViewReports]);

  const loadAdminData = useCallback(async () => {
    if (!canViewReports) return;
    const [events, rules] = await Promise.all([fetchAuditEvents(), fetchRuleSets()]);
    setAuditEvents(events);
    setRuleSets(rules);
    if (isAdmin) {
      setHospitals(await fetchHospitals());
    }
  }, [canViewReports, isAdmin]);

  useEffect(() => {
    if (!currentUser) return;
    void fetchUsers()
      .then(setUsers)
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Failed to load users");
      });
  }, [currentUser]);

  useEffect(() => {
    if (!currentUser) return;
    void loadBoard().catch((err: unknown) => {
      setError(err instanceof Error ? err.message : "Failed to load cases");
    });
  }, [currentUser, loadBoard]);

  useEffect(() => {
    if (!currentUser) return;
    void loadDetail(selectedCaseId).catch((err: unknown) => {
      setError(err instanceof Error ? err.message : "Failed to load case detail");
    });
  }, [currentUser, selectedCaseId, loadDetail]);

  useEffect(() => {
    if (activeTab === "insights") {
      void loadReports().catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Failed to load insights");
      });
    } else if (activeTab === "admin") {
      void loadAdminData().catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Failed to load admin data");
      });
    }
  }, [activeTab, loadReports, loadAdminData]);

  // Poll every 3s while extraction jobs are active, else 30s for live timers
  const hasActiveExtraction =
    selectedCase?.documents.some(
      (d) => d.extraction_status === "pending" || d.extraction_status === "processing"
    ) ?? false;

  useEffect(() => {
    if (!currentUser || activeTab !== "cases") return;
    const intervalMs = hasActiveExtraction ? 3000 : 30000;
    const timer = window.setInterval(() => {
      void loadBoard();
      if (selectedCaseId) {
        void loadDetail(selectedCaseId);
      }
    }, intervalMs);
    return () => window.clearInterval(timer);
  }, [currentUser, activeTab, loadBoard, loadDetail, selectedCaseId, hasActiveExtraction]);

  async function refreshAll(targetCaseId: string | null) {
    await loadBoard();
    await loadDetail(targetCaseId);
  }

  async function handleLogin(email: string, password: string) {
    setBusy(true);
    setError(null);
    try {
      const session = await login(email, password);
      setAuthToken(session.access_token);
      setCurrentUser(session.user);
      setActiveTab("cases");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  }

  function handleLogout() {
    setAuthToken(null);
    setCurrentUser(null);
    setCases([]);
    setSelectedCaseId(null);
    setSelectedCase(null);
    setDelayReport(null);
    setAuditEvents([]);
    setRuleSets([]);
    setHospitals([]);
    setError(null);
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
    if (!selectedCase || !currentUser) return;
    setBusy(true);
    setError(null);
    try {
      await updateCase(selectedCase.id, { ...payload, actor_id: currentUser.id });
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update case");
    } finally {
      setBusy(false);
    }
  }

  async function handleUploadDocument(docType: string, file: File) {
    if (!selectedCase || !currentUser) return;
    setBusy(true);
    setError(null);
    try {
      await uploadDocument(selectedCase.id, docType, currentUser.id, file);
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload document");
    } finally {
      setBusy(false);
    }
  }

  async function handleOpenDocument(docId: string, pageNumber?: number) {
    if (!selectedCase) return;
    setError(null);
    try {
      const { url } = await getDocumentUrl(selectedCase.id, docId);
      const targetUrl = pageNumber && pageNumber > 0 ? `${url}#page=${pageNumber}` : url;
      window.open(targetUrl, "_blank", "noopener,noreferrer");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to get document link");
    }
  }

  async function handleRetryExtraction(docId: string) {
    if (!selectedCase) return;
    setBusy(true);
    setError(null);
    try {
      await retryDocumentExtraction(selectedCase.id, docId);
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to queue re-extraction");
    } finally {
      setBusy(false);
    }
  }

  async function handleUpdateExtractedField(fieldId: string, value: string, note: string) {
    if (!selectedCase || !currentUser) return;
    setBusy(true);
    setError(null);
    try {
      await updateExtractedField(selectedCase.id, fieldId, {
        value,
        actor_id: currentUser.id,
        note,
      });
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update extracted field");
    } finally {
      setBusy(false);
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
    if (!selectedCase || !currentUser) return;
    setBusy(true);
    setError(null);
    try {
      await updateChecklistItem(selectedCase.id, itemId, nextStatus, currentUser.id);
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update checklist item");
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateDraft(submissionType: "preauth_request" | "discharge_request") {
    if (!selectedCase) return;
    setBusy(true);
    setError(null);
    try {
      await createSubmissionDraft(selectedCase.id, submissionType);
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create draft");
    } finally {
      setBusy(false);
    }
  }

  async function handleUpdateSubmission(
    submissionId: string,
    payload: { draft_text?: string; approve?: boolean; mark_sent?: boolean }
  ) {
    if (!selectedCase) return;
    setBusy(true);
    setError(null);
    try {
      await updateSubmission(selectedCase.id, submissionId, payload);
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update submission");
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateQuery(queryText: string) {
    if (!selectedCase) return;
    setBusy(true);
    setError(null);
    try {
      await createInsurerQuery(selectedCase.id, queryText);
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to log insurer query");
    } finally {
      setBusy(false);
    }
  }

  async function handleDraftQueryReply(queryId: string) {
    if (!selectedCase) return;
    setBusy(true);
    setError(null);
    try {
      await draftQueryReply(selectedCase.id, queryId);
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to draft reply");
    } finally {
      setBusy(false);
    }
  }

  async function handleUpdateQuery(
    queryId: string,
    payload: { draft_reply?: string; approve?: boolean; mark_sent?: boolean }
  ) {
    if (!selectedCase) return;
    setBusy(true);
    setError(null);
    try {
      await updateInsurerQuery(selectedCase.id, queryId, payload);
      await refreshAll(selectedCase.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update query reply");
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateRuleVersion(
    version: string,
    insurerName: string,
    connectorKey: string
  ) {
    setBusy(true);
    setError(null);
    try {
      const baseRules = ruleSets[0]?.rules_json ?? {};
      await createRuleSet({
        insurer_name: insurerName,
        procedure_code: "SYN-CAT-01",
        procedure_name: "Cataract Surgery (Phaco + IOL)",
        version,
        connector_key: connectorKey,
        is_synthetic: true,
        rules_json: baseRules,
      });
      await loadAdminData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create rule version");
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateHospital(payload: {
    name: string;
    code: string;
    admin_name: string;
    admin_email: string;
    admin_password: string;
    insurer_name: string;
    connector_key: string;
  }) {
    setBusy(true);
    setError(null);
    try {
      await createHospital(payload);
      await loadAdminData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to onboard hospital");
    } finally {
      setBusy(false);
    }
  }

  if (authChecking) {
    return <div className="empty-state">Checking session...</div>;
  }

  if (!currentUser) {
    return <LoginView busy={busy} error={error} onLogin={handleLogin} />;
  }

  return (
    <div className="app-shell">
      <div className="synthetic-banner">
        SYNTHETIC DATA ONLY — DEMO ENVIRONMENT · Not affiliated with any hospital or insurer.
      </div>

      <header className="topbar">
        <div>
          <h1>DischargeReady</h1>
          <p className="muted">
            Cashless Pre-Authorisation &amp; Discharge Assistant (Milestones 1–6)
          </p>
        </div>

        <nav className="tab-nav">
          <button
            type="button"
            className={`tab-btn ${activeTab === "cases" ? "active" : ""}`}
            onClick={() => setActiveTab("cases")}
          >
            Cases
          </button>
          {canViewReports && (
            <button
              type="button"
              className={`tab-btn ${activeTab === "insights" ? "active" : ""}`}
              onClick={() => setActiveTab("insights")}
            >
              Insights
            </button>
          )}
          {canViewReports && (
            <button
              type="button"
              className={`tab-btn ${activeTab === "admin" ? "active" : ""}`}
              onClick={() => setActiveTab("admin")}
            >
              Audit &amp; Admin
            </button>
          )}
        </nav>

        <div className="topbar-actions">
          <div className="user-pill">
            <strong>{currentUser.name}</strong>
            <span className="subtext"> · {currentUser.role}</span>
          </div>
          {canDraft && activeTab === "cases" && (
            <button
              type="button"
              className="btn-primary"
              onClick={() => setShowCreateModal(true)}
            >
              + New Synthetic Case
            </button>
          )}
          <button type="button" className="btn-secondary" onClick={handleLogout}>
            Sign Out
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
        {activeTab === "cases" && (
          <>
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
                activeActorId={currentUser.id}
                canDraft={canDraft}
                busy={busy}
                onUpdateCase={handleUpdateCase}
                onUploadDocument={handleUploadDocument}
                onOpenDocument={handleOpenDocument}
                onRetryExtraction={handleRetryExtraction}
                onRerunChecks={handleRerunChecks}
                onUpdateExtractedField={handleUpdateExtractedField}
                onToggleChecklistItem={handleToggleChecklistItem}
                onCreateDraft={handleCreateDraft}
                onUpdateSubmission={handleUpdateSubmission}
                onCreateQuery={handleCreateQuery}
                onDraftQueryReply={handleDraftQueryReply}
                onUpdateQuery={handleUpdateQuery}
              />
            )}
          </>
        )}

        {activeTab === "insights" && canViewReports && (
          <InsightsPanel report={delayReport} onRefresh={loadReports} />
        )}

        {activeTab === "admin" && canViewReports && (
          <AdminPanel
            isAdmin={isAdmin}
            auditEvents={auditEvents}
            ruleSets={ruleSets}
            hospitals={hospitals}
            busy={busy}
            onRefresh={loadAdminData}
            onCreateRuleVersion={handleCreateRuleVersion}
            onCreateHospital={handleCreateHospital}
          />
        )}
      </main>

      {showCreateModal && (
        <CreateCaseModal
          users={users}
          activeActorId={currentUser.id}
          busy={busy}
          onClose={() => setShowCreateModal(false)}
          onCreate={handleCreateCase}
        />
      )}
    </div>
  );
}
