// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-DEPLOYVIEW
// @arch-rel: REL-CANVAS-API-02
// @arch-rel: REL-APPROVER-CANVAS-01
import { ContextHeader } from "../components/ContextHeader";
import { SkeletonRows } from "../components/Skeleton";
import { deploymentStages } from "../model/dikw";
import { hasPermission, PERMISSIONS } from "../model/permissions";
import { statusTone } from "../model/status";
import type {
  AuditEvent,
  DeploymentApproval,
  DeploymentPlan,
  DeploymentRecord,
  WorkflowTask,
} from "../types";

export interface DeploymentsViewProps {
  workspaceName: string;
  deployments: readonly DeploymentRecord[];
  selectedDeploymentId: string | null;
  onSelectDeployment: (deploymentId: string) => void;
  plan: DeploymentPlan | null;
  /** Open workflow tasks; the API returns them to approver profiles only. */
  tasks: readonly WorkflowTask[];
  /** Audit events; decision history fallback when approvals are not loaded. */
  auditEvents: readonly AuditEvent[];
  /** Persisted approvals API rows for the selected deployment. */
  approvals?: readonly DeploymentApproval[];
  permissions: readonly string[] | null;
  loading?: boolean;
  error?: string | null;
  onRefresh: () => void;
}

const TASK_DECISION = "workflow.task.completed";

function shortHash(value: string | null | undefined): string {
  return value ? `${value.slice(0, 12)}…` : "—";
}

/** Drop the fractional seconds from an API timestamp for the compact table. */
function shortTime(value: string): string {
  return value.replace("T", " ").replace(/\.\d+Z$/, "Z");
}

function waitingOn(task: WorkflowTask): string {
  if (task.assignee) {
    return task.assignee;
  }
  return task.candidateProfiles && task.candidateProfiles.length > 0
    ? task.candidateProfiles.join(", ")
    : "an approver";
}

/** Deployments view: the selected deployment drives the context header and the
 *  PLANNED → GATED → APPROVED → APPLIED rail; history, plan and approvals are
 *  projections of API facts. Requests live in the action rail. */
