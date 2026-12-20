// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CommandPalette } from "../src/components/CommandPalette";
import type { PaletteItem } from "../src/components/CommandPalette";

function items(onSelect: (id: string) => void): PaletteItem[] {
  return [
    { id: "nav-workspace", group: "Navigate", label: "Workspace", hint: "g w", onSelect: () => onSelect("nav-workspace") },
    { id: "nav-catalog", group: "Navigate", label: "Catalog", hint: "g c", onSelect: () => onSelect("nav-catalog") },
    { id: "data-orders", group: "Datasets", label: "orders-db", hint: "database", onSelect: () => onSelect("data-orders") },
    { id: "act-plan", group: "Actions", label: "Request plan", onSelect: () => onSelect("act-plan") },
    { id: "theme-dark", group: "Theme", label: "Mission Control", hint: "dark", onSelect: () => onSelect("theme-dark") },
  ];
}

describe("CommandPalette", () => {
  it("renders nothing while closed", () => {
    render(<CommandPalette open={false} items={items(vi.fn())} onClose={vi.fn()} />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("groups the items and focuses the input when open", () => {
    render(<CommandPalette open items={items(vi.fn())} onClose={vi.fn()} />);
    expect(screen.getByRole("dialog", { name: /command palette/i })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Navigate" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Datasets" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Actions" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Theme" })).toBeInTheDocument();
    expect(screen.getByRole("textbox")).toHaveFocus();
  });

  it("filters by label and hint, and says when nothing matches", () => {
    render(<CommandPalette open items={items(vi.fn())} onClose={vi.fn()} />);
    const input = screen.getByRole("textbox");
    fireEvent.change(input, { target: { value: "database" } });
    expect(screen.getByRole("option", { name: /orders-db/i })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /workspace/i })).not.toBeInTheDocument();
    fireEvent.change(input, { target: { value: "zzz" } });
    expect(screen.getByText(/no matches/i)).toBeInTheDocument();
  });

  it("moves the active item with the arrow keys and runs it with Enter", () => {
    const onSelect = vi.fn();
    render(<CommandPalette open items={items(onSelect)} onClose={vi.fn()} />);
    const options = screen.getAllByRole("option");
    expect(options[0]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(document, { key: "ArrowDown" });
    expect(screen.getAllByRole("option")[1]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(document, { key: "ArrowUp" });
    expect(screen.getAllByRole("option")[0]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(document, { key: "Enter" });
    expect(onSelect).toHaveBeenCalledWith("nav-workspace");
  });

  it("runs a clicked item and closes on Escape", () => {
    const onSelect = vi.fn();
    const onClose = vi.fn();
    render(<CommandPalette open items={items(onSelect)} onClose={onClose} />);
    fireEvent.click(screen.getByRole("option", { name: /mission control/i }));
    expect(onSelect).toHaveBeenCalledWith("theme-dark");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });

  it("closes when the backdrop is clicked", () => {
    const onClose = vi.fn();
    render(<CommandPalette open items={items(vi.fn())} onClose={onClose} />);
    fireEvent.click(screen.getByTestId("palette-backdrop"));
    expect(onClose).toHaveBeenCalled();
  });

  it("keeps the listbox semantics for the results", () => {
    render(<CommandPalette open items={items(vi.fn())} onClose={vi.fn()} />);
    const listbox = screen.getByRole("listbox");
    expect(within(listbox).getAllByRole("option")).toHaveLength(5);
  });
});
