import base64
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import tomllib

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))
import dispatch_seat as seat
import work
from test_cold_draft import DRAFT, draft_get
from test_work import AFFIRMED, CONFIG, PRODUCER
from vendor_cli import CliNotFound
from program_starts import may_start  # noqa: E402

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_C3_direct_cold_launch_and_fallback_share_exact_frozen_binding": 9,
    "test_C3_direct_bad_binding_refuses_before_reservation_or_vendor": 5,
    "test_C3_composed_entrance_launch_binds_its_automatically_selected_draft": 10,
    "test_C3_composed_entrance_still_refuses_a_holder_dispatch_and_wrong_selected_id": 3,
    "test_an_own_vendor_with_no_launcher_is_refused_unless_declared": 5,
    "test_E1_direct_draft_option_is_cold_specific": 5,
    "test_codex_primary_and_fallback_supply_pytest_policy": 9,
    "test_claude_primary_and_fallback_keep_pytest_environment": 9,
    "test_git_with_rebuilt_launcher_environment_has_maintenance_disabled": 4,
    "test_real_child_receives_large_utf8_dispatch_and_exact_launch": 8,
    "test_requested_same_vendor_is_degraded_with_source_and_reason": 8,
    "test_codex_reconnect_returns_stream_verdict_without_fallback": 8,
    "test_codex_completed_without_message_does_not_fallback_or_publish": 8,
    "test_non_windows_codex_launch_ignores_config_with_an_explicit_app_enable": 8,
    "test_windows_codex_carries_only_the_owner_sandbox_mode": 8,
    "test_windows_sandbox_value_is_encoded_as_one_config_literal": 3,
    "test_windows_codex_missing_sandbox_falls_back_without_resolution_or_launch": 8,
    "test_windows_codex_unusable_sandbox_is_retained_without_a_verdict": 7,
    "test_windows_codex_uses_normal_user_config_when_codex_home_is_unset_or_empty": 8,
    "test_windows_codex_relative_home_is_unavailable_before_launch": 8,
    "test_windows_codex_missing_sandbox_survives_unavailable_fallback": 7,
    "test_windows_fallback_codex_records_sandbox_mode_and_source": 9,
    "test_permission_boundary_states_the_selected_vendor_mode_and_root": 3,
    "test_execute_capability_refuses_codex_before_resolving_or_reserving": 5,
    "test_execute_capability_skips_incapable_primary_and_tries_capable_fallback": 8,
    "test_execute_capability_fallback_records_its_unequipped_refusal": 8,
    "test_execute_capability_does_not_preflight_an_irrelevant_explicit_fallback": 8,
    "test_root_guard_changes_only_when_the_same_worktree_detaches": 12,
    "test_root_guard_rejects_plain_directory_and_worktree_subdirectory": 7,
    "test_linked_detached_worktree_is_accepted_by_the_root_guard": 5,
    "test_one_neutral_commit_is_refused_while_attached_and_accepted_when_detached": 12,
    "test_root_guard_reasons_distinguish_attached_subdirectory_and_nonrepository": 11,
    "test_root_guard_keeps_a_lawful_root_when_git_trace_writes_stderr": 5,
    "test_root_guard_ignores_inherited_git_directory_variables": 5,
    "test_root_guard_surfaces_a_git_probe_failure": 3,
    "test_claude_effort_defaults_from_judgment_classification": 8,
    "test_explicit_claude_effort_overrides_classification": 8,
    "test_unavailable_falls_back_once_and_records_reason": 9,
    "test_degraded_fallback_qualifies_only_with_stage_local_same_vendor_reason": 9,
    "test_other_failures_never_fallback_or_publish": 8,
    "test_codex_rejecting_apps_feature_never_retries_or_publishes": 8,
    "test_successful_quotes_are_not_outages": 8,
    "test_no_fallback_loop_when_both_vendors_held_or_same": 7,
    "test_fallback_error_retains_both_attempts_without_verdict": 9,
    "test_expired_and_exact_reset_are_tried_without_editing_hold": 8,
    "test_invalid_hold_fails_before_a_launch": 5,
    "test_existing_output_is_preserved_without_spending_usage": 5,
    "test_invalid_timeout_is_preflight_error": 3,
    "test_permission_error_explains_host_route_without_fallback": 7,
    "test_claude_tool_denial_is_failure_even_with_final_prose": 8,
    "test_claude_error_category_causes_fallback": 9,
    "test_hold_added_during_primary_run_is_obeyed_before_fallback": 8,
    "test_invalid_final_utf8_keeps_runtime_logs_and_no_verdict": 8,
    "test_empty_dispatch_is_a_preflight_error": 5,
    "test_output_cannot_create_the_hold_file": 5,
    "test_relocated_library_has_no_repository_dependency": 2,
    "test_explanatory_diagnostic_prefix_keeps_the_original_verdict": 8,
    "test_malformed_claude_bytes_are_rejected_and_recoverable": 8,
    "test_captured_codex_http_failures_fall_back_without_discarding_success": 19,
    "test_uncreatable_sidecar_fails_before_child_runs": 10,
    "test_fallback_cannot_read_discarded_transcript_but_caller_can": 11,
    "test_timeout_stops_a_started_descendant": 8,
    "test_caller_limit_with_no_launch_window_starts_no_seat": 3,
    "test_ceiling_uses_one_completion_write_after_recipient_stop": 7,
    "test_record_failure_never_publishes_a_verdict": 8,
    "test_partial_verdict_write_is_not_published": 8,
    "test_verdict_publication_race_is_recorded_without_a_false_success": 8,
    "test_unsupported_atomic_publication_fails_before_usage": 5,
    "test_classification_is_required_by_the_cli": 3,
    "test_capability_is_required_by_the_cli": 3,
    "test_skipped_attempt_has_unknown_elapsed_with_reason": 7,
    "test_interpretation_failure_still_completes_the_attempt": 8,
    "test_fallback_keeps_durable_primary_transcript_outside_recipient_tree": 9,
    "test_setting_sources_name_classification_and_default_model": 8,
    "test_suite_ignores_inherited_machine_ruling": 12,
    "test_fallback_records_its_own_explicit_value_sources": 9,
    "test_unknown_capability_does_not_fall_through_to_read_mode": 3,
    "test_failed_dispatch_prints_its_id_and_bundle_path": 8,
    "test_explicit_empty_model_is_rejected_without_a_bundle": 5,
    "test_publication_failure_is_recorded_without_a_false_published_path": 8,
    "test_direct_seat_role_bridge_and_partial_explicit_field": 8,
    "test_fallback_keeps_printed_bridge_snapshot_and_distinct_sources": 9,
    "test_invalid_bridge_seat_refuses_before_bundle_or_process": 3,
    "test_direct_role_inference_and_conflict": 3,
    "test_deadline_expiry_is_a_ceiling_not_an_elevation_error": 7,
    "test_real_missing_vendor_does_not_credit_a_seat_launch": 9,
    "test_887_R1_1_R2_1_R4_1_claude_seat_launches_protected_and_says_so": 8,
    "test_887_R4_1_codex_seat_records_carry_neither_field": 8,
    "test_887_R3_2_seat_refuses_work_outliving_the_return_without_fallback": 8,
    "test_906_ac10_only_a_claude_use_consumer_given_a_shell_is_compared": 30,
    "test_906_a_slow_before_snapshot_comes_out_of_the_cap_not_the_use_consumers_window": 30,
    "test_a_use_consumer_that_changed_nothing_compares_clean_beside_a_ci_shaped_checkout": 38,
    "test_906_a_seat_whose_planning_failed_records_not_launched_unless_it_ran": 20,
    "test_894_a_use_consumer_is_bounded_and_its_refusals_reach_its_run_record": 31,
    "test_a_use_consumer_that_never_started_reports_its_refusals_read": 29,
    "test_a_use_consumer_dispatch_stating_another_allowance_is_an_unlaunched_attempt": 21,
    "test_a_use_consumer_leaves_its_bounds_self_test_room_before_the_cap": 8,
    "test_a_use_consumer_is_judged_on_the_bytes_it_launches": 21,
    "test_894_a_seat_without_a_shell_carries_no_github_write_bound": 8,
    "test_the_use_consumers_stdout_log_reaches_finish": 30,
    "test_984_a_use_consumers_slow_comparison_still_records_its_note": 38,
    "test_978_request_record_split": 30,
    "test_978_a_fallback_attempt_is_measured_from_the_end_of_the_attempt_before_it": 9,
    "test_978_launcher_refusal_split_before_the_request_record": 3,
    "test_1011_a_seat_inside_a_stretch_tree_records_the_builder_and_frames_its_return": 8,
}


NOW = datetime(2026, 9, 12, 12, tzinfo=timezone.utc)


def git(root, *arguments):
    return subprocess.run(
        ["git", "-C", str(root), *arguments],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        check=True,
    )


@pytest.fixture(scope="module")
@may_start(4)
def primary_template(tmp_path_factory):
    """The primary repository below, built once and copied per test.

    The `git` launches that build and check it cost an order of magnitude more
    on Windows than the copy that reproduces it. Nothing is shared between
    tests as a result: each still gets its own primary, byte-identical and
    observable by nothing else. A repository with one ordinary commit records
    no absolute path, so the copy is valid wherever it lands.

    The worktree is **not** part of the template and cannot be: `.git` and
    `worktrees/<name>/gitdir` hold absolute paths, so a copied worktree points
    back at the directory it came from. `worktree add` and its teardown stay
    per test. [#649]
    """
    template = tmp_path_factory.mktemp("primary-template")
    git(template, "init")
    (template / "fixture.txt").write_bytes(b"fixture\n")
    git(template, "add", "fixture.txt")
    assert git(template, "config", "--bool", "maintenance.auto").stdout.strip() == b"false"
    git(template, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "fixture")
    return template


def linked_detached_worktree(root, template):
    primary = root.parent / "primary"
    shutil.copytree(template, primary)
    git(primary, "worktree", "add", "--detach", str(root))
    return primary


@pytest.fixture
def job(tmp_path, monkeypatch, primary_template):
    root = tmp_path / "root with spaces"
    primary = linked_detached_worktree(root, primary_template)
    dispatch = tmp_path / "dispatch.txt"
    dispatch.write_bytes(b"Read the supplied artifact and return your verdict.\n")
    scenario = tmp_path / "scenario.json"
    scenario.write_bytes(b"{}")
    args = seat.parser().parse_args([
        "--dispatch", str(dispatch), "--root", str(root), "--vendor", "claude",
        "--own-vendor", "codex", "--output", str(tmp_path / "verdict.md"),
        "--work", "issue-592", "--stage", "cold-read",
        "--classification", "ordinary",
        "--requires", "read",
        "--settings-source", "issuecomment-5655702442",
        "--settings-scope", "Codex turns after the artifact",
        "--hold-file", str(tmp_path / "holds"), "--timeout-seconds", "60",
    ])
    def resolver(vendor, explicit):
        return [sys.executable, str(LIB / "tests/seat_cli.py"), vendor, str(scenario)]
    monkeypatch.setattr(seat, "resolve_command", resolver)
    monkeypatch.setattr(seat.records, "runtime_version", lambda *_: "fixture-cli 1.0")
    monkeypatch.setattr(seat, "is_windows", lambda: False)
    yield args, scenario
    git(primary, "worktree", "remove", "--force", str(root))


def configure(job, config):
    job[1].write_bytes(json.dumps(config).encode())


def record(args):
    return json.loads(seat.sidecar(args.output, ".run.json").read_bytes())


def seen(args, vendor):
    return json.loads((args.root / f"seen-{vendor}.json").read_bytes())


def sent(args, vendor, dispatch):
    """The bytes a child receives: a Claude child's close with the #887 notice."""
    if vendor != "claude":
        return dispatch
    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    return dispatch + b"\n\n" + request["launch_controls"]["notice"].encode("utf-8")


@pytest.mark.parametrize("ending", ["\n", "\r\n", "\r"])
@pytest.mark.parametrize("fallback", [False, True])
def test_C3_direct_cold_launch_and_fallback_share_exact_frozen_binding(job, monkeypatch, ending, fallback):
    args, _ = job
    args.work, args.stage, args.classification, args.draft_comment = "example/product#12", "cold-seat", "cold", "20"
    body = DRAFT.replace("\n", ending)
    original = b"Judge only this artifact.\n" + body.encode() + b"\nReturn your verdict.\n"
    args.dispatch.write_bytes(original)
    calls = []
    def get(endpoint):
        calls.append(endpoint)
        value = draft_get(endpoint)
        if "/issues/comments/" in endpoint: value["body"] = body
        return value
    monkeypatch.setattr(seat.cold_draft, "_get", get)
    if fallback: configure(job, {"claude": {"message": "Not logged in"}})
    assert seat.run_dispatch(args) == 0
    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    run = record(args)
    binding = request["judged_draft"]
    assert run["judged_draft"] == binding
    assert binding["comment_id"] == "20" and binding["sha256"] == seat.cold_draft.artifact_digest(DRAFT)
    assert Path(request["input"]).read_bytes() == original
    assert original[binding["body_offset"]:binding["body_offset"] + binding["body_bytes"]] == body.encode()
    assert len(calls) == 2
    assert args.dispatch.read_bytes() == original
    used = "codex" if fallback else "claude"
    assert base64.b64decode(seen(args, used)["stdin"]) == sent(args, used, original)
    assert seat.cold_draft.completed_binding(request, run) == binding


