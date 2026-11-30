"""A first reading has two readers from one ordered list, a reread has one, and every reader is told what each kind means.

Design: lib/DESIGN.md#the-cold-reader
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cold_reader  # noqa: E402
from test_cold_reader import repository, build  # noqa: E402,F401

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_a_record_seals_its_reader_round_and_seat": 92,
    "test_a_first_reading_launches_two_readers_together_each_on_its_own_tree_and_record": 99,
    "test_neither_reader_is_told_or_carries_anything_of_the_others_account": 99,
    "test_a_reader_list_that_cannot_be_read_refuses_the_reading_before_anything_exists": 25,
    "test_each_readers_record_and_request_name_its_list_place_and_what_was_passed_over": 99,
    "test_a_reader_ending_without_an_account_is_replaced_by_the_next_entry_and_the_round_still_clears": 150,
    "test_with_no_entry_left_the_surviving_readers_entry_reads_again_and_the_round_says_one_model": 173,
    "test_a_round_whose_every_entry_fails_ends_nonzero_naming_each_ending": 173,
    "test_a_per_issue_override_reads_first_and_a_reread_has_one_reader": 157,
    "test_with_no_override_a_reread_is_the_first_launchable_entry": 157,
    "test_each_reader_is_staffed_against_the_builder_and_runs_one_attempt": 99,
    "test_a_seat_told_to_withhold_its_fallback_runs_one_attempt_while_others_keep_theirs": 14,
    "test_with_no_machine_file_the_records_name_the_shipped_list": 99,
    "test_an_adopter_with_one_vendor_on_its_list_gets_two_readers_on_it": 99,
    "test_each_open_binds_its_own_readers_account_and_any_other_is_set_aside": 110,
    "test_the_gate_holds_until_every_reader_of_the_round_has_its_open": 115,
    "test_two_readers_flags_on_one_line_both_stand_and_an_acceptance_clears_only_its_readers": 104,
    "test_neither_readers_first_reading_clears_the_others_flags": 100,
    "test_either_readers_can_tell_no_orders_a_why_check": 117,
    "test_the_next_fix_check_carries_every_standing_flag_of_both_readers_and_each_verdict_clears_its_own": 187,
    "test_a_clean_closes_the_round_only_after_both_opens_and_the_builders_review": 119,
    "test_a_flag_outside_the_change_in_either_readers_account_stands_nowhere": 117,
    "test_the_release_report_gives_each_reader_its_model_cost_flags_overlap_fixes_and_acceptances": 148,
    "test_a_ready_record_names_every_readers_report_of_the_latest_round": 177,
    "test_the_reviewers_read_report_dates_the_first_reading_by_its_rounds_earliest_launch": 97,
    "test_the_pair_situation_picks_two_readers_with_codex_held_and_prints_both_trees": 106,
    "test_judge_and_report_pair_print_the_gates_reading_and_each_readers_row": 115,
    "test_pick_reads_the_list_in_the_home_it_is_given_and_names_a_broken_line": 3,
    "test_an_open_set_aside_for_its_staffing_reserves_nothing_for_its_corrected_repost": 108,
    "test_a_clean_is_checked_against_the_reader_of_its_round_whose_staffing_it_names": 120,
    "test_a_first_reading_left_with_one_account_is_no_reading_and_the_first_reading_is_owed_again": 144,
}


LIB = Path(__file__).resolve().parents[1]
STANDARD = LIB.parent / "skills" / "authoring" / "references" / "code-reasons.md"
FROZEN = LIB / "tests" / "fixtures" / "cold_reader_prompts_v1_v2.json"
# The seven meanings, held apart from the shipped ones, so a line that drifts from its meaning fails here.
AFFIRMED_MEANINGS = {
    "cannot-tell": "nothing in the reader's root says what a changed section as a whole is for or why it is that "
                   "way, or a design document says the code does what it no longer does",
    "missing-reason": "a line where a newcomer would ask why, and the code can't answer by itself, has no one-line "
                      "reason; or code a design document covers, or code the change adds, doesn't open with a "
                      "pointer to its section",
    "what-comment": "a comment says what the code does, answers what no newcomer would ask, stands where a name or a "
                    "structure could answer instead, repeats the pointer its file opens with, or needs more than one "
                    "line",
    "changeable-number": "a reason states a number that can change",
    "history": "a reason, a heading or a design document carries history, such as an issue, a pull request, a date, "
               "where something came from or how it used to work; or code points at a decision record or an issue "
               "rather than at its section",
    "dead-end-pointer": "a pointer's path or anchor names no section, or the section it names doesn't cover the code "
                        "that points to it",
    "in-force-missing": "the section a pointer names doesn't link a decision in force behind the code, such as one "
                        "the change adds or supersedes",
}


def kind_lines(prompt: str) -> dict[str, str]:
    found = {}
    for line in prompt.splitlines():
        for kind in cold_reader.FLAG_KINDS:
            if line.startswith(f"- `{kind}`: "):
                assert kind not in found, f"two lines for {kind}"
                found[kind] = line[len(f"- `{kind}`: "):].removesuffix(".")
    return found


def sealed(mode: str) -> dict:
    flags = [{"id": "F1", "reading": "d" * 64, "position": 0, "path": "a.py", "lines": "2",
              "kind": "what-comment", "text": "the line restates the code"}]
    return {"schema_version": cold_reader.SCHEMA_VERSION, "mode": mode, "coverage": {}, "whole": mode != "fix-check",
            "earlier_flags": [] if mode == "first" else flags}


@pytest.mark.parametrize("mode", cold_reader.MODES)
def test_every_mode_tells_its_reader_what_each_of_the_seven_kinds_stands_for(mode):
    assert cold_reader.FLAG_KINDS == ("cannot-tell", "missing-reason", "what-comment", "changeable-number",
                                      "history", "dead-end-pointer", "in-force-missing")
    prompt = cold_reader.compose_prompt(sealed(mode), "STANDARD", "diff", "excerpts").decode("utf-8")
    assert kind_lines(prompt) == AFFIRMED_MEANINGS
    assert cold_reader.KIND_MEANINGS == AFFIRMED_MEANINGS


def test_readings_recorded_before_this_version_recompose_to_the_prompts_they_were_launched_with():
    frozen = json.loads(FROZEN.read_text("utf-8"))
    standard = STANDARD.read_text("utf-8")
    # The prompts were composed with the standard as it stood, so a changed standard would explain a difference.
    assert hashlib.sha256(standard.encode("utf-8")).hexdigest() == frozen["standard_sha256"]
    names = set()
    for case in frozen["cases"]:
        names.add((case["metadata"]["schema_version"], cold_reader.mode_of(case["metadata"])))
        composed = cold_reader.compose_prompt(case["metadata"], standard, case["diff"], case["excerpts"])
        assert composed.decode("utf-8") == case["prompt"], case["name"]
        assert not kind_lines(case["prompt"])
    assert names == {(1, "first"), (2, "first"), (2, "fix-check"), (2, "why-check")}


def test_a_record_seals_its_reader_round_and_seat(repository):
    reader = {"vendor": "claude", "model": "claude-opus-5-5", "effort": "xhigh", "source": "shipped list",
              "place": 1, "passed_over": []}
    record = cold_reader.load_metadata(cold_reader.build_tree(
        source=repository.root, output=repository.readings / "seat-1", work="o/r#1", producer_version="0.228.0",
        base_tip=repository.base, head=repository.head, covered=None, branch="feature/fixture-branch",
        numbers=[], records_home=repository.home, reader=reader, round_id="r" * 32, seat=2))
    assert (record["schema_version"], record["reader"], record["round"], record["seat"]) == (3, reader, "r" * 32, 2)
    alone = cold_reader.load_metadata(build(repository, name="alone"))
    assert alone["round"] != record["round"] and alone["seat"] == 1


# A change read by the stage, each reader's launch stood in for by a launcher that writes its bundle.

import threading  # noqa: E402
import time  # noqa: E402
import uuid  # noqa: E402

import dispatch_seat  # noqa: E402
import test_work  # noqa: E402
import work  # noqa: E402
from test_cold_reader import (WORK, Change, clean, flagged, option, reader_list as machine_list,  # noqa: E402
                              recheck, seat_outputs)

EM = cold_reader.EM_DASH


@pytest.fixture
def change(tmp_path, monkeypatch):
    return Change(tmp_path, monkeypatch)


class Launchers:
    """Stand-in launchers: each launch writes the bundle its seat would, ending as its model's script says.

    An ending is `success` (the account given), `refused` (an account the form check refuses), `unavailable`,
    `timeout` or `no-return`; a model's endings are taken in order, then it succeeds.
    """

    def __init__(self, change, monkeypatch, accounts=None, endings=None, delay=0.0, builder="claude"):
        self.change, self.accounts, self.endings, self.delay = change, accounts or {}, endings or {}, delay
        self.calls, self.lock = [], threading.Lock()
        monkeypatch.setattr(work, "_invoke_recipient", self)
        monkeypatch.setattr(work, "_runtime_argument", lambda vendor, _explicit=None: [f"--{vendor}", "fixture-cli"])
        monkeypatch.setattr(dispatch_seat, "is_windows", lambda: False)
        monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: (builder, "fixture build bundle"))
        self.outputs = seat_outputs(change, monkeypatch)

    def __call__(self, command, _deadline, runner=None):
        started = time.monotonic()
        vendor = option(command, "--vendor")
        model = option(command, f"--{vendor}-model")
        output = Path(option(command, "--output"))
        with self.lock:
            script = self.endings.setdefault(model, [])
            ending = script.pop(0) if script else "success"
        time.sleep(self.delay)
        output.parent.mkdir(parents=True, exist_ok=True)
        dispatch = uuid.uuid4().hex
        degraded = vendor == option(command, "--own-vendor")
        reason = option(command, "--same-vendor-reason") if degraded and "--same-vendor-reason" in command else None
        with self.lock:
            launched, completed = self.change.tick(), self.change.tick()
        request = {"schema_version": work.records.SCHEMA_VERSION, "work": WORK, "stage": "cold-reader",
                   "root": option(command, "--root"), "dispatch_id": dispatch, "launched_at": launched,
                   "settings_source": option(command, "--settings-source"),
                   "lineage_branch": option(command, "--lineage-branch"),
                   "lineage_pull_request": int(option(command, "--lineage-pull-request")),
                   "retry_of": option(command, "--retry-of") if "--retry-of" in command else None}
        # A reread is answered in a reread's form, with no earlier flag standing unless the test says so.
        reread = b"This is a reread." in Path(option(command, "--dispatch")).read_bytes()
        account = self.accounts.get((model, "reread") if reread else model, recheck() if reread else clean())
        if ending == "refused":
            account = account.replace("## Sections", "## Not a heading")
        outcome = {"success": "success", "refused": "success", "unavailable": "unavailable",
                   "timeout": "interrupted", "no-return": "error"}[ending]
        usage = {"change": {"repository": "example/product", "issue": 12, "unknown_reason": None},
                 "dispatch": {"id": dispatch, "requested_vendor": vendor, "actual_vendor": vendor,
                              "stage": "cold-reader", "continuity": "fresh", "launched_at": "2026-11-29T12:00:00Z",
                              "completed_at": "2026-11-29T12:10:00Z", "staffing_status": "qualified"},
                 "model": {"requested": model, "reported": [model], "reported_unknown_reason": None},
                 "tokens": {"input": 1_000_000, "cached_input": 0, "output": 100_000},
                 "tokens_unknown_reason": None, "additional_native_classes": {}, "scope": "invocation",
                 "source_field": "turn.completed.usage", "raw_source": "fixture.stdout.log",
                 "runtime_version": "fixture 1", "runtime_version_unknown_reason": None}
        attempt = {"vendor": vendor, "model": model, "effort": option(command, f"--{vendor}-effort"),
                   "outcome": outcome, "reason": {"unavailable": "usage or rate limit"}.get(ending, ""),
                   "elapsed_seconds": 1.0, "usage": usage}
        run = {"schema_version": work.records.SCHEMA_VERSION, "outcome": outcome, "completed_at": completed,
               "staffing_status": ("degraded" if degraded else "qualified") if outcome == "success" else "unfilled",
               "staffing_qualification": {"same_vendor_reason": reason}, "attempts": [attempt],
               "result": {"source_output": None}}
        if ending == "timeout":
            run["interruption_cause"] = "ceiling"
        if outcome == "success":
            output.write_text(account, encoding="utf-8")
            output.with_name(output.name + ".source.bin").write_text(account, encoding="utf-8")
            run["result"]["source_output"] = str(output.with_name(output.name + ".source.bin"))
        output.with_name(output.name + ".dispatch.bin").write_bytes(Path(option(command, "--dispatch")).read_bytes())
        output.with_name(output.name + ".request.json").write_text(json.dumps(request), encoding="utf-8")
        output.with_name(output.name + ".run.json").write_text(json.dumps(run), encoding="utf-8")
        with self.lock:
            self.calls.append({"command": command, "vendor": vendor, "model": model, "output": output,
                               "ending": ending, "started": started, "ended": time.monotonic(),
                               "dispatch": dispatch})
        return 0 if outcome == "success" else 1


def run_reading(change, capsys):
    fixture = change.state()
    work.validate_marker_claims(fixture)
    decision = work.Decision("cold-reader", True, "fresh", "holder-named-stage")
    capsys.readouterr()
    code = work._execute_cold_reader(fixture, decision, dispatch_path=None, tree_metadata=None,
                                     timeout_seconds=600, claude_path=None, codex_path=None)
    report = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")][-1]
    return code, report


def sealed_record(change, call):
    return cold_reader.load_metadata(cold_reader.reading_record(Path(option(call["command"], "--root")), change.home))


def post_opens(change, review="No misreading."):
    """Post one `open` per reading of the latest round, each opening with its reader's line, in seat order."""
    fixture = change.state()
    work.validate_marker_claims(fixture)
    readings = work._latest_round(work._cold_readings(fixture))
    for reading in readings:
        run = reading["run"]
        reason = (run.get("staffing_qualification") or {}).get("same_vendor_reason")
        written = review(reading) if callable(review) else review
        change.post(f"<!-- tradecraft:cold-reading:v1 head={reading['head']} status=open "
                    f"staffing_status={run['staffing_status']}" + (f" same_vendor_reason={reason}" if reason else "")
                    + f" -->\n{work._reader_label(reading)}\n\n" + reading["return"]
                    + "\n\n### Holder's review against the brief\n\n" + written + "\n")
    return readings


