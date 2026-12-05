"""Composition-time merge obligations: their decisions from values and recorded Git answers, and a few whole runs.

Each decision is handed what Git and GitHub said as plain values. The sequence that asks them is run over
answers recorded from real Git (merge_obligation_git.json), in the order it asks. The whole runs left at the
end each prove a connection only real Git and the real persist script can show.
"""
# Design: lib/DESIGN.md#the-merge-obligation
import base64
from copy import deepcopy
import hashlib
import inspect
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))
import work
from program_starts import may_start  # noqa: E402
from test_catch_up import SPEC, RULES, LAB_RULES, CatchTransport, git, commit
from test_catch_up import duplicate_member_conflict, invalid_version_stage, INVALID_VERSION_STAGES, masked_merge_results
from test_work import AFFIRMED, ARTIFACT, HOLDER, state, dispatch_bundle

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_C1_C6_mixed_catch_up_then_composed_builder_lands": 154,
    "test_C4_clean_and_version_only_actual_inputs": 52,
    "test_C5_probe_preserves_pending_local_progress_and_checkout": 87,
    "test_C3_base_ref_encoding_and_selected_transport": 74,
    "test_C5_fresh_probe_uses_committed_destination_attributes": 93,
    "test_C7_unsupported_version_shape_stays_in_composed_paths": 45,
    "test_C7_clean_masked_merge_with_duplicate_member_is_in_actual_prompt": 84,
    "test_C7_spaces_and_unicode_paths_are_exact": 111,
    "test_C5_merge_obligation_follows_the_same_owing_answer": 103,
    "test_C5_conflicted_shipped_deletion_counts_toward_owing": 66,
}

# The whole runs kept on real repositories, and the connection each alone proves.
WHOLE_RUNS = {
    "test_C1_C6_mixed_catch_up_then_composed_builder_lands":
        "a refused catch-up, then the composed prompt followed with real Git and the real persist script, "
        "lands the merge on the registered branch",
    "test_C4_clean_and_version_only_actual_inputs":
        "real Git's dry merge of a diverged change that merges cleanly owes nothing and changes neither checkout",
    "test_C5_probe_preserves_pending_local_progress_and_checkout":
        "real Git's dry merge leaves a checkout with committed, staged and unstaged work exactly as it was",
    "test_C3_base_ref_encoding_and_selected_transport":
        "the base is fetched with real Git from the checkout's own tracked remote under a non-ASCII branch name",
    "test_C5_fresh_probe_uses_committed_destination_attributes":
        "a fresh build's dry merge takes merge attributes from the committed start, not loose edits in the holder",
    "test_C7_unsupported_version_shape_stays_in_composed_paths":
        "real Git's own name for a version file replaced by a symbolic link reaches the prompt",
    "test_C7_clean_masked_merge_with_duplicate_member_is_in_actual_prompt":
        "real Git's three-way merge reports a doubled member as clean, and the file still goes to the builder",
    "test_C7_spaces_and_unicode_paths_are_exact":
        "paths with spaces and non-ASCII names pass exactly through real Git, the catch-up and the prompt, "
        "under either line-ending setting",
    "test_C5_merge_obligation_follows_the_same_owing_answer":
        "a field-only conflict resolved by real Git's three-way merge is followed, and the prescribed version lands",
    "test_C5_conflicted_shipped_deletion_counts_toward_owing":
        "real Git's modify/delete conflict, which leaves the base's content in the dry run, still owes a version",
}

GIT_ANSWERS = json.loads((Path(__file__).with_name("merge_obligation_git.json")).read_text(encoding="utf-8"))
SCENARIOS = GIT_ANSWERS["scenarios"]
BRANCH = "tradecraft/12-fixture"
REPO = "example/product"
MERGE_ONLY = (b"When nothing else in this dispatch asks for implementation or repairs, "
              b"the merge is this turn's whole work.")


def raw(text):
    return text.encode("utf-8", "surrogateescape")


# --- What git and GitHub said, handed back in the order they were asked ------------------------------

class Recorded:
    """Answer the composition's questions with what real Git and GitHub answered when recorded.

    Each question must be the next one recorded, so a run that asks other questions, or asks them in
    another order, fails. alter(question, answer) may change an answer, or raise, to plant a failure.
    """

    def __init__(self, scenario, root, alter=None):
        self.asked = deepcopy(SCENARIOS[scenario]["asked"])
        self.position = 0
        self.root = root
        self.alter = alter or (lambda question, answer: answer)

    def _next(self, kind, question):
        assert self.position < len(self.asked), f"asked beyond the recording: {question}"
        entry = self.asked[self.position]
        self.position += 1
        assert entry.get(kind) == question, (entry.get(kind), question)
        return entry

    def get(self, endpoint, paginate=False):
        return self.alter(endpoint, deepcopy(self._next("get", endpoint)["answer"]))

    def git(self, arguments, cwd):
        assert Path(cwd) == self.root
        question = list(arguments)
        # Temporary paths vary by run, while their role and the input bytes must match the recording.
        if question[0] == "merge-file":
            question = question[:2] + ["<ours>", "<base>", "<theirs>"]
        entry = self._next("git", question)
        if "inputs" in entry:
            assert [Path(path).read_bytes() for path in arguments[2:]] == [raw(text) for text in entry["inputs"]]
        stdout = raw(entry["stdout"]).replace(b"<root>", str(self.root).encode("utf-8"))
        answer = subprocess.CompletedProcess(list(arguments), entry["rc"], stdout, raw(entry.get("stderr", "")))
        return self.alter(question, answer)

    @property
    def finished(self):
        return self.position == len(self.asked)


def recorded_answer(scenario, *question):
    """The first recorded answer to a question beginning with question."""
    for entry in SCENARIOS[scenario]["asked"]:
        asked = entry.get("git") or [entry.get("get")]
        if asked[:len(question)] == list(question):
            return entry
    raise KeyError(question)


def tip(scenario):
    return next(entry["answer"]["object"]["sha"] for entry in SCENARIOS[scenario]["asked"]
                if "/git/ref/heads/" in entry.get("get", ""))


def compose_recorded(monkeypatch, tmp_path, scenario, rules=None, *, alter=None, stage="build",
                     continuity=None, finished=True):
    """Run the composition over a recording; return the obligation and the recording."""
    recorded = SCENARIOS[scenario]
    root = tmp_path / ("holder" if recorded["prospective"] else "implementation")
    root.mkdir(parents=True, exist_ok=True)
    answers = Recorded(scenario, root, alter)
    monkeypatch.setattr(work, "_git", answers.git)
    resolved = None if recorded["prospective"] else (root, recorded["branch"], False)
    monkeypatch.setattr(work, "resolve_implementation_root", lambda *_a, **_k: resolved)
    fixture = work.WorkState(REPO, 12, {"state": "open"}, pr={"number": 7})
    decision = work.Decision(stage, True, continuity or ("fresh" if recorded["prospective"] else "resume"),
                             "holder-named-stage")
    obligation = COMPOSE(
        fixture, decision, root, None, None, answers, recorded["rules"] if rules is None else rules)
    if finished:
        assert answers.finished, answers.asked[answers.position:]
    return obligation, answers


# Expected paths, version value and optional reason. Separate tests assert the full prompt text.
OBLIGATIONS = {
    "mixed": (["src/own"], "1.5.0", None),
    "no-declaration": (["src/own"], None, None),
    "unchanged-file": (["src/own"], None, None),
    "changed-other-member": (["src/own"], "1.3.0", None),
    "version-only": ([], "1.5.0", None),
    "new-base": (["src/own"], "2.8.0", None),
    "residual-member": (["src/own", "version.json"], "1.5.0", None),
    "masked-duplicate": (["version.json"], "1.5.0", None),
    "spaces": (sorted(["source space " + chr(0x96EA) + ".txt", "src/own"]), "1.5.0", None),
    "fresh-attributes": (["src/own"], "1.5.0", None),
    "base-ref": (["src/own"], "1.5.0", None),
    "lab-only-field-conflict": ([], "1.4.0", "not owed: field set back to the base's 1.4.0 (the change carried 1.3.0)"),
    "shipped-field-conflict": ([], "1.5.0", "owed (src/own); base changed the declared file: base 1.4.0 incremented to 1.5.0"),
    "lab-only-base-value": (["src/own"], None, None),
    "shipped-deletion": (["src/other"], "1.6.0", "owed (src/other); base changed the declared file: base 1.5.0 incremented to 1.6.0"),
    "residual-carried": (["src/own", "version.json"], "1.4.0", "not owed: field set back to the base's 1.4.0 (the change carried 1.3.0)"),
    "residual-unreadable": (["version.json"], "1.4.0", "not owed: field set back to the base's 1.4.0"),
    **{f"unsupported-{kind}": (["version.json"], "1.5.0", None)
       for kind in ("invalid-json", "delete", "mode", "add-add")},
    **{f"invalid-stage-{kind}": (["version.json"], "1.5.0", None)
       for kind in ("duplicate-member", "invalid-version", "non-object", "invalid-constant", "non-utf8")},
}


@pytest.mark.parametrize("scenario", sorted(OBLIGATIONS))
def test_composition_over_recorded_git_gives_each_scenarios_obligation(monkeypatch, tmp_path, scenario):
    obligation, _answers = compose_recorded(monkeypatch, tmp_path, scenario)
    paths, value, reason = OBLIGATIONS[scenario]
    assert obligation.pinned == tip(scenario)
    assert obligation.head == recorded_answer(scenario, "rev-parse", "--verify")["stdout"].strip()
    assert list(obligation.conflicts) == paths
    if value is None:
        assert obligation.version_adjustment is None
    else:
        assert obligation.version_adjustment["value"] == value
        assert obligation.version_adjustment["path"] == SCENARIOS[scenario]["rules"]["version"]["path"]
    if reason:
        assert obligation.version_adjustment["reason"] == reason


def test_symlinked_version_file_keeps_gits_own_name_for_the_base_side(monkeypatch, tmp_path):
    obligation, _answers = compose_recorded(monkeypatch, tmp_path, "unsupported-symlink")
    pinned = tip("unsupported-symlink")
    assert list(obligation.conflicts) == ["version.json", f"version.json~{pinned}"]
    assert obligation.version_adjustment["value"] == "1.5.0"


@pytest.mark.parametrize("scenario", ["contained", "behind-clean", "diverged-clean"])
def test_clean_dry_merge_owes_nothing(monkeypatch, tmp_path, scenario):
    obligation, _answers = compose_recorded(monkeypatch, tmp_path, scenario)
    assert obligation is None


@pytest.mark.parametrize("increment,expected", [("major", "3.0.0"), ("minor", "2.8.0"), ("patch", "2.7.10")])
def test_new_base_increments_its_own_version_by_the_declared_part(monkeypatch, tmp_path, increment, expected):
    # The pull request still names the base the catch-up pinned; the pin follows the live tip.
    stale = recorded_answer("new-base", "merge-base")["stdout"].strip()
    def collected_earlier(question, answer):
        if pull(question):
            answer["base"]["sha"] = stale
        return answer
    obligation, _answers = compose_recorded(
        monkeypatch, tmp_path, "new-base", {**RULES, "version": {**SPEC, "increment": increment}},
        alter=collected_earlier)
    assert stale != tip("new-base")
    assert obligation.pinned == tip("new-base")
    assert obligation.version_adjustment["value"] == expected