@pytest.mark.parametrize("problem", ["missing-id", "wrong-id", "excerpt", "normalized", "wrong-issue", "unavailable"])
def test_C3_direct_bad_binding_refuses_before_reservation_or_vendor(job, monkeypatch, problem):
    args, _ = job
    args.work, args.stage, args.classification, args.draft_comment = "example/product#12", "cold-seat", "cold", "20"
    args.dispatch.write_bytes(DRAFT.encode())
    def get(endpoint):
        if problem == "unavailable": raise seat.cold_draft.BindingError("GET unavailable")
        value = draft_get(endpoint)
        if problem == "wrong-issue" and "/issues/comments/" in endpoint:
            value["issue_url"] = value["issue_url"].replace("/12", "/13")
        return value
    monkeypatch.setattr(seat.cold_draft, "_get", get)
    monkeypatch.setattr(seat, "run_process", lambda *_a, **_k: pytest.fail("vendor launched"))
    if problem == "missing-id": args.draft_comment = None
    if problem == "wrong-id": args.draft_comment = "21"
    if problem == "excerpt": args.dispatch.write_bytes(b"Whole draft")
    if problem == "normalized": args.dispatch.write_bytes(DRAFT.replace("  ", " ").encode())
    with pytest.raises(seat.DispatchError): seat.run_dispatch(args)
    assert not seat.sidecar(args.output, ".request.json").exists()
    assert not seat.sidecar(args.output, ".run.json").exists()


@pytest.mark.parametrize("default_config", ["missing", "different"])
def test_C3_composed_entrance_launch_binds_its_automatically_selected_draft(job, monkeypatch, default_config):
    args, _ = job
    fixture = work.WorkState("example/product", 12, {"body": ""}, config=CONFIG, issue_comments=[
        {"id": 10, "body": AFFIRMED, "user": {"login": PRODUCER}},
        {"id": 20, "body": DRAFT, "user": {"login": PRODUCER}},
    ])
    calls = []
    def get(endpoint):
        calls.append(endpoint)
        if endpoint.endswith("/.tradecraft/work.json"):
            if default_config == "missing": raise seat.cold_draft.BindingError("default branch has no config")
            return {"encoding": "base64", "content": base64.b64encode(json.dumps({
                "schema_version": 1, "marker_producers": ["another-holder"]}).encode()).decode()}
        value = draft_get(endpoint)
        value["user"]["login"] = PRODUCER
        return value
    monkeypatch.setattr(seat.cold_draft, "_get", get)
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: ("codex", "fixture artifact author"))
    from contextlib import nullcontext
    monkeypatch.setattr(work, "judging_root", lambda *_: nullcontext(args.root))
    monkeypatch.setattr(seat.records, "default_output_path", lambda *_: args.output)
    def invoke(command, _deadline):
        return seat.run_dispatch(seat.parser().parse_args(command[2:] + ["--hold-file", str(args.hold_file)]))
    monkeypatch.setattr(work, "_invoke_recipient", invoke)
    assert work.execute_stage(fixture, work.Decision("cold-seat", True, "fresh", "fixture"), args.root, None,
                              claude_path=Path(sys.executable), codex_path=Path(sys.executable)) == 0
    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    assert request["judged_draft"]["comment_id"] == "20"
    assert request["judged_draft"]["sha256"] == seat.cold_draft.artifact_digest(DRAFT)
    assert DRAFT.encode() in Path(request["input"]).read_bytes()
    assert calls == ["repos/example/product/issues/comments/20"]


def test_C3_composed_entrance_still_refuses_a_holder_dispatch_and_wrong_selected_id(job, monkeypatch):
    args, _ = job
    fixture = work.WorkState("example/product", 12, {"body": ""}, config=CONFIG, issue_comments=[
        {"id": 10, "body": AFFIRMED, "user": {"login": PRODUCER}},
        {"id": 20, "body": DRAFT, "user": {"login": PRODUCER}},
    ])
    decision = work.Decision("cold-seat", True, "fresh", "fixture")
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: ("codex", "fixture artifact author"))
    monkeypatch.setattr(work, "_invoke_recipient", lambda *_: pytest.fail("vendor launched"))
    with pytest.raises(work.WorkError, match="exact bounded artifact-and-brief prompt"):
        work.execute_stage(fixture, decision, args.root, None, dispatch_path=args.dispatch)
    with pytest.raises(work.WorkError, match="latest lawful draft"):
        work.execute_stage(fixture, decision, args.root, None, draft_comment="99")
    fixture.issue_comments[1].pop("id")
    fixture.validated_markers = None
    with pytest.raises(work.WorkError, match="latest lawful draft comment id"):
        work.execute_stage(fixture, decision, args.root, None)


def test_an_own_vendor_with_no_launcher_is_refused_unless_declared(job):
    args, _ = job
    args.own_vendor = "codx"
    with pytest.raises(seat.DispatchError, match="no launcher"): seat.run_dispatch(args)
    assert not seat.sidecar(args.output, ".request.json").exists()


@pytest.mark.parametrize("option", ["draft_comment", "draft_producer"])
def test_E1_direct_draft_option_is_cold_specific(job, option):
    args, _ = job
    setattr(args, option, "20" if option == "draft_comment" else [PRODUCER])
    with pytest.raises(seat.DispatchError, match="only to cold-seat"): seat.run_dispatch(args)
    assert not seat.sidecar(args.output, ".request.json").exists()


def test_E1_work_draft_option_requires_the_named_cold_stage(tmp_path):
    args = work.parser().parse_args(["--repo", "example/product", "--issue", "12", "--root", str(tmp_path),
                                     "--draft-comment", "20"])
    with pytest.raises(work.WorkError, match="requires run cold-seat"): work.run(args)
    with pytest.raises(work.WorkError, match="only to cold-seat"):
        work._execute_stage(work.WorkState("example/product", 12, {"body": ""}),
                            work.Decision("build", True, "fresh", "fixture"), tmp_path, None, draft_comment="20")


@pytest.mark.parametrize("fallback", [False, True])
@pytest.mark.parametrize("inherited", [None, "", '-q -k "passing or policy" --basetemp="C:\\test roots\\run"'])
def test_codex_primary_and_fallback_supply_pytest_policy(job, monkeypatch, fallback, inherited):
    args, _ = job
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    if inherited is not None:
        monkeypatch.setenv("PYTEST_ADDOPTS", inherited)
    before = dict(os.environ)
    if fallback:
        configure(job, {"claude": {"message": "Not logged in"}})
    else:
        args.vendor, args.own_vendor = "codex", "claude"

    assert seat.run_dispatch(args) == 0

    flags = seen(args, "codex")["argv"]
    overrides = [flags[index + 1] for index, flag in enumerate(flags) if flag == "-c"]
    policy = [tomllib.loads(value)["shell_environment_policy"] for value in overrides
              if value.startswith("shell_environment_policy.")]
    expected = f"{inherited} -p no:cacheprovider" if inherited else "-p no:cacheprovider"
    assert policy == [{"set": {"PYTEST_ADDOPTS": expected}}]
    assert record(args)["actual_vendor"] == "codex"
    # On Windows this empty Python environment entry is absent in the child.
    child_value = None if os.name == "nt" and inherited == "" else inherited
    assert seen(args, "codex")["pytest_addopts"] == child_value
    assert dict(os.environ) == before


@pytest.mark.parametrize("fallback", [False, True])
def test_claude_primary_and_fallback_keep_pytest_environment(job, monkeypatch, fallback):
    args, _ = job
    inherited = '-q -k "passing or policy"'
    monkeypatch.setenv("PYTEST_ADDOPTS", inherited)
    before = dict(os.environ)
    if fallback:
        args.vendor, args.own_vendor = "codex", "claude"
        configure(job, {"codex": {
            "exit": 1, "stdout": json.dumps({"type": "turn.failed", "error": {"message": "Not logged in"}}),
        }})

    assert seat.run_dispatch(args) == 0

    observed = seen(args, "claude")
    assert observed["argv"] == [
        "-p", "--model", "claude-opus-5-5", "--effort", "high", "--output-format", "stream-json", "--verbose",
        "--no-session-persistence", "--safe-mode", "--tools", "Read,Glob,Grep",
        "--allowedTools", "Read,Glob,Grep", "--permission-mode", "dontAsk", "--strict-mcp-config",
    ]
    assert observed["pytest_addopts"] == inherited
    assert dict(os.environ) == before


def test_git_with_rebuilt_launcher_environment_has_maintenance_disabled(job):
    args, _ = job
    result = subprocess.run(
        ["git", "-C", str(args.root), "config", "--bool", "--show-origin", "maintenance.auto"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=seat.git_environment(), check=True,
    )
    assert result.stdout.strip() == b"command line:\tfalse"


@pytest.mark.parametrize(("vendor", "required_capability"), [
    ("claude", "read"), ("claude", "execute"), ("codex", "read"),
])
def test_real_child_receives_large_utf8_dispatch_and_exact_launch(job, monkeypatch, vendor, required_capability):
    args, _ = job
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    args.vendor = vendor
    args.own_vendor = "claude" if vendor == "codex" else "codex"
    args.requires = required_capability
    prompt = (("quoted ' \" $() ` & | ; % ! " + chr(0x1F680) + "\n") * 2500).encode()
    args.dispatch.write_bytes(prompt)
    assert seat.run_dispatch(args) == 0
    observed = seen(args, vendor)
    assert base64.b64decode(observed["stdin"]) == sent(args, vendor, prompt)
    assert Path(observed["cwd"]) == args.root.resolve()
    flags = observed["argv"]
    if vendor == "claude":
        tools = "Read,Glob,Grep,Bash" if required_capability == "execute" else "Read,Glob,Grep"
        assert flags == ["-p", "--model", "claude-opus-5-5", "--effort", "high", "--output-format", "stream-json", "--verbose",
                         "--no-session-persistence", "--safe-mode", "--tools", tools,
                         "--allowedTools", tools, "--permission-mode", "dontAsk", "--strict-mcp-config"]
    else:
        last = flags[flags.index("--output-last-message") + 1]
        assert flags == ["exec", "--strict-config", "--ignore-user-config",
                         "--ephemeral", "--sandbox", "read-only",
                         "--json", "--color", "never", "--model", "gpt-6.2-sol",
                         "--disable", "apps",
                         "-c", "apps._default.enabled=false",
                         "-c", 'model_reasoning_effort="xhigh"',
                         "-c", 'shell_environment_policy.set.PYTEST_ADDOPTS="-p no:cacheprovider"',
                         "-C", str(args.root),
                         "--skip-git-repo-check", "--output-last-message", last, "-"]
        assert not Path(last).exists()
    assert args.output.read_bytes().startswith(b"would not\n")
    logged = record(args)
    assert len(logged["attempts"]) == 1
    assert logged["staffing_status"] == "qualified"
    assert logged["staffing_qualification"]["cross_vendor_satisfied"] is True
    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    assert request["work"] == "issue-592"
    assert request["producer_version"] == seat.records.producer_version()
    assert request["stage"] == "cold-read"
    assert request["requested"]["required_capability"] == required_capability
    for boundary in (
        request["requested"]["permission_boundary"],
        logged["attempts"][0]["permission_boundary"],
    ):
        if vendor == "codex":
            assert "sandbox=read-only" in boundary
            assert "user_config=ignored" in boundary
            assert "apps=disabled-by-feature" in boundary
            assert "connector_surface=not_constrained_by_dispatch_seat" not in boundary
        else:
            assert "user_config=ignored" not in boundary
            assert "apps=disabled-by-feature" not in boundary


def test_requested_same_vendor_is_degraded_with_source_and_reason(job):
    args, _ = job
    args.own_vendor = "claude"
    args.own_vendor_source = "artifact bundle"
    args.same_vendor_reason = "owner-selected-claude-implementer"
    assert seat.run_dispatch(args) == 0
    logged = record(args)
    assert logged["requested_vendor"] == logged["actual_vendor"] == "claude"
    assert logged["staffing_status"] == "degraded"
    assert logged["staffing_qualification"] == {
        "cross_vendor_satisfied": True,
        "same_vendor_reason": "owner-selected-claude-implementer",
        "comparison_vendor": "claude",
    }
    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    assert request["comparison_vendor_source"] == "artifact bundle"


def test_codex_reconnect_returns_stream_verdict_without_fallback(job):
    args, _ = job
    args.vendor = "codex"
    args.own_vendor = "claude"
    stdout = "\n".join((
        json.dumps({"type": "error", "message": "reconnecting"}),
        json.dumps({"type": "item.completed", "item": {
            "type": "agent_message", "text": "would\n",
        }}),
        json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1}}),
    ))
    configure(job, {"codex": {"stdout": stdout, "message": ""}})
    assert seat.run_dispatch(args) == 0
    logged = record(args)
    assert len(logged["attempts"]) == 1
    assert logged["attempts"][0]["outcome"] == "success"
    assert logged["attempts"][0]["reason"] == ""
    assert logged["attempts"][0]["observed"]["recovered_error_count"] == 1
    assert args.output.read_bytes() == b"would\n"


def test_codex_completed_without_message_does_not_fallback_or_publish(job):
    args, _ = job
    args.vendor = "codex"
    args.own_vendor = "claude"
    configure(job, {"codex": {
        "stdout": json.dumps({"type": "turn.completed"}), "message": "",
    }})
    assert seat.run_dispatch(args) == 1
    logged = record(args)
    assert len(logged["attempts"]) == 1
    assert logged["outcome"] == "completed_no_output"
    assert logged["attempts"][0]["outcome"] == "completed_no_output"
    assert logged["attempts"][0]["reason"] == "turn completed without a final message"
    assert logged["result"]["source_output"] is None
    assert not args.output.exists()


def test_non_windows_codex_launch_ignores_config_with_an_explicit_app_enable(job, monkeypatch):
    args, _ = job
    codex_home = args.root.parent / "codex-home"
    codex_home.mkdir()
    (codex_home / "config.toml").write_bytes(
        b"[apps.github]\nenabled = true\n"
    )
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    args.vendor = args.own_vendor = "codex"
    configure(job, {"codex": {"message": "isolated"}})

    assert seat.run_dispatch(args) == 0
    flags = seen(args, "codex")["argv"]
    assert flags.count("--ignore-user-config") == 1
    assert flags[flags.index("--disable") + 1] == "apps"
    assert "apps._default.enabled=false" in flags


