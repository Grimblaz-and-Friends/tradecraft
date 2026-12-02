"""The entrance's side of a builder's lease: its leased launches, the holder's lease and check-in commands, the
decision's way on after a stop, and the wait that ends at each check-in.

Design: lib/DESIGN.md#the-builder-route
"""
from __future__ import annotations

from argparse import Namespace
from datetime import timedelta
import io
import json
from pathlib import Path
import sys

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import builder_wait  # noqa: E402
import check_in  # noqa: E402
import handoff  # noqa: E402
import lease  # noqa: E402
import work  # noqa: E402
from test_builder_wait import T0, Builder, Clock, launcher  # noqa: E402,F401 - fixtures
from test_handoff_stage import (  # noqa: E402,F401 - fixtures
    HOLDER_SESSION, NoTransport, claude_machine, holder, quiet_report, stored, stub)
from test_route import (  # noqa: E402
    MECHANICAL, PLANNED, RULES, START, launch, post, readiness_record, with_pull_request)

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_1045_a_renewal_of_a_live_leased_builder_writes_its_lease_file_and_one_check_in_row": 40,
    "test_1045_a_renewal_for_a_builder_whose_lease_lapsed_is_refused_and_writes_nothing": 40,
    "test_1045_a_renewal_after_the_launcher_closed_the_lease_is_refused_and_writes_no_row": 40,
    "test_1045_a_renewal_for_an_ended_builder_is_refused_builder_stopped": 12,
    "test_1045_a_renewal_for_a_pre_lease_launch_is_refused_saying_it_has_no_lease": 12,
    "test_1045_a_hand_started_builder_is_not_leased_and_nothing_renews_it": 12,
    "test_1045_with_nothing_launched_there_is_no_builder_to_renew": 12,
    "test_1045_a_check_in_reads_the_change_once_prints_its_reading_and_records_it": 42,
    "test_1045_a_codex_builder_started_by_hand_keeps_its_limit_and_override": 39,
    "test_1045_a_restart_after_a_lease_stop_delivers_the_holders_reason_to_the_builder": 14,
    "test_1045_a_leased_wait_ends_at_each_scheduled_check_in_and_a_hold_does_not_move_it": 1,
    "test_1045_a_leased_wait_still_ends_at_the_builders_end_and_names_the_decision": 1,
    "test_1045_a_check_in_reads_a_stopped_launch_from_before_the_lease_and_names_its_fixed_limit": 13,
    "test_1045_a_wait_started_after_the_builders_end_names_the_decision": 1,
    "test_1045_a_pre_lease_wait_keeps_its_bound_and_ends_at_no_check_in": 1,
}


def direct(holder, *argv):
    args = work.parser().parse_args([*argv, "--repo", "o/r", "--issue", "5", "--root", str(holder),
                                     "--holder-session-id", HOLDER_SESSION])
    return work.run(args, transport=NoTransport(), executor=lambda *a, **k: pytest.fail("launched"))


def lease_refusal(holder, action="renew"):
    with pytest.raises(work.RouteRefused) as caught:
        direct(holder, "lease", action, "--reason", "healthy: the cold reading answered its flags")
    return caught.value.code


def check_in_record():
    return lease.check_in_record("o/r", 5)


def handed_off(monkeypatch, holder, tmp_path):
    from test_handoff_stage import run
    claude_machine()
    state = stored(tmp_path, *PLANNED)
    assert run(monkeypatch, holder, state) == 0
    [pointer] = [json.loads(path.read_bytes()) for path in
                 work.launch_tree.pointer_directory(work.records.default_record_root()).glob("*.json")]
    return state, pointer


def stopped_run(state, dispatch, **fields):
    path = work.records.sidecar(state.record_root / f"stretch-{dispatch}" / "result.md", ".run.json")
    record = json.loads(path.read_bytes())
    record.update(fields)
    path.unlink()
    work.records.write_json(path, record)


# --- The holder's lease command ---------------------------------------------------------------------------------

