// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import { createContext } from "react";

/** Rail layout state shared by the shell and the rail. `collapsed` is true
 *  while the bottom sheet shows only the primary action. */
export const RailContext = createContext<{ collapsed: boolean }>({ collapsed: false });