@pytest.mark.cold_reading
def test_a_first_reading_launches_two_readers_together_each_on_its_own_tree_and_record(change, monkeypatch, capsys):
    launchers = Launchers(change, monkeypatch)
    # Each launch returns only once the other has started, so a second launch that waited on the first never starts.
    both = threading.Barrier(2, timeout=120)

    def launch(command, deadline, runner=None):
        both.wait()
        return launchers(command, deadline, runner)
    monkeypatch.setattr(work, "_invoke_recipient", launch)
    code, report = run_reading(change, capsys)
    assert code == 0 and report["form"] == "pass" and [seat["seat"] for seat in report["readers"]] == [1, 2]
    calls = launchers.calls
    assert len(calls) == 2
    # Both started before either returned, within a minute of each other.
    assert not both.broken
    assert abs(calls[0]["started"] - calls[1]["started"]) <= 60
    assert len({option(call["command"], "--root") for call in calls}) == 2
    records = [sealed_record(change, call) for call in calls]
    assert {record["schema_version"] for record in records} == {3}
    assert len({record["round"] for record in records}) == 1 and sorted(r["seat"] for r in records) == [1, 2]
    assert len({record["metadata_sha256"] for record in records}) == 2
    assert {(call["vendor"], call["model"]) for call in calls} == {("claude", "claude-opus-5-5"),
                                                                    ("codex", "gpt-6.2-sol")}
    assert len({call["output"] for call in calls}) == 2


