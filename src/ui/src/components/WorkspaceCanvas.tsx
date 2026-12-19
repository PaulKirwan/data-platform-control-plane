// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS
// @arch-rel: REL-CANVAS-API-01
// @arch-rel: REL-BUILDER-CANVAS-01
import { Controls, ReactFlow, ReactFlowProvider } from "@xyflow/react";
import type { NodeProps } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useMemo, useState } from "react";
import type { ComponentType } from "react";
import { AssetNode } from "./AssetNode";
import {
  ASSET_KINDS,
  buildCanvasGraph,
  createAssetDraft,
  linkFromConnection,
} from "../model/workspaceModel";
import { hasPermission, PERMISSIONS } from "../model/permissions";
import type { AssetDefinition, AssetKind, AssetLink } from "../types";

export interface WorkspaceCanvasProps {
  workspaceId: string;
  assets: AssetDefinition[];
  permissions: readonly string[] | null | undefined;
  loading?: boolean;
  error?: string | null;
  onAssetCreate?: (asset: AssetDefinition) => void | Promise<void>;
  onLinkCreate?: (ownerAssetId: string, link: AssetLink) => void | Promise<void>;
}

// Custom node renderer for the "asset" node type emitted by buildCanvasGraph.
const NODE_TYPES = { asset: AssetNode as unknown as ComponentType<NodeProps> };

const KIND_LABELS: Record<AssetKind, string> = {
  database: "Database",
  stream: "Stream",
  logging: "Logging",
  report: "Report",
  web_interface: "Web Interface",
  pipeline: "Pipeline",
  component: "Component",
  agent_tool: "Agent Tool",
};

export function WorkspaceCanvas({
  workspaceId,
  assets,
  permissions,
  loading = false,
  error = null,
  onAssetCreate,
  onLinkCreate,
}: WorkspaceCanvasProps) {
  const [actionError, setActionError] = useState<string | null>(null);
  const canWrite = hasPermission(permissions, PERMISSIONS.writeAsset);
  const graph = useMemo(() => buildCanvasGraph(assets), [assets]);
  const existingIds = useMemo(
    () => new Set(assets.map((asset) => asset.id)),
    [assets],
  );

  async function handleCreate(kind: AssetKind) {
    setActionError(null);
    const draft = createAssetDraft(kind, workspaceId, existingIds);
    try {
      await onAssetCreate?.(draft);
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "Asset creation failed");
    }
  }

  async function handleConnect(connection: { source?: string | null; target?: string | null }) {
    setActionError(null);
    if (!connection.source || !connection.target) {
      return;
    }
    try {
      const result = linkFromConnection({
        source: connection.source,
        target: connection.target,
      });
      await onLinkCreate?.(result.ownerAssetId, result.link);
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "Link creation failed");
    }
  }

  return (
    <section aria-labelledby="workspace-canvas-heading" className="cp-panel">
      <header className="cp-panel-header">
        <div>
          <h2 id="workspace-canvas-heading">Workspace canvas</h2>
          <p className="cp-muted">
            Workspace <code>{workspaceId}</code> · {assets.length} asset
            {assets.length === 1 ? "" : "s"}
          </p>
        </div>
        {canWrite ? (
          <div className="cp-palette" role="group" aria-label="Add asset">
            {ASSET_KINDS.map((kind) => (
              <button
                key={kind}
                type="button"
                className="cp-button cp-button-secondary"
                onClick={() => void handleCreate(kind)}
              >
                {KIND_LABELS[kind]}
              </button>
            ))}
          </div>
        ) : (
          <span className="cp-badge cp-badge-muted">Read-only workspace</span>
        )}
      </header>

      {loading ? (
        <p role="status" className="cp-muted">
          Loading workspace…
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="cp-alert">
          {error}
        </p>
      ) : null}

      {actionError ? (
        <p role="alert" className="cp-alert">
          {actionError}
        </p>
      ) : null}

      {assets.length === 0 && !loading ? (
        <p className="cp-empty">
          No assets in this workspace yet.{" "}
          {canWrite ? "Add one from the palette to start the topology." : "Ask a builder to add assets."}
        </p>
      ) : (
        <div className="cp-canvas canvas-dot-grid" data-testid="workspace-canvas">
          <ReactFlowProvider>
            <ReactFlow
              nodeTypes={NODE_TYPES}
              nodes={graph.nodes}
              edges={graph.edges.map((edge) => ({
                ...edge,
                label: edge.label,
              }))}
              onConnect={(connection) => void handleConnect(connection)}
              fitView
              fitViewOptions={{ maxZoom: 1, padding: 0.2 }}
              nodesDraggable={canWrite}
              nodesConnectable={canWrite}
              elementsSelectable
            >
              <Controls />
            </ReactFlow>
          </ReactFlowProvider>
        </div>
      )}
    </section>
  );
}