@pytest.mark.parametrize("mode", ["elevated", "unelevated"])
def test_windows_codex_carries_only_the_owner_sandbox_mode(job, monkeypatch, mode):
    args, _ = job
    codex_home = args.root.parent / "codex-home"
    codex_home.mkdir()
    config = codex_home / "config.toml"
    config.write_bytes(
        (
            f'model = "must-not-cross"\n'
            f'[windows]\nsandbox = "{mode}"\n'
            f'[apps.github]\nenabled = true\n'
            f'[mcp_servers.sentinel]\ncommand = "must-not-cross"\n'
        ).encode()
    )
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setattr(seat, "is_windows", lambda: True)
    args.vendor = args.own_vendor = "codex"
    configure(job, {"codex": {"message": "isolated"}})

    assert seat.run_dispatch(args) == 0

    flags = seen(args, "codex")["argv"]
    source = f"{config.resolve()} key [windows].sandbox"
    assert flags.count("--strict-config") == 1
    assert flags.count("--ignore-user-config") == 1
    assert flags.count("--disable") == 1
    assert flags[flags.index("--disable") + 1] == "apps"
    assert flags.count("apps._default.enabled=false") == 1
    assert flags.count(f'windows.sandbox="{mode}"') == 1
    assert "must-not-cross" not in json.dumps(flags)

    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    attempt = record(args)["attempts"][0]
    for boundary in (
        request["requested"]["permission_boundary"],
        attempt["permission_boundary"],
    ):
        assert f"windows_sandbox={mode}" in boundary
        assert f"windows_sandbox_source={source}" in boundary
        assert "sandbox=read-only" in boundary
        assert "user_config=ignored" in boundary
        assert "apps=disabled-by-feature" in boundary
    assert request["requested"]["sources"]["windows_sandbox"] == source
    assert attempt["setting_sources"]["windows_sandbox"] == source
    assert "must-not-cross" not in json.dumps(request)
    assert "must-not-cross" not in json.dumps(attempt)


def test_windows_sandbox_value_is_encoded_as_one_config_literal(job):
    args, _ = job
    mode = 'owner"value\\path'
    selection = seat.WindowsSandboxSelection(mode, "fixture config key", None)

    command = seat.build_command(
        "codex", ["codex"], args.root, args.output, "model", "xhigh", "read",
        selection,
    )

    override = f"windows.sandbox={json.dumps(mode, ensure_ascii=False)}"
    assert command.count(override) == 1
    assert command[command.index(override) - 1] == "-c"
    assert mode not in command


def test_windows_codex_missing_sandbox_falls_back_without_resolution_or_launch(job, monkeypatch):
    args, _ = job
    codex_home = args.root.parent / "codex-home"
    codex_home.mkdir()
    config = codex_home / "config.toml"
    config.write_bytes(b"[apps.github]\nenabled = true\n")
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setattr(seat, "is_windows", lambda: True)
    args.vendor = "codex"
    args.own_vendor = "claude"
    calls = []
    resolver = seat.resolve_command

    def tracked(vendor, explicit):
        calls.append(vendor)
        return resolver(vendor, explicit)

    monkeypatch.setattr(seat, "resolve_command", tracked)

    assert seat.run_dispatch(args) == 0

    logged = record(args)
    codex, claude = logged["attempts"]
    assert calls == ["claude"]
    assert codex["launched"] is False
    assert codex["outcome"] == "unavailable"
    assert codex["permission_boundary"] is None
    assert "windows.sandbox" in codex["reason"]
    assert str(config.resolve()) in codex["reason"]
    assert logged["fallback_reason"] == codex["reason"]
    assert logged["actual_vendor"] == "claude"
    assert args.output.read_text(encoding="utf-8").startswith(
        f"Fallback: codex -> claude; reason: {codex['reason']}.\n\n"
    )
    assert claude["launched"] is True
    assert not (args.root / "seen-codex.json").exists()


@pytest.mark.parametrize(
    ("config_bytes", "reason_fragment"),
    [
        (None, "config file was not found"),
        (b"[windows\n", "could not be parsed"),
        (b'[windows]\nsandbox = 7\n', "must be a nonempty string"),
        (b'[windows]\nsandbox = ""\n', "must be a nonempty string"),
    ],
)
def test_windows_codex_unusable_sandbox_is_retained_without_a_verdict(
    job, monkeypatch, config_bytes, reason_fragment
):
    args, _ = job
    codex_home = args.root.parent / "codex-home"
    codex_home.mkdir()
    config = codex_home / "config.toml"
    if config_bytes is not None:
        config.write_bytes(config_bytes)
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setattr(seat, "is_windows", lambda: True)
    args.vendor = args.own_vendor = "codex"
    calls = []
    monkeypatch.setattr(seat, "resolve_command", lambda *values: calls.append(values))

    assert seat.run_dispatch(args) == 1

    attempt = record(args)["attempts"][0]
    assert calls == []
    assert attempt["launched"] is False
    assert attempt["outcome"] == "unavailable"
    assert attempt["permission_boundary"] is None
    assert "windows.sandbox" in attempt["reason"]
    assert reason_fragment in attempt["reason"]
    assert not args.output.exists()


def test_windows_codex_unreadable_sandbox_source_is_unavailable(tmp_path, monkeypatch):
    codex_home = tmp_path / "codex-home"
    codex_home.mkdir()
    config = codex_home / "config.toml"
    config.write_bytes(b'[windows]\nsandbox = "elevated"\n')
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    original = Path.read_bytes

    def denied(path):
        if path == config:
            raise PermissionError("fixture denied the read")
        return original(path)

    monkeypatch.setattr(Path, "read_bytes", denied)

    selection = seat.windows_codex_sandbox()

    assert selection.mode is None
    assert selection.source == f"{config.resolve()} key [windows].sandbox"
    assert "windows.sandbox" in selection.unavailable_reason
    assert "could not be read" in selection.unavailable_reason


@pytest.mark.parametrize("codex_home", [None, ""])
def test_windows_codex_uses_normal_user_config_when_codex_home_is_unset_or_empty(
    job, monkeypatch, codex_home
):
    args, _ = job
    home = args.root.parent / "user-home"
    config = home / ".codex" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_bytes(b'[windows]\nsandbox = "elevated"\n')
    if codex_home is None:
        monkeypatch.delenv("CODEX_HOME", raising=False)
    else:
        monkeypatch.setenv("CODEX_HOME", codex_home)
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(seat, "is_windows", lambda: True)
    args.vendor = args.own_vendor = "codex"
    configure(job, {"codex": {"message": "isolated"}})

    assert seat.run_dispatch(args) == 0

    source = f"{config.resolve()} key [windows].sandbox"
    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    attempt = record(args)["attempts"][0]
    assert request["requested"]["sources"]["windows_sandbox"] == source
    assert attempt["setting_sources"]["windows_sandbox"] == source
    assert "windows_sandbox=elevated" in attempt["permission_boundary"]
    assert attempt["outcome"] == "success"


def test_windows_codex_relative_home_is_unavailable_before_launch(job, monkeypatch):
    args, _ = job
    monkeypatch.setenv("CODEX_HOME", "relative-codex-home")
    monkeypatch.setattr(seat, "is_windows", lambda: True)
    args.vendor = "codex"
    args.own_vendor = "claude"
    configure(job, {"claude": {"message": "fallback"}})
    calls = []
    resolver = seat.resolve_command

    def tracked(vendor, explicit):
        calls.append(vendor)
        return resolver(vendor, explicit)

    monkeypatch.setattr(seat, "resolve_command", tracked)

    assert seat.run_dispatch(args) == 0

    logged = record(args)
    codex, claude = logged["attempts"]
    assert calls == ["claude"]
    assert codex["launched"] is False
    assert codex["outcome"] == "unavailable"
    assert "CODEX_HOME must be an absolute path" in codex["reason"]
    assert "relative-codex-home" in codex["reason"]
    assert logged["fallback_reason"] == codex["reason"]
    assert claude["outcome"] == "success"


def test_windows_codex_missing_sandbox_survives_unavailable_fallback(job, monkeypatch):
    args, _ = job
    codex_home = args.root.parent / "codex-home"
    codex_home.mkdir()
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setattr(seat, "is_windows", lambda: True)
    args.vendor = "codex"
    args.own_vendor = "claude"
    args.claude_unavailable_reason = "claude discovery failed"
    calls = []
    monkeypatch.setattr(seat, "resolve_command", lambda *values: calls.append(values))

    assert seat.run_dispatch(args) == 1

    codex, claude = record(args)["attempts"]
    assert calls == []
    assert codex["outcome"] == "unavailable"
    assert "windows.sandbox" in codex["reason"]
    assert claude["outcome"] == "unavailable"
    assert claude["reason"] == "claude discovery failed"
    assert not args.output.exists()


def test_windows_fallback_codex_records_sandbox_mode_and_source(job, monkeypatch):
    args, _ = job
    codex_home = args.root.parent / "codex-home"
    codex_home.mkdir()
    config = codex_home / "config.toml"
    config.write_bytes(b'[windows]\nsandbox = "elevated"\n')
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setattr(seat, "is_windows", lambda: True)
    configure(job, {"claude": {"message": "Not logged in"}})

    assert seat.run_dispatch(args) == 0

    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    claude, codex = record(args)["attempts"]
    source = f"{config.resolve()} key [windows].sandbox"
    assert claude["outcome"] == "unavailable"
    assert codex["outcome"] == "success"
    assert f"windows_sandbox=elevated" in codex["permission_boundary"]
    assert f"windows_sandbox_source={source}" in codex["permission_boundary"]
    assert f"windows_sandbox=elevated" in request["requested"]["permission_boundary"]
    assert f"windows_sandbox_source={source}" in request["requested"]["permission_boundary"]
    assert request["requested"]["sources"]["windows_sandbox"] == source
    assert codex["setting_sources"]["windows_sandbox"] == source
    flags = seen(args, "codex")["argv"]
    assert flags[flags.index("--disable") + 1] == "apps"
    assert "apps._default.enabled=false" in flags
    assert "apps=disabled-by-feature" in codex["permission_boundary"]
    assert "apps=disabled-by-feature" in request["requested"]["permission_boundary"]


@pytest.mark.parametrize(
    ("vendor", "required_capability", "expected"),
    [
        ("claude", "read", "Claude tools=Read,Glob,Grep; safe_mode=true; permission_mode=dontAsk; strict_mcp_config=true; os_sandbox=none"),
        ("claude", "execute", "Claude tools=Read,Glob,Grep,Bash; safe_mode=true; permission_mode=dontAsk; strict_mcp_config=true; os_sandbox=none"),
        ("codex", "read", "Codex sandbox=read-only; user_config=ignored; apps=disabled-by-feature"),
    ],
)
def test_permission_boundary_states_the_selected_vendor_mode_and_root(job, vendor, required_capability, expected):
    args, _ = job
    assert seat.permission_boundary(vendor, required_capability, args.root.resolve()) == (
        f"{expected}; detached_root_verified={args.root.resolve()}"
    )


def test_execute_capability_refuses_codex_before_resolving_or_reserving(job, monkeypatch):
    args, _ = job
    args.vendor = "codex"
    args.own_vendor = "codex"
    args.requires = "execute"
    calls = []
    monkeypatch.setattr(seat, "resolve_command", lambda *values: calls.append(values))
    with pytest.raises(
        seat.DispatchError,
        match="codex cannot supply required capability execute; no process was launched",
    ):
        seat.run_dispatch(args)
    assert calls == []
    assert not list(args.output.parent.glob("verdict.md*"))


def test_execute_capability_skips_incapable_primary_and_tries_capable_fallback(job, monkeypatch):
    args, _ = job
    args.vendor = "codex"
    args.own_vendor = "claude"
    args.requires = "execute"
    calls = []
    resolver = seat.resolve_command

    def tracked(chosen, explicit):
        calls.append(chosen)
        return resolver(chosen, explicit)

    monkeypatch.setattr(seat, "resolve_command", tracked)
    assert seat.run_dispatch(args) == 0
    logged = record(args)
    codex, claude = logged["attempts"]
    assert calls == ["claude"]
    assert codex["launched"] is False
    assert codex["permission_boundary"] is None
    assert codex["reason"] == "codex cannot supply required capability execute; no process was launched"
    assert claude["launched"] is True
    assert logged["actual_vendor"] == "claude"


def test_execute_capability_fallback_records_its_unequipped_refusal(job, monkeypatch):
    args, _ = job
    args.requires = "execute"
    configure(job, {"claude": {"message": "Not logged in"}})
    calls = []
    resolver = seat.resolve_command

    def tracked(chosen, explicit):
        calls.append(chosen)
        return resolver(chosen, explicit)

    monkeypatch.setattr(seat, "resolve_command", tracked)
    assert seat.run_dispatch(args) == 1
    logged = record(args)
    claude, codex = logged["attempts"]
    assert calls == ["claude"]
    assert "Read,Glob,Grep,Bash" in seen(args, "claude")["argv"]
    assert claude["permission_boundary"] is not None
    assert claude["permission_boundary_unavailable_reason"] is None
    assert codex["permission_boundary"] is None
    assert codex["permission_boundary_unavailable_reason"] == codex["reason"]
    assert codex["reason"] == "codex cannot supply required capability execute; no process was launched"


def test_execute_capability_does_not_preflight_an_irrelevant_explicit_fallback(job, monkeypatch):
    args, _ = job
    args.requires = "execute"
    args.codex = str(args.output.with_name("missing-codex.exe"))
    configure(job, {"claude": {"message": "Not logged in"}})
    calls = []
    resolver = seat.resolve_command

    def tracked(chosen, explicit):
        calls.append((chosen, explicit))
        return resolver(chosen, explicit)

    monkeypatch.setattr(seat, "resolve_command", tracked)
    assert seat.run_dispatch(args) == 1
    assert calls == [("claude", None)]
    assert record(args)["attempts"][1]["reason"] == (
        "codex cannot supply required capability execute; no process was launched"
    )