@pytest.mark.cold_reading
def test_neither_reader_is_told_or_carries_anything_of_the_others_account(change, monkeypatch, capsys):
    token = "UNIQUE-ACCOUNT-OF-THE-FIRST-READER"
    launchers = Launchers(change, monkeypatch, accounts={"claude-opus-5-5": clean().replace(
        "opens with its pointer", "opens with its pointer " + token)})
    written = threading.Event()
    compose = cold_reader.compose_prompt

    def compose_after_the_first_return(metadata, *args, **kwargs):
        # The second seat composes only once the first has returned, so anything leaking would be there to find.
        if metadata.get("seat") == 2:
            assert written.wait(30)
        return compose(metadata, *args, **kwargs)

    def launch(command, deadline, runner=None):
        code = launchers(command, deadline, runner)
        if option(command, "--vendor") == "claude":
            written.set()
        return code

    monkeypatch.setattr(work.cold_reader, "compose_prompt", compose_after_the_first_return)
    monkeypatch.setattr(work, "_invoke_recipient", launch)
    code, _report = run_reading(change, capsys)
    assert code == 0 and len(launchers.calls) == 2
    second = next(call for call in launchers.calls if call["vendor"] == "codex")
    first = next(call for call in launchers.calls if call["vendor"] == "claude")
    assert token in first["output"].read_text("utf-8")
    prompt = Path(option(second["command"], "--dispatch")).read_bytes()
    assert token.encode() not in prompt
    root = Path(option(second["command"], "--root"))
    assert not any(token.encode() in path.read_bytes() for path in root.rglob("*") if path.is_file())
    # Both readers are told the same thing.
    assert Path(option(first["command"], "--dispatch")).read_bytes() == prompt


def pick(monkeypatch, *, held=(), missing=(), count=2, override=None, entries=None):
    holds = Path.home() / ".tradecraft" / "vendor-holds"
    holds.parent.mkdir(parents=True, exist_ok=True)
    holds.write_text("".join(f"{vendor} 2999-01-01T00:00:00Z\n" for vendor in held), encoding="utf-8")
    monkeypatch.setattr(dispatch_seat, "is_windows", lambda: False)
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, _explicit=None: (
        [f"--{vendor}-unavailable-reason", f"{vendor} was not found"] if vendor in missing else [f"--{vendor}", "cli"]))
    if entries is not None:
        machine_list(*entries)
    state = test_work.state(override) if override else test_work.state()
    work.validate_marker_claims(state)
    return work._pick_readers(state, count, {"claude": None, "codex": None})


def places(chosen):
    return [(reader["place"], reader["vendor"], reader["model"]) for reader in chosen.readers]


def test_the_pair_is_the_first_two_entries_that_can_launch(monkeypatch):
    chosen = pick(monkeypatch)
    assert places(chosen) == [(1, "claude", "claude-opus-5-5"), (2, "codex", "gpt-6.2-sol")]
    assert all(reader["source"] == "shipped list" for reader in chosen.readers)
    held = pick(monkeypatch, held=("codex",))
    assert places(held) == [(1, "claude", "claude-opus-5-5"), (3, "claude", "claude-fable-5-2")]
    assert held.readers[1]["passed_over"] == [{"place": 2, "entry": "codex:gpt-6.2-sol:xhigh",
                                               "reason": "owner hold until 2999-01-01T00:00:00+00:00"}]


def test_with_one_entry_launchable_it_reads_twice_and_names_every_entry_passed_over(monkeypatch):
    chosen = pick(monkeypatch, missing=("claude",))
    assert places(chosen) == [(2, "codex", "gpt-6.2-sol"), (2, "codex", "gpt-6.2-sol")]
    assert [item["place"] for item in chosen.readers[1]["passed_over"]] == [1, 3]
    assert cold_reader.one_model([{"reader": reader} for reader in chosen.readers]) is True


def test_a_machine_file_replaces_the_shipped_list(monkeypatch):
    chosen = pick(monkeypatch, entries=("claude:claude-fable-5-2:high", "claude:claude-opus-5-5:max"))
    assert places(chosen) == [(1, "claude", "claude-fable-5-2"), (2, "claude", "claude-opus-5-5")]
    assert chosen.readers[0]["source"].startswith("machine file ")
    assert chosen.readers[1]["effort"] == "max"


