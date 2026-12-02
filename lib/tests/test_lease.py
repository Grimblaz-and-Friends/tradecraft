"""A builder's lease: the awake clock, the lease file, the launcher's follower of it, and the check-in schedule.

The launcher tests run the real stretch launcher with a Claude stand-in that sleeps, under a lease of seconds
written into its handoff record, so a lapse, a renewal, an end and a standby each happen within the test.
Design: lib/DESIGN.md#the-builder-route
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import sys
import threading
import time

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB / "tests"))

import awake_clock  # noqa: E402
import lease  # noqa: E402
import dispatch_implementer as implementer  # noqa: E402
from test_dispatch_implementer import STRETCH_SESSION, job, record  # noqa: E402,F401 - fixtures

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_an_unrenewed_lease_lapses_and_its_launcher_stops_the_builder": 38,
    "test_a_lease_renewed_at_each_check_in_runs_past_three_renewals_unstopped": 39,
    "test_a_hold_renews_nothing_and_the_builder_works_out_its_lease": 38,
    "test_a_renewal_after_a_hold_keeps_the_builder_running_past_the_lapse_the_hold_left": 39,
    "test_a_standby_past_the_lease_stops_no_builder_whose_awake_time_is_renewed": 39,
    "test_the_holders_end_stops_a_running_builder_within_a_minute_naming_its_reason": 38,
    "test_a_leased_launch_refuses_a_fixed_figure_and_one_its_record_doesnt_carry": 3,
}


class Deadline:
    reserve = 10.0

    def __init__(self):
        self.end = 0.0

    @property
    def cleanup_end(self):
        return self.end - self.reserve / 2


class Clocks:
    def __init__(self):
        self.awake_now = 1000.0
        self.monotonic_now = 5000.0

    def awake(self):
        return self.awake_now

    def monotonic(self):
        return self.monotonic_now

    def run(self, seconds):
        self.awake_now += seconds
        self.monotonic_now += seconds

    def standby(self, seconds):
        # A machine's standby moves the monotonic clock on Windows but not the awake one.
        self.monotonic_now += seconds


def follower(tmp_path, seconds=100.0):
    clocks = Clocks()
    deadline = Deadline()
    return lease.Follower(tmp_path / "lease.json", seconds, deadline, awake=clocks.awake,
                          monotonic=clocks.monotonic), clocks, deadline


def test_the_awake_clock_names_its_source_and_counts_forward():
    first = awake_clock.awake_seconds()
    time.sleep(0.05)
    assert awake_clock.awake_seconds() > first
    expected = {"win32": "QueryUnbiasedInterruptTime", "darwin": "CLOCK_UPTIME_RAW"}.get(
        sys.platform, "CLOCK_MONOTONIC" if sys.platform.startswith("linux") else awake_clock.FALLBACK)
    assert awake_clock.SOURCE == expected


def test_an_unreadable_awake_source_falls_back_to_the_monotonic_clock_and_says_so(monkeypatch):
    monkeypatch.setattr(awake_clock.os, "name", "posix")
    reader, source = awake_clock._choose("sunos5")
    assert source == awake_clock.FALLBACK and reader is time.monotonic


def test_the_follower_stops_the_builder_a_lease_after_its_start(tmp_path):
    held, clocks, deadline = follower(tmp_path)
    stop, cleanup = held.tick()
    assert stop == pytest.approx(clocks.monotonic_now + 100)
    assert deadline.end == pytest.approx(stop + 10) and cleanup == pytest.approx(stop + 5)
    clocks.run(60)
    assert held.tick()[0] == pytest.approx(clocks.monotonic_now + 40)
    assert json.loads((tmp_path / "lease.json").read_bytes())["action"] == "start"


def test_a_renewal_moves_the_stop_a_lease_on_from_when_the_launcher_saw_it(tmp_path):
    held, clocks, _deadline = follower(tmp_path)
    held.tick()
    clocks.run(90)
    lease.write(tmp_path / "lease.json", "renew", "healthy: cold reading answered", "holder")
    assert held.tick()[0] == pytest.approx(clocks.monotonic_now + 100)
    assert held.record()["renewals"] == 1
    # The same write read again is not a second renewal.
    clocks.run(50)
    assert held.tick()[0] == pytest.approx(clocks.monotonic_now + 50)
    assert held.record()["renewals"] == 1


def test_a_hold_renews_nothing_and_an_end_stops_the_builder_now(tmp_path):
    held, clocks, _deadline = follower(tmp_path)
    held.tick()
    clocks.run(30)
    lease.write(tmp_path / "lease.json", "hold", "loop: asked the owner", "holder")
    assert held.tick()[0] == pytest.approx(clocks.monotonic_now + 70)
    assert held.record()["holds"] == 1
    lease.write(tmp_path / "lease.json", "end", "work off the brief", "holder")
    assert held.tick()[0] == pytest.approx(clocks.monotonic_now)
    assert held.cause == "lease-ended" and held.record()["ended_reason"] == "work off the brief"


def test_a_standby_past_the_lease_with_no_awake_time_unrenewed_stops_nothing(tmp_path):
    held, clocks, _deadline = follower(tmp_path)
    held.tick()
    clocks.run(20)
    clocks.standby(500)
    stop = held.tick()[0]
    assert stop == pytest.approx(clocks.monotonic_now + 80) and stop > clocks.monotonic_now
    lease.write(tmp_path / "lease.json", "renew", "healthy", "holder")
    clocks.run(5)
    assert held.tick()[0] == pytest.approx(clocks.monotonic_now + 100)


def test_the_launchers_first_write_never_undoes_a_holders(tmp_path):
    path = tmp_path / "lease.json"
    lease.write(path, "renew", "early", "holder")
    lease.start(path)
    assert lease.read(path)["action"] == "renew" and lease.read(path)["sequence"] == 1


def test_1059_the_block_carries_a_command_figure_and_an_older_block_reads_as_its_lease():
    assert lease.block() == {"schema": 1, "seconds": 7200.0, "check_in_seconds": 3000.0, "command_seconds": 86400.0}
    assert lease.of({"handoff": {"lease": lease.block()}})["command_seconds"] == 86400.0
    assert lease.of({"handoff": {"lease": lease.block(40, 10, 30)}})["command_seconds"] == 30.0
    older = {"schema": 1, "seconds": 7200.0, "check_in_seconds": 3000.0}
    assert lease.of({"handoff": {"lease": older}}) == {**older, "command_seconds": 7200.0}
    for bad in (0, -1, float("inf"), float("nan"), True, "86400"):
        assert lease.of({"handoff": {"lease": {**older, "command_seconds": bad}}})["command_seconds"] == 7200.0


def test_check_ins_fall_on_a_schedule_from_the_builders_start():
    start = datetime(2026, 11, 29, 6, 0, tzinfo=timezone.utc)
    interval = 3000.0
    assert lease.next_check_in(start, interval, None) == start + timedelta(seconds=3000)
    # A check-in made late keeps the schedule: the next falls at the next mark after it.
    assert lease.next_check_in(start, interval, start + timedelta(seconds=3100)) == start + timedelta(seconds=6000)
    # A renewal or a hold doesn't move it, so a wait restarted after a check-in at its mark ends at the next.
    assert lease.next_check_in(start, interval, start + timedelta(seconds=3000)) == start + timedelta(seconds=6000)


def leased_stretch(job, monkeypatch, seconds, sleep, *, awake=None):
    """The real stretch launcher under a lease of SECONDS, its Claude stand-in sleeping SLEEP seconds."""
    args, scenario = job
    args.vendor, args.stage, args.work = "claude", "stretch", "o/r#5"
    args.holder_session_id, args.lineage_branch = "11111111-2222-4333-8444-555555555555", "tradecraft/5-ab"
    import subprocess
    subprocess.run(["git", "init", "-q", "-b", args.lineage_branch, str(args.root)], check=True,
                   capture_output=True, stdin=subprocess.DEVNULL)
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    monkeypatch.setattr(implementer, "new_session_id", lambda: STRETCH_SESSION)
    monkeypatch.setattr(implementer.cloud_build, "launch_route", lambda *_a: None)
    payload = {"type": "result", "subtype": "success", "is_error": False, "session_id": STRETCH_SESSION,
               "result": "Ready."}
    scenario.write_bytes(json.dumps({"claude": {"stdout": json.dumps(payload), "sleep": sleep}}).encode())
    metadata = args.root.parent / "lifecycle.json"
    metadata.write_bytes(json.dumps({"handoff": {"lease": lease.block(seconds, 1.0)}}).encode())
    args.lifecycle_input = metadata
    args.timeout_seconds, args.lease_seconds = None, float(seconds)
    if awake is not None:
        args.lease_clocks = {"awake": awake}
    return args


def lease_file(args):
    return implementer.records.sidecar(args.output, ".request.json").parent / "lease.json"


def renew_while_running(args, every, times, action="renew", reason="healthy", *, then=()):
    """Writes made once the builder has started, which its launcher marks by its lease file's first write; THEN
    lists (seconds, action) writes after them."""
    def renewals():
        path = lease_file(args)
        while not path.exists():
            time.sleep(0.05)
        for wait, written in [*((every, action) for _ in range(times)), *then]:
            time.sleep(wait)
            try:
                lease.write(path, written, reason, "holder")
            except lease.LeaseError:
                return  # The builder stopped first.
    thread = threading.Thread(target=renewals, daemon=True)
    thread.start()
    return thread


def test_an_unrenewed_lease_lapses_and_its_launcher_stops_the_builder(job, monkeypatch):
    args = leased_stretch(job, monkeypatch, 3, 30)
    started = time.monotonic()
    implementer.run_implementer(args)
    logged = record(args)
    reserve = implementer.lifecycle.cleanup_reserve(3)
    assert time.monotonic() - started < 3 + reserve + 20  # launcher preparation included
    assert logged["outcome"] == "interrupted" and logged["interruption_cause"] == "lease-lapsed"
    assert logged["lease"]["renewals"] == 0 and logged["lease"]["awake_seconds_left"] == 0
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert "under a lease of 3 seconds" in request["launch_controls"]["notice"]
    # The builder's one command runs for the lease block's command figure, a day, not the lease (#1059).
    ceiling = math.floor(lease.of(request)["command_seconds"] * 1000)
    assert ceiling == 86_400_000 and request["launch_controls"]["command_ceiling_ms"] == ceiling
    assert json.loads((args.root / "seen-claude.json").read_bytes())["command_ceiling"] == str(ceiling)
    assert request["recipient_allocation_seconds"] == 3


def test_a_lease_renewed_at_each_check_in_runs_past_three_renewals_unstopped(job, monkeypatch):
    args = leased_stretch(job, monkeypatch, 4, 10)
    thread = renew_while_running(args, 2, 6)
    assert implementer.run_implementer(args) == 0
    thread.join()
    logged = record(args)
    assert logged["outcome"] == "success" and "interruption_cause" not in logged
    assert logged["lease"]["renewals"] >= 3
    # Once its process ended the launcher closed the lease, so a renewal after it is refused.
    assert lease.read(lease_file(args))["action"] == lease.STOPPED
    with pytest.raises(lease.LeaseError) as caught:
        lease.write(lease_file(args), "renew", "too late", "holder")
    assert caught.value.code == "builder-stopped"


def test_a_hold_renews_nothing_and_the_builder_works_out_its_lease(job, monkeypatch):
    args = leased_stretch(job, monkeypatch, 4, 30)
    thread = renew_while_running(args, 1, 1, "hold", "loop: asked the owner")
    implementer.run_implementer(args)
    thread.join()
    logged = record(args)
    assert logged["interruption_cause"] == "lease-lapsed"
    assert (logged["lease"]["holds"], logged["lease"]["renewals"]) == (1, 0)


def test_a_renewal_after_a_hold_keeps_the_builder_running_past_the_lapse_the_hold_left(job, monkeypatch):
    # Held at one second, then renewed at each of the next check-ins: the lease the hold left would lapse at four.
    args = leased_stretch(job, monkeypatch, 4, 9)
    thread = renew_while_running(args, 1, 1, "hold", "loop: asked the owner",
                                 then=[(2, "renew"), (2.5, "renew"), (2.5, "renew")])
    assert implementer.run_implementer(args) == 0
    thread.join()
    logged = record(args)
    assert logged["outcome"] == "success" and "interruption_cause" not in logged
    assert logged["lease"]["holds"] == 1 and logged["lease"]["renewals"] == 3


def test_a_standby_past_the_lease_stops_no_builder_whose_awake_time_is_renewed(job, monkeypatch):
    # The awake clock stands still from the builder's first second, as a standby holds it, while the monotonic clock
    # runs on past the four-second lease; the builder runs under two seconds of awake time and isn't stopped.
    began = []

    def awake():
        began[:] = began or [time.monotonic()]
        elapsed = time.monotonic() - began[0]
        return began[0] + (elapsed if elapsed < 1 else 1 + max(0.0, elapsed - 120))
    args = leased_stretch(job, monkeypatch, 4, 10, awake=awake)
    assert implementer.run_implementer(args) == 0
    logged = record(args)
    assert logged["outcome"] == "success" and logged["lease"]["awake_clock"] == "injected"


def test_the_holders_end_stops_a_running_builder_within_a_minute_naming_its_reason(job, monkeypatch):
    args = leased_stretch(job, monkeypatch, 120, 90)
    thread = renew_while_running(args, 3, 1, "end", "work off the brief: it rewrote the relay route")
    started = time.monotonic()
    implementer.run_implementer(args)
    thread.join()
    logged = record(args)
    assert time.monotonic() - started < 60
    assert logged["interruption_cause"] == "lease-ended"
    assert logged["lease_ended_reason"] == "work off the brief: it rewrote the relay route"


def test_a_leased_launch_refuses_a_fixed_figure_and_one_its_record_doesnt_carry(job, monkeypatch):
    args = leased_stretch(job, monkeypatch, 4, 0)
    args.timeout_seconds = 60.0
    with pytest.raises(implementer.ImplementerError, match="takes no --timeout-seconds"):
        implementer.run_implementer(args)
    args = leased_stretch(job, monkeypatch, 4, 0)
    args.lease_seconds = 5.0
    with pytest.raises(implementer.ImplementerError, match="lease its handoff record carries"):
        implementer.run_implementer(args)
