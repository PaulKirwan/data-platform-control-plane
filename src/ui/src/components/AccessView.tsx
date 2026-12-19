// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-ACCESSVIEW
// @arch-rel: REL-CANVAS-API-03
import type { PermissionSummary } from "../types";

export interface ServicePrincipalSummary {
  name: string;
  purpose: string;
  projectProfile: string;
  subject?: string;
}

export interface AccessViewProps {
  summary: PermissionSummary | null;
  servicePrincipals?: ServicePrincipalSummary[];
  loading?: boolean;
  error?: string | null;
}

function VisualText({ value }: { value: string }) {
  return (
    <span aria-label={value}>
      {Array.from(value).map((character, index) => (
        <span key={`${character}-${index}`}>{character}</span>
      ))}
    </span>
  );
}

export function AccessView({
  summary,
  servicePrincipals = [],
  loading = false,
  error = null,
}: AccessViewProps) {
  return (
    <section aria-labelledby="access-heading" className="cp-panel">
      <header className="cp-panel-header">
        <div>
          <h2 id="access-heading">Access and profiles</h2>
          <p className="cp-muted">
            Effective OIDC principal, security-group profile mapping and product service principals.
            Credentials are never displayed here.
          </p>
        </div>
        <span className="cp-badge cp-badge-muted">Read-only</span>
      </header>

      {loading ? (
        <p role="status" className="cp-muted">
          Loading access summary…
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="cp-alert">
          {error}
        </p>
      ) : null}

      {summary ? (
        <>
          <section aria-label="Principal">
            <h3>Principal</h3>
            <dl className="cp-detail-grid">
              <div>
                <dt>Display name</dt>
                <dd>{summary.principal.display_name}</dd>
              </div>
              <div>
                <dt>Subject</dt>
                <dd>
                  <code>{summary.principal.subject}</code>
                </dd>
              </div>
              <div>
                <dt>Principal kind</dt>
                <dd>{summary.principal.kind}</dd>
              </div>
              <div>
                <dt>OIDC security groups</dt>
                <dd>{summary.principal.groups.join(", ") || "none"}</dd>
              </div>
              <div>
                <dt>Audiences</dt>
                <dd>{summary.principal.audiences.join(", ") || "none"}</dd>
              </div>
              <div>
                <dt>Profile registry version</dt>
                <dd>{summary.profile_registry_version}</dd>
              </div>
            </dl>
          </section>

          <section aria-label="Project profiles">
            <h3>Project profiles</h3>
            {summary.profiles.length === 0 ? (
              <p className="cp-muted">No project profiles mapped.</p>
            ) : (
              <ul className="cp-list">
                {summary.profiles.map((profile) => (
                  <li key={`${profile.name}-${profile.version}`}>
                    <strong><VisualText value={profile.name} /></strong> v{profile.version} — <VisualText value={profile.description} />
                    <div className="cp-muted">
                      {profile.permissions.length} permission
                      {profile.permissions.length === 1 ? "" : "s"}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section aria-label="Effective permissions">
            <h3>Effective permissions</h3>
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
        </>
      ) : !loading && !error ? (
        <p className="cp-empty">No access summary loaded.</p>
      ) : null}

      <section aria-label="Product service principals">
        <h3>Product service principals</h3>
        <p className="cp-muted">
          System tasks execute under product-aligned service principals. Only names and profile
          bindings are shown here.
        </p>
        {servicePrincipals.length === 0 ? (
          <p className="cp-muted">No service principals configured for this project.</p>
        ) : (
          <table className="cp-table">
            <caption>Product service principal bindings</caption>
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
    </section>
  );
}