@pytest.mark.cold_reading
@pytest.mark.parametrize(("content", "named"), [
    (None, "cannot read the reader list"), ("", "names no entry"), ("claude:claude-opus-5-5\n", "reader-list:1"),
    ("claude:claude-opus-5-5:xhigh\ngemini:pro:high\n", "reader-list:2"),
    ("codex:gpt-6.2-sol:max\n", "reader-list:1"), (b"\xff\xfe", "not UTF-8"),
])
def test_a_reader_list_that_cannot_be_read_refuses_the_reading_before_anything_exists(
        change, monkeypatch, capsys, content, named):
    path = Path.home() / ".tradecraft" / "reader-list"
    path.parent.mkdir(parents=True, exist_ok=True)
    if content is None:
        path.mkdir()  # a folder where the file belongs can't be read as one
    elif isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    launchers = Launchers(change, monkeypatch)
    temp = Path(work.tempfile.gettempdir())
    before_trees = set(temp.glob("tradecraft-reading-*"))
    before = set(change.home.rglob("*"))
    code, report = run_reading(change, capsys)
    assert code == 0 and report["reason"] == "cold-reading-readers-refused" and named in report["detail"]
    assert str(path) in report["detail"]
    assert launchers.calls == [] and launchers.outputs == []
    assert set(temp.glob("tradecraft-reading-*")) == before_trees
    assert set(change.home.rglob("*")) == before


@pytest.mark.cold_reading
def test_each_readers_record_and_request_name_its_list_place_and_what_was_passed_over(change, monkeypatch, capsys):
    holds = Path.home() / ".tradecraft" / "vendor-holds"
    holds.parent.mkdir(parents=True, exist_ok=True)
    holds.write_text("codex 2999-01-01T00:00:00Z\n", encoding="utf-8")
    launchers = Launchers(change, monkeypatch)
    code, _report = run_reading(change, capsys)
    assert code == 0
    by_model = {call["model"]: call for call in launchers.calls}
    fable = sealed_record(change, by_model["claude-fable-5-2"])["reader"]
    assert (fable["source"], fable["place"]) == ("shipped list", 3)
    assert fable["passed_over"] == [{"place": 2, "entry": "codex:gpt-6.2-sol:xhigh",
                                     "reason": "owner hold until 2999-01-01T00:00:00+00:00"}]
    request = json.loads(by_model["claude-fable-5-2"]["output"].with_name("result.md.request.json").read_text("utf-8"))
    assert json.loads(request["settings_source"].removeprefix("cold reader ")) == {
        key: fable[key] for key in ("source", "place", "passed_over")}


ENDINGS = ("unavailable", "refused", "timeout", "no-return")


@pytest.mark.cold_reading
@pytest.mark.parametrize("ending", ENDINGS)
def test_a_reader_ending_without_an_account_is_replaced_by_the_next_entry_and_the_round_still_clears(
        change, monkeypatch, capsys, ending):
    launchers = Launchers(change, monkeypatch, endings={"gpt-6.2-sol": [ending]})
    code, report = run_reading(change, capsys)
    assert code == 0 and report["form"] == "pass"
    failed = next(call for call in launchers.calls if call["model"] == "gpt-6.2-sol")
    replacement = next(call for call in launchers.calls if call["model"] == "claude-fable-5-2")
    assert option(replacement["command"], "--retry-of") == failed["dispatch"]
    reader = sealed_record(change, replacement)["reader"]
    assert reader["place"] == 3 and reader["passed_over"][-1]["place"] == 2
    assert reader["passed_over"][-1]["reason"].startswith({
        "unavailable": "unavailable", "refused": "its account failed the form check", "timeout": "timed out",
        "no-return": "ended with no return"}[ending])
    seat = next(seat for seat in report["readers"] if seat["seat"] == 2)
    assert [item["dispatch"] for item in seat["replaced"]] == [failed["dispatch"]]
    # The failed reader owes no `open`: one for each reading whose return the form check took clears the round.
    readings = post_opens(change)
    assert len(readings) == 2 and {reading["record"]["seat"] for reading in readings} == {1, 2}
    assert change.decide().reason == "cold-reading-close"
    change.post_clean()
    assert change.decide().stage == "proof"


@pytest.mark.cold_reading
def test_with_no_entry_left_the_surviving_readers_entry_reads_again_and_the_round_says_one_model(
        change, monkeypatch, capsys):
    launchers = Launchers(change, monkeypatch, endings={"gpt-6.2-sol": ["unavailable"],
                                                        "claude-fable-5-2": ["timeout"]})
    code, _report = run_reading(change, capsys)
    assert code == 0
    survivors = [call for call in launchers.calls if call["model"] == "claude-opus-5-5"]
    assert len(survivors) == 2
    records = sorted((sealed_record(change, call) for call in survivors), key=lambda record: record["seat"])
    assert [record["seat"] for record in records] == [1, 2]
    assert [item["place"] for item in records[1]["reader"]["passed_over"]] == [2, 3]
    # The first reader's record is never rewritten, so it says nothing of one model; the round says it.
    assert "one_model" not in records[0] and records[0]["reader"]["passed_over"] == []
    post_opens(change)
    fixture = change.state()
    work.validate_marker_claims(fixture)
    rows = work._cold_reading_measures(fixture)["readings"]
    assert [row["one_model"] for row in rows] == [True, True]


@pytest.mark.cold_reading
def test_a_round_whose_every_entry_fails_ends_nonzero_naming_each_ending(change, monkeypatch, capsys):
    machine_list("claude:claude-opus-5-5:xhigh", "codex:gpt-6.2-sol:xhigh")
    launchers = Launchers(change, monkeypatch, endings={"claude-opus-5-5": ["no-return"] * 3,
                                                        "gpt-6.2-sol": ["unavailable"] * 3})
    code, report = run_reading(change, capsys)
    assert code == 1 and report["form"] == "fail"
    assert all(seat["form"] == "fail" for seat in report["readers"])
    endings = [item["ending"] for seat in report["readers"] for item in seat["replaced"]]
    assert endings and all(ending for ending in endings)
    assert len(launchers.calls) <= 4


