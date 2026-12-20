from __future__ import annotations

import json

from tests.test_api_stage2 import auth, make_client, signed_webhook_headers
from tests.git_fake import GitProviderFake


def test_git_webhook_dual_secret_rotation_overlap_and_rejection(jwks, repo):
    client, store = make_client(
        jwks,
        repo,
        git_provider=GitProviderFake(),
        webhook_secret="new-rotation-secret",
        webhook_secret_previous="old-rotation-secret",
    )
    repo.create_git_connection(
        {
            "provider": "github",
            "repository": "org/rotation",
            "manifestPath": "control-plane/project.yaml",
            "credentialsRef": "secret://git/github",
            "defaultBranch": "main",
        }
    )
    body = json.dumps(
        {
            "ref": "refs/heads/main",
            "after": "d" * 40,
            "repository": {"full_name": "org/rotation"},
        }
    ).encode()
    old_delivery = signed_webhook_headers(
        body, secret="old-rotation-secret", delivery="rotation-old-1"
    )
    accepted_old = client.post(
        "/api/v1/git/webhooks/github", content=body, headers=old_delivery
    )
    assert accepted_old.status_code == 202, accepted_old.text
    new_delivery = signed_webhook_headers(
        body, secret="new-rotation-secret", delivery="rotation-new-1"
    )
    accepted_new = client.post(
        "/api/v1/git/webhooks/github", content=body, headers=new_delivery
    )
    assert accepted_new.status_code == 202, accepted_new.text
    event = [
        e for e in store.list_recent() if e["action"] == "git.webhook.accepted"
    ][-1]
    assert "old-rotation-secret" not in str(event)
    assert "new-rotation-secret" not in str(event)

    wrong = signed_webhook_headers(
        body, secret="wrong-secret", delivery="rotation-wrong-1"
    )
    assert client.post(
        "/api/v1/git/webhooks/github", content=body, headers=wrong
    ).status_code == 401

    # Once the overlap window closes, the old secret is rejected.
    closed_client, _closed_store = make_client(
        jwks,
        repo,
        git_provider=GitProviderFake(),
        webhook_secret="new-rotation-secret",
    )
    old_after_close = signed_webhook_headers(
        body, secret="old-rotation-secret", delivery="rotation-old-2"
    )
    assert closed_client.post(
        "/api/v1/git/webhooks/github", content=body, headers=old_after_close
    ).status_code == 401
    still_new = signed_webhook_headers(
        body, secret="new-rotation-secret", delivery="rotation-new-2"
    )
    assert closed_client.post(
        "/api/v1/git/webhooks/github", content=body, headers=still_new
    ).status_code == 202