def test_base_ref_is_one_encoded_segment_and_its_remote_is_the_tracked_one(monkeypatch, tmp_path):
    obligation, answers = compose_recorded(monkeypatch, tmp_path, "base-ref")
    ref = "release/" + chr(0xE9)
    assert obligation.ref == ref and obligation.repository == REPO
    assert [entry.get("get") for entry in answers.asked if "/git/ref/" in entry.get("get", "")] == [
        "repos/example/product/git/ref/heads/release%2F%C3%A9"]
    assert ["fetch", "--no-tags", "shipping", f"refs/heads/{ref}"] in [entry.get("git") for entry in answers.asked]
    assert work._base_ref_endpoint({"repository": REPO, "ref": ref}) == "repos/example/product/git/ref/heads/release%2F%C3%A9"


def test_fresh_dry_merge_takes_attributes_from_the_start_commit(monkeypatch, tmp_path):
    obligation, answers = compose_recorded(monkeypatch, tmp_path, "fresh-attributes")
    start = obligation.head
    assert [entry["git"] for entry in answers.asked if "merge-tree" in entry.get("git", [])] == [
        [f"--attr-source={start}", "merge-tree", "--write-tree", "--no-messages", "-z", start, obligation.pinned]]
    assert work._dry_merge_command("s", "p", True) == [
        "--attr-source=s", "merge-tree", "--write-tree", "--no-messages", "-z", "s", "p"]
    assert work._dry_merge_command("s", "p", False) == ["merge-tree", "--write-tree", "--no-messages", "-z", "s", "p"]


def test_a_pull_request_github_calls_mergeable_still_owes_its_merge(monkeypatch, tmp_path):
    def cached(question, answer):
        if question == "repos/example/product/pulls/7":
            assert answer["mergeable"] is True and answer["mergeable_state"] == "clean"
        return answer
    obligation, _answers = compose_recorded(monkeypatch, tmp_path, "mixed", alter=cached)
    assert list(obligation.conflicts) == ["src/own"]


# --- Every way an input can be unreadable refuses, naming its cause ----------------------------------

def failing(question_matches, replace):
    def alter(question, answer):
        return replace(answer) if question_matches(question) else answer
    return alter


def unable(answer):
    return subprocess.CompletedProcess(answer.args, 255, answer.stdout, b"fixture unavailable")


def raises(error):
    def replace(_answer):
        raise error
    return replace


def merge_tree(question):
    return isinstance(question, list) and question[0] == "merge-tree"


def first(match):
    seen = []
    def question_matches(question):
        if match(question):
            seen.append(True)
            return len(seen) == 1
        return False
    return question_matches


def nth(match, count):
    seen = []
    def question_matches(question):
        if match(question):
            seen.append(True)
            return len(seen) == count
        return False
    return question_matches


def git_is(*prefix):
    return lambda question: isinstance(question, list) and question[:len(prefix)] == list(prefix)


def pull(question):
    return question == "repos/example/product/pulls/7"


def base_tip(question):
    return isinstance(question, str) and "/git/ref/heads/" in question


def edited(change):
    def replace(answer):
        change(answer)
        return answer
    return replace


def stdout_of(change, returncode=None):
    def replace(answer):
        return subprocess.CompletedProcess(answer.args, answer.returncode if returncode is None else returncode,
                                           change(answer.stdout), answer.stderr)
    return replace


FAILURES = {
    "metadata": (failing(pull, edited(lambda answer: answer.pop("base"))), "metadata"),
    "closed": (failing(pull, edited(lambda answer: answer.update(state="closed"))), "still-open"),
    "merged": (failing(pull, edited(lambda answer: answer.update(merged_at="2026-12-01T00:00:00Z"))), "still-open"),
    "wrong-pr-branch": (failing(pull, edited(lambda answer: answer["head"].update(ref="another-branch"))),
                        "registered repository and branch"),
    "wrong-pr-repository": (failing(pull, edited(lambda answer: answer["head"]["repo"].update(full_name="other/fork"))),
                            "registered repository and branch"),
    "base-read": (failing(base_tip, raises(work.WorkError("fixture base unreadable"))), "base unreadable"),
    "invalid-pin": (failing(base_tip, edited(lambda answer: answer["object"].update(sha="not-a-commit"))),
                    "no full revision"),
    "moved-pin": (failing(base_tip, edited(lambda answer: answer["object"].update(sha="0" * 40))), "moved during fetch"),
    "head": (failing(git_is("rev-parse", "--verify"), unable), "implementation head"),
    "fetch": (failing(git_is("fetch"), unable), "cannot fetch"),
    "fetched-head": (failing(git_is("rev-parse", "FETCH_HEAD"), unable), "verify fetched base"),
    "history": (failing(git_is("merge-base"), unable), "read merge base"),
    "base-changes": (failing(git_is("diff", "--no-renames", "--name-only"), unable), "base-side version changes"),
    "merged-changes": (failing(git_is("diff", "--no-renames", "--raw"), unable), "merged-result changes"),
    "tree": (failing(git_is("cat-file", "-e"), unable), "result tree"),
    "listing": (failing(git_is("ls-tree"), unable), "inspect committed policy"),
    "blob": (failing(first(git_is("cat-file", "blob")), unable), "policy"),
    "conflict-blob": (failing(nth(git_is("cat-file", "blob"), 3), unable), "version conflict blob"),
    "git-error": (failing(merge_tree, lambda answer: subprocess.CompletedProcess(
        answer.args, 129, answer.stdout, b"unsupported option")), "dry run failed"),
    "malformed": (failing(merge_tree, stdout_of(lambda _out: b"bad result", 1)), "dry-run tree result"),
    "unterminated-tree": (failing(merge_tree, stdout_of(lambda out: out.split(b"\0")[0], 0)), "dry-run tree result"),
    "empty-conflicts": (failing(merge_tree, stdout_of(lambda out: out.split(b"\0")[0] + b"\0")), "no affected paths"),
    "clean-with-stages": (failing(merge_tree, stdout_of(lambda out: out, 0)), "clean merge-obligation result"),
    "stage-record": (failing(merge_tree, stdout_of(lambda out: out.replace(b"100644 ", b"999999 ", 1))), "stage record"),
    "stage-terminator": (failing(merge_tree, stdout_of(lambda out: out[:-1])), "NUL terminator"),
    "duplicate-stage": (failing(merge_tree, stdout_of(lambda out: out + out.split(b"\0")[1] + b"\0")),
                        "duplicate path and stage"),
    "undecodable": (failing(merge_tree, stdout_of(lambda out: out.replace(b"src/own", b"src/\xff"))), "not UTF-8"),
    "merge-file": (failing(git_is("merge-file"), unable), "classify version conflict"),
    "merge-file-empty": (failing(git_is("merge-file"), lambda answer: subprocess.CompletedProcess(
        answer.args, 1, b"", b"fixture unusable")), "classify version conflict"),
    "timeout": (failing(merge_tree, raises(subprocess.TimeoutExpired(["git", "merge-tree"], 0.01))), "timed out"),
    "base-value": (failing(first(git_is("cat-file", "blob")), stdout_of(
        lambda _out: b'{"version":"wrong","name":"fixture"}\n')), "three integer parts"),
}


@pytest.mark.parametrize("failure", sorted(FAILURES))
def test_each_unreadable_input_refuses_naming_its_cause(monkeypatch, tmp_path, failure):
    alter, cause = FAILURES[failure]
    with pytest.raises(work.WorkError) as refused:
        compose_recorded(monkeypatch, tmp_path, "mixed", alter=alter, finished=False)
    assert not isinstance(refused.value, work._LaunchRootError)
    assert cause in str(refused.value)


def test_an_undeclarable_version_refuses_naming_the_increment(monkeypatch, tmp_path):
    with pytest.raises(work.WorkError, match="version increment"):
        compose_recorded(monkeypatch, tmp_path, "mixed", {**RULES, "version": {**SPEC, "increment": "unknown"}},
                         finished=False)


def test_a_base_without_the_declared_file_cannot_be_incremented():
    with pytest.raises(work.WorkError, match="declared base version file is unavailable"):
        work._version_decision(SPEC, paths=["src/own"], declared_field_only=False, field_conflicted=True,
                               base_content=None, base_value=None, pr_value="1.3.0", base_changed=True)
    with pytest.raises(work.WorkError, match="declared base version file is unavailable"):
        work._version_decision(SPEC, paths=[], declared_field_only=False, field_conflicted=True,
                               base_content=None, base_value=None, pr_value="1.3.0", base_changed=None)
    assert work._declared_base(None, SPEC) == (None, None)


def test_composition_needs_github_the_policy_and_one_pull_request():
    with pytest.raises(work.WorkError, match="GitHub and policy context"):
        work._obligation_number({"number": 7}, False)
    for number in (None, "7", True):
        with pytest.raises(work.WorkError, match="one implementing pull request"):
            work._obligation_number({"number": number}, True)
    assert work._obligation_number({"number": 7}, True) == 7


def test_a_prospective_build_skips_the_branch_check_but_not_the_state_check():
    current = deepcopy(recorded_answer("mixed", "repos/example/product/pulls/7")["answer"])
    current["head"]["ref"] = "anything"
    assert work._obligation_base(current, "e", 7, REPO, None, True)["ref"] == "main"
    with pytest.raises(work.WorkError, match="registered repository and branch"):
        work._obligation_base(current, "e", 7, REPO, BRANCH, False)
    for change in ({"number": 8}, {"state": "closed"}, {"merged": True}):
        with pytest.raises(work.WorkError, match="still-open"):
            work._obligation_base({**current, **change}, "e", 7, REPO, None, True)


def test_a_pinned_base_must_be_whole_and_be_what_was_fetched():
    assert work._pinned_revision({"object": {"sha": "a" * 40}}, "e", "merge obligation") == "a" * 40
    assert work._pinned_revision({"object": {"sha": "b" * 64}}, "e", "catch-up") == "b" * 64
    for sha in ("a" * 39, "A" * 41, None, 7):
        with pytest.raises(work.WorkError, match="catch-up base has no full revision"):
            work._pinned_revision({"object": {"sha": sha}}, "e", "catch-up")
    work._fetched_base("a" * 40, "a" * 40, "catch-up")
    with pytest.raises(work.WorkError, match="catch-up base moved during fetch; reread and retry"):
        work._fetched_base("b" * 40, "a" * 40, "catch-up")


# --- The dry merge's listing, read from what real Git printed ----------------------------------------

def dry_merge_output(scenario):
    entry = recorded_answer(scenario, "merge-tree") if not SCENARIOS[scenario]["prospective"] else next(
        entry for entry in SCENARIOS[scenario]["asked"] if "merge-tree" in entry.get("git", []))
    return subprocess.CompletedProcess(entry["git"], entry["rc"], raw(entry["stdout"]), b"")


