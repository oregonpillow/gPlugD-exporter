import copy
import json
from pathlib import Path

import pytest
from prometheus_client import CollectorRegistry, generate_latest
from prometheus_client.parser import text_string_to_metric_families

from gplugd_exporter.metrics import METER_WARMUP_SECONDS, build_metrics

FIXTURE = Path(__file__).parent / "fixtures" / "status0.json"


@pytest.fixture
def payload() -> dict:
    return json.loads(FIXTURE.read_text())


def samples(payload: dict, polled_at: float | None = None) -> dict[tuple, float]:
    """Render through a real registry and parse back, keyed by (name, sorted labels)."""

    class _Static:
        def collect(self):
            return build_metrics(payload, polled_at=polled_at)

    registry = CollectorRegistry()
    registry.register(_Static())
    text = generate_latest(registry).decode()
    return {
        (s.name, tuple(sorted(s.labels.items()))): s.value
        for family in text_string_to_metric_families(text)
        for s in family.samples
    }


def test_meter_values(payload):
    s = samples(payload)
    z = payload["StatusSNS"]["z"]
    # Pi/Po are kW on the device, exported in W.
    assert s[("gplugd_meter_power_import_watts", ())] == pytest.approx(z["Pi"] * 1000)
    assert s[("gplugd_meter_power_export_watts", ())] == 0
    assert s[("gplugd_meter_phase_power_import_watts", (("phase", "L1"),))] == z["P1i"]
    assert s[("gplugd_meter_phase_power_import_watts", (("phase", "L3"),))] == z["P3i"]
    assert s[("gplugd_meter_phase_voltage_volts", (("phase", "L2"),))] == z["V2"]
    assert s[("gplugd_meter_phase_current_amperes", (("phase", "L1"),))] == z["I1"]
    assert s[("gplugd_meter_energy_import_kwh_total", ())] == z["Ei"]
    assert s[("gplugd_meter_energy_import_tariff_kwh_total", (("tariff", "2"),))] == z["Ei2"]
    assert s[("gplugd_meter_energy_export_tariff_kwh_total", (("tariff", "1"),))] == z["Eo1"]
    meter_info = (
        "gplugd_meter_info",
        (("meter_id", "1ESR0000042"), ("meter_id_hex", "3145535230303030303432")),
    )
    assert s[meter_info] == 1


def test_every_meter_field_is_mapped(payload):
    s = samples(payload)
    assert not [key for key in s if key[0] == "gplugd_sensor_value"]


def test_unknown_sensor_fields_use_fallback(payload):
    payload["StatusSNS"]["z"]["Xyz"] = 12.5
    payload["StatusSNS"]["ESP32"] = {"Temperature": 41.2}
    s = samples(payload)
    assert s[("gplugd_sensor_value", (("field", "Xyz"), ("sensor", "z")))] == 12.5
    assert s[("gplugd_sensor_value", (("field", "Temperature"), ("sensor", "ESP32")))] == 41.2


def test_meter_skipped_during_warmup(payload):
    payload["StatusSTS"]["UptimeSec"] = METER_WARMUP_SECONDS - 1
    s = samples(payload)
    assert not [key for key in s if key[0].startswith("gplugd_meter_")]
    assert s[("gplugd_uptime_seconds", ())] == METER_WARMUP_SECONDS - 1


def test_device_metrics(payload):
    s = samples(payload, polled_at=None)
    assert s[("gplugd_uptime_seconds", ())] == payload["StatusSTS"]["UptimeSec"]
    assert s[("gplugd_heap_free_bytes", ())] == payload["StatusSTS"]["Heap"] * 1024
    assert s[("gplugd_cpu_frequency_hertz", ())] == 80_000_000
    assert s[("gplugd_settings_text_used_bytes", ())] == 418
    assert s[("gplugd_wifi_signal_dbm", ())] == payload["StatusSTS"]["Wifi"]["Signal"]
    assert s[("gplugd_wifi_downtime_seconds_total", ())] == 10
    assert s[("gplugd_timezone_offset_seconds", ())] == 3600
    assert s[("gplugd_log_level", (("destination", "web"),))] == 2
    assert s[("gplugd_mqtt_retain", (("message", "power"),))] == 0
    assert s[("gplugd_led_mask", ())] == 0xFFFF
    # Ethernet is unused (0.0.0.0) on the gPlugD and therefore not listed.
    interfaces = {dict(k[1])["interface"] for k in s if k[0] == "gplugd_network_info"}
    assert interfaces == {"wifi"}
    # No polled_at -> no clock offset.
    assert ("gplugd_clock_offset_seconds", ()) not in s


def test_clock_offset(payload):
    from gplugd_exporter.parsers import parse_utc_timestamp

    device_time = parse_utc_timestamp(payload["StatusTIM"]["UTC"])
    s = samples(payload, polled_at=device_time + 0.5)
    assert s[("gplugd_clock_offset_seconds", ())] == pytest.approx(-0.5)


def test_missing_sections_are_tolerated(payload):
    for key in list(payload):
        partial = copy.deepcopy(payload)
        del partial[key]
        samples(partial)  # must not raise
    assert samples({}) == {}
