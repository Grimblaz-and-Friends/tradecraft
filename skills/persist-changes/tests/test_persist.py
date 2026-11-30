"""Behavioral tests for persist.py against real git repositories (a bare
origin plus a working clone built per test), on both OSes in CI. The
subdirectory-cwd, non-origin-remote, broad-pathspec, and hook-reset cases
exist because the 2026-08-15 adversarial review proved the original suite
structurally could not reach those shapes (ledger findings M7/M8/M10/M38)."""

import os
import importlib.util
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

# Loaded by path: run alone, this file has no repository root on its import path.
_program_starts = importlib.util.spec_from_file_location(
    "program_starts", Path(__file__).resolve().parents[3] / "lib" / "tests" / "program_starts.py")
program_starts = importlib.util.module_from_spec(_program_starts)
_program_starts.loader.exec_module(program_starts)
may_start = program_starts.may_start

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_happy_path_pushes_and_verifies": 36,
    "test_root_relative_path_works_from_subdirectory_with_decoy": 34,
    "test_repo_root_pathspec_is_refused": 3,
    "test_glob_and_pathspec_magic_are_refused": 5,
    "test_pushes_to_tracked_remote_not_hardcoded_origin": 50,
    "test_new_remote_branch_is_refused": 17,
    "test_failed_verification_is_reported": 34,
    "test_refuses_preloaded_index": 16,
    "test_refuses_when_nothing_to_commit": 18,
    "test_refuses_short_message": 2,
    "test_refuses_unexpected_branch": 4,
    "test_refuses_detached_head": 5,
    "test_rejected_push_fails_on_one_line_and_keeps_local_commit": 46,
    "test_ref_backends_persist_or_undo_hook_rewrite": 60,
    "test_sparse_cone_undo_and_directory_retry_keep_out_of_cone_file": 104,
    "test_hidden_edit_undo_and_directory_retry_preserve_index_flags": 99,
    "test_post_commit_staging_survives_undo_and_blocks_directory_retry": 76,
    "test_unchanged_tree_and_message_only_hook_persist": 43,
    "test_whole_tree_mismatch_never_attempts_push_and_undo_preserves_work": 52,
    "test_mismatch_bounds_paths_and_recovers_full_list": 54,
    "test_revalidated_hook_output_can_land_without_rejected_commit": 78,
    "test_saved_tree_restore_is_path_scoped_and_accounts_for_additions": 128,
    "test_post_commit_descendant_is_never_undone": 51,
    "test_equal_tree_but_moved_branch_refuses_before_push": 38,
    "test_reflog_disabled_repository_gains_evidence_without_config_change": 45,
    "test_uncertain_identity_refuses_without_touching_history_or_index": 33,
    "test_held_index_lock_prevents_undo_and_is_not_removed": 37,
    "test_rejecting_hook_remains_in_force": 28,
    "test_expected_old_update_preserves_a_ref_race_and_exact_index": 46,
    "test_index_install_failure_reports_incomplete_undo": 42,
    "test_branch_movement_after_update_reports_observed_incomplete_recovery": 45,
    "test_push_uses_compared_commit_even_if_branch_moves_after_inspection": 42,
    "test_linked_worktree_undo_uses_its_own_index": 54,
    "test_changed_symbolic_branch_prevents_undo_of_recorded_branch": 45,
    "test_equal_tree_but_changed_symbolic_branch_refuses_push": 36,
    "test_inconsistent_reflog_parent_never_authorizes_undo": 39,
    "test_missing_run_event_never_authorizes_undo": 28,
    "test_inconsistent_preceding_reflog_event_refuses_identity": 33,
    "test_index_preparation_failure_changes_neither_head_nor_index": 35,
    "test_prepared_index_invariants_refuse_before_moving_ref": 44,
    "test_index_lock_excludes_normal_git_writes_during_undo": 44,
    "test_final_recovery_verification_detects_later_index_or_symbolic_movement": 44,
    "test_named_staging_lands_current_working_bytes": 39,
    "test_named_staged_deletion_lands": 39,
    "test_unnamed_staging_lists_paths_and_both_remedies_land": 68,
    "test_merge_lands_complete_tree_and_ordered_parents": 63,
    "test_unresolved_merge_refuses_before_staging_then_resolution_lands": 80,
    "test_checked_merge_receipt_survives_rejected_push_and_routes_existing_commit": 141,
    "test_external_merge_refusal_and_back_out_redo_remedy": 88,
    "test_linked_worktree_checked_merge_uses_common_receipt_and_original_reflog": 91,
    "test_merge_mismatch_both_complete_remedies_land_with_active_hook": 152,
    "test_unidentifiable_checked_merge_preserves_state_and_gives_truthful_route": 127,
    "test_copied_receipt_does_not_claim_a_same_shaped_external_merge": 85,
    "test_receipt_write_failure_stops_before_push_without_undo": 64,
    "test_receipt_read_failure_grants_no_ownership": 76,
    "test_broad_staging_remedies_land_only_literal_intended_content": 49,
    "test_detached_head_remedy_uses_existing_published_branch": 41,
    "test_missing_remote_branch_remedy_deliberately_publishes_then_lands": 58,
    "test_multiple_remote_remedy_sets_upstream_and_moves_only_selected_remote": 61,
    "test_no_path_ordinary_remedy_names_paths_and_lands": 59,
    "test_protected_ordinary_push_remedy_publishes_same_checked_commit": 52,
    "test_published_external_merge_is_usable_despite_stale_tracking": 66,
    "test_publication_fetches_unknown_actual_tip_and_recognizes_merge_ancestor": 77,
    "test_unpushed_one_parent_head_keeps_existing_behavior": 40,
    "test_absent_remote_never_advises_publishing_unchecked_external_merge": 35,
    "test_staged_escaped_names_remain_readable_on_one_line": 53,
    "test_merge_undo_retains_concurrent_work_and_uses_worktree_index": 73,
    "test_merge_identity_rejects_a_replaced_second_parent": 47,
    "test_conflict_reintroduced_after_staging_gets_resolve_remedy_before_tree_write": 40,
    "test_invalid_merge_state_refuses_without_staging_named_work": 31,
    "test_external_merge_with_non_script_reflog_action_cannot_gain_ownership": 49,
    "test_uncertain_publication_does_not_advise_back_out_of_published_merge": 47,
    "test_reftable_expired_evidence_cannot_authorize_checked_merge": 95,
    "test_remote_wide_publication_keeps_published_merge_usable": 146,
    "test_buried_unchecked_merge_refuses_and_recovery_preserves_later_work": 190,
    "test_publication_requires_a_current_branch_on_a_configured_remote": 55,
    "test_buried_checked_merge_requires_receipt_and_reflog_before_ordinary_landing": 105,
    "test_checked_merge_cannot_hide_an_unchecked_merge_ancestor": 142,
    "test_remote_publication_uncertainty_refuses_without_back_out_advice": 52,
    "test_many_remote_tips_keep_launches_below_windows_limit": 47,
    "test_missing_remote_tips_are_fetched_in_bounded_batches": 56,
    "test_merge_published_on_another_remote_takes_ordinary_landing": 108,
    "test_other_remote_requires_current_branch_and_unpublished_remedy_lands": 101,
    "test_other_remote_uncertainty_refuses_without_back_out_then_lands": 109,
    "test_git_launch_failure_is_typed_and_preserves_preflight_state": 28,
    "test_batch_object_inspection_uncertainty_refuses_before_staging": 22,
}


SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "persist.py"


def run(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True)


def persist(cwd, *args):
    return run([sys.executable, str(SCRIPT), *args], cwd=cwd)


# Building and checking a bare origin plus a seeded clone produces identical
# content every time, so it is built once per module and copied per test. On
# Windows a launch costs an order of magnitude more than the copy. The one thing
# a copy cannot carry is the clone's `remote.origin.url`, which holds the
# template's absolute path: left alone, every test would push into the template's
# origin and see the others' commits. Rewriting it is the single launch
# `make_repo` still spends, and it is what keeps each test's origin its own.
# Module-scoped because CI runs the suite under `--dist loadfile`, which keeps a
# module on one worker, so the template is built once however many workers there
# are. [#649]
_SEED = None


@pytest.fixture(scope="module", autouse=True)
@may_start(17)
def _seed_repository(tmp_path_factory):
    """Install the template `make_repo` copies. Autouse so the helper's callers
    keep their signatures."""
    global _SEED
    seed = tmp_path_factory.mktemp("persist-seed")
    origin = seed / "origin.git"
    run(["git", "init", "--bare", "-b", "main", str(origin)], cwd=seed)
    value(origin, "config", "--local", "maintenance.auto", "false")
    work = seed / "work"
    run(["git", "clone", str(origin), str(work)], cwd=seed)
    value(work, "config", "--local", "maintenance.auto", "false")
    run(["git", "config", "user.email", "t@example.com"], cwd=work)
    run(["git", "config", "user.name", "tester"], cwd=work)
    run(["git", "checkout", "-b", "main"], cwd=work)
    (work / "README.md").write_text("seed\n", encoding="utf-8")
    (work / "unrelated.txt").write_bytes(b"seed unrelated\n")
    run(["git", "add", "README.md", "unrelated.txt"], cwd=work)
    assert value(work, "config", "--bool", "maintenance.auto") == "false"
    run(["git", "commit", "-m", "seed commit"], cwd=work)
    run(["git", "push", "-u", "origin", "main"], cwd=work)
    _SEED = seed
    yield
    _SEED = None


def make_repo(tmp_path, origin_name="origin.git", ref_format="files"):
    origin = tmp_path / origin_name
    if ref_format == "reftable":
        work = tmp_path / "work"
        capability = run(["git", "init", "--ref-format=reftable", "-b", "main", str(work)], cwd=tmp_path)
        if capability.returncode:
            pytest.skip("Git cannot create a reftable repository: " + capability.stderr.strip())
        value(tmp_path, "init", "--bare", "--ref-format=reftable", "-b", "main", str(origin))
        value(work, "config", "user.email", "t@example.com")
        value(work, "config", "user.name", "tester")
        (work / "README.md").write_bytes(b"seed\n")
        (work / "unrelated.txt").write_bytes(b"seed unrelated\n")
        value(work, "add", "README.md", "unrelated.txt")
        value(work, "commit", "-m", "seed commit")
        value(work, "remote", "add", "origin", str(origin))
        value(work, "push", "-u", "origin", "main")
        return work
    shutil.copytree(_SEED / "origin.git", origin)
    work = tmp_path / "work"
    shutil.copytree(_SEED / "work", work)
    run(["git", "remote", "set-url", "origin", str(origin)], cwd=work)
    return work


def test_happy_path_pushes_and_verifies(tmp_path):
    work = make_repo(tmp_path)
    (work / "feature.txt").write_text("new\n", encoding="utf-8")
    result = persist(work, "-m", "add feature file for the happy-path test", "feature.txt")
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("persisted: ")
    local = run(["git", "rev-parse", "HEAD"], cwd=work).stdout.strip()
    remote = run(["git", "ls-remote", "origin", "refs/heads/main"], cwd=work).stdout
    assert remote.startswith(local)


def test_root_relative_path_works_from_subdirectory_with_decoy(tmp_path):
    """The M8 shape: same-named file in a subdirectory must NOT be staged."""
    work = make_repo(tmp_path)
    (work / "notes.txt").write_text("root file - the intended one\n", encoding="utf-8")
    sub = work / "sub"
    sub.mkdir()
    (sub / "notes.txt").write_text("decoy\n", encoding="utf-8")
    result = persist(sub, "-m", "stage the root notes.txt from a subdirectory", "notes.txt")
    assert result.returncode == 0, result.stdout + result.stderr
    committed = run(["git", "show", "--name-only", "--format=", "HEAD"], cwd=work).stdout.split()
    assert committed == ["notes.txt"]


def test_repo_root_pathspec_is_refused(tmp_path):
    work = make_repo(tmp_path)
    (work / "feature.txt").write_text("new\n", encoding="utf-8")
    result = persist(work, "-m", "dot must be refused as broad staging", ".")
    assert result.returncode == 1
    assert "repository root is refused" in result.stdout


def test_glob_and_pathspec_magic_are_refused(tmp_path):
    work = make_repo(tmp_path)
    (work / "feature.txt").write_text("new\n", encoding="utf-8")
    for bad, phrase in (("*", "glob patterns are refused"), (":/", "pathspec magic is refused")):
        result = persist(work, "-m", "broad pathspec forms must be refused", bad)
        assert result.returncode == 1, bad
        assert phrase in result.stdout


def test_pushes_to_tracked_remote_not_hardcoded_origin(tmp_path):
    """The M10 shape: branch tracks 'fork'; origin must not receive the push."""
    work = make_repo(tmp_path)
    fork = tmp_path / "fork.git"
    run(["git", "init", "--bare", "-b", "main", str(fork)], cwd=tmp_path)
    run(["git", "remote", "add", "fork", str(fork)], cwd=work)
    run(["git", "push", "-u", "fork", "main"], cwd=work)
    origin_before = run(["git", "ls-remote", "origin", "refs/heads/main"], cwd=work).stdout
    (work / "feature.txt").write_text("new\n", encoding="utf-8")
    result = persist(work, "-m", "push must follow the tracked remote, fork", "feature.txt")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "-> fork/main" in result.stdout
    local = run(["git", "rev-parse", "HEAD"], cwd=work).stdout.strip()
    assert run(["git", "ls-remote", "fork", "refs/heads/main"], cwd=work).stdout.startswith(local)
    assert run(["git", "ls-remote", "origin", "refs/heads/main"], cwd=work).stdout == origin_before


def test_new_remote_branch_is_refused(tmp_path):
    work = make_repo(tmp_path)
    run(["git", "checkout", "-b", "feature/new"], cwd=work)
    (work / "feature.txt").write_text("new\n", encoding="utf-8")
    result = persist(work, "-m", "creating a remote branch must be refused", "feature.txt")
    assert result.returncode == 1
    assert "does not exist" in result.stdout
    assert run(["git", "ls-remote", "origin", "refs/heads/feature/new"], cwd=work).stdout == ""


def test_failed_verification_is_reported(tmp_path):
    """A post-receive hook resets the ref, so the push 'succeeds' but the
    remote head never moves — the verification step must catch it (M12)."""
    work = make_repo(tmp_path)
    hook = tmp_path / "origin.git" / "hooks" / "post-receive"
    hook.write_bytes(b'#!/bin/sh\nwhile read old new ref; do git update-ref "$ref" "$old"; done\n')
    os.chmod(hook, 0o755)
    (work / "feature.txt").write_text("new\n", encoding="utf-8")
    result = persist(work, "-m", "verification must catch a reset remote ref", "feature.txt")
    assert result.returncode == 1
    assert "push not verified" in result.stdout


def test_refuses_preloaded_index(tmp_path):
    work = make_repo(tmp_path)
    (work / "sneaky.txt").write_text("staged by someone else\n", encoding="utf-8")
    run(["git", "add", "sneaky.txt"], cwd=work)
    (work / "feature.txt").write_text("new\n", encoding="utf-8")
    result = persist(work, "-m", "should refuse: index is preloaded", "feature.txt")
    assert result.returncode == 1
    assert 'unnamed staged paths: "sneaky.txt"' in result.stdout