def test_root_guard_changes_only_when_the_same_worktree_detaches(job, monkeypatch):
    args, _ = job
    calls = []
    resolver = seat.resolve_command

    def tracked(chosen, explicit):
        calls.append(chosen)
        return resolver(chosen, explicit)

    monkeypatch.setattr(seat, "resolve_command", tracked)
    git(args.root, "checkout", "-B", "attached")
    with pytest.raises(seat.DispatchError, match="Root must be the top level of a detached Git worktree"):
        seat.run_dispatch(args)
    assert calls == []
    git(args.root, "checkout", "--detach")
    assert seat.run_dispatch(args) == 0
    assert calls == ["claude"]


def test_root_guard_rejects_plain_directory_and_worktree_subdirectory(job, tmp_path, monkeypatch):
    args, _ = job
    calls = []
    monkeypatch.setattr(seat, "resolve_command", lambda *values: calls.append(values))
    plain = tmp_path / "plain"
    plain.mkdir()
    subdirectory = args.root / "subdirectory"
    subdirectory.mkdir()
    for root in (plain, subdirectory):
        args.root = root
        with pytest.raises(seat.DispatchError, match="Root must be the top level of a detached Git worktree"):
            seat.run_dispatch(args)
    assert calls == []


def test_linked_detached_worktree_is_accepted_by_the_root_guard(job):
    args, _ = job
    assert seat.detached_worktree_root(args.root.resolve()) is None


def test_one_neutral_commit_is_refused_while_attached_and_accepted_when_detached(tmp_path):
    root = tmp_path / "consumer"
    root.mkdir()
    git(root, "init")
    (root / "fixture.txt").write_bytes(b"fixture\n")
    git(root, "config", "user.name", "consumer")
    git(root, "config", "user.email", "consumer@invalid")
    git(root, "config", "commit.gpgsign", "false")
    git(root, "add", "--all")
    git(root, "commit", "-m", "consumer")

    assert git(root, "rev-list", "--count", "HEAD").stdout.strip() == b"1"
    assert "HEAD is attached" in seat.detached_worktree_root(root.resolve())

    git(root, "checkout", "--detach", "HEAD")
    assert seat.detached_worktree_root(root.resolve()) is None


def test_root_guard_reasons_distinguish_attached_subdirectory_and_nonrepository(job, tmp_path):
    args, _ = job
    git(args.root, "checkout", "-B", "attached")
    assert "HEAD is attached" in seat.detached_worktree_root(args.root.resolve())
    git(args.root, "checkout", "--detach")
    subdirectory = args.root / "subdirectory"
    subdirectory.mkdir()
    assert "not the worktree top level" in seat.detached_worktree_root(subdirectory.resolve())
    plain = tmp_path / "plain"
    plain.mkdir()
    assert "not a Git worktree" in seat.detached_worktree_root(plain.resolve())


def test_root_guard_keeps_a_lawful_root_when_git_trace_writes_stderr(job, monkeypatch):
    args, _ = job
    monkeypatch.setenv("GIT_TRACE", "1")
    assert seat.detached_worktree_root(args.root.resolve()) is None


