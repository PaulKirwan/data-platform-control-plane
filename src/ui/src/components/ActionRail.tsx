// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import type { ReactNode } from "react";

import type { Insight } from "../model/insight";
import { InsightCallout } from "./InsightCallout";

export type RailActionKind = "primary" | "secondary" | "danger" | "ghost";

export interface RailAction {
  id: string;
  label: string;
  kind: RailActionKind;
  onClick: () => void;
  disabled?: boolean;
  /** Why the action is unavailable; shown as the button title. */
  reason?: string;
}

export interface RailFact {
  label: string;
  value: ReactNode;
}

export interface ActionRailProps {
  insight?: Insight | null;
  actions?: readonly RailAction[];
  facts?: readonly RailFact[];
  children?: ReactNode;
}

const KIND_CLASS: Record<RailActionKind, string> = {
  primary: "cp-button cp-button-primary",
  secondary: "cp-button",
  danger: "cp-button cp-button-danger",
  ghost: "cp-button cp-button-ghost",
};

/** Contextual rail: insight first, then the actions (one primary), then facts. */
export function ActionRail({ insight, actions = [], facts = [], children }: ActionRailProps) {
  return (
    <div className="rail-inner">
      {insight ? <InsightCallout insight={insight} /> : null}
      {actions.length > 0 ? (
        <section className="rail-section">
          <h3>Actions</h3>
          <div className="rail-actions">
            {actions.map((action) => (
              <button
                key={action.id}
                type="button"
                className={KIND_CLASS[action.kind]}
                disabled={action.disabled}
                title={action.reason}
                onClick={action.onClick}
              >
                {action.label}
              </button>
            ))}
          </div>
        </section>
      ) : null}
      {facts.length > 0 ? (
        <section className="rail-section rail-facts">
          {facts.map((fact) => (
            <div className="rail-fact" key={fact.label}>
              <span>{fact.label}</span>
              <b>{fact.value}</b>
            </div>
          ))}
        </section>
      ) : null}
      {children}
    </div>
  );
}