def test_a_dry_merge_listing_names_each_conflicted_path_and_stage():
    tree, stages = work._dry_merge_tree(dry_merge_output("spaces"))
    conflicts = work._dry_merge_conflicts(1, stages)
    assert re.fullmatch("[0-9a-f]{40}", tree)
    assert sorted(conflicts) == sorted(["source space " + chr(0x96EA) + ".txt", "src/own", "a space " + chr(0x96EA) + ".json"])
    assert set(conflicts["src/own"]) == {1, 2, 3}
    assert all(mode == "100644" and re.fullmatch("[0-9a-f]{40}", oid)
               for stages in conflicts.values() for mode, oid in stages.values())


def test_a_clean_dry_merge_names_a_tree_and_no_stage():
    tree, stages = work._dry_merge_tree(dry_merge_output("diverged-clean"))
    assert stages == b"" and work._dry_merge_conflicts(0, stages) is None


def test_a_modify_delete_lists_no_stage_for_the_deleted_side():
    _tree, stages = work._dry_merge_tree(dry_merge_output("shipped-deletion"))
    conflicts = work._dry_merge_conflicts(1, stages)
    assert set(conflicts["src/other"]) == {1, 3}


def test_conflict_stage_records_are_read_strictly():
    oid = "a" * 40
    assert work._conflict_stages(b"") == {}
    assert work._conflict_stages(f"100755 {oid} 2\tp q\0".encode()) == {"p q": {2: ("100755", oid)}}
    for content, message in (
            (f"100644 {oid} 1\tp".encode(), "NUL terminator"),
            (f"100644 {oid} 4\tp\0".encode(), "stage record"),
            (f"100644 {oid[:-1]} 1\tp\0".encode(), "stage record"),
            (f"10064 {oid} 1\tp\0".encode(), "stage record"),
            (f"100644 {oid} 1\t\0".encode(), "stage record"),
            (f"100644 {oid} 1 p\0".encode(), "stage record"),
            (f"100644 {oid} 1\tp".encode() + b"\0" + f"100644 {oid} 1\tp".encode() + b"\0",
             "duplicate path and stage"),
            (f"100644 {oid} 1\t".encode() + b"\xff\0", "not UTF-8")):
        with pytest.raises(work.WorkError, match=message):
            work._conflict_stages(content)


# --- What a conflict in the declared version file amounts to -----------------------------------------

OID = {1: "1" * 40, 2: "2" * 40, 3: "3" * 40}


def stages(mode="100644", present=(1, 2, 3), modes=None):
    return {stage: ((modes or {}).get(stage, mode), OID[stage]) for stage in present}


@pytest.mark.parametrize("shape", [stages(present=(2, 3)), stages(present=(1, 2)), stages(mode="120000"),
                                   stages(modes={3: "100755"}), stages(mode="160000")])
def test_a_replacement_or_mode_change_stays_with_the_builder(shape):
    with pytest.raises(work._VersionConflict, match="replacement or mode change"):
        work._version_conflict_shape(shape)


def test_an_executable_version_file_is_still_a_field_conflict():
    work._version_conflict_shape(stages(mode="100755"))


@pytest.mark.parametrize("content", INVALID_VERSION_STAGES)
@pytest.mark.parametrize("stage", [1, 2, 3])
def test_a_stage_that_is_not_the_declared_document_stays_with_the_builder(content, stage):
    with pytest.raises(work._VersionConflict, match="unsupported JSON"):
        work._version_stage_document(SPEC, stage, content)


def test_each_stage_gets_a_placeholder_and_only_the_pull_request_side_reports_its_field():
    document = b'{"version":"1.3.0","name":"own"}\n'
    assert work._version_stage_document(SPEC, 2, document) == (b'{"version":"0.0.0","name":"own"}\n', "1.3.0")
    assert work._version_stage_document(SPEC, 1, document) == (b'{"version":"0.0.0","name":"own"}\n', None)
    assert work._version_stage_document(SPEC, 3, document)[1] is None


def merge_file(returncode, stdout, stderr=b""):
    return subprocess.CompletedProcess(["git", "merge-file"], returncode, stdout, stderr)


def test_a_clean_three_way_merge_takes_the_bases_value_or_else_the_pull_requests():
    merged = merge_file(0, b'{"version":"0.0.0","name":"own"}\n')
    assert work._version_merge_result(merged, SPEC, "1.4.0", "1.3.0") == b'{"version":"1.4.0","name":"own"}\n'
    assert work._version_merge_result(merged, SPEC, None, "1.3.0") == b'{"version":"1.3.0","name":"own"}\n'


def test_a_three_way_merge_that_conflicts_or_fails_is_not_resolved():
    with pytest.raises(work._VersionConflict, match="outside the declared field"):
        work._version_merge_result(merge_file(1, b"<<<<<<<\n"), SPEC, "1.4.0", "1.3.0")
    with pytest.raises(work._VersionConflict, match="outside the declared field"):
        work._version_merge_result(merge_file(127, b"<<<<<<<\n"), SPEC, "1.4.0", "1.3.0")
    for returncode, stdout in ((1, b""), (128, b"x"), (255, b"x"), (-1, b"x")):
        with pytest.raises(work.WorkError, match="cannot classify version conflict: fixture") as refused:
            work._version_merge_result(merge_file(returncode, stdout, b"fixture"), SPEC, "1.4.0", "1.3.0")
        assert not isinstance(refused.value, work._VersionConflict)


def test_a_clean_merge_with_a_doubled_member_is_not_resolved():
    masked = raw(recorded_answer("masked-duplicate", "merge-file")["stdout"])
    assert masked.count(b'"homepage"') == 2
    with pytest.raises(work._VersionConflict, match="invalid resolved version content"):
        work._version_merge_result(merge_file(0, masked), SPEC, "1.4.0", "1.3.0")


def test_the_side_field_is_none_where_the_side_cannot_be_read():
    assert work._side_field(SPEC, b'{"version":"1.3.0"}\n') == "1.3.0"
    for content in (None, b"invalid JSON\n", b"\xff\n", b'{"version":false}\n', b"[]\n"):
        assert work._side_field(SPEC, content) is None


def test_the_declared_base_is_read_strictly():
    assert work._declared_base(b'{"version":"1.4.0"}\n', SPEC) == (b'{"version":"1.4.0"}\n', "1.4.0")
    for content in (b'{"version":"wrong"}\n', b"\xff", b"[]"):
        with pytest.raises(work.WorkError, match="declared base version is unreadable"):
            work._declared_base(content, SPEC)


def test_a_listed_blob_is_one_blob_at_exactly_that_path():
    oid = "a" * 40
    assert work._listed_blob(b"", "version.json") is None
    assert work._listed_blob(f"100644 blob {oid}\tversion.json\0".encode(), "version.json") == oid
    for listing, message in ((f"100644 blob {oid}\ta".encode() + b"\0" + f"100644 blob {oid}\tb".encode() + b"\0",
                              "ambiguous"),
                             (f"040000 tree {oid}\tversion.json\0".encode(), "not a blob"),
                             (f"100644 blob {oid} version.json\0".encode(), "not a blob"),
                             (f"100644 blob {oid}\tother.json\0".encode(), "another path")):
        with pytest.raises(work.WorkError, match=message):
            work._listed_blob(listing, "version.json")


# --- What the version owes after the merge -----------------------------------------------------------

def test_merged_change_records_read_like_githubs_file_list():
    listing = raw(recorded_answer("unsupported-symlink", "diff", "--no-renames", "--raw")["stdout"])
    pinned = tip("unsupported-symlink")
    assert work._merged_change_records(listing) == [
        {"status": "modified", "filename": "src/own", "previous_filename": None},
        {"status": "changed", "filename": "version.json", "previous_filename": None},
        {"status": "added", "filename": f"version.json~{pinned}", "previous_filename": None}]
    mode = b":100644 100755 aaaaaaa aaaaaaa M\0x\0:100644 100644 a b D\0gone\0"
    assert [record["status"] for record in work._merged_change_records(mode)] == ["changed", "removed"]
    assert work._merged_change_records(b"") == []
    for listing in (b":100644 100644 a b M\0x", b":100644 100644 a b R100\0x\0", b"100644 100644 a b M\0x\0",
                    b":100644 100644 a b M\0\0", b":100644 100644 a b M\0\xff\0", b":100644 a b M\0x\0"):
        with pytest.raises(work.WorkError):
            work._merged_change_records(listing)


def test_a_path_left_to_the_builder_counts_as_changed_even_where_the_tree_shows_no_change():
    records = [{"status": "modified", "filename": "src/own", "previous_filename": None}]
    assert work._owing_records(records, ("src/own", "src/other", "a")) == records + [
        {"status": "changed", "filename": "a", "previous_filename": None},
        {"status": "changed", "filename": "src/other", "previous_filename": None}]


def record(name, status="modified"):
    return {"status": status, "filename": name, "previous_filename": None}


def test_owing_asks_for_the_field_check_only_when_the_declared_file_alone_was_modified():
    assert work._version_owing([record("src/own")], SPEC, RULES, None) == (["src/own"], False)
    assert work._version_owing([record("version.json")], SPEC, RULES, None) is None
    assert work._version_owing([record("version.json")], SPEC, RULES, True) == ([], True)
    assert work._version_owing([record("version.json")], SPEC, RULES, False) == (["version.json"], False)
    assert work._version_owing([record("version.json", "changed")], SPEC, RULES, None) == (["version.json"], False)
    assert work._version_owing([record("version.json"), record("lib/x")], SPEC, LAB_RULES, None) is None
    assert work._version_owing([record("src/own")], SPEC, LAB_RULES, None) == ([], False)


def test_the_field_check_reads_only_what_differs_beyond_the_field():
    base = b'{"version":"1.4.0","name":"fixture"}\n'
    assert work._field_only(base, b'{"version":"0.0.0","name":"fixture"}\n', SPEC) is True
    assert work._field_only(base, b'{"version":"1.4.0","name":"other"}\n', SPEC) is False
    for after in (None, work.WorkError("unreadable"), OSError("gone"), b"invalid JSON\n"):
        assert work._field_only(base, after, SPEC) is False
    assert work._field_only(None, base, SPEC) is False


def test_the_carried_field_is_read_from_the_merged_file_or_its_read_fails():
    assert work._carried_field(SPEC, b'{"version":"1.3.0"}\n') == "1.3.0"
    assert work._carried_field(SPEC, None) is None
    assert work._carried_field(SPEC, b"invalid JSON\n") is None
    with pytest.raises(work.WorkError, match="unreadable"):
        work._carried_field(SPEC, work.WorkError("unreadable"))


BASE_DOCUMENT = b'{"version":"1.4.0","name":"fixture"}\n'


def decided(**values):
    arguments = {"paths": [], "declared_field_only": False, "field_conflicted": False,
                 "base_content": BASE_DOCUMENT, "base_value": "1.4.0", "pr_value": "1.4.0", "base_changed": None}
    arguments.update(values)
    return work._version_decision(SPEC, **arguments)


