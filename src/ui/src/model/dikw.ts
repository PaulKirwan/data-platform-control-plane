// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
//
// Distillation stages for the 4-stage rail. Stages are derived only from facts
// the API returns: a stage without a signal is pending, never complete, and
// the first incomplete stage that has a signal is the current one.
import type {
  AssetDefinition,
  DeploymentPlan,
  DeploymentRecord,
  ProductTrustCard,
  WorkflowTask,
} from "../types";
import { statusTone, worstTone, type Tone } from "./status";

export type StageLayer = "data" | "info" | "insight" | "action";
export type StageState = "done" | "current" | "pending";

export interface Stage {
  id: string;
  label: string;
  layer: StageLayer;
  state: StageState;
  tone: Tone;
  note?: string;
}

interface RawStage {
  id: string;
  label: string;
  layer: StageLayer;
  done: boolean;
  /** Signal tone when the stage is not done; "muted" means no signal. */
  tone: Tone;
  note?: string;
}

/** Order the stages: done stays done, the first incomplete stage with a signal
 *  becomes current, everything after it is pending. */
function sequence(stages: readonly RawStage[]): Stage[] {
  let currentTaken = false;
  return stages.map((item) => {
    if (item.done) {
      return withState(item, "done", "ok");
    }
    if (!currentTaken && item.tone !== "muted") {
      currentTaken = true;
      return withState(item, "current", item.tone);
    }
    // A later stage that carries a failure stays visible as a failed pending
    // stage; every other pending stage has no signal to show.
    return withState(item, "pending", item.tone === "error" ? "error" : "muted");
  });
}

function withState(item: RawStage, state: StageState, tone: Tone): Stage {
  const stage: Stage = { id: item.id, label: item.label, layer: item.layer, state, tone };
  return item.note ? { ...stage, note: item.note } : stage;
}

export interface AssetStageInput {
  asset: AssetDefinition;
  card?: ProductTrustCard | null;
  /** Asset ids named by a succeeded or rolled-back deployment plan. */
  appliedAssetIds?: readonly string[];
}

/** RAW → CURATED → DERIVED → ACTIONED for one asset. */
export function assetStages({ asset, card = null, appliedAssetIds = [] }: AssetStageInput): Stage[] {
  const applied = appliedAssetIds.includes(asset.id);
  const qualityTone: Tone = !card || card.qualityStatus === "unknown" ? "muted" : statusTone(card.qualityStatus);
  const derivedTone: Tone =
    !card || card.trustStatus === "draft"
      ? "muted"
      : worstTone([
          statusTone(card.trustStatus),
          statusTone(card.freshnessStatus),
          statusTone(card.healthStatus),
        ]);
  return sequence([
    { id: "raw", label: "RAW", layer: "data", done: true, tone: "ok", note: "declared" },
    {
      id: "curated",
      label: "CURATED",
      layer: "info",
      done: qualityTone === "ok",
      tone: qualityTone,
    },
    {
      id: "derived",
      label: "DERIVED",
      layer: "insight",
      done: derivedTone === "ok" && applied,
      tone: derivedTone,
    },
    { id: "actioned", label: "ACTIONED", layer: "action", done: applied, tone: applied ? "ok" : "muted" },
  ]);
}

export interface DeploymentStageInput {
  deployment: DeploymentRecord;
  plan?: DeploymentPlan | null;
  /** Open workflow tasks; the API returns them to approver profiles only. */
  tasks?: readonly WorkflowTask[];
  /** Decided approvals from the audit trail, for tasks the API no longer returns. */
  decidedApprovals?: readonly { outcome: string }[];
}

const IN_FLIGHT = ["queued", "planning", "awaiting_approval", "applying"];

/** PLANNED → GATED → APPROVED → APPLIED for one deployment. */
export function deploymentStages({
  deployment,
  plan = null,
  tasks = [],
  decidedApprovals = [],
}: DeploymentStageInput): Stage[] {
  const hasPlan = plan !== null || deployment.action !== "plan";
  const finished = deployment.status === "succeeded" || deployment.status === "rolled_back";
  const approvals = tasks.filter(
    (task) => !task.deploymentId || task.deploymentId === deployment.id,
  );
  // An approval counts only when every approval the API shows is positive: the
  // open tasks it still returns and the decisions recorded in the audit trail.
  const approved =
    approvals.length + decidedApprovals.length > 0 &&
    approvals.every((task) => task.status === "completed") &&
    decidedApprovals.every((decision) => decision.outcome === "success");

  const gateTone: Tone = !plan || plan.gateResult.allowed === undefined
    ? "muted"
    : plan.gateResult.allowed === false
      ? "error"
      : "ok";

  const appliedTone: Tone = finished
    ? "ok"
    : IN_FLIGHT.includes(deployment.status)
      ? "warn"
      : deployment.status === "failed"
        ? "error"
        : "muted";

  return sequence([
    { id: "planned", label: "PLANNED", layer: "data", done: hasPlan, tone: hasPlan ? "ok" : "ok" },
    {
      id: "gated",
      label: "GATED",
      layer: "info",
      done: gateTone === "ok" && (approved || finished),
      tone: gateTone,
    },
    {
      id: "approved",
      label: "APPROVED",
      layer: "insight",
      done: approved && finished,
      tone: decidedApprovals.some((decision) => decision.outcome !== "success")
        ? "error"
        : approved
          ? "ok"
          : "muted",
    },
    {
      id: "applied",
      label: "APPLIED",
      layer: "action",
      done: finished,
      tone: appliedTone,
      note: deployment.status === "rolled_back" ? "rolled back" : undefined,
    },
  ]);
}
