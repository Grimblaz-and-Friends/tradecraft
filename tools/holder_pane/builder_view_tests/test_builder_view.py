"""In-process view proofs. Design: tools/holder_pane/README.md#builder-view."""
import ast
from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[3]
PLUGIN = ROOT / "tools/holder_pane/marketplace/builder-view"
CORE = PLUGIN / "core/builder_view.py"
FIXTURES = PLUGIN / "hooks/fixtures.ts"
FIXTURE_HEADER = "// Design: tools/holder_pane/README.md#builder-view\nexport default "
SPEC = importlib.util.spec_from_file_location("builder_view", CORE)
pane = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pane)
sys.path.insert(0, str(ROOT / "lib"))
import builder_wait
import codex_log
import dispatch_lifecycle
import dispatch_record
import launch_tree
import run_lifecycle

START = datetime(2026, 12, 1, 19, tzinfo=timezone.utc)
WORK = "Grimblaz-and-Friends/tradecraft#1042"
SID = "holder"
DISPATCH = "a" * 32
SEAT = "b" * 32
NOW = START + timedelta(minutes=20)


def at(seconds=0):
    return (START + timedelta(seconds=seconds)).isoformat()


def raw(record):
    return json.dumps(record).encode("ascii") + b"\n"


def put(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw(record))


def assistant(*blocks, t=1, parent=None):
    return {"type": "assistant", "timestamp": at(t), "parent_tool_use_id": parent, "message": {"content": blocks}}


def reply(text, **kwargs):
    return assistant({"type": "text", "text": text}, **kwargs)


def step(key, tool="Bash", **kwargs):
    return {"type": "tool_use", "id": key, "name": tool, "input": kwargs}


def finish(key, content, t=3, failed=False):
    return {"type": "user", "timestamp": at(t), "message": {"content": [
        {"type": "tool_result", "tool_use_id": key, "content": content, "is_error": failed}]}}


def item(kind, key, t=1, completed=True, **fields):
    return {"method": "item/completed" if completed else "item/started",
            "emittedAtMs": int((START.timestamp() + t) * 1000),
            "params": {"item": dict(type=kind, id=key, **fields)}}


def files(home):
    return {path.relative_to(home): path.read_bytes() for path in home.rglob("*") if path.is_file()}


class Store:
    def __init__(self, home):
        self.home = home
        self.root = home / ".tradecraft/dispatches"
        self.pointer = self.root / "stretch-launches" / (DISPATCH + ".json")
        self.bundle = self.root / "20261201T190000Z-tradecraft-1042-stretch-123456789abc"
        self.request = self.bundle / "result.md.request.json"
        self.run = self.bundle / "result.md.run.json"
        self.log = self.bundle / "result.md.claude.stdout.log"
        self.launcher = run_lifecycle.process_identity()

    def read(self, **kwargs):
        return pane.view(dict(session_id=SID, **kwargs), self.home, NOW)

    def start(self, *, completed=False, hand=False, ident=DISPATCH, session=SID, seconds=0):
        request = {"dispatch_id": ident, "work": WORK, "holder_session_id": session,
                   "launched_at": at(seconds), "instalment": "pane"}
        run = {"launched_at": at(seconds), "launcher_process": self.launcher,
               "attempts": [{"stdout": str(self.log), "source_format": pane.CLAUDE}]}
        if completed:
            run.update(completed_at=at(9), lifecycle="completed", outcome="ready")
        put(self.request, request)
        put(self.run, run)
        launch_tree.write_pointer(self.root, dispatch_id=ident, work=WORK, request=self.request, run=self.run,
                                  session_id="builder", launcher=self.launcher, root=self.home)
        if hand:
            pointer = json.loads(self.pointer.read_bytes())
            put(self.pointer, {**pointer, "hand": True})

    def append(self, *records):
        with self.log.open("ab") as stream:
            for record in records:
                stream.write(record if isinstance(record, bytes) else raw(record))

    def seat(self, *records, identity=SEAT, form=pane.CLAUDE, work=WORK, t=3, origin=None):
        folder = self.root / f"20261201T190000Z-tradecraft-1042-cold-reader-{identity[:12]}"
        request = {"dispatch_id": identity, "stage": "cold-reader", "work": work, "launched_at": at(t),
                   "requested": {"vendor": "codex" if form != pane.CLAUDE else "claude", "model": "test-model"}}
        if origin is not None:
            request["launched_by"] = {"dispatch_id": origin}
        log = folder / "result.md.stdout.log"
        attempt = {"stdout": str(log)}
        if form:
            attempt["source_format"] = form
        put(folder / "result.md.request.json", request)
        put(folder / "result.md.run.json", {"attempts": [attempt], "completed_at": at(t + 1)})
        log.write_bytes(b"".join(raw(record) for record in records))
        return folder


