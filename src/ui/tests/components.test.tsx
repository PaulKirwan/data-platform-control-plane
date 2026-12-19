import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type {
  AssetDefinition,
  DeploymentPlan,
  DeploymentRecord,
  PermissionSummary,
  ProductTrustCard,
  WorkflowTask,
} from "../src/types";

vi.mock("@xyflow/react", () => ({
  ReactFlowProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
  ReactFlow: ({
    nodes,
    edges,
    onConnect,
    nodeTypes,
    fitViewOptions,
  }: {
    nodes: { id: string; data: { asset: AssetDefinition } }[];
    edges: unknown[];
    onConnect: (connection: { source: string; target: string }) => void;
    nodeTypes?: Record<string, unknown>;
    fitViewOptions?: { maxZoom?: number };
  }) => (
    <div
      data-testid="react-flow"
      data-nodes={nodes.map((node) => node.id).join(",")}
      data-edges={edges.length}
      data-nodetypes={Object.keys(nodeTypes ?? {}).join(",")}
      data-maxzoom={String(fitViewOptions?.maxZoom ?? "")}
    >
      <button
        type="button"
        onClick={() =>
          onConnect({ source: nodes[0].id, target: nodes[1].id })
        }
      >
        simulate-connect
      </button>
    </div>
  ),
  Background: () => <div data-testid="background" />,
  Controls: () => <div data-testid="controls" />,
  Handle: ({ type }: { type: string }) => <span data-testid={`handle-${type}`} />,
  Position: { Left: "left", Right: "right", Top: "top", Bottom: "bottom" },
}));

import { AccessView } from "../src/components/AccessView";
import { AssetNode } from "../src/components/AssetNode";
import { CatalogTrustCard } from "../src/components/CatalogTrustCard";
import { DeploymentPreview } from "../src/components/DeploymentPreview";
import { TaskInbox } from "../src/components/TaskInbox";
import { WorkspaceCanvas } from "../src/components/WorkspaceCanvas";

const asset = (id: string, links: AssetDefinition["links"] = []): AssetDefinition => ({
  id,
  name: `Asset ${id}`,
  kind: "database",
  workspaceId: "ws-1",
  owner: "orders-team",
  classification: "internal",
  freshnessSla: "15 minutes",
  schemaVersion: "1.0.0",
  contract: `CONTRACT-${id.toUpperCase()}`,
  projectProfile: "viewer",
  servicePrincipal: "product-runtime",
  configuration: { catalog: "unity", schema: "orders", table: id },
  links,
});

describe("AssetNode", () => {
  it("renders the asset name, kind, owner and id", () => {
    render(<AssetNode data={{ asset: asset("orders-db") }} />);
    expect(screen.getByTestId("asset-node")).toBeInTheDocument();
    expect(screen.getByText("Asset orders-db")).toBeInTheDocument();
    expect(screen.getByText("database")).toBeInTheDocument();
    expect(screen.getByText("orders-team")).toBeInTheDocument();
    expect(screen.getByText("orders-db")).toBeInTheDocument();
  });

  it("marks the selected node and renders nothing without an asset", () => {
    const { rerender } = render(<AssetNode data={{ asset: asset("orders-db") }} selected />);
    expect(screen.getByTestId("asset-node")).toHaveClass("is-selected");
    rerender(<AssetNode data={{}} />);
    expect(screen.queryByTestId("asset-node")).not.toBeInTheDocument();
  });
});

