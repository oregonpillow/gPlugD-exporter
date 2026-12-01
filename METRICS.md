# Metrics Reference

All metrics are prefixed with `gplugd_`. The exporter polls the device's
`Status 0` command (`http://<device>/cm?cmnd=Status%200`), which returns every
status section in one request, and serves the result from cache on each
Prometheus scrape.

- Units follow Prometheus conventions: power in **watts**, memory in **bytes**,
  durations in **seconds**, frequencies in **hertz**. Energy stays in **kWh**,
  the unit the meter uses. Every conversion is listed below.
- Text values (names, versions, addresses, config strings) are exposed as
  `*_info` metrics: the value is always `1` and the information lives in the
  labels.
- While the device is unreachable (`gplugd_up == 0`), every device metric is
  omitted, so graphs show a gap instead of a stale flat line.

## Exporter health

| Metric                                           | Type    | Labels              | Unit    | Description                                                                         |
| ------------------------------------------------ | ------- | ------------------- | ------- | ----------------------------------------------------------------------------------- |
| `gplugd_up`                                      | Gauge   |                     | bool    | `1` if the last poll succeeded, `0` if it failed.                                   |
| `gplugd_exporter_info`                           | Gauge   | `version`, `device` | 1       | Exporter version and the device URL it polls.                                       |
| `gplugd_exporter_interval_seconds`               | Gauge   |                     | seconds | Configured refresh interval.                                                        |
| `gplugd_exporter_polls_total`                    | Counter |                     | count   | Polls made to the device.                                                           |
| `gplugd_exporter_poll_errors_total`              | Counter |                     | count   | Failed polls (timeouts, connection errors, invalid responses).                      |
| `gplugd_exporter_last_poll_duration_seconds`     | Gauge   |                     | seconds | Duration of the most recent poll (about 0.2 s for a gPlugD).                         |
| `gplugd_exporter_last_success_timestamp_seconds` | Gauge   |                     | seconds | Unix time of the most recent successful poll.                                       |

## Smart meter: Status 10 (StatusSNS)

Field names, units and OBIS codes come from the meter script on the gPlugD
(web UI → Tools → Edit script, `>M` section). OBIS code layout `1-0:C.D.E`:
`C` = quantity (1 = import A+, 2 = export A-, 21/41/61 = import L1/L2/L3,
22/42/62 = export L1/L2/L3, 31/51/71 = current, 32/52/72 = voltage),
`D` = 7 for instantaneous values and 8 for cumulative registers,
`E` = tariff (0 = total, 1 = tariff 1, 2 = tariff 2).

| Metric                                        | Type    | Labels   | Unit | gPlugD field     | OBIS                          | Description                                                                                                                    |
| --------------------------------------------- | ------- | -------- | ---- | ---------------- | ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| `gplugd_meter_info`                           | Gauge   | `meter_id`, `meter_id_hex` | 1 | `SMid`  | 0-0:96.1.1                    | Meter equipment identifier (serial number). The meter sends it as hex-encoded ASCII (`3145535230…` = `1ESR0000042`); both forms are given. |
| `gplugd_meter_power_import_watts`             | Gauge   |          | W    | `Pi`             | 1-0:1.7.0                     | Total power drawn from the grid, summed over all phases. **Reported in kW by the device**, converted to W.                     |
| `gplugd_meter_power_export_watts`             | Gauge   |          | W    | `Po`             | 1-0:2.7.0                     | Total power fed into the grid (e.g. solar). Reported in kW, converted to W.                                                    |
| `gplugd_meter_phase_power_import_watts`       | Gauge   | `phase`  | W    | `P1i` `P2i` `P3i` | 21.7.0 / 41.7.0 / 61.7.0     | Power drawn per phase (`L1`, `L2`, `L3`), 1 W resolution.                                                                      |
| `gplugd_meter_phase_power_export_watts`       | Gauge   | `phase`  | W    | `P1o` `P2o` `P3o` | 22.7.0 / 42.7.0 / 62.7.0     | Power fed into the grid per phase.                                                                                             |
| `gplugd_meter_phase_voltage_volts`            | Gauge   | `phase`  | V    | `V1` `V2` `V3`   | 32.7.0 / 52.7.0 / 72.7.0      | RMS voltage per phase against neutral, 0.1 V resolution.                                                                        |
| `gplugd_meter_phase_current_amperes`          | Gauge   | `phase`  | A    | `I1` `I2` `I3`   | 31.7.0 / 51.7.0 / 71.7.0      | RMS current per phase. **Whole amperes only**, so small loads read 0 or 1 A; use phase power for detail.                        |
| `gplugd_meter_energy_import_kwh_total`        | Counter |          | kWh  | `Ei`             | 1-0:1.8.0                     | Total energy drawn from the grid (all tariffs). Stays 0 if the meter does not send a total register (as on this meter).         |
| `gplugd_meter_energy_import_tariff_kwh_total` | Counter | `tariff` | kWh  | `Ei1` `Ei2`      | 1-0:1.8.1 / 1-0:1.8.2         | Energy drawn from the grid per tariff register (`1`, `2`). Which tariff is high/low (day/night) depends on your grid operator. |
| `gplugd_meter_energy_export_kwh_total`        | Counter |          | kWh  | `Eo`             | 1-0:2.8.0                     | Total energy fed into the grid (all tariffs).                                                                                  |
| `gplugd_meter_energy_export_tariff_kwh_total` | Counter | `tariff` | kWh  | `Eo1` `Eo2`      | 1-0:2.8.1 / 1-0:2.8.2         | Energy fed into the grid per tariff register.                                                                                  |
| `gplugd_sensor_value`                         | Gauge   | `sensor`, `field` | raw | any other   |                               | Catch-all for numeric StatusSNS values without a dedicated metric (e.g. a field you add to the meter script, ESP32 chip temperature). |

