from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.auth import User, get_current_user
from app.main import create_app
from app.models.provider_key import AddKeyRequest


def test_a_key_pasted_with_spaces_around_it_is_trimmed():
    assert AddKeyRequest(provider="openrouter", key="  sk-or-v1-abc\n").key == "sk-or-v1-abc"


@pytest.mark.parametrize("key", ["", "   ", "sk or", "sk-\nor", "مفتاح", "sk-\x00"])
def test_a_key_that_cannot_be_sent_to_a_provider_is_rejected(key):
    with pytest.raises(ValidationError):
        AddKeyRequest(provider="openrouter", key=key)


def test_the_user_reads_what_is_wrong_with_the_key():
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: User(id="user-alice", email="")

    response = TestClient(app).post(
        f"/brands/{uuid4()}/keys", json={"provider": "openrouter", "key": "مفتاح"}
    )

    assert response.status_code == 400
    assert response.json()["error"]["message"] == (
        "This doesn't look like an API key. Copy it again, without spaces."
    )
