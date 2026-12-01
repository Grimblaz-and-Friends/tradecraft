"""run handoff: the holder hands a builder-route change to its builder, launched or started by hand."""

from __future__ import annotations

from datetime import timedelta
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import work  # noqa: E402
from test_route import MECHANICAL, PLANNED, RULES, fixture, launch, route_marker  # noqa: E402

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_1011_a_relay_change_is_refused_route_is_relay_with_or_without_a_dispatch": 15,
    "test_1011_a_plan_lane_with_no_settled_plan_is_refused": 14,
    "test_1011_a_live_builder_refuses_another_handoff": 16,
    "test_1011_a_spent_handoff_is_refused": 14,
    "test_1011_a_hand_started_builder_is_recorded_printed_and_ended": 41,
    "test_1042_a_codex_machine_handoff_launches_the_builder": 72,
    "test_1011_a_claude_builder_is_launched_detached_and_the_holder_waits_for_it": 42,
    "test_1011_a_launcher_that_does_not_start_takes_the_tree_it_was_given_away": 51,
    "test_1011_a_handoff_after_the_pull_request_opened_names_it_to_the_launcher": 40,
    "test_1011_an_error_after_the_launcher_started_keeps_the_builders_tree": 41,
    "test_1011_a_stopped_hand_started_builder_resumes_only_by_the_holders_reason": 42,
    "test_the_holders_bare_remote_is_made_with_the_callers_git_locators_stripped": 14,
    "test_a_mechanical_change_hands_off_without_a_plan_and_with_a_reader_per_row": 39,
    "test_a_handoff_preview_prints_the_text_and_makes_nothing": 14,
    "test_the_preview_is_the_text_the_handoff_then_hands_and_the_launch_plan_the_decision_names": 40,
    "test_a_launched_stretch_records_the_source_that_chose_its_vendor": 41,
    "test_1045_a_launched_handoff_takes_no_fixed_limit_and_refuses_one_before_anything_is_made": 17,
    "test_1045_a_resume_of_a_launch_from_before_the_lease_runs_under_its_own_lease": 14,
}


HOLDER_SESSION = "holder-session"
STUB = r'''
import json, sys, time, uuid
from pathlib import Path
sys.path.insert(0, {lib!r})
import dispatch_record as records
import launch_tree
import run_lifecycle as lifecycle
arguments = sys.argv[1:]
def option(name):
    return arguments[arguments.index(name) + 1]
output = Path(option("--output"))
(output.parent / "argv.json").write_text(json.dumps(arguments), encoding="utf-8")
if {fail!r}:
    print("stub launcher refuses", file=sys.stderr)
    raise SystemExit(3)
metadata = json.loads(Path(option("--lifecycle-input")).read_bytes())
dispatch_id = uuid.uuid4().hex
request = records.request_record(
    dispatch_id=dispatch_id, work=option("--work"), stage="stretch", settings_source=option("--settings-source"),
    settings_scope="implementer", vendor="claude", model="stub", effort="stub",
    continuity="resume" if "--resume" in arguments else "fresh", permission_boundary="stub",
    root=Path(option("--root")), requested_session_id=option("--resume") if "--resume" in arguments else None)
request.update(handoff=metadata["handoff"], lineage_branch=option("--lineage-branch"),
               caller_limit_seconds=float(option("--lease-seconds" if "--lease-seconds" in arguments
                                                 else "--timeout-seconds")))
print("implementer: window " + json.dumps({{"latest_return_at": "stub"}}), flush=True)
request_path = records.sidecar(output, ".request.json")
records.write_json(request_path, request)
launch_tree.write_pointer(records.default_record_root(), dispatch_id=dispatch_id, work=option("--work"),
                          request=request_path, run=records.sidecar(output, ".run.json"),
                          session_id="stub-session", launcher=lifecycle.process_identity(),
                          root=Path(option("--root")))
time.sleep(60)
'''


# A caller's own repository variables would point git away from the fixture's.
GIT_LOCATORS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_COMMON_DIR")


def without_git_locators():
    return {key: value for key, value in os.environ.items() if key not in GIT_LOCATORS}