export function DeploymentsView({
  workspaceName,
  deployments,
  selectedDeploymentId,
  onSelectDeployment,
  plan,
  tasks,
  auditEvents,
  approvals,
  permissions,
  loading = false,
  error = null,
  onRefresh,
}: DeploymentsViewProps) {
  const selected = deployments.find((item) => item.id === selectedDeploymentId) ?? null;
  const canPlan = hasPermission(permissions, PERMISSIONS.planDeployment);
  const canApply = hasPermission(permissions, PERMISSIONS.applyDeployment);
  const canApprove = hasPermission(permissions, PERMISSIONS.approveDeployment);
  const canAudit = hasPermission(permissions, PERMISSIONS.readAudit);

  const waiting = selected ? tasks.filter((task) => task.deploymentId === selected.id) : [];
  const auditDecided = selected
    ? auditEvents.filter(
        (event) =>
          event.action === TASK_DECISION &&
          (event.metadata?.deploymentId as string | undefined) === selected.id,
      )
    : [];
  const persistedApprovals = (approvals ?? []).filter(
    (approval) => !selected || approval.deploymentId === selected.id,
  );
  const decided = persistedApprovals.length > 0
    ? persistedApprovals.map((approval) => ({
        outcome: approval.decision === "approved" ? "success" : "rejected",
      }))
    : auditDecided.map((event) => ({ outcome: event.outcome }));

  const gate = plan?.gateResult;
  const gateAllowed = gate?.allowed;
  const reasons = gate?.reasons ?? [];
  const warnings = gate?.warnings ?? [];

  return (
    <>
      <ContextHeader
        title={selected?.id ?? "Deployments"}
        kind={selected?.action}
        status={selected ? { label: selected.status, tone: statusTone(selected.status) } : undefined}
        stages={
          selected
            ? deploymentStages({ deployment: selected, plan, tasks, decidedApprovals: decided })
            : undefined
        }
        meta={
          selected
            ? [
                { label: "workspace", value: workspaceName },
                { label: "initiator", value: selected.initiator },
                { label: "created", value: selected.createdAt },
                { label: "plan", value: shortHash(selected.planHash ?? plan?.planHash) },
              ]
            : [{ label: "workspace", value: workspaceName }]
        }
        actions={
          !canPlan && !canApply ? <span className="cp-badge cp-badge-muted">Read-only</span> : null
        }
      />

      {error ? (
        <p role="alert" className="cp-alert">
          {error}
        </p>
      ) : null}

      <section className="cp-panel" aria-labelledby="deployment-history-heading">
        <header className="cp-panel-header">
          <div>
            <h2 id="deployment-history-heading">Deployment history</h2>
            <p className="cp-muted">
              {deployments.length} deployment{deployments.length === 1 ? "" : "s"} for {workspaceName}
            </p>
          </div>
          <div className="cp-actions">
            <button type="button" className="cp-button" onClick={onRefresh}>
              Refresh
            </button>
          </div>
        </header>

        {loading ? <SkeletonRows label="Loading deployments" rows={3} /> : null}

        {!loading && deployments.length === 0 ? (
          <p className="cp-empty">No deployments for this workspace yet.</p>
        ) : null}

        {deployments.length > 0 ? (
          <div className="table-scroll">
            <table className="data-table is-compact" aria-label="Deployment history">
              <thead>
                <tr>
                  <th scope="col">Deployment</th>
                  <th scope="col">Action</th>
                  <th scope="col">Status</th>
                  <th scope="col">Initiator</th>
                  <th scope="col">Created</th>
                </tr>
              </thead>
              <tbody>
                {deployments.map((item) => (
                  <tr key={item.id} className={item.id === selectedDeploymentId ? "is-selected" : undefined}>
                    <td>
                      <button
                        type="button"
                        className="row-select"
                        aria-pressed={item.id === selectedDeploymentId}
                        onClick={() => onSelectDeployment(item.id)}
                      >
                        {item.id}
                      </button>
                    </td>
                    <td>{item.action}</td>
                    <td>
                      <span className={`pill pill-${statusTone(item.status)}`}>
                        <span className="pill-dot" aria-hidden="true" />
                        {item.status}
                      </span>
                    </td>
                    <td className="col-truncate" title={item.initiator}>
                      {item.initiator}
                    </td>
                    <td title={item.createdAt}>{shortTime(item.createdAt)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>

      <section className="cp-panel" aria-label="Deployment plan">
        <h2>Plan</h2>
        {!selected ? (
          <p className="cp-empty">Select a deployment to inspect its plan.</p>
        ) : plan ? (
          <>
            <p className="cp-muted">
              Plan hash <code>{plan.planHash}</code>
              {plan.summary ? ` · ${plan.summary}` : ""}
            </p>
            <div
              className={`gate-verdict ${
                gateAllowed === false ? "is-blocked" : gateAllowed === true ? "is-allowed" : "is-unknown"
              }`}
              role="group"
              aria-label="Gate verdict"
            >
              <strong>
                {gateAllowed === false
                  ? "Gate blocked"
                  : gateAllowed === true
                    ? "Gate allowed"
                    : "Gate verdict not reported"}
              </strong>
              {reasons.length > 0 ? (
                <ul aria-label="Gate reasons">
                  {reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              ) : null}
              {warnings.length > 0 ? (
                <ul aria-label="Gate warnings">
                  {warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              ) : null}
            </div>
            <table className="data-table is-compact" aria-label="Deployment steps">
              <thead>
                <tr>
                  <th scope="col">Step</th>
                  <th scope="col">Asset</th>
                  <th scope="col">Operation</th>
                </tr>
              </thead>
              <tbody>
                {plan.steps.map((step, index) => (
                  <tr key={step.stepId ?? `${step.assetId}-${index}`}>
                    <td>{step.stepId ?? `step-${index}`}</td>
                    <td>{step.assetId ?? "—"}</td>
                    <td>{step.operation ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <table className="data-table" aria-label="Deployment facts">
              <tbody>
                <tr>
                  <th scope="row">Initiator</th>
                  <td>{selected.initiator}</td>
                </tr>
                <tr>
                  <th scope="row">Executed as</th>
                  <td>{selected.executedAs ?? "not assigned"}</td>
                </tr>
                <tr>
                  <th scope="row">Rationale</th>
                  <td>{selected.rationale ?? "none recorded"}</td>
                </tr>
                <tr>
                  <th scope="row">Source repository</th>
                  <td>{selected.sourceRepository ?? "not recorded"}</td>
                </tr>
                <tr>
                  <th scope="row">Source commit</th>
                  <td>{selected.sourceCommit ?? "not recorded"}</td>
                </tr>
                <tr>
                  <th scope="row">Manifest path</th>
                  <td>{selected.sourceManifestPath ?? "not recorded"}</td>
                </tr>
                <tr>
                  <th scope="row">Created</th>
                  <td>{selected.createdAt}</td>
                </tr>
                <tr>
                  <th scope="row">Updated</th>
                  <td>{selected.updatedAt ?? "—"}</td>
                </tr>
              </tbody>
            </table>
          </>
        ) : (
          <p className="cp-muted">No plan has been produced for this deployment yet.</p>
        )}
      </section>

      <section className="cp-panel" aria-label="Approvals">
        <h2>Approvals</h2>
        {waiting.length > 0 ? (
          <ul className="cp-list" aria-label="Waiting approvals">
            {waiting.map((task) => (
              <li key={task.taskId}>
                <span className="cp-muted">{task.name} · </span>
                {`Waiting on ${waitingOn(task)} since ${task.createdAt}`}
              </li>
            ))}
          </ul>
        ) : !canApprove ? (
          <p className="cp-muted">Waiting approvals are visible to approver profiles.</p>
        ) : null}
        {persistedApprovals.length > 0 ? (
          <ul className="cp-list" aria-label="Decided approvals">
            {persistedApprovals.map((approval) => (
              <li key={approval.id}>
                {`${approval.approverSubject} ${approval.decision} — ${
                  approval.rationale ?? "no rationale recorded"
                }`}
                <span className="cp-muted">
                  {" "}
                  plan {approval.planHash ? `${approval.planHash.slice(0, 12)}…` : "unbound"} ·{" "}
                  {approval.createdAt}
                </span>
              </li>
            ))}
          </ul>
        ) : canAudit ? (
          auditDecided.length > 0 ? (
            <ul className="cp-list" aria-label="Decided approvals">
              {auditDecided.map((event) => (
                <li key={event.event_id}>
                  {`${event.initiator.subject} ${
                    event.outcome === "success" ? "approved" : "rejected"
                  } — ${event.rationale ?? "no rationale recorded"}`}
                  <span className="cp-muted"> ({event.timestamp})</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="cp-muted">
              No approval decision for this deployment appears in the latest audit events.
            </p>
          )
        ) : (
          <p className="cp-muted">Decision history needs the audit.read permission.</p>
        )}
      </section>
    </>
  );
}
