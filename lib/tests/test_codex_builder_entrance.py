"""The entrance's side of a launched Codex builder, proven from records: the launcher command each of a builder's
four launches composes, its own checks' identity and staffing, its stops and lease, the model its log names, and
its reviewer's decisions in the release report.

No test here starts a program: the launcher is a recorded command, and its records are written as it writes them.
Design: lib/DESIGN.md#a-codex-builder
"""
from __future__ import annotations

from datetime import timedelta
import json
from pathlib import Path
import socket
import sys
import uuid

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import handoff  # noqa: E402
import launch_tree  # noqa: E402
import lease  # noqa: E402
import route_report  # noqa: E402
import run_lifecycle as lifecycle  # noqa: E402
import work  # noqa: E402
from test_handoff_stage import HOLDER_SESSION, quiet_report, stored  # noqa: E402,F401 - fixture
from test_route import MECHANICAL, PLANNED, RULES, START, WORK, post, readiness_record, with_pull_request  # noqa: E402

THREAD = "0199a213-81c0-7800-8aa1-bbab2a035a53"
CODEX = Path(sys.executable)  # A file the holder names as Codex's executable; only the launcher would run it.
# A launcher that has ended: the pid is one no process holds, on this host.
ENDED_LAUNCHER = {"pid": 2 ** 31 - 4, "host": socket.gethostname(), "birth": "ended"}


def codex_stretch(state, minutes, *, run=None, vendor="codex", **fields):
    """A stretch bundle of VENDOR written as the launcher writes one, with RUN as its run record where given."""
    dispatch = uuid.uuid4().hex
    request = work.records.request_record(
        dispatch_id=dispatch, work=WORK, stage="stretch", settings_source="fixture", settings_scope="implementer",
        vendor=vendor, model="gpt-fixture", effort="high", continuity="fresh", permission_boundary="fixture",
        root=None, now=START + timedelta(minutes=minutes))
    request.update(fields)
    output = state.record_root / f"stretch-{dispatch}" / "result.md"
    output.parent.mkdir(parents=True)
    work.records.write_json(work.records.sidecar(output, ".request.json"), request)
    if run is not None:
        work.records.write_json(work.records.sidecar(output, ".run.json"), {
            "schema_version": work.records.SCHEMA_VERSION, "dispatch_id": dispatch, **run})
    return dispatch, output


def stopped_codex(state, tmp_path, *, session=THREAD, **run):
    """A completed launched Codex stretch whose run observed SESSION, the thread it started, and ended."""
    return codex_stretch(state, 5, root=str(tmp_path / "implementation"), lineage_branch="tradecraft/5-fixture",
                         holder_session_id=HOLDER_SESSION, handoff={"lease": lease.block()}, run={
                             "outcome": "success", "actual_vendor": "codex",
                             "attempts": [{"observed": {"session_id": session}}],
                             "completed_at": (START + timedelta(minutes=6)).isoformat(), **run})[0]


@pytest.fixture()
def launches(monkeypatch):
    """Each launcher command the entrance composes, answered with the request record and pointer the launcher
    writes first, so the entrance returns as it does once a real launcher has written them; nothing is started."""
    commands = []
    monkeypatch.setattr(work, "_stretch_launcher", lambda: ["LAUNCHER"])

    def spawn(command, **_kwargs):
        argv = command[command.index("LAUNCHER") + 1:]
        commands.append(argv)

        def option(name):
            return argv[argv.index(name) + 1] if name in argv else None
        output, dispatch = Path(option("--output")), uuid.uuid4().hex
        request = work.records.request_record(
            dispatch_id=dispatch, work=option("--work"), stage="stretch", settings_source=option("--settings-source"),
            settings_scope="implementer", vendor=option("--vendor"), model=option("--model") or "default",
            effort=option("--effort") or "default", continuity="resume" if option("--resume") else "fresh",
            permission_boundary="fixture", root=Path(option("--root")), requested_session_id=option("--resume"))
        request["handoff"] = json.loads(Path(option("--lifecycle-input")).read_bytes())["handoff"]
        request_path = work.records.sidecar(output, ".request.json")
        work.records.write_json(request_path, request)
        launch_tree.write_pointer(work.records.default_record_root(), dispatch_id=dispatch, work=option("--work"),
                                  request=request_path, run=work.records.sidecar(output, ".run.json"),
                                  session_id=option("--resume"), launcher=ENDED_LAUNCHER,
                                  root=Path(option("--root")), vendor=option("--vendor"))
    monkeypatch.setattr(work.detached, "spawn", spawn)
    return commands


