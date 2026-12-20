// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  AssetDefinition,
  DeploymentRecord,
  IngestionRun,
  PermissionSummary,
  ProductTrustCard,
  ProjectSummary,
  ServicePrincipal,
  SourceConnection,
  TransformationRun,
  WorkflowTask,
  WorkspaceSummary,
} from "../src/types";

const permissions = [
  "asset.read",
  "asset.write",
  "asset.publish",
  "catalog.read",
  "trust.read",
  "deployment.read",
  "deployment.plan",
  "deployment.apply",
  "deployment.approve",
  "audit.read",
];

const summary: PermissionSummary = {
  principal: {
    subject: "subject-1",
    kind: "user",
    display_name: "Alice Builder",
    groups: ["product-builders"],
    audiences: ["control-plane"],
  },
  profile_registry_version: "1.0",
  profiles: [{ name: "builder", version: "1.0", description: "Author", permissions }],
  permissions,
};

const project: ProjectSummary = {
  id: "p1",
  name: "retail",
  owner: "team",
  description: "Retail analytics platform",
  projectProfile: "builder",
  version: 2,
};
const workspace: WorkspaceSummary = {
  id: "w1",
  projectId: "p1",
  name: "production",
  environment: "production",
  logicalIsolation: true,
};
const principal: ServicePrincipal = {
  name: "product-orders-runtime",
  projectId: "p1",
  purpose: "runtime",
  projectProfile: "runtime",
};
const asset: AssetDefinition = {
  id: "orders-db",
  name: "Orders Database",
  kind: "database",
  workspaceId: "w1",
  owner: "orders-team",
  classification: "internal",
  freshnessSla: "15 minutes",
  schemaVersion: "1.0.0",
  contract: "CONTRACT-ORDERS-DB",
  projectProfile: "viewer",
  servicePrincipal: "product-orders-runtime",
  configuration: { catalog: "platform", schema: "orders", table: "orders" },
};
const card: ProductTrustCard = {
  assetId: "orders-db",
  projectId: "p1",
  workspaceId: "w1",
  name: "Orders Database",
  kind: "database",
  owner: "orders-team",
  lifecycleStatus: "published",
  discoverability: "catalog",
  classification: "internal",
  contract: "CONTRACT-ORDERS-DB",
  schemaVersion: "1.0.0",
  freshnessSla: "15 minutes",
  freshnessStatus: "fresh",
  lastSuccessfulRun: "2026-12-19T19:06:53Z",
  qualityStatus: "passing",
  healthStatus: "healthy",
  trustStatus: "trusted",
  lineage: {},
  provenance: {},
  access: {},
  compatibility: {},
};
const deployments: DeploymentRecord[] = [];

const approvalTask: WorkflowTask = {
  taskId: "task-1",
  processInstanceId: "proc-1",
  processDefinitionKey: "deployment-approval",
  processDefinitionVersion: 1,
  taskDefinitionKey: "approve-deployment",
  name: "Approve deployment",
  status: "open",
  candidateProfiles: ["approver"],
  deploymentId: "dep-1",
  workspaceId: "w1",
  createdAt: "2026-12-19T12:00:30Z",
  rationaleRequired: true,
};

let token: string | null = "token";
let currentSummary: PermissionSummary = summary;
let currentTasks: WorkflowTask[] = [];
let currentDeployments: DeploymentRecord[] = deployments;
let currentAssets: AssetDefinition[] = [asset];
let currentConnections: SourceConnection[] = [];
let currentRuns: IngestionRun[] = [];
let currentTransformations: TransformationRun[] = [];

