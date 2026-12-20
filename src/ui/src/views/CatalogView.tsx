// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CATALOGVIEW
// @arch-rel: REL-CANVAS-API-05
import { useEffect, useMemo, useRef, useState } from "react";

import { SkeletonRows } from "../components/Skeleton";
import type { ReactElement } from "react";

import { statusTone } from "../model/status";
import type { ProductTrustCard } from "../types";

export interface CatalogViewProps {
  cards: readonly ProductTrustCard[];
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
  /** Controlled selection; the view falls back to the first product. */
  selectedAssetId?: string | null;
  onSelect?: (assetId: string) => void;
}

function rows(entries: ReadonlyArray<[string, string]>): ReactElement {
  return (
    <tbody>
      {entries.map(([label, value]) => (
        <tr key={label}>
          <th scope="row">{label}</th>
          <td>{value}</td>
        </tr>
      ))}
    </tbody>
  );
}

function list(values: readonly string[] | undefined): string {
  return values && values.length > 0 ? values.join(", ") : "none";
}

/** Catalog view: product list (data), trust card with the status matrix and
 *  information tables, selection reported to the caller for the rail. */
export function CatalogView({
  cards,
  loading = false,
  error = null,
  onRetry,
  selectedAssetId = null,
  onSelect,
}: CatalogViewProps) {
  const [search, setSearch] = useState("");
  const [internalId, setInternalId] = useState<string | null>(null);
  const searchInput = useRef<HTMLInputElement>(null);

  // `/` focuses the table search when focus is not already in a control.
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey) {
        return;
      }
      const target = event.target as HTMLElement | null;
      if (target && ["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) {
        return;
      }
      event.preventDefault();
      searchInput.current?.focus();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const filtered = useMemo(() => {
    const term = search.trim().toLowerCase();
    if (!term) {
      return cards;
    }
    return cards.filter((card) =>
      [
        card.name,
        card.assetId,
        card.owner,
        card.kind,
        card.description ?? "",
        card.contract,
        card.trustStatus,
        card.freshnessStatus,
        card.qualityStatus,
        card.healthStatus,
        card.lifecycleStatus,
      ]
        .join(" ")
        .toLowerCase()
        .includes(term),
    );
  }, [cards, search]);

  const activeId = selectedAssetId ?? internalId;
  const selected = filtered.find((card) => card.assetId === activeId) ?? filtered[0] ?? null;

  function select(assetId: string) {
    setInternalId(assetId);
    onSelect?.(assetId);
  }

  const signals = selected
    ? [
        { label: "Trust", value: selected.trustStatus },
        { label: "Freshness", value: selected.freshnessStatus },
        { label: "Quality", value: selected.qualityStatus },
        { label: "Health", value: selected.healthStatus },
      ]
    : [];

  return (
    <div className="catalog-view">
      <section className="cp-panel catalog-list" aria-labelledby="catalog-list-heading">
        <header className="cp-panel-header">
          <div>
            <h2 id="catalog-list-heading">Products</h2>
            <p className="cp-muted">
              {filtered.length} of {cards.length}
            </p>
          </div>
          <label className="cp-field">
            <span>
              Search products <kbd className="kbd">/</kbd>
            </span>
            <input
              ref={searchInput}
              type="search"
              aria-label="Search products"
              value={search}
              placeholder="Name, owner, kind or status"
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
        </header>

        {loading ? <SkeletonRows label="Loading catalog" rows={4} /> : null}

        {error ? (
          <div role="alert" className="cp-alert cp-alert-row">
            <span>{error}</span>
            {onRetry ? (
              <button type="button" className="cp-button" onClick={onRetry}>
                Retry
              </button>
            ) : null}
          </div>
        ) : null}

        {!loading && !error && filtered.length === 0 ? (
          <p className="cp-empty">No products match the current search.</p>
        ) : null}

        {filtered.length > 0 ? (
          <ul className="cp-product-list" aria-label="Products">
            {filtered.map((card) => (
              <li key={card.assetId}>
                <button
                  type="button"
                  className={`cp-product-item${selected?.assetId === card.assetId ? " is-selected" : ""}`}
                  aria-pressed={selected?.assetId === card.assetId}
                  onClick={() => select(card.assetId)}
                >
                  <strong>{card.assetId}</strong>
                  <span className="cp-muted">
                    {card.kind} · {card.owner}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      {selected ? (
        <section className="cp-panel trust-card" aria-labelledby="trust-card-heading">
          <header className="cp-panel-header">
            <div>
              <h2 id="trust-card-heading">{selected.name}</h2>
              <p className="cp-muted">
                <code>{selected.assetId}</code> · {selected.kind} · owner {selected.owner}
              </p>
            </div>
            <span className={`pill pill-${statusTone(selected.lifecycleStatus)}`}>
              <span className="pill-dot" aria-hidden="true" />
              {selected.lifecycleStatus}
            </span>
          </header>
          <div className="trust-card-body">
            {selected.description ? <p className="trust-description">{selected.description}</p> : null}

            <div className="status-matrix" role="group" aria-label="Status matrix">
              {signals.map((signal) => (
                <div className="status-cell" key={signal.label}>
                  <span className="status-cell-label">{signal.label}</span>
                  <span className={`pill pill-${statusTone(signal.value)}`}>
                    <span className="pill-dot" aria-hidden="true" />
                    {signal.value}
                  </span>
                </div>
              ))}
            </div>

            <table className="data-table" aria-label="Product facts">
              {rows([
                ["Layer", selected.layer ?? "not declared"],
                ["Classification", selected.classification],
                ["Lifecycle", selected.lifecycleStatus],
                ["Contract / schema", `${selected.contract} · ${selected.schemaVersion}`],
                ["SLA window", selected.freshnessSla],
                ["Quality gate", selected.quality?.deploymentGate ?? "not declared"],
                ["Last successful run", selected.lastSuccessfulRun ?? "unknown"],
              ])}
            </table>
            <table className="data-table" aria-label="Lineage">
              {rows([
                ["Source system", selected.lineage.sourceSystem ?? "not declared"],
                ["Lineage mode", selected.lineage.mode ?? "not declared"],
                ["Declared links", list(selected.lineage.declaredLinks)],
                ["Runtime upstream", list(selected.lineage.runtimeUpstream)],
                ["Provenance fields", list(selected.lineage.provenanceFields)],
              ])}
            </table>
            <table className="data-table" aria-label="Git and deployment provenance">
              {rows([
                ["Provider", selected.provenance.provider ?? "unknown"],
                ["Repository", selected.provenance.repository ?? "unknown"],
                ["Manifest", selected.provenance.manifestPath ?? "unknown"],
                ["Commit", selected.provenance.commitSha ?? "unknown"],
                ["Deployment", selected.provenance.deploymentId ?? "unknown"],
              ])}
            </table>
            <table className="data-table" aria-label="Access and compatibility">
              {rows([
                ["Project profile", selected.access.projectProfile ?? "unknown"],
                ["Discoverability", selected.discoverability],
                ["Schema compatibility", selected.compatibility.schemaCompatibility ?? "unknown"],
                ["Deprecation policy", selected.compatibility.deprecationPolicy ?? "not declared"],
                ["Breaking change approval", selected.compatibility.breakingChangeApproval ?? "not declared"],
              ])}
            </table>
            {selected.support ? (
              <table className="data-table" aria-label="Support">
                {rows([
                  ["Contact", selected.support.contact ?? "unknown"],
                  ["Runbook", selected.support.runbook ?? "unknown"],
                ])}
              </table>
            ) : null}
          </div>
        </section>
      ) : null}
    </div>
  );
}
