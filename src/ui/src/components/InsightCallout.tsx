// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import type { Insight } from "../model/insight";

export interface InsightCalloutProps {
  insight: Insight;
}

export function InsightCallout({ insight }: InsightCalloutProps) {
  return (
    <section className="cp-insight" data-tone={insight.tone} aria-label="Insight">
      <h3>Insight</h3>
      {insight.sentences.map((sentence, index) => (
        <p key={`${index}-${sentence}`}>{sentence}</p>
      ))}
      {insight.signals.length > 0 ? (
        <div className="cp-chip-row">
          {insight.signals.map((signal) => (
            <span key={signal.label} className={`pill pill-${signal.tone}`}>
              <span className="pill-dot" aria-hidden="true" />
              {signal.label}: {signal.value}
            </span>
          ))}
        </div>
      ) : null}
    </section>
  );
}