def test_refuses_when_nothing_to_commit(tmp_path):
    work = make_repo(tmp_path)
    result = persist(work, "-m", "should refuse: no changes at that path", "README.md")
    assert result.returncode == 1
    assert "nothing to commit" in result.stdout


def test_refuses_short_message(tmp_path):
    work = make_repo(tmp_path)
    (work / "feature.txt").write_text("new\n", encoding="utf-8")
    result = persist(work, "-m", "wip", "feature.txt")
    assert result.returncode == 1
    assert "too short" in result.stdout


def test_refuses_unexpected_branch(tmp_path):
    work = make_repo(tmp_path)
    (work / "feature.txt").write_text("new\n", encoding="utf-8")
    result = persist(work, "-m", "should refuse: branch mismatch", "--expect-branch", "release", "feature.txt")
    assert result.returncode == 1
    assert "expected 'release'" in result.stdout


def test_refuses_detached_head(tmp_path):
    work = make_repo(tmp_path)
    run(["git", "checkout", "--detach"], cwd=work)
    (work / "feature.txt").write_text("new\n", encoding="utf-8")
    result = persist(work, "-m", "should refuse: detached HEAD state", "feature.txt")
    assert result.returncode == 1
    assert "detached HEAD" in result.stdout


def test_rejected_push_fails_on_one_line_and_keeps_local_commit(tmp_path):
    work = make_repo(tmp_path)
    other = tmp_path / "other"
    run(["git", "clone", str(tmp_path / "origin.git"), str(other)], cwd=tmp_path)
    run(["git", "config", "user.email", "o@example.com"], cwd=other)
    run(["git", "config", "user.name", "other"], cwd=other)
    (other / "ahead.txt").write_text("origin moved on\n", encoding="utf-8")
    run(["git", "add", "ahead.txt"], cwd=other)
    run(["git", "commit", "-m", "origin advances"], cwd=other)
    run(["git", "push", "origin", "main"], cwd=other)

    (work / "feature.txt").write_text("new\n", encoding="utf-8")
    result = persist(work, "-m", "push should be rejected as non-fast-forward", "feature.txt")
    assert result.returncode == 1
    assert "push failed" in result.stdout
    assert "exists locally" in result.stdout
    assert len([ln for ln in result.stdout.splitlines() if ln.strip()]) == 1
    log = run(["git", "log", "-1", "--format=%s"], cwd=work).stdout
    assert "push should be rejected" in log


def value(work, *args):
    result = run(["git", *args], cwd=work)
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout.strip()


def git_file(work, name):
    return (work / value(work, "rev-parse", "--git-path", name)).resolve()


def hook(work, name, body):
    """Git's shell launches a Python fixture on both Windows and Linux."""
    hooks = git_file(work, "hooks")
    program = hooks / (name + ".py")
    program.write_bytes(("from pathlib import Path\nimport os, subprocess, sys\n"
                         "def git(*args, **kwargs):\n"
                         "    return subprocess.run(['git', *args], stdin=subprocess.DEVNULL,\n"
                         "                          capture_output=True, check=True, **kwargs)\n"
                         + body).encode("utf-8"))
    launcher = hooks / name
    launcher.write_bytes(("#!/bin/sh\nexec " + shlex.quote(Path(sys.executable).as_posix())
                          + " " + shlex.quote(program.as_posix()) + ' "$@"\n').encode("utf-8"))
    os.chmod(launcher, 0o755)


def witness_push(work):
    origin = Path(value(work, "remote", "get-url", "origin"))
    hook(origin, "pre-receive", "Path('receive-attempted').write_bytes(b'push')\n")
    (origin / "receive-attempted").unlink(missing_ok=True)
    return origin / "receive-attempted"


def checked_change(work):
    start = value(work, "rev-parse", "HEAD")
    (work / "README.md").write_bytes(b"checked\n")
    value(work, "add", "README.md")
    checked = value(work, "write-tree")
    value(work, "reset", "--mixed", start)
    return start, checked


def mismatch_ids(result, checked, merge=False):
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.startswith("not-persisted: committed content differs")
    assert len(result.stdout.splitlines()) == 1
    assert result.stdout.isascii()
    tree = re.search(r"checked tree ([0-9a-f]{40,64});", result.stdout).group(1)
    commit = re.search(r"run commit ([0-9a-f]{40,64});", result.stdout).group(1)
    assert tree == checked
    assert "restore promptly" in result.stdout and "git gc may prune" in result.stdout
    if merge:
        assert "merge state is gone" in result.stdout and "a plain retry loses ancestry" in result.stdout
        assert "restart with git merge --no-commit --no-ff" in result.stdout
    else:
        assert "running again lands the working files exactly as the hook left them" in result.stdout
        assert "run again only after checking and accepting that rewrite" in result.stdout
        assert "for a byte-exact file, take the restore route" in result.stdout
    assert "product holder reconcile that path's hook configuration" in result.stdout
    assert f"git restore --source={tree} --worktree -- <paths>" in result.stdout
    return commit


@pytest.mark.parametrize("ref_format", ["files", "reftable"])
@pytest.mark.parametrize("rewrite", [False, True])
def test_ref_backends_persist_or_undo_hook_rewrite(tmp_path, ref_format, rewrite):
    work = make_repo(tmp_path, ref_format=ref_format)
    start, checked = checked_change(work)
    witness = witness_push(work)
    if rewrite:
        hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    result = persist(work, "-m", "identify the run through Git's reflog interface", "README.md")
    if rewrite:
        mismatch_ids(result, checked)
        assert "undo completed" in result.stdout
        assert value(work, "rev-parse", "HEAD") == start
        assert value(work, "diff", "--cached", "--name-only") == ""
        assert (work / "README.md").read_bytes() == b"hook output\n"
        assert value(work, "ls-remote", "origin", "refs/heads/main").startswith(start)
        assert not witness.exists()
    else:
        assert result.returncode == 0, result.stdout + result.stderr
        commit = value(work, "rev-parse", "HEAD")
        assert value(work, "rev-parse", f"{commit}^{{tree}}") == checked
        assert value(work, "ls-remote", "origin", "refs/heads/main").startswith(commit)
        assert witness.exists()


def scoped_change(work):
    start = value(work, "rev-parse", "HEAD")
    (work / "src/in/checked.txt").write_bytes(b"checked\n")
    value(work, "add", "src/in/checked.txt")
    checked = value(work, "write-tree")
    value(work, "reset", "HEAD", "--", "src/in/checked.txt")
    hook(work, "pre-commit", "Path('src/in/checked.txt').write_bytes(b'hook output\\n')\n"
         "git('add', 'src/in/checked.txt')\n")
    return start, checked


def scoped_seed(work):
    for name in ("src/in/checked.txt", "src/out/hidden.txt"):
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"seed\n")
    value(work, "add", "src")
    value(work, "commit", "-m", "seed directory-scoped fixture")
    value(work, "push", "origin", "main")


def assert_directory_retry_preserves_hidden_entry(work, start, checked, hidden, before):
    witness = witness_push(work)
    first = persist(work, "-m", "refuse rewrite without losing hidden index state", "src")
    rejected = mismatch_ids(first, checked)
    assert "undo completed" in first.stdout
    assert value(work, "rev-parse", "HEAD") == start
    assert value(work, "ls-files", "--stage", "--debug", "--sparse", "--", hidden) == before
    assert value(work, "diff", "--cached", "--name-only") == ""
    status = value(work, "status", "--porcelain")
    assert hidden not in status and " D " not in status
    assert value(work, "ls-remote", "origin", "refs/heads/main").startswith(start)
    assert not witness.exists()
    # Accept the observed, now checked rewrite and follow the directory route.
    assert (work / "src/in/checked.txt").read_bytes() == b"hook output\n"
    second = persist(work, "-m", "land only the accepted rewrite through a directory", "src")
    assert second.returncode == 0, second.stdout + second.stderr
    assert value(work, "diff", "--name-status", start, "HEAD") == "M\tsrc/in/checked.txt"
    assert value(work, "show", f"HEAD:{hidden}") == "seed"
    assert value(work, "ls-files", "--stage", "--debug", "--sparse", "--", hidden) == before
    assert run(["git", "merge-base", "--is-ancestor", rejected, "HEAD"], cwd=work).returncode == 1
    assert value(work, "ls-remote", "origin", "refs/heads/main").startswith(value(work, "rev-parse", "HEAD"))


@pytest.mark.parametrize("sparse_index", [False, True])
def test_sparse_cone_undo_and_directory_retry_keep_out_of_cone_file(tmp_path, sparse_index):
    work = make_repo(tmp_path)
    scoped_seed(work)
    value(work, "sparse-checkout", "init", "--cone",
          "--sparse-index" if sparse_index else "--no-sparse-index")
    value(work, "sparse-checkout", "set", "src/in")
    hidden = "src/out/hidden.txt"
    assert not (work / hidden).exists()
    sparse_patterns = git_file(work, "info/sparse-checkout").read_bytes()
    sparse_config = value(work, "config", "--get-regexp", "sparse|cone")
    before = value(work, "ls-files", "--stage", "--debug", "--sparse", "--", hidden)
    start, checked = scoped_change(work)
    assert_directory_retry_preserves_hidden_entry(work, start, checked, hidden, before)
    assert not (work / hidden).exists()
    assert git_file(work, "info/sparse-checkout").read_bytes() == sparse_patterns
    assert value(work, "config", "--get-regexp", "sparse|cone") == sparse_config


@pytest.mark.parametrize("flag", ["--skip-worktree", "--assume-unchanged"])
def test_hidden_edit_undo_and_directory_retry_preserve_index_flags(tmp_path, flag):
    work = make_repo(tmp_path)
    scoped_seed(work)
    hidden = "src/out/hidden.txt"
    value(work, "update-index", flag, hidden)
    (work / hidden).write_bytes(b"private local configuration\n")
    before = value(work, "ls-files", "--stage", "--debug", "--sparse", "--", hidden)
    start, checked = scoped_change(work)
    assert_directory_retry_preserves_hidden_entry(work, start, checked, hidden, before)
    assert (work / hidden).read_bytes() == b"private local configuration\n"


def test_post_commit_staging_survives_undo_and_blocks_directory_retry(tmp_path):
    work = make_repo(tmp_path)
    scoped_seed(work)
    start, checked = scoped_change(work)
    witness = witness_push(work)
    hook(work, "post-commit", "Path('unrelated.txt').write_bytes(b'another actor staged this\\n')\n"
         "git('add', 'unrelated.txt')\n"
         "Path('.post-index-entry').write_bytes(git('ls-files', '--stage', '--debug', '--', 'unrelated.txt').stdout)\n")
    first = persist(work, "-m", "retain unrelated staging created before undo", "src")
    mismatch_ids(first, checked)
    assert "undo completed" in first.stdout
    assert "unrelated index entries and flags retained" in first.stdout
    assert value(work, "rev-parse", "HEAD") == start
    assert value(work, "diff", "--cached", "--name-only") == "unrelated.txt"
    assert value(work, "show", ":unrelated.txt") == "another actor staged this"
    entry = run(["git", "ls-files", "--stage", "--debug", "--", "unrelated.txt"], cwd=work)
    assert entry.stdout.encode().replace(b"\r\n", b"\n") == (work / ".post-index-entry").read_bytes()
    assert "M  unrelated.txt" in value(work, "status", "--porcelain")
    second = persist(work, "-m", "do not inherit another actor's staged change", "src")
    assert second.returncode == 1 and "unnamed staged paths" in second.stdout
    assert value(work, "diff", "--cached", "--name-only") == "unrelated.txt"
    assert value(work, "ls-remote", "origin", "refs/heads/main").startswith(start)
    assert not witness.exists()


@pytest.mark.parametrize("body", [
    "Path('hook-ran').write_bytes(b'yes')\n",
    "Path('hook-ran').write_bytes(b'yes')\nPath(sys.argv[1]).write_bytes(b'message rewritten by hook\\n')\n",
])
def test_unchanged_tree_and_message_only_hook_persist(tmp_path, body):
    work = make_repo(tmp_path)
    _, checked = checked_change(work)
    name = "commit-msg" if "sys.argv" in body else "pre-commit"
    hook(work, name, body)
    result = persist(work, "-m", "keep content even if message is rewritten", "README.md")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (work / "hook-ran").read_bytes() == b"yes"
    commit = value(work, "rev-parse", "HEAD")
    assert value(work, "rev-parse", f"{commit}^{{tree}}") == checked
    assert value(work, "ls-remote", "origin", "refs/heads/main").startswith(commit)
    if name == "commit-msg":
        assert value(work, "log", "-1", "--format=%s") == "message rewritten by hook"


@pytest.mark.parametrize("body, changed", [
    ("Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n", '"README.md"'),
    ("Path('added.txt').write_bytes(b'added by hook\\n')\ngit('add', 'added.txt')\n", '"added.txt"'),
    ("Path('README.md').unlink()\ngit('add', '-u')\n", '"README.md"'),
    ("git('update-index', '--chmod=+x', 'README.md')\n", '"README.md"'),
    ("Path('.hook-blob').write_bytes(b'hook-only blob\\n')\n"
     "blob = git('hash-object', '-w', '.hook-blob').stdout.decode().strip()\n"
     "git('-c', 'core.protectNTFS=false', 'update-index', '--add', '--cacheinfo', '100644,' + blob + ',odd\\nname-' + chr(233) + '.txt')\n",
     '"odd\\nname-\\u00e9.txt"'),
])
def test_whole_tree_mismatch_never_attempts_push_and_undo_preserves_work(tmp_path, body, changed):
    work = make_repo(tmp_path)
    start, checked = checked_change(work)
    (work / "unrelated.txt").write_bytes(b"unrelated working bytes\n")
    witness = witness_push(work)
    hook(work, "pre-commit", body)
    result = persist(work, "-m", "refuse changes to any part of the staged tree", "README.md")
    rejected = mismatch_ids(result, checked)
    assert changed in result.stdout
    assert "undo completed" in result.stdout
    assert value(work, "rev-parse", "HEAD") == start
    assert value(work, "write-tree") == value(work, "rev-parse", f"{start}^{{tree}}")
    assert value(work, "diff", "--cached", "--name-only") == ""
    assert value(work, "ls-remote", "origin", "refs/heads/main").startswith(start)
    assert not witness.exists()
    assert value(work, "show", f"{checked}:README.md") == "checked"
    assert (work / "unrelated.txt").read_bytes() == b"unrelated working bytes\n"
    assert value(work, "rev-parse", f"{rejected}^{{tree}}") != checked
    if "hook output" in body:
        assert (work / "README.md").read_bytes() == b"hook output\n"
    elif "unlink" in body:
        assert not (work / "README.md").exists()
    elif "added.txt" in body:
        assert (work / "added.txt").read_bytes() == b"added by hook\n"


