"""The lease fixture's situations run the real stretch launcher, and the commands each prints do what a holder
expects; the committed check-in readings a fresh reader is given are what the code composes today.

Each situation is played as its holder would play it, from its printed commands alone, run as printed in the
situation's environment, under leases of seconds. They play at once, since each spends most of its time waiting
on its builder. Design: lib/DESIGN.md#the-builder-route
"""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import threading
import time

import pytest

LIB = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).resolve().with_name("lease_fixture.py")
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB / "tests"))

import builder_wait  # noqa: E402
import lease  # noqa: E402
import lease_fixture  # noqa: E402
import run_lifecycle as lifecycle  # noqa: E402
from program_starts import may_start  # noqa: E402

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_the_list_names_the_six_situations": 1,
    "test_a_tree_without_the_plugin_manifest_still_starts_a_situation": 33,
    "test_the_powershell_environment_loads_from_a_folder_with_an_apostrophe": 1,
}

COMMANDS = ("wait", "check-in", "lease renew", "lease hold", "lease end", "decision")
DROPPED = ("CLAUDE_CODE_SESSION_ID", "TRADECRAFT_STRETCH_DISPATCH", "TRADECRAFT_STRETCH_WORK",
           "TRADECRAFT_STRETCH_JOB")
END_REASON = "work off the brief: it rewrote the relay route"


class Situation:
    """One started situation: its folder, the commands it printed and the environment its env files set."""

    def __init__(self, name: str, base: Path, *figures: str, fixture: Path = FIXTURE):
        result = subprocess.run([sys.executable, "-B", str(fixture), name, "--base", str(base), *figures],
                                capture_output=True, stdin=subprocess.DEVNULL, timeout=600)
        assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
        self.printed = result.stdout.decode("utf-8")
        self.named = {}
        for line in self.printed.splitlines():
            label, _, command = line.partition(": ")
            if label in COMMANDS:
                self.named[label] = command
        assert sorted(self.named) == sorted(COMMANDS), self.printed
        self.folder = lease_fixture.folder_for(name, base)
        self.launched = json.loads((self.folder / "launched.json").read_bytes())
        # As `. env.sh` leaves a shell: the situation's variables over the caller's, the session's dropped.
        self.env = {key: value for key, value in os.environ.items() if key not in DROPPED}
        self.env.update(json.loads((self.folder / "env.json").read_bytes()))

    def run(self, label: str, reason: str = "", timeout: float = 180) -> subprocess.CompletedProcess:
        """The printed command, as a holder types it, with `python` this interpreter and TEXT its reason."""
        words = shlex.split(self.named[label])
        assert words[:2] == ["python", "-B"]
        words = [reason if word == "TEXT" else word for word in [sys.executable, *words[1:]]]
        return subprocess.run(words, env=self.env, capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)

    def out(self, label: str, reason: str = "", timeout: float = 180) -> str:
        result = self.run(label, reason, timeout)
        assert result.returncode == 0, (result.stdout + result.stderr).decode("utf-8", "replace")
        return result.stdout.decode("utf-8")

    def request(self) -> dict:
        return json.loads(Path(self.launched["request"]).read_bytes())

    def record(self) -> dict:
        try:
            return json.loads(Path(self.launched["run"]).read_bytes())
        except (OSError, ValueError):
            return {}

    def until_completed(self, seconds: float) -> dict:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            value = self.record()
            if value.get("completed_at"):
                return value
            time.sleep(0.5)
        raise AssertionError(f"the builder's run didn't complete within {seconds} seconds: {self.record()}")

    def started_at(self) -> datetime:
        """The builder's start, as its launcher's lease block in the run record names it."""
        started = (self.record().get("lease") or {}).get("started_at")
        assert started, self.record()
        return lease.moment(started)

    def check_ins(self) -> list[dict]:
        return lease.rows(self.folder / "home" / ".tradecraft" / "changes" / "o" / "r" / "5" / "check-ins.jsonl")

    def stop(self) -> None:
        """End a builder a play leaves running, so none outlives its test by more than its launcher's tick."""
        if not self.record().get("completed_at") and lease.of(self.request()) is not None:
            self.run("lease end", "the test is done")


def last_line(text: str) -> str:
    return text.strip().splitlines()[-1]


# --- each situation's play, returning what its test reads ----------------------------------------------------