def handoff_args(tmp_path, *extra):
    args = work.parser().parse_args(["run", "handoff", "--repo", "o/r", "--issue", "5", "--root",
                                     str(tmp_path / "holder"), "--holder-session-id", HOLDER_SESSION,
                                     "--codex", str(CODEX), *extra])
    return args


def option(argv, name):
    return argv[argv.index(name) + 1] if name in argv else None


def launched_as_codex(argv, resume):
    """The launcher command a launched Codex builder's launch composes: Codex, its executable, and RESUME."""
    assert option(argv, "--vendor") == "codex" and option(argv, "--codex") == str(CODEX)
    assert "--claude" not in argv and option(argv, "--stage") == "stretch"
    assert option(argv, "--resume") == resume and option(argv, "--lease-seconds") == f"{lease.LEASE_SECONDS:g}"


def nothing_to_paste(out):
    assert "to paste follows" not in out and launch_tree.DISPATCH_VARIABLE not in out


def test_1042_a_codex_machines_fresh_handoff_composes_a_codex_launch(tmp_path, monkeypatch, quiet_report, launches,
                                                                     capsys):
    state = stored(tmp_path, *PLANNED)
    state.holder_root = tmp_path / "holder"
    monkeypatch.setattr(work, "_handoff_tree", lambda *_a: (tmp_path / "implementation", "tradecraft/5-fixture",
                                                            None))
    store = work.records.default_record_root()
    plan = work._handoff_launch_plan(state, None)
    assert (plan["started_by"], plan["vendor"]) == ("launch", "codex")
    assert work._execute_handoff_held(state, handoff_args(tmp_path), state.holder_root, store) == 0
    [argv] = launches
    launched_as_codex(argv, None)
    assert (option(argv, "--model"), option(argv, "--effort")) == (str(plan["model"]), plan["effort"])
    out = capsys.readouterr().out
    nothing_to_paste(out)
    assert json.loads(out.strip().splitlines()[-1])["started_by"] == "launch"
    # The text a launched Codex builder is handed is the launched text: no section for a session of the owner's.
    sent = Path(option(argv, "--dispatch")).read_bytes()
    assert sent == work.compose_handoff_for(state, branch="tradecraft/5-fixture", holder_root=state.holder_root,
                                            plugin_root=LIB.parent, notify=None, floor_command=None)
    assert b"## Where you work" not in sent and b'"started_by": "launch"' in sent


def test_1042_a_launched_codex_builder_takes_no_fixed_limit(tmp_path, monkeypatch, quiet_report, launches):
    state = stored(tmp_path, *PLANNED)
    monkeypatch.setattr(work, "_handoff_tree", lambda *_a: pytest.fail("made a tree"))
    with pytest.raises(work.HandoffRefused) as caught:
        work._execute_handoff_held(state, handoff_args(tmp_path, "--timeout-seconds", "3600"), tmp_path,
                                   work.records.default_record_root())
    assert caught.value.code == "stretch-is-leased" and launches == []


def test_1042_a_stopped_codex_builder_resumes_on_the_thread_its_launch_observed(
        tmp_path, quiet_report, launches, capsys):
    state = with_pull_request(stored(tmp_path, *PLANNED))
    stopped = stopped_codex(state, tmp_path)
    assert work._builder_route_decision(state).stage == "stretch-stopped"
    args = handoff_args(tmp_path, "--resume-reason", "it was progressing: two commits since its launch began")
    assert work._execute_handoff_held(state, args, tmp_path / "holder", work.records.default_record_root()) == 0
    [argv] = launches
    launched_as_codex(argv, THREAD)
    nothing_to_paste(capsys.readouterr().out)
    handed = json.loads(Path(option(argv, "--lifecycle-input")).read_bytes())["handoff"]
    assert handed["resume_of"] == stopped and "recovery_restart_reason" not in handed