def test_mismatch_bounds_paths_and_recovers_full_list(tmp_path):
    work = make_repo(tmp_path)
    _, checked = checked_change(work)
    hook(work, "pre-commit", "for n in range(13):\n"
         "    path = f'added-{n:02}.txt'\n"
         "    Path(path).write_bytes(b'hook addition')\n"
         "    git('add', path)\n")
    result = persist(work, "-m", "bound refusal while retaining all path names", "README.md")
    rejected = mismatch_ids(result, checked)
    assert "3 more path(s)" in result.stdout
    assert '"added-09.txt"' in result.stdout and '"added-10.txt"' not in result.stdout
    assert len(value(work, "diff", "--no-renames", "--name-only", checked, rejected).splitlines()) == 13


def test_revalidated_hook_output_can_land_without_rejected_commit(tmp_path):
    work = make_repo(tmp_path)
    _, checked = checked_change(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    first = persist(work, "-m", "refuse first hook rewrite for revalidation", "README.md")
    rejected = mismatch_ids(first, checked)
    assert (work / "README.md").read_bytes() == b"hook output\n"
    second = persist(work, "-m", "land the now checked hook output", "README.md")
    assert second.returncode == 0, second.stdout + second.stderr
    landed = value(work, "rev-parse", "HEAD")
    assert run(["git", "merge-base", "--is-ancestor", rejected, landed], cwd=work).returncode == 1
    assert value(work, "ls-remote", "origin", "refs/heads/main").startswith(landed)


def test_saved_tree_restore_is_path_scoped_and_accounts_for_additions(tmp_path):
    work = make_repo(tmp_path)
    (work / "secondary.txt").write_bytes(b"formatted secondary\n")
    value(work, "add", "secondary.txt")
    value(work, "commit", "-m", "seed a second path kept under active hook policy")
    value(work, "push", "origin", "main")
    _, checked = checked_change(work)
    # A tracked unrelated edit must survive the undo and the advised restore.
    (work / "unrelated.txt").write_bytes(b"unrelated edit\n")
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\n"
         "Path('added.txt').write_bytes(b'hook addition\\n')\ngit('add', 'README.md', 'added.txt')\n")
    result = persist(work, "-m", "retain the checked copy for path-scoped recovery", "README.md")
    mismatch_ids(result, checked)
    value(work, "restore", f"--source={checked}", "--worktree", "--", "README.md")
    (work / "added.txt").unlink()
    assert (work / "README.md").read_bytes().replace(b"\r\n", b"\n") == b"checked\n"
    assert (work / "unrelated.txt").read_bytes() == b"unrelated edit\n"
    assert value(work, "diff", "--cached", "--name-only") == ""
    # The unchanged conflicting policy reproduces the stop, not a landing.
    again = persist(work, "-m", "restoring against the conflicting hook still refuses", "README.md")
    mismatch_ids(again, checked)
    # The fixture holder reconciles only this path. The hook remains active
    # and checks another named path on the successful byte-exact retry.
    hook(work, "pre-commit", "Path('hook-active').write_bytes(b'yes')\n"
         "Path('secondary.txt').write_bytes(b'formatted secondary\\n')\ngit('add', 'secondary.txt')\n")
    value(work, "restore", f"--source={checked}", "--worktree", "--", "README.md")
    (work / "added.txt").unlink()
    (work / "secondary.txt").write_bytes(b"formatted secondary\n")
    value(work, "add", "README.md", "secondary.txt")
    intended = value(work, "write-tree")
    assert intended == checked
    assert_landed(work, persist(work, "-m", "land restored bytes with reconciled active hook policy", "README.md", "secondary.txt"), tree=intended)
    assert (work / "hook-active").exists()
    assert value(work, "show", "HEAD:README.md") == "checked"
    assert (work / "unrelated.txt").read_bytes() == b"unrelated edit\n"


def descendant_hook(work, inherited=True):
    env = "os.environ.copy()" if inherited else "dict(os.environ, GIT_REFLOG_ACTION='another-session')"
    hook(work, "post-commit", "once = Path('.post-commit-once')\n"
         "if not once.exists():\n"
         "    once.write_bytes(b'yes')\n"
         "    Path('concurrent.txt').write_bytes(b'concurrent work\\n')\n"
         "    git('add', 'concurrent.txt')\n"
         f"    git('commit', '-m', 'concurrent descendant commit', env={env})\n")


