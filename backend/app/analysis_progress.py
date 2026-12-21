"""Opt-in progress for a single local browser request."""
from contextvars import ContextVar

session = ContextVar("analysis_session", default=None)
listener = ContextVar("analysis_listener", default=None)


def notify(stage, **data):
    callback = listener.get()
    if callback:
        callback(stage, **data)
