from __future__ import annotations

import httpx

from control_plane.delivery.deployer.targets import TargetSmokeValidator
from tests.portainer_fake import FakePortainer


def test_target_smoke_validator_checks_logical_portainer_and_http_targets():
    portainer = FakePortainer()
    validator = TargetSmokeValidator(
        portainer_url="http://portainer.test",
        portainer_username="admin",
        portainer_password="secret-portainer-password",
        portainer_transport=httpx.MockTransport(portainer),
        http_transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"status": "ok"}, request=request)
        ),
    )
    logical = validator.check({"kind": "logical", "configuration": {}})
    assert logical["healthy"] is True
    assert logical["details"]["kind"] == "logical"

    compose = validator.check({"kind": "compose", "configuration": {}})
    assert compose["healthy"] is True
    assert compose["details"]["endpointId"] == 1
    assert any(req["path"] == "/api/auth" for req in portainer.requests)

    kubernetes = validator.check(
        {"kind": "kubernetes", "configuration": {"healthUrl": "http://k8s.test/healthz"}}
    )
    assert kubernetes["healthy"] is True
    managed = validator.check({"kind": "managed", "configuration": {}})
    assert managed["healthy"] is False
    assert managed["details"]["reason"] == "health_url_missing"

    portainer.down = True
    failed = validator.check({"kind": "compose", "configuration": {}})
    assert failed["healthy"] is False
    assert failed["details"]["reason"] == "portainer_unavailable"
    assert "secret-portainer-password" not in str(failed)

    unavailable = TargetSmokeValidator(
        http_transport=httpx.MockTransport(
            lambda request: httpx.Response(503, request=request)
        )
    ).check(
        {"kind": "kubernetes", "configuration": {"healthUrl": "http://k8s.test/healthz"}}
    )
    assert unavailable["healthy"] is False
    assert unavailable["details"]["reason"] == "health_check_failed"
