"""A launched builder's check too long for its one-command limit is refused at its window, before it makes anything.

Every case is decided from plain values or run in process with the builder held, as the entrance holds it; none
starts a program. Design: lib/DESIGN.md#the-builder-route
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(LIB / "tests"))

import dispatch_lifecycle  # noqa: E402
import run_lifecycle as lifecycle  # noqa: E402
import work  # noqa: E402

DAY_MS, LEASE_MS = 86_400_000, 7_200_000


def test_a_check_ending_exactly_at_the_limit_fits_and_one_second_over_is_refused():
    assert work.check_outlasts(86400.0, 900.0, DAY_MS) is None
    assert work.check_outlasts(86401.0, 900.0, DAY_MS) == {
        "command_limit_seconds": 86400.0, "latest_return_seconds": 86401.0, "longest_timeout_seconds": 85440}


@pytest.mark.parametrize("cap, ceiling, longest", [(900.0, DAY_MS, 85440), (900.0, LEASE_MS, 6240),
                                                   (3600.0, DAY_MS, 82740), (900.0, 1_000_000, 90),
                                                   (900.0, 905_000, None)])
def test_the_longest_limit_that_fits_is_named_at_the_default_and_a_declared_cap(cap, ceiling, longest):
    assert work.check_outlasts(10 ** 9, cap, ceiling)["longest_timeout_seconds"] == longest
    if longest is not None:
        # It fits, and one second more does not.
        reserve = lifecycle.cleanup_reserve
        assert cap + longest + reserve(longest) <= ceiling / 1000 < cap + longest + 1 + reserve(longest + 1)


def test_the_longest_limit_is_the_inverse_of_the_window_at_each_piece_of_the_reserve():
    for seconds in [x / 4 for x in range(0, 4000)] + [6300.0, 85500.0]:
        best = None
        for limit in range(1, int(seconds) + 1):
            if limit + lifecycle.cleanup_reserve(limit) <= seconds:
                best = limit
        assert lifecycle.longest_limit(seconds) == best, seconds


def held(tmp_path: Path, monkeypatch, controls) -> None:
    """A launched builder held as the entrance holds it, its request record carrying CONTROLS (or none)."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    request = tmp_path / "stretch.request.json"
    record = {"dispatch_id": "a" * 32, "stage": "stretch", "requested": {"vendor": "claude"}}
    if controls is not None:
        record["launch_controls"] = controls
    request.write_text(json.dumps(record), encoding="utf-8")
    work._BUILDER.set({"role": "builder", "dispatch_id": "a" * 32, "session_id": "s", "identity": "declared",
                       "root": str(tmp_path / "impl"), "request": str(request), "work": "o/r#5"})


@pytest.fixture(autouse=True)
def released():
    yield
    work._BUILDER.set(None)


def leased_controls(lease_seconds=7200.0, command_seconds=86400.0) -> dict:
    notice = dispatch_lifecycle.claude_launch_notice(lease_seconds, leased=True, command_seconds=command_seconds)
    return dispatch_lifecycle.claude_launch_controls(lease_seconds, notice,
                                                     disallowed=dispatch_lifecycle.CLAUDE_DISALLOWED_TOOLS,
                                                     command_seconds=command_seconds)


def entry(tmp_path, monkeypatch, *flags, stage="use"):
    """`_run_entry` for STAGE with FLAGS; the stage's own run is a stand-in that records it was reached."""
    reached = []
    monkeypatch.setattr(work, "_run", lambda args, **_: reached.append(args.stage) or 0)
    args = work.parser().parse_args(["run", stage, "--repo", "o/r", "--issue", "5", "--root", str(tmp_path),
                                     *flags])
    return work._run_entry(args, transport=None, executor=lambda *a, **k: pytest.fail("executed")), reached


def test_a_builder_check_given_eight_hours_starts_under_a_day(tmp_path, monkeypatch, capsys):
    held(tmp_path, monkeypatch, leased_controls())
    assert entry(tmp_path, monkeypatch, "--timeout-seconds", "28800") == (0, ["use"])
    assert "work: window " in capsys.readouterr().out