def test_an_owed_version_is_the_bases_incremented_when_the_base_changed_the_file():
    decision = decided(paths=["src/own"], base_changed=True, pr_value="1.3.0")
    assert decision["value"] == "1.5.0" and decision["owed"] is True
    assert decision["reason"] == "owed (src/own); base changed the declared file: base 1.4.0 incremented to 1.5.0"
    for increment, expected in (("major", "2.0.0"), ("patch", "1.4.1")):
        assert work._version_decision({**SPEC, "increment": increment}, paths=["a", "b"], declared_field_only=False,
                                      field_conflicted=False, base_content=BASE_DOCUMENT, base_value="1.4.0",
                                      pr_value=None, base_changed=True)["value"] == expected


def test_an_owed_version_is_left_to_the_report_when_the_base_did_not_change_the_file():
    decision = decided(paths=["src/own", "version.json"], base_changed=False, pr_value="1.3.0")
    assert decision["value"] is None and decision["owed"] is True
    assert decision["reason"] == ("owed (src/own, version.json); base did not change the declared file: "
                                  "the change's version 1.3.0 is kept for the report to judge")
    assert decided(paths=["src/own"], base_changed=False, pr_value=None)["reason"].endswith(
        "the change's version is kept for the report to judge")


def test_a_version_not_owed_is_set_back_to_the_bases():
    decision = decided(pr_value="1.3.0")
    assert decision["value"] == "1.4.0" and decision["owed"] is False
    assert decision["reason"] == "not owed: field set back to the base's 1.4.0 (the change carried 1.3.0)"
    conflicted = decided(field_conflicted=True, pr_value=None)
    assert conflicted["value"] == "1.4.0" and conflicted["reason"] == "not owed: field set back to the base's 1.4.0"
    assert decided(field_conflicted=True, pr_value="1.4.0")["value"] == "1.4.0"


def test_a_version_already_the_bases_needs_nothing():
    decision = decided()
    assert decision["value"] is None and decision["reason"] == "not owed: field already holds the base's 1.4.0"
    assert set(decision) == {"owed", "paths", "declared_field_only", "field_conflicted",
                             "base_value", "pr_value", "value", "reason"}


def answering(monkeypatch, answers):
    """Hand _git a stand-in that answers each question by its first words, and record what was asked."""
    asked = []
    def git(arguments, cwd):
        asked.append(list(arguments))
        for prefix, (returncode, stdout) in answers.items():
            if tuple(arguments[:len(prefix)]) == prefix:
                return subprocess.CompletedProcess(arguments, returncode, stdout, b"fixture" if returncode else b"")
        pytest.fail(f"asked {arguments}")
    monkeypatch.setattr(work, "_git", git)
    return asked


MERGED_OID = "b" * 40
FIELD_ONLY_CHANGE = {
    ("diff", "--no-renames", "--raw"): (0, b":100644 100644 aaaaaaa bbbbbbb M\0version.json\0"),
    ("ls-tree",): (0, f"100644 blob {MERGED_OID}\tversion.json".encode() + b"\0"),
    ("cat-file", "blob"): (0, b'{"version":"1.3.0","name":"fixture"}\n'),
}


def test_the_merged_declared_file_is_read_once_when_the_count_turns_on_its_field(monkeypatch):
    asked = answering(monkeypatch, FIELD_ONLY_CHANGE)
    decision = work._merge_version_decision(Path("root"), "s", "p", SPEC, RULES, merged="t",
                                            base=(BASE_DOCUMENT, "1.4.0"))
    assert [question[:2] for question in asked] == [["diff", "--no-renames"], ["ls-tree", "-z"], ["cat-file", "blob"]]
    assert asked[1][3] == "t"
    assert decision["declared_field_only"] is True and decision["paths"] == [] and decision["owed"] is False
    assert decision["pr_value"] == "1.3.0" and decision["value"] == "1.4.0"


def test_an_unreadable_merged_file_refuses_unless_the_field_conflicted(monkeypatch):
    unreadable = {**FIELD_ONLY_CHANGE, ("ls-tree",): (128, b"")}
    answering(monkeypatch, unreadable)
    with pytest.raises(work.WorkError, match="cannot inspect committed policy version.json"):
        work._merge_version_decision(Path("root"), "s", "p", SPEC, RULES, merged="t", base=(BASE_DOCUMENT, "1.4.0"))
    asked = answering(monkeypatch, {**unreadable, ("merge-base",): (0, b"m\n"),
                                    ("diff", "--no-renames", "--name-only"): (0, b"version.json\0")})
    decision = work._merge_version_decision(Path("root"), "s", "p", SPEC, RULES, merged="t", field_conflicted=True,
                                            pr_value="1.3.0", base=(BASE_DOCUMENT, "1.4.0"))
    assert decision["paths"] == ["version.json"] and decision["value"] == "1.5.0"
    assert [question[0] for question in asked] == ["diff", "ls-tree", "merge-base", "diff"]


def test_a_resolved_field_conflict_reads_no_merged_file(monkeypatch):
    asked = answering(monkeypatch, FIELD_ONLY_CHANGE)
    decision = work._merge_version_decision(
        Path("root"), "s", "p", SPEC, RULES, merged="t", field_conflicted=True, pr_value="1.3.0",
        declared_override=b'{"version":"1.4.0","name":"fixture"}\n', base=(BASE_DOCUMENT, "1.4.0"))
    assert [question[0] for question in asked] == ["diff"]
    assert decision["declared_field_only"] is True and decision["value"] == "1.4.0"
    assert decision["reason"] == "not owed: field set back to the base's 1.4.0 (the change carried 1.3.0)"


def test_the_declared_base_is_read_when_it_is_not_handed_on(monkeypatch):
    asked = answering(monkeypatch, {("ls-tree",): (0, b""), ("diff", "--no-renames", "--raw"): (0, b"")})
    decision = work._merge_version_decision(Path("root"), "s", "pinned", SPEC, RULES, merged="t")
    assert asked[0][:4] == ["ls-tree", "-z", "--full-tree", "pinned"]
    assert decision["base_value"] is None and decision["value"] is None


def test_no_declaration_decides_nothing():
    assert work._merge_version_decision(Path("unused"), "s", "p", None, RULES, merged="t") is None


def test_the_adjustment_carries_the_declaration_and_the_decision():
    decision = decided(paths=["src/own"], base_changed=True)
    assert work._obligation_adjustment(SPEC, decision) == {
        **SPEC, "value": "1.5.0", "owed": True, "reason": decision["reason"]}
    assert work._obligation_adjustment(SPEC, decided()) is None
    assert work._obligation_adjustment(None, None) is None


def test_a_resolved_field_conflict_leaves_the_version_file_off_the_builders_list():
    conflicts = {"src/own": {}, "version.json": {}}
    assert work._obligation_conflicts(conflicts, SPEC, True) == ("src/own",)
    assert work._obligation_conflicts(conflicts, SPEC, False) == ("src/own", "version.json")
    assert work._obligation_conflicts(conflicts, None, True) == ("src/own", "version.json")


# --- The root, the registration and the resume bundle -------------------------------------------------

def test_only_a_fresh_build_may_compose_for_a_root_not_yet_created():
    assert work._obligation_prospective(None, "build", "fresh", REPO, 12) is True
    assert work._obligation_prospective(("r", "b", False), "build", "resume", REPO, 12) is False
    for stage, continuity in (("build", "resume"), ("review-disposition", "fresh")):
        with pytest.raises(work.WorkError, match="no active implementation registration matches example/product#12"):
            work._obligation_prospective(None, stage, continuity, REPO, 12)


def test_a_resume_bundle_must_name_this_root_branch_and_pull_request():
    work._obligation_lineage({}, None, BRANCH, 7)
    work._obligation_lineage({"lineage_branch": BRANCH, "lineage_pull_request": 7}, True, BRANCH, 7)
    work._obligation_lineage({"lineage_branch": "other"}, True, None, 7)
    for request, matches, message in (({}, False, "implementation root"),
                                      ({"lineage_branch": "other"}, True, "implementation branch"),
                                      ({"lineage_pull_request": 8}, True, "implementing pull request")):
        with pytest.raises(work.WorkError, match=f"resume bundle belongs to a different {message}"):
            work._obligation_lineage(request, matches, BRANCH, 7)


@pytest.mark.parametrize("problem", ["missing", "lineage", "registration"])
def test_a_wrong_registration_is_refused_before_github_or_the_base_is_asked(monkeypatch, tmp_path, problem):
    root = tmp_path / "implementation"
    root.mkdir()
    def resolved(*_a, **_k):
        if problem == "registration":
            raise work.WorkError("registered implementation branch mismatch")
        return None if problem == "missing" else (root, BRANCH, False)
    monkeypatch.setattr(work, "resolve_implementation_root", resolved)
    monkeypatch.setattr(work, "_pin_merge_base", lambda *_a: pytest.fail("invalid root probed base"))
    monkeypatch.setattr(work, "_git", lambda *_a: pytest.fail("invalid root asked git"))
    github = Answers({})
    fixture = work.WorkState(REPO, 12, {"state": "open"}, pr={"number": 7})
    # A resume bundle recorded for another root.
    bundle = type("Bundle", (), {"request": {"root": str(tmp_path)}})() if problem == "lineage" else None
    with pytest.raises(work._LaunchRootError):
        work._compose_merge_obligation(fixture, work.Decision("build", True, "resume", "holder-named-stage"),
                                       tmp_path, None, bundle, github, RULES)
    assert github.reads == []


def test_resolution_refuses_another_holders_or_another_branchs_registration(monkeypatch, tmp_path):
    holder, other, implementation = tmp_path / "holder", tmp_path / "other", tmp_path / "implementation"
    for folder in (holder, other, implementation):
        folder.mkdir()
    row = {"root": str(implementation), "holder_root": str(other), "branch": BRANCH}
    with pytest.raises(work.WorkError, match="belongs to another holder root"):
        work._validate_implementation_row(row, holder)
    monkeypatch.setattr(work, "_git_top_level", lambda root, _purpose: Path(root))
    monkeypatch.setattr(work, "_attached_branch", lambda _root: "another-branch")
    with pytest.raises(work.WorkError, match=f"branch mismatch: expected {BRANCH}, found another-branch"):
        work._validate_implementation_row({**row, "holder_root": str(holder)}, holder)


def test_a_legacy_registration_resolves_without_migration(monkeypatch, tmp_path):
    holder = tmp_path / "holder"
    implementation = tmp_path / "implementation"
    holder.mkdir()
    implementation.mkdir()
    registry = tmp_path / "registry.json"
    row = {"repository": REPO, "issue": 12, "root": str(implementation), "active": True}
    original = json.dumps({"schema_version": 1, "worktrees": [row]}).encode("utf-8")
    registry.write_bytes(original)
    monkeypatch.setattr(work, "registry_path", lambda: registry)
    monkeypatch.setattr(work, "_git_top_level", lambda root, _purpose: root)
    monkeypatch.setattr(work, "_attached_branch", lambda _root: BRANCH)
    monkeypatch.setattr(work, "_git_common_directory", lambda _root: holder / ".git")

    resolved = work.resolve_implementation_root(holder, REPO, 12, None, migrate=False)

    assert resolved == (implementation.resolve(), BRANCH, True)
    assert registry.read_bytes() == original


# --- The obligation in the stage's prompt, with the composition handed in as a value -----------------

