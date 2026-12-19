"""Compatibility shim: the engine now lives in distillwire.engine.

Existing scripts that do ``import Newsticker`` keep working.
"""

from distillwire.engine import *  # noqa: F401,F403
from distillwire import engine as _engine

__all__ = [name for name in dir(_engine) if not name.startswith("__")]