const api = {
  getPermissions: vi.fn(async () => currentSummary),
  listProjects: vi.fn(async () => [project]),
  getProject: vi.fn(async () => project),
  listWorkspaces: vi.fn(async () => [workspace]),
  listServicePrincipals: vi.fn(async () => [principal]),
  listAssets: vi.fn(async () => currentAssets),
  listCatalogAssets: vi.fn(async () => [card]),
  listWorkspaceDeployments: vi.fn(async () => currentDeployments),
  getDeploymentPlan: vi.fn(async () => {
    throw Object.assign(new Error("not found"), { status: 404 });
  }),
  listWorkflowTasks: vi.fn(async () => currentTasks),
  listAuditEvents: vi.fn(async () => ({ events: [] })),
  createProject: vi.fn(async () => ({ ...project, id: "p2", name: "new-project" })),
  updateProject: vi.fn(async () => project),
  createWorkspace: vi.fn(async () => ({ ...workspace, id: "w2", name: "staging" })),
  createServicePrincipal: vi.fn(async () => principal),
  deleteProject: vi.fn(async () => undefined),
  createAsset: vi.fn(async () => asset),
  updateAsset: vi.fn(async () => asset),
  recordTrustSnapshot: vi.fn(async () => undefined),
  requestDeployment: vi.fn(async () => ({ ...deployments[0], id: "dep-1" })),
  completeWorkflowTask: vi.fn(async () => undefined),
  listDeploymentApprovals: vi.fn(async () => []),
  listWorkflowInstances: vi.fn(async () => []),
  getWorkflowInstance: vi.fn(async () => null),
  claimWorkflowTask: vi.fn(async (taskId: string) => ({ ...approvalTask, taskId })),
  unclaimWorkflowTask: vi.fn(async (taskId: string) => ({ ...approvalTask, taskId })),
  listSourceConnections: vi.fn(async () => currentConnections),
  createSourceConnection: vi.fn(async () => {
    const created: SourceConnection = {
      id: "src-1",
      workspaceId: "w1",
      name: "zava-postgres",
      engine: "postgresql",
      host: "127.0.0.1",
      port: 15433,
      database: "zava",
      schema: "retail",
      username: "postgres",
      secretRef: "secret://control-plane/zava/postgres",
      status: "unvalidated",
      discoveredTables: [],
    };
    currentConnections = [created];
    return created;
  }),
  validateSourceConnection: vi.fn(async (id: string) => {
    currentConnections = currentConnections.map((item) =>
      item.id === id ? { ...item, status: "validated" as const, validatedAt: "2026-12-20T15:30:00Z" } : item,
    );
    return currentConnections[0];
  }),
  discoverSourceConnectionTables: vi.fn(async (id: string) => {
    currentConnections = currentConnections.map((item) =>
      item.id === id
        ? {
            ...item,
            discoveredTables: [
              { schema: "retail", table: "customers" },
              { schema: "retail", table: "orders" },
            ],
          }
        : item,
    );
    return currentConnections[0];
  }),
  listIngestionRuns: vi.fn(async () => currentRuns),
  triggerIngestionRun: vi.fn(async (_workspaceId: string, assetId: string) => {
    const run: IngestionRun = {
      id: "ing-1",
      workspaceId: "w1",
      assetId,
      job: "reconcile_job",
      dagsterRunId: "dagster-run-1",
      status: "triggered",
      rationale: "Load Bronze",
      triggeredBy: "alice",
      createdAt: "2026-12-20T15:30:00Z",
    };
    currentRuns = [run, ...currentRuns];
    return run;
  }),
  listTransformations: vi.fn(async () => currentTransformations),
  validateReport: vi.fn(async (_workspaceId: string, payload: { configuration: Record<string, unknown> }) => ({
    valid: true,
    format: String(payload.configuration.format ?? "dashboard"),
    resource: "grafana_dashboard",
    semanticModel: String(payload.configuration.semanticModel ?? ""),
    dataset: String(payload.configuration.dataset ?? ""),
    refreshSchedule: String(payload.configuration.refreshSchedule ?? ""),
    refreshInterval: "1d",
    metrics: (payload.configuration.metrics as string[]) ?? [],
    dimensions: (payload.configuration.dimensions as string[]) ?? [],
    filters: (payload.configuration.filters as string[]) ?? [],
    panelCount: ((payload.configuration.panels as unknown[]) ?? []).length,
    queryPreview: [
      { title: "Net sales", query: "SELECT MEASURE(zava_sales.net_sales) AS net_sales FROM zava_sales" },
    ],
    message: "Report definition valid.",
  })),
  triggerTransformation: vi.fn(
    async (workspaceId: string, body: { target: "silver" | "gold"; rationale?: string }) => {
      const run: TransformationRun = {
        id: `trf-${body.target}`,
        workspaceId,
        target: body.target,
        job: `zava_${body.target}_transformation`,
        dagsterRunId: `dagster-${body.target}-run`,
        status: "triggered",
        rationale: body.rationale ?? "",
        triggeredBy: "alice",
        createdAt: "2026-12-20T18:55:00Z",
      };
      currentTransformations = [run, ...currentTransformations];
      return run;
    },
  ),
};

vi.mock("../src/api/client", () => ({
  ApiError: class ApiError extends Error {
    status: number;
    constructor(message: string, status = 0) {
      super(message);
      this.status = status;
    }
  },
  createApiClient: () => api,
}));

vi.mock("../src/auth/oidc", () => ({
  createOidcClient: () => ({
    getAccessToken: () => token,
    beginLogin: vi.fn(async () => "http://idp/auth"),
    completeLogin: vi.fn(async () => ({ accessToken: "token" })),
    logout: vi.fn(),
  }),
}));