class Answers:
    """A stand-in for GitHub that answers each endpoint from a value and records what was read."""

    def __init__(self, answers):
        self.answers = answers
        self.reads = []

    def get(self, endpoint, paginate=False):
        self.reads.append(endpoint)
        if endpoint not in self.answers:
            raise work.WorkError(f"fixture has no answer for {endpoint}")
        answer = self.answers[endpoint]
        if isinstance(answer, Exception):
            raise answer
        return deepcopy(answer)


HEAD_SHA, BASE_SHA, PINNED, LATER = "1" * 40, "2" * 40, "3" * 40, "4" * 40


def contents(text):
    return {"type": "file", "encoding": "base64", "content": base64.b64encode(text.encode("utf-8")).decode()}


def github_at(pinned, version="1.4.0"):
    return {
        "repos/example/product/pulls/7": {
            "number": 7, "state": "open", "draft": True, "mergeable": True, "mergeable_state": "clean",
            "head": {"sha": HEAD_SHA, "ref": BRANCH, "repo": {"full_name": REPO}},
            "base": {"sha": BASE_SHA, "ref": "main", "repo": {"id": 1, "full_name": REPO}}},
        "repos/example/product/git/ref/heads/main": {"object": {"sha": pinned}},
        f"repos/example/product/contents/version.json?ref={pinned}":
            contents('{"version":"' + version + '","name":"fixture"}\n'),
    }


def obligation_value(pinned=PINNED, conflicts=("src/own",), value="1.5.0", reason=None):
    adjustment = None if value is None else {**SPEC, "value": value, "owed": True, "reason": reason}
    return work.MergeObligation(HEAD_SHA, REPO, "main", pinned, tuple(conflicts), adjustment)


@pytest.fixture
def staged(tmp_path, monkeypatch):
    """`launch`'s entrance, with the root, the composition and GitHub handed in as values."""
    root = tmp_path / "implementation"
    root.mkdir()
    brief = AFFIRMED + "\nAFFIRMED SENTINEL"
    artifact = ("<!-- tradecraft:artifact:v1 status=settled route=unobtainable -->\n"
        + "\n".join("> " + line for line in brief.splitlines())
        + "\nThe artifact describes the complete implementation decisions and their executable acceptance criteria.\n")
    fixture = state(brief, ARTIFACT, artifact, HOLDER + "\nREADING SENTINEL", pr=True)
    github = Answers(github_at(PINNED))
    fixture.pr = github.get("repos/example/product/pulls/7")
    fixture.files = [{"filename": "src/own", "status": "modified"}]
    fixture.pr["changed_files"] = 1
    fixture.changed_paths = ["src/own"]
    fixture.record_root = tmp_path / "records"
    dispatch_bundle(fixture.record_root)
    request_path = fixture.record_root / "build" / "result.md.request.json"
    request = json.loads(request_path.read_bytes())
    request.update(root=str(root), lineage_branch=BRANCH, lineage_pull_request=7)
    request_path.write_bytes(json.dumps(request).encode("utf-8"))
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, explicit=None: [f"--{vendor}", "fixture"])
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: (root, BRANCH, False))
    monkeypatch.setattr(work, "_attached_branch", lambda _root: BRANCH)
    monkeypatch.setattr(work, "_evaluate_reach", lambda fixture_state: setattr(fixture_state, "reach", {
        "schema_version": 1, "state": "not-due", "turns": [], "current_head": work._head_sha(fixture_state)}))
    composed = [obligation_value()]
    monkeypatch.setattr(work, "_compose_merge_obligation", lambda *_a, **_k: composed[0])
    inputs = []

    def capture(command, **kwargs):
        assert Path(command[1]).name == "dispatch_implementer.py"
        prompt = Path(command[command.index("--dispatch") + 1]).read_bytes()
        context = Path(command[command.index("--context") + 1]).read_bytes()
        metadata = json.loads(Path(command[command.index("--lifecycle-input") + 1]).read_bytes())
        inputs.append({"prompt": prompt, "effective": context + b"\n\n" + prompt,
                       "metadata": metadata, "command": command})
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(work, "_recipient_run", capture)

    def compose(stage="build", *, rules=RULES, dispatch=None, continuity="resume"):
        decision = work.Decision(stage, True, continuity, "holder-named-stage")
        assert work.execute_stage(fixture, decision, tmp_path, None, "holder-id",
            transport=github, rules=rules, dispatch_path=dispatch,
            floor_command="python exact-fixture-floor.py") == 0
        return inputs[-1] if inputs else None

    return {"root": root, "fixture": fixture, "github": github, "inputs": inputs, "compose": compose,
            "composed": composed}


@pytest.mark.parametrize("stage", ["build", "review-disposition"])
def test_the_composed_obligation_leads_the_launched_prompt(staged, stage):
    record = staged["compose"](stage)
    assert_obligation(record, PINNED, ["src/own"])
    assert b"target 1.5.0" in record["prompt"]


@pytest.mark.parametrize("scenario,reason", [
    ("lab-only-field-conflict", "Reason: not owed: field set back to the base's 1.4.0 (the change carried 1.3.0)."),
    ("residual-unreadable", "Reason: not owed: field set back to the base's 1.4.0."),
    ("shipped-field-conflict", "Reason: owed (src/own); base changed the declared file: base 1.4.0 incremented to 1.5.0."),
])
def test_the_composed_obligation_carries_its_reason_whether_or_not_a_version_is_owed(
        staged, monkeypatch, tmp_path, scenario, reason):
    obligation, _answers = compose_recorded(monkeypatch, tmp_path / "composed", scenario)
    paths, value, _reason = OBLIGATIONS[scenario]
    staged["composed"][0] = obligation
    staged["github"].answers.update(github_at(obligation.pinned))
    record = staged["compose"](rules=SCENARIOS[scenario]["rules"])
    prompt = record["prompt"].decode("utf-8")
    assert_obligation(record, obligation.pinned, paths, value)
    assert reason + "\n" in prompt
    assert f"prescribed version value {value} governs the merge commit ({reason[len('Reason: '):-1]})" in prompt


def test_an_obligation_without_an_adjustment_names_no_reason_and_prescribes_nothing(staged, monkeypatch, tmp_path):
    obligation, _answers = compose_recorded(monkeypatch, tmp_path / "composed", "lab-only-base-value")
    staged["composed"][0] = obligation
    staged["github"].answers.update(github_at(obligation.pinned))
    record = staged["compose"](rules=SCENARIOS["lab-only-base-value"]["rules"])
    prompt = record["prompt"].decode("utf-8")
    assert_obligation(record, obligation.pinned, ["src/own"], None)
    assert "Reason:" not in prompt and "governs the merge" not in prompt


def test_the_obligation_text_gives_a_not_owed_reason_too():
    adjustment = {**SPEC, "value": "1.4.0", "owed": False,
                  "reason": "not owed: field set back to the base's 1.4.0 (the change carried 1.3.0)"}
    text = work.MergeObligation(HEAD_SHA, REPO, "main", PINNED, (), adjustment).prompt(BRANCH)
    assert ("Set \"version.json\"'s top-level JSON field \"version\" to \"1.4.0\" in this merge.\n"
            "Reason: not owed: field set back to the base's 1.4.0 (the change carried 1.3.0).\n") in text


@pytest.mark.parametrize("stage", ["build", "review-disposition"])
def test_no_obligation_leaves_no_merge_in_the_prompt(staged, stage):
    staged["composed"][0] = None
    record = staged["compose"](stage)
    for absent in (b"Merge obligation:", b"git merge --no-commit", b"Declared version adjustment:",
                   b"Persist-changes script (absolute path):", MERGE_ONLY):
        assert absent not in record["prompt"]


def test_a_version_only_obligation_names_no_builder_path(staged):
    staged["composed"][0] = obligation_value(conflicts=())
    record = staged["compose"]()
    assert_obligation(record, PINNED, [])
    assert b"None: no conflicts outside the declared field." in record["prompt"]


@pytest.mark.parametrize("stage,continuity", [("build", "resume"), ("build", "fresh"),
                                              ("review-disposition", "resume")])
def test_a_refused_composition_launches_nothing_and_creates_no_root(staged, monkeypatch, capsys, stage, continuity):
    def refuse(*_a, **_k):
        raise work.WorkError("cannot fetch merge obligation base: fixture unavailable")
    monkeypatch.setattr(work, "_compose_merge_obligation", refuse)
    monkeypatch.setattr(work, "_stage_root", lambda *_a, **_k: pytest.fail("refusal created a root"))
    assert staged["compose"](stage, continuity=continuity) is None
    report = json.loads(capsys.readouterr().out)
    assert report["stage"] == stage and report["dispatch"] is False and report["status"] == "refused"
    assert report["reason"] == f"stage-input-invalid-for-{stage}"
    assert "cannot fetch merge obligation base" in report["detail"]
    assert not staged["inputs"]


def test_a_refused_root_is_reported_as_an_unproved_root(staged, monkeypatch, capsys):
    def refuse(*_a, **_k):
        raise work._LaunchRootError("registered implementation branch mismatch")
    monkeypatch.setattr(work, "_compose_merge_obligation", refuse)
    assert staged["compose"]() is None
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "implementation-root-unproved-for-build" and report["dispatch"] is False
    assert not staged["inputs"]


def test_the_first_composition_never_migrates_a_legacy_registration(staged, monkeypatch, capsys, tmp_path):
    calls = []
    def resolve(*_a, **kwargs):
        calls.append(kwargs.get("migrate", True))
        return staged["root"], BRANCH, False
    monkeypatch.setattr(work, "resolve_implementation_root", resolve)
    monkeypatch.setattr(work, "_compose_merge_obligation", COMPOSE)
    answers = Recorded("mixed", staged["root"], failing(base_tip, raises(work.WorkError("base unreadable"))))
    monkeypatch.setattr(work, "_git", answers.git)
    staged["github"].answers = {}
    monkeypatch.setattr(staged["github"], "get", answers.get)
    monkeypatch.setattr(work, "_stage_root", lambda *_a, **_k: pytest.fail("refusal resolved the stage root"))
    assert staged["compose"]() is None
    assert "base unreadable" in json.loads(capsys.readouterr().out)["detail"]
    assert calls == [False]


# Keep the real composition available when the stage fixture replaces its entry point.
COMPOSE = work._compose_merge_obligation


@pytest.mark.parametrize("stage", ["build", "review-disposition", "floor"])
def test_C10_a_holders_dispatch_passes_through_untouched_without_a_probe(staged, tmp_path, monkeypatch, stage):
    monkeypatch.setattr(work, "_compose_merge_obligation", lambda *_a, **_k: pytest.fail("excluded route probed merge"))
    monkeypatch.setattr(staged["github"], "get", lambda *_a, **_k: pytest.fail("unavailable base consulted"))
    dispatch = tmp_path / "holder-dispatch.txt"
    supplied = ('  Holder merge obligation: merge my pinned commit.\r\n\r\n' + chr(0x96EA) + '  \r\n').encode("utf-8")
    dispatch.write_bytes(supplied)
    assert staged["compose"](stage, dispatch=dispatch)["prompt"] == supplied


