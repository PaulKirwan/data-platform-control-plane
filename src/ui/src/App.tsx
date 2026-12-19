import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApiClient } from "./api/client";
import { createOidcClient } from "./auth/oidc";
import { AccessView } from "./components/AccessView";
import { CatalogTrustCard } from "./components/CatalogTrustCard";
import { DeploymentPreview } from "./components/DeploymentPreview";
import { TaskInbox } from "./components/TaskInbox";
import { ThemeSwitcher } from "./components/ThemeSwitcher";
import { WorkspaceCanvas } from "./components/WorkspaceCanvas";
import { loadConfig } from "./config";
import { hasPermission, PERMISSIONS } from "./model/permissions";
import type {
  AssetDefinition,
  AssetLink,
  AuditEvent,
  DeploymentPlan,
  DeploymentRecord,
  PermissionSummary,
  ProductTrustCard,
  ProjectSummary,
  ServicePrincipal,
  WorkflowTask,
  WorkspaceSummary,
} from "./types";

type Tab = "canvas" | "catalog" | "deployments" | "tasks" | "access";

const TABS: { id: Tab; label: string }[] = [
  { id: "canvas", label: "Workspace canvas" },
  { id: "catalog", label: "Product catalog" },
  { id: "deployments", label: "Deployments" },
  { id: "tasks", label: "Task inbox" },
  { id: "access", label: "Access and principals" },
];

function errorMessage(cause: unknown): string {
  if (cause instanceof ApiError) {
    return cause.message;
  }
  if (cause instanceof Error) {
    return cause.message;
  }
  return "Request failed";
}

