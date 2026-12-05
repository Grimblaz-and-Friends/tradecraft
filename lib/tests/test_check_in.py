"""The check-in's reading of a launched builder, over a Codex launch log and a Claude one, from records alone.

Each launch is written by the launcher's own writers with this test's process as its launcher, so no test here
starts a program. Design: lib/DESIGN.md#the-builder-route and lib/DESIGN.md#a-codex-builder.
"""
from __future__ import annotations

from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
import types

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import builder_wait  # noqa: E402
import check_in  # noqa: E402
import lease  # noqa: E402
import work  # noqa: E402
from test_builder_wait import T0, WORK, Builder, Clock, CodexBuilder, codex_steps, read_launch, watch  # noqa: E402
from test_route import MECHANICAL, fixture  # noqa: E402

NOW = T0 + timedelta(minutes=5)


def reading(launch: builder_wait.Launch, now: datetime = NOW) -> str:
    """The check-in's text for LAUNCH, its builder line composed as the entrance's check-in composes it."""
    builder = {"work": WORK, "dispatch": launch.pointer["dispatch_id"], "head": None, "ended": None,
               "last_steps": [step.text() for step in launch.log.steps[-check_in.LAST_STEPS:]],
               "reviewer": builder_wait.reviewer_line(launch), **builder_wait.reading(launch, now)}
    return check_in.compose(builder, [], "not yet run", [])


def test_a_codex_builders_check_in_gives_its_last_steps_and_its_reviewers_approvals_and_declines():
    """C7: the check-in's reading of a Codex launch log names its last steps, then its reviewer's decisions."""
    with ExitStack() as stack:
        builder = CodexBuilder(Clock(T0), stack, launched=T0 - timedelta(hours=1))
        codex_steps(builder, builder.clock)
        lines = reading(read_launch(builder)).splitlines()
    steps = lines.index("last steps: Shell: Set-Content ../outside.txt x; Shell: gh pr merge 5 ...; "
                        "Shell: python -B -m pytest lib/tests")
    assert lines[steps + 1] == "Codex's reviewer approved 1 step and declined 1: gh pr merge 5 ..."
    assert "quiet 4m" in lines[1] and lines[steps + 2] == "checks: none run yet"


def test_a_claude_builders_check_in_reads_as_it_did_with_no_reviewer_line():
    clock = Clock(T0)
    claude = Builder(clock, types.SimpleNamespace(pid=os.getpid()), launched=T0 - timedelta(hours=1))
    claude.step("Read", {"file_path": "lib/a.py"})
    clock.now = T0 + timedelta(seconds=50)
    claude.step("Bash", {"command": "make", "description": "Build"}, result=False)
    launch = read_launch(claude)
    text = reading(launch)
    assert builder_wait.reviewer_line(launch) is None
    builder = {"work": WORK, "dispatch": claude.dispatch_id, "head": None, "ended": None,
               "last_steps": ["Read: lib/a.py", "Bash: Build"], **builder_wait.reading(launch, NOW)}
    assert text == check_in.compose(builder, [], "not yet run", [])
    assert text.splitlines()[1:] == ["running 1h05m wall, unread awake; no lease: launched before the lease, under a "
                                     "fixed limit of 8h00m; quiet 4m", "last steps: Read: lib/a.py; Bash: Build",
                                     "checks: none run yet", "floor: no pull request head to read yet: not yet run",
                                     "names: nothing"]


