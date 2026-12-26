"""Headless tests for the distillwire core engine (no PyQt5, no network).

Run with either:
    python -m pytest tests/
    python -m unittest discover -s tests
"""

import os
import socket
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from distillwire import engine as N
from distillwire.engine import (
    AmbientForecasterTicker,
    BroadcastItem,
    ConditionalHttpCache,
    DataSourceConfig,
    FermiDriver,
    ForecastQuestion,
    SourceConnector,
    SourceRegistryState,
    default_claim_parser,
    default_http_fetch,
    load_source_registry,
    save_source_registry,
)

NOW = datetime.now(timezone.utc)

STRONG_1 = (
    "Port blockade escalation: shipping halted after attack on harbour "
    "infrastructure, emergency warning issued"
)
STRONG_2 = (
    "Harbour shipping disruption deepens as blockade closes port, "
    "sanctions and emergency measures announced by officials"
)


def make_engine(tmpdir, **kwargs):
    return AmbientForecasterTicker(
        registry_path=os.path.join(tmpdir, "registry.json"),
        db_path=os.path.join(tmpdir, "shadow.sqlite"),
        **kwargs,
    )


def item(item_id, channel, text, ts=NOW, weight=0.9):
    return BroadcastItem(item_id, channel, "rss", weight, ts, text, 0.95)


class ParserTests(unittest.TestCase):
    def test_unicode_tokenization_keeps_umlauts(self):
        tokens = N._tokenize("München Ölkrise Bäckerei")
        self.assertIn("münchen", tokens)
        self.assertIn("ölkrise", tokens)
        self.assertNotIn("nchen", tokens)

    def test_neutral_headline_has_no_directional_push(self):
        parsed = default_claim_parser("Bakery opens in Munich")
        self.assertEqual(parsed.directional_hint, 0.0)

    def test_hedging_beats_confirmation_language(self):
        parsed = default_claim_parser(
            "Officials say sanctions may be lifted, confirmed reports claim"
        )
        self.assertEqual(parsed.certainty, "speculative")

    def test_closed_and_signed_are_not_confirmation(self):
        self.assertEqual(
            default_claim_parser("Local shop closed on Sunday").certainty, "reported"
        )
        self.assertEqual(
            default_claim_parser("Team signed a new player").certainty, "reported"
        )

    def test_word_boundaries(self):
        # "airlift" must not count as de-escalation "lift".
        parsed = default_claim_parser("Airlift of supplies continues")
        self.assertEqual(parsed.directional_hint, 0.0)

    def test_escalation_stem_matches_inflections(self):
        parsed = default_claim_parser("Escalating attacks and outages reported")
        self.assertGreater(parsed.directional_hint, 0.0)


class FetcherTests(unittest.TestCase):
    def test_rejects_file_scheme(self):
        with self.assertRaises(ValueError):
            default_http_fetch("file:///etc/passwd")

    def test_rejects_loopback_and_private(self):
        for url in (
            "http://127.0.0.1:8000/feed",
            "http://[::1]/feed",
            "http://192.168.1.1/feed",
            "http://10.0.0.5/feed",
            "http://169.254.169.254/latest/meta-data/",
            "http://localhost/feed",
        ):
            with self.assertRaises(ValueError, msg=url):
                default_http_fetch(url)

    def test_rejects_embedded_credentials(self):
        with self.assertRaises(ValueError):
            default_http_fetch("https://user:pass@example.com/feed")

    def test_rejects_host_resolving_to_private(self):
        def fake_resolver(host, port, proto=0):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("172.16.0.9", port))]

        with self.assertRaises(ValueError):
            N._validate_public_url("https://feeds.example.com/rss", resolver=fake_resolver)

    def test_size_limit(self):
        class FakeResp:
            headers = mock.Mock()
            headers.get_content_charset.return_value = "utf-8"

            def read(self, n=-1):
                return b"x" * n

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_resolver(host, port, proto=0):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

        with mock.patch.object(N.socket, "getaddrinfo", fake_resolver), mock.patch.object(
            N, "_open_url", return_value=FakeResp()
        ):
            with self.assertRaises(ValueError):
                default_http_fetch("https://example.com/big", max_bytes=1024)

    def test_redirect_to_private_rejected(self):
        handler = N._ValidatingRedirectHandler()
        req = N.urllib.request.Request("https://example.com/feed")
        with self.assertRaises(ValueError):
            handler.redirect_request(req, None, 302, "Found", {}, "http://127.0.0.1/admin")

    def test_conditional_cache_serves_304_from_cache(self):
        calls = []

        class FakeHeaders(dict):
            def get_content_charset(self):
                return "utf-8"

        class FakeResp:
            def __init__(self, body, headers):
                self._body = body
                self.headers = headers

            def read(self, n=-1):
                return self._body[:n] if n >= 0 else self._body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_open(req, timeout):
            calls.append(dict(req.headers))
            if len(calls) == 1:
                return FakeResp(b"<rss/>", FakeHeaders({"ETag": '"abc"'}))
            raise urllib.error.HTTPError(req.full_url, 304, "Not Modified", {}, None)

        def fake_resolver(host, port, proto=0):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

        cache = ConditionalHttpCache()
        with mock.patch.object(N.socket, "getaddrinfo", fake_resolver), mock.patch.object(
            N, "_open_url", side_effect=fake_open
        ):
            self.assertEqual(cache.fetch("https://example.com/feed"), "<rss/>")
            self.assertEqual(cache.fetch("https://example.com/feed"), "<rss/>")
        # Second request must have sent the stored validator.
        self.assertEqual(calls[1].get("If-none-match"), '"abc"')


