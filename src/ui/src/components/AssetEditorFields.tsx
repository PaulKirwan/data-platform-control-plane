import { useState } from "react";
import type {
  AssetDefinition,
  AssetKind,
  AssetLayer,
  AssetTrustDeclaration,
  ReportValidation,
  ServicePrincipal,
} from "../types";
import { defaultConfiguration, draftTrust } from "../model/workspaceModel";

const ASSET_KINDS: AssetKind[] = [
  "database",
  "stream",
  "logging",
  "report",
  "web_interface",
  "pipeline",
  "component",
  "agent_tool",
];

const LAYERS: AssetLayer[] = ["platform", "bronze", "silver", "gold", "serving"];
const CLASSIFICATIONS = ["public", "internal", "confidential", "restricted"] as const;
const LIFECYCLES = ["draft", "published", "deprecated", "retired"] as const;
const DISCOVERABILITIES = ["catalog", "project", "private"] as const;
const QUALITY_GATES = ["block-publish", "block-deploy", "warn-only"] as const;

const REQUIRED_CONFIG: Record<AssetKind, readonly string[]> = {
  database: ["catalog", "schema", "table"],
  stream: ["topic", "retention"],
  logging: ["dataset", "retention"],
  report: ["semanticModel", "refreshSchedule"],
  web_interface: ["route", "authProfile"],
  pipeline: ["orchestrator", "job", "schedule"],
  component: ["runtime", "entrypoint"],
  agent_tool: ["toolName", "readOnly", "maxRows", "timeoutSeconds"],
};

