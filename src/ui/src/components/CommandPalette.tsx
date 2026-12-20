// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import { useEffect, useMemo, useRef, useState } from "react";

export type PaletteGroup = "Navigate" | "Datasets" | "Actions" | "Theme";

export interface PaletteItem {
  id: string;
  group: PaletteGroup;
  label: string;
  hint?: string;
  onSelect: () => void;
}

export interface CommandPaletteProps {
  open: boolean;
  items: readonly PaletteItem[];
  onClose: () => void;
}

const GROUPS: readonly PaletteGroup[] = ["Navigate", "Datasets", "Actions", "Theme"];

/** Cmd+K palette: navigation, datasets, actions and themes, keyboard-first. */
export function CommandPalette({ open, items, onClose }: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase();
    if (!term) {
      return items;
    }
    return items.filter(
      (item) =>
        item.label.toLowerCase().includes(term) || (item.hint ?? "").toLowerCase().includes(term),
    );
  }, [items, query]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActive(0);
      input.current?.focus();
    }
  }, [open]);

  useEffect(() => {
    setActive(0);
  }, [query]);

  useEffect(() => {
    if (!open) {
      return;
    }
    function onKey(event: KeyboardEvent) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        setActive((index) => Math.min(index + 1, Math.max(filtered.length - 1, 0)));
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        setActive((index) => Math.max(index - 1, 0));
      } else if (event.key === "Enter") {
        event.preventDefault();
        filtered[active]?.onSelect();
      } else if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      } else if (event.key === "Tab") {
        // The palette has a single focusable control: keep Tab inside it.
        event.preventDefault();
        input.current?.focus();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open, filtered, active, onClose]);

  if (!open) {
    return null;
  }

  return (
    <div
      className="overlay"
      data-testid="palette-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="palette" role="dialog" aria-modal="true" aria-label="Command palette">
        <input
          ref={input}
          className="palette-input"
          aria-label="Search datasets, pipelines, insights and actions"
          aria-controls="palette-results"
          aria-autocomplete="list"
          value={query}
          placeholder="Jump to a dataset, pipeline, insight or action…"
          onChange={(event) => setQuery(event.target.value)}
        />
        <div className="palette-results" id="palette-results" role="listbox" aria-label="Results">
          {filtered.length === 0 ? (
            <p className="palette-empty">No matches.</p>
          ) : (
            GROUPS.map((group) => {
              const groupItems = filtered.filter((item) => item.group === group);
              if (groupItems.length === 0) {
                return null;
              }
              return (
                <div className="palette-group" key={group}>
                  <h4>{group}</h4>
                  {groupItems.map((item) => {
                    const index = filtered.indexOf(item);
                    return (
                      <div
                        key={item.id}
                        role="option"
                        aria-selected={index === active}
                        className={`palette-item${index === active ? " is-active" : ""}`}
                        onMouseEnter={() => setActive(index)}
                        onClick={() => item.onSelect()}
                      >
                        <span>{item.label}</span>
                        {item.hint ? <span className="palette-hint">{item.hint}</span> : null}
                      </div>
                    );
                  })}
                </div>
              );
            })
          )}
        </div>
        <div className="palette-foot">
          <span>
            <kbd className="kbd">↑↓</kbd> navigate
          </span>
          <span>
            <kbd className="kbd">⏎</kbd> open
          </span>
          <span>
            <kbd className="kbd">esc</kbd> close
          </span>
        </div>
      </div>
    </div>
  );
}
