"""Command-line entrypoint: parse options, start the poller and the HTTP server."""

from __future__ import annotations

import logging
import signal
import threading

import typer
from prometheus_client import CollectorRegistry, start_http_server

from . import __version__
from .client import TasmotaClient
from .collector import GplugdCollector

DEFAULT_PORT = 9102
DEFAULT_DEVICE_IP = "192.168.0.19"
DEFAULT_INTERVAL = 10
REQUEST_TIMEOUT = 5.0

app = typer.Typer(
    add_completion=False,
    help="Prometheus exporter for the gPlugD (Tasmota) smart meter interface.",
)

logger = logging.getLogger("gplugd_exporter")


@app.command()
def main(
    port: int = typer.Option(
        DEFAULT_PORT,
        "--port",
        "-p",
        min=1,
        max=65535,
        envvar="GPLUGD_EXPORTER_PORT",
        help="Port to serve Prometheus metrics on (http://<host>:<port>/metrics).",
    ),
    device_ip: str = typer.Option(
        DEFAULT_DEVICE_IP,
        "--device-ip",
        "-d",
        envvar="GPLUGD_DEVICE_IP",
        help="IP address (or hostname) of the gPlugD device.",
    ),
    interval: int = typer.Option(
        DEFAULT_INTERVAL,
        "--interval",
        "-i",
        min=1,
        envvar="GPLUGD_EXPORTER_INTERVAL",
        help="Refresh interval in seconds: how often the device is polled.",
    ),
) -> None:
    """Poll a gPlugD and expose its meter readings and device status as Prometheus metrics."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    client = TasmotaClient(device_ip, timeout=min(REQUEST_TIMEOUT, float(interval)))
    collector = GplugdCollector(client, interval)
    registry = CollectorRegistry()
    registry.register(collector)

    logger.info("gplugd-exporter %s polling %s every %ss", __version__, client.base_url, interval)
    # Poll once up front so the first scrape already has data.
    if collector.poll():
        logger.info("device %s is reachable", client.base_url)

    start_http_server(port, registry=registry)
    logger.info("serving metrics on http://0.0.0.0:%d/metrics", port)
    collector.start()

    # SIGTERM (docker stop) and SIGINT (Ctrl-C) both stop promptly.
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    stop.wait()

    logger.info("shutting down")
    collector.stop()


if __name__ == "__main__":
    app()