def test_root_guard_ignores_inherited_git_directory_variables(job, tmp_path, monkeypatch):
    args, _ = job
    plain = tmp_path / "plain"
    plain.mkdir()
    monkeypatch.setenv("GIT_DIR", str(args.root / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(plain))
    monkeypatch.setenv("GIT_COMMON_DIR", str(args.root / ".git"))
    try:
        assert "not a Git worktree" in seat.detached_worktree_root(plain.resolve())
    finally:
        for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
            monkeypatch.delenv(name, raising=False)


def test_root_guard_surfaces_a_git_probe_failure(job, monkeypatch):
    args, _ = job
    monkeypatch.setattr(
        seat.seat_process,
        "run_read",
        lambda command, **_kwargs: subprocess.CompletedProcess(command, 128, b"", b"fatal: fixture Git failure"),
    )
    assert "Git root probe failed: fatal: fixture Git failure" in seat.detached_worktree_root(
        args.root.resolve()
    )


@pytest.mark.parametrize("classification,expected", [
    ("ordinary", "high"), ("cold", "xhigh"), ("terminal", "xhigh"),
])
def test_claude_effort_defaults_from_judgment_classification(job, classification, expected):
    args, _ = job
    args.classification = classification
    assert seat.run_dispatch(args) == 0
    flags = seen(args, "claude")["argv"]
    assert flags[flags.index("--effort") + 1] == expected
    assert record(args)["attempts"][0]["classification"] == classification


def test_explicit_claude_effort_overrides_classification(job):
    args, _ = job
    args.classification = "cold"
    args.claude_effort = "medium"
    assert seat.run_dispatch(args) == 0
    flags = seen(args, "claude")["argv"]
    assert flags[flags.index("--effort") + 1] == "medium"


@pytest.mark.parametrize("vendor", seat.VENDORS)
@pytest.mark.parametrize("kind", ["missing", "auth", "quota", "zero_exit", "hold"])
def test_unavailable_falls_back_once_and_records_reason(job, monkeypatch, vendor, kind):
    args, _ = job
    args.vendor = vendor
    args.own_vendor = "claude" if vendor == "codex" else "codex"
    reason = "Not logged in" if kind == "auth" else "You've hit your usage limit. Try again tomorrow."
    if kind == "missing":
        resolver = seat.resolve_command
        def missing(chosen, explicit):
            if chosen == vendor:
                raise CliNotFound(f"{vendor} not installed")
            return resolver(chosen, explicit)
        monkeypatch.setattr(seat, "resolve_command", missing)
    elif kind == "hold":
        args.hold_file.write_bytes(f"{vendor} 2026-09-13T00:00:00Z\n".encode())
    elif kind == "zero_exit":
        scenario = {"message": reason}
        if vendor == "codex":
            scenario["stdout"] = json.dumps({"type": "error", "message": reason})
        configure(job, {vendor: scenario})
    elif vendor == "codex":
        configure(job, {vendor: {"exit": 1, "message": "partial verdict must not escape",
                                "stdout": json.dumps({"type": "turn.failed", "error": {"message": reason}})}})
    else:
        configure(job, {vendor: {"exit": 1, "stdout": json.dumps({"type": "result", "subtype": "error_during_execution",
                          "is_error": True, "errors": [reason], "result": "partial verdict must not escape"})}})
    before = args.hold_file.read_bytes() if args.hold_file.exists() else None
    assert seat.run_dispatch(args, now=NOW) == 0
    verdict = args.output.read_text(encoding="utf-8")
    assert verdict.startswith(f"Fallback: {vendor} -> {args.own_vendor}; reason: ")
    assert "partial verdict" not in verdict
    log = record(args)
    assert [a["vendor"] for a in log["attempts"]] == [vendor, args.own_vendor]
    assert log["actual_vendor"] == args.own_vendor
    assert log["fallback_reason"]
    assert log["staffing_status"] == "degraded"
    assert log["staffing_reason"] == log["fallback_reason"]
    assert log["staffing_qualification"] == {
        "cross_vendor_satisfied": False, "same_vendor_reason": None,
        "comparison_vendor": args.own_vendor,
    }
    assert base64.b64decode(seen(args, args.own_vendor)["stdin"]) == sent(
        args, args.own_vendor, args.dispatch.read_bytes())
    fallback = log["attempts"][1]
    expected_effort = (
        seat.CLAUDE_EFFORTS[args.classification]
        if args.own_vendor == "claude" else seat.DEFAULT_CODEX_EFFORT
    )
    assert (fallback["model"], fallback["effort"]) == (
        seat.DEFAULT_MODELS[args.own_vendor], expected_effort
    )
    assert fallback["usage"]["model"]["requested"] == seat.DEFAULT_MODELS[args.own_vendor]
    assert (args.hold_file.read_bytes() if args.hold_file.exists() else None) == before


def test_degraded_fallback_qualifies_only_with_stage_local_same_vendor_reason(job):
    args, _ = job
    args.same_vendor_reason = "primary vendor was unavailable for this cold stage"
    configure(job, {"claude": {"message": "Not logged in"}})
    assert seat.run_dispatch(args) == 0
    logged = record(args)
    assert logged["staffing_status"] == "degraded"
    assert logged["requested_vendor"] == "claude"
    assert logged["actual_vendor"] == "codex"
    assert logged["staffing_qualification"] == {
        "cross_vendor_satisfied": True,
        "same_vendor_reason": "primary vendor was unavailable for this cold stage",
        "comparison_vendor": "codex",
    }


@pytest.mark.parametrize("vendor", seat.VENDORS)
@pytest.mark.parametrize("scenario", [
    {"exit": 2, "stderr": "invalid argument --bad", "stdout": "not JSON"},
    {"stdout": "not JSON"},
    {"message": ""},
    {"sleep": 45},
])
def test_other_failures_never_fallback_or_publish(job, monkeypatch, vendor, scenario):
    args, _ = job
    args.vendor = vendor
    args.own_vendor = "claude" if vendor == "codex" else "codex"
    configure(job, {vendor: scenario})
    if "sleep" in scenario:
        # Classification and refusal are the contract here. Real timeout
        # containment is covered by the native deadline and descendant cases.
        def timed_out(command, **kwargs):
            kwargs["on_launch"](os.getpid())
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        monkeypatch.setattr(seat, "run_process", timed_out)
    assert seat.run_dispatch(args) == 1
    assert not args.output.exists()
    assert len(record(args)["attempts"]) == 1
    assert not (args.root / f"seen-{args.own_vendor}.json").exists()


def test_codex_rejecting_apps_feature_never_retries_or_publishes(job):
    args, _ = job
    args.vendor = "codex"
    args.own_vendor = "claude"
    configure(job, {"codex": {
        "exit": 2, "stderr": "Unknown feature flag: apps", "stdout": "",
        "message": None,
    }})

    assert seat.run_dispatch(args) == 1

    logged = record(args)
    assert logged["outcome"] == "error"
    assert len(logged["attempts"]) == 1
    assert logged["attempts"][0]["exit_code"] == 2
    assert logged["fallback_reason"] is None
    flags = seen(args, "codex")["argv"]
    assert flags[flags.index("--disable") + 1] == "apps"
    assert "apps._default.enabled=false" in flags
    assert not args.output.exists()
    assert not (args.root / "seen-claude.json").exists()
    assert seat.sidecar(args.output, ".codex.stderr.log").read_bytes() == b"Unknown feature flag: apps"


@pytest.mark.parametrize("vendor", seat.VENDORS)
def test_successful_quotes_are_not_outages(job, vendor):
    args, _ = job
    args.vendor = vendor
    message = 'would\nThe diagnostic "Not logged in" is handled; "rate limit exceeded" is quoted evidence.\n'
    configure(job, {vendor: {"message": message}})
    assert seat.run_dispatch(args) == 0
    assert args.output.read_text() == message
    assert len(record(args)["attempts"]) == 1


@pytest.mark.parametrize("same_vendor", [False, True])
def test_no_fallback_loop_when_both_vendors_held_or_same(job, same_vendor):
    args, _ = job
    if same_vendor:
        args.own_vendor = args.vendor
    args.hold_file.write_bytes(b"claude 2026-09-13T00:00:00Z\ncodex 2026-09-13T00:00:00Z\n")
    assert seat.run_dispatch(args, now=NOW) == 1
    assert not args.output.exists()
    assert len(record(args)["attempts"]) == (1 if same_vendor else 2)
    assert not list(args.root.glob("seen-*"))


def test_fallback_error_retains_both_attempts_without_verdict(job):
    args, _ = job
    configure(job, {
        "claude": {"message": "Not logged in"},
        "codex": {"exit": 3, "stdout": json.dumps({"type": "turn.failed"})},
    })
    assert seat.run_dispatch(args) == 1
    assert not args.output.exists()
    assert [a["outcome"] for a in record(args)["attempts"]] == ["unavailable", "error"]


@pytest.mark.parametrize("timestamp", ["2026-09-11T12:00:00Z", "2026-09-12T08:00:00-04:00"])
def test_expired_and_exact_reset_are_tried_without_editing_hold(job, timestamp):
    args, _ = job
    original = f"claude {timestamp}\n".encode()
    args.hold_file.write_bytes(original)
    assert seat.run_dispatch(args, now=NOW) == 0
    assert record(args)["actual_vendor"] == "claude"
    assert args.hold_file.read_bytes() == original


@pytest.mark.parametrize("content", ["claude tomorrow", "claude 2026-09-12T12:00:00", "unknown 2026-09-13T00:00:00Z",
                                     "# comment", "claude 2026-09-13T00:00:00Z\nclaude 2026-09-14T00:00:00Z"])
def test_invalid_hold_fails_before_a_launch(job, content):
    args, _ = job
    args.hold_file.write_bytes(content.encode())
    with pytest.raises(seat.DispatchError, match="one row per vendor"):
        seat.run_dispatch(args)
    assert not args.output.exists()
    assert not list(args.root.glob("seen-*"))


def test_default_hold_path_is_independent_of_working_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    first = seat.default_hold_file()
    (tmp_path / "other").mkdir()
    monkeypatch.chdir(tmp_path / "other")
    assert seat.default_hold_file() == first == tmp_path / ".tradecraft/vendor-holds"


@pytest.mark.parametrize("suffix", ["", ".run.json", ".codex.stdout.log", ".claude.stderr.log"])
def test_existing_output_is_preserved_without_spending_usage(job, suffix):
    args, _ = job
    target = seat.sidecar(args.output, suffix)
    target.write_bytes(b"old evidence")
    with pytest.raises(seat.DispatchError, match="Refusing existing output"):
        seat.run_dispatch(args)
    assert target.read_bytes() == b"old evidence"
    assert not list(args.root.glob("seen-*"))


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
def test_invalid_timeout_is_preflight_error(job, timeout):
    args, _ = job
    args.timeout_seconds = timeout
    with pytest.raises(seat.DispatchError, match="finite and positive"):
        seat.run_dispatch(args)
    assert not list(args.root.glob("seen-*"))


def test_permission_error_explains_host_route_without_fallback(job, monkeypatch):
    args, _ = job
    def denied(*a, **k):
        raise PermissionError("access denied")
    monkeypatch.setattr(seat, "run_process", denied)
    with pytest.raises(seat.DispatchError, match="approval-managed host execution"):
        seat.run_dispatch(args)
    assert len(record(args)["attempts"]) == 1
    assert not args.output.exists()


def test_claude_tool_denial_is_failure_even_with_final_prose(job):
    args, _ = job
    configure(job, {"claude": {"stdout": json.dumps({"type": "result", "subtype": "success", "is_error": False,
                  "result": "I could not read that", "permission_denials": [{"tool_name": "Read"}]})}})
    assert seat.run_dispatch(args) == 1
    assert not args.output.exists()
    assert len(record(args)["attempts"]) == 1


@pytest.mark.parametrize("code", ["rate_limit", "authentication_failed"])
def test_claude_error_category_causes_fallback(job, code):
    args, _ = job
    configure(job, {"claude": {"stdout": json.dumps({"type": "result", "subtype": "error_during_execution", "is_error": True,
                                                   "error": code, "result": "The seat did not finish"})}})
    assert seat.run_dispatch(args) == 0
    assert record(args)["actual_vendor"] == "codex"


def test_hold_added_during_primary_run_is_obeyed_before_fallback(job, monkeypatch):
    args, _ = job
    configure(job, {"claude": {"message": "Not logged in"}})
    original = seat.interpret
    def interpret(*values):
        args.hold_file.write_bytes(b"codex 2026-09-13T00:00:00Z\n")
        return original(*values)
    monkeypatch.setattr(seat, "interpret", interpret)
    assert seat.run_dispatch(args, now=NOW) == 1
    assert not (args.root / "seen-codex.json").exists()
    assert "owner hold" in record(args)["attempts"][1]["reason"]


def test_invalid_final_utf8_keeps_runtime_logs_and_no_verdict(job):
    args, _ = job
    args.vendor = "codex"
    configure(job, {"codex": {"last_hex": "ff", "stderr": "runtime diagnostic"}})
    with pytest.raises(UnicodeError):
        seat.run_dispatch(args)
    assert seat.sidecar(args.output, ".codex.stderr.log").read_bytes() == b"runtime diagnostic"
    assert not args.output.exists()


def test_empty_dispatch_is_a_preflight_error(job):
    args, _ = job
    args.dispatch.write_bytes(b"  \n")
    with pytest.raises(seat.DispatchError, match="empty"):
        seat.run_dispatch(args)
    assert not list(args.root.glob("seen-*"))


@pytest.mark.parametrize("suffix", ["", ".run.json", ".claude.stdout.log"])
def test_output_cannot_create_the_hold_file(job, suffix):
    args, _ = job
    args.hold_file = seat.sidecar(args.output, suffix)
    with pytest.raises(seat.DispatchError, match="also an input"):
        seat.run_dispatch(args)
    assert not args.hold_file.exists()
    assert not list(args.root.glob("seen-*"))


def test_relocated_library_has_no_repository_dependency(tmp_path):
    copied = tmp_path / "installed/lib"
    shutil.copytree(LIB, copied, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    manifest = copied.parent / ".claude-plugin" / "plugin.json"
    manifest.parent.mkdir()
    manifest.write_bytes((LIB.parent / ".claude-plugin" / "plugin.json").read_bytes())
    help_run = subprocess.run([sys.executable, str(copied / "dispatch_seat.py"), "--help"], cwd=tmp_path,
                              stdin=subprocess.DEVNULL, capture_output=True)
    assert help_run.returncode == 0
    assert b"--own-vendor" in help_run.stdout
    assert b"--requires {read,execute}" in help_run.stdout
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    imports = subprocess.run([sys.executable, "-c", """
import importlib
from pathlib import Path

copied = Path.cwd().resolve()
for path in sorted(copied.glob("*.py")):
    try:
        module = importlib.import_module(path.stem)
    except BaseException as exc:
        raise AssertionError(f"{path.name} failed to import") from exc
    source = getattr(module, "__file__", None)
    assert source and Path(source).resolve().is_relative_to(copied), (
        f"{path.name} loaded from {source}, outside {copied}"
    )
"""], cwd=copied, stdin=subprocess.DEVNULL, capture_output=True, env=env)
    assert imports.returncode == 0, imports.stdout.decode(errors="replace") + imports.stderr.decode(errors="replace")


@pytest.mark.parametrize("vendor", seat.VENDORS)
@pytest.mark.parametrize("message", [
    "API Error: 401 is a literal used by the implementation; no authentication failure occurred.",
    "Rate limit exceeded. This is the diagnostic covered by the patch; the implementation is correct.",
])
def test_explanatory_diagnostic_prefix_keeps_the_original_verdict(job, vendor, message):
    args, _ = job
    args.vendor = vendor
    args.own_vendor = "claude" if vendor == "codex" else "codex"
    configure(job, {vendor: {"message": message}})
    assert seat.run_dispatch(args) == 0
    assert args.output.read_text(encoding="utf-8") == message
    assert len(record(args)["attempts"]) == 1


def test_malformed_claude_bytes_are_rejected_and_recoverable(job, monkeypatch):
    args, _ = job
    raw = b'{"type":"result","subtype":"success","is_error":false,"result":"would \xff not"}'
    code = "import sys; sys.stdout.buffer.write(bytes.fromhex(" + repr(raw.hex()) + "))"
    monkeypatch.setattr(seat, "resolve_command", lambda *a: [sys.executable, "-c", code])
    with pytest.raises(UnicodeError):
        seat.run_dispatch(args)
    assert not args.output.exists()
    assert len(record(args)["attempts"]) == 1
    assert record(args)["attempts"][0]["stdout_encoding"] == "raw-bytes"
    assert seat.sidecar(args.output, ".claude.stdout.log").read_bytes() == raw


@pytest.mark.parametrize("http_status", [401, 429])
def test_captured_codex_http_failures_fall_back_without_discarding_success(job, http_status):
    args, _ = job
    args.vendor, args.own_vendor = "codex", "claude"
    fixtures = json.loads((LIB / "tests/fixtures/codex-errors.json").read_bytes())
    captured = fixtures["cases"][str(http_status)]
    configure(job, {"codex": {"exit": 1, "stdout": captured, "message": "discard partial"}})
    assert seat.run_dispatch(args) == 0
    assert record(args)["actual_vendor"] == "claude"
    assert len(record(args)["attempts"]) == 2
    assert "discard partial" not in args.output.read_text(encoding="utf-8")
    # The same status words in a successful answer are not a failed event.
    args.output = args.output.with_name("quoted.md")
    message = json.loads(captured.splitlines()[-1])["error"]["message"] + " -- this is an example."
    configure(job, {"codex": {"message": message}})
    assert seat.run_dispatch(args) == 0
    assert args.output.read_text(encoding="utf-8") == message
    args.output = args.output.with_name("server-error.md")
    configure(job, {"codex": {"exit": 1, "stdout": fixtures["cases"]["500"]}})
    assert seat.run_dispatch(args) == 1
    assert len(record(args)["attempts"]) == 1
    assert not args.output.exists()


def test_uncreatable_sidecar_fails_before_child_runs(job):
    args, _ = job
    args.output = args.output.with_name("a" * 242)
    if os.name == "nt":
        args.output = Path("\\\\?\\" + str(args.output))
    with pytest.raises(OSError):
        seat.run_dispatch(args)
    assert not list(args.root.glob("seen-*"))
    assert not seat.sidecar(args.output, ".run.json").exists()
    args.output = args.output.with_name("a" * 237)
    assert seat.run_dispatch(args) == 0
    assert args.output.exists()


def test_fallback_cannot_read_discarded_transcript_but_caller_can(job, monkeypatch):
    args, _ = job
    primary = json.dumps({"type": "result", "subtype": "error_during_execution", "is_error": True,
                          "error": "rate_limit", "result": "DISCARDED_PARTIAL_VERDICT"})
    first = "import sys; sys.stdout.write(" + repr(primary) + ")"
    second = (
        "import sys\nfrom pathlib import Path\n"
        "found = any(b'DISCARDED_PARTIAL_VERDICT' in p.read_bytes() for p in Path.cwd().rglob('*.stdout.log'))\n"
        "Path(sys.argv[sys.argv.index('--output-last-message')+1]).write_bytes(str(found).encode())\n"
        "print('{\"type\":\"turn.completed\"}')\n"
    )
    monkeypatch.setattr(seat, "resolve_command", lambda vendor, explicit: [
        sys.executable, "-c", first if vendor == "claude" else second])
    args.output = args.root / "in.md"
    with pytest.raises(seat.records.RecordError, match="outside the recipient root"):
        seat.run_dispatch(args)
    assert not list(args.root.glob("seen-*"))

    args.output = args.root.parent / "out.md"
    assert seat.run_dispatch(args) == 0
    assert args.output.read_text(encoding="utf-8").endswith("False")
    assert b"DISCARDED_PARTIAL_VERDICT" in seat.sidecar(args.output, ".claude.stdout.log").read_bytes()


def test_timeout_stops_a_started_descendant(job, monkeypatch, record_property):
    args, _ = job
    child = args.root / "child.py"
    child.write_text(
        "import json,sys,time\nfrom pathlib import Path\n"
        f"sys.path.insert(0,{str(LIB)!r})\nimport run_lifecycle as lifecycle\n"
        "Path('pending').write_bytes(json.dumps(lifecycle.process_identity()).encode())\n"
        "Path('pending').replace('started')\n"
        "time.sleep(45)\nPath('finished').write_bytes(b'yes')\n", encoding="utf-8", newline="\n")
    wrapper = "import subprocess,sys,time; subprocess.Popen([sys.executable,sys.argv[1]],stdin=sys.stdin,stdout=sys.stdout,stderr=sys.stderr); time.sleep(50)"
    monkeypatch.setattr(seat, "resolve_command", lambda *a: [sys._base_executable, "-c", wrapper, str(child)])
    original = seat.run_process
    def stop_after_child_started(command, **kwargs):
        tick = kwargs["on_tick"]
        def trigger():
            tick()
            if (args.root / "started").exists():
                raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return original(command, **{**kwargs, "on_tick": trigger})
    monkeypatch.setattr(seat, "run_process", stop_after_child_started)
    # The state transition triggers cancellation; this limit only guards hangs.
    args.timeout_seconds = 60
    started = time.monotonic()
    assert seat.run_dispatch(args) == 1
    elapsed = time.monotonic() - started
    record_property("launcher_elapsed_seconds", elapsed)
    record_property("caller_limit_seconds", args.timeout_seconds)
    assert (args.root / "started").exists(), "The descendant must actually start before cancellation."
    identity = json.loads((args.root / "started").read_bytes())
    assert seat.lifecycle.liveness({"launcher_process": identity}) == "stopped", "The descendant survived cancellation."
    assert not (args.root / "finished").exists(), "The descendant continued after the deadline."
    assert elapsed < args.timeout_seconds, "Pipe-owning descendants delayed timeout cleanup."
    assert not args.output.exists()
    assert len(record(args)["attempts"]) == 1


@pytest.mark.parametrize("limit", [5, 10])
def test_caller_limit_with_no_launch_window_starts_no_seat(job, monkeypatch, limit):
    args, _ = job
    args.timeout_seconds = limit
    # The limit is the recipient's whole time; a launch is refused only once the entrance's cap is spent.
    args.invocation_started_monotonic = seat.time.monotonic() - 901
    monkeypatch.setattr(seat, "run_process", lambda *_a, **_k: pytest.fail("launched without a useful window"))
    with pytest.raises(seat.DispatchError, match="900-second cap"):
        seat.run_dispatch(args)
    assert not args.output.exists()
    assert not list(args.root.glob("seen-*.json"))



def test_ceiling_uses_one_completion_write_after_recipient_stop(job, monkeypatch):
    args, _ = job
    writes = []
    original = seat.records.GrowingRun.checkpoint
    def checkpoint(growing):
        if growing.record.get("interruption_cause") == "ceiling":
            writes.append(growing.record["lifecycle"])
        return original(growing)
    monkeypatch.setattr(seat.records.GrowingRun, "checkpoint", checkpoint)
    event = {"type": "system", "subtype": "init", "session_id": "0199a213-81c0-7800-8aa1-bbab2a035a53"}
    def timed_out(command, **kwargs):
        raw = json.dumps(event).encode() + b"\n"
        kwargs["on_launch"](os.getpid())
        kwargs["on_output"]("stdout", raw)
        raise subprocess.TimeoutExpired(command, kwargs["timeout"], output=raw)
    monkeypatch.setattr(seat, "run_process", timed_out)
    assert seat.run_dispatch(args) == 1
    assert writes == ["completed"], "Redundant post-stop writes consume the completion reserve."
    assert record(args)["outcome"] == "interrupted"

@pytest.mark.parametrize("failure", ["write", "flush", "close"])
def test_record_failure_never_publishes_a_verdict(job, monkeypatch, failure):
    args, _ = job
    original = Path.open
    record_path = seat.sidecar(args.output, ".run.json")
    class FailingRecord:
        def __init__(self, stream):
            self.stream = stream
        def write(self, content):
            if failure == "write":
                self.stream.write(content[:5])
                raise OSError("record write failed")
            return self.stream.write(content)
        def flush(self):
            if failure == "flush":
                raise OSError("record flush failed")
            self.stream.flush()
        def close(self):
            self.stream.close()
            if failure == "close":
                raise OSError("record close failed")
    def opened(path, mode="r", *a, **kw):
        stream = original(path, mode, *a, **kw)
        return FailingRecord(stream) if path == record_path and mode == "xb" else stream
    if failure == "close":
        monkeypatch.setattr(Path, "open", opened)
    else:
        monkeypatch.setattr(
            seat.records.GrowingRun, "finish",
            lambda *_args: (_ for _ in ()).throw(OSError(f"record {failure} failed")),
        )
    with pytest.raises(OSError, match="record"):
        seat.run_dispatch(args)
    assert not args.output.exists()


def test_partial_verdict_write_is_not_published(job, monkeypatch):
    args, _ = job
    def partial(path, content):
        with path.open("xb") as stream:
            stream.write(content[:3])
        raise OSError("verdict write failed")
    monkeypatch.setattr(seat.records, "write_bytes", partial)
    with pytest.raises(OSError, match="verdict write failed"):
        seat.run_dispatch(args)
    assert not args.output.exists()
    assert not list(args.output.parent.glob(".tradecraft-publish-*"))
    assert record(args)["attempts"][0]["outcome"] == "success"


def test_verdict_publication_race_is_recorded_without_a_false_success(job, monkeypatch):
    args, _ = job
    link = os.link
    def raced(source, destination):
        if source == args.output:
            return link(source, destination)
        assert not record(args).get("completed_at")
        assert Path(source).read_bytes()
        destination.write_bytes(b"another caller")
        link(source, destination)
    monkeypatch.setattr(seat.records.os, "link", raced)
    with pytest.raises(FileExistsError):
        seat.run_dispatch(args)
    assert args.output.read_bytes() == b"another caller"
    logged = record(args)
    assert logged["outcome"] == "error"
    assert logged["result"]["published_output"] is None
    source = Path(logged["result"]["source_output"])
    assert source.read_bytes().startswith(b"would not\n")
    assert not list(args.output.parent.glob(".tradecraft-publish-*"))


def test_unsupported_atomic_publication_fails_before_usage(job, monkeypatch):
    args, _ = job
    def unsupported(*args):
        raise OSError("hard links unavailable")
    monkeypatch.setattr(os, "link", unsupported)
    with pytest.raises(OSError, match="hard links unavailable"):
        seat.run_dispatch(args)
    assert not list(args.root.glob("seen-*"))
    assert not args.output.exists()
    assert not seat.sidecar(args.output, ".run.json").exists()
    assert not list(args.output.parent.glob(".tradecraft-publish-*"))


def test_classification_is_required_by_the_cli(job):
    args, _ = job
    argv = [
        "--dispatch", str(args.dispatch), "--root", str(args.root),
        "--vendor", "claude", "--own-vendor", "codex",
        "--work", "issue", "--stage", "cold-read",
        "--settings-source", "brief", "--settings-scope", "cold seat",
    ]
    with pytest.raises(SystemExit):
        seat.parser().parse_args(argv)


def test_capability_is_required_by_the_cli(job, capsys):
    args, _ = job
    argv = [
        "--dispatch", str(args.dispatch), "--root", str(args.root),
        "--vendor", "claude", "--own-vendor", "codex",
        "--work", "issue", "--stage", "cold-read", "--classification", "ordinary",
        "--settings-source", "brief", "--settings-scope", "cold seat",
    ]
    with pytest.raises(SystemExit):
        seat.parser().parse_args(argv)
    assert "--requires" in capsys.readouterr().err


def test_skipped_attempt_has_unknown_elapsed_with_reason(job):
    args, _ = job
    args.hold_file.write_bytes(b"claude 2026-09-13T00:00:00Z\ncodex 2026-09-13T00:00:00Z\n")
    assert seat.run_dispatch(args, now=NOW) == 1
    for attempt in record(args)["attempts"]:
        assert attempt["elapsed_seconds"] is None
        assert attempt["elapsed_seconds_unavailable_reason"] == attempt["reason"]


def test_interpretation_failure_still_completes_the_attempt(job, monkeypatch):
    args, _ = job
    monkeypatch.setattr(
        seat, "interpret", lambda *_: (_ for _ in ()).throw(UnicodeError("bad final text"))
    )
    with pytest.raises(UnicodeError, match="bad final text"):
        seat.run_dispatch(args)
    logged = record(args)
    attempt = logged["attempts"][0]
    assert logged["error"] == "bad final text"
    assert attempt["reason"] == "could not interpret claude return: bad final text"
    assert attempt["observed"]["raw"] is not None
    assert attempt["elapsed_seconds"] >= 0


def test_fallback_keeps_durable_primary_transcript_outside_recipient_tree(job, monkeypatch):
    args, _ = job
    configure(job, {"claude": {"message": "Not logged in"}})
    original = seat.run_process
    calls = 0
    def checked(command, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            log = seat.sidecar(args.output, ".claude.stdout.log")
            assert log.read_bytes()
            assert not log.is_relative_to(args.root)
            assert str(log) not in command
            assert str(log).encode() not in kwargs["input"]
        return original(command, **kwargs)
    monkeypatch.setattr(seat, "run_process", checked)
    assert seat.run_dispatch(args) == 0
    assert calls == 2
    assert seat.sidecar(args.output, ".claude.stdout.log").read_bytes()


def test_setting_sources_name_classification_and_default_model(job):
    args, _ = job
    assert seat.run_dispatch(args) == 0
    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    sources = request["requested"]["sources"]
    assert sources["classification"] == "issuecomment-5655702442"
    assert sources["model"] == "dispatch_seat default"
    assert sources["effort"] == "classification mapping"
    assert sources["required_capability"] == "issuecomment-5655702442"


@pytest.mark.parametrize("contents", [b"{malformed", json.dumps({
    "schema_version": 1, "entries": [{
        "id": "inherited-ruling", "role": "ordinary_seat", "vendor": "claude",
        "replaces": {"model": seat.DEFAULT_MODELS["claude"], "effort": "high"},
        "model": "inherited-model", "effort": "max", "source": "fixture-ruling",
    }],
}).encode()])
def test_suite_ignores_inherited_machine_ruling(tmp_path, contents):
    home = tmp_path / "inherited-home"
    folder = home / ".tradecraft"
    folder.mkdir(parents=True)
    (folder / "model-rulings.json").write_bytes(contents)
    environment = dict(os.environ, HOME=str(home), USERPROFILE=str(home))
    result = subprocess.run(
        [sys.executable, "-m", "pytest", str(Path(__file__)),
         "-k", "test_setting_sources_name_classification_and_default_model", "-q"],
        cwd=LIB.parent, env=environment, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    assert result.returncode == 0, result.stdout.decode(errors="replace") + result.stderr.decode(errors="replace")


def test_fallback_records_its_own_explicit_value_sources(job):
    args, _ = job
    args.claude_model = "claude-owner"
    args.claude_effort = "max"
    args.claude_model_source = "issue-comment:owner"
    args.claude_effort_source = "issue-comment:owner"
    args.codex_model = seat.DEFAULT_MODELS["codex"]
    args.codex_effort = seat.DEFAULT_CODEX_EFFORT
    args.codex_model_source = "dispatch_seat default"
    args.codex_effort_source = "dispatch_seat default"
    configure(job, {"claude": {"message": "Not logged in"}})
    assert seat.run_dispatch(args) == 0
    primary, fallback = record(args)["attempts"]
    assert primary["setting_sources"]["model"] == "issue-comment:owner"
    assert primary["setting_sources"]["effort"] == "issue-comment:owner"
    assert fallback["setting_sources"]["model"] == "dispatch_seat default"
    assert fallback["setting_sources"]["effort"] == "dispatch_seat default"


def test_unknown_capability_does_not_fall_through_to_read_mode(job):
    args, _ = job
    with pytest.raises(seat.DispatchError, match="unknown required capability"):
        seat.can_supply("claude", "network")
    with pytest.raises(seat.DispatchError, match="unknown required capability"):
        seat.build_command("claude", ["claude"], args.root, args.output, "opus", "xhigh", "network")
    with pytest.raises(seat.DispatchError, match="unknown required capability"):
        seat.permission_boundary("claude", "network", args.root)


def test_failed_dispatch_prints_its_id_and_bundle_path(job, capsys):
    args, _ = job
    configure(job, {"claude": {"exit": 2, "stderr": "bad option"}})
    assert seat.run_dispatch(args) == 1
    logged = record(args)
    assert logged["result"]["published_output"] is None
    output = capsys.readouterr().out
    assert logged["dispatch_id"] in output
    assert str(args.output) in output


def test_explicit_empty_model_is_rejected_without_a_bundle(job):
    args, _ = job
    args.claude_model = ""
    with pytest.raises(seat.DispatchError, match="claude model and effort must be nonempty"):
        seat.run_dispatch(args)
    assert not list(args.output.parent.glob("verdict.md*"))


def test_publication_failure_is_recorded_without_a_false_published_path(job, monkeypatch):
    args, _ = job
    monkeypatch.setattr(
        seat.records, "publish_output",
        lambda *_args: (_ for _ in ()).throw(OSError("hard link failed")),
    )
    with pytest.raises(OSError, match="hard link failed"):
        seat.run_dispatch(args)
    logged = record(args)
    assert logged["outcome"] == "error"
    assert logged["attempts"][0]["outcome"] == "success"
    assert logged["result"]["published_output"] is None
    assert "hard link failed" in logged["result"]["published_output_unavailable_reason"]
    assert not args.output.exists()


@pytest.mark.parametrize(("role", "classification"), [
    ("ordinary_seat", "ordinary"), ("cold_seat", "cold"),
    ("terminal_seat", "terminal"), ("use_consumer", "cold"),
])
@pytest.mark.parametrize("vendor", ["codex", "claude"])
def test_direct_seat_role_bridge_and_partial_explicit_field(job, monkeypatch, role, classification, vendor):
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: args.output.parent / "home")
    args.role, args.classification, args.vendor, args.own_vendor = role, classification, vendor, vendor
    model = seat.DEFAULT_MODELS[vendor]
    effort = seat.CLAUDE_EFFORTS[classification] if vendor == "claude" else seat.DEFAULT_CODEX_EFFORT
    path = Path.home() / ".tradecraft" / "model-rulings.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(json.dumps({"schema_version": 1, "entries": [{
        "id": "seat-ruling", "role": role, "vendor": vendor,
        "replaces": {"model": model, "effort": effort},
        "model": "seat-ruled", "effort": "seat-effort", "source": "seat-ruling-record",
    }]}).encode())
    setattr(args, vendor + "_model", model)
    setattr(args, vendor + "_model_source", "explicit matching default")
    configure(job, {vendor: {"message": "verdict\n"}})
    assert seat.run_dispatch(args, now=NOW) == 0
    path.unlink()
    attempt = record(args)["attempts"][0]
    assert attempt["model"] == model
    assert attempt["effort"] == "seat-effort"
    assert attempt["setting_sources"]["model"] == "explicit matching default"
    assert "seat-ruling-record" in attempt["setting_sources"]["effort"]
    assert "seat-ruling" in attempt["setting_sources"]["effort"]


