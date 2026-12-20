import { describe, expect, it } from "vitest";

import type { AssetDefinition } from "../src/types";
import { toAssetWritePayload } from "../src/model/assetPayload";

describe("toAssetWritePayload", () => {
  it("keeps schema fields and strips server-managed fields", () => {
    const serverAsset = {
      id: "zava-silver",
      name: "Zava Silver",
      description: "Silver layer",
      kind: "database",
      layer: "silver",
      workspaceId: "ws-1",
      owner: "zava-analytics",
      classification: "internal",
      freshnessSla: "30 minutes",
      schemaVersion: "1.0.0",
      contract: "CONTRACT-ZAVA-SILVER",
      projectProfile: "viewer",
      servicePrincipal: "product-analytics-runtime",
      configuration: { catalog: "platform", schema: "zava_silver", table: "layer" },
      links: [
        {
          role: "source",
          targetAssetId: "zava-bronze",
          protocol: "iceberg-rest",
          dataClassification: "internal",
        },
      ],
      trust: {
        status: "draft",
        discoverability: "catalog",
        quality: {
          checks: [{ id: "not-null", description: "keys", severity: "error" }],
          quarantineTarget: "platform.quarantine",
          deploymentGate: "block-deploy",
        },
        lineage: { mode: "declared-links", sourceSystem: "zava-postgres" },
        compatibility: {
          schemaCompatibility: "backward",
          deprecationPolicy: "90 days",
          breakingChangeApproval: "project-owner",
        },
        observability: {
          healthChecks: ["health"],
          freshnessMetric: "freshness",
          alertRoute: "platform-alerts",
        },
        support: { contact: "team", runbook: "runbook" },
      },
      version: 3,
      projectId: "p1",
      provenance: { provider: "github" },
      createdAt: "2026-12-20T10:00:00Z",
      updatedAt: "2026-12-20T10:00:00Z",
    } as AssetDefinition;

    const payload = toAssetWritePayload(serverAsset) as unknown as Record<string, unknown>;
    expect(payload).toMatchObject({
      id: "zava-silver",
      name: "Zava Silver",
      description: "Silver layer",
      layer: "silver",
      workspaceId: "ws-1",
      configuration: { catalog: "platform", schema: "zava_silver", table: "layer" },
      links: [{ role: "source", targetAssetId: "zava-bronze" }],
    });
    for (const field of ["version", "projectId", "provenance", "createdAt", "updatedAt"]) {
      expect(payload).not.toHaveProperty(field);
    }
  });
});
