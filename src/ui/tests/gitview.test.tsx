import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { GitView } from "../src/views/GitView";
import type { GitProposal, ProjectPromotion, ProjectSummary, ProjectVersion } from "../src/types";

const project: ProjectSummary = {
  id: "p1",
  name: "orders",
  owner: "orders-team",
  projectProfile: "viewer",
  deliveryMode: "git-managed",
  source: {
    provider: "forgejo",
    repository: "gitci-admin/demo-project",
    manifestPath: "project.yaml",
    defaultBranch: "main",
    credentialsRef: "secret://control-plane/git/forgejo/token",
  },
};

const proposal: GitProposal = {
  id: "prop-1",
  projectId: "p1",
  provider: "forgejo",
  repository: "gitci-admin/demo-project",
  branch: "control-plane/orders-change",
  baseBranch: "main",
  baseCommitSha: "a".repeat(40),
  commitSha: "c".repeat(40),
  manifestPath: "project.yaml",
  title: "Propose orders change",
  pullRequestNumber: 7,
  pullRequestUrl: "https://git.example/gitci-admin/demo-project/pulls/7",
  pipelineStatus: "success",
  drift: { status: "in-sync", localHash: "d".repeat(64) },
  createdBy: "alice",
  createdAt: "2026-12-20T10:00:00Z",
};

const version: ProjectVersion = {
  id: "pver-1",
  projectId: "p1",
  version: "v1",
  desiredState: {},
  sha256: "e".repeat(64),
  createdBy: "alice",
  createdAt: "2026-12-20T10:00:00Z",
};

const promotion: ProjectPromotion = {
  id: "promo-1",
  projectId: "p1",
  version: "v1",
  environment: "develop",
  action: "apply",
  status: "pending_approval",
  rationale: "promote v1",
  diff: { summary: { total: 1, added: 1, removed: 0, changed: 0 } },
  requestedBy: "alice",
  createdAt: "2026-12-20T10:00:00Z",
};

describe("GitView", () => {
  it("binds repositories, proposes changes and displays PR/pipeline/drift status", () => {
    const onBindRepository = vi.fn();
    const onCreateProposal = vi.fn();
    const onRefreshProposal = vi.fn();
    render(
      <GitView
        project={project}
        proposals={[proposal]}
        versions={[]}
        promotions={[]}
        canWrite
        canApprove={false}
        onBindRepository={onBindRepository}
        onCreateProposal={onCreateProposal}
        onRefreshProposal={onRefreshProposal}
      />,
    );
    expect(screen.getByRole("heading", { name: "Git and promotion" })).toBeInTheDocument();
    expect(screen.getByText("git-managed", { selector: "strong" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "PR #7" })).toHaveAttribute(
      "href",
      "https://git.example/gitci-admin/demo-project/pulls/7",
    );
    expect(screen.getByText("success")).toBeInTheDocument();
    expect(screen.getByText("in-sync")).toBeInTheDocument();
    expect(screen.getByText("cccccccccccc")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Refresh status" }));
    expect(onRefreshProposal).toHaveBeenCalledWith("prop-1");

    fireEvent.change(screen.getByLabelText("Proposal title"), { target: { value: "Update manifest" } });
    fireEvent.click(screen.getByRole("button", { name: "Save and propose change" }));
    expect(onCreateProposal).toHaveBeenCalledWith({ title: "Update manifest", body: "" });

    expect(screen.getByLabelText("Credentials reference")).toHaveValue(
      "secret://control-plane/git/forgejo/token",
    );
    fireEvent.change(screen.getByLabelText("Repository"), { target: { value: "gitci-admin/new-repo" } });
    fireEvent.change(screen.getByLabelText("Credentials reference"), {
      target: { value: "secret://control-plane/git/forgejo/custom-token" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Bind repository" }));
    expect(onBindRepository).toHaveBeenCalledWith(
      expect.objectContaining({
        provider: "forgejo",
        repository: "gitci-admin/new-repo",
        credentialsRef: "secret://control-plane/git/forgejo/custom-token",
        deliveryMode: "git-managed",
      }),
    );
    expect(screen.getByText(/git-managed: promotion and deployment run in its Git pipeline/i)).toBeInTheDocument();
  });

  it("creates immutable versions and requests/approves UI-managed promotions", () => {
    const uiProject = { ...project, deliveryMode: "ui-managed" as const, source: undefined };
    const onCreateVersion = vi.fn();
    const onRequestPromotion = vi.fn();
    const onApprovePromotion = vi.fn();
    const onRejectPromotion = vi.fn();
    render(
      <GitView
        project={uiProject}
        proposals={[]}
        versions={[version]}
        promotions={[promotion]}
        canWrite
        canApprove
        onCreateVersion={onCreateVersion}
        onRequestPromotion={onRequestPromotion}
        onApprovePromotion={onApprovePromotion}
        onRejectPromotion={onRejectPromotion}
      />,
    );
    expect(screen.getByText("ui-managed", { selector: "strong" })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Version rationale"), { target: { value: "snapshot v2" } });
    fireEvent.click(screen.getByRole("button", { name: "Create immutable version" }));
    expect(onCreateVersion).toHaveBeenCalledWith({ sourceEnvironment: "develop", rationale: "snapshot v2" });

    expect(screen.getByText(/v1 \(eeeeeeee\)/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Promotion version"), { target: { value: "v1" } });
    fireEvent.change(screen.getByLabelText("Promotion rationale"), { target: { value: "promote to uat" } });
    fireEvent.change(screen.getByLabelText("Promotion environment"), { target: { value: "uat" } });
    fireEvent.click(screen.getByRole("button", { name: "Request promotion approval" }));
    expect(onRequestPromotion).toHaveBeenCalledWith({
      version: "v1",
      environment: "uat",
      sourceEnvironment: "uat",
      action: "apply",
      rationale: "promote to uat",
    });

    expect(screen.getByText("1 change(s)")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    expect(onApprovePromotion).toHaveBeenCalledWith("promo-1", "approved from promotion view");
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(onRejectPromotion).toHaveBeenCalledWith("promo-1", "rejected from promotion view");
  });
});