def test_C10_the_floor_names_the_base_and_its_target_but_owes_no_merge(staged, monkeypatch):
    monkeypatch.setattr(work, "_compose_merge_obligation", lambda *_a, **_k: pytest.fail("floor probed merge"))
    prompt = staged["compose"]("floor")["prompt"]
    assert b"python exact-fixture-floor.py" in prompt
    assert b"READING SENTINEL" in prompt and b"AFFIRMED SENTINEL" in prompt
    assert b"Merge obligation:" not in prompt
    assert f"actual PR base tip example/product:main at {PINNED}".encode() in prompt
    assert b"target 1.5.0" in prompt
    assert "repos/example/product/git/ref/heads/main" in staged["github"].reads
    assert f"repos/example/product/contents/version.json?ref={PINNED}" in staged["github"].reads


def test_C10_declared_floor_refuses_an_unreadable_target_before_launch(staged, monkeypatch, capsys):
    staged["github"].answers[f"repos/example/product/contents/version.json?ref={PINNED}"] = work.WorkError(
        "fixture base version unavailable")
    monkeypatch.setattr(work, "_compose_merge_obligation", lambda *_a, **_k: pytest.fail("floor probed merge"))
    assert staged["compose"]("floor") is None
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "stage-input-invalid-for-floor" and report["dispatch"] is False
    assert "fixture base version unavailable" in report["detail"]
    assert report["version_obligation"]["status"] == "unverifiable"
    assert report["version_obligation"]["base"]["sha"] == PINNED
    assert report["version_obligation"]["target"] is None
    assert staged["inputs"] == []


def test_C10_undeclared_floor_keeps_no_base_prerequisite(staged, monkeypatch):
    monkeypatch.setattr(work, "_compose_merge_obligation", lambda *_a, **_k: pytest.fail("floor probed merge"))
    monkeypatch.setattr(staged["github"], "get", lambda *_a, **_k: pytest.fail("undeclared floor consulted base"))
    prompt = staged["compose"]("floor", rules={key: value for key, value in RULES.items() if key != "version"})["prompt"]
    assert b"python exact-fixture-floor.py" in prompt
    assert b"Conditional version obligation:" not in prompt and b"Merge obligation:" not in prompt


def test_C11_legacy_recomposition_retains_the_final_obligation_and_sources(staged, monkeypatch):
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: (staged["root"], BRANCH, True))
    later = obligation_value(LATER, value="1.7.0")
    sequence = [obligation_value(PINNED), later]
    def compose(*_a, **_k):
        obligation = sequence.pop(0)
        staged["github"].answers.update(github_at(obligation.pinned, "1.4.0" if obligation.pinned == PINNED else "1.6.0"))
        return obligation
    monkeypatch.setattr(work, "_compose_merge_obligation", compose)
    record = staged["compose"]()
    assert not sequence
    assert_obligation(record, LATER, ["src/own"], "1.7.0")
    assert f"Run: git merge --no-commit --no-ff {PINNED}".encode() not in record["prompt"]
    assert work.MIGRATION_NOTICE.encode() in record["prompt"]
    assert b"READING SENTINEL" in record["prompt"] and b"AFFIRMED SENTINEL" in record["prompt"]
    assert work.build_reach.PRESERVATION.encode() in record["prompt"]
    assert b"map every artifact acceptance criterion" in record["prompt"]
    assert b"Remain on that branch" in record["prompt"]


def test_cloud_run_build_reaches_the_cloud_launcher_with_its_lineage_branch(staged, monkeypatch, tmp_path):
    """A set-up repository's `run build` hands the cloud route the registered branch."""
    import dispatch_implementer as implementer
    fixture = staged["fixture"]
    home = tmp_path / "cloud-home"
    switch = home / ".tradecraft" / "cloud-builds.json"
    switch.parent.mkdir(parents=True)
    switch.write_text(json.dumps({"schema_version": 1, "practice": {"repository": "Grimblaz-and-Friends/tradecraft"},
                                  "repositories": {fixture.repo: {"routine_id": "trig_1", "token_file": "t",
                                                                  "setup_record": "s", "set_up_at": "x"}}}))
    # The machine's vendor is Claude, so the entrance composes for the Claude cloud launch it
    # sends, cloud sentence included, and the launcher's real allowance check accepts it.
    (home / ".tradecraft" / "implementer-vendor").write_text("claude\n")
    monkeypatch.setattr(Path, "home", lambda: home)
    reached, told = [], []

    def cloud_run(args, _deadline, **kwargs):
        reached.append((args.work, args.stage, args.lineage_branch, kwargs["entry"]["routine_id"]))
        told.append(kwargs["effective_prompt"].count(
            implementer.github_allowance.cloud_sentence("build").encode("utf-8")))
        # Composition supplied the sentence, so the launcher appended no fallback of its own.
        assert kwargs["github_write_notice"] == b""
        return 0

    def launch_cloud(command, **kwargs):
        args = implementer.parser().parse_args(command[2:])
        assert args.vendor == "claude"
        args.claude, args.codex = None, None
        with monkeypatch.context() as patch:
            patch.setattr(implementer.cloud_build, "run", cloud_run)
            assert implementer.run_implementer(args) == 0
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(work, "_recipient_run", launch_cloud)
    # Fresh, because a resumed turn follows the fixture's recorded Codex session, not the vendor.
    staged["compose"]("build", continuity="fresh")
    assert reached == [(f"{fixture.repo}#{fixture.issue_number}", "build", BRANCH, "trig_1")]
    assert told == [1]  # the composed cloud sentence, accepted, and not appended twice


# --- The obligation's own text -----------------------------------------------------------------------

def test_the_obligation_prompt_names_each_path_exactly_and_the_adjustment_with_its_reason():
    path = "a space " + chr(0x96EA) + ".json"
    obligation = work.MergeObligation(HEAD_SHA, REPO, "main", PINNED, ("src/own", path),
                                      {"path": path, "field": "version", "increment": "minor", "value": "1.5.0",
                                       "owed": True, "reason": "owed (src/own)"})
    text = obligation.prompt(BRANCH)
    assert text.startswith("Merge obligation: do this before the implementation or reviewer repairs in this turn.\n")
    assert f"Merge the pinned base commit {PINNED} from {REPO}:main\n" in text
    assert f"Run: git merge --no-commit --no-ff {PINNED}\n" in text
    assert outside_paths(text.encode()) == ["src/own", path]
    assert "\n" + json.dumps(path) + "\n" in text and path not in text.replace(json.dumps(path), "")
    assert f"Set {json.dumps(path)}'s top-level JSON field \"version\" to \"1.5.0\" in this merge.\nReason: owed (src/own).\n" in text
    assert f"Required argument: --expect-branch {json.dumps(BRANCH)}\n" in text
    script = json.loads(re.search(r"^Persist-changes script \(absolute path\): (.+)$", text, re.M)[1])
    assert Path(script) == LIB.parent / "skills" / "persist-changes" / "scripts" / "persist.py"
    assert text.endswith("Run that script with Python from the implementation root, with "
                         "-m followed by your merge commit message.")
    bare = work.MergeObligation(HEAD_SHA, REPO, "main", PINNED, (), None).prompt(BRANCH, "/clone/persist.py")
    assert "None: no conflicts outside the declared field." in bare
    assert "Declared version adjustment:" not in bare and "Reason:" not in bare
    assert 'Persist-changes script (absolute path): "/clone/persist.py"' in bare
    unreasoned = work.MergeObligation(HEAD_SHA, REPO, "main", PINNED, (), {**SPEC, "value": "1.5.0"}).prompt(BRANCH)
    assert "Declared version adjustment:" in unreasoned and "Reason:" not in unreasoned


# --- The whole runs, on repositories copied from one template ----------------------------------------

def rewrite(path, old, new):
    data = path.read_bytes()
    for before, after in ((str(old), str(new)), (old.as_posix(), new.as_posix()),
                          (str(old).replace("\\", "\\\\"), str(new).replace("\\", "\\\\"))):
        data = data.replace(before.encode("utf-8"), after.encode("utf-8"))
    # In place: Windows refuses to recreate the hidden file Git writes for a worktree's `.git`.
    with path.open("r+b") as target:
        target.write(data)
        target.truncate()


@pytest.fixture(scope="module")
@may_start(37)
def repositories(tmp_path_factory):
    """The holder, its linked implementation and their origin, built once under a Git configuration of their own.

    Each whole run gets its own copy: the copy rewrites the few files that record absolute paths
    (the worktree links, the origin's address and the registration), so no copy reaches another.
    """
    template = tmp_path_factory.mktemp("merge-obligation").resolve()
    home = template / "home"
    home.mkdir()
    (home / "gitconfig").write_bytes(b"")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("GIT_CONFIG_GLOBAL", str(home / "gitconfig"))
        patch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        patch.setenv("HOME", str(home))
        patch.setenv("USERPROFILE", str(home))
        patch.setattr(Path, "home", classmethod(lambda cls: home))
        patch.setattr(work, "registry_path", lambda: template / "registry.json")
        root = template / "holder"
        root.mkdir()
        git(root, "init", "-b", "main")
        # Fix checkout policy before creating either index or the linked worktree.
        git(root, "config", "core.autocrlf", "false")
        git(root, "config", "user.name", "Fixture")
        git(root, "config", "user.email", "fixture@example.test")
        commit(root, "version.json", '{"version":"1.2.3","name":"fixture"}\n')
        commit(root, "src/own", "old\n")
        commit(root, "src/other", "old\n")
        implementation = template / "implementation"
        git(root, "worktree", "add", "-b", BRANCH, str(implementation))
        commit(implementation, "src/own", "own\n")
        remote = template / "remote.git"
        git(root, "init", "--bare", str(remote))
        git(root, "remote", "add", "origin", str(remote))
        git(root, "push", "-u", "origin", "main")
        git(implementation, "push", "-u", "origin", BRANCH)
        work.register_worktree(implementation, REPO, 12, None, "holder-id", holder_root=root, branch=BRANCH)
    return template


@pytest.fixture
def graph(tmp_path, monkeypatch, request):
    """The Git configuration a whole run's body sees: its own, with the line-ending setting a case names."""
    config = tmp_path / "inherited-gitconfig"
    setting = getattr(request, "param", None)
    config.write_bytes(f"[core]\n\tautocrlf = {setting}\n".encode("utf-8") if setting else b"")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    return setting


# Read loose refs directly to save a Git process per tip where the fixture can.
class RefFiles(CatchTransport):
    """test_catch_up's stand-in for GitHub, reading the two tips it reports from Git's ref files where they are loose."""

    def tip(self, repository, branch):
        loose = repository / "refs" / "heads" / branch
        return loose.read_text(encoding="ascii").strip() if loose.is_file() else None

    def get(self, endpoint, paginate=False):
        base = self.tip(self.root / ".git", "main")
        head = self.tip(self.remote, self.branch)
        if base is None or head is None:
            return super().get(endpoint, paginate)
        if endpoint.endswith("/pulls/7"):
            return {"number": 7, "state": "open", "draft": True, "mergeable": True,
                    "mergeable_state": "clean",
                    "head": {"sha": head, "ref": self.branch, "repo": {"full_name": "example/product"}},
                    "base": {"sha": base, "ref": "main", "repo": {"id": 1, "full_name": "example/product"}}}
        if "/git/ref/heads/" in endpoint:
            return {"object": {"sha": base}}
        return super().get(endpoint, paginate)


