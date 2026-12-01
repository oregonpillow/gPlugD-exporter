import json
from pathlib import Path

from prometheus_client import CollectorRegistry, generate_latest

from gplugd_exporter.client import DeviceError, base_url
from gplugd_exporter.collector import GplugdCollector

FIXTURE = Path(__file__).parent / "fixtures" / "status0.json"


class FakeClient:
    base_url = "http://192.0.2.1"

    def __init__(self) -> None:
        self.fail = False

    def status(self) -> dict:
        if self.fail:
            raise DeviceError("timed out")
        return json.loads(FIXTURE.read_text())


def scrape(collector: GplugdCollector) -> str:
    registry = CollectorRegistry()
    registry.register(collector)
    return generate_latest(registry).decode()


def test_up_and_device_metrics_after_successful_poll():
    collector = GplugdCollector(FakeClient(), interval=10)
    assert collector.poll()
    text = scrape(collector)
    assert "gplugd_up 1.0" in text
    assert "gplugd_exporter_polls_total 1.0" in text
    assert "gplugd_meter_power_import_watts" in text


def test_device_metrics_dropped_while_down():
    client = FakeClient()
    collector = GplugdCollector(client, interval=10)
    collector.poll()
    client.fail = True
    assert not collector.poll()
    text = scrape(collector)
    assert "gplugd_up 0.0" in text
    assert "gplugd_exporter_poll_errors_total 1.0" in text
    assert "gplugd_exporter_last_success_timestamp_seconds" in text
    assert "gplugd_meter_" not in text

    client.fail = False
    collector.poll()
    assert "gplugd_up 1.0" in scrape(collector)


def test_before_first_poll():
    text = scrape(GplugdCollector(FakeClient(), interval=10))
    assert "gplugd_up 0.0" in text
    assert "gplugd_exporter_last_success_timestamp_seconds" not in text


def test_base_url():
    assert base_url("192.168.0.19") == "http://192.168.0.19"
    assert base_url("http://192.168.0.19/") == "http://192.168.0.19"
    assert base_url(" gplugd.lan:8080 ") == "http://gplugd.lan:8080"
