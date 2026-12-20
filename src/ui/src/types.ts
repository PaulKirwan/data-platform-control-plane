export type AssetKind =
  | "database"
  | "stream"
  | "logging"
  | "report"
  | "web_interface"
  | "pipeline"
  | "component"
  | "agent_tool";

export interface AssetLink {
  role: "source" | "destination";
  targetAssetId: string;
  protocol?: string;
  dataClassification?: string;
  description?: string;
}

export type AssetLayer = "bronze" | "silver" | "gold" | "serving" | "platform";

export interface AssetTrustDeclaration {
  status: "draft" | "published" | "deprecated" | "retired";
  discoverability: "catalog" | "project" | "private";
  quality: {
    checks: { id: string; description: string; severity: "error" | "warn"; threshold?: string }[];
    quarantineTarget: string;
    deploymentGate: "block-publish" | "block-deploy" | "warn-only";
  };
  lineage: { mode: "declared-links" | "runtime-lineage" | "both"; sourceSystem: string; provenanceFields?: string[] };
  compatibility: { schemaCompatibility: "backward" | "full" | "none"; deprecationPolicy: string; breakingChangeApproval: string };
  observability: { healthChecks: string[]; freshnessMetric: string; alertRoute: string; lineageEventStream?: string };
  support: { contact: string; runbook: string };
}

export interface AssetDefinition {
  id: string;
  name: string;
  description?: string;
  kind: AssetKind;
  layer?: AssetLayer;
  workspaceId: string;
  owner: string;
  classification: "public" | "internal" | "confidential" | "restricted";
  freshnessSla: string;
  schemaVersion: string;
  contract: string;
  projectProfile: string;
  servicePrincipal: string;
  configuration: Record<string, unknown>;
  links?: AssetLink[];
  trust?: AssetTrustDeclaration;
  version?: number;
  projectId?: string;
  provenance?: Record<string, string>;
}

export interface WorkspaceSummary {
  id: string;
  projectId: string;
  name: string;
  environment: string;
  logicalIsolation: boolean;
  deploymentTargetId?: string | null;
  version?: number;
}

export interface ProjectSummary {
  id: string;
  name: string;
  owner: string;
  description?: string;
  projectProfile: string;
  deliveryMode?: "git-managed" | "ui-managed";
  workspaceIds?: string[];
  source?: Record<string, string>;
  version?: number;
}

export interface ProductTrustCard {
  assetId: string;
  projectId: string;
  workspaceId: string;
  name: string;
  description?: string;
  kind: AssetKind;
  owner: string;
  lifecycleStatus: "draft" | "published" | "deprecated" | "retired";
  discoverability: string;
  classification: string;
  contract: string;
  schemaVersion: string;
  freshnessSla: string;
  freshnessStatus: "fresh" | "stale" | "unknown";
  lastSuccessfulRun: string | null;
  qualityStatus: "passing" | "failing" | "unknown";
  healthStatus: "healthy" | "degraded" | "unhealthy" | "unknown";
  trustStatus: "trusted" | "trusted-with-warnings" | "untrusted" | "draft";
  lineage: {
    declaredLinks?: string[];
    runtimeUpstream?: string[];
    provenanceFields?: string[];
    sourceSystem?: string | null;
    mode?: string | null;
  };
  layer?: AssetLayer;
  quality?: {
    deploymentGate?: string | null;
    quarantineTarget?: string | null;
    checks?: Array<{ id?: string; description?: string; severity?: string }>;
  };
  provenance: { provider?: string; repository?: string; manifestPath?: string; commitSha?: string; deploymentId?: string };
  access: { projectProfile?: string; discoverability?: string };
  compatibility: { schemaCompatibility?: string; deprecationPolicy?: string; breakingChangeApproval?: string };
  support?: { contact?: string; runbook?: string };
}

export interface PermissionSummary {
  principal: {
    subject: string;
    kind: string;
    display_name: string;
    groups: string[];
    audiences: string[];
  };
  profile_registry_version: string;
  profiles: { name: string; version: string; description: string; permissions: string[] }[];
  permissions: string[];
}

export interface DeploymentRecord {
  id: string;
  workspaceId: string;
  action: "plan" | "apply" | "rollback";
  status: string;
  initiator: string;
  initiatorKind?: string;
  executedAs?: string;
  executedAsKind?: string;
  createdAt: string;
  updatedAt?: string;
  targetRevision?: string | null;
  rationale?: string | null;
  planHash?: string | null;
  summary?: string | null;
  sourceCommit?: string | null;
  sourceRepository?: string | null;
  sourceManifestPath?: string | null;
  processInstanceId?: string | null;
  version?: number;
}

export interface DeploymentPlanStep {
  stepId?: string;
  assetId?: string;
  operation?: string;
  beforeState?: unknown;
  afterState?: unknown;
  [key: string]: unknown;
}

export interface DeploymentPlan {
  deploymentId: string;
  workspaceId: string;
  planHash: string;
  steps: DeploymentPlanStep[];
  gateResult: {
    allowed?: boolean;
    reasons?: string[];
    warnings?: string[];
    trustGates?: Record<string, unknown>;
    [key: string]: unknown;
  };
  summary?: string | null;
  createdAt: string;
  updatedAt: string;
}

