// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ActionRail } from "../src/components/ActionRail";
import { AppShell } from "../src/components/AppShell";
import { ContextHeader } from "../src/components/ContextHeader";
import { Dialog } from "../src/components/Dialog";
import { DikwRail } from "../src/components/DikwRail";
import { LoginScreen } from "../src/components/LoginScreen";
import { NavRail } from "../src/components/NavRail";
import { TopBar } from "../src/components/TopBar";
import type { Stage } from "../src/model/dikw";

const stages: Stage[] = [
  { id: "raw", label: "RAW", layer: "data", state: "done", tone: "ok" },
  { id: "curated", label: "CURATED", layer: "info", state: "done", tone: "ok" },
  { id: "derived", label: "DERIVED", layer: "insight", state: "current", tone: "ok" },
  { id: "actioned", label: "ACTIONED", layer: "action", state: "pending", tone: "muted" },
];

describe("AppShell", () => {
  it("renders banner, navigation, main and the action rail landmarks", () => {
    render(
      <AppShell topBar={<span>top</span>} nav={<span>nav</span>} rail={<span>rail</span>}>
        <p>content</p>
      </AppShell>,
    );
    expect(screen.getByRole("banner")).toHaveTextContent("top");
    expect(screen.getByRole("navigation", { name: /primary/i })).toHaveTextContent("nav");
    expect(screen.getByRole("main")).toHaveTextContent("content");
    expect(screen.getByRole("complementary", { name: /insight and actions/i })).toHaveTextContent("rail");
  });

  it("omits the rail when there is nothing to show", () => {
    render(
      <AppShell topBar={<span>top</span>} nav={<span>nav</span>}>
        <p>content</p>
      </AppShell>,
    );
    expect(screen.queryByRole("complementary")).not.toBeInTheDocument();
  });
});

describe("TopBar", () => {
  const props = {
    current: "Workspace",
    projects: [{ id: "p1", name: "retail", owner: "team", projectProfile: "builder" }],
    workspaces: [{ id: "w1", projectId: "p1", name: "production", environment: "production", logicalIsolation: true }],
    selectedProjectId: "p1",
    selectedWorkspaceId: "w1",
    onProjectChange: vi.fn(),
    onWorkspaceChange: vi.fn(),
    onOpenPalette: vi.fn(),
    onOpenTasks: vi.fn(),
    onSignOut: vi.fn(),
    openTasks: 2,
    identity: "Alice Builder",
  };

  it("shows the brand, breadcrumb switchers, palette trigger, tasks and identity", () => {
    render(<TopBar {...props} />);
    expect(screen.getByText("Alembic")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /alembic logo/i })).toHaveAttribute(
      "src",
      "/alembic-logo.png",
    );
    const breadcrumbs = screen.getByRole("navigation", { name: /breadcrumb/i });
    expect(within(breadcrumbs).getByLabelText("Project")).toHaveValue("p1");
    expect(within(breadcrumbs).getByLabelText("Workspace")).toHaveValue("w1");
    expect(within(breadcrumbs).getByLabelText("Project")).toHaveDisplayValue("retail (team)");
    expect(within(breadcrumbs).getByText("Workspace")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /search datasets/i })).toHaveTextContent("⌘K");
    expect(screen.getByRole("button", { name: /tasks/i })).toHaveTextContent("2");
    expect(screen.getByText("Alice Builder")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /sign out/i })).toBeInTheDocument();
    expect(screen.getByText("production", { selector: ".app-env b" })).toBeInTheDocument();
  });

  it("changes context, opens the palette and opens the tasks", () => {
    render(<TopBar {...props} />);
    fireEvent.change(screen.getByLabelText("Project"), { target: { value: "" } });
    expect(props.onProjectChange).toHaveBeenCalledWith("");
    fireEvent.click(screen.getByRole("button", { name: /search datasets/i }));
    expect(props.onOpenPalette).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /tasks/i }));
    expect(props.onOpenTasks).toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: /sign out/i }));
    expect(props.onSignOut).toHaveBeenCalled();
  });
});

describe("NavRail", () => {
  const items = [
    { id: "workspace" as const, label: "Workspace", group: "Author" as const },
    { id: "catalog" as const, label: "Catalog", group: "Author" as const },
    { id: "deployments" as const, label: "Deployments", group: "Operate" as const },
    { id: "tasks" as const, label: "Tasks", group: "Operate" as const, badge: 1 },
    { id: "access" as const, label: "Access", group: "Operate" as const },
  ];

  it("groups the sections and marks the active one", () => {
    const onSelect = vi.fn();
    render(
      <NavRail items={items} active="catalog" onSelect={onSelect}>
        <span>theme menu</span>
      </NavRail>,
    );
    expect(screen.getByText("Author")).toBeInTheDocument();
    expect(screen.getByText("Operate")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /catalog/i })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("button", { name: /tasks/i })).toHaveTextContent("1");
    expect(screen.getByText("theme menu")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /deployments/i }));
    expect(onSelect).toHaveBeenCalledWith("deployments");
  });
});

