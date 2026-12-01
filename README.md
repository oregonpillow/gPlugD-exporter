# gplugd-exporter

A Prometheus exporter for the [gPlugD](https://gplug.ch), a Tasmota-based (ESP32-C3)
reader for the P1/DSMR customer port of a smart electricity meter.

It polls the device's HTTP API and exposes:

- **Smart meter readings**: total and per-phase import/export power, per-phase
  voltage and current, cumulative import/export energy (total and per tariff
  register), and the meter's serial number.
- **Device status** from every Tasmota status section (`Status 0`–`11`):
  firmware, memory, flash, Wi-Fi signal and reconnects, uptime, load, clock and
  configuration.

See [METRICS.md](METRICS.md) for every metric with its unit, source field and
OBIS code.

## Install

```sh
uv sync
```

## Usage

```sh
uv run gplugd-exporter --device-ip 192.168.0.19
```

Then scrape `http://localhost:9102/metrics`.

## Configuration

Each option can be set with a CLI flag or an environment variable. CLI flags
take precedence.

| CLI flag            | Env var                    | Default        | Purpose                                         |
| ------------------- | -------------------------- | -------------- | ----------------------------------------------- |
| `--port`, `-p`      | `GPLUGD_EXPORTER_PORT`     | `9102`         | Port to serve metrics on (`/metrics`)           |
| `--device-ip`, `-d` | `GPLUGD_DEVICE_IP`         | `192.168.0.19` | IP address (or hostname) of the gPlugD          |
| `--interval`, `-i`  | `GPLUGD_EXPORTER_INTERVAL` | `10`           | Refresh interval: how often the device is polled (seconds) |

The exporter polls the device in the background and serves the cached result,
so Prometheus can scrape as often as it likes without loading the device. Each
poll is one `Status 0` request (about 0.2 s and 3.6 kB), which returns every
status section at once.

## Docker

Images for `linux/amd64` and `linux/arm64` are published to Docker Hub as
[`oregonpillow/gplugd-exporter`](https://hub.docker.com/r/oregonpillow/gplugd-exporter):

| Tag              | Contents                              |
| ---------------- | ------------------------------------- |
| `latest`         | Latest release                        |
| `X.Y.Z`, `X.Y`   | A specific release                    |
| `edge`           | Latest commit on `master`             |

```sh
docker compose up -d
```

Set the device IP and other options in `docker-compose.yml`. To run an image
built from your checkout instead, build it under the same name before
`docker compose up -d`:

```sh
docker build -t oregonpillow/gplugd-exporter:latest .
```

The container needs to reach the gPlugD on your LAN, which works from the
default bridge network. The compose file publishes the metrics on port 9102 of
the Docker host, so Prometheus can scrape `<docker-host>:9102`:

```yaml
# prometheus.yml
scrape_configs:
  - job_name: gplugd
    static_configs:
      - targets: ["<docker-host>:9102"]
```

If Prometheus runs in Docker on the same host, you can attach it to the
`gplugd-exporter_default` network instead, scrape `gplugd-exporter:9102`, and
remove the `ports:` section.

## About the meter values

The field meanings come from the meter script on the device (web UI → Tools →
Edit script):

| Field                | Meaning                              | Device unit | Exported as                                        |
| -------------------- | ------------------------------------ | ----------- | -------------------------------------------------- |
| `Pi` / `Po`          | Total power import / export          | **kW**      | `gplugd_meter_power_{import,export}_watts` (W)     |
| `P1i`…`P3i`, `P1o`…`P3o` | Per-phase power import / export  | W           | `gplugd_meter_phase_power_{import,export}_watts`   |
| `V1`…`V3`            | Phase voltage                        | V           | `gplugd_meter_phase_voltage_volts`                 |
| `I1`…`I3`            | Phase current (whole amperes)        | A           | `gplugd_meter_phase_current_amperes`               |
| `Ei` / `Eo`          | Total energy register (OBIS x.8.0)   | kWh         | `gplugd_meter_energy_{import,export}_kwh_total`    |
| `Ei1`, `Ei2` / `Eo1`, `Eo2` | Tariff 1 / 2 registers (x.8.1, x.8.2) | kWh | `gplugd_meter_energy_{import,export}_tariff_kwh_total{tariff}` |
| `SMid`               | Meter serial number (hex ASCII)      |             | `gplugd_meter_info{meter_id}`                      |

Notes:

- `Pi`/`Po` are reported in kW (e.g. `0.454`), unlike the per-phase values in
  W. The exporter converts them so all power metrics are in watts.
- The tariff registers are kept as-is. Which one is high/low (day/night) depends
  on your grid operator. This meter only sends the tariff registers, so the
  total registers (`Ei`, `Eo`) stay 0 and all consumption currently lands in
  tariff 2.
- Current has a resolution of 1 A. Use the per-phase power for small loads.
- Meter values are withheld for the first 10 s after the gPlugD boots, while its
  registers still read 0 before the first P1 telegram.

## Example queries

```promql
# Net grid power (positive = drawing, negative = feeding in)
gplugd_meter_power_import_watts - gplugd_meter_power_export_watts

# Energy drawn from the grid in the last 24 h, all tariffs
sum(increase(gplugd_meter_energy_import_tariff_kwh_total[24h]))

# Load per phase
gplugd_meter_phase_power_import_watts

# Alert: device unreachable
gplugd_up == 0
```

## Development

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

`tests/fixtures/status0.json` is a real `Status 0` response from a gPlugD
running Tasmota 15.3.0, with network identifiers and the meter serial replaced
by placeholders.

## Releasing

GitHub Actions run the tests on every push and pull request
(`.github/workflows/tests.yml`). `.github/workflows/release.yml` runs the tests
again, then:

- every push to `master` publishes the Docker image `:edge`
- a version tag publishes `:X.Y.Z`, `:X.Y` and `:latest`, then creates a GitHub
  Release with the version's section of `CHANGELOG.md` as its notes

The version comes from the git tag (via hatch-vcs), so nothing else needs
bumping. It appears in the image label and in the `gplugd_exporter_info` metric.

First write the release notes: a section for the new version at the top of
[`CHANGELOG.md`](CHANGELOG.md). Note changes under `## [Unreleased]` as you make
them, if you like. In [OpenCode](https://opencode.ai/), `/release-notes v0.2.0`
turns that section into the version's: it checks it against the changes since
the last release, completes it (or writes it from the changes, if nothing was
noted), and starts a new, empty `[Unreleased]`. Read and correct the draft, then
commit it. `uv run scripts/release_notes.py v0.2.0` shows the notes as the
release will have them.

Then tag the commit that has the notes:

```sh
git checkout master && git pull
git tag v0.2.0
git push origin v0.2.0
```

The release stops before anything is published if `CHANGELOG.md` has no
section for the version.

**Choosing the version** ([semver](https://semver.org/)): bump `PATCH` for bug
fixes, `MINOR` for new metrics, labels or options, and `MAJOR` for breaking
changes such as renamed or removed metrics or labels, changed units, or renamed
options and environment variables. Use plain `vMAJOR.MINOR.PATCH` tags (no
`-rc1` style suffixes).

**If a release fails** before anything is published (e.g. tests fail), fix the
problem on `master`, then move the tag:

```sh
git tag -d v0.2.0 && git push origin :refs/tags/v0.2.0
git tag v0.2.0 && git push origin v0.2.0
```

The release workflow needs two secrets in the repository (Settings → Secrets
and variables → Actions), or in its `docker-hub` environment:

| Secret               | Value                                                        |
| -------------------- | ------------------------------------------------------------ |
| `DOCKERHUB_USERNAME` | Your Docker Hub user name                                    |
| `DOCKERHUB_TOKEN`    | A Docker Hub access token with read & write permission       |
