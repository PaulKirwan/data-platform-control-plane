import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { AssetDefinition } from "../src/types";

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

import { AssetNode } from "../src/components/AssetNode";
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
    expect(screen.getByRole("heading", { name: /topology/i })).toBeInTheDocument();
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
