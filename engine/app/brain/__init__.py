"""The engine's client for Brain's integration API. Every module reaches Brain through `brain()`."""

from .client import BrainClient, BrainPort, brain, set_brain, use_brain
from .errors import (
    BrainConflict,
    BrainError,
    BrainForbidden,
    BrainInvalid,
    BrainNotFound,
    BrainUnavailable,
)
from .schemas import (
    ContextQuery,
    ContextResult,
    Delivery,
    Fact,
    FactResult,
    MeetingSeries,
    MeetingStatements,
    Member,
    Meta,
    Org,
    Person,
    Positions,
    Task,
    TaskRequest,
)
from .settings import BrainSettings, is_devbrain

__all__ = [
    "BrainClient", "BrainConflict", "BrainError", "BrainForbidden", "BrainInvalid", "BrainNotFound", "BrainPort",
    "BrainSettings", "BrainUnavailable", "ContextQuery", "ContextResult", "Delivery", "Fact", "FactResult",
    "MeetingSeries", "MeetingStatements", "Member", "Meta", "Org", "Person", "Positions", "Task", "TaskRequest",
    "brain", "is_devbrain", "set_brain", "use_brain",
]
