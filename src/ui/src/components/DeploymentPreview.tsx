// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-DEPLOYVIEW
// @arch-rel: REL-CANVAS-API-02
// @arch-rel: REL-APPROVER-CANVAS-01
import { hasPermission, PERMISSIONS } from "../model/permissions";
import type { DeploymentPlan, DeploymentRecord } from "../types";

export interface DeploymentApproval {
  approverSubject: string;
  decision: string;
  rationale?: string | null;
  decidedAt?: string;
}

export interface DeploymentPreviewProps {
  deployment: DeploymentRecord | null;
  plan: DeploymentPlan | null;
  approvals?: DeploymentApproval[];
  permissions?: readonly string[] | null;
  loading?: boolean;
  error?: string | null;
  onPlanRequest?: () => void;
  onApplyRequest?: () => void;
  onRollbackRequest?: () => void;
}

export function DeploymentPreview({
  deployment,
  plan,
  approvals = [],
  permissions,
  loading = false,
  error = null,
  onPlanRequest,
  onApplyRequest,
  onRollbackRequest,
}: DeploymentPreviewProps) {
  const canPlan = hasPermission(permissions, PERMISSIONS.planDeployment);
  const canApply = hasPermission(permissions, PERMISSIONS.applyDeployment);
  const canRollback = hasPermission(permissions, PERMISSIONS.rollbackDeployment);

  return (
    <section aria-labelledby="deployment-heading" className="cp-panel">
      <header className="cp-panel-header">
        <div>
          <h2 id="deployment-heading">Deployment preview</h2>
          <p className="cp-muted">
            Deterministic plan, approval gates, source provenance and deployment status.
          </p>
        </div>
        <div className="cp-actions">
          {canPlan && onPlanRequest ? (
            <button type="button" className="cp-button" onClick={onPlanRequest}>
              Request plan
            </button>
          ) : null}
          {canApply && onApplyRequest ? (
            <button
              type="button"
              className="cp-button cp-button-primary"
              onClick={onApplyRequest}
            >
              Request apply
            </button>
          ) : null}
          {canRollback && onRollbackRequest ? (
            <button
              type="button"
              className="cp-button cp-button-danger"
              onClick={onRollbackRequest}
            >
              Request rollback
            </button>
          ) : null}
        </div>
      </header>

      {loading ? (
        <p role="status" className="cp-muted">
          Loading deployment…
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="cp-alert">
          {error}
        </p>
      ) : null}

      {deployment ? (
        <div className="cp-deployment-summary">
          <dl className="cp-detail-grid">
            <div>
              <dt>Deployment</dt>
              <dd>
                <code>{deployment.id}</code>
              </dd>
            </div>
            <div>
              <dt>Action</dt>
              <dd>{deployment.action}</dd>
            </div>
            <div>
              <dt>Status</dt>
              <dd>
                <span className="cp-status cp-status-deployment">{deployment.status}</span>
              </dd>
            </div>
            <div>
              <dt>Initiator</dt>
              <dd>{deployment.initiator}</dd>
            </div>
            <div>
              <dt>Executed as</dt>
              <dd>{deployment.executedAs ?? "n/a"}</dd>
            </div>
            <div>
              <dt>Rationale</dt>
              <dd>{deployment.rationale ?? "none"}</dd>
            </div>
            <div>
              <dt>Source repository</dt>
              <dd>{deployment.sourceRepository ?? "n/a"}</dd>
            </div>
            <div>
              <dt>Source commit</dt>
              <dd>{deployment.sourceCommit ?? "n/a"}</dd>
            </div>
            <div>
              <dt>Manifest path</dt>
              <dd>{deployment.sourceManifestPath ?? "n/a"}</dd>
            </div>
            <div>
              <dt>Created</dt>
              <dd>{deployment.createdAt}</dd>
            </div>
          </dl>
        </div>
      ) : !loading ? (
        <p className="cp-empty">Select a deployment to inspect its plan and approvals.</p>
      ) : null}

      <section aria-label="Deployment plan">
        <h3>Plan</h3>
        {plan ? (
          <>
            <p>
              Plan hash: <code>{plan.planHash}</code>
            </p>
            {plan.summary ? <p>{plan.summary}</p> : null}
            <div
              className={`cp-gate ${plan.gateResult.allowed === false ? "is-blocked" : "is-allowed"}`}
            >
              <strong>
                {plan.gateResult.allowed === false ? "Gate blocked" : "Gate allowed"}
              </strong>
              {plan.gateResult.reasons?.length ? (
                <ul>
                  {plan.gateResult.reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              ) : null}
              {plan.gateResult.warnings?.length ? (
                <ul>
                  {plan.gateResult.warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              ) : null}
            </div>
            <table className="cp-table">
              <caption>Deterministic deployment steps</caption>
              <thead>
                <tr>
                  <th scope="col">Asset</th>
                  <th scope="col">Operation</th>
                </tr>
              </thead>
              <tbody>
                {plan.steps.map((step, index) => (
                  <tr key={step.stepId ?? `${step.assetId}-${index}`}>
                    <td>{step.assetId ?? `step-${index}`}</td>
                    <td>{step.operation ?? "n/a"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        ) : (
          <p className="cp-muted">No plan available yet.</p>
        )}
      </section>

      <section aria-label="Deployment approvals">
        <h3>Approvals</h3>
        {approvals.length === 0 ? (
          <p className="cp-muted">No approval decisions recorded.</p>
        ) : (
          <ul className="cp-list">
            {approvals.map((approval, index) => (
              <li key={`${approval.approverSubject}-${index}`}>
                <strong>{approval.approverSubject}</strong> — {approval.decision}
                {approval.rationale ? `: ${approval.rationale}` : ""}
                {approval.decidedAt ? ` (${approval.decidedAt})` : ""}
              </li>
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}