def test_1045_a_renewal_of_a_live_leased_builder_writes_its_lease_file_and_one_check_in_row(
        tmp_path, monkeypatch, holder, quiet_report, stub, capsys):
    stub()
    _state, pointer = handed_off(monkeypatch, holder, tmp_path)
    capsys.readouterr()
    assert direct(holder, "lease", "renew", "--reason", "healthy: floor passing, reading falling") == 0
    written = lease.read(lease.path_for(pointer["request"]))
    assert (written["action"], written["sequence"], written["holder_session"]) == ("renew", 1, HOLDER_SESSION)
    [row] = lease.rows(check_in_record())
    assert (row["kind"], row["action"], row["dispatch"], row["reason"]) == (
        "lease", "renew", pointer["dispatch_id"], "healthy: floor passing, reading falling")
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["status"] == "written"
    assert direct(holder, "lease", "hold", "--reason", "loop: asked the owner") == 0
    assert lease.read(lease.path_for(pointer["request"]))["sequence"] == 2
    with pytest.raises(work.WorkError, match="requires --reason"):
        direct(holder, "lease", "renew")


def test_1045_a_renewal_for_a_builder_whose_lease_lapsed_is_refused_and_writes_nothing(
        tmp_path, monkeypatch, holder, quiet_report, stub):
    stub()
    _state, pointer = handed_off(monkeypatch, holder, tmp_path)
    # The launcher's last checkpoint saw no awake time left: its builder is stopped though its record completes.
    work.records.write_json(Path(pointer["run"]), {"dispatch_id": pointer["dispatch_id"], "lifecycle": "running",
                                                   "lease": {"awake_seconds_left": 0, "renewals": 0}})
    assert lease_refusal(holder) == "builder-stopped"
    assert not lease.path_for(pointer["request"]).exists() and not check_in_record().exists()


def test_1045_a_renewal_after_the_launcher_closed_the_lease_is_refused_and_writes_no_row(
        tmp_path, monkeypatch, holder, quiet_report, stub):
    stub()
    _state, pointer = handed_off(monkeypatch, holder, tmp_path)
    lease.close(lease.path_for(pointer["request"]), "lease-lapsed")
    assert lease_refusal(holder) == "builder-stopped"
    assert lease.read(lease.path_for(pointer["request"]))["action"] == lease.STOPPED
    assert not check_in_record().exists()


def test_1045_a_renewal_for_an_ended_builder_is_refused_builder_stopped(tmp_path, holder):
    state = stored(tmp_path, *PLANNED)
    launch(state, "stretch", 5, handoff={"lease": lease.block()})
    assert lease_refusal(holder) == "builder-stopped"
    assert lease_refusal(holder, "end") == "builder-stopped"
    assert not check_in_record().exists()


def test_1045_a_renewal_for_a_pre_lease_launch_is_refused_saying_it_has_no_lease(tmp_path, holder):
    state = stored(tmp_path, *PLANNED)
    launch(state, "stretch", 5, handoff={"timeout_seconds": 28800.0}, caller_limit_seconds=28800.0)
    assert lease_refusal(holder) == "launch-has-no-lease"


def test_1045_a_hand_started_builder_is_not_leased_and_nothing_renews_it(tmp_path, holder):
    stored(tmp_path, *PLANNED)
    work.launch_tree.write_hand_record(work.records.default_record_root(), work="o/r#5", vendor="gemini", model="m",
                                       handoff={"dispatch": "a" * 32})
    assert lease_refusal(holder) == "hand-started-not-leased"


def test_1045_with_nothing_launched_there_is_no_builder_to_renew(tmp_path, holder):
    stored(tmp_path, *PLANNED)
    assert lease_refusal(holder) == "no-live-builder"


@pytest.mark.parametrize("command", [["lease", "renew"], ["check-in"]])
def test_1045_a_builder_can_neither_read_its_own_check_in_nor_renew_its_own_lease(command):
    with pytest.raises(work.BuilderRefused) as caught:
        work._builder_stage(Namespace(command=command[0], stage=command[1] if len(command) > 1 else None,
                                      grant=None))
    assert caught.value.code == "stage-not-the-builders"


# --- The check-in -----------------------------------------------------------------------------------------------

