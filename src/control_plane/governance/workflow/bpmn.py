"""BPMN definition loading and approved-subset validation.

# @arch-id: SYS-CONTROL-PLANE.CNT-WORKFLOW.CMP-ENGINE
# @arch-rel: REL-API-WORKFLOW-01

Process definitions are versioned in Git under ``src/control_plane/workflows``
and validated against a narrow, safe BPMN subset before deployment to
Flowable: human user tasks, exclusive gateways, external service tasks with a
topic, start/end events and sequence flows. Scripts, arbitrary Java classes,
delegate expressions, DTDs and entities are rejected fail-closed.
"""
from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from ...core.errors import ValidationError

WORKFLOWS_DIR = Path(__file__).resolve().parent / "definitions"

ALLOWED_ELEMENTS = {
    "definitions",
    "process",
    "startEvent",
    "endEvent",
    "userTask",
    "exclusiveGateway",
    "sequenceFlow",
    "serviceTask",
    "documentation",
    "extensionElements",
    "conditionExpression",
    "incoming",
    "outgoing",
}


class BpmnValidationError(ValidationError):
    def __init__(self, detail: str) -> None:
        super().__init__(
            detail,
            details=[{"path": "", "message": detail}],
        )
        self.code = "bpmn_validation_failed"


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _local_attr(name: str) -> str:
    return name.split("}")[-1]


def _flowable_attr(element: ET.Element, local_name: str) -> str | None:
    for name, value in element.attrib.items():
        if _local_attr(name) == local_name and (
            name.startswith("{http://flowable.org/bpmn}")
            or name == local_name
            or name == f"flowable:{local_name}"
        ):
            return value
    return None


def validate_bpmn_xml(
    xml: str, *, expected_process_key: str | None = None
) -> dict[str, Any]:
    if not isinstance(xml, str) or not xml.strip():
        raise BpmnValidationError("BPMN definition is empty")
    lowered = xml.lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        raise BpmnValidationError("DTD and entity declarations are not allowed")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise BpmnValidationError(f"BPMN XML is malformed: {exc}") from exc
    if _local(root.tag) != "definitions":
        raise BpmnValidationError("BPMN root element must be definitions")

    processes: list[ET.Element] = []
    for element in root.iter():
        tag = _local(element.tag)
        if tag not in ALLOWED_ELEMENTS:
            raise BpmnValidationError(
                f"BPMN element {tag!r} is outside the approved subset"
            )
        for attr_name, attr_value in element.attrib.items():
            local = _local_attr(attr_name)
            if local in {"class", "delegateExpression", "expression"}:
                raise BpmnValidationError(
                    f"BPMN attribute {local!r} is not allowed"
                )
            if local == "script":
                raise BpmnValidationError("BPMN scripts are not allowed")
            if "script" in attr_value.lower() and local not in {"type"}:
                # Guard against suspicious expression injection in custom attrs.
                if local not in {"name", "id"} and "javascript:" in attr_value.lower():
                    raise BpmnValidationError("BPMN script values are not allowed")
        if tag == "process":
            processes.append(element)

    if len(processes) != 1:
        raise BpmnValidationError("BPMN definition must contain exactly one process")
    process = processes[0]
    process_key = process.attrib.get("id", "").strip()
    if not process_key:
        raise BpmnValidationError("BPMN process id is required")
    if expected_process_key and process_key != expected_process_key:
        raise BpmnValidationError(
            f"BPMN process id {process_key!r} does not match "
            f"expected {expected_process_key!r}"
        )
    if process.attrib.get("isExecutable", "").lower() != "true":
        raise BpmnValidationError("BPMN process must be executable")

    start_events = 0
    end_events = 0
    user_tasks: list[dict[str, Any]] = []
    service_tasks: list[dict[str, Any]] = []
    for element in process.iter():
        tag = _local(element.tag)
        if tag == "startEvent":
            start_events += 1
        elif tag == "endEvent":
            end_events += 1
        elif tag == "userTask":
            task_id = element.attrib.get("id", "").strip()
            if not task_id:
                raise BpmnValidationError("BPMN userTask requires an id")
            candidate_groups = _flowable_attr(element, "candidateGroups") or ""
            groups = [
                item.strip() for item in candidate_groups.split(",") if item.strip()
            ]
            if not groups:
                raise BpmnValidationError(
                    f"BPMN userTask {task_id!r} requires candidateGroups"
                )
            user_tasks.append({"id": task_id, "candidateGroups": groups})
        elif tag == "serviceTask":
            task_id = element.attrib.get("id", "").strip()
            if not task_id:
                raise BpmnValidationError("BPMN serviceTask requires an id")
            task_type = _flowable_attr(element, "type")
            topic = _flowable_attr(element, "topic")
            if task_type != "external":
                raise BpmnValidationError(
                    f"BPMN serviceTask {task_id!r} must use flowable:type='external'"
                )
            if not topic or not topic.strip():
                raise BpmnValidationError(
                    f"BPMN serviceTask {task_id!r} requires an external topic"
                )
            service_tasks.append({"id": task_id, "topic": topic.strip()})
    if start_events < 1 or end_events < 1:
        raise BpmnValidationError("BPMN process requires start and end events")
    if not user_tasks:
        raise BpmnValidationError("BPMN process requires at least one userTask")
    if not service_tasks:
        raise BpmnValidationError("BPMN process requires at least one external task")
    return {
        "key": process_key,
        "name": process.attrib.get("name", process_key),
        "userTasks": user_tasks,
        "serviceTasks": service_tasks,
    }


def bundled_workflow_definitions(
    directory: str | Path | None = None,
) -> dict[str, dict[str, Any]]:
    base = Path(directory) if directory is not None else WORKFLOWS_DIR
    definitions: dict[str, dict[str, Any]] = {}
    for path in sorted(base.glob("*.bpmn20.xml")):
        xml = path.read_text(encoding="utf-8")
        parsed = validate_bpmn_xml(xml)
        key = parsed["key"]
        if key in definitions:
            raise BpmnValidationError(f"duplicate bundled process key {key!r}")
        definitions[key] = {
            "key": key,
            "resourceName": path.name,
            "xml": xml,
            "checksum": hashlib.sha256(xml.encode("utf-8")).hexdigest(),
        }
    if not definitions:
        raise BpmnValidationError(f"no bundled BPMN definitions found in {base}")
    return definitions