class FermiTests(unittest.TestCase):
    def test_symmetric_drivers_give_half(self):
        fc = ForecastQuestion(
            question_id="q",
            topic_label="t",
            question_text="?",
            resolution_deadline=NOW + timedelta(days=7),
            base_rate=None,
            drivers=[FermiDriver("a", "", 0.5, 0.5), FermiDriver("b", "", 0.5, 0.5)],
        )
        self.assertAlmostEqual(fc.compute_fermi_prior(), 0.5, places=6)

    def test_brier_score(self):
        fc = ForecastQuestion(
            question_id="q",
            topic_label="t",
            question_text="?",
            resolution_deadline=NOW + timedelta(days=7),
            current_probability=0.8,
            resolved_outcome=True,
        )
        self.assertAlmostEqual(fc.brier_score(), 0.04, places=6)


class AlertGatingTests(unittest.TestCase):
    def test_single_source_never_alerts(self):
        with tempfile.TemporaryDirectory() as d:
            eng = make_engine(d)
            res = eng.ingest(item("1", "bbc", STRONG_1))
            self.assertFalse(res.alerted)
            self.assertIn("awaiting_corroboration", res.trigger_reasons)
            self.assertGreater(res.power_level, eng.power_alert_threshold)

    def test_second_independent_origin_alerts(self):
        with tempfile.TemporaryDirectory() as d:
            eng = make_engine(d)
            eng.ingest(item("1", "bbc", STRONG_1))
            res = eng.ingest(item("2", "nyt", STRONG_2, ts=NOW + timedelta(seconds=30)))
            self.assertFalse(res.is_echo)
            self.assertTrue(res.alerted)
            self.assertEqual(res.provenance_tag, "CORROBORATED")

    def test_echo_does_not_corroborate(self):
        with tempfile.TemporaryDirectory() as d:
            eng = make_engine(d)
            eng.ingest(item("1", "bbc", STRONG_1))
            res = eng.ingest(item("2", "nyt", STRONG_1, ts=NOW + timedelta(seconds=30)))
            self.assertTrue(res.is_echo)
            self.assertFalse(res.alerted)

    def test_same_channel_twice_does_not_corroborate(self):
        with tempfile.TemporaryDirectory() as d:
            eng = make_engine(d)
            eng.ingest(item("1", "bbc", STRONG_1))
            res = eng.ingest(item("2", "bbc", STRONG_2, ts=NOW + timedelta(seconds=30)))
            self.assertFalse(res.alerted)

    def test_future_dated_item_does_not_alert(self):
        with tempfile.TemporaryDirectory() as d:
            eng = make_engine(d)
            eng.ingest(item("1", "bbc", STRONG_1))
            res = eng.ingest(
                item("2", "nyt", STRONG_2, ts=NOW + timedelta(days=2))
            )
            self.assertFalse(res.alerted)
            self.assertIn("future_dated", res.trigger_reasons)

    def test_naive_timestamp_normalized(self):
        it = item("1", "bbc", STRONG_1, ts=datetime(2026, 12, 19, 12, 0, 0))
        self.assertIsNotNone(it.timestamp.tzinfo)


