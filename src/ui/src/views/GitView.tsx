// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-PROMOTIONVIEW
// @arch-rel: REL-CANVAS-API-06
// @arch-rel: REL-CANVAS-API-07
import { useState } from "react";
import type { GitProposal, ProjectPromotion, ProjectSummary, ProjectVersion } from "../types";
import { ContextHeader } from "../components/ContextHeader";

export interface GitViewProps {
  project: ProjectSummary | null;
  proposals: readonly GitProposal[];
  versions: readonly ProjectVersion[];
  promotions: readonly ProjectPromotion[];
  canWrite: boolean;
  canApprove: boolean;
  loading?: boolean;
  error?: string | null;
  onBindRepository?: (body: {
    provider: string;
    repository: string;
    manifestPath: string;
    defaultBranch?: string;
    credentialsRef?: string;
    deliveryMode?: "git-managed" | "ui-managed";
  }) => void;
  onCreateProposal?: (body: { title: string; body?: string }) => void;
  onRefreshProposal?: (proposalId: string) => void;
  onCreateVersion?: (body: { sourceEnvironment?: string; rationale?: string }) => void;
  onRequestPromotion?: (body: {
    version?: string;
    environment: "develop" | "uat" | "production";
    sourceEnvironment?: string;
    action: "apply" | "rollback";
    rationale: string;
  }) => void;
  onApprovePromotion?: (promotionId: string, rationale: string) => void;
  onRejectPromotion?: (promotionId: string, rationale: string) => void;
}

const ENVIRONMENTS = ["develop", "uat", "production"] as const;

