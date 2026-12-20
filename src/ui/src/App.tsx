import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, createApiClient } from "./api/client";
import { createOidcClient } from "./auth/oidc";
import { ActionRail } from "./components/ActionRail";
import type { RailAction, RailFact } from "./components/ActionRail";
import { AppShell } from "./components/AppShell";
import { CommandPalette } from "./components/CommandPalette";
import type { PaletteItem } from "./components/CommandPalette";
import { ContextHeader } from "./components/ContextHeader";
import { Dialog } from "./components/Dialog";
import { LoginScreen } from "./components/LoginScreen";
import { NavRail } from "./components/NavRail";
import { Notice } from "./components/Notice";
import { ThemeSwitcher } from "./components/ThemeSwitcher";
import { TopBar } from "./components/TopBar";
import { loadConfig } from "./config";
import {
  describeAccess,
  describeAsset,
  describeCard,
  describeDeployment,
  describeTasks,
  describeWorkspace,
} from "./model/insight";
import { hasPermission, PERMISSIONS } from "./model/permissions";
import { SECTIONS } from "./model/sections";
import type { SectionId } from "./model/sections";
import { createAssetDraft } from "./model/workspaceModel";
import { ALEMBIC_THEMES, setTheme } from "./theme";
import { AccessView } from "./views/AccessView";
import { CatalogView } from "./views/CatalogView";
import { DeploymentsView } from "./views/DeploymentsView";
import { GitView } from "./views/GitView";
import { TasksView } from "./views/TasksView";
import { WorkspaceView } from "./views/WorkspaceView";
import type {
  AssetDefinition,
  AssetKind,
  AssetLink,
  AuditEvent,
  DeploymentApproval,
  DeploymentPlan,
  DeploymentRecord,
  GitProposal,
  PermissionSummary,
  ProjectPromotion,
  ProjectVersion,
  ProductTrustCard,
  ProjectSummary,
  ServicePrincipal,
  WorkflowTask,
  WorkspaceSummary,
} from "./types";

type DialogId = "project" | "workspace" | "asset" | "deployment" | "principal" | "teardown" | null;
type DeploymentAction = "plan" | "apply" | "rollback";

