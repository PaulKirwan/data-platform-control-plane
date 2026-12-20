// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS
// @arch-rel: REL-CANVAS-API-01
// @arch-rel: REL-CANVAS-API-05
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { AssetDefinition, ProductTrustCard } from "../src/types";
import { CatalogView } from "../src/views/CatalogView";
import { WorkspaceView } from "../src/views/WorkspaceView";

vi.mock("@xyflow/react", () => ({
  ReactFlowProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
  ReactFlow: ({
    nodes,
    onNodeClick,
  }: {
    nodes: { id: string; selected?: boolean }[];
    onNodeClick?: (event: unknown, node: { id: string }) => void;
  }) => (
    <div data-testid="react-flow" data-nodes={nodes.map((node) => node.id).join(",")}>
      {nodes.map((node) => (
        <button
          key={node.id}
          type="button"
          data-testid={`node-${node.id}`}
          data-selected={String(Boolean(node.selected))}
          onClick={() => onNodeClick?.({}, node)}
        >
          {node.id}
        </button>
      ))}
    </div>
  ),
  Controls: () => <div data-testid="controls" />,
  Handle: ({ type }: { type: string }) => <span data-testid={`handle-${type}`} />,
  Position: { Left: "left", Right: "right", Top: "top", Bottom: "bottom" },
}));

const asset: AssetDefinition = {
  id: "orders-db",
  name: "Orders Database",
  kind: "database",
  workspaceId: "ws-1",
  owner: "orders-team",
  classification: "internal",
  freshnessSla: "15 minutes",
  schemaVersion: "1.0.0",
  contract: "CONTRACT-ORDERS-DB",
  projectProfile: "viewer",
  servicePrincipal: "product-orders-runtime",
  configuration: { catalog: "unity", schema: "orders", table: "orders" },
  links: [{ role: "source", targetAssetId: "raw-trips-db", protocol: "iceberg-rest", dataClassification: "internal" }],
};

const rawAsset: AssetDefinition = {
  ...asset,
  id: "raw-trips-db",
  name: "Raw Trips Database",
  links: [],
};

const card: ProductTrustCard = {
  assetId: "orders-db",
  projectId: "proj-1",
  workspaceId: "ws-1",
  name: "Orders Database",
  description: "Governed orders table",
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
  layer: "silver",
  lineage: {
    declaredLinks: ["source:raw-trips-db"],
    runtimeUpstream: ["raw-trips-db"],
    provenanceFields: ["trip_id"],
    sourceSystem: "zava-postgres",
    mode: "both",
  },
  quality: {
    deploymentGate: "block-deploy",
    quarantineTarget: "platform.quarantine.orders",
    checks: [{ id: "not-null", description: "keys populated", severity: "error" }],
  },
  provenance: { provider: "github", repository: "org/repo", manifestPath: "projects/orders.yaml", commitSha: "abc123", deploymentId: "dep-1" },
  access: { projectProfile: "viewer", discoverability: "catalog" },
  compatibility: { schemaCompatibility: "backward", deprecationPolicy: "90 days notice", breakingChangeApproval: "project-owner" },
  support: { contact: "orders-team", runbook: "runbooks/orders" },
};