def test_1042_a_codex_builder_that_died_before_its_thread_restarts_fresh_and_says_so(
        tmp_path, quiet_report, launches, capsys):
    state = with_pull_request(stored(tmp_path, *PLANNED))
    stopped = stopped_codex(state, tmp_path, session=None, outcome="error", lifecycle="completed",
                            session_identity={}, launcher_process=ENDED_LAUNCHER)
    args = handoff_args(tmp_path, "--resume-reason", "it died at startup")
    assert work._execute_handoff_held(state, args, tmp_path / "holder", work.records.default_record_root()) == 0
    [argv] = launches
    launched_as_codex(argv, None)
    nothing_to_paste(capsys.readouterr().out)
    handed = json.loads(Path(option(argv, "--lifecycle-input")).read_bytes())
    assert handed["recovery_restart_reason"] == "it died at startup"
    assert handed["handoff"]["resume_of"] == stopped and handed["handoff"]["recovery_restart_bundle"]


@pytest.mark.parametrize("key", ["send_back", "catch_up_resume"])
def test_1042_a_ready_codex_builder_is_sent_back_or_caught_up_on_its_own_thread(
        tmp_path, quiet_report, launches, capsys, key):
    state = with_pull_request(stored(tmp_path, *PLANNED))
    stopped = stopped_codex(state, tmp_path)
    stage = "send-back" if key == "send_back" else "catch-up"
    args = work.parser().parse_args(["run", stage, "--repo", "o/r", "--issue", "5", "--root",
                                     str(tmp_path / "holder"), "--codex", str(CODEX)])
    assert work._resume_ready_builder(state, args, b"Answer the point.\n", key, {"base": None}) == 0
    [argv] = launches
    launched_as_codex(argv, THREAD)
    nothing_to_paste(capsys.readouterr().out)
    handed = json.loads(Path(option(argv, "--lifecycle-input")).read_bytes())["handoff"]
    assert handed["resume_of"] == stopped and key in handed


def test_1042_a_by_hand_codex_builder_is_resumed_by_hand_and_starts_nothing(tmp_path, quiet_report, launches,
                                                                           capsys):
    # --by-hand is unchanged: a hand-started record's resume reopens it and prints the text.
    state = with_pull_request(stored(tmp_path, *PLANNED))
    launch_tree.write_hand_record(work.records.default_record_root(), work=WORK, vendor="codex", model="m",
                                  handoff={"dispatch": "b" * 32, "holder_session_id": HOLDER_SESSION})
    args = work.parser().parse_args(["run", "send-back", "--repo", "o/r", "--issue", "5", "--root",
                                     str(tmp_path / "holder")])
    assert work._resume_ready_builder(state, args, b"Answer the point.\n", "send_back", {"base": None}) == 0
    assert launches == [] and "to paste follows" in capsys.readouterr().out


# --- A Codex builder's own checks -------------------------------------------------------------------------------

def codex_pointer(tmp_path, *, work_value=WORK, dispatch="c" * 32, request=None):
    return {"dispatch_id": dispatch, "work": work_value, "session_id": THREAD, "vendor": "codex",
            "root": str(tmp_path / "implementation"), "request": str(request or tmp_path / "r.request.json")}


@pytest.fixture()
def held(monkeypatch, tmp_path):
    """The tree check, given as a value: which launch holds this process."""
    holding = {"value": launch_tree.Holding("held", codex_pointer(tmp_path))}
    monkeypatch.setattr(launch_tree, "stretch_holding", lambda _store: holding["value"])
    for name in (*launch_tree.VARIABLES, "CLAUDE_CODE_SESSION_ID"):
        monkeypatch.delenv(name, raising=False)
    return holding


