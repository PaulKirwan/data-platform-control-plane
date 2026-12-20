// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
export type SectionId = "workspace" | "catalog" | "deployments" | "tasks" | "git" | "access";

export interface SectionDef {
  id: SectionId;
  label: string;
  group: "Author" | "Operate";
  /** Key used after `g` for keyboard navigation. */
  shortcut: string;
}

export const SECTIONS: readonly SectionDef[] = [
  { id: "workspace", label: "Workspace", group: "Author", shortcut: "w" },
  { id: "catalog", label: "Catalog", group: "Author", shortcut: "c" },
  { id: "deployments", label: "Deployments", group: "Operate", shortcut: "d" },
  { id: "tasks", label: "Tasks", group: "Operate", shortcut: "t" },
  { id: "git", label: "Git & Promote", group: "Operate", shortcut: "p" },
  { id: "access", label: "Access", group: "Operate", shortcut: "a" },
];
