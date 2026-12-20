// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-DEPLOYVIEW
// @arch-rel: REL-CANVAS-API-02
// @arch-rel: REL-APPROVER-CANVAS-01
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type {
  AuditEvent,
  DeploymentApproval,
  DeploymentPlan,
  DeploymentRecord,
  PermissionSummary,
  WorkflowTask,
} from "../src/types";
import { AccessView } from "../src/views/AccessView";
import { DeploymentsView } from "../src/views/DeploymentsView";
import { TasksView } from "../src/views/TasksView";

const ALL_PERMISSIONS = [
  "asset.read",
  "asset.write",
  "catalog.read",
  "trust.read",
  "deployment.read",
  "deployment.plan",
  "deployment.apply",
  "deployment.approve",
  "deployment.rollback",
  "audit.read",
];

const deployment: DeploymentRecord = {
  id: "dep-1",
  workspaceId: "ws-1",
  action: "apply",
  status: "awaiting_approval",
  initiator: "deployer-user",
  executedAs: "product-orders-deploy",
  createdAt: "2026-12-19T12:00:00Z",
  updatedAt: "2026-12-19T12:01:00Z",
  rationale: "initial rollout",
  planHash: "p".repeat(64),
  sourceCommit: "a".repeat(40),
  sourceRepository: "org/orders",
  sourceManifestPath: "control-plane/project.yaml",
  processInstanceId: "proc-1",
  version: 2,
};

const secondDeployment: DeploymentRecord = {
  ...deployment,
  id: "dep-2",
  action: "plan",
  status: "succeeded",
  createdAt: "2026-12-19T11:00:00Z",
};

const plan: DeploymentPlan = {
  deploymentId: "dep-1",
  workspaceId: "ws-1",
  planHash: "p".repeat(64),
  steps: [
    { stepId: "step-00-orders-db", assetId: "orders-db", operation: "create" },
    { stepId: "step-01-raw-trips", assetId: "raw-trips", operation: "noop" },
  ],
  gateResult: { allowed: true, reasons: [], warnings: ["health is degraded"] },
  summary: "apply plan for ws-1: 1 create, 0 update, 1 noop",
  createdAt: "2026-12-19T12:02:00Z",
  updatedAt: "2026-12-19T12:02:00Z",
};

const task: WorkflowTask = {
  taskId: "task-1",
  processInstanceId: "proc-1",
  processDefinitionKey: "deployment-approval",
  processDefinitionVersion: 1,
  taskDefinitionKey: "approve-deployment",
  name: "Approve deployment",
  status: "open",
  candidateProfiles: ["approver"],
  deploymentId: "dep-1",
  workspaceId: "ws-1",
  createdAt: "2026-12-19T12:00:30Z",
  rationaleRequired: true,
};

const secondTask: WorkflowTask = {
  ...task,
  taskId: "task-2",
  name: "Approve rollback",
  deploymentId: "dep-2",
};

const decision: AuditEvent = {
  event_id: "evt-1",
  timestamp: "2026-12-19T12:05:00Z",
  action: "workflow.task.completed",
  outcome: "success",
  resource: { type: "workflow_task", id: "task-1" },
  initiator: { subject: "approver-user", kind: "user" },
  executed_as: { subject: "approver-user", kind: "user" },
  rationale: "reviewed the plan",
  metadata: { deploymentId: "dep-1", decision: "approve" },
};

const otherEvent: AuditEvent = {
  event_id: "evt-2",
  timestamp: "2026-12-19T12:06:00Z",
  action: "asset.created",
  outcome: "success",
  resource: { type: "asset", id: "orders-db" },
  initiator: { subject: "builder-user", kind: "user" },
  executed_as: { subject: "product-orders-runtime", kind: "service_principal" },
  rationale: null,
};

