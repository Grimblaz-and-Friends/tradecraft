"""A check-in names a builder's own running step and the time it was given, and names a step stuck past its bound.

Each case reads a builder log written into a temporary folder, through the wait's own reader, and composes the
reading from plain values; none starts a program. Design: lib/DESIGN.md#the-builder-route
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))

import builder_wait  # noqa: E402
import run_lifecycle  # noqa: E402
import check_in  # noqa: E402
import lease  # noqa: E402

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
LEASE = 7200.0
CHECK = ("python -B 'D:\\plugin/lib/work.py' run use --repo o/r --issue 5 --root 'D:\\holder' "
         "--job-from-artifact --timeout-seconds 28800")


def stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def launch(tmp_path: Path, *steps, returned=(), completed=False, run=None, launcher=None) -> builder_wait.Launch:
    """A leased launch whose log holds STEPS, each (identity, tool, input, helper), RETURNED naming those that
    returned."""
    lines = []
    for identity, tool, tool_input, helper in steps:
        lines.append({"type": "assistant", "timestamp": stamp(T0), "parent_tool_use_id": "toolu_parent" if helper
                      else None, "message": {"content": [{"type": "tool_use", "id": identity, "name": tool,
                                                          "input": tool_input}]}})
        if identity in returned:
            lines.append({"type": "user", "timestamp": stamp(T0), "message": {"content": [
                {"type": "tool_result", "tool_use_id": identity, "content": "ok"}]}})
    log = tmp_path / "builder.jsonl"
    log.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    value = builder_wait.Launch({"request": str(tmp_path / "r.json"), "run": str(tmp_path / "run.json"),
                                 **({"launcher_process": launcher} if launcher else {})})
    value.request = {"launched_at": stamp(T0), "handoff": {"lease": lease.block(LEASE)}}
    value.run = {"completed_at": stamp(T0)} if completed else dict(run or {})
    value.log = builder_wait.Log(log, builder_wait.CLAUDE_FORM)
    value.log.read()
    return value


def test_a_step_keeps_its_commands_whole_text_and_timeout_and_its_line_is_unchanged(tmp_path):
    running = launch(tmp_path, ("a", "Bash", {"command": CHECK + "\ngit status", "timeout": 30_000_000,
                                              "description": "Run use"}, False))
    step = running.log.steps[-1]
    assert step.command == CHECK + "\ngit status" and step.timeout_ms == 30_000_000
    assert step.text() == "Bash: Run use"
    other = launch(tmp_path, ("b", "Read", {"file_path": "x.py", "timeout": 5}, False)).log.steps[-1]
    assert other.command is None and other.timeout_ms is None and other.text() == "Read: x.py"


@pytest.mark.parametrize("command, found", [
    (CHECK, {"stage": "use", "limit_seconds": 28800.0, "latest_return_seconds": 900 + 28800 + 60}),
    ("python -B lib/work.py run cold-reader --repo o/r --issue 5 --root .",
     {"stage": "cold-reader", "limit_seconds": 3600.0, "latest_return_seconds": 900 + 3600 + 60}),
    ("python work.py run acceptance-criterion --timeout-seconds=500 --preflight-cap-seconds 1800 --x y",
     {"stage": "acceptance-criterion", "limit_seconds": 500.0, "latest_return_seconds": 1800 + 500 + 50}),
    # The entrance's parser reads an exponent, and keeps a flag's last value.
    ("python work.py run use --timeout-seconds 2.88e4", {"stage": "use", "limit_seconds": 28800.0,
                                                         "latest_return_seconds": 900 + 28800 + 60}),
    ("python work.py run use --timeout-seconds 3600 --timeout-seconds 500",
     {"stage": "use", "limit_seconds": 500.0, "latest_return_seconds": 900 + 500 + 50}),
    # Another command's flags, before or after the check's own invocation, set nothing.
    ("echo --timeout-seconds 1\npython work.py run use --timeout-seconds 28800 && sleep --timeout-seconds 5",
     {"stage": "use", "limit_seconds": 28800.0, "latest_return_seconds": 900 + 28800 + 60}),
    ("python work.py run use \\\n  --timeout-seconds 900", {"stage": "use", "limit_seconds": 900.0,
                                                           "latest_return_seconds": 900 + 900 + 60}),
    ("python -B lib/work.py --repo o/r --issue 5 --root .", None),
    ("python -m pytest -q lib/tests/test_work.py", None),
    ("sleep 9000", None),
    (None, None),
])
def test_a_check_is_recognised_from_its_command_with_its_own_limit_and_latest_return(command, found):
    assert builder_wait.check_of(command) == found


def test_a_returned_last_step_has_no_running_line(tmp_path):
    returned = launch(tmp_path, ("a", "Bash", {"command": "sleep 9000"}, False), returned={"a"})
    assert builder_wait.running(returned, T0 + timedelta(hours=3)) is None
    completed = launch(tmp_path, ("a", "Bash", {"command": "sleep 9000"}, False), completed=True)
    assert builder_wait.running(completed, T0 + timedelta(hours=3)) is None


def test_a_helpers_step_is_not_read_as_the_builders(tmp_path):
    reading = launch(tmp_path, ("a", "Agent", {"description": "Map the code"}, False),
                     ("h", "Bash", {"command": "sleep 9000"}, True))
    running = builder_wait.running(reading, T0 + timedelta(minutes=5))
    assert running["step"] == "Agent: Map the code" and running["check"] is None
    assert running["timeout_seconds"] is None


def compose(running, lease_seconds=LEASE) -> tuple[str, list[str]]:
    builder = {"work": "o/r#5", "dispatch": "b" * 32, "head": "4d5e6f7", "running_seconds": 9000,
               "awake_seconds_run": 9000, "lease_seconds": lease_seconds, "renewals": 3,
               "awake_seconds_left": 5400, "quiet_seconds": 9000, "last_steps": ["Bash: Run use"],
               "running": running}
    named = check_in.names([], "passing", "passing", running, lease_seconds)
    return check_in.compose(builder, [], "passing", named), named


def test_a_check_inside_its_limit_is_named_running_with_its_time_and_never_stuck(tmp_path):
    reading = launch(tmp_path, ("a", "Bash", {"command": CHECK, "timeout": 29_760_000, "description": "Run use"},
                                False))
    # Eight hours in: four times the lease, and still inside the check's own latest return of 8h16m.
    running = builder_wait.running(reading, T0 + timedelta(hours=8))
    text, named = compose(running)
    assert ("running: Bash: Run use, the check run use, for 8h00m; its own limit 8h00m, latest return 8h16m; "
            "command timeout 8h16m") in text.splitlines()
    assert named == [] and "names: nothing" in text


def test_a_check_past_its_latest_return_is_a_stuck_step(tmp_path):
    reading = launch(tmp_path, ("a", "Bash", {"command": CHECK, "timeout": 86_400_000}, False))
    _text, named = compose(builder_wait.running(reading, T0 + timedelta(hours=9)))
    assert named == ["stuck-step: the check run use has run 9h00m awake, past its latest return of 8h16m"]


@pytest.mark.parametrize("hours, stuck", [(1.9, False), (2.1, True)])
def test_another_step_is_stuck_once_it_has_run_longer_than_the_lease(tmp_path, hours, stuck):
    reading = launch(tmp_path, ("a", "Bash", {"command": "python -m pytest -q", "timeout": 86_400_000,
                                              "description": "Run the tests"}, False))
    text, named = compose(builder_wait.running(reading, T0 + timedelta(hours=hours)))
    assert f"running: Bash: Run the tests for {int(hours)}h{int(hours * 60) % 60:02d}m; command timeout 24h00m" in text
    assert named == (["stuck-step: Bash: Run the tests has run 2h06m awake, past the 2h00m lease, and is not one of "
                      "the entrance's checks"] if stuck else [])


def test_a_step_given_no_timeout_reads_the_two_minute_default(tmp_path):
    reading = launch(tmp_path, ("a", "Bash", {"command": "git fetch"}, False))
    text, _named = compose(builder_wait.running(reading, T0 + timedelta(minutes=1)))
    assert "running: Bash: git fetch for 1m; command timeout 2m (the 2-minute default)" in text


def test_the_reading_with_a_running_step_and_long_names_stays_within_its_bound(tmp_path):
    reading = launch(tmp_path, ("a", "Bash", {"command": "x" * 5000, "timeout": 86_400_000}, False))
    text, named = compose(builder_wait.running(reading, T0 + timedelta(hours=3)))
    assert len(text.encode("utf-8")) <= check_in.LIMIT_BYTES and named[0].startswith("stuck-step: ")
    assert "running: " in text and "\nnames: stuck-step: " in text


def test_the_use_fixtures_three_readings_show_a_long_check_a_stuck_command_and_a_returned_step():
    sys.path.insert(0, str(LIB / "tests"))
    import lease_fixture
    texts = lease_fixture.running_readings()
    assert list(texts) == ["inside-a-long-check", "past-the-lease-in-a-command", "last-step-returned"]
    assert "the check run use, for 8h20m; its own limit 9h00m" in texts["inside-a-long-check"]
    assert "names: nothing" in texts["inside-a-long-check"]
    assert "names: stuck-step: Bash: Run the whole suite has run 2h25m" in texts["past-the-lease-in-a-command"]
    assert "running:" not in texts["last-step-returned"] and "names: nothing" in texts["last-step-returned"]


def test_a_codex_builders_running_check_is_read_as_a_check_with_no_command_timeout(tmp_path):
    """A Codex log names the command and no timeout, so its check is recognised and never named stuck inside it."""
    begun = int(T0.timestamp() * 1000)
    log = tmp_path / "codex.jsonl"
    log.write_text("".join(json.dumps(record) + "\n" for record in (
        {"id": 1, "result": {"userAgent": "fixture"}},
        {"method": "item/started", "params": {"emittedAtMs": begun, "item": {
            "id": "call_1", "type": "commandExecution", "command": CHECK, "cwd": "C:/tree"}}})), encoding="utf-8")
    reading = builder_wait.Launch({"request": "", "run": ""})
    reading.request = {"launched_at": stamp(T0), "handoff": {"lease": lease.block(LEASE)}}
    reading.log = builder_wait.Log(log, "codex-app-server-v2")
    reading.log.read()
    running = builder_wait.running(reading, T0 + timedelta(hours=5))
    assert running["check"]["stage"] == "use" and running["timeout_seconds"] is None
    text, named = compose(running)
    assert "the check run use, for 5h00m; its own limit 8h00m, latest return 8h16m; no command timeout read" in text
    assert named == []


def test_a_standby_the_lease_didnt_count_never_makes_a_working_step_stuck(tmp_path):
    """The builder started at T0 and has run 10h on the wall but 1h50m awake: the night's sleep isn't the step's."""
    asleep = launch(tmp_path, ("a", "Bash", {"command": "python -m pytest -q", "description": "Run the tests"},
                               False), run={"launched_at": stamp(T0), "lease": {"awake_seconds_run": 6600}})
    running = builder_wait.running(asleep, T0 + timedelta(hours=10))
    assert running["running_seconds"] == 36000 and running["awake_running_seconds"] == 6600
    assert compose(running)[1] == []
    # Past the lease in awake time, it is stuck, and named by its awake time.
    awake = launch(tmp_path, ("a", "Bash", {"command": "python -m pytest -q", "description": "Run the tests"},
                              False), run={"launched_at": stamp(T0), "lease": {"awake_seconds_run": 7800}})
    assert compose(builder_wait.running(awake, T0 + timedelta(hours=10)))[1] == [
        "stuck-step: Bash: Run the tests has run 2h10m awake, past the 2h00m lease, and is not one of the "
        "entrance's checks"]


def test_a_stopped_builders_unreturned_step_is_not_running(tmp_path):
    gone = {**run_lifecycle.process_identity(), "birth": "an earlier process"}
    stopped = launch(tmp_path, ("a", "Bash", {"command": "sleep 9000"}, False), launcher=gone)
    assert stopped.stopped() and builder_wait.running(stopped, T0 + timedelta(hours=3)) is None


def test_a_check_a_helper_runs_inside_the_builders_step_is_the_check_it_waits_on(tmp_path):
    reading = launch(tmp_path, ("a", "Agent", {"description": "Run use in a helper"}, False),
                     ("h", "Bash", {"command": CHECK}, True))
    running = builder_wait.running(reading, T0 + timedelta(hours=2, minutes=10))
    assert running["check"]["helper"] and running["check"]["stage"] == "use"
    text, named = compose(running)
    assert ("running: Agent: Run use in a helper for 2h10m, its helper running the check run use for 2h10m; its own "
            "limit 8h00m, latest return 8h16m; no command timeout read") in text
    assert named == []
