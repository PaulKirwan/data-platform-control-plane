// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-APICLIENT
// @arch-rel: REL-CANVAS-API-04
import type {
  AssetDefinition,
  AuditEvent,
  DeploymentApproval,
  DeploymentPlan,
  DeploymentRecord,
  GitProposal,
  IngestionRun,
  PermissionSummary,
  ProjectPromotion,
  ProjectVersion,
  ProductTrustCard,
  ProjectSummary,
  ReportValidation,
  ServicePrincipal,
  SourceConnection,
  TrustSnapshot,
  WorkspaceSummary,
  TransformationRun,
  TrustSnapshotCreate,
  WorkflowInstance,
  WorkflowTask,
} from "../types";

export class ApiError extends Error {
  status: number;
  code: string;
  details?: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export interface ApiClientConfig {
  baseUrl?: string;
  getAccessToken?: () => string | null;
  fetchImpl?: typeof fetch;
}

export interface CatalogQuery {
  q?: string;
  kind?: string;
  owner?: string;
  lifecycleStatus?: string;
  freshnessStatus?: string;
  healthStatus?: string;
}

export function createApiClient(config: ApiClientConfig = {}) {
  const baseUrl = (config.baseUrl ?? "http://127.0.0.1:8100").replace(/\/$/, "");
  const getAccessToken = config.getAccessToken ?? (() => null);
  const fetchImpl = config.fetchImpl ?? globalThis.fetch;

  async function request<T>(
    method: string,
    path: string,
    options: {
      body?: unknown;
      query?: Record<string, string | number | undefined | null>;
      headers?: Record<string, string>;
    } = {},
  ): Promise<T> {
    let url = `${baseUrl}${path}`;
    if (options.query) {
      const params = new URLSearchParams();
      for (const [key, value] of Object.entries(options.query)) {
        if (value !== undefined && value !== null && value !== "") {
          params.set(key, String(value));
        }
      }
      const query = params.toString();
      if (query) {
        url += `?${query}`;
      }
    }
    const headers: Record<string, string> = {
      Accept: "application/json",
      ...(options.headers ?? {}),
    };
    const token = getAccessToken();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
    const init: RequestInit = { method, headers };
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(options.body);
    }
    const response = await fetchImpl(url, init);
    if (!response.ok) {
      let code = "request_failed";
      let message = `request failed with HTTP ${response.status}`;
      let details: unknown;
      try {
        const payload = (await response.json()) as {
          error?: { code?: string; message?: string; details?: unknown };
        };
        if (payload.error) {
          code = payload.error.code ?? code;
          message = payload.error.message ?? message;
          details = payload.error.details;
        }
      } catch {
        // Keep the generic error mapping when the body is not JSON.
      }
      throw new ApiError(response.status, code, message, details);
    }
    if (response.status === 204) {
      return undefined as T;
    }
    try {
      return (await response.json()) as T;
    } catch {
      throw new ApiError(502, "invalid_response", "API returned invalid JSON");
    }
  }

