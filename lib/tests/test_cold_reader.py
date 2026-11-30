"""The cold reader's tree, prompt, account form and currency judgement.

Design: lib/DESIGN.md#the-cold-reader
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cold_reader  # noqa: E402
import dispatch_seat  # noqa: E402
import launch_settings  # noqa: E402
import recipient_tree  # noqa: E402
import test_work  # noqa: E402
import work  # noqa: E402

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_tree_carries_only_changed_files_pointed_sections_and_every_link_inside_them": 52,
    "test_tree_naming_the_branch_is_refused_before_launch": 34,
    "test_prompt_carries_the_standard_and_the_account_form": 50,
    "test_a_first_reading_is_told_to_flag_only_what_the_change_wrote": 50,
    "test_an_open_reading_counts_only_with_the_seat_return_unaltered": 50,
    "test_no_reading_owes_a_reader_of_the_whole_change": 17,
    "test_an_unposted_reading_is_the_holders_to_post": 62,
    "test_an_open_reading_with_a_routed_flag_resumes_the_builder": 63,
    "test_a_builder_commit_rereads_exactly_the_changed_file": 68,
    "test_a_catch_up_merge_owes_no_reread": 73,
    "test_clean_without_a_builder_turn_is_invalid_and_held": 64,
    "test_a_valid_clean_reading_reaches_readiness": 73,
    "test_an_acceptance_matching_no_flag_sets_the_open_reading_aside_naming_its_line": 63,
    "test_every_flag_accepted_closes_the_reading_with_no_builder_turn": 73,
    "test_a_can_tell_no_cannot_be_accepted": 74,
    "test_a_mixed_reading_routes_only_its_unaccepted_flags": 72,
    "test_the_release_report_lists_each_readings_flags_acceptances_and_run": 57,
    "test_a_reviewer_fix_after_readiness_is_read_again_before_proof": 79,
    "test_a_fix_made_only_in_the_pointed_document_checks_the_document_and_judges_the_flag": 127,
    "test_creating_an_absent_pointer_target_checks_the_new_document": 70,
    "test_cannot_tell_holds_a_clean_and_owes_a_whole_reread": 64,
    "test_a_why_check_saying_yes_after_a_decision_record_clears_cannot_tell": 138,
    "test_a_document_gap_on_an_unchanged_dependency_holds_clean_until_judged": 146,
    "test_a_narrow_reread_saying_yes_cannot_clear_cannot_tell": 110,
    "test_the_mechanical_lane_is_gated": 17,
    "test_an_adopter_with_no_configuration_for_it_is_gated": 17,
    "test_a_settled_artifact_lane_is_gated_and_resumes_its_builder": 71,
    "test_the_resumed_builder_prompt_carries_the_open_reading_whole": 58,
    "test_an_unsupported_reading_bundle_is_unverifiable_rather_than_fatal": 61,
    "test_an_unsupported_builder_bundle_is_unverifiable_rather_than_fatal": 63,
    "test_the_stage_launches_one_fresh_read_only_seat_for_a_first_reading_and_a_reread": 224,
    "test_the_stage_fails_a_malformed_return_and_names_what_is_missing": 218,
    "test_staffing_is_judged_against_the_builders_vendor": 107,
    "test_a_reading_whose_tree_metadata_is_lost_is_unverifiable_rather_than_absent": 61,
    "test_the_reading_tree_sits_alone_in_its_folder_outside_the_records_which_keep_its_files": 107,
    "test_a_reading_whose_record_cannot_be_written_leaves_no_tree_or_diff": 99,
    "test_a_reading_recorded_before_the_records_kept_it_still_counts": 73,
    "test_a_reading_recorded_before_the_records_kept_it_is_unverifiable_without_its_record": 61,
    "test_a_return_the_form_check_refuses_is_not_a_reading": 62,
    "test_an_undated_cold_reading_marker_is_set_aside": 63,
    "test_an_underscored_anchor_reaches_its_section_and_records": 14,
    "test_a_damaged_reading_stops_the_builder_prompt_rather_than_leaving_it_out": 55,
    "test_the_stage_reports_a_damaged_reading_instead_of_raising": 61,
    "test_a_clean_before_the_latest_reading_is_posted_is_set_aside": 63,
    "test_an_override_moves_the_reader_to_its_vendor_and_staffing_follows": 107,
    "test_an_override_naming_another_vendor_is_set_aside_and_the_reader_stays_on_claude": 107,
    "test_a_named_stage_the_gate_holds_refuses_without_effect": 72,
    "test_a_reading_of_another_pull_request_does_not_count": 69,
    "test_a_reading_recorded_without_lineage_counts_when_this_change_holds_its_head": 74,
    "test_an_unparseable_cold_reader_record_is_unverifiable_rather_than_absent": 61,
    "test_a_fallback_onto_the_builders_vendor_records_the_reason_an_open_checks": 153,
    "test_the_builders_vendor_comes_from_its_session_marker_when_no_bundle_proves_it": 9,
    "test_a_reader_whose_builder_nothing_proves_is_refused_before_any_tree": 25,
    "test_a_push_after_an_accepted_close_goes_straight_to_its_reread": 69,
    "test_an_open_must_carry_its_readings_head": 69,
    "test_a_builder_turn_that_returned_nothing_is_not_the_readings_review": 63,
    "test_a_reader_that_cannot_sign_in_is_replaced_and_both_readings_reach_the_gate_as_readings_opens_validate": 193,
    "test_an_unreadable_builder_prompt_holds_the_gate_naming_its_bundle": 63,
    "test_a_run_the_gate_did_not_order_is_refused": 62,
    "test_a_bad_timeout_is_refused_before_any_tree_is_built": 9,
    "test_a_reading_flagging_a_path_it_never_held_is_refused_and_run_again": 116,
    "test_a_flag_answered_without_touching_its_file_is_judged_by_its_number_until_clear": 128,
    "test_a_reading_that_cant_be_judged_sets_aside_a_later_clean": 57,
    "test_the_reader_is_told_a_location_may_list_several_lines": 50,
    "test_a_reading_whose_flag_lists_lines_counts_and_posts_whole": 71,
    "test_a_reading_with_a_list_flag_and_an_indented_sub_point_is_not_a_reading": 62,
    "test_the_release_report_shows_a_list_flag_as_the_reader_wrote_it": 110,
    "test_a_whole_list_acceptance_closes_the_reading_and_the_report_shows_it": 75,
    "test_an_acceptance_naming_part_of_a_list_sets_the_open_reading_aside_naming_its_line": 63,
    "test_an_open_quoting_a_refused_return_is_set_aside_saying_so": 63,
    "test_an_open_quoting_a_refused_return_of_another_change_still_differs": 62,
    "test_a_refused_return_without_lineage_is_named_only_when_this_change_holds_its_head": 66,
    "test_an_open_matching_no_return_differs_even_beside_a_refused_one": 108,
    "test_a_newest_return_once_refused_only_for_a_list_is_owed_its_post": 62,
    "test_an_overtaken_once_refused_reading_is_listed_unposted_and_owes_nothing": 121,
    "test_978_a_cold_reader_started_by_the_entrance_gets_the_whole_limit": 109,
    "test_1011_a_builders_reading_records_its_builder_and_posts_from_its_frame": 123,
    "test_1011_a_builders_whole_reading_leaves_its_launch_comparison_clean": 125,
    "test_1011_a_builders_reading_whose_report_never_lands_exits_nonzero": 123,
}


BRANCH = "feature/fixture-branch"
# Assembled at run time, so a search of the library for issue references or dates finds only real ones.
ISSUE = "#" + str(12)
WORK = "example/product" + ISSUE
DAY = "-".join(("2026", "11", "04"))


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                          stdin=subprocess.DEVNULL,
                          text=True).stdout.strip()


def commit(root, files, message):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    git(root, "add", "--all")
    git(root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-q", "-m", message)
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "core.autocrlf", "false")
    base = commit(root, {
        "design/x.md": "# Design\n\n## S\n\nIn force: [D1](../decisions/D1.md). See [g](../notes/guide.md).\n\n"
                       "## Other\n\n[D2](../decisions/D2.md) and [w](../other/w.md).\n",
        "design/y.md": "# Y\n", "notes/z.md": "# Z\n", "notes/guide.md": "# Guide\n",
        "decisions/D1.md": "# D1\n", "decisions/D2.md": "# D2\n", "other/w.md": "# W\n",
    }, "base")
    head = commit(root, {
        "a.py": "# Design: design/x.md#s\n# See design/y.md for more.\nPATH = \"notes/z.md\"\n",
        "b.py": "# Design: design/missing.md#s\n",
        "decisions/D3.md": "# D3\n\nDecided in " + ISSUE + ".\n",
    }, "change")
    # The entrance's records sit apart from the readings' folder, as they must for a reading to build.
    return SimpleNamespace(root=root, base=base, head=head, tmp=tmp_path, readings=tmp_path / "readings",
                           home=tmp_path / "entrance")


def build(repository, covered=None, name="reading", branch=BRANCH):
    return cold_reader.build_tree(
        source=repository.root, output=repository.readings / name, work=WORK,
        producer_version="0.206.0", base_tip=repository.base, head=repository.head,
        covered=covered, branch=branch, numbers=[12, 7], records_home=repository.home)


def test_tree_carries_only_changed_files_pointed_sections_and_every_link_inside_them(repository):
    metadata = cold_reader.load_metadata(build(repository))
    assert sorted(metadata["files"]) == ["a.py", "b.py", "decisions/D1.md", "decisions/D3.md",
                                        "design/x.md", "notes/guide.md"]
    tree = repository.readings / "reading"
    for absent in ("design/y.md", "notes/z.md", "decisions/D2.md", "other/w.md"):
        assert not (tree / absent).exists()
    assert metadata["coverage"]["b.py"]["dependencies"][0]["blob"] == "absent"
    assert metadata["whole"] is True
    assert metadata["residue"] == {"decisions/D3.md": {ISSUE: 1}}
    assert git(tree, "rev-list", "--count", "HEAD") == "1"
    assert git(tree, "remote") == ""


def test_tree_naming_the_branch_is_refused_before_launch(repository):
    commit(repository.root, {"c.py": "# from " + BRANCH + "\n"}, "leak")
    repository.head = git(repository.root, "rev-parse", "HEAD")
    with pytest.raises(cold_reader.ColdReaderError, match="names the change's branch"):
        build(repository)


def test_prompt_carries_the_standard_and_the_account_form(repository):
    metadata = cold_reader.load_metadata(build(repository))
    prompt = cold_reader.compose_prompt(metadata, "STANDARD TEXT", "diff body").decode("utf-8")
    for heading in cold_reader.HEADINGS:
        assert heading in prompt
    for kind in cold_reader.FLAG_KINDS:
        assert kind in prompt
    assert "Can tell: yes" in prompt and "STANDARD TEXT" in prompt and "At most 5" in prompt


def test_a_first_reading_is_told_to_flag_only_what_the_change_wrote(repository):
    metadata = cold_reader.load_metadata(build(repository))
    prompt = cold_reader.compose_prompt(metadata, "S", "d").decode("utf-8")
    assert metadata["mode"] == "first" and metadata["schema_version"] == 3
    for sentence in ("Flag only what this change wrote: a line the diff adds or changes",
                     "the line just before or just after the removal",
                     "Older lines of a file the change only edits are not flagged",
                     "An `in-force-missing` or `dead-end-pointer` flag may also name a document a covered file "
                     "points to"):
        assert sentence in prompt
    assert "A flag may name a carried file the change didn't alter" not in prompt


ACCOUNT = """## Sections
a.py:1-3 {dash} opens with its pointer; reason found in design/x.md.