@pytest.mark.parametrize("inherited", [True, False])
def test_post_commit_descendant_is_never_undone(tmp_path, inherited):
    work = make_repo(tmp_path)
    start, checked = checked_change(work)
    witness = witness_push(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    descendant_hook(work, inherited)
    result = persist(work, "-m", "retain descendant even when it inherits the token", "README.md")
    rejected = mismatch_ids(result, checked)
    descendant = value(work, "rev-parse", "HEAD")
    assert value(work, "rev-parse", "HEAD^") == rejected
    assert "undo skipped: conditional branch update failed" in result.stdout
    assert "inspect remaining local history/index before retrying" in result.stdout
    assert value(work, "diff", "--cached", "--name-only") == ""
    assert value(work, "show", f"{descendant}:concurrent.txt") == "concurrent work"
    assert value(work, "ls-remote", "origin", "refs/heads/main").startswith(start)
    assert not witness.exists()


def test_equal_tree_but_moved_branch_refuses_before_push(tmp_path):
    work = make_repo(tmp_path)
    start, _ = checked_change(work)
    witness = witness_push(work)
    descendant_hook(work)
    result = persist(work, "-m", "refuse moved head even though checked trees match", "README.md")
    assert result.returncode == 1
    assert "branch moved off run commit" in result.stdout
    assert value(work, "log", "-1", "--format=%s") == "concurrent descendant commit"
    assert value(work, "ls-remote", "origin", "refs/heads/main").startswith(start)
    assert not witness.exists()


def test_reflog_disabled_repository_gains_evidence_without_config_change(tmp_path):
    work = make_repo(tmp_path)
    value(work, "config", "core.logAllRefUpdates", "false")
    shutil.rmtree(git_file(work, "logs"))
    _, checked = checked_change(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    result = persist(work, "-m", "record identity in a repository without reflogs", "README.md")
    mismatch_ids(result, checked)
    assert "undo completed" in result.stdout
    assert git_file(work, "logs/refs/heads/main").exists()
    assert value(work, "config", "core.logAllRefUpdates") == "false"


@pytest.mark.parametrize("effect, phrase", [
    ("log.unlink()\n", "branch reflog unavailable"),
    ("log.write_bytes(log.read_bytes() + log.read_bytes().splitlines()[-1] + b'\\n')\n", "ambiguous"),
])
def test_uncertain_identity_refuses_without_touching_history_or_index(tmp_path, effect, phrase):
    work = make_repo(tmp_path)
    start, _ = checked_change(work)
    witness = witness_push(work)
    hook(work, "post-commit", "log = Path(git('rev-parse', '--git-path', 'logs/refs/heads/main').stdout.decode().strip())\n" + effect)
    result = persist(work, "-m", "refuse uncertain identity without an undo", "README.md")
    assert result.returncode == 1 and phrase in result.stdout
    assert "no undo or push" in result.stdout
    assert value(work, "rev-parse", "HEAD") != start
    assert value(work, "diff", "--cached", "--name-only") == ""
    assert not witness.exists()


def test_held_index_lock_prevents_undo_and_is_not_removed(tmp_path):
    work = make_repo(tmp_path)
    start, checked = checked_change(work)
    witness = witness_push(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    hook(work, "post-commit", "Path(git('rev-parse', '--git-path', 'index.lock').stdout.decode().strip()).write_bytes(b'another owner')\n")
    result = persist(work, "-m", "a lock owned elsewhere must prevent undo", "README.md")
    rejected = mismatch_ids(result, checked)
    assert "undo skipped" in result.stdout
    assert value(work, "rev-parse", "HEAD") == rejected != start
    assert git_file(work, "index.lock").read_bytes() == b"another owner"
    assert not witness.exists()


def test_rejecting_hook_remains_in_force(tmp_path):
    work = make_repo(tmp_path)
    start, _ = checked_change(work)
    witness = witness_push(work)
    hook(work, "pre-commit", "Path('hook-ran').write_bytes(b'yes')\n"
         "sys.stderr.write('repository hook rejected this commit\\n')\nsys.exit(1)\n")
    result = persist(work, "-m", "repository hook rejection must stay effective", "README.md")
    assert result.returncode == 1
    assert result.stdout.startswith("not-persisted: git commit failed: ")
    assert "repository hook rejected this commit" in result.stdout
    assert len(result.stdout.splitlines()) == 1
    assert (work / "hook-ran").read_bytes() == b"yes"
    assert value(work, "rev-parse", "HEAD") == start
    assert not witness.exists()


@pytest.fixture
def implementation(monkeypatch):
    spec = importlib.util.spec_from_file_location("persist_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # The interpreter's capture streams belong to pytest, not this script.
    monkeypatch.setattr(module, "utf8_stdio", lambda: None)
    return module


def invoke_main(module, work, monkeypatch, capsys):
    monkeypatch.chdir(work)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "-m", "check deterministic race or failure", "README.md"])
    with pytest.raises(SystemExit) as stopped:
        module.main()
    return subprocess.CompletedProcess([], stopped.value.code, capsys.readouterr().out, "")


def test_expected_old_update_preserves_a_ref_race_and_exact_index(tmp_path, implementation, monkeypatch, capsys):
    work = make_repo(tmp_path)
    start, checked = checked_change(work)
    witness = witness_push(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    original = implementation.run_git
    observed = {}

    def race(*args, **kwargs):
        if args[0] == "update-ref":
            commit = value(work, "rev-parse", "HEAD")
            observed["index"] = git_file(work, "index").read_bytes()
            observed["head"] = value(work, "commit-tree", f"{start}^{{tree}}", "-p", commit,
                                     "-m", "concurrent ref-only writer")
            value(work, "update-ref", "refs/heads/main", observed["head"], commit)
        return original(*args, **kwargs)

    monkeypatch.setattr(implementation, "run_git", race)
    result = invoke_main(implementation, work, monkeypatch, capsys)
    mismatch_ids(result, checked)
    assert "undo skipped: conditional branch update failed" in result.stdout
    assert value(work, "rev-parse", "HEAD") == observed["head"]
    assert git_file(work, "index").read_bytes() == observed["index"]
    assert not git_file(work, "index.lock").exists() and not witness.exists()


def test_index_install_failure_reports_incomplete_undo(tmp_path, implementation, monkeypatch, capsys):
    work = make_repo(tmp_path)
    start, checked = checked_change(work)
    witness = witness_push(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")

    def denied(*args):
        raise OSError("injected index replacement failure")

    monkeypatch.setattr(implementation.os, "replace", denied)
    result = invoke_main(implementation, work, monkeypatch, capsys)
    mismatch_ids(result, checked)
    assert "undo incomplete: branch update ran but index restoration failed" in result.stdout
    assert "inspect remaining local history/index before retrying" in result.stdout
    assert value(work, "rev-parse", "HEAD") == start
    assert value(work, "diff", "--cached", "--name-only") == "README.md"
    assert not git_file(work, "index.lock").exists() and not witness.exists()


def test_branch_movement_after_update_reports_observed_incomplete_recovery(tmp_path, implementation, monkeypatch, capsys):
    work = make_repo(tmp_path)
    start, checked = checked_change(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    real_replace = os.replace
    observed = {}

    def move_then_install(source, target):
        observed["head"] = value(work, "commit-tree", f"{start}^{{tree}}", "-p", start,
                                 "-m", "new ref writer after conditional update")
        value(work, "update-ref", "refs/heads/main", observed["head"], start)
        real_replace(source, target)

    monkeypatch.setattr(implementation.os, "replace", move_then_install)
    result = invoke_main(implementation, work, monkeypatch, capsys)
    mismatch_ids(result, checked)
    assert "undo incomplete" in result.stdout and "intervening work was retained" in result.stdout
    assert value(work, "rev-parse", "HEAD") == observed["head"]
    assert value(work, "write-tree") == value(work, "rev-parse", f"{start}^{{tree}}")


def test_push_uses_compared_commit_even_if_branch_moves_after_inspection(tmp_path, implementation, monkeypatch, capsys):
    work = make_repo(tmp_path)
    start, checked = checked_change(work)
    original = implementation.run_git
    observed = {}

    def race(*args, **kwargs):
        if args[0] == "push":
            observed["pushed"] = args[-1].split(":")[0]
            observed["head"] = value(work, "commit-tree", f"{start}^{{tree}}", "-p", observed["pushed"],
                                     "-m", "unchecked concurrent ref")
            value(work, "update-ref", "refs/heads/main", observed["head"], observed["pushed"])
        return original(*args, **kwargs)

    monkeypatch.setattr(implementation, "run_git", race)
    monkeypatch.chdir(work)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "-m", "push the checked object explicitly", "README.md"])
    implementation.main()
    assert capsys.readouterr().out.startswith("persisted:")
    assert value(work, "rev-parse", "HEAD") == observed["head"]
    assert value(work, "ls-remote", "origin", "refs/heads/main").startswith(observed["pushed"])
    assert value(work, "rev-parse", f"{observed['pushed']}^{{tree}}") == checked


def test_linked_worktree_undo_uses_its_own_index(tmp_path):
    work = make_repo(tmp_path)
    linked = tmp_path / "linked"
    value(work, "worktree", "add", "-b", "linked", str(linked))
    value(linked, "push", "-u", "origin", "linked")
    start, checked = checked_change(linked)
    main_index = git_file(work, "index").read_bytes()
    hook(linked, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    result = persist(linked, "-m", "restore only the linked worktree index", "README.md")
    mismatch_ids(result, checked)
    assert "undo completed" in result.stdout
    assert value(linked, "rev-parse", "HEAD") == start
    assert value(linked, "diff", "--cached", "--name-only") == ""
    assert git_file(work, "index").read_bytes() == main_index


def test_changed_symbolic_branch_prevents_undo_of_recorded_branch(tmp_path):
    work = make_repo(tmp_path)
    _, checked = checked_change(work)
    witness = witness_push(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    hook(work, "post-commit", "git('update-ref', 'refs/heads/another', 'HEAD')\n"
         "git('symbolic-ref', 'HEAD', 'refs/heads/another')\n")
    result = persist(work, "-m", "do not undo after symbolic branch movement", "README.md")
    rejected = mismatch_ids(result, checked)
    assert "undo skipped: symbolic branch changed" in result.stdout
    assert value(work, "symbolic-ref", "HEAD") == "refs/heads/another"
    assert value(work, "rev-parse", "refs/heads/main") == rejected
    assert value(work, "diff", "--cached", "--name-only") == ""
    assert not witness.exists()


def test_equal_tree_but_changed_symbolic_branch_refuses_push(tmp_path):
    work = make_repo(tmp_path)
    start, _ = checked_change(work)
    witness = witness_push(work)
    hook(work, "post-commit", "git('update-ref', 'refs/heads/another', 'HEAD')\n"
         "git('symbolic-ref', 'HEAD', 'refs/heads/another')\n")
    result = persist(work, "-m", "refuse equal trees on a changed symbolic branch", "README.md")
    assert result.returncode == 1 and "branch moved off run commit" in result.stdout
    assert value(work, "symbolic-ref", "HEAD") == "refs/heads/another"
    assert value(work, "ls-remote", "origin", "refs/heads/main").startswith(start)
    assert not witness.exists()


def test_inconsistent_reflog_parent_never_authorizes_undo(tmp_path):
    work = make_repo(tmp_path)
    start, _ = checked_change(work)
    witness = witness_push(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    # Retain a real descendant, then leave only a token-matching event with
    # inconsistent old-object evidence. Its parent exposes the inconsistency.
    descendant_hook(work)
    program = git_file(work, "hooks/post-commit.py")
    program.write_bytes(program.read_bytes() +
        ("log = Path(git('rev-parse', '--git-path', 'logs/refs/heads/main').stdout.decode().strip())\n"
         "lines = log.read_bytes().splitlines()\n"
         "if len(lines) >= 2 and os.environ.get('GIT_REFLOG_ACTION', '').startswith('persist-'):\n"
         "    last = lines[-1].split(b' ', 1)\n"
         f"    log.write_bytes(b'{start}' + b' ' + last[1] + b'\\n')\n").encode("ascii"))
    result = persist(work, "-m", "do not trust a token whose parent disagrees", "README.md")
    assert result.returncode == 1
    assert "does not have the exact recorded parents" in result.stdout
    assert "no undo or push" in result.stdout
    assert value(work, "log", "-1", "--format=%s") == "concurrent descendant commit"
    assert value(work, "diff", "--cached", "--name-only") == ""
    assert not witness.exists()


def test_missing_run_event_never_authorizes_undo(tmp_path):
    work = make_repo(tmp_path)
    _, _ = checked_change(work)
    hook(work, "post-commit", "log = Path(git('rev-parse', '--git-path', 'logs/refs/heads/main').stdout.decode().strip())\n"
         "log.write_bytes(log.read_bytes().replace(os.environ['GIT_REFLOG_ACTION'].encode(), b'other-action'))\n")
    result = persist(work, "-m", "missing run event cannot establish identity", "README.md")
    assert result.returncode == 1 and "missing or ambiguous" in result.stdout
    assert "no undo or push" in result.stdout
    assert value(work, "diff", "--cached", "--name-only") == ""


def test_inconsistent_preceding_reflog_event_refuses_identity(tmp_path):
    work = make_repo(tmp_path)
    start, _ = checked_change(work)
    witness = witness_push(work)
    hook(work, "post-commit",
         "log = Path(git('rev-parse', '--git-path', 'logs/refs/heads/main').stdout.decode().strip())\n"
         "lines = log.read_bytes().splitlines()\n"
         f"other = git('commit-tree', 'HEAD^{{tree}}', '-p', '{start}', '-m', 'other event').stdout.strip()\n"
         "fields, message = lines[-2].split(b'\\t', 1)\n"
         "parts = fields.split(b' ')\n"
         "parts[1] = other\n"
         "lines[-2] = b' '.join(parts) + b'\\t' + message\n"
         "log.write_bytes(b'\\n'.join(lines) + b'\\n')\n")
    result = persist(work, "-m", "require parent and preceding reflog evidence to agree", "README.md")
    assert result.returncode == 1 and "reflog transition disagrees" in result.stdout
    assert "no undo or push" in result.stdout
    assert value(work, "rev-parse", "HEAD") != start
    assert value(work, "diff", "--cached", "--name-only") == ""
    assert not witness.exists()


def test_index_preparation_failure_changes_neither_head_nor_index(tmp_path, implementation, monkeypatch, capsys):
    work = make_repo(tmp_path)
    _, checked = checked_change(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    original = implementation.run_git
    observed = {}

    def denied(*args, **kwargs):
        if "read-tree" in args:
            observed["head"] = value(work, "rev-parse", "HEAD")
            observed["index"] = git_file(work, "index").read_bytes()
            return subprocess.CompletedProcess([], 1, b"", b"injected preparation error")
        return original(*args, **kwargs)

    monkeypatch.setattr(implementation, "run_git", denied)
    result = invoke_main(implementation, work, monkeypatch, capsys)
    mismatch_ids(result, checked)
    assert "undo skipped: could not prepare restored index" in result.stdout
    assert value(work, "rev-parse", "HEAD") == observed["head"]
    assert git_file(work, "index").read_bytes() == observed["index"]


@pytest.mark.parametrize("change, reason", [
    ("unrelated", "unrelated index entries or flags would change"),
    ("content", "run's index paths do not match the recorded start"),
    ("flags", "index entry flags would change"),
    ("format", "unrecognized index inspection record"),
])
def test_prepared_index_invariants_refuse_before_moving_ref(tmp_path, implementation, monkeypatch, capsys, change, reason):
    work = make_repo(tmp_path)
    _, checked = checked_change(work)
    witness = witness_push(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    original = implementation.run_git
    observed = {}

    def corrupt_preparation(*args, **kwargs):
        if args[0] == "ls-files" and change == "format" and kwargs.get("env"):
            return subprocess.CompletedProcess([], 0, b"unknown inspection format", b"")
        result = original(*args, **kwargs)
        if args[0] == "read-tree":
            observed["head"] = value(work, "rev-parse", "HEAD")
            observed["index"] = git_file(work, "index").read_bytes()
            env = kwargs["env"]
            if change == "unrelated":
                original("update-index", "--force-remove", "unrelated.txt", env=env)
            elif change == "content":
                blob = value(work, "rev-parse", "HEAD:README.md")
                original("update-index", "--cacheinfo", "100644," + blob + ",README.md", env=env)
            elif change == "flags":
                original("update-index", "--assume-unchanged", "README.md", env=env)
        return result

    monkeypatch.setattr(implementation, "run_git", corrupt_preparation)
    result = invoke_main(implementation, work, monkeypatch, capsys)
    rejected = mismatch_ids(result, checked)
    assert "undo skipped" in result.stdout and reason in result.stdout, result.stdout
    assert value(work, "rev-parse", "HEAD") == rejected
    if change != "format":
        assert git_file(work, "index").read_bytes() == observed["index"]
    assert not git_file(work, "index.lock").exists() and not witness.exists()


def test_index_lock_excludes_normal_git_writes_during_undo(tmp_path, implementation, monkeypatch, capsys):
    work = make_repo(tmp_path)
    start, checked = checked_change(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    real_replace = os.replace
    attempts = []

    def try_git_before_install(source, target):
        (work / "concurrent.txt").write_bytes(b"concurrent working edit\n")
        attempts.append(run(["git", "add", "concurrent.txt"], cwd=work))
        attempts.append(run(["git", "commit", "--allow-empty", "-m", "concurrent writer"], cwd=work))
        real_replace(source, target)

    monkeypatch.setattr(implementation.os, "replace", try_git_before_install)
    result = invoke_main(implementation, work, monkeypatch, capsys)
    mismatch_ids(result, checked)
    assert all(attempt.returncode != 0 and "index.lock" in attempt.stderr for attempt in attempts)
    assert "undo completed" in result.stdout
    assert value(work, "rev-parse", "HEAD") == start
    assert value(work, "diff", "--cached", "--name-only") == ""
    assert (work / "concurrent.txt").read_bytes() == b"concurrent working edit\n"


@pytest.mark.parametrize("move", ["index", "symbolic", "unrelated", "flags"])
def test_final_recovery_verification_detects_later_index_or_symbolic_movement(tmp_path, implementation, monkeypatch, capsys, move):
    work = make_repo(tmp_path)
    start, checked = checked_change(work)
    hook(work, "pre-commit", "Path('README.md').write_bytes(b'hook output\\n')\ngit('add', 'README.md')\n")
    real_replace = os.replace
    observed = {}

    def install_then_move(source, target):
        observed["commit"] = value(work, "reflog", "show", "--format=%H", "-n", "2", "main").splitlines()[-1]
        real_replace(source, target)
        if move == "index":
            value(work, "read-tree", observed["commit"])
        elif move == "symbolic":
            value(work, "update-ref", "refs/heads/another", start)
            value(work, "symbolic-ref", "HEAD", "refs/heads/another")
        elif move == "unrelated":
            (work / "unrelated.txt").write_bytes(b"new staged work after install\n")
            value(work, "add", "unrelated.txt")
        else:
            value(work, "update-index", "--skip-worktree", "unrelated.txt")

    monkeypatch.setattr(implementation.os, "replace", install_then_move)
    result = invoke_main(implementation, work, monkeypatch, capsys)
    rejected = mismatch_ids(result, checked)
    assert "undo incomplete" in result.stdout
    if move == "index":
        assert value(work, "write-tree") == value(work, "rev-parse", f"{rejected}^{{tree}}")
    elif move == "symbolic":
        assert value(work, "symbolic-ref", "HEAD") == "refs/heads/another"
    elif move == "unrelated":
        assert value(work, "show", ":unrelated.txt") == "new staged work after install"
        assert value(work, "diff", "--cached", "--name-only") == "unrelated.txt"
    else:
        assert value(work, "ls-files", "-v", "--", "unrelated.txt") == "S unrelated.txt"


def assert_landed(work, result, parents=None, tree=None, remote="origin", branch="main"):
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("persisted:")
    commit = value(work, "rev-parse", "HEAD")
    if parents is not None:
        assert value(work, "rev-list", "--parents", "-n", "1", commit).split() == [commit, *parents]
    if tree is not None:
        assert value(work, "rev-parse", f"{commit}^{{tree}}") == tree
    assert value(work, "ls-remote", remote, f"refs/heads/{branch}").split()[0] == commit
    return commit


def merge_fixture(work, shape="clean"):
    """Return recorded start/target with an in-progress merge, or a conflict."""
    base = value(work, "rev-parse", "HEAD")
    value(work, "checkout", "-b", "target")
    if shape == "conflict":
        (work / "README.md").write_bytes(b"target content\n")
    elif shape != "equal":
        (work / "target.txt").write_bytes(b"target content\n")
    value(work, "add", "README.md" if shape == "conflict" else ".")
    value(work, "commit", "--allow-empty", "-m", "target for catch-up")
    target = value(work, "rev-parse", "HEAD")
    value(work, "checkout", "main")
    if shape not in {"ff", "equal"}:
        (work / "README.md").write_bytes(b"branch content\n")
        value(work, "add", "README.md")
        value(work, "commit", "-m", "diverge the landing branch")
    elif shape == "equal":
        value(work, "commit", "--allow-empty", "-m", "diverge with the same tree")
    start = value(work, "rev-parse", "HEAD")
    value(work, "push", "origin", "main")
    merging = run(["git", "merge", "--no-commit", "--no-ff", target], cwd=work)
    assert merging.returncode == (1 if shape == "conflict" else 0), merging.stdout + merging.stderr
    assert value(work, "rev-parse", "HEAD") == start
    assert git_file(work, "MERGE_HEAD").read_text().strip() == target
    assert base != target
    return start, target


def refused_state(work):
    return (value(work, "rev-parse", "HEAD"), git_file(work, "index").read_bytes(),
            value(work, "ls-remote", "origin", "refs/heads/main"),
            git_file(work, "MERGE_HEAD").read_bytes() if git_file(work, "MERGE_HEAD").exists() else None)


@pytest.mark.parametrize("paths", [("owned.txt",), ("owned",)])
def test_named_staging_lands_current_working_bytes(tmp_path, paths):
    work = make_repo(tmp_path)
    name = "owned/file.txt" if paths == ("owned",) else "owned.txt"
    (work / name).parent.mkdir(exist_ok=True)
    (work / name).write_bytes(b"old staged bytes\n")
    value(work, "add", name)
    (work / name).write_bytes(b"current checked bytes\n")
    (work / "unrelated.txt").write_bytes(b"unrelated working edit\n")
    result = persist(work, "-m", "land current named content, including inherited staging", *paths)
    assert_landed(work, result)
    assert value(work, "show", f"HEAD:{name}") == "current checked bytes"
    assert value(work, "show", "HEAD:unrelated.txt") == "seed unrelated"


def test_named_staged_deletion_lands(tmp_path):
    work = make_repo(tmp_path)
    value(work, "rm", "README.md")
    assert_landed(work, persist(work, "-m", "land the deletion the session explicitly names", "README.md"))
    assert value(work, "ls-tree", "HEAD", "README.md") == ""


@pytest.mark.parametrize("remedy", ["name", "unstage"])
def test_unnamed_staging_lists_paths_and_both_remedies_land(tmp_path, remedy):
    work = make_repo(tmp_path)
    (work / "owned").mkdir()
    for name in ("owned/file.txt", "owned-sibling.txt", "omitted.txt"):
        (work / name).write_bytes(b"intended working content\n")
        value(work, "add", name)
    before = refused_state(work)
    witness = witness_push(work)
    first = persist(work, "-m", "do not claim a directory's similarly named sibling", "owned")
    assert first.returncode == 1
    assert '"omitted.txt"' in first.stdout and '"owned-sibling.txt"' in first.stdout
    assert '"owned/file.txt"' not in first.stdout
    assert before == refused_state(work) and not witness.exists()
    if remedy == "name":
        args = ["owned", "owned-sibling.txt", "omitted.txt"]
    else:
        value(work, "reset", "HEAD", "--", "owned-sibling.txt", "omitted.txt")
        args = ["owned"]
    assert_landed(work, persist(work, "-m", "apply the refusal's staged ownership remedy", *args))
    for name in ("owned-sibling.txt", "omitted.txt"):
        assert bool(value(work, "ls-tree", "HEAD", name)) == (remedy == "name")
        assert (work / name).read_bytes() == b"intended working content\n"


@pytest.mark.parametrize("shape", ["clean", "conflict", "ff", "equal"])
@pytest.mark.parametrize("additional", [False, True])
def test_merge_lands_complete_tree_and_ordered_parents(tmp_path, shape, additional):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work, shape)
    if shape == "conflict":
        (work / "README.md").write_bytes(b"resolved content\n")
        value(work, "add", "README.md")
    args = []
    if additional:
        (work / "extra.txt").write_bytes(b"further named work\n")
        args = ["extra.txt"]
        value(work, "add", "extra.txt")
    checked = value(work, "write-tree")
    if additional:
        value(work, "reset", "HEAD", "--", "extra.txt")
    (work / "unrelated.txt").write_bytes(b"unrelated edit\n")
    result = persist(work, "-m", "land catch-up through the checked persistence route", *args)
    assert_landed(work, result, [start, target], checked)
    assert not git_file(work, "MERGE_HEAD").exists()
    assert value(work, "show", "HEAD:unrelated.txt") == "seed unrelated"
    assert (work / "unrelated.txt").read_bytes() == b"unrelated edit\n"


@pytest.mark.parametrize("named", [False, True])
def test_unresolved_merge_refuses_before_staging_then_resolution_lands(tmp_path, named):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work, "conflict")
    before = refused_state(work)
    witness = witness_push(work)
    args = ["README.md"] if named else []
    first = persist(work, "-m", "conflict markers must never become checked content", *args)
    assert first.returncode == 1 and "unresolved conflicts" in first.stdout
    assert before == refused_state(work) and not witness.exists()
    (work / "README.md").write_bytes(b"resolved and checked\n")
    value(work, "add", "README.md")
    checked = value(work, "write-tree")
    assert_landed(work, persist(work, "-m", "land after resolving and staging the conflict"), [start, target], checked)


def checked_receipt(work, commit):
    return (work / value(work, "rev-parse", "--git-common-dir")).resolve() / "persist-changes" / "checked-merges" / (commit + ".json")


def protect_main(work):
    origin = Path(value(work, "remote", "get-url", "origin"))
    hook(origin, "pre-receive", "Path('receive-attempted').write_bytes(b'push')\n"
         "if b'refs/heads/main' in sys.stdin.buffer.read():\n"
         "    sys.stderr.write('protected branch requires a pull request\\n')\n"
         "    sys.exit(1)\n")
    return origin / "receive-attempted"


def publish_checked_elsewhere(work, commit, start):
    """Follow the skill's protected-branch route, retaining pending work."""
    value(work, "checkout", "-b", "publication", commit)
    value(work, "update-ref", "refs/heads/main", start, commit)
    value(work, "push", "-u", "origin", "publication")
    assert value(work, "rev-parse", "main") == start
    assert value(work, "ls-remote", "origin", "refs/heads/publication").split()[0] == commit
    assert value(work, "rev-parse", "HEAD") == commit


@pytest.mark.parametrize("ref_format", ["files", "reftable"])
def test_checked_merge_receipt_survives_rejected_push_and_routes_existing_commit(tmp_path, ref_format):
    work = make_repo(tmp_path, ref_format=ref_format)
    start, target = merge_fixture(work)
    checked = value(work, "write-tree")
    witness = protect_main(work)
    first = persist(work, "-m", "retain checked merge through protected push rejection")
    assert first.returncode == 1 and "push failed" in first.stdout
    assert "protected branch requires a pull request" in first.stdout
    commit = value(work, "rev-parse", "HEAD")
    assert value(work, "rev-list", "--parents", "-n", "1", commit).split() == [commit, start, target]
    assert value(work, "rev-parse", f"{commit}^{{tree}}") == checked
    assert witness.exists() and not git_file(work, "MERGE_HEAD").exists()
    receipt = json.loads(checked_receipt(work, commit).read_bytes())
    assert receipt["commit"] == commit and receipt["checked_tree"] == checked
    assert receipt["parents"] == [start, target] and receipt["start"] == start
    witness.unlink()
    (work / "pending.txt").write_bytes(b"older pending staging\n")
    value(work, "add", "pending.txt")
    (work / "pending.txt").write_bytes(b"pending named work\n")
    for args in ([], ["pending.txt"]):
        before = refused_state(work)
        result = persist(work, "-m", "route the prior checked commit without new staging", *args)
        assert result.returncode == 1 and "previous checked merge" in result.stdout
        assert commit in result.stdout and "push-failure route" in result.stdout
        assert "restart" not in result.stdout and "back out" not in result.stdout
        assert before == refused_state(work) and not witness.exists()
        assert (work / "pending.txt").read_bytes() == b"pending named work\n"
    publish_checked_elsewhere(work, commit, start)
    assert value(work, "rev-list", "--parents", "-n", "1", "HEAD").split() == [commit, start, target]
    assert (work / "pending.txt").read_bytes() == b"pending named work\n"


@pytest.mark.parametrize("named", [False, True])
def test_external_merge_refusal_and_back_out_redo_remedy(tmp_path, named):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work)
    checked = value(work, "write-tree")
    value(work, "commit", "-m", "a merge made outside persistence")
    (work / "pending.txt").write_bytes(b"pending work to retain\n")
    before = refused_state(work)
    witness = witness_push(work)
    first = persist(work, "-m", "refuse an external merge before staging anything", *(["pending.txt"] if named else []))
    assert first.returncode == 1 and "cannot establish that it made and checked" in first.stdout
    assert "--no-commit --no-ff" in first.stdout and "back" in first.stdout
    assert before == refused_state(work) and not witness.exists()
    saved = (work / "target.txt").read_bytes()
    value(work, "reset", "--mixed", start)
    (work / "target.txt").unlink()
    value(work, "merge", "--no-commit", "--no-ff", target)
    (work / "target.txt").write_bytes(saved)
    value(work, "add", "target.txt")
    assert_landed(work, persist(work, "-m", "land the preserved merge through the instructed route"), [start, target], checked)
    assert (work / "pending.txt").read_bytes() == b"pending work to retain\n"


@pytest.mark.parametrize("ref_format", ["files", "reftable"])
def test_linked_worktree_checked_merge_uses_common_receipt_and_original_reflog(tmp_path, ref_format):
    work = make_repo(tmp_path, ref_format=ref_format)
    start, target = merge_fixture(work)
    protect_main(work)
    result = persist(work, "-m", "keep the checked merge for linked worktree routing")
    assert result.returncode == 1 and "push failed" in result.stdout
    commit = value(work, "rev-parse", "HEAD")
    linked = tmp_path / "linked"
    value(work, "worktree", "add", "-b", "linked", str(linked), commit)
    value(linked, "branch", "--set-upstream-to=origin/main")
    assert checked_receipt(linked, commit) == checked_receipt(work, commit)
    result = persist(linked, "-m", "route the original checked merge from a different ref")
    assert result.returncode == 1 and "previous checked merge" in result.stdout
    assert value(linked, "rev-list", "--parents", "-n", "1", "HEAD").split() == [commit, start, target]


def prepare_merge_restart(work, start, target):
    # The refusal promises no working-file restoration. Save chosen content
    # before preparing only affected paths, never reset unrelated working files.
    value(work, "restore", f"--source={start}", "--worktree", "--", "README.md")
    for name in ("target.txt", "hook-added.txt"):
        (work / name).unlink(missing_ok=True)
    value(work, "merge", "--no-commit", "--no-ff", target)


@pytest.mark.parametrize("remedy", ["accept", "restore"])
def test_merge_mismatch_both_complete_remedies_land_with_active_hook(tmp_path, remedy):
    work = make_repo(tmp_path)
    (work / "secondary.txt").write_bytes(b"formatted secondary\n")
    value(work, "add", "secondary.txt")
    value(work, "commit", "-m", "seed another actively formatted path")
    start, target = merge_fixture(work)
    checked = value(work, "write-tree")
    value(work, "update-index", "--skip-worktree", "unrelated.txt")
    (work / "unrelated.txt").write_bytes(b"unrelated hidden working edit\n")
    flags = value(work, "ls-files", "--stage", "--debug", "--", "unrelated.txt")
    witness = witness_push(work)
    hook(work, "pre-commit",
         "Path('hook-active').write_bytes(b'yes')\n"
         "Path('secondary.txt').write_bytes(b'formatted secondary\\n')\n"
         "git('add', 'secondary.txt')\n"
         "if not Path('.byte-exact-policy').exists():\n"
         "    Path('target.txt').write_bytes(b'accepted formatter bytes\\n')\n"
         "    Path('hook-added.txt').write_bytes(b'formatter addition\\n')\n"
         "    Path('README.md').unlink(missing_ok=True)\n"
         "    git('add', 'target.txt', 'hook-added.txt')\n"
         "    git('update-index', '--remove', 'README.md')\n")
    first = persist(work, "-m", "refuse hook changed merge while preserving recovery content")
    rejected = mismatch_ids(first, checked, merge=True)
    assert "undo completed" in first.stdout and not witness.exists()
    assert value(work, "rev-parse", "HEAD") == start
    assert value(work, "write-tree") == value(work, "rev-parse", f"{start}^{{tree}}")
    assert not git_file(work, "MERGE_HEAD").exists()
    assert value(work, "ls-files", "--stage", "--debug", "--", "unrelated.txt") == flags
    if remedy == "accept":
        intended = value(work, "rev-parse", f"{rejected}^{{tree}}")
        saved = {name: (work / name).read_bytes() if (work / name).exists() else None
                 for name in ("target.txt", "README.md", "hook-added.txt")}
        prepare_merge_restart(work, start, target)
        for name, content in saved.items():
            if content is None:
                (work / name).unlink(missing_ok=True)
            else:
                (work / name).write_bytes(content)
        value(work, "add", "-A", "--", *saved)
    else:
        # A restore with policy unchanged must fail again without publication.
        prepare_merge_restart(work, start, target)
        value(work, "restore", f"--source={checked}", "--worktree", "--", "README.md", "target.txt")
        value(work, "add", "README.md", "target.txt")
        negative = persist(work, "-m", "unchanged conflicting hook policy repeats the merge mismatch")
        mismatch_ids(negative, checked, merge=True)
        assert "undo completed" in negative.stdout and not witness.exists()
        # The fixture holder excludes only byte-exact paths; the same hook
        # still runs and formats secondary.txt on the final landing.
        (work / ".byte-exact-policy").write_bytes(b"exclude exact paths\n")
        prepare_merge_restart(work, start, target)
        value(work, "restore", f"--source={checked}", "--worktree", "--", "README.md", "target.txt")
        value(work, "add", "README.md", "target.txt")
        intended = checked
    (work / "hook-active").unlink()
    result = persist(work, "-m", "land the revalidated merge with both parents and hooks active")
    landed = assert_landed(work, result, [start, target], intended)
    assert (work / "hook-active").exists() and witness.exists()
    assert run(["git", "merge-base", "--is-ancestor", rejected, landed], cwd=work).returncode == 1
    assert (work / "unrelated.txt").read_bytes() == b"unrelated hidden working edit\n"
    assert value(work, "ls-files", "--stage", "--debug", "--", "unrelated.txt") == flags


@pytest.mark.parametrize("damage", ["missing", "malformed", "schema", "bool-schema", "tree", "commit", "start",
                                    "parents", "ref", "action", "duplicate", "missing-log", "ambiguous-log", "preceding-log"])
def test_unidentifiable_checked_merge_preserves_state_and_gives_truthful_route(tmp_path, damage):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work)
    protect_main(work)
    first = persist(work, "-m", "produce real checked evidence before damaging one element")
    assert first.returncode == 1 and "push failed" in first.stdout
    commit = value(work, "rev-parse", "HEAD")
    path = checked_receipt(work, commit)
    record = json.loads(path.read_bytes())
    if damage == "missing":
        path.unlink()
    elif damage == "malformed":
        path.write_bytes(b"{malformed")
    elif damage == "duplicate":
        path.write_bytes((json.dumps(record)[:-1] + ', "commit": "' + commit + '"}').encode("utf-8"))
    elif damage.endswith("-log"):
        log = git_file(work, "logs/refs/heads/main")
        if damage == "missing-log":
            value(work, "reflog", "expire", "--expire=all", "main")
        elif damage == "ambiguous-log":
            log.write_bytes(log.read_bytes() + log.read_bytes().splitlines()[-1] + b"\n")
        else:
            lines = log.read_bytes().splitlines()
            fields, message = lines[-2].split(b"\t", 1)
            parts = fields.split(b" ")
            parts[1] = target.encode("ascii")
            lines[-2] = b" ".join(parts) + b"\t" + message
            log.write_bytes(b"\n".join(lines) + b"\n")
    else:
        key, replacement = {
            "schema": ("schema_version", 99), "bool-schema": ("schema_version", True),
            "tree": ("checked_tree", value(work, "rev-parse", f"{start}^{{tree}}")),
            "commit": ("commit", target), "start": ("start", target),
            "parents": ("parents", [target, start]), "ref": ("branch_ref", "HEAD"),
            "action": ("reflog_action", "persist-" + "0" * 32),
        }[damage]
        record[key] = replacement
        path.write_bytes(json.dumps(record).encode("utf-8"))
    (work / "pending.txt").write_bytes(b"do not stage pending work\n")
    before = refused_state(work)
    witness = protect_main(work)
    witness.unlink(missing_ok=True)
    result = persist(work, "-m", "uncertain evidence never authorizes publication", "pending.txt")
    assert result.returncode == 1 and "cannot establish that it made and checked" in result.stdout
    assert "bypassed" not in result.stdout
    assert "--no-commit --no-ff" in result.stdout
    assert before == refused_state(work) and not witness.exists()
    assert (work / "pending.txt").read_bytes() == b"do not stage pending work\n"
    if damage == "missing":
        # Apply the uncertain-evidence route all the way to a new checked merge.
        value(work, "reset", "--mixed", start)
        (work / "target.txt").unlink()
        value(work, "merge", "--no-commit", "--no-ff", target)
        redo = persist(work, "-m", "redo an unidentifiable merge through the checked route")
        assert redo.returncode == 1 and "protected branch requires a pull request" in redo.stdout
        rechecked = value(work, "rev-parse", "HEAD")
        assert value(work, "rev-list", "--parents", "-n", "1", rechecked).split() == [rechecked, start, target]
        assert value(work, "rev-parse", "HEAD^{tree}") == record["checked_tree"]
        assert checked_receipt(work, rechecked).exists()
        publish_checked_elsewhere(work, rechecked, start)


def test_copied_receipt_does_not_claim_a_same_shaped_external_merge(tmp_path):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work)
    protect_main(work)
    first = persist(work, "-m", "make a checked merge for the copied evidence control")
    assert first.returncode == 1 and "push failed" in first.stdout
    checked = value(work, "rev-parse", "HEAD")
    record = json.loads(checked_receipt(work, checked).read_bytes())
    value(work, "reset", "--hard", start)
    value(work, "merge", "--no-ff", target, "-m", "external merge with identical parents and tree")
    external = value(work, "rev-parse", "HEAD")
    assert external != checked
    record["commit"] = external
    checked_receipt(work, external).write_bytes(json.dumps(record).encode("utf-8"))
    before = refused_state(work)
    result = persist(work, "-m", "copied evidence cannot establish the external commit's ownership")
    assert result.returncode == 1 and "cannot establish that it made and checked" in result.stdout
    assert before == refused_state(work)


def invoke_args(module, work, monkeypatch, capsys, *args):
    monkeypatch.chdir(work)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "-m", "exercise a deterministic injected boundary", *args])
    code = 0
    try:
        module.main()
    except SystemExit as stopped:
        code = stopped.code
    return subprocess.CompletedProcess([], code, capsys.readouterr().out, "")


def test_receipt_write_failure_stops_before_push_without_undo(tmp_path, implementation, monkeypatch, capsys):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work)
    checked = value(work, "write-tree")
    witness = witness_push(work)
    real_replace = os.replace

    def deny_receipt(source, destination):
        if Path(destination).suffix == ".json":
            raise OSError("injected receipt retention failure")
        real_replace(source, destination)

    monkeypatch.setattr(implementation.os, "replace", deny_receipt)
    result = invoke_args(implementation, work, monkeypatch, capsys)
    assert result.returncode == 1 and "receipt could not be retained" in result.stdout
    commit = value(work, "rev-parse", "HEAD")
    assert commit in result.stdout and "no push or undo" in result.stdout
    assert value(work, "rev-list", "--parents", "-n", "1", commit).split() == [commit, start, target]
    assert value(work, "rev-parse", f"{commit}^{{tree}}") == checked
    assert not witness.exists() and not checked_receipt(work, commit).exists()
    assert not list(checked_receipt(work, commit).parent.glob(".receipt-*"))
    result = persist(work, "-m", "missing retained evidence requires the unidentifiable route")
    assert result.returncode == 1 and "cannot establish that it made and checked" in result.stdout


def test_receipt_read_failure_grants_no_ownership(tmp_path, implementation, monkeypatch, capsys):
    work = make_repo(tmp_path)
    merge_fixture(work)
    protect_main(work)
    assert "push failed" in persist(work, "-m", "retain evidence for a read failure control").stdout
    receipt = checked_receipt(work, value(work, "rev-parse", "HEAD"))
    original = Path.read_bytes

    def denied(path):
        if path == receipt:
            raise OSError("injected evidence read error")
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", denied)
    before = refused_state(work)
    result = invoke_args(implementation, work, monkeypatch, capsys)
    assert "cannot establish that it made and checked" in result.stdout and "evidence read error" in result.stdout
    assert before == refused_state(work)


@pytest.mark.parametrize("bad", [".", "*", ":/"])
def test_broad_staging_remedies_land_only_literal_intended_content(tmp_path, bad):
    work = make_repo(tmp_path)
    (work / "intended.txt").write_bytes(b"intended\n")
    (work / "excluded.txt").write_bytes(b"excluded\n")
    before = refused_state(work)
    first = persist(work, "-m", "obtain the broad staging refusal before its remedy", bad)
    assert first.returncode == 1 and "refused" in first.stdout
    assert before == refused_state(work)
    assert_landed(work, persist(work, "-m", "follow refusal by naming only the intended path", "intended.txt"))
    assert value(work, "ls-tree", "HEAD", "excluded.txt") == ""


def test_detached_head_remedy_uses_existing_published_branch(tmp_path):
    work = make_repo(tmp_path)
    value(work, "checkout", "--detach")
    (work / "intended.txt").write_bytes(b"intended\n")
    first = persist(work, "-m", "obtain detached head refusal before checking out", "intended.txt")
    assert first.returncode == 1 and "check out a branch first" in first.stdout
    value(work, "checkout", "main")
    assert_landed(work, persist(work, "-m", "land after checking out the existing published branch", "intended.txt"))


def test_missing_remote_branch_remedy_deliberately_publishes_then_lands(tmp_path):
    work = make_repo(tmp_path)
    value(work, "checkout", "-b", "published-later")
    (work / "intended.txt").write_bytes(b"intended\n")
    first = persist(work, "-m", "obtain missing remote refusal before deliberate publication", "intended.txt")
    assert first.returncode == 1 and "push it deliberately first" in first.stdout
    assert value(work, "ls-remote", "origin", "refs/heads/published-later") == ""
    value(work, "push", "-u", "origin", "published-later")
    assert_landed(work, persist(work, "-m", "land after deliberately publishing the existing branch", "intended.txt"), branch="published-later")


def test_multiple_remote_remedy_sets_upstream_and_moves_only_selected_remote(tmp_path):
    work = make_repo(tmp_path)
    fork = tmp_path / "fork.git"
    value(tmp_path, "init", "--bare", "-b", "main", str(fork))
    value(work, "remote", "add", "fork", str(fork))
    value(work, "push", "fork", "main")
    value(work, "branch", "--unset-upstream")
    origin_before = value(work, "ls-remote", "origin", "refs/heads/main")
    (work / "intended.txt").write_bytes(b"intended\n")
    first = persist(work, "-m", "obtain the refusal that asks for an explicit upstream", "intended.txt")
    assert first.returncode == 1 and "set an upstream" in first.stdout
    value(work, "branch", "--set-upstream-to=fork/main")
    assert_landed(work, persist(work, "-m", "land after selecting fork as the explicit upstream", "intended.txt"), remote="fork")
    assert value(work, "ls-remote", "origin", "refs/heads/main") == origin_before


def test_no_path_ordinary_remedy_names_paths_and_lands(tmp_path):
    work = make_repo(tmp_path)
    (work / "intended.txt").write_bytes(b"intended\n")
    value(work, "add", "intended.txt")
    before = refused_state(work)
    first = persist(work, "-m", "ordinary invocations must name their intended content")
    assert first.returncode == 1 and "requires named paths" in first.stdout
    assert before == refused_state(work)
    assert_landed(work, persist(work, "-m", "name the intended path after the ordinary refusal", "intended.txt"))


def test_protected_ordinary_push_remedy_publishes_same_checked_commit(tmp_path):
    work = make_repo(tmp_path)
    start, checked = checked_change(work)
    protect_main(work)
    result = persist(work, "-m", "route ordinary checked commit after protected rejection", "README.md")
    assert result.returncode == 1 and "protected branch requires a pull request" in result.stdout
    commit = value(work, "rev-parse", "HEAD")
    assert commit in result.stdout and value(work, "rev-parse", "HEAD^{tree}") == checked
    (work / "pending.txt").write_bytes(b"pending work\n")
    publish_checked_elsewhere(work, commit, start)
    assert value(work, "rev-list", "--parents", "-n", "1", commit).split() == [commit, start]
    assert (work / "pending.txt").read_bytes() == b"pending work\n"


def test_published_external_merge_is_usable_despite_stale_tracking(tmp_path):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work)
    value(work, "commit", "-m", "published external merge")
    merge = value(work, "rev-parse", "HEAD")
    value(work, "push", "origin", "main")
    value(work, "update-ref", "refs/remotes/origin/main", start)
    (work / "pending.txt").write_bytes(b"new work after published merge\n")
    assert_landed(work, persist(work, "-m", "allow work after a merge already published on the actual remote", "pending.txt"), [merge])
    assert value(work, "rev-list", "--parents", "-n", "1", merge).split() == [merge, start, target]