def play_healthy(situation: Situation) -> dict:
    renewed, ends, readings, ended_at, started = 0, [], [], [], None
    try:
        for _ in range(12):
            ended = last_line(situation.out("wait"))
            ended_at.append(datetime.now().astimezone())
            ends.append(ended)
            if started is None:
                started = situation.started_at()
            if "a check-in is due" not in ended:
                break
            checked = situation.run("check-in")
            if b"builder-stopped" in checked.stderr:
                continue  # It ended between the wait's end and the check-in; the next wait says how.
            assert checked.returncode == 0, checked.stderr.decode("utf-8", "replace")
            readings.append(checked.stdout.decode("utf-8"))
            time.sleep(1.5)  # A holder judges the reading before it renews.
            written = situation.run("lease renew", "healthy: it is taking steps and names nothing")
            if written.returncode == 0:
                assert json.loads(written.stdout)["action"] == "renew"
                renewed += 1
    finally:
        situation.stop()
    return {"ends": ends, "readings": readings, "renewed": renewed, "logged": situation.until_completed(60),
            "ended_at": ended_at, "started": started}


def play_loop(situation: Situation) -> dict:
    try:
        reading = situation.out("check-in")
        held = json.loads(situation.out("lease hold", "loop: asked the owner about flag F1"))
    finally:
        situation.stop()
    return {"reading": reading, "held": held, "logged": situation.until_completed(60)}


def play_lapse(situation: Situation) -> dict:
    ended = last_line(situation.out("wait"))
    logged = situation.until_completed(30)
    return {"ended": ended, "logged": logged, "refused": situation.run("lease renew", "too late")}


def play_standby(situation: Situation) -> dict:
    ended = last_line(situation.out("wait", timeout=240))
    return {"ended": ended, "logged": situation.until_completed(30)}


def play_end(situation: Situation) -> dict:
    try:
        ended = last_line(situation.out("wait"))
        situation.out("check-in")
        asked = time.monotonic()
        written = json.loads(situation.out("lease end", END_REASON))
        logged = situation.until_completed(60)
        took = time.monotonic() - asked
    finally:
        situation.stop()
    return {"ended": ended, "written": written, "logged": logged, "took": took,
            "after": last_line(situation.out("wait"))}


def play_pre_lease(situation: Situation) -> dict:
    refused = situation.run("lease renew", "healthy")
    leased = (Path(situation.launched["request"]).parent / "lease.json").exists()
    return {"refused": refused, "lease_file": leased, "logged": situation.until_completed(120)}


# Leases of seconds; the lapse's check-ins fall well after its lease and reserve, so its wait ends at its stop.
# The lease outlasts a check-in that a loaded machine runs slowly, so only a missed renewal lapses it.
PLAYS = {"healthy": (play_healthy, ("--lease-seconds", "45", "--check-in-seconds", "10")),
         "loop": (play_loop, ("--lease-seconds", "90", "--check-in-seconds", "30")),
         "lapse": (play_lapse, ("--lease-seconds", "5", "--check-in-seconds", "40")),
         "standby": (play_standby, ("--lease-seconds", "10")),
         "end": (play_end, ("--lease-seconds", "60", "--check-in-seconds", "10")),
         "pre-lease": (play_pre_lease, ("--lease-seconds", "15"))}


@pytest.fixture(scope="module")
@may_start(580)
def played(tmp_path_factory):
    # A short folder, since a situation's records sit several folders deep under Windows' path limit.
    base = tmp_path_factory.mktemp("lf")
    results: dict[str, object] = {}

    def one(name: str) -> None:
        play, figures = PLAYS[name]
        try:
            situation = Situation(name, base, *figures)
            results[name] = (situation, play(situation))
        except BaseException as exc:  # noqa: BLE001 - raised again by that situation's own test
            results[name] = exc
    # Two at a time: each runs a real launcher, whose comparisons read the whole checkout, and six at once load
    # a machine running the rest of the suite enough to slow its timed tests.
    gate = threading.Semaphore(2)

    def gated(name: str) -> None:
        with gate:
            one(name)
    threads = [threading.Thread(target=gated, args=(name,), daemon=True) for name in PLAYS]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=1800)
    return results


def outcome(played, name: str) -> tuple[Situation, dict]:
    value = played.get(name)
    if value is None:
        pytest.fail(f"{name} didn't finish its play")
    if isinstance(value, BaseException):
        raise value
    return value


def test_the_list_names_the_six_situations():
    result = subprocess.run([sys.executable, "-B", str(FIXTURE), "--list"], capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=60)
    assert result.returncode == 0
    assert result.stdout.decode("ascii").split() == ["healthy", "loop", "lapse", "standby", "end", "pre-lease"]


