import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApiClient } from "./api/client";
import { createOidcClient } from "./auth/oidc";
import { AccessView } from "./components/AccessView";
import { ActionRail } from "./components/ActionRail";
import type { RailAction, RailFact } from "./components/ActionRail";
import { AppShell } from "./components/AppShell";
import { CommandPalette } from "./components/CommandPalette";
import type { PaletteItem } from "./components/CommandPalette";
import { ContextHeader } from "./components/ContextHeader";
import { DeploymentPreview } from "./components/DeploymentPreview";
import { Dialog } from "./components/Dialog";
import { LoginScreen } from "./components/LoginScreen";
import { NavRail } from "./components/NavRail";
import { TaskInbox } from "./components/TaskInbox";
import { ThemeSwitcher } from "./components/ThemeSwitcher";
import { TopBar } from "./components/TopBar";
import { loadConfig } from "./config";
import { describeAsset, describeCard, describeWorkspace } from "./model/insight";
import { hasPermission, PERMISSIONS } from "./model/permissions";
import { SECTIONS } from "./model/sections";
import type { SectionId } from "./model/sections";
import { createAssetDraft } from "./model/workspaceModel";
import { ALEMBIC_THEMES, setTheme } from "./theme";
import { CatalogView } from "./views/CatalogView";
import { WorkspaceView } from "./views/WorkspaceView";
import type {
  AssetDefinition,
  AssetKind,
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

const ASSET_KINDS: AssetKind[] = [
  "database",
  "stream",
  "logging",
  "report",
  "web_interface",
  "pipeline",
  "component",
  "agent_tool",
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

  const [section, setSection] = useState<SectionId>("workspace");
  const [selectedAssetId, setSelectedAssetId] = useState<string | null>(null);
  const [selectedCardId, setSelectedCardId] = useState<string | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [dialog, setDialog] = useState<"project" | "workspace" | "asset" | null>(null);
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
  const selectedWorkspace = workspaces.find((item) => item.id === selectedWorkspaceId) ?? null;
  const selectedDeployment = deployments.find((item) => item.id === selectedDeploymentId) ?? null;
  const openTasks = tasks.filter((task) => task.status !== "completed").length;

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
    setSelectedAssetId(null);
    setDialog((current) => (current === "asset" ? null : current));
  }, [refreshAssets, refreshDeployments, selectedWorkspaceId]);

  useEffect(() => {
    if (selectedDeploymentId) {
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
    }
    setPlan(null);
    return undefined;
  }, [api, selectedDeploymentId, selectedDeployment?.status]);

  useEffect(() => {
    if (sessionToken && canApprove) {
      void refreshTasks();
    }
  }, [canApprove, refreshTasks, sessionToken]);

  useEffect(() => {
    if (section === "tasks") {
      void refreshTasks();
    }
    if (section === "access" && canApprove) {
      api
        .listAuditEvents(25)
        .then((payload) => setAuditEvents(payload.events))
        .catch(() => setAuditEvents([]));
    }
  }, [api, canApprove, refreshTasks, section]);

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

  // Keyboard-first navigation: Cmd/Ctrl+K opens the palette, `g` then a section
  // key jumps to a section.
  const gPending = useRef<number>(0);
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((open) => !open);
        return;
      }
      const target = event.target as HTMLElement | null;
      if (target && ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) {
        return;
      }
      if (event.key === "g") {
        gPending.current = Date.now();
        return;
      }
      if (Date.now() - gPending.current < 1500) {
        const match = SECTIONS.find((item) => item.shortcut === event.key.toLowerCase());
        if (match) {
          gPending.current = 0;
          setSection(match.id);
        }
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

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
    let created = false;
    await runAction(async () => {
      const project = await api.createProject({
        name: projectName.trim(),
        owner: projectOwner.trim(),
        projectProfile,
      });
      created = true;
      setProjectName("");
      await refreshProjects(project.id);
      await loadCatalog();
    }, "Project created.");
    if (created) {
      setDialog(null);
    }
  }

  async function handleCreateWorkspace(event: React.FormEvent) {
    event.preventDefault();
    if (!selectedProjectId) {
      return;
    }
    let created = false;
    await runAction(async () => {
      const workspace = await api.createWorkspace(selectedProjectId, {
        name: workspaceName.trim(),
        environment: environment.trim(),
        logicalIsolation: true,
      });
      created = true;
      setWorkspaceName("");
      await refreshWorkspaces(selectedProjectId, workspace.id);
    }, "Workspace created.");
    if (created) {
      setDialog(null);
    }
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

  function openAssetDialog(kind: AssetKind) {
    if (!selectedWorkspaceId) {
      setActionError("Select a workspace before adding an asset.");
      return;
    }
    const draft = createAssetDraft(kind, selectedWorkspaceId, new Set(assets.map((asset) => asset.id)));
    setPendingDraft({ ...draft, servicePrincipal: defaultPrincipal || draft.servicePrincipal });
    setDialog("asset");
  }

  async function handleSaveAsset(event: React.FormEvent) {
    event.preventDefault();
    if (!pendingDraft || !selectedWorkspaceId) {
      return;
    }
    let created = false;
    await runAction(async () => {
      const asset = await api.createAsset(selectedWorkspaceId, pendingDraft);
      created = true;
      setPendingDraft(null);
      await refreshAssets(selectedWorkspaceId);
      await loadCatalog();
      setNotice(`Asset ${asset.id} created.`);
    });
    if (created) {
      setDialog(null);
    }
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

  const canViewAudit = hasPermission(permissions, "audit.read");

  if (!sessionToken) {
    return (
      <LoginScreen
        error={authError}
        issuer={config.oidc.issuer}
        onLogin={() => void handleLogin()}
      />
    );
  }

  const navItems = SECTIONS.map((item) => ({
    id: item.id,
    label: item.label,
    group: item.group,
    badge: item.id === "tasks" && openTasks > 0 ? openTasks : undefined,
  }));

  const workspaceCards = cards.filter((card) => card.workspaceId === selectedWorkspaceId);
  const selectedAsset = assets.find((asset) => asset.id === selectedAssetId) ?? null;
  const selectedAssetCard =
    workspaceCards.find((card) => card.assetId === selectedAssetId) ?? null;
  const selectedCatalogCard =
    cards.find((card) => card.assetId === selectedCardId) ?? cards[0] ?? null;
  const appliedAssetIds =
    plan && selectedDeployment && ["succeeded", "rolled_back"].includes(selectedDeployment.status)
      ? plan.steps.map((step) => step.assetId).filter((id): id is string => Boolean(id))
      : [];
  const canObserve = hasPermission(permissions, "trust.read");

  let railInsight = selectedWorkspace
    ? describeWorkspace({
        workspaceName: selectedWorkspace.name,
        assets,
        cards: workspaceCards,
        deployments,
      })
    : null;
  if (section === "workspace" && selectedAsset) {
    railInsight = describeAsset({ asset: selectedAsset, card: selectedAssetCard });
  }
  if (section === "catalog" && selectedCatalogCard) {
    railInsight = describeCard(selectedCatalogCard);
  }

  const railActions: RailAction[] = [];
  if (section === "workspace" && canWrite) {
    railActions.push({
      id: "add-asset",
      label: "Add asset",
      kind: "primary",
      onClick: () => openAssetDialog("database"),
      disabled: !selectedWorkspaceId,
      reason: selectedWorkspaceId ? undefined : "Select a workspace first",
    });
  }
  if (section === "workspace" && selectedAsset && canObserve) {
    railActions.push({
      id: "record-observation",
      label: "Record observation",
      kind: "secondary",
      onClick: () => void handleTrustObservation(selectedAsset.id),
      disabled: loading,
    });
  }
  if (section === "catalog" && selectedCatalogCard && canObserve) {
    railActions.push({
      id: "record-observation",
      label: "Record observation",
      kind: "primary",
      onClick: () => void handleTrustObservation(selectedCatalogCard.assetId),
      disabled: loading,
    });
  }
  if (canWrite) {
    railActions.push(
      {
        id: "new-project",
        label: "New project",
        kind: "secondary",
        onClick: () => setDialog("project"),
      },
      {
        id: "new-workspace",
        label: "New workspace",
        kind: "secondary",
        onClick: () => setDialog("workspace"),
        disabled: !selectedProjectId,
        reason: selectedProjectId ? undefined : "Select a project first",
      },
    );
  }

  const railFacts: RailFact[] = [
    { label: "Project", value: selectedProject ? `${selectedProject.name} · ${selectedProject.owner}` : "—" },
    { label: "Profile", value: selectedProject?.projectProfile ?? "—" },
    { label: "Workspace", value: selectedWorkspace ? `${selectedWorkspace.name} · ${selectedWorkspace.environment}` : "—" },
    { label: "Principals", value: String(servicePrincipals.length) },
    { label: "Permissions", value: String(permissions.length) },
  ];
  if (section === "workspace" && selectedAsset) {
    railFacts.push({ label: "Asset", value: selectedAsset.id });
  }
  if (section === "catalog" && selectedCatalogCard) {
    railFacts.push({ label: "Product", value: selectedCatalogCard.assetId });
  }

  const paletteItems: PaletteItem[] = [
    ...SECTIONS.map((item) => ({
      id: `nav-${item.id}`,
      group: "Navigate" as const,
      label: item.label,
      hint: `g ${item.shortcut}`,
      onSelect: () => {
        setSection(item.id);
        setPaletteOpen(false);
      },
    })),
    ...assets.map((asset) => ({
      id: `data-${asset.id}`,
      group: "Datasets" as const,
      label: asset.name,
      hint: `${asset.kind} · ${asset.id}`,
      onSelect: () => {
        setSection("workspace");
        setPaletteOpen(false);
      },
    })),
    ...(canWrite
      ? [
          {
            id: "act-new-project",
            group: "Actions" as const,
            label: "New project",
            onSelect: () => {
              setPaletteOpen(false);
              setDialog("project");
            },
          },
          {
            id: "act-new-workspace",
            group: "Actions" as const,
            label: "New workspace",
            onSelect: () => {
              setPaletteOpen(false);
              setDialog("workspace");
            },
          },
        ]
      : []),
    {
      id: "act-sign-out",
      group: "Actions",
      label: "Sign out",
      onSelect: () => {
        setPaletteOpen(false);
        handleLogout();
      },
    },
    ...ALEMBIC_THEMES.map((theme) => ({
      id: `theme-${theme.id}`,
      group: "Theme" as const,
      label: theme.label,
      hint: theme.description,
      onSelect: () => {
        setTheme(theme.id);
        setPaletteOpen(false);
      },
    })),
  ];

  const sectionLabel = SECTIONS.find((item) => item.id === section)?.label ?? "Workspace";
  const contextMeta = [
    { label: "project", value: selectedProject?.name ?? "—" },
    { label: "workspace", value: selectedWorkspace?.name ?? "—" },
    { label: "environment", value: selectedWorkspace?.environment ?? "—" },
  ];

  return (
    <>
      <AppShell
        topBar={
          <TopBar
            current={sectionLabel}
            projects={projects}
            workspaces={workspaces}
            selectedProjectId={selectedProjectId}
            selectedWorkspaceId={selectedWorkspaceId}
            onProjectChange={setSelectedProjectId}
            onWorkspaceChange={setSelectedWorkspaceId}
            onOpenPalette={() => setPaletteOpen(true)}
            onOpenTasks={() => setSection("tasks")}
            onSignOut={handleLogout}
            openTasks={openTasks}
            identity={summary?.principal.display_name}
          />
        }
        nav={
          <NavRail items={navItems} active={section} onSelect={setSection}>
            <ThemeSwitcher />
          </NavRail>
        }
        rail={<ActionRail insight={railInsight} actions={railActions} facts={railFacts} />}
      >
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

        {section === "workspace" ? (
          <WorkspaceView
            workspaceId={selectedWorkspaceId}
            workspaceName={selectedWorkspace?.name ?? "Workspace"}
            assets={assets}
            card={selectedAssetCard}
            appliedAssetIds={appliedAssetIds}
            selectedAssetId={selectedAssetId}
            onSelectAsset={setSelectedAssetId}
            permissions={permissions}
            loading={loading}
            error={workspaceError}
            onAddAsset={openAssetDialog}
            onCreateLink={(ownerAssetId, link) => void handleCreateLink(ownerAssetId, link)}
          />
        ) : null}

        {section === "catalog" ? (
          <>
            <ContextHeader title="Product catalog" meta={[{ label: "products", value: String(cards.length) }]} />
            <CatalogView
              cards={cards}
              error={catalogError}
              onRetry={() => void loadCatalog()}
              selectedAssetId={selectedCardId}
              onSelect={setSelectedCardId}
            />
          </>
        ) : null}

        {section === "deployments" ? (
          <>
            <ContextHeader title="Deployments" meta={contextMeta} />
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

        {section === "tasks" ? (
          <>
            <ContextHeader title="Task inbox" meta={[{ label: "open", value: String(openTasks) }]} />
            {canApprove ? (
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
            )}
          </>
        ) : null}

        {section === "access" ? (
          <>
            <ContextHeader title="Access and principals" meta={contextMeta} />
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
      </AppShell>

      <CommandPalette open={paletteOpen} items={paletteItems} onClose={() => setPaletteOpen(false)} />

      <Dialog open={dialog === "project"} title="New project" onClose={() => setDialog(null)}>
        <form className="cp-form-grid" onSubmit={(event) => void handleCreateProject(event)}>
          <label className="cp-field">
            <span>Project name</span>
            <input
              aria-label="Project name"
              placeholder="retail-orders"
              value={projectName}
              onChange={(event) => setProjectName(event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Project owner</span>
            <input
              aria-label="Project owner"
              placeholder="owner team"
              value={projectOwner}
              onChange={(event) => setProjectOwner(event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Project profile</span>
            <select
              aria-label="Project profile"
              value={projectProfile}
              onChange={(event) => setProjectProfile(event.target.value)}
            >
              {["viewer", "builder", "deployer", "approver", "platform-admin"].map((profile) => (
                <option key={profile} value={profile}>
                  {profile}
                </option>
              ))}
            </select>
          </label>
          <div className="cp-actions">
            <button type="submit" className="cp-button cp-button-primary" disabled={loading}>
              Create project
            </button>
            <button type="button" className="cp-button" onClick={() => setDialog(null)}>
              Cancel
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog open={dialog === "workspace"} title="New workspace" onClose={() => setDialog(null)}>
        <form className="cp-form-grid" onSubmit={(event) => void handleCreateWorkspace(event)}>
          <label className="cp-field">
            <span>Workspace name</span>
            <input
              aria-label="Workspace name"
              placeholder="production"
              value={workspaceName}
              onChange={(event) => setWorkspaceName(event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Environment</span>
            <input
              aria-label="Workspace environment"
              placeholder="production"
              value={environment}
              onChange={(event) => setEnvironment(event.target.value)}
              required
            />
          </label>
          <div className="cp-actions">
            <button
              type="submit"
              className="cp-button cp-button-primary"
              disabled={!selectedProjectId || loading}
            >
              Create workspace
            </button>
            <button type="button" className="cp-button" onClick={() => setDialog(null)}>
              Cancel
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={dialog === "asset" && pendingDraft !== null}
        title={pendingDraft ? `New ${pendingDraft.kind} asset` : "New asset"}
        onClose={() => {
          setDialog(null);
          setPendingDraft(null);
        }}
      >
        {pendingDraft ? (
          <form className="cp-form-grid" onSubmit={(event) => void handleSaveAsset(event)}>
            <label className="cp-field">
              <span>Kind</span>
              <select
                aria-label="Asset kind"
                value={pendingDraft.kind}
                onChange={(event) =>
                  setPendingDraft({ ...pendingDraft, kind: event.target.value as AssetKind })
                }
              >
                {ASSET_KINDS.map((kind) => (
                  <option key={kind} value={kind}>
                    {kind}
                  </option>
                ))}
              </select>
            </label>
            <label className="cp-field">
              <span>Asset id</span>
              <input
                aria-label="Asset id"
                value={pendingDraft.id}
                onChange={(event) => setPendingDraft({ ...pendingDraft, id: event.target.value })}
                required
              />
            </label>
            <label className="cp-field">
              <span>Name</span>
              <input
                aria-label="Asset name"
                value={pendingDraft.name}
                onChange={(event) => setPendingDraft({ ...pendingDraft, name: event.target.value })}
                required
              />
            </label>
            <label className="cp-field">
              <span>Owner</span>
              <input
                aria-label="Asset owner"
                value={pendingDraft.owner}
                onChange={(event) => setPendingDraft({ ...pendingDraft, owner: event.target.value })}
                required
              />
            </label>
            <label className="cp-field">
              <span>Service principal</span>
              <select
                aria-label="Asset service principal"
                value={pendingDraft.servicePrincipal}
                onChange={(event) =>
                  setPendingDraft({ ...pendingDraft, servicePrincipal: event.target.value })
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
                aria-label="Asset catalog"
                value={String(pendingDraft.configuration.catalog ?? "unity")}
                onChange={(event) =>
                  setPendingDraft({
                    ...pendingDraft,
                    configuration: { ...pendingDraft.configuration, catalog: event.target.value },
                  })
                }
              />
            </label>
            <label className="cp-field">
              <span>Schema</span>
              <input
                aria-label="Asset schema"
                value={String(pendingDraft.configuration.schema ?? "draft")}
                onChange={(event) =>
                  setPendingDraft({
                    ...pendingDraft,
                    configuration: { ...pendingDraft.configuration, schema: event.target.value },
                  })
                }
              />
            </label>
            <label className="cp-field">
              <span>Table</span>
              <input
                aria-label="Asset table"
                value={String(pendingDraft.configuration.table ?? "draft")}
                onChange={(event) =>
                  setPendingDraft({
                    ...pendingDraft,
                    configuration: { ...pendingDraft.configuration, table: event.target.value },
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
                onClick={() => {
                  setDialog(null);
                  setPendingDraft(null);
                }}
              >
                Cancel
              </button>
            </div>
          </form>
        ) : null}
      </Dialog>
    </>
  );
}