@pytest.mark.cold_reading
def test_a_per_issue_override_reads_first_and_a_reread_has_one_reader(change, monkeypatch, capsys):
    change.post("<!-- tradecraft:model-override:v1 cold_reader=codex:gpt-6.2-sol:xhigh -->")
    launchers = Launchers(change, monkeypatch)
    run_reading(change, capsys)
    records = {call["model"]: sealed_record(change, call) for call in launchers.calls}
    assert records["gpt-6.2-sol"]["reader"]["source"] == "per-issue override"
    assert records["gpt-6.2-sol"]["reader"]["place"] is None and records["gpt-6.2-sol"]["seat"] == 1
    assert records["claude-opus-5-5"]["reader"]["place"] == 1 and records["claude-opus-5-5"]["seat"] == 2
    post_opens(change)
    change.commit({"a.py": "# Design: design/x.md#s\nA = 2\n"})
    launchers.calls.clear()
    run_reading(change, capsys)
    assert [(call["vendor"], call["model"]) for call in launchers.calls] == [("codex", "gpt-6.2-sol")]


@pytest.mark.cold_reading
@pytest.mark.parametrize(("held", "expected"), [((), "claude-opus-5-5"), (("claude",), "gpt-6.2-sol")])
def test_with_no_override_a_reread_is_the_first_launchable_entry(change, monkeypatch, capsys, held, expected):
    launchers = Launchers(change, monkeypatch)
    run_reading(change, capsys)
    post_opens(change)
    change.commit({"a.py": "# Design: design/x.md#s\nA = 2\n"})
    holds = Path.home() / ".tradecraft" / "vendor-holds"
    holds.parent.mkdir(parents=True, exist_ok=True)
    holds.write_text("".join(f"{vendor} 2999-01-01T00:00:00Z\n" for vendor in held), encoding="utf-8")
    launchers.calls.clear()
    _code, report = run_reading(change, capsys)
    assert report.get("mode") == "fix-check", (report.get("reason"), report.get("detail"))
    assert report["mode"] == "fix-check" and [call["model"] for call in launchers.calls] == [expected]


@pytest.mark.cold_reading
def test_each_reader_is_staffed_against_the_builder_and_runs_one_attempt(change, monkeypatch, capsys):
    launchers = Launchers(change, monkeypatch, builder="claude")
    run_reading(change, capsys)
    for call in launchers.calls:
        assert "--no-fallback" in call["command"] and option(call["command"], "--own-vendor") == "claude"
    readings = post_opens(change)
    staffing = {reading["record"]["reader"]["vendor"]: (reading["run"]["staffing_status"],
                (reading["run"].get("staffing_qualification") or {}).get("same_vendor_reason"))
                for reading in readings}
    assert staffing == {"claude": ("degraded", "owner-selected-claude-implementer"), "codex": ("qualified", None)}
    fixture = change.state()
    work.validate_marker_claims(fixture)
    assert len(work._opened_readings(fixture, work._cold_readings(fixture))) == 2


def test_a_seat_told_to_withhold_its_fallback_runs_one_attempt_while_others_keep_theirs(tmp_path, monkeypatch):
    stand_in = Path(__file__).resolve().parent / "seat_cli.py"
    scenario = tmp_path / "scenario.json"
    scenario.write_text(json.dumps({"claude": {"message": "Not logged in"}, "codex": {"message": "fine"}}),
                        encoding="utf-8")
    monkeypatch.setattr(dispatch_seat, "resolve_command", lambda vendor, _explicit: [
        sys.executable, str(stand_in), vendor, str(scenario)])
    monkeypatch.setattr(dispatch_seat.records, "runtime_version", lambda *_: "fixture-cli 1.0")
    monkeypatch.setattr(dispatch_seat, "is_windows", lambda: False)
    root = tmp_path / "root"
    root.mkdir()
    for words in (["init", "-q"], ["-c", "user.name=f", "-c", "user.email=f@e.invalid", "commit", "-q",
                                   "--allow-empty", "-m", "x"], ["checkout", "-q", "--detach"]):
        subprocess.run(["git", "-C", str(root), *words], check=True, stdin=subprocess.DEVNULL, capture_output=True)
    dispatch = tmp_path / "dispatch.md"
    dispatch.write_text("read", encoding="utf-8")

    def attempts(name, *extra):
        output = tmp_path / name / "result.md"
        args = ["--dispatch", str(dispatch), "--root", str(root), "--vendor", "claude", "--own-vendor", "codex",
                "--work", "o/r#1", "--stage", "cold-reader", "--settings-source", "fixture",
                "--settings-scope", "cold-reader", "--classification", "cold", "--requires", "read",
                "--output", str(output), "--timeout-seconds", "60", "--claude", "x", "--codex", "x", *extra]
        dispatch_seat.run_dispatch(dispatch_seat.parser().parse_args(args))
        return json.loads(output.with_name("result.md.run.json").read_text("utf-8"))["attempts"]

    assert [attempt["vendor"] for attempt in attempts("withheld", "--no-fallback")] == ["claude"]
    assert [attempt["vendor"] for attempt in attempts("kept")] == ["claude", "codex"]


@pytest.mark.cold_reading
def test_with_no_machine_file_the_records_name_the_shipped_list(change, monkeypatch, capsys):
    launchers = Launchers(change, monkeypatch)
    run_reading(change, capsys)
    assert {sealed_record(change, call)["reader"]["source"] for call in launchers.calls} == {"shipped list"}


@pytest.mark.cold_reading
def test_an_adopter_with_one_vendor_on_its_list_gets_two_readers_on_it(change, monkeypatch, capsys):
    machine_list("claude:claude-opus-5-5:xhigh", "claude:claude-fable-5-2:high")
    launchers = Launchers(change, monkeypatch)
    code, _report = run_reading(change, capsys)
    assert code == 0 and sorted(call["model"] for call in launchers.calls) == ["claude-fable-5-2", "claude-opus-5-5"]
    assert {call["vendor"] for call in launchers.calls} == {"claude"}


# The gate over a round of two readers, built as the stage builds them without launching anything.

from test_cold_reader import BRANCH, accept, bundle  # noqa: E402


def read_pair(change, first, second, *, usage=None):
    """Two readers of one round: each its own tree, sealed record and bundle, seats 1 and 2."""
    round_id = uuid.uuid4().hex
    order = change.order()
    names = []
    for seat, (account, (vendor, model)) in enumerate(
            ((first, ("claude", "claude-opus-5-5")), (second, ("codex", "gpt-6.2-sol"))), 1):
        change.readings += 1
        name = f"reading-{change.readings}"
        reader = {"vendor": vendor, "model": model, "effort": "xhigh", "source": "shipped list", "place": seat,
                  "passed_over": []}
        cold_reader.build_tree(source=change.root, output=change.trees / name, work=WORK, producer_version="0.228.0",
                               base_tip=change.base, head=change.head, covered=None, branch=BRANCH, numbers=[12],
                               records_home=change.home, order=order, reader=reader, round_id=round_id, seat=seat)
        bundle(change.store, name, account, change.trees / name, completed=change.tick())
        if usage is not None:
            run = change.store / f"{name}.run.json"
            run.write_text(json.dumps({**json.loads(run.read_text("utf-8")), "attempts": [
                {"vendor": vendor, "model": model, "effort": "xhigh", "outcome": "success",
                 "elapsed_seconds": 60.0, "usage": usage(vendor, model)}]}), encoding="utf-8")
        names.append(name)
    return names


