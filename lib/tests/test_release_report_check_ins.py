"""The release report's check-ins on the builder route, and the holder-quiet reading across them.

Guards what `run release-report`'s builder_route says of a leased builder: each check-in with its time, whole
reading and the lease action that followed it; each lapse and restart with its reason; the check-in turns priced
apart from the holder's other replies; a check-in whose turn reloaded the conversation named `missed_hour`; and a
holder's check-in turns, started by a wait's end, never breaking its quiet.
Design: lib/DESIGN.md#the-builder-route
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import sys

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import change_cost  # noqa: E402
import holder_transcript as ht  # noqa: E402
import launch_tree  # noqa: E402
import lease  # noqa: E402
import route_fixture  # noqa: E402
import route_report  # noqa: E402
import work  # noqa: E402

STOOD_IN = ("GitHubREST", "_read_policy_state", "_cold_reading_decision", "_evaluate_reach", "_emit_report",
            "_current_marker", "decide", "_release_gate_status", "_merge_readiness")
SESSION = route_fixture.HOLDER_SESSION
WAIT = r'python -B "C:\plugin\lib\work.py" wait --repo o/r --issue 5 --root "C:\holder"'
CHECK_IN = r'python -B "C:\plugin\lib\work.py" check-in --repo o/r --issue 5 --root "C:\holder"'
# A reason that says `run` is still the lease's reason, not a stage the holder ran.
RENEW = r'python -B "C:\plugin\lib\work.py" lease renew --reason "healthy: the floor passes, run on" --repo o/r --issue 5'
HOLD = r'python -B "C:\plugin\lib\work.py" lease hold --reason "the cold reading loops on F2" --repo o/r --issue 5'
CACHED, REWRITTEN = (100000, 1000), (0, 150000)


@pytest.fixture
def restored(monkeypatch):
    """Each stand-in the fixture sets on the entrance is put back after the test."""
    for name in STOOD_IN:
        monkeypatch.setattr(work, name, getattr(work, name))
    monkeypatch.setattr(launch_tree, "holds", launch_tree.holds)


def iso(when: datetime) -> str:
    return when.isoformat().replace("+00:00", "Z")


def reply(identity, when, *blocks, cache=CACHED, session=SESSION):
    """One holder reply with its usage: a call per block, or a text that ends the turn."""
    content = [{"type": "tool_use", "id": f"{identity}-{index}", "name": name, "input": tool_input}
               for index, (name, tool_input) in enumerate(blocks)] or [{"type": "text", "text": "fixture"}]
    read, wrote = cache
    return {"type": "assistant", "sessionId": session, "timestamp": iso(when), "message": {
        "id": identity, "model": "claude-opus-5-5", "stop_reason": "tool_use" if blocks else "end_turn",
        "content": content, "usage": {
            "input_tokens": 10, "output_tokens": 200, "cache_read_input_tokens": read,
            "cache_creation_input_tokens": wrote,
            "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": wrote}}}}


def result(call, when, background=False):
    record = {"type": "user", "sessionId": SESSION, "timestamp": iso(when), "message": {
        "role": "user", "content": [{"type": "tool_result", "tool_use_id": call, "content": "ok"}]},
              "toolUseResult": {"stdout": "ok"}}
    if background:
        record["toolUseResult"] = {"backgroundTaskId": f"task-{call}"}
    return record


def heard(when, text="go on"):
    return {"type": "user", "sessionId": SESSION, "timestamp": iso(when), "origin": {"kind": "human"},
            "message": {"role": "user", "content": text}}


def wait_end(when, call):
    """The runtime's notice that the background wait CALL started has ended."""
    text = (f"<task-notification>\n<task-id>task-{call}</task-id>\n<tool-use-id>{call}</tool-use-id>\n"
            "<status>completed</status>\n</task-notification>")
    return {"type": "user", "sessionId": SESSION, "timestamp": iso(when), "turnOrigin": "task_notification",
            "origin": {"kind": "task-notification", "producer": "session-task"},
            "message": {"role": "user", "content": text}}


def shell(command, background=False):
    return "Bash", {"command": command, **({"run_in_background": True} if background else {})}


def waited(name, when):
    """A reply that starts the wait in the background, and the end of its turn."""
    return [reply(name, when, shell(WAIT, background=True)), result(f"{name}-0", when + timedelta(seconds=1), True),
            reply(f"{name}-done", when + timedelta(seconds=2))]


