"""Translate a Tasmota ``Status 0`` payload from the gPlugD into Prometheus metrics.

``build_metrics`` is a pure function: it takes the decoded JSON and returns
metric families, which keeps it easy to test against a captured payload.

Conventions:

* Power is exported in watts, energy in kWh, memory in bytes, durations in
  seconds and frequencies in hertz. Conversions are noted in each HELP text.
* Text fields (names, versions, addresses, config strings) go into ``*_info``
  metrics whose value is always 1 and whose information lives in the labels.
* A field missing from the payload simply produces no metric, so the exporter
  keeps working across Tasmota versions and gPlugD script changes.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from prometheus_client.core import (
    CounterMetricFamily,
    GaugeMetricFamily,
    InfoMetricFamily,
    Metric,
)

from . import parsers
from .parsers import KIB, MHZ

# The gPlugD script only publishes valid meter data once the first P1 telegram
# has been parsed; before that every register reads 0. The script itself waits
# >9 s after boot before publishing, so do the same. Without this, a reboot
# could export energy counters as 0 and make increase() report a huge jump.
METER_WARMUP_SECONDS = 10

_PHASES = ("L1", "L2", "L3")


class MetricSet:
    """Accumulates metric families, merging samples that share a metric name."""

    def __init__(self) -> None:
        self._families: dict[str, Metric] = {}

    def gauge(self, name: str, documentation: str, value: float | None, **labels: str) -> None:
        self._add(GaugeMetricFamily, name, documentation, value, labels)

    def counter(self, name: str, documentation: str, value: float | None, **labels: str) -> None:
        self._add(CounterMetricFamily, name, documentation, value, labels)

    def info(self, name: str, documentation: str, **labels: object) -> None:
        family = self._families.get(name)
        if family is None:
            family = InfoMetricFamily(name, documentation, labels=[])
            self._families[name] = family
        family.add_metric([], {key: _str(value) for key, value in labels.items()})

    def _add(
        self,
        cls: type[GaugeMetricFamily] | type[CounterMetricFamily],
        name: str,
        documentation: str,
        value: float | None,
        labels: Mapping[str, str],
    ) -> None:
        if value is None:
            return
        family = self._families.get(name)
        if family is None:
            family = cls(name, documentation, labels=list(labels))
            self._families[name] = family
        family.add_metric(list(labels.values()), value)

    def families(self) -> list[Metric]:
        return list(self._families.values())


def _str(value: object) -> str:
    return "" if value is None else str(value)


def _section(payload: Mapping[str, Any], key: str) -> dict[str, Any]:
    value = payload.get(key)
    return value if isinstance(value, dict) else {}


def _first(*values: object) -> object:
    """First value that is not ``None`` (for fields reported by two status sections)."""
    return next((v for v in values if v is not None), None)


def build_metrics(payload: Mapping[str, Any], polled_at: float | None = None) -> list[Metric]:
    """Build all device metrics from a ``Status 0`` payload.

    ``polled_at`` is the exporter's wall-clock time when the payload arrived; it
    is used to compute the device clock offset.
    """
    m = MetricSet()
    status = _section(payload, "Status")
    prm = _section(payload, "StatusPRM")
    fwr = _section(payload, "StatusFWR")
    log = _section(payload, "StatusLOG")
    mem = _section(payload, "StatusMEM")
    net = _section(payload, "StatusNET")
    mqt = _section(payload, "StatusMQT")
    tim = _section(payload, "StatusTIM")
    sns = _section(payload, "StatusSNS")
    sts = _section(payload, "StatusSTS")

    _collect_meter(m, sns, sts)
    _collect_status(m, status, prm)
    _collect_parameters(m, prm, sts)
    _collect_firmware(m, fwr)
    _collect_logging(m, log, prm, sts)
    _collect_memory(m, mem, sts)
    _collect_network(m, net)
    _collect_mqtt(m, mqt, sts)
    _collect_time(m, tim, polled_at)
    _collect_state(m, sts)
    return m.families()


# ---------------------------------------------------------------------------
# Status 10 (StatusSNS) - smart meter readings
# ---------------------------------------------------------------------------
#
# Field names, units and OBIS codes come from the meter script running on the
# gPlugD (web UI -> Tools -> Edit script, the ">M" section). OBIS code layout
# (IEC 62056-61): "1-0:C.D.E" where C is the quantity (1 = active power import
# A+, 2 = active power export A-, 21/41/61 = import on L1/L2/L3, 22/42/62 =
# export on L1/L2/L3, 31/51/71 = current L1/L2/L3, 32/52/72 = voltage
# L1/L2/L3), D is the measurement type (7 = instantaneous, 8 = cumulative
# register) and E is the tariff (0 = total, 1 = tariff 1, 2 = tariff 2).

_METER_HELP: dict[str, tuple[str, str]] = {
    "gplugd_meter_power_import_watts": (
        "gauge",
        "Total active power currently drawn from the grid (consumption, A+), summed over all "
        "three phases, in watts. OBIS 1-0:1.7.0, gPlugD field 'Pi' (reported by the meter in kW "
        "with 1 W resolution; converted to W).",
    ),
    "gplugd_meter_power_export_watts": (
        "gauge",
        "Total active power currently fed into the grid (e.g. from solar panels, A-), summed over "
        "all three phases, in watts. OBIS 1-0:2.7.0, gPlugD field 'Po' (reported by the meter in "
        "kW; converted to W).",
    ),
    "gplugd_meter_phase_power_import_watts": (
        "gauge",
        "Active power currently drawn from the grid on one phase, in watts (1 W resolution). "
        "OBIS 1-0:21.7.0 (L1), 1-0:41.7.0 (L2), 1-0:61.7.0 (L3); gPlugD fields 'P1i', 'P2i', "
        "'P3i' (the meter sends kW, the gPlugD script scales to W).",
    ),
    "gplugd_meter_phase_power_export_watts": (
        "gauge",
        "Active power currently fed into the grid on one phase, in watts (1 W resolution). "
        "OBIS 1-0:22.7.0 (L1), 1-0:42.7.0 (L2), 1-0:62.7.0 (L3); gPlugD fields 'P1o', 'P2o', "
        "'P3o'.",
    ),
    "gplugd_meter_phase_voltage_volts": (
        "gauge",
        "Instantaneous RMS voltage of one phase measured against neutral, in volts (0.1 V "
        "resolution). OBIS 1-0:32.7.0 (L1), 1-0:52.7.0 (L2), 1-0:72.7.0 (L3); gPlugD fields "
        "'V1', 'V2', 'V3'.",
    ),
    "gplugd_meter_phase_current_amperes": (
        "gauge",
        "Instantaneous RMS current on one phase, in amperes. The meter reports whole amperes "
        "only, so small loads read 0 or 1 A; use the phase power metrics for finer detail. "
        "OBIS 1-0:31.7.0 (L1), 1-0:51.7.0 (L2), 1-0:71.7.0 (L3); gPlugD fields 'I1', 'I2', 'I3'.",
    ),
    "gplugd_meter_energy_import_kwh_total": (
        "counter",
        "Cumulative active energy drawn from the grid (A+) over all tariffs, as stored in the "
        "meter's total register, in kWh. OBIS 1-0:1.8.0, gPlugD field 'Ei'. Stays 0 if the meter "
        "does not transmit a total register; then use the per-tariff registers.",
    ),
    "gplugd_meter_energy_import_tariff_kwh_total": (
        "counter",
        "Cumulative active energy drawn from the grid (A+) per tariff register, in kWh. Which "
        "tariff is high/low (day/night) depends on the grid operator. OBIS 1-0:1.8.1 (tariff 1), "
        "1-0:1.8.2 (tariff 2); gPlugD fields 'Ei1', 'Ei2'.",
    ),
    "gplugd_meter_energy_export_kwh_total": (
        "counter",
        "Cumulative active energy fed into the grid (A-) over all tariffs, as stored in the "
        "meter's total register, in kWh. OBIS 1-0:2.8.0, gPlugD field 'Eo'. Stays 0 if the meter "
        "does not transmit a total register.",
    ),
    "gplugd_meter_energy_export_tariff_kwh_total": (
        "counter",
        "Cumulative active energy fed into the grid (A-) per tariff register, in kWh. OBIS "
        "1-0:2.8.1 (tariff 1), 1-0:2.8.2 (tariff 2); gPlugD fields 'Eo1', 'Eo2'.",
    ),
}

# gPlugD field -> (metric name, labels, scale factor to the metric's unit).
_METER_FIELDS: dict[str, tuple[str, dict[str, str], float]] = {
    "Pi": ("gplugd_meter_power_import_watts", {}, 1000.0),  # kW -> W
    "Po": ("gplugd_meter_power_export_watts", {}, 1000.0),  # kW -> W
    **{
        f"P{n}i": ("gplugd_meter_phase_power_import_watts", {"phase": phase}, 1.0)
        for n, phase in enumerate(_PHASES, start=1)
    },
    **{
        f"P{n}o": ("gplugd_meter_phase_power_export_watts", {"phase": phase}, 1.0)
        for n, phase in enumerate(_PHASES, start=1)
    },
    **{
        f"V{n}": ("gplugd_meter_phase_voltage_volts", {"phase": phase}, 1.0)
        for n, phase in enumerate(_PHASES, start=1)
    },
    **{
        f"I{n}": ("gplugd_meter_phase_current_amperes", {"phase": phase}, 1.0)
        for n, phase in enumerate(_PHASES, start=1)
    },
    "Ei": ("gplugd_meter_energy_import_kwh_total", {}, 1.0),
    "Ei1": ("gplugd_meter_energy_import_tariff_kwh_total", {"tariff": "1"}, 1.0),
    "Ei2": ("gplugd_meter_energy_import_tariff_kwh_total", {"tariff": "2"}, 1.0),
    "Eo": ("gplugd_meter_energy_export_kwh_total", {}, 1.0),
    "Eo1": ("gplugd_meter_energy_export_tariff_kwh_total", {"tariff": "1"}, 1.0),
    "Eo2": ("gplugd_meter_energy_export_tariff_kwh_total", {"tariff": "2"}, 1.0),
}

_SENSOR_VALUE_HELP = (
    "Any other numeric value the device reports in StatusSNS that this exporter does not map "
    "to a dedicated metric (e.g. a field added to the gPlugD meter script, or the ESP32 chip "
    "temperature). Raw value in the unit configured on the device; 'sensor' is the JSON object "
    "name (the meter is 'z'), 'field' the key inside it."
)


def _collect_meter(m: MetricSet, sns: dict[str, Any], sts: dict[str, Any]) -> None:
    if not sns:
        return
    uptime = _first(parsers.number(sts.get("UptimeSec")), parsers.parse_duration(sts.get("Uptime")))
    if uptime is not None and uptime < METER_WARMUP_SECONDS:
        return

    seen: set[str] = set()
    for sensor, fields in sns.items():
        if sensor == "Time":
            continue
        if not isinstance(fields, dict):
            m.gauge(
                "gplugd_sensor_value",
                _SENSOR_VALUE_HELP,
                parsers.number(fields),
                sensor="",
                field=sensor,
            )
            continue
        for field, raw in fields.items():
            if field == "SMid" and "SMid" not in seen:
                seen.add(field)
                m.info(
                    "gplugd_meter",
                    "Identity of the smart meter connected to the gPlugD (value always 1). "
                    "meter_id is the meter's equipment identifier/serial number from OBIS "
                    "0-0:96.1.1, decoded from the hex-encoded ASCII the meter sends; meter_id_hex "
                    "is the raw value (gPlugD field 'SMid').",
                    meter_id=parsers.decode_hex_ascii(raw) or "",
                    meter_id_hex=raw,
                )
            elif field in _METER_FIELDS and field not in seen:
                seen.add(field)
                name, labels, factor = _METER_FIELDS[field]
                kind, documentation = _METER_HELP[name]
                add = m.counter if kind == "counter" else m.gauge
                add(name, documentation, parsers.scaled(raw, factor), **labels)
            else:
                m.gauge(
                    "gplugd_sensor_value",
                    _SENSOR_VALUE_HELP,
                    parsers.number(raw),
                    sensor=sensor,
                    field=field,
                )


# ---------------------------------------------------------------------------
# Status 0 ("Status") - device identity and relay/LED/switch configuration
# ---------------------------------------------------------------------------

_RETAIN_FLAGS = {
    "ButtonRetain": "button",
    "SwitchRetain": "switch",
    "SensorRetain": "sensor",
    "PowerRetain": "power",
    "InfoRetain": "info",
    "StateRetain": "state",
    "StatusRetain": "status",
}


def _collect_status(m: MetricSet, s: dict[str, Any], prm: dict[str, Any]) -> None:
    if not s:
        return
    friendly = s.get("FriendlyName")
    m.info(
        "gplugd_device",
        "Identity of the Tasmota firmware running on the gPlugD (value always 1). device_name and "
        "friendly_name are the names shown in the web UI; topic, group_topic, button_topic and "
        "switch_topic are the MQTT topics; module is the Tasmota module number (0 = user "
        "template).",
        device_name=s.get("DeviceName"),
        friendly_name=",".join(map(str, friendly)) if isinstance(friendly, list) else friendly,
        topic=s.get("Topic"),
        group_topic=prm.get("GroupTopic"),
        button_topic=s.get("ButtonTopic"),
        switch_topic=s.get("SwitchTopic"),
        module=s.get("Module"),
    )
    m.gauge(
        "gplugd_power_state",
        "State of the device's relay outputs as a bitmask (bit 0 = POWER1, bit 1 = POWER2, ...). "
        "The gPlugD has no relay, so this is normally 0. Field 'Power'.",
        parsers.parse_int(s.get("Power"), 2),
    )
    m.gauge(
        "gplugd_power_lock",
        "Bitmask of relay outputs locked against state changes (PowerLock command). Field "
        "'PowerLock'.",
        parsers.parse_int(s.get("PowerLock"), 2),
    )
    m.gauge(
        "gplugd_power_on_state",
        "Relay state applied after power-up (PowerOnState): 0 = off, 1 = on, 2 = toggle, "
        "3 = restore last saved state (default), 4 = on and locked, 5 = on after PulseTime "
        "(inverted PulseTime).",
        parsers.number(s.get("PowerOnState")),
    )
    m.gauge(
        "gplugd_led_state",
        "Status LED mode (LedState): 0 = LED disabled, 1 = show power state, 2-7 = blink on MQTT "
        "subscriptions/publications (optionally combined with power state), 8 = LED on when "
        "Wi-Fi and MQTT are connected.",
        parsers.number(s.get("LedState")),
    )
    m.gauge(
        "gplugd_led_mask",
        "Bitmask of relays whose state is shown on the power LED (LedMask, reported as hex).",
        parsers.parse_int(s.get("LedMask"), 16),
    )
    m.gauge(
        "gplugd_save_data",
        "How often changed settings are written to flash (SaveData): 0 = never, 1 = every "
        "second (default), 2-3600 = every N seconds.",
        parsers.number(s.get("SaveData")),
    )
    m.gauge(
        "gplugd_save_state",
        "1 if the relay power state is saved to flash and restored after a restart (SetOption0).",
        parsers.number(s.get("SaveState")),
    )
    switch_modes = s.get("SwitchMode")
    if isinstance(switch_modes, list):
        for index, mode in enumerate(switch_modes, start=1):
            m.gauge(
                "gplugd_switch_mode",
                "Configured SwitchMode of each switch input (0 = toggle, the default; see the "
                "Tasmota SwitchMode docs for 1-16). The gPlugD has no physical switch inputs.",
                parsers.number(mode),
                switch=str(index),
            )
    for field, message in _RETAIN_FLAGS.items():
        m.gauge(
            "gplugd_mqtt_retain",
            "1 if MQTT messages of this type are published with the retain flag "
            "(ButtonRetain, SwitchRetain, SensorRetain, PowerRetain, InfoRetain, StateRetain, "
            "StatusRetain).",
            parsers.number(s.get(field)),
            message=message,
        )


# ---------------------------------------------------------------------------
# Status 1 (StatusPRM) - device parameters
# ---------------------------------------------------------------------------


def _collect_parameters(m: MetricSet, prm: dict[str, Any], sts: dict[str, Any]) -> None:
    if not prm:
        return
    m.info(
        "gplugd_restart",
        "Why and when the device last (re)started (value always 1). reason is the ESP reset "
        "reason (e.g. 'Vbat power on reset' after a power loss, 'Software reset CPU' after a "
        "restart command or upgrade); boot_count_reset_time is when gplugd_boot_count_total was "
        "last reset, in device local time.",
        reason=prm.get("RestartReason"),
        boot_count_reset_time=prm.get("BCResetTime"),
    )
    m.gauge(
        "gplugd_start_time_seconds",
        "Unix timestamp at which the device last booted (StartupUTC). Absent until the device "
        "clock is synchronised via NTP.",
        parsers.parse_utc_timestamp(prm.get("StartupUTC")),
    )
    m.gauge(
        "gplugd_serial_baud_rate",
        "Baud rate (bit/s) of Tasmota's hardware serial console (Baudrate). The P1 smart meter "
        "port is configured separately in the gPlugD meter script.",
        parsers.number(prm.get("Baudrate")),
    )
    m.gauge(
        "gplugd_sleep_configured_seconds",
        "Configured main-loop sleep time (Sleep setting) in seconds; reported in milliseconds. "
        "Higher values save power at the cost of responsiveness. See gplugd_sleep_seconds for "
        "the value currently in effect.",
        parsers.scaled(prm.get("Sleep"), 0.001),
    )
    m.gauge(
        "gplugd_config_holder",
        "Settings structure identifier (CfgHolder). A change means the device's flash settings "
        "were reset to firmware defaults.",
        parsers.number(prm.get("CfgHolder")),
    )
    m.counter(
        "gplugd_boot_count_total",
        "Number of times the device has booted since the boot counter was last reset (BootCount).",
        parsers.number(prm.get("BootCount")),
    )
    m.counter(
        "gplugd_settings_save_count_total",
        "Number of times the settings have been written to flash (SaveCount). Useful to keep an "
        "eye on flash wear.",
        parsers.number(prm.get("SaveCount")),
    )


# ---------------------------------------------------------------------------
# Status 2 (StatusFWR) - firmware
# ---------------------------------------------------------------------------


def _collect_firmware(m: MetricSet, fwr: dict[str, Any]) -> None:
    if not fwr:
        return
    m.info(
        "gplugd_firmware",
        "Firmware running on the gPlugD (value always 1): Tasmota version and build, Arduino "
        "core and ESP-IDF SDK versions, and the ESP chip model/revision.",
        version=fwr.get("Version"),
        build_date_time=fwr.get("BuildDateTime"),
        core=fwr.get("Core"),
        sdk=fwr.get("SDK"),
        hardware=fwr.get("Hardware"),
    )
    m.gauge(
        "gplugd_cpu_frequency_hertz",
        "Current CPU clock frequency in hertz (CpuFrequency, reported in MHz). The gPlugD script "
        "lowers it from 160 to 80 MHz to save power.",
        parsers.scaled(fwr.get("CpuFrequency"), MHZ),
    )
    ratio = parsers.parse_ratio(fwr.get("CR"))
    if ratio is not None:
        m.gauge(
            "gplugd_settings_text_used_bytes",
            "Bytes used in Tasmota's settings text pool, which stores strings such as hostname, "
            "Wi-Fi SSIDs, MQTT topics and URLs (first part of the 'CR' field).",
            ratio[0],
        )
        m.gauge(
            "gplugd_settings_text_size_bytes",
            "Total size in bytes of Tasmota's settings text pool (second part of the 'CR' field).",
            ratio[1],
        )


# ---------------------------------------------------------------------------
# Status 3 (StatusLOG) - logging and telemetry configuration
# ---------------------------------------------------------------------------

_LOG_DESTINATIONS = {
    "SerialLog": "serial",
    "WebLog": "web",
    "MqttLog": "mqtt",
    "FileLog": "file",
    "SysLog": "syslog",
}

# StatusLOG "SetOption" array: which SetOption numbers each entry encodes.
_SETOPTION_GROUPS = (
    "setoption_0_31",
    "setoption_32_49",
    "setoption_50_81",
    "setoption_82_113",
    "setoption_114_145",
    "setoption_146_177",
)


def _collect_logging(
    m: MetricSet, log: dict[str, Any], prm: dict[str, Any], sts: dict[str, Any]
) -> None:
    if not log:
        return
    for field, destination in _LOG_DESTINATIONS.items():
        m.gauge(
            "gplugd_log_level",
            "Configured log level per destination: 0 = none, 1 = error, 2 = info, 3 = debug, "
            "4 = debug-more (SerialLog, WebLog, MqttLog, FileLog, SysLog).",
            parsers.number(log.get(field)),
            destination=destination,
        )
    m.info(
        "gplugd_syslog",
        "Remote syslog target (LogHost, LogPort); value always 1. An empty host means remote "
        "syslog is not configured.",
        host=log.get("LogHost"),
        port=log.get("LogPort"),
    )
    ssids = log.get("SSId")
    if isinstance(ssids, list):
        for slot, ssid in enumerate(ssids, start=1):
            if ssid:
                m.info(
                    "gplugd_wifi_configured_ssid",
                    "Wi-Fi networks configured on the device (SSId1/SSId2); value always 1. The "
                    "device falls back to the other slot if the active one is unavailable.",
                    slot=slot,
                    ssid=ssid,
                )
    m.gauge(
        "gplugd_telemetry_period_seconds",
        "Interval in seconds at which the device publishes telemetry (tele/STATE and "
        "tele/SENSOR) over MQTT (TelePeriod).",
        parsers.number(log.get("TelePeriod")),
    )
    setoptions = log.get("SetOption")
    setoptions = setoptions if isinstance(setoptions, list) else []
    m.info(
        "gplugd_config",
        "Miscellaneous device configuration (value always 1). serial_config is the console "
        "serial framing; sleep_mode is 'Dynamic' or 'Normal' (SetOption60); resolution and the "
        "setoption_* labels are the raw hex bitmasks of Tasmota's SetOption flags as reported "
        "by Status 3, useful to detect configuration changes.",
        serial_config=prm.get("SerialConfig"),
        sleep_mode=sts.get("SleepMode"),
        resolution=log.get("Resolution"),
        **{
            label: setoptions[i] if i < len(setoptions) else ""
            for i, label in enumerate(_SETOPTION_GROUPS)
        },
    )


# ---------------------------------------------------------------------------
# Status 4 (StatusMEM) - memory and flash
# ---------------------------------------------------------------------------


def _collect_memory(m: MetricSet, mem: dict[str, Any], sts: dict[str, Any]) -> None:
    # Heap is reported by both Status 4 and Status 11 (same source).
    m.gauge(
        "gplugd_heap_free_bytes",
        "Free heap memory (RAM) in bytes (Heap, reported in KiB). A steady decline points to a "
        "memory leak; very low values lead to crashes.",
        parsers.scaled(_first(sts.get("Heap"), mem.get("Heap")), KIB),
    )
    if not mem:
        return
    m.gauge(
        "gplugd_program_size_bytes",
        "Size of the running firmware image in bytes (ProgramSize, reported in KiB).",
        parsers.scaled(mem.get("ProgramSize"), KIB),
    )
    m.gauge(
        "gplugd_program_free_bytes",
        "Free flash space available for the next firmware image (OTA upgrade) in bytes (Free, "
        "reported in KiB).",
        parsers.scaled(mem.get("Free"), KIB),
    )
    m.gauge(
        "gplugd_stack_low_water_mark_bytes",
        "Lowest amount of free stack ever observed for Tasmota's main task (stack high-water "
        "mark) in bytes, 1 KiB resolution (StackLowMark). Values near 0 risk a stack overflow.",
        parsers.scaled(mem.get("StackLowMark"), KIB),
    )
    m.gauge(
        "gplugd_psram_size_bytes",
        "Total external PSRAM in bytes (PsrMax, reported in KiB). 0 on chips without PSRAM such "
        "as the gPlugD's ESP32-C3.",
        parsers.scaled(mem.get("PsrMax"), KIB),
    )
    m.gauge(
        "gplugd_psram_free_bytes",
        "Free external PSRAM in bytes (PsrFree, reported in KiB).",
        parsers.scaled(mem.get("PsrFree"), KIB),
    )
    m.gauge(
        "gplugd_flash_program_size_bytes",
        "Flash size the firmware image was built for, from the image header, in bytes "
        "(ProgramFlashSize, reported in KiB).",
        parsers.scaled(mem.get("ProgramFlashSize"), KIB),
    )
    m.gauge(
        "gplugd_flash_size_bytes",
        "Size of the flash chip in bytes (FlashSize, reported in KiB).",
        parsers.scaled(mem.get("FlashSize"), KIB),
    )
    m.gauge(
        "gplugd_flash_frequency_hertz",
        "Flash chip SPI clock frequency in hertz (FlashFrequency, reported in MHz).",
        parsers.scaled(mem.get("FlashFrequency"), MHZ),
    )
    m.info(
        "gplugd_flash",
        "Flash chip details (value always 1): JEDEC chip id (hex) and SPI access mode (e.g. DIO, "
        "QIO).",
        chip_id=mem.get("FlashChipId"),
        mode=mem.get("FlashMode"),
    )
    features = mem.get("Features")
    m.info(
        "gplugd_firmware_features",
        "Features compiled into the firmware (value always 1). features is Tasmota's list of "
        "feature bitmasks (hex); drivers, sensors and i2c_drivers list the compiled-in driver "
        "numbers ('!' = compiled in but disabled).",
        features=",".join(map(str, features)) if isinstance(features, list) else features,
        drivers=mem.get("Drivers"),
        sensors=mem.get("Sensors"),
        i2c_drivers=mem.get("I2CDriver"),
    )


# ---------------------------------------------------------------------------
# Status 5 (StatusNET) - network
# ---------------------------------------------------------------------------


def _network_info(m: MetricSet, interface: str, net: dict[str, Any]) -> None:
    m.info(
        "gplugd_network",
        "Network configuration per interface (value always 1): hostname, IPv4 address, gateway, "
        "subnet mask, DNS servers, MAC address and IPv6 global/link-local addresses. The "
        "ethernet interface is only listed when it has an IP address.",
        interface=interface,
        hostname=net.get("Hostname"),
        ip_address=net.get("IPAddress"),
        gateway=net.get("Gateway"),
        subnet_mask=net.get("Subnetmask"),
        dns_server_1=net.get("DNSServer1"),
        dns_server_2=net.get("DNSServer2"),
        mac=net.get("Mac"),
        ipv6_global=net.get("IP6Global"),
        ipv6_local=net.get("IP6Local"),
    )


def _collect_network(m: MetricSet, net: dict[str, Any]) -> None:
    if not net:
        return
    _network_info(m, "wifi", net)
    ethernet = net.get("Ethernet")
    if isinstance(ethernet, dict) and ethernet.get("IPAddress") not in (None, "", "0.0.0.0"):
        _network_info(m, "ethernet", ethernet)
    m.gauge(
        "gplugd_webserver_mode",
        "Web UI mode (Webserver): 0 = disabled, 1 = user (limited menu), 2 = admin (full access).",
        parsers.number(net.get("Webserver")),
    )
    m.gauge(
        "gplugd_http_api_enabled",
        "1 if the HTTP command API (/cm?cmnd=...) accepts requests without a referer check "
        "(SetOption128). This exporter relies on it.",
        parsers.number(net.get("HTTP_API")),
    )
    m.gauge(
        "gplugd_wifi_config_mode",
        "What the device does when it cannot connect to Wi-Fi (WifiConfig): 0 = reboot, 2 = start "
        "the WiFiManager access point, 4 = retry the other AP without rebooting, 5 = wait for the "
        "AP without rebooting, 7 = WiFiManager restricted to reset only.",
        parsers.number(net.get("WifiConfig")),
    )
    m.gauge(
        "gplugd_wifi_tx_power_dbm",
        "Current Wi-Fi transmit power in dBm (WifiPower). The gPlugD script enables dynamic "
        "transmit power, so this follows signal conditions.",
        parsers.number(net.get("WifiPower")),
    )


# ---------------------------------------------------------------------------
# Status 6 (StatusMQT) - MQTT (only present when MQTT is enabled)
# ---------------------------------------------------------------------------


def _collect_mqtt(m: MetricSet, mqt: dict[str, Any], sts: dict[str, Any]) -> None:
    # MqttCount is reported by both Status 6 and Status 11 (same source).
    m.counter(
        "gplugd_mqtt_connections_total",
        "Number of successful connections to the MQTT broker since boot (MqttCount). Increases "
        "on every reconnect; stays 0 when no broker is configured.",
        parsers.number(_first(sts.get("MqttCount"), mqt.get("MqttCount"))),
    )
    if not mqt:
        return
    m.info(
        "gplugd_mqtt",
        "MQTT broker configuration (value always 1): broker host and port, client id, client id "
        "template (client_mask) and user name. An empty host means MQTT is not configured.",
        host=mqt.get("MqttHost"),
        port=mqt.get("MqttPort"),
        client=mqt.get("MqttClient"),
        client_mask=mqt.get("MqttClientMask"),
        user=mqt.get("MqttUser"),
    )
    m.gauge(
        "gplugd_mqtt_tls_enabled",
        "1 if the MQTT connection uses TLS (MqttTLS).",
        parsers.number(mqt.get("MqttTLS")),
    )
    m.gauge(
        "gplugd_mqtt_max_packet_size_bytes",
        "Largest MQTT message the firmware can send or receive, in bytes (MAX_PACKET_SIZE).",
        parsers.number(mqt.get("MAX_PACKET_SIZE")),
    )
    m.gauge(
        "gplugd_mqtt_keepalive_seconds",
        "MQTT keep-alive interval in seconds (MqttKeepAlive).",
        parsers.number(mqt.get("KEEPALIVE")),
    )
    m.gauge(
        "gplugd_mqtt_socket_timeout_seconds",
        "MQTT socket timeout in seconds (MqttTimeout).",
        parsers.number(mqt.get("SOCKET_TIMEOUT")),
    )


# ---------------------------------------------------------------------------
# Status 7 (StatusTIM) - time
# ---------------------------------------------------------------------------


def _collect_time(m: MetricSet, tim: dict[str, Any], polled_at: float | None) -> None:
    if not tim:
        return
    utc = parsers.parse_datetime(tim.get("UTC"))
    if utc is not None and polled_at is not None:
        m.gauge(
            "gplugd_clock_offset_seconds",
            "Device clock (UTC) minus the exporter host's clock at the time of the poll, in "
            "seconds. Tasmota reports whole seconds, so values within about +/-1 s mean the "
            "clock is in sync; a huge negative value means the device has no NTP time yet.",
            round(utc.timestamp() - polled_at, 3),
        )
    offset = parsers.utc_offset_seconds(tim.get("UTC"), tim.get("Local"))
    m.gauge(
        "gplugd_timezone_offset_seconds",
        "Current offset of the device's local time from UTC in seconds, including daylight "
        "saving time (Local minus UTC).",
        offset,
    )
    m.info(
        "gplugd_time",
        "Time zone configuration (value always 1). timezone is the Timezone setting (99 = use "
        "the TimeStd/TimeDst rules); dst_start and dst_end are this year's daylight saving "
        "transitions in device local time (StartDST, EndDST).",
        timezone=tim.get("Timezone"),
        dst_start=tim.get("StartDST"),
        dst_end=tim.get("EndDST"),
    )
    m.gauge(
        "gplugd_sunrise_timestamp_seconds",
        "Today's sunrise as a Unix timestamp, computed by the device from its configured "
        "Latitude/Longitude (Sunrise, reported as local HH:MM).",
        parsers.local_hhmm_to_timestamp(tim.get("Sunrise"), tim.get("Local"), offset),
    )
    m.gauge(
        "gplugd_sunset_timestamp_seconds",
        "Today's sunset as a Unix timestamp, computed by the device from its configured "
        "Latitude/Longitude (Sunset, reported as local HH:MM).",
        parsers.local_hhmm_to_timestamp(tim.get("Sunset"), tim.get("Local"), offset),
    )


# ---------------------------------------------------------------------------
# Status 11 (StatusSTS) - runtime state and Wi-Fi link
# ---------------------------------------------------------------------------


def _collect_state(m: MetricSet, sts: dict[str, Any]) -> None:
    if not sts:
        return
    m.gauge(
        "gplugd_uptime_seconds",
        "Time since the device last booted, in seconds (UptimeSec).",
        _first(parsers.number(sts.get("UptimeSec")), parsers.parse_duration(sts.get("Uptime"))),
    )
    m.gauge(
        "gplugd_sleep_seconds",
        "Main-loop sleep time currently in effect, in seconds (Sleep in Status 11, reported in "
        "milliseconds). With dynamic sleep this is the target loop duration.",
        parsers.scaled(sts.get("Sleep"), 0.001),
    )
    m.gauge(
        "gplugd_load_average_percent",
        "Smoothed main-loop load (LoadAvg): the share of each loop cycle spent doing work "
        "rather than sleeping, in percent. Values near or above 100 mean the device is busy "
        "and cannot keep its configured sleep time.",
        parsers.number(sts.get("LoadAvg")),
    )
    berry = sts.get("Berry")
    if isinstance(berry, dict):
        m.gauge(
            "gplugd_berry_heap_used_bytes",
            "Memory used by the Berry scripting VM after garbage collection, in bytes "
            "(Berry.HeapUsed, reported in KiB).",
            parsers.scaled(berry.get("HeapUsed"), KIB),
        )
        m.gauge(
            "gplugd_berry_objects",
            "Number of live objects in the Berry scripting VM after garbage collection "
            "(Berry.Objects).",
            parsers.number(berry.get("Objects")),
        )

    wifi = sts.get("Wifi")
    if not isinstance(wifi, dict):
        return
    m.info(
        "gplugd_wifi",
        "Current Wi-Fi connection (value always 1): ssid, bssid (MAC of the access point), PHY "
        "mode (e.g. HT20 = 802.11n with 20 MHz channel) and ap (which configured network slot, "
        "1 or 2, is in use).",
        ssid=wifi.get("SSId"),
        bssid=wifi.get("BSSId"),
        mode=wifi.get("Mode"),
        ap=wifi.get("AP"),
    )
    m.gauge(
        "gplugd_wifi_channel",
        "Wi-Fi channel in use (Channel).",
        parsers.number(wifi.get("Channel")),
    )
    m.gauge(
        "gplugd_wifi_signal_dbm",
        "Received Wi-Fi signal strength (RSSI) in dBm (Signal). Above -67 dBm is good, below "
        "-80 dBm is unreliable.",
        parsers.number(wifi.get("Signal")),
    )
    m.gauge(
        "gplugd_wifi_signal_quality_percent",
        "Wi-Fi signal quality in percent as computed by Tasmota from the RSSI: "
        "2 * (dBm + 100), clamped to 0-100 (RSSI field).",
        parsers.number(wifi.get("RSSI")),
    )
    m.counter(
        "gplugd_wifi_connections_total",
        "Number of times the device connected to Wi-Fi since boot (LinkCount). 1 means no "
        "reconnects.",
        parsers.number(wifi.get("LinkCount")),
    )
    m.counter(
        "gplugd_wifi_downtime_seconds_total",
        "Total time Wi-Fi was disconnected since boot, in seconds, including the initial "
        "connection after boot (Downtime).",
        parsers.parse_duration(wifi.get("Downtime")),
    )
