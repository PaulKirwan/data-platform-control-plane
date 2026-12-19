// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import type { ReactNode } from "react";

export interface AppShellProps {
  topBar: ReactNode;
  nav: ReactNode;
  rail?: ReactNode;
  children: ReactNode;
}

/** DIKW application shell: top bar, left navigation, main region, action rail. */
export function AppShell({ topBar, nav, rail, children }: AppShellProps) {
  return (
    <div className="app-shell">
      <header className="app-topbar">{topBar}</header>
      <div className="app-body">
        <nav className="app-nav" aria-label="Primary">
          {nav}
        </nav>
        <main className="app-main" id="main">
          {children}
        </main>
        {rail ? (
          <aside className="app-rail" aria-label="Insight and actions">
            {rail}
          </aside>
        ) : null}
      </div>
    </div>
  );
}