@pytest.mark.parametrize("flags, controls, longest", [
    (("--timeout-seconds", "86000"), leased_controls(), "85440"),
    # A launch whose recorded ceiling is its lease can't fit a check given the lease's length.
    (("--timeout-seconds", "7200"), dispatch_lifecycle.claude_launch_controls(
        7200.0, b"n", disallowed=dispatch_lifecycle.CLAUDE_DISALLOWED_TOOLS), "6240"),
    (("--timeout-seconds", "85000", "--preflight-cap-seconds", "3600", "--preflight-cap-reason", "slow tree"),
     leased_controls(), "82740"),
])
def test_a_builder_check_past_its_command_limit_is_refused_before_anything_is_made(
        tmp_path, monkeypatch, capsys, flags, controls, longest):
    held(tmp_path, monkeypatch, controls)
    with pytest.raises(work.BuilderRefused) as caught:
        entry(tmp_path, monkeypatch, *flags)
    assert caught.value.code == "check-outlasts-command-limit"
    ceiling = controls["command_ceiling_ms"]
    assert f"one-command limit of {ceiling / 1000:g} seconds ({ceiling} ms)" in str(caught.value)
    assert f"The longest --timeout-seconds that fits at this cap is {longest}" in str(caught.value)
    # No window line, no cap record and no stage run: the refusal comes first.
    assert "work: window" not in capsys.readouterr().out
    assert work.cap_declaration.read(work._records_home(None), "o/r#5") == []


@pytest.mark.parametrize("controls", [None, {"command_ceiling_ms": "86400000"}, {"command_ceiling_ms": 0}])
def test_a_launch_that_records_no_limit_is_never_refused_for_length(tmp_path, monkeypatch, controls):
    # A hand-started builder's request record carries no launch controls.
    held(tmp_path, monkeypatch, controls)
    assert entry(tmp_path, monkeypatch, "--timeout-seconds", "200000") == (0, ["use"])


def test_a_run_outside_builder_mode_is_never_refused_for_length(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    assert entry(tmp_path, monkeypatch, "--timeout-seconds", "200000") == (0, ["use"])


def test_a_request_record_that_cant_be_read_refuses_nothing_and_says_so(tmp_path, monkeypatch, capsys):
    held(tmp_path, monkeypatch, None)
    (tmp_path / "stretch.request.json").write_text("{not json", encoding="utf-8")
    assert entry(tmp_path, monkeypatch, "--timeout-seconds", "200000") == (0, ["use"])
    assert "one-command limit was not read" in capsys.readouterr().out


def test_a_refusal_says_a_check_cut_below_its_plan_is_a_cannot_launch_stop(tmp_path, monkeypatch):
    held(tmp_path, monkeypatch, leased_controls())
    with pytest.raises(work.BuilderRefused) as caught:
        entry(tmp_path, monkeypatch, "--timeout-seconds", "90000")
    assert "only where the settled plan allows one" in str(caught.value)
    assert "a `cannot-launch` stop naming this check" in str(caught.value)


def test_a_later_cold_reader_launch_is_bounded_by_the_time_the_run_has_spent(tmp_path, monkeypatch):
    """A later reader takes the stage's whole limit from its own start, so it is judged from the run's call."""
    held(tmp_path, monkeypatch, leased_controls())
    run = lifecycle.stage_deadline("cold-reader", 50000)
    later = lifecycle.stage_deadline("cold-reader", 50000)
    with lifecycle.deadline_scope(run):
        assert work._later_reader_outlasts(later) is None
        monkeypatch.setattr(work.time, "monotonic", lambda: run.started + 49000)
        detail = work._later_reader_outlasts(later)
    assert "a replacement reader launched now would return as late as" in detail
    assert "one-command limit of 86400 seconds" in detail
    # What fits is what is left after the time already spent, not the whole limit.
    assert "The longest --timeout-seconds that fits at this cap is 36440." in detail
    work._BUILDER.set(None)
    with lifecycle.deadline_scope(run):
        assert work._later_reader_outlasts(later) is None