  return {
    getPermissions: () => request<PermissionSummary>("GET", "/api/v1/me/permissions"),
    listProjects: () => request<ProjectSummary[]>("GET", "/api/v1/projects"),
    getProject: (projectId: string) =>
      request<ProjectSummary>("GET", `/api/v1/projects/${encodeURIComponent(projectId)}`),
    bindProjectRepository: (
      projectId: string,
      body: {
        provider: string;
        repository: string;
        manifestPath: string;
        defaultBranch?: string;
        credentialsRef?: string;
        deliveryMode?: "git-managed" | "ui-managed";
      },
    ) =>
      request<ProjectSummary>(
        "PUT",
        `/api/v1/projects/${encodeURIComponent(projectId)}/repository`,
        { body },
      ),
    listProposals: (projectId: string) =>
      request<GitProposal[]>(
        "GET",
        `/api/v1/projects/${encodeURIComponent(projectId)}/proposals`,
      ),
    createProposal: (
      projectId: string,
      body: { title: string; body?: string; branch?: string; base?: string; baseCommitSha?: string },
    ) =>
      request<GitProposal>(
        "POST",
        `/api/v1/projects/${encodeURIComponent(projectId)}/proposals`,
        { body },
      ),
    getProposal: (projectId: string, proposalId: string) =>
      request<GitProposal>(
        "GET",
        `/api/v1/projects/${encodeURIComponent(projectId)}/proposals/${encodeURIComponent(proposalId)}`,
      ),
    listVersions: (projectId: string) =>
      request<ProjectVersion[]>(
        "GET",
        `/api/v1/projects/${encodeURIComponent(projectId)}/versions`,
      ),
    createVersion: (projectId: string, body: { sourceEnvironment?: string; rationale?: string }) =>
      request<ProjectVersion>(
        "POST",
        `/api/v1/projects/${encodeURIComponent(projectId)}/versions`,
        { body },
      ),
    listPromotions: (projectId: string) =>
      request<ProjectPromotion[]>(
        "GET",
        `/api/v1/projects/${encodeURIComponent(projectId)}/promotions`,
      ),
    requestPromotion: (
      projectId: string,
      body: {
        version?: string;
        environment: "develop" | "uat" | "production";
        sourceEnvironment?: string;
        action: "apply" | "rollback";
        rationale: string;
      },
    ) =>
      request<ProjectPromotion>(
        "POST",
        `/api/v1/projects/${encodeURIComponent(projectId)}/promotions`,
        { body },
      ),
    approvePromotion: (projectId: string, promotionId: string, rationale: string) =>
      request<ProjectPromotion>(
        "POST",
        `/api/v1/projects/${encodeURIComponent(projectId)}/promotions/${encodeURIComponent(promotionId)}/approve`,
        { body: { rationale } },
      ),
    rejectPromotion: (projectId: string, promotionId: string, rationale: string) =>
      request<ProjectPromotion>(
        "POST",
        `/api/v1/projects/${encodeURIComponent(projectId)}/promotions/${encodeURIComponent(promotionId)}/reject`,
        { body: { rationale } },
      ),
    createProject: (body: { name: string; owner: string; projectProfile: string; description?: string }) =>
      request<ProjectSummary>("POST", "/api/v1/projects", { body }),
    updateProject: (
      projectId: string,
      body: { name: string; owner: string; projectProfile: string; description?: string },
    ) =>
      request<ProjectSummary>("PUT", `/api/v1/projects/${encodeURIComponent(projectId)}`, { body }),
    deleteProject: (projectId: string) =>
      request<void>("DELETE", `/api/v1/projects/${encodeURIComponent(projectId)}`),
    listWorkspaces: (projectId: string) =>
      request<WorkspaceSummary[]>("GET", `/api/v1/projects/${encodeURIComponent(projectId)}/workspaces`),
    createWorkspace: (
      projectId: string,
      body: {
        name: string;
        environment: string;
        logicalIsolation: boolean;
        deploymentTargetId?: string;
      },
    ) =>
      request<WorkspaceSummary>(
        "POST",
        `/api/v1/projects/${encodeURIComponent(projectId)}/workspaces`,
        { body },
      ),
    listServicePrincipals: (projectId: string) =>
      request<ServicePrincipal[]>(
        "GET",
        `/api/v1/projects/${encodeURIComponent(projectId)}/service-principals`,
      ),
    createServicePrincipal: (
      projectId: string,
      body: { name: string; purpose: ServicePrincipal["purpose"]; projectProfile: string },
    ) =>
      request<ServicePrincipal>(
        "POST",
        `/api/v1/projects/${encodeURIComponent(projectId)}/service-principals`,
        { body },
      ),
    listAssets: (workspaceId: string) =>
      request<AssetDefinition[]>("GET", `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/assets`),
    createAsset: (workspaceId: string, asset: AssetDefinition) =>
      request<AssetDefinition>("POST", `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/assets`, { body: asset }),
    updateAsset: (assetId: string, asset: AssetDefinition, expectedVersion: number) =>
      request<AssetDefinition>("PUT", `/api/v1/assets/${encodeURIComponent(assetId)}`, {
        body: asset,
        headers: { "If-Match": `"${expectedVersion}"` },
      }),
    listCatalogAssets: (query: CatalogQuery = {}) =>
      request<ProductTrustCard[]>("GET", "/api/v1/catalog/assets", { query: { ...query } }),
    getCatalogAsset: (assetId: string) =>
      request<ProductTrustCard>("GET", `/api/v1/catalog/assets/${encodeURIComponent(assetId)}`),
    listWorkspaceDeployments: (workspaceId: string) =>
      request<DeploymentRecord[]>(
        "GET",
        `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/deployments`,
      ),
    requestDeployment: (
      workspaceId: string,
      body: { action: "plan" | "apply" | "rollback"; targetRevision?: string; rationale?: string },
    ) => request<DeploymentRecord>("POST", `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/deployments`, { body }),
    getDeployment: (deploymentId: string) =>
      request<DeploymentRecord>("GET", `/api/v1/deployments/${encodeURIComponent(deploymentId)}`),
    getDeploymentPlan: (deploymentId: string) =>
      request<DeploymentPlan>("GET", `/api/v1/deployments/${encodeURIComponent(deploymentId)}/plan`),
    listDeploymentApprovals: (deploymentId: string) =>
      request<DeploymentApproval[]>(
        "GET",
        `/api/v1/deployments/${encodeURIComponent(deploymentId)}/approvals`,
      ),
    listWorkflowInstances: (deploymentId?: string, limit?: number) =>
      request<WorkflowInstance[]>("GET", "/api/v1/workflows/instances", {
        query: { deploymentId, limit },
      }),
    getWorkflowInstance: (processInstanceId: string) =>
      request<WorkflowInstance>(
        "GET",
        `/api/v1/workflows/instances/${encodeURIComponent(processInstanceId)}`,
      ),
    listWorkflowTasks: (status?: "open" | "claimed" | "completed") =>
      request<WorkflowTask[]>("GET", "/api/v1/workflows/tasks", { query: { status } }),
    completeWorkflowTask: (
      taskId: string,
      body: { decision: "approve" | "reject"; rationale?: string; variables?: Record<string, unknown> },
    ) => request<WorkflowTask>("POST", `/api/v1/workflows/tasks/${encodeURIComponent(taskId)}/complete`, { body }),
    claimWorkflowTask: (taskId: string) =>
      request<WorkflowTask>(
        "POST",
        `/api/v1/workflows/tasks/${encodeURIComponent(taskId)}/claim`,
      ),
    unclaimWorkflowTask: (taskId: string) =>
      request<WorkflowTask>(
        "POST",
        `/api/v1/workflows/tasks/${encodeURIComponent(taskId)}/unclaim`,
      ),
    listSourceConnections: (workspaceId: string) =>
      request<SourceConnection[]>(
        "GET",
        `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/source-connections`,
      ),
    createSourceConnection: (
      workspaceId: string,
      body: {
        name: string;
        engine: "postgresql";
        host: string;
        port: number;
        database: string;
        schema: string;
        username: string;
        secretRef: string;
      },
    ) =>
      request<SourceConnection>(
        "POST",
        `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/source-connections`,
        { body },
      ),
    validateSourceConnection: (connectionId: string) =>
      request<SourceConnection>(
        "POST",
        `/api/v1/source-connections/${encodeURIComponent(connectionId)}/validate`,
      ),
    discoverSourceConnectionTables: (connectionId: string) =>
      request<SourceConnection>(
        "POST",
        `/api/v1/source-connections/${encodeURIComponent(connectionId)}/discover`,
      ),
    listIngestionRuns: (workspaceId: string, assetId: string) =>
      request<IngestionRun[]>(
        "GET",
        `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/assets/${encodeURIComponent(assetId)}/ingestion-runs`,
      ),
    triggerIngestionRun: (
      workspaceId: string,
      assetId: string,
      body: { rationale?: string },
    ) =>
      request<IngestionRun>(
        "POST",
        `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/assets/${encodeURIComponent(assetId)}/ingestion-runs`,
        { body },
      ),
    validateReport: (
      workspaceId: string,
      body: {
        id?: string;
        name?: string;
        configuration: Record<string, unknown>;
        contract?: string;
        owner?: string;
        classification?: string;
        schemaVersion?: string;
        projectProfile?: string;
        servicePrincipal?: string;
      },
    ) =>
      request<ReportValidation>(
        "POST",
        `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/reports/validate`,
        { body },
      ),
    listTransformations: (workspaceId: string) =>
      request<TransformationRun[]>(
        "GET",
        `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/transformations`,
      ),
    triggerTransformation: (
      workspaceId: string,
      body: { target: "silver" | "gold"; rationale?: string },
    ) =>
      request<TransformationRun>(
        "POST",
        `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/transformations`,
        { body },
      ),
    recordTrustSnapshot: (body: TrustSnapshotCreate) =>
      request<TrustSnapshot>("POST", "/api/v1/trust/snapshots", { body }),
    listAuditEvents: (limit = 50) =>
      request<{ events: AuditEvent[] }>("GET", "/api/v1/audit/events", { query: { limit } }),
  };
}
