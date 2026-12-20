// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS
// @arch-rel: REL-CANVAS-API-01
import type { AssetDefinition, AssetKind, AssetLink, AssetTrustDeclaration } from "../types";
export type { AssetDefinition } from "../types";

export interface CanvasPosition {
  x: number;
  y: number;
}

export interface CanvasNode {
  id: string;
  type: "asset";
  position: CanvasPosition;
  data: { asset: AssetDefinition };
}

export interface CanvasEdge {
  id: string;
  source: string;
  target: string;
  label: string;
  data: { ownerAssetId: string; link: AssetLink };
}

export const ASSET_KINDS: AssetKind[] = [
  "database",
  "stream",
  "logging",
  "report",
  "web_interface",
  "pipeline",
  "component",
  "agent_tool",
];

export const DEFAULT_CONFIGURATIONS: Record<AssetKind, Record<string, unknown>> = {
  database: { catalog: "unity", schema: "draft", table: "draft", format: "iceberg" },
  stream: { topic: "draft-topic", retention: "7 days", partitions: 1, cleanupPolicy: "delete" },
  logging: { dataset: "platform.draft", retention: "30 days", redactionPolicy: "standard" },
  report: {
    semanticModel: "zava_sales",
    dataset: "platform.zava_gold.fact_sales",
    refreshSchedule: "0 6 * * *",
    format: "dashboard",
    audience: "executives",
    metrics: ["net_sales"],
    dimensions: ["store_name"],
    filters: ["category"],
    panels: [{ title: "Net sales", visual: "stat", metric: "net_sales" }],
  },
  web_interface: { route: "/draft", authProfile: "oidc-pkce", framework: "react" },
  pipeline: {
    orchestrator: "dagster",
    job: "draft_job",
    schedule: "0 6 * * *",
    engine: "spark",
    inputs: [],
    outputs: [],
  },
  component: { runtime: "python", entrypoint: "draft.app:app", replicas: 1 },
  agent_tool: { toolName: "draft-tool", readOnly: true, maxRows: 1000, timeoutSeconds: 30 },
};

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

export function defaultConfiguration(kind: AssetKind): Record<string, unknown> {
  return { ...DEFAULT_CONFIGURATIONS[kind] };
}

export function draftTrust(): AssetTrustDeclaration {
  return {
    status: "draft",
    discoverability: "catalog",
    quality: {
      checks: [{ id: "not-null", description: "Required columns are populated", severity: "error" }],
      quarantineTarget: "quarantine.draft",
      deploymentGate: "block-deploy",
    },
    lineage: { mode: "declared-links", sourceSystem: "control-plane" },
    compatibility: {
      schemaCompatibility: "backward",
      deprecationPolicy: "90 days notice and consumer notification",
      breakingChangeApproval: "project-owner",
    },
    observability: {
      healthChecks: ["serving-api /health"],
      freshnessMetric: "job.last_success_timestamp",
      alertRoute: "platform-alerts",
    },
    support: { contact: "data-platform-team@example.test", runbook: "docs/runbooks/draft.md" },
  };
}

export function createAssetDraft(
  kind: AssetKind,
  workspaceId: string,
  existingIds: ReadonlySet<string> = new Set(),
): AssetDefinition {
  let counter = 1;
  let id = `${kind.replace(/_/g, "-")}-${counter}`;
  while (existingIds.has(id)) {
    counter += 1;
    id = `${kind.replace(/_/g, "-")}-${counter}`;
  }
  const label = KIND_LABELS[kind];
  return {
    id,
    name: `New ${label} ${counter}`,
    description: `Draft ${label.toLowerCase()} asset created on the workspace canvas`,
    kind,
    layer: "platform",
    workspaceId,
    owner: "platform-team",
    classification: "internal",
    freshnessSla: "15 minutes",
    schemaVersion: "0.1.0",
    contract: `CONTRACT-DRAFT-${kind.toUpperCase().replace(/_/g, "-")}`,
    projectProfile: "viewer",
    servicePrincipal: "product-runtime",
    configuration: { ...DEFAULT_CONFIGURATIONS[kind] },
    links: [],
    trust: draftTrust(),
  };
}

export function layoutPositions(assets: AssetDefinition[]): Record<string, CanvasPosition> {
  const sorted = [...assets].sort((left, right) => left.id.localeCompare(right.id));
  const positions: Record<string, CanvasPosition> = {};
  sorted.forEach((asset, index) => {
    positions[asset.id] = {
      x: 40 + (index % 3) * 360, // room for the edge label between 230px nodes
      y: 40 + Math.floor(index / 3) * 180,
    };
  });
  return positions;
}

export function assetToNode(asset: AssetDefinition, position: CanvasPosition): CanvasNode {
  return { id: asset.id, type: "asset", position, data: { asset } };
}

export function buildCanvasGraph(
  assets: AssetDefinition[],
  extraLinks: Record<string, AssetLink[]> = {},
): { nodes: CanvasNode[]; edges: CanvasEdge[] } {
  const positions = layoutPositions(assets);
  const sorted = [...assets].sort((left, right) => left.id.localeCompare(right.id));
  const nodes = sorted.map((asset) => assetToNode(asset, positions[asset.id]));
  const edges: CanvasEdge[] = [];
  for (const asset of sorted) {
    const links = [...(asset.links ?? []), ...(extraLinks[asset.id] ?? [])];
    for (const link of links) {
      const isSource = link.role === "source";
      edges.push({
        id: `edge-${asset.id}-${link.role}-${link.targetAssetId}`,
        source: isSource ? link.targetAssetId : asset.id,
        target: isSource ? asset.id : link.targetAssetId,
        label: `${link.role}:${link.protocol ?? "link"}`,
        data: { ownerAssetId: asset.id, link },
      });
    }
  }
  return { nodes, edges };
}

export function linkFromConnection(
  connection: { source: string; target: string },
  defaults: Pick<AssetLink, "protocol" | "dataClassification"> = {
    protocol: "iceberg-rest",
    dataClassification: "internal",
  },
): { ownerAssetId: string; link: AssetLink } {
  if (connection.source === connection.target) {
    throw new Error("Cannot create a self link between an asset and itself");
  }
  return {
    ownerAssetId: connection.target,
    link: {
      role: "source",
      targetAssetId: connection.source,
      protocol: defaults.protocol,
      dataClassification: defaults.dataClassification,
    },
  };
}

export function validateWorkspaceLinks(assets: AssetDefinition[]): string[] {
  const errors: string[] = [];
  const ids = new Set(assets.map((asset) => asset.id));
  for (const asset of assets) {
    const seen = new Set<string>();
    for (const link of asset.links ?? []) {
      if (link.targetAssetId === asset.id) {
        errors.push(`${asset.id}: self link is not allowed`);
      }
      if (!ids.has(link.targetAssetId)) {
        errors.push(`${asset.id}: dangling link target ${link.targetAssetId} is missing`);
      }
      const key = `${link.role}:${link.targetAssetId}`;
      if (seen.has(key)) {
        errors.push(`${asset.id}: duplicate ${key} link`);
      }
      seen.add(key);
    }
  }
  return errors;
}
