"""Prometheus exporter for the gPlugD (Tasmota) smart meter interface."""

from __future__ import annotations

from importlib import metadata

try:
    __version__ = metadata.version("gplugd-exporter")
except metadata.PackageNotFoundError:
    __version__ = "0.0.0+dev"