@pytest.fixture
def registered(graph, repositories, tmp_path, monkeypatch):
    """test_catch_up's registered change, copied from the template rather than built."""
    here = tmp_path.resolve()
    for name in ("holder", "implementation", "remote.git"):
        shutil.copytree(repositories / name, here / name, symlinks=True)
    for path in (here / "implementation" / ".git", here / "holder" / ".git" / "worktrees" / "implementation" / "gitdir",
                 here / "holder" / ".git" / "config"):
        rewrite(path, repositories, here)
    # The registry is JSON, which may escape the paths, so it is rebased as values.
    registry = json.loads((repositories / "registry.json").read_bytes())
    for row in registry["worktrees"]:
        for key in ("root", "holder_root"):
            row[key] = str(here / Path(row[key]).relative_to(repositories))
    (here / "registry.json").write_text(json.dumps(registry), encoding="utf-8")
    root, implementation, remote = here / "holder", here / "implementation", here / "remote.git"
    monkeypatch.setattr(work, "registry_path", lambda: here / "registry.json")
    transport = RefFiles(root, implementation, BRANCH, remote)
    def fresh_state(*args):
        fixture = work.WorkState(REPO, 12, {"state": "open"}, pr=transport.get("repos/example/product/pulls/7"))
        fixture.synchronization = {"base": {"sha": fixture.pr["base"]["sha"]}, "behind": False,
                                   "strict": False, "mergeability_known": True,
                                   "merge_state": "clean", "uncertainties": []}
        return fixture
    monkeypatch.setattr(work, "read_state", fresh_state)
    return root, implementation, BRANCH, remote, transport, fresh_state()


@pytest.fixture
def launch(registered, tmp_path, monkeypatch):
    holder, implementation, branch, remote, transport, _state = registered
    git(holder, "config", "core.autocrlf", "false")
    brief = AFFIRMED + "\nAFFIRMED SENTINEL"
    artifact = ("<!-- tradecraft:artifact:v1 status=settled route=unobtainable -->\n"
        + "\n".join("> " + line for line in brief.splitlines())
        + "\nThe artifact describes the complete implementation decisions and their executable acceptance criteria.\n")
    fixture = state(brief, ARTIFACT, artifact, HOLDER + "\nREADING SENTINEL", pr=True)
    fixture.pr = transport.get("repos/example/product/pulls/7")
    fixture.record_root = tmp_path / "records"
    dispatch_bundle(fixture.record_root)
    request_path = fixture.record_root / "build" / "result.md.request.json"
    request = json.loads(request_path.read_bytes())
    request.update(root=str(implementation), lineage_branch=branch, lineage_pull_request=7)
    request_path.write_bytes(json.dumps(request).encode("utf-8"))
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, explicit=None: [f"--{vendor}", "fixture"])
    inputs = []

    def capture(command, **kwargs):
        assert Path(command[1]).name == "dispatch_implementer.py"
        prompt = Path(command[command.index("--dispatch") + 1]).read_bytes()
        context = Path(command[command.index("--context") + 1]).read_bytes()
        metadata = json.loads(Path(command[command.index("--lifecycle-input") + 1]).read_bytes())
        inputs.append({"prompt": prompt, "effective": context + b"\n\n" + prompt,
                       "metadata": metadata, "command": command})
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(work, "_recipient_run", capture)
    public_get = transport.get

    def compose(stage="build", *, rules=RULES, dispatch=None, continuity="resume"):
        # Test commits advance the public head after fixture creation. Supply
        # the head-bound inventory an actual entrance collection would read.
        collected_base = fixture.pr["base"]
        fixture.pr = public_get("repos/example/product/pulls/7")
        base = fixture.pr["base"]["sha"]
        # Preserve the collected base identity, including a selected-transport
        # override, and its historical SHA. Only the live ref supplies the
        # version/merge basis; inventory uses the actual current base.
        fixture.pr["base"] = collected_base
        head = fixture.pr["head"]["sha"]
        fixture.files = public_get(f"repos/example/product/compare/{base}...{head}")["files"]
        fixture.pr["changed_files"] = len(fixture.files)
        fixture.changed_paths = sorted({item[key] for item in fixture.files
                                       for key in ("filename", "previous_filename") if key in item})
        decision = work.Decision(stage, True, continuity, "holder-named-stage")
        assert work.execute_stage(fixture, decision, holder, None, "holder-id",
            transport=transport, rules=rules, dispatch_path=dispatch,
            floor_command="python exact-fixture-floor.py") == 0
        return inputs[-1] if inputs else None

    return registered, fixture, inputs, compose


def mixed(registered, *, outside=False, version_path="version.json"):
    holder, implementation, branch, remote, transport, fixture = registered
    commit(implementation, version_path, '{"version":"1.3.0","name":"own"}\n')
    commit(holder, version_path, '{"version":"1.4.0","name":"' + ("base" if outside else "fixture") + '"}\n')
    commit(holder, "src/own", "incoming\n")
    git(implementation, "push")
    git(holder, "push", "origin", "main")
    return git(holder, "rev-parse", "HEAD")


def outside_paths(prompt):
    section = prompt.decode("utf-8").split("Files requiring builder conflict resolution:\n", 1)[1].split("\n\n", 1)[0]
    return [] if section.startswith("None:") else [json.loads(line) for line in section.splitlines()]


def persist_instruction(prompt):
    text = prompt.decode("utf-8")
    script = json.loads(re.search(r'^Persist-changes script \(absolute path\): (.+)$', text, re.M)[1])
    branch = json.loads(re.search(r'^Required argument: --expect-branch (.+)$', text, re.M)[1])
    assert Path(script).is_absolute() and Path(script).is_file()
    assert Path(script) == LIB.parent / "skills" / "persist-changes" / "scripts" / "persist.py"
    assert b"Run that script with Python from the implementation root" in prompt
    assert b"-m followed by your merge commit message" in prompt
    return script, branch