def test_1045_a_check_in_reads_the_change_once_prints_its_reading_and_records_it(
        tmp_path, monkeypatch, holder, quiet_report, stub, capsys):
    stub()
    state, pointer = handed_off(monkeypatch, holder, tmp_path)
    calls = []
    real = work.builder_checks
    monkeypatch.setattr(work, "builder_checks", lambda s: calls.append(1) or real(s))
    monkeypatch.setattr(work, "_read_policy_state", lambda *a, **k: state)
    monkeypatch.setattr(work, "_capture_policy_snapshot", lambda *a, **k: None)
    capsys.readouterr()
    assert direct(holder, "check-in") == 0
    out = capsys.readouterr().out
    assert len(calls) == 1
    assert out.startswith(f"check-in for o/r#5, builder {pointer['dispatch_id']}\n")
    assert "lease renewed 0 time(s)" in out and "last steps: " in out
    # With no pull request yet, the floor line says there is no head to read rather than naming none.
    assert "floor: no pull request head to read yet: " in out and "no head" not in out
    assert out.rstrip().endswith("names: nothing") and len(out.encode()) <= check_in.LIMIT_BYTES
    [row] = lease.rows(check_in_record())
    assert (row["kind"], row["dispatch"], row["reading"], row["names"]) == (
        "check-in", pointer["dispatch_id"], out, [])
    with pytest.raises(work.WorkError, match="lease's action"):
        direct(holder, "check-in", "renew")


# Built at runtime, so the source holds no non-ASCII constant; a flag line names its kind between em dashes.
DASH = chr(0x2014)


def cold(head, standing, *, mode="first", answered=(), not_answered=(), outside=0, texts=None):
    texts = texts or [f"lib/job.py:{line} {DASH} fault {DASH} flag {head}{line}" for line in range(1, standing + 1)]
    earlier = ([{"id": f"F{n}", "flag": f"lib/job.py:{n} {DASH} fault {DASH} earlier {n}", "verdict": "answered"}
                for n in answered] + [{"id": flag_id, "flag": text, "verdict": "not-answered"}
                                      for flag_id, text in not_answered])
    return {"counts": True, "stage": "cold-reader", "head": head * 40, "outcome": "success",
            "findings": [f"F{n}" for n in range(1, len(texts) + 1)], "finding_texts": texts,
            "outside": [{"flag": "x", "reason": "outside"}] * outside, "criterion": None, "row": None,
            "reading": {"mode": mode, "earlier": earlier}}


STUCK = f"lib/job.py:6 {DASH} fault {DASH} the price rounds down"


def test_1045_the_loop_rule_names_a_flag_stuck_three_rereads_and_a_count_that_does_not_fall():
    stuck = [cold("a", 1, texts=[STUCK])] + [
        cold(head, 1, mode="fix-check", not_answered=[("F1", STUCK)], texts=[STUCK]) for head in "bcd"]
    assert check_in.loops(check_in.checks(stuck)) == [
        f"loop: the cold reading's flag {STUCK} is not answered at 3 rereads in a row"]
    rising = [cold("a", 2), cold("b", 2, mode="fix-check", answered=(1, 2)),
              cold("c", 3, mode="fix-check", answered=(1, 2))]
    assert check_in.loops(check_in.checks(rising)) == [
        "loop: the cold reading's standing count doesn't go down across 3 rounds in a row: 2, 2, 3"]
    falling = [cold("a", 11), cold("b", 7, mode="fix-check", answered=range(1, 12)),
               cold("c", 6, mode="fix-check", answered=range(1, 8)),
               cold("d", 3, mode="fix-check", answered=range(1, 7))]
    assert check_in.loops(check_in.checks(falling)) == []
    outside = [cold("a", 0, outside=3), cold("b", 0, mode="fix-check", outside=2),
               cold("c", 0, mode="fix-check", outside=2)]
    assert check_in.loops(check_in.checks(outside)) == []
    # A carried flag is matched by its text, so it isn't counted as a new one.
    entry = check_in.checks(stuck)[0]["rounds"][-1]
    assert (entry["not_answered"], entry["new"], entry["standing"]) == (["F1"], [], 1)


def test_1045_a_loop_a_later_round_cleared_names_nothing():
    cleared = [cold("a", 1, texts=[STUCK])] + [
        cold(head, 1, mode="fix-check", not_answered=[("F1", STUCK)], texts=[STUCK]) for head in "bcd"] + [
        cold("e", 0, mode="fix-check", answered=(1,))]
    assert check_in.loops(check_in.checks(cleared)) == []
    # A count that stood flat and then fell names nothing; one at zero before its last round names nothing either.
    assert check_in.loops(check_in.checks([cold("a", 1), cold("b", 1, mode="fix-check", answered=(1,)),
                                           cold("c", 1, mode="fix-check", answered=(1,)),
                                           cold("d", 0, mode="fix-check", answered=(1,))])) == []
    assert check_in.loops(check_in.checks([cold("a", 0), cold("b", 0, mode="fix-check"),
                                           cold("c", 1, mode="fix-check")])) == []