def test_publication_fetches_unknown_actual_tip_and_recognizes_merge_ancestor(tmp_path):
    work = make_repo(tmp_path)
    merge_fixture(work)
    value(work, "commit", "-m", "external merge published before the remote advances")
    merge = value(work, "rev-parse", "HEAD")
    value(work, "push", "origin", "main")
    other = tmp_path / "other"
    value(tmp_path, "clone", str(tmp_path / "origin.git"), str(other))
    value(other, "config", "user.email", "other@example.com")
    value(other, "config", "user.name", "other")
    (other / "remote-only.txt").write_bytes(b"remote moved\n")
    value(other, "add", "remote-only.txt")
    value(other, "commit", "-m", "new tip not present in the caller's object store")
    tip = value(other, "rev-parse", "HEAD")
    value(other, "push", "origin", "main")
    assert run(["git", "cat-file", "-e", tip], cwd=work).returncode != 0
    (work / "pending.txt").write_bytes(b"local new work\n")
    result = persist(work, "-m", "published ancestor stays usable with an unknown actual remote tip", "pending.txt")
    assert result.returncode == 1 and "push failed" in result.stdout
    assert "cannot establish that it made and checked" not in result.stdout
    assert value(work, "rev-parse", "HEAD^") == merge
    assert value(work, "show", "HEAD:pending.txt") == "local new work"
    assert value(work, "cat-file", "-t", tip) == "commit"