def check_in_turn(number, when, previous_wait, *, cache=CACHED, lease_call=RENEW):
    """The turn a wait's end starts: the check-in, the lease action where one is given, and the wait again."""
    second = timedelta(seconds=1)
    records = [wait_end(when, previous_wait), reply(f"c{number}", when + second, shell(CHECK_IN), cache=cache),
               result(f"c{number}-0", when + 3 * second)]
    if lease_call:
        records += [reply(f"l{number}", when + 4 * second, shell(lease_call)),
                    result(f"l{number}-0", when + 5 * second)]
    return records + waited(f"w{number}", when + 6 * second)


def write_transcript(projects: Path, records: list[dict]) -> None:
    path = projects / "slug" / f"{SESSION}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join((json.dumps(record) + "\n").encode("utf-8") for record in records))


def minutes(count: float) -> datetime:
    return route_fixture.START + timedelta(minutes=count)


def leased_fixture(fixture, tmp_path, monkeypatch):
    """A launched builder ready at head, three check-ins on it, its lease lapsed, and the holder's restart."""
    state = route_fixture.ready_launched(fixture)
    store, records = fixture.store, fixture.records
    [(_order, run_path, request, run)] = fixture.lifecycle.launch_bundles(store, route_fixture.WORK, {"stretch"})
    builder = request["dispatch_id"]
    run.update(interruption_cause="lease-lapsed", lease={
        "seconds": 7200.0, "renewals": 1, "holds": 1, "awake_seconds_run": 9000.0, "awake_seconds_left": 0.0,
        "last_renewal_at": iso(minutes(14) + timedelta(seconds=4)), "awake_clock": "fixture"})
    # Rewritten in place, as the launcher rewrites its own run record at its stop.
    Path(run_path).write_bytes(records.json_bytes(run))
    restart, output, resumed = fixture._request("stretch", 22, root=fixture.holder, holder_session=SESSION)
    resumed["handoff"] = {"resume_of": builder, "resume_reason": "the builder was progressing: the floor passed",
                          "lease": lease.block()}
    records.write_json(records.sidecar(output, ".request.json"), resumed)
    records.write_json(records.sidecar(output, ".run.json"), {
        "schema_version": records.SCHEMA_VERSION, "dispatch_id": restart, "lifecycle": "completed",
        "outcome": "success", "completed_at": iso(minutes(30)), "lease": {"seconds": 7200.0, "renewals": 0}})
    # Check-ins at minutes 8, 11 and 14: the first renewed, the second held to ask, the third left unrenewed.
    record = lease.check_in_record(route_fixture.REPO, route_fixture.ISSUE)
    for number, at, action in ((1, 8, "renew"), (2, 11, "hold"), (3, 14, "renew")):
        start = minutes(at)
        lease.append(record, {"kind": "check-in", "at": iso(start + timedelta(seconds=2)), "dispatch": builder,
                              "instalment": None, "reading": f"check-in for o/r#5, builder {builder}\nround {number}\n"
                              "names: nothing\n", "names": [], "floor": "passing", "head": "a" * 40})
        if number != 3:
            lease.append(record, {"kind": "lease", "at": iso(start + timedelta(seconds=4)), "dispatch": builder,
                                  "instalment": None, "action": action, "reason": f"reason {number}",
                                  "sequence": number, "holder_session": SESSION})
    # A check-in of another change's builder is not this term's.
    lease.append(record, {"kind": "check-in", "at": iso(minutes(9)), "dispatch": "f" * 32, "reading": "x"})
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    projects = tmp_path / "claude" / "projects"
    write_transcript(projects, [
        heard(minutes(5)), *waited("w0", minutes(5) + timedelta(seconds=30)),
        *check_in_turn(1, minutes(8), "w0-0"),
        heard(minutes(9)), reply("other", minutes(9) + timedelta(seconds=1)),
        *check_in_turn(2, minutes(11), "w1-0", cache=REWRITTEN, lease_call=HOLD),
        *check_in_turn(3, minutes(14), "w2-0", lease_call=None),
    ])
    # The holder's close keeps every reply, as a closed holder transcript would.
    _main, replies, _gaps, _sources = ht.snapshot(projects, SESSION)
    usage = change_cost.default_holder_usage(route_fixture.REPO, route_fixture.ISSUE)
    usage.parent.mkdir(parents=True, exist_ok=True)
    usage.write_bytes((json.dumps({"holder": {"replies": replies}}) + "\n").encode("utf-8"))
    return state, builder, restart, replies