def entries(view):
    return view["window"]["entries"]


def pages(read, scope="launch"):
    args = {}
    while True:
        window = read(**args)
        yield window
        if window["earlier"] is None:
            return
        args = {"pages": {scope: {"before": window["earlier"]}}}


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


def test_finds_the_holder_from_records_and_shows_when_builder_ends(store, monkeypatch):
    store.start()
    store.append(reply("Hello from the builder"))
    assert [row["text"] for row in entries(store.read())] == ["Hello from the builder"]
    assert store.read()["strip"]["change"] == "#1042"
    idle = pane.view({"session_id": "someone else"}, store.home, NOW)
    assert idle["message"] == pane.NO_BUILDER and entries(idle) == []
    # Reading the interval directly checks the documented lag bound without a real-time wait.
    assert store.read()["poll_seconds"] == pane.LIVE_POLL_SECONDS <= 10
    store.start(completed=True)
    ended = store.read()
    assert ended["message"] == pane.NO_BUILDER and entries(ended) == []
    assert ended["strip"]["ended_at"] == at(9) and "ready" in ended["strip"]["completion"]
    assert [row["text"] for row in entries(store.read(dispatch=DISPATCH))] == ["Hello from the builder"]
    store.start(hand=True)
    assert "started by hand" in store.read()["message"] and entries(store.read()) == []
    monkeypatch.setattr(Path, "home", lambda: store.home)
    out = io.StringIO()
    assert pane.main(["view"], io.StringIO(json.dumps({"session_id": SID})), out) == 0
    assert json.loads(out.getvalue())["message"] == store.read()["message"]


def test_growing_log_keeps_prose_thinking_unique_steps_and_late_results(store):
    store.start()
    step_record = assistant(step("call", command="python -V"), t=2)
    second = raw(reply("Second reply\nwith its next line", t=4))
    first = "The whole first reply " + chr(0x2014) + " " + chr(0x3BB)
    store.append(reply(first), step_record, step_record, b"broken\n", second[:30])
    rows = entries(store.read(everything=True))
    assert [row.get("text") for row in rows if row["kind"] == "reply"] == [first]
    assert len([row for row in rows if row["kind"] == "step"]) == 1
    assert rows[-1]["state"] == "running" and "result" not in rows[-1]
    store.append(second[30:], assistant({"type": "thinking", "thinking": "Consider the next step"}, t=5),
                 finish("call", "Python 3.14\n"), {"type": "result", "subtype": "success"})
    rows = entries(store.read(everything=True))
    assert [row["text"] for row in rows if row["kind"] == "reply"] == [
        first, "Second reply\nwith its next line"]
    tool, = [row for row in rows if row["kind"] == "step"]
    assert tool["result"]["text"] == "Python 3.14\n"
    assert rows[-1]["text"] == "Consider the next step"
    assert store.read()["strip"]["log_end"] == "success"
    store.log.write_bytes(raw(reply("Replaced log")))
    assert [row["text"] for row in entries(store.read())] == ["Replaced log"]


