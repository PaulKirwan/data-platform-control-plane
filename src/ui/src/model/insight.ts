// @arch-id: SYS-CONTROL-PLANE.CNT-CANVAS.CMP-SHELL
// @arch-rel: REL-CANVAS-SHELL-01
//
// Insight text is generated from facts the API returns. Missing or unknown
// signals are stated, never guessed, and no confidence value is invented.
import type {
  AssetDefinition,
  DeploymentPlan,
  DeploymentRecord,
  PermissionSummary,
  ProductTrustCard,
  WorkflowTask,
} from "../types";
import { statusTone, worstTone, type Tone } from "./status";

export interface InsightSignal {
  label: string;
  value: string;
  tone: Tone;
}

export interface Insight {
  tone: Tone;
  sentences: string[];
  signals: InsightSignal[];
}

const SIGNAL_LABELS = ["Trust", "Freshness", "Quality", "Health"] as const;

function joinList(parts: string[]): string {
  if (parts.length <= 1) return parts.join("");
  return `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
}

function sentenceCase(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function describeAsset({
  asset,
  card = null,
}: {
  asset: AssetDefinition;
  card?: ProductTrustCard | null;
}): Insight {
  if (!card) {
    return {
      tone: "muted",
      sentences: [`No trust observation has been recorded for ${asset.name} yet.`],
      signals: SIGNAL_LABELS.map((label) => ({ label, value: "unknown", tone: "muted" as Tone })),
    };
  }
  return describeCard(card);
}

/** Insight for a product trust card on its own (catalog view). */
export function describeCard(card: ProductTrustCard): Insight {
  const values = [card.trustStatus, card.freshnessStatus, card.qualityStatus, card.healthStatus];
  const signals: InsightSignal[] = SIGNAL_LABELS.map((label, index) => ({
    label,
    value: values[index],
    tone: statusTone(values[index]),
  }));
  const tone = worstTone(signals.map((signal) => signal.tone));
  const sentences = [`${card.name} is ${card.trustStatus.replace(/-/g, " ")}.`];
  const good = signals
    .filter((signal) => signal.tone === "ok" && signal.label !== "Trust")
    .map((signal) => `${signal.label.toLowerCase()} is ${signal.value}`);
  if (good.length > 0) {
    sentences.push(`${sentenceCase(joinList(good))}.`);
  }
  const weak = signals
    .filter((signal) => signal.tone !== "ok")
    .map((signal) => `${signal.label.toLowerCase()} is ${signal.value}`);
  if (weak.length > 0) {
    sentences.push(`${sentenceCase(joinList(weak))}.`);
  }
  return { tone, sentences, signals };
}

const IN_FLIGHT = ["queued", "planning", "awaiting_approval", "applying"];

export function describeWorkspace({
  workspaceName,
  assets,
  cards,
  deployments,
}: {
  workspaceName: string;
  assets: readonly AssetDefinition[];
  cards: readonly ProductTrustCard[];
  deployments: readonly DeploymentRecord[];
}): Insight {
  const links = assets.reduce((total, asset) => total + (asset.links?.length ?? 0), 0);
  const observed = assets.filter((asset) => cards.some((card) => card.assetId === asset.id));
  const unobserved = assets.length - observed.length;
  const inFlight = deployments.filter((item) => IN_FLIGHT.includes(item.status)).length;
  const failed = deployments.filter((item) => item.status === "failed").length;

  const sentences = [
    `${workspaceName} holds ${assets.length} asset${assets.length === 1 ? "" : "s"} and ${links} declared link${links === 1 ? "" : "s"}.`,
  ];
  if (unobserved > 0) {
    sentences.push(`${unobserved} asset${unobserved === 1 ? " has" : "s have"} no trust observation.`);
  }
  if (inFlight > 0) {
    sentences.push(`${inFlight} deployment${inFlight === 1 ? " is" : "s are"} in flight.`);
  }
  if (failed > 0) {
    sentences.push(`${failed} deployment${failed === 1 ? " has" : "s have"} failed.`);
  }

  const cardTones = cards.map((card) =>
    worstTone([
      statusTone(card.trustStatus),
      statusTone(card.freshnessStatus),
      statusTone(card.qualityStatus),
      statusTone(card.healthStatus),
    ]),
  );
  let tone: Tone = "ok";
  if (failed > 0 || cardTones.includes("error")) tone = "error";
  else if (inFlight > 0 || unobserved > 0 || cardTones.includes("warn")) tone = "warn";
  else if (assets.length === 0) tone = "muted";

  return {
    tone,
    sentences,
    signals: [
      { label: "Assets", value: String(assets.length), tone: "muted" },
      { label: "Observed", value: `${observed.length}/${assets.length}`, tone: unobserved > 0 ? "warn" : "ok" },
      { label: "Deployments", value: String(deployments.length), tone: failed > 0 ? "error" : inFlight > 0 ? "warn" : "muted" },
    ],
  };
}

function plural(count: number, word: string): string {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

/** Insight for the selected deployment: status, gate verdict and the
 *  approvals that are still waiting. */
export function describeDeployment({
  deployment,
  plan = null,
  waiting = [],
}: {
  deployment: DeploymentRecord;
  plan?: DeploymentPlan | null;
  waiting?: readonly WorkflowTask[];
}): Insight {
  const sentences = [`${deployment.id} is ${deployment.status.replace(/_/g, " ")}.`];
  const gate = plan?.gateResult;
  const allowed = gate?.allowed;
  let gateValue = "unknown";
  let gateTone: Tone = "muted";
  if (allowed === true) {
    gateValue = "allowed";
    gateTone = "ok";
    sentences.push(`The gate allows this ${deployment.action}.`);
    const warnings = gate?.warnings ?? [];
    if (warnings.length > 0) {
      sentences.push(`The gate warns: ${joinList(warnings)}.`);
    }
  } else if (allowed === false) {
    gateValue = "blocked";
    gateTone = "error";
    const reasons = gate?.reasons ?? [];
    sentences.push(
      reasons.length > 0
        ? `The gate blocks this ${deployment.action}: ${joinList(reasons)}.`
        : `The gate blocks this ${deployment.action}.`,
    );
  } else if (plan) {
    sentences.push("The plan does not report a gate verdict.");
  } else {
    sentences.push("No plan has been produced yet.");
  }

  if (waiting.length > 0) {
    const first = waiting[0];
    const who =
      first.assignee ??
      (first.candidateProfiles && first.candidateProfiles.length > 0
        ? joinList(first.candidateProfiles)
        : "an approver");
    sentences.push(
      `${plural(waiting.length, "approval")} ${waiting.length === 1 ? "is" : "are"} waiting on ${who}.`,
    );
  }

  const statusSignal: InsightSignal = {
    label: "Status",
    value: deployment.status,
    tone: statusTone(deployment.status),
  };
  const gateSignal: InsightSignal = { label: "Gate", value: gateValue, tone: gateTone };
  const approvalSignal: InsightSignal = {
    label: "Approvals",
    value: `${waiting.length} waiting`,
    tone: waiting.length > 0 ? "warn" : "muted",
  };
  return {
    tone: worstTone([statusSignal.tone, gateTone, approvalSignal.tone]),
    sentences,
    signals: [statusSignal, gateSignal, approvalSignal],
  };
}

/** Insight for the task inbox and the recorded decision trail. */
export function describeTasks({
  tasks,
  decisions,
}: {
  tasks: readonly WorkflowTask[];
  decisions: number;
}): Insight {
  const open = tasks.filter((task) => task.status !== "completed");
  const sentences: string[] = [];
  if (open.length === 0) {
    sentences.push("No workflow tasks are waiting for a decision.");
  } else {
    sentences.push(`${plural(open.length, "task")} ${open.length === 1 ? "is" : "are"} waiting for a decision.`);
    const oldest = [...open].sort((a, b) => a.createdAt.localeCompare(b.createdAt))[0];
    sentences.push(`The oldest has been waiting since ${oldest.createdAt}.`);
  }
  if (decisions > 0) {
    sentences.push(`${plural(decisions, "decision")} ${decisions === 1 ? "is" : "are"} recorded.`);
  }
  return {
    tone: open.length > 0 ? "warn" : "muted",
    sentences,
    signals: [
      { label: "Open", value: String(open.length), tone: open.length > 0 ? "warn" : "muted" },
      { label: "Decisions", value: String(decisions), tone: "muted" },
    ],
  };
}

/** Insight for the access view: what the principal may do and how many
 *  product service principals are bound. Credentials are never part of it. */
export function describeAccess({
  summary,
  servicePrincipalCount,
  projectName,
}: {
  summary: PermissionSummary | null;
  servicePrincipalCount: number;
  projectName: string | null;
}): Insight {
  if (!summary) {
    return { tone: "muted", sentences: ["No access summary has been loaded."], signals: [] };
  }
  const sentences = [
    `${summary.principal.display_name} holds ${plural(summary.permissions.length, "permission")} across ${plural(summary.profiles.length, "profile")}.`,
  ];
  if (projectName) {
    sentences.push(
      `${plural(servicePrincipalCount, "product service principal")} ${
        servicePrincipalCount === 1 ? "is" : "are"
      } bound to ${projectName}.`,
    );
  }
  return {
    tone: "ok",
    sentences,
    signals: [
      { label: "Permissions", value: String(summary.permissions.length), tone: "muted" },
      { label: "Profiles", value: String(summary.profiles.length), tone: "muted" },
      { label: "Principals", value: String(servicePrincipalCount), tone: "muted" },
    ],
  };
}