## Flags
a.py:2 {dash} what-comment {dash} the second line restates the code

## Why this change was made
Can tell: {tell}
decisions/D3.md says why.

## Worth a look
a.py:1 {dash} a pointer done right.
"""


def test_account_form_is_checked_and_parsed():
    assert cold_reader.form_errors(ACCOUNT.format(dash=cold_reader.EM_DASH, tell="yes")) == []
    parsed = cold_reader.parse_account(ACCOUNT.format(dash=cold_reader.EM_DASH, tell="no"))
    assert parsed["can_tell"] is False and parsed["flags"][0]["kind"] == "what-comment"
    missing = ACCOUNT.format(dash=cold_reader.EM_DASH, tell="yes").replace("## Flags", "## Flagz")
    assert "missing heading ## Flags" in cold_reader.form_errors(missing)
    no_line = ACCOUNT.format(dash=cold_reader.EM_DASH, tell="maybe")
    assert any("Can tell" in error for error in cold_reader.form_errors(no_line))


def test_cold_reader_role_defaults_to_the_cold_classification():
    args = SimpleNamespace(role=None, stage="cold-reader", classification="cold")
    assert dispatch_seat.selected_role(args) == "cold_reader"
    assert "cold_reader" in launch_settings.ROLES
    assert work.MODEL_OVERRIDE_ROLES["cold-reader"] == "cold_reader"
    assert dispatch_seat.CLAUDE_EFFORTS["cold"] == "xhigh"


def test_cold_reader_seat_reads_without_a_shell_or_web_tool():
    boundary = dispatch_seat.permission_boundary("claude", "read", Path("root"))
    assert "tools=Read,Glob,Grep;" in boundary
    assert "Codex sandbox=read-only" in dispatch_seat.permission_boundary("codex", "read", Path("root"))


def test_cold_reading_marker_contract_and_stage_are_declared():
    assert "cold-reader" in work.COMMANDS
    assert work.MARKER_CONTRACTS["cold-reading"]["required"] == {"head", "status", "staffing_status"}
    assert work.STAGE_SAFETY["cold-reader"][0][0] == work.COLD_READER_VERSION


def bundle(store, name, account, tree_root, completed=DAY + "T10:00:00Z"):
    store.mkdir(parents=True, exist_ok=True)
    (store / f"{name}.source.bin").write_text(account, encoding="utf-8")
    (store / f"{name}.request.json").write_text(json.dumps({
        "schema_version": work.records.SCHEMA_VERSION, "work": WORK,
        "stage": "cold-reader", "root": str(tree_root)}), encoding="utf-8")
    (store / f"{name}.run.json").write_text(json.dumps({
        "schema_version": work.records.SCHEMA_VERSION, "outcome": "success",
        "completed_at": completed, "staffing_status": "degraded",
        "staffing_qualification": {"same_vendor_reason": "owner-selected-claude-implementer"},
        "result": {"source_output": f"{name}.source.bin"}}), encoding="utf-8")


@pytest.mark.cold_reading
def test_an_open_reading_counts_only_with_the_seat_return_unaltered(repository):
    metadata = build(repository)
    store = repository.home / "records"
    account = ACCOUNT.format(dash=cold_reader.EM_DASH, tell="yes")
    bundle(store, "r1", account, repository.readings / "reading")
    marker = ("<!-- tradecraft:cold-reading:v1 head=" + repository.head + " status=open "
              "staffing_status=degraded same_vendor_reason=owner-selected-claude-implementer -->\n\n")
    review = "\n\n### Holder's review against the brief\n\nNone.\n"
    producer = "holder-bot"
    config = work.WorkConfig(marker_producers=frozenset({producer}))

    def state(body):
        fixture = work.WorkState("example/product", 12, {"number": 12, "state": "open", "body": ""},
                                 issue_comments=[{"id": 5, "body": body, "user": {"login": producer},
                                                  "created_at": DAY + "T11:00:00Z"}],
                                 config=config, record_root=store)
        work.validate_marker_claims(fixture)
        return fixture

    assert metadata.exists()
    kept = state(marker + account + review)
    assert [m.name for m in kept.markers if m.name == "cold-reading"] == ["cold-reading"]
    edited = state(marker + account.replace("restates the code", "restates code") + review)
    assert not [m for m in edited.markers if m.name == "cold-reading"]
    assert any(claim["name"] == "cold-reading" for claim in edited.invalid_marker_claims)


CLEAN = ACCOUNT.replace("a.py:2 {dash} what-comment {dash} the second line restates the code", "none")
# The brief posts at the clock's start, so every comment and turn the harness adds orders after it.
CLOCK_START = datetime(*map(int, DAY.split("-")), 10, tzinfo=timezone.utc)


def flagged(path, tell="yes"):
    return ACCOUNT.replace("a.py:2", path + ":1").format(dash=cold_reader.EM_DASH, tell=tell)


def clean(tell="yes"):
    return CLEAN.format(dash=cold_reader.EM_DASH, tell=tell)


class Change:
    """One implementing pull request whose reading the gate judges."""

    def __init__(self, tmp_path, monkeypatch, brief=test_work.MECHANICAL, config=test_work.CONFIG):
        self.tmp, self.config, self.brief = tmp_path, config, brief
        self.root = tmp_path / "source"
        self.root.mkdir()
        self.store = tmp_path / "entrance" / "store"
        self.home, self.trees = self.store.parent, tmp_path / "readings"
        # The stage builds its reading in the system's temporary folder; here, one the test owns.
        (tmp_path / "temp").mkdir()
        monkeypatch.setattr(work.tempfile, "tempdir", str(tmp_path / "temp"))
        self.clock = CLOCK_START
        self.comments = []
        self.readings = 0
        self.reviewer_ran, self.review_comments, self.behind = True, [], False
        # The ledger comparison has its own suite; here it would read an unrelated store.
        monkeypatch.setattr(work, "_governing_terms_decision", lambda _state: None)
        monkeypatch.setattr(work, "_cold_reading_source", lambda _state: self.store)
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "core.autocrlf", "false")
        self.base = commit(self.root, {
            "design/x.md": "# Design\n\n## S\n\nIn force: [D1](../decisions/D1.md).\n",
            "decisions/D1.md": "# D1\n",
        }, "base")
        git(self.root, "checkout", "-q", "-b", "feature")
        self.head = commit(self.root, {"a.py": "# Design: design/x.md#s\nA = 1\n",
                                       "b.py": "# Design: design/missing.md#s\nB = 1\n"}, "change")
        self.builder_turn("the first build")

    def tick(self):
        self.clock += timedelta(minutes=1)
        return self.clock.isoformat()

    def commit(self, files):
        self.head = commit(self.root, files, "repair")
        return self.head

    def merge_base_change(self, files):
        git(self.root, "checkout", "-q", "main")
        self.base = commit(self.root, files, "base moves")
        git(self.root, "checkout", "-q", "feature")
        git(self.root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
            "merge", "-q", "--no-edit", "main")
        self.head = git(self.root, "rev-parse", "HEAD")

    def builder_turn(self, prompt):
        turns = len(list(self.store.glob("build-*.run.json"))) if self.store.exists() else 0
        name = f"build-{turns}"
        self.store.mkdir(parents=True, exist_ok=True)
        launched = self.tick()
        (self.store / f"{name}.dispatch.bin").write_text(prompt, encoding="utf-8")
        (self.store / f"{name}.request.json").write_text(json.dumps({
            "schema_version": work.records.SCHEMA_VERSION, "work": WORK, "stage": "build",
            "launched_at": launched}), encoding="utf-8")
        (self.store / f"{name}.source.bin").write_text("The builder's review.", encoding="utf-8")
        (self.store / f"{name}.run.json").write_text(json.dumps({
            "schema_version": work.records.SCHEMA_VERSION, "outcome": "success",
            "completed_at": self.tick(), "result": {"source_output": f"{name}.source.bin"}}), encoding="utf-8")
        return name

    def order(self):
        """What the gate orders at the head, or a first reading where it orders none."""
        fixture = self.state()
        work.validate_marker_claims(fixture)
        return work._cold_reading_plan(fixture, self.head)["assessment"]["order"] or {
            "mode": "first", "covered": sorted(cold_reader.current(self.root, self.base, self.head)["change_set"])}

    def read(self, account, covered=None, order=None):
        """A reading of what the gate orders, or of `order`, or a first reading of `covered`."""
        self.readings += 1
        name = f"reading-{self.readings}"
        if order is None and covered is None:
            order = self.order()
        cold_reader.build_tree(source=self.root, output=self.trees / name, work=WORK,
                               producer_version="0.206.0", base_tip=self.base, head=self.head,
                               covered=covered, branch=BRANCH, numbers=[12], records_home=self.home, order=order)
        bundle(self.store, name, account, self.trees / name, completed=self.tick())
        return account

    def record(self, number=None):
        name = f"reading-{number or self.readings}"
        return cold_reader.load_metadata(cold_reader.reading_record(self.trees / name, self.home))

    def post(self, body):
        self.comments.append({"id": len(self.comments) + 100, "body": body,
                              "user": {"login": test_work.PRODUCER}, "created_at": self.tick()})
        return body

    def post_open(self, account, review="No misreading."):
        return self.post(f"<!-- tradecraft:cold-reading:v1 head={self.head} status=open "
                         "staffing_status=degraded same_vendor_reason=owner-selected-claude-implementer -->\n\n"
                         + account + "\n\n### Holder's review against the brief\n\n" + review + "\n")

    def review(self, opened):
        return self.builder_turn("--- cold reading begin ---\n" + opened + "\n--- cold reading end ---")

    def post_use(self, changed="false"):
        return self.post(f"<!-- tradecraft:use:v1 head={self.head} status=pass changed={changed} "
                         "staffing_status=qualified -->\nThe use session's note.")

    def post_clean(self):
        return self.post(f"<!-- tradecraft:cold-reading:v1 head={self.head} status=clean "
                         "staffing_status=degraded same_vendor_reason=owner-selected-claude-implementer -->\n"
                         "The builder found no misreading.")

    def reviewed(self, account, covered=None, order=None):
        """A reading, its posted account and the builder's review of it."""
        self.read(account, covered, order)
        self.review(self.post_open(account))

    def state(self, draft=False):
        # The reading runs after the ready step and the reviewers, so the gate's own tests read a ready pull
        # request its reviewer has read; the order's tests say otherwise where they need to.
        fixture = test_work.state(self.brief, pr=True, draft=draft, config=self.config)
        if self.reviewer_ran:
            fixture.pr_comments = [{"body": "review summary", "user": {"login": test_work.REVIEWER}}]
        fixture.review_comments = [dict(comment) for comment in self.review_comments]
        if self.behind:
            fixture.synchronization.update(behind=True, strict=True)
        fixture.issue_comments[0]["created_at"] = CLOCK_START.isoformat()
        fixture.issue_comments.extend(self.comments)
        fixture.issue_comments.append({"body": f"<!-- tradecraft:floor:v1 head={self.head} status=pass -->",
                                       "user": {"login": test_work.PRODUCER}})
        fixture.pr["head"].update(sha=self.head, ref=BRANCH)
        fixture.pr["base"]["sha"] = self.base
        fixture.holder_root = self.root
        return fixture

    def decide(self, draft=False):
        fixture = self.state(draft)
        decision = work.decide(fixture, test_work.RULES)
        invalid = [claim for claim in fixture.invalid_marker_claims if claim["name"] == "cold-reading"]
        return SimpleNamespace(stage=decision.stage, reason=decision.reason, detail=decision.detail,
                               continuity=decision.continuity, invalid=invalid)


