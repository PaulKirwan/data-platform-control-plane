// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS
// @arch-rel: REL-CANVAS-API-01
import type { AssetDefinition } from "../types";

/**
 * Build the contract-allowed asset document for POST/PUT requests. Server-managed
 * fields (`projectId`, `provenance`, `version`, `createdAt`, `updatedAt`) are
 * deliberately stripped: `contracts/asset.schema.json` has
 * `additionalProperties: false` and rejects them.
 */
export function toAssetWritePayload(asset: AssetDefinition): AssetDefinition {
  const payload: AssetDefinition = {
    id: asset.id,
    name: asset.name,
    kind: asset.kind,
    workspaceId: asset.workspaceId,
    owner: asset.owner,
    classification: asset.classification,
    freshnessSla: asset.freshnessSla,
    schemaVersion: asset.schemaVersion,
    contract: asset.contract,
    projectProfile: asset.projectProfile,
    servicePrincipal: asset.servicePrincipal,
    configuration: { ...(asset.configuration ?? {}) },
    links: (asset.links ?? []).map((link) => ({ ...link })),
  };
  if (asset.description !== undefined) {
    payload.description = asset.description;
  }
  if (asset.layer) {
    payload.layer = asset.layer;
  }
  if (asset.trust) {
    payload.trust = JSON.parse(JSON.stringify(asset.trust)) as AssetDefinition["trust"];
  }
  return payload;
}