describe("DeploymentsView", () => {
  const props = {
    workspaceName: "production",
    deployments: [deployment, secondDeployment],
    selectedDeploymentId: "dep-1" as string | null,
    onSelectDeployment: vi.fn(),
    plan,
    tasks: [task],
    auditEvents: [decision, otherEvent],
    permissions: ALL_PERMISSIONS,
    onRefresh: vi.fn(),
  };

  it("shows the selected deployment with its lifecycle rail, plan, gate verdict and approvals", () => {
    render(<DeploymentsView {...props} />);
    const header = screen.getByRole("heading", { level: 1, name: "dep-1" }).parentElement as HTMLElement;
    expect(within(header).getByText("awaiting_approval")).toBeInTheDocument();

    const rail = screen.getByRole("list", { name: /distillation/i });
    expect(within(rail).getAllByRole("listitem")).toHaveLength(4);
    expect(within(rail).getByRole("listitem", { name: /PLANNED done/i })).toBeInTheDocument();
    expect(within(rail).getByRole("listitem", { name: /GATED current/i })).toBeInTheDocument();
    expect(within(rail).getByRole("listitem", { name: /APPROVED pending/i })).toBeInTheDocument();
    expect(within(rail).getByRole("listitem", { name: /APPLIED pending/i })).toBeInTheDocument();

    const planRegion = screen.getByRole("region", { name: /deployment plan/i });
    expect(within(planRegion).getByText("Gate allowed")).toBeInTheDocument();
    expect(within(planRegion).getByText("health is degraded")).toBeInTheDocument();
    expect(within(planRegion).getByText(plan.planHash)).toBeInTheDocument();
    const steps = within(planRegion).getByRole("table", { name: /deployment steps/i });
    expect(within(steps).getByText("orders-db")).toBeInTheDocument();
    expect(within(steps).getByText("create")).toBeInTheDocument();
    const facts = within(planRegion).getByRole("table", { name: /deployment facts/i });
    expect(within(facts).getByRole("row", { name: /source repository/i })).toHaveTextContent("org/orders");
    expect(within(facts).getByRole("row", { name: /source commit/i })).toHaveTextContent("a".repeat(40));
    expect(within(facts).getByRole("row", { name: /manifest path/i })).toHaveTextContent(
      "control-plane/project.yaml",
    );
    expect(within(facts).getByRole("row", { name: /executed as/i })).toHaveTextContent(
      "product-orders-deploy",
    );
    expect(within(facts).getByRole("row", { name: /rationale/i })).toHaveTextContent("initial rollout");

    const approvals = screen.getByRole("region", { name: /approvals/i });
    expect(within(approvals).getByText(/waiting on approver since 2026-12-19T12:00:30Z/i)).toBeInTheDocument();
    expect(within(approvals).getByText(/approver-user approved/i)).toBeInTheDocument();
    expect(within(approvals).getByText(/reviewed the plan/i)).toBeInTheDocument();
    // Events that do not name the deployment are not shown as approvals.
    expect(within(approvals).queryByText(/asset.created/i)).not.toBeInTheDocument();
  });

  it("reaches approval from the decision trail once the task is gone", () => {
    render(
      <DeploymentsView
        {...props}
        deployments={[{ ...deployment, status: "succeeded" }]}
        tasks={[]}
        auditEvents={[decision]}
      />,
    );
    const rail = screen.getByRole("list", { name: /distillation/i });
    expect(within(rail).getByRole("listitem", { name: /APPROVED done/i })).toBeInTheDocument();
    expect(within(rail).getByRole("listitem", { name: /APPLIED done/i })).toBeInTheDocument();
    expect(screen.queryByText(/waiting on/i)).not.toBeInTheDocument();
  });

  it("selects a deployment from the history table", () => {
    const onSelectDeployment = vi.fn();
    render(<DeploymentsView {...props} onSelectDeployment={onSelectDeployment} />);
    const history = screen.getByRole("table", { name: /deployment history/i });
    const rows = within(history).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(within(rows[1]).getByRole("button", { name: "dep-1" })).toHaveAttribute("aria-pressed", "true");
    expect(within(rows[2]).getByRole("button", { name: "dep-2" })).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(within(rows[2]).getByRole("button", { name: "dep-2" }));
    expect(onSelectDeployment).toHaveBeenCalledWith("dep-2");
  });

  it("shows a blocked gate with its reasons and an error stage", () => {
    const blocked: DeploymentPlan = {
      ...plan,
      gateResult: { allowed: false, reasons: ["trust gate failed"], warnings: [] },
    };
    render(<DeploymentsView {...props} plan={blocked} />);
    expect(screen.getByText("Gate blocked")).toBeInTheDocument();
    expect(screen.getByText("trust gate failed")).toBeInTheDocument();
    const gated = within(screen.getByRole("list", { name: /distillation/i })).getByRole("listitem", {
      name: /GATED current/i,
    });
    expect(gated).toHaveAttribute("data-tone", "error");
  });

  it("states that decision history needs audit.read and that waiting approvals need the approver profile", () => {
    render(
      <DeploymentsView
        {...props}
        tasks={[]}
        auditEvents={[]}
        permissions={ALL_PERMISSIONS.filter((item) => item !== "audit.read" && item !== "deployment.approve")}
      />,
    );
    const approvals = screen.getByRole("region", { name: /approvals/i });
    expect(within(approvals).getByText(/decision history needs the audit.read permission/i)).toBeInTheDocument();
    expect(within(approvals).getByText(/waiting approvals are visible to approver profiles/i)).toBeInTheDocument();
  });

  it("shows the empty state, the read-only badge and an error", () => {
    render(
      <DeploymentsView
        {...props}
        deployments={[]}
        selectedDeploymentId={null}
        plan={null}
        tasks={[]}
        auditEvents={[]}
        permissions={["deployment.read"]}
        error="deployments failed to load"
      />,
    );
    expect(screen.getByRole("heading", { level: 1, name: "Deployments" })).toBeInTheDocument();
    expect(screen.getByText(/no deployments for this workspace yet/i)).toBeInTheDocument();
    expect(screen.getByText("Read-only")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("deployments failed to load");
  });

  it("says when no plan exists yet and refreshes on request", () => {
    const onRefresh = vi.fn();
    render(<DeploymentsView {...props} plan={null} onRefresh={onRefresh} />);
    expect(screen.getByText(/no plan has been produced for this deployment yet/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /refresh/i }));
    expect(onRefresh).toHaveBeenCalled();
  });
});

