// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
export interface SkeletonRowsProps {
  /** Announced to assistive technology while the data loads. */
  label: string;
  rows?: number;
}

/** Skeleton rows for tables and lists: no layout shift, and the status text
 *  stays available to screen readers. */
export function SkeletonRows({ label, rows = 3 }: SkeletonRowsProps) {
  return (
    <div className="skeleton-rows" role="status" aria-label={label}>
      <span className="sr-only">{label}…</span>
      {Array.from({ length: rows }, (_, index) => (
        <span className="skeleton-row" key={index} aria-hidden="true" />
      ))}
    </div>
  );
}
