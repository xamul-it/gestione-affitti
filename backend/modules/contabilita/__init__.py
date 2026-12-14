# Import models first so they are registered with SQLAlchemy Base before routes load.
from . import models
from .__manifest__ import manifest


def get_routers():
    from .routes import get_routers as _get
    return _get()


def post_sync(db, tenant_schema: str) -> dict:
    """Per-tenant alignment run by scripts/sync_modules.py (manifest endpoints.post_sync)."""
    return {}


ROUTERS = []

__all__ = ["models", "manifest", "ROUTERS", "get_routers", "post_sync"]
