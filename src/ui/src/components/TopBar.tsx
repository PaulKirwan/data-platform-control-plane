// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import type { ProjectSummary, WorkspaceSummary } from "../types";

export interface TopBarProps {
  current: string;
  projects: readonly ProjectSummary[];
  workspaces: readonly WorkspaceSummary[];
  selectedProjectId: string;
  selectedWorkspaceId: string;
  onProjectChange: (id: string) => void;
  onWorkspaceChange: (id: string) => void;
  onOpenPalette: () => void;
  onOpenTasks: () => void;
  onSignOut: () => void;
  openTasks: number;
  identity?: string;
}

/** Brand, breadcrumb switchers (project / workspace / section), palette trigger,
 *  environment, task bell and identity. Creation lives in the action rail and
 *  the command palette, not in the top bar. */
export function TopBar({
  current,
  projects,
  workspaces,
  selectedProjectId,
  selectedWorkspaceId,
  onProjectChange,
  onWorkspaceChange,
  onOpenPalette,
  onOpenTasks,
  onSignOut,
  openTasks,
  identity,
}: TopBarProps) {
  const workspace = workspaces.find((item) => item.id === selectedWorkspaceId);
  return (
    <div className="topbar-inner">
      <div className="app-brand">
        <img className="app-brand-mark" src="/alembic-logo.png" alt="Alembic logo" />
        <span>Alembic</span>
      </div>
      <nav className="app-crumbs" aria-label="Breadcrumb">
        <select
          className="app-switch"
          aria-label="Project"
          value={selectedProjectId}
          onChange={(event) => onProjectChange(event.target.value)}
        >
          <option value="">Select a project</option>
          {projects.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name} ({item.owner})
            </option>
          ))}
        </select>
        <span className="crumb-sep" aria-hidden="true">
          /
        </span>
        <select
          className="app-switch"
          aria-label="Workspace"
          value={selectedWorkspaceId}
          onChange={(event) => onWorkspaceChange(event.target.value)}
        >
          <option value="">Select a workspace</option>
          {workspaces.map((item) => (
            <option key={item.id} value={item.id}>
              {item.name} · {item.environment}
            </option>
          ))}
        </select>
        <span className="crumb-sep" aria-hidden="true">
          /
        </span>
        <span className="crumb is-current">{current}</span>
      </nav>
      <button
        type="button"
        className="app-search"
        aria-label="Search datasets, pipelines, insights"
        onClick={onOpenPalette}
      >
        <span className="app-search-label">Search datasets, pipelines, insights…</span>
        <kbd className="kbd">⌘K</kbd>
      </button>
      {workspace ? (
        <span className="app-env">
          env <b>{workspace.environment}</b>
        </span>
      ) : null}
      <button type="button" className="app-bell" aria-label={`Tasks (${openTasks} open)`} onClick={onOpenTasks}>
        <span aria-hidden="true">✉</span>
        <span className="app-bell-count">{openTasks}</span>
      </button>
      {identity ? <span className="app-identity">{identity}</span> : null}
      <button type="button" className="cp-button cp-button-ghost app-signout" onClick={onSignOut}>
        Sign out
      </button>
    </div>
  );
}