def test_1045_a_two_seat_first_reading_is_one_round_holding_both_seats_flags():
    # Two readers launched together post one report each, with their own dispatches and one round.
    first = cold("a", 2, texts=["lib/a.py:1 x", "lib/a.py:2 y"])
    second = cold("a", 3, texts=["lib/a.py:2 y", "lib/a.py:3 z", "lib/a.py:4 w"])
    first.update(dispatch="s1", reading={**first["reading"], "round": "r1"})
    second.update(dispatch="s2", reading={**second["reading"], "round": "r1"})
    reread = cold("b", 3, mode="fix-check", answered=(1,), texts=["lib/a.py:5 v", "lib/a.py:6 u", "lib/a.py:7 t"])
    reread.update(dispatch="s3", reading={**reread["reading"], "round": "r2"})
    [check] = check_in.checks([first, second, reread])
    assert [entry["standing"] for entry in check["rounds"]] == [4, 3]
    assert check["rounds"][0]["findings"] == ["lib/a.py:1 x", "lib/a.py:2 y", "lib/a.py:3 z", "lib/a.py:4 w"]
    # Two seats and a reread are two rounds, so they name no three-round loop.
    assert check_in.loops([check]) == []
    assert first["findings"] == ["F1", "F2"]  # The report it was given is left as it was.


def test_1045_a_dispatch_posted_twice_is_one_round():
    once = cold("a", 2)
    once["dispatch"] = "d1"
    assert len(check_in.checks([once, dict(once), dict(once)])[0]["rounds"]) == 1


def test_1045_a_failed_declared_ci_job_reads_as_a_failing_floor():
    assert check_in.floor_state({"outcome": "blocked"}) == "failing"
    assert check_in.names([], check_in.floor_state({"outcome": "blocked"}), "failing") == [
        "floor: failing at the head at this check-in and at the one before"]


def test_1045_a_reading_naming_many_loops_stays_within_its_bound():
    reports = []
    for n in range(60):
        for head in "abc":
            reports.append({"counts": True, "stage": "acceptance-criterion", "criterion": None, "row": n,
                            "head": head * 40, "outcome": "success", "findings": ["F1"],
                            "finding_texts": ["x" * 150], "dispatch": f"{n}{head}"})
    found = check_in.checks(reports)
    named = check_in.names(found, "passing", None)
    assert len(named) == 60
    text = check_in.compose({"work": "o/r#5", "dispatch": "d" * 32, "lease_seconds": 7200}, found, "passing", named)
    assert len(text.encode("utf-8")) <= check_in.LIMIT_BYTES
    assert "more not shown" in text.splitlines()[-1]


def test_1045_a_check_in_on_a_stopped_launch_says_how_it_ended():
    text = check_in.compose({"work": "o/r#5", "dispatch": "d" * 32, "lease_seconds": 7200, "awake_seconds_left": 40,
                             "ended": "2026-11-29T10:00:00Z: completed, interrupted, lease-ended (work off the brief)"},
                            [], "passing", [])
    assert "\nended: 2026-11-29T10:00:00Z: completed, interrupted, lease-ended (work off the brief) (UTC)\n" in text
    assert "stopped, so no lease is left to renew" in text and "awake left" not in text


def test_1045_a_floor_failing_at_two_check_ins_in_a_row_is_named():
    assert check_in.names([], "failing", "failing") == [
        "floor: failing at the head at this check-in and at the one before"]
    assert check_in.names([], "failing", "passing") == [] and check_in.names([], "failing", None) == []


