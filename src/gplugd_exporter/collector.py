"""Background poller and Prometheus collector for a gPlugD device.

A background thread fetches ``Status 0`` every ``interval`` seconds and keeps
the latest payload in memory. Each Prometheus scrape renders metrics from that
cached payload, so scrapes never hit the low-power device directly and the
device load is independent of how often Prometheus scrapes.

If the last poll failed, only the exporter's own health metrics are emitted, so
device series go gappy instead of showing stale flat lines.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily, InfoMetricFamily
from prometheus_client.registry import Collector

from . import __version__
from .client import DeviceError, TasmotaClient
from .metrics import build_metrics

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Snapshot:
    payload: dict[str, Any] | None = None  # None when the last poll failed
    polled_at: float | None = None
    last_success: float | None = None
    duration: float | None = None
    polls: int = 0
    errors: int = 0


class GplugdCollector(Collector):
    def __init__(self, client: TasmotaClient, interval: float) -> None:
        self._client = client
        self._interval = interval
        # Replaced atomically by the poller thread; read without locking by collect().
        self._snapshot = _Snapshot()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="gplugd-poller", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=10)

    def poll(self) -> bool:
        """Fetch the device status once and update the cached snapshot."""
        prev = self._snapshot
        started = time.monotonic()
        try:
            payload = self._client.status()
        except DeviceError as exc:
            duration = time.monotonic() - started
            # Only log state changes at warning level to avoid flooding the log.
            log = logger.warning if prev.payload is not None or prev.polls == 0 else logger.debug
            log("polling %s failed: %s", self._client.base_url, exc)
            self._snapshot = _Snapshot(
                last_success=prev.last_success,
                duration=duration,
                polls=prev.polls + 1,
                errors=prev.errors + 1,
            )
            return False

        now = time.time()
        if prev.payload is None and prev.polls > 0:
            logger.info("device %s is reachable again", self._client.base_url)
        self._snapshot = _Snapshot(
            payload=payload,
            polled_at=now,
            last_success=now,
            duration=time.monotonic() - started,
            polls=prev.polls + 1,
            errors=prev.errors,
        )
        return True

    def _run(self) -> None:
        # The caller polls once before start(), so wait a full interval first.
        delay = self._interval
        while not self._stop.wait(delay):
            started = time.monotonic()
            try:
                self.poll()
            except Exception:  # keep polling whatever happens
                logger.exception("unexpected error while polling")
            delay = max(0.0, self._interval - (time.monotonic() - started))

    def describe(self) -> list:
        # Metric names depend on the device payload; skip registry-time collision checks.
        return []

    def collect(self) -> Iterator:
        snap = self._snapshot
        yield from self._exporter_metrics(snap)
        if snap.payload is not None:
            yield from build_metrics(snap.payload, polled_at=snap.polled_at)

    def _exporter_metrics(self, snap: _Snapshot) -> Iterator:
        info = InfoMetricFamily(
            "gplugd_exporter",
            "gplugd-exporter version and the device address it polls (value always 1).",
            value={"version": __version__, "device": self._client.base_url},
        )
        yield info
        yield GaugeMetricFamily(
            "gplugd_up",
            "1 if the last poll of the gPlugD succeeded, 0 if it failed. While 0, all device "
            "metrics are omitted.",
            value=1 if snap.payload is not None else 0,
        )
        yield GaugeMetricFamily(
            "gplugd_exporter_interval_seconds",
            "Configured refresh interval: how often the exporter polls the device, in seconds.",
            value=self._interval,
        )
        yield CounterMetricFamily(
            "gplugd_exporter_polls_total",
            "Total number of polls (Status 0 requests) made to the device.",
            value=snap.polls,
        )
        yield CounterMetricFamily(
            "gplugd_exporter_poll_errors_total",
            "Total number of failed polls (timeouts, connection errors, invalid responses).",
            value=snap.errors,
        )
        if snap.duration is not None:
            yield GaugeMetricFamily(
                "gplugd_exporter_last_poll_duration_seconds",
                "How long the most recent poll of the device took, in seconds.",
                value=round(snap.duration, 6),
            )
        if snap.last_success is not None:
            yield GaugeMetricFamily(
                "gplugd_exporter_last_success_timestamp_seconds",
                "Unix timestamp of the most recent successful poll. Alert when this falls "
                "several intervals behind time().",
                value=snap.last_success,
            )