def covered(decision):
    return json.loads(decision.detail)["covered"]


def mode(decision):
    return json.loads(decision.detail)["mode"]


def recheck(verdicts=(), flags="none", tell=None):
    """A reread's account: a verdict on each earlier flag, then new flags, then the why answer it owes."""
    dash = cold_reader.EM_DASH
    earlier = "\n".join(f"{flag} {dash} {verdict} {dash} as the code now stands" for flag, verdict in verdicts)
    text = f"## Earlier flags\n{earlier or 'none'}\n\n## Flags\n{flags}\n"
    if tell is not None:
        text += f"\n## Why this change was made\nCan tell: {tell}\nThe decision record says why.\n"
    return text


def settled(change):
    # The "would" fixture carries a brief, a draft, its cold verdict, a settlement and holder readings.
    fixture = test_work._source_fixture("would")
    change.brief = fixture.issue_comments[0]["body"]
    change.comments = [dict(comment, created_at=change.tick()) for comment in fixture.issue_comments[1:]]


@pytest.fixture
def change(tmp_path, monkeypatch):
    return Change(tmp_path, monkeypatch)


@pytest.mark.cold_reading
def test_no_reading_owes_a_reader_of_the_whole_change(change):
    decision = change.decide()
    assert (decision.stage, decision.reason, decision.continuity) == ("cold-reader", "cold-reading-absent", "fresh")
    assert covered(decision) == ["a.py", "b.py"]


@pytest.mark.cold_reading
def test_an_unposted_reading_is_the_holders_to_post(change):
    change.read(clean())
    assert change.decide().reason == "cold-reading-post-owed"


@pytest.mark.cold_reading
def test_an_open_reading_with_a_routed_flag_resumes_the_builder(change):
    change.read(flagged("a.py"))
    change.post_open(flagged("a.py"))
    decision = change.decide()
    assert (decision.stage, decision.continuity, decision.reason) == ("build", "resume", "cold-reading-review-owed")


@pytest.mark.cold_reading
def test_a_builder_commit_rereads_exactly_the_changed_file(change):
    change.reviewed(clean())
    change.commit({"a.py": "# Design: design/x.md#s\nA = 2\n"})
    decision = change.decide()
    assert (decision.stage, decision.reason, covered(decision)) == ("cold-reader", "cold-reading-stale", ["a.py"])


@pytest.mark.cold_reading
def test_a_catch_up_merge_owes_no_reread(change):
    change.reviewed(clean())
    change.merge_base_change({"elsewhere.md": "# Elsewhere\n"})
    assert change.decide().reason == "cold-reading-close"


@pytest.mark.cold_reading
def test_clean_without_a_builder_turn_is_invalid_and_held(change):
    change.read(flagged("a.py"))
    change.post_open(flagged("a.py"))
    change.post_clean()
    decision = change.decide()
    assert decision.reason == "cold-reading-review-owed" and len(decision.invalid) == 1


@pytest.mark.cold_reading
def test_a_valid_clean_reading_reaches_readiness(change):
    change.reviewed(clean())
    assert change.decide().reason == "cold-reading-close"
    change.post_clean()
    decision = change.decide()
    assert (decision.stage, decision.invalid) == ("proof", [])


def accept(location, reason="the reason is one line away", kind="what-comment"):
    return f"Accepted: {location} {cold_reader.EM_DASH} {kind} {cold_reader.EM_DASH} {reason}"


def two_flags(tell="yes"):
    second = "b.py:1 {dash} missing-reason {dash} why the pointer names a missing document"
    return ACCOUNT.replace("a.py:2 {dash} what-comment {dash} the second line restates the code",
                           "a.py:1 {dash} what-comment {dash} the second line restates the code\n" + second
                           ).format(dash=cold_reader.EM_DASH, tell=tell)


def test_an_acceptance_line_names_one_flag_by_location_kind_and_if_needed_text():
    dash = cold_reader.EM_DASH
    flags = cold_reader.parse_account(two_flags())["flags"]
    review = ("\n## Holder" + chr(0x2019) + "s review against the brief\n\n- "
              + accept("b.py:1", "fine here", "missing-reason"))
    assert cold_reader.acceptances("Accepted: a.py " + dash + " what-comment " + dash + " above the heading"
                                   + review, flags) == ({1: "fine here"}, [])
    assert cold_reader.acceptances(review.replace("b.py:1", "b.py"), flags)[0] == {1: "fine here"}
    ranged = [dict(flags[1], lines="1-3")]
    for spelled in ("b.py:1-3", "b.py:1" + cold_reader.EN_DASH + "3"):
        assert cold_reader.acceptances(review.replace("b.py:1", spelled), ranged) == ({0: "fine here"}, [])
    twins = [dict(flags[0], text="one - with a dash"), dict(flags[0], text="two")]
    told = cold_reader.acceptances(
        review.replace(accept("b.py:1", "fine here", "missing-reason"),
                       accept("a.py:1", "one - with a dash " + dash + " it reads")), twins)
    assert told == ({0: "it reads"}, [])
    assert "more than one flag" in cold_reader.acceptances(
        review.replace(accept("b.py:1", "fine here", "missing-reason"), accept("a.py:1")), twins)[1][0]
    assert "malformed acceptance line" in cold_reader.acceptances(review + "\nAccepted: a.py:1", flags)[1][0]


@pytest.mark.cold_reading
def test_an_acceptance_matching_no_flag_sets_the_open_reading_aside_naming_its_line(change):
    change.read(flagged("a.py"))
    change.post_open(flagged("a.py"), accept("b.py:1"))
    decision = change.decide()
    assert decision.reason == "cold-reading-post-owed"
    assert [claim["reason"] for claim in decision.invalid] == [
        "cold-reading acceptance matches no flag in the account: " + accept("b.py:1")]


@pytest.mark.cold_reading
def test_every_flag_accepted_closes_the_reading_with_no_builder_turn(change):
    change.read(flagged("a.py"))
    change.post_open(flagged("a.py"), accept("a.py:1"))
    assert change.decide().reason == "cold-reading-close"
    change.post_clean()
    decision = change.decide()
    assert (decision.stage, decision.invalid) == ("proof", [])


@pytest.mark.cold_reading
def test_a_can_tell_no_cannot_be_accepted(change):
    change.read(flagged("a.py", tell="no"))
    opened = change.post_open(flagged("a.py", tell="no"), accept("a.py:1"))
    change.post_clean()
    decision = change.decide()
    assert decision.reason == "cold-reading-review-owed" and len(decision.invalid) == 1
    change.review(opened)
    decision = change.decide()
    assert (decision.reason, covered(decision)) == ("cold-reading-why-owed", ["a.py", "b.py"])


@pytest.mark.cold_reading
def test_a_mixed_reading_routes_only_its_unaccepted_flags(change):
    change.read(two_flags())
    opened = change.post_open(two_flags(), accept("b.py:1", "the document is planned", "missing-reason"))
    assert change.decide().reason == "cold-reading-review-owed"
    change.review(opened)
    decision = change.decide()
    # The routed flag is judged by its number, so a fix-check with no commit since covers no path.
    assert (decision.reason, covered(decision), mode(decision)) == ("cold-reading-flag-reread", [], "fix-check")


@pytest.mark.cold_reading
def test_the_release_report_lists_each_readings_flags_acceptances_and_run(change, monkeypatch):
    change.read(two_flags())
    run = change.store / "reading-1.run.json"
    run.write_text(json.dumps({**json.loads(run.read_text("utf-8")), "attempts": [
        {"vendor": "claude", "model": "claude-opus-5-5", "effort": "xhigh", "outcome": "success",
         "elapsed_seconds": 331.2}]}), encoding="utf-8")
    change.post_open(two_flags(), accept("b.py:1", "the document is planned", "missing-reason"))
    fixture = change.state()
    work.validate_marker_claims(fixture)
    measures = work._cold_reading_measures(fixture)
    dash = cold_reader.EM_DASH
    assert measures["status"] == "read" and len(measures["readings"]) == 1
    row = measures["readings"][0]
    assert (row["head"], row["whole"], row["posted"], row["can_tell"]) == (change.head, True, True, True)
    # Whose the acceptances are follows the route: the builder writes them on its own.
    assert row["accepted_by"] == "holder"
    monkeypatch.setattr(work, "_route", lambda _state: {"name": "builder"})
    assert work._cold_reading_measures(fixture)["readings"][0]["accepted_by"] == "builder"
    assert row["accepted"] == [{"flag": f"b.py:1 {dash} missing-reason {dash} why the pointer names a "
                                        "missing document", "reason": "the document is planned"}]
    assert row["routed"] == [f"a.py:1 {dash} what-comment {dash} the second line restates the code"]
    assert (row["model"], row["effort"], row["duration_seconds"]) == ("claude-opus-5-5", "xhigh", 331.2)


