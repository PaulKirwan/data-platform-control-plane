import { describe, expect, it, vi } from "vitest";
import { createApiClient } from "../src/api/client";

describe("lifecycle API client methods", () => {
  it("supports workspace, service principal, deployment history, trust observation and project teardown", async () => {
    const calls: { url: string; method: string; body?: unknown }[] = [];
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({
        url: String(url),
        method: String(init?.method),
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
      });
      if (String(init?.method) === "DELETE") {
        return new Response(null, { status: 204 });
      }
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    const client = createApiClient({
      baseUrl: "http://api.test",
      getAccessToken: () => "token-123",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    await client.createWorkspace("proj-1", {
      name: "production",
      environment: "production",
      logicalIsolation: true,
    });
    await client.listServicePrincipals("proj-1");
    await client.createServicePrincipal("proj-1", {
      name: "product-retail-deploy",
      purpose: "deploy",
      projectProfile: "deployer",
    });
    await client.listWorkspaceDeployments("ws-1");
    await client.recordTrustSnapshot({
      assetId: "orders-db",
      observedAt: "2026-12-19T12:00:00Z",
      lastSuccessfulRun: "2026-12-19T11:59:00Z",
      qualityStatus: "passing",
      healthStatus: "healthy",
    });
    const removed = await client.deleteProject("proj-1");

    expect(removed).toBeUndefined();
    expect(calls.map((call) => `${call.method} ${call.url}`)).toEqual([
      "POST http://api.test/api/v1/projects/proj-1/workspaces",
      "GET http://api.test/api/v1/projects/proj-1/service-principals",
      "POST http://api.test/api/v1/projects/proj-1/service-principals",
      "GET http://api.test/api/v1/workspaces/ws-1/deployments",
      "POST http://api.test/api/v1/trust/snapshots",
      "DELETE http://api.test/api/v1/projects/proj-1",
    ]);
    expect(calls[2].body).toMatchObject({
      name: "product-retail-deploy",
      purpose: "deploy",
      projectProfile: "deployer",
    });
    expect(calls[4].body).toMatchObject({
      assetId: "orders-db",
      qualityStatus: "passing",
      healthStatus: "healthy",
    });
  });
});

describe("workflow approval and history API client methods", () => {
  it("reads approvals/workflow instances and claims/unclaims tasks", async () => {
    const calls: { url: string; method: string }[] = [];
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), method: String(init?.method) });
      if (String(url).includes("/workflows/tasks/")) {
        return new Response(JSON.stringify({ taskId: "task-1", status: "claimed" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
      return new Response(JSON.stringify([]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    const client = createApiClient({
      baseUrl: "http://api.test",
      getAccessToken: () => "token-123",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });
    await client.listDeploymentApprovals("dep-1");
    await client.listWorkflowInstances("dep-1");
    await client.getWorkflowInstance("proc-1");
    await client.claimWorkflowTask("task-1");
    await client.unclaimWorkflowTask("task-1");
    expect(calls).toEqual([
      { url: "http://api.test/api/v1/deployments/dep-1/approvals", method: "GET" },
      {
        url: "http://api.test/api/v1/workflows/instances?deploymentId=dep-1",
        method: "GET",
      },
      { url: "http://api.test/api/v1/workflows/instances/proc-1", method: "GET" },
      { url: "http://api.test/api/v1/workflows/tasks/task-1/claim", method: "POST" },
      { url: "http://api.test/api/v1/workflows/tasks/task-1/unclaim", method: "POST" },
    ]);
  });
});
