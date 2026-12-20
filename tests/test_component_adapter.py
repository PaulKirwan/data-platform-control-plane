from __future__ import annotations

import httpx
import pytest

from control_plane.core.errors import DomainError, ValidationError
from control_plane.delivery.deployer.adapters.component import ComponentAdapter
from control_plane.delivery.deployer.planner import desired_component_state
from tests.portainer_fake import FakePortainer
from tests.support import valid_component_asset


def make_adapter(fake: FakePortainer) -> ComponentAdapter:
    return ComponentAdapter(
        portainer_url="http://portainer.test",
        username="admin",
        password="secret-portainer-password",
        transport=httpx.MockTransport(fake),
        timeout=1.0,
    )


def test_component_desired_state_validation_and_runtime_commands():
    asset = valid_component_asset()
    state = desired_component_state(asset)
    component = state["component"]
    assert component["assetId"] == "orders-component"
    assert component["runtime"] == "container"
    assert component["image"] == "alpine:3.20"
    assert component["command"] == ["sh", "-c", "sleep 300"]
    assert component["replicas"] == 2
    assert component["running"] is True
    assert component["labels"]["control-plane.asset-id"] == "orders-component"
    assert component["labels"]["control-plane.asset-kind"] == "component"
    assert component["labels"]["control-plane.owner"] == "orders-team"
    assert component["labels"]["control-plane.contract"] == "CONTRACT-ORDERS-COMPONENT"
    assert component["labels"]["control-plane.service-principal"] == (
        "product-orders-runtime"
    )
    assert desired_component_state(asset) == state

    python_component = valid_component_asset(
        configuration={
            "runtime": "python",
            "entrypoint": "orders.app:app",
            "replicas": 1,
        }
    )
    py_state = desired_component_state(python_component)["component"]
    assert py_state["image"] == "data-platform/apps:latest"
    assert py_state["command"] == [
        "python",
        "-m",
        "uvicorn",
        "orders.app:app",
        "--host",
        "0.0.0.0",
        "--port",
        "8000",
    ]

    for bad_config in (
        {"runtime": "java", "entrypoint": "x", "replicas": 1},
        {"runtime": "container", "entrypoint": "x", "replicas": 1},
        {"runtime": "container", "image": "alpine:3.20", "entrypoint": "  ", "replicas": 1},
        {"runtime": "container", "image": "alpine:3.20", "entrypoint": "x", "replicas": 0},
    ):
        with pytest.raises(ValidationError):
            desired_component_state(valid_component_asset(configuration=bad_config))


def test_component_adapter_creates_scales_restarts_replaces_and_rolls_back():
    portainer = FakePortainer(images={"alpine:3.20", "data-platform/apps:latest"})
    adapter = make_adapter(portainer)
    asset = valid_component_asset()
    desired = desired_component_state(asset)
    token = "sp-secret-token-value"

    assert adapter.observe(asset, token=token) is None
    assert adapter.converge(desired, None, token=token) == desired
    assert len(portainer.containers) == 2
    assert all(c["running"] for c in portainer.containers.values())
    assert {c["image"] for c in portainer.containers.values()} == {"alpine:3.20"}
    assert {c["cmd"][0] for c in portainer.containers.values()} == {"sh"}
    auth_requests = [r for r in portainer.requests if r["path"] == "/api/auth"]
    assert auth_requests and auth_requests[0]["body"]["Username"] == "admin"
    assert all(
        r["headers"].get("authorization") != f"Bearer {token}"
        for r in portainer.requests
    )
    assert adapter.observe(asset, token=token) == desired
    writes = portainer.writes
    assert adapter.converge(desired, desired, token=token) == desired
    assert portainer.writes == writes

    # Stopped containers are restarted in place.
    for container in portainer.containers.values():
        container["running"] = False
    observed_stopped = adapter.observe(asset, token=token)
    assert observed_stopped["component"]["running"] is False
    assert adapter.converge(desired, desired, token=token) == desired
    assert all(c["running"] for c in portainer.containers.values())

    updated_asset = valid_component_asset(
        configuration={
            "runtime": "container",
            "image": "alpine:3.20",
            "entrypoint": "sh -c 'sleep 600'",
            "replicas": 1,
        }
    )
    updated = desired_component_state(updated_asset)
    assert adapter.converge(updated, desired, token=token) == updated
    assert len(portainer.containers) == 1
    assert next(iter(portainer.containers.values()))["cmd"] == [
        "sh",
        "-c",
        "sleep 600",
    ]
    assert adapter.converge(desired, updated, token=token) == desired
    assert len(portainer.containers) == 2
    assert adapter.converge(None, desired, token=token) is None
    assert portainer.containers == {}

    secrets = ("secret-portainer-password", "sp-secret-token-value")
    portainer.down = True
    with pytest.raises(DomainError) as down_exc:
        adapter.observe(asset, token=token)
    assert down_exc.value.status_code == 503
    assert down_exc.value.code == "adapter_unavailable"
    for value in secrets:
        assert value not in down_exc.value.detail
    portainer.down = False
    portainer.reject_auth = True
    with pytest.raises(DomainError) as auth_exc:
        adapter.observe(asset, token=token)
    assert auth_exc.value.status_code == 503
    assert auth_exc.value.code == "adapter_unavailable"
    for value in secrets:
        assert value not in auth_exc.value.detail
