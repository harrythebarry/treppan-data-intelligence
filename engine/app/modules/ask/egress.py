"""The one rule on what may leave for a language model (docs/ARCHITECTURE.md section 10, execution plan).

With real data, questions and figures go only to an approved local model on the configured gateway. A hosted model is
allowed only while the data is the sample ledger. `app/ai.py` asks here each time it hands out a model client, which is
the only way to send anything, so the rule covers Ask, the brief, reports, board design and lenses alike.

It fails closed: a load that cannot be read, one whose extract does not say it is the sample, or no load at all, all
count as real data. The load is read at every call, because a real one may be activated while a worker runs.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from app.config import settings
from app.errors import ModelUnavailable, ServiceError

from .settings import ask_settings

NOT_FOR_THIS_DATA = "The model is not available for this data."
SWITCHED_OFF = "The model is switched off here."
NOT_FOR_ASSISTANTS = "Assistants cannot read figures on this data until an administrator allows it."


class NotForThisData(ModelUnavailable):
    """A `ModelUnavailable`, so whoever already does without a model carries on; the app reads `data_unavailable`."""

    def __init__(self, message: str = NOT_FOR_THIS_DATA):
        ServiceError.__init__(self, "data_unavailable", message, 503)


def only_sample_data() -> bool:
    """Whether the active load is the sample ledger and no published load is anything else. An answer compares with
    earlier loads, so going back to the sample does not clear a ledger that also holds real ones."""
    from app.db import one

    row = one("""SELECT
        (SELECT b.quality->'sample' = 'true'::jsonb FROM ops.active_publication a
           JOIN ops.publications p ON p.id=a.publication_id JOIN ops.batches b ON b.id=p.batch_id
          WHERE a.singleton) AS active,
        (SELECT count(*) FROM ops.publications p JOIN ops.batches b ON b.id=p.batch_id
          WHERE (b.quality->'sample' = 'true'::jsonb) IS NOT TRUE) AS others""")
    return bool(row) and row["active"] is True and row["others"] == 0


def _on_gateway(url: str, gateway: str) -> bool:
    if not url or not gateway:
        return False
    a, b = urlsplit(url), urlsplit(gateway)
    inside = a.path.rstrip("/") + "/"
    return (a.scheme, a.netloc) == (b.scheme, b.netloc) and inside.startswith(b.path.rstrip("/") + "/")


def approved_local(use: str = "chat") -> bool:
    """Whether the configured endpoint is the gateway and its model is one of those approved by name."""
    cfg, approved = settings(), ask_settings().approved_local_models
    if use == "embedding":
        url, model = cfg.embedding_base_url, cfg.model_embedding
    else:
        url, model = ("", "") if cfg.claude else (cfg.model_base_url, cfg.model_chat)
    return model in approved and _on_gateway(url, cfg.model_gateway_url)


def allowed(use: str = "chat") -> bool:
    if use == "chat" and ask_settings().certified_only:
        return False        # one switch for every screen, not only Ask
    try:
        return approved_local(use) or only_sample_data()
    except Exception:  # noqa: BLE001 - whatever stops us reading the load, the answer is no
        return False


def check(use: str = "chat") -> None:
    """Called before anything is sent to a model: 'chat' (question, figures, narrative) or 'embedding'."""
    if not allowed(use):
        off = use == "chat" and ask_settings().certified_only
        raise NotForThisData(SWITCHED_OFF if off else NOT_FOR_THIS_DATA)


def check_assistant() -> None:
    """Before figures are handed to an assistant over the MCP: the assistant has a model of its own."""
    if ask_settings().assistant_is_local:
        return
    try:
        sample = only_sample_data()
    except Exception:  # noqa: BLE001
        sample = False
    if not sample:
        raise NotForThisData(NOT_FOR_ASSISTANTS)


def model_ready() -> bool:
    """Whether a question may be planned by a model: configured, allowed for this data, and not switched off."""
    return settings().chat_configured and allowed("chat")
