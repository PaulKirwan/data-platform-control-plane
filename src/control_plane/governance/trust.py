"""Product trust cards, explicit freshness/quality/health statuses and gates.

# @arch-id: SYS-CONTROL-PLANE.CNT-API.CMP-TRUST
# @arch-rel: REL-API-API-06
# @arch-rel: REL-API-DB-05

Trust cards are derived from the asset declaration plus the latest persisted
observation snapshot. Missing, unparseable or stale observations are surfaced
explicitly as ``unknown``/``stale`` and never coerced to healthy. Publish and
deploy gates fail closed when required trust signals are unverified, while a
``warn-only`` quality gate downgrades observed quality failures to warnings.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping

DURATION_RE = re.compile(
    r"^\s*(\d+)\s*(second|seconds|sec|secs|minute|minutes|min|mins|"
    r"hour|hours|hr|hrs|day|days)\s*$",
    re.IGNORECASE,
)
DAILY_RE = re.compile(
    r"^\s*daily\s+(\d{1,2}):(\d{2})\s*UTC\s*$", re.IGNORECASE
)
UNIT_SECONDS = {
    "second": 1.0,
    "seconds": 1.0,
    "sec": 1.0,
    "secs": 1.0,
    "minute": 60.0,
    "minutes": 60.0,
    "min": 60.0,
    "mins": 60.0,
    "hour": 3600.0,
    "hours": 3600.0,
    "hr": 3600.0,
    "hrs": 3600.0,
    "day": 86400.0,
    "days": 86400.0,
}

FRESHNESS_STATUSES = ("fresh", "stale", "unknown")
QUALITY_STATUSES = ("passing", "failing", "unknown")
HEALTH_STATUSES = ("healthy", "degraded", "unhealthy", "unknown")


def parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def parse_freshness_sla(sla: Any) -> tuple[str, Any] | None:
    if not isinstance(sla, str):
        return None
    duration = DURATION_RE.match(sla)
    if duration:
        amount = int(duration.group(1))
        unit = duration.group(2).lower()
        return ("duration", amount * UNIT_SECONDS[unit])
    daily = DAILY_RE.match(sla)
    if daily:
        hour = int(daily.group(1))
        minute = int(daily.group(2))
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            return ("daily", (hour, minute))
    return None


def compute_freshness(
    sla: Any,
    last_successful_run: Any,
    *,
    now: datetime,
) -> str:
    parsed_sla = parse_freshness_sla(sla)
    if parsed_sla is None:
        return "unknown"
    last_run = parse_timestamp(last_successful_run)
    if last_run is None:
        return "unknown"
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    if last_run > now + timedelta(minutes=5):
        return "unknown"
    kind, parameter = parsed_sla
    if kind == "duration":
        age = (now - last_run).total_seconds()
        if age < -300:
            return "unknown"
        return "fresh" if age <= float(parameter) else "stale"
    hour, minute = parameter
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if due > now:
        due -= timedelta(days=1)
    return "fresh" if last_run >= due else "stale"


def _snapshot_quality(snapshot: Mapping[str, Any] | None) -> str:
    if not snapshot:
        return "unknown"
    status = snapshot.get("qualityStatus")
    if status in ("passing", "failing"):
        return str(status)
    checks = snapshot.get("checks")
    if isinstance(checks, list) and checks:
        statuses = [
            str(item.get("status", "")).lower()
            for item in checks
            if isinstance(item, Mapping)
        ]
        if any(item in ("failing", "fail", "failed", "error") for item in statuses):
            return "failing"
        if statuses and all(item in ("passing", "pass", "passed", "ok") for item in statuses):
            return "passing"
    return "unknown"


def _snapshot_health(snapshot: Mapping[str, Any] | None) -> str:
    if not snapshot:
        return "unknown"
    status = snapshot.get("healthStatus")
    if status in HEALTH_STATUSES and status != "unknown":
        return str(status)
    return "unknown"


def _trust_status(
    lifecycle: str,
    freshness: str,
    quality: str,
    health: str,
) -> str:
    if lifecycle == "draft":
        return "draft"
    if lifecycle == "retired":
        return "untrusted"
    if (
        freshness == "unknown"
        or quality == "unknown"
        or health == "unknown"
    ):
        return "untrusted"
    if freshness == "stale" or quality == "failing" or health == "unhealthy":
        return "untrusted"
    if lifecycle == "deprecated" or health == "degraded":
        return "trusted-with-warnings"
    return "trusted"


def build_trust_card(
    asset: Mapping[str, Any],
    *,
    project_id: str,
    snapshot: Mapping[str, Any] | None,
    now: datetime,
    provenance: Mapping[str, Any] | None = None,
    declared_links: Iterable[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    trust = asset.get("trust") or {}
    lifecycle = str(trust.get("status", "draft"))
    last_successful_run = (
        snapshot.get("lastSuccessfulRun") if snapshot else None
    )
    freshness = compute_freshness(
        asset.get("freshnessSla"), last_successful_run, now=now
    )
    quality = _snapshot_quality(snapshot)
    health = _snapshot_health(snapshot)
    status = _trust_status(lifecycle, freshness, quality, health)

    links = (
        list(declared_links)
        if declared_links is not None
        else list(asset.get("links") or [])
    )
    declared_link_refs = [
        f"{link.get('role')}:{link.get('targetAssetId')}"
        for link in links
        if isinstance(link, Mapping)
    ]
    lineage_trust = trust.get("lineage") or {}
    compatibility = trust.get("compatibility") or {}
    provenance_source = provenance if provenance is not None else asset.get("provenance") or {}
    provenance_keys = (
        "provider",
        "repository",
        "manifestPath",
        "commitSha",
        "deploymentId",
    )
    provenance_out = {
        key: provenance_source[key]
        for key in provenance_keys
        if provenance_source.get(key) is not None
    }
    card: dict[str, Any] = {
        "assetId": asset.get("id"),
        "projectId": project_id,
        "workspaceId": asset.get("workspaceId"),
        "name": asset.get("name"),
        "kind": asset.get("kind"),
        "owner": asset.get("owner"),
        "lifecycleStatus": lifecycle,
        "discoverability": trust.get("discoverability"),
        "classification": asset.get("classification"),
        "contract": asset.get("contract"),
        "schemaVersion": asset.get("schemaVersion"),
        "freshnessSla": asset.get("freshnessSla"),
        "freshnessStatus": freshness,
        "lastSuccessfulRun": last_successful_run,
        "qualityStatus": quality,
        "healthStatus": health,
        "trustStatus": status,
        "lineage": {
            "declaredLinks": declared_link_refs,
            "runtimeUpstream": list(
                (snapshot or {}).get("runtimeUpstream") or []
            ),
            "provenanceFields": list(
                lineage_trust.get("provenanceFields") or []
            ),
            "sourceSystem": lineage_trust.get("sourceSystem"),
            "mode": lineage_trust.get("mode"),
        },
        "provenance": provenance_out,
        "access": {
            "projectProfile": asset.get("projectProfile"),
            "discoverability": trust.get("discoverability"),
        },
        "compatibility": {
            "schemaCompatibility": compatibility.get("schemaCompatibility"),
            "deprecationPolicy": compatibility.get("deprecationPolicy"),
            "breakingChangeApproval": compatibility.get(
                "breakingChangeApproval"
            ),
        },
    }
    quality_trust = trust.get("quality") or {}
    card["quality"] = {
        "deploymentGate": quality_trust.get("deploymentGate"),
        "quarantineTarget": quality_trust.get("quarantineTarget"),
        "checks": [
            {
                "id": item.get("id"),
                "description": item.get("description"),
                "severity": item.get("severity"),
            }
            for item in (quality_trust.get("checks") or [])
            if isinstance(item, Mapping)
        ],
    }
    if asset.get("layer") is not None:
        card["layer"] = asset["layer"]
    if asset.get("description") is not None:
        card["description"] = asset["description"]
    return card


def _gate(
    action: str,
    asset: Mapping[str, Any],
    snapshot: Mapping[str, Any] | None,
    *,
    now: datetime,
) -> dict[str, Any]:
    trust = asset.get("trust") or {}
    lifecycle = str(trust.get("status", "draft"))
    gate = str((trust.get("quality") or {}).get("deploymentGate", "block-deploy"))
    compatibility = (trust.get("compatibility") or {}).get(
        "schemaCompatibility"
    )
    last_successful_run = snapshot.get("lastSuccessfulRun") if snapshot else None
    freshness = compute_freshness(
        asset.get("freshnessSla"), last_successful_run, now=now
    )
    quality = _snapshot_quality(snapshot)
    health = _snapshot_health(snapshot)
    reasons: list[str] = []
    warnings: list[str] = []

    if action == "publish":
        if lifecycle not in ("draft", "published"):
            reasons.append(
                f"lifecycle status {lifecycle!r} does not allow publish"
            )
    if action == "deploy" and lifecycle in ("deprecated", "retired"):
        reasons.append(
            f"lifecycle status {lifecycle!r} does not allow deploy"
        )
    if compatibility == "none":
        reasons.append(
            f"schema compatibility 'none' does not allow {action}"
        )
    if freshness == "unknown":
        reasons.append("freshness is unknown (unverified required signal)")
    elif freshness == "stale":
        reasons.append(
            f"freshness is stale for SLA {asset.get('freshnessSla')!r}"
        )
    if quality == "unknown":
        reasons.append("quality is unknown (unverified required signal)")
    if health == "unknown":
        reasons.append("health is unknown (unverified required signal)")
    elif health == "unhealthy":
        reasons.append("health is unhealthy")
    elif health == "degraded":
        warnings.append("health is degraded")

    if quality == "failing":
        blocking_gate = "block-publish" if action == "publish" else "block-deploy"
        if gate == blocking_gate:
            reasons.append(
                f"quality is failing and deploymentGate={gate}"
            )
        else:
            warnings.append(
                f"quality is failing; deploymentGate={gate} does not block this action"
            )
    status = _trust_status(lifecycle, freshness, quality, health)
    return {
        "action": action,
        "allowed": not reasons,
        "reasons": reasons,
        "warnings": warnings,
        "deploymentGate": gate,
        "freshnessStatus": freshness,
        "qualityStatus": quality,
        "healthStatus": health,
        "trustStatus": status,
    }


def evaluate_publish_gate(
    asset: Mapping[str, Any],
    snapshot: Mapping[str, Any] | None,
    *,
    now: datetime,
) -> dict[str, Any]:
    return _gate("publish", asset, snapshot, now=now)


def evaluate_deploy_gate(
    asset: Mapping[str, Any],
    snapshot: Mapping[str, Any] | None,
    *,
    now: datetime,
) -> dict[str, Any]:
    return _gate("deploy", asset, snapshot, now=now)


def filter_trust_cards(
    cards: Iterable[Mapping[str, Any]],
    *,
    q: str | None = None,
    kind: str | None = None,
    owner: str | None = None,
    lifecycle_status: str | None = None,
    freshness_status: str | None = None,
    health_status: str | None = None,
) -> list[Mapping[str, Any]]:
    needle = q.casefold().strip() if q else None
    results: list[Mapping[str, Any]] = []
    for card in cards:
        if kind and card.get("kind") != kind:
            continue
        if owner and card.get("owner") != owner:
            continue
        if lifecycle_status and card.get("lifecycleStatus") != lifecycle_status:
            continue
        if freshness_status and card.get("freshnessStatus") != freshness_status:
            continue
        if health_status and card.get("healthStatus") != health_status:
            continue
        if needle:
            haystack = " ".join(
                str(card.get(field, ""))
                for field in (
                    "assetId",
                    "name",
                    "description",
                    "owner",
                    "contract",
                    "kind",
                )
            ).casefold()
            if needle not in haystack:
                continue
        results.append(card)
    return results