@pytest.mark.parametrize("format", [pane.CLAUDE, pane.CODEX, None, "unsupported"])
def test_check_transcript_is_under_its_step_and_other_bundles_are_untouched(store, format):
    store.start()
    helper_reply = reply("Helper replied", t=2, parent="helper")
    helper_reply["message"]["model"] = "helper-model"
    store.append(assistant(step("helper", "Agent", prompt="delegate")), helper_reply,
                 assistant(step("check", "Bash", command="python -B 'D:/tools/lib/work.py' run cold-reader --issue 1042"), t=2),
                 finish("check", "Seat returned", t=8))
    if format == pane.CODEX:
        log = [item("agentMessage", "r", text="Check replied"), item("commandExecution", "a", command="git diff")]
    elif format is None:
        log = [{"type": "thread.started", "thread_id": "seat"}, {"type": "item.completed",
                "item": {"type": "agent_message", "id": "1", "text": "Check replied"}},
               {"type": "item.completed", "item": {"type": "command_execution", "id": "2", "command": "git diff"}}]
    else:
        log = [reply("Check replied"), assistant(step("a", command="git diff"))]
    store.seat(*log, form=format)
    store.seat(reply("Wrong work"), identity="c" * 32, work="other#1042")
    store.seat(reply("Late unrelated run"), identity="d" * 32, t=9)
    store.seat(reply("Another builder's run"), identity="e" * 32, origin="f" * 32)
    store.seat(reply("Before any matching step"), identity="1" * 32, t=1, origin=DISPATCH)
    watched = files(store.root)
    helper, check = entries(store.read(everything=True))
    nested_helper, = helper["children"]
    assert "Claude | helper-model | running" in nested_helper["label"]
    assert nested_helper["window"]["entries"][0]["text"] == "Helper replied"
    child, = check["children"]
    if format == "unsupported":
        assert "unsupported log form" in child["label"] and "window" not in child
    else:
        assert [row["kind"] for row in child["window"]["entries"]] == ["reply", "step"]
        assert child["window"]["entries"][0]["text"] == "Check replied"
    assert files(store.root) == watched


def test_owned_background_checks_land_under_each_preceding_step(store):
    command = "python -B lib/work.py run cold-reader"
    store.start()
    store.append(assistant(step("first", command=command), t=2), finish("first", "Backgrounded", t=2),
                 assistant(step("second", command=command), t=6), finish("second", "Backgrounded", t=6))
    store.seat(reply("First check"), t=3, origin=DISPATCH)
    store.seat(reply("Second check"), t=7, origin=DISPATCH, identity="c" * 32)
    store.seat(reply("Unrelated check"), t=8, identity="d" * 32)
    first, second = entries(store.read(everything=True))
    for step_row, expected in ((first, "First check"), (second, "Second check")):
        check, = step_row["children"]
        reply_row, = check["window"]["entries"]
        assert reply_row["text"] == expected


def test_earlier_cursor_holds_when_a_lone_read_joins_a_group(store):
    store.start()
    store.append(reply("Earlier line\n" * 9000), assistant(step("read", "Read", file_path="a.py"), t=2))
    latest = store.read()["window"]
    only, = latest["entries"]
    assert only["kind"] == "step" and latest["earlier"] == only["id"]
    cursor = {"launch": {"before": latest["earlier"]}}
    before = store.read(pages=cursor)["window"]
    store.append(assistant(step("another", "Read", file_path="b.py"), t=3))
    after = store.read(pages=cursor)["window"]
    assert before == after
    group, = store.read(everything=True)["window"]["entries"]
    assert group["kind"] == "group"
    assert all(row["id"] != group["id"] for row in group["window"]["entries"])


def test_expanded_codex_step_keeps_all_sections_inside_a_check_window():
    large = "line\n" * 800
    row = {"id": "step", "kind": "step", "tool": "Shell", "label": "Command", "at": at(),
           "command": large, "result": pane.result(large),
           "reviews": [{"status": "approved", "reason": large}]}
    window = pane.Drawing({"open": ["step"]}).page([row], "check", pane.CHECK_BUDGET)
    drawn, = window["entries"]
    assert drawn["id"] == "step" and drawn["open"]
    assert drawn["command"] and drawn["result"]["text"] and drawn["reason"]
    assert pane.draw_cost(drawn) <= pane.CHECK_BUDGET