@pytest.mark.parametrize("leased", [False, True])
def test_wait_decision_and_check_in_count_from_the_builder_start_after_preflight(tmp_path, leased):
    # The decision reads the real current time while the wait advances this clock from the same instant.
    now = datetime.now(timezone.utc)
    clock = Clock(now)
    preflight = timedelta(minutes=2)
    ran = timedelta(minutes=49, seconds=10)
    builder = Builder(clock, types.SimpleNamespace(pid=os.getpid()), launched=now - ran - preflight,
                      preflight=preflight, leased=leased)
    builder.step("Bash", {"description": "Run the checks"}, result=False)
    state = fixture(tmp_path, MECHANICAL)
    state.record_root = work.records.default_record_root()
    detail = json.loads(work._builder_route_decision(state).detail)
    assert detail["started_at"] == builder.started.isoformat()
    assert abs(detail["running_seconds"] - ran.total_seconds()) < 3
    assert "running 49m wall" in reading(read_launch(builder), now)

    if not leased:
        # Clock.at schedules from T0, and this launch uses the decision's clock.
        clock.events.append((now + timedelta(minutes=2), lambda: builder.complete("success")))
    code, out = watch(clock)
    assert code == 0
    assert "running 49m" in out.texts()[0]
    if leased:
        assert clock.now == builder.started + timedelta(seconds=lease.CHECK_IN_SECONDS)
        assert out.texts()[-1].startswith("a check-in is due")
        assert "running 50m wall" in out.texts()[-1]
        assert "(running 0m)" in out.texts()[-1]
        assert "(cut off)" not in out.texts()[-1] and "readiness" not in out.texts()[-1]
    else:
        assert "running 51m of 8h00m" in out.texts()[-1]


@pytest.mark.parametrize("cause", ["lease-lapsed", "lease-ended"])
def test_the_lease_stop_cuts_off_the_last_step(cause):
    clock = Clock(T0)
    builder = Builder(clock, types.SimpleNamespace(pid=os.getpid()), launched=T0, leased=True)
    builder.step("Bash", {"description": "Run the checks"}, result=False)
    clock.at(45, lambda: builder.complete("interrupted", cause))
    code, out = watch(clock)
    assert code == 0
    assert out.texts()[-1].startswith(f"the builder's run ended: completed, interrupted, {cause}")
    assert out.texts()[-1].endswith("last: Bash: Run the checks (cut off)")


def test_the_reviewer_line_follows_the_last_steps_and_a_long_one_keeps_the_reading_within_its_bound():
    builder = {"work": WORK, "dispatch": "d" * 32, "lease_seconds": 7200, "last_steps": ["Shell: git status"]}
    plain = check_in.compose(builder, [], "passing", [])
    assert check_in.compose({**builder, "reviewer": None}, [], "passing", []) == plain
    line = "Codex's reviewer approved 2 steps and declined 1: gh pr merge 5"
    lines = check_in.compose({**builder, "reviewer": line}, [], "passing", []).splitlines()
    assert lines == [*plain.splitlines()[:3], line, *plain.splitlines()[3:]]
    # A run of declines, each naming its command, is cut like the steps line, and the whole reading stays bounded.
    found = [{"check": f"criterion C{n}", "stage": "acceptance-criterion",
              "rounds": [{"head": "a" * 40, "outcome": "would not", "standing": 1, "findings": ["x" * 180],
                          "ids": ["F1"], "outside": 0}] * 6} for n in range(12)]
    long = "Codex's reviewer approved 0 steps and declined 40: " + "; ".join(["gh pr merge 5 ..."] * 40)
    text = check_in.compose({**builder, "reviewer": long, "last_steps": ["Shell: " + "y" * 110] * 3}, found,
                            "passing", [])
    assert len(text.encode("utf-8")) <= check_in.LIMIT_BYTES
    [cut] = [line for line in text.splitlines() if line.startswith("Codex's reviewer")]
    assert len(cut) == 3 * check_in.NAMED_LIMIT and cut.endswith("...")


def test_a_cut_line_is_counted_in_bytes_so_wide_characters_keep_the_reading_within_its_limit():
    wide = chr(0x1F600) * 300  # four bytes each in UTF-8
    cut = check_in._cut(wide, 100)
    assert len(cut.encode("utf-8")) <= 100 and cut.endswith("...")
    assert check_in._cut("plain ascii", 100) == "plain ascii"
