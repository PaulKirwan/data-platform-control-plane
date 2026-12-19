// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CATALOGVIEW
// @arch-rel: REL-CANVAS-API-05
import { useMemo, useState } from "react";
import type { ProductTrustCard } from "../types";

export interface CatalogTrustCardProps {
  cards: ProductTrustCard[];
  loading?: boolean;
  error?: string | null;
  onRetry?: () => void;
}

function VisualText({ value }: { value: string }) {
  return (
    <span aria-label={value}>
      {Array.from(value).map((character, index) => (
        <span key={`${character}-${index}`}>{character}</span>
      ))}
    </span>
  );
}

function statusClass(prefix: string, value: string): string {
  return `cp-status cp-status-${prefix}-${value.replace(/_/g, "-")}`;
}

export function CatalogTrustCard({
  cards,
  loading = false,
  error = null,
  onRetry,
}: CatalogTrustCardProps) {
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);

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

  const selected =
    filtered.find((card) => card.assetId === selectedId) ?? filtered[0] ?? null;

  return (
    <section aria-labelledby="catalog-heading" className="cp-panel">
      <header className="cp-panel-header">
        <div>
          <h2 id="catalog-heading">Product catalog</h2>
          <p className="cp-muted">
            Search governed data products and review trust, lineage, compatibility and provenance.
          </p>
        </div>
        <label className="cp-field">
          <span>Search products</span>
          <input
            type="search"
            value={search}
            placeholder="Name, owner, kind or status"
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
      </header>

      {loading ? (
        <p role="status" className="cp-muted">
          Loading catalog…
        </p>
      ) : null}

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
        <div className="cp-catalog-grid">
          <ul className="cp-product-list" aria-label="Products">
            {filtered.map((card) => (
              <li key={card.assetId}>
                <button
                  type="button"
                  className={`cp-product-item${selected?.assetId === card.assetId ? " is-selected" : ""}`}
                  aria-pressed={selected?.assetId === card.assetId}
                  onClick={() => setSelectedId(card.assetId)}
                >
                  <strong><VisualText value={card.assetId} /></strong>
                  <span className="cp-muted">
                    {card.kind} · {card.owner}
                  </span>
                </button>
              </li>
            ))}
          </ul>

          {selected ? (
            <article aria-label={`Trust card for ${selected.name}`} className="cp-trust-card">
              <header>
                <h3>{selected.name}</h3>
                <p className="cp-muted">
                  <code><VisualText value={selected.assetId} /></code> · {selected.kind} · owner {selected.owner}
                </p>
                {selected.description ? <p>{selected.description}</p> : null}
              </header>

              <dl className="cp-detail-grid">
                <div>
                  <dt>Trust status</dt>
                  <dd className={statusClass("trust", selected.trustStatus)}>
                    {selected.trustStatus}
                  </dd>
                </div>
                <div>
                  <dt>Freshness</dt>
                  <dd className={statusClass("freshness", selected.freshnessStatus)}>
                    <VisualText value={selected.freshnessStatus} />
                  </dd>
                </div>
                <div>
                  <dt>Quality</dt>
                  <dd className={statusClass("quality", selected.qualityStatus)}>
                    {selected.qualityStatus}
                  </dd>
                </div>
                <div>
                  <dt>Health</dt>
                  <dd className={statusClass("health", selected.healthStatus)}>
                    {selected.healthStatus}
                  </dd>
                </div>
                <div>
                  <dt>Lifecycle</dt>
                  <dd>{selected.lifecycleStatus}</dd>
                </div>
                <div>
                  <dt>Classification</dt>
                  <dd>{selected.classification}</dd>
                </div>
                <div>
                  <dt>Contract / schema</dt>
                  <dd>
                    {selected.contract} · {selected.schemaVersion}
                  </dd>
                </div>
                <div>
                  <dt>SLA window</dt>
                  <dd>{selected.freshnessSla}</dd>
                </div>
                <div>
                  <dt>Last successful run</dt>
                  <dd>{selected.lastSuccessfulRun ?? "unknown"}</dd>
                </div>
              </dl>

              <section aria-label="Lineage">
                <h4>Lineage and provenance fields</h4>
                <p>
                  Declared links:{" "}
                  {selected.lineage.declaredLinks?.length
                    ? selected.lineage.declaredLinks.join(", ")
                    : "none"}
                </p>
                <p>
                  Runtime upstream:{" "}
                  {selected.lineage.runtimeUpstream?.length
                    ? selected.lineage.runtimeUpstream.join(", ")
                    : "none"}
                </p>
                <p>
                  Provenance fields:{" "}
                  {selected.lineage.provenanceFields?.length
                    ? selected.lineage.provenanceFields.join(", ")
                    : "none"}
                </p>
              </section>

              <section aria-label="Git and deployment provenance">
                <h4>Git and deployment provenance</h4>
                <p>Provider: {selected.provenance.provider ?? "unknown"}</p>
                <p>Repository: {selected.provenance.repository ?? "unknown"}</p>
                <p>Manifest: {selected.provenance.manifestPath ?? "unknown"}</p>
                <p>Commit: {selected.provenance.commitSha ?? "unknown"}</p>
                <p>Deployment: {selected.provenance.deploymentId ?? "unknown"}</p>
              </section>

              <section aria-label="Access and compatibility">
                <h4>Access and compatibility</h4>
                <p>
                  Project profile: {selected.access.projectProfile ?? "unknown"} · discoverability:{" "}
                  {selected.discoverability}
                </p>
                <p>
                  Schema compatibility: {selected.compatibility.schemaCompatibility ?? "unknown"}
                </p>
                <p>
                  Deprecation policy: {selected.compatibility.deprecationPolicy ?? "not declared"}
                </p>
                <p>
                  Breaking change approval:{" "}
                  {selected.compatibility.breakingChangeApproval ?? "not declared"}
                </p>
              </section>

              {selected.support ? (
                <section aria-label="Support">
                  <h4>Support</h4>
                  <p>Contact: {selected.support.contact ?? "unknown"}</p>
                  <p>Runbook: {selected.support.runbook ?? "unknown"}</p>
                </section>
              ) : null}
            </article>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
