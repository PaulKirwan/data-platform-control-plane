# Data Platform Canvas UI — Architectural Specification

> **Version:** 1.0\
> **Scope:** UI layout options for defining, inspecting, and governing data platform project assets (inspired by Microsoft Fabric, Databricks, dbt, and Airflow).\
> **Reference Prototype:** `data_platform_explorer.html`

---

## 1. Purpose & Design Goals

Modern data platforms require authoring and governance interfaces that serve both **analytics/platform engineers** (who care about schemas, Git diffs, and lineage blast radius) and **architects/stakeholders** (who care about medallion stage health, ownership, and SLA compliance).

This specification defines **four interchangeable layout paradigms** backed by a single unified **Project Asset Data Model** and a shared **Contextual Inspector Drawer**.

### Core Design Principles

* **Single Source of Truth:** Every layout renders the same underlying asset graph and declarative YAML contracts.
* **Persistent Contextual Inspection:** Selecting any node, table row, file, or matrix card opens its contract metadata, lineage dependencies, and validation rules without leaving the current view.
* **Surface Failure Modes Early:** Contract health (`Healthy`, `Drift Warning`, `Failing`) is visually encoded across every paradigm using semantic status indicators.
* **Dark-Mode / Developer-First Ergonomics:** High-contrast slate/zinc surfaces with monospace identifiers (`JetBrains Mono`) and sans-serif labels (`Inter`).

---

## 2. Layout Paradigms & Trade-offs

### 2.1 Task Flow + Asset Grid (Microsoft Fabric–style)

**Structure:**

* **Top Zone:** Horizontal medallion lifecycle swimlane (`Ingest → Bronze → Silver → Gold → Consume`) with stage asset counts and roll-up health indicators.
* **Bottom Zone:** Dense, sortable asset inventory table (`Asset Name`, `Type`, `Stage`, `Owner`, `Contract Status`, `Last Modified`).

**Interaction:** Clicking a stage box filters the table below; clicking a row populates the right-hand Inspector.

| Dimension | Assessment |
| :--- | :--- |
| **Primary Strength** | Best for high-level orientation and rapid asset discovery. Non-technical stakeholders immediately grasp the medallion lifecycle while engineers sort/filter dozens of assets in a dense grid. |
| **Failure Mode** | Breaks down when complex many-to-many lineage matters. Hides upstream/downstream coupling between individual assets in the same stage. |

---

### 2.2 Directed Acyclic Graph (DAG) Canvas (dbt / Airflow–style)

**Structure:**

* **Left Zone:** Collapsible Project Explorer tree grouped by asset type (`Pipelines`, `Lakehouses`, `Notebooks`, `Semantic Models`).
* **Center Zone:** Zoomable/pannable dot-grid canvas rendering asset nodes connected by smooth cubic-bezier SVG dependency edges.

**Interaction:** Selecting a node highlights all directly connected upstream/downstream edges with an animated dashed flow and updates the Inspector. Toolbar controls handle zoom (`50%–150%`) and view reset.

| Dimension | Assessment |
| :--- | :--- |
| **Primary Strength** | Unmatched for debugging blast radius, dependency chains, and contract propagation. Visually surfaces failing upstream nodes immediately. |
| **Failure Mode** | Becomes an unreadable "hairball" past \~40 nodes without aggressive domain grouping, collapsing, or minimap filtering. |

---

### 2.3 IDE Workbench / Split-Pane Explorer (VS Code / Databricks–style)

**Structure:**

* **Far Left:** Narrow activity bar (`Explorer`, `Lineage`, `Contracts`, `Git / CI`).
* **Sidebar:** Repository file tree organized by domain (`domain/<domain>/<asset>.yaml`).
* **Center Pane:** Tabbed editor supporting `YAML`, `Form` (visual preview), and `Split` modes.
* **Bottom Drawer:** Collapsible CI / Validation Output terminal simulating contract assertions and drift warnings.

**Interaction:** Switching files updates the editor tab, validation output, and Inspector simultaneously.

| Dimension | Assessment |
| :--- | :--- |
| **Primary Strength** | Fastest workflow for senior engineers practicing Data-as-Code. Keeps Git diffs, YAML/SQL contracts, and CI validation output in one muscle-memory environment. |
| **Failure Mode** | High cognitive barrier for analytics engineers and business stewards; poor big-picture architectural visibility without switching tabs. |