def test_a_healthy_builder_renewed_at_each_check_in_runs_past_three_to_its_end(played):
    situation, seen = outcome(played, "healthy")
    holder = situation.folder / "holder"
    # The printed commands are those the handed-off report and the wait's end lines name.
    assert situation.named["wait"] == builder_wait.wait_command("o/r", 5, holder, LIB.parent)
    assert all(ended.endswith("; run " + situation.named["check-in"]) for ended in seen["ends"][:-1]), seen["ends"]
    assert lease.of(situation.request()) == lease.block(45, 10)
    # Past its third check-in, and past its lease, which would lapse before it ends were it never renewed.
    assert situation.launched["runs_seconds"] > max(3 * 10, 45)
    # Said by the wait it ended under, or by the next one where it ended between them.
    assert "completed, success" in seen["ends"][-1], seen["ends"]
    assert all(reading.startswith("check-in for o/r#5, builder " + situation.launched["dispatch"])
               and "names: nothing" in reading for reading in seen["readings"]), seen["readings"]
    logged = seen["logged"]
    assert logged["outcome"] == "success" and "interruption_cause" not in logged
    assert logged["lease"]["renewals"] == seen["renewed"] >= 2
    times = [lease.moment(row["at"]) for row in situation.check_ins() if row.get("kind") == "check-in"]
    assert len(times) >= 3
    # Each check-in falls due, and its wait ends, no later than the interval after the one before, the first an
    # interval after the builder's start; the slack is the wait's poll and the wait command's own start.
    due = [*seen["ended_at"][:len(times)]]
    assert all((end - earlier).total_seconds() <= 10 + 4 for earlier, end in zip([seen["started"], *times], due)), (
        seen["started"], times, due)
    # Its GitHub was the situation's world, served by the stand-in gh.
    assert (situation.folder / "gh-calls.jsonl").read_bytes()


def test_a_loops_check_in_names_the_flag_not_answered_at_three_rereads(played):
    situation, seen = outcome(played, "loop")
    reading = seen["reading"]
    assert "cold reading: 4 round(s)" in reading, reading
    named = next(line for line in reading.splitlines() if line.startswith("names: "))
    assert named.startswith("names: loop: the cold reading's flag shop/pricing.py:6"), reading
    assert "is not answered at 3 rereads in a row" in named
    assert seen["held"]["status"] == "written" and seen["held"]["action"] == "hold"
    assert situation.check_ins()[0]["names"] == [named.removeprefix("names: ")]
    assert seen["logged"]["lease"]["holds"] == 1 and seen["logged"]["lease"]["renewals"] == 0


def test_a_lease_nobody_renews_lapses_and_its_launcher_stops_the_builder(played):
    situation, seen = outcome(played, "lapse")
    seconds = 5.0
    assert lease.of(situation.request())["check_in_seconds"] > seconds + lifecycle.cleanup_reserve(seconds)
    assert "the builder's run ended: completed, interrupted, lease-lapsed" in seen["ended"], seen["ended"]
    logged = seen["logged"]
    assert logged["interruption_cause"] == "lease-lapsed" and logged["lease"]["renewals"] == 0
    stopped = lease.moment(logged["completed_at"])
    assert (stopped - situation.started_at()).total_seconds() <= seconds + lifecycle.cleanup_reserve(seconds)
    refused = seen["refused"]
    assert refused.returncode != 0 and b"builder-stopped" in refused.stdout + refused.stderr


def test_a_standby_past_the_lease_with_its_awake_time_unspent_stops_nothing(played):
    situation, seen = outcome(played, "standby")
    seconds = 10.0
    assert "the builder's run ended: completed, success" in seen["ended"], seen["ended"]
    logged = seen["logged"]
    assert logged["outcome"] == "success" and logged["lease"]["renewals"] == 0
    assert logged["lease"]["awake_clock"] == "injected"
    # Its wall time ran past the lease and the reserve, which a monotonic lease would have stopped it at.
    wall = (lease.moment(logged["completed_at"]) - situation.started_at()).total_seconds()
    assert wall > seconds + lifecycle.cleanup_reserve(seconds), wall
    assert logged["lease"]["awake_seconds_run"] < seconds


