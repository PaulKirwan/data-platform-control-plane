// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-DEPLOYVIEW
// @arch-rel: REL-CANVAS-API-02
import { useState } from "react";
import type { WorkflowTask } from "../types";

export interface TaskInboxProps {
  tasks: WorkflowTask[];
  loading?: boolean;
  error?: string | null;
  onDecision?: (
    taskId: string,
    decision: "approve" | "reject",
    rationale: string,
  ) => void | Promise<void>;
}

interface TaskRowProps {
  task: WorkflowTask;
  onDecision?: TaskInboxProps["onDecision"];
}

function TaskRow({ task, onDecision }: TaskRowProps) {
  const [rationale, setRationale] = useState("");
  const [pending, setPending] = useState<"approve" | "reject" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const rationaleMissing = (task.rationaleRequired ?? true) && !rationale.trim();

  async function submit(decision: "approve" | "reject") {
    if (decision === "reject" && !rationale.trim()) {
      return;
    }
    setPending(decision);
    setActionError(null);
    try {
      await onDecision?.(task.taskId, decision, rationale.trim());
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : "Task completion failed");
    } finally {
      setPending(null);
    }
  }

  return (
    <li className="cp-task">
      <header className="cp-task-header">
        <div>
          <strong>{task.name}</strong>
          <p className="cp-muted">
            {task.processDefinitionKey} v{task.processDefinitionVersion} · task{" "}
            <code>{task.taskDefinitionKey}</code>
          </p>
        </div>
        <span className="cp-status cp-status-task">{task.status}</span>
      </header>

      <dl className="cp-detail-grid">
        <div>
          <dt>Task</dt>
          <dd>
            <code>{task.taskId}</code>
          </dd>
        </div>
        <div>
          <dt>Process instance</dt>
          <dd>
            <code>{task.processInstanceId}</code>
          </dd>
        </div>
        <div>
          <dt>Deployment</dt>
          <dd>{task.deploymentId ?? "n/a"}</dd>
        </div>
        <div>
          <dt>Workspace</dt>
          <dd>{task.workspaceId ?? "n/a"}</dd>
        </div>
        <div>
          <dt>Candidate profiles</dt>
          <dd>{task.candidateProfiles?.join(", ") ?? "any assigned"}</dd>
        </div>
        <div>
          <dt>Created</dt>
          <dd>{task.createdAt}</dd>
        </div>
      </dl>

      {task.status === "completed" ? (
        <p className="cp-muted">This task has been completed.</p>
      ) : (
        <div className="cp-task-actions">
          <label className="cp-field">
            <span>Rationale for {task.name}</span>
            <textarea
              value={rationale}
              rows={2}
              placeholder="Explain the approval or rejection decision"
              onChange={(event) => setRationale(event.target.value)}
            />
          </label>
          {rationaleMissing ? (
            <p className="cp-hint">
              A rationale is required. Rejection always requires a rationale.
            </p>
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
      )}
    </li>
  );
}

export function TaskInbox({ tasks, loading = false, error = null, onDecision }: TaskInboxProps) {
  return (
    <section aria-labelledby="task-inbox-heading" className="cp-panel">
      <header className="cp-panel-header">
        <div>
          <h2 id="task-inbox-heading">Task inbox</h2>
          <p className="cp-muted">
            Flowable human approval and lifecycle tasks, accessed through the control-plane API only.
          </p>
        </div>
      </header>

      {loading ? (
        <p role="status" className="cp-muted">
          Loading tasks…
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="cp-alert">
          {error}
        </p>
      ) : null}

      {!loading && !error && tasks.length === 0 ? (
        <p className="cp-empty">No workflow tasks require your attention.</p>
      ) : null}

      {tasks.length > 0 ? (
        <ul className="cp-task-list">
          {tasks.map((task) => (
            <TaskRow key={task.taskId} task={task} onDecision={onDecision} />
          ))}
        </ul>
      ) : null}
    </section>
  );
}