def test_a_complete_edit_diff_can_contain_the_omission_notice_words():
    row = {"id": "edit", "kind": "step", "tool": "Edit", "label": "example.py",
           "argument": {"file_path": "example.py", "old_string": "old", "new_string": "lines omitted"}}
    drawn = pane.Drawing({"open": ["edit"]}).row(row, pane.DRAW_BUDGET, auto=True)
    assert "+lines omitted" in drawn["diff"]
    assert drawn["diff_format"] == "diff"


def test_unopenable_live_log_is_distinguished_from_an_empty_transcript(store):
    store.start()
    store.append(reply("A recorded reply"))
    assert "log_unavailable" not in store.read()
    store.log.unlink()
    assert store.read()["log_unavailable"] is True


@pytest.mark.parametrize("phase", ["mid-step", "between", "ready", "lease"])
def test_strip_agrees_with_wait_in_all_four_states(store, phase):
    store.start()
    request = json.loads(store.request.read_bytes())
    request["handoff"] = {"lease": {"schema": 1, "seconds": 7200, "check_in_seconds": 3000}}
    put(store.request, request)
    store.append(reply("Starting"), assistant(step("b", command="git status", description="Read status"), t=2))
    if phase == "between":
        store.append(finish("b", "OK", t=4))
    outcome = {"ready": "ready", "lease": "interrupted"}.get(phase)
    if outcome:
        run = json.loads(store.run.read_bytes())
        run.update(completed_at=at(9), lifecycle="completed", outcome=outcome)
        if phase == "lease":
            run["interruption_cause"] = "lease-lapsed"
        put(store.run, run)
    launch = builder_wait.Launch(json.loads(store.pointer.read_bytes()))
    launch.read_request()
    launch.read_run()
    launch.log.read()
    reading = builder_wait.reading(launch, NOW)
    answer = store.read()["strip"]
    assert answer["started_at"] == reading["started_at"]
    end = launch.run.get("completed_at", NOW.isoformat())
    assert int(pane.chronological(end) - pane.chronological(answer["activity_at"])) == reading["quiet_seconds"]
    assert answer["steps"] == reading["steps"]
    assert answer["running_step"] == (reading["last_step"] if reading["last_step_running_seconds"] is not None else None)
    assert answer["awake_seconds_left"] == reading["awake_seconds_left"]
    assert answer["ended_at"] == launch.run.get("completed_at")
    if outcome:
        assert outcome in answer["completion"]
    if phase == "lease":
        assert "lease-lapsed" in answer["completion"]


def growing(store, vendor, form, records):
    output = store.bundle / "result.md"
    request = dispatch_record.request_record(
        dispatch_id=DISPATCH, work=WORK, stage="stretch", settings_source="test", settings_scope="user",
        vendor=vendor, model="fixture", effort="high", continuity="fresh", permission_boundary="test",
        root=store.home, classification="ordinary", holder_session_id=SID, now=START,
    )
    store.bundle.mkdir(parents=True)
    store.log = dispatch_record.sidecar(output, f".{vendor}.stdout.log")
    err = dispatch_record.sidecar(output, f".{vendor}.stderr.log")
    store.request.write_bytes(dispatch_record.json_bytes(request))
    launch_tree.write_pointer(store.root, dispatch_id=DISPATCH, work=WORK, request=store.request, run=store.run,
                              session_id=None, launcher=store.launcher, root=store.home, vendor=vendor)
    attempt = {"source_format": form}
    state = {"launched_at": request["launched_at"], "attempts": [attempt]}
    with dispatch_record.reserve_bundle([output, store.run, store.log, err], output) as bundle:
        bundle.mark_ready()
        writer = dispatch_lifecycle.GrowingRun(store.run, state, bundle)
        writer.begin_attempt(attempt, vendor, store.log, err)
        writer.launched(os.getpid())
        for record in records:
            data = raw(record)
            writer.output("stdout", data[:12])
            writer.output("stdout", data[12:])
            writer.tick()
        yield writer
        writer.finish_attempt()
        writer.finish()


def test_launcher_written_claude_log_is_found_without_naming_it(store):
    log = [reply("Written by the launcher"), assistant(step("id", command="git status")), finish("id", "OK")]
    for _ in growing(store, "claude", pane.CLAUDE, log):
        rows = entries(store.read(everything=True))
        assert rows[0]["text"] == "Written by the launcher"
        assert rows[1]["result"]["text"] == "OK"