describe("TasksView", () => {
  const props = {
    tasks: [task, secondTask],
    selectedTaskId: "task-1" as string | null,
    onSelectTask: vi.fn(),
    auditEvents: [decision, otherEvent],
    canDecide: true,
    onDecision: vi.fn(),
  };

  it("lists the inbox, shows the selected task and approves with a rationale", () => {
    const onDecision = vi.fn();
    render(<TasksView {...props} onDecision={onDecision} />);
    const inbox = screen.getByRole("list", { name: /task inbox/i });
    expect(within(inbox).getAllByRole("button")).toHaveLength(2);

    const detail = screen.getByRole("region", { name: /task detail/i });
    expect(within(detail).getByRole("heading", { name: "Approve deployment" })).toBeInTheDocument();
    const facts = within(detail).getByRole("table", { name: /task facts/i });
    expect(within(facts).getByRole("row", { name: /process definition/i })).toHaveTextContent(
      "deployment-approval v1",
    );
    expect(within(detail).getByText("task-1")).toBeInTheDocument();
    expect(within(detail).getByText("approver")).toBeInTheDocument();
    expect(within(detail).getByText("2026-12-19T12:00:30Z")).toBeInTheDocument();

    const approve = within(detail).getByRole("button", { name: /approve/i });
    expect(approve).toBeDisabled();
    fireEvent.change(within(detail).getByLabelText(/decision rationale/i), {
      target: { value: "looks good" },
    });
    expect(approve).toBeEnabled();
    fireEvent.click(approve);
    expect(onDecision).toHaveBeenCalledWith("task-1", "approve", "looks good");
  });

  it("requires a rationale to reject", () => {
    const onDecision = vi.fn();
    render(<TasksView {...props} onDecision={onDecision} />);
    const detail = screen.getByRole("region", { name: /task detail/i });
    const reject = within(detail).getByRole("button", { name: /reject/i });
    expect(reject).toBeDisabled();
    fireEvent.change(within(detail).getByLabelText(/decision rationale/i), {
      target: { value: "gate is stale" },
    });
    fireEvent.click(reject);
    expect(onDecision).toHaveBeenCalledWith("task-1", "reject", "gate is stale");
  });

  it("reports a failed decision inline", async () => {
    const onDecision = vi.fn().mockRejectedValue(new Error("workflow rejected the decision"));
    render(<TasksView {...props} onDecision={onDecision} />);
    const detail = screen.getByRole("region", { name: /task detail/i });
    fireEvent.change(within(detail).getByLabelText(/decision rationale/i), {
      target: { value: "looks good" },
    });
    fireEvent.click(within(detail).getByRole("button", { name: /approve/i }));
    expect(await within(detail).findByRole("alert")).toHaveTextContent("workflow rejected the decision");
    await waitFor(() =>
      expect(within(detail).getByRole("button", { name: /approve/i })).toBeEnabled(),
    );
  });

  it("shows recent decisions from the audit trail only", () => {
    render(<TasksView {...props} />);
    const recent = screen.getByRole("region", { name: /recent decisions/i });
    const items = within(recent).getAllByRole("listitem");
    expect(items).toHaveLength(1);
    expect(items[0]).toHaveTextContent(/approved/i);
    expect(items[0]).toHaveTextContent(/reviewed the plan/i);
    expect(items[0]).toHaveTextContent(/approver-user/i);
    expect(items[0]).toHaveTextContent(/2026-12-19T12:05:00Z/);
    expect(within(recent).queryByText(/asset.created/i)).not.toBeInTheDocument();
  });

  it("is read-only without the approve permission", () => {
    render(<TasksView {...props} canDecide={false} tasks={[]} selectedTaskId={null} />);
    expect(screen.getByText(/no workflow tasks require your attention/i)).toBeInTheDocument();
    expect(screen.getByText(/decisions are read-only/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^approve$/i })).not.toBeInTheDocument();
  });

  it("shows the loading state", () => {
    render(<TasksView {...props} tasks={[]} selectedTaskId={null} loading />);
    expect(screen.getByRole("status")).toHaveTextContent(/loading tasks/i);
  });

  it("selects a task from the inbox and announces errors", () => {
    const onSelectTask = vi.fn();
    render(<TasksView {...props} onSelectTask={onSelectTask} error="tasks failed to load" />);
    expect(screen.getByRole("alert")).toHaveTextContent("tasks failed to load");
    const inbox = screen.getByRole("list", { name: /task inbox/i });
    fireEvent.click(within(inbox).getByRole("button", { name: /approve rollback/i }));
    expect(onSelectTask).toHaveBeenCalledWith("task-2");
  });
});

