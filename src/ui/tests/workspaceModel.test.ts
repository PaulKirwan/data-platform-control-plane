import { describe, expect, it } from "vitest";
import {
  buildCanvasGraph,
  createAssetDraft,
  layoutPositions,
  linkFromConnection,
  validateWorkspaceLinks,
  type AssetDefinition,
} from "../src/model/workspaceModel";

const asset = (id: string, kind: AssetDefinition["kind"] = "database", links: AssetDefinition["links"] = []): AssetDefinition => ({
  id,
  name: `Asset ${id}`,
  kind,
  workspaceId: "ws-1",
  owner: "orders-team",
  classification: "internal",
  freshnessSla: "15 minutes",
  schemaVersion: "1.0.0",
  contract: `CONTRACT-${id.toUpperCase()}`,
  projectProfile: "viewer",
  servicePrincipal: "product-runtime",
  configuration: {},
  links,
  trust: {
    status: "draft",
    discoverability: "catalog",
    quality: { checks: [{ id: "not-null", description: "non-null", severity: "error" }], quarantineTarget: "quarantine.orders", deploymentGate: "block-deploy" },
    lineage: { mode: "declared-links", sourceSystem: "control-plane" },
    compatibility: { schemaCompatibility: "backward", deprecationPolicy: "90 days notice", breakingChangeApproval: "project-owner" },
    observability: { healthChecks: ["api /health"], freshnessMetric: "metric", alertRoute: "platform-alerts" },
    support: { contact: "team@example.test", runbook: "docs/runbook.md" },
  },
});

describe("workspace graph model", () => {
  it("leaves room between columns for edge labels", () => {
    const positions = layoutPositions([asset("alpha"), asset("beta"), asset("gamma")]);
    const xs = Object.values(positions).map((position) => position.x).sort((left, right) => left - right);
    expect(xs[1] - xs[0]).toBeGreaterThanOrEqual(360);
  });

  it("lays out positions deterministically by sorted asset id", () => {
    const a = asset("zeta");
    const b = asset("alpha");
    const first = layoutPositions([a, b]);
    const second = layoutPositions([b, a]);
    expect(first).toEqual(second);
    expect(first.alpha.x).toBeLessThan(first.zeta.x + 1000);
    expect(first.alpha).not.toEqual(first.zeta);
  });

  it("builds source/destination edges from asset links", () => {
    const raw = asset("raw-trips");
    const orders = asset("orders-db", "database", [
      { role: "source", targetAssetId: "raw-trips", protocol: "iceberg-rest", dataClassification: "internal" },
      { role: "destination", targetAssetId: "report-db", protocol: "jdbc" },
    ]);
    const graph = buildCanvasGraph([orders, raw]);
    expect(graph.nodes.map((node) => node.id)).toEqual(["orders-db", "raw-trips"]);
    const sourceEdge = graph.edges.find((edge) => edge.id.includes("source"));
    expect(sourceEdge).toMatchObject({ source: "raw-trips", target: "orders-db" });
    expect(sourceEdge?.label).toContain("source:iceberg-rest");
    const destinationEdge = graph.edges.find((edge) => edge.id.includes("destination"));
    expect(destinationEdge).toMatchObject({ source: "orders-db", target: "report-db" });
  });

  it("maps connections to links owned by the target asset with role source", () => {
    const result = linkFromConnection({ source: "raw-trips", target: "orders-db" });
    expect(result).toEqual({
      ownerAssetId: "orders-db",
      link: { role: "source", targetAssetId: "raw-trips", protocol: "iceberg-rest", dataClassification: "internal" },
    });
    expect(() => linkFromConnection({ source: "a", target: "a" })).toThrow(/self/i);
  });

  it("validates dangling, self and duplicate workspace links", () => {
    const good = [asset("a"), asset("b", "database", [{ role: "source", targetAssetId: "a" }])];
    expect(validateWorkspaceLinks(good)).toEqual([]);
    const bad = [
      asset("a", "database", [{ role: "source", targetAssetId: "a" }]),
      asset("b", "database", [
        { role: "source", targetAssetId: "missing" },
        { role: "source", targetAssetId: "missing" },
      ]),
    ];
    const errors = validateWorkspaceLinks(bad);
    expect(errors.length).toBeGreaterThanOrEqual(2);
    expect(errors.join(" ")).toMatch(/self/);
    expect(errors.join(" ")).toMatch(/missing/);
  });

  it("creates unique draft assets with kind-specific configuration and draft trust", () => {
    const kinds: AssetDefinition["kind"][] = [
      "database", "stream", "logging", "report", "web_interface", "pipeline", "component", "agent_tool",
    ];
    const existingIds = new Set<string>();
    const assets = kinds.map((kind) => {
      const draft = createAssetDraft(kind, "ws-1", existingIds);
      existingIds.add(draft.id);
      return draft;
    });
    expect(new Set(assets.map((item) => item.id)).size).toBe(8);
    expect(assets.map((item) => item.kind)).toEqual(kinds);
    expect(assets.find((item) => item.kind === "agent_tool")?.configuration.readOnly).toBe(true);
    for (const item of assets) {
      expect(item.workspaceId).toBe("ws-1");
      expect(item.trust?.status).toBe("draft");
    }
  });
});

