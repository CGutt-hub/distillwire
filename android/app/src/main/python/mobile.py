"""Mobile bridge between the Android WebView UI and the distillwire engine.

The engine itself (distillwire.engine) is reused unchanged; this module
only adapts it to JSON-in/JSON-out calls from Java/JS.
"""

import json
import os
import threading
import traceback
import uuid
from datetime import datetime, timezone

from distillwire.engine import (
    AmbientForecasterTicker,
    BroadcastItem,
    DataSourceConfig,
    DEFAULT_RSS_FEEDS,
)

_engine = None
_lock = threading.Lock()
_last_poll = {"at": None, "items": 0, "alerts": 0, "route": "", "error": ""}


def init(files_dir):
    global _engine
    with _lock:
        if _engine is None:
            os.makedirs(files_dir, exist_ok=True)
            _engine = AmbientForecasterTicker(
                source_config=DataSourceConfig(
                    rss_feed_urls=list(DEFAULT_RSS_FEEDS),
                    request_timeout_sec=10.0,
                ),
                registry_path=os.path.join(files_dir, "registry.json"),
                db_path=os.path.join(files_dir, "shadow.sqlite"),
                shadow_mode=False,  # mobile: alerts go to the marquee; evaluations still logged to SQLite
            )
            try:
                _engine.warmup_from_history()
            except Exception:
                pass
    return state()


def _cluster_dict(cluster):
    # Same origin definition as the engine alert gate: non-echo,
    # meaningful evidential weight, one per channel.
    origins = sorted({ev.channel for ev in cluster.evidence if not ev.is_echo and ev.evidential_weight >= 0.15})
    echoes = sum(1 for ev in cluster.evidence if ev.is_echo)
    latest = sorted(cluster.evidence, key=lambda e: e.timestamp, reverse=True)[:3]
    forecast = cluster.forecast
    return {
        "id": cluster.cluster_id,
        "label": cluster.label,
        "domain": cluster.domain_tag,
        "psi": round(cluster.last_power_level, 3),
        "unexpectedness": round(cluster.last_unexpectedness, 3),
        "evidence": len(cluster.evidence),
        "echoes": echoes,
        "origins": origins,
        "origin_count": len(origins),
        "alert_ready": len(origins) >= _engine.min_origins_for_alert,
        "keywords": sorted(cluster.keywords)[:8],
        "probability": round(forecast.current_probability, 3) if forecast else None,
        "question": forecast.question_text if forecast else "",
        "excerpts": [
            {"channel": ev.channel, "text": ev.excerpt or ev.text, "echo": ev.is_echo}
            for ev in latest
        ],
    }


def state():
    if _engine is None:
        return json.dumps({"ready": False})
    with _engine._state_lock:  # poll thread mutates clusters concurrently
        clusters = sorted(
            _engine.clusters.values(),
            key=lambda c: c.last_power_level,
            reverse=True,
        )[:30]
        cluster_dicts = [_cluster_dict(c) for c in clusters]
        alerts = list(_engine.recent_alerts[-20:])
    return json.dumps(
        {
            "ready": True,
            "shadow_mode": _engine.shadow_mode,
            "threshold": _engine.power_alert_threshold,
            "min_origins": _engine.min_origins_for_alert,
            "sources": list(_engine.source_config.rss_feed_urls),
            "alerts": alerts,
            "clusters": cluster_dicts,
            "last_poll": _last_poll,
            "feed_errors": dict(_engine.source_connector.last_errors),
        }
    )


def poll():
    """Fetch all configured feeds and ingest. Blocking; call off-UI-thread."""
    global _last_poll
    try:
        results, route = _engine.poll_configured_sources()
        _last_poll = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "items": len(results),
            "alerts": sum(1 for r in results if r.alerted),
            "route": route,
            "error": "",
        }
    except Exception:
        _last_poll = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "items": 0,
            "alerts": 0,
            "route": "",
            "error": traceback.format_exc(limit=2),
        }
    return state()


def add_claim(text, channel):
    """Manual claim ingestion (also handy offline / for demos)."""
    text = (text or "").strip()
    channel = (channel or "manual").strip() or "manual"
    if text:
        _engine.ingest(
            BroadcastItem(
                item_id="manual_" + uuid.uuid4().hex[:12],
                channel=channel,
                frequency_band="manual",
                source_weight=0.75,
                timestamp=datetime.now(timezone.utc),
                text=text,
                transcription_confidence=0.95,
            )
        )
    return state()