@pytest.mark.cold_reading
def test_a_reviewer_fix_after_readiness_is_read_again_before_proof(change):
    change.reviewed(clean())
    change.post_clean()
    assert change.decide(draft=False).stage != "cold-reader"
    change.commit({"b.py": "# Design: design/missing.md#s\nB = 2\n"})
    decision = change.decide(draft=False)
    assert (decision.stage, covered(decision)) == ("cold-reader", ["b.py"])


@pytest.mark.cold_reading
def test_a_fix_made_only_in_the_pointed_document_checks_the_document_and_judges_the_flag(change):
    change.reviewed(flagged("a.py"))
    assert change.decide().reason == "cold-reading-flag-reread"
    change.commit({"design/x.md": "# Design\n\n## S\n\nWhy A. In force: [D1](../decisions/D1.md).\n"})
    decision = change.decide()
    assert (decision.stage, covered(decision), mode(decision)) == ("cold-reader", ["design/x.md"], "fix-check")
    change.read(recheck([("F1", "answered")]))
    assert [flag["path"] for flag in change.record()["earlier_flags"]] == ["a.py"]
    assert change.record()["lines"]["design/x.md"]["judged"] == [[5, 5]]


@pytest.mark.cold_reading
def test_creating_an_absent_pointer_target_checks_the_new_document(change):
    change.reviewed(clean())
    change.commit({"design/missing.md": "# Missing\n\n## S\n\nNow here.\n"})
    decision = change.decide()
    assert (decision.stage, covered(decision)) == ("cold-reader", ["design/missing.md"])


@pytest.mark.cold_reading
def test_cannot_tell_holds_a_clean_and_owes_a_whole_reread(change):
    change.reviewed(clean(tell="no"))
    change.post_clean()
    decision = change.decide()
    assert (decision.reason, covered(decision)) == ("cold-reading-why-owed", ["a.py", "b.py"])
    assert len(decision.invalid) == 1


@pytest.mark.cold_reading
def test_a_why_check_saying_yes_after_a_decision_record_clears_cannot_tell(change):
    change.reviewed(clean(tell="no"))
    change.commit({"decisions/D2.md": "# D2\n\nWhy A and B exist.\n"})
    assert mode(change.decide()) == "why-check"
    change.reviewed(recheck(tell="yes"))
    change.post_clean()
    assert change.decide().stage == "proof"


@pytest.mark.cold_reading
def test_a_document_gap_on_an_unchanged_dependency_holds_clean_until_judged(change):
    gap = flagged("design/x.md").replace("what-comment", "in-force-missing")
    change.reviewed(gap)
    change.post_clean()
    decision = change.decide()
    assert (decision.reason, covered(decision)) == ("cold-reading-flag-reread", [])
    assert len(decision.invalid) == 1
    change.commit({"design/x.md": "# Design\n\n## S\n\nWhy A. In force: [D1](../decisions/D1.md).\n"})
    decision = change.decide()
    assert decision.stage == "cold-reader" and covered(decision) == ["design/x.md"]
    change.reviewed(recheck([("F1", "answered")]))
    assert change.decide().reason == "cold-reading-close"


@pytest.mark.cold_reading
def test_a_narrow_reread_saying_yes_cannot_clear_cannot_tell(change):
    change.reviewed(clean(tell="no"))
    change.commit({"a.py": "# Design: design/x.md#s\nA = 2\n"})
    change.reviewed(recheck(tell="yes"),
                    order={"mode": "why-check", "covered": ["a.py"], "judged": {"a.py": [[2, 2]]}})
    change.post_clean()
    decision = change.decide()
    assert (decision.reason, covered(decision)) == ("cold-reading-why-owed", ["a.py", "b.py"])
    assert len(decision.invalid) == 1


@pytest.mark.cold_reading
def test_the_mechanical_lane_is_gated(change):
    assert change.decide().stage == "cold-reader"


@pytest.mark.cold_reading
def test_an_adopter_with_no_configuration_for_it_is_gated(tmp_path, monkeypatch):
    unconfigured = work.WorkConfig(marker_producers=frozenset({test_work.PRODUCER}))
    assert Change(tmp_path, monkeypatch, config=unconfigured).decide().stage == "cold-reader"


@pytest.mark.cold_reading
def test_a_settled_artifact_lane_is_gated_and_resumes_its_builder(tmp_path, monkeypatch):
    change = Change(tmp_path, monkeypatch, brief=test_work.AFFIRMED)
    settled(change)
    # The settled lane owes use, which reports on the first complete build before the reading is owed.
    assert (change.decide().stage, change.decide().reason) == ("use", "pull-request-use-absent")
    change.post_use()
    assert change.decide().stage == "cold-reader"
    change.read(flagged("a.py"))
    change.post_open(flagged("a.py"))
    decision = change.decide()
    assert (decision.stage, decision.continuity, decision.reason) == ("build", "resume", "cold-reading-review-owed")


@pytest.mark.cold_reading
@pytest.mark.parametrize("lane", ["mechanical", "settled"])
def test_the_resumed_builder_prompt_carries_the_open_reading_whole(tmp_path, monkeypatch, lane):
    change = Change(tmp_path, monkeypatch)
    if lane == "settled":
        settled(change)
    change.read(flagged("a.py"))
    opened = change.post_open(flagged("a.py"))
    fixture = change.state()
    work.validate_marker_claims(fixture)
    prompt = work._stage_prompt(fixture, work.Decision("build", True, "resume", "cold-reading-review-owed"),
                                branch=BRANCH).decode("utf-8")
    assert opened in prompt
    for sentence in ("Review the account for the reasons you decided while building",
                     "preferring the code", "write the decision record the change then owes",
                     "Never edit or restate the account", "Return your review of it"):
        assert sentence in prompt
    change.review(opened)
    fixture = change.state()
    work.validate_marker_claims(fixture)
    assert work._owed_cold_reading(fixture) is None


@pytest.mark.cold_reading
def test_an_unsupported_reading_bundle_is_unverifiable_rather_than_fatal(change):
    change.read(clean())
    run = change.store / "reading-1.run.json"
    run.write_text(json.dumps({**json.loads(run.read_text("utf-8")), "schema_version": -1}), encoding="utf-8")
    change.post_open(clean())
    decision = change.decide()
    assert decision.reason == "cold-reading-unverifiable" and "reading-1.run.json" in decision.detail
    assert any("unverifiable" in claim["reason"] for claim in decision.invalid)


@pytest.mark.cold_reading
def test_an_unsupported_builder_bundle_is_unverifiable_rather_than_fatal(change):
    change.read(clean())
    change.post_open(clean())
    broken = change.store / (change.builder_turn("an unrelated turn") + ".request.json")
    broken.write_text(json.dumps({**json.loads(broken.read_text("utf-8")), "schema_version": -1}),
                      encoding="utf-8")
    decision = change.decide()
    assert decision.reason == "cold-reading-unverifiable" and broken.stem.split(".")[0] in decision.detail


def seat_outputs(change, monkeypatch, name="seat-reading"):
    """A new output for each launch, as the store gives one, kept in launch order."""
    import threading
    made, lock = [], threading.Lock()

    def resolved(output, *_args):
        # The seat launcher resolves the output it was given, which is kept as given.
        if output is not None:
            return Path(output).absolute()
        # Seats launch on their own threads, so each takes its number under the lock.
        with lock:
            path = change.store / f"{name}-{len(made) + 1}" / "result.md"
            made.append(path)
        return path
    monkeypatch.setattr(work.records, "resolved_output", resolved)
    return made


def reader_list(*entries):
    """The machine's reader list, set as the owner sets it."""
    path = Path.home() / ".tradecraft" / "reader-list"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(entry + "\n" for entry in entries), encoding="utf-8")
    return path


def run_stage(change, monkeypatch, capsys, returned, builder="claude"):
    captured = {"commands": []}

    def invoke(command, _deadline):
        captured["commands"].append(command)
        output = Path(option(command, "--output"))
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(returned, encoding="utf-8")
        return 0

    monkeypatch.setattr(work, "_invoke_recipient", invoke)
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, _explicit=None: [f"--{vendor}", "fixture-cli"])
    monkeypatch.setattr(dispatch_seat, "is_windows", lambda: False)
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: (builder, "fixture build bundle"))
    seat_outputs(change, monkeypatch, "seat-" + str(change.readings))
    fixture = change.state()
    work.validate_marker_claims(fixture)
    decision = work.Decision("cold-reader", True, work._named_continuity(
        fixture, "cold-reader", work.decide(fixture, test_work.RULES)), "holder-named-stage")
    capsys.readouterr()
    code = work._execute_cold_reader(fixture, decision, dispatch_path=None, tree_metadata=None,
                                     timeout_seconds=600, claude_path=None, codex_path=None)
    report = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")][-1]
    # The commands in seat order, since the seats launch together and either may start first.
    commands = sorted(captured["commands"], key=lambda command: json.loads(
        option(command, "--settings-source").removeprefix("cold reader "))["place"] or 0)
    return code, commands[0] if commands else None, decision, report


def option(command, name):
    return command[command.index(name) + 1]


@pytest.mark.cold_reading
def test_the_stage_launches_one_fresh_read_only_seat_for_a_first_reading_and_a_reread(change, monkeypatch, capsys):
    code, command, decision, report = run_stage(change, monkeypatch, capsys, clean())
    assert code == 0 and decision.continuity == "fresh" and report["whole"] is True
    assert (option(command, "--stage"), option(command, "--classification"), option(command, "--requires")) == (
        "cold-reader", "cold", "read")
    assert command[1].endswith("dispatch_seat.py") and option(command, "--role") == "cold_reader"
    assert not any("resume" in part or part == "--session" for part in command)
    change.reviewed(clean())
    change.commit({"a.py": "# Design: design/x.md#s\nA = 2\n"})
    code, command, decision, report = run_stage(change, monkeypatch, capsys, recheck())
    assert decision.continuity == "fresh" and report["covered"] == ["a.py"] and report["whole"] is False
    assert (report["mode"], report["form"]) == ("fix-check", "pass")
    assert option(command, "--stage") == "cold-reader"


@pytest.mark.cold_reading
def test_the_stage_fails_a_malformed_return_and_names_what_is_missing(change, monkeypatch, capsys):
    malformed = clean().replace("## Why this change was made\nCan tell: yes\n", "")
    code, _command, _decision, report = run_stage(change, monkeypatch, capsys, malformed)
    assert code == 1 and report["form"] == "fail"
    assert "missing heading ## Why this change was made" in report["form_errors"]