describe("WorkspaceView", () => {
  const props = {
    workspaceName: "production",
    assets: [asset, rawAsset],
    card,
    appliedAssetIds: [] as string[],
    selectedAssetId: null as string | null,
    onSelectAsset: vi.fn(),
    permissions: ["asset.read", "asset.write"],
    onAddAsset: vi.fn(),
    onCreateLink: vi.fn(),
  };

  it("shows the workspace header and the empty state without assets", () => {
    render(<WorkspaceView {...props} assets={[]} card={null} />);
    expect(screen.getByRole("heading", { level: 1, name: "production" })).toBeInTheDocument();
    expect(screen.getByText(/no assets in this workspace yet/i)).toBeInTheDocument();
  });

  it("shows the selected asset with its distillation rail, status and details", () => {
    render(<WorkspaceView {...props} selectedAssetId="orders-db" />);
    expect(screen.getByRole("heading", { level: 1, name: "Orders Database" })).toBeInTheDocument();
    const rail = screen.getByRole("list", { name: /distillation/i });
    expect(within(rail).getAllByRole("listitem")).toHaveLength(4);
    expect(within(rail).getByRole("listitem", { name: /RAW done/i })).toBeInTheDocument();
    expect(within(rail).getByRole("listitem", { name: /DERIVED current/i })).toBeInTheDocument();
    expect(screen.getByText("trusted")).toBeInTheDocument();
    const detail = screen.getByRole("region", { name: /asset details/i });
    expect(within(detail).getByText("orders-team")).toBeInTheDocument();
    expect(within(detail).getByText("CONTRACT-ORDERS-DB")).toBeInTheDocument();
    expect(within(detail).getByText("product-orders-runtime")).toBeInTheDocument();
    const links = within(detail).getByRole("table", { name: /declared links/i });
    expect(within(links).getByText("raw-trips-db")).toBeInTheDocument();
    expect(within(links).getByText("iceberg-rest")).toBeInTheDocument();
  });

  it("marks the selected node and reports node clicks", () => {
    const onSelectAsset = vi.fn();
    render(<WorkspaceView {...props} selectedAssetId="orders-db" onSelectAsset={onSelectAsset} />);
    expect(screen.getByTestId("node-orders-db")).toHaveAttribute("data-selected", "true");
    expect(screen.getByTestId("node-raw-trips-db")).toHaveAttribute("data-selected", "false");
    fireEvent.click(screen.getByTestId("node-raw-trips-db"));
    expect(onSelectAsset).toHaveBeenCalledWith("raw-trips-db");
  });

  it("shows a pending rail and no status without a trust observation", () => {
    render(<WorkspaceView {...props} selectedAssetId="orders-db" card={null} />);
    const rail = screen.getByRole("list", { name: /distillation/i });
    expect(within(rail).getByRole("listitem", { name: /CURATED pending/i })).toBeInTheDocument();
    expect(within(rail).getByRole("listitem", { name: /DERIVED pending/i })).toBeInTheDocument();
    expect(screen.queryByText("trusted")).not.toBeInTheDocument();
  });

  it("announces a workspace error", () => {
    render(<WorkspaceView {...props} error="workspace failed to load" />);
    expect(screen.getByRole("alert")).toHaveTextContent("workspace failed to load");
  });
});

describe("CatalogView", () => {
  const second: ProductTrustCard = { ...card, assetId: "raw-trips-db", name: "Raw Trips Database", trustStatus: "draft" };

  it("lists products, marks the selection and filters by search", () => {
    render(<CatalogView cards={[card, second]} />);
    const list = screen.getByRole("list", { name: /products/i });
    const items = within(list).getAllByRole("button");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(items[1]);
    expect(items[1]).toHaveAttribute("aria-pressed", "true");
    fireEvent.change(screen.getByLabelText(/search products/i), { target: { value: "raw" } });
    expect(within(screen.getByRole("list", { name: /products/i })).getAllByRole("button")).toHaveLength(1);
    fireEvent.change(screen.getByLabelText(/search products/i), { target: { value: "zzz" } });
    expect(screen.getByText(/no products match/i)).toBeInTheDocument();
  });

  it("renders the trust card with the status matrix and the information tables", () => {
    render(<CatalogView cards={[card]} />);
    const matrix = screen.getByRole("group", { name: /status matrix/i });
    for (const label of ["Trust", "Freshness", "Quality", "Health"]) {
      expect(within(matrix).getByText(label)).toBeInTheDocument();
    }
    expect(within(matrix).getByText("trusted")).toBeInTheDocument();
    expect(within(matrix).getByText("healthy")).toBeInTheDocument();
    const fields = screen.getByRole("table", { name: /product facts/i });
    expect(within(fields).getByText("internal")).toBeInTheDocument();
    expect(within(fields).getByText("silver")).toBeInTheDocument();
    expect(within(fields).getByText("block-deploy")).toBeInTheDocument();
    expect(within(fields).getByText("CONTRACT-ORDERS-DB · 1.0.0")).toBeInTheDocument();
    expect(within(fields).getByText("2026-12-19T19:06:53Z")).toBeInTheDocument();
    const lineage = screen.getByRole("table", { name: /lineage/i });
    expect(within(lineage).getByText("source:raw-trips-db")).toBeInTheDocument();
    expect(within(lineage).getByText("zava-postgres")).toBeInTheDocument();
    const provenance = screen.getByRole("table", { name: /git and deployment provenance/i });
    expect(within(provenance).getByText("org/repo")).toBeInTheDocument();
    const access = screen.getByRole("table", { name: /access and compatibility/i });
    expect(within(access).getByText("backward")).toBeInTheDocument();
    expect(screen.getByRole("table", { name: /support/i })).toBeInTheDocument();
  });

  it("shows errors with retry and the loading state", () => {
    const onRetry = vi.fn();
    const { rerender } = render(<CatalogView cards={[]} error="catalog failed" onRetry={onRetry} />);
    expect(screen.getByRole("alert")).toHaveTextContent("catalog failed");
    fireEvent.click(screen.getByRole("button", { name: /retry/i }));
    expect(onRetry).toHaveBeenCalled();
    rerender(<CatalogView cards={[]} loading />);
    expect(screen.getByRole("status")).toHaveTextContent(/loading/i);
  });
});