describe("WorkspaceCanvas", () => {
  it("uses the dot-grid canvas instead of a library background", () => {
    render(
      <WorkspaceCanvas
        workspaceId="ws-1"
        assets={[asset("orders-db")]}
        permissions={["asset.read"]}
      />,
    );
    expect(screen.getByTestId("workspace-canvas")).toHaveClass("canvas-dot-grid");
    expect(screen.queryByTestId("background")).not.toBeInTheDocument();
  });

  it("registers the asset node type so nodes render their asset", () => {
    render(
      <WorkspaceCanvas
        workspaceId="ws-1"
        assets={[asset("orders-db")]}
        permissions={["asset.read"]}
      />,
    );
    expect(screen.getByTestId("react-flow").getAttribute("data-nodetypes")).toBe("asset");
    expect(screen.getByTestId("react-flow").getAttribute("data-maxzoom")).toBe("1");
  });

  it("renders graph, creates drafts from palette and links connections", () => {
    const onAssetCreate = vi.fn();
    const onLinkCreate = vi.fn();
    const assets = [
      asset("orders-db", [{ role: "source", targetAssetId: "raw-trips" }]),
      asset("raw-trips"),
    ];
    render(
      <WorkspaceCanvas
        workspaceId="ws-1"
        assets={assets}
        permissions={["asset.write", "asset.read"]}
        onAssetCreate={onAssetCreate}
        onLinkCreate={onLinkCreate}
      />,
    );
    expect(screen.getByTestId("react-flow").getAttribute("data-nodes")).toBe(
      "orders-db,raw-trips",
    );
    expect(screen.getByTestId("react-flow").getAttribute("data-edges")).toBe("1");
    expect(screen.getByRole("heading", { name: /workspace canvas/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /database/i }));
    expect(onAssetCreate).toHaveBeenCalledTimes(1);
    const draft = onAssetCreate.mock.calls[0][0] as AssetDefinition;
    expect(draft.kind).toBe("database");
    expect(draft.workspaceId).toBe("ws-1");
    fireEvent.click(screen.getByRole("button", { name: "simulate-connect" }));
    expect(onLinkCreate).toHaveBeenCalledWith("raw-trips", {
      role: "source",
      targetAssetId: "orders-db",
      protocol: "iceberg-rest",
      dataClassification: "internal",
    });
  });

  it("hides creation controls for read-only users and shows errors", () => {
    render(
      <WorkspaceCanvas
        workspaceId="ws-1"
        assets={[asset("orders-db")]}
        permissions={["asset.read"]}
        error="workspace failed to load"
      />,
    );
    expect(screen.queryByRole("button", { name: /database/i })).not.toBeInTheDocument();
    expect(screen.getByText(/read-only/i)).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("workspace failed to load");
  });
});

const card = (overrides: Partial<ProductTrustCard> = {}): ProductTrustCard => ({
  assetId: "orders-db",
  projectId: "proj-1",
  workspaceId: "ws-1",
  name: "Orders Database",
  description: "Governed orders data product",
  kind: "database",
  owner: "orders-team",
  lifecycleStatus: "published",
  discoverability: "catalog",
  classification: "internal",
  contract: "CONTRACT-ORDERS-DB",
  schemaVersion: "1.0.0",
  freshnessSla: "15 minutes",
  freshnessStatus: "fresh",
  lastSuccessfulRun: "2026-12-19T11:58:00Z",
  qualityStatus: "passing",
  healthStatus: "healthy",
  trustStatus: "trusted",
  lineage: {
    declaredLinks: ["source:raw-trips"],
    runtimeUpstream: ["raw-trips"],
    provenanceFields: ["trip_id"],
  },
  provenance: {
    provider: "github",
    repository: "org/orders",
    manifestPath: "control-plane/project.yaml",
    commitSha: "a".repeat(40),
    deploymentId: "dep-1",
  },
  access: { projectProfile: "viewer", discoverability: "catalog" },
  compatibility: {
    schemaCompatibility: "backward",
    deprecationPolicy: "90 days notice",
    breakingChangeApproval: "project-owner",
  },
  ...overrides,
});