def follow_merge_input(registered, prompt, *, resolutions=None):
    """Fixture builder takes its target, paths and version from the actual input."""
    holder, implementation, branch, remote, transport, fixture = registered
    text = prompt.decode("utf-8")
    command = shlex.split(re.search(r"^Run: (.+)$", text, re.M)[1])
    assert command[:4] == ["git", "merge", "--no-commit", "--no-ff"]
    start = git(implementation, "rev-parse", "HEAD")
    git(implementation, *command[1:], check=False)
    for path in outside_paths(prompt):
        (implementation / path).write_bytes((resolutions or {}).get(path, b"resolved implementation and base\n"))
        git(implementation, "add", "--", path)
    adjustment = re.search(r'^Set (".*")\x27s top-level JSON field (".*") to (".*") in this merge\.$', text, re.M)
    if adjustment:
        path, field, value = [json.loads(part) for part in adjustment.groups()]
        content = json.loads(git(implementation, "show", f":2:{path}"))
        content[field] = value
        (implementation / path).write_bytes((json.dumps(content) + "\n").encode("utf-8"))
        git(implementation, "add", "--", path)
    script, expected_branch = persist_instruction(prompt)
    assert expected_branch == branch
    result = subprocess.run([sys.executable, script, "--expect-branch", expected_branch,
        "-m", "Resolve the composed pinned merge before fixture repairs"], cwd=implementation,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert result.returncode == 0, result.stdout + result.stderr
    head = git(implementation, "rev-parse", "HEAD")
    assert git(implementation, "show", "-s", "--format=%P", head).split() == [start, command[-1]]
    assert git(holder, "ls-remote", "--heads", str(remote), f"refs/heads/{branch}").split()[0] == head
    return head


def snapshot(root):
    index = Path(git(root, "rev-parse", "--git-path", "index"))
    if not index.is_absolute():
        index = root / index
    merge = Path(git(root, "rev-parse", "--git-path", "MERGE_HEAD"))
    if not merge.is_absolute():
        merge = root / merge
    return (git(root, "rev-parse", "HEAD"), index.read_bytes(),
            git(root, "--no-optional-locks", "status", "--porcelain"),
            {str(path.relative_to(root)): path.read_bytes() for path in root.rglob("*")
             if path.is_file() and ".git" not in path.relative_to(root).parts
             and path.relative_to(root).parts[:2] != (".claude", "worktrees")}, merge.exists())


def assert_obligation(record, pinned, paths, value="1.5.0"):
    prompt = record["prompt"]
    assert prompt.startswith(b"Merge obligation: do this before the implementation or reviewer repairs")
    assert f"Run: git merge --no-commit --no-ff {pinned}".encode() in prompt
    assert b"Do not rebase." in prompt
    assert MERGE_ONLY in prompt
    _script, branch = persist_instruction(prompt)
    assert branch == record["command"][record["command"].index("--lineage-branch") + 1]
    assert work.BRANCH_PLACEHOLDER.encode("ascii") not in prompt
    assert outside_paths(prompt) == paths
    assert (f'to "{value}" in this merge.'.encode() in prompt) if value else b"Declared version adjustment:" not in prompt
    assert record["metadata"]["prompt_composition"]["dispatch_sha256"] == hashlib.sha256(prompt).hexdigest()


def test_whole_runs_are_named_with_the_connection_each_proves():
    # A whole run is a test that takes the real repositories, whatever the tables say.
    real = {"launch", "registered", "repositories"}
    named = {name for name, value in globals().items() if name.startswith("test_") and callable(value)
             and real & set(inspect.signature(value).parameters)}
    assert set(WHOLE_RUNS) == set(PROGRAM_STARTS) == named
    assert all(isinstance(text, str) and text for text in WHOLE_RUNS.values())


def test_C1_C6_mixed_catch_up_then_composed_builder_lands(launch, monkeypatch, capsys):
    registered, fixture, inputs, compose = launch
    holder, implementation, branch, remote, transport, catch_state = registered
    pinned = mixed(registered)
    before = snapshot(implementation)
    original = work._catch_up_version_conflict
    observed = []
    def resolved(*args):
        carried = original(*args)
        observed.append((carried, work._catch_up_conflicts(implementation), json.loads((implementation / "version.json").read_bytes())))
        return carried
    monkeypatch.setattr(work, "_catch_up_version_conflict", resolved)
    work._execute_catch_up(transport, catch_state, holder, None, "holder-id", RULES)
    refused = json.loads(capsys.readouterr().out)
    assert refused["reason"] == "builder-required"
    assert refused["conflicts"] == ["src/own"] and "version.json" not in refused["detail"]
    assert refused["next"] == {"stage": "build", "continuity": "resume"}
    # The resolver stages the base's value as a placeholder and reports the PR side's field;
    # the version decision runs only once no conflict remains.
    assert observed == [("1.3.0", ["src/own"], {"version": "1.4.0", "name": "own"})]
    after = snapshot(implementation)
    assert after[0] == before[0] and after[2:] == before[2:]
    assert git(implementation, "ls-files", "-u") == ""
    record = compose()
    assert_obligation(record, pinned, refused["conflicts"])
    head = follow_merge_input(registered, record["prompt"])
    assert json.loads((implementation / "version.json").read_bytes()) == {"version": "1.5.0", "name": "own"}
    assert (implementation / "src/own").read_bytes() == b"resolved implementation and base\n"


@pytest.mark.parametrize("stage", ["build"])
@pytest.mark.parametrize("case", ["diverged-clean"])
def test_C4_clean_and_version_only_actual_inputs(launch, stage, case):
    registered, fixture, inputs, compose = launch
    holder, implementation, branch, remote, transport, catch_state = registered
    if case == "contained":
        pinned = git(holder, "rev-parse", "main")
    elif case == "behind-clean":
        git(implementation, "reset", "--hard", "main")
        pinned = commit(holder, "src/other", "incoming\n")
    elif case == "diverged-clean":
        pinned = commit(holder, "src/other", "incoming\n")
    else:
        commit(implementation, "version.json", '{"version":"1.3.0","name":"fixture"}\n')
        pinned = commit(holder, "version.json", '{"version":"1.4.0","name":"fixture"}\n')
    git(holder, "push", "origin", "main")
    before = snapshot(implementation), snapshot(holder)
    record = compose(stage)
    if case == "version-only":
        assert_obligation(record, pinned, [])
        assert b"None: no conflicts outside the declared field." in record["prompt"]
    else:
        for absent in (b"Merge obligation:", b"git merge --no-commit", b"Declared version adjustment:",
                       b"Persist-changes script (absolute path):", MERGE_ONLY):
            assert absent not in record["prompt"]
    assert (snapshot(implementation), snapshot(holder)) == before


def test_C5_probe_preserves_pending_local_progress_and_checkout(launch):
    registered, fixture, inputs, compose = launch
    holder, implementation, branch, remote, transport, catch_state = registered
    pinned = mixed(registered)
    local = commit(implementation, "local-progress", "committed stopped-turn work\n")
    (implementation / "src/other").write_bytes(b"staged pending\n")
    git(implementation, "add", "src/other")
    (implementation / "src/other").write_bytes(b"unstaged pending\n")
    (holder / "src/other").write_bytes(b"holder pending\n")
    before = snapshot(implementation), snapshot(holder)
    assert_obligation(compose(), pinned, ["src/own"])
    assert git(implementation, "rev-parse", "HEAD") == local != fixture.pr["head"]["sha"]
    assert (snapshot(implementation), snapshot(holder)) == before


def test_C3_base_ref_encoding_and_selected_transport(launch, monkeypatch):
    registered, fixture, inputs, compose = launch
    holder, implementation, branch, remote, transport, catch_state = registered
    pinned = mixed(registered)
    ref = "release/" + chr(0xE9)
    git(holder, "remote", "rename", "origin", "shipping")
    git(holder, "push", "shipping", f"HEAD:refs/heads/{ref}")
    original_get, original_git = transport.get, work._git
    seen = []
    endpoints = []
    def get(endpoint, paginate=False):
        endpoints.append(endpoint)
        result = original_get(endpoint, paginate)
        if endpoint.endswith("/pulls/7"):
            result["base"]["ref"] = ref
        return result
    def probe(arguments, cwd):
        if arguments[0] == "fetch":
            seen.append(arguments)
        return original_git(arguments, cwd)
    monkeypatch.setattr(transport, "get", get)
    monkeypatch.setattr(work, "_git", probe)
    fixture.pr = transport.get("repos/example/product/pulls/7")
    record = compose()
    assert_obligation(record, pinned, ["src/own"])
    assert f"actual PR base tip example/product:{ref} at {pinned}" in record["prompt"].decode("utf-8")
    assert b"target 1.5.0" in record["prompt"]
    assert seen == [["fetch", "--no-tags", "shipping", f"refs/heads/{ref}"]]
    assert "repos/example/product/git/ref/heads/release%2F%C3%A9" in endpoints


def test_C5_fresh_probe_uses_committed_destination_attributes(launch):
    registered, fixture, inputs, compose = launch
    holder, implementation, branch, remote, transport, catch_state = registered
    pinned = mixed(registered)
    own = git(implementation, "rev-parse", "HEAD")
    git(holder, "switch", "--detach", own)
    (holder / ".gitattributes").write_bytes(b"src/own merge=union\n")
    work.write_registry({"schema_version": 1, "worktrees": []})
    before = snapshot(holder)
    record = compose(continuity="fresh")
    assert_obligation(record, pinned, ["src/own"])
    assert snapshot(holder) == before
    new_root = Path(record["command"][record["command"].index("--root") + 1])
    assert not (new_root / ".gitattributes").exists()
    assert git(new_root, "rev-parse", "HEAD") == own


@pytest.mark.parametrize("kind", ["symlink"])
def test_C7_unsupported_version_shape_stays_in_composed_paths(launch, kind):
    registered, fixture, inputs, compose = launch
    holder, implementation, branch, remote, transport, catch_state = registered
    if kind == "delete":
        git(implementation, "rm", "version.json")
        git(implementation, "commit", "-m", "fixture deletion")
    elif kind == "symlink":
        oid = git(implementation, "rev-parse", "HEAD:src/own")
        git(implementation, "update-index", "--cacheinfo", f"120000,{oid},version.json")
        git(implementation, "commit", "-m", "fixture symlink replacement")
    elif kind == "add-add":
        common = git(holder, "merge-base", "main", branch)
        git(implementation, "reset", "--hard", common)
        git(holder, "rm", "version.json")
        git(holder, "commit", "-m", "fixture no version ancestor")
        git(implementation, "merge", "--ff-only", "main")
        commit(implementation, "version.json", '{"version":"1.3.0","name":"fixture"}\n')
    else:
        content = "invalid JSON\n" if kind == "invalid-json" else '{"version":"1.3.0","name":"fixture"}\n'
        commit(implementation, "version.json", content)
        if kind == "mode":
            git(implementation, "update-index", "--chmod=+x", "version.json")
            git(implementation, "commit", "-m", "fixture mode change")
    pinned = commit(holder, "version.json", '{"version":"1.4.0","name":"fixture"}\n')
    git(holder, "push", "origin", "main")
    record = compose()
    expected = ["version.json", f"version.json~{pinned}"] if kind == "symlink" else ["version.json"]
    assert_obligation(record, pinned, expected)


@pytest.mark.parametrize("stage", ["build"])
def test_C7_clean_masked_merge_with_duplicate_member_is_in_actual_prompt(
        launch, masked_merge_results, capsys, stage):
    registered, fixture, inputs, compose = launch
    pinned = duplicate_member_conflict(registered)
    before = snapshot(registered[1]), snapshot(registered[0])
    record = compose(stage)
    assert record is not None, capsys.readouterr().out
    assert len(masked_merge_results) == 1
    assert masked_merge_results[0].returncode == 0
    assert masked_merge_results[0].stdout.count(b'"homepage"') == 2
    assert_obligation(record, pinned, ["version.json"])
    assert (snapshot(registered[1]), snapshot(registered[0])) == before


@pytest.mark.parametrize("graph", ["false", "true"], indirect=True)
def test_C7_spaces_and_unicode_paths_are_exact(launch, capsys):
    registered, fixture, inputs, compose = launch
    holder, implementation, branch, remote, transport, catch_state = registered
    path = "a space " + chr(0x96EA) + ".json"
    source_path = "source space " + chr(0x96EA) + ".txt"
    git(holder, "mv", "version.json", path)
    git(holder, "commit", "-m", "fixture version path")
    commit(holder, source_path, "common\n")
    # Recheck bytes instead of letting a cached stat hide a checkout-policy mismatch.
    git(implementation, "update-index", "--refresh")
    assert git(implementation, "status", "--porcelain") == ""
    assert b"\r\n" not in (implementation / "version.json").read_bytes()
    git(implementation, "merge", "--no-ff", "-m", "fixture version path", "main")
    commit(implementation, source_path, "ours\n")
    commit(holder, source_path, "theirs\n")
    pinned = mixed(registered, version_path=path)
    rules = {**RULES, "version": {**SPEC, "path": path}}
    work._execute_catch_up(transport, catch_state, holder, None, "holder-id", rules)
    report = json.loads(capsys.readouterr().out)
    expected = sorted([source_path, "src/own"])
    assert sorted(report["conflicts"]) == expected
    record = compose(rules=rules)
    assert_obligation(record, pinned, expected)
    assert json.dumps(path).encode() in record["prompt"]


@pytest.mark.parametrize("case", ["shipped-field-conflict"])
def test_C5_merge_obligation_follows_the_same_owing_answer(launch, case):
    registered, fixture, inputs, compose = launch
    holder, implementation, branch, remote, transport, catch_state = registered
    if case == "lab-only-base-value":
        # The field does not conflict and the merged result already holds the base's value.
        commit(holder, "src/own", "incoming\n")
    else:
        commit(implementation, "version.json", '{"version":"1.3.0","name":"fixture"}\n')
    pinned = commit(holder, "version.json", '{"version":"1.4.0","name":"fixture"}\n')
    git(implementation, "push")
    git(holder, "push", "origin", "main")
    rules = RULES if case == "shipped-field-conflict" else LAB_RULES
    record = compose(rules=rules)
    prompt = record["prompt"].decode("utf-8")
    if case == "lab-only-field-conflict":
        assert_obligation(record, pinned, [], "1.4.0")
        assert "Reason: not owed: field set back to the base's 1.4.0 (the change carried 1.3.0)." in prompt
    elif case == "shipped-field-conflict":
        assert_obligation(record, pinned, [], "1.5.0")
        assert "Reason: owed (src/own); base changed the declared file: base 1.4.0 incremented to 1.5.0." in prompt
    else:
        assert_obligation(record, pinned, ["src/own"], None)
        assert "Reason:" not in prompt
    assert "governs the merge" in prompt if case != "lab-only-base-value" else "governs the merge" not in prompt
    follow_merge_input(registered, record["prompt"])
    expected = {"lab-only-field-conflict": "1.4.0", "shipped-field-conflict": "1.5.0",
                "lab-only-base-value": "1.4.0"}[case]
    assert json.loads((implementation / "version.json").read_bytes())["version"] == expected


def test_C5_conflicted_shipped_deletion_counts_toward_owing(launch):
    registered, fixture, inputs, compose = launch
    holder, implementation, branch, remote, transport, catch_state = registered
    commit(holder, "version.json", '{"version":"1.3.0","name":"fixture"}\n')
    git(implementation, "merge", "--no-ff", "-m", "fixture merge base", "main")
    git(implementation, "rm", "src/other")
    git(implementation, "commit", "-m", "Ship a deletion")
    commit(implementation, "version.json", '{"version":"1.4.0","name":"fixture"}\n')
    commit(holder, "src/other", "base modified\n")
    pinned = commit(holder, "version.json", '{"version":"1.5.0","name":"fixture"}\n')
    git(implementation, "push")
    git(holder, "push", "origin", "main")
    # Only the deleted path ships; merge-ort leaves the base's content there in the dry run.
    rules = {"schema_version": 1, "rules": [{"include": ["src/other"], "exclude": []}], "version": SPEC}
    record = compose(rules=rules)
    assert_obligation(record, pinned, ["src/other"], "1.6.0")
    assert (b"Reason: owed (src/other); base changed the declared file: "
            b"base 1.5.0 incremented to 1.6.0.") in record["prompt"]
