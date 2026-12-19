// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS
// @arch-rel: REL-CANVAS-API-01
import { ContextHeader } from "../components/ContextHeader";
import { WorkspaceCanvas } from "../components/WorkspaceCanvas";
import { assetStages } from "../model/dikw";
import { statusTone } from "../model/status";
import type { AssetDefinition, AssetKind, AssetLink, ProductTrustCard } from "../types";

export interface WorkspaceViewProps {
  workspaceName: string;
  workspaceId?: string;
  assets: readonly AssetDefinition[];
  /** Trust card for the selected asset, when the catalog has one. */
  card?: ProductTrustCard | null;
  /** Asset ids named by a succeeded or rolled-back deployment plan. */
  appliedAssetIds?: readonly string[];
  selectedAssetId: string | null;
  onSelectAsset: (assetId: string) => void;
  permissions: readonly string[] | null;
  loading?: boolean;
  error?: string | null;
  onAddAsset: (kind: AssetKind) => void;
  onCreateLink: (ownerAssetId: string, link: AssetLink) => void;
}

function AssetDetail({ asset }: { asset: AssetDefinition }) {
  const configuration = asset.configuration as Record<string, unknown>;
  const location = ["catalog", "schema", "table"]
    .map((key) => String(configuration[key] ?? "—"))
    .join(".");
  const links = asset.links ?? [];
  return (
    <section className="cp-panel asset-detail" aria-label="Asset details">
      <header className="cp-panel-header">
        <div>
          <h2>{asset.name}</h2>
          <p className="cp-muted">
            <code>{asset.id}</code> · {asset.kind}
          </p>
        </div>
      </header>
      <div className="asset-detail-grid">
        <table className="data-table" aria-label="Asset facts">
          <tbody>
            <tr>
              <th scope="row">Owner</th>
              <td>{asset.owner}</td>
            </tr>
            <tr>
              <th scope="row">Classification</th>
              <td>{asset.classification}</td>
            </tr>
            <tr>
              <th scope="row">Project profile</th>
              <td>{asset.projectProfile}</td>
            </tr>
            <tr>
              <th scope="row">Service principal</th>
              <td>{asset.servicePrincipal}</td>
            </tr>
            <tr>
              <th scope="row">Contract</th>
              <td>{asset.contract}</td>
            </tr>
            <tr>
              <th scope="row">Schema version</th>
              <td>{asset.schemaVersion}</td>
            </tr>
            <tr>
              <th scope="row">Freshness SLA</th>
              <td>{asset.freshnessSla}</td>
            </tr>
            <tr>
              <th scope="row">Location</th>
              <td>{location}</td>
            </tr>
          </tbody>
        </table>
        <table className="data-table" aria-label="Declared links">
          <thead>
            <tr>
              <th scope="col">Role</th>
              <th scope="col">Target</th>
              <th scope="col">Protocol</th>
              <th scope="col">Classification</th>
            </tr>
          </thead>
          <tbody>
            {links.length === 0 ? (
              <tr>
                <td colSpan={4}>No declared links.</td>
              </tr>
            ) : (
              links.map((link) => (
                <tr key={`${link.role}-${link.targetAssetId}-${link.protocol ?? ""}`}>
                  <td>{link.role}</td>
                  <td>{link.targetAssetId}</td>
                  <td>{link.protocol ?? "—"}</td>
                  <td>{link.dataClassification ?? "—"}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/** Workspace view: context header for the selected asset with its distillation
 *  rail, the topology canvas and the asset detail as the information layer. */
export function WorkspaceView({
  workspaceName,
  workspaceId,
  assets,
  card = null,
  appliedAssetIds = [],
  selectedAssetId,
  onSelectAsset,
  permissions,
  loading = false,
  error = null,
  onAddAsset,
  onCreateLink,
}: WorkspaceViewProps) {
  const selected = assets.find((asset) => asset.id === selectedAssetId) ?? null;
  const stages = selected
    ? assetStages({ asset: selected, card, appliedAssetIds })
    : undefined;
  const meta = selected
    ? [
        { label: "id", value: <code>{selected.id}</code> },
        { label: "owner", value: selected.owner },
        { label: "contract", value: `${selected.contract} · ${selected.schemaVersion}` },
        { label: "SLA", value: selected.freshnessSla },
      ]
    : [
        { label: "workspace", value: workspaceName },
        { label: "assets", value: String(assets.length) },
      ];

  return (
    <>
      <ContextHeader
        title={selected?.name ?? workspaceName}
        kind={selected?.kind ?? "workspace"}
        status={
          selected && card
            ? { label: card.trustStatus, tone: statusTone(card.trustStatus) }
            : undefined
        }
        stages={stages}
        meta={meta}
      />
      <WorkspaceCanvas
        workspaceId={workspaceId ?? assets[0]?.workspaceId ?? ""}
        assets={assets as AssetDefinition[]}
        permissions={permissions}
        loading={loading}
        error={error}
        selectedAssetId={selectedAssetId}
        onSelectAsset={onSelectAsset}
        onAssetCreate={(draft) => onAddAsset(draft.kind)}
        onLinkCreate={onCreateLink}
      />
      {selected ? <AssetDetail asset={selected} /> : null}
    </>
  );
}