describe("CatalogTrustCard", () => {
  it("renders explicit trust statuses, provenance and filters by search", () => {
    render(
      <CatalogTrustCard
        cards={[
          card(),
          card({
            assetId: "stale-db",
            name: "Stale Database",
            owner: "analytics-team",
            trustStatus: "untrusted",
            freshnessStatus: "stale",
            qualityStatus: "failing",
            healthStatus: "degraded",
          }),
        ]}
      />,
    );
    expect(screen.getByText("Orders Database")).toBeInTheDocument();
    expect(screen.getByText(/trusted/i)).toBeInTheDocument();
    expect(screen.getByText(/fresh/i)).toBeInTheDocument();
    expect(screen.getByText(/passing/i)).toBeInTheDocument();
    expect(screen.getByText(/healthy/i)).toBeInTheDocument();
    expect(screen.getByText(/github/i)).toBeInTheDocument();
    expect(screen.getByText(/source:raw-trips/i)).toBeInTheDocument();
    expect(screen.getByText(/backward/i)).toBeInTheDocument();
    const search = screen.getByLabelText(/search products/i);
    fireEvent.change(search, { target: { value: "stale" } });
    expect(screen.queryByText("Orders Database")).not.toBeInTheDocument();
    expect(screen.getByText("Stale Database")).toBeInTheDocument();
    expect(screen.getByText(/untrusted/i)).toBeInTheDocument();
    expect(screen.getByText(/stale/i)).toBeInTheDocument();
  });

  it("renders loading, error and empty states with retry", async () => {
    const onRetry = vi.fn();
    const { rerender } = render(
      <CatalogTrustCard cards={[]} loading={true} />,
    );
    expect(screen.getByRole("status")).toHaveTextContent(/loading catalog/i);
    rerender(
      <CatalogTrustCard cards={[]} error="catalog unavailable" onRetry={onRetry} />,
    );
    expect(screen.getByRole("alert")).toHaveTextContent("catalog unavailable");
    fireEvent.click(screen.getByRole("button", { name: /retry/i }));
    expect(onRetry).toHaveBeenCalled();
    rerender(<CatalogTrustCard cards={[]} />);
    expect(screen.getByText(/no products match/i)).toBeInTheDocument();
  });
});

const deployment: DeploymentRecord = {
  id: "dep-1",
  workspaceId: "ws-1",
  action: "apply",
  status: "awaiting_approval",
  initiator: "deployer-user",
  executedAs: "product-orders-deploy",
  createdAt: "2026-12-19T12:00:00Z",
  updatedAt: "2026-12-19T12:01:00Z",
  rationale: "initial rollout",
  sourceCommit: "a".repeat(40),
  sourceRepository: "org/orders",
  sourceManifestPath: "control-plane/project.yaml",
  processInstanceId: "proc-1",
  version: 2,
};

const plan: DeploymentPlan = {
  deploymentId: "dep-1",
  workspaceId: "ws-1",
  planHash: "p".repeat(64),
  steps: [
    { stepId: "step-00-orders-db", assetId: "orders-db", operation: "create" },
    { stepId: "step-01-raw-trips", assetId: "raw-trips", operation: "noop" },
  ],
  gateResult: { allowed: true, reasons: [], warnings: ["health is degraded"] },
  summary: "apply plan for ws-1: 1 create, 0 update, 1 noop",
  createdAt: "2026-12-19T12:02:00Z",
  updatedAt: "2026-12-19T12:02:00Z",
};

describe("DeploymentPreview", () => {
  it("shows deployment/plan details and gates action controls by permission", () => {
    const onPlanRequest = vi.fn();
    const onApplyRequest = vi.fn();
    const { rerender } = render(
      <DeploymentPreview
        deployment={deployment}
        plan={plan}
        approvals={[
          {
            approverSubject: "approver-user",
            decision: "approved",
            rationale: "reviewed",
          },
        ]}
        permissions={["deployment.read", "deployment.plan", "deployment.apply"]}
        onPlanRequest={onPlanRequest}
        onApplyRequest={onApplyRequest}
      />,
    );
    expect(screen.getByText(/awaiting_approval/i)).toBeInTheDocument();
    expect(screen.getByText(/p{20}/)).toBeInTheDocument();
    expect(screen.getByText(/orders-db/i)).toBeInTheDocument();
    expect(screen.getByText(/health is degraded/i)).toBeInTheDocument();
    expect(screen.getByText(/approver-user/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /request plan/i }));
    expect(onPlanRequest).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /request apply/i }));
    expect(onApplyRequest).toHaveBeenCalled();

    rerender(
      <DeploymentPreview
        deployment={deployment}
        plan={null}
        permissions={["deployment.read"]}
      />,
    );
    expect(screen.queryByRole("button", { name: /request plan/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /request apply/i })).not.toBeInTheDocument();
    expect(screen.getByText(/no plan available/i)).toBeInTheDocument();
  });
});