describe("TasksView plan binding and claim controls", () => {
  it("shows plan hash, summary and gate facts on the task", () => {
    const boundTask: WorkflowTask = {
      ...task,
      planHash: "p".repeat(64),
      planSummary: "apply plan for ws: 1 create",
      gateAllowed: true,
      gateReasons: [],
      gateWarnings: ["health degraded"],
    };
    render(
      <TasksView
        tasks={[boundTask]}
        selectedTaskId={boundTask.taskId}
        onSelectTask={vi.fn()}
        auditEvents={[]}
        canDecide={true}
        onDecision={vi.fn()}
      />,
    );
    const facts = screen.getByRole("table", { name: /task facts/i });
    expect(within(facts).getByRole("row", { name: /plan hash/i })).toHaveTextContent("p".repeat(64));
    expect(within(facts).getByRole("row", { name: /plan summary/i })).toHaveTextContent(
      "apply plan for ws: 1 create",
    );
    expect(within(facts).getByRole("row", { name: /gate/i })).toHaveTextContent("allowed");
    expect(screen.getByText(/health degraded/i)).toBeInTheDocument();
  });

  it("claims and releases a task through the provided handlers", () => {
    const onClaim = vi.fn();
    const onUnclaim = vi.fn();
    const base = {
      tasks: [task],
      selectedTaskId: task.taskId,
      onSelectTask: vi.fn(),
      auditEvents: [],
      canDecide: true,
      onDecision: vi.fn(),
      onClaim,
      onUnclaim,
      currentSubject: "approver-user",
    };
    const { rerender } = render(<TasksView {...base} />);
    fireEvent.click(screen.getByRole("button", { name: /claim task/i }));
    expect(onClaim).toHaveBeenCalledWith(task.taskId);
    rerender(
      <TasksView
        {...base}
        tasks={[{ ...task, status: "claimed", assignee: "approver-user" }]}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /release claim/i }));
    expect(onUnclaim).toHaveBeenCalledWith(task.taskId);
  });
});

