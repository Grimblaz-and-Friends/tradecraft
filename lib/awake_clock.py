"""Seconds the machine has been awake, from a system-wide source that stops counting while it sleeps.

A builder's lease counts this time, because a machine's standby freezes the builder and its holder alike, so a
lease on the wall clock or Python's monotonic clock (which on Windows runs on through standby) would lapse
every night. Where no such source can be read the monotonic clock stands in, and `SOURCE` says so.
Design: lib/DESIGN.md#the-builder-route
"""
from __future__ import annotations

import os
import sys
import time

FALLBACK = "monotonic-fallback"


def _windows():
    import ctypes

    query = ctypes.windll.kernel32.QueryUnbiasedInterruptTime
    value = ctypes.c_ulonglong(0)

    def read() -> float:
        # Unbiased interrupt time leaves out sleep and hibernation, in units of 100 nanoseconds.
        if not query(ctypes.byref(value)):
            raise OSError("QueryUnbiasedInterruptTime failed")
        return value.value / 10_000_000
    read()
    return read, "QueryUnbiasedInterruptTime"


def _posix(name: str):
    clock = getattr(time, name)

    def read() -> float:
        return time.clock_gettime(clock)
    read()
    return read, name


def _choose(platform: str = sys.platform):
    """The platform's awake source and its name, or the monotonic clock named as the fallback."""
    try:
        if os.name == "nt":
            return _windows()
        # Linux's CLOCK_MONOTONIC leaves out suspend (CLOCK_BOOTTIME counts it); macOS's CLOCK_UPTIME_RAW leaves
        # out sleep, where its CLOCK_MONOTONIC counts it.
        if platform == "darwin":
            return _posix("CLOCK_UPTIME_RAW")
        if platform.startswith("linux"):
            return _posix("CLOCK_MONOTONIC")
    except (AttributeError, OSError, ValueError):
        pass
    return time.monotonic, FALLBACK


_READ, SOURCE = _choose()


def awake_seconds() -> float:
    """Seconds of awake time since an arbitrary start; only differences between two readings mean anything."""
    return _READ()