def git(root, *arguments):
    return subprocess.run(["git", "-C", str(root), *arguments], stdin=subprocess.DEVNULL, env=without_git_locators(),
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout.decode().strip()


@pytest.fixture()
def holder(tmp_path):
    """A holder checkout with its change-proof policy, published to a bare remote."""
    root = tmp_path / "holder"
    root.mkdir()
    git(root, "init", "-q")
    (root / ".gitignore").write_text(".claude/worktrees/\n", encoding="utf-8")
    (root / ".github").mkdir()
    (root / ".github" / "change-proof.json").write_text(json.dumps(RULES), encoding="utf-8")
    git(root, "add", ".")
    git(root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com", "commit", "-qm", "fixture")
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True, stdin=subprocess.DEVNULL,
                   env=without_git_locators(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    git(root, "remote", "add", "origin", str(remote))
    git(root, "push", "-q", "--set-upstream", "origin", "HEAD")
    return root


@pytest.fixture()
def quiet_report(monkeypatch):
    monkeypatch.setattr(work, "_evaluate_reach", lambda state: None)
    monkeypatch.setattr(work, "_implementer_environments", lambda state: None)
    monkeypatch.setattr(work, "_evaluate_launch_findings", lambda state: {"status": "clear"})
    monkeypatch.setattr(work, "_github_write_report", lambda state: None)


class NoTransport:
    def __getattr__(self, name):
        raise AssertionError(f"read GitHub ({name})")


def stored(tmp_path, *texts):
    state = fixture(tmp_path, *texts)
    state.record_root = work.records.default_record_root()
    state.version_obligation = {}
    return state


def run(monkeypatch, holder, state, stage="handoff", *extra):
    monkeypatch.setattr(work, "_read_policy_state", lambda *a, **k: state)
    monkeypatch.setattr(work, "_capture_policy_snapshot", lambda *a, **k: None)
    args = work.parser().parse_args(["run", stage, "--repo", "o/r", "--issue", "5", "--root", str(holder),
                                     "--holder-session-id", HOLDER_SESSION, *extra])
    return work.run(args, transport=NoTransport(), executor=lambda *a, **k: pytest.fail("launched"))


def refused(monkeypatch, holder, state, *extra, stage="handoff"):
    with pytest.raises(work.RouteRefused) as caught:
        run(monkeypatch, holder, state, stage, *extra)
    assert str(caught.value).startswith(caught.value.code + ": ")
    return caught.value.code


def nothing_made(holder):
    assert not (holder / ".claude" / "worktrees").exists() or not any((holder / ".claude" / "worktrees").iterdir())
    assert git(holder, "branch", "--list", "tradecraft/*") == ""
    registry = work.registry_path()
    assert not registry.exists() or json.loads(registry.read_bytes())["worktrees"] == []


def no_bundle():
    store = work.records.default_record_root()
    locks = store / "handoff-locks"
    # The handoff's lock folder is no bundle, but a lock left in it after the run returned would be.
    return not store.exists() or not ([path for path in store.glob("handoff-*") if path != locks]
                                      or (locks.exists() and list(locks.iterdir())))


@pytest.fixture()
def no_spawn(monkeypatch):
    monkeypatch.setattr(work.detached, "spawn", lambda *a, **k: pytest.fail("started a process"))


@pytest.fixture()
def stub(tmp_path, monkeypatch):
    """A stand-in launcher that writes its request record and pointer, then sleeps; killed after the test."""
    def make(fail=False):
        script = tmp_path / ("stub-fail.py" if fail else "stub.py")
        script.write_text(STUB.format(lib=str(LIB), fail=fail), encoding="utf-8")
        monkeypatch.setattr(work, "_stretch_launcher", lambda: [sys.executable, "-B", str(script)])
        return script
    yield make
    for pointer in work.launch_tree.pointer_directory(work.records.default_record_root()).glob("*.json"):
        process = json.loads(pointer.read_bytes()).get("launcher_process") or {}
        if process.get("pid"):
            try:
                os.kill(process["pid"], signal.SIGTERM)
            except OSError:
                pass


def test_1011_a_relay_change_is_refused_route_is_relay_with_or_without_a_dispatch(
        tmp_path, monkeypatch, holder, quiet_report, no_spawn):
    state = stored(tmp_path, MECHANICAL, route_marker("relay"))
    assert refused(monkeypatch, holder, state) == "route-is-relay"
    written = tmp_path / "dispatch.txt"
    written.write_text("the holder's own handoff\n", encoding="utf-8")
    assert refused(monkeypatch, holder, state, "--dispatch", str(written)) == "route-is-relay"
    nothing_made(holder)
    assert no_bundle()


def test_1011_a_plan_lane_with_no_settled_plan_is_refused(tmp_path, monkeypatch, holder, quiet_report, no_spawn):
    state = stored(tmp_path, MECHANICAL.replace("mechanical", "connected"), route_marker("builder"))
    assert refused(monkeypatch, holder, state) == "plan-unsettled"
    nothing_made(holder)
    assert no_bundle()


def test_1011_a_live_builder_refuses_another_handoff(tmp_path, monkeypatch, holder, quiet_report, no_spawn):
    state = stored(tmp_path, *PLANNED)
    # The launcher is a live child, so this process isn't inside the launch's tree on POSIX.
    child = subprocess.Popen([sys.executable, "-B", "-c", "import time; time.sleep(120)"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        store = work.records.default_record_root()
        output = store / "stretch-live" / "result.md"
        output.parent.mkdir(parents=True)
        request = work.records.sidecar(output, ".request.json")
        work.records.write_json(request, work.records.request_record(
            dispatch_id="a" * 32, work="o/r#5", stage="stretch", settings_source="fixture launch",
            settings_scope="this stretch launch", vendor="claude", model="m", effort="e",
            continuity="fresh", permission_boundary="fixture boundary", root=tmp_path / "implementation"))
        work.launch_tree.write_pointer(
            store, dispatch_id="a" * 32, work="o/r#5", request=request, run=work.records.sidecar(output, ".run.json"),
            session_id="s", launcher=work.lifecycle.process_identity(child.pid), root=tmp_path / "implementation")
        _live_builder_refusals(monkeypatch, holder, state)
    finally:
        child.kill()
        child.wait()


def _live_builder_refusals(monkeypatch, holder, state):
    assert refused(monkeypatch, holder, state) == "builder-live"
    assert refused(monkeypatch, holder, state, "--ended-reason", "gone") == "ended-reason-is-for-a-hand-record"
    nothing_made(holder)
    assert no_bundle()


def test_1011_a_spent_handoff_is_refused(tmp_path, monkeypatch, holder, quiet_report, no_spawn):
    state = stored(tmp_path, *PLANNED)
    launch(state, "stretch", 5)
    assert refused(monkeypatch, holder, state) == "handoff-spent"
    nothing_made(holder)


def test_1045_a_launched_handoff_takes_no_fixed_limit_and_refuses_one_before_anything_is_made(
        tmp_path, monkeypatch, holder, quiet_report, no_spawn):
    claude_machine()  # A launched builder of either vendor; test_codex_builder_entrance holds a Codex one to it.
    state = stored(tmp_path, *PLANNED)
    assert refused(monkeypatch, holder, state, "--timeout-seconds", "3600") == "stretch-is-leased"
    assert refused(monkeypatch, holder, state, "--timeout-seconds", "30000", "--budget-override-reason",
                   "long") == "stretch-is-leased"
    assert refused(monkeypatch, holder, state, "--budget-override-reason", "long") == "stretch-is-leased"
    nothing_made(holder)
    # A hand-started builder, which the owner runs, keeps the stretch's limit and its override.
    assert work.DEFAULT_STRETCH_TIMEOUT_SECONDS == 28800
    assert refused(monkeypatch, holder, state, "--by-hand", "gemini:m", "--timeout-seconds",
                   "30000") == "limit-above-default"
    nothing_made(holder)
    with pytest.raises(work.WorkError, match="--budget-override-reason requires"):
        run(monkeypatch, holder, state, "ready-reviewers", "--budget-override-reason", "long")
    with pytest.raises(work.WorkError, match="--by-hand requires run handoff"):
        run(monkeypatch, holder, state, "ready-reviewers", "--by-hand", "gemini:m")


def hand_requests():
    store = work.records.default_record_root()
    return [json.loads(path.read_bytes()) for path in store.rglob("*.request.json")
            if "stretch-hand" in path.parent.name]


def test_1011_a_hand_started_builder_is_recorded_printed_and_ended(
        tmp_path, monkeypatch, holder, quiet_report, no_spawn, capsys):
    state = stored(tmp_path, *PLANNED)
    assert run(monkeypatch, holder, state, "handoff", "--by-hand", "gemini:any-model",
               "--timeout-seconds", "30000", "--budget-override-reason", "a long change") == 0
    out = capsys.readouterr().out
    [request] = hand_requests()
    block = request["handoff"]
    assert request["requested"]["vendor"] == "gemini" and request["requested"]["model"] == "any-model"
    assert block["timeout_seconds"] == 30000 and block["override_reason"] == "a long change"
    assert block["holder_session_id"] == HOLDER_SESSION and block["holder_written"] is False
    assert f"TRADECRAFT_STRETCH_DISPATCH={block['dispatch']}" in out
    assert block["tree"] in out and block["branch"] in out
    assert Path(block["tree"]).is_dir()
    from test_route import post, readiness_record
    post(state, readiness_record(request["dispatch_id"]).split("\n")[0] + "\n\nno record\n", 30)
    unlawful = json.loads(json.loads(work.decide(state, RULES).detail)["if_ended"]["detail"])["invalid"]
    assert [entry["comment"] for entry in unlawful] == [str(state.issue_comments[-1]["id"])] and unlawful[0]["reason"]
    assert refused(monkeypatch, holder, state, stage="use") == "with-builder"
    capsys.readouterr()
    assert run(monkeypatch, holder, state, "handoff", "--ended-reason", "the owner stopped it") == 0
    assert f'"limit_seconds": {work.DEFAULT_STAGE_TIMEOUT_SECONDS}' in capsys.readouterr().out
    state.validated_markers = None
    assert json.loads(work.decide(state, RULES).detail)["invalid"] == unlawful


# The real launcher, started detached as the entrance starts it, with only Codex's executable the tests' stand-in;
# it keeps the command it was given beside its output, as the stub launcher does.
CODEX_LAUNCHER = r'''
import json, sys
from pathlib import Path
sys.path.insert(0, {lib!r})
import dispatch_implementer as implementer
import preflight
arguments = sys.argv[1:]
output = Path(arguments[arguments.index("--output") + 1])
(output.parent / "argv.json").write_text(json.dumps(arguments), encoding="utf-8")
implementer.resolve_command = lambda *_a, **_k: [sys.executable, "-B", {stand_in!r}, "codex", {scenario!r}]
implementer.records.runtime_version = lambda *_a: "codex stand-in"
implementer.policy.discover = lambda *_a, **_k: []
implementer.native_codex.read_config = lambda *_a, **_k: {{}}
implementer.cloud_build.launch_route = lambda *_a: None
raise SystemExit(implementer.main(arguments, started=preflight.process_started()))
'''
CODEX_LAUNCH_SECONDS = 120


def test_1042_a_codex_machine_handoff_launches_the_builder(tmp_path, monkeypatch, holder, quiet_report, capsys):
    # The one whole-run scenario of a Codex builder's launch: it alone proves the entrance's plan, the detached
    # start and the launcher's stretch path join for Codex. Every other Codex check is proven from records.
    monkeypatch.delenv("CODEX_HOME", raising=False)
    stand_in = LIB / "tests" / "seat_cli.py"
    scenario = tmp_path / "codex-scenario.json"
    scenario.write_text(json.dumps({"codex": {"message": "The builder stopped at its first step.\n", "stdout": json.dumps(
        {"type": "turn.completed", "usage": {"input_tokens": 20, "output_tokens": 10}})}}), encoding="utf-8")
    launcher = tmp_path / "codex-launcher.py"
    launcher.write_text(CODEX_LAUNCHER.format(lib=str(LIB), stand_in=str(stand_in), scenario=str(scenario)),
                        encoding="utf-8")
    monkeypatch.setattr(work, "_stretch_launcher", lambda: [sys.executable, "-B", str(launcher)])
    state = stored(tmp_path, *PLANNED)  # No vendor file: the machine's builder is Codex.
    assert run(monkeypatch, holder, state, "handoff", "--codex", str(stand_in)) == 0
    out = capsys.readouterr().out
    assert "to paste follows" not in out and work.launch_tree.DISPATCH_VARIABLE not in out
    assert printed_report(out, "handed-off")["started_by"] == "launch"
    store = work.records.default_record_root()
    [pointer] = [json.loads(path.read_bytes()) for path in work.launch_tree.pointer_directory(store).glob("*.json")]
    [request_path] = list(store.rglob("*.request.json"))
    request = json.loads(request_path.read_bytes())
    assert Path(pointer["request"]) == request_path and pointer["vendor"] == "codex"
    assert (request["stage"], request["requested"]["vendor"]) == ("stretch", "codex")
    assert request.get("started_by") != "hand" and hand_requests() == []
    assert request["handoff"]["lease"] == work.lease.block() and "timeout_seconds" not in request["handoff"]
    argv = json.loads((request_path.parent / "argv.json").read_bytes())
    assert argv[argv.index("--vendor") + 1] == "codex" and argv[argv.index("--codex") + 1] == str(stand_in)
    assert "--claude" not in argv and "--resume" not in argv
    # The stand-in's turn ends; the launch is waited for, so nothing it starts outlives the test.
    run_path = Path(pointer["run"])
    deadline = time.monotonic() + CODEX_LAUNCH_SECONDS
    def completed():
        # The launcher rewrites its run record as it goes, so a read can meet it half-replaced and is tried again.
        try:
            return json.loads(run_path.read_bytes()).get("completed_at")
        except (OSError, ValueError):
            return None
    while not completed():
        if time.monotonic() > deadline:
            os.kill(pointer["launcher_process"]["pid"], signal.SIGTERM)
            pytest.fail(f"the Codex launch did not complete within {CODEX_LAUNCH_SECONDS} seconds")
        time.sleep(0.2)
    assert json.loads(run_path.read_bytes())["actual_vendor"] == "codex"
    # That --by-hand codex:MODEL still records a hand-started builder, prints its text and starts nothing is
    # test_a_mechanical_change_hands_off_without_a_plan_and_with_a_reader_per_row's, at no start of its own here.


def claude_machine():
    path = Path.home() / ".tradecraft" / "implementer-vendor"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("claude\n", encoding="utf-8")


def test_1011_a_claude_builder_is_launched_detached_and_the_holder_waits_for_it(
        tmp_path, monkeypatch, holder, quiet_report, stub, capsys):
    claude_machine()
    stub()
    state = stored(tmp_path, *PLANNED)
    assert run(monkeypatch, holder, state) == 0
    out = capsys.readouterr().out
    pointers = list(work.launch_tree.pointer_directory(work.records.default_record_root()).glob("*.json"))
    [pointer] = [json.loads(path.read_bytes()) for path in pointers]
    assert pointer["dispatch_id"] in out and "implementer: window" in out
    assert work.launch_tree.live_launches(work.records.default_record_root())  # The stub still runs.
    request = json.loads(Path(pointer["request"]).read_bytes())
    assert request["handoff"]["lease"] == work.lease.block() and "timeout_seconds" not in request["handoff"]
    assert request["handoff"]["holder_written"] is False
    assert request["handoff"]["plugin_root"] == str(LIB.parent) and request["handoff"]["holder_root"]
    argv = json.loads((Path(pointer["request"]).parent / "argv.json").read_bytes())
    assert argv[argv.index("--stage") + 1] == "stretch"
    assert argv[argv.index("--holder-session-id") + 1] == HOLDER_SESSION
    assert argv[argv.index("--lease-seconds") + 1] == "7200"
    assert "--timeout-seconds" not in argv and "--limit-declared" not in argv
    assert argv[argv.index("--work") + 1] == "o/r#5"
    state.validated_markers = None
    assert work.decide(state, RULES).stage == "with-builder"
    assert refused(monkeypatch, holder, state, stage="use") == "with-builder"
    assert refused(monkeypatch, holder, state) == "builder-live"


def test_1011_a_launcher_that_does_not_start_takes_the_tree_it_was_given_away(
        tmp_path, monkeypatch, holder, quiet_report, stub):
    claude_machine()
    stub(fail=True)
    state = stored(tmp_path, *PLANNED)
    assert refused(monkeypatch, holder, state) == "launcher-did-not-start"
    nothing_made(holder)
    assert git(holder, "ls-remote", "--heads", "origin", "tradecraft/*") == ""


def test_1011_a_handoff_after_the_pull_request_opened_names_it_to_the_launcher(
        tmp_path, monkeypatch, holder, quiet_report, stub):
    from test_route import with_pull_request
    claude_machine()
    stub()
    assert run(monkeypatch, holder, with_pull_request(stored(tmp_path, *PLANNED))) == 0
    [pointer] = [json.loads(path.read_bytes()) for path in
                 work.launch_tree.pointer_directory(work.records.default_record_root()).glob("*.json")]
    argv = json.loads((Path(pointer["request"]).parent / "argv.json").read_bytes())
    assert argv[argv.index("--lineage-pull-request") + 1] == "7"


def test_1011_an_error_after_the_launcher_started_keeps_the_builders_tree(
        tmp_path, monkeypatch, holder, quiet_report, stub):
    claude_machine()
    stub()
    state = stored(tmp_path, *PLANNED)
    monkeypatch.setattr(work, "_emit_report", lambda *_a, **_k: (_ for _ in ()).throw(BrokenPipeError()))
    with pytest.raises(BrokenPipeError):
        run(monkeypatch, holder, state)
    assert json.loads(work.registry_path().read_bytes())["worktrees"]
    assert git(holder, "branch", "--list", "tradecraft/*") != ""


def test_1011_a_stopped_hand_started_builder_resumes_only_by_the_holders_reason(
        tmp_path, monkeypatch, holder, quiet_report, no_spawn, capsys):
    state = stored(tmp_path, *PLANNED)
    assert run(monkeypatch, holder, state, "handoff", "--by-hand", "gemini:any-model") == 0
    assert run(monkeypatch, holder, state, "handoff", "--ended-reason", "the session closed") == 0
    assert refused(monkeypatch, holder, state) == "handoff-spent"
    capsys.readouterr()
    assert run(monkeypatch, holder, state, "handoff", "--resume-reason", "carry on from the stop") == 0
    out = capsys.readouterr().out
    first, second = sorted(hand_requests(), key=lambda request: request["launched_at"])
    assert second["handoff"]["resume_of"] == first["dispatch_id"]
    assert second["handoff"]["resume_reason"] == "carry on from the stop"
    assert "carry on from the stop" in out and second["dispatch_id"] in out
    report = work._builder_route_report(state)
    assert report["resumes"] == [{"dispatch": second["dispatch_id"], "reason": "carry on from the stop"}]
    assert report["ended"] == [{"dispatch": first["dispatch_id"], "reason": "the session closed"}]
    state.validated_markers = None
    assert work.decide(state, RULES).stage == "with-builder"


def test_the_holders_bare_remote_is_made_with_the_callers_git_locators_stripped(tmp_path, monkeypatch, request):
    elsewhere = tmp_path / "callers.git"
    monkeypatch.setenv("GIT_DIR", str(elsewhere))
    holder = request.getfixturevalue("holder")
    assert (tmp_path / "remote.git" / "HEAD").is_file() and not elsewhere.exists()
    assert git(holder, "ls-remote", "--heads", "origin") != ""


# A mechanical-lane brief of seven rows: no plan is owed, and every row is owed its own reader.
ROWS = MECHANICAL + "\n" + "".join(f"**{number}. Row {number} of the correction.** It holds.\n\n"
                                   for number in range(1, 8))


def test_a_mechanical_change_hands_off_without_a_plan_and_with_a_reader_per_row(
        tmp_path, monkeypatch, holder, quiet_report, no_spawn, capsys):
    state = stored(tmp_path, ROWS)
    assert work.decide(state, RULES).reason == "handoff-due"
    # Started by hand, so the text the builder is handed is printed here.
    assert run(monkeypatch, holder, state, "handoff", "--by-hand", "codex:gpt-hand") == 0
    out = capsys.readouterr().out
    [request] = hand_requests()
    # A Codex machine's handoff launches its builder; --by-hand still records one, prints its text and starts none.
    assert (request["started_by"], request["requested"]["vendor"], request["requested"]["model"]) == (
        "hand", "codex", "gpt-hand")
    assert "work: handoff text for the owner to paste follows\n" in out
    assert request["handoff"]["artifact_comment"] is None
    assert "## The mechanical lane" in out and "## The settled plan" not in out and "--job-from-artifact" not in out
    rows = [line.rsplit(" --row ", 1)[1] for line in out.splitlines() if "run acceptance-criterion" in line]
    assert rows == [str(number) for number in range(1, 8)]


def test_a_handoff_preview_prints_the_text_and_makes_nothing(
        tmp_path, monkeypatch, holder, quiet_report, no_spawn, capsys):
    state = stored(tmp_path, *PLANNED)
    for extra in (("--ended-reason", "x"), ("--resume-reason", "x"), ("--dispatch", str(tmp_path / "text.md"))):
        with pytest.raises(work.WorkError, match="--preview makes nothing"):
            run(monkeypatch, holder, state, "handoff", "--preview", *extra)
    assert run(monkeypatch, holder, state, "handoff", "--preview", "--preflight-cap-seconds", "1200",
               "--preflight-cap-reason", "a long read") == 0
    out = capsys.readouterr().out
    assert "work: handoff text preview follows\n" in out
    assert "## The settled plan" in out.split("work: handoff text preview follows\n", 1)[1]
    nothing_made(holder)
    assert no_bundle() and hand_requests() == []
    store = work.records.default_record_root()
    assert not store.exists() or not list(store.rglob("*.request.json"))
    assert not (store / "handoff-locks").exists()
    # Nor does it write a cap record.
    assert not list(store.parent.rglob("*-handoff-*.json"))


def printed_report(out, status):
    """The entrance's one-line JSON report of STATUS among what a run printed."""
    for line in out.splitlines():
        try:
            report = json.loads(line)
        except ValueError:
            continue
        if isinstance(report, dict) and report.get("status") == status:
            return report
    raise AssertionError(f"no {status} report in {out!r}")


def test_the_preview_is_the_text_the_handoff_then_hands_and_the_launch_plan_the_decision_names(
        tmp_path, monkeypatch, holder, quiet_report, no_spawn, capsys):
    state = stored(tmp_path, *PLANNED)
    due = work.decide(state, RULES)
    assert due.reason == "handoff-due"
    # The read-only entrance names the plan a preview prints before anything is handed off: on a Codex machine, a
    # launch, which a preview test of its own would only start the same programs to show.
    plan = work._handoff_launch_plan(state, None)
    assert due.launch_settings == plan and (plan["started_by"], plan["vendor"]) == ("launch", "codex")
    # Started by hand on the plan's own pair, so the text the preview showed is printed for the owner.
    by_hand = f"{plan['vendor']}:{plan['model']}"
    assert run(monkeypatch, holder, state, "handoff", "--preview", "--by-hand", by_hand) == 0
    report, preview = capsys.readouterr().out.split("work: handoff text preview follows\n", 1)
    assert printed_report(report, "preview")["launch_settings"]["started_by"] == "hand"
    assert run(monkeypatch, holder, state, "handoff", "--by-hand", by_hand) == 0
    pasted = capsys.readouterr().out.split("work: handoff text for the owner to paste follows\n", 1)[1]
    [request] = hand_requests()
    block = request["handoff"]
    assert (request["requested"]["vendor"], request["requested"]["model"]) == (plan["vendor"], plan["model"])
    # Whole words only: the dispatch variable's own name ends in DISPATCH.
    filled = re.sub(r"\b(BRANCH|TREE|DISPATCH)\b",
                    lambda found: block[found.group(1).lower()], preview)
    assert filled.rstrip("\n") == pasted.rstrip("\n") and block["dispatch"] in filled


@pytest.mark.parametrize("override", [None, "<!-- tradecraft:model-override:v1 implementer=claude:custom-model:high -->"])
def test_a_launched_stretch_records_the_source_that_chose_its_vendor(
        tmp_path, monkeypatch, holder, quiet_report, stub, capsys, override):
    claude_machine()
    stub()
    state = stored(tmp_path, *PLANNED, *([override] if override else []))
    _vendor, machine_source = work.dispatch_implementer.read_machine_vendor(None)
    assert run(monkeypatch, holder, state, "handoff", "--preview") == 0
    plan = printed_report(capsys.readouterr().out, "preview")["launch_settings"]
    assert (plan["started_by"], plan["vendor"]) == ("launch", "claude")
    if override:
        # An issue's model-override chooses the builder's model and effort, as it does a relay build's.
        assert plan["sources"]["vendor"].startswith("model-override implementer")
        assert (plan["model"], plan["effort"]) == ("custom-model", "high")
    else:
        assert plan["sources"]["vendor"] == machine_source
    assert run(monkeypatch, holder, state) == 0
    [pointer] = [json.loads(path.read_bytes()) for path in
                 work.launch_tree.pointer_directory(work.records.default_record_root()).glob("*.json")]
    request = json.loads(Path(pointer["request"]).read_bytes())
    assert request["settings_source"] == plan["sources"]["vendor"]
    assert request["settings_source"] not in ("handoff default", "work entrance handoff route")
    # The launch carries the plan's model and effort with their sources, as the preview printed them.
    argv = json.loads((Path(pointer["request"]).parent / "argv.json").read_text(encoding="utf-8"))
    for key in ("model", "effort"):
        assert argv[argv.index(f"--{key}") + 1] == str(plan[key])
        assert argv[argv.index(f"--{key}-source") + 1] == plan["sources"][key]


def test_1045_a_resume_of_a_launch_from_before_the_lease_runs_under_its_own_lease(
        tmp_path, monkeypatch, holder, quiet_report, stub, capsys):
    from test_after_ready import SESSION
    from test_route import START, with_pull_request
    claude_machine()
    stub()
    state = with_pull_request(stored(tmp_path, *PLANNED))
    # A launched stretch under a 1200-second limit that ended with no record, its session observed.
    stopped = launch(state, "stretch", 5, root=str(tmp_path / "implementation"), lineage_branch="tradecraft/5-fixture",
                     holder_session_id=HOLDER_SESSION, caller_limit_seconds=1200.0)
    run_path = work.records.sidecar(state.record_root / f"stretch-{stopped}" / "result.md", ".run.json")
    run_path.unlink()
    work.records.write_json(run_path, {
        "schema_version": work.records.SCHEMA_VERSION, "dispatch_id": stopped, "outcome": "success",
        "actual_vendor": "claude", "attempts": [{"observed": {"session_id": SESSION}}],
        "completed_at": (START + timedelta(minutes=6)).isoformat()})
    capsys.readouterr()
    assert run(monkeypatch, holder, state, "handoff", "--resume-reason", "carry on") == 0
    windows = [json.loads(line.split("work: window ", 1)[1]) for line in capsys.readouterr().out.splitlines()
               if line.startswith("work: window ")]
    # The stopped launch's fixed limit is not carried on: the restart is leased like every launch after the lease.
    assert [(window["limit_seconds"], window["limit_source"]) for window in windows] == [
        (work.lease.LEASE_SECONDS, "default")]
    [pointer] = [json.loads(path.read_bytes()) for path in
                 work.launch_tree.pointer_directory(work.records.default_record_root()).glob("*.json")]
    argv = json.loads((Path(pointer["request"]).parent / "argv.json").read_bytes())
    assert argv[argv.index("--lease-seconds") + 1] == "7200" and "--timeout-seconds" not in argv
    assert json.loads(Path(pointer["request"]).read_bytes())["handoff"]["lease"] == work.lease.block()