def test_fallback_keeps_printed_bridge_snapshot_and_distinct_sources(job, monkeypatch, capsys):
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: args.output.parent / "home")
    path = Path.home() / ".tradecraft" / "model-rulings.json"
    path.parent.mkdir(parents=True)
    entries = [{"id": f"ruling-{vendor}", "role": "ordinary_seat", "vendor": vendor,
        "replaces": {"model": seat.DEFAULT_MODELS[vendor], "effort": (
            seat.CLAUDE_EFFORTS["ordinary"] if vendor == "claude" else seat.DEFAULT_CODEX_EFFORT)},
        "model": f"ruled-{vendor}", "effort": f"effort-{vendor}", "source": f"record-{vendor}"}
        for vendor in seat.VENDORS]
    path.write_bytes(json.dumps({"schema_version": 1, "entries": entries}).encode())
    configure(job, {"claude": {"stdout": "API Error: 429", "exit": 1},
                    "codex": {"message": "fallback verdict\n"}})
    original = seat.run_process
    calls = []
    def launch(command, **kwargs):
        vendor = "claude" if "--output-format" in command else "codex"
        printed = capsys.readouterr().out
        assert '"attempt_vendor": "' + vendor + '"' in printed
        assert '"model": "ruled-' + vendor + '"' in printed
        assert command[command.index("--model") + 1] == "ruled-" + vendor
        if not calls:
            assert '"fallback"' in printed and '"vendor": "codex"' in printed
            path.write_bytes(b"malformed after primary resolution")
        calls.append(vendor)
        return original(command, **kwargs)
    monkeypatch.setattr(seat, "run_process", launch)
    assert seat.run_dispatch(args, now=NOW) == 0
    assert calls == ["claude", "codex"]
    path.unlink()
    attempts = record(args)["attempts"]
    for attempt in attempts:
        vendor = attempt["vendor"]
        assert attempt["model"] == "ruled-" + vendor
        provenance = json.loads(attempt["setting_sources"]["model"].removeprefix("model ruling "))
        assert provenance["id"] == "ruling-" + vendor
        assert provenance["source"] == "record-" + vendor
        assert provenance["path"] == str(path.resolve())


