export function hasPermission(
  permissions: readonly string[] | undefined | null,
  permission: string,
): boolean {
  if (!Array.isArray(permissions) || !permission) {
    return false;
  }
  return permissions.includes(permission);
}

export const PERMISSIONS = {
  readAsset: "asset.read",
  writeAsset: "asset.write",
  publishAsset: "asset.publish",
  readCatalog: "catalog.read",
  readTrust: "trust.read",
  readDeployment: "deployment.read",
  planDeployment: "deployment.plan",
  applyDeployment: "deployment.apply",
  approveDeployment: "deployment.approve",
  rollbackDeployment: "deployment.rollback",
  readAudit: "audit.read",
} as const;