def opened(change, account, seat, review="No misreading."):
    """One reader's `open`: the marker, the line naming its reader, its account whole, and the review."""
    label = {1: "Reader 1: claude claude-opus-5-5 at xhigh", 2: "Reader 2: codex gpt-6.2-sol at xhigh"}[seat]
    return change.post(f"<!-- tradecraft:cold-reading:v1 head={change.head} status=open staffing_status=degraded "
                       f"same_vendor_reason=owner-selected-claude-implementer -->\n{label}\n\n{account}\n\n"
                       f"### Holder's review against the brief\n\n{review}\n")


def plan(change):
    fixture = change.state()
    work.validate_marker_claims(fixture)
    return fixture, work._cold_reading_plan(fixture, change.head)


def flag_line(path, kind="what-comment", text="the second line restates the code", tell="yes"):
    return flagged(path, tell).replace("what-comment " + EM + " the second line restates the code",
                                       f"{kind} {EM} {text}")


@pytest.mark.cold_reading
def test_each_open_binds_its_own_readers_account_and_any_other_is_set_aside(change):
    one, two = flag_line("a.py", text="one reader's point"), flag_line("b.py", text="the other's point")
    read_pair(change, one, two)
    opened(change, one, 1)
    opened(change, two, 2)
    opened(change, clean().replace("opens with its pointer", "a hand-edited account"), 1)
    opened(change, one, 1)
    fixture, _plan = plan(change)
    bound = work._opened_readings(fixture, work._cold_readings(fixture))
    assert len(bound) == 2 and len({marker.source_id for marker in bound.values()}) == 2
    reasons = [claim["reason"] for claim in fixture.invalid_marker_claims if claim["name"] == "cold-reading"]
    assert reasons == ["cold-reading account differs from every retained cold-reader return",
                       "cold-reading account quotes a cold-reader return an earlier open already posted"]


@pytest.mark.cold_reading
def test_the_gate_holds_until_every_reader_of_the_round_has_its_open(change):
    read_pair(change, clean(), flag_line("a.py"))
    opened(change, clean(), 1)
    decision = change.decide()
    assert decision.reason == "cold-reading-post-owed" and "Reader 2: codex gpt-6.2-sol at xhigh" in decision.detail
    assert "Reader 1" not in decision.detail
    # A clean after one `open` of the round closes nothing.
    change.post_clean()
    assert change.decide().reason == "cold-reading-post-owed"


@pytest.mark.cold_reading
def test_two_readers_flags_on_one_line_both_stand_and_an_acceptance_clears_only_its_readers(change):
    one, two = flag_line("a.py", text="one reader's point"), flag_line("a.py", text="the other's point")
    read_pair(change, one, two)
    opened(change, one, 1)
    opened(change, two, 2, accept("a.py:1", "the line is plain"))
    _fixture, found = plan(change)
    standing = found["assessment"]["flags"]
    assert [flag["text"] for flag in standing] == ["one reader's point"]
    reading_two = found["readings"][1]
    assert reading_two["accepted"] == {0: "the line is plain"}


@pytest.mark.cold_reading
def test_neither_readers_first_reading_clears_the_others_flags(change):
    one, two = flag_line("a.py", text="one reader's point"), flag_line("a.py", text="the other's point")
    read_pair(change, one, two)
    _fixture, found = plan(change)
    assert sorted(flag["text"] for flag in found["assessment"]["flags"]) == ["one reader's point",
                                                                            "the other's point"]


@pytest.mark.cold_reading
def test_either_readers_can_tell_no_orders_a_why_check(change):
    read_pair(change, clean(), clean(tell="no"))
    first, second = opened(change, clean(), 1), opened(change, clean(tell="no"), 2)
    assert change.decide().reason == "cold-reading-review-owed"
    change.review(first + "\n" + second)
    decision = change.decide()
    assert (decision.reason, json.loads(decision.detail)["mode"]) == ("cold-reading-why-owed", "why-check")


@pytest.mark.cold_reading
def test_the_next_fix_check_carries_every_standing_flag_of_both_readers_and_each_verdict_clears_its_own(change):
    one, two = flag_line("a.py", text="one reader's point"), flag_line("b.py", text="the other's point")
    read_pair(change, one, two)
    first, second = opened(change, one, 1), opened(change, two, 2)
    # The builder's review of the round carries both readers' `open`s.
    assert change.decide().reason == "cold-reading-review-owed"
    fixture = change.state()
    work.validate_marker_claims(fixture)
    assert [marker.body for marker in work._owed_cold_reading(fixture)] == [first, second]
    change.review(first + "\n" + second)
    order = change.order()
    assert order["mode"] == "fix-check"
    assert [(flag["id"], flag["text"]) for flag in order["earlier_flags"]] == [
        ("F1", "one reader's point"), ("F2", "the other's point")]
    assert len({flag["reading"] for flag in order["earlier_flags"]}) == 2
    change.read(recheck([("F1", "answered"), ("F2", "not-answered")]))
    _fixture, found = plan(change)
    assert [(flag["text"], flag.get("carries")) for flag in found["assessment"]["flags"]] == [
        ("the other's point", "F2")]


@pytest.mark.cold_reading
def test_a_clean_closes_the_round_only_after_both_opens_and_the_builders_review(change):
    one, two = flag_line("a.py", text="one reader's point"), clean()
    read_pair(change, one, two)
    first = opened(change, one, 1, accept("a.py:1", "the line is plain"))
    second = opened(change, two, 2)
    assert change.decide().reason == "cold-reading-close"
    change.post_clean()
    assert change.decide().stage == "proof"
    assert first and second


@pytest.mark.cold_reading
def test_a_flag_outside_the_change_in_either_readers_account_stands_nowhere(change):
    old = flag_line("design/x.md", text="an old line of the pointed document")
    read_pair(change, old, old)
    opened(change, old, 1)
    opened(change, old, 2)
    _fixture, found = plan(change)
    assert found["assessment"]["flags"] == []
    assert all(not entry["stands"] for reading in found["readings"]
               for entry in found["assessment"]["placements"][reading["id"]])
    # Nothing stands, so the round closes with no acceptance and no builder turn.
    assert change.decide().reason == "cold-reading-close"