vi.mock("@xyflow/react", () => ({
  ReactFlowProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
  ReactFlow: ({
    nodes,
    onNodeClick,
    onConnect,
  }: {
    nodes: { id: string; data?: { asset?: AssetDefinition } }[];
    onNodeClick?: (event: unknown, node: { id: string }) => void;
    onConnect?: (connection: { source: string; target: string }) => void;
  }) => (
    <div data-testid="react-flow" data-nodes={nodes.map((node) => node.id).join(",")}>
      {nodes.map((node) => (
        <button key={node.id} type="button" onClick={() => onNodeClick?.({}, node)}>
          {node.id}
        </button>
      ))}
      {nodes.length > 1 && onConnect ? (
        <button
          type="button"
          onClick={() => onConnect({ source: nodes[0].id, target: nodes[1].id })}
        >
          simulate-connect
        </button>
      ) : null}
    </div>
  ),
  Controls: () => <div data-testid="controls" />,
  Handle: () => <span data-testid="handle" />,
  Position: { Left: "left", Right: "right", Top: "top", Bottom: "bottom" },
}));

import App from "../src/App";

async function renderApp() {
  render(<App />);
  await screen.findByRole("navigation", { name: /primary/i });
  await waitFor(() => expect(api.listWorkspaces).toHaveBeenCalled());
  await waitFor(() => expect(api.listAssets).toHaveBeenCalled());
}