@pytest.mark.cold_reading
@pytest.mark.parametrize(("builder", "reason"), [("claude", "owner-selected-claude-implementer"),
                                                ("codex", "cold-reader-fell-back-to-builder-vendor")])
def test_staffing_is_judged_against_the_builders_vendor(change, monkeypatch, capsys, builder, reason):
    _code, command, _decision, _report = run_stage(change, monkeypatch, capsys, clean(), builder=builder)
    assert option(command, "--vendor") == "claude" and option(command, "--own-vendor") == builder
    # The reason is always passed; the seat records it only when it lands on the builder's vendor.
    assert option(command, "--same-vendor-reason") == reason


def test_a_per_issue_override_names_the_cold_reader():
    override = "<!-- tradecraft:model-override:v1 cold_reader=claude:override-model:high -->"
    fixture = test_work.state(override)
    work.validate_marker_claims(fixture)
    settings = work._launch_settings(fixture, "cold-reader", "claude", "cold")
    assert (settings.model, settings.effort) == ("override-model", "high")
    default = work._launch_settings(test_work.state(), "cold-reader", "claude", "cold")
    assert (default.model, default.effort) == (dispatch_seat.DEFAULT_MODELS["claude"],
                                               dispatch_seat.CLAUDE_EFFORTS["cold"])


@pytest.mark.cold_reading
def test_a_reading_whose_tree_metadata_is_lost_is_unverifiable_rather_than_absent(change):
    change.read(clean())
    cold_reader.reading_record(change.trees / "reading-1", change.home).unlink()
    decision = change.decide()
    assert decision.reason == "cold-reading-unverifiable" and "reading-1.run.json" in decision.detail


@pytest.mark.cold_reading
def test_the_reading_tree_sits_alone_in_its_folder_outside_the_records_which_keep_its_files(
        change, monkeypatch, capsys):
    _code, command, _decision, _report = run_stage(change, monkeypatch, capsys, clean())
    reading = Path(option(command, "--root"))
    assert reading.name == "reading" and [entry.name for entry in reading.parent.iterdir()] == ["reading"]
    home = work._cold_reading_source(change.state()).parent.resolve()
    assert not reading.resolve().is_relative_to(home)
    record = cold_reader.reading_record(reading, home)
    assert record.is_file() and record.is_relative_to(home / "trees")
    assert cold_reader.load_metadata(record)["diff"] == "inline" and record.with_suffix(".diff").is_file()
    prompt = Path(option(command, "--dispatch"))
    assert prompt.name == "prompt.md" and prompt.resolve().is_relative_to(home)


@pytest.mark.cold_reading
def test_a_reading_whose_record_cannot_be_written_leaves_no_tree_or_diff(change, monkeypatch):
    written = cold_reader.recipient_tree.write_record

    def write_record(path, content):
        if path.suffix == ".json":
            raise OSError("fixture disk full")
        written(path, content)

    monkeypatch.setattr(cold_reader.recipient_tree, "write_record", write_record)
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: ("claude", "fixture build bundle"))
    # Every reader can launch, so the readers are picked whatever CLI this machine has, and the tree is built.
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, _explicit=None: [f"--{vendor}", "fixture-cli"])
    monkeypatch.setattr(dispatch_seat, "is_windows", lambda: False)
    monkeypatch.setattr(work, "_invoke_recipient", lambda *_a: pytest.fail("no seat may launch"))
    fixture = change.state()
    work.validate_marker_claims(fixture)
    with pytest.raises(OSError, match="fixture disk full"):
        work._execute_cold_reader(fixture, work.Decision("cold-reader", True, "fresh", "holder-named-stage"),
                                  dispatch_path=None, tree_metadata=None, timeout_seconds=600,
                                  claude_path=None, codex_path=None)
    assert list((change.tmp / "temp").iterdir()) == []
    trees = change.home / "trees"
    assert not trees.exists() or list(trees.iterdir()) == []


def former_layout(change, name):
    """Move a reading into the layout entrances before this one wrote: its tree inside the records,
    its record and diff beside the tree."""
    tree = change.trees / name
    record = cold_reader.reading_record(tree, change.home)
    former_tree = change.home / "cold-reader" / name / "reading"
    former_tree.parent.mkdir(parents=True)
    tree.rename(former_tree)
    value = json.loads(record.read_bytes())
    value.pop("metadata_sha256")
    value["tree_root"] = str(former_tree.resolve())
    value["metadata_sha256"] = cold_reader._digest(value)
    former = recipient_tree.former_record_path(former_tree)
    former.write_bytes(json.dumps(value, indent=2, sort_keys=True).encode("ascii") + b"\n")
    record.with_suffix(".diff").rename(former.with_suffix(".diff"))
    record.unlink()
    request = change.store / f"{name}.request.json"
    request.write_text(json.dumps({**json.loads(request.read_text("utf-8")), "root": str(former_tree)}),
                       encoding="utf-8")
    assert not any((change.home / "trees").iterdir())
    return former


@pytest.mark.cold_reading
def test_a_reading_recorded_before_the_records_kept_it_still_counts(change):
    change.reviewed(clean())
    former_layout(change, "reading-1")
    assert change.decide().reason == "cold-reading-close"
    change.post_clean()
    decision = change.decide()
    assert (decision.stage, decision.invalid) == ("proof", [])


def test_a_lost_reading_record_is_named_where_the_records_keep_it(tmp_path):
    reading = tmp_path / "readings" / "reading"
    assert cold_reader.reading_record(reading, tmp_path / "entrance") == recipient_tree.record_path(
        reading, tmp_path / "entrance")


@pytest.mark.cold_reading
def test_a_reading_recorded_before_the_records_kept_it_is_unverifiable_without_its_record(change):
    change.read(clean())
    former_layout(change, "reading-1").unlink()
    decision = change.decide()
    assert decision.reason == "cold-reading-unverifiable" and "reading-1.run.json" in decision.detail


@pytest.mark.cold_reading
def test_a_return_the_form_check_refuses_is_not_a_reading(change):
    change.read(clean().replace("## Flags\nnone\n", ""))
    assert change.decide().reason == "cold-reading-absent"


@pytest.mark.cold_reading
def test_an_undated_cold_reading_marker_is_set_aside(change):
    change.read(clean())
    change.post_open(clean())
    del change.comments[-1]["created_at"]
    decision = change.decide()
    assert decision.reason == "cold-reading-post-owed"
    assert [claim["reason"] for claim in decision.invalid] == ["cold-reading marker has no posting time"]


def test_an_underscored_anchor_reaches_its_section_and_records(tmp_path):
    root = tmp_path / "source"
    root.mkdir()
    git(root, "init", "-q")
    git(root, "config", "core.autocrlf", "false")
    base = commit(root, {"design/x.md": "# Design\n\n## gate_rules\n\nIn force: [D1](../decisions/D1.md).\n",
                         "decisions/D1.md": "# D1\n"}, "base")
    head = commit(root, {"a.py": "# Design: design/x.md#gate_rules\n"}, "change")
    entry = cold_reader.current(root, base, head)["coverage"]["a.py"]
    assert entry["dependencies"][0]["records"][0]["path"] == "decisions/D1.md"


@pytest.mark.cold_reading
def test_a_damaged_reading_stops_the_builder_prompt_rather_than_leaving_it_out(change):
    change.read(flagged("a.py"))
    change.post_open(flagged("a.py"))
    fixture = change.state()
    work.validate_marker_claims(fixture)
    cold_reader.reading_record(change.trees / "reading-1", change.home).unlink()
    with pytest.raises(work.WorkError, match="reading-1.run.json"):
        work._stage_prompt(fixture, work.Decision("build", True, "resume", "cold-reading-review-owed"),
                           branch=BRANCH)


@pytest.mark.cold_reading
def test_the_stage_reports_a_damaged_reading_instead_of_raising(change, monkeypatch, capsys):
    change.read(clean())
    cold_reader.reading_record(change.trees / "reading-1", change.home).unlink()
    monkeypatch.setattr(work, "_invoke_recipient", lambda *_a: pytest.fail("no seat may launch"))
    fixture = change.state()
    work.validate_marker_claims(fixture)
    code = work._execute_cold_reader(fixture, work.Decision("cold-reader", True, "fresh", "holder-named-stage"),
                                     dispatch_path=None, tree_metadata=None, timeout_seconds=600,
                                     claude_path=None, codex_path=None)
    report = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")][-1]
    assert code == 0 and report["status"] == "refused" and report["reason"].startswith("cold-reading-unverifiable")
    assert "reading-1.run.json" in report["detail"]


@pytest.mark.cold_reading
def test_a_clean_before_the_latest_reading_is_posted_is_set_aside(change):
    change.read(clean())
    change.post_clean()
    decision = change.decide()
    assert decision.reason == "cold-reading-post-owed" and len(decision.invalid) == 1


@pytest.mark.cold_reading
@pytest.mark.parametrize(("builder", "reason"), [("codex", "owner-selected-codex-cold-reader"),
                                                ("claude", "owner-selected-claude-implementer")])
def test_an_override_moves_the_reader_to_its_vendor_and_staffing_follows(change, monkeypatch, capsys,
                                                                          builder, reason):
    change.post("<!-- tradecraft:model-override:v1 cold_reader=codex:override-model:high -->")
    plans = []
    monkeypatch.setattr(work.setting_resolution, "print_plan", lambda plan, label: plans.append(plan))
    _code, command, _decision, _report = run_stage(change, monkeypatch, capsys, clean(), builder=builder)
    assert option(command, "--vendor") == "codex" and option(command, "--codex-model") == "override-model"
    # The override reads first; its seat is staffed against the builder, whose vendor no reader falls back to.
    assert any(plan["primary"]["vendor"] == "codex" and plan["fallback"]["vendor"] == builder
               and plan["fallback"]["eligible"] is False for plan in plans)
    assert option(command, "--same-vendor-reason") == reason
    fixture = change.state()
    work.validate_marker_claims(fixture)
    reported = work._launch_plan(fixture, work.Decision("cold-reader", True, "fresh", "cold-reading-absent"),
                                 resolve_comparison=False)
    assert reported["primary"]["vendor"] == "codex"


@pytest.mark.cold_reading
def test_an_override_naming_another_vendor_is_set_aside_and_the_reader_stays_on_claude(change, monkeypatch,
                                                                                      capsys):
    override = "<!-- tradecraft:model-override:v1 cold_reader=gemini:other-model:high -->"
    unvalidated = test_work.state(override)
    assert work._seat_vendor(unvalidated, "cold-reader")[0] == "claude"
    assert [claim["reason"] for claim in unvalidated.invalid_marker_claims
            if claim["name"] == "model-override"] == ["model override value is invalid"]
    change.post(override)
    _code, command, _decision, _report = run_stage(change, monkeypatch, capsys, clean())
    assert option(command, "--vendor") == "claude"


