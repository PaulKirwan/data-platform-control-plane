// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import { useState } from "react";
import type { ReactNode } from "react";

import { useMediaQuery } from "../hooks/useMediaQuery";
import { RailContext } from "./railContext";

export interface AppShellProps {
  topBar: ReactNode;
  nav: ReactNode;
  rail?: ReactNode;
  children: ReactNode;
}

/** DIKW application shell: top bar, left navigation, main region, action rail. */
export function AppShell({ topBar, nav, rail, children }: AppShellProps) {
  const compact = useMediaQuery("(max-width: 900px)");
  const [expanded, setExpanded] = useState(false);
  const sheet = compact && Boolean(rail);
  const railClass = sheet ? `app-rail is-sheet ${expanded ? "is-expanded" : "is-collapsed"}` : "app-rail";

  return (
    <div className={`app-shell${sheet ? " is-compact" : ""}`}>
      <header className="app-topbar">{topBar}</header>
      <div className="app-body">
        <nav className="app-nav" aria-label="Primary">
          {nav}
        </nav>
        <main className="app-main" id="main">
          {children}
        </main>
        {rail ? (
          <aside className={railClass} aria-label="Insight and actions">
            {sheet ? (
              <RailContext.Provider value={{ collapsed: !expanded }}>
                <div className="rail-sheet-bar">{rail}</div>
              </RailContext.Provider>
            ) : (
              rail
            )}
            {sheet ? (
              <button
                type="button"
                className="cp-button cp-button-ghost rail-sheet-toggle"
                aria-expanded={expanded}
                onClick={() => setExpanded((value) => !value)}
              >
                {expanded ? "Hide details" : "More actions"}
              </button>
            ) : null}
          </aside>
        ) : null}
      </div>
    </div>
  );
}