const IN_FLIGHT = ["queued", "planning", "awaiting_approval", "applying"];
const TASK_DECISION = "workflow.task.completed";
/** Audit events requested for the decision trail; the API allows at most 200. */
const AUDIT_WINDOW = 200;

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
  const [dialog, setDialog] = useState<DialogId>(null);
  const [deploymentAction, setDeploymentAction] = useState<DeploymentAction>("plan");
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(null);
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
  const [approvals, setApprovals] = useState<DeploymentApproval[]>([]);
  const [tasks, setTasks] = useState<WorkflowTask[]>([]);
  const [proposals, setProposals] = useState<GitProposal[]>([]);
  const [versions, setVersions] = useState<ProjectVersion[]>([]);
  const [promotions, setPromotions] = useState<ProjectPromotion[]>([]);
  const [gitError, setGitError] = useState<string | null>(null);
  const [gitLoading, setGitLoading] = useState(false);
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
  const [rationale, setRationale] = useState("");

  const permissions = summary?.permissions ?? [];
  const canWrite = hasPermission(permissions, PERMISSIONS.writeAsset);
  const canPlan = hasPermission(permissions, PERMISSIONS.planDeployment);
  const canApply = hasPermission(permissions, PERMISSIONS.applyDeployment);
  const canApprove = hasPermission(permissions, PERMISSIONS.approveDeployment);
  const canObserve = hasPermission(permissions, PERMISSIONS.readTrust);
  const canViewAudit = hasPermission(permissions, PERMISSIONS.readAudit);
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

  const refreshApprovals = useCallback(
    async (deploymentId: string) => {
      if (!deploymentId) {
        setApprovals([]);
        return;
      }
      try {
        setApprovals(await api.listDeploymentApprovals(deploymentId));
      } catch {
        setApprovals([]);
      }
    },
    [api],
  );

  const loadAudit = useCallback(async () => {
    if (!canViewAudit) {
      setAuditEvents([]);
      return;
    }
    try {
      const payload = await api.listAuditEvents(AUDIT_WINDOW);
      setAuditEvents(payload.events);
    } catch {
      setAuditEvents([]);
    }
  }, [api, canViewAudit]);

  const refreshGit = useCallback(async () => {
    if (!selectedProjectId) {
      setProposals([]);
      setVersions([]);
      setPromotions([]);
      return;
    }
    setGitError(null);
    setGitLoading(true);
    try {
      const [proposalList, versionList, promotionList] = await Promise.all([
        api.listProposals(selectedProjectId),
        api.listVersions(selectedProjectId),
        api.listPromotions(selectedProjectId),
      ]);
      setProposals(proposalList);
      setVersions(versionList);
      setPromotions(promotionList);
    } catch (cause) {
      setGitError(errorMessage(cause));
    } finally {
      setGitLoading(false);
    }
  }, [api, selectedProjectId]);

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
      void refreshApprovals(selectedDeploymentId);
      return () => {
        active = false;
      };
    }
    setPlan(null);
    setApprovals([]);
    return undefined;
  }, [api, refreshApprovals, selectedDeploymentId, selectedDeployment?.status]);

  useEffect(() => {
    if (sessionToken && canApprove) {
      void refreshTasks();
    }
  }, [canApprove, refreshTasks, sessionToken]);

  useEffect(() => {
    if (section === "tasks") {
      void refreshTasks();
    }
    if (section === "deployments" || section === "tasks" || section === "access" || section === "git") {
      void loadAudit();
    }
    if (section === "git") {
      void refreshGit();
    }
  }, [loadAudit, refreshGit, refreshTasks, section]);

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
    let created = false;
    await runAction(async () => {
      const principal = await api.createServicePrincipal(selectedProjectId, {
        name: principalName.trim(),
        purpose: principalPurpose,
        projectProfile: principalProfile,
      });
      created = true;
      setPrincipalName("");
      await refreshWorkspaces(selectedProjectId);
      setDefaultPrincipal(principal.name);
    }, "Service principal registered.");
    if (created) {
      setDialog(null);
    }
  }

  async function handleDeleteProject() {
    if (!selectedProjectId) {
      return;
    }
    const projectId = selectedProjectId;
    let deleted = false;
    await runAction(async () => {
      await api.deleteProject(projectId);
      deleted = true;
      setSelectedProjectId("");
      setSelectedWorkspaceId("");
      setPendingDraft(null);
      await refreshProjects();
      await loadCatalog();
    }, "Project and its metadata were deleted.");
    if (deleted) {
      setDialog(null);
    }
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

  function openDeploymentDialog(action: DeploymentAction) {
    if (!selectedWorkspaceId) {
      setActionError("Select a workspace before requesting a deployment.");
      return;
    }
    setDeploymentAction(action);
    setRationale("");
    setDialog("deployment");
  }

  async function handleDeploymentRequest(event: React.FormEvent, action: DeploymentAction) {
    event.preventDefault();
    if (!selectedWorkspaceId) {
      setActionError("Select a workspace before requesting a deployment.");
      return;
    }
    let submitted = false;
    await runAction(async () => {
      const created = await api.requestDeployment(selectedWorkspaceId, {
        action,
        rationale: rationale.trim() || `${action} requested from UI`,
      });
      submitted = true;
      await refreshDeployments(selectedWorkspaceId, created.id);
    }, `${action} request submitted.`);
    if (submitted) {
      setDialog(null);
      setRationale("");
    }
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
    await loadAudit();
    if (selectedWorkspaceId) {
      await refreshDeployments(selectedWorkspaceId, selectedDeploymentId, true);
    }
    if (selectedDeploymentId) {
      await refreshApprovals(selectedDeploymentId);
    }
  }

  async function handleTaskClaim(taskId: string, claim: boolean) {
    setTaskError(null);
    try {
      if (claim) {
        await api.claimWorkflowTask(taskId);
      } else {
        await api.unclaimWorkflowTask(taskId);
      }
      await refreshTasks();
      await loadAudit();
    } catch (cause) {
      setTaskError(errorMessage(cause));
    }
  }

  // Keep every hook above the authenticated/logged-out early return so
  // OIDC callback login and logout do not change the hook order (React hooks error).
  const handleBindRepository = useCallback(
    async (body: {
      provider: string;
      repository: string;
      manifestPath: string;
      defaultBranch?: string;
      credentialsRef?: string;
      deliveryMode?: "git-managed" | "ui-managed";
    }) => {
      if (!selectedProjectId) {
        return;
      }
      setGitError(null);
      try {
        await api.bindProjectRepository(selectedProjectId, body);
        await refreshProjects(selectedProjectId);
        await refreshGit();
        setNotice("Repository binding updated.");
      } catch (cause) {
        setGitError(errorMessage(cause));
      }
    },
    [api, refreshGit, refreshProjects, selectedProjectId],
  );

  const handleCreateProposal = useCallback(
    async (body: { title: string; body?: string }) => {
      if (!selectedProjectId) {
        return;
      }
      setGitError(null);
      try {
        const created = await api.createProposal(selectedProjectId, body);
        await refreshGit();
        setNotice(`Proposal created: PR ${created.pullRequestNumber ?? ""} ${created.commitSha.slice(0, 8)}`);
      } catch (cause) {
        setGitError(errorMessage(cause));
      }
    },
    [api, refreshGit, selectedProjectId],
  );

  const handleRefreshProposal = useCallback(
    async (proposalId: string) => {
      if (!selectedProjectId) {
        return;
      }
      try {
        await api.getProposal(selectedProjectId, proposalId);
        await refreshGit();
      } catch (cause) {
        setGitError(errorMessage(cause));
      }
    },
    [api, refreshGit, selectedProjectId],
  );

  const handleCreateVersion = useCallback(
    async (body: { sourceEnvironment?: string; rationale?: string }) => {
      if (!selectedProjectId) {
        return;
      }
      setGitError(null);
      try {
        const created = await api.createVersion(selectedProjectId, body);
        await refreshGit();
        setNotice(`Immutable version ${created.version} created.`);
      } catch (cause) {
        setGitError(errorMessage(cause));
      }
    },
    [api, refreshGit, selectedProjectId],
  );

  const handleRequestPromotion = useCallback(
    async (body: {
      version?: string;
      environment: "develop" | "uat" | "production";
      sourceEnvironment?: string;
      action: "apply" | "rollback";
      rationale: string;
    }) => {
      if (!selectedProjectId) {
        return;
      }
      setGitError(null);
      try {
        const created = await api.requestPromotion(selectedProjectId, body);
        await refreshGit();
        setNotice(`Promotion request ${created.id} pending approval.`);
      } catch (cause) {
        setGitError(errorMessage(cause));
      }
    },
    [api, refreshGit, selectedProjectId],
  );

  const handleApprovePromotion = useCallback(
    async (promotionId: string, rationale: string) => {
      if (!selectedProjectId) {
        return;
      }
      setGitError(null);
      try {
        await api.approvePromotion(selectedProjectId, promotionId, rationale);
        await refreshGit();
        setNotice("Promotion approved and submitted to the platform Deployment API.");
      } catch (cause) {
        setGitError(errorMessage(cause));
      }
    },
    [api, refreshGit, selectedProjectId],
  );

  const handleRejectPromotion = useCallback(
    async (promotionId: string, rationale: string) => {
      if (!selectedProjectId) {
        return;
      }
      setGitError(null);
      try {
        await api.rejectPromotion(selectedProjectId, promotionId, rationale);
        await refreshGit();
      } catch (cause) {
        setGitError(errorMessage(cause));
      }
    },
    [api, refreshGit, selectedProjectId],
  );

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
  const waitingApprovals = selectedDeployment
    ? tasks.filter((task) => task.deploymentId === selectedDeployment.id)
    : [];
  const decisions = auditEvents.filter((event) => event.action === TASK_DECISION);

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
  if (section === "deployments" && selectedDeployment) {
    railInsight = describeDeployment({
      deployment: selectedDeployment,
      plan,
      waiting: waitingApprovals,
    });
  }
  if (section === "tasks") {
    railInsight = describeTasks({ tasks, decisions: decisions.length });
  }
  if (section === "access") {
    railInsight = describeAccess({
      summary,
      servicePrincipalCount: servicePrincipals.length,
      projectName: selectedProject?.name ?? null,
    });
  }

  const awaitingApproval = selectedDeployment?.status === "awaiting_approval";
  const selectedInFlight = selectedDeployment ? IN_FLIGHT.includes(selectedDeployment.status) : false;
  const requestBlocked = !selectedWorkspaceId
    ? "Select a workspace first"
    : selectedInFlight
      ? awaitingApproval
        ? "A deployment is awaiting approval"
        : "A deployment is in flight"
      : undefined;

  const railActions: RailAction[] = [];
  if (section === "workspace") {
    if (canWrite) {
      railActions.push({
        id: "add-asset",
        label: "Add asset",
        kind: "primary",
        onClick: () => openAssetDialog("database"),
        disabled: !selectedWorkspaceId,
        reason: selectedWorkspaceId ? undefined : "Select a workspace first",
      });
    }
    if (selectedAsset && canObserve) {
      railActions.push({
        id: "record-observation",
        label: "Record observation",
        kind: "secondary",
        onClick: () => void handleTrustObservation(selectedAsset.id),
        disabled: loading,
      });
    }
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
  if (canWrite && (section === "workspace" || section === "catalog")) {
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
  if (section === "deployments") {
    railActions.push({
      id: "request-plan",
      label: "Request plan",
      kind: awaitingApproval ? "secondary" : "primary",
      onClick: () => openDeploymentDialog("plan"),
      disabled: loading || !canPlan || Boolean(requestBlocked),
      reason: canPlan ? requestBlocked : "Requires deployment.plan",
    });
    if (awaitingApproval) {
      railActions.push({
        id: "review-approval",
        label: "Review approval",
        kind: "primary",
        onClick: () => setSection("tasks"),
        disabled: !canApprove,
        reason: canApprove ? undefined : "Requires deployment.approve",
      });
    }
    railActions.push(
      {
        id: "request-apply",
        label: "Request apply",
        kind: "secondary",
        onClick: () => openDeploymentDialog("apply"),
        disabled: loading || !canApply || Boolean(requestBlocked),
        reason: canApply ? requestBlocked : "Requires deployment.apply",
      },
      {
        id: "request-rollback",
        label: "Request rollback",
        kind: "danger",
        onClick: () => openDeploymentDialog("rollback"),
        disabled: loading || !canApply || Boolean(requestBlocked),
        reason: canApply ? requestBlocked : "Requires deployment.apply",
      },
    );
  }
  if (section === "tasks") {
    railActions.push({
      id: "refresh-tasks",
      label: "Refresh tasks",
      kind: "secondary",
      onClick: () => void refreshTasks(),
      disabled: !canApprove,
      reason: canApprove ? undefined : "Requires deployment.approve",
    });
  }
  if (section === "access") {
    const denied = canWrite ? undefined : "Requires asset.write";
    const noProject = selectedProjectId ? undefined : "Select a project first";
    railActions.push(
      {
        id: "register-principal",
        label: "Register principal",
        kind: "primary",
        onClick: () => setDialog("principal"),
        disabled: Boolean(denied || noProject),
        reason: denied ?? noProject,
      },
      {
        id: "delete-project",
        label: "Delete project",
        kind: "danger",
        onClick: () => setDialog("teardown"),
        disabled: Boolean(denied || noProject),
        reason: denied ?? noProject,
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
  if (section === "deployments") {
    railFacts.push(
      { label: "Deployment", value: selectedDeployment?.id ?? "—" },
      { label: "Status", value: selectedDeployment?.status ?? "—" },
    );
  }
  if (section === "tasks") {
    railFacts.push({ label: "Open tasks", value: String(openTasks) });
  }
  if (section === "access" && canViewAudit) {
    railFacts.push({ label: "Audit events", value: String(auditEvents.length) });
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
    ...(canPlan
      ? [
          {
            id: "act-request-plan",
            group: "Actions" as const,
            label: "Request plan",
            onSelect: () => {
              setPaletteOpen(false);
              setSection("deployments");
              openDeploymentDialog("plan");
            },
          },
        ]
      : []),
    ...(canWrite
      ? [
          {
            id: "act-register-principal",
            group: "Actions" as const,
            label: "Register principal",
            onSelect: () => {
              setPaletteOpen(false);
              setSection("access");
              setDialog("principal");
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
        <Notice message={notice} onDismiss={() => setNotice(null)} />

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
          selectedWorkspaceId ? (
            <DeploymentsView
              workspaceName={selectedWorkspace?.name ?? "Workspace"}
              deployments={deployments}
              selectedDeploymentId={selectedDeploymentId || null}
              onSelectDeployment={setSelectedDeploymentId}
              plan={plan}
              tasks={tasks}
              auditEvents={auditEvents}
              approvals={approvals}
              permissions={permissions}
              loading={loading}
              error={deploymentError}
              onRefresh={() => void refreshDeployments(selectedWorkspaceId)}
            />
          ) : (
            <section className="cp-panel">
              <p className="cp-empty">
                Select a workspace to plan, apply, verify or roll back deployments.
              </p>
            </section>
          )
        ) : null}

        {section === "git" ? (
          <GitView
            project={selectedProject}
            proposals={proposals}
            versions={versions}
            promotions={promotions}
            canWrite={canWrite}
            canApprove={canApprove}
            loading={gitLoading}
            error={gitError}
            onBindRepository={(body) => void handleBindRepository(body)}
            onCreateProposal={(body) => void handleCreateProposal(body)}
            onRefreshProposal={(id) => void handleRefreshProposal(id)}
            onCreateVersion={(body) => void handleCreateVersion(body)}
            onRequestPromotion={(body) => void handleRequestPromotion(body)}
            onApprovePromotion={(id, rationale) => void handleApprovePromotion(id, rationale)}
            onRejectPromotion={(id, rationale) => void handleRejectPromotion(id, rationale)}
          />
        ) : null}

        {section === "tasks" ? (
          <>
            <ContextHeader title="Task inbox" meta={[{ label: "open", value: String(openTasks) }]} />
            <TasksView
              tasks={tasks}
              selectedTaskId={selectedTaskId}
              onSelectTask={setSelectedTaskId}
              auditEvents={auditEvents}
              canDecide={canApprove}
              loading={loading}
              error={taskError}
              onDecision={(taskId, decision, decisionRationale) =>
                handleTaskDecision(taskId, decision, decisionRationale)
              }
              onClaim={(taskId) => handleTaskClaim(taskId, true)}
              onUnclaim={(taskId) => handleTaskClaim(taskId, false)}
              currentSubject={summary?.principal.subject}
            />
          </>
        ) : null}

        {section === "access" ? (
          <>
            <ContextHeader title="Access and principals" meta={contextMeta} />
            <AccessView
              summary={summary}
              servicePrincipals={servicePrincipals.map((principal) => ({
                name: principal.name,
                purpose: principal.purpose,
                projectProfile: principal.projectProfile,
              }))}
              auditEvents={auditEvents}
              projectName={selectedProject?.name ?? null}
              canWrite={canWrite}
              canAudit={canViewAudit}
              loading={loading}
              error={authSummaryError}
            />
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
        open={dialog === "deployment"}
        title={`Request ${deploymentAction}`}
        onClose={() => setDialog(null)}
      >
        <form
          className="cp-form-grid"
          onSubmit={(event) => void handleDeploymentRequest(event, deploymentAction)}
        >
          <p className="cp-muted">
            The rationale is stored with the deployment request and in the audit trail.
          </p>
          <label className="cp-field">
            <span>Rationale</span>
            <textarea
              aria-label="Rationale"
              rows={3}
              placeholder={`Why this ${deploymentAction} request`}
              value={rationale}
              onChange={(event) => setRationale(event.target.value)}
            />
          </label>
          <div className="cp-actions">
            <button type="submit" className="cp-button cp-button-primary" disabled={loading}>
              Submit request
            </button>
            <button type="button" className="cp-button" onClick={() => setDialog(null)}>
              Cancel
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog open={dialog === "principal"} title="Register service principal" onClose={() => setDialog(null)}>
        <form className="cp-form-grid" onSubmit={(event) => void handleCreatePrincipal(event)}>
          <p className="cp-muted">
            Bind a product-aligned service principal name to project {selectedProject?.name}. No
            secrets are accepted or returned by the control-plane API.
          </p>
          <label className="cp-field">
            <span>Name</span>
            <input
              aria-label="Service principal name"
              placeholder="product-orders-runtime"
              value={principalName}
              onChange={(event) => setPrincipalName(event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Purpose</span>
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
          </label>
          <label className="cp-field">
            <span>Project profile</span>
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
          </label>
          <div className="cp-actions">
            <button
              type="submit"
              className="cp-button cp-button-primary"
              disabled={loading || !selectedProjectId}
            >
              Register principal
            </button>
            <button type="button" className="cp-button" onClick={() => setDialog(null)}>
              Cancel
            </button>
          </div>
        </form>
      </Dialog>

      <Dialog
        open={dialog === "teardown"}
        title="Delete project"
        onClose={() => setDialog(null)}
        footer={
          <>
            <button type="button" className="cp-button" onClick={() => setDialog(null)}>
              Cancel
            </button>
            <button
              type="button"
              className="cp-button cp-button-danger"
              disabled={loading}
              onClick={() => void handleDeleteProject()}
            >
              Confirm delete project
            </button>
          </>
        }
      >
        <p className="cp-muted">
          Roll back deployed resources first, then delete the project metadata for{" "}
          {selectedProject?.name}. Audit history is append-only and retained.
        </p>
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
