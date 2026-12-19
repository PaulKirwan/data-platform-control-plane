// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import type { ReactNode } from "react";

import type { Stage } from "../model/dikw";
import type { Tone } from "../model/status";
import { DikwRail } from "./DikwRail";

export interface ContextHeaderProps {
  title: string;
  kind?: string;
  status?: { label: string; tone: Tone };
  stages?: readonly Stage[];
  meta?: ReadonlyArray<{ label: string; value: ReactNode }>;
  actions?: ReactNode;
}

export function ContextHeader({ title, kind, status, stages, meta, actions }: ContextHeaderProps) {
  return (
    <header className="context-header">
      <div className="context-top">
        <h1>{title}</h1>
        {kind ? <span className="chip">{kind}</span> : null}
        {status ? (
          <span className={`pill pill-${status.tone}`}>
            <span className="pill-dot" aria-hidden="true" />
            {status.label}
          </span>
        ) : null}
        {actions}
      </div>
      {stages ? <DikwRail stages={stages} label="Distillation stage" /> : null}
      {meta && meta.length > 0 ? (
        <dl className="context-meta">
          {meta.map((item) => (
            <div key={item.label}>
              <dt>{item.label}</dt>
              <dd>{item.value}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </header>
  );
}
