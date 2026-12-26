"""distillwire — Ambient News Ticker / Forecast & Salience Monitor.

Core philosophy: salience is not corroboration. Repetition is not
evidence; an alert needs independent origin channels.
"""

from .engine import (  # noqa: F401
    AmbientForecasterTicker,
    BroadcastItem,
    DataSourceConfig,
    DEFAULT_RSS_FEEDS,
    EvaluationResult,
    TopicCluster,
)

__version__ = "0.4.0"