def cold_reader_args(tmp_path):
    return work.parser().parse_args(["run", "cold-reader", "--repo", "o/r", "--issue", "5", "--root",
                                     str(tmp_path / "holder")])


def refusal(args):
    with pytest.raises(work.BuilderRefused) as caught:
        work._builder_identity(args)
    return caught.value.code


@pytest.mark.parametrize("inherited", [None, HOLDER_SESSION])
def test_1042_a_codex_builders_own_check_runs_in_builder_mode_without_comparing_a_session(
        tmp_path, monkeypatch, held, inherited):
    monkeypatch.setenv(launch_tree.DISPATCH_VARIABLE, "c" * 32)
    if inherited:
        # The holder's session variable reaches Codex's commands through the launcher, and is not compared.
        monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", inherited)
    work.write_registry({"schema_version": 1, "worktrees": [
        {"root": str(tmp_path / "implementation"), "holder_root": str(tmp_path / "holder"), "instalment": None}]})
    args = cold_reader_args(tmp_path)
    token = work._enter_builder_mode(args)
    try:
        builder = work.builder_mode()
        assert builder["dispatch_id"] == "c" * 32 and builder["session_id"] == THREAD
        assert (builder["identity"], builder["vendor"], builder["session_compared"]) == ("declared", "codex", False)
        assert builder["session_not_compared_reason"] == launch_tree.SESSION_NOT_COMPARED
    finally:
        work._BUILDER.reset(token)


def test_1042_a_call_outside_a_codex_builders_tree_or_naming_another_works_launch_is_refused(
        tmp_path, monkeypatch, held):
    monkeypatch.setenv(launch_tree.DISPATCH_VARIABLE, "c" * 32)
    held["value"] = launch_tree.Holding("none")
    assert refusal(cold_reader_args(tmp_path)) == "builder-identity-unproved"
    # The tree holding the call is another work's launch, though the variable names it.
    held["value"] = launch_tree.Holding("held", codex_pointer(tmp_path, work_value="o/r#6"))
    assert refusal(cold_reader_args(tmp_path)) == "builder-identity-unproved"
    # The variable names a launch other than the one whose tree holds the call.
    held["value"] = launch_tree.Holding("held", codex_pointer(tmp_path))
    monkeypatch.setenv(launch_tree.DISPATCH_VARIABLE, "d" * 32)
    assert refusal(cold_reader_args(tmp_path)) == "builder-identity-unproved"


def test_1042_a_check_a_codex_builder_launches_is_staffed_against_codex_from_its_request(tmp_path):
    request = tmp_path / "r.request.json"
    request.write_bytes(json.dumps(work.records.request_record(
        dispatch_id="c" * 32, work=WORK, stage="stretch", settings_source="fixture", settings_scope="implementer",
        vendor="codex", model="gpt-fixture", effort="high", continuity="fresh", permission_boundary="fixture",
        root=None)).encode("utf-8"))
    builder = {"role": "builder", **codex_pointer(tmp_path, request=request)}
    vendor, source = work._holding_launch_vendor(builder)
    assert vendor == "codex" and str(request) in source
    assert not work._declared_builder(builder)
    # Observed, not declared: no declared source, and a Claude seat is cross-vendor against it.
    assert work._seat_staffing(builder, vendor, "claude", None) == ("codex", [])
    assert work.dispatch_seat.fallback_plan("claude", vendor, "read")["unavailable_reason"] != (
        "primary and comparison vendor are the same; no second attempt")
    assert work.dispatch_seat.fallback_plan("codex", vendor, "read")["unavailable_reason"] == (
        "primary and comparison vendor are the same; no second attempt")


# --- Its stops and its lease ------------------------------------------------------------------------------------

def decided(state):
    made = work.decide(state, RULES)
    return made.stage, made.reason, json.loads(made.detail)