export default function App() {
  const config = useMemo(() => loadConfig(), []);
  const oidc = useMemo(() => createOidcClient(config.oidc), [config]);
  const [sessionToken, setSessionToken] = useState<string | null>(() => oidc.getAccessToken());
  const [authError, setAuthError] = useState<string | null>(null);
  const callbackHandled = useRef(false);

  useEffect(() => {
    const url = new URL(window.location.href);
    if (callbackHandled.current) {
      return;
    }
    if (url.pathname === "/callback" || url.searchParams.has("code")) {
      callbackHandled.current = true;
      oidc
        .completeLogin(window.location.href)
        .then((session) => {
          setAuthError(null);
          setSessionToken(session.accessToken);
          window.history.replaceState({}, "", "/");
        })
        .catch((cause) => {
          setAuthError(errorMessage(cause));
        });
    }
  }, [oidc]);

  const [tab, setTab] = useState<Tab>("canvas");
  const [summary, setSummary] = useState<PermissionSummary | null>(null);
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState("");
  const [workspaces, setWorkspaces] = useState<WorkspaceSummary[]>([]);
  const [selectedWorkspaceId, setSelectedWorkspaceId] = useState("");
  const [servicePrincipals, setServicePrincipals] = useState<ServicePrincipal[]>([]);
  const [assets, setAssets] = useState<AssetDefinition[]>([]);
  const [cards, setCards] = useState<ProductTrustCard[]>([]);
  const [deployments, setDeployments] = useState<DeploymentRecord[]>([]);
  const [selectedDeploymentId, setSelectedDeploymentId] = useState("");
  const [plan, setPlan] = useState<DeploymentPlan | null>(null);
  const [tasks, setTasks] = useState<WorkflowTask[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [authSummaryError, setAuthSummaryError] = useState<string | null>(null);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [catalogError, setCatalogError] = useState<string | null>(null);
  const [deploymentError, setDeploymentError] = useState<string | null>(null);
  const [taskError, setTaskError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [projectName, setProjectName] = useState("");
  const [projectOwner, setProjectOwner] = useState("platform-team");
  const [projectProfile, setProjectProfile] = useState("viewer");
  const [workspaceName, setWorkspaceName] = useState("");
  const [environment, setEnvironment] = useState("production");
  const [principalName, setPrincipalName] = useState("");
  const [principalPurpose, setPrincipalPurpose] = useState<ServicePrincipal["purpose"]>("deploy");
  const [principalProfile, setPrincipalProfile] = useState("deployer");
  const [defaultPrincipal, setDefaultPrincipal] = useState("");
  const [pendingDraft, setPendingDraft] = useState<AssetDefinition | null>(null);
  const [rationale, setRationale] = useState("Initial rollout");
  const [confirmDelete, setConfirmDelete] = useState(false);

  const permissions = summary?.permissions ?? [];
  const canWrite = hasPermission(permissions, PERMISSIONS.writeAsset);
  const canPlan = hasPermission(permissions, PERMISSIONS.planDeployment);
  const canApply = hasPermission(permissions, PERMISSIONS.applyDeployment);
  const canApprove = hasPermission(permissions, PERMISSIONS.approveDeployment);
  const selectedProject = projects.find((project) => project.id === selectedProjectId) ?? null;
  const selectedDeployment = deployments.find((item) => item.id === selectedDeploymentId) ?? null;

  const api = useMemo(
    () =>
      createApiClient({
        baseUrl: config.apiBaseUrl,
        getAccessToken: () => oidc.getAccessToken(),
      }),
    [config.apiBaseUrl, oidc],
  );

  const loadCatalog = useCallback(async () => {
    setCatalogError(null);
    try {
      setCards(await api.listCatalogAssets());
    } catch (cause) {
      setCatalogError(errorMessage(cause));
    }
  }, [api]);

  const refreshProjects = useCallback(
    async (selectId?: string) => {
      try {
        const list = await api.listProjects();
        setProjects(list);
        setSelectedProjectId((current) => {
          if (selectId) {
            return selectId;
          }
          if (current && list.some((project) => project.id === current)) {
            return current;
          }
          return list[0]?.id ?? "";
        });
      } catch (cause) {
        setActionError(errorMessage(cause));
      }
    },
    [api],
  );

  const refreshWorkspaces = useCallback(
    async (projectId: string, selectId?: string) => {
      if (!projectId) {
        setWorkspaces([]);
        setServicePrincipals([]);
        return;
      }
      try {
        const [workspaceList, principals] = await Promise.all([
          api.listWorkspaces(projectId),
          api.listServicePrincipals(projectId),
        ]);
        setWorkspaces(workspaceList);
        setServicePrincipals(principals);
        setDefaultPrincipal((current) => {
          if (current && principals.some((item) => item.name === current)) {
            return current;
          }
          return principals[0]?.name ?? "";
        });
        setSelectedWorkspaceId((current) => {
          if (selectId) {
            return selectId;
          }
          if (current && workspaceList.some((ws) => ws.id === current)) {
            return current;
          }
          return workspaceList[0]?.id ?? "";
        });
      } catch (cause) {
        setWorkspaceError(errorMessage(cause));
      }
    },
    [api],
  );

  const refreshAssets = useCallback(
    async (workspaceId: string) => {
      if (!workspaceId) {
        setAssets([]);
        return;
      }
      try {
        setWorkspaceError(null);
        setAssets(await api.listAssets(workspaceId));
      } catch (cause) {
        setWorkspaceError(errorMessage(cause));
      }
    },
    [api],
  );

  const refreshDeployments = useCallback(
    async (workspaceId: string, selectId?: string, quiet = false) => {
      if (!workspaceId) {
        setDeployments([]);
        return [] as DeploymentRecord[];
      }
      if (!quiet) {
        setDeploymentError(null);
      }
      try {
        const list = await api.listWorkspaceDeployments(workspaceId);
        setDeployments(list);
        setSelectedDeploymentId((current) => {
          if (selectId) {
            return selectId;
          }
          if (current && list.some((item) => item.id === current)) {
            return current;
          }
          return list[0]?.id ?? "";
        });
        return list;
      } catch (cause) {
        if (!quiet) {
          setDeploymentError(errorMessage(cause));
        }
        return [] as DeploymentRecord[];
      }
    },
    [api],
  );

  const refreshTasks = useCallback(async () => {
    if (!canApprove) {
      setTasks([]);
      return;
    }
    setTaskError(null);
    try {
      setTasks(await api.listWorkflowTasks());
    } catch (cause) {
      setTaskError(errorMessage(cause));
    }
  }, [api, canApprove]);

  useEffect(() => {
    if (!sessionToken) {
      return;
    }
    let active = true;
    async function load() {
      setLoading(true);
      setAuthSummaryError(null);
      try {
        const me = await api.getPermissions();
        if (!active) {
          return;
        }
        setSummary(me);
        const list = await api.listProjects();
        if (!active) {
          return;
        }
        setProjects(list);
        setSelectedProjectId((current) => {
          if (current && list.some((project) => project.id === current)) {
            return current;
          }
          return list[0]?.id ?? "";
        });
      } catch (cause) {
        if (active) {
          setAuthSummaryError(errorMessage(cause));
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    }
    void load();
    void loadCatalog();
    return () => {
      active = false;
    };
  }, [api, loadCatalog, sessionToken]);

  useEffect(() => {
    void refreshWorkspaces(selectedProjectId);
    setConfirmDelete(false);
  }, [refreshWorkspaces, selectedProjectId]);

  useEffect(() => {
    void refreshAssets(selectedWorkspaceId);
    void refreshDeployments(selectedWorkspaceId);
    setPendingDraft(null);
  }, [refreshAssets, refreshDeployments, selectedWorkspaceId]);

  useEffect(() => {
    if (!selectedDeploymentId) {
      setPlan(null);
      return;
    }
    let active = true;
    async function loadPlan() {
      try {
        const loaded = await api.getDeploymentPlan(selectedDeploymentId);
        if (active) {
          setPlan(loaded);
        }
      } catch (cause) {
        if (active) {
          if (cause instanceof ApiError && cause.status === 404) {
            setPlan(null);
          } else {
            setDeploymentError(errorMessage(cause));
          }
        }
      }
    }
    void loadPlan();
    return () => {
      active = false;
    };
  }, [api, selectedDeploymentId, selectedDeployment?.status]);

  useEffect(() => {
    if (tab === "tasks") {
      void refreshTasks();
    }
    if (tab === "access" && canApprove) {
      api
        .listAuditEvents(25)
        .then((payload) => setAuditEvents(payload.events))
        .catch(() => setAuditEvents([]));
    }
  }, [api, canApprove, refreshTasks, tab]);

  useEffect(() => {
    if (!sessionToken || !selectedWorkspaceId) {
      return;
    }
    const active = deployments.some((item) =>
      ["queued", "planning", "awaiting_approval", "applying"].includes(item.status),
    );
    if (!active) {
      return;
    }
    const timer = window.setInterval(() => {
      void refreshDeployments(selectedWorkspaceId, undefined, true);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [deployments, refreshDeployments, selectedWorkspaceId, sessionToken]);

  async function handleLogin() {
    setAuthError(null);
    try {
      const url = await oidc.beginLogin();
      window.location.assign(url);
    } catch (cause) {
      setAuthError(errorMessage(cause));
    }
  }

  function handleLogout() {
    oidc.logout();
    setSessionToken(null);
    setSummary(null);
    setProjects([]);
    setSelectedProjectId("");
    setWorkspaces([]);
    setSelectedWorkspaceId("");
  }

  async function runAction(action: () => Promise<void>, success?: string) {
    setActionError(null);
    setNotice(null);
    setLoading(true);
    try {
      await action();
      if (success) {
        setNotice(success);
      }
    } catch (cause) {
      setActionError(errorMessage(cause));
    } finally {
      setLoading(false);
    }
  }

  async function handleCreateProject(event: React.FormEvent) {
    event.preventDefault();
    await runAction(async () => {
      const created = await api.createProject({
        name: projectName.trim(),
        owner: projectOwner.trim(),
        projectProfile,
      });
      setProjectName("");
      await refreshProjects(created.id);
      await loadCatalog();
    }, "Project created.");
  }

  async function handleCreateWorkspace(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedProjectId) {
      return;
    }
    await runAction(async () => {
      const created = await api.createWorkspace(selectedProjectId, {
        name: workspaceName.trim(),
        environment: environment.trim(),
        logicalIsolation: true,
      });
      setWorkspaceName("");
      await refreshWorkspaces(selectedProjectId, created.id);
    }, "Workspace created.");
  }

  async function handleCreatePrincipal(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedProjectId) {
      return;
    }
    await runAction(async () => {
      const created = await api.createServicePrincipal(selectedProjectId, {
        name: principalName.trim(),
        purpose: principalPurpose,
        projectProfile: principalProfile,
      });
      setPrincipalName("");
      await refreshWorkspaces(selectedProjectId);
      setDefaultPrincipal(created.name);
    }, "Service principal registered.");
  }

  async function handleDeleteProject() {
    if (!selectedProjectId) {
      return;
    }
    const projectId = selectedProjectId;
    await runAction(async () => {
      await api.deleteProject(projectId);
      setConfirmDelete(false);
      setSelectedProjectId("");
      setSelectedWorkspaceId("");
      setPendingDraft(null);
      await refreshProjects();
      await loadCatalog();
    }, "Project and its metadata were deleted.");
  }

  async function handleCreateAsset(draft: AssetDefinition) {
    if (!selectedWorkspaceId) {
      setActionError("Select a workspace before adding an asset.");
      return;
    }
    setPendingDraft({
      ...draft,
      servicePrincipal: defaultPrincipal || draft.servicePrincipal,
    });
  }

  async function handleSaveAsset(event: React.FormEvent) {
    event.preventDefault();
    if (!pendingDraft || !selectedWorkspaceId) {
      return;
    }
    await runAction(async () => {
      const created = await api.createAsset(selectedWorkspaceId, pendingDraft);
      setPendingDraft(null);
      await refreshAssets(selectedWorkspaceId);
      await loadCatalog();
      setNotice(`Asset ${created.id} created.`);
    });
  }

  async function handleCreateLink(ownerAssetId: string, link: AssetLink) {
    const owner = assets.find((asset) => asset.id === ownerAssetId);
    if (!owner) {
      setActionError("Cannot create link: target asset is not loaded.");
      return;
    }
    await runAction(async () => {
      await api.updateAsset(
        owner.id,
        { ...owner, links: [...(owner.links ?? []), link] },
        owner.version ?? 1,
      );
      await refreshAssets(selectedWorkspaceId);
    }, "Link added to workspace graph.");
  }

  async function handleTrustObservation(assetId: string) {
    await runAction(async () => {
      const now = new Date().toISOString();
      await api.recordTrustSnapshot({
        assetId,
        observedAt: now,
        lastSuccessfulRun: now,
        sourceSystem: "control-plane-ui-preflight",
        qualityStatus: "passing",
        healthStatus: "healthy",
        runtimeUpstream: [],
      });
      await loadCatalog();
    }, `Trust observation recorded for ${assetId}.`);
  }

  async function handleDeploymentRequest(action: "plan" | "apply" | "rollback") {
    if (!selectedWorkspaceId) {
      setActionError("Select a workspace before requesting a deployment.");
      return;
    }
    await runAction(async () => {
      const created = await api.requestDeployment(selectedWorkspaceId, {
        action,
        rationale: rationale.trim() || `${action} requested from UI`,
      });
      await refreshDeployments(selectedWorkspaceId, created.id);
    }, `${action} request submitted.`);
  }

  async function handleTaskDecision(
    taskId: string,
    decision: "approve" | "reject",
    decisionRationale: string,
  ) {
    await api.completeWorkflowTask(taskId, {
      decision,
      rationale: decisionRationale,
    });
    await refreshTasks();
    if (selectedWorkspaceId) {
      await refreshDeployments(selectedWorkspaceId, selectedDeploymentId, true);
    }
  }

  if (!sessionToken) {
    return (
      <main className="cp-login">
        <section className="cp-login-card" aria-labelledby="login-heading">
          <h1 id="login-heading">Alembic Control Plane</h1>
          <p>
            Sign in with your OIDC identity to author governed data products, request approvals and
            deploy to the data platform. Browser sessions never hold product service-principal
            credentials.
          </p>
          {authError ? (
            <p role="alert" className="cp-alert">
              {authError}
            </p>
          ) : null}
          <button type="button" className="cp-button cp-button-primary" onClick={() => void handleLogin()}>
            Sign in with OIDC
          </button>
          <p className="cp-muted">
            Local reference users are provisioned in the platform Dex provider; use the configured
            OIDC issuer <code>{config.oidc.issuer}</code>.
          </p>
          <ThemeSwitcher />
        </section>
      </main>
    );
  }

  const canViewAudit = hasPermission(permissions, "audit.read");

  return (
    <div className="cp-app">
      <header className="cp-topbar">
        <div>
          <h1>Alembic Control Plane</h1>
          <p className="cp-muted">
            {summary ? (
              <>
                {summary.principal.display_name} ({summary.principal.kind}) ·{" "}
                {summary.principal.groups.join(", ") || "no groups"}
              </>
            ) : (
              "Loading identity…"
            )}
          </p>
        </div>
        <div className="cp-actions">
          <ThemeSwitcher />
          <button type="button" className="cp-button" onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </header>

      <nav className="cp-tabs" aria-label="Control plane sections">
        {TABS.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`cp-tab${tab === item.id ? " is-active" : ""}`}
            aria-pressed={tab === item.id}
            onClick={() => setTab(item.id)}
          >
            {item.label}
          </button>
        ))}
      </nav>

      {authSummaryError ? (
        <p role="alert" className="cp-alert">
          {authSummaryError}
        </p>
      ) : null}
      {actionError ? (
        <p role="alert" className="cp-alert">
          {actionError}
        </p>
      ) : null}
      {notice ? (
        <p role="status" className="cp-notice">
          {notice}
        </p>
      ) : null}

      <section className="cp-panel cp-selector-panel" aria-label="Project and workspace selection">
        <div className="cp-form-grid">
          <label className="cp-field">
            <span>Project</span>
            <select
              value={selectedProjectId}
              onChange={(event) => {
                setSelectedProjectId(event.target.value);
                setSelectedWorkspaceId("");
              }}
            >
              <option value="">Select a project</option>
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name} ({project.owner})
                </option>
              ))}
            </select>
          </label>
          <label className="cp-field">
            <span>Workspace</span>
            <select
              value={selectedWorkspaceId}
              onChange={(event) => setSelectedWorkspaceId(event.target.value)}
            >
              <option value="">Select a workspace</option>
              {workspaces.map((workspace) => (
                <option key={workspace.id} value={workspace.id}>
                  {workspace.name} · {workspace.environment}
                </option>
              ))}
            </select>
          </label>
          <label className="cp-field">
            <span>Default asset service principal</span>
            <select
              value={defaultPrincipal}
              onChange={(event) => setDefaultPrincipal(event.target.value)}
            >
              <option value="">Select a service principal</option>
              {servicePrincipals.map((principal) => (
                <option key={principal.name} value={principal.name}>
                  {principal.name} ({principal.purpose})
                </option>
              ))}
            </select>
          </label>
        </div>

        {canWrite ? (
          <div className="cp-create-grid">
            <form className="cp-inline-form" onSubmit={(event) => void handleCreateProject(event)}>
              <h3>New project</h3>
              <input
                aria-label="New project name"
                placeholder="retail-orders"
                value={projectName}
                onChange={(event) => setProjectName(event.target.value)}
                required
              />
              <input
                aria-label="New project owner"
                placeholder="owner team"
                value={projectOwner}
                onChange={(event) => setProjectOwner(event.target.value)}
                required
              />
              <select
                aria-label="New project profile"
                value={projectProfile}
                onChange={(event) => setProjectProfile(event.target.value)}
              >
                {["viewer", "builder", "deployer", "approver", "platform-admin"].map((profile) => (
                  <option key={profile} value={profile}>
                    {profile}
                  </option>
                ))}
              </select>
              <button type="submit" className="cp-button cp-button-primary" disabled={loading}>
                Create project
              </button>
            </form>

            <form className="cp-inline-form" onSubmit={(event) => void handleCreateWorkspace(event)}>
              <h3>New workspace</h3>
              <input
                aria-label="New workspace name"
                placeholder="production"
                value={workspaceName}
                onChange={(event) => setWorkspaceName(event.target.value)}
                disabled={!selectedProjectId}
                required
              />
              <input
                aria-label="New workspace environment"
                placeholder="production"
                value={environment}
                onChange={(event) => setEnvironment(event.target.value)}
                disabled={!selectedProjectId}
                required
              />
              <button type="submit" className="cp-button" disabled={!selectedProjectId || loading}>
                Create workspace
              </button>
            </form>
          </div>
        ) : (
          <p className="cp-muted">Read-only profile: project/workspace authoring is hidden.</p>
        )}
      </section>

      {tab === "canvas" ? (
        <>
          {workspaceError ? (
            <p role="alert" className="cp-alert">
              {workspaceError}
            </p>
          ) : null}
          {!selectedWorkspaceId ? (
            <section className="cp-panel">
              <p className="cp-empty">Create or select a project and workspace to start authoring assets.</p>
            </section>
          ) : (
            <>
              <WorkspaceCanvas
                workspaceId={selectedWorkspaceId}
                assets={assets}
                permissions={permissions}
                loading={loading}
                error={workspaceError}
                onAssetCreate={(draft) => void handleCreateAsset(draft)}
                onLinkCreate={(ownerAssetId, link) => void handleCreateLink(ownerAssetId, link)}
              />
              {pendingDraft ? (
                <section className="cp-panel" aria-labelledby="asset-editor-heading">
                  <h2 id="asset-editor-heading">New {pendingDraft.kind} asset</h2>
                  <form className="cp-form-grid" onSubmit={(event) => void handleSaveAsset(event)}>
                    <label className="cp-field">
                      <span>Asset id</span>
                      <input
                        value={pendingDraft.id}
                        onChange={(event) =>
                          setPendingDraft({ ...pendingDraft, id: event.target.value })
                        }
                        required
                      />
                    </label>
                    <label className="cp-field">
                      <span>Name</span>
                      <input
                        value={pendingDraft.name}
                        onChange={(event) =>
                          setPendingDraft({ ...pendingDraft, name: event.target.value })
                        }
                        required
                      />
                    </label>
                    <label className="cp-field">
                      <span>Owner</span>
                      <input
                        value={pendingDraft.owner}
                        onChange={(event) =>
                          setPendingDraft({ ...pendingDraft, owner: event.target.value })
                        }
                        required
                      />
                    </label>
                    <label className="cp-field">
                      <span>Service principal</span>
                      <select
                        value={pendingDraft.servicePrincipal}
                        onChange={(event) =>
                          setPendingDraft({
                            ...pendingDraft,
                            servicePrincipal: event.target.value,
                          })
                        }
                        required
                      >
                        <option value="">Select a service principal</option>
                        {servicePrincipals.map((principal) => (
                          <option key={principal.name} value={principal.name}>
                            {principal.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="cp-field">
                      <span>Catalog</span>
                      <input
                        value={String(pendingDraft.configuration.catalog ?? "unity")}
                        onChange={(event) =>
                          setPendingDraft({
                            ...pendingDraft,
                            configuration: {
                              ...pendingDraft.configuration,
                              catalog: event.target.value,
                            },
                          })
                        }
                      />
                    </label>
                    <label className="cp-field">
                      <span>Schema</span>
                      <input
                        value={String(pendingDraft.configuration.schema ?? "draft")}
                        onChange={(event) =>
                          setPendingDraft({
                            ...pendingDraft,
                            configuration: {
                              ...pendingDraft.configuration,
                              schema: event.target.value,
                            },
                          })
                        }
                      />
                    </label>
                    <label className="cp-field">
                      <span>Table</span>
                      <input
                        value={String(pendingDraft.configuration.table ?? "draft")}
                        onChange={(event) =>
                          setPendingDraft({
                            ...pendingDraft,
                            configuration: {
                              ...pendingDraft.configuration,
                              table: event.target.value,
                            },
                          })
                        }
                      />
                    </label>
                    <div className="cp-actions">
                      <button type="submit" className="cp-button cp-button-primary" disabled={loading}>
                        Save asset
                      </button>
                      <button
                        type="button"
                        className="cp-button"
                        onClick={() => setPendingDraft(null)}
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                </section>
              ) : null}
            </>
          )}
        </>
      ) : null}

      {tab === "catalog" ? (
        <CatalogTrustCard
          cards={cards}
          error={catalogError}
          onRetry={() => void loadCatalog()}
        />
      ) : null}

      {tab === "deployments" ? (
        <>
          {!selectedWorkspaceId ? (
            <section className="cp-panel">
              <p className="cp-empty">Select a workspace to plan, apply, verify or roll back deployments.</p>
            </section>
          ) : (
            <>
              <section className="cp-panel" aria-labelledby="trust-observation-heading">
                <h2 id="trust-observation-heading">Product trust observations</h2>
                <p className="cp-muted">
                  Record a timestamped platform observation before planning so deploy gates can
                  evaluate freshness, quality and health explicitly.
                </p>
                {assets.length === 0 ? (
                  <p className="cp-muted">No assets in the selected workspace.</p>
                ) : (
                  <ul className="cp-list">
                    {assets.map((asset) => (
                      <li key={asset.id} className="cp-row">
                        <span>
                          <code>{asset.id}</code> · {asset.name}
                        </span>
                        <button
                          type="button"
                          className="cp-button"
                          disabled={loading || !hasPermission(permissions, "trust.read")}
                          onClick={() => void handleTrustObservation(asset.id)}
                        >
                          Record healthy test observation
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="cp-panel" aria-labelledby="deployment-list-heading">
                <header className="cp-panel-header">
                  <div>
                    <h2 id="deployment-list-heading">Deployment history</h2>
                    <p className="cp-muted">Latest deployments for workspace {selectedWorkspaceId}.</p>
                  </div>
                  <div className="cp-actions">
                    <button
                      type="button"
                      className="cp-button"
                      onClick={() => void refreshDeployments(selectedWorkspaceId)}
                    >
                      Refresh
                    </button>
                  </div>
                </header>
                {deploymentError ? (
                  <p role="alert" className="cp-alert">
                    {deploymentError}
                  </p>
                ) : null}
                <label className="cp-field">
                  <span>Deployment rationale</span>
                  <input
                    value={rationale}
                    onChange={(event) => setRationale(event.target.value)}
                    placeholder="Reason for plan/apply/rollback"
                  />
                </label>
                {deployments.length === 0 ? (
                  <p className="cp-muted">No deployments for this workspace yet.</p>
                ) : (
                  <ul className="cp-list">
                    {deployments.map((item) => (
                      <li key={item.id}>
                        <button
                          type="button"
                          className={`cp-deployment-item${item.id === selectedDeploymentId ? " is-selected" : ""}`}
                          aria-pressed={item.id === selectedDeploymentId}
                          onClick={() => setSelectedDeploymentId(item.id)}
                        >
                          <code>{item.id}</code> · {item.action} · {item.status}
                          {item.planHash ? ` · ${item.planHash.slice(0, 12)}…` : ""}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                <div className="cp-actions">
                  <button
                    type="button"
                    className="cp-button"
                    disabled={loading || !canPlan}
                    onClick={() => void handleDeploymentRequest("plan")}
                  >
                    Request plan
                  </button>
                  <button
                    type="button"
                    className="cp-button cp-button-primary"
                    disabled={loading || !canApply}
                    onClick={() => void handleDeploymentRequest("apply")}
                  >
                    Request apply
                  </button>
                  <button
                    type="button"
                    className="cp-button cp-button-danger"
                    disabled={loading || !canApply}
                    onClick={() => void handleDeploymentRequest("rollback")}
                  >
                    Request rollback
                  </button>
                </div>
              </section>

              <DeploymentPreview
                deployment={selectedDeployment}
                plan={plan}
                permissions={permissions}
                error={deploymentError}
                onPlanRequest={canPlan ? () => void handleDeploymentRequest("plan") : undefined}
                onApplyRequest={canApply ? () => void handleDeploymentRequest("apply") : undefined}
                onRollbackRequest={canApply ? () => void handleDeploymentRequest("rollback") : undefined}
              />
            </>
          )}
        </>
      ) : null}

      {tab === "tasks" ? (
        canApprove ? (
          <>
            <div className="cp-actions cp-section-actions">
              <button type="button" className="cp-button" onClick={() => void refreshTasks()}>
                Refresh tasks
              </button>
            </div>
            <TaskInbox
              tasks={tasks}
              error={taskError}
              onDecision={(taskId, decision, decisionRationale) =>
                handleTaskDecision(taskId, decision, decisionRationale)
              }
            />
          </>
        ) : (
          <section className="cp-panel">
            <p className="cp-muted">
              Your OIDC groups do not include the approver profile; the task inbox is hidden.
            </p>
          </section>
        )
      ) : null}

      {tab === "access" ? (
        <>
          <AccessView
            summary={summary}
            loading={loading}
            error={authSummaryError}
            servicePrincipals={servicePrincipals.map((principal) => ({
              name: principal.name,
              purpose: principal.purpose,
              projectProfile: principal.projectProfile,
            }))}
          />
          {selectedProject && canWrite ? (
            <section className="cp-panel" aria-labelledby="principal-register-heading">
              <h2 id="principal-register-heading">Register product service principal</h2>
              <p className="cp-muted">
                Bind a product-aligned service principal name to project {selectedProject.name}. No
                secrets are accepted or returned by the control-plane API.
              </p>
              <form className="cp-inline-form" onSubmit={(event) => void handleCreatePrincipal(event)}>
                <input
                  aria-label="Service principal name"
                  placeholder="product-orders-runtime"
                  value={principalName}
                  onChange={(event) => setPrincipalName(event.target.value)}
                  required
                />
                <select
                  aria-label="Service principal purpose"
                  value={principalPurpose}
                  onChange={(event) =>
                    setPrincipalPurpose(event.target.value as ServicePrincipal["purpose"])
                  }
                >
                  {(["deploy", "runtime", "serve", "custom"] as const).map((purpose) => (
                    <option key={purpose} value={purpose}>
                      {purpose}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Service principal profile"
                  value={principalProfile}
                  onChange={(event) => setPrincipalProfile(event.target.value)}
                >
                  {["deployer", "runtime", "viewer", "approver", "builder"].map((profile) => (
                    <option key={profile} value={profile}>
                      {profile}
                    </option>
                  ))}
                </select>
                <button type="submit" className="cp-button" disabled={loading}>
                  Register principal
                </button>
              </form>
            </section>
          ) : null}
          {selectedProject && canWrite ? (
            <section className="cp-panel" aria-labelledby="teardown-heading">
              <h2 id="teardown-heading">Project teardown</h2>
              <p className="cp-muted">
                Roll back deployed resources first, then delete the project metadata. Audit history
                is append-only and retained.
              </p>
              {!confirmDelete ? (
                <button
                  type="button"
                  className="cp-button cp-button-danger"
                  onClick={() => setConfirmDelete(true)}
                >
                  Delete project {selectedProject.name}
                </button>
              ) : (
                <div className="cp-actions">
                  <button
                    type="button"
                    className="cp-button cp-button-danger"
                    disabled={loading}
                    onClick={() => void handleDeleteProject()}
                  >
                    Confirm delete project
                  </button>
                  <button type="button" className="cp-button" onClick={() => setConfirmDelete(false)}>
                    Cancel
                  </button>
                </div>
              )}
            </section>
          ) : null}
          {canViewAudit ? (
            <section className="cp-panel" aria-labelledby="audit-heading">
              <h2 id="audit-heading">Recent audit events</h2>
              {auditEvents.length === 0 ? (
                <p className="cp-muted">No audit events loaded.</p>
              ) : (
                <table className="cp-table">
                  <caption>Most recent control-plane audit records</caption>
                  <thead>
                    <tr>
                      <th scope="col">Occurred</th>
                      <th scope="col">Action</th>
                      <th scope="col">Outcome</th>
                      <th scope="col">Resource</th>
                      <th scope="col">Initiator</th>
                    </tr>
                  </thead>
                  <tbody>
                    {auditEvents.map((event) => (
                      <tr key={event.event_id}>
                        <td>{event.timestamp}</td>
                        <td>{event.action}</td>
                        <td>{event.outcome}</td>
                        <td>
                          {event.resource.type}:{event.resource.id}
                        </td>
                        <td>
                          {event.initiator.subject} ({event.initiator.kind})
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