The meter metrics are skipped for the first 10 seconds after the gPlugD boots:
until the first P1 telegram arrives, all registers read 0, and exporting that
would make `increase()` report the full meter reading as a single jump.

## Device: Status 0 (Status)

| Metric                  | Type  | Labels                                                                                       | Unit    | Field          | Description                                                                                         |
| ----------------------- | ----- | -------------------------------------------------------------------------------------------- | ------- | -------------- | --------------------------------------------------------------------------------------------------- |
| `gplugd_device_info`    | Gauge | `device_name`, `friendly_name`, `topic`, `group_topic`, `button_topic`, `switch_topic`, `module` | 1   | various        | Device identity and MQTT topics. `module` 0 = user template.                                         |
| `gplugd_power_state`    | Gauge |                                                                                              | bitmask | `Power`        | Relay states (bit 0 = POWER1). The gPlugD has no relay, so this is 0.                                |
| `gplugd_power_lock`     | Gauge |                                                                                              | bitmask | `PowerLock`    | Relays locked against changes.                                                                       |
| `gplugd_power_on_state` | Gauge |                                                                                              | enum    | `PowerOnState` | 0 off, 1 on, 2 toggle, 3 last saved state, 4 on and locked, 5 on after PulseTime.                     |
| `gplugd_led_state`      | Gauge |                                                                                              | enum    | `LedState`     | 0 LED disabled, 1 power state, 2-7 MQTT activity blink variants, 8 on when Wi-Fi and MQTT connected. |
| `gplugd_led_mask`       | Gauge |                                                                                              | bitmask | `LedMask`      | Relays shown on the power LED (hex parsed to integer).                                               |
| `gplugd_save_data`      | Gauge |                                                                                              | enum    | `SaveData`     | Settings saved to flash: 0 never, 1 every second, N every N seconds.                                 |
| `gplugd_save_state`     | Gauge |                                                                                              | bool    | `SaveState`    | Relay state saved and restored after restart (SetOption0).                                           |
| `gplugd_switch_mode`    | Gauge | `switch` (1-32)                                                                               | enum    | `SwitchMode`   | SwitchMode per switch input (0 = toggle). The gPlugD has no physical switches.                       |
| `gplugd_mqtt_retain`    | Gauge | `message` (`button`, `switch`, `sensor`, `power`, `info`, `state`, `status`)                 | bool    | `*Retain`      | Whether MQTT messages of each type are published with the retain flag.                               |

## Device: Status 1 (StatusPRM)

