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

LIB = Path(__file__).resolve().parents[1]
STANDARD = LIB.parent / "skills" / "authoring" / "references" / "code-reasons.md"
FROZEN = LIB / "tests" / "fixtures" / "cold_reader_prompts_v1_v2.json"
# The seven meanings as the affirmed brief states them, so a line that drifts from them fails here.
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


def test_the_standard_the_reader_is_given_is_the_one_the_first_instalment_left():
    base = subprocess.run(["git", "-C", str(LIB.parent), "cat-file", "-e", "01011b2"], capture_output=True,
                          stdin=subprocess.DEVNULL)
    if base.returncode != 0:
        pytest.skip("this checkout does not hold the commit the standard is compared with")
    before = subprocess.run(["git", "-C", str(LIB.parent), "show", "01011b2:skills/authoring/references/code-reasons.md"],
                            capture_output=True, check=True, stdin=subprocess.DEVNULL).stdout
    assert STANDARD.read_bytes().replace(b"\r\n", b"\n") == before.replace(b"\r\n", b"\n")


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
