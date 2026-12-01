# Changelog

What's new in each release of gplugd-exporter. The newest release comes first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- **Exporter**: `gplugd-exporter` polls a gPlugD over its Tasmota HTTP API and serves the readings as Prometheus metrics on `/metrics`. Set the port, the device's IP address and the refresh interval with `--port`, `--device-ip` and `--interval`, or `GPLUGD_EXPORTER_PORT`, `GPLUGD_DEVICE_IP` and `GPLUGD_EXPORTER_INTERVAL` (defaults: `9102`, `192.168.0.19`, `10` seconds).
- **Meter metrics**: power drawn from and fed into the grid, in total and per phase, in watts; voltage and current per phase; the energy registers for import and export, in total and per tariff, in kWh; and the meter's serial number. See [METRICS.md](METRICS.md).
- **Device metrics**: what the gPlugD reports about itself in `Status 0` to `Status 11`: firmware, memory and flash, Wi-Fi signal, reconnects and downtime, uptime and restarts, load, clock offset, sunrise and sunset, and its MQTT, logging and network settings.
- **Exporter health**: `gplugd_up` and poll counters, errors and durations. While the device can't be reached, its metrics are left out instead of repeating stale values.
- **Docker image** `oregonpillow/gplugd-exporter` for `linux/amd64` and `linux/arm64`, which runs as an unprivileged user (UID 10001) and has a health check, and a `docker-compose.yml`.

[Unreleased]: https://github.com/oregonpillow/gPlugD-exporter/commits/master