describe("App shell", () => {
  beforeEach(() => {
    token = "token";
    currentSummary = summary;
    currentTasks = [];
    currentDeployments = deployments;
    currentAssets = [asset];
    currentConnections = [];
    currentRuns = [];
    currentTransformations = [];
    window.localStorage.clear();
    document.documentElement.setAttribute("data-theme", "optical-prism");
    Object.values(api).forEach((mock) => mock.mockClear());
  });

  afterEach(() => {
    vi.clearAllMocks();
  });

  it("renders the shell with the five sections, breadcrumbs and switchers", async () => {
    await renderApp();
    expect(screen.getByText("Alembic")).toBeInTheDocument();
    const nav = screen.getByRole("navigation", { name: /primary/i });
    for (const label of ["Workspace", "Catalog", "Deployments", "Tasks", "Access"]) {
      expect(within(nav).getByRole("button", { name: new RegExp(label, "i") })).toBeInTheDocument();
    }
    const crumbs = screen.getByRole("navigation", { name: /breadcrumb/i });
    expect(within(crumbs).getByLabelText("Project")).toHaveDisplayValue("retail (team)");
    expect(within(crumbs).getByLabelText("Workspace")).toHaveDisplayValue("production · production");
    expect(within(crumbs).getByText("Workspace")).toBeInTheDocument();
    expect(within(crumbs).getByLabelText("Project")).toHaveValue("p1");
    expect(within(crumbs).getByLabelText("Workspace")).toHaveValue("w1");
    expect(screen.getByRole("complementary", { name: /insight and actions/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: /production/i })).toBeInTheDocument();
  });

  it("switches sections from the navigation rail", async () => {
    await renderApp();
    const nav = screen.getByRole("navigation", { name: /primary/i });
    fireEvent.click(within(nav).getByRole("button", { name: /catalog/i }));
    await waitFor(() =>
      expect(within(nav).getByRole("button", { name: /catalog/i })).toHaveAttribute("aria-current", "page"),
    );
    expect(await screen.findByRole("heading", { level: 1, name: /product catalog/i })).toBeInTheDocument();
    expect(within(screen.getByRole("navigation", { name: /breadcrumb/i })).getByText("Catalog")).toBeInTheDocument();
  });

  it("opens the command palette with Ctrl+K and navigates from it", async () => {
    await renderApp();
    fireEvent.keyDown(document, { key: "k", ctrlKey: true });
    const palette = await screen.findByRole("dialog", { name: /command palette/i });
    expect(palette).toBeInTheDocument();
    fireEvent.change(within(palette).getByRole("textbox"), { target: { value: "deployments" } });
    fireEvent.keyDown(document, { key: "Enter" });
    await waitFor(() => expect(screen.queryByRole("dialog", { name: /command palette/i })).not.toBeInTheDocument());
    const nav = screen.getByRole("navigation", { name: /primary/i });
    expect(within(nav).getByRole("button", { name: /deployments/i })).toHaveAttribute("aria-current", "page");
  });

  it("switches the theme from the palette", async () => {
    await renderApp();
    fireEvent.keyDown(document, { key: "k", ctrlKey: true });
    const palette = await screen.findByRole("dialog", { name: /command palette/i });
    fireEvent.click(within(palette).getByRole("option", { name: /mission control/i }));
    expect(document.documentElement.dataset.theme).toBe("mission-control");
    await waitFor(() => expect(screen.queryByRole("dialog", { name: /command palette/i })).not.toBeInTheDocument());
  });

  it("jumps between sections with the g shortcuts", async () => {
    await renderApp();
    fireEvent.keyDown(document, { key: "g" });
    fireEvent.keyDown(document, { key: "t" });
    const nav = screen.getByRole("navigation", { name: /primary/i });
    await waitFor(() =>
      expect(within(nav).getByRole("button", { name: /tasks/i })).toHaveAttribute("aria-current", "page"),
    );
  });

  it("creates a project from the dialog", async () => {
    await renderApp();
    fireEvent.click(screen.getByRole("button", { name: /new project/i }));
    const dialog = await screen.findByRole("dialog", { name: "New project" });
    fireEvent.change(within(dialog).getByLabelText("Project name"), { target: { value: "new-project" } });
    fireEvent.change(within(dialog).getByLabelText("Project owner"), { target: { value: "team" } });
    fireEvent.click(within(dialog).getByRole("button", { name: /create project/i }));
    await waitFor(() =>
      expect(api.createProject).toHaveBeenCalledWith({
        name: "new-project",
        owner: "team",
        description: "",
        projectProfile: "viewer",
      }),
    );
  });

  it("shows exactly one primary action in the rail", async () => {
    await renderApp();
    const rail = screen.getByRole("complementary", { name: /insight and actions/i });
    const primaries = within(rail)
      .getAllByRole("button")
      .filter((button) => button.classList.contains("cp-button-primary"));
    expect(primaries).toHaveLength(1);
    expect(primaries[0]).toHaveTextContent(/add asset/i);
  });

  it("requests a deployment from the rail dialog", async () => {
    await renderApp();
    const nav = screen.getByRole("navigation", { name: /primary/i });
    fireEvent.click(within(nav).getByRole("button", { name: /deployments/i }));
    const rail = screen.getByRole("complementary", { name: /insight and actions/i });
    const requestPlan = within(rail).getByRole("button", { name: /request plan/i });
    expect(requestPlan).toHaveClass("cp-button-primary");
    fireEvent.click(requestPlan);
    const dialog = await screen.findByRole("dialog", { name: "Request plan" });
    fireEvent.change(within(dialog).getByLabelText("Rationale"), {
      target: { value: "rollout the orders table" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: /submit request/i }));
    await waitFor(() =>
      expect(api.requestDeployment).toHaveBeenCalledWith("w1", {
        action: "plan",
        rationale: "rollout the orders table",
      }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Request plan" })).not.toBeInTheDocument());
  });

  it("keeps denied deployment actions visible with the reason", async () => {
    currentSummary = {
      ...summary,
      profiles: [],
      permissions: ["asset.read", "catalog.read", "deployment.read"],
    };
    await renderApp();
    const nav = screen.getByRole("navigation", { name: /primary/i });
    fireEvent.click(within(nav).getByRole("button", { name: /deployments/i }));
    const rail = screen.getByRole("complementary", { name: /insight and actions/i });
    const requestPlan = within(rail).getByRole("button", { name: /request plan/i });
    expect(requestPlan).toBeDisabled();
    expect(requestPlan.getAttribute("title")).toMatch(/requires deployment.plan/i);
    expect(within(rail).getByRole("button", { name: /request apply/i })).toBeDisabled();
    expect(within(rail).getByRole("button", { name: /request rollback/i })).toBeDisabled();
    expect(screen.getByText("Read-only")).toBeInTheDocument();
  });

  it("approves a task from the task detail", async () => {
    currentTasks = [approvalTask];
    await renderApp();
    const nav = screen.getByRole("navigation", { name: /primary/i });
    fireEvent.click(within(nav).getByRole("button", { name: /tasks/i }));
    const detail = await screen.findByRole("region", { name: /task detail/i });
    fireEvent.change(within(detail).getByLabelText("Decision rationale"), {
      target: { value: "looks good" },
    });
    fireEvent.click(within(detail).getByRole("button", { name: /^approve$/i }));
    await waitFor(() =>
      expect(api.completeWorkflowTask).toHaveBeenCalledWith("task-1", {
        decision: "approve",
        rationale: "looks good",
      }),
    );
    // The decision trail reads the largest audit window the API allows.
    expect(api.listAuditEvents).toHaveBeenCalledWith(200);
  });

  it("registers a principal and deletes a project from dialogs", async () => {
    await renderApp();
    const nav = screen.getByRole("navigation", { name: /primary/i });
    fireEvent.click(within(nav).getByRole("button", { name: /access/i }));
    const rail = screen.getByRole("complementary", { name: /insight and actions/i });
    fireEvent.click(within(rail).getByRole("button", { name: /register principal/i }));
    const register = await screen.findByRole("dialog", { name: "Register service principal" });
    fireEvent.change(within(register).getByLabelText("Service principal name"), {
      target: { value: "product-orders-deploy" },
    });
    fireEvent.click(within(register).getByRole("button", { name: /^register principal$/i }));
    await waitFor(() =>
      expect(api.createServicePrincipal).toHaveBeenCalledWith("p1", {
        name: "product-orders-deploy",
        purpose: "deploy",
        projectProfile: "deployer",
      }),
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "Register service principal" })).not.toBeInTheDocument(),
    );

    fireEvent.click(within(rail).getByRole("button", { name: /delete project/i }));
    const teardown = await screen.findByRole("dialog", { name: "Delete project" });
    fireEvent.click(within(teardown).getByRole("button", { name: /confirm delete/i }));
    await waitFor(() => expect(api.deleteProject).toHaveBeenCalledWith("p1"));
  });


  it("claims a workflow task from the inbox", async () => {
    currentTasks = [{ ...approvalTask, planHash: "p".repeat(64), planSummary: "apply plan" }];
    await renderApp();
    const nav = screen.getByRole("navigation", { name: /primary/i });
    fireEvent.click(within(nav).getByRole("button", { name: /tasks/i }));
    const taskButton = await screen.findByRole("button", { name: /approve deployment/i });
    fireEvent.click(taskButton);
    const claim = await screen.findByRole("button", { name: /claim task/i });
    fireEvent.click(claim);
    await waitFor(() =>
      expect(api.claimWorkflowTask).toHaveBeenCalledWith("task-1"),
    );
  });
  it("shows the login screen without a session", async () => {
    token = null;
    render(<App />);
    expect(await screen.findByRole("heading", { level: 1, name: "Alembic Control Plane" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /sign in with oidc/i })).toBeInTheDocument();
    expect(screen.queryByRole("navigation", { name: /primary/i })).not.toBeInTheDocument();
  });

  it("transitions from OIDC callback login to the authenticated shell without a hooks-order error", async () => {
    token = null;
    window.history.replaceState({}, "", "/callback?code=test-code&state=test-state");
    try {
      render(<App />);
      expect(
        await screen.findByRole("navigation", { name: /primary/i }),
      ).toBeInTheDocument();
      expect(screen.getByText("Alembic")).toBeInTheDocument();
    } finally {
      window.history.replaceState({}, "", "/");
    }
  });

  it("creates and edits a project with a description and profile guidance", async () => {
    await renderApp();
    const rail = screen.getByRole("complementary", { name: /insight and actions/i });
    expect(within(rail).getByText("Retail analytics platform")).toBeInTheDocument();
    fireEvent.click(within(rail).getByRole("button", { name: /edit project/i }));
    const edit = await screen.findByRole("dialog", { name: "Edit project" });
    expect(within(edit).getByLabelText("Project description")).toHaveValue("Retail analytics platform");
    fireEvent.change(within(edit).getByLabelText("Project description"), {
      target: { value: "Updated description" },
    });
    fireEvent.click(within(edit).getByRole("button", { name: /save project/i }));
    await waitFor(() =>
      expect(api.updateProject).toHaveBeenCalledWith("p1", {
        name: "retail",
        owner: "team",
        description: "Updated description",
        projectProfile: "builder",
      }),
    );

    fireEvent.click(screen.getByRole("button", { name: /new project/i }));
    const dialog = await screen.findByRole("dialog", { name: "New project" });
    expect(within(dialog).getByRole("note")).toHaveTextContent(/access rule/i);
    fireEvent.change(within(dialog).getByLabelText("Project name"), { target: { value: "new-project" } });
    fireEvent.change(within(dialog).getByLabelText("Project owner"), { target: { value: "team" } });
    fireEvent.change(within(dialog).getByLabelText("Project description"), {
      target: { value: "Retail analytics platform for Zava DIY." },
    });
    fireEvent.change(within(dialog).getByLabelText("Project profile"), { target: { value: "builder" } });
    expect(within(dialog).getByRole("note")).toHaveTextContent(/restrictive/i);
    fireEvent.click(within(dialog).getByRole("button", { name: /create project/i }));
    await waitFor(() =>
      expect(api.createProject).toHaveBeenCalledWith({
        name: "new-project",
        owner: "team",
        description: "Retail analytics platform for Zava DIY.",
        projectProfile: "builder",
      }),
    );
  });

  it("exposes full asset metadata controls, kind-specific pipeline config and edits assets with clean payloads", async () => {
    await renderApp();
    fireEvent.click(screen.getByRole("button", { name: /add asset/i }));
    const dialog = await screen.findByRole("dialog", { name: /New database asset/i });
    for (const label of [
      "Description",
      "Classification",
      "Layer",
      "Source system",
      "Lifecycle",
      "Contract",
      "Schema version",
      "Freshness SLA",
      "Trust quality declaration",
      "Source connection reference",
    ]) {
      expect(within(dialog).getByLabelText(label)).toBeInTheDocument();
    }
    fireEvent.change(within(dialog).getByLabelText("Asset id"), { target: { value: "zava-bronze" } });
    fireEvent.change(within(dialog).getByLabelText("Asset name"), { target: { value: "Zava Bronze" } });
    fireEvent.change(within(dialog).getByLabelText("Description"), {
      target: { value: "Bronze raw lakehouse asset" },
    });
    fireEvent.change(within(dialog).getByLabelText("Classification"), { target: { value: "confidential" } });
    fireEvent.change(within(dialog).getByLabelText("Layer"), { target: { value: "bronze" } });
    fireEvent.change(within(dialog).getByLabelText("Source system"), { target: { value: "zava-postgres" } });
    fireEvent.change(within(dialog).getByLabelText("Lifecycle"), { target: { value: "published" } });
    fireEvent.change(within(dialog).getByLabelText("Contract"), { target: { value: "CONTRACT-ZAVA-BRONZE" } });
    fireEvent.change(within(dialog).getByLabelText("Schema version"), { target: { value: "1.0.0" } });
    fireEvent.change(within(dialog).getByLabelText("Freshness SLA"), { target: { value: "30 minutes" } });
    fireEvent.change(within(dialog).getByLabelText("Trust quality declaration"), {
      target: { value: "warn-only" },
    });
    fireEvent.change(within(dialog).getByLabelText("Source connection reference"), {
      target: { value: "secret://control-plane/zava/postgres" },
    });
    fireEvent.change(within(dialog).getByLabelText("Asset catalog"), { target: { value: "platform" } });
    fireEvent.change(within(dialog).getByLabelText("Asset schema"), { target: { value: "zava_bronze" } });
    fireEvent.change(within(dialog).getByLabelText("Asset table"), { target: { value: "raw" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Save asset" }));
    await waitFor(() => expect(api.createAsset).toHaveBeenCalled());
    const [, created] = api.createAsset.mock.calls[0] as unknown as [string, AssetDefinition];
    expect(created).toMatchObject({
      id: "zava-bronze",
      name: "Zava Bronze",
      description: "Bronze raw lakehouse asset",
      classification: "confidential",
      layer: "bronze",
      contract: "CONTRACT-ZAVA-BRONZE",
      schemaVersion: "1.0.0",
      freshnessSla: "30 minutes",
      configuration: {
        catalog: "platform",
        schema: "zava_bronze",
        table: "raw",
        connection_ref: "secret://control-plane/zava/postgres",
      },
      trust: {
        status: "published",
        lineage: { sourceSystem: "zava-postgres" },
        quality: { deploymentGate: "warn-only" },
      },
    });

    currentAssets = [
      {
        ...asset,
        description: "Original",
        layer: "platform",
        version: 3,
        projectId: "p1",
        provenance: { provider: "github" },
        createdAt: "2026-12-20T10:00:00Z",
        updatedAt: "2026-12-20T10:00:00Z",
      } as AssetDefinition,
    ];
    cleanup();
    await renderApp();
    fireEvent.click(await screen.findByRole("button", { name: "orders-db" }));
    const rail = screen.getByRole("complementary", { name: /insight and actions/i });
    fireEvent.click(within(rail).getByRole("button", { name: /edit asset/i }));
    const editDialog = await screen.findByRole("dialog", { name: /Edit database asset/i });
    fireEvent.change(within(editDialog).getByLabelText("Description"), {
      target: { value: "Updated description" },
    });
    fireEvent.click(within(editDialog).getByRole("button", { name: "Save asset" }));
    await waitFor(() => expect(api.updateAsset).toHaveBeenCalled());
    const [id, payload, version] = api.updateAsset.mock.calls[0] as unknown as [
      string,
      Record<string, unknown>,
      number,
    ];
    expect(id).toBe("orders-db");
    expect(version).toBe(3);
    expect(payload).toMatchObject({
      id: "orders-db",
      description: "Updated description",
      layer: "platform",
      links: [],
    });
    for (const serverField of ["projectId", "provenance", "version", "createdAt", "updatedAt"]) {
      expect(payload).not.toHaveProperty(serverField);
    }

    fireEvent.click(screen.getByRole("button", { name: "Pipeline" }));
    const pipelineDialog = await screen.findByRole("dialog", { name: /New pipeline asset/i });
    for (const pattern of [/orchestrator/i, /job/i, /schedule/i, /engine/i, /inputs/i, /outputs/i]) {
      expect(within(pipelineDialog).getByLabelText(pattern)).toBeInTheDocument();
    }
  });

  it("creates canvas links using only schema-allowed asset fields", async () => {
    const raw = {
      ...asset,
      id: "raw-trips-db",
      name: "Raw Trips DB",
      version: 4,
      projectId: "p1",
      provenance: { provider: "github" },
      createdAt: "2026-12-20T10:00:00Z",
      updatedAt: "2026-12-20T10:00:00Z",
    } as AssetDefinition;
    currentAssets = [asset, raw];
    await renderApp();
    fireEvent.click(screen.getByRole("button", { name: "simulate-connect" }));
    await waitFor(() => expect(api.updateAsset).toHaveBeenCalled());
    const [id, payload] = api.updateAsset.mock.calls[0] as unknown as [
      string,
      Record<string, unknown>,
    ];
    expect(id).toBe("raw-trips-db");
    expect(payload.links).toEqual([
      {
        role: "source",
        targetAssetId: "orders-db",
        protocol: "iceberg-rest",
        dataClassification: "internal",
      },
    ]);
    for (const serverField of ["projectId", "provenance", "version", "createdAt", "updatedAt"]) {
      expect(payload).not.toHaveProperty(serverField);
    }
  });

  it("manages governed source connections and triggers governed pipeline ingestion", async () => {
    const pipelineAsset: AssetDefinition = {
      ...asset,
      id: "zava-ingestion",
      name: "Zava Ingestion",
      kind: "pipeline",
      configuration: {
        orchestrator: "dagster",
        job: "reconcile_job",
        schedule: "0 6 * * *",
        engine: "spark",
        inputs: ["platform.zava_bronze.raw"],
        outputs: ["platform.zava_silver.raw"],
      },
    };
    currentAssets = [asset, pipelineAsset];
    await renderApp();
    const rail = screen.getByRole("complementary", { name: /insight and actions/i });
    fireEvent.click(within(rail).getByRole("button", { name: /source connections/i }));
    const sourceDialog = await screen.findByRole("dialog", { name: "Source connections" });
    fireEvent.change(within(sourceDialog).getByLabelText("Source connection name"), {
      target: { value: "zava-postgres" },
    });
    fireEvent.change(within(sourceDialog).getByLabelText("Source engine"), {
      target: { value: "postgresql" },
    });
    fireEvent.change(within(sourceDialog).getByLabelText("Source host"), { target: { value: "127.0.0.1" } });
    fireEvent.change(within(sourceDialog).getByLabelText("Source port"), { target: { value: "15433" } });
    fireEvent.change(within(sourceDialog).getByLabelText("Source database"), { target: { value: "zava" } });
    fireEvent.change(within(sourceDialog).getByLabelText("Source schema"), { target: { value: "retail" } });
    fireEvent.change(within(sourceDialog).getByLabelText("Source username"), { target: { value: "postgres" } });
    fireEvent.change(within(sourceDialog).getByLabelText("Secret reference"), {
      target: { value: "secret://control-plane/zava/postgres" },
    });
    fireEvent.click(within(sourceDialog).getByRole("button", { name: "Save connection" }));
    await waitFor(() =>
      expect(api.createSourceConnection).toHaveBeenCalledWith("w1", {
        name: "zava-postgres",
        engine: "postgresql",
        host: "127.0.0.1",
        port: 15433,
        database: "zava",
        schema: "retail",
        username: "postgres",
        secretRef: "secret://control-plane/zava/postgres",
      }),
    );
    fireEvent.click(await within(sourceDialog).findByRole("button", { name: "Validate connection" }));
    await waitFor(() => expect(api.validateSourceConnection).toHaveBeenCalledWith("src-1"));
    fireEvent.click(await within(sourceDialog).findByRole("button", { name: "Discover tables" }));
    await waitFor(() => expect(api.discoverSourceConnectionTables).toHaveBeenCalledWith("src-1"));
    expect(await within(sourceDialog).findByText(/retail\.orders/)).toBeInTheDocument();
    fireEvent.click(within(sourceDialog).getByRole("button", { name: "Close" }));

    fireEvent.click(screen.getByRole("button", { name: "zava-ingestion" }));
    fireEvent.click(within(rail).getByRole("button", { name: /trigger pipeline run/i }));
    const runDialog = await screen.findByRole("dialog", { name: "Trigger pipeline run" });
    fireEvent.change(within(runDialog).getByLabelText("Ingestion rationale"), {
      target: { value: "Load Bronze" },
    });
    fireEvent.click(within(runDialog).getByRole("button", { name: "Run pipeline" }));
    await waitFor(() =>
      expect(api.triggerIngestionRun).toHaveBeenCalledWith("w1", "zava-ingestion", {
        rationale: "Load Bronze",
      }),
    );
  });

  it("refreshes tasks automatically while the inbox is open", async () => {
    currentTasks = [];
    await renderApp();
    const nav = screen.getByRole("navigation", { name: /primary/i });
    fireEvent.click(within(nav).getByRole("button", { name: /tasks/i }));
    await screen.findByRole("heading", { level: 1, name: /task inbox/i });
    api.listWorkflowTasks.mockClear();
    currentTasks = [approvalTask];
    fireEvent(window, new Event("focus"));
    await waitFor(() => expect(api.listWorkflowTasks).toHaveBeenCalled());
    expect(await screen.findByRole("button", { name: /approve deployment/i })).toBeInTheDocument();
  });

  it("does not fetch deployments for a builder without deployment.read", async () => {
    currentSummary = {
      ...summary,
      permissions: ["asset.read", "catalog.read", "trust.read", "asset.write", "asset.publish"],
    };
    await renderApp();
    expect(api.listWorkspaceDeployments).not.toHaveBeenCalled();
  });

  it("opens Transformations and triggers Silver/Gold jobs with run history", async () => {
    await renderApp();
    const rail = screen.getByRole("complementary", { name: /insight and actions/i });
    fireEvent.click(within(rail).getByRole("button", { name: /transformations/i }));
    const dialog = await screen.findByRole("dialog", { name: "Transformations" });
    expect(within(dialog).getByText(/no transformation runs recorded/i)).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText("Transformation rationale"), {
      target: { value: "Build Zava Silver" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Run Silver transformation" }));
    await waitFor(() =>
      expect(api.triggerTransformation).toHaveBeenCalledWith("w1", {
        target: "silver",
        rationale: "Build Zava Silver",
      }),
    );
    expect(await within(dialog).findByText("zava_silver_transformation")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Run Gold transformation" }));
    await waitFor(() =>
      expect(api.triggerTransformation).toHaveBeenCalledWith("w1", {
        target: "gold",
        rationale: "",
      }),
    );
    expect(await within(dialog).findByText("zava_gold_transformation")).toBeInTheDocument();
  });

  it("exposes report dataset, metrics, dimensions, panels, filters and query preview validation", async () => {
    await renderApp();
    fireEvent.click(screen.getByRole("button", { name: /add asset/i }));
    const dialog = await screen.findByRole("dialog", { name: /New database asset/i });
    fireEvent.change(within(dialog).getByLabelText("Kind"), { target: { value: "report" } });
    for (const label of [
      "Report semantic model",
      "Report refresh schedule",
      "Report format",
      "Report audience",
      "Report dataset",
      "Report dimensions",
      "Report metrics or measures",
      "Report panels or visuals",
      "Report filters",
      "Report query preview",
    ]) {
      expect(within(dialog).getByLabelText(label)).toBeInTheDocument();
    }
    fireEvent.change(within(dialog).getByLabelText("Report dataset"), {
      target: { value: "platform.zava_gold.fact_sales" },
    });
    fireEvent.change(within(dialog).getByLabelText("Report metrics or measures"), {
      target: { value: "net_sales, gross_profit" },
    });
    fireEvent.change(within(dialog).getByLabelText("Report dimensions"), {
      target: { value: "store_name, month" },
    });
    fireEvent.change(within(dialog).getByLabelText("Report filters"), {
      target: { value: "store=West, category" },
    });
    fireEvent.change(within(dialog).getByLabelText("Report panels or visuals"), {
      target: { value: "Net sales | stat | net_sales\nSales by store | bar | net_sales | store_name" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: /validate.*preview/i }));
    await waitFor(() => expect(api.validateReport).toHaveBeenCalledWith("w1", expect.objectContaining({
      configuration: expect.objectContaining({
        dataset: "platform.zava_gold.fact_sales",
        metrics: ["net_sales", "gross_profit"],
        dimensions: ["store_name", "month"],
        filters: ["store=West", "category"],
      }),
    })));
    await waitFor(() =>
      expect(
        (within(dialog).getByLabelText("Report query preview") as HTMLTextAreaElement).value,
      ).toContain("MEASURE(zava_sales.net_sales)"),
    );
  });
});