| Metric                             | Type    | Labels                            | Unit    | Field                        | Description                                                                                 |
| ---------------------------------- | ------- | --------------------------------- | ------- | ---------------------------- | ------------------------------------------------------------------------------------------- |
| `gplugd_restart_info`              | Gauge   | `reason`, `boot_count_reset_time` | 1       | `RestartReason`, `BCResetTime` | Last reset reason (e.g. `Vbat power on reset` = power loss) and when BootCount was reset (local time). |
| `gplugd_start_time_seconds`        | Gauge   |                                   | seconds | `StartupUTC`                 | Unix time of the last boot. Absent until the clock is NTP-synchronised.                      |
| `gplugd_serial_baud_rate`          | Gauge   |                                   | bit/s   | `Baudrate`                   | Tasmota serial console baud rate (the P1 port is configured in the meter script).            |
| `gplugd_sleep_configured_seconds`  | Gauge   |                                   | seconds | `Sleep` (ms)                 | Configured main-loop sleep time.                                                             |
| `gplugd_config_holder`             | Gauge   |                                   | id      | `CfgHolder`                  | Settings identifier; a change means the settings were reset to defaults.                    |
| `gplugd_boot_count_total`          | Counter |                                   | count   | `BootCount`                  | Boots since the boot counter was last reset.                                                |
| `gplugd_settings_save_count_total` | Counter |                                   | count   | `SaveCount`                  | Number of times settings were written to flash (flash wear).                                 |

`Uptime` is exported from Status 11 (`gplugd_uptime_seconds`); `GroupTopic`
and `SerialConfig` are labels on `gplugd_device_info` and `gplugd_config_info`.

## Device: Status 2 (StatusFWR)

| Metric                            | Type  | Labels                                                | Unit  | Field           | Description                                                        |
| --------------------------------- | ----- | ----------------------------------------------------- | ----- | --------------- | ------------------------------------------------------------------ |
| `gplugd_firmware_info`            | Gauge | `version`, `build_date_time`, `core`, `sdk`, `hardware` | 1   | various         | Tasmota version/build, Arduino core, ESP-IDF SDK, chip model.       |
| `gplugd_cpu_frequency_hertz`      | Gauge |                                                       | Hz    | `CpuFrequency` (MHz) | CPU clock. The gPlugD script lowers it to 80 MHz to save power. |
| `gplugd_settings_text_used_bytes` | Gauge |                                                       | bytes | `CR` (used part) | Bytes used in the settings text pool (hostname, SSIDs, topics, URLs). |
| `gplugd_settings_text_size_bytes` | Gauge |                                                       | bytes | `CR` (total part) | Size of the settings text pool.                                   |

## Device: Status 3 (StatusLOG)

| Metric                             | Type  | Labels                                                                                                                       | Unit    | Field                                         | Description                                                                          |
| ---------------------------------- | ----- | ---------------------------------------------------------------------------------------------------------------------------- | ------- | --------------------------------------------- | ------------------------------------------------------------------------------------ |
| `gplugd_log_level`                 | Gauge | `destination` (`serial`, `web`, `mqtt`, `file`, `syslog`)                                                                    | enum    | `SerialLog`, `WebLog`, `MqttLog`, `FileLog`, `SysLog` | 0 none, 1 error, 2 info, 3 debug, 4 debug-more.                              |
| `gplugd_syslog_info`               | Gauge | `host`, `port`                                                                                                               | 1       | `LogHost`, `LogPort`                          | Remote syslog target; empty host = not configured.                                   |
| `gplugd_wifi_configured_ssid_info` | Gauge | `slot`, `ssid`                                                                                                               | 1       | `SSId`                                        | Configured Wi-Fi networks (empty slots omitted).                                     |
| `gplugd_telemetry_period_seconds`  | Gauge |                                                                                                                              | seconds | `TelePeriod`                                  | MQTT telemetry publish interval.                                                     |
| `gplugd_config_info`               | Gauge | `serial_config`, `sleep_mode`, `resolution`, `setoption_0_31`, `setoption_32_49`, `setoption_50_81`, `setoption_82_113`, `setoption_114_145`, `setoption_146_177` | 1 | `Resolution`, `SetOption` | Raw SetOption bitmasks (hex), serial framing and sleep mode; useful to spot config changes. |

## Device: Status 4 (StatusMEM)