def test_launcher_written_codex_has_replies_commands_edits_and_reviewer_decisions(store):
    def review(target, status):
        return {"method": "item/autoApprovalReview/completed", "emittedAtMs": int(START.timestamp() * 1000),
                "params": {"targetItemId": target, "review": {"status": status, "rationale": "Fixture rationale"}}}

    log = [item("agentMessage", "r", text="I'll run a command.\nNext line."),
           item("commandExecution", "c", completed=False, command=["git", "status"]),
           review("c", "declined"),
           item("commandExecution", "c", command="git status", exitCode=1, aggregatedOutput="Failed output"),
           review("f", "approved"),
           item("fileChange", "f", changes=[{"path": "example.py", "diff": "@@ -1 +1 @@\n-old\n+new"}]),
           item("reasoning", "t", summary=["Thought"], content=[]),
           item("futureKind", "unknown", completed=False), item("futureKind", "unknown")]
    for _ in growing(store, "codex", pane.CODEX, log):
        rows = entries(store.read(everything=True))
        shipped = codex_log.read(store.log.read_bytes())
        assert rows[0]["text"] == shipped.replies[0]
        assert [row["command"] for row in rows if row.get("tool") == "Shell"] == [
            call.command for call in shipped.steps if call.kind == "commandExecution"]
        assert rows[1]["state"] == "FAILED" and rows[1]["result"]["text"] == "Failed output"
        assert rows[2]["label"] == "example.py" and rows[2]["format"] == "diff"
        assert rows[2]["result"]["text"].endswith("+new")
        decisions = {"approved": "approved outside the sandbox", "declined": "declined"}
        assert [row["decision"] for row in rows[1:3]] == [decisions[one.status] for one in shipped.reviews]
        assert rows[2]["reason"] == "Fixture rationale"
        assert rows[3]["text"] == "Thought" and [row["text"] for row in rows if row["kind"] == "unknown"] == ["futureKind"]


def test_pages_keep_every_reply_and_check_within_budget_and_hold_the_earlier_cursor(store):
    store.start()
    cmd = assistant(step("check", command="python lib/work.py run cold-reader"), t=1)
    many = [f"{i:04d} " + "body " * (20 + i % 7) for i in range(2200)]
    huge = "".join(f"{i:04d} " + ("whole line " + chr(0x1F4D6)) * 100 + "\n" for i in range(128))
    store.append(*(reply(text) for text in many), reply(huge), cmd,
                 finish("check", "output line\n" * 3500, t=8))
    store.seat(*(reply(f"Check {i:04d} " + "evidence " * 20) for i in range(2050)))
    check_id = "check/" + SEAT

    def read_launch(**kwargs):
        return store.read(everything=True, **kwargs)["window"]

    def read_check(**kwargs):
        answer = read_launch(**kwargs)
        assert sum(pane.draw_cost(row) for row in answer["entries"]) < pane.DRAW_BUDGET
        return answer["entries"][-1]["children"][0]["window"]

    check_pages = list(pages(read_check, check_id))
    assert len(check_pages) > 1
    checked = [row["text"].split()[1] for window in reversed(check_pages) for row in window["entries"]]
    assert checked == [f"{n:04d}" for n in range(2050)]
    launch_pages = list(pages(read_launch))
    for window in launch_pages:
        assert sum(pane.draw_cost(row) for row in window["entries"]) < pane.DRAW_BUDGET
    all_rows = [row for window in reversed(launch_pages) for row in window["entries"]]
    assert [row["text"] for row in all_rows if row["kind"] == "reply" and not row.get("continued")] == many
    assert "".join(row["text"] for row in all_rows if row.get("continued")) == huge
    last = launch_pages[0]["entries"][-1]
    assert "lines omitted" in last["result"]["text"]
    cursor = {"launch": {"before": launch_pages[0]["earlier"]}}
    before = read_launch(pages=cursor)
    store.append(reply("New entry"))
    assert read_launch(pages=cursor) == before


