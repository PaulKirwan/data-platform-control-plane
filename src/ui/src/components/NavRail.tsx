// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import type { ReactNode } from "react";

import type { SectionId } from "../model/sections";

export interface NavItem {
  id: SectionId;
  label: string;
  group: "Author" | "Operate";
  badge?: number;
}

export interface NavRailProps {
  items: readonly NavItem[];
  active: SectionId;
  onSelect: (id: SectionId) => void;
  children?: ReactNode;
}

const GROUPS: ReadonlyArray<NavItem["group"]> = ["Author", "Operate"];

export function NavRail({ items, active, onSelect, children }: NavRailProps) {
  return (
    <div className="nav-rail">
      {GROUPS.map((group) => (
        <div className="nav-group" key={group}>
          <div className="nav-group-label">{group}</div>
          {items
            .filter((item) => item.group === group)
            .map((item) => (
              <button
                key={item.id}
                type="button"
                className={`nav-item${item.id === active ? " is-active" : ""}`}
                aria-current={item.id === active ? "page" : undefined}
                title={item.label}
                onClick={() => onSelect(item.id)}
              >
                <span className="nav-glyph" aria-hidden="true">
                  {item.label.charAt(0).toUpperCase()}
                </span>
                <span className="nav-label">{item.label}</span>
                {item.badge ? <span className="nav-badge">{item.badge}</span> : null}
              </button>
            ))}
        </div>
      ))}
      <div className="nav-footer">{children}</div>
    </div>
  );
}