def test_1045_a_reading_of_twenty_rounds_stays_within_its_bound_and_counts_what_it_cuts():
    # Standing counts that rise and fall by turns name no loop, so the bound is all this holds.
    reports = [cold("a", 11)] + [cold(chr(98 + n % 20), 8 if n % 2 else 5, mode="fix-check",
                                      answered=range(1, 9)) for n in range(19)]
    reports += [{"counts": True, "stage": "acceptance-criterion", "criterion": f"C{n}", "row": None,
                 "head": "e" * 40, "outcome": "success", "findings": ["F1"], "finding_texts": [f"criterion {n}"]}
                for n in range(20)]
    builder = {"work": "o/r#5", "dispatch": "d" * 32, "head": "e" * 40, "running_seconds": 20000,
               "awake_seconds_run": 19000, "renewals": 6, "awake_seconds_left": 6000, "quiet_seconds": 30,
               "last_steps": ["Bash: " + "x" * 110] * 3}
    found = check_in.checks(reports)
    text = check_in.compose(builder, found, "passing", check_in.names(found, "passing", None))
    assert len(text.encode("utf-8")) <= check_in.LIMIT_BYTES
    assert "earlier line(s) left out" in text and text.rstrip().endswith("names: nothing")
    assert text.startswith("check-in for o/r#5") and "floor at head eeeeeee: passing" in text


# --- The decision's way on --------------------------------------------------------------------------------------

def decided(state):
    made = work.decide(state, RULES)
    return made.reason, json.loads(made.detail)


def test_1045_each_stop_but_a_shape_stop_and_an_ended_lease_names_the_holders_restart(tmp_path):
    state = with_pull_request(stored(tmp_path, MECHANICAL))
    builder = launch(state, "stretch", 5, handoff={"lease": lease.block()})
    reason, detail = decided(state)
    assert (reason, detail["way_on"]) == ("builder-stopped", work.HOLDER_RESTART_WAY)
    post(state, readiness_record(builder, head="c" * 40), 30)
    reason, detail = decided(state)
    assert (reason, detail["way_on"]) == ("ready-record-not-at-head", work.HOLDER_RESTART_WAY)
    lapsed = launch(state, "stretch", 40, handoff={"lease": lease.block(), "resume_of": builder})
    stopped_run(state, lapsed, outcome="interrupted", interruption_cause="lease-lapsed")
    reason, detail = decided(state)
    assert (reason, detail["way_on"]) == ("lease-lapsed", work.HOLDER_RESTART_WAY)
    for way in (work.HOLDER_RESTART_WAY, work.OWNER_DIRECTION_WAY):
        assert "on the owner's word" not in way


def test_1045_an_ended_lease_waits_on_the_owners_direction_and_names_the_holders_reason(tmp_path):
    state = with_pull_request(stored(tmp_path, MECHANICAL))
    ended = launch(state, "stretch", 5, handoff={"lease": lease.block()})
    stopped_run(state, ended, outcome="interrupted", interruption_cause="lease-ended",
                lease_ended_reason="work off the brief: it rewrote the relay route")
    reason, detail = decided(state)
    assert (reason, detail["way_on"]) == ("lease-ended", work.OWNER_DIRECTION_WAY)
    assert detail["detail"] == "the holder ended the builder's lease: work off the brief: it rewrote the relay route"


def test_1045_a_lease_the_holder_ended_waits_on_the_owner_whatever_record_the_builder_posted(tmp_path):
    state = with_pull_request(stored(tmp_path, MECHANICAL))
    ended = launch(state, "stretch", 5, handoff={"lease": lease.block()})
    stop = {"kind": "cannot-launch", "reason": "gh is not signed in", "check": "use"}
    post(state, readiness_record(ended, status="stopped", stop=stop), 30)
    stopped_run(state, ended, outcome="interrupted", interruption_cause="lease-ended",
                lease_ended_reason="work off the brief")
    reason, detail = decided(state)
    assert (reason, detail["way_on"], detail["stop"]) == ("lease-ended", work.OWNER_DIRECTION_WAY, stop)


def test_1045_a_codex_builder_started_by_hand_keeps_its_limit_and_override(
        tmp_path, monkeypatch, holder, quiet_report):
    from test_handoff_stage import hand_requests, run
    monkeypatch.setattr(work.detached, "spawn", lambda *a, **k: pytest.fail("started a process"))
    state = stored(tmp_path, *PLANNED)
    # A Codex machine's builder is launched and leased, so a fixed limit is refused; test_codex_builder_entrance
    # shows the handoff refusing it before anything is made.
    assert work._handoff_launch_plan(state, None)["started_by"] == "launch"
    with pytest.raises(work.HandoffRefused, match="stretch-is-leased"):
        work._refuse_fixed_limit(Namespace(timeout_seconds=30000.0, budget_override_reason="a long change"),
                                 "handoff")
    # One the owner starts by hand keeps the limit and its override.
    assert run(monkeypatch, holder, state, "handoff", "--by-hand", "codex:gpt-hand", "--timeout-seconds", "30000",
               "--budget-override-reason", "a long change") == 0
    [request] = hand_requests()
    assert request["requested"]["vendor"] == "codex"
    assert (request["handoff"]["timeout_seconds"], request["handoff"]["override_reason"]) == (30000, "a long change")