@pytest.mark.cold_reading
@pytest.mark.parametrize("stage", ["proof", "release-report"])
def test_a_named_stage_the_gate_holds_refuses_without_effect(change, stage):
    # The reading runs after the ready step and use, so it holds only what follows it.
    assert work.COLD_READING_HELD_STAGES == {"proof", "release-report"}
    fixture = change.state()
    held = work._cold_reading_hold(fixture, work.Decision(stage, False, None, "holder-named-stage"))
    assert (held.status, held.reason, held.dispatch) == ("refused", "cold-reading-holds", False)
    assert "cold-reader (cold-reading-absent)" in held.detail
    change.read(clean())
    change.post_open(clean())
    change.post_clean()
    assert work._cold_reading_hold(change.state(), work.Decision(stage, False, None, "holder-named-stage")) is None


def lineage(change, name, **values):
    request = change.store / f"{name}.request.json"
    request.write_text(json.dumps({**json.loads(request.read_text("utf-8")), **values}), encoding="utf-8")


@pytest.mark.cold_reading
def test_a_reading_of_another_pull_request_does_not_count(change):
    change.read(clean())
    lineage(change, "reading-1", lineage_branch="feature/other", lineage_pull_request=999)
    assert change.decide().reason == "cold-reading-absent"
    lineage(change, "reading-1", lineage_branch=BRANCH, lineage_pull_request=change.state().pr["number"])
    assert change.decide().reason == "cold-reading-post-owed"


@pytest.mark.cold_reading
def test_a_reading_recorded_without_lineage_counts_when_this_change_holds_its_head(change):
    # Shaped like the readings recorded before lineage was: no lineage keys on the request.
    change.read(clean())
    assert "lineage_branch" not in json.loads((change.store / "reading-1.request.json").read_text("utf-8"))
    assert change.decide().reason == "cold-reading-post-owed"
    git(change.root, "checkout", "-q", "--detach", change.base)
    change.head = commit(change.root, {"a.py": "# Design: design/x.md#s\nA = 9\n"}, "elsewhere")
    assert change.decide().reason == "cold-reading-absent"


@pytest.mark.cold_reading
def test_an_unparseable_cold_reader_record_is_unverifiable_rather_than_absent(change):
    change.read(clean())
    (change.store / "reading-1.run.json").write_text("{not json", encoding="utf-8")
    decision = change.decide()
    assert decision.reason == "cold-reading-unverifiable" and "reading-1.run.json" in decision.detail


@pytest.mark.cold_reading
def test_a_fallback_onto_the_builders_vendor_records_the_reason_an_open_checks(change, monkeypatch, capsys):
    _code, command, _decision, _report = run_stage(change, monkeypatch, capsys, clean(), builder="codex")
    reason = option(command, "--same-vendor-reason")
    run = change.store / "reading-1.run.json"
    if not run.exists():
        change.read(clean())
    # What the seat records when Claude is unavailable and it falls back onto the Codex builder.
    run.write_text(json.dumps({**json.loads(run.read_text("utf-8")), "staffing_status": "degraded",
                               "staffing_qualification": {"same_vendor_reason": reason}}), encoding="utf-8")
    change.post(f"<!-- tradecraft:cold-reading:v1 head={change.head} status=open staffing_status=degraded "
                f"same_vendor_reason={reason} -->\n\n" + clean() + "\n")
    fixture = change.state()
    work.validate_marker_claims(fixture)
    assert [m.attributes["status"] for m in fixture.markers if m.name == "cold-reading"] == ["open"]


@pytest.mark.cold_reading
def test_the_builders_vendor_comes_from_its_session_marker_when_no_bundle_proves_it(change, monkeypatch):
    def unproved(*_args, **_kwargs):
        raise work.WorkError("no implementation bundle proves the producer vendor")
    monkeypatch.setattr(work, "_producer_vendor", unproved)
    with pytest.raises(work.WorkError, match="builder-session"):
        work._cold_reading_builder_vendor(change.state(), change.head)
    change.post("<!-- tradecraft:builder-session:v1 session=11111111-2222-3333-4444-555555555555 vendor=codex -->")
    assert work._cold_reading_builder_vendor(change.state(), change.head)[0] == "codex"


@pytest.mark.cold_reading
def test_a_reader_whose_builder_nothing_proves_is_refused_before_any_tree(change, monkeypatch, capsys):
    def unproved(*_args, **_kwargs):
        raise work.WorkError("no implementation bundle proves the producer vendor")
    monkeypatch.setattr(work, "_producer_vendor", unproved)
    fixture = change.state()
    work.validate_marker_claims(fixture)
    decision = work.Decision("cold-reader", True, "fresh", "holder-named-stage")
    capsys.readouterr()
    assert work._execute_cold_reader(fixture, decision, dispatch_path=None, tree_metadata=None,
                                     timeout_seconds=600, claude_path=None, codex_path=None) == 0
    report = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")][-1]
    assert report["reason"] == "cold-reading-unverifiable"
    assert not (change.store.parent / "cold-reader").exists()


@pytest.mark.cold_reading
def test_a_push_after_an_accepted_close_goes_straight_to_its_reread(change):
    change.read(flagged("a.py"))
    change.post_open(flagged("a.py"), accept("a.py:1"))
    change.post_clean()
    change.commit({"a.py": "# Design: design/x.md#s\nA = 3\n"})
    decision = change.decide()
    assert (decision.reason, covered(decision)) == ("cold-reading-stale", ["a.py"])


@pytest.mark.cold_reading
def test_an_open_must_carry_its_readings_head(change):
    change.read(clean())
    reading_head = change.head
    change.commit({"elsewhere.md": "# Elsewhere\n"})
    change.post_open(clean())
    decision = change.decide()
    assert decision.reason == "cold-reading-post-owed"
    assert [claim["reason"] for claim in decision.invalid] == [
        "cold-reading open head differs from the head its reading read"]
    assert reading_head != change.head


@pytest.mark.cold_reading
def test_a_builder_turn_that_returned_nothing_is_not_the_readings_review(change):
    change.read(flagged("a.py"))
    opened = change.post_open(flagged("a.py"))
    name = change.review(opened)
    (change.store / f"{name}.source.bin").unlink()
    assert change.decide().reason == "cold-reading-review-owed"


@pytest.mark.cold_reading
def test_a_reader_that_cannot_sign_in_is_replaced_and_both_readings_reach_the_gate_as_readings_opens_validate(
        change, monkeypatch, capsys):
    # The seam runs for real: the entrance's commands, each seat's record, the replacements, then the gate.
    scenario = change.tmp / "scenario.json"
    scenario.write_text(json.dumps({"claude": {"message": "Not logged in"}, "codex": {"message": clean()}}),
                        encoding="utf-8")
    outputs = seat_outputs(change, monkeypatch)
    stand_in = Path(__file__).resolve().parent / "seat_cli.py"
    # The entrance resolves each vendor before launch, so a machine without either CLI still reaches the stand-in.
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, _explicit=None: [f"--{vendor}", str(stand_in)])
    monkeypatch.setattr(dispatch_seat, "resolve_command", lambda vendor, _explicit: [
        sys.executable, str(stand_in), vendor, str(scenario)])
    monkeypatch.setattr(dispatch_seat.records, "runtime_version", lambda *_: "fixture-cli 1.0")
    monkeypatch.setattr(dispatch_seat, "is_windows", lambda: False)
    monkeypatch.setattr(work, "_invoke_recipient",
                        lambda command, _deadline: dispatch_seat.run_dispatch(dispatch_seat.parser().parse_args(command[2:])))
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: ("codex", "fixture build bundle"))
    fixture = change.state()
    work.validate_marker_claims(fixture)
    decision = work.Decision("cold-reader", True, "fresh", "holder-named-stage")
    capsys.readouterr()
    assert work._execute_cold_reader(fixture, decision, dispatch_path=None, tree_metadata=None,
                                     timeout_seconds=600, claude_path=None, codex_path=None) == 0
    runs = {path: json.loads(path.with_name("result.md.run.json").read_text("utf-8")) for path in outputs}
    # Each list reader runs one attempt, never falling back onto the builder's vendor.
    assert all(len(run["attempts"]) == 1 for run in runs.values())
    succeeded = [path for path, run in runs.items() if run["outcome"] == "success"]
    assert [runs[path]["actual_vendor"] for path in succeeded] == ["codex", "codex"]
    # Both Claude entries failed to sign in, so the surviving Codex reader's entry read in seat 1's place.
    assert sorted(run["outcome"] for run in runs.values()) == ["success", "success", "unavailable", "unavailable"]
    reason = runs[succeeded[0]]["staffing_qualification"]["same_vendor_reason"]
    assert reason == "owner-selected-codex-cold-reader"
    readings = work._cold_readings(change.state())
    assert sorted(str(reading["id"]) for reading in readings) == sorted(
        str(path.with_name("result.md.run.json")) for path in succeeded)
    assert cold_reader.one_model([reading["record"] for reading in readings]) is True
    replaced = next(reading for reading in readings if reading["record"]["seat"] == 1)
    assert [item["reason"].split(":")[0] for item in replaced["record"]["reader"]["passed_over"]] == [
        "unavailable", "unavailable"]
    assert replaced["request"]["retry_of"]
    for reading in readings:
        change.post(f"<!-- tradecraft:cold-reading:v1 head={change.head} status=open staffing_status=degraded "
                    f"same_vendor_reason={reason} -->\n{work._reader_label(reading)}\n\n" + reading["return"] + "\n")
        # The seat completes on the real clock, so the comment is dated after it.
        change.comments[-1]["created_at"] = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    opened = change.state()
    work.validate_marker_claims(opened)
    assert [m.attributes["status"] for m in opened.markers if m.name == "cold-reading"] == ["open", "open"]
    assert len(work._opened_readings(opened, work._cold_readings(opened))) == 2


def test_the_design_section_the_new_code_points_at_names_its_decisions():
    lib = Path(__file__).resolve().parents[1]
    for name in ("cold_reader.py", "work.py"):
        assert "lib/DESIGN.md#the-cold-reader" in (lib / name).read_text("utf-8")
    body = cold_reader.section((lib / "DESIGN.md").read_text("utf-8"), "the-cold-reader")
    in_force = [line for line in (body or "").splitlines() if line.startswith("**Decisions in force:**")]
    assert len(in_force) == 1 and re.search(r"\bD-[0-9]+\b", in_force[0])


