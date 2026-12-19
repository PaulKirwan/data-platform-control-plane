// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import type { Stage } from "../model/dikw";

export interface DikwRailProps {
  stages: readonly Stage[];
  label: string;
}

/** 4-stage distillation rail: RAW → CURATED → DERIVED → ACTIONED. */
export function DikwRail({ stages, label }: DikwRailProps) {
  return (
    <div className="dikw-rail" role="list" aria-label={label}>
      {stages.map((stage, index) => (
        <span
          key={stage.id}
          role="listitem"
          className={`stage is-${stage.state}`}
          data-layer={stage.layer}
          data-tone={stage.tone}
          aria-label={`${stage.label} ${stage.state}${stage.note ? ` (${stage.note})` : ""}`}
        >
          {index > 0 ? (
            <span className="dikw-arrow" aria-hidden="true">
              →
            </span>
          ) : null}
          <span className="stage-dot" aria-hidden="true" />
          <span className="stage-label">{stage.label}</span>
          <small className="stage-layer">{stage.layer}</small>
          {stage.note ? <small className="stage-note">{stage.note}</small> : null}
        </span>
      ))}
    </div>
  );
}
