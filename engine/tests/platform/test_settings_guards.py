"""The engine refuses to start on unsafe settings (docs/ARCHITECTURE.md sections 3.3 and 10)."""

import pytest
from pydantic import ValidationError

from app.config import Settings, start_refusals
from tests.conftest import os

DB = {"database_admin_url": "postgresql+psycopg://a@localhost/tdi_test_x",
      "database_url": "postgresql+psycopg://a@localhost/tdi_test_x",
      "analytics_database_url": "postgresql+psycopg://a@localhost/tdi_test_x",
      "app_db_password": "x", "reader_db_password": "x"}
PRODUCTION = dict(
    DB, app_env="production", auth_mode="brain",
    brain_token_public_key=os.environ["BRAIN_TOKEN_PUBLIC_KEY"],
    model_provider="openai", model_gateway_url="https://gateway.internal/v1/",
    model_base_url="https://gateway.internal/v1/", model_chat="local-model",
    brain_integration_url="https://brain.internal/internal/data/v1",
    allowed_hosts=["data-engine.internal"], connector_root="/srv/loads",
    connector_allowed_hosts=["sftp.example"], connector_host_keys={"sftp.example": "SHA256:x"})


def build(**values):
    return Settings(_env_file=None, **values)


def test_a_complete_production_configuration_starts():
    cfg = build(**PRODUCTION)
    assert cfg.production and start_refusals(cfg) == []


@pytest.mark.parametrize("change, reason", [
    ({"auth_mode": "dev"}, "AUTH_MODE=dev"),
    ({"brain_token_public_key": ""}, "BRAIN_TOKEN_PUBLIC_KEY"),
    ({"model_provider": "anthropic"}, "hosted provider"),
    ({"model_gateway_url": ""}, "MODEL_GATEWAY_URL"),
    ({"model_base_url": "https://api.openai.example/v1/"}, "MODEL_BASE_URL"),
    ({"model_chat": ""}, "MODEL_CHAT"),
    ({"model_embedding_base_url": "https://elsewhere.example/v1/"}, "MODEL_EMBEDDING_BASE_URL"),
    ({"brain_integration_url": "http://devbrain:8021/internal/data/v1"}, "devbrain"),
    ({"brain_integration_url": ""}, "BRAIN_INTEGRATION_URL"),
    ({"allowed_hosts": ["*"]}, "ALLOWED_HOSTS"),
    ({"connector_root": None}, "CONNECTOR_ROOT"),
    ({"connector_host_keys": {}}, "pinned key"),
])
def test_production_refuses_each_unsafe_setting(change, reason):
    with pytest.raises(ValidationError, match=reason):
        build(**(PRODUCTION | change))


def test_production_needs_the_hosts_named():
    values = {k: v for k, v in PRODUCTION.items() if k != "allowed_hosts"}
    with pytest.raises(ValidationError, match="requires ALLOWED_HOSTS"):
        build(**values)


def test_dev_sign_in_is_only_for_local_and_test():
    assert build(**DB, app_env="local", auth_mode="dev").auth_mode == "dev"
    assert build(**DB, app_env="test", auth_mode="local_demo").auth_mode == "dev"
    with pytest.raises(ValidationError):
        build(**DB, app_env="staging", auth_mode="dev")


def test_the_default_sign_in_mode_is_brain(monkeypatch):
    monkeypatch.delenv("AUTH_MODE")
    assert build(**DB).auth_mode == "brain"


def test_the_key_can_come_from_a_file(tmp_path):
    path = tmp_path / "public.pem"
    path.write_text(os.environ["BRAIN_TOKEN_PUBLIC_KEY"])
    cfg = build(**(PRODUCTION | {"brain_token_public_key": "",
                                 "brain_token_public_key_file": path}))
    assert cfg.public_key_pem().startswith("-----BEGIN PUBLIC KEY-----")
    assert cfg.internal_key_pem() == cfg.public_key_pem()