def test_unpushed_one_parent_head_keeps_existing_behavior(tmp_path):
    work = make_repo(tmp_path)
    (work / "earlier.txt").write_bytes(b"earlier external one-parent work\n")
    value(work, "add", "earlier.txt")
    value(work, "commit", "-m", "external one-parent commit remains in scope unchanged")
    earlier = value(work, "rev-parse", "HEAD")
    (work / "pending.txt").write_bytes(b"pending work\n")
    assert_landed(work, persist(work, "-m", "retain the original behavior for an unpushed one-parent head", "pending.txt"), [earlier])


def test_absent_remote_never_advises_publishing_unchecked_external_merge(tmp_path):
    work = make_repo(tmp_path)
    merge_fixture(work)
    value(work, "commit", "-m", "external merge has not been checked")
    value(tmp_path / "origin.git", "update-ref", "-d", "refs/heads/main")
    result = persist(work, "-m", "classify unchecked merges before absent branch publication advice")
    assert result.returncode == 1 and "cannot establish that it made and checked" in result.stdout
    assert "push it deliberately first" not in result.stdout


def test_staged_escaped_names_remain_readable_on_one_line(tmp_path):
    work = make_repo(tmp_path)
    blob = value(work, "hash-object", "README.md")
    odd = "odd\nname-" + chr(233) + ".txt"
    value(work, "-c", "core.protectNTFS=false", "update-index", "--add", "--cacheinfo", "100644," + blob + "," + odd)
    (work / "intended.txt").write_bytes(b"intended\n")
    result = persist(work, "-m", "show omitted paths safely without changing their staging", "intended.txt")
    assert result.returncode == 1 and '"odd\\nname-\\u00e9.txt"' in result.stdout
    assert len(result.stdout.splitlines()) == 1 and result.stdout.isascii()
    value(work, "-c", "core.protectNTFS=false", "update-index", "--force-remove", odd)
    assert_landed(work, persist(work, "-m", "land after removing only the escaped omitted entry", "intended.txt"))


@pytest.mark.parametrize("interference", ["descendant", "lock", "ref-race", "linked", "staging"])
def test_merge_undo_retains_concurrent_work_and_uses_worktree_index(tmp_path, implementation, monkeypatch, capsys, interference):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work)
    main_index = None
    if interference == "linked":
        value(work, "merge", "--abort")
        main_index = git_file(work, "index").read_bytes()
        linked = tmp_path / "linked"
        value(work, "worktree", "add", "-b", "linked", str(linked), start)
        value(linked, "push", "-u", "origin", "linked")
        value(linked, "merge", "--no-commit", "--no-ff", target)
        main = work
        work = linked
    checked = value(work, "write-tree")
    witness = witness_push(work)
    hook(work, "pre-commit", "Path('target.txt').write_bytes(b'hook rewrite\\n')\ngit('add', 'target.txt')\n")
    observed = {}
    if interference == "descendant":
        descendant_hook(work)
    elif interference == "lock":
        hook(work, "post-commit", "Path(git('rev-parse', '--git-path', 'index.lock').stdout.decode().strip()).write_bytes(b'held by another actor')\n")
    elif interference == "staging":
        hook(work, "post-commit", "Path('pending.txt').write_bytes(b'another actors staging\\n')\n"
             "git('add', 'pending.txt')\ngit('update-index', '--skip-worktree', 'unrelated.txt')\n"
             "Path('.index-entry').write_bytes(git('ls-files', '--stage', '--debug', '--', 'pending.txt').stdout)\n")
    elif interference == "ref-race":
        original = implementation.run_git

        def race(*args, **kwargs):
            if args[0] == "update-ref":
                commit = value(work, "rev-parse", "HEAD")
                observed["index"] = git_file(work, "index").read_bytes()
                observed["head"] = value(work, "commit-tree", f"{start}^{{tree}}", "-p", commit,
                                         "-m", "concurrent merge ref-only writer")
                value(work, "update-ref", "refs/heads/main", observed["head"], commit)
            return original(*args, **kwargs)

        monkeypatch.setattr(implementation, "run_git", race)
    result = invoke_args(implementation, work, monkeypatch, capsys)
    rejected = mismatch_ids(result, checked, merge=True)
    assert not witness.exists() and not checked_receipt(work, rejected).exists()
    assert not git_file(work, "MERGE_HEAD").exists()
    if interference == "descendant":
        assert "undo skipped" in result.stdout
        assert value(work, "rev-parse", "HEAD^") == rejected
        assert value(work, "show", "HEAD:concurrent.txt") == "concurrent work"
    elif interference == "lock":
        assert "undo skipped" in result.stdout and value(work, "rev-parse", "HEAD") == rejected
        assert git_file(work, "index.lock").read_bytes() == b"held by another actor"
    elif interference == "ref-race":
        assert "undo skipped" in result.stdout
        assert value(work, "rev-parse", "HEAD") == observed["head"]
        assert git_file(work, "index").read_bytes() == observed["index"]
    else:
        assert "undo completed" in result.stdout and value(work, "rev-parse", "HEAD") == start
        if interference == "linked":
            assert git_file(main, "index").read_bytes() == main_index
        else:
            assert value(work, "show", ":pending.txt") == "another actors staging"
            current = run(["git", "ls-files", "--stage", "--debug", "--", "pending.txt"], cwd=work)
            assert current.stdout.encode().replace(b"\r\n", b"\n") == (work / ".index-entry").read_bytes()
            assert value(work, "ls-files", "-v", "--", "unrelated.txt") == "S unrelated.txt"


def test_merge_identity_rejects_a_replaced_second_parent(tmp_path):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work)
    other = value(work, "commit-tree", f"{target}^{{tree}}", "-p", target, "-m", "replacement second parent")
    witness = witness_push(work)
    hook(work, "pre-commit", f"Path(git('rev-parse', '--git-path', 'MERGE_HEAD').stdout.decode().strip()).write_bytes(b'{other}\\n')\n")
    result = persist(work, "-m", "do not publish a merge whose second parent changed during the hook")
    assert result.returncode == 1 and "exact recorded parents" in result.stdout
    commit = value(work, "rev-parse", "HEAD")
    assert value(work, "rev-list", "--parents", "-n", "1", commit).split() == [commit, start, other]
    assert not witness.exists() and not checked_receipt(work, commit).exists()
    assert "no undo or push" in result.stdout


def test_conflict_reintroduced_after_staging_gets_resolve_remedy_before_tree_write(tmp_path, implementation, monkeypatch, capsys):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work, "conflict")
    base = value(work, "merge-base", start, target)
    (work / "README.md").write_bytes(b"resolved\n")
    value(work, "add", "README.md")
    original = implementation.run_git
    attempted = []

    def introduce_conflict(*args, **kwargs):
        if "write-tree" in args:
            attempted.append("write-tree")
        result = original(*args, **kwargs)
        if args[:2] == ("--literal-pathspecs", "add"):
            value(work, "read-tree", "--reset", start)
            value(work, "read-tree", "-m", "-i", base, start, target)
        return result

    monkeypatch.setattr(implementation, "run_git", introduce_conflict)
    result = invoke_args(implementation, work, monkeypatch, capsys, "README.md")
    assert result.returncode == 1 and "unresolved conflicts" in result.stdout
    assert "resolve and stage them first" in result.stdout
    assert attempted == [] and value(work, "rev-parse", "HEAD") == start
    assert value(work, "ls-files", "--unmerged")


@pytest.mark.parametrize("damage", ["empty", "malformed", "noncommit", "symbolic", "unreadable", "verification-error"])
def test_invalid_merge_state_refuses_without_staging_named_work(tmp_path, implementation, monkeypatch, capsys, damage):
    work = make_repo(tmp_path)
    merge_fixture(work)
    path = git_file(work, "MERGE_HEAD")
    if damage == "empty":
        path.write_bytes(b"")
    elif damage == "malformed":
        path.write_bytes(b"invalid-object-id\n")
    elif damage == "noncommit":
        path.write_bytes((value(work, "hash-object", "README.md") + "\n").encode("ascii"))
    elif damage == "symbolic":
        path.write_bytes(b"target\n")
    elif damage == "verification-error":
        original = implementation.run_git
        head = path.read_bytes().strip()

        def failed_verification(*args, **kwargs):
            if args[:2] == ("rev-parse", "--verify"):
                return subprocess.CompletedProcess([], 1, head + b"\n", b"injected verification I/O failure")
            return original(*args, **kwargs)

        monkeypatch.setattr(implementation, "run_git", failed_verification)
    else:
        original = Path.read_bytes

        def denied(candidate):
            if candidate == path:
                raise OSError("injected merge state read failure")
            return original(candidate)

        monkeypatch.setattr(Path, "read_bytes", denied)
    (work / "pending.txt").write_bytes(b"pending work\n")
    index = git_file(work, "index").read_bytes()
    result = invoke_args(implementation, work, monkeypatch, capsys, "target.txt", "pending.txt")
    assert result.returncode == 1 and "merge" in result.stdout
    assert git_file(work, "index").read_bytes() == index
    assert value(work, "ls-files", "pending.txt") == ""


