"""Minimal HTTP client for the Tasmota command API (``/cm?cmnd=...``)."""

from __future__ import annotations

import http.client
import json
import urllib.parse
import urllib.request
from typing import Any


class DeviceError(Exception):
    """The device was unreachable or returned an unusable response."""


def base_url(device: str) -> str:
    """Accept ``192.168.0.19``, ``gplugd.lan:80`` or ``http://192.168.0.19`` alike."""
    device = device.strip().rstrip("/")
    if "://" not in device:
        device = f"http://{device}"
    return device


class TasmotaClient:
    def __init__(self, device: str, timeout: float = 5.0) -> None:
        self.base_url = base_url(device)
        self.timeout = timeout

    def command(self, cmnd: str) -> dict[str, Any]:
        query = urllib.parse.urlencode({"cmnd": cmnd}, quote_via=urllib.parse.quote)
        url = f"{self.base_url}/cm?{query}"
        try:
            with urllib.request.urlopen(url, timeout=self.timeout) as resp:
                body = resp.read()
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise DeviceError(f"request to {url} failed: {exc}") from exc

        try:
            data = json.loads(body.decode("utf-8", errors="replace"))
        except ValueError as exc:
            raise DeviceError(f"invalid JSON from {url}: {exc}") from exc

        if not isinstance(data, dict):
            raise DeviceError(f"unexpected response from {url}: {data!r}")
        # Returned when a web admin password is set on the device.
        if "WARNING" in data:
            raise DeviceError(f"device refused {cmnd!r}: {data['WARNING']}")
        if data.get("Command") == "Error":
            raise DeviceError(f"device rejected command {cmnd!r}")
        return data

    def status(self) -> dict[str, Any]:
        """Fetch ``Status 0``: every status section (Status, 1-7, 10, 11) in one request."""
        return self.command("Status 0")
