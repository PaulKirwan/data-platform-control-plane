// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
export type Tone = "ok" | "warn" | "error" | "muted";

const TONES: Record<string, Tone> = {
  trusted: "ok",
  fresh: "ok",
  passing: "ok",
  healthy: "ok",
  succeeded: "ok",
  completed: "ok",
  allowed: "ok",
  published: "ok",
  active: "ok",
  rolled_back: "ok",
  done: "ok",
  validated: "ok",
  triggered: "ok",
  unvalidated: "muted",
  "trusted-with-warnings": "warn",
  trusted_with_warnings: "warn",
  degraded: "warn",
  stale: "warn",
  late: "warn",
  awaiting_approval: "warn",
  queued: "warn",
  planning: "warn",
  applying: "warn",
  claimed: "warn",
  open: "warn",
  untrusted: "error",
  failing: "error",
  unhealthy: "error",
  failed: "error",
  blocked: "error",
  rejected: "error",
  denied: "error",
};

/** Tone for a status word from the API. Unknown words stay muted; nothing is
 *  treated as healthy unless the API said so. */
export function statusTone(value: string | null | undefined): Tone {
  if (!value) {
    return "muted";
  }
  return TONES[value.toLowerCase()] ?? "muted";
}

/** Worst tone in a set: error, then warn, then muted (no signal), then ok. */
export function worstTone(tones: readonly Tone[]): Tone {
  if (tones.includes("error")) return "error";
  if (tones.includes("warn")) return "warn";
  if (tones.includes("muted")) return "muted";
  return "ok";
}