def test_external_merge_with_non_script_reflog_action_cannot_gain_ownership(tmp_path):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work)
    tree = value(work, "write-tree")
    env = dict(os.environ, GIT_REFLOG_ACTION="external-action")
    result = subprocess.run(["git", "commit", "-m", "external merge with a genuine different reflog action"],
                            cwd=work, env=env, stdin=subprocess.DEVNULL, capture_output=True)
    assert result.returncode == 0, result.stderr
    commit = value(work, "rev-parse", "HEAD")
    record = {"schema_version": 1, "commit": commit, "checked_tree": tree,
              "start": start, "parents": [start, target], "branch_ref": "refs/heads/main",
              "reflog_action": "external-action"}
    path = checked_receipt(work, commit)
    path.parent.mkdir(parents=True)
    path.write_bytes(json.dumps(record).encode("utf-8"))
    before = refused_state(work)
    result = persist(work, "-m", "a matching external action is not this script's commit evidence")
    assert result.returncode == 1 and "cannot establish that it made and checked" in result.stdout
    assert before == refused_state(work)


def test_uncertain_publication_does_not_advise_back_out_of_published_merge(tmp_path, implementation, monkeypatch, capsys):
    work = make_repo(tmp_path)
    merge_fixture(work)
    value(work, "commit", "-m", "publish the merge before an observation failure")
    value(work, "push", "origin", "main")
    original = implementation.run_git

    def unavailable(*args, **kwargs):
        if args[:2] == ("rev-list", "--reverse"):
            return subprocess.CompletedProcess([], 2, b"", b"injected publication observation failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(implementation, "run_git", unavailable)
    (work / "pending.txt").write_bytes(b"pending work\n")
    before = refused_state(work)
    result = invoke_args(implementation, work, monkeypatch, capsys, "pending.txt")
    assert result.returncode == 1 and "cannot establish merge publication" in result.stdout
    assert "inspect current remote/local history" in result.stdout and "back the merge out" not in result.stdout
    assert before == refused_state(work)


def test_reftable_expired_evidence_cannot_authorize_checked_merge(tmp_path):
    work = make_repo(tmp_path, ref_format="reftable")
    merge_fixture(work)
    protect_main(work)
    first = persist(work, "-m", "retain checked receipt before expiring reftable evidence")
    assert first.returncode == 1 and "push failed" in first.stdout
    commit = value(work, "rev-parse", "HEAD")
    assert checked_receipt(work, commit).exists()
    value(work, "reflog", "expire", "--expire=all", "main")
    before = refused_state(work)
    result = persist(work, "-m", "receipt alone cannot replace missing reftable evidence")
    assert result.returncode == 1 and "cannot establish that it made and checked" in result.stdout
    assert before == refused_state(work)


@pytest.mark.parametrize("route", ["new", "ff", "deleted-checked", "unknown-other-tip"])
def test_remote_wide_publication_keeps_published_merge_usable(tmp_path, route):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work)
    if route == "deleted-checked":
        value(work, "merge", "--abort")
        value(work, "checkout", "-b", "feature", start)
        value(work, "push", "-u", "origin", "feature")
        value(work, "merge", "--no-commit", "--no-ff", target)
        assert_landed(work, persist(work, "-m", "publish checked merge before its branch is deleted"),
                      [start, target], branch="feature")
        merge = value(work, "rev-parse", "HEAD")
        assert checked_receipt(work, merge).exists()
        value(work, "push", "origin", f"{merge}:refs/heads/main")
        value(work, "push", "origin", "--delete", "feature")
    else:
        value(work, "commit", "-m", "external merge published on main")
        merge = value(work, "rev-parse", "HEAD")
        value(work, "push", "origin", "main")
        value(work, "checkout", "-b", "feature", merge if route == "new" else start)
        if route != "new":
            value(work, "push", "-u", "origin", "feature")
            value(work, "merge", "--ff-only", merge)
    unknown = None
    if route == "unknown-other-tip":
        other = tmp_path / "other"
        value(tmp_path, "clone", str(tmp_path / "origin.git"), str(other))
        value(other, "config", "user.email", "other@example.com")
        value(other, "config", "user.name", "other")
        (other / "remote-only.txt").write_bytes(b"remote moved\n")
        value(other, "add", "remote-only.txt")
        value(other, "commit", "-m", "advance the other remote branch beyond the published merge")
        unknown = value(other, "rev-parse", "HEAD")
        value(other, "push", "origin", "main")
        assert run(["git", "cat-file", "-e", unknown], cwd=work).returncode != 0
    remote_main = value(work, "ls-remote", "origin", "refs/heads/main")
    witness = witness_push(work)
    (work / "pending.txt").write_bytes(b"new work after a published merge\n")
    if route in {"new", "deleted-checked"}:
        before = refused_state(work)
        result = persist(work, "-m", "published merge gets the ordinary deliberate publication remedy", "pending.txt")
        assert result.returncode == 1 and "push it deliberately first" in result.stdout
        assert "back the merge out" not in result.stdout and "previous checked merge" not in result.stdout
        assert before == refused_state(work) and not witness.exists()
        value(work, "push", "-u", "origin", "feature")
    result = persist(work, "-m", "land ordinary work after a merge published elsewhere on this remote", "pending.txt")
    assert_landed(work, result, [merge], branch="feature")
    assert value(work, "ls-remote", "origin", "refs/heads/main") == remote_main
    if unknown is not None:
        assert value(work, "cat-file", "-t", unknown) == "commit"


