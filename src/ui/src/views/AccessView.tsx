// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-ACCESSVIEW
// @arch-rel: REL-CANVAS-API-03
import { SkeletonRows } from "../components/Skeleton";
import type { AuditEvent, PermissionSummary } from "../types";

export interface ServicePrincipalSummary {
  name: string;
  purpose: string;
  projectProfile: string;
  subject?: string;
}

export interface AccessViewProps {
  summary: PermissionSummary | null;
  servicePrincipals: readonly ServicePrincipalSummary[];
  auditEvents: readonly AuditEvent[];
  projectName?: string | null;
  canWrite: boolean;
  canAudit: boolean;
  loading?: boolean;
  error?: string | null;
}

/** Access view: principal card, project profiles with permission chips,
 *  product service principals and the audit tail. Registration and teardown
 *  are rail actions that open dialogs; credentials are never displayed. */
export function AccessView({
  summary,
  servicePrincipals,
  auditEvents,
  projectName,
  canWrite,
  canAudit,
  loading = false,
  error = null,
}: AccessViewProps) {
  return (
    <>
      <section className="cp-panel" aria-label="Principal">
        <header className="cp-panel-header">
          <div>
            <h2>Principal</h2>
            <p className="cp-muted">
              Effective OIDC principal{projectName ? ` for ${projectName}` : ""}. Credentials are
              never displayed here.
            </p>
          </div>
          {!canWrite ? <span className="cp-badge cp-badge-muted">Read-only</span> : null}
        </header>

        {loading ? <SkeletonRows label="Loading access summary" rows={3} /> : null}

        {error ? (
          <p role="alert" className="cp-alert">
            {error}
          </p>
        ) : null}

        {summary ? (
          <table className="data-table" aria-label="Principal facts">
            <tbody>
              <tr>
                <th scope="row">Display name</th>
                <td>{summary.principal.display_name}</td>
              </tr>
              <tr>
                <th scope="row">Subject</th>
                <td>
                  <code>{summary.principal.subject}</code>
                </td>
              </tr>
              <tr>
                <th scope="row">Principal kind</th>
                <td>{summary.principal.kind}</td>
              </tr>
              <tr>
                <th scope="row">OIDC security groups</th>
                <td>{summary.principal.groups.join(", ") || "none"}</td>
              </tr>
              <tr>
                <th scope="row">Audiences</th>
                <td>{summary.principal.audiences.join(", ") || "none"}</td>
              </tr>
              <tr>
                <th scope="row">Profile registry version</th>
                <td>{summary.profile_registry_version}</td>
              </tr>
            </tbody>
          </table>
        ) : !loading && !error ? (
          <p className="cp-empty">No access summary loaded.</p>
        ) : null}
      </section>

      {summary ? (
        <div className="access-grid">
          <section className="cp-panel" aria-label="Project profiles">
            <h2>Project profiles</h2>
            {summary.profiles.length === 0 ? (
              <p className="cp-muted">No project profiles mapped.</p>
            ) : (
              <ul className="cp-list">
                {summary.profiles.map((profile) => (
                  <li key={`${profile.name}-${profile.version}`}>
                    <strong>{profile.name}</strong>
                    {` v${profile.version} — ${profile.description}`}
                    <div className="cp-chip-row">
                      {profile.permissions.map((permission) => (
                        <code key={permission} className="cp-chip">
                          {permission}
                        </code>
                      ))}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="cp-panel" aria-label="Effective permissions">
            <h2>Effective permissions</h2>
            {summary.permissions.length === 0 ? (
              <p className="cp-muted">No permissions granted.</p>
            ) : (
              <div className="cp-chip-row">
                {summary.permissions.map((permission) => (
                  <code key={permission} className="cp-chip">
                    {permission}
                  </code>
                ))}
              </div>
            )}
          </section>
        </div>
      ) : null}

      <section className="cp-panel" aria-label="Service principals">
        <h2>Product service principals</h2>
        <p className="cp-muted">
          System tasks execute under product-aligned service principals. Only names and profile
          bindings are shown here.
        </p>
        {servicePrincipals.length === 0 ? (
          <p className="cp-muted">No service principals configured for this project.</p>
        ) : (
          <table className="data-table" aria-label="Product service principals">
            <thead>
              <tr>
                <th scope="col">Principal</th>
                <th scope="col">Purpose</th>
                <th scope="col">Project profile</th>
              </tr>
            </thead>
            <tbody>
              {servicePrincipals.map((principal) => (
                <tr key={principal.name}>
                  <td>
                    <code>{principal.name}</code>
                  </td>
                  <td>{principal.purpose}</td>
                  <td>{principal.projectProfile}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {canAudit ? (
        <section className="cp-panel" aria-label="Audit tail">
          <h2>Audit tail</h2>
          <p className="cp-muted">The latest {auditEvents.length} audit events for this platform.</p>
          {auditEvents.length === 0 ? (
            <p className="cp-muted">No audit events loaded.</p>
          ) : (
            <div className="table-scroll">
              <table className="data-table" aria-label="Audit events">
                <thead>
                  <tr>
                    <th scope="col">Occurred</th>
                    <th scope="col">Action</th>
                    <th scope="col">Outcome</th>
                    <th scope="col">Resource</th>
                    <th scope="col">Initiator</th>
                  </tr>
                </thead>
                <tbody>
                  {auditEvents.map((event) => (
                    <tr key={event.event_id}>
                      <td>{event.timestamp}</td>
                      <td>{event.action}</td>
                      <td>{event.outcome}</td>
                      <td>{`${event.resource.type}:${event.resource.id}`}</td>
                      <td>{`${event.initiator.subject} (${event.initiator.kind})`}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      ) : (
        <p className="cp-muted">The audit tail needs the audit.read permission.</p>
      )}
    </>
  );
}