def test_the_release_report_lists_each_check_in_lapse_and_restart_with_its_time_reason_reading_and_outcome(
        tmp_path, restored, monkeypatch):
    fixture = route_fixture.Fixture(tmp_path)
    try:
        state, builder, restart, replies = leased_fixture(fixture, tmp_path, monkeypatch)
        report = work._builder_route_report(state, route_fixture.RULES)
    finally:
        fixture.stop()
    found = report["check_ins"]
    assert found["status"] == "read" and found["reason"] is None
    entries = found["entries"]
    assert [entry["at"] for entry in entries] == [iso(minutes(at) + timedelta(seconds=2)) for at in (8, 11, 14)]
    assert [entry["outcome"] for entry in entries] == ["renewed", "asked", "none"]
    assert [entry["actions"][0]["reason"] for entry in entries[:2]] == ["reason 1", "reason 2"]
    assert all(entry["dispatch"] == builder and entry["reading"].startswith("check-in for o/r#5") for entry in entries)
    assert [entry["reading"].splitlines()[1] for entry in entries] == ["round 1", "round 2", "round 3"]
    # The one whose first call rewrote the cache is named; the two read from it are not.
    assert [entry["missed_hour"] for entry in entries] == [False, True, False]
    assert entries[1]["missed_reason"] == "its first call read nothing and wrote 150000"
    assert [entry["turn"]["call_id"] for entry in entries] == ["c1-0", "c2-0", "c3-0"]
    [stop] = found["stops"]
    assert (stop["dispatch"], stop["cause"], stop["at"]) == (builder, "lease-lapsed", iso(minutes(20)).replace(
        "Z", "+00:00"))
    assert stop["reason"] == ("no renewal within the lease's 7200 awake seconds; last renewed "
                              + iso(minutes(14) + timedelta(seconds=4)))
    # The restart's reason stands beside the lapse it followed, and in the restarts' own list.
    assert stop["restart"] == {"dispatch": restart, "at": minutes(22).isoformat(),
                               "reason": "the builder was progressing: the floor passed"}
    assert found["restarts"] == [{"dispatch": restart, "resume_of": builder, "at": minutes(22).isoformat(),
                                  "reason": "the builder was progressing: the floor passed", "after": "lease-lapsed"}]
    assert report["resumes"] == [{"dispatch": restart, "reason": "the builder was progressing: the floor passed"}]
    # The check-in turns are priced from the transcript and kept out of the holder's figure after the handoff.
    turn_ids = {identity for entry in entries for identity in entry["turn"]["reply_ids"]}
    assert turn_ids == {f"{kind}{number}{tail}" for number in (1, 2, 3)
                        for kind, tail in (("c", ""), ("w", ""), ("w", "-done"))} | {"l1", "l2"}
    cost, after = found["cost"], report["cost_split"]["holder_after"]
    assert cost["status"] == "priced" and cost["replies"] == len(turn_ids) and cost["turns"] == 3
    assert after["status"] == "priced" and after["check_in_replies_apart"] == len(turn_ids)
    later = [entry for entry in replies if datetime.fromisoformat(entry["timestamp"]) >= minutes(5)]
    assert after["replies"] == len(later) - len(turn_ids)
    whole = change_cost.route_split(holder_replies=replies, start=minutes(5), builder_bundles=[], seat_bundles=[])
    assert Decimal(after["amount"]) + Decimal(cost["amount"]) == Decimal(whole["holder_after"]["amount"])
    assert [entry["turn"]["cost"]["status"] for entry in entries] == ["priced"] * 3
    rendered = found["rendered"]
    assert rendered.count("<details><summary>") == 3 and rendered.count("</details>") == 3
    for entry in entries:
        assert entry["reading"].rstrip("\n") in rendered
    assert "check-in on builder " + builder[:12] + ", asked (reason 2); missed hour: its first call read nothing" in rendered
    assert f"builder {builder[:12]}'s lease lapsed: no renewal within the lease's 7200 awake seconds" in rendered
    assert (f"builder {restart[:12]} restarted {builder[:12]} after its lease lapsed: the builder was progressing"
            in rendered)
    assert "</details>\n\n" in rendered
    # In time order: the three check-ins, the lapse, then the restart.
    order = [rendered.index(text) for text in ("round 1", "round 2", "round 3", "lease lapsed", "restarted")]
    assert order == sorted(order)