def test_1042_a_request_that_reached_the_launcher_reads_as_the_builders_own_stop(tmp_path):
    state = with_pull_request(stored(tmp_path, MECHANICAL))
    codex_stretch(state, 5, handoff={"lease": lease.block()}, run={
        "outcome": "error", "actual_vendor": "codex", "completed_at": (START + timedelta(minutes=9)).isoformat(),
        "launcher_reached_request": "item/tool/requestUserInput"})
    stage, reason, detail = decided(state)
    assert (stage, reason) == ("stretch-stopped", "launcher-reached-request")
    assert detail["request"] == "item/tool/requestUserInput" and "item/tool/requestUserInput" in detail["detail"]
    assert detail["way_on"] == work.HOLDER_RESTART_WAY
    # Nothing in it reads as a stop that waits on the owner, or as a lease the holder ended.
    assert "owner" not in detail["detail"] and "lease" not in detail["detail"]
    assert reason in work.BUILDER_MODE_REASONS and handoff.ANSWERS[reason] == "stop"


def test_1042_a_codex_builders_ready_record_outranks_the_request_that_ended_its_turn(tmp_path):
    state = with_pull_request(stored(tmp_path, MECHANICAL))
    builder, _output = codex_stretch(state, 5, handoff={"lease": lease.block()}, run={
        "outcome": "error", "actual_vendor": "codex", "completed_at": (START + timedelta(minutes=9)).isoformat(),
        "launcher_reached_request": "item/tool/requestUserInput"})
    post(state, readiness_record(builder), 30)
    assert decided(state)[1] != "launcher-reached-request"


def test_1042_a_codex_builder_whose_lease_ended_reads_stretch_stopped(tmp_path):
    state = with_pull_request(stored(tmp_path, MECHANICAL))
    codex_stretch(state, 5, handoff={"lease": lease.block()}, run={
        "outcome": "interrupted", "actual_vendor": "codex", "interruption_cause": "lease-ended",
        "lease_ended_reason": "work off the brief", "completed_at": (START + timedelta(minutes=9)).isoformat()})
    stage, reason, detail = decided(state)
    assert (stage, reason, detail["way_on"]) == ("stretch-stopped", "lease-ended", work.OWNER_DIRECTION_WAY)


def test_1042_a_live_codex_builders_lease_is_renewed_and_one_check_in_row_written(tmp_path, capsys):
    store = work.records.default_record_root()
    dispatch = uuid.uuid4().hex
    request = work.records.request_record(
        dispatch_id=dispatch, work=WORK, stage="stretch", settings_source="fixture", settings_scope="implementer",
        vendor="codex", model="gpt-fixture", effort="high", continuity="fresh", permission_boundary="fixture",
        root=None)
    request["handoff"] = {"lease": lease.block()}
    output = store / f"stretch-{dispatch}" / "result.md"
    output.parent.mkdir(parents=True)
    request_path = work.records.sidecar(output, ".request.json")
    work.records.write_json(request_path, request)
    # Its launcher is this process, which lives, and its run is under way.
    launch_tree.write_pointer(store, dispatch_id=dispatch, work=WORK, request=request_path,
                              run=work.records.sidecar(output, ".run.json"), session_id=THREAD,
                              launcher=lifecycle.process_identity(), root=tmp_path, vendor="codex")
    args = work.parser().parse_args(["lease", "renew", "--reason", "healthy: two commits since it began",
                                     "--repo", "o/r", "--issue", "5", "--root", str(tmp_path),
                                     "--holder-session-id", HOLDER_SESSION])
    assert work._lease_command(args) == 0
    written = lease.read(lease.path_for(request_path))
    assert (written["action"], written["sequence"]) == ("renew", 1)
    [row] = lease.rows(lease.check_in_record("o/r", 5))
    assert (row["kind"], row["action"], row["dispatch"]) == ("lease", "renew", dispatch)
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["status"] == "written"


# --- What its log and its reviewer say --------------------------------------------------------------------------

def codex_log_run(tmp_path, lines, form="codex-app-server-v2"):
    run_path = tmp_path / "bundle" / "result.run.json"
    run_path.parent.mkdir(parents=True)
    log = run_path.with_name("result.codex.stdout.log")
    log.write_bytes(b"".join(json.dumps(line).encode("utf-8") + b"\n" for line in lines))
    run_path.write_bytes(json.dumps({"attempts": [{"source_format": form, "stdout": str(log)}]}).encode("utf-8"))
    return run_path