def test_core_writes_only_cache_uses_stdlib_and_stays_outside_the_shipped_tree(store):
    store.start()
    store.append(reply("One"), assistant(step("c", command="git status")))
    old = files(store.home)
    for request in ({}, {"everything": True}, {"pages": {"launch": {"before": "absent"}}}):
        store.read(**request)
    assert files(store.home).items() >= old.items()
    added = files(store.home).keys() - old.keys()
    assert added and all(path.is_relative_to(".tradecraft/status/.pane/builder-view") for path in added)
    for node in ast.walk(ast.parse(CORE.read_bytes())):
        if isinstance(node, ast.Import):
            assert all(name.name.split(".")[0] in sys.stdlib_module_names for name in node.names)
        if isinstance(node, ast.ImportFrom):
            assert node.module.split(".")[0] in sys.stdlib_module_names
    for folder in ("skills", "lib", "commands", "agents", "hooks", ".claude-plugin"):
        for path in (ROOT / folder).rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                data = path.read_bytes()
                assert not any(name in data for name in (b"builder-view", b"builder_view", b"holder_pane")), path


def shared_cases(store, monkeypatch):
    # Small budgets exercise both paging levels without committing a long fixture transcript.
    monkeypatch.setattr(pane, "DRAW_BUDGET", 6000)
    monkeypatch.setattr(pane, "CHECK_BUDGET", 1900)
    store.start()
    store.append(*(reply(f"Earlier reply {i}\n" + ("H" * 700)) for i in range(8)), reply("Latest **builder reply**"),
                 assistant({"type": "thinking", "thinking": "Consider the details\nAdditional reasoning."}),
                 assistant(step("read1", "Read", file_path="one.py"), step("read2", "Grep", pattern="two"),
                           step("read3", "Glob", pattern="three")),
                 assistant(step("check", command="python -B lib/work.py run cold-reader"), t=2),
                 finish("check", "The result is visible.", t=8))
    store.seat(*(reply(f"Check earlier {i}\n" + "C" * 300) for i in range(8)), reply("Check latest reply"))
    open_ids = {"step": f"{DISPATCH}/0/13", "thinking": f"{DISPATCH}/0/9",
                "reads": f"{DISPATCH}/0/10/reads", "check": f"check/{SEAT}"}
    initial = {"session_id": SID, "dispatch": None, "open": [], "pages": {}, "everything": False}
    live = {**initial, "dispatch": DISPATCH}
    answer = lambda query: pane.view(query, store.home, NOW)
    latest = answer(initial)
    step_open = {**live, "open": [open_ids["step"]]}
    check_open = {**live, "open": [open_ids["check"]]}
    check_window = entries(answer(check_open))[-1]["children"][0]["window"]
    requests = {
        "idle": {**initial, "session_id": "idle"}, "initial": initial,
        "earlier": {**live, "pages": {"launch": {"before": latest["window"]["earlier"]}}},
        "latest": live, "step": step_open, "thinking": {**live, "open": [open_ids["thinking"]]},
        "reads": {**live, "open": [open_ids["reads"]]}, "check": check_open,
        "check_earlier": {**check_open, "pages": {open_ids["check"]: {"before": check_window["earlier"]}}},
        "check_latest": check_open, "everything": {**live, "everything": True},
    }
    return {"ids": open_ids, "cases": {name: {"request": req, "answer": answer(req)} for name, req in requests.items()}}


def test_shared_drawing_requests_and_answers_agree_with_the_core(store, monkeypatch):
    actual = shared_cases(store, monkeypatch)
    expected = json.loads(FIXTURES.read_text(encoding="utf-8").removeprefix(FIXTURE_HEADER))
    assert actual == expected
    cases = actual["cases"]
    assert cases["earlier"]["answer"]["window"]["after"]
    assert "result" not in entries(cases["latest"]["answer"])[-1]
    assert entries(cases["step"]["answer"])[-1]["result"]["text"] == "The result is visible."
    check = lambda name: entries(cases[name]["answer"])[-1]["children"][0]["window"]
    assert check("check_earlier")["after"]
    assert check("check_latest")["entries"][-1]["text"] == "Check latest reply"
    assert entries(cases["everything"]["answer"])[-1]["open"]
