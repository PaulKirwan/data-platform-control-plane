// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import { useEffect, useRef } from "react";

export interface NoticeProps {
  message: string | null;
  onDismiss: () => void;
  /** Milliseconds before the notice disappears; 0 keeps it until dismissed. */
  timeout?: number;
}

/** Single success notice, announced in a live region and auto-dismissed. */
export function Notice({ message, onDismiss, timeout = 6000 }: NoticeProps) {
  const dismiss = useRef(onDismiss);
  dismiss.current = onDismiss;

  useEffect(() => {
    if (!message || timeout <= 0) {
      return;
    }
    const timer = window.setTimeout(() => dismiss.current(), timeout);
    return () => window.clearTimeout(timer);
  }, [message, timeout]);

  if (!message) {
    return null;
  }
  return (
    <p role="status" className="cp-notice">
      {message}
    </p>
  );
}