describe("ActionRail", () => {
  it("renders the insight, the actions with one primary and the facts", () => {
    const onPrimary = vi.fn();
    render(
      <ActionRail
        insight={{ tone: "ok", sentences: ["All good."], signals: [{ label: "Trust", value: "trusted", tone: "ok" }] }}
        actions={[
          { id: "plan", label: "Request plan", kind: "primary", onClick: onPrimary },
          { id: "obs", label: "Record observation", kind: "secondary", onClick: vi.fn() },
          { id: "rollback", label: "Request rollback", kind: "danger", onClick: vi.fn(), disabled: true, reason: "needs deployment.apply" },
        ]}
        facts={[{ label: "Owner", value: "orders-team" }]}
      />,
    );
    expect(screen.getByRole("heading", { name: /insight/i })).toBeInTheDocument();
    expect(screen.getByText("All good.")).toBeInTheDocument();
    const buttons = screen.getAllByRole("button");
    expect(buttons.filter((button) => button.classList.contains("cp-button-primary"))).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Request plan" })).toHaveClass("cp-button-primary");
    expect(screen.getByRole("button", { name: "Request rollback" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Request rollback" })).toHaveAttribute("title", "needs deployment.apply");
    expect(screen.getByText("orders-team")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Request plan" }));
    expect(onPrimary).toHaveBeenCalled();
  });
});

describe("DikwRail", () => {
  it("renders the four stages with their state and layer", () => {
    render(<DikwRail stages={stages} label="Distillation stage" />);
    const list = screen.getByRole("list", { name: "Distillation stage" });
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(4);
    expect(items[0]).toHaveClass("is-done");
    expect(items[2]).toHaveClass("is-current");
    expect(items[2]).toHaveAttribute("data-layer", "insight");
    expect(items[3]).toHaveClass("is-pending");
  });
});

describe("ContextHeader", () => {
  it("renders the title, kind, status, rail and meta", () => {
    render(
      <ContextHeader
        title="Orders Database"
        kind="database"
        status={{ label: "trusted", tone: "ok" }}
        stages={stages}
        meta={[{ label: "id", value: "orders-db" }, { label: "owner", value: "orders-team" }]}
      />,
    );
    expect(screen.getByRole("heading", { level: 1, name: "Orders Database" })).toBeInTheDocument();
    expect(screen.getByText("database")).toBeInTheDocument();
    expect(screen.getByText("trusted")).toBeInTheDocument();
    expect(screen.getByRole("list", { name: /distillation/i })).toBeInTheDocument();
    expect(screen.getByText("orders-team")).toBeInTheDocument();
  });
});

describe("Dialog", () => {
  it("renders nothing while closed", () => {
    render(
      <Dialog open={false} title="New project" onClose={vi.fn()}>
        <p>body</p>
      </Dialog>,
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("opens with a title, closes on Escape and on the backdrop, and restores focus", () => {
    const onClose = vi.fn();
    render(
      <>
        <button type="button">trigger</button>
        <Dialog open title="New project" onClose={onClose}>
          <input aria-label="Project name" />
        </Dialog>
      </>,
    );
    const dialog = screen.getByRole("dialog", { name: "New project" });
    expect(dialog).toHaveAttribute("aria-modal", "true");
    expect(screen.getByLabelText("Project name")).toHaveFocus();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByTestId("dialog-backdrop"));
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});

describe("LoginScreen", () => {
  it("shows the product statement, the primary action, the issuer and the theme switcher", () => {
    const onLogin = vi.fn();
    render(<LoginScreen error={null} issuer="http://127.0.0.1:5556" onLogin={onLogin} />);
    expect(screen.getByRole("heading", { level: 1, name: "Alembic Control Plane" })).toBeInTheDocument();
    const button = screen.getByRole("button", { name: /sign in with oidc/i });
    expect(button).toHaveClass("cp-button-primary");
    expect(screen.getByText("http://127.0.0.1:5556")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: /theme/i })).toBeInTheDocument();
    fireEvent.click(button);
    expect(onLogin).toHaveBeenCalled();
  });

  it("announces an authentication error", () => {
    render(<LoginScreen error="login failed" issuer="http://idp" onLogin={vi.fn()} />);
    expect(screen.getByRole("alert")).toHaveTextContent("login failed");
  });
});