export function GitView({
  project,
  proposals,
  versions,
  promotions,
  canWrite,
  canApprove,
  loading,
  error,
  onBindRepository,
  onCreateProposal,
  onRefreshProposal,
  onCreateVersion,
  onRequestPromotion,
  onApprovePromotion,
  onRejectPromotion,
}: GitViewProps) {
  const source = project?.source ?? {};
  const [provider, setProvider] = useState(source.provider ?? "forgejo");
  const [repository, setRepository] = useState(source.repository ?? "");
  const [manifestPath, setManifestPath] = useState(source.manifestPath ?? "project.yaml");
  const [defaultBranch, setDefaultBranch] = useState(source.defaultBranch ?? "main");
  const [credentialsRef, setCredentialsRef] = useState(
    source.credentialsRef ?? `secret://control-plane/git/${provider}/token`,
  );
  const [deliveryMode, setDeliveryMode] = useState<"git-managed" | "ui-managed">(
    project?.deliveryMode ?? "git-managed",
  );
  const [proposalTitle, setProposalTitle] = useState("");
  const [proposalBody, setProposalBody] = useState("");
  const [promotionVersion, setPromotionVersion] = useState(versions[0]?.version ?? "");
  const [promotionEnvironment, setPromotionEnvironment] = useState<(typeof ENVIRONMENTS)[number]>("develop");
  const [promotionAction, setPromotionAction] = useState<"apply" | "rollback">("apply");
  const [promotionRationale, setPromotionRationale] = useState("");
  const [versionRationale, setVersionRationale] = useState("");
  const mode = project?.deliveryMode ?? deliveryMode;

  return (
    <>
      <ContextHeader
        title="Git and promotion"
        meta={[
          { label: "mode", value: mode },
          { label: "repo", value: String(source.repository ?? "unbound") },
        ]}
      />
      {error ? (
        <p role="alert" className="cp-alert">
          {error}
        </p>
      ) : null}
      {!project ? (
        <section className="cp-panel">
          <p className="cp-empty">Select a project to manage Git proposals and UI-managed promotion.</p>
        </section>
      ) : (
        <>
          <section className="cp-panel" aria-labelledby="git-binding-heading">
            <h2 id="git-binding-heading">Project repository</h2>
            <p className="cp-muted">
              Delivery mode: <strong>{mode}</strong>. Project code and manifests live in the project repository,
              never in core system repositories.
            </p>
            <div className="cp-form-grid">
              <label>
                Provider
                <select aria-label="Git provider" value={provider} onChange={(event) => setProvider(event.target.value)} disabled={!canWrite}>
                  <option value="forgejo">Forgejo</option>
                  <option value="gitea">Gitea</option>
                  <option value="github">GitHub</option>
                  <option value="gitlab">GitLab</option>
                </select>
              </label>
              <label>
                Repository
                <input aria-label="Repository" value={repository} onChange={(event) => setRepository(event.target.value)} disabled={!canWrite} />
              </label>
              <label>
                Manifest path
                <input aria-label="Manifest path" value={manifestPath} onChange={(event) => setManifestPath(event.target.value)} disabled={!canWrite} />
              </label>
              <label>
                Default branch
                <input aria-label="Default branch" value={defaultBranch} onChange={(event) => setDefaultBranch(event.target.value)} disabled={!canWrite} />
              </label>
              <label>
                Credentials reference
                <input
                  aria-label="Credentials reference"
                  value={credentialsRef}
                  placeholder={`secret://control-plane/git/${provider}/token`}
                  onChange={(event) => setCredentialsRef(event.target.value)}
                  disabled={!canWrite}
                />
              </label>
              <label>
                Delivery mode
                <select aria-label="Delivery mode" value={deliveryMode} onChange={(event) => setDeliveryMode(event.target.value as "git-managed" | "ui-managed")} disabled={!canWrite}>
                  <option value="git-managed">git-managed</option>
                  <option value="ui-managed">ui-managed</option>
                </select>
              </label>
            </div>
            <button
              type="button"
              className="cp-button"
              disabled={!canWrite || !repository.trim()}
              onClick={() =>
                onBindRepository?.({ provider, repository, manifestPath, defaultBranch, credentialsRef, deliveryMode })
              }
            >
              Bind repository
            </button>
          </section>

          <section className="cp-panel" aria-labelledby="git-proposals-heading">
            <h2 id="git-proposals-heading">Repository proposals</h2>
            <p className="cp-muted">Save and propose change opens a branch, commit and pull request in the project repository.</p>
            <div className="cp-form-grid">
              <label>
                Proposal title
                <input aria-label="Proposal title" value={proposalTitle} onChange={(event) => setProposalTitle(event.target.value)} disabled={!canWrite} />
              </label>
              <label>
                Description
                <input aria-label="Proposal description" value={proposalBody} onChange={(event) => setProposalBody(event.target.value)} disabled={!canWrite} />
              </label>
            </div>
            <button
              type="button"
              className="cp-button cp-button-primary"
              disabled={!canWrite || mode !== "git-managed" || !source.repository || !proposalTitle.trim()}
              onClick={() => onCreateProposal?.({ title: proposalTitle, body: proposalBody })}
            >
              Save and propose change
            </button>
            {loading ? <p className="cp-muted">Loading proposals…</p> : null}
            {proposals.length === 0 ? (
              <p className="cp-empty">No Git proposals yet.</p>
            ) : (
              <table className="data-table" aria-label="Git proposals">
                <thead>
                  <tr><th>Branch</th><th>Commit</th><th>Pull request</th><th>Pipeline</th><th>Drift</th><th></th></tr>
                </thead>
                <tbody>
                  {proposals.map((proposal) => (
                    <tr key={proposal.id}>
                      <td>{proposal.branch}</td>
                      <td><code>{proposal.commitSha.slice(0, 12)}</code></td>
                      <td>
                        {proposal.pullRequestUrl ? (
                          <a href={proposal.pullRequestUrl} target="_blank" rel="noreferrer">
                            PR #{proposal.pullRequestNumber ?? "?"}
                          </a>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td>{proposal.pipelineStatus}</td>
                      <td>{proposal.drift?.status ?? "unknown"}</td>
                      <td>
                        <button type="button" className="cp-button" onClick={() => onRefreshProposal?.(proposal.id)}>
                          Refresh status
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>

          <section className="cp-panel" aria-labelledby="ui-promotion-heading">
            <h2 id="ui-promotion-heading">UI-managed versions and promotion</h2>
            {mode !== "ui-managed" ? (
              <p className="cp-muted">
                This project is git-managed: promotion and deployment run in its Git pipeline, not in the control plane.
              </p>
            ) : (
              <>
                <div className="cp-form-grid">
                  <label>
                    Snapshot rationale
                    <input aria-label="Version rationale" value={versionRationale} onChange={(event) => setVersionRationale(event.target.value)} disabled={!canWrite} />
                  </label>
                </div>
                <button
                  type="button"
                  className="cp-button"
                  disabled={!canWrite}
                  onClick={() => onCreateVersion?.({ sourceEnvironment: promotionEnvironment, rationale: versionRationale })}
                >
                  Create immutable version
                </button>
                <p className="cp-muted">
                  Versions: {versions.length === 0 ? "none" : versions.map((item) => `${item.version} (${item.sha256.slice(0, 8)})`).join(", ")}
                </p>
                <div className="cp-form-grid">
                  <label>
                    Version
                    <select aria-label="Promotion version" value={promotionVersion} onChange={(event) => setPromotionVersion(event.target.value)} disabled={!canWrite}>
                      <option value="">--</option>
                      {versions.map((item) => (
                        <option key={item.version} value={item.version}>{item.version}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Environment
                    <select aria-label="Promotion environment" value={promotionEnvironment} onChange={(event) => setPromotionEnvironment(event.target.value as typeof promotionEnvironment)} disabled={!canWrite}>
                      {ENVIRONMENTS.map((item) => (
                        <option key={item} value={item}>{item}</option>
                      ))}
                    </select>
                  </label>
                  <label>
                    Action
                    <select aria-label="Promotion action" value={promotionAction} onChange={(event) => setPromotionAction(event.target.value as "apply" | "rollback")} disabled={!canWrite}>
                      <option value="apply">apply</option>
                      <option value="rollback">rollback</option>
                    </select>
                  </label>
                  <label>
                    Promotion rationale
                    <input aria-label="Promotion rationale" value={promotionRationale} onChange={(event) => setPromotionRationale(event.target.value)} disabled={!canWrite} />
                  </label>
                </div>
                <button
                  type="button"
                  className="cp-button cp-button-primary"
                  disabled={!canWrite || !promotionRationale.trim() || (promotionAction === "apply" && !promotionVersion)}
                  onClick={() =>
                    onRequestPromotion?.({
                      version: promotionAction === "apply" ? promotionVersion : undefined,
                      environment: promotionEnvironment,
                      sourceEnvironment: promotionEnvironment,
                      action: promotionAction,
                      rationale: promotionRationale,
                    })
                  }
                >
                  Request promotion approval
                </button>
                {promotions.length === 0 ? (
                  <p className="cp-empty">No UI-managed promotion requests yet.</p>
                ) : (
                  <table className="data-table" aria-label="Project promotions">
                    <thead>
                      <tr><th>Environment</th><th>Action</th><th>Version</th><th>Status</th><th>Diff</th><th>Requested by</th><th></th></tr>
                    </thead>
                    <tbody>
                      {promotions.map((promotion) => (
                        <tr key={promotion.id}>
                          <td>{promotion.environment}</td>
                          <td>{promotion.action}</td>
                          <td>{promotion.version ?? "—"}</td>
                          <td>{promotion.status}</td>
                          <td>{promotion.diff?.summary ? `${promotion.diff.summary.total ?? 0} change(s)` : "—"}</td>
                          <td>{promotion.requestedBy}</td>
                          <td>
                            {promotion.status === "pending_approval" && canApprove ? (
                              <>
                                <button
                                  type="button"
                                  className="cp-button"
                                  onClick={() => onApprovePromotion?.(promotion.id, "approved from promotion view")}
                                >
                                  Approve
                                </button>
                                <button
                                  type="button"
                                  className="cp-button"
                                  onClick={() => onRejectPromotion?.(promotion.id, "rejected from promotion view")}
                                >
                                  Reject
                                </button>
                              </>
                            ) : null}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </>
            )}
          </section>
        </>
      )}
    </>
  );
}