---

### 2.4 Layered Architecture Matrix (Domain × Medallion)

**Structure:**

* **Grid Layout:** Rows represent business domains (`Shared`, `Wealth`, `Risk`); columns represent lifecycle stages (`Ingest`, `Bronze`, `Silver`, `Gold`, `Consume`).
* **Cells:** Display compact asset cards showing SLA target, status dot, asset name, owner, and downstream fan-out count (`→N`). Empty cells render dashed placeholders to highlight architectural gaps.

**Interaction:** Clicking any card opens its full definition in the Inspector.

| Dimension | Assessment |
| :--- | :--- |
| **Primary Strength** | Ideal for enterprise governance, spotting ownership gaps, and seeing domain readiness across every lifecycle stage at a glance. |
| **Failure Mode** | No visual edge connectivity—impossible to trace exact table-to-table dependencies without opening the inspector panel. |

---

## 3. Unified Asset Data Model

All four views consume a single normalized array of project assets:

```json
{
  "id": "silver_positions_bitemporal",
  "name": "silver_positions_bitemporal",
  "type": "Notebook",
  "stage": "Silver",
  "domain": "Wealth",
  "owner": "wealth-quants",
  "contractStatus": "Healthy",
  "sla": "1h",
  "lastModified": "1h ago",
  "rows": "89.2M",
  "upstream": ["bronze_transactions_log"],
  "downstream": ["gold_client_aum_mart", "portfolio_risk_model"],
  "path": "domain/wealth/silver/silver_positions_bitemporal.yaml",
  "dagPos": { "x": 560, "y": 70 },
  "description": "Bitemporal SCD Type 2 ledger tracking valid_time and system_time for client holdings.",
  "rules": [
    { "name": "no_overlapping_intervals()", "status": "pass" },
    { "name": "market_value >= 0", "status": "pass" }
  ],
  "yaml": "version: 2\nasset: silver_positions_bitemporal\n..."
}
```

### Enumerated Field Values

* **`type`:** `Pipeline` | `Lakehouse` | `Notebook` | `Semantic Model`
* **`stage`:** `Ingest` | `Bronze` | `Silver` | `Gold` | `Consume`
* **`domain`:** `Shared` | `Wealth` | `Risk`
* **`contractStatus`:** `Healthy` | `Drift Warning` | `Failing`

---

## 4. Shared Contextual Inspector Drawer

The right-hand Inspector (`320px`–`384px` fixed on desktop; slide-over drawer on viewports `< 1024px`) displays:

1. **Header:** Asset type badge, stage label, and monospace asset name.
2. **Quick Metrics Grid (2×2):** Contract status badge, SLA target, owner handle, and estimated row count.
3. **Description:** Concise operational summary.
4. **Lineage Dependencies:** Interactive upstream (`← id`) and downstream (`id →`) chips that cross-select the target asset in-place.
5. **Validation Rules:** Pass (`✓`), warning (`!`), and fail (`✕`) list for declarative data quality assertions.
6. **Asset Contract (YAML):** Syntax-highlighted read-only preview of the underlying YAML definition.

---

## 5. Visual Design Tokens

| Token Category | Value / Class | Usage |
| :--- | :--- | :--- |
| **Background (Canvas)** | `#020617` (`slate-950`) | Main workspace and code editor background |
| **Surface (Cards / Panels)** | `#09090b` / `#18181b` (`zinc-950`/`900`) | Nodes, sidebars, table headers, inspector drawer |
| **Border** | `#27272a` (`zinc-800`) | Subtle structural dividers |
| **Primary Accent** | `#6366f1` (`indigo-500`) | Active selection rings and highlighted lineage edges |
| **Status: Healthy** | `#34d399` (`emerald-400`) | Passing contracts and healthy stages |
| **Status: Drift Warning** | `#fbbf24` (`amber-400`) | Schema drift and trade-off indicator |
| **Status: Failing** | `#fb7185` (`rose-400`) | Broken contracts and failing CI rules |
| **UI Font** | `Inter` | Headings, navigation, descriptions |
| **Code Font** | `JetBrains Mono` | Asset IDs, YAML, SLA badges, terminal output |