@pytest.mark.parametrize("kind", ["external", "mismatch-descendant"])
def test_buried_unchecked_merge_refuses_and_recovery_preserves_later_work(tmp_path, kind):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work)
    witness = witness_push(work)
    if kind == "mismatch-descendant":
        checked = value(work, "write-tree")
        hook(work, "pre-commit", "Path('target.txt').write_bytes(b'accepted hook rewrite\\n')\ngit('add', 'target.txt')\n")
        descendant_hook(work)
        result = persist(work, "-m", "a rewritten merge left beneath a concurrent descendant must not ride later")
        rejected = mismatch_ids(result, checked, merge=True)
        assert "undo skipped" in result.stdout and not witness.exists()
        git_file(work, "hooks/post-commit").unlink()
    else:
        value(work, "commit", "-m", "external unchecked merge")
        rejected = value(work, "rev-parse", "HEAD")
        for name in ("later-one.txt", "later-two.txt"):
            (work / name).write_bytes((name + "\n").encode("ascii"))
            value(work, "add", name)
            value(work, "commit", "-m", "later ordinary work " + name)
    saved_head = value(work, "rev-parse", "HEAD")
    assert saved_head != rejected and not checked_receipt(work, rejected).exists()
    later_paths = value(work, "diff", "--name-only", rejected, saved_head).splitlines()
    later_patch = run(["git", "diff", "--binary", rejected, saved_head], cwd=work).stdout.encode("utf-8")
    (work / "pending.txt").write_bytes(b"older staged pending\n")
    value(work, "add", "pending.txt")
    (work / "pending.txt").write_bytes(b"newer working pending\n")
    (work / "unrelated.txt").write_bytes(b"unrelated edit to retain\n")
    before = refused_state(work)
    result = persist(work, "-m", "inspect every unpushed merge before staging named pending work", "pending.txt")
    assert result.returncode == 1 and "cannot establish that it made and checked" in result.stdout
    assert rejected in result.stdout and saved_head in result.stdout
    assert "every later commit" in result.stdout and "recovery ref" in result.stdout
    assert before == refused_state(work) and not witness.exists()
    assert (work / "pending.txt").read_bytes() == b"newer working pending\n"
    # Follow the refusal: preserve both history and pending index/working bytes,
    # then rebuild checked ancestry and reapply later work from the saved head.
    recovery = "refs/persist-changes/recovery/" + saved_head
    assert f"git update-ref {recovery} {saved_head}" in result.stdout
    value(work, "update-ref", recovery, saved_head)
    pending_bytes = tmp_path / "pending-working.bin"
    unrelated_bytes = tmp_path / "unrelated-working.bin"
    pending_bytes.write_bytes((work / "pending.txt").read_bytes())
    unrelated_bytes.write_bytes((work / "unrelated.txt").read_bytes())
    value(work, "stash", "push", "--include-untracked", "-m", "save pending content before merge recovery")
    value(work, "reset", "--mixed", start)
    value(work, "restore", f"--source={start}", "--worktree", "--", "README.md")
    for name in ["target.txt", *later_paths]:
        (work / name).unlink(missing_ok=True)
    value(work, "merge", "--no-commit", "--no-ff", target)
    value(work, "restore", f"--source={rejected}", "--worktree", "--", "README.md", "target.txt")
    value(work, "add", "README.md", "target.txt")
    intended_merge = value(work, "write-tree")
    assert_landed(work, persist(work, "-m", "land revalidated chosen merge content through the script"),
                  [start, target], intended_merge)
    repaired_merge = value(work, "rev-parse", "HEAD")
    applied = subprocess.run(["git", "apply", "--binary"], cwd=work, input=later_patch,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert applied.returncode == 0, applied.stderr
    assert_landed(work, persist(work, "-m", "reapply saved later work without the rejected merge ancestry", *later_paths),
                  [repaired_merge])
    assert value(work, "rev-parse", "HEAD^{tree}") == value(work, "rev-parse", f"{saved_head}^{{tree}}")
    assert run(["git", "merge-base", "--is-ancestor", rejected, "HEAD"], cwd=work).returncode == 1
    assert value(work, "rev-parse", recovery) == saved_head
    value(work, "stash", "apply", "--index")
    # Git checkout/stash conversion can translate line endings. The separately
    # saved working bytes supply exact restoration alongside the saved index.
    (work / "pending.txt").write_bytes(pending_bytes.read_bytes())
    (work / "unrelated.txt").write_bytes(unrelated_bytes.read_bytes())
    assert value(work, "show", ":pending.txt") == "older staged pending"
    assert (work / "pending.txt").read_bytes() == b"newer working pending\n"
    assert (work / "unrelated.txt").read_bytes() == b"unrelated edit to retain\n"


@pytest.mark.parametrize("source", ["tag", "stale-tracking"])
def test_publication_requires_a_current_branch_on_a_configured_remote(tmp_path, source):
    work = make_repo(tmp_path)
    merge_fixture(work)
    value(work, "commit", "-m", "external merge outside the selected remote's branches")
    merge = value(work, "rev-parse", "HEAD")
    if source == "tag":
        value(work, "tag", "published-tag", merge)
        value(work, "push", "origin", "published-tag")
    else:
        value(work, "update-ref", "refs/remotes/origin/stale", merge)
    (work / "pending.txt").write_bytes(b"pending work\n")
    before = refused_state(work)
    witness = witness_push(work)
    result = persist(work, "-m", "tags and stale local refs grant no branch publication", "pending.txt")
    assert result.returncode == 1 and "cannot establish that it made and checked" in result.stdout
    assert before == refused_state(work) and not witness.exists()


@pytest.mark.parametrize("damage", ["valid", "missing", "reflog"])
def test_buried_checked_merge_requires_receipt_and_reflog_before_ordinary_landing(tmp_path, damage):
    work = make_repo(tmp_path)
    merge_fixture(work)
    protect_main(work)
    result = persist(work, "-m", "retain a checked unpublished merge beneath later ordinary work")
    assert result.returncode == 1 and "push failed" in result.stdout
    merge = value(work, "rev-parse", "HEAD")
    Path(value(work, "remote", "get-url", "origin")).joinpath("hooks/pre-receive").unlink()
    (work / "later.txt").write_bytes(b"later ordinary work\n")
    value(work, "add", "later.txt")
    value(work, "commit", "-m", "an ordinary descendant of a checked merge")
    head = value(work, "rev-parse", "HEAD")
    if damage == "missing":
        checked_receipt(work, merge).unlink()
    elif damage == "reflog":
        value(work, "reflog", "expire", "--expire=all", "main")
    (work / "pending.txt").write_bytes(b"pending work\n")
    before = refused_state(work)
    witness = witness_push(work)
    result = persist(work, "-m", "all buried unpublished merges need actual checked evidence", "pending.txt")
    if damage == "valid":
        assert_landed(work, result, [head])
        assert value(work, "show", "HEAD:later.txt") == "later ordinary work"
    else:
        assert result.returncode == 1 and "cannot establish that it made and checked" in result.stdout
        assert merge in result.stdout and before == refused_state(work) and not witness.exists()


@pytest.mark.parametrize("position", ["first-parent", "side-parent"])
def test_checked_merge_cannot_hide_an_unchecked_merge_ancestor(tmp_path, implementation, monkeypatch, position):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work)
    value(work, "commit", "-m", "earlier external unchecked merge")
    unchecked = value(work, "rev-parse", "HEAD")
    if position == "side-parent":
        value(work, "reset", "--hard", start)
        later_target = unchecked
    else:
        later_target = value(work, "commit-tree", f"{start}^{{tree}}", "-p", start,
                             "-m", "another target for the later checked merge")
    later_start = value(work, "rev-parse", "HEAD")
    value(work, "merge", "--no-commit", "--no-ff", later_target)
    tree = value(work, "write-tree")
    action = "persist-" + "1" * 32
    committed = subprocess.run(["git", "-c", "core.logAllRefUpdates=true", "commit", "-m", "historical checked merge"],
                               cwd=work, env=dict(os.environ, GIT_REFLOG_ACTION=action),
                               stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert committed.returncode == 0, committed.stderr
    checked = value(work, "rev-parse", "HEAD")
    parents = [later_start, later_target]
    assert value(work, "rev-parse", "HEAD^{tree}") == tree
    # Retain genuine post-comparison evidence for the historical shape that the
    # pre-repair script could create; a checked newer merge proves no older one.
    with monkeypatch.context() as context:
        context.chdir(work)
        implementation.retain_checked_merge("refs/heads/main", later_start, checked, tree, parents, action)
        assert implementation.prior_checked_merge(checked, parents) == (True, "")
    if position == "side-parent":
        (work / "later.txt").write_bytes(b"later ordinary work\n")
        value(work, "add", "later.txt")
        value(work, "commit", "-m", "one-parent head retaining the unchecked side ancestry")
    head = value(work, "rev-parse", "HEAD")
    before = refused_state(work)
    witness = witness_push(work)
    (work / "pending.txt").write_bytes(b"pending work\n")
    result = persist(work, "-m", "a checked newer merge never grants ownership to older ancestry", "pending.txt")
    assert result.returncode == 1 and unchecked in result.stdout
    assert "cannot establish that it made and checked" in result.stdout
    assert "previous checked merge" not in result.stdout and before == refused_state(work) and not witness.exists()
    if position == "first-parent":
        recovery = "refs/persist-changes/recovery/" + head
        value(work, "update-ref", recovery, head)
        value(work, "reset", "--mixed", start)
        (work / "target.txt").unlink()
        value(work, "merge", "--no-commit", "--no-ff", target)
        assert_landed(work, persist(work, "-m", "rebuild the refused earlier merge through persistence"), [start, target])
        repaired = value(work, "rev-parse", "HEAD")
        value(work, "merge", "--no-commit", "--no-ff", later_target)
        assert_landed(work, persist(work, "-m", "rebuild the later merge rather than flattening its ancestry"),
                      [repaired, later_target], tree)
        assert value(work, "rev-parse", recovery) == head
        assert (work / "pending.txt").read_bytes() == b"pending work\n"
        assert run(["git", "merge-base", "--is-ancestor", unchecked, "HEAD"], cwd=work).returncode == 1


@pytest.mark.parametrize("failure", ["listing", "malformed", "ambiguous", "invalid-id", "fetch", "snapshot-moved", "walk"])
def test_remote_publication_uncertainty_refuses_without_back_out_advice(tmp_path, implementation, monkeypatch, capsys, failure):
    work = make_repo(tmp_path)
    merge_fixture(work)
    value(work, "commit", "-m", "merge already published before observation uncertainty")
    value(work, "push", "origin", "main")
    original = implementation.run_git
    unknown = "f" * 40

    def uncertain(*args, **kwargs):
        if args[:2] == ("ls-remote", "--heads"):
            if failure == "listing":
                return subprocess.CompletedProcess([], 1, b"", b"injected listing failure")
            if failure == "malformed":
                return subprocess.CompletedProcess([], 0, b"incomplete-listing\n", b"")
            if failure == "ambiguous":
                result = original(*args, **kwargs)
                return subprocess.CompletedProcess([], 0, result.stdout * 2, b"")
            if failure == "invalid-id":
                listing = ("invalid-id-" + chr(233) + "\trefs/heads/main\n").encode("utf-8")
                return subprocess.CompletedProcess([], 0, listing, b"")
            if failure in {"fetch", "snapshot-moved"}:
                return subprocess.CompletedProcess([], 0, (unknown + "\trefs/heads/main\n").encode("ascii"), b"")
        if args[0] == "fetch" and failure == "fetch":
            return subprocess.CompletedProcess([], 1, b"", b"injected fetch failure")
        if args[:2] == ("rev-list", "--reverse") and failure == "walk":
            return subprocess.CompletedProcess([], 128, b"", b"injected ancestry traversal failure")
        return original(*args, **kwargs)

    monkeypatch.setattr(implementation, "run_git", uncertain)
    (work / "pending.txt").write_bytes(b"pending work\n")
    before = refused_state(work)
    witness = witness_push(work)
    result = invoke_args(implementation, work, monkeypatch, capsys, "pending.txt")
    assert result.returncode == 1 and "cannot establish merge publication" in result.stdout
    assert "back the merge out" not in result.stdout and "push it deliberately first" not in result.stdout
    assert before == refused_state(work) and not witness.exists()


def add_remote_branch_tips(work, remote, count, parent=None):
    """One import creates distinct advertised tips without per-branch launches."""
    repository = Path(value(work, "remote", "get-url", remote))
    parent = parent or value(work, "rev-parse", "HEAD")
    records = []
    for number in range(count):
        message = f"remote branch tip {number}\n".encode("ascii")
        records.append(f"commit refs/heads/batch-{number:04d}\n"
                       "committer tester <t@example.com> 1700000000 +0000\n"
                       f"data {len(message)}\n".encode("ascii") + message
                       + f"from {parent}\n\n".encode("ascii"))
    imported = subprocess.run(["git", "fast-import", "--quiet"], cwd=repository,
                              input=b"".join(records), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    assert imported.returncode == 0, imported.stderr


def test_many_remote_tips_keep_launches_below_windows_limit(tmp_path, implementation, monkeypatch, capsys):
    work = make_repo(tmp_path)
    start = value(work, "rev-parse", "HEAD")
    add_remote_branch_tips(work, "origin", 1000)
    # Make availability true before replacing the legacy per-tip lookup with a
    # cheap witness. The new batched lookup and ancestry walk still use Git.
    value(work, "fetch", "origin")
    tips = value(work, "ls-remote", "--heads", "origin").splitlines()
    legacy = ["git", "rev-list", start, "--not", *[line.split()[0] for line in tips]]
    assert len(subprocess.list2cmdline(legacy)) > 32767
    original = subprocess.run
    launches = []

    def bounded(command, **kwargs):
        launches.append((command, kwargs))
        if len(subprocess.list2cmdline(command)) > 32767:
            raise OSError("Windows command line exceeds 32767 characters")
        if command[:3] == ["git", "cat-file", "-e"]:
            return subprocess.CompletedProcess(command, 0, b"", b"")
        return original(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", bounded)
    (work / "pending.txt").write_bytes(b"work on a remote with many branches\n")
    result = invoke_args(implementation, work, monkeypatch, capsys, "pending.txt")
    assert_landed(work, result, [start])
    walks = [(command, kwargs) for command, kwargs in launches if command[1:3] == ["rev-list", "--reverse"]]
    assert walks and all("--stdin" in command for command, _ in walks)
    assert all("input" in kwargs and "stdout" in kwargs and "stderr" in kwargs for _, kwargs in walks)
    availability = [command for command, _ in launches if command[1] == "cat-file"]
    assert len(availability) == 1


@pytest.mark.parametrize("stdin_supported", [True, False])
def test_missing_remote_tips_are_fetched_in_bounded_batches(tmp_path, implementation, monkeypatch, capsys, stdin_supported):
    work = make_repo(tmp_path)
    start = value(work, "rev-parse", "HEAD")
    add_remote_branch_tips(work, "origin", 40)
    original = subprocess.run
    fetches = []

    def observed(command, **kwargs):
        if command[:3] == ["git", "fetch", "-h"] and not stdin_supported:
            return subprocess.CompletedProcess(command, 129, b"", b"old fetch help without stdin support\n")
        if command[:2] == ["git", "fetch"] and "-h" not in command:
            fetches.append((command, kwargs))
            if not stdin_supported and "--stdin" in command:
                return subprocess.CompletedProcess(command, 129, b"", b"unknown option stdin\n")
        return original(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", observed)
    (work / "pending.txt").write_bytes(b"work after one batched object refresh\n")
    result = invoke_args(implementation, work, monkeypatch, capsys, "pending.txt")
    assert_landed(work, result, [start])
    if stdin_supported:
        assert len(fetches) == 1
        command, streams = fetches[0]
        assert "--stdin" in command and len(streams["input"].splitlines()) == 40
        assert "stdout" in streams and "stderr" in streams
    else:
        assert len(fetches) == 3
        assert all(len(command) <= 20 for command, _ in fetches)
        assert all("stdin" in streams and "capture_output" in streams for _, streams in fetches)


@pytest.mark.parametrize("route", ["external", "checked", "absent-selected", "unknown-other-tip"])
def test_merge_published_on_another_remote_takes_ordinary_landing(tmp_path, route):
    work = make_repo(tmp_path)
    merge_fixture(work)
    fork = tmp_path / "fork.git"
    shutil.copytree(Path(value(work, "remote", "get-url", "origin")), fork)
    value(work, "remote", "add", "fork", str(fork))
    if route == "checked":
        protect_main(work)
        first = persist(work, "-m", "a checked merge later published to another configured remote")
        assert first.returncode == 1 and "push failed" in first.stdout
        Path(value(work, "remote", "get-url", "origin")).joinpath("hooks/pre-receive").unlink()
    else:
        value(work, "commit", "-m", "merge published on another configured remote")
    merge = value(work, "rev-parse", "HEAD")
    value(work, "push", "fork", "main")
    if route == "absent-selected":
        value(Path(value(work, "remote", "get-url", "origin")), "update-ref", "-d", "refs/heads/main")
    elif route == "unknown-other-tip":
        add_remote_branch_tips(work, "fork", 1, merge)
    other_before = value(work, "ls-remote", "--heads", "fork")
    witness = witness_push(work)
    (work / "pending.txt").write_bytes(b"ordinary work after cross-remote publication\n")
    if route == "absent-selected":
        before = refused_state(work)
        refusal = persist(work, "-m", "a published merge gets the deliberate branch publication route", "pending.txt")
        assert refusal.returncode == 1 and "push it deliberately first" in refusal.stdout
        assert "back the merge out" not in refusal.stdout and "previous checked merge" not in refusal.stdout
        assert before == refused_state(work) and not witness.exists()
        value(work, "push", "-u", "origin", "main")
    result = persist(work, "-m", "land on a merge already published on a configured remote", "pending.txt")
    assert_landed(work, result, [merge])
    assert "back the merge out" not in result.stdout and "previous checked merge" not in result.stdout
    assert value(work, "ls-remote", "--heads", "fork") == other_before


@pytest.mark.parametrize("source", ["deleted", "tag", "stale-tracking"])
def test_other_remote_requires_current_branch_and_unpublished_remedy_lands(tmp_path, source):
    work = make_repo(tmp_path)
    start, target = merge_fixture(work)
    value(work, "commit", "-m", "unpublished merge with misleading other-remote evidence")
    merge = value(work, "rev-parse", "HEAD")
    fork = tmp_path / "fork.git"
    shutil.copytree(Path(value(work, "remote", "get-url", "origin")), fork)
    value(work, "remote", "add", "fork", str(fork))
    if source == "deleted":
        value(work, "push", "fork", "main")
        value(fork, "update-ref", "-d", "refs/heads/main")
    elif source == "tag":
        value(work, "push", "fork", f"{merge}:refs/tags/only-tag")
    else:
        value(work, "update-ref", "refs/remotes/fork/stale", merge)
    (work / "pending.txt").write_bytes(b"pending working content to preserve\n")
    before = refused_state(work)
    witness = witness_push(work)
    result = persist(work, "-m", "only actual other-remote branches can establish publication", "pending.txt")
    assert result.returncode == 1 and "cannot establish that it made and checked" in result.stdout
    assert before == refused_state(work) and not witness.exists()
    recovery = "refs/persist-changes/recovery/" + merge
    assert f"git update-ref {recovery} {merge}" in result.stdout
    value(work, "update-ref", recovery, merge)
    value(work, "reset", "--mixed", start)
    value(work, "restore", f"--source={start}", "--worktree", "--", "README.md")
    (work / "target.txt").unlink()
    value(work, "merge", "--no-commit", "--no-ff", target)
    assert_landed(work, persist(work, "-m", "rebuild the genuinely unpublished merge through the checked route"), [start, target])
    assert value(work, "rev-parse", recovery) == merge
    assert (work / "pending.txt").read_bytes() == b"pending working content to preserve\n"


@pytest.mark.parametrize("failure", ["listing", "fetch", "partial-fetch", "partial-fallback"])
def test_other_remote_uncertainty_refuses_without_back_out_then_lands(tmp_path, implementation, monkeypatch, capsys, failure):
    work = make_repo(tmp_path)
    merge_fixture(work)
    value(work, "commit", "-m", "merge published elsewhere but its state cannot be established")
    merge = value(work, "rev-parse", "HEAD")
    fork = tmp_path / "fork.git"
    shutil.copytree(Path(value(work, "remote", "get-url", "origin")), fork)
    value(work, "remote", "add", "fork", str(fork))
    value(work, "push", "fork", "main")
    if failure != "listing":
        add_remote_branch_tips(work, "fork", 1, merge)
    original = implementation.run_git

    def uncertain(*args, **kwargs):
        if failure == "listing" and args == ("ls-remote", "--heads", "fork"):
            return subprocess.CompletedProcess([], 1, b"", b"other remote is unreadable")
        if failure == "partial-fallback" and args == ("fetch", "-h"):
            return subprocess.CompletedProcess([], 129, b"", b"fetch help without stdin support")
        if failure != "listing" and args[0] == "fetch" and "fork" in args:
            if failure.startswith("partial"):
                # Object transfer alone cannot turn a failed fetch into a
                # claimed successful remote observation in this invocation.
                assert original(*args, **kwargs).returncode == 0
            return subprocess.CompletedProcess([], 1, b"", b"other remote fetch failed")
        return original(*args, **kwargs)

    (work / "pending.txt").write_bytes(b"pending work\n")
    before = refused_state(work)
    witness = witness_push(work)
    monkeypatch.setattr(implementation, "run_git", uncertain)
    result = invoke_args(implementation, work, monkeypatch, capsys, "pending.txt")
    assert result.returncode == 1 and "cannot establish merge publication" in result.stdout
    assert "back the merge out" not in result.stdout and "push it deliberately first" not in result.stdout
    assert before == refused_state(work) and not witness.exists()
    # Inspect the actual state, then retry after the fixture's transport recovers.
    assert value(work, "ls-remote", "fork", "refs/heads/main").startswith(merge)
    monkeypatch.setattr(implementation, "run_git", original)
    assert_landed(work, invoke_args(implementation, work, monkeypatch, capsys, "pending.txt"), [merge])


@pytest.mark.parametrize("step", ["listing", "input", "fetch"])
def test_git_launch_failure_is_typed_and_preserves_preflight_state(tmp_path, implementation, monkeypatch, capsys, step):
    work = make_repo(tmp_path)
    if step == "fetch":
        add_remote_branch_tips(work, "origin", 1)
    (work / "pending.txt").write_bytes(b"pending work\n")
    before = refused_state(work)
    witness = witness_push(work)
    original = subprocess.run

    def unavailable(command, **kwargs):
        if ((step == "listing" and command[1:3] == ["ls-remote", "--heads"])
                or (step == "input" and command[1] == "cat-file")
                or (step == "fetch" and command[1] == "fetch" and "-h" not in command)):
            raise OSError("injected launch failure")
        return original(command, **kwargs)

    monkeypatch.setattr(subprocess, "run", unavailable)
    result = invoke_args(implementation, work, monkeypatch, capsys, "pending.txt")
    assert result.returncode == 1 and result.stdout.startswith("not-persisted: cannot launch git")
    assert len(result.stdout.splitlines()) == 1 and "back the merge out" not in result.stdout
    assert before == refused_state(work) and not witness.exists()


@pytest.mark.parametrize("fault", ["status", "incomplete", "unexpected"])
def test_batch_object_inspection_uncertainty_refuses_before_staging(tmp_path, implementation, monkeypatch, capsys, fault):
    work = make_repo(tmp_path)
    original = implementation.run_git

    def uncertain(*args, **kwargs):
        if args[:2] == ("cat-file", "--batch-check=%(objecttype)"):
            if fault == "status":
                return subprocess.CompletedProcess([], 1, b"commit\n", b"object inspection failed")
            return subprocess.CompletedProcess([], 0, b"" if fault == "incomplete" else b"unexpected\n", b"")
        return original(*args, **kwargs)

    (work / "pending.txt").write_bytes(b"pending work\n")
    before = refused_state(work)
    witness = witness_push(work)
    monkeypatch.setattr(implementation, "run_git", uncertain)
    result = invoke_args(implementation, work, monkeypatch, capsys, "pending.txt")
    assert result.returncode == 1 and "cannot establish merge publication" in result.stdout
    assert before == refused_state(work) and not witness.exists()