def usage_of(vendor, model):
    return {"change": {"repository": "example/product", "issue": 12, "unknown_reason": None},
            "dispatch": {"id": model, "requested_vendor": vendor, "actual_vendor": vendor, "stage": "cold-reader",
                         "continuity": "fresh", "launched_at": "2026-11-29T12:00:00Z",
                         "completed_at": "2026-11-29T12:10:00Z", "staffing_status": "qualified"},
            "model": {"requested": model, "reported": [model], "reported_unknown_reason": None},
            "tokens": ({"input": 1_000_000, "cached_input": 0, "output": 1_000_000} if vendor == "codex" else
                       {"models": {model: {"input": 1_000_000, "output": 1_000_000, "cache_creation": 0,
                                           "cache_read": 0}}}),
            "tokens_unknown_reason": None, "additional_native_classes": {}, "scope": "invocation",
            "source_field": "fixture", "raw_source": "fixture.stdout.log", "runtime_version": "fixture 1",
            "runtime_version_unknown_reason": None}


@pytest.mark.cold_reading
def test_the_release_report_gives_each_reader_its_model_cost_flags_overlap_fixes_and_acceptances(change):
    dash = EM
    one = clean().replace("## Flags\nnone", "## Flags\n" + "\n".join((
        f"a.py:1-2 {dash} what-comment {dash} shared with the other reader",
        f"b.py:1 {dash} missing-reason {dash} only this reader",
        f"design/x.md:3 {dash} what-comment {dash} outside the change")))
    two = clean().replace("## Flags\nnone", "## Flags\n" + f"a.py:2 {dash} history {dash} the same lines")
    read_pair(change, one, two, usage=usage_of)
    first = opened(change, one, 1, accept("b.py:1", "the pointer is planned", "missing-reason"))
    second = opened(change, two, 2)
    change.review(first + "\n" + second)
    change.read(recheck([("F1", "answered"), ("F2", "not-answered")]))
    fixture = change.state()
    work.validate_marker_claims(fixture)
    rows = work._cold_reading_measures(fixture)["readings"]
    assert [(row["seat"], row["mode"]) for row in rows[:2]] == [(1, "first"), (2, "first")]
    seat_one, seat_two, reread = rows
    for row in (seat_one, seat_two):
        for kept in ("mode", "checked", "outside", "flags", "accepted", "routed"):
            assert kept in row
    assert seat_one["round"] == seat_two["round"] != reread["round"]
    assert (seat_one["reader"]["model"], seat_two["reader"]["model"]) == ("claude-opus-5-5", "gpt-6.2-sol")
    assert seat_one["one_model"] is False and reread["one_model"] is None and reread["shared"] is None
    # Each reader is priced from its own bundle's usage with the price table.
    assert seat_one["cost"] == {"status": "known", "amount": "24", "currency": "USD", "floor_reasons": []}
    assert seat_two["cost"]["status"] == "known" and seat_two["cost"]["amount"] == "12"
    assert (seat_one["raised"], seat_two["raised"]) == (3, 1)
    assert (seat_one["shared"], seat_two["shared"]) == (1, 1)
    # F1 was reader 1's shared flag, answered by the reread; F2 was reader 2's, left standing.
    assert (seat_one["fixed"], seat_two["fixed"]) == (1, 0)
    assert (seat_one["accepted_count"], seat_two["accepted_count"]) == (1, 0)
    flag_lines = sum(1 for body in (first, second) for line in body.splitlines()
                     if cold_reader.FLAG_LINE.match(line))
    assert seat_one["raised"] + seat_two["raised"] == flag_lines


# The builder route: each reader of a round is its own report, and the ready record names every one.

import readiness  # noqa: E402


def counting_reports(change, names, monkeypatch):
    """Give each reading's bundle a dispatch and launch time, and count a builder's report of each."""
    dispatches = []
    for number, name in enumerate(names):
        request_path = change.store / f"{name}.request.json"
        request = json.loads(request_path.read_text("utf-8"))
        request.update(dispatch_id=f"{number:032x}", launched_at=change.tick())
        request_path.write_text(json.dumps(request), encoding="utf-8")
        dispatches.append(request["dispatch_id"])
    reports = [{"comment": 900 + number, "dispatch": dispatch, "counts": True, "invalid": [], "builder": "b" * 32,
                "stage": "cold-reader", "head": change.head, "criterion": None, "row": None, "outcome": "success",
                "findings": []} for number, dispatch in enumerate(dispatches)]
    monkeypatch.setattr(work, "builder_checks", lambda _state: {"check_dispatches": [], "quotations": [],
                                                                 "check_reports": reports})
    return dispatches


@pytest.mark.cold_reading
def test_a_ready_record_names_every_readers_report_of_the_latest_round(change, monkeypatch):
    earlier = read_pair(change, clean(), clean())
    change.commit({"a.py": "# Design: design/x.md#s\nA = 2\n"})
    latest = read_pair(change, clean(), clean())
    dispatches = counting_reports(change, [*earlier, *latest], monkeypatch)
    fixture = change.state()
    fixture.record_root = change.store
    work.validate_marker_claims(fixture)
    assert work._latest_round_reports(fixture) == dispatches[2:]
    owed = {"handoff": {"owed_checks": [{"stage": "cold-reader", "criterion": None, "row": None}]}}
    named = lambda *ids: {"checks": [{"stage": "cold-reader", "criterion": None, "row": None, "dispatch": dispatch}
                                     for dispatch in ids], "rows": []}  # noqa: E731
    one = work._owed_unnamed(fixture, named(dispatches[2]), change.head, owed, use_owed=False)
    assert one == [{"stage": "cold-reader", "criterion": None, "row": None, "dispatch": dispatches[3],
                    "reason": "owed-unnamed"}]
    assert work._owed_unnamed(fixture, named(*dispatches[2:]), change.head, owed, use_owed=False) == []


def test_a_replacement_readers_entry_pairs_with_the_launch_that_errored():
    checks = [{"stage": "cold-reader", "dispatch": "r" * 32, "relaunch_of": "f" * 32}]
    paired = readiness.relaunches(checks, ["f" * 32])
    assert paired["unpaired"] == [] and paired["pairs"][0][1]["dispatch"] == "r" * 32


def test_the_reviewers_read_report_dates_the_first_reading_by_its_rounds_earliest_launch(change, monkeypatch):
    names = read_pair(change, clean(), clean())
    counting_reports(change, list(reversed(names)), monkeypatch)
    fixture = change.state()
    work.validate_marker_claims(fixture)
    readings = work._cold_readings(fixture)
    earliest = min(reading["request"]["launched_at"] for reading in readings)
    report = work._reviewers_read_report(fixture, None)
    assert report["first_reading"]["launched_at"] == earliest


# The use session's driver: the pair, what the gate and the release report make of it, and the pick.

from test_cold_reader_rereads import driver, printed, tree_status  # noqa: E402

DRIVER = Path(__file__).resolve().parent / "reading_fixture.py"