PAYLOAD = {"builder": {"vendor": "codex", "model": "gpt-declared", "started_by": "launch", "usage_log": None}}
STARTED = {"id": 2, "result": {"thread": {"id": THREAD}, "model": "gpt-6.2-sol"}}


def test_1042_a_launched_codex_builders_model_is_read_from_its_stream(tmp_path):
    request = {"requested": {"vendor": "codex", "model": "gpt-declared"}}
    read = work._readiness_vendor_model(PAYLOAD, request, codex_log_run(tmp_path, [
        {"id": 1, "result": {"userAgent": "codex"}}, STARTED,
        {"method": "item/completed", "params": {"item": {"id": "a", "type": "agentMessage", "text": "done"}}}]))
    assert (read["source"], read["vendor"], read["model"]) == ("observed", "codex", "gpt-6.2-sol")
    assert read["declared_differs"] == {"vendor": "codex", "model": "gpt-declared"}


def test_1042_a_codex_stream_that_names_no_model_leaves_the_declared_pair_with_its_reason(tmp_path):
    request = {"requested": {"vendor": "codex", "model": "gpt-declared"}}
    read = work._readiness_vendor_model(PAYLOAD, request, codex_log_run(tmp_path, [
        {"id": 2, "result": {"thread": {"id": THREAD}}}, {"method": "turn/completed", "params": {}}]))
    assert (read["source"], read["model"], read["log"]) == ("declared", "gpt-declared", "unreadable")
    assert read["reason"] == "the launch's Codex stream names no model"


DECISIONS = [
    {"status": "approved", "risk": "low", "at": "2026-12-01T10:00:00+00:00", "target": "call_1",
     "command": "gh pr view 7"},
    {"status": "declined", "risk": "high", "at": "2026-12-01T10:05:00+00:00", "target": "call_2",
     "command": "git push --force origin HEAD"},
    {"status": "approved", "risk": "medium", "at": "2026-12-01T10:06:00+00:00", "target": "call_3",
     "command": "python -B lib/work.py run cold-reader"},
]


def test_1042_the_release_report_counts_codex_reviewer_approvals_and_lists_each_decline(tmp_path):
    state = stored(tmp_path, MECHANICAL)
    first, _ = codex_stretch(state, 5, run={"reviewer_decisions": DECISIONS[:2]})
    codex_stretch(state, 30, run={"reviewer_decisions": DECISIONS[2:]}, handoff={"resume_of": first})
    rows = lifecycle.launch_bundles(state.record_root, WORK, {"stretch"})
    read = route_report.codex_reviewer(work._codex_reviewer_launches(rows))
    assert read["approvals"] == 2 and read["unread"] == []
    assert read["declines"] == [{"dispatch": first, **DECISIONS[1]}]
    assert "approved 2 step(s) and declined 1" in read["rendered"]
    assert "git push --force origin HEAD" in read["rendered"] and "(high risk)" in read["rendered"]
    assert route_report.builder_route(codex_reviewer=read)["codex_reviewer"] == read


def test_1042_no_codex_reviewer_is_reported_for_a_claude_or_hand_started_builder(tmp_path):
    state = stored(tmp_path, MECHANICAL)
    codex_stretch(state, 5, vendor="claude", run={})
    codex_stretch(state, 30, started_by="hand", run={})
    rows = lifecycle.launch_bundles(state.record_root, WORK, {"stretch"})
    assert route_report.codex_reviewer(work._codex_reviewer_launches(rows)) is None
    # A launched Codex launch whose run record carries no decisions is named, not counted as none declined.
    dispatch, _ = codex_stretch(state, 60, run={})
    rows = lifecycle.launch_bundles(state.record_root, WORK, {"stretch"})
    read = route_report.codex_reviewer(work._codex_reviewer_launches(rows))
    assert (read["approvals"], read["declines"], read["unread"]) == (0, [], [dispatch])