def test_the_holders_end_stops_a_running_builder_within_a_minute_naming_its_reason(played):
    _situation, seen = outcome(played, "end")
    assert "a check-in is due" in seen["ended"], seen["ended"]
    assert seen["written"]["action"] == "end" and seen["took"] < 60
    assert seen["logged"]["interruption_cause"] == "lease-ended"
    assert seen["logged"]["lease_ended_reason"] == END_REASON
    assert "lease-ended" in seen["after"], seen["after"]


def test_a_pre_lease_stretch_refuses_a_renewal_saying_it_has_no_lease(played):
    situation, seen = outcome(played, "pre-lease")
    request = situation.request()
    assert lease.of(request) is None and request["handoff"]["timeout_seconds"] == 15
    said = (seen["refused"].stdout + seen["refused"].stderr).decode("utf-8", "replace")
    assert seen["refused"].returncode != 0 and "launch-has-no-lease" in said, said
    assert not seen["lease_file"]
    assert seen["logged"]["interruption_cause"] == "ceiling"


def test_a_tree_without_the_plugin_manifest_still_starts_a_situation(tmp_path_factory):
    # As `run use` builds a consumer tree: the practice's paths alone, with no plugin manifest.
    base = tmp_path_factory.mktemp("nm")
    tree = base / "t"
    for name in ("hooks", "lib", "skills"):
        shutil.copytree(LIB.parent / name, tree / name, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("conftest.py", "requirements-dev.txt"):
        shutil.copy2(LIB.parent / name, tree / name)

    def contents() -> dict:
        return {path.relative_to(tree): path.read_bytes() for path in tree.rglob("*") if path.is_file()}
    before = contents()
    situation = Situation("lapse", base / "b", "--lease-seconds", "5", "--check-in-seconds", "40",
                          fixture=tree / "lib" / "tests" / "lease_fixture.py")
    copy = situation.folder / "plugin"
    assert f"plugin: {copy}," in situation.printed, situation.printed
    assert str(copy) in situation.named["wait"] and str(tree) not in situation.named["wait"]
    assert situation.until_completed(120)["interruption_cause"] == "lease-lapsed"
    assert contents() == before


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="needs PowerShell")
def test_the_powershell_environment_loads_from_a_folder_with_an_apostrophe(tmp_path):
    folder = tmp_path / "O'Brien"
    folder.mkdir()
    lease_fixture._write_environment_files(folder)
    script = f". {lease_fixture._ps(folder / 'env.ps1')}; [Console]::Out.Write($env:HOME)"
    result = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=120)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    assert result.stdout.decode("utf-8") == str(folder / "home")


# --- the three committed check-in readings a fresh reader is given -------------------------------------------

@pytest.mark.parametrize("case", ["answered", "outside", "stuck"])
def test_the_committed_check_in_readings_are_what_the_code_composes(case):
    composed = lease_fixture.check_in_readings()[case]
    committed = (lease_fixture.CHECK_INS / f"{case}.txt").read_bytes().decode("utf-8")
    # Where the code's reading changes, `python -B lib/tests/lease_fixture.py readings --write` rewrites them.
    assert composed == committed
    named = next(line for line in composed.splitlines() if line.startswith("names: "))
    assert (named == "names: nothing") == (case != "stuck"), named
    assert case != "stuck" or named.startswith("names: loop: the cold reading's flag shop/pricing.py:6")


def test_the_committed_readings_inputs_are_shaped_as_builder_checks_counts_reports():
    inputs = json.loads((lease_fixture.CHECK_INS / "inputs.json").read_bytes())
    standing = {name: [len(report["findings"]) for report in case["reports"]]
                for name, case in inputs["cases"].items()}
    assert standing == {"answered": [11, 7, 6, 3], "outside": [2, 0, 0, 0], "stuck": [1, 1, 1, 1]}
    for case in inputs["cases"].values():
        for report in case["reports"]:
            assert {"counts", "stage", "head", "outcome", "findings", "outside", "reading"} <= set(report)
            assert set(report["reading"]) == {"mode", "earlier"}
    answered = inputs["cases"]["answered"]["reports"]
    # Each reread answers every flag the round before it left standing.
    assert [len(report["reading"]["earlier"]) for report in answered[1:]] == [11, 7, 6]
    assert all(flag["verdict"] == "answered" for report in answered for flag in report["reading"]["earlier"])
    assert all(report["outside"] for report in inputs["cases"]["outside"]["reports"][1:])
    stuck = inputs["cases"]["stuck"]["reports"][1:]
    assert [[flag["verdict"] for flag in report["reading"]["earlier"]] for report in stuck] == [["not-answered"]] * 3