def test_a_builder_with_no_check_ins_lists_none_and_reads_no_transcript_for_them(tmp_path, restored, monkeypatch):
    fixture = route_fixture.Fixture(tmp_path)
    try:
        state = route_fixture.ready_launched(fixture)
        monkeypatch.setattr(ht, "check_in_turns", lambda *_a, **_k: pytest.fail("no check-in to match"))
        found = work._builder_route_report(state, route_fixture.RULES)["check_ins"]
    finally:
        fixture.stop()
    assert (found["status"], found["reason"], found["entries"], found["stops"], found["restarts"]) == (
        "read", None, [], [], [])
    assert found["rendered"] == "**Check-ins:** 0, 0 missed hour(s).\n"


def test_a_check_in_after_a_compaction_is_a_missed_hour_and_the_next_one_is_not(tmp_path):
    projects = tmp_path / "projects"
    write_transcript(projects, [
        *waited("w0", minutes(1)), *check_in_turn(1, minutes(2), "w0-0"),
        {"type": "system", "subtype": "compact_boundary", "timestamp": iso(minutes(3)), "sessionId": SESSION},
        *check_in_turn(2, minutes(4), "w1-0"), *check_in_turn(3, minutes(6), "w2-0"),
    ])
    read = ht.check_in_turns(SESSION, minutes(0), minutes(10), home=projects)
    assert read["status"] == "found"
    assert [turn["compacted_before"] for turn in read["turns"]] == [False, True, False]
    assert [turn["cache"] for turn in read["turns"]] == ["read"] * 3
    entries = route_report.check_ins([
        {"kind": "check-in", "at": iso(minutes(at) + timedelta(seconds=2)), "dispatch": "d", "reading": "r"}
        for at in (2, 4, 6)], turns=read)["entries"]
    assert [entry["missed_hour"] for entry in entries] == [False, True, False]
    assert entries[1]["missed_reason"] == "the holder's conversation was compacted since the check-in before"


def test_a_refused_check_in_call_is_passed_over_and_an_unmatched_row_is_not_judged(tmp_path):
    projects = tmp_path / "projects"
    write_transcript(projects, [*waited("w0", minutes(1)), *check_in_turn(1, minutes(2), "w0-0"),
                                *check_in_turn(2, minutes(4), "w1-0")])
    read = ht.check_in_turns(SESSION, minutes(0), minutes(10), home=projects)
    # Only the second call wrote a row; the first, refused, wrote none.
    [entry] = route_report.check_ins([{"kind": "check-in", "at": iso(minutes(4) + timedelta(seconds=2)),
                                       "dispatch": "d", "reading": "r"}], turns=read)["entries"]
    assert entry["turn"]["call_id"] == "c2-0"
    [unmatched] = route_report.check_ins([{"kind": "check-in", "at": iso(minutes(1)), "dispatch": "d",
                                           "reading": "r"}], turns=read)["entries"]
    assert unmatched["turn"] is None and unmatched["missed_hour"] is None
    unread = route_report.check_ins([{"kind": "check-in", "at": iso(minutes(1)), "dispatch": "d"}])
    assert unread["entries"][0]["missed_reason"] == "the holder's transcript was not read"
    assert route_report.check_ins(None)["status"] == "unknown"


def test_an_ended_lease_is_listed_with_the_holders_reason_and_outcome():
    rows = [{"kind": "check-in", "at": iso(minutes(1)), "dispatch": "d", "reading": "r"},
            {"kind": "lease", "at": iso(minutes(2)), "dispatch": "d", "action": "end", "reason": "off the brief"},
            {"kind": "check-in", "at": iso(minutes(3)), "dispatch": "e", "reading": "r"},
            {"kind": "lease", "at": iso(minutes(4)), "dispatch": "e", "action": "renew", "reason": "fine"}]
    found = route_report.check_ins(rows, launches=[
        {"dispatch": "d", "completed_at": iso(minutes(2)), "interruption_cause": "lease-ended",
         "lease_ended_reason": "off the brief", "lease": {"seconds": 60.0}}])
    assert [entry["outcome"] for entry in found["entries"]] == ["lease-ended", "renewed"]
    [stop] = found["stops"]
    assert (stop["cause"], stop["reason"], stop["restart"]) == ("lease-ended", "off the brief", None)
    assert "builder d's lease was ended by the holder: off the brief." in found["rendered"]


