// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import { describe, expect, it } from "vitest";

import { assetStages, deploymentStages } from "../src/model/dikw";
import { describeAsset, describeWorkspace } from "../src/model/insight";
import { statusTone } from "../src/model/status";
import type {
  AssetDefinition,
  DeploymentPlan,
  DeploymentRecord,
  ProductTrustCard,
  WorkflowTask,
} from "../src/types";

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
  configuration: {},
};

const card = (overrides: Partial<ProductTrustCard> = {}): ProductTrustCard => ({
  assetId: "orders-db",
  projectId: "proj-1",
  workspaceId: "ws-1",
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
  ...overrides,
});

const deployment = (overrides: Partial<DeploymentRecord> = {}): DeploymentRecord => ({
  id: "dep-1",
  workspaceId: "ws-1",
  action: "apply",
  status: "awaiting_approval",
  initiator: "alice@data-platform.local",
  createdAt: "2026-12-19T19:05:00Z",
  ...overrides,
});

const plan = (overrides: Partial<DeploymentPlan> = {}): DeploymentPlan => ({
  deploymentId: "dep-1",
  workspaceId: "ws-1",
  planHash: "hash",
  steps: [],
  gateResult: { allowed: true },
  createdAt: "2026-12-19T19:05:00Z",
  updatedAt: "2026-12-19T19:05:00Z",
  ...overrides,
});

const task = (overrides: Partial<WorkflowTask> = {}): WorkflowTask => ({
  taskId: "task-1",
  processInstanceId: "proc-1",
  processDefinitionKey: "deployment-approval",
  processDefinitionVersion: 1,
  taskDefinitionKey: "approve",
  name: "Approve apply",
  status: "open",
  deploymentId: "dep-1",
  createdAt: "2026-12-19T19:06:00Z",
  ...overrides,
});

describe("status tone", () => {
  it("maps known status words to tones and defaults to muted", () => {
    expect(statusTone("trusted")).toBe("ok");
    expect(statusTone("fresh")).toBe("ok");
    expect(statusTone("succeeded")).toBe("ok");
    expect(statusTone("trusted-with-warnings")).toBe("warn");
    expect(statusTone("stale")).toBe("warn");
    expect(statusTone("awaiting_approval")).toBe("warn");
    expect(statusTone("untrusted")).toBe("error");
    expect(statusTone("failing")).toBe("error");
    expect(statusTone("unknown")).toBe("muted");
    expect(statusTone("draft")).toBe("muted");
    expect(statusTone("something-else")).toBe("muted");
  });
});

describe("asset distillation stages", () => {
  it("marks data done and leaves later stages pending without signals", () => {
    const stages = assetStages({ asset });
    expect(stages.map((stage) => [stage.id, stage.state])).toEqual([
      ["raw", "done"],
      ["curated", "pending"],
      ["derived", "pending"],
      ["actioned", "pending"],
    ]);
  });

  it("reaches derived as the current stage for a trusted, fresh, healthy asset", () => {
    const stages = assetStages({ asset, card: card() });
    expect(stages.map((stage) => stage.state)).toEqual(["done", "done", "current", "pending"]);
    expect(stages[2].tone).toBe("ok");
  });

  it("flags warnings and failures on the stage that carries the signal", () => {
    const warning = assetStages({ asset, card: card({ trustStatus: "trusted-with-warnings" }) });
    expect(warning[2]).toMatchObject({ state: "current", tone: "warn" });
    const failing = assetStages({ asset, card: card({ qualityStatus: "failing" }) });
    expect(failing[1]).toMatchObject({ state: "current", tone: "error" });
    const untrusted = assetStages({ asset, card: card({ trustStatus: "untrusted" }) });
    expect(untrusted[2]).toMatchObject({ state: "current", tone: "error" });
  });

  it("never claims a stage without a signal", () => {
    const unknown = assetStages({ asset, card: card({ freshnessStatus: "unknown", healthStatus: "unknown" }) });
    expect(unknown[2].state).toBe("pending");
    expect(unknown[2].tone).toBe("muted");
  });

  it("marks actioned done only when an applied deployment names the asset", () => {
    const applied = assetStages({ asset, card: card(), appliedAssetIds: ["orders-db"] });
    expect(applied.map((stage) => stage.state)).toEqual(["done", "done", "done", "done"]);
    const other = assetStages({ asset, card: card(), appliedAssetIds: ["raw-trips-db"] });
    expect(other[3].state).toBe("pending");
  });
});

describe("deployment lifecycle stages", () => {
  it("walks planned, gated, approved and applied from API facts", () => {
    const planned = deploymentStages({ deployment: deployment({ action: "plan", status: "planned" }) });
    expect(planned.map((stage) => stage.state)).toEqual(["current", "pending", "pending", "pending"]);

    const gated = deploymentStages({ deployment: deployment(), plan: plan() });
    expect(gated.map((stage) => stage.state)).toEqual(["done", "current", "pending", "pending"]);

    const blocked = deploymentStages({ deployment: deployment(), plan: plan({ gateResult: { allowed: false, reasons: ["trust"] } }) });
    expect(blocked[1]).toMatchObject({ state: "current", tone: "error" });

    const approved = deploymentStages({ deployment: deployment(), plan: plan(), tasks: [task({ status: "completed" })] });
    expect(approved.map((stage) => stage.state)).toEqual(["done", "done", "current", "pending"]);

    const applied = deploymentStages({ deployment: deployment({ status: "succeeded" }), plan: plan(), tasks: [task({ status: "completed" })] });
    expect(applied.map((stage) => stage.state)).toEqual(["done", "done", "done", "done"]);
  });

  it("keeps approval pending while a task is open", () => {
    const stages = deploymentStages({ deployment: deployment(), plan: plan(), tasks: [task()] });
    expect(stages[2].state).toBe("pending");
  });
});

describe("insight text", () => {
  it("states missing observations instead of guessing", () => {
    const insight = describeAsset({ asset });
    expect(insight.tone).toBe("muted");
    expect(insight.sentences.join(" ")).toMatch(/no trust observation/i);
    expect(insight.signals.every((signal) => signal.value === "unknown")).toBe(true);
  });

  it("summarises a trusted asset with its signals", () => {
    const insight = describeAsset({ asset, card: card() });
    expect(insight.tone).toBe("ok");
    expect(insight.sentences.join(" ")).toMatch(/trusted/i);
    expect(insight.signals.map((signal) => signal.label)).toEqual(["Trust", "Freshness", "Quality", "Health"]);
    expect(insight.sentences.join(" ")).not.toMatch(/confidence/i);
  });

  it("names the weak signal", () => {
    const insight = describeAsset({ asset, card: card({ healthStatus: "degraded" }) });
    expect(insight.tone).toBe("warn");
    expect(insight.sentences.join(" ")).toMatch(/health is degraded/i);
  });

  it("summarises a workspace without inventing numbers", () => {
    const insight = describeWorkspace({
      workspaceName: "production",
      assets: [asset],
      cards: [card()],
      deployments: [deployment({ status: "succeeded" })],
    });
    expect(insight.sentences.join(" ")).toMatch(/1 asset/);
    expect(insight.sentences.join(" ")).toMatch(/production/);
    expect(insight.tone).toBe("ok");
  });
});