def first_reader_account():
    return (f"## Sections\nshop/pricing.py:1-11 {EM} prices a basket.\n\n## Flags\n"
            f"shop/pricing.py:6 {EM} missing-reason {EM} the discount rate has no reason\n"
            f"shop/inventory.py:10 {EM} what-comment {EM} the comment restates the line\n\n"
            f"## Why this change was made\nCan tell: yes\nThe docstrings say why.\n\n"
            f"## Worth a look\nshop/pricing.py:6 {EM} a rate.\n")


def test_the_pair_situation_picks_two_readers_with_codex_held_and_prints_both_trees(tmp_path):
    before = tree_status()
    result = driver("pair", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "reader 1: claude claude-opus-5-5 at xhigh, place 1" in out
    assert "reader 2: claude claude-fable-5-2 at high, place 3; passed over: 2. codex:gpt-6.2-sol:xhigh" in out
    tree, written = printed(result)
    found = dict(line.split(": ", 1) for line in out.splitlines() if ": " in line)
    second = Path(found["second reading tree"])
    assert tree.is_dir() and second.is_dir() and tree != second and written.is_file()
    assert not tree.is_relative_to(DRIVER.parents[2]) and tree_status() == before


def test_judge_and_report_pair_print_the_gates_reading_and_each_readers_row(tmp_path):
    assert driver("pair", cwd=tmp_path).returncode == 0
    account = tmp_path / "pair-account.md"
    account.write_text(first_reader_account(), encoding="utf-8")
    judged = driver("judge", "pair", account, cwd=tmp_path)
    assert judged.returncode == 0, judged.stderr
    for part in ("form check: passes", "reader 1: claude claude-opus-5-5 at xhigh",
                 "reader 2: claude claude-fable-5-2 at high (stand-in account)",
                 "shared with the other reader: 1 of 2 raised", "(old-line)", "a fix-check by one reader"):
        assert part in judged.stdout, judged.stdout
    reported = driver("report", "pair", account, cwd=tmp_path)
    assert reported.returncode == 0, reported.stderr
    rows = [json.loads(block) for block in ("{" + part for part in reported.stdout.split("\n{")[1:])]
    assert [(row["seat"], row["raised"], row["shared"], row["one_model"]) for row in rows] == [
        (1, 2, 1, False), (2, 1, 1, False)]
    assert all(row["cost"]["status"] == "known" for row in rows)


def test_pick_reads_the_list_in_the_home_it_is_given_and_names_a_broken_line(tmp_path):
    home = tmp_path / "home"
    (home / ".tradecraft").mkdir(parents=True)
    listed = home / ".tradecraft" / "reader-list"
    listed.write_text("codex:gpt-6.2-sol:xhigh\nclaude:claude-opus-5-5:xhigh\n", encoding="utf-8")
    picked = driver("pick", "--home", home, cwd=tmp_path)
    assert picked.returncode == 0 and "reader 1: codex gpt-6.2-sol at xhigh, place 1" in picked.stdout
    listed.write_text("codex:gpt-6.2-sol:xhigh\nclaude:claude-opus-5-5\n", encoding="utf-8")
    broken = driver("pick", "--home", home, cwd=tmp_path)
    assert broken.returncode == 1 and "reader-list:2" in broken.stdout and "no reading would launch" in broken.stdout
    empty = driver("pick", "--home", tmp_path / "nowhere", cwd=tmp_path)
    assert empty.returncode == 0 and "the shipped list applies" in empty.stdout


def test_each_flag_the_fixture_writes_carries_the_kind_its_point_takes():
    sys.path.insert(0, str(DRIVER.parent))
    import reading_fixture
    kinds = [(flag["path"], flag["lines"], flag["kind"])
             for account in (reading_fixture.REREAD_FIRST, reading_fixture.SHARED_FIRST, reading_fixture.PAIR_SECOND)
             for flag in cold_reader.parse_account(account, "first")["flags"]]
    # A constant with no reason and a rounding with none both lack a reason; a section linking no decision in force
    # behind the code it covers is the in-force gap.
    assert kinds == [("shop/pricing.py", "6", "missing-reason"), ("shop/pricing.py", "11", "missing-reason"),
                     ("design/shop.md", "7", "in-force-missing"), ("shop/pricing.py", "6", "missing-reason")]


# The binding's edges: a set-aside open, a clean's staffing, and a first reading left with one account.

@pytest.mark.cold_reading
def test_an_open_set_aside_for_its_staffing_reserves_nothing_for_its_corrected_repost(change):
    read_pair(change, clean(), flag_line("a.py"))
    change.post(f"<!-- tradecraft:cold-reading:v1 head={change.head} status=open staffing_status=qualified -->\n"
                f"Reader 1: claude claude-opus-5-5 at xhigh\n\n{clean()}\n")
    opened(change, clean(), 1)
    opened(change, flag_line("a.py"), 2)
    fixture, _plan = plan(change)
    assert len(work._opened_readings(fixture, work._cold_readings(fixture))) == 2
    assert [claim["reason"] for claim in fixture.invalid_marker_claims if claim["name"] == "cold-reading"] == [
        "cold-reading staffing disagrees with its seat bundle"]


@pytest.mark.cold_reading
def test_a_clean_is_checked_against_the_reader_of_its_round_whose_staffing_it_names(change, monkeypatch, capsys):
    Launchers(change, monkeypatch)
    run_reading(change, capsys)
    readings = post_opens(change)
    assert change.decide().reason == "cold-reading-close"
    # Reader 1, on the builder's vendor, is degraded and reader 2 qualified; either reader's staffing names the round.
    for reading in readings:
        run = reading["run"]
        reason = (run.get("staffing_qualification") or {}).get("same_vendor_reason")
        change.post(f"<!-- tradecraft:cold-reading:v1 head={change.head} status=clean "
                    f"staffing_status={run['staffing_status']}" + (f" same_vendor_reason={reason}" if reason else "")
                    + " -->\nNothing stands.")
        assert change.decide().stage == "proof"


@pytest.mark.cold_reading
def test_a_first_reading_left_with_one_account_is_no_reading_and_the_first_reading_is_owed_again(
        change, monkeypatch, capsys):
    machine_list("claude:claude-opus-5-5:xhigh", "codex:gpt-6.2-sol:xhigh")
    Launchers(change, monkeypatch, endings={"gpt-6.2-sol": ["unavailable"] * 3, "claude-opus-5-5": ["success",
                                                                                                    "no-return"]})
    code, _report = run_reading(change, capsys)
    assert code == 1
    fixture = change.state()
    work.validate_marker_claims(fixture)
    assert work._cold_readings(fixture) == []
    decision = change.decide()
    assert (decision.reason, json.loads(decision.detail)["mode"]) == ("cold-reading-absent", "first")