| Metric                              | Type  | Labels                                          | Unit  | Field                     | Description                                                       |
| ----------------------------------- | ----- | ----------------------------------------------- | ----- | ------------------------- | ----------------------------------------------------------------- |
| `gplugd_heap_free_bytes`            | Gauge |                                                 | bytes | `Heap` (KiB)              | Free heap (RAM). Also reported by Status 11; exported once.        |
| `gplugd_program_size_bytes`         | Gauge |                                                 | bytes | `ProgramSize` (KiB)       | Size of the running firmware image.                                |
| `gplugd_program_free_bytes`         | Gauge |                                                 | bytes | `Free` (KiB)              | Flash space free for the next firmware image (OTA).                |
| `gplugd_stack_low_water_mark_bytes` | Gauge |                                                 | bytes | `StackLowMark` (KiB)      | Lowest free stack seen for the main task; near 0 risks a crash.   |
| `gplugd_psram_size_bytes`           | Gauge |                                                 | bytes | `PsrMax` (KiB)            | External PSRAM size (0 on the ESP32-C3).                           |
| `gplugd_psram_free_bytes`           | Gauge |                                                 | bytes | `PsrFree` (KiB)           | Free external PSRAM.                                               |
| `gplugd_flash_program_size_bytes`   | Gauge |                                                 | bytes | `ProgramFlashSize` (KiB)  | Flash size the firmware was built for.                             |
| `gplugd_flash_size_bytes`           | Gauge |                                                 | bytes | `FlashSize` (KiB)         | Flash chip size.                                                   |
| `gplugd_flash_frequency_hertz`      | Gauge |                                                 | Hz    | `FlashFrequency` (MHz)    | Flash SPI clock.                                                   |
| `gplugd_flash_info`                 | Gauge | `chip_id`, `mode`                               | 1     | `FlashChipId`, `FlashMode` | JEDEC chip id and SPI mode.                                       |
| `gplugd_firmware_features_info`     | Gauge | `features`, `drivers`, `sensors`, `i2c_drivers` | 1     | `Features`, `Drivers`, `Sensors`, `I2CDriver` | Compiled-in features and drivers (`!` = compiled in but disabled). |

## Device: Status 5 (StatusNET)

| Metric                     | Type  | Labels                                                                                                                        | Unit | Field        | Description                                                                                  |
| -------------------------- | ----- | ----------------------------------------------------------------------------------------------------------------------------- | ---- | ------------ | -------------------------------------------------------------------------------------------- |
| `gplugd_network_info`      | Gauge | `interface`, `hostname`, `ip_address`, `gateway`, `subnet_mask`, `dns_server_1`, `dns_server_2`, `mac`, `ipv6_global`, `ipv6_local` | 1 | various | Network config per interface. `ethernet` is only listed when it has an IP.              |
| `gplugd_webserver_mode`    | Gauge |                                                                                                                               | enum | `Webserver`  | 0 disabled, 1 user, 2 admin.                                                                 |
| `gplugd_http_api_enabled`  | Gauge |                                                                                                                               | bool | `HTTP_API`   | HTTP command API enabled (SetOption128). Required by this exporter.                          |
| `gplugd_wifi_config_mode`  | Gauge |                                                                                                                               | enum | `WifiConfig` | Behaviour when Wi-Fi fails: 0 reboot, 2 WiFiManager AP, 4 retry other AP, 5 wait, 7 reset-only manager. |
| `gplugd_wifi_tx_power_dbm` | Gauge |                                                                                                                               | dBm  | `WifiPower`  | Current Wi-Fi transmit power.                                                                |

## Device: Status 6 (StatusMQT)

Only present when MQTT is enabled on the device.

| Metric                               | Type    | Labels                                       | Unit    | Field             | Description                                                     |
| ------------------------------------ | ------- | -------------------------------------------- | ------- | ----------------- | --------------------------------------------------------------- |
| `gplugd_mqtt_info`                   | Gauge   | `host`, `port`, `client`, `client_mask`, `user` | 1    | various           | Broker configuration; empty host = MQTT not configured.          |
| `gplugd_mqtt_connections_total`      | Counter |                                              | count   | `MqttCount`       | Successful broker connections since boot (also in Status 11).    |
| `gplugd_mqtt_tls_enabled`            | Gauge   |                                              | bool    | `MqttTLS`         | Connection uses TLS.                                             |
| `gplugd_mqtt_max_packet_size_bytes`  | Gauge   |                                              | bytes   | `MAX_PACKET_SIZE` | Largest MQTT message supported.                                  |
| `gplugd_mqtt_keepalive_seconds`      | Gauge   |                                              | seconds | `KEEPALIVE`       | MQTT keep-alive interval.                                        |
| `gplugd_mqtt_socket_timeout_seconds` | Gauge   |                                              | seconds | `SOCKET_TIMEOUT`  | MQTT socket timeout.                                             |