@pytest.mark.cold_reading
def test_an_unreadable_builder_prompt_holds_the_gate_naming_its_bundle(change):
    change.read(clean())
    change.post_open(clean())
    name = change.review("--- cold reading begin ---\nlost\n--- cold reading end ---")
    (change.store / f"{name}.dispatch.bin").unlink()
    decision = change.decide()
    assert decision.reason == "cold-reading-unverifiable" and name in decision.detail


@pytest.mark.cold_reading
def test_a_run_the_gate_did_not_order_is_refused(change, monkeypatch, capsys):
    change.read(clean())
    monkeypatch.setattr(work, "_invoke_recipient", lambda *_a: pytest.fail("no seat may launch"))
    fixture = change.state()
    work.validate_marker_claims(fixture)
    code = work._execute_cold_reader(fixture, work.Decision("cold-reader", True, "fresh", "holder-named-stage"),
                                     dispatch_path=None, tree_metadata=None, timeout_seconds=600,
                                     claude_path=None, codex_path=None)
    report = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")][-1]
    assert code == 0 and report["reason"].startswith("cold-reading-not-owed")
    assert "cold-reading-post-owed" in report["detail"]


@pytest.mark.cold_reading
def test_a_bad_timeout_is_refused_before_any_tree_is_built(change):
    fixture = change.state()
    work.validate_marker_claims(fixture)
    with pytest.raises(work.WorkError, match="timeout"):
        work._execute_cold_reader(fixture, work.Decision("cold-reader", True, "fresh", "holder-named-stage"),
                                  dispatch_path=None, tree_metadata=None, timeout_seconds=-1,
                                  claude_path=None, codex_path=None)
    assert not (change.home / "cold-reader").exists()


def test_a_flag_on_a_path_outside_the_tree_fails_the_form():
    account = flagged("elsewhere.py")
    assert cold_reader.form_errors(account) == []
    assert cold_reader.form_errors(account, {"a.py"}) == [
        "flag names a path outside the reading's tree: elsewhere.py"]


@pytest.mark.cold_reading
def test_a_reading_flagging_a_path_it_never_held_is_refused_and_run_again(change):
    change.read(flagged("elsewhere.py"))
    decision = change.decide()
    assert (decision.reason, covered(decision)) == ("cold-reading-absent", ["a.py", "b.py"])
    change.reviewed(clean())
    assert change.decide().reason == "cold-reading-close"


@pytest.mark.cold_reading
def test_a_flag_answered_without_touching_its_file_is_judged_by_its_number_until_clear(change):
    change.reviewed(flagged("a.py"))
    change.commit({"b.py": "# Design: design/missing.md#s\nB = 2\n"})
    decision = change.decide()
    assert (decision.reason, covered(decision)) == ("cold-reading-stale", ["b.py"])
    change.reviewed(recheck([("F1", "answered")]))
    assert change.decide().reason == "cold-reading-close"


@pytest.mark.cold_reading
def test_a_reading_that_cant_be_judged_sets_aside_a_later_clean(change):
    change.reviewed(clean())
    change.post_clean()
    fixture = change.state()
    fixture.holder_root = change.tmp / "no-repository-here"
    decision = work.decide(fixture, test_work.RULES)
    assert decision.reason == "cold-reading-unverifiable"
    assert not [marker for marker in fixture.markers if marker.name == "cold-reading"]
    assert len([claim for claim in fixture.invalid_marker_claims if claim["name"] == "cold-reading"]) >= 2


def test_a_flag_on_the_diff_file_is_refused_for_the_changed_file_it_shows():
    account = flagged(cold_reader.DIFF_FILE)
    message = "flag names the diff file rather than the changed file it shows: " + cold_reader.DIFF_FILE
    assert cold_reader.form_errors(account) == [message]
    assert cold_reader.form_errors(account, {"a.py", cold_reader.DIFF_FILE}) == [message]


def listed(lines="1,3-4,7", tell="yes"):
    """An account whose one flag names several lines and ranges of `a.py`."""
    return ACCOUNT.replace("a.py:2", "a.py:" + lines).format(dash=cold_reader.EM_DASH, tell=tell)


SPACED = "1, 3-4, 7"


def test_a_flag_may_name_several_lines_and_ranges_with_or_without_spaces():
    for lines in ("1,3-4,7", SPACED, "1,3" + cold_reader.EN_DASH + "4,7", "1,\t3-4"):
        assert cold_reader.form_errors(listed(lines), {"a.py"}) == []
        assert cold_reader.parse_account(listed(lines))["flags"][0]["lines"] == lines


def test_a_location_that_is_not_a_list_of_lines_still_refuses_the_whole_reading():
    for lines in ("1,", "1,,3", "1;3", "1,b.py:3", "1 ,3"):
        assert cold_reader.form_errors(listed(lines)) == [
            "malformed flag line: a.py:" + lines + " " + cold_reader.EM_DASH + " what-comment "
            + cold_reader.EM_DASH + " the second line restates the code"]
    # Indented sub-points under a flag are no flag line, so they still refuse the reading.
    pointed = listed().replace("restates the code\n", "restates the code\n  - it adds a reason\n")
    assert cold_reader.form_errors(pointed) == ["malformed flag line:   - it adds a reason"]


def test_every_flag_form_that_parsed_before_lists_parses_the_same():
    dash, en = cold_reader.EM_DASH, cold_reader.EN_DASH
    table = {
        f"a.py:2 {dash} what-comment {dash} text": ("a.py", "2", "what-comment", "text"),
        f"- a.py:2 {dash} history {dash} text": ("a.py", "2", "history", "text"),
        f"* a.py:2 {dash} history {dash} text": ("a.py", "2", "history", "text"),
        f"`a.py:2` {dash} history {dash} text": ("a.py", "2", "history", "text"),
        f"./lib/a.py:2-5 {dash} history {dash} text": ("./lib/a.py", "2-5", "history", "text"),
        f"a.py {dash} missing-reason {dash} text": ("a.py", None, "missing-reason", "text"),
        f"a.py:2{en}5 {dash} history {dash} text": ("a.py", "2" + en + "5", "history", "text"),
        "a.py:2 - history - text - with a dash": ("a.py", "2", "history", "text - with a dash"),
    }
    for line, expected in table.items():
        match = cold_reader.FLAG_LINE.match(line)
        assert match and (match["path"], match["lines"], match["kind"], match["text"]) == expected, line


def test_the_reader_is_told_a_location_may_list_several_lines(repository):
    prompt = cold_reader.compose_prompt(cold_reader.load_metadata(build(repository)), "S", "d").decode("utf-8")
    assert "one line, one range, or several of either separated by commas" in prompt
    assert all(example in prompt for example in ("`path:12`", "`path:12-18`", "`path:12,40-44,97`"))


@pytest.mark.cold_reading
@pytest.mark.parametrize("lines", ["1,3-4,7", SPACED])
def test_a_reading_whose_flag_lists_lines_counts_and_posts_whole(change, lines):
    change.read(listed(lines))
    assert change.decide().reason == "cold-reading-post-owed"
    change.post_open(listed(lines))
    decision = change.decide()
    assert (decision.reason, decision.invalid) == ("cold-reading-review-owed", [])


@pytest.mark.cold_reading
def test_a_reading_with_a_list_flag_and_an_indented_sub_point_is_not_a_reading(change):
    change.read(listed().replace("restates the code\n", "restates the code\n  - it adds a reason\n"))
    assert change.decide().reason == "cold-reading-absent"


@pytest.mark.cold_reading
def test_the_release_report_shows_a_list_flag_as_the_reader_wrote_it(change):
    change.reviewed(listed(SPACED))
    change.commit({"a.py": "# Design: design/x.md#s\nA = 2\n"})
    change.reviewed(recheck([("F1", "answered")]))
    fixture = change.state()
    work.validate_marker_claims(fixture)
    rows = work._cold_reading_measures(fixture)["readings"]
    dash = cold_reader.EM_DASH
    assert rows[0]["flags"] == [f"a.py:{SPACED} {dash} what-comment {dash} the second line restates the code"]


def test_an_acceptance_names_a_list_flag_by_its_whole_location_in_order():
    review = "\n### Holder's review against the brief\n\n"
    flags = cold_reader.parse_account(listed())["flags"]
    spaced = cold_reader.parse_account(listed(SPACED))["flags"]
    for location, against in (("a.py:1,3-4,7", flags), ("a.py:" + SPACED, flags),
                              ("a.py:1,3" + cold_reader.EN_DASH + "4,7", flags), ("a.py:1,3-4,7", spaced),
                              ("a.py", flags)):
        assert cold_reader.acceptances(review + accept(location, "fine"), against) == ({0: "fine"}, []), location
    for part in ("a.py:1,3-4", "a.py:7,1,3-4", "a.py:1"):
        assert cold_reader.acceptances(review + accept(part, "fine"), flags) == (
            {}, ["acceptance matches no flag in the account: " + accept(part, "fine")])


@pytest.mark.cold_reading
def test_a_whole_list_acceptance_closes_the_reading_and_the_report_shows_it(change):
    change.read(listed(SPACED))
    change.post_open(listed(SPACED), accept("a.py:1,3-4,7", "each place restates its line on purpose"))
    assert change.decide().reason == "cold-reading-close"
    fixture = change.state()
    work.validate_marker_claims(fixture)
    row = work._cold_reading_measures(fixture)["readings"][0]
    dash = cold_reader.EM_DASH
    assert row["accepted"] == [{"flag": f"a.py:{SPACED} {dash} what-comment {dash} the second line restates "
                                        "the code", "reason": "each place restates its line on purpose"}]
    assert row["routed"] == []
    change.post_clean()
    decision = change.decide()
    assert (decision.stage, decision.invalid) == ("proof", [])


@pytest.mark.cold_reading
def test_an_acceptance_naming_part_of_a_list_sets_the_open_reading_aside_naming_its_line(change):
    change.read(listed())
    change.post_open(listed(), accept("a.py:1,3-4"))
    decision = change.decide()
    assert decision.reason == "cold-reading-post-owed"
    assert [claim["reason"] for claim in decision.invalid] == [
        "cold-reading acceptance matches no flag in the account: " + accept("a.py:1,3-4")]


REFUSED = clean().replace("## Flags\nnone\n", "")


@pytest.mark.cold_reading
def test_an_open_quoting_a_refused_return_is_set_aside_saying_so(change):
    change.read(REFUSED)
    change.post_open(REFUSED)
    decision = change.decide()
    assert decision.reason == "cold-reading-absent"
    assert [claim["reason"] for claim in decision.invalid] == [
        "cold-reading account quotes a cold-reader return the form check refuses, so it is not a reading: "
        "missing heading ## Flags"]