def test_a_leased_launch_is_measured_by_its_awake_time_and_renewals_and_a_pre_lease_one_by_its_limit():
    start = route_fixture.START
    leased = (0, "p", {"dispatch_id": "a", "launched_at": start.isoformat(), "handoff": {"lease": lease.block()}},
              {"completed_at": (start + timedelta(hours=3)).isoformat(),
               "lease": {"awake_seconds_run": 9000.0, "renewals": 3, "holds": 1}})
    fixed = (1, "p", {"dispatch_id": "b", "launched_at": start.isoformat(), "caller_limit_seconds": 3600},
             {"completed_at": (start + timedelta(hours=1)).isoformat()})
    first, second = work._stretch_seconds([leased, fixed])
    assert first == {"dispatch": "a", "elapsed_seconds": 10800.0, "lease_seconds": lease.LEASE_SECONDS,
                     "awake_seconds_run": 9000.0, "renewals": 3, "holds": 1}
    assert second == {"dispatch": "b", "elapsed_seconds": 3600.0, "limit_seconds": 3600}


def test_the_holder_quiet_reading_counts_only_the_turn_nobody_prompted_across_three_check_ins(tmp_path):
    """Each check-in turn is a wait's end, a `check-in` and a `lease renew`, then the wait again."""
    projects = tmp_path / "projects"
    write_transcript(projects, [
        heard(minutes(0)), *waited("w0", minutes(0) + timedelta(seconds=1)),
        *check_in_turn(1, minutes(1), "w0-0"),
        *check_in_turn(2, minutes(2), "w1-0"),
        reply("unasked", minutes(2) + timedelta(seconds=30)),
        *check_in_turn(3, minutes(3), "w2-0"),
    ])
    found = ht.handoff_quiet(SESSION, minutes(0), minutes(10), builder="b" * 32, change=("o/r", 5, 7),
                             home=projects)
    assert found["calls"] == [] and found["launches"] == [] and found["unresolved"] == []
    assert [item["message_id"] for item in found["unprompted"]] == ["unasked"]
    assert found["status"] == "not-quiet"
    row = route_report._quiet(found)
    assert (row["reading"], row["reason"]) == ("fails", "0 call(s), 0 launch(es) and 1 unprompted reply(ies) "
                                                        "during the handoff")


@pytest.mark.parametrize("command,kinds", [
    (CHECK_IN, set()),
    (RENEW, set()),
    (r'python -B lib/work.py lease end --reason run --repo o/r --issue 5', set()),
    (r'python -B lib/work.py --repo o/r lease hold --reason "run handoff later" --issue 5', set()),
    # Negative controls: a stage the holder runs still acts, whatever its reason says.
    (r'python -B lib/work.py run handoff --resume-reason "lease lapsed" --repo o/r --issue 5', {"work-run"}),
    (r'python -B lib/work.py --repo o/r run check-in', {"work-run"}),
])
def test_neither_check_in_nor_lease_is_the_holder_acting_and_a_run_still_is(command, kinds):
    assert ht._call_kinds("Bash", {"command": command}, set(), ("o/r", 5, 7))[0] == kinds


def test_only_the_entrances_check_in_command_is_a_check_in():
    assert ht._runs_check_in("Bash", {"command": CHECK_IN})
    assert not ht._runs_check_in("Bash", {"command": WAIT})
    assert not ht._runs_check_in("Bash", {"command": "python -B lib/work.py run handoff --resume-reason check-in"})
    assert not ht._runs_check_in("Read", {"command": CHECK_IN})


def test_the_check_in_cache_rule_is_keep_warms():
    import keep_warm
    assert (ht.WRITE_ALLOWANCE_TOKENS, ht.WRITE_SHARE) == (keep_warm.WRITE_ALLOWANCE_TOKENS, keep_warm.WRITE_SHARE)
    assert ht.cache_rewrite({"cache_read": 100000, "cache_creation": 20000}) is None
    assert ht.cache_rewrite({"cache_read": 1000000, "cache_creation": 50000}) is None
    assert ht.cache_rewrite({"cache_read": 100000, "cache_creation": 20001}) is not None
    assert ht.cache_rewrite({"cache_read": 0, "cache_creation": 10}) == "its first call read nothing and wrote 10"