export interface WorkflowTask {
  taskId: string;
  processInstanceId: string;
  processDefinitionKey: string;
  processDefinitionVersion: number;
  taskDefinitionKey: string;
  name: string;
  status: "open" | "claimed" | "completed";
  assignee?: string;
  candidateProfiles?: string[];
  deploymentId?: string;
  workspaceId?: string;
  createdAt: string;
  rationaleRequired?: boolean;
  planHash?: string;
  planSummary?: string;
  gateAllowed?: boolean;
  gateReasons?: string[];
  gateWarnings?: string[];
}

export interface DeploymentApproval {
  id: string;
  deploymentId: string;
  taskId: string;
  approverSubject: string;
  decision: "approved" | "rejected";
  rationale?: string | null;
  planHash?: string | null;
  processInstanceId?: string | null;
  processDefinitionKey?: string | null;
  processDefinitionVersion?: number | null;
  createdAt: string;
}

export interface WorkflowInstance {
  processInstanceId: string;
  processDefinitionKey: string;
  processDefinitionVersion: number;
  deploymentId?: string | null;
  workspaceId?: string | null;
  businessKey: string;
  status: string;
  metadata: Record<string, unknown>;
  startedAt: string;
  updatedAt: string;
}

export interface AuditEvent {
  event_id: string;
  timestamp: string;
  action: string;
  outcome: string;
  resource: { type: string; id: string };
  initiator: { subject: string; kind: string };
  executed_as: { subject: string; kind: string };
  rationale?: string | null;
  correlation_id?: string;
  /** Redacted event metadata the API returns (for example the deployment id). */
  metadata?: Record<string, unknown>;
}

export interface ServicePrincipal {
  name: string;
  projectId: string;
  purpose: "deploy" | "runtime" | "serve" | "custom";
  projectProfile: string;
  version?: number;
  createdAt?: string;
  updatedAt?: string;
}

export interface TrustSnapshotCreate {
  assetId: string;
  observedAt: string;
  sourceTimestamp?: string;
  sourceSystem?: string;
  lastSuccessfulRun?: string;
  qualityStatus?: "passing" | "failing" | "unknown";
  healthStatus?: "healthy" | "degraded" | "unhealthy" | "unknown";
  runtimeUpstream?: string[];
  checks?: { id: string; status: string; detail?: string }[];
  metadata?: Record<string, unknown>;
}

export interface TrustSnapshot extends TrustSnapshotCreate {
  id: string;
  createdAt: string;
}

export interface GitProposal {
  id: string;
  projectId: string;
  provider: string;
  repository: string;
  branch: string;
  baseBranch: string;
  baseCommitSha: string;
  commitSha: string;
  manifestPath: string;
  title: string;
  body?: string;
  pullRequestNumber?: number | null;
  pullRequestUrl?: string | null;
  pipelineStatus: string;
  drift: { status?: string; localHash?: string; remoteHash?: string | null; repositoryCommit?: string | null };
  createdBy: string;
  createdAt: string;
  updatedAt?: string;
}

export interface ProjectVersion {
  id: string;
  projectId: string;
  version: string;
  desiredState: Record<string, unknown>;
  sha256: string;
  sourceEnvironment?: string | null;
  createdBy: string;
  createdAt: string;
}

export interface ProjectPromotion {
  id: string;
  projectId: string;
  version?: string | null;
  environment: "develop" | "uat" | "production";
  sourceEnvironment?: string | null;
  action: "apply" | "rollback";
  status: string;
  rationale: string;
  diff: { summary?: Record<string, number>; changes?: unknown[] };
  platformDeploymentId?: string | null;
  planHash?: string | null;
  requestedBy: string;
  approvedBy?: string | null;
  result?: Record<string, unknown>;
  createdAt: string;
  updatedAt?: string;
}


export interface SourceConnection {
  id: string;
  workspaceId: string;
  name: string;
  engine: "postgresql";
  host: string;
  port: number;
  database: string;
  schema: string;
  username: string;
  secretRef: string;
  status: "unvalidated" | "validated" | "failed";
  validatedAt?: string | null;
  lastError?: string | null;
  discoveredTables: Array<{ schema: string; table: string }>;
  version?: number;
  createdAt?: string;
  updatedAt?: string;
}

export interface IngestionRun {
  id: string;
  workspaceId: string;
  assetId: string;
  job: string;
  dagsterRunId?: string | null;
  status: "triggered" | "running" | "success" | "failed";
  rationale?: string;
  error?: string | null;
  triggeredBy: string;
  createdAt: string;
  updatedAt?: string;
  version?: number;
}


export interface TransformationRun {
  id: string;
  workspaceId: string;
  target: "silver" | "gold";
  job: string;
  dagsterRunId?: string | null;
  status: "triggered" | "running" | "success" | "failed";
  rationale?: string;
  error?: string | null;
  triggeredBy: string;
  createdAt: string;
  updatedAt?: string;
  version?: number;
}

export interface ReportValidation {
  valid: boolean;
  format: "dashboard" | "question" | "export";
  resource: "grafana_dashboard" | "metabase_card";
  semanticModel: string;
  dataset: string;
  refreshSchedule: string;
  refreshInterval: string;
  metrics: string[];
  dimensions: string[];
  filters: string[];
  panelCount: number;
  queryPreview: Array<{ title: string; query: string }>;
  message: string;
}
