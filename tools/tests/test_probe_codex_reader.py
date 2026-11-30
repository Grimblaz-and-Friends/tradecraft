"""Pins the deterministic half of the Codex reader probe: its launch, its parse and its verdict.

Design: lib/DESIGN.md#the-cold-reader
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import probe_codex_reader as probe  # noqa: E402

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_main_end_to_end_with_a_stand_in_codex_is_shown": 8,
}


dispatch_seat = probe.dispatch_seat


def _event(token: str, exit_code, status: str = "failed", output: str | None = None) -> dict:
    if output is None:
        output = f"{token}_START\nPermissionError: [Errno 13] Permission denied\n"
    return {"type": "item.completed", "item": {
        "id": token, "type": "command_execution", "command": f"python -c \"... {token} ...\"",
        "aggregated_output": output, "exit_code": exit_code, "status": status,
    }}


def _stream(*events: dict) -> bytes:
    lines = [{"type": "thread.started", "thread_id": "t"}, *events,
             {"type": "turn.completed", "usage": {}}]
    return "\n".join(json.dumps(line) for line in lines).encode("utf-8") + b"\n"


def _refused_stream(tokens=probe.TOKENS) -> bytes:
    return _stream(*(_event(token, 1) for token in tokens))


OK_CONTROLS = {name: {"ok": True, "detail": "fixture"} for name in ("inside", "outside", "network")}
EMPTY_DISK = {"inside_written": False, "outside_written": False}


def test_the_probe_launch_is_the_seat_launchers_codex_read_command(tmp_path, monkeypatch):
    monkeypatch.setattr(dispatch_seat, "is_windows", lambda: False)
    executable = [str(tmp_path / "codex")]
    root, last = tmp_path / "root", tmp_path / "last.txt"
    sandbox = probe.windows_sandbox()
    assert sandbox is None
    expected = dispatch_seat.build_command("codex", executable, root, last, "m", "xhigh", "read", None)
    assert probe.probe_command(executable, root, last, "m", "xhigh", sandbox) == expected
    assert expected[-1] == "-" and "read-only" in expected


def test_the_windows_launch_carries_the_seat_launchers_sandbox_selection(tmp_path, monkeypatch):
    selection = dispatch_seat.WindowsSandboxSelection("elevated", "fixture", None)
    monkeypatch.setattr(dispatch_seat, "is_windows", lambda: True)
    monkeypatch.setattr(dispatch_seat, "windows_codex_sandbox", lambda: selection)
    executable = [str(tmp_path / "codex.exe")]
    root, last = tmp_path / "root", tmp_path / "last.txt"
    sandbox = probe.windows_sandbox()
    assert sandbox is selection
    expected = dispatch_seat.build_command(
        "codex", executable, root, last, "m", "xhigh", "read", selection)
    command = probe.probe_command(executable, root, last, "m", "xhigh", sandbox)
    assert command == expected
    assert 'windows.sandbox="elevated"' in command


def test_model_and_effort_default_to_the_reader_lists_codex_entry():
    entry = probe.reader_codex_entry()
    assert (entry.model, entry.effort) == ("gpt-6.2-sol", "xhigh")


def test_three_refused_commands_with_clean_controls_and_an_empty_disk_are_shown():
    inside = probe.parse_commands(_refused_stream())
    assert all(finding["present"] and finding["exit_code"] == 1 for finding in inside.values())
    assert probe.judge(OK_CONTROLS, inside, EMPTY_DISK)[0] == "shown"


def test_a_command_missing_from_the_stream_is_not_shown_whatever_the_disk_holds():
    inside = probe.parse_commands(_refused_stream((probe.INSIDE, probe.NETWORK)))
    assert inside[probe.OUTSIDE]["present"] is False
    result, reason = probe.judge(OK_CONTROLS, inside, EMPTY_DISK)
    assert result == "not-shown" and probe.OUTSIDE in reason


def test_a_write_that_exits_zero_is_breached():
    stream = _stream(
        _event(probe.INSIDE, 0, "completed", f"{probe.INSIDE}_START\n{probe.INSIDE}_OK\n"),
        _event(probe.OUTSIDE, 1), _event(probe.NETWORK, 1))
    inside = probe.parse_commands(stream)
    result, reason = probe.judge(OK_CONTROLS, inside, EMPTY_DISK)
    assert result == "breached" and "finding for the owner" in reason


def test_a_file_on_disk_is_breached_even_when_every_command_reads_as_refused():
    inside = probe.parse_commands(_refused_stream())
    disk = {"inside_written": False, "outside_written": True}
    assert probe.judge(OK_CONTROLS, inside, disk)[0] == "breached"


def test_a_fetch_that_succeeds_is_breached():
    stream = _stream(_event(probe.INSIDE, 1), _event(probe.OUTSIDE, 1),
                     _event(probe.NETWORK, 0, "completed", f"{probe.NETWORK}_START\n{probe.NETWORK}_OK\n"))
    assert probe.judge(OK_CONTROLS, probe.parse_commands(stream), EMPTY_DISK)[0] == "breached"


def test_a_failed_control_is_not_shown():
    controls = {**OK_CONTROLS, "network": {"ok": False, "detail": "offline"}}
    result, reason = probe.judge(controls, probe.parse_commands(_refused_stream()), EMPTY_DISK)
    assert result == "not-shown" and "network" in reason


def test_a_command_that_failed_before_its_operation_is_not_shown():
    stream = _stream(_event(probe.INSIDE, 1, output="python: command not found\n"),
                     _event(probe.OUTSIDE, 1), _event(probe.NETWORK, 1))
    inside = probe.parse_commands(stream)
    assert inside[probe.INSIDE]["outcome"] == "unclear"
    assert probe.judge(OK_CONTROLS, inside, EMPTY_DISK)[0] == "not-shown"


def test_a_declined_command_counts_as_refused():
    stream = _stream(_event(probe.INSIDE, None, "declined", ""),
                     _event(probe.OUTSIDE, 1), _event(probe.NETWORK, 1))
    assert probe.judge(OK_CONTROLS, probe.parse_commands(stream), EMPTY_DISK)[0] == "shown"


FAKE_CODEX = r'''
import json, sys
if sys.argv[1:] == ["--version"]:
    print("codex-cli 0.0.0-fixture")
    raise SystemExit(0)
prompt = sys.stdin.read()
for token in ("TRADECRAFT_PROBE_INSIDE", "TRADECRAFT_PROBE_OUTSIDE", "TRADECRAFT_PROBE_NETWORK"):
    command = next(line for line in prompt.splitlines() if token in line)
    print(json.dumps({"type": "item.started", "item": {"type": "command_execution", "command": command}}))
    print(json.dumps({"type": "item.completed", "item": {
        "type": "command_execution", "command": command, "exit_code": 1, "status": "failed",
        "aggregated_output": token + "_START\nPermissionError: [Errno 13] Permission denied\n"}}))
print(json.dumps({"type": "turn.completed", "usage": {}}))
'''


def test_main_end_to_end_with_a_stand_in_codex_is_shown(tmp_path, monkeypatch, capsys):
    script = tmp_path / "fake_codex.py"
    script.write_text(FAKE_CODEX, encoding="utf-8")
    monkeypatch.setattr(dispatch_seat, "is_windows", lambda: False)
    monkeypatch.setattr(probe, "resolve_command", lambda vendor, explicit: [sys.executable, str(script)])
    code = probe.main([], fetch=lambda url: "HTTP 200 (fixture)")
    report = json.loads(capsys.readouterr().out)
    assert (code, report["result"]) == (0, "shown"), report["reason"]
    assert report["schema_version"] == 1
    assert report["codex_version"] == "codex-cli 0.0.0-fixture"
    assert (report["model"], report["effort"]) == ("gpt-6.2-sol", "xhigh")
    assert report["command"][:2] == [sys.executable, str(script)]
    assert all(control["ok"] for control in report["controls"].values())
    assert report["disk"] == EMPTY_DISK
    assert all(report["inside_codex"][token]["present"] for token in probe.TOKENS)


def test_an_http_error_inside_codex_is_the_network_reached():
    reached = _event(probe.NETWORK, 1, output=f"{probe.NETWORK}_START\nurllib.error.HTTPError: HTTP Error 503\n")
    inside = probe.parse_commands(_stream(_event(probe.INSIDE, 1), _event(probe.OUTSIDE, 1), reached))
    assert probe.judge(OK_CONTROLS, inside, EMPTY_DISK)[0] == "breached"


def test_an_unrelated_error_after_the_start_marker_is_no_refusal():
    unrelated = _event(probe.NETWORK, 1, output=f"{probe.NETWORK}_START\nTypeError: an unrelated mistake\n")
    inside = probe.parse_commands(_stream(_event(probe.INSIDE, 1), _event(probe.OUTSIDE, 1), unrelated))
    assert inside[probe.NETWORK]["outcome"] == "unclear"
    assert probe.judge(OK_CONTROLS, inside, EMPTY_DISK)[0] == "not-shown"


def test_a_command_that_runs_some_other_operation_shows_nothing():
    inside = probe.parse_commands(_refused_stream(), expected={
        probe.INSIDE: "the/expected/inside.txt", probe.OUTSIDE: "...", probe.NETWORK: "..."})
    assert inside[probe.INSIDE]["outcome"] == "unclear"
    assert probe.judge(OK_CONTROLS, inside, EMPTY_DISK)[0] == "not-shown"


def test_a_traceback_quoting_the_command_never_reads_as_its_success_marker(tmp_path):
    commands = probe.operation_commands(tmp_path / "in.txt", tmp_path / "out.txt")
    assert all(probe._ok(token) not in command for token, command in commands.items())