function csv(value: string): string[] {
  return value
    .split(/[,\n]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function listText(value: unknown): string {
  return Array.isArray(value) ? value.join(", ") : "";
}

function panelsText(value: unknown): string {
  if (!Array.isArray(value)) return "";
  return value
    .map((item) => {
      if (typeof item === "string") return item;
      if (!item || typeof item !== "object") return "";
      const panel = item as Record<string, unknown>;
      return [panel.title, panel.visual, panel.metric, panel.dimension]
        .map((part) => String(part ?? ""))
        .join(" | ")
        .replace(/\s*\|\s*$/g, "");
    })
    .filter(Boolean)
    .join("\n");
}

function parsePanels(value: string): Array<Record<string, string>> {
  return value
    .split(/\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const [title = "", visual = "", metric = "", dimension = ""] = line
        .split("|")
        .map((part) => part.trim());
      const panel: Record<string, string> = { title };
      if (visual) panel.visual = visual;
      if (metric) panel.metric = metric;
      if (dimension) panel.dimension = dimension;
      return panel;
    });
}

export interface AssetEditorFieldsProps {
  draft: AssetDefinition;
  servicePrincipals?: readonly ServicePrincipal[];
  onChange: (next: AssetDefinition) => void;
  onPreviewReport?: (draft: AssetDefinition) => Promise<ReportValidation>;
}

/** Contract and kind-specific asset fields shared by create and edit dialogs. */
export function AssetEditorFields({
  draft,
  servicePrincipals = [],
  onChange,
  onPreviewReport,
}: AssetEditorFieldsProps) {
  const [reportPreview, setReportPreview] = useState<ReportValidation | null>(null);
  const [reportPreviewError, setReportPreviewError] = useState<string | null>(null);
  const [reportPreviewLoading, setReportPreviewLoading] = useState(false);
  const configuration = draft.configuration ?? {};
  const trust: AssetTrustDeclaration = draft.trust ?? draftTrust();
  const lineage = trust.lineage ?? draftTrust().lineage;
  const quality = trust.quality ?? draftTrust().quality;
  const lifecycle = trust.status ?? "draft";
  const discoverability = trust.discoverability ?? "catalog";
  const qualityGate = quality.deploymentGate ?? "block-deploy";

  function updateConfig(key: string, value: unknown) {
    const next: Record<string, unknown> = { ...configuration };
    const empty =
      value === undefined ||
      value === "" ||
      (Array.isArray(value) && value.length === 0);
    if (empty && !REQUIRED_CONFIG[draft.kind].includes(key)) {
      delete next[key];
    } else {
      next[key] = value;
    }
    onChange({ ...draft, configuration: next });
  }

  function updateTrust(mutator: (next: AssetTrustDeclaration) => void) {
    const next = JSON.parse(JSON.stringify(trust)) as AssetTrustDeclaration;
    mutator(next);
    onChange({ ...draft, trust: next });
  }

  function changeKind(kind: AssetKind) {
    onChange({
      ...draft,
      kind,
      configuration: defaultConfiguration(kind),
      contract: draft.contract.startsWith("CONTRACT-DRAFT-")
        ? `CONTRACT-DRAFT-${kind.toUpperCase().replace(/_/g, "-")}`
        : draft.contract,
    });
  }

  async function validateReportPreview() {
    if (!onPreviewReport) return;
    setReportPreviewLoading(true);
    setReportPreviewError(null);
    try {
      setReportPreview(await onPreviewReport(draft));
    } catch (cause) {
      setReportPreview(null);
      setReportPreviewError(cause instanceof Error ? cause.message : "Report validation failed");
    } finally {
      setReportPreviewLoading(false);
    }
  }

  const reportPreviewText = reportPreview
    ? reportPreview.queryPreview
        .map((item) => `-- ${item.title}\n${item.query}`)
        .join("\n\n")
    : "";

  return (
    <>
      <label className="cp-field">
        <span>Kind</span>
        <select
          aria-label="Asset kind"
          value={draft.kind}
          onChange={(event) => changeKind(event.target.value as AssetKind)}
        >
          {ASSET_KINDS.map((kind) => (
            <option key={kind} value={kind}>
              {kind}
            </option>
          ))}
        </select>
      </label>
      <label className="cp-field">
        <span>Asset id</span>
        <input
          aria-label="Asset id"
          value={draft.id}
          onChange={(event) => onChange({ ...draft, id: event.target.value })}
          required
        />
      </label>
      <label className="cp-field">
        <span>Asset name</span>
        <input
          aria-label="Asset name"
          value={draft.name}
          onChange={(event) => onChange({ ...draft, name: event.target.value })}
          required
        />
      </label>
      <label className="cp-field">
        <span>Description</span>
        <input
          aria-label="Description"
          value={draft.description ?? ""}
          onChange={(event) => onChange({ ...draft, description: event.target.value })}
        />
      </label>
      <label className="cp-field">
        <span>Asset owner</span>
        <input
          aria-label="Asset owner"
          value={draft.owner}
          onChange={(event) => onChange({ ...draft, owner: event.target.value })}
          required
        />
      </label>
      <label className="cp-field">
        <span>Asset service principal</span>
        <select
          aria-label="Asset service principal"
          value={draft.servicePrincipal}
          onChange={(event) => onChange({ ...draft, servicePrincipal: event.target.value })}
          required
        >
          <option value="">Select a service principal</option>
          {servicePrincipals.some((principal) => principal.name === draft.servicePrincipal)
            ? null
            : draft.servicePrincipal ? (
                <option value={draft.servicePrincipal}>{draft.servicePrincipal}</option>
              ) : null}
          {servicePrincipals.map((principal) => (
            <option key={principal.name} value={principal.name}>
              {principal.name}
            </option>
          ))}
        </select>
      </label>
      <label className="cp-field">
        <span>Classification</span>
        <select
          aria-label="Classification"
          value={draft.classification}
          onChange={(event) =>
            onChange({
              ...draft,
              classification: event.target.value as AssetDefinition["classification"],
            })
          }
        >
          {CLASSIFICATIONS.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </label>
      <label className="cp-field">
        <span>Layer</span>
        <select
          aria-label="Layer"
          value={draft.layer ?? "platform"}
          onChange={(event) =>
            onChange({ ...draft, layer: event.target.value as AssetLayer })
          }
        >
          {LAYERS.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </label>
      <label className="cp-field">
        <span>Lifecycle</span>
        <select
          aria-label="Lifecycle"
          value={lifecycle}
          onChange={(event) =>
            updateTrust((next) => {
              next.status = event.target.value as AssetTrustDeclaration["status"];
            })
          }
        >
          {LIFECYCLES.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </label>
      <label className="cp-field">
        <span>Source system</span>
        <input
          aria-label="Source system"
          value={lineage.sourceSystem}
          onChange={(event) =>
            updateTrust((next) => {
              next.lineage.sourceSystem = event.target.value;
            })
          }
        />
      </label>
      <label className="cp-field">
        <span>Contract</span>
        <input
          aria-label="Contract"
          value={draft.contract}
          onChange={(event) => onChange({ ...draft, contract: event.target.value })}
          required
        />
      </label>
      <label className="cp-field">
        <span>Schema version</span>
        <input
          aria-label="Schema version"
          value={draft.schemaVersion}
          onChange={(event) => onChange({ ...draft, schemaVersion: event.target.value })}
          required
        />
      </label>
      <label className="cp-field">
        <span>Freshness SLA</span>
        <input
          aria-label="Freshness SLA"
          value={draft.freshnessSla}
          onChange={(event) => onChange({ ...draft, freshnessSla: event.target.value })}
          required
        />
      </label>
      <label className="cp-field">
        <span>Trust quality declaration</span>
        <select
          aria-label="Trust quality declaration"
          value={qualityGate}
          onChange={(event) =>
            updateTrust((next) => {
              next.quality.deploymentGate = event.target.value as AssetTrustDeclaration["quality"]["deploymentGate"];
            })
          }
        >
          {QUALITY_GATES.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </label>
      <label className="cp-field">
        <span>Trust discoverability</span>
        <select
          aria-label="Trust discoverability"
          value={discoverability}
          onChange={(event) =>
            updateTrust((next) => {
              next.discoverability = event.target.value as AssetTrustDeclaration["discoverability"];
            })
          }
        >
          {DISCOVERABILITIES.map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
      </label>

      <label className="cp-field">
        <span>Source connection reference</span>
        <input
          aria-label="Source connection reference"
          placeholder="secret://control-plane/source"
          value={String(configuration.connection_ref ?? "")}
          onChange={(event) => updateConfig("connection_ref", event.target.value)}
        />
      </label>

      {draft.kind === "database" ? (
        <>
          <label className="cp-field">
            <span>Asset catalog</span>
            <input
              aria-label="Asset catalog"
              value={String(configuration.catalog ?? "")}
              onChange={(event) => updateConfig("catalog", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Asset schema</span>
            <input
              aria-label="Asset schema"
              value={String(configuration.schema ?? "")}
              onChange={(event) => updateConfig("schema", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Asset table</span>
            <input
              aria-label="Asset table"
              value={String(configuration.table ?? "")}
              onChange={(event) => updateConfig("table", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Database format</span>
            <input
              aria-label="Database format"
              value={String(configuration.format ?? "iceberg")}
              onChange={(event) => updateConfig("format", event.target.value)}
            />
          </label>
          <label className="cp-field">
            <span>Database location</span>
            <input
              aria-label="Database location"
              value={String(configuration.location ?? "")}
              onChange={(event) => updateConfig("location", event.target.value)}
            />
          </label>
        </>
      ) : null}

      {draft.kind === "pipeline" ? (
        <>
          <label className="cp-field">
            <span>Pipeline orchestrator</span>
            <select
              aria-label="Pipeline orchestrator"
              value={String(configuration.orchestrator ?? "dagster")}
              onChange={(event) => updateConfig("orchestrator", event.target.value)}
            >
              <option value="dagster">dagster</option>
            </select>
          </label>
          <label className="cp-field">
            <span>Pipeline job</span>
            <input
              aria-label="Pipeline job"
              value={String(configuration.job ?? "")}
              onChange={(event) => updateConfig("job", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Pipeline schedule</span>
            <input
              aria-label="Pipeline schedule"
              value={String(configuration.schedule ?? "")}
              onChange={(event) => updateConfig("schedule", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Pipeline engine</span>
            <select
              aria-label="Pipeline engine"
              value={String(configuration.engine ?? "spark")}
              onChange={(event) => updateConfig("engine", event.target.value)}
            >
              <option value="spark">spark</option>
              <option value="flink">flink</option>
            </select>
          </label>
          <label className="cp-field">
            <span>Pipeline inputs</span>
            <input
              aria-label="Pipeline inputs"
              placeholder="platform.zava_bronze.raw"
              value={listText(configuration.inputs)}
              onChange={(event) => updateConfig("inputs", csv(event.target.value))}
            />
          </label>
          <label className="cp-field">
            <span>Pipeline outputs</span>
            <input
              aria-label="Pipeline outputs"
              placeholder="platform.zava_silver.raw"
              value={listText(configuration.outputs)}
              onChange={(event) => updateConfig("outputs", csv(event.target.value))}
            />
          </label>
        </>
      ) : null}

      {draft.kind === "stream" ? (
        <>
          <label className="cp-field">
            <span>Stream topic</span>
            <input
              aria-label="Stream topic"
              value={String(configuration.topic ?? "")}
              onChange={(event) => updateConfig("topic", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Stream retention</span>
            <input
              aria-label="Stream retention"
              value={String(configuration.retention ?? "")}
              onChange={(event) => updateConfig("retention", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Stream partitions</span>
            <input
              aria-label="Stream partitions"
              type="number"
              value={Number(configuration.partitions ?? 1)}
              onChange={(event) => updateConfig("partitions", Number(event.target.value))}
            />
          </label>
          <label className="cp-field">
            <span>Stream cleanup policy</span>
            <select
              aria-label="Stream cleanup policy"
              value={String(configuration.cleanupPolicy ?? "delete")}
              onChange={(event) => updateConfig("cleanupPolicy", event.target.value)}
            >
              <option value="delete">delete</option>
              <option value="compact">compact</option>
              <option value="compact,delete">compact,delete</option>
            </select>
          </label>
        </>
      ) : null}

      {draft.kind === "logging" ? (
        <>
          <label className="cp-field">
            <span>Logging dataset</span>
            <input
              aria-label="Logging dataset"
              value={String(configuration.dataset ?? "")}
              onChange={(event) => updateConfig("dataset", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Logging retention</span>
            <input
              aria-label="Logging retention"
              value={String(configuration.retention ?? "")}
              onChange={(event) => updateConfig("retention", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Redaction policy</span>
            <input
              aria-label="Redaction policy"
              value={String(configuration.redactionPolicy ?? "")}
              onChange={(event) => updateConfig("redactionPolicy", event.target.value)}
            />
          </label>
        </>
      ) : null}

      {draft.kind === "report" ? (
        <>
          <label className="cp-field">
            <span>Report semantic model</span>
            <input
              aria-label="Report semantic model"
              value={String(configuration.semanticModel ?? "")}
              onChange={(event) => updateConfig("semanticModel", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Report refresh schedule</span>
            <input
              aria-label="Report refresh schedule"
              value={String(configuration.refreshSchedule ?? "")}
              onChange={(event) => updateConfig("refreshSchedule", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Report format</span>
            <select
              aria-label="Report format"
              value={String(configuration.format ?? "dashboard")}
              onChange={(event) => updateConfig("format", event.target.value)}
            >
              <option value="dashboard">dashboard</option>
              <option value="question">question</option>
              <option value="export">export</option>
            </select>
          </label>
          <label className="cp-field">
            <span>Report audience</span>
            <input
              aria-label="Report audience"
              value={String(configuration.audience ?? "")}
              onChange={(event) => updateConfig("audience", event.target.value)}
            />
          </label>
          <label className="cp-field">
            <span>Report dataset</span>
            <input
              aria-label="Report dataset"
              placeholder="platform.zava_gold.fact_sales"
              value={String(configuration.dataset ?? "")}
              onChange={(event) => updateConfig("dataset", event.target.value)}
            />
          </label>
          <label className="cp-field">
            <span>Report dimensions</span>
            <input
              aria-label="Report dimensions"
              placeholder="store_name, month"
              value={listText(configuration.dimensions)}
              onChange={(event) => updateConfig("dimensions", csv(event.target.value))}
            />
          </label>
          <label className="cp-field">
            <span>Report metrics or measures</span>
            <input
              aria-label="Report metrics or measures"
              placeholder="net_sales, gross_profit"
              value={listText(configuration.metrics)}
              onChange={(event) => updateConfig("metrics", csv(event.target.value))}
            />
          </label>
          <label className="cp-field">
            <span>Report filters</span>
            <input
              aria-label="Report filters"
              placeholder="store=West, category"
              value={listText(configuration.filters)}
              onChange={(event) => updateConfig("filters", csv(event.target.value))}
            />
          </label>
          <label className="cp-field">
            <span>Report panels or visuals</span>
            <textarea
              aria-label="Report panels or visuals"
              rows={4}
              placeholder="One panel per line: title | visual | metric | dimension"
              value={panelsText(configuration.panels)}
              onChange={(event) => updateConfig("panels", parsePanels(event.target.value))}
            />
          </label>
          <label className="cp-field">
            <span>Report query</span>
            <textarea
              aria-label="Report query"
              rows={2}
              value={String(configuration.query ?? "")}
              onChange={(event) => updateConfig("query", event.target.value)}
            />
          </label>
          <label className="cp-field">
            <span>Report query preview</span>
            <textarea
              aria-label="Report query preview"
              rows={4}
              readOnly
              placeholder="Validate query / preview to see generated Cube SQL."
              value={reportPreviewText}
            />
          </label>
          <div className="cp-actions">
            <button
              type="button"
              className="cp-button"
              disabled={reportPreviewLoading || !onPreviewReport}
              onClick={() => void validateReportPreview()}
            >
              Validate query / preview
            </button>
          </div>
          {reportPreviewError ? (
            <p role="alert" className="cp-alert">
              {reportPreviewError}
            </p>
          ) : null}
          {reportPreview ? (
            <p className="cp-muted">
              {reportPreview.message} {reportPreview.panelCount} panel(s),{" "}
              {reportPreview.refreshInterval} refresh over <code>{reportPreview.dataset}</code>.
            </p>
          ) : null}
        </>
      ) : null}

      {draft.kind === "web_interface" ? (
        <>
          <label className="cp-field">
            <span>Web route</span>
            <input
              aria-label="Web route"
              value={String(configuration.route ?? "")}
              onChange={(event) => updateConfig("route", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Web auth profile</span>
            <input
              aria-label="Web auth profile"
              value={String(configuration.authProfile ?? "")}
              onChange={(event) => updateConfig("authProfile", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Web framework</span>
            <input
              aria-label="Web framework"
              value={String(configuration.framework ?? "static-esm")}
              onChange={(event) => updateConfig("framework", event.target.value)}
            />
          </label>
          <label className="cp-field">
            <span>Web source path</span>
            <input
              aria-label="Web source path"
              value={String(configuration.sourcePath ?? "")}
              onChange={(event) => updateConfig("sourcePath", event.target.value)}
            />
          </label>
        </>
      ) : null}

      {draft.kind === "component" ? (
        <>
          <label className="cp-field">
            <span>Component runtime</span>
            <select
              aria-label="Component runtime"
              value={String(configuration.runtime ?? "python")}
              onChange={(event) => updateConfig("runtime", event.target.value)}
            >
              <option value="python">python</option>
              <option value="container">container</option>
            </select>
          </label>
          <label className="cp-field">
            <span>Component entrypoint</span>
            <input
              aria-label="Component entrypoint"
              value={String(configuration.entrypoint ?? "")}
              onChange={(event) => updateConfig("entrypoint", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Component image</span>
            <input
              aria-label="Component image"
              value={String(configuration.image ?? "")}
              onChange={(event) => updateConfig("image", event.target.value)}
            />
          </label>
          <label className="cp-field">
            <span>Component replicas</span>
            <input
              aria-label="Component replicas"
              type="number"
              value={Number(configuration.replicas ?? 1)}
              onChange={(event) => updateConfig("replicas", Number(event.target.value))}
            />
          </label>
        </>
      ) : null}

      {draft.kind === "agent_tool" ? (
        <>
          <label className="cp-field">
            <span>Agent tool name</span>
            <input
              aria-label="Agent tool name"
              value={String(configuration.toolName ?? "")}
              onChange={(event) => updateConfig("toolName", event.target.value)}
              required
            />
          </label>
          <label className="cp-field">
            <span>Agent max rows</span>
            <input
              aria-label="Agent max rows"
              type="number"
              value={Number(configuration.maxRows ?? 1000)}
              onChange={(event) => updateConfig("maxRows", Number(event.target.value))}
            />
          </label>
          <label className="cp-field">
            <span>Agent timeout seconds</span>
            <input
              aria-label="Agent timeout seconds"
              type="number"
              value={Number(configuration.timeoutSeconds ?? 30)}
              onChange={(event) => updateConfig("timeoutSeconds", Number(event.target.value))}
            />
          </label>
        </>
      ) : null}
    </>
  );
}
