"""The one reader of a launched Codex builder's log, in the form its transport writes, read from records alone.

The records are the shapes the transport spike saw a real turn emit (lib/DESIGN.md#a-codex-builder); no test
here starts a program.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))

import codex_log  # noqa: E402

T0 = datetime(2026, 12, 1, 4, 36, 36, tzinfo=timezone.utc)
THREAD, TURN = "019ad0b4-0000-7000-8000-000000000001", "019ad0b4-0000-7000-8000-000000000002"


def at(seconds: float) -> int:
    return int((T0 + timedelta(seconds=seconds)).timestamp() * 1000)


def notice(method: str, seconds: float, **params) -> dict:
    return {"method": method, "params": {"threadId": THREAD, "turnId": TURN, **params}, "emittedAtMs": at(seconds)}


def command(identity: str, text, seconds: float, *, ended: bool = False, code: int | None = 0) -> dict:
    item = {"id": identity, "type": "commandExecution", "command": text, "cwd": "C:/tree",
            "status": "completed" if ended else "inProgress"}
    if ended:
        item.update(aggregatedOutput="", exitCode=code)
    return notice("item/completed" if ended else "item/started", seconds, item=item)


def review(target: str, status: str, seconds: float, **extra) -> dict:
    return notice(codex_log.REVIEW_COMPLETED, seconds, targetItemId=target,
                  review={"status": status, "riskLevel": "medium", "rationale": "fixture"}, **extra)


def stream(*records) -> bytes:
    return b"".join((json.dumps(record) + "\n").encode("utf-8") for record in records)


START = ({"id": 1, "result": {"userAgent": "fixture"}},
         {"id": 2, "result": {"thread": {"id": THREAD, "model": "gpt-6.2-sol"}, "instructionSources": []}},
         {"id": 3, "result": {"turn": {"id": TURN, "status": "inProgress"}}})
TURN_RECORDS = (
    *START,
    command("call_1", ["git", "status"], 1),
    notice("item/started", 2, item={"id": "rs_1", "type": "reasoning"}),
    notice("item/started", 3, item={"id": "fc_1", "type": "fileChange",
                                    "changes": [{"path": "lib/a.py"}, {"path": "lib/b.py"}, {"kind": "add"}]}),
    command("call_1", ["git", "status"], 4, ended=True),
    notice("item/completed", 5, item={"id": "fc_1", "type": "fileChange", "changes": [{"path": "lib/a.py"}]}),
    command("call_2", "gh pr merge 5\ngh pr view 5", 6),
    notice(codex_log.REVIEW_STARTED, 7, targetItemId="call_2"),
    review("call_2", "declined", 8),
    command("call_2", "gh pr merge 5\ngh pr view 5", 9, ended=True, code=1),
    command("call_3", "Set-Content ../outside.txt x", 10),
    review("call_3", "approved", 11, command="Set-Content ../outside.txt x"),
    notice("item/completed", 12, item={"id": "msg_1", "type": "agentMessage", "text": "Done.", "phase": "final"}),
)


def test_each_step_reads_in_order_with_when_it_began_and_whether_it_ended():
    reader = codex_log.Reader()
    begun = [[step.identity for step in reader.feed(record)] for record in TURN_RECORDS]
    # Each step is returned once, by the record that began it; its end, a reply or a reasoning item begins none.
    assert [identity for found in begun for identity in found] == ["call_1", "fc_1", "call_2", "call_3"]
    assert [(step.tool, step.what) for step in reader.steps] == [
        ("Shell", "git status"), ("fileChange", "lib/a.py, lib/b.py"), ("Shell", "gh pr merge 5 ..."),
        ("Shell", "Set-Content ../outside.txt x")]
    assert [step.at for step in reader.steps] == [T0 + timedelta(seconds=s) for s in (1, 3, 6, 10)]
    assert [(step.ended, step.exit_code) for step in reader.steps] == [(True, 0), (True, None), (True, 1),
                                                                       (False, None)]
    assert reader.finished == {"call_1", "fc_1", "call_2"}
    # The last thing the builder did is its reply at 12 s; a step begun again is still one step.
    assert reader.activity == T0 + timedelta(seconds=12) and reader.replies == ["Done."]
    assert reader.feed(command("call_3", "Set-Content ../outside.txt x", 13)) == [] and len(reader.steps) == 4


def test_each_reviewer_decision_names_its_status_and_the_step_it_judged():
    reader = codex_log.read(stream(*TURN_RECORDS))
    assert [(r.status, r.risk, r.target, r.command, r.at) for r in reader.reviews] == [
        ("declined", "medium", "call_2", "gh pr merge 5\ngh pr view 5", T0 + timedelta(seconds=8)),
        ("approved", "medium", "call_3", "Set-Content ../outside.txt x", T0 + timedelta(seconds=11))]
    assert reader.approvals() == 1 and [r.target for r in reader.declines()] == ["call_2"]
    # The run record keeps a command's first line.
    assert reader.reviews[0].record() == {"status": "declined", "risk": "medium",
                                          "at": (T0 + timedelta(seconds=8)).isoformat(), "target": "call_2",
                                          "command": "gh pr merge 5"}
    assert codex_log.review_summary(codex_log.Reader()) == "Codex's reviewer approved 0 steps and declined 0"
    one = codex_log.read(stream(*START, command("call_1", "git push", 1), review("call_1", "approved", 2)))
    assert codex_log.review_summary(one) == "Codex's reviewer approved 1 step and declined 0"
    # A decline names the step's command, on one line, so the check-in's line stays one line.
    assert codex_log.review_summary(reader) == "Codex's reviewer approved 1 step and declined 1: gh pr merge 5 ..."


def test_the_model_is_the_one_the_threads_start_answers_with_and_none_where_it_names_none():
    assert codex_log.read(stream(*TURN_RECORDS)).model == "gpt-6.2-sol"
    unnamed = {"id": 2, "result": {"thread": {"id": THREAD}, "instructionSources": []}}
    assert codex_log.read(stream(START[0], unnamed, START[2])).model is None
    # Where the answer names it beside the thread, that is read too; the first named stands.
    beside = {"id": 2, "result": {"thread": {"id": THREAD}, "model": "gpt-6.2-sol"}}
    later = {"id": 4, "result": {"thread": {"id": THREAD, "model": "another"}}}
    assert codex_log.read(stream(START[0], beside, later)).model == "gpt-6.2-sol"


def test_a_record_of_a_kind_the_reader_doesnt_know_changes_nothing_and_never_raises():
    unknown = [notice("item/commandExecution/outputDelta", 20, itemId="call_3", delta="ok\n"),
               notice("thread/tokenUsage/updated", 21, tokenUsage={"total": {"inputTokens": 10}}),
               notice("guardianWarning", 22, message="fixture"), notice("item/fixtureNotYetNamed", 23),
               {"method": "turn/completed", "params": "not an object", "emittedAtMs": at(24)},
               {"method": "item/started", "params": {"item": "not an object"}, "emittedAtMs": at(25)},
               {"method": "item/completed", "params": {"item": {"id": "call_9", "type": 7}}, "emittedAtMs": at(26)},
               {"method": 5}, {"id": None}, {"result": "not an object"}]
    plain = codex_log.read(stream(*TURN_RECORDS))
    # Each comes later than the builder's last reply would, so one read as activity would move the quiet.
    noisy = codex_log.read(stream(*TURN_RECORDS[:-1], *unknown, TURN_RECORDS[-1])
                           + b"[1, 2]\n\"text\"\nnot json\n\xff\xfe\n")
    assert ([vars(step) for step in noisy.steps], noisy.activity, noisy.model, noisy.replies,
            [vars(r) for r in noisy.reviews]) == ([vars(step) for step in plain.steps], plain.activity, plain.model,
                                                  plain.replies, [vars(r) for r in plain.reviews])


def test_a_final_line_cut_short_is_skipped_until_it_is_whole():
    whole = stream(*TURN_RECORDS)
    cut = whole[:-25]
    assert codex_log.records(cut) == list(TURN_RECORDS[:-1])
    reader = codex_log.read(cut)
    assert reader.replies == [] and reader.activity == T0 + timedelta(seconds=11)
    assert codex_log.records(whole) == list(TURN_RECORDS)


def test_calls_are_the_steps_in_the_shape_the_launch_comparison_reads():
    assert codex_log.calls(stream(*TURN_RECORDS)) == [
        {"id": "call_1", "name": "Shell", "agent": None, "strings": ["git status", "C:/tree"], "cwd": "C:/tree"},
        {"id": "fc_1", "name": "fileChange", "agent": None, "strings": ["lib/a.py", "lib/b.py"], "cwd": None},
        {"id": "call_2", "name": "Shell", "agent": None, "strings": ["gh pr merge 5\ngh pr view 5", "C:/tree"],
         "cwd": "C:/tree"},
        {"id": "call_3", "name": "Shell", "agent": None, "strings": ["Set-Content ../outside.txt x", "C:/tree"],
         "cwd": "C:/tree"}]
    assert codex_log.calls(b"") == []


def test_a_command_given_as_arguments_keeps_each_argument_whole():
    assert codex_log.command_text(["git", "-C", "../other checkout", "status"]) == "git -C '../other checkout' status"
    assert codex_log.command_text(["git", "status"]) == "git status"


def test_a_relative_path_in_a_step_is_read_from_the_folder_the_step_ran_in():
    import launch_bound
    step = codex_log.Step("call_1", "commandExecution", "git -C ../../other commit --allow-empty -m x",
                          "D:/work/tree/subdir", None)
    named = launch_bound.named_targets([step.call()], root=Path("D:/work/tree"),
                                       copies=["D:/work/tree", "D:/work/other"], branches=[], home="C:/Users/me",
                                       windows=True)
    assert "copy:D:/work/other" in named


def test_a_log_is_codexs_by_its_first_record_a_json_rpc_message():
    assert all(codex_log.is_codex_record(record) for record in (*START, notice("turn/started", 0)))
    # Claude's stream form and Codex's exec form both carry a type.
    assert not any(codex_log.is_codex_record(record) for record in (
        {"type": "system", "subtype": "init"}, {"type": "thread.started", "thread_id": THREAD, "id": 1}, {},
        [1], None, "text"))
