# Changelog

What's new in each release of gplugd-exporter. The newest release comes first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-01

First release: a Prometheus exporter for the gPlugD smart meter interface. It exports the meter's power, voltage, current and energy readings and the gPlugD's own status, and comes as the Docker image `oregonpillow/gplugd-exporter`.

### Added

- **Exporter**: `gplugd-exporter` polls a gPlugD over its Tasmota HTTP API and serves the readings as Prometheus metrics on `/metrics`. Set the port, the device's IP address and the refresh interval with `--port`, `--device-ip` and `--interval`, or `GPLUGD_EXPORTER_PORT`, `GPLUGD_DEVICE_IP` and `GPLUGD_EXPORTER_INTERVAL` (defaults: `9102`, `192.168.0.19`, `10` seconds). Run it from a checkout with `uv run gplugd-exporter` (Python 3.12 or newer).
- **Meter metrics**: power drawn from and fed into the grid, in total and per phase, in watts; voltage and current per phase; the energy registers for import and export, in total and per tariff, in kWh; and the meter's serial number. The device reports the total power in kW; it's converted to watts like the per-phase power. Other numeric values the device reports, e.g. a field added to the gPlugD's meter script, are exported as `gplugd_sensor_value`. See [METRICS.md](https://github.com/oregonpillow/gPlugD-exporter/blob/master/METRICS.md).
- **Device metrics**: what the gPlugD reports about itself in `Status 0` to `Status 11`: firmware, CPU, memory and flash, Wi-Fi signal, reconnects and downtime, uptime and restarts, load, clock offset, sunrise and sunset, and its network, MQTT, logging and time zone settings.
- **Exporter health**: `gplugd_up`, and how many polls were made, how many failed and how long the last one took. While the device can't be reached, its metrics are left out instead of repeating stale values. For the first 10 seconds after the gPlugD starts, before it has read the meter, the meter metrics are left out too, so its energy counters don't drop to 0.
- **Docker image** `oregonpillow/gplugd-exporter` for `linux/amd64` and `linux/arm64`, which runs as an unprivileged user (UID 10001) and has a health check, and a `docker-compose.yml` that publishes the metrics on port 9102.

[Unreleased]: https://github.com/oregonpillow/gPlugD-exporter/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/oregonpillow/gPlugD-exporter/releases/tag/v0.1.0