@pytest.mark.cold_reading
def test_an_open_quoting_a_refused_return_of_another_change_still_differs(change):
    change.read(REFUSED)
    lineage(change, "reading-1", lineage_branch="feature/other", lineage_pull_request=999)
    change.post_open(REFUSED)
    assert [claim["reason"] for claim in change.decide().invalid] == [
        "cold-reading account differs from every retained cold-reader return"]


@pytest.mark.cold_reading
def test_a_refused_return_without_lineage_is_named_only_when_this_change_holds_its_head(change):
    change.read(REFUSED)
    git(change.root, "checkout", "-q", "--detach", change.base)
    change.head = commit(change.root, {"a.py": "# Design: design/x.md#s\nA = 9\n"}, "elsewhere")
    change.post_open(REFUSED)
    assert [claim["reason"] for claim in change.decide().invalid] == [
        "cold-reading account differs from every retained cold-reader return"]


@pytest.mark.cold_reading
def test_an_open_matching_no_return_differs_even_beside_a_refused_one(change):
    change.read(REFUSED)
    change.read(clean())
    change.post_open(clean().replace("opens with its pointer", "opens with a pointer"))
    decision = change.decide()
    assert decision.reason == "cold-reading-post-owed"
    assert [claim["reason"] for claim in decision.invalid] == [
        "cold-reading account differs from every retained cold-reader return"]


# The location pattern before a flag could list lines: one line or one range.
SINGLE_LOCATION = re.compile(cold_reader.FLAG_LINE.pattern.replace(
    cold_reader.LINES, r"[0-9]+(?:[-" + cold_reader.EN_DASH + r"][0-9]+)?"))


@pytest.mark.cold_reading
def test_a_newest_return_once_refused_only_for_a_list_is_owed_its_post(change):
    change.read(listed())
    flag = [line for line in listed().splitlines() if line.startswith("a.py:1,")]
    assert len(flag) == 1 and SINGLE_LOCATION.match(flag[0]) is None
    decision = change.decide()
    assert decision.reason == "cold-reading-post-owed" and "reading-1" in decision.detail


@pytest.mark.cold_reading
def test_an_overtaken_once_refused_reading_is_listed_unposted_and_owes_nothing(change):
    change.read(listed())
    # The second first reading stands in for the one that ran while the earlier return was still refused,
    # which the gate ordered because it saw no reading.
    change.reviewed(clean(), order={"mode": "first", "covered": ["a.py", "b.py"]})
    assert change.decide().reason == "cold-reading-close"
    change.post_clean()
    assert change.decide().stage == "proof"
    fixture = change.state()
    work.validate_marker_claims(fixture)
    rows = work._cold_reading_measures(fixture)["readings"]
    assert [(row["posted"], row["can_tell"]) for row in rows] == [(False, True), (True, True)]


@pytest.mark.cold_reading
def test_978_a_cold_reader_started_by_the_entrance_gets_the_whole_limit(change, monkeypatch, capsys):
    import preflight
    import run_lifecycle as lifecycle
    scenario = change.tmp / "scenario.json"
    scenario.write_text(json.dumps({"claude": {"message": clean()}}), encoding="utf-8")
    outputs = seat_outputs(change, monkeypatch)
    # One entry on the machine's list, so both seats read on it and the stand-in answers both.
    reader_list("claude:claude-opus-5-5:xhigh")
    stand_in = Path(__file__).resolve().parent / "seat_cli.py"
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, _explicit=None: [f"--{vendor}", str(stand_in)])
    monkeypatch.setattr(dispatch_seat, "resolve_command", lambda vendor, _explicit: [
        sys.executable, str(stand_in), vendor, str(scenario)])
    monkeypatch.setattr(dispatch_seat.records, "runtime_version", lambda *_: "fixture-cli 1.0")
    monkeypatch.setattr(dispatch_seat, "is_windows", lambda: False)
    commands = []

    def invoke(command, deadline):
        # The entrance hands the seat its own start, as its launch does.
        commands.append(command)
        return dispatch_seat.run_dispatch(dispatch_seat.parser().parse_args(
            [*command[2:], "--invocation-started-monotonic", str(deadline.started)]))
    monkeypatch.setattr(work, "_invoke_recipient", invoke)
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: ("codex", "fixture build bundle"))
    fixture = change.state()
    work.validate_marker_claims(fixture)
    # The entrance spent 500 seconds before it launched the reader.
    with preflight.scope(started=lifecycle.time.monotonic() - 500) as opened:
        deadline = lifecycle.stage_deadline("cold-reader", 1800, started=opened.started, declared=True)
        with lifecycle.deadline_scope(deadline):
            assert work._execute_cold_reader(fixture, work.Decision("cold-reader", True, "fresh", "holder-named-stage"),
                                             dispatch_path=None, tree_metadata=None, timeout_seconds=1800,
                                             claude_path=None, codex_path=None) == 0
    assert len(commands) == len(outputs) == 2
    for command, output in zip(commands, outputs):
        assert command[command.index("--timeout-seconds") + 1] == "1800"
        request = json.loads(output.with_name("result.md.request.json").read_text("utf-8"))
        assert request["recipient_allocation_seconds"] == 1800
        run = json.loads(output.with_name("result.md.run.json").read_text("utf-8"))
        assert run["attempts"][0]["allocation_seconds"] >= 1799


def _builder_reading(change, monkeypatch, capfd, *, window=None, failing_posts=False):
    """Run a builder's whole `run cold-reader` with its stand-in seat; returns its commands, output and posts."""
    import launch_tree
    import preflight
    import run_lifecycle as lifecycle
    scenario = change.tmp / "scenario.json"
    scenario.write_text(json.dumps({"claude": {"message": clean()}}), encoding="utf-8")
    outputs = seat_outputs(change, monkeypatch)
    reader_list("claude:claude-opus-5-5:xhigh")
    stand_in = Path(__file__).resolve().parent / "seat_cli.py"
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, _explicit=None: [f"--{vendor}", str(stand_in)])
    monkeypatch.setattr(dispatch_seat, "resolve_command", lambda vendor, _explicit: [
        sys.executable, str(stand_in), vendor, str(scenario)])
    monkeypatch.setattr(dispatch_seat.records, "runtime_version", lambda *_: "fixture-cli 1.0")
    monkeypatch.setattr(dispatch_seat, "is_windows", lambda: False)
    launch = {"dispatch_id": "a" * 32, "session_id": "s", "request": "r"}
    monkeypatch.setattr(launch_tree, "stretch_holding", lambda store: launch_tree.Holding("held", launch))
    commands = []
    import threading
    # The two seats run on their own threads; one at a time here, since each reads the one captured stdout.
    serial = threading.Lock()

    def invoke(command, deadline, runner=None):
        # The seat runs in this process; its stdout reaches the entrance as the framed runner keeps it.
        with serial:
            commands.append(command)
            capfd.readouterr()
            args = dispatch_seat.parser().parse_args(
                [*command[2:], "--invocation-started-monotonic", str(deadline.started)])
            code = dispatch_seat.run_dispatch(args)
            runner.extend(capfd.readouterr().out.encode("utf-8"))
            return code

    # The runner the entrance makes is its captured buffer here, which invoke fills.
    monkeypatch.setattr(work, "_framed_recipient_run", lambda captured: captured)
    monkeypatch.setattr(work, "_invoke_recipient", invoke)
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: ("codex", "fixture build bundle"))
    fixture = change.state()
    work.validate_marker_claims(fixture)
    posts = []

    class Posting:
        def post(self, endpoint, payload):
            if failing_posts:
                raise OSError("the post failed")
            posts.append((endpoint, payload["body"]))
            return {"id": 1}

    def stage():
        with preflight.scope(started=lifecycle.time.monotonic()) as opened:
            deadline = lifecycle.stage_deadline("cold-reader", 1800, started=opened.started, declared=True)
            with lifecycle.deadline_scope(deadline):
                return work._execute_cold_reader(
                    fixture, work.Decision("cold-reader", True, "fresh", "holder-named-stage"),
                    dispatch_path=None, tree_metadata=None, timeout_seconds=1800,
                    claude_path=None, codex_path=None, transport=Posting())

    if window is not None:
        with window(fixture) as opened_window:
            code = stage()
        return commands, outputs, posts, code, opened_window
    # A builder's reading takes its comparison vendor from its own launch's request record.
    from comparison_window import held_builder, stretch_launch
    launch = stretch_launch(change.tmp / "launch-store", root=change.tmp, vendor="codex")
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: pytest.fail("read a completed producer bundle"))
    token = work._BUILDER.set(held_builder(launch))
    try:
        code = stage()
    finally:
        work._BUILDER.reset(token)
    return commands, outputs, posts, code, None


@pytest.mark.cold_reading
def test_1011_a_builders_reading_records_its_builder_and_posts_from_its_frame(change, monkeypatch, capfd):
    commands, outputs, posts, _code, _window = _builder_reading(change, monkeypatch, capfd)
    assert len(commands) == len(outputs) == 2
    for command, output in zip(commands, outputs):
        assert "--return-frame" in command and command[command.index("--dispatch-origin") + 1] == "entrance"
        request = json.loads(output.with_name("result.md.request.json").read_text("utf-8"))
        assert request["launched_by"]["dispatch_id"] == "a" * 32 and request["dispatch_origin"] == "entrance"
    # Each reader's report is posted on its own.
    assert len(posts) == 2
    for _endpoint, body in posts:
        # The stand-in seat writes its capture into its root, so the second check reads the tree changed.
        assert "stage=cold-reader" in body and "tree=changed" in body


@pytest.mark.cold_reading
def test_1011_a_builders_whole_reading_leaves_its_launch_comparison_clean(change, monkeypatch, capfd, tmp_path):
    from comparison_window import comparison_window
    implementation = tmp_path / "implementation"
    implementation.mkdir()

    def window(fixture):
        return comparison_window(root=implementation, tmp_path=tmp_path, checkouts=[fixture.holder_root])

    commands, _output, posts, _code, opened = _builder_reading(change, monkeypatch, capfd, window=window)
    assert commands and posts  # The stage ran whole: its seat launched and its report was posted.
    assert any(item["item"].startswith("checkout:") for item in opened["plan"])
    assert opened["unchanged"]["findings"] == [], opened["unchanged"]["findings"]


@pytest.mark.cold_reading
def test_1011_a_builders_reading_whose_report_never_lands_exits_nonzero(change, monkeypatch, capfd):
    commands, _output, posts, code, _window = _builder_reading(change, monkeypatch, capfd, failing_posts=True)
    assert commands and posts == [] and code == 1