describe("DeploymentsView persisted approvals", () => {
  it("prefers the approvals API over audit events when provided", () => {
    const approvals: DeploymentApproval[] = [
      {
        id: "apr-1",
        deploymentId: "dep-1",
        taskId: "task-1",
        approverSubject: "approver-user",
        decision: "approved",
        rationale: "reviewed plan",
        planHash: "p".repeat(64),
        processDefinitionKey: "deployment-approval",
        processDefinitionVersion: 1,
        createdAt: "2026-12-19T12:05:00Z",
      },
    ];
    render(
      <DeploymentsView
        {...{
          workspaceName: "production",
          deployments: [deployment, secondDeployment],
          selectedDeploymentId: "dep-1",
          onSelectDeployment: vi.fn(),
          plan,
          tasks: [],
          auditEvents: [],
          permissions: ALL_PERMISSIONS,
          onRefresh: vi.fn(),
        }}
        approvals={approvals}
      />,
    );
    const region = screen.getByRole("region", { name: "Approvals" });
    expect(within(region).getByText(/approver-user/)).toBeInTheDocument();
    expect(within(region).getByText(/reviewed plan/)).toBeInTheDocument();
    expect(within(region).getByText(/plan p{12}/i)).toBeInTheDocument();
  });
});

describe("AccessView", () => {
  const summary: PermissionSummary = {
    principal: {
      subject: "subject-1",
      kind: "user",
      display_name: "Alice Builder",
      groups: ["product-builders"],
      audiences: ["control-plane"],
    },
    profile_registry_version: "1.0",
    profiles: [
      { name: "builder", version: "1.0", description: "Author assets", permissions: ["asset.read", "asset.write"] },
    ],
    permissions: ["asset.read", "asset.write", "audit.read"],
  };

  const props = {
    summary,
    servicePrincipals: [{ name: "product-orders-runtime", purpose: "runtime", projectProfile: "runtime" }],
    auditEvents: [otherEvent],
    projectName: "retail",
    canWrite: true,
    canAudit: true,
  };

  it("shows the principal, profiles with permission chips, the principals table and the audit tail", () => {
    render(<AccessView {...props} />);
    const principal = screen.getByRole("region", { name: "Principal" });
    expect(within(principal).getByText("Alice Builder")).toBeInTheDocument();
    expect(within(principal).getByText("subject-1")).toBeInTheDocument();
    expect(within(principal).getByText("product-builders")).toBeInTheDocument();

    const profiles = screen.getByRole("region", { name: /project profiles/i });
    expect(within(profiles).getByText(/author assets/i)).toBeInTheDocument();
    expect(within(profiles).getByText("asset.write")).toBeInTheDocument();

    const principals = screen.getByRole("table", { name: /product service principals/i });
    const row = within(principals).getByRole("row", { name: /product-orders-runtime/i });
    expect(within(row).getAllByRole("cell").map((cell) => cell.textContent)).toEqual([
      "product-orders-runtime",
      "runtime",
      "runtime",
    ]);

    const audit = screen.getByRole("region", { name: /audit tail/i });
    expect(within(audit).getByText("asset.created")).toBeInTheDocument();
    expect(within(audit).getByText("asset:orders-db")).toBeInTheDocument();
    expect(within(audit).getByText(/builder-user \(user\)/)).toBeInTheDocument();
    expect(screen.queryByText("Read-only")).not.toBeInTheDocument();
    expect(screen.queryByText(/client_secret|bearer|password/i)).not.toBeInTheDocument();
  });

  it("states that the audit tail needs audit.read and marks the view read-only", () => {
    render(<AccessView {...props} canWrite={false} canAudit={false} />);
    expect(screen.getByText(/the audit tail needs the audit.read permission/i)).toBeInTheDocument();
    expect(screen.getByText("Read-only")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /audit tail/i })).not.toBeInTheDocument();
  });

  it("shows loading, error and empty states", () => {
    const { rerender } = render(<AccessView {...props} loading />);
    expect(screen.getByRole("status")).toHaveTextContent(/loading/i);
    rerender(<AccessView {...props} error="access failed to load" />);
    expect(screen.getByRole("alert")).toHaveTextContent("access failed to load");
    rerender(
      <AccessView {...props} summary={null} servicePrincipals={[]} auditEvents={[]} canAudit={false} />,
    );
    expect(screen.getByText(/no access summary loaded/i)).toBeInTheDocument();
    expect(screen.getByText(/no service principals configured for this project/i)).toBeInTheDocument();
  });
});
