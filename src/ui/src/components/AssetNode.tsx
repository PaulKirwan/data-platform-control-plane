// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-CANVAS
import { Handle, Position } from "@xyflow/react";

import type { AssetDefinition } from "../types";

export interface AssetNodeProps {
  data: { asset?: AssetDefinition };
  selected?: boolean;
}

/** Canvas node for one governed asset: name and kind up front, id and owner as
 *  muted data-layer metadata, connection handles left (target) and right (source). */
export function AssetNode({ data, selected = false }: AssetNodeProps) {
  const asset = data.asset;
  if (!asset) {
    return null;
  }
  return (
    <div className={`cp-asset-node${selected ? " is-selected" : ""}`} data-testid="asset-node">
      <Handle type="target" position={Position.Left} />
      <div className="cp-asset-node-head">
        <span className="cp-asset-node-name">{asset.name}</span>
        <span className="cp-chip cp-asset-node-kind">{asset.kind}</span>
      </div>
      <div className="cp-asset-node-meta">
        <code>{asset.id}</code>
        <span>{asset.owner}</span>
      </div>
      <Handle type="source" position={Position.Right} />
    </div>
  );
}