def test_1045_a_shape_stop_goes_to_the_owner(tmp_path):
    state = with_pull_request(stored(tmp_path, MECHANICAL))
    builder = launch(state, "stretch", 5, handoff={"lease": lease.block()})
    stop = {"kind": "shape", "reason": "the brief's Shape is the wrong change", "check": None}
    post(state, readiness_record(builder, status="stopped", stop=stop), 30)
    reason, detail = decided(state)
    assert (reason, detail["way_on"]) == ("shape-stop", work.SHAPE_WAY)


def test_1045_a_pre_lease_launch_stopped_at_its_limit_names_the_holders_restart(tmp_path):
    state = with_pull_request(stored(tmp_path, MECHANICAL))
    ceiling = launch(state, "stretch", 5, handoff={"timeout_seconds": 28800.0}, caller_limit_seconds=28800.0)
    stopped_run(state, ceiling, outcome="interrupted", interruption_cause="ceiling")
    reason, detail = decided(state)
    assert (reason, detail["way_on"]) == ("builder-stopped", work.HOLDER_RESTART_WAY)


def test_1045_every_new_stop_reason_is_answered_by_the_builders_stop_step():
    for reason in ("lease-lapsed", "lease-ended", "shape-stop"):
        assert reason in work.BUILDER_MODE_REASONS and handoff.ANSWERS[reason] == "stop"


@pytest.mark.parametrize("cause", ["lease-ended", "lease-lapsed"])
def test_1045_a_restart_after_a_lease_stop_delivers_the_holders_reason_to_the_builder(
        tmp_path, monkeypatch, holder, quiet_report, stub, cause):
    from test_after_ready import resumable, stub_argv, SESSION
    from test_handoff_stage import run
    claude_machine()
    stub()
    state = with_pull_request(stored(tmp_path, *PLANNED))
    stopped = resumable(state, tmp_path, ready=False)
    stopped_run(state, stopped, outcome="interrupted", interruption_cause=cause,
                **({"lease_ended_reason": "work off the brief"} if cause == "lease-ended" else {}))
    assert work.decide(state, RULES).reason == cause
    # The owner's direction after an end; after a lapse, the holder's reading of the builder's health.
    direction = ("the owner says: drop the relay change and finish rows 1 to 3" if cause == "lease-ended" else
                 "healthy at its last check-in: cold reading falling 7, 6, 3; floor passing")
    assert run(monkeypatch, holder, state, "handoff", "--resume-reason", direction) == 0
    argv, pointer = stub_argv()
    assert argv[argv.index("--resume") + 1] == SESSION
    sent = Path(argv[argv.index("--dispatch") + 1]).read_text(encoding="utf-8")
    assert sent == work.RESUME_LINE + "\n\nThe holder's reason: " + direction + "\n"
    assert json.loads(Path(pointer["request"]).read_bytes())["handoff"]["resume_reason"] == direction


# --- The wait ends at each check-in -----------------------------------------------------------------------------

def leased_builder(clock, child, interval=3000.0):
    builder = Builder(clock, child, launched=T0)
    request = json.loads(builder.request.read_bytes())
    request["handoff"] = {"lease": lease.block(7200.0, interval)}
    builder.request.write_bytes(json.dumps(request).encode("utf-8"))
    return builder


def watch(clock, record):
    out = io.StringIO()
    code = builder_wait.wait(work.records.default_record_root(), "o/r", 5, out=out, clock=clock, sleep=clock.sleep,
                             holder_root=Path("holder"), plugin_root=LIB.parent, check_ins=record)
    return code, out.getvalue()