def test_invalid_bridge_seat_refuses_before_bundle_or_process(job, monkeypatch):
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: args.output.parent / "home")
    path = Path.home() / ".tradecraft" / "model-rulings.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"{")
    monkeypatch.setattr(seat, "run_process", lambda *_a, **_k: pytest.fail("spent on a seat"))
    with pytest.raises(seat.launch_settings.SettingsError):
        seat.run_dispatch(args, now=NOW)
    assert not seat.sidecar(args.output, ".request.json").exists()


@pytest.mark.parametrize(("stage", "classification", "expected"), [
    ("use", "cold", "use_consumer"), ("cold-seat", "cold", "cold_seat"),
    ("custom", "terminal", "terminal_seat"), ("custom", "ordinary", "ordinary_seat"),
])
def test_direct_role_inference_and_conflict(job, stage, classification, expected):
    args, _ = job
    args.stage, args.classification = stage, classification
    assert seat.selected_role(args) == expected
    args.role = "ordinary_seat" if classification != "ordinary" else "artifact_author"
    with pytest.raises(seat.DispatchError, match="classification"):
        seat.selected_role(args)


def test_deadline_expiry_is_a_ceiling_not_an_elevation_error(job, monkeypatch):
    args, _scenario = job
    def expired(*_a, **_k):
        raise TimeoutError("caller limit has no useful launch window")
    monkeypatch.setattr(seat, "run_process", expired)
    assert seat.run_dispatch(args) == 1
    run = record(args)
    assert run["interruption_cause"] == "ceiling"
    assert not run["attempts"][0]["launched"]
    assert "Cannot launch" not in run["attempts"][0]["reason"]
    assert "no fallback" in run["attempts"][0]["reason"]


def test_detached_root_deadline_is_not_a_git_spawn_error(tmp_path, monkeypatch):
    def expired(*_a, **_k):
        raise TimeoutError("caller limit has no useful launch window")
    monkeypatch.setattr(seat.lifecycle, "probe_timeout", expired)
    with pytest.raises(TimeoutError, match="caller limit"):
        seat.detached_worktree_root(tmp_path)



def test_real_missing_vendor_does_not_credit_a_seat_launch(job, monkeypatch):
    args, _scenario = job
    monkeypatch.setattr(seat, "resolve_command", lambda *_a: [str(args.root / "missing-vendor")])
    assert seat.run_dispatch(args) == 1
    assert all(not attempt["launched"] for attempt in record(args)["attempts"])


def test_887_R1_1_R2_1_R4_1_claude_seat_launches_protected_and_says_so(job, monkeypatch):
    args, _ = job
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS", "0")
    monkeypatch.setenv("BASH_MAX_TIMEOUT_MS", "300000")
    configure(job, {"claude": {}})
    assert seat.run_dispatch(args) == 0
    captured = seen(args, "claude")
    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    controls = request["launch_controls"]
    ceiling = math.floor(request["recipient_allocation_seconds"] * 1000)
    assert captured["background_switch"] == "1"
    assert captured["command_ceiling"] == str(ceiling) and controls["command_ceiling_ms"] == ceiling
    # The notice reaches a holder-written dispatch too; the retained input stays the dispatch.
    assert base64.b64decode(captured["stdin"]) == (
        args.dispatch.read_bytes() + b"\n\n" + controls["notice"].encode("utf-8"))
    assert f"({ceiling} ms)" in controls["notice"]
    assert seat.sidecar(args.output, ".dispatch.bin").read_bytes() == args.dispatch.read_bytes()
    assert controls["disallowed_tools"] == [] and controls["background_tasks"] == "disabled"
    assert record(args)["attempts"][0]["stream_check"]["status"] == "clean"


def test_887_R4_1_codex_seat_records_carry_neither_field(job, monkeypatch):
    # A launched session switches background work off itself, so the suite run inside one clears the switch here.
    monkeypatch.delenv("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS", raising=False)
    args, _ = job
    args.vendor = args.own_vendor = "codex"
    assert seat.run_dispatch(args) == 0
    assert seen(args, "codex")["background_switch"] is None
    assert "launch_controls" not in json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    assert "stream_check" not in record(args)["attempts"][0]


@pytest.mark.parametrize("face", ["daemon", "late-reply"])
def test_887_R3_2_seat_refuses_work_outliving_the_return_without_fallback(job, capsys, face):
    from test_launch_controls import daemon_face, late_reply_face
    args, _ = job
    raw = (daemon_face() if face == "daemon" else late_reply_face()).decode("utf-8")
    configure(job, {"claude": {"stdout": raw}})
    assert seat.run_dispatch(args) == 1
    logged = record(args)
    assert logged["outcome"] == "work_outlived_return"
    assert [attempt["vendor"] for attempt in logged["attempts"]] == ["claude"]
    attempt = logged["attempts"][0]
    assert attempt["outcome"] == "work_outlived_return"
    assert attempt["stream_check"]["status"] == "work_outlived_return"
    assert "work outlived the return" in attempt["reason"]
    assert not args.output.exists() and logged["result"]["published_output"] is None
    assert not seat.sidecar(args.output, ".source.bin").read_bytes()
    assert seat.sidecar(args.output, ".claude.stdout.log").read_bytes() == raw.encode("utf-8")
    assert "work outlived the return" in capsys.readouterr().err


@pytest.mark.parametrize("stage, requires, compared", [
    ("use", "execute", True), ("use", "read", False), ("cold-read", "execute", False)])
def test_906_ac10_only_a_claude_use_consumer_given_a_shell_is_compared(
        job, tmp_path, monkeypatch, stage, requires, compared):
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    args.stage, args.requires = stage, requires
    if stage == "use":
        args.classification = "cold"
    assert seat.run_dispatch(args) == 0
    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    logged = record(args)
    if not compared:
        assert "write_bound" not in request and "launch_comparison" not in logged
        return
    assert request["write_bound"]["file_tools"] is None
    assert request["write_bound"]["shell"] == "no OS fence"
    boundary = request["requested"]["permission_boundary"]
    assert "file_editing_tools=none" in boundary and "shell has no OS fence" in boundary
    assert "os_sandbox" not in boundary
    assert logged["launch_comparison"]["status"] == "clean"
    assert {entry["item"] for entry in logged["launch_comparison"]["coverage"]} >= {
        "switch", "registry", "dispatch-records", "own-request"}


def test_906_a_slow_before_snapshot_comes_out_of_the_cap_not_the_use_consumers_window(job, tmp_path, monkeypatch):
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    args.stage, args.requires, args.classification = "use", "execute", "cold"
    original = seat.launch_bound.Comparison.take_before

    def slow(self, seconds):
        time.sleep(1.5)
        return original(self, seconds)

    monkeypatch.setattr(seat.launch_bound.Comparison, "take_before", slow)
    assert seat.run_dispatch(args) == 0
    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    logged = record(args)
    claude = [attempt for attempt in logged["attempts"] if attempt["vendor"] == "claude"][0]
    # The before-snapshot is taken before the recipient starts, so the consumer keeps its whole limit.
    assert claude["allocation_seconds"] >= request["recipient_allocation_seconds"] - 1
    # The after-snapshot still had its cleanup window.
    comparison = logged["launch_comparison"]
    assert comparison["status"] == "clean", json.dumps(
        {key: comparison.get(key) for key in ("findings", "coverage", "run_record")}, indent=1)


def ci_shaped_checkout(tmp_path):
    """A clone as a CI checkout leaves it: an origin remote with no HEAD, at a detached HEAD."""
    upstream = tmp_path / "upstream"
    upstream.mkdir()
    git(upstream, "init")
    git(upstream, "-c", "user.name=f", "-c", "user.email=f@x", "commit", "--allow-empty", "-m", "base")
    checkout = tmp_path / "ci-checkout"
    subprocess.run(["git", "clone", "-q", str(upstream), str(checkout)], check=True,
                   stdin=subprocess.DEVNULL, capture_output=True)
    branch = git(checkout, "branch", "--show-current").stdout.decode().strip()
    git(checkout, "remote", "set-head", "origin", "-d")
    git(checkout, "checkout", "-q", "--detach")
    git(checkout, "branch", "-D", branch)
    return checkout


def test_a_use_consumer_that_changed_nothing_compares_clean_beside_a_ci_shaped_checkout(
        job, tmp_path, monkeypatch):
    # The launcher plugin runs from such a checkout in CI, and its refs are compared too.
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    args.stage, args.requires, args.classification = "use", "execute", "cold"
    checkout = ci_shaped_checkout(tmp_path)
    original = seat.launch_bound.Comparison.__init__

    def from_checkout(self, **kwargs):
        original(self, **{**kwargs, "launcher_plugin": checkout})

    monkeypatch.setattr(seat.launch_bound.Comparison, "__init__", from_checkout)
    assert seat.run_dispatch(args) == 0
    comparison = record(args)["launch_comparison"]
    assert comparison["status"] == "clean", json.dumps(
        {key: comparison.get(key) for key in ("findings", "coverage", "run_record")}, indent=1)
    refs = [entry for entry in comparison["coverage"] if entry["item"].startswith("refs:")]
    assert any(entry["status"] == "compared" and entry["default_branch"] is None for entry in refs)


@pytest.mark.parametrize("launched", [False, True])
def test_906_a_seat_whose_planning_failed_records_not_launched_unless_it_ran(
        job, tmp_path, monkeypatch, launched):
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    args.stage, args.requires, args.classification = "use", "execute", "cold"
    if not launched:
        args.claude_unavailable_reason = "fixture: claude unavailable"

    def unplannable(**_kwargs):
        raise OSError("planning failed")

    monkeypatch.setattr(seat.launch_bound, "Comparison", unplannable)
    seat.run_dispatch(args)
    comparison = record(args)["launch_comparison"]
    if launched:
        assert [finding["id"] for finding in comparison["findings"]] == ["unrecorded"]
    else:
        assert comparison["status"] == "not-launched" and comparison["findings"] == []


@pytest.mark.parametrize("refuse", [False, True])
def test_894_a_use_consumer_is_bounded_and_its_refusals_reach_its_run_record(
        job, tmp_path, monkeypatch, refuse):
    import github_allowance
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    args.stage, args.requires, args.classification = "use", "execute", "cold"
    args.work = "o/r#894"
    original = seat.run_process
    seen = {}

    def claude_runs_a_command(command, **kwargs):
        env = kwargs["env"]
        seen.update(env)
        if refuse:
            # As the runtime does: the shell prefix receives the wrapped command.
            ran = subprocess.run(
                [github_allowance.bash_executable(), env["CLAUDE_CODE_SHELL_PREFIX"],
                 github_allowance.harness_string("gh issue comment 1 -R o/r --body x")],
                capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
            assert ran.returncode == 126 and b"refused" in ran.stderr
        return original(command, **kwargs)

    monkeypatch.setattr(seat, "run_process", claude_runs_a_command)
    assert seat.run_dispatch(args) == 0
    logged = record(args)
    bound = logged["github_write_bound"]
    assert bound["allowance"]["kind"] == "none" and bound["allowance"]["repository"] == "o/r"
    assert bound["command_check"] == {"carrier": "shell-prefix", "status": "armed", "reason": None,
                                      "self_test": "passed"}
    assert bound["push_credential"] == "removed"
    assert seen["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false" and seen["TRADECRAFT_CHILD_SETTINGS"]
    assert "Write requests" in logged["github_write_notice"]
    assert logged["outcome"] == "success"
    refusals = logged["github_write_refusals"]
    if refuse:
        assert [entry["command"] for entry in refusals] == ["gh issue comment 1 -R o/r --body x"]
        assert refusals[0]["entry"] == "prefix" and refusals[0]["allowance"]["kind"] == "none"
    else:
        assert refusals == []


def _use_consumer(job, tmp_path, monkeypatch):
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    args.stage, args.requires, args.classification = "use", "execute", "cold"
    args.work = "o/r#894"
    return args


def test_a_use_consumer_that_never_started_reports_its_refusals_read(job, tmp_path, monkeypatch):
    from test_work import state
    args = _use_consumer(job, tmp_path, monkeypatch)

    def cannot_start(_command, **_kwargs):
        raise OSError("no such program")

    monkeypatch.setattr(seat, "run_process", cannot_start)
    with pytest.raises(seat.DispatchError, match="Cannot launch claude"):
        seat.run_dispatch(args)
    logged = record(args)
    assert [attempt["launched"] for attempt in logged["attempts"]] == [False]
    assert logged["github_write_bound"]["child_settings"]
    assert logged["github_write_refusals"] == [] and "github_write_refusals_unknown" not in logged
    # The entrance report reads this record as read, not as a launch whose log was never read.
    fixture = state(pr=True)
    fixture.record_root = tmp_path
    monkeypatch.setattr(work.lifecycle, "launch_bundles",
                        lambda *_a, **_k: [(0, "b", {"dispatch_id": "d", "stage": "use"}, logged)])
    monkeypatch.setattr(work.work_recovery, "scoped", lambda _state, found, **_k: found)
    assert work._github_write_report(fixture)["status"] == "read"


def test_a_use_consumer_dispatch_stating_another_allowance_is_an_unlaunched_attempt(
        job, tmp_path, monkeypatch):
    import github_allowance
    args = _use_consumer(job, tmp_path, monkeypatch)
    other = github_allowance.sentence(github_allowance.allowance_for(
        "build", repository="o/r", branch="b", pull_request=None))
    args.dispatch.write_bytes(args.dispatch.read_bytes() + b"\n\n" + other.encode("utf-8"))
    launched = []
    monkeypatch.setattr(seat, "run_process", lambda *a, **k: launched.append(a))
    with pytest.raises(seat.DispatchError, match="other than"):
        seat.run_dispatch(args)
    assert launched == []
    logged = record(args)
    attempt, = logged["attempts"]
    assert attempt["launched"] is False and attempt["outcome"] == "error"
    assert "other than" in attempt["reason"] and logged["outcome"] == "error"
    # The write bound's own record says why its check never ran; the permission boundary's
    # field keeps its own meaning.
    bound = logged["github_write_bound"]
    assert bound["command_check"]["status"] == "not-run" and "other than" in bound["command_check"]["reason"]
    assert bound["allowance"]["kind"] == "none" and bound["child_settings"] is None
    assert bound["push_credential"] == "not-applicable"
    assert attempt["permission_boundary_unavailable_reason"] == "attempt was not launched"


def test_a_use_consumer_leaves_its_bounds_self_test_room_before_the_cap(job, tmp_path, monkeypatch):
    import time
    import github_allowance
    args = _use_consumer(job, tmp_path, monkeypatch)
    # The bound is prepared after the request write, so the last cap check counts its self-test.
    steps = seat._steps_before_spawn(args, "claude", None)
    assert steps >= github_allowance.SELF_TEST_SECONDS
    # A cap that leaves room for the version read but not the self-test refuses before any bundle.
    lifecycle = seat.lifecycle
    short = lifecycle.PROBE_DEFAULT_SECONDS + lifecycle.SPAWN_MARGIN_SECONDS + 30
    args.invocation_started_monotonic = time.monotonic() - (lifecycle.PREFLIGHT_CAP_SECONDS - short)
    launched = []
    monkeypatch.setattr(seat, "run_process", lambda *a, **k: launched.append(a))
    with pytest.raises(seat.DispatchError, match="cap"):
        seat.run_dispatch(args)
    assert launched == [] and not seat.sidecar(args.output, ".request.json").exists()


def test_a_use_consumer_is_judged_on_the_bytes_it_launches(job, tmp_path, monkeypatch):
    import github_allowance
    args = _use_consumer(job, tmp_path, monkeypatch)
    plain = args.dispatch.read_bytes()
    other = github_allowance.sentence(github_allowance.allowance_for(
        "build", repository="o/r", branch="b", pull_request=None))
    args.dispatch.write_bytes(plain + b"\n\n" + other.encode("utf-8"))
    prepare = seat.github_allowance.prepare

    def rewritten_after_the_read(*a, **k):
        # The file no longer states another allowance; the launched bytes still do.
        args.dispatch.write_bytes(plain)
        return prepare(*a, **k)

    monkeypatch.setattr(seat.github_allowance, "prepare", rewritten_after_the_read)
    launched = []
    monkeypatch.setattr(seat, "run_process", lambda *a, **k: launched.append(a))
    with pytest.raises(seat.DispatchError, match="other than"):
        seat.run_dispatch(args)
    assert launched == []


@pytest.mark.parametrize("stage, requires", [("cold-read", "read"), ("cold-reader", "read"),
                                             ("use", "read")])
def test_894_a_seat_without_a_shell_carries_no_github_write_bound(job, tmp_path, monkeypatch, stage, requires):
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    # A session launched under a write bound carries both itself, so the suite run inside one clears them here.
    for name in ("ENABLE_CLAUDEAI_MCP_SERVERS", "TRADECRAFT_CHILD_SETTINGS"):
        monkeypatch.delenv(name, raising=False)
    args.stage, args.requires = stage, requires
    if stage in ("use", "cold-reader"):
        args.classification = "cold"
    seen = {}
    original = seat.run_process

    def capture(command, **kwargs):
        seen.update(kwargs["env"] or {})
        return original(command, **kwargs)

    monkeypatch.setattr(seat, "run_process", capture)
    assert seat.run_dispatch(args) == 0
    logged = record(args)
    assert "github_write_bound" not in logged and "github_write_refusals" not in logged
    assert "ENABLE_CLAUDEAI_MCP_SERVERS" not in seen and "TRADECRAFT_CHILD_SETTINGS" not in seen


def test_the_use_consumers_stdout_log_reaches_finish(job, tmp_path, monkeypatch):
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    args.stage, args.requires, args.classification = "use", "execute", "cold"
    seen = []
    original = seat.launch_bound.Comparison.finish

    def capture(self, seconds, **kwargs):
        seen.append((kwargs.get("record"), any(item["method"] == "git-refs" for item in self.plan)))
        return original(self, seconds, **kwargs)

    monkeypatch.setattr(seat.launch_bound.Comparison, "finish", capture)
    assert seat.run_dispatch(args) == 0
    assert seen == [(seat.sidecar(args.output, ".claude.stdout.log"), True)]
    assert record(args)["launch_comparison"]["run_record"]["status"] == "read"


# --- The comparison's allowance ----------------------------------------------

@pytest.mark.parametrize("step", ["crediting", "store", "stream"])
def test_984_a_use_consumers_slow_comparison_still_records_its_note(job, tmp_path, monkeypatch, step):
    from allowance_fixture import Slow, check_expired
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    args.stage, args.requires, args.classification = "use", "execute", "cold"
    args.timeout_seconds = 600  # The refs reads go through the process-tree worker.
    slow = Slow(monkeypatch, tmp_path, seconds=3.0, branch=step == "stream")
    getattr(slow, "slow_" + step)()
    assert seat.run_dispatch(args) == 0
    logged = record(args)
    assert logged["outcome"] == "success"
    assert logged["result"]["published_output"] == str(args.output) and args.output.read_bytes()
    check_expired(slow, logged, step)


SPLIT_PARTS = {"github_seconds", "removals_seconds", "markers_seconds", "launch_preparation_seconds",
               "vendor_seconds", "unattributed_seconds"}


def assert_978_split(split, until):
    """The parts and the unattributed remainder sum to the total within one second."""
    assert split["until"] == until and set(split["parts"]) == SPLIT_PARTS, split
    assert abs(sum(split["parts"].values()) - split["total_seconds"]) <= 1, split


def assert_978_attempt(attempt):
    assert set(attempt["pre_spawn_parts"]) == SPLIT_PARTS, attempt["pre_spawn_parts"]
    assert abs(sum(attempt["pre_spawn_parts"].values()) - attempt["pre_spawn_seconds"]) <= 1, attempt


def entrance_handoff(path, delay):
    """The entrance's work before its handoff, with `delay` spent in its GitHub part."""
    import preflight
    with preflight.scope():
        with preflight.part("github"):
            time.sleep(delay)
        return preflight.write_handoff(path)


def test_978_request_record_split(job, tmp_path, monkeypatch):
    # The request record's split ends at its first write and nowhere else.
    # Each delay is bounded by clock readings within the one run, so the preparation's
    # own run-to-run variance cannot decide the result.
    args, _ = job
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    args.stage, args.requires, args.classification = "use", "execute", "cold"
    D, slack = 2.0, 0.02  # slack: the split's rounding to hundredths.
    seen = {}
    original_controls = seat.claude_launch_controls
    original_before = seat.launch_bound.Comparison.take_before
    original_run = seat.run_process

    def controls(*a, **k):
        time.sleep(D)  # (ii): between launched_at's stamp and the write.
        seen["ii"] = time.monotonic()
        return original_controls(*a, **k)

    def before(self, seconds):
        seen["iii"] = time.monotonic()
        time.sleep(D)  # (iii): after the write, in the comparison.
        return original_before(self, seconds)

    def spawn(command, **kwargs):
        seen.setdefault("spawn", time.monotonic())
        return original_run(command, **kwargs)

    monkeypatch.setattr(seat, "claude_launch_controls", controls)
    monkeypatch.setattr(seat.launch_bound.Comparison, "take_before", before)
    monkeypatch.setattr(seat, "run_process", spawn)
    args.preflight_input = entrance_handoff(tmp_path / "handoff.json", D)  # (i)
    started = json.loads(args.preflight_input.read_bytes())["started_monotonic"]
    assert seat.run_dispatch(args) == 0
    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    attempts = record(args)["attempts"]
    attempt = [attempt for attempt in attempts if attempt["vendor"] == "claude"][0]
    split = request["preflight"]
    assert_978_split(split, "request-record")
    for spawned in attempts:
        assert_978_attempt(spawned)
    # (i) The entrance's delay arrives through --preflight-input, in its own part.
    assert split["parts"]["github_seconds"] >= D
    # (i) and (ii) fall before the write and show in its total.
    assert split["total_seconds"] >= max(2 * D, seen["ii"] - started - slack)
    assert split["parts"]["launch_preparation_seconds"] >= D
    # (iii) adds nothing to it: the split ended before the comparison began.
    assert started + split["total_seconds"] <= seen["iii"] + slack
    # (iii) shows in the attempt's interval, and (ii) does not.
    assert attempt["pre_spawn_seconds"] >= max(D, seen["spawn"] - seen["iii"] - slack)
    assert attempt["pre_spawn_seconds"] <= seen["spawn"] - seen["ii"] + slack
    assert attempt["pre_spawn_parts"]["launch_preparation_seconds"] >= D


def test_978_a_fallback_attempt_is_measured_from_the_end_of_the_attempt_before_it(job, monkeypatch):
    # The primary's recipient runs for D and is unavailable, so the fallback runs;
    # that run is not the launcher's work and stays out of the fallback's interval.
    import preflight
    args, _ = job
    D, probe, slack = 2.0, 0.3, 0.02  # slack: the interval's rounding to hundredths.
    configure(job, {"claude": {"message": "Not logged in", "sleep": D}})
    marks, spawns, returns = [], [], []
    original_mark = preflight.Scope.mark
    original_run = seat.run_process

    def mark(self):
        taken = original_mark(self)
        marks.append(taken[0])
        return taken

    def version(*_):
        time.sleep(probe)  # Each attempt's own preparation, before its spawn.
        return "fixture-cli 1.0"

    def spawn(command, **kwargs):
        spawns.append(time.monotonic())
        try:
            return original_run(command, **kwargs)
        finally:
            returns.append(time.monotonic())

    monkeypatch.setattr(preflight.Scope, "mark", mark)
    monkeypatch.setattr(seat.records, "runtime_version", version)
    monkeypatch.setattr(seat, "run_process", spawn)
    assert seat.run_dispatch(args, now=NOW) == 0
    primary, fallback = record(args)["attempts"]
    assert (primary["vendor"], fallback["vendor"]) == ("claude", "codex")
    assert primary["outcome"] == "unavailable" and returns[0] - spawns[0] >= D
    for attempt in (primary, fallback):
        assert_978_attempt(attempt)
        assert attempt["pre_spawn_parts"]["vendor_seconds"] >= probe
    # The first attempt is measured from the request record's write.
    assert len(marks) == 3 and marks[0] < spawns[0]
    assert abs(primary["pre_spawn_seconds"] - (spawns[0] - marks[0])) <= slack
    # The fallback is measured from the primary's return, so its run stays out.
    assert returns[0] - slack <= marks[1] < spawns[1]
    assert abs(fallback["pre_spawn_seconds"] - (spawns[1] - marks[1])) <= slack
    assert fallback["pre_spawn_seconds"] < D / 2


def test_978_launcher_refusal_split_before_the_request_record(job, tmp_path, capsys):
    # A seat that refuses before any request record prints the split from the call.
    args, _ = job
    import preflight
    handoff = tmp_path / "handoff.json"
    handoff.write_text(json.dumps({"schema_version": 1, "started_monotonic": time.monotonic() - 2.0,
                                   "parts": {"github": 2.0}, "read_route": {}}), encoding="utf-8")
    missing = tmp_path / "missing-root"
    assert seat.main([
        "--dispatch", str(args.dispatch), "--root", str(missing), "--vendor", "claude",
        "--own-vendor", "codex", "--output", str(tmp_path / "refused" / "verdict.md"),
        "--work", "issue-592", "--stage", "cold-read", "--classification", "ordinary",
        "--requires", "read", "--settings-source", "fixture", "--settings-scope", "fixture",
        "--hold-file", str(tmp_path / "holds"), "--timeout-seconds", "60",
        "--preflight-input", str(handoff),
    ]) == 1
    assert preflight.current() is None
    line = [line for line in capsys.readouterr().err.splitlines() if line.startswith("seat: refusal ")]
    assert len(line) == 1, line
    refusal = json.loads(line[0][len("seat: refusal "):])
    assert "Root is not a directory" in refusal["reason"]
    assert_978_split(refusal["preflight"], "handoff")
    assert refusal["preflight"]["total_seconds"] >= 2.0
    assert refusal["preflight"]["parts"]["github_seconds"] == 2.0
    assert not seat.sidecar(tmp_path / "refused" / "verdict.md", ".request.json").exists()


def test_1011_a_seat_inside_a_stretch_tree_records_the_builder_and_frames_its_return(job, monkeypatch, capfd):
    import launch_tree
    args, _ = job
    launch = {"dispatch_id": "a" * 32, "session_id": "s", "request": "r"}
    monkeypatch.setattr(launch_tree, "stretch_holding", lambda store: launch_tree.Holding("held", launch))
    for name in launch_tree.VARIABLES:
        monkeypatch.delenv(name, raising=False)
    args.return_frame = True
    assert seat.run_dispatch(args) == 0
    request = json.loads(seat.sidecar(args.output, ".request.json").read_bytes())
    assert request["launched_by"] == {"role": "builder", "dispatch_id": "a" * 32, "session_id": "s",
                                      "identity": "declared"}
    assert request["dispatch_origin"] == "caller"
    frame = seat.read_return_frame(capfd.readouterr().out.encode("utf-8"))
    assert frame["outcome"] == "success"
    assert frame["return"] == seat.sidecar(args.output, ".source.bin").read_bytes()
    assert frame["dispatch_sha256"] == hashlib.sha256(args.dispatch.read_bytes()).hexdigest()


def test_1011_a_return_holding_a_frame_of_its_own_round_trips(capfd):
    inner = b"abc"
    fake = (b"\n" + seat.FRAME_OPENING + json.dumps({"bytes": 3, "sha256": hashlib.sha256(inner).hexdigest(),
                                                     "outcome": "success"}).encode("ascii") + b"\n" + inner)
    value = b"Example:\ntradecraft-return-frame {}\n" + fake
    args = seat.argparse.Namespace(frame_return=value, frame_record={"outcome": "success"},
                           frame_dispatch_sha256="d" * 64, frame_dispatch_id="a" * 32)
    print("launcher output")
    seat._write_return_frame(args)
    frame = seat.read_return_frame(capfd.readouterr().out.encode("utf-8"))
    assert frame["return"] == value and frame["dispatch_id"] == "a" * 32
