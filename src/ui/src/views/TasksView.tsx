// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-DEPLOYVIEW
// @arch-rel: REL-CANVAS-API-02
// @arch-rel: REL-APPROVER-CANVAS-01
import { useState } from "react";

import { SkeletonRows } from "../components/Skeleton";
import { statusTone } from "../model/status";
import type { AuditEvent, WorkflowTask } from "../types";

export interface TasksViewProps {
  tasks: readonly WorkflowTask[];
  selectedTaskId: string | null;
  onSelectTask: (taskId: string) => void;
  /** Audit events; `workflow.task.completed` events form the decision trail. */
  auditEvents: readonly AuditEvent[];
  canDecide: boolean;
  loading?: boolean;
  refreshing?: boolean;
  error?: string | null;
  onDecision: (
    taskId: string,
    decision: "approve" | "reject",
    rationale: string,
  ) => void | Promise<void>;
  onClaim?: (taskId: string) => void | Promise<void>;
  onUnclaim?: (taskId: string) => void | Promise<void>;
  currentSubject?: string;
}

const TASK_DECISION = "workflow.task.completed";

function TaskDecision({
  task,
  onDecision,
}: {
  task: WorkflowTask;
  onDecision: TasksViewProps["onDecision"];
}) {
  const [rationale, setRationale] = useState("");
  const [pending, setPending] = useState<"approve" | "reject" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const rationaleRequired = task.rationaleRequired ?? true;
  const rationaleMissing = rationaleRequired && !rationale.trim();

  async function submit(decision: "approve" | "reject") {
    if (decision === "reject" && !rationale.trim()) {
      return;
    }
    setPending(decision);
    setActionError(null);
    try {
      await onDecision(task.taskId, decision, rationale.trim());
      setRationale("");
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "Task completion failed");
    } finally {
      setPending(null);
    }
  }

  return (
    <div className="task-decision">
      <label className="cp-field">
        <span>Decision rationale</span>
        <textarea
          aria-label="Decision rationale"
          value={rationale}
          rows={3}
          placeholder="Explain the approval or rejection decision"
          onChange={(event) => setRationale(event.target.value)}
        />
      </label>
      {rationaleMissing ? (
        <p className="cp-hint">A rationale is required. Rejection always requires a rationale.</p>
      ) : null}
      {actionError ? (
        <p role="alert" className="cp-alert">
          {actionError}
        </p>
      ) : null}
      <div className="cp-actions">
        <button
          type="button"
          className="cp-button cp-button-primary"
          disabled={pending !== null || rationaleMissing}
          onClick={() => void submit("approve")}
        >
          Approve
        </button>
        <button
          type="button"
          className="cp-button cp-button-danger"
          disabled={pending !== null || !rationale.trim()}
          onClick={() => void submit("reject")}
        >
          Reject
        </button>
      </div>
    </div>
  );
}

/** Tasks view: inbox with selection, the task detail with the decision form
 *  and the recent decision trail. The workflow API returns runtime tasks only,
 *  so decided tasks are read from the audit events. */