def test_1045_a_leased_wait_ends_at_each_scheduled_check_in_and_a_hold_does_not_move_it(tmp_path, launcher):
    clock = Clock(T0)
    builder = leased_builder(clock, launcher())
    record = tmp_path / "check-ins.jsonl"
    code, out = watch(clock, record)
    assert code == 0 and clock.now == T0 + timedelta(seconds=3000)
    assert "a check-in is due" in out and " check-in --repo o/r --issue 5 " in out
    assert "wall under a 2h00m awake-time lease" in out
    # The holder checks in late and holds: the wait restarted after the hold ends at the next mark, not at once.
    clock.now = T0 + timedelta(seconds=3100)
    lease.append(record, {"kind": "check-in", "at": clock.now.isoformat(), "dispatch": builder.dispatch_id})
    lease.append(record, {"kind": "lease", "at": clock.now.isoformat(), "dispatch": builder.dispatch_id,
                          "action": "hold"})
    code, _out = watch(clock, record)
    assert code == 0 and clock.now == T0 + timedelta(seconds=6000)


def test_1045_a_leased_wait_still_ends_at_the_builders_end_and_names_the_decision(tmp_path, launcher):
    clock = Clock(T0)
    builder = leased_builder(clock, launcher())
    clock.at(600, lambda: builder.complete("interrupted", "lease-lapsed"))
    code, out = watch(clock, tmp_path / "check-ins.jsonl")
    assert code == 0 and clock.now < T0 + timedelta(seconds=700)
    assert "lease-lapsed" in out and "read the decision once: python -B" in out


def test_1045_a_check_in_reads_a_stopped_launch_from_before_the_lease_and_names_its_fixed_limit(
        tmp_path, monkeypatch, holder, quiet_report, capsys):
    state = with_pull_request(stored(tmp_path, *PLANNED))
    ceiling = launch(state, "stretch", 5, handoff={"timeout_seconds": 28800.0}, caller_limit_seconds=28800.0)
    stopped_run(state, ceiling, outcome="interrupted", interruption_cause="ceiling")
    monkeypatch.setattr(work, "_read_policy_state", lambda *a, **k: state)
    monkeypatch.setattr(work, "_capture_policy_snapshot", lambda *a, **k: None)
    capsys.readouterr()
    assert direct(holder, "check-in") == 0
    out = capsys.readouterr().out
    assert out.startswith(f"check-in for o/r#5, builder {ceiling}\n")
    assert "no lease: launched before the lease, under a fixed limit of 8h00m" in out
    # Renewing it is still refused: it has no lease.
    assert lease_refusal(holder) == "launch-has-no-lease"


def test_1045_a_wait_started_after_the_builders_end_names_the_decision(tmp_path, launcher):
    clock = Clock(T0)
    builder = leased_builder(clock, launcher())
    builder.complete("interrupted", "lease-lapsed")
    builder.crash()
    code, out = watch(clock, tmp_path / "check-ins.jsonl")
    assert code == 0 and "no launched builder of o/r#5 is running" in out
    assert "read the decision once: python -B" in out and " wait " not in out.split("read the decision once:")[1]


def test_1045_a_pre_lease_wait_keeps_its_bound_and_ends_at_no_check_in(tmp_path, launcher):
    clock = Clock(T0)
    Builder(clock, launcher(), launched=T0 - timedelta(seconds=28800 - 100))
    code, out = watch(clock, tmp_path / "check-ins.jsonl")
    assert code == 0 and "the builder's limit has passed" in out and "check-in is due" not in out


def test_1045_a_check_in_counts_the_progress_since_its_launch_began(tmp_path):
    from types import SimpleNamespace
    started = START + timedelta(minutes=10)
    launch = SimpleNamespace(builder_started=started, started=started, run={}, request={"root": str(tmp_path / "gone")})
    state = SimpleNamespace(issue_comments=[{"id": 1, "created_at": (START + timedelta(minutes=5)).isoformat()},
                                            {"id": 2, "created_at": (START + timedelta(minutes=20)).isoformat()}],
                            pr=None)
    reports = [{"comment": 1, "counts": True}, {"comment": 2, "counts": True}, {"comment": 2, "counts": False}]
    progress = work._progress_since(state, launch, reports)
    # Only the report posted after the launch's start counts; with no head to read, the commits stay unread.
    assert (progress["checks"], progress["commits"]) == (1, None)
    text = check_in.compose({"work": "o/r#5", "dispatch": "d" * 32, "lease_seconds": 7200, "progress": progress},
                            [], "passing", [])
    assert "since this launch began at " in text and "(UTC): commits unread, 1 check report(s) posted" in text