const task: WorkflowTask = {
  taskId: "task-1",
  processInstanceId: "proc-1",
  processDefinitionKey: "deployment-approval",
  processDefinitionVersion: 1,
  taskDefinitionKey: "approveDeployment",
  name: "Approve deployment",
  status: "open",
  candidateProfiles: ["approver"],
  deploymentId: "dep-1",
  workspaceId: "ws-1",
  createdAt: "2026-12-19T12:00:00Z",
  rationaleRequired: true,
};

describe("TaskInbox", () => {
  it("requires rationale for rejection and submits decisions", async () => {
    const onDecision = vi.fn().mockResolvedValue(undefined);
    render(<TaskInbox tasks={[task]} onDecision={onDecision} />);
    expect(screen.getByText(/deployment-approval/i)).toBeInTheDocument();
    expect(screen.getByText(/v1/i)).toBeInTheDocument();
    expect(screen.getByText(/dep-1/i)).toBeInTheDocument();
    const reject = screen.getByRole("button", { name: /reject/i });
    expect(reject).toBeDisabled();
    const rationale = screen.getByLabelText(/rationale for approve deployment/i);
    fireEvent.change(rationale, { target: { value: "quality gate failed" } });
    expect(reject).toBeEnabled();
    fireEvent.click(reject);
    await waitFor(() =>
      expect(onDecision).toHaveBeenCalledWith("task-1", "reject", "quality gate failed"),
    );
    fireEvent.click(screen.getByRole("button", { name: /^approve$/i }));
    await waitFor(() =>
      expect(onDecision).toHaveBeenCalledWith("task-1", "approve", "quality gate failed"),
    );
  });

  it("renders loading, error and empty states", () => {
    const { rerender } = render(<TaskInbox tasks={[]} loading={true} />);
    expect(screen.getByRole("status")).toHaveTextContent(/loading tasks/i);
    rerender(<TaskInbox tasks={[]} error="tasks unavailable" />);
    expect(screen.getByRole("alert")).toHaveTextContent("tasks unavailable");
    rerender(<TaskInbox tasks={[]} />);
    expect(screen.getByText(/no workflow tasks/i)).toBeInTheDocument();
  });
});

describe("AccessView", () => {
  it("renders read-only principal profiles, permissions and service principal names", () => {
    const summary: PermissionSummary = {
      principal: {
        subject: "alice",
        kind: "user",
        display_name: "Alice",
        groups: ["product-builders"],
        audiences: ["control-plane"],
      },
      profile_registry_version: "1.0",
      profiles: [
        {
          name: "builder",
          version: "1.0",
          description: "Builder profile",
          permissions: ["asset.read", "asset.write"],
        },
      ],
      permissions: ["asset.read", "asset.write"],
    };
    render(
      <AccessView
        summary={summary}
        servicePrincipals={[
          { name: "product-orders-runtime", purpose: "runtime", projectProfile: "runtime" },
        ]}
      />,
    );
    expect(screen.getByText("Alice")).toBeInTheDocument();
    expect(screen.getByText(/product-builders/i)).toBeInTheDocument();
    expect(screen.getByText(/builder/i)).toBeInTheDocument();
    expect(screen.getByText(/asset.write/i)).toBeInTheDocument();
    expect(screen.getByText("product-orders-runtime")).toBeInTheDocument();
    expect(screen.getByText(/read-only/i)).toBeInTheDocument();
    expect(screen.queryByText(/client_secret/i)).not.toBeInTheDocument();
  });
});