## Device: Status 7 (StatusTIM)

| Metric                             | Type  | Labels                              | Unit    | Field                            | Description                                                                                     |
| ---------------------------------- | ----- | ----------------------------------- | ------- | -------------------------------- | ----------------------------------------------------------------------------------------------- |
| `gplugd_clock_offset_seconds`      | Gauge |                                     | seconds | `UTC`                            | Device clock minus exporter clock at poll time. About ±1 s = in sync; hugely negative = no NTP. |
| `gplugd_timezone_offset_seconds`   | Gauge |                                     | seconds | `Local` − `UTC`                  | Current UTC offset including DST.                                                               |
| `gplugd_time_info`                 | Gauge | `timezone`, `dst_start`, `dst_end`  | 1       | `Timezone`, `StartDST`, `EndDST` | Timezone setting (99 = DST rules) and this year's DST transitions (local time).                  |
| `gplugd_sunrise_timestamp_seconds` | Gauge |                                     | seconds | `Sunrise` (local HH:MM)          | Today's sunrise for the device's configured latitude/longitude.                                  |
| `gplugd_sunset_timestamp_seconds`  | Gauge |                                     | seconds | `Sunset` (local HH:MM)           | Today's sunset.                                                                                  |

## Device: Status 11 (StatusSTS)

| Metric                               | Type    | Labels                       | Unit    | Field               | Description                                                                  |
| ------------------------------------ | ------- | ---------------------------- | ------- | ------------------- | ---------------------------------------------------------------------------- |
| `gplugd_uptime_seconds`              | Gauge   |                              | seconds | `UptimeSec`         | Time since boot.                                                             |
| `gplugd_sleep_seconds`               | Gauge   |                              | seconds | `Sleep` (ms)        | Loop sleep time currently in effect.                                         |
| `gplugd_load_average_percent`        | Gauge   |                              | percent | `LoadAvg`           | Share of each loop cycle spent working; near 100 = busy.                     |
| `gplugd_berry_heap_used_bytes`       | Gauge   |                              | bytes   | `Berry.HeapUsed` (KiB) | Berry scripting VM memory after garbage collection.                      |
| `gplugd_berry_objects`               | Gauge   |                              | count   | `Berry.Objects`     | Live Berry objects after garbage collection.                                 |
| `gplugd_wifi_info`                   | Gauge   | `ssid`, `bssid`, `mode`, `ap` | 1      | `Wifi.*`            | Current Wi-Fi connection; `ap` = configured slot (1/2) in use.               |
| `gplugd_wifi_channel`                | Gauge   |                              | channel | `Wifi.Channel`      | Wi-Fi channel.                                                               |
| `gplugd_wifi_signal_dbm`             | Gauge   |                              | dBm     | `Wifi.Signal`       | Received signal strength. Above -67 good, below -80 unreliable.               |
| `gplugd_wifi_signal_quality_percent` | Gauge   |                              | percent | `Wifi.RSSI`         | Tasmota's quality value: 2 × (dBm + 100), clamped to 0-100.                   |
| `gplugd_wifi_connections_total`      | Counter |                              | count   | `Wifi.LinkCount`    | Wi-Fi connections since boot (1 = no reconnects).                            |
| `gplugd_wifi_downtime_seconds_total` | Counter |                              | seconds | `Wifi.Downtime`     | Total Wi-Fi disconnected time since boot, including the initial connect.     |

## Not exported

- `Status 8` is identical to `Status 10`.
- `Status 9` (power thresholds), `Status 12` (crash dump) and `Status 13`
  (shutters) are not available on the gPlugD: it has no Tasmota energy driver
  or shutters, and Status 12 only exists after a crash.
- Duplicated fields (`Uptime` string, `Hostname`/`IPAddress` in Status 11,
  `StatusSNS.Time`) are exported once.
- MQTT and web passwords are never part of the status output.
