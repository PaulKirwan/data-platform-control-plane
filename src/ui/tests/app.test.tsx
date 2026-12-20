// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type {
  AssetDefinition,
  DeploymentRecord,
  PermissionSummary,
  ProductTrustCard,
  ProjectSummary,
  ServicePrincipal,
  WorkflowTask,
  WorkspaceSummary,
} from "../src/types";

const permissions = [
  "asset.read",
  "asset.write",
  "asset.publish",
  "catalog.read",
  "trust.read",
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

const project: ProjectSummary = { id: "p1", name: "retail", owner: "team", projectProfile: "builder" };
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
  configuration: {},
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

const api = {
  getPermissions: vi.fn(async () => currentSummary),
  listProjects: vi.fn(async () => [project]),
  listWorkspaces: vi.fn(async () => [workspace]),
  listServicePrincipals: vi.fn(async () => [principal]),
  listAssets: vi.fn(async () => [asset]),
  listCatalogAssets: vi.fn(async () => [card]),
  listWorkspaceDeployments: vi.fn(async () => currentDeployments),
  getDeploymentPlan: vi.fn(async () => {
    throw Object.assign(new Error("not found"), { status: 404 });
  }),
  listWorkflowTasks: vi.fn(async () => currentTasks),
  listAuditEvents: vi.fn(async () => ({ events: [] })),
  createProject: vi.fn(async () => ({ ...project, id: "p2", name: "new-project" })),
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
  ReactFlow: ({ nodes }: { nodes: { id: string }[] }) => (
    <div data-testid="react-flow" data-nodes={nodes.map((node) => node.id).join(",")} />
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
      expect(api.createProject).toHaveBeenCalledWith({ name: "new-project", owner: "team", projectProfile: "viewer" }),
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
});