export function TasksView({
  tasks,
  selectedTaskId,
  onSelectTask,
  auditEvents,
  canDecide,
  loading = false,
  refreshing = false,
  error = null,
  onDecision,
  onClaim,
  onUnclaim,
  currentSubject,
}: TasksViewProps) {
  const selected = tasks.find((task) => task.taskId === selectedTaskId) ?? tasks[0] ?? null;
  const decisions = auditEvents.filter((event) => event.action === TASK_DECISION);

  return (
    <>
      {!canDecide ? (
        <p className="cp-muted">
          Your profile does not include deployment.approve; decisions are read-only.
        </p>
      ) : null}

      <div className="tasks-view">
        <section className="cp-panel tasks-inbox" aria-labelledby="tasks-inbox-heading">
          <header className="cp-panel-header">
            <div>
              <h2 id="tasks-inbox-heading">Inbox</h2>
              <p className="cp-muted">
                {tasks.length} task{tasks.length === 1 ? "" : "s"}
                {refreshing ? " · Refreshing tasks…" : ""}
              </p>
            </div>
          </header>

          {loading ? <SkeletonRows label="Loading tasks" rows={3} /> : null}
          {refreshing ? (
            <p role="status" className="cp-muted">
              Refreshing tasks…
            </p>
          ) : null}

          {error ? (
            <p role="alert" className="cp-alert">
              {error}
            </p>
          ) : null}

          {!loading && tasks.length === 0 ? (
            <p className="cp-empty">No workflow tasks require your attention.</p>
          ) : null}

          {tasks.length > 0 ? (
            <ul className="cp-task-list" aria-label="Task inbox">
              {tasks.map((task) => (
                <li key={task.taskId}>
                  <button
                    type="button"
                    className={`cp-product-item${selected?.taskId === task.taskId ? " is-selected" : ""}`}
                    aria-pressed={selected?.taskId === task.taskId}
                    onClick={() => onSelectTask(task.taskId)}
                  >
                    <strong>{task.name}</strong>
                    <span className="cp-muted">
                      {task.processDefinitionKey} · {task.deploymentId ?? "no deployment"}
                    </span>
                    <span className={`pill pill-${statusTone(task.status)}`}>
                      <span className="pill-dot" aria-hidden="true" />
                      {task.status}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          ) : null}
        </section>

        <section className="cp-panel task-detail" aria-label="Task detail">
          {selected ? (
            <>
              <header className="cp-panel-header">
                <div>
                  <h2>{selected.name}</h2>
                  <p className="cp-muted">
                    {selected.processDefinitionKey} v{selected.processDefinitionVersion}
                  </p>
                </div>
                <span className={`pill pill-${statusTone(selected.status)}`}>
                  <span className="pill-dot" aria-hidden="true" />
                  {selected.status}
                </span>
              </header>
              <table className="data-table" aria-label="Task facts">
                <tbody>
                  <tr>
                    <th scope="row">Task</th>
                    <td>
                      <code>{selected.taskId}</code>
                    </td>
                  </tr>
                  <tr>
                    <th scope="row">Process instance</th>
                    <td>
                      <code>{selected.processInstanceId}</code>
                    </td>
                  </tr>
                  <tr>
                    <th scope="row">Process definition</th>
                    <td>{`${selected.processDefinitionKey} v${selected.processDefinitionVersion}`}</td>
                  </tr>
                  <tr>
                    <th scope="row">Task definition</th>
                    <td>{selected.taskDefinitionKey}</td>
                  </tr>
                  <tr>
                    <th scope="row">Deployment</th>
                    <td>{selected.deploymentId ?? "—"}</td>
                  </tr>
                  <tr>
                    <th scope="row">Workspace</th>
                    <td>{selected.workspaceId ?? "—"}</td>
                  </tr>
                  <tr>
                    <th scope="row">Candidate profiles</th>
                    <td>{selected.candidateProfiles?.join(", ") || "any assigned"}</td>
                  </tr>
                  <tr>
                    <th scope="row">Assignee</th>
                    <td>{selected.assignee ?? "unassigned"}</td>
                  </tr>
                  <tr>
                    <th scope="row">Created</th>
                    <td>{selected.createdAt}</td>
                  </tr>
                  <tr>
                    <th scope="row">Rationale</th>
                    <td>{selected.rationaleRequired ?? true ? "required" : "optional"}</td>
                  </tr>
                  {selected.planHash ? (
                    <tr>
                      <th scope="row">Plan hash</th>
                      <td>
                        <code>{selected.planHash}</code>
                      </td>
                    </tr>
                  ) : null}
                  {selected.planSummary ? (
                    <tr>
                      <th scope="row">Plan summary</th>
                      <td>{selected.planSummary}</td>
                    </tr>
                  ) : null}
                  {selected.gateAllowed !== undefined ? (
                    <tr>
                      <th scope="row">Gate</th>
                      <td>{selected.gateAllowed ? "allowed" : "blocked"}</td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
              {selected.gateReasons && selected.gateReasons.length > 0 ? (
                <ul className="cp-list" aria-label="Gate reasons">
                  {selected.gateReasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
              ) : null}
              {selected.gateWarnings && selected.gateWarnings.length > 0 ? (
                <ul className="cp-list" aria-label="Gate warnings">
                  {selected.gateWarnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              ) : null}
              {canDecide && selected.status === "open" && onClaim ? (
                <div className="cp-actions">
                  <button
                    type="button"
                    className="cp-button"
                    onClick={() => void onClaim(selected.taskId)}
                  >
                    Claim task
                  </button>
                </div>
              ) : null}
              {canDecide &&
              selected.status === "claimed" &&
              onUnclaim &&
              (!selected.assignee || selected.assignee === currentSubject) ? (
                <div className="cp-actions">
                  <button
                    type="button"
                    className="cp-button"
                    onClick={() => void onUnclaim(selected.taskId)}
                  >
                    Release claim
                  </button>
                </div>
              ) : null}
              {canDecide && selected.status !== "completed" ? (
                <TaskDecision key={selected.taskId} task={selected} onDecision={onDecision} />
              ) : null}
            </>
          ) : (
            <p className="cp-empty">Select a task to inspect it.</p>
          )}
        </section>
      </div>

      <section className="cp-panel" aria-label="Recent decisions">
        <h2>Recent decisions</h2>
        <p className="cp-muted">
          Decisions read from the latest audit events; older decisions stay in the audit store.
        </p>
        {decisions.length === 0 ? (
          <p className="cp-muted">No decisions appear in the latest audit events.</p>
        ) : (
          <ul className="cp-list">
            {decisions.map((event) => (
              <li key={event.event_id}>
                {`${event.initiator.subject} ${
                  event.outcome === "success" ? "approved" : "rejected"
                } — ${event.rationale ?? "no rationale recorded"}`}
                <span className="cp-muted">
                  {" "}
                  ({event.timestamp}) · task {event.resource.id}
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