RSS_SAMPLE = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>Example</title>
<item><title>Port blockade escalates</title>
<description>Shipping halted after attack</description>
<link>https://example.com/a1</link><guid>guid-1</guid>
<pubDate>Fri, 18 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Harbour disruption deepens</title>
<link>https://example.com/a2</link><guid>guid-2</guid>
<pubDate>Fri, 18 Dec 2026 11:30:00 GMT</pubDate></item>
</channel></rss>"""

ATOM_SAMPLE = """<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Example</title>
<entry><title>Emergency warning issued</title><summary>Outage reported</summary>
<link rel="alternate" href="https://example.com/b1"/>
<id>urn:example:b1</id><published>2026-12-18T09:15:00Z</published></entry>
</feed>"""


class FeedParsingTests(unittest.TestCase):
    def test_rss_metadata(self):
        entries = N._parse_feed_items(RSS_SAMPLE, "https://example.com/feed", NOW)
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].guid, "guid-1")
        self.assertEqual(entries[0].link, "https://example.com/a1")
        self.assertEqual(entries[0].published.hour, 10)
        self.assertEqual(entries[0].published.tzinfo, timezone.utc)

    def test_atom_metadata(self):
        entries = N._parse_feed_items(ATOM_SAMPLE, "https://example.com/feed", NOW)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].guid, "urn:example:b1")
        self.assertEqual(entries[0].link, "https://example.com/b1")
        self.assertEqual(entries[0].published.hour, 9)


class ConnectorTests(unittest.TestCase):
    def _config(self, fetcher, urls=("https://example.com/feed",), **kw):
        return DataSourceConfig(
            rss_feed_urls=list(urls), http_fetcher=fetcher, **kw
        )

    def test_poll_uses_pubdate_and_guid_dedup(self):
        conn = SourceConnector(self._config(lambda url, t: RSS_SAMPLE))
        items, route = conn.poll(now=NOW)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].timestamp.hour, 10)  # pubDate, not poll time
        self.assertEqual(items[0].metadata["guid"], "guid-1")
        # Second poll: same GUIDs -> nothing fresh, even if text changed.
        changed = RSS_SAMPLE.replace("Port blockade escalates", "Edited headline")
        conn.config.http_fetcher = lambda url, t: changed
        items2, _ = conn.poll(now=NOW)
        self.assertEqual(items2, [])

    def test_probation_weight_applied(self):
        cfg = self._config(
            lambda url, t: RSS_SAMPLE,
            source_weights={"https://example.com/feed": N.PROBATION_SOURCE_WEIGHT},
        )
        conn = SourceConnector(cfg)
        items, _ = conn.poll(now=NOW)
        self.assertTrue(all(i.source_weight == N.PROBATION_SOURCE_WEIGHT for i in items))

    def test_failing_feed_backs_off(self):
        calls = []

        def failing(url, t):
            calls.append(url)
            raise OSError("boom")

        conn = SourceConnector(self._config(failing))
        conn.poll(now=NOW)
        conn.poll(now=NOW)
        self.assertEqual(len(calls), 1)  # second poll skipped during backoff

    def test_parallel_fetch(self):
        barrier = threading.Barrier(3, timeout=5)

        def slow(url, t):
            barrier.wait()  # only passes if all three run concurrently
            return RSS_SAMPLE

        urls = [f"https://example{i}.com/feed" for i in range(3)]
        conn = SourceConnector(self._config(slow, urls=urls))
        items, _ = conn.poll(now=NOW)
        self.assertEqual(len(items), 6)

    def test_poll_does_not_hold_engine_lock(self):
        started = threading.Event()
        release = threading.Event()

        def blocking(url, t):
            started.set()
            release.wait(timeout=5)
            return RSS_SAMPLE

        with tempfile.TemporaryDirectory() as d:
            cfg = self._config(blocking)
            eng = make_engine(d, source_config=cfg)
            poll_thread = threading.Thread(target=eng.poll_configured_sources)
            poll_thread.start()
            self.assertTrue(started.wait(timeout=5))
            # Ingest must complete while the network poll is in flight.
            done = threading.Event()

            def do_ingest():
                eng.ingest(item("m", "manual", STRONG_1))
                done.set()

            t = threading.Thread(target=do_ingest)
            t.start()
            self.assertTrue(done.wait(timeout=2), "ingest blocked by poll lock")
            release.set()
            poll_thread.join(timeout=5)
            t.join(timeout=5)


class RegistryTests(unittest.TestCase):
    def test_defaults_are_opt_in(self):
        reg = SourceRegistryState()
        self.assertFalse(reg.auto_crawl_enabled)
        self.assertFalse(reg.auto_approve_discovered)

    def test_roundtrip_preserves_user_choice(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "registry.json")
            reg = SourceRegistryState(auto_crawl_enabled=False, auto_approve_discovered=False)
            reg.config.source_weights["https://example.com/feed"] = 0.35
            save_source_registry(reg, path)
            loaded = load_source_registry(path)
            self.assertFalse(loaded.auto_crawl_enabled)
            self.assertFalse(loaded.auto_approve_discovered)
            self.assertEqual(loaded.config.source_weights["https://example.com/feed"], 0.35)

    def test_from_dict_tolerates_bad_types(self):
        reg = SourceRegistryState.from_dict(
            {
                "crawl_interval_sec": "abc",
                "config": {
                    "rss_feed_urls": "https://example.com/feed",
                    "request_timeout_sec": "nope",
                    "source_weights": {"https://example.com/feed": "bad"},
                },
            }
        )
        self.assertEqual(reg.config.rss_feed_urls, ["https://example.com/feed"])
        self.assertGreaterEqual(reg.crawl_interval_sec, 60.0)
        self.assertEqual(
            reg.config.source_weights["https://example.com/feed"], N.DEFAULT_SOURCE_WEIGHT
        )


if __name__ == "__main__":
    unittest.main()


class OptimizationRegressionTests(unittest.TestCase):
    """2026-12-26 audit regressions: stale alerts, confidence inflation,
    burst loss, strict booleans, substring domains, bounded state."""

    def test_stale_items_do_not_alert(self):
        with tempfile.TemporaryDirectory() as d:
            eng = make_engine(d)
            old = NOW - timedelta(days=3)
            eng.ingest(item("1", "bbc", STRONG_1, ts=old), now=NOW)
            res = eng.ingest(item("2", "nyt", STRONG_2, ts=old), now=NOW)
            self.assertFalse(res.alerted)
            self.assertIn("stale_item", res.trigger_reasons)
            self.assertEqual(res.salience, 0.0)

    def test_same_channel_does_not_inflate_confidence(self):
        with tempfile.TemporaryDirectory() as d:
            eng = make_engine(d)
            first = eng.ingest(item("1", "bbc", STRONG_1))
            res = first
            for i, txt in enumerate(
                [
                    "Port blockade crisis vessel traffic suspended strait",
                    "Blockade at port escalates shipping emergency continues",
                ],
                start=2,
            ):
                res = eng.ingest(item(str(i), "bbc", txt, ts=NOW + timedelta(minutes=i)))
            self.assertAlmostEqual(res.confidence, first.confidence, places=6)
            self.assertNotEqual(res.provenance_tag, "CORROBORATED")
            self.assertFalse(res.alerted)

    def test_poll_burst_not_lost(self):
        entries = "".join(
            f"<item><title>Story {i} port shipping</title><guid>g{i}</guid></item>"
            for i in range(40)
        )
        xml = f"<rss><channel>{entries}</channel></rss>"
        cfg = DataSourceConfig(
            rss_feed_urls=["https://example.com/feed.xml"],
            http_fetcher=lambda u, t: xml,
        )
        conn = SourceConnector(cfg)
        first, _ = conn.poll(now=NOW)
        second, _ = conn.poll(now=NOW)
        self.assertEqual(len(first), N.MAX_FRESH_PER_FEED)
        self.assertEqual(len(first) + len(second), 40)  # nothing lost

    def test_string_false_is_false(self):
        self.assertFalse(DataSourceConfig.from_dict({"enable_radio": "false"}).enable_radio)
        self.assertFalse(
            SourceRegistryState.from_dict({"auto_crawl_enabled": "false"}).auto_crawl_enabled
        )
        self.assertTrue(DataSourceConfig.from_dict({"enable_radio": "true"}).enable_radio)

    def test_domain_word_boundaries(self):
        with tempfile.TemporaryDirectory() as d:
            eng = make_engine(d)
            self.assertEqual(
                eng._infer_domain_and_regime("Important report on soil quality")[0],
                "general",
            )
            self.assertEqual(
                eng._infer_domain_and_regime("Port blockade halts shipping")[0],
                "maritime",
            )

    def test_evidence_and_history_bounded(self):
        with tempfile.TemporaryDirectory() as d:
            eng = make_engine(d)
            for i in range(N.MAX_EVIDENCE_PER_CLUSTER + 50):
                eng.ingest(
                    item(str(i), f"ch{i % 5}", f"Port blockade shipping variant {i % 37} strait",
                         ts=NOW + timedelta(seconds=i)),
                    now=NOW + timedelta(seconds=i),
                )
            for cl in eng.clusters.values():
                self.assertLessEqual(len(cl.evidence), N.MAX_EVIDENCE_PER_CLUSTER)
                if cl.forecast:
                    self.assertLessEqual(len(cl.forecast.history), N.MAX_FORECAST_HISTORY)

    def test_bad_metadata_and_nan_tolerated(self):
        with tempfile.TemporaryDirectory() as d:
            eng = make_engine(d)
            it = item("1", "bbc", STRONG_1)
            it.metadata = {"impact_score": "bad", "horizon_hours": float("nan"),
                           "base_rate": "x", "base_rate_weight": None}
            res = eng.ingest(it)  # must not raise
            self.assertGreaterEqual(res.power_level, 0.0)
