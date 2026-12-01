from argparse import Namespace
import json
import re
import base64
import hashlib
import math
import subprocess
import os
from pathlib import Path
import sys
import tomllib
from contextlib import ExitStack
from datetime import datetime, timedelta

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))
import dispatch_implementer as implementer
# Captured before the job fixture replaces discovery with an instant stand-in.
REAL_DISCOVER = implementer.policy.discover
import vendor_cli

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_artifact_independent_root_without_matching_lifecycle_refuses_before_request": 22,
    "test_composition_boundary_belongs_to_exact_retained_effective_input": 16,
    "test_codex_launch_and_resume_supply_pytest_policy": 16,
    "test_codex_launch_and_resume_preserve_user_pytest_policy": 16,
    "test_codex_launch_keeps_inherited_pytest_options_when_config_is_unusable": 16,
    "test_codex_launch_reads_default_user_pytest_policy": 16,
    "test_claude_launch_and_resume_keep_pytest_environment": 33,
    "test_fresh_launch_is_recorded_and_resumable": 16,
    "test_elapsed_accounting_does_not_clip_a_measured_overrun": 11,
    "test_ceiling_reason_distinguishes_caller_allocation_and_elapsed": 28,
    "test_claude_ceiling_with_truncated_utf8_retains_interruption_and_identity": 32,
    "test_direct_fresh_launch_reads_machine_vendor_and_records_its_source": 33,
    "test_direct_explicit_vendor_wins_but_invalid_machine_file_refuses": 16,
    "test_reconnect_uses_stream_message_and_keeps_success_reason_empty": 16,
    "test_completed_turn_without_any_message_is_non_error_and_resumable": 16,
    "test_implementer_runs_the_shared_automatic_resolution_result": 16,
    "test_explicit_unavailable_reason_records_an_unavailable_attempt": 3,
    "test_malformed_preparation_is_recorded_unlaunched_without_fallback": 14,
    "test_slow_cold_cache_discovery_completes_and_launches": 17,
    "test_failed_native_resume_keeps_inherited_identity_source": 16,
    "test_resume_names_exact_session_and_keeps_usage_scope_unknown": 16,
    "test_resume_mismatch_is_error_and_never_publishes": 16,
    "test_fresh_runtime_returning_holder_identity_is_not_published": 16,
    "test_native_startup_without_identity_stops_before_turn_and_is_not_resumable": 16,
    "test_relocated_implementer_has_no_repo_only_dependency": 1,
    "test_launch_failure_is_a_complete_observed_attempt": 15,
    "test_invalid_request_leaves_no_zero_byte_bundle": 11,
    "test_stderr_session_header_is_retained_when_jsonl_has_no_thread_event": 16,
    "test_setting_sources_distinguish_defaults_from_explicit_values": 16,
    "test_explicit_model_and_effort_sources_are_recorded_separately": 16,
    "test_publication_failure_is_recorded_without_a_false_published_path": 16,
    "test_claude_author_uses_auto_user_settings_and_separate_context": 62,
    "test_claude_resume_keeps_identity_and_unknown_usage_scope": 33,
    "test_claude_bad_completion_never_publishes": 33,
    "test_claude_permission_denial_is_an_error_even_with_success_result": 33,
    "test_unavailable_claude_handover_attempt_keeps_predecessor_without_reservation": 3,
    "test_fresh_claude_handover_moves_reservation_to_completed_only_after_publication": 33,
    "test_resumed_claude_handover_updates_the_same_reservation": 33,
    "test_direct_ruling_launch_prints_before_process_and_retains_source": 62,
    "test_artifact_pointer_return_fails_with_retained_native_evidence": 62,
    "test_artifact_review_rejects_a_brief_without_a_non_location_body": 62,
    "test_artifact_review_custom_dispatch_stays_exact_and_explains_missing_brief": 62,
    "test_artifact_inline_return_passes_and_retains_exact_sources": 62,
    "test_artifact_empty_return_preserves_identity_and_reports_failed_bundle": 62,
    "test_artifact_brief_input_is_validated_before_launch": 22,
    "test_failed_artifact_without_native_identity_reports_unavailable": 62,
    "test_failed_artifact_handover_keeps_the_proved_native_identity": 62,
    "test_artifact_validation_preserves_stronger_failures": 41,
    "test_partial_direct_choice_does_not_bridge_explicit_default": 16,
    "test_malformed_claude_observation_does_not_stop_valid_return": 33,
    "test_unavailable_bridged_request_retains_provenance_without_observation": 3,
    "test_deadline_expiry_is_a_ceiling_not_a_spawn_error": 15,
    "test_real_missing_vendor_does_not_credit_an_implementer_launch": 16,
    "test_artifact_byte_bound_keeps_exact_return_and_generated_context": 62,
    "test_claude_account_skills_are_reported_as_excess_fresh_and_resumed": 33,
    "test_every_claude_route_loads_the_tree_through_the_same_command": 33,
    "test_codex_command_and_environment_carry_no_claude_instruction_route": 16,
    "test_git_directory_names_a_real_linked_worktree": 7,
    "test_agents_only_tree_launch_carries_its_shim_and_removes_it": 40,
    "test_unavailable_claude_in_an_unplaceable_tree_records_its_attempt_without_a_shim_refusal": 3,
    "test_launched_claude_records_the_transcript_instruction_files": 33,
    "test_resumed_claude_separates_this_invocations_attachment": 33,
    "test_887_R1_1_R2_1_R4_1_every_claude_route_is_protected_and_recorded": 33,
    "test_887_R4_1_codex_implementer_records_carry_neither_field": 16,
    "test_887_R3_2_R3_3_refused_turn_publishes_nothing_and_keeps_its_session": 33,
    "test_887_R3_2_refused_author_resumes_and_is_not_validated": 62,
    "test_906_ac1_ac13_refused_or_unproved_write_fails_the_turn_and_is_recorded": 33,
    "test_906_a_launch_that_failed_before_its_process_records_not_launched": 29,
    "test_906_recovery_evidence_is_recorded_before_the_comparison_takes_the_cleanup_window": 40,
    "test_a_codex_launch_is_unchanged_by_the_cloud_record": 32,
    "test_894_ac1_a_claude_builder_records_its_allowance_and_armed_check": 33,
    "test_894_ac17_a_codex_launch_records_that_no_command_check_ran": 16,
    "test_a_granted_turn_is_told_one_allowance_naming_its_grant": 16,
    "test_a_dispatch_stating_another_allowance_is_refused_before_launch": 14,
    "test_the_claude_stdout_log_reaches_finish": 62,
    "test_984_a_slow_comparison_step_still_writes_the_completed_record_with_the_return": 41,
    "test_984_after_a_ceiling_stop_a_slow_store_read_still_records_before_the_wait_ends": 32,
    "test_978_request_record_split": 33,
    "test_a_stretch_turn_that_recovered_from_a_denial_stands_and_lists_it": 39,
    "test_the_same_denial_still_fails_a_build": 38,
    "test_a_stretch_recipient_is_named_and_a_build_is_not": 77,
    "test_a_stretch_launch_that_cannot_run_refuses_before_any_bundle": 1,
    "test_a_stretch_launch_for_a_cloud_repository_refuses_before_any_bundle": 1,
    "test_1011_three_refused_calls_are_three_entries_in_stream_order": 39,
    "test_1011_an_unguarded_completed_call_still_fails_a_stretch": 39,
    "test_1011_a_stretch_launch_refuses_a_branch_its_root_has_not_checked_out": 2,
    "test_1011_a_registered_root_launches_a_stretch_only_for_its_own_work": 2,
    "test_1011_each_refusal_carries_the_time_its_source_logged_and_a_denial_alone_none": 2,
    "test_1011_a_call_two_sources_refused_takes_the_earlier_time_whichever_reported_first": 2,
    "test_1011_a_stretch_that_recovered_from_refusals_reaches_the_final_pass_with_them": 39,
    "test_1042_a_codex_stretch_runs_under_its_sandbox_reviewer_and_comparison": 30,
    "test_1042_a_codex_stretch_whose_lease_ended_is_stopped_by_its_launcher": 28,
}


ARTIFACT_BRIEF = """<!-- tradecraft:affirmed-brief:v1 -->
# Implementation brief - the author returns the design inline

**Shape:** the recipient returns the whole design to its holder in the final message.
The holder needs the text to post it whole and preserve its source through judgment.

> **In plain terms:** the author writes a design, then sends the design itself.
> A location in another account's temporary directory cannot carry that document.

**R1. Require the final-message carrier.** The dispatch names the recipient's return.
- *Why:* later readers consume the recorded text without fetching private files.
- *Holder:* posts the whole source and checks fidelity before posting.
- *Builder:* opens the design with the affirmed brief quoted verbatim.
- *Judging seat:* reads that source in the existing inline carrier.

**R2. Preserve the author on failure.** A pointer does not close the artifact stage.
- *Why:* a repeated entrance command must resume the same recorded author.
- *Holder:* finds the failed bundle, session and native usage in the diagnostic.
- *Builder:* a fresh turn never replaces the author merely because text is absent.
- *Judging seat:* never receives a pointer instead of the design.

**Not this:** exact quotation checking or automatic stage retries.
Review risk: ordinary
Review lane: connected
""".replace("the design inline", "the design inline" + chr(0x2014) + "whole")

MECHANICAL_BRIEF = """<!-- tradecraft:affirmed-brief:v1 -->
Review risk: ordinary
Review lane: mechanical
"""
TINY_BRIEF = """<!-- tradecraft:affirmed-brief:v1 -->
# Mechanical brief
Return all text!!
"""

ARTIFACT_BODY = "\n**Purpose:** implement the inline design return.\nBody and falsifiers.\n"


def artifact_text(kind="exact"):
    brief = ARTIFACT_BRIEF
    if kind in {"corrupted", "combined"}:
        brief = brief.replace(chr(0x2014), "".join(map(chr, (0xE2, 0x20AC, 0x201D))), 1)
    if kind in {"blockquote", "combined"}:
        brief = "\n".join("> " + line for line in brief.splitlines()) + "\n"
    text = brief + ARTIFACT_BODY
    if kind == "leading-whitespace":
        text = " \n\t\n  " + text
    if kind == "long-preamble":
        text = "Introductory prose.\n" * 80 + text
    return text.replace("\n", "\r\n") if kind in {"crlf", "combined"} else text


def native_artifact_result(vendor, text, session="0199a213-81c0-7800-8aa1-bbab2a035a53"):
    if vendor == "codex":
        return {"stdout": success_events(session), "message": text}
    return {"stdout": json.dumps({
        "type": "result", "subtype": "success", "is_error": False,
        "session_id": session, "result": text,
        "modelUsage": {"claude-opus-5-5": {"inputTokens": 120, "outputTokens": 12}},
    })}


def supply_artifact_brief(args):
    # These assertions exercise return/provenance behavior. Copy preparation on
    # a loaded Windows worker is not the deadline behavior tested separately.
    args.timeout_seconds = max(args.timeout_seconds, 180)
    args.artifact_brief = args.dispatch.with_name("brief.md")
    args.artifact_brief.write_bytes(ARTIFACT_BRIEF.encode("utf-8"))
    args.artifact_brief_source = "issue-comment:affirmed"
    # These are launcher validation tests, supplied with genuine entrance-owned
    # copy authority; unowned direct artifacts have their own refusal tests.
    import artifact_tree
    from test_work import git
    git(args.root, "init")
    (args.root / "fixture.txt").write_bytes(b"committed author fixture\n")
    git(args.root, "add", "fixture.txt")
    git(args.root, "-c", "user.name=fixture", "-c", "user.email=f@x", "commit", "-m", "fixture")
    copy, _invoked, _record = args.artifact_stack.enter_context(artifact_tree.checkout(
        args.root, args.output, work=args.work, instalment=None, holder_session_id=args.holder_session_id))
    args.root = Path(copy["root"])
    args.lifecycle_input = args.dispatch.with_name("lifecycle-input.json")
    args.lifecycle_input.write_bytes(json.dumps({"artifact_copy": copy}).encode())


FIXTURE_SESSION = "0199a213-81c0-7800-8aa1-bbab2a035a53"


def fixture_session(scenario):
    """The session a fixture's Claude stream answers as, else the default."""
    import re
    stdout = json.loads(scenario.read_bytes()).get("claude", {}).get("stdout", "")
    found = re.search(r'"session_id":\s*"([0-9a-f-]{36})"', stdout if isinstance(stdout, str) else "")
    return found[1] if found else FIXTURE_SESSION


@pytest.fixture
def job(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.delenv("CODEX_HOME", raising=False)
    root = tmp_path / "root with spaces"
    root.mkdir()
    dispatch = tmp_path / "dispatch.md"
    dispatch.write_bytes(b"Build the settled artifact and report the result.\n")
    scenario = tmp_path / "scenario.json"
    scenario.write_bytes(b"{}")
    output = tmp_path / "records" / "result.md"
    args = implementer.parser().parse_args([
        "--dispatch", str(dispatch), "--root", str(root),
        "--work", "issue-592", "--stage", "build",
        "--settings-source", "issuecomment-5655702442",
        "--settings-scope", "Codex turns after the artifact",
        "--output", str(output), "--timeout-seconds", "60",
    ])
    monkeypatch.setattr(
        implementer, "resolve_command",
        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "codex", str(scenario)],
    )
    monkeypatch.setattr(implementer.records, "runtime_version", lambda *_: "codex-cli test")
    # Preparation has its own native/config tests; these fixtures exercise the
    # one-turn launcher, publication and continuity rather than repeating setup.
    monkeypatch.setattr(implementer.policy, "discover", lambda vendor, *_a, **_k:
        json.loads(scenario.read_bytes()).get(vendor, {}).get("plugin_list", []))
    monkeypatch.setattr(implementer.native_codex, "read_config", lambda *_a, **_k: {})
    # A fresh Claude launch names its session (#906); fixtures answer as it.
    monkeypatch.setattr(implementer, "new_session_id", lambda: fixture_session(scenario))
    with ExitStack() as stack:
        args.artifact_stack = stack
        yield args, scenario


def configure(job, value):
    job[1].write_bytes(json.dumps({"codex": value}).encode("utf-8"))


@pytest.mark.parametrize("resume", [None, "0199a213-81c0-7800-8aa1-bbab2a035a53"])
@pytest.mark.parametrize("vendor", ["codex", "claude"])
def test_direct_artifact_without_owned_lifecycle_refuses_before_any_bundle(job, monkeypatch, resume, vendor):
    args, _ = job
    args.stage, args.vendor, args.resume = "artifact", vendor, resume
    args.artifact_brief = args.dispatch.with_name("brief.md")
    args.artifact_brief.write_bytes(ARTIFACT_BRIEF.encode())
    configure(job, native_artifact_result("codex", artifact_text()))
    with pytest.raises(implementer.ImplementerError, match="work.py run artifact"):
        implementer.run_implementer(args)
    assert not args.output.parent.exists()
    assert not (args.root / "seen-codex.json").exists()
    assert not (args.root / "seen-claude.json").exists()


def test_artifact_independent_root_without_matching_lifecycle_refuses_before_request(job, monkeypatch):
    args, _ = job
    args.stage = "artifact"
    supply_artifact_brief(args)
    import artifact_tree
    copy = json.loads(args.lifecycle_input.read_bytes())["artifact_copy"]
    record = artifact_tree._read(copy["lifecycle_record"])
    record["work"] = "another-work"
    artifact_tree._atomic(Path(copy["lifecycle_record"]), record)
    configure(job, native_artifact_result("codex", artifact_text()))
    monkeypatch.setattr(implementer.records, "reserve_bundle",
        lambda *_a: pytest.fail("invalid artifact authority reached bundle reservation"))
    with pytest.raises(implementer.ImplementerError, match="invalid artifact copy.*lifecycle conflicts"):
        implementer.run_implementer(args)
    assert not implementer.records.sidecar(args.output, ".request.json").exists()
    assert not (args.root / "seen-codex.json").exists()


@pytest.mark.parametrize("origin", ["entrance", "holder"])
def test_composition_boundary_belongs_to_exact_retained_effective_input(job, origin):
    import hashlib
    from datetime import datetime, timedelta
    args, _ = job
    args.context = args.dispatch.with_name("context.txt")
    args.context.write_bytes(b"Bounded launcher context.\n")
    frozen_before = datetime.now().astimezone()
    entrance_composed_at = (frozen_before - timedelta(seconds=1)).isoformat()
    sources = [{"kind": "affirmed-brief", "surface": "issue-comment", "source_id": "7",
                "timestamp": "2026-10-05T09:00:00Z", "body_sha256": "fixture"}]
    if origin == "entrance":
        args.lifecycle_input = args.dispatch.with_name("lifecycle.json")
        args.lifecycle_input.write_bytes(json.dumps({"prompt_composition": {
            "origin": origin, "composed_at": entrance_composed_at, "sources": sources,
            "dispatch_sha256": hashlib.sha256(args.dispatch.read_bytes()).hexdigest(),
        }}).encode())
    configure(job, {"stdout": success_events(), "message": "built\n"})
    assert implementer.run_implementer(args) == 0
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    composition = request["prompt_composition"]
    prompt = implementer.records.sidecar(args.output, ".dispatch.bin").read_bytes()
    context = implementer.records.sidecar(args.output, ".context.bin").read_bytes()
    assert prompt == args.dispatch.read_bytes() and context == args.context.read_bytes()
    assert composition["origin"] == origin
    assert composition["dispatch_sha256"] == hashlib.sha256(prompt).hexdigest()
    # A dispatch without the allowance sentence is told it by the launcher.
    notice = request["github_write_notice"].encode("utf-8")
    assert composition["effective_input_sha256"] == request["effective_input_sha256"] == hashlib.sha256(
        context + b"\n\n" + prompt + b"\n\n" + notice).hexdigest()
    composed = datetime.fromisoformat(composition["composed_at"])
    assert composed <= datetime.fromisoformat(request["launched_at"])
    if origin == "entrance":
        assert composition["sources"] == sources and composition["composed_at"] == entrance_composed_at
    else:
        assert composed >= frozen_before and "sources" not in composition


@pytest.mark.parametrize("problem", ["digest", "time", "naive", "future", "sources", "origin"])
def test_invalid_entrance_composition_refuses_before_bundle_or_launch(job, problem):
    import hashlib
    args, _ = job
    evidence = {"origin": "entrance", "composed_at": "2026-10-05T10:00:00Z", "sources": [],
                "dispatch_sha256": hashlib.sha256(args.dispatch.read_bytes()).hexdigest()}
    if problem == "digest":
        evidence["dispatch_sha256"] = "wrong"
    elif problem == "time":
        evidence["composed_at"] = "not a time"
    elif problem == "naive":
        evidence["composed_at"] = "2026-10-05T10:00:00"
    elif problem == "future":
        evidence["composed_at"] = "9999-01-01T00:00:00Z"
    elif problem == "sources":
        evidence.pop("sources")
    else:
        evidence["origin"] = "unproved"
    args.lifecycle_input = args.dispatch.with_name("lifecycle.json")
    args.lifecycle_input.write_bytes(json.dumps({"prompt_composition": evidence}).encode())
    with pytest.raises(implementer.ImplementerError, match="composition"):
        implementer.run_implementer(args)
    assert not args.output.parent.exists()
    assert not (args.root / "seen-codex.json").exists()


def record(args):
    return json.loads(implementer.records.sidecar(args.output, ".run.json").read_bytes())


def seen(args):
    return json.loads((args.root / "seen-codex.json").read_bytes())


@pytest.mark.parametrize("resume", [None, "0199a213-81c0-7800-8aa1-bbab2a035a53"])
def test_artifact_codex_permissions_select_only_copy_without_broad_temp_roots(job, resume):
    args, _ = job
    args.stage, args.resume = "artifact", resume
    args.model, args.effort = implementer.PROFILES["artifact_author"]["codex"]
    command = implementer.build_command(args, ["codex"], args.output)
    assert command[:2] == ["codex", "app-server"]
    assert "--add-dir" not in command
    assert "--stdio" in command
    assert 'sandbox_mode="workspace-write"' in command
    assert "sandbox_workspace_write.writable_roots=[]" in command
    assert "sandbox_workspace_write.exclude_slash_tmp=true" in command
    assert "sandbox_workspace_write.exclude_tmpdir_env_var=true" in command
    assert "resume" not in command
    args.stage = "build"
    builder = implementer.build_command(args, ["codex"], args.output)
    assert not any(value.startswith("sandbox_") for value in builder)


@pytest.mark.parametrize("limit", [5, 10])
def test_caller_limit_with_no_launch_window_starts_no_implementer(job, monkeypatch, limit):
    args, _ = job
    args.timeout_seconds = limit
    # The limit is the recipient's whole time; a launch is refused only once the entrance's cap is spent.
    args.invocation_started_monotonic = implementer.time.monotonic() - 901
    monkeypatch.setattr(implementer, "run_process", lambda *_a, **_k: pytest.fail("launched without a useful window"))
    with pytest.raises(TimeoutError, match="900-second cap"):
        implementer.run_implementer(args)
    assert not args.output.exists()
    assert not (args.root / "seen-codex.json").exists()


def native_success_events(message="built\n", session_id="0199a213-81c0-7800-8aa1-bbab2a035a53"):
    turn = "0199a214-81c0-7800-8aa1-bbab2a035a53"
    return b"".join(implementer.native_codex.encode(e) for e in (
        {"id": 1, "result": {}},
        {"id": 2, "result": {"thread": {"id": session_id}}},
        {"id": 3, "result": {"turn": {"id": turn}}},
        {"method": "item/completed", "params": {"threadId": session_id, "turnId": turn,
            "item": {"type": "agentMessage", "text": message}}},
        {"method": "turn/completed", "params": {"threadId": session_id,
            "turn": {"id": turn, "status": "completed"}}},
    ))


def success_events(session_id="0199a213-81c0-7800-8aa1-bbab2a035a53"):
    return "\n".join((
        json.dumps({"type": "thread.started", "thread_id": session_id}),
        json.dumps({"type": "turn.completed", "usage": {
            "input_tokens": 120, "cached_input_tokens": 80,
            "output_tokens": 12, "reasoning_output_tokens": 3,
        }}),
    ))


@pytest.mark.parametrize("resume", [False, True])
@pytest.mark.parametrize("inherited", [None, "", '-q -k "passing or policy" --basetemp="C:\\test roots\\run"'])
def test_codex_launch_and_resume_supply_pytest_policy(job, monkeypatch, resume, inherited):
    args, _ = job
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    if inherited is not None:
        monkeypatch.setenv("PYTEST_ADDOPTS", inherited)
    before = dict(os.environ)
    args.vendor = "codex"
    if resume:
        args.resume = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    configure(job, {"stdout": success_events(), "message": "built\n"})

    assert implementer.run_implementer(args) == 0

    flags = seen(args)["argv"]
    overrides = [flags[index + 1] for index, flag in enumerate(flags) if flag == "-c"]
    policy = [tomllib.loads(value)["shell_environment_policy"] for value in overrides
              if value.startswith("shell_environment_policy.")]
    expected = f"{inherited} -p no:cacheprovider" if inherited else "-p no:cacheprovider"
    assert policy == [{"set": {"PYTEST_ADDOPTS": expected}}]
    startup = next(r for r in seen(args)["requests"] if r["method"] in {"thread/start", "thread/resume"})
    assert startup["method"] == ("thread/resume" if resume else "thread/start")
    if resume:
        assert startup["params"]["threadId"] == args.resume
    # On Windows this empty Python environment entry is absent in the child.
    child_value = None if os.name == "nt" and inherited == "" else inherited
    assert seen(args)["pytest_addopts"] == child_value
    assert dict(os.environ) == before


@pytest.mark.parametrize("resume", [False, True])
@pytest.mark.parametrize(("config_text", "base", "extra"), [
    ('[shell_environment_policy.set]\nPYTEST_ADDOPTS = "-x --tb=short"\n',
     "-x --tb=short", {}),
    ('[shell_environment_policy]\ninherit = "core"\n', "", {}),
    ('[shell_environment_policy]\ninherit = "none"\n', "", {}),
    ('[shell_environment_policy]\nexclude = ["p?test_*"]\n', "", {}),
    ('[shell_environment_policy.filters]\n"PyTeSt_*" = "exclude"\n', "", {}),
    ('[shell_environment_policy]\ninclude_only = ["PATH", "HOME"]\n',
     '-q -k "passing or policy"', {"include_only": ["PATH", "HOME", "PYTEST_ADDOPTS"]}),
    ('[shell_environment_policy.filters]\n"PATH" = "include"\n',
     '-q -k "passing or policy"', {"filters": {"PYTEST_ADDOPTS": "include"}}),
    ('[shell_environment_policy]\ninclude_only = ["p?TEST_*"]\n',
     '-q -k "passing or policy"', {}),
    ('[shell_environment_policy.filters]\n"p?TEST_*" = "include"\n',
     '-q -k "passing or policy"', {}),
    ('[shell_environment_policy.filters]\n"PATH" = "exclude"\n',
     '-q -k "passing or policy"', {}),
    ('[shell_environment_policy]\ninclude_only = []\n',
     '-q -k "passing or policy"', {}),
    ('[shell_environment_policy]\ninherit = "none"\n'
     '[shell_environment_policy.set]\nPYTEST_ADDOPTS = "-x"\n', "-x", {}),
    ('[shell_environment_policy]\nexclude = ["PYTEST_*"]\n'
     '[shell_environment_policy.set]\nPYTEST_ADDOPTS = "-x"\n', "-x", {}),
    ('[shell_environment_policy.set]\nPYTEST_ADDOPTS = ""\n', "", {}),
    ('[shell_environment_policy.filters]\n"PATH" = "include"\n'
     '"pytest_addopts" = "exclude"\n', "", {"filters": {"PYTEST_ADDOPTS": "include"}}),
    ('[shell_environment_policy]\nexclude = ["[PYTEST]*"]\n',
     '-q -k "passing or policy"', {}),
    ('[profiles.other.shell_environment_policy.set]\nPYTEST_ADDOPTS = "-x"\n',
     '-q -k "passing or policy"', {}),
], ids=["set", "core", "none", "legacy-exclude", "filter-exclude", "legacy-allowlist",
        "filter-allowlist", "legacy-matches", "filter-matches", "no-includes",
        "empty-allowlist", "set-after-none", "set-after-exclude", "empty-set",
        "replace-case-insensitive-filter", "literal-brackets", "ignore-profiles"])
def test_codex_launch_and_resume_preserve_user_pytest_policy(
    job, monkeypatch, resume, config_text, base, extra
):
    args, _ = job
    codex_home = args.root.parent / "codex-home"
    codex_home.mkdir()
    (codex_home / "config.toml").write_bytes(config_text.encode("utf-8"))
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("PYTEST_ADDOPTS", '-q -k "passing or policy"')
    before = dict(os.environ)
    args.vendor = "codex"
    if resume:
        args.resume = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    configure(job, {"stdout": success_events(), "message": "built\n"})

    assert implementer.run_implementer(args) == 0

    flags = seen(args)["argv"]
    overrides = [flags[index + 1] for index, flag in enumerate(flags) if flag == "-c"]
    policy = tomllib.loads("\n".join(overrides))["shell_environment_policy"]
    expected = f"{base} -p no:cacheprovider" if base else "-p no:cacheprovider"
    assert policy == {"set": {"PYTEST_ADDOPTS": expected}, **extra}
    assert dict(os.environ) == before


@pytest.mark.parametrize("source", ["missing", "invalid-toml", "invalid-utf8", "unreadable"])
def test_codex_launch_keeps_inherited_pytest_options_when_config_is_unusable(
    job, monkeypatch, source
):
    args, _ = job
    codex_home = args.root.parent / "codex-home"
    codex_home.mkdir()
    config = codex_home / "config.toml"
    if source != "missing":
        config.write_bytes(b"[broken" if source == "invalid-toml" else
                           b"\xff" if source == "invalid-utf8" else
                           b'[shell_environment_policy]\ninherit = "none"\n')
    if source == "unreadable":
        read_bytes = Path.read_bytes

        def denied(path):
            if path == config:
                raise PermissionError("fixture denied the read")
            return read_bytes(path)

        monkeypatch.setattr(Path, "read_bytes", denied)
    monkeypatch.setenv("CODEX_HOME", str(codex_home))
    monkeypatch.setenv("PYTEST_ADDOPTS", "-x")
    args.vendor = "codex"
    configure(job, {"stdout": success_events(), "message": "built\n"})

    assert implementer.run_implementer(args) == 0

    assert 'shell_environment_policy.set.PYTEST_ADDOPTS="-x -p no:cacheprovider"' in seen(args)["argv"]


@pytest.mark.parametrize("codex_home", [None, ""])
def test_codex_launch_reads_default_user_pytest_policy(job, monkeypatch, codex_home):
    args, _ = job
    config = Path.home() / ".codex" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_bytes(b'[shell_environment_policy.set]\nPYTEST_ADDOPTS = "-x"\n')
    if codex_home is not None:
        monkeypatch.setenv("CODEX_HOME", codex_home)
    monkeypatch.setenv("PYTEST_ADDOPTS", "-q")
    args.vendor = "codex"
    configure(job, {"stdout": success_events(), "message": "built\n"})

    assert implementer.run_implementer(args) == 0

    assert 'shell_environment_policy.set.PYTEST_ADDOPTS="-x -p no:cacheprovider"' in seen(args)["argv"]


@pytest.mark.parametrize("resume", [False, True])
def test_claude_launch_and_resume_keep_pytest_environment(job, monkeypatch, resume):
    args, scenario = job
    inherited = '-q -k "passing or policy"'
    monkeypatch.setenv("PYTEST_ADDOPTS", inherited)
    # A parent that switches background work back on cannot reach the child (#887 R1-1).
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS", "0")
    monkeypatch.setenv("BASH_MAX_TIMEOUT_MS", "300000")
    before = dict(os.environ)
    args.vendor = "claude"
    session = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"
    if resume:
        args.resume = session
    monkeypatch.setattr(
        implementer, "resolve_command",
        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)],
    )
    scenario.write_bytes(json.dumps({"claude": native_artifact_result("claude", "built", session)}).encode())

    assert implementer.run_implementer(args) == 0

    observed = json.loads((args.root / "seen-claude.json").read_bytes())
    expected = [
        "-p", "--model", "claude-opus-5-5", "--effort", "high",
        "--output-format", "stream-json", "--verbose", "--permission-mode", "auto",
        "--setting-sources", "user", "--plugin-dir", str(LIB.parent),
        "--strict-mcp-config", "--no-chrome", "--add-dir", str(args.root.resolve()),
        "--disallowedTools=Monitor,ScheduleWakeup,CronCreate,Workflow",
        # Every Claude launch carries its own instruction file.
        "--add-dir", str(args.instruction_shim),
        "--settings", args.launch_settings_path,
    ]
    if resume:
        expected.extend(("--resume", session))
    else:
        # A fresh launch always names its session, for its scratchpad (#906).
        expected.extend(("--session-id", args.session_id))
    assert observed["argv"] == expected
    assert observed["pytest_addopts"] == inherited
    assert observed["additional_claude_md"] == "1"
    assert observed["background_switch"] == "1"
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert observed["command_ceiling"] == str(math.floor(request["recipient_allocation_seconds"] * 1000))
    assert dict(os.environ) == before


def test_fresh_launch_is_recorded_and_resumable(job):
    args, _ = job
    configure(job, {"stdout": success_events(), "message": "built\n"})
    assert implementer.run_implementer(args) == 0
    flags = seen(args)["argv"]
    assert flags[:2] == ["app-server", "--stdio"]
    assert "--ephemeral" not in flags
    assert "--sandbox" not in flags
    assert "--last" not in flags
    assert "resume" not in flags
    startup = next(r for r in seen(args)["requests"] if r["method"] == "thread/start")
    turn = next(r for r in seen(args)["requests"] if r["method"] == "turn/start")
    assert startup["params"]["model"] == "gpt-6.2-sol"
    assert startup["params"]["approvalsReviewer"] == "auto_review"
    assert turn["params"]["effort"] == "xhigh"
    logged = record(args)
    attempt = logged["attempts"][0]
    assert logged["outcome"] == "success"
    assert attempt["observed"]["session_id"] == "0199a213-81c0-7800-8aa1-bbab2a035a53"
    assert attempt["observed"]["normalized"] == {
        "scope": "invocation", "input_tokens": 120, "cached_input_tokens": 80,
        "output_tokens": 12, "reasoning_output_tokens": 3,
    }
    assert attempt["usage"]["tokens"] == {
        "input": 120, "cached_input": 80, "output": 12, "reasoning_output": 3,
    }
    assert attempt["usage"]["scope"] == "invocation"
    assert attempt["usage"]["dispatch"]["staffing_status"] == "qualified"
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert request["work"] == "issue-592"
    assert request["producer_version"] == implementer.records.producer_version()
    assert request["runtime_version"] == "codex-cli test"
    assert request["settings_source"] == "issuecomment-5655702442"
    assert args.output.read_bytes() == b"built\n"
    assert Path(logged["result"]["source_output"]).read_bytes() == b"built\n"


def test_elapsed_accounting_does_not_clip_a_measured_overrun(job, monkeypatch):
    args, _ = job
    clock = [100.0]
    monkeypatch.setattr(implementer.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(implementer.records, "git_revision", lambda *_: None)
    monkeypatch.setattr(implementer.lifecycle, "content_snapshot", lambda *a, **k: {"digest": "fixture"})
    def returned(command, **kwargs):
        clock[0] += kwargs["timeout"] + 0.1
        raw = native_success_events(message="built\n")
        return subprocess.CompletedProcess(command, 0, raw, b"")
    monkeypatch.setattr(implementer, "run_process", returned)
    assert implementer.run_implementer(args) == 0
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert record(args)["attempts"][0]["elapsed_seconds"] > request["recipient_allocation_seconds"]


@pytest.mark.parametrize("vendor", ["codex", "claude"])
def test_ceiling_reason_distinguishes_caller_allocation_and_elapsed(job, monkeypatch, vendor):
    args, _ = job
    args.vendor, args.timeout_seconds = vendor, 120
    args.lifecycle_input = args.dispatch.with_name("lifecycle.json")
    args.lifecycle_input.write_bytes(json.dumps({"recipient_allocation_seconds": 90.78}).encode())
    clock = [100.0]
    monkeypatch.setattr(implementer.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(implementer.records, "git_revision", lambda *_: None)
    snapshots = []
    def snapshot(*_a, **_k):
        if not snapshots:
            clock[0] += 20.2  # Preflight spends the cap, not the recipient's window.
        snapshots.append(True)
        return {"digest": "fixture"}
    monkeypatch.setattr(implementer.lifecycle, "content_snapshot", snapshot)
    def stopped(command, **kwargs):
        clock[0] += kwargs["timeout"]
        raise subprocess.TimeoutExpired(command, kwargs["timeout"], output=b"", stderr=b"")
    monkeypatch.setattr(implementer, "run_process", stopped)
    assert implementer.run_implementer(args) == 1
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    attempt = record(args)["attempts"][0]
    assert request["recipient_allocation_seconds"] == 90.78
    assert attempt["allocation_seconds"] == pytest.approx(90.78)
    assert attempt["elapsed_seconds"] == pytest.approx(90.78)
    assert attempt["reason"] == (
        f"{vendor} stopped at the recipient ceiling; caller limit 120s; "
        "recipient allocation 90.78s; measured elapsed 90.78s")


def test_claude_ceiling_with_truncated_utf8_retains_interruption_and_identity(job, monkeypatch):
    args, _ = job
    args.vendor = "claude"
    session = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    raw = json.dumps({"type": "system", "subtype": "init", "session_id": session}).encode() + b"\n\xe2"
    def stopped(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"], output=raw, stderr=b"")
    monkeypatch.setattr(implementer, "run_process", stopped)
    assert implementer.run_implementer(args) == 1
    saved = record(args)
    assert saved["outcome"] == "interrupted" and saved["interruption_cause"] == "ceiling"
    assert saved["session_identity"]["session_id"] == session
    assert "stopped at the recipient ceiling" in saved["attempts"][0]["reason"]
    assert Path(saved["attempts"][0]["stdout"]).read_bytes() == raw
    assert not args.output.exists()


def test_direct_fresh_launch_reads_machine_vendor_and_records_its_source(job, tmp_path, monkeypatch):
    args, scenario = job
    home = tmp_path / "home"
    setting = home / ".tradecraft" / "implementer-vendor"
    setting.parent.mkdir(parents=True)
    setting.write_bytes(b"claude\n")
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(
        implementer, "resolve_command",
        lambda vendor, _path: [sys.executable, str(LIB / "tests/seat_cli.py"), vendor, str(scenario)],
    )
    session = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"
    scenario.write_bytes(json.dumps({"claude": {"stdout": json.dumps({
        "type": "result", "subtype": "success", "is_error": False,
        "session_id": session, "result": "built on Claude",
    })}}).encode())

    assert implementer.run_implementer(args) == 0
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert request["requested"]["vendor"] == "claude"
    assert request["requested"]["sources"]["vendor"] == f"machine file {setting}: claude"
    assert request["requested"]["model"] == "claude-opus-5-5"
    assert record(args)["actual_vendor"] == "claude"
    assert args.output.read_bytes() == b"built on Claude"


def test_direct_explicit_vendor_wins_but_invalid_machine_file_refuses(job, tmp_path, monkeypatch):
    args, _scenario = job
    home = tmp_path / "home"
    setting = home / ".tradecraft" / "implementer-vendor"
    setting.parent.mkdir(parents=True)
    setting.write_bytes(b"claude\n")
    monkeypatch.setattr(Path, "home", lambda: home)
    args.vendor = "codex"
    configure(job, {"stdout": success_events(), "message": "built\n"})
    assert implementer.run_implementer(args) == 0
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert request["requested"]["vendor"] == "codex"
    assert request["requested"]["sources"]["vendor"] == "explicit --vendor codex"

    args.output = tmp_path / "records" / "invalid.md"
    setting.write_bytes(b"CLAUDE\n")
    with pytest.raises(implementer.ImplementerError, match="implementer vendor setting"):
        implementer.run_implementer(args)
    assert not list(args.output.parent.glob("invalid.md*"))


def test_direct_resume_requires_the_recorded_vendor_before_reserving_output(job):
    args, _ = job
    args.resume = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    with pytest.raises(implementer.ImplementerError, match="direct resume requires --vendor"):
        implementer.run_implementer(args)
    assert not args.output.parent.exists()


def test_reconnect_uses_stream_message_and_keeps_success_reason_empty(job):
    args, _ = job
    stdout = "\n".join((
        json.dumps({"type": "thread.started", "thread_id": "0199a213-81c0-7800-8aa1-bbab2a035a53"}),
        json.dumps({"type": "error", "message": "reconnecting"}),
        json.dumps({"type": "item.completed", "item": {
            "type": "agent_message", "text": "built from stream\n",
        }}),
        json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1}}),
    ))
    configure(job, {"stdout": stdout, "message": ""})
    assert implementer.run_implementer(args) == 0
    logged = record(args)
    attempt = logged["attempts"][0]
    assert logged["outcome"] == attempt["outcome"] == "success"
    assert attempt["reason"] == ""
    assert attempt["observed"]["recovered_error_count"] == 1
    assert args.output.read_bytes() == b"built from stream\n"


def test_completed_turn_without_any_message_is_non_error_and_resumable(job):
    args, _ = job
    configure(job, {"stdout": success_events(), "message": ""})
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    attempt = logged["attempts"][0]
    assert logged["outcome"] == attempt["outcome"] == "completed_no_output"
    assert attempt["reason"] == "turn completed without a final message"
    assert attempt["observed"]["session_id"]
    assert logged["result"]["source_output"] is None
    assert not args.output.exists()


def test_implementer_runs_the_shared_automatic_resolution_result(tmp_path, monkeypatch):
    root = tmp_path / "root"
    root.mkdir()
    dispatch = tmp_path / "dispatch.md"
    dispatch.write_bytes(b"Build the settled artifact and report the result.\n")
    scenario = tmp_path / "scenario.json"
    scenario.write_bytes(json.dumps({"codex": {"stdout": success_events(), "message": "built\n"}}).encode())
    output = tmp_path / "records" / "result.md"
    args = implementer.parser().parse_args([
        "--dispatch", str(dispatch), "--root", str(root), "--work", "issue-609", "--stage", "build",
        "--settings-source", "brief", "--settings-scope", "shared resolver", "--output", str(output),
    ])
    automatic_result = [sys.executable, str(LIB / "tests/seat_cli.py"), "codex", str(scenario)]
    monkeypatch.setattr(implementer, "resolve_command", lambda *_: automatic_result)
    monkeypatch.setattr(
        vendor_cli,
        "resolve_codex",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("do not bypass shared resolution")),
    )
    monkeypatch.setattr(implementer.records, "runtime_version", lambda *_: "codex-cli test")
    # Preparation has its own native/config tests; these fixtures exercise the
    # one-turn launcher, publication and continuity rather than repeating setup.
    monkeypatch.setattr(implementer.policy, "discover", lambda vendor, *_a, **_k:
        json.loads(scenario.read_bytes()).get(vendor, {}).get("plugin_list", []))
    monkeypatch.setattr(implementer.native_codex, "read_config", lambda *_a, **_k: {})
    assert implementer.run_implementer(args) == 0
    assert seen(args)["argv"][:2] == ["app-server", "--stdio"]
    assert output.read_bytes() == b"built\n"


def test_explicit_unavailable_reason_records_an_unavailable_attempt(job, monkeypatch):
    args, _ = job
    args.codex_unavailable_reason = "Codex CLI was not found by the entrance"
    monkeypatch.setattr(
        implementer, "resolve_command",
        lambda *_args, **_kwargs: pytest.fail("an unavailable runtime must not be rediscovered"),
    )

    assert implementer.run_implementer(args) == 1

    request = json.loads(
        implementer.records.sidecar(args.output, ".request.json").read_bytes()
    )
    logged = record(args)
    assert request["requested"]["command"] is None
    assert request["runtime_version"] is None
    assert request["runtime_version_unavailable_reason"] == args.codex_unavailable_reason
    assert logged["outcome"] == "unavailable"
    assert logged["attempts"][0]["outcome"] == "unavailable"
    assert logged["attempts"][0]["reason"] == args.codex_unavailable_reason
    assert logged["attempts"][0]["launched"] is False
    assert not args.output.exists()


@pytest.mark.parametrize("vendor", ["codex", "claude"])
def test_malformed_preparation_is_recorded_unlaunched_without_fallback(job, monkeypatch, vendor):
    args, _ = job
    args.vendor = vendor
    def malformed(*_a, **_k):
        raise TypeError("unsupported native discovery shape")
    monkeypatch.setattr(implementer.policy, vendor + "_prepare", malformed)
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    attempt = logged["attempts"][0]
    assert logged["outcome"] == "error" and not attempt["launched"]
    assert "unsupported native discovery shape" in attempt["reason"]
    assert all(value["status"] == "unknown" for value in attempt["environment"]["categories"].values())
    assert not args.output.exists()


def test_slow_cold_cache_discovery_completes_and_launches(job, monkeypatch):
    # Reading 6: a cold Codex plugin cache took 24 s, beyond the 20 s git/version
    # probe default. Real discovery runs a child slower than 20 s; it must finish
    # inside the discovery allowance and the turn must still launch.
    args, _ = job
    args.timeout_seconds = 90
    monkeypatch.setattr(implementer.policy, "discover", REAL_DISCOVER)
    configure(job, {"stdout": success_events(), "message": "built", "discovery_sleep": 21})
    assert implementer.run_implementer(args) == 0
    logged = record(args)
    assert logged["outcome"] == "success" and logged["attempts"][0]["launched"]
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert request["environment_request"]["status"] == "prepared"


def test_discovery_and_config_reads_use_their_allowance_capped_by_the_window():
    class Recorder:
        def __init__(self, remaining):
            self.remaining_value, self.defaults = remaining, []
        def probe(self, default=20, *, cleanup=False):
            self.defaults.append(default)
            return min(default, self.remaining_value)
        cleanup_end = None
    captured = []
    def fake_run(command, **kwargs):
        captured.append(kwargs["timeout"])
        raise subprocess.TimeoutExpired(command, kwargs["timeout"])
    original = (implementer.policy.run_read, implementer.native_codex.run_process)
    implementer.policy.run_read = implementer.native_codex.run_process = fake_run
    try:
        for remaining in (500, 30):
            deadline = Recorder(remaining)
            with pytest.raises(subprocess.TimeoutExpired):
                REAL_DISCOVER("codex", ["codex"], Path.cwd(), deadline)
            with pytest.raises(subprocess.TimeoutExpired):
                implementer.native_codex.read_config(["codex"], Path.cwd(), deadline)
            assert deadline.defaults == [implementer.policy.DISCOVERY_PROBE_SECONDS] * 2
        assert captured == [120, 120, 30, 30]
    finally:
        implementer.policy.run_read, implementer.native_codex.run_process = original
    # Git and version probes keep the unchanged 20 s default.
    assert implementer.lifecycle.Deadline(3600).probe() == 20


def test_failed_native_resume_keeps_inherited_identity_source(job):
    # An id this invocation's runtime never returned must not carry the native
    # startup label; it keeps its retained predecessor provenance.
    args, _ = job
    session = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    args.resume, args.vendor = session, "codex"
    args.lifecycle_input = args.dispatch.with_name("lifecycle.json")
    args.lifecycle_input.write_bytes(json.dumps({"retained_session_id": session,
        "retained_session_source": "predecessor.run.json"}).encode())
    configure(job, {"stdout": success_events(session), "message": "unused",
                    "fail_method": "thread/resume"})
    assert implementer.run_implementer(args) == 1
    attempt = record(args)["attempts"][0]
    assert attempt["outcome"] == "error" and "thread/resume" in attempt["reason"]
    assert attempt["observed"]["session_id"] == session
    assert attempt["observed"]["session_id_source"] == "proved predecessor"
    assert record(args)["session_identity"]["reported_session_id"] is None
    assert not args.output.exists()


def test_resume_names_exact_session_and_keeps_usage_scope_unknown(job):
    args, _ = job
    session = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    args.resume = session
    args.vendor = "codex"
    args.model = "gpt-6-astra"
    configure(job, {"stdout": success_events(session), "message": "fixed\n"})
    assert implementer.run_implementer(args) == 0
    flags = seen(args)["argv"]
    startup = next(r for r in seen(args)["requests"] if r["method"] == "thread/resume")
    assert startup["params"]["threadId"] == session
    assert startup["params"]["model"] == "gpt-6-astra"
    observed = record(args)["attempts"][0]["observed"]
    assert observed["raw"]
    assert observed["normalized"] is None
    assert "scope is not established" in observed["normalized_unavailable_reason"]


def test_resume_mismatch_is_error_and_never_publishes(job):
    args, _ = job
    args.resume = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    args.vendor = "codex"
    configure(job, {
        "stdout": success_events("0299a213-81c0-7800-8aa1-bbab2a035a53"),
        "message": "wrong thread\n",
    })
    assert implementer.run_implementer(args) == 1
    assert record(args)["outcome"] == "error"
    assert not args.output.exists()


def test_holder_session_cannot_be_resumed_as_builder(job):
    args, _ = job
    args.resume = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    args.vendor = "codex"
    args.holder_session_id = args.resume
    with pytest.raises(implementer.ImplementerError, match="cannot also identify"):
        implementer.run_implementer(args)
    assert not args.output.parent.exists()


def test_fresh_runtime_returning_holder_identity_is_not_published(job):
    args, _ = job
    args.holder_session_id = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    configure(job, {"stdout": success_events(args.holder_session_id), "message": "wrong identity\n"})
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    assert logged["outcome"] == "error"
    assert logged["attempts"][0]["observed"]["session_id"] is None
    assert not args.output.exists()


def test_native_startup_without_identity_stops_before_turn_and_is_not_resumable(job):
    args, _ = job
    stdout = json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1}})
    configure(job, {"stdout": stdout, "message": "useful result\n", "missing_identity": True})
    assert implementer.run_implementer(args) == 1
    assert record(args)["outcome"] == "error"
    assert "startup lacks session identity" in record(args)["attempts"][0]["reason"]
    assert not args.output.exists()


def test_output_inside_recipient_root_is_rejected_before_launch(job):
    args, _ = job
    args.output = args.root / "record.md"
    with pytest.raises(implementer.records.RecordError, match="outside the recipient root"):
        implementer.run_implementer(args)
    assert not (args.root / "seen-codex.json").exists()


def test_relocated_implementer_has_no_repo_only_dependency(tmp_path):
    import shutil
    import subprocess
    copied = tmp_path / "installed" / "lib"
    shutil.copytree(LIB, copied, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    result = subprocess.run(
        [sys.executable, str(copied / "dispatch_implementer.py"), "--help"],
        cwd=tmp_path, stdin=subprocess.DEVNULL, capture_output=True,
    )
    assert result.returncode == 0
    assert b"--settings-source" in result.stdout


def test_launch_failure_is_a_complete_observed_attempt(job, monkeypatch, capsys):
    args, _ = job
    monkeypatch.setattr(
        implementer, "run_process", lambda *_a, **_k: (_ for _ in ()).throw(OSError("launch broke"))
    )
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    attempt = logged["attempts"][0]
    assert logged["outcome"] == "error"
    assert logged["error"] == "cannot launch codex: launch broke"
    assert attempt["launched"] is False
    assert attempt["reason"] == logged["error"]
    assert attempt["observed"]["normalized"] is None
    assert attempt["elapsed_seconds"] is None
    assert logged["result"]["published_output"] is None
    output = capsys.readouterr().out
    assert logged["dispatch_id"] in output
    assert str(args.output) in output


def test_invalid_request_leaves_no_zero_byte_bundle(job):
    args, _ = job
    args.work = ""
    with pytest.raises(implementer.records.RecordError, match="work must be nonempty"):
        implementer.run_implementer(args)
    assert not list(args.output.parent.glob("result.md*"))


def test_stderr_session_header_is_retained_when_jsonl_has_no_thread_event(job):
    args, _ = job
    session = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    configure(job, {
        "stdout": json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1}}),
        "stderr": f"session id: {session}\n",
        "message": "built\n",
    })
    assert implementer.run_implementer(args) == 0
    observed = record(args)["attempts"][0]["observed"]
    assert observed["session_id"] == session
    assert observed["session_id_source"] == "Codex native startup response.thread.id"


def test_setting_sources_distinguish_defaults_from_explicit_values(job):
    args, _ = job
    args.effort = "high"
    configure(job, {"stdout": success_events(), "message": "built\n"})
    assert implementer.run_implementer(args) == 0
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    sources = request["requested"]["sources"]
    assert sources["model"] == "dispatch_implementer default"
    assert sources["effort"] == "issuecomment-5655702442"
    assert sources["continuity"] == "launcher route (fresh)"


def test_explicit_model_and_effort_sources_are_recorded_separately(job):
    args, _ = job
    args.model = "gpt-owner"
    args.effort = "high"
    args.model_source = "issue-comment:model"
    args.effort_source = "issue-comment:effort"
    configure(job, {"stdout": success_events(), "message": "built\n"})
    assert implementer.run_implementer(args) == 0
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert request["requested"]["sources"]["model"] == "issue-comment:model"
    assert request["requested"]["sources"]["effort"] == "issue-comment:effort"


@pytest.mark.parametrize("field", ["model", "effort"])
def test_explicit_empty_setting_is_rejected_without_a_bundle(job, field):
    args, _ = job
    setattr(args, field, "")
    with pytest.raises(implementer.ImplementerError, match=f"--{field} must be nonempty"):
        implementer.run_implementer(args)
    assert not list(args.output.parent.glob("result.md*"))


def test_publication_failure_is_recorded_without_a_false_published_path(job, monkeypatch):
    args, _ = job
    configure(job, {"stdout": success_events(), "message": "built\n"})
    monkeypatch.setattr(
        implementer.records, "publish_output",
        lambda *_args: (_ for _ in ()).throw(OSError("hard link failed")),
    )
    with pytest.raises(OSError, match="hard link failed"):
        implementer.run_implementer(args)
    logged = record(args)
    assert logged["outcome"] == "error"
    assert logged["attempts"][0]["outcome"] == "success"
    assert logged["result"]["published_output"] is None
    assert "hard link failed" in logged["result"]["published_output_unavailable_reason"]
    assert not args.output.exists()


def test_claude_author_uses_auto_user_settings_and_separate_context(job, monkeypatch):
    args, scenario = job
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    args.vendor = "claude"
    args.stage = "artifact"
    supply_artifact_brief(args)
    args.vendor_source = "machine file: claude"
    context = args.dispatch.with_name("context.md")
    context.write_bytes(b"Read the root instructions before authoring.\n")
    args.context = context
    session = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"
    scenario.write_bytes(json.dumps({"claude": {
        "stdout": json.dumps({
            "type": "result", "subtype": "success", "is_error": False,
            "session_id": session, "result": artifact_text(),
            "modelUsage": {"claude-opus-5-5": {"inputTokens": 5}},
            "permission_denials": [], "total_cost_usd": 0.12,
        }),
    }}).encode())
    assert implementer.run_implementer(args) == 0
    observed = json.loads((args.root / "seen-claude.json").read_bytes())
    flags = observed["argv"]
    assert flags[:2] == ["-p", "--model"]
    assert flags[flags.index("--model") + 1] == "claude-opus-5-5"
    assert flags[flags.index("--effort") + 1] == "high"
    assert flags[flags.index("--permission-mode") + 1] == "auto"
    assert flags[flags.index("--setting-sources") + 1] == "user"
    # The author's own copy, never the holder checkout it was copied from, then
    # the launch's own instruction file, which existed at launch.
    add_dirs = [flags[i + 1] for i, flag in enumerate(flags) if flag == "--add-dir"]
    assert add_dirs == [str(args.root), str(args.instruction_shim)]
    assert (observed["add_dirs"][add_dirs[1]] or "").startswith(implementer.LAUNCH_HELPER_RULE)
    assert json.loads((args.root / "seen-claude.json").read_bytes())["additional_claude_md"] == "1"
    assert "--no-session-persistence" not in flags
    assert "--safe-mode" not in flags
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert request["requested"]["vendor"] == "claude"
    assert request["requested"]["sources"]["vendor"] == "machine file: claude"
    assert request["implementer_role"] == "artifact_author"
    assert implementer.records.sidecar(args.output, ".dispatch.bin").read_bytes() == args.dispatch.read_bytes()
    assert implementer.records.sidecar(args.output, ".context.bin").read_bytes() == (
        context.read_bytes() + b"\n\n" + implementer.ARTIFACT_RETURN_INSTRUCTION.encode("utf-8")
    )
    assert record(args)["attempts"][0]["observed"]["session_id"] == session


def test_claude_resume_keeps_identity_and_unknown_usage_scope(job, monkeypatch):
    args, scenario = job
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    args.vendor = "claude"
    args.resume = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"
    scenario.write_bytes(json.dumps({"claude": {
        "stdout": json.dumps({
            "type": "result", "subtype": "success", "is_error": False,
            "session_id": args.resume, "result": "fixed",
            "modelUsage": {"claude-opus-5-5": {"inputTokens": 7}},
        }),
    }}).encode())
    assert implementer.run_implementer(args) == 0
    flags = json.loads((args.root / "seen-claude.json").read_bytes())["argv"]
    assert flags[-2:] == ["--resume", args.resume]
    observed = record(args)["attempts"][0]["observed"]
    assert observed["normalized"] is None
    assert "scope is not established" in observed["normalized_unavailable_reason"]


@pytest.mark.parametrize("payload", [
    "not json",
    json.dumps({"type": "result", "is_error": True, "subtype": "error_during_execution",
                "result": "permission denied"}),
    json.dumps({"type": "result", "is_error": False, "subtype": "success",
                "session_id": "f0cb89b1-e040-4e6e-919b-4b4e58c717d2", "result": None}),
])
def test_claude_bad_completion_never_publishes(job, payload, monkeypatch):
    args, scenario = job
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    args.vendor = "claude"
    scenario.write_bytes(json.dumps({"claude": {"stdout": payload}}).encode())
    assert implementer.run_implementer(args) == 1
    assert record(args)["outcome"] == "error"
    assert not args.output.exists()


def test_claude_permission_denial_is_an_error_even_with_success_result(job, monkeypatch):
    args, scenario = job
    args.vendor = "claude"
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    scenario.write_bytes(json.dumps({"claude": {"stdout": json.dumps({
        "type": "result", "subtype": "success", "is_error": False,
        "session_id": "f0cb89b1-e040-4e6e-919b-4b4e58c717d2",
        "result": "I could not edit that file.",
        "permission_denials": [{"tool_name": "Write", "reason": "denied"}],
    })}}).encode())

    assert implementer.run_implementer(args) == 1
    logged = record(args)
    assert logged["outcome"] == "error"
    assert logged["attempts"][0]["permission_denials"] == [
        {"tool_name": "Write", "reason": "denied"},
    ]
    assert "permission denial" in logged["attempts"][0]["reason"]
    assert not args.output.exists()


def test_unavailable_claude_handover_attempt_keeps_predecessor_without_reservation(
        job, monkeypatch, capsys):
    args, _ = job
    args.vendor = "claude"
    args.claude_unavailable_reason = "Claude CLI not installed"
    args.handover_from = "predecessor-bundle"
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: pytest.fail("unavailable runtime must not be resolved"))

    assert implementer.run_implementer(args) == 1
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    logged = record(args)
    assert request["handover"] == logged["handover"] == {
        "from_bundle": "predecessor-bundle", "to_vendor": "claude",
        "replacement_session": None, "phase": "unavailable",
    }
    assert logged["outcome"] == "unavailable"
    assert not args.output.exists()
    assert "claude (source explicit --vendor claude) unavailable" in capsys.readouterr().err


def test_fresh_claude_handover_moves_reservation_to_completed_only_after_publication(
        job, monkeypatch):
    args, scenario = job
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    args.vendor = "claude"
    args.session_id = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"
    args.handover_state = args.dispatch.with_name("handover.json")
    args.handover_from = "predecessor-bundle"
    args.handover_state.write_bytes(json.dumps({
        "replacement_session": args.session_id, "phase": "reserved",
    }).encode())
    scenario.write_bytes(json.dumps({"claude": {"stdout": json.dumps({
        "type": "result", "subtype": "success", "is_error": False,
        "session_id": args.session_id, "result": "continued",
    })}}).encode())
    assert implementer.run_implementer(args) == 0
    assert json.loads(args.handover_state.read_bytes())["phase"] == "completed"
    assert record(args)["handover"]["from_bundle"] == "predecessor-bundle"
    assert args.output.read_bytes() == b"continued"


@pytest.mark.parametrize(("result_text", "expected_phase", "expected_code"), [
    ("continued", "completed", 0),
    (None, "unresolved", 1),
])
def test_resumed_claude_handover_updates_the_same_reservation(
        job, monkeypatch, result_text, expected_phase, expected_code):
    args, scenario = job
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    args.vendor = "claude"
    args.resume = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"
    args.handover_state = args.dispatch.with_name("handover.json")
    args.handover_from = "predecessor-bundle"
    args.handover_state.write_bytes(json.dumps({
        "replacement_session": args.resume, "phase": "unresolved",
    }).encode())
    scenario.write_bytes(json.dumps({"claude": {"stdout": json.dumps({
        "type": "result", "subtype": "success", "is_error": False,
        "session_id": args.resume, "result": result_text,
    })}}).encode())

    assert implementer.run_implementer(args) == expected_code
    assert json.loads(args.handover_state.read_bytes())["phase"] == expected_phase
    assert record(args)["handover"]["phase"] == "resume"


@pytest.mark.parametrize("stage", ["artifact", "build"])
@pytest.mark.parametrize("vendor", ["codex", "claude"])
def test_direct_ruling_launch_prints_before_process_and_retains_source(job, monkeypatch, capsys, stage, vendor):
    args, _ = job
    args.stage, args.vendor = stage, vendor
    if stage == "artifact":
        supply_artifact_brief(args)
    role = "artifact_author" if stage == "artifact" else "implementer"
    model, effort = implementer.PROFILES[role][vendor]
    path = Path.home() / ".tradecraft" / "model-rulings.json"
    path.parent.mkdir(parents=True)
    entry = {"id": "direct-ruling", "role": role, "vendor": vendor,
             "replaces": {"model": model, "effort": effort},
             "model": "direct-ruled", "effort": "direct-effort", "source": "ruling-record"}
    path.write_bytes(json.dumps({"schema_version": 1, "entries": [entry]}).encode())
    configure(job, {"stdout": success_events(), "message": "built\n"})
    original = implementer.run_process
    def launch(command, **kwargs):
        output = capsys.readouterr().out
        plan = json.loads(next(line.split("launch_settings ", 1)[1] for line in output.splitlines()
                               if line.startswith("implementer: launch_settings ")))
        primary = plan["primary"]
        assert primary["model"] == "direct-ruled"
        if vendor == "claude":
            assert command[command.index("--model") + 1] == "direct-ruled"
        else:
            assert args.model == "direct-ruled"
        assert primary["effort"] == "direct-effort"
        assert json.loads(primary["sources"]["model"].removeprefix("model ruling ")) == {
            "path": str(path.resolve()), **entry}
        result = original(command, **kwargs)
        if vendor == "codex":
            requests = seen(args)["requests"]
            assert next(r for r in requests if r["method"] in {"thread/start", "thread/resume"})["params"]["model"] == "direct-ruled"
            assert next(r for r in requests if r["method"] == "turn/start")["params"]["effort"] == "direct-effort"
        return result
    monkeypatch.setattr(implementer, "run_process", launch)
    # Fixture runtime returns Codex-shaped output for either command; the request is the boundary tested.
    implementer.run_implementer(args)
    path.unlink()
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert request["requested"]["model"] == "direct-ruled"
    assert "direct-ruling" in request["requested"]["sources"]["model"]
    assert "ruling-record" in request["requested"]["sources"]["effort"]


@pytest.mark.parametrize("vendor", ["codex", "claude"])
@pytest.mark.parametrize("text", [
    r"C:\Users\author\Temp\artifact.md", "/tmp/author/artifact.md",
    "The artifact is in /tmp/author/artifact.md; retrieve it there.",
    "[Artifact](C:/Users/author/Temp/artifact.md)",
    "I wrote the Implementation brief - the author returns the design inline. "
    "<!-- tradecraft:affirmed-brief:v1 --> " + "Fetch the document from /tmp/artifact.md. " * 50,
    "<!-- tradecraft:affirmed-brief:v1 -->",
    "# Implementation brief - the author returns the design inline",
], ids=["windows-path", "unix-path", "pointer", "file-link", "long-pointer",
        "marker-only", "title-only"])
def test_artifact_pointer_return_fails_with_retained_native_evidence(job, monkeypatch, capsys, vendor, text):
    args, scenario = job
    args.stage, args.vendor = "artifact", vendor
    supply_artifact_brief(args)
    monkeypatch.setattr(implementer, "resolve_command", lambda *_: [
        sys.executable, str(LIB / "tests/seat_cli.py"), vendor, str(scenario)])
    scenario.write_bytes(json.dumps({vendor: native_artifact_result(vendor, text)}).encode())
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    attempt = logged["attempts"][0]
    assert logged["outcome"] == "invalid_artifact_return"
    assert attempt["outcome"] == "success"
    assert attempt["observed"]["session_id"] == "0199a213-81c0-7800-8aa1-bbab2a035a53"
    tokens = attempt["usage"]["tokens"]
    assert (tokens if vendor == "codex" else tokens["models"]["claude-opus-5-5"])["input"] == 120
    assert len(logged["attempts"]) == 1
    assert logged["result"]["return_validation"]["status"] == "fail"
    assert Path(logged["result"]["source_output"]).read_bytes() == text.encode("utf-8")
    assert args.output.read_bytes() == text.encode("utf-8")
    diagnostic = capsys.readouterr()
    assert "session 0199" not in diagnostic.out
    assert str(implementer.records.sidecar(args.output, ".run.json")) in diagnostic.err
    assert attempt["observed"]["session_id"] in diagnostic.err
    assert "repeat run artifact" in diagnostic.err


@pytest.mark.parametrize("brief", [TINY_BRIEF, MECHANICAL_BRIEF, ARTIFACT_BRIEF], ids=["75-character", "mechanical", "sub-2000"])
@pytest.mark.parametrize("prefix", [
    "I'm the artifact author. Below is the complete design for the holder.\n",
    "<!-- tradecraft:artifact:v1 status=draft -->\n",
    "# Artifact design\n", " \n\t\n",
], ids=["preamble", "artifact-marker", "heading", "whitespace"])
@pytest.mark.parametrize("omit_marker", [False, True])
def test_artifact_review_tolerates_preface_short_drift_and_omitted_comment(brief, prefix, omit_marker):
    assert len(TINY_BRIEF) == 75
    assert len(MECHANICAL_BRIEF) == 84
    assert len(ARTIFACT_BRIEF) < 2000
    corruption = "".join(map(chr, (0xE2, 0x20AC, 0x201D)))
    corrupted = (brief.replace("ordinary", corruption + "rdinary", 1) if "ordinary" in brief
                 else brief.replace("Return", corruption + "eturn", 1))
    if omit_marker:
        corrupted = corrupted.split("\n", 1)[1]
    quoted = "\n".join("> " + line for line in corrupted.splitlines())
    returned = (prefix + quoted + ARTIFACT_BODY).replace("\n", "\r\n")
    assert implementer.artifact_opening_carries_brief(brief, returned)


@pytest.mark.parametrize("repetitions", [80, 800])
def test_artifact_review_searches_the_whole_return(repetitions):
    preamble = "Introductory prose.\n" * repetitions
    assert len(" ".join(preamble.split())) > 1024
    assert implementer.artifact_opening_carries_brief(
        ARTIFACT_BRIEF, preamble + artifact_text("combined"))


@pytest.mark.parametrize("vendor", ["codex", "claude"])
@pytest.mark.parametrize("tail", [
    "", "/tmp/artifact.md", r"C:\Users\author\Temp\artifact.md",
    "[Artifact](artifact.md)", "Fetch the entire document from /tmp/artifact.md.",
    "The artifact is in the file I wrote. Please retrieve it there.",
    "# The entire artifact design is available for the holder to read\n/tmp/artifact.md",
], ids=["brief-only", "unix-path", "windows-path", "file-link", "pointer", "pointer-without-path", "heading-and-path"])
def test_artifact_review_rejects_a_brief_without_a_non_location_body(job, monkeypatch, capsys, vendor, tail):
    args, scenario = job
    args.stage, args.vendor = "artifact", vendor
    supply_artifact_brief(args)
    text = ARTIFACT_BRIEF + "\n" + tail
    monkeypatch.setattr(implementer, "resolve_command", lambda *_: [
        sys.executable, str(LIB / "tests/seat_cli.py"), vendor, str(scenario)])
    scenario.write_bytes(json.dumps({vendor: native_artifact_result(vendor, text)}).encode())
    assert implementer.run_implementer(args) == 1
    assert record(args)["outcome"] == "invalid_artifact_return"
    assert args.output.read_bytes() == text.encode("utf-8")
    diagnostic = capsys.readouterr().err
    assert "expected the affirmed brief" in diagnostic
    assert "artifact body" in diagnostic


def test_artifact_review_missing_brief_input_names_the_required_file(job):
    args, _ = job
    args.stage = "artifact"
    with pytest.raises(implementer.ImplementerError, match="--artifact-brief FILE.*affirmed brief comment"):
        implementer.run_implementer(args)


@pytest.mark.parametrize("vendor", ["codex", "claude"])
def test_artifact_review_custom_dispatch_stays_exact_and_explains_missing_brief(job, monkeypatch, capsys, vendor):
    args, scenario = job
    args.stage, args.vendor = "artifact", vendor
    supply_artifact_brief(args)
    custom = b"Write the design in your final message.\r\n"
    args.dispatch.write_bytes(custom)
    monkeypatch.setattr(implementer, "resolve_command", lambda *_: [
        sys.executable, str(LIB / "tests/seat_cli.py"), vendor, str(scenario)])
    scenario.write_bytes(json.dumps({vendor: native_artifact_result(vendor, ARTIFACT_BODY)}).encode())
    assert implementer.run_implementer(args) == 1
    assert implementer.records.sidecar(args.output, ".dispatch.bin").read_bytes() == custom
    diagnostic = capsys.readouterr().err
    assert "expected the affirmed brief" in diagnostic and "anywhere in the return" in diagnostic
    assert "artifact body" in diagnostic


def test_artifact_review_body_requires_eight_prose_words():
    seven = "Alpha bravo charlie delta echo foxtrot golf"
    assert not implementer.artifact_opening_carries_brief(ARTIFACT_BRIEF, ARTIFACT_BRIEF + seven)
    assert implementer.artifact_opening_carries_brief(ARTIFACT_BRIEF, ARTIFACT_BRIEF + seven + " hotel")
    assert implementer.artifact_opening_carries_brief(
        ARTIFACT_BRIEF, ARTIFACT_BRIEF + "[Design](artifact.md)\n" + seven + " hotel")


@pytest.mark.parametrize("vendor", ["codex", "claude"])
@pytest.mark.parametrize("kind", ["exact", "blockquote", "crlf", "corrupted", "combined", "leading-whitespace", "long-preamble"])
def test_artifact_inline_return_passes_and_retains_exact_sources(job, monkeypatch, vendor, kind):
    args, scenario = job
    args.stage, args.vendor = "artifact", vendor
    supply_artifact_brief(args)
    text = artifact_text(kind)
    monkeypatch.setattr(implementer, "resolve_command", lambda *_: [
        sys.executable, str(LIB / "tests/seat_cli.py"), vendor, str(scenario)])
    scenario.write_bytes(json.dumps({vendor: native_artifact_result(vendor, text)}).encode())
    assert implementer.run_implementer(args) == 0
    assert record(args)["outcome"] == "success"
    assert record(args)["result"]["return_validation"] == {
        "status": "pass", "reason": "", "maximum_bytes": 240_000,
        "observed_bytes": len(text.encode("utf-8")),
    }
    assert args.output.read_bytes() == text.encode("utf-8")
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    retained = request["artifact_brief"]
    assert retained["source"] == "issue-comment:affirmed"
    args.artifact_brief.unlink()
    assert Path(retained["path"]).read_bytes() == ARTIFACT_BRIEF.encode("utf-8")
    assert retained["sha256"] == hashlib.sha256(ARTIFACT_BRIEF.encode("utf-8")).hexdigest()


@pytest.mark.parametrize("vendor", ["codex", "claude"])
@pytest.mark.parametrize("text", ["", " \r\n\t "])
def test_artifact_empty_return_preserves_identity_and_reports_failed_bundle(job, monkeypatch, capsys, vendor, text):
    args, scenario = job
    args.stage, args.vendor = "artifact", vendor
    supply_artifact_brief(args)
    monkeypatch.setattr(implementer, "resolve_command", lambda *_: [
        sys.executable, str(LIB / "tests/seat_cli.py"), vendor, str(scenario)])
    scenario.write_bytes(json.dumps({vendor: native_artifact_result(vendor, text)}).encode())
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    assert logged["outcome"] == "completed_no_output"
    assert logged["result"]["return_validation"]["status"] == "fail"
    assert logged["result"]["source_output"] is None
    assert not args.output.exists()
    assert len(logged["attempts"]) == 1
    attempt = logged["attempts"][0]
    tokens = attempt["usage"]["tokens"]
    assert (tokens if vendor == "codex" else tokens["models"]["claude-opus-5-5"])["input"] == 120
    diagnostic = capsys.readouterr().err
    assert str(implementer.records.sidecar(args.output, ".run.json")) in diagnostic
    assert attempt["observed"]["session_id"] in diagnostic
    assert "repeat run artifact" in diagnostic


@pytest.mark.parametrize("content", [None, b"", b" \r\n", b"\xff"])
def test_artifact_brief_input_is_validated_before_launch(job, monkeypatch, content):
    args, _ = job
    args.stage = "artifact"
    if content is not None:
        supply_artifact_brief(args)
        args.artifact_brief.write_bytes(content)
    before = {path: path.read_bytes() for path in args.output.parent.rglob("*") if path.is_file()}
    monkeypatch.setattr(implementer, "run_process", lambda *_a, **_k: pytest.fail("launched invalid input"))
    with pytest.raises((implementer.ImplementerError, UnicodeError)):
        implementer.run_implementer(args)
    assert {path: path.read_bytes() for path in args.output.parent.rglob("*") if path.is_file()} == before


@pytest.mark.parametrize("vendor", ["codex", "claude"])
@pytest.mark.parametrize("text", ["/tmp/private/artifact.md", ""])
def test_failed_artifact_without_native_identity_reports_unavailable(job, monkeypatch, capsys, vendor, text):
    args, scenario = job
    args.stage, args.vendor = "artifact", vendor
    supply_artifact_brief(args)
    monkeypatch.setattr(implementer, "resolve_command", lambda *_: [
        sys.executable, str(LIB / "tests/seat_cli.py"), vendor, str(scenario)])
    scenario.write_bytes(json.dumps({vendor: native_artifact_result(vendor, text, None)}).encode())
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    assert logged["outcome"] == ("error" if vendor == "codex" else
        "invalid_artifact_return" if text else "completed_no_output")
    assert logged["attempts"][0]["observed"]["session_id"] is None
    diagnostic = capsys.readouterr().err
    assert ("native startup lacks session identity" if vendor == "codex" else "author session unavailable") in diagnostic


@pytest.mark.parametrize("text", ["/tmp/private/artifact.md", ""])
def test_failed_artifact_handover_keeps_the_proved_native_identity(job, monkeypatch, text):
    args, scenario = job
    args.stage, args.vendor = "artifact", "claude"
    supply_artifact_brief(args)
    args.session_id = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"
    args.handover_state = args.dispatch.with_name("handover.json")
    args.handover_from = "predecessor-bundle"
    args.handover_state.write_bytes(json.dumps({
        "replacement_session": args.session_id, "phase": "reserved",
    }).encode())
    monkeypatch.setattr(implementer, "resolve_command", lambda *_: [
        sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    scenario.write_bytes(json.dumps({"claude": native_artifact_result("claude", text, args.session_id)}).encode())
    assert implementer.run_implementer(args) == 1
    assert record(args)["attempts"][0]["observed"]["session_id"] == args.session_id
    assert json.loads(args.handover_state.read_bytes())["phase"] == "completed"


@pytest.mark.parametrize("failure", ["identity", "runtime", "publication"])
def test_artifact_validation_preserves_stronger_failures(job, monkeypatch, failure):
    args, scenario = job
    args.stage, args.vendor = "artifact", "codex"
    supply_artifact_brief(args)
    native = native_artifact_result("codex", "/tmp/private/artifact.md")
    if failure == "identity":
        args.resume = "01234567-89ab-cdef-0123-456789abcdef"
    elif failure == "runtime":
        native["stdout"] = json.dumps({"type": "turn.failed"})
    else:
        def refuse(*_args):
            raise OSError("publication refused")
        monkeypatch.setattr(implementer.records, "publish_output", refuse)
    scenario.write_bytes(json.dumps({"codex": native}).encode())
    if failure == "publication":
        with pytest.raises(OSError, match="publication refused"):
            implementer.run_implementer(args)
    else:
        assert implementer.run_implementer(args) == 1
        assert "return_validation" not in record(args)["result"]
    assert record(args)["outcome"] == "error"
    assert not args.output.exists()


def test_partial_direct_choice_does_not_bridge_explicit_default(job):
    args, _ = job
    args.model = implementer.PROFILES["implementer"]["codex"][0]
    args.model_source = "explicit --model"
    path = Path.home() / ".tradecraft" / "model-rulings.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(json.dumps({"schema_version": 1, "entries": [{
        "id": "partial", "role": "implementer", "vendor": "codex",
        "replaces": {"model": args.model, "effort": "xhigh"},
        "model": "ruled", "effort": "ruled-effort", "source": "source-record",
    }]}).encode())
    configure(job, {"stdout": success_events(), "message": "built\n"})
    assert implementer.run_implementer(args) == 0
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())["requested"]
    assert request["model"] == implementer.DEFAULT_MODEL
    assert request["sources"]["model"] == "explicit --model"
    assert request["effort"] == "ruled-effort" and "partial" in request["sources"]["effort"]


def test_malformed_bridge_implementer_refuses_before_bundle(job):
    args, _ = job
    path = Path.home() / ".tradecraft" / "model-rulings.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"{")
    with pytest.raises(implementer.launch_settings.SettingsError):
        implementer.run_implementer(args)
    assert not args.output.parent.exists()


def test_malformed_claude_observation_does_not_stop_valid_return(job, monkeypatch):
    args, scenario = job
    args.vendor = "claude"
    monkeypatch.setattr(implementer, "resolve_command", lambda *_:
        [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    init = {"type": "system", "subtype": "init", "session_id": "0199a213-81c0-7800-8aa1-bbab2a035a53",
        "tools": [{"id": {"unsupported": True}}, "mcp__desktop__click"], "instruction_files": [{}]}
    terminal = native_artifact_result("claude", "built")
    terminal["stdout"] = json.dumps(init) + "\n" + terminal["stdout"]
    scenario.write_bytes(json.dumps({"claude": terminal}).encode())
    assert implementer.run_implementer(args) == 0
    attempt = record(args)["attempts"][0]
    assert attempt["environment"]["categories"]["tools"]["status"] == "partial"
    assert attempt["environment"]["categories"]["instructions"]["status"] == "partial"
    assert attempt["environment"]["excess"][0]["identity"] == "mcp__desktop__click"
    assert args.output.read_bytes() == b"built"



def test_unavailable_bridged_request_retains_provenance_without_observation(job):
    args, _ = job
    path = Path.home() / ".tradecraft" / "model-rulings.json"
    path.parent.mkdir(parents=True)
    path.write_bytes(json.dumps({"schema_version": 1, "entries": [{
        "id": "unavailable-ruling", "role": "implementer", "vendor": "codex",
        "replaces": {"model": implementer.DEFAULT_MODEL, "effort": "xhigh"},
        "model": "requested-only", "effort": "requested-effort", "source": "ruling-source",
    }]}).encode())
    args.codex_unavailable_reason = "fixture executable unavailable"
    assert implementer.run_implementer(args) == 1
    path.unlink()
    requested = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())["requested"]
    assert requested["model"] == "requested-only"
    assert "unavailable-ruling" in requested["sources"]["model"]
    attempt = record(args)["attempts"][0]
    assert attempt["launched"] is False
    assert attempt["observed"]["reported_models"] == []
    assert attempt["observed"]["reported_effort"] is None


def test_deadline_expiry_is_a_ceiling_not_a_spawn_error(job, monkeypatch):
    args, _scenario = job
    def expired(*_a, **_k):
        raise TimeoutError("caller limit has no useful launch window")
    monkeypatch.setattr(implementer, "run_process", expired)
    assert implementer.run_implementer(args) == 1
    run = json.loads(implementer.records.sidecar(args.output, ".run.json").read_bytes())
    assert run["outcome"] == "interrupted" and run["interruption_cause"] == "ceiling"
    assert not run["attempts"][0]["launched"]
    assert "cannot launch" not in run["attempts"][0]["reason"]



def test_real_missing_vendor_does_not_credit_an_implementer_launch(job, monkeypatch):
    args, _scenario = job
    monkeypatch.setattr(implementer, "resolve_command", lambda *_a: [str(args.root / "missing-vendor")])
    assert implementer.run_implementer(args) == 1
    run = json.loads(implementer.records.sidecar(args.output, ".run.json").read_bytes())
    assert not run["attempts"][0]["launched"]
    assert not implementer.lifecycle.stopped(run)


def artifact_with_byte_count(byte_count, padding):
    prefix = artifact_text("combined")
    needed = byte_count - len(prefix.encode("utf-8"))
    units, remainder = divmod(needed, len(padding.encode("utf-8")))
    text = prefix + padding * units + "x" * remainder
    assert len(text.encode("utf-8")) == byte_count
    assert len(text) > 80_000
    assert len(text.replace("\r\n", "\n").encode("utf-8")) < byte_count
    return text


@pytest.mark.parametrize("vendor", ["codex", "claude"])
@pytest.mark.parametrize("custom_dispatch", [False, True])
@pytest.mark.parametrize("revision", [False, True])
@pytest.mark.parametrize("byte_count", [240_000, 240_001])
@pytest.mark.parametrize("padding", ["plain ", chr(0x96EA) + " "], ids=["ascii", "multibyte"])
def test_artifact_byte_bound_keeps_exact_return_and_generated_context(
        job, monkeypatch, capsys, vendor, custom_dispatch, revision, byte_count, padding):
    args, scenario = job
    args.stage, args.vendor = "artifact", vendor
    supply_artifact_brief(args)
    if revision:
        args.resume = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    if custom_dispatch:
        args.dispatch.write_bytes(b"Holder-written instructions.\r\nReturn everything.\r\n")
    else:
        # The public entrance's composed form is tested in test_work; the
        # launcher applies the same independent context to either carrier.
        args.dispatch.write_bytes(b"Return the whole artifact text in your final message.\n")
    original_dispatch = args.dispatch.read_bytes()
    context = args.dispatch.with_name("context.md")
    context.write_bytes(b"Existing revision and interruption context.\r\n")
    args.context = context
    text = artifact_with_byte_count(byte_count, padding)
    if padding != "plain ":
        assert len(text) < 240_000
    monkeypatch.setattr(implementer, "resolve_command", lambda *_: [
        sys.executable, str(LIB / "tests/seat_cli.py"), vendor, str(scenario)])
    scenario.write_bytes(json.dumps({vendor: native_artifact_result(vendor, text)}).encode())

    assert implementer.run_implementer(args) == (1 if byte_count > 240_000 else 0)
    logged = record(args)
    assert logged["outcome"] == ("invalid_artifact_return" if byte_count > 240_000 else "success")
    validation = logged["result"]["return_validation"]
    assert validation["maximum_bytes"] == 240_000
    assert validation["observed_bytes"] == byte_count
    assert validation["status"] == ("fail" if byte_count > 240_000 else "pass")
    assert Path(logged["result"]["source_output"]).read_bytes() == text.encode("utf-8")
    assert args.output.read_bytes() == text.encode("utf-8")
    assert logged["attempts"][0]["observed"]["session_id"] == "0199a213-81c0-7800-8aa1-bbab2a035a53"
    request = json.loads(Path(logged["request"]).read_bytes())
    assert Path(request["input"]).read_bytes() == original_dispatch
    assert implementer.ARTIFACT_RETURN_INSTRUCTION.startswith(
        "Return the whole artifact in at most 240,000 UTF-8 bytes, ")
    assert "whole final message encoded as UTF-8, including whitespace and line endings" in (
        implementer.ARTIFACT_RETURN_INSTRUCTION)
    effective_context = context.read_bytes() + b"\n\n" + implementer.ARTIFACT_RETURN_INSTRUCTION.encode("utf-8")
    assert Path(request["context"]["path"]).read_bytes() == effective_context
    captured = json.loads((args.root / f"seen-{vendor}.json").read_bytes())
    effective_input = effective_context + b"\n\n" + original_dispatch
    if vendor == "claude":
        # The launcher's #887 notice closes the bytes the child receives.
        effective_input += b"\n\n" + request["launch_controls"]["notice"].encode("utf-8")
        # Then its write-bound notice (#906).
        effective_input += b"\n\n" + request["launch_controls"]["write_bound_notice"].encode("utf-8")
        # Which carries the GitHub write allowance, so the record of what Claude was told holds it.
        told = request["launch_controls"]["write_bound_notice"]
        assert "github_write_notice" not in request
    else:
        # Codex is told its GitHub write allowance after the dispatch.
        effective_input += b"\n\n" + request["github_write_notice"].encode("utf-8")
        told = request["github_write_notice"]
    assert told.count(implementer.github_allowance.SENTENCE_OPENING) == 1
    assert base64.b64decode(captured["stdin"]) == effective_input
    assert request["effective_input_sha256"] == hashlib.sha256(effective_input).hexdigest()
    assert request["context"]["sha256"] == hashlib.sha256(effective_context).hexdigest()
    diagnostic = capsys.readouterr().err
    if byte_count > 240_000:
        assert "240,001 UTF-8 bytes" in diagnostic and "240,000 UTF-8 bytes" in diagnostic
        assert str(implementer.records.sidecar(args.output, ".run.json")) in diagnostic
        assert "author session 0199" in diagnostic


def test_artifact_size_refuses_before_completeness_comparison(monkeypatch):
    monkeypatch.setattr(implementer, "artifact_opening_carries_brief",
                        lambda *_: pytest.fail("compared an oversized return"))
    text = chr(0x96EA) * 80_001
    assert len(text) < 240_000
    result = implementer.validate_artifact_return(ARTIFACT_BRIEF, text)
    assert result["status"] == "fail" and result["observed_bytes"] == 240_003
    assert result["maximum_bytes"] == 240_000


@pytest.mark.parametrize("byte_count", [240_000, 240_001])
def test_artifact_validator_keeps_legacy_binary_source_byte_bound(byte_count):
    # Native app-server messages are Unicode; old source-file carriers can hold
    # invalid bytes. The shared validator must keep that historical byte bound.
    message = artifact_with_byte_count(byte_count - 1, "plain ").encode("utf-8") + b"\xff"
    assert len(message.decode("utf-8", errors="replace").encode("utf-8")) == byte_count + 2
    result = implementer.validate_artifact_return(ARTIFACT_BRIEF, message)
    assert result["observed_bytes"] == byte_count
    assert result["maximum_bytes"] == 240_000
    assert result["status"] == ("fail" if byte_count > 240_000 else "pass")



@pytest.mark.parametrize("byte_count", [240_000, 240_001])
@pytest.mark.parametrize("padding", ["plain ", chr(0x96EA) + " "], ids=["ascii", "multibyte"])
def test_shared_artifact_validator_counts_complete_boundary_messages(byte_count, padding):
    text = artifact_with_byte_count(byte_count, padding)
    result = implementer.validate_artifact_return(ARTIFACT_BRIEF, text)
    assert result["status"] == ("pass" if byte_count == 240_000 else "fail")
    assert result["observed_bytes"] == byte_count
    assert result["maximum_bytes"] == 240_000


@pytest.mark.parametrize("resume", [None, "0199a213-81c0-7800-8aa1-bbab2a035a53"])
def test_claude_account_skills_are_reported_as_excess_fresh_and_resumed(job, monkeypatch, resume):
    # Reading 7: claude.ai account skills arrive as anthropic-skills:* with no
    # reported owning plugin. Both a fresh launch and a resume name them as
    # excess and still publish the valid return.
    args, scenario = job
    args.vendor, args.resume = "claude", resume
    monkeypatch.setattr(implementer, "resolve_command", lambda *_:
        [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    init = {"type": "system", "subtype": "init", "session_id": "0199a213-81c0-7800-8aa1-bbab2a035a53",
        "plugins": [{"name": "tradecraft@inline"}, {"name": "agents-md@builtin"}],
        "skills": ["tradecraft:charter", "agents-md:write", "anthropic-skills:google-workspace",
                   "anthropic-skills:computer-use", "update-config"]}
    terminal = native_artifact_result("claude", "built")
    terminal["stdout"] = json.dumps(init) + "\n" + terminal["stdout"]
    scenario.write_bytes(json.dumps({"claude": terminal}).encode())
    assert implementer.run_implementer(args) == 0
    observed = record(args)["attempts"][0]["environment"]
    account = [v for v in observed["excess"] if v["category"] == "skills"]
    assert [v["identity"] for v in account] == ["anthropic-skills:google-workspace", "anthropic-skills:computer-use"]
    assert {v["provenance"] for v in account} == {"claude.ai account skill"}
    assert [v["name"] for v in observed["unclassified"] if isinstance(v, dict)] == ["update-config"]
    assert "not checked" in observed["unclassified_note"]
    assert args.output.read_bytes() == b"built"


# #893: a Claude builder's own tree instructions load natively; nothing above it.

def claude_job(job, monkeypatch, result="built", session="f0cb89b1-e040-4e6e-919b-4b4e58c717d2", **extra):
    args, scenario = job
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    args.vendor = "claude"
    scenario.write_bytes(json.dumps({"claude": {
        **native_artifact_result("claude", result, session), **extra}}).encode())
    return args, scenario


def seen_claude(args):
    return json.loads((args.root / "seen-claude.json").read_bytes())


@pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
@pytest.mark.parametrize("route", ["fresh", "resume", "handover"])
def test_every_claude_route_loads_the_tree_through_the_same_command(job, monkeypatch, stage, route):
    session = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"
    args, _ = claude_job(job, monkeypatch, session=session)
    args.stage = stage
    if route == "resume":
        args.resume = session
    elif route == "handover":
        args.session_id = session
    assert implementer.run_implementer(args) == 0
    observed = seen_claude(args)
    flags = observed["argv"]
    assert flags[flags.index("--setting-sources") + 1] == "user"
    assert [flags[i + 1] for i, flag in enumerate(flags) if flag == "--add-dir"] == [
        str(args.root.resolve()), str(args.instruction_shim)]
    # The launch's own instruction file carries the helper rule on every route.
    assert observed["add_dirs"][str(args.instruction_shim)] == implementer.LAUNCH_HELPER_RULE + "\n"
    assert observed["additional_claude_md"] == "1"


def test_codex_command_and_environment_carry_no_claude_instruction_route(job):
    args, _ = job
    configure(job, {"stdout": success_events(), "message": "built\n"})
    assert implementer.run_implementer(args) == 0
    assert "--add-dir" not in seen(args)["argv"]
    assert not list(args.root.glob("**/" + implementer.INSTRUCTION_SHIM_PREFIX + "*"))


def agents_only(tree):
    tree.mkdir(parents=True, exist_ok=True)
    (tree / "AGENTS.md").write_bytes(b"rules\n")
    return tree


@pytest.mark.parametrize("present", ["CLAUDE.md", ".claude/CLAUDE.md"])
def test_a_tree_with_its_own_claude_md_gets_an_instruction_file_with_no_import(tmp_path, present):
    # Every Claude launch gets its own instruction file.
    tree = agents_only(tmp_path / "tree")
    (tree / present).parent.mkdir(parents=True, exist_ok=True)
    (tree / present).write_bytes(b"@AGENTS.md\n")
    assert implementer.instruction_shim_plan(tree, tree / ".git") == [(None, "")]
    assert implementer.instruction_shim_plan(tmp_path / "empty", None) == [(None, "")]


@pytest.mark.parametrize("segment", ["space dir/tree one", "a #1 b", "caf" + chr(0xE9) + " (x86) o'k"])
def test_normal_checkout_shim_imports_agents_relatively_from_its_git_directory(tmp_path, segment):
    tree = agents_only(tmp_path / segment)
    candidates = implementer.instruction_shim_plan(tree, tree / ".git")
    assert candidates[0] == (tree / ".git", "@../../AGENTS.md")
    absolute = [line for parent, line in candidates if parent is None]
    if "#" in str(tree):
        assert absolute == []
    else:
        assert absolute == ["@" + (tree / "AGENTS.md").as_posix().replace(" ", "\\ ")]


def test_linked_worktree_shim_reaches_its_tree_past_a_holder_path_with_hash(tmp_path):
    holder = tmp_path / ("Hold #2 " + chr(0xE9) + " y")
    tree = agents_only(holder / ".claude" / "worktrees" / "b-893")
    candidates = implementer.instruction_shim_plan(tree, holder / ".git" / "worktrees" / "b-893")
    assert candidates == [(holder / ".git" / "worktrees" / "b-893",
                           "@../../../../.claude/worktrees/b-893/AGENTS.md")]


def test_hash_in_both_import_paths_refuses_with_the_tree_named(tmp_path):
    holder = tmp_path / "holder"
    tree = agents_only(holder / ".claude" / "worktrees" / "b #1")
    with pytest.raises(implementer.ImplementerError, match="neither shim placement") as refused:
        implementer.instruction_shim_plan(tree, holder / ".git" / "worktrees" / "b #1")
    assert str(tree) in str(refused.value)


@pytest.mark.skipif(os.name != "nt", reason="only Windows paths have drives")
def test_cross_drive_git_directory_falls_back_to_the_absolute_import_or_refuses(tmp_path):
    other = "Y:" if str(tmp_path).upper().startswith("Z:") else "Z:"
    tree = agents_only(tmp_path / "tree one")
    assert implementer.instruction_shim_plan(tree, Path(other + "/repo/.git/worktrees/t")) == [
        (None, "@" + (tree / "AGENTS.md").as_posix().replace(" ", "\\ "))]
    hashed = agents_only(tmp_path / "t #1")
    with pytest.raises(implementer.ImplementerError, match="neither shim placement"):
        implementer.instruction_shim_plan(hashed, Path(other + "/repo/.git/worktrees/t"))


def test_git_directory_names_a_real_linked_worktree(tmp_path):
    from test_work import git
    holder = tmp_path / ("Hold #2 " + chr(0xE9) + " y")
    holder.mkdir()
    git(holder, "init")
    git(holder, "-c", "user.name=f", "-c", "user.email=f@x", "commit", "--allow-empty", "-m", "base")
    tree = holder / ".claude" / "worktrees" / "b-893"
    git(holder, "worktree", "add", "-b", "b-893", str(tree))
    assert implementer.records.git_directory(tree).resolve() == (holder / ".git" / "worktrees" / "b-893").resolve()
    assert implementer.records.git_directory(tmp_path) is None


def test_agents_only_tree_launch_carries_its_shim_and_removes_it(job, monkeypatch):
    from test_work import git
    args, _ = claude_job(job, monkeypatch)
    git(args.root, "init")
    agents_only(args.root)
    assert implementer.run_implementer(args) == 0
    observed = seen_claude(args)
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    shim = implementer.records.git_directory(args.root) / (implementer.INSTRUCTION_SHIM_PREFIX + request["dispatch_id"])
    assert observed["add_dirs"] == {str(args.root.resolve()): None,
                                    str(shim): implementer.LAUNCH_HELPER_RULE + "\n\n@../../AGENTS.md\n"}
    assert not shim.exists()
    status = git(args.root, "status", "--porcelain", "--untracked-files=all").stdout.decode()
    assert "tradecraft-instructions" not in status


def test_unplaceable_shim_refuses_before_any_bundle_or_process(job, monkeypatch):
    args, _ = claude_job(job, monkeypatch)
    args.root = agents_only(args.root.parent / "tree #1")
    prepared = []
    monkeypatch.setattr(implementer.records, "git_directory", lambda root: None)
    monkeypatch.setattr(implementer.policy, "claude_prepare", lambda *a, **k: prepared.append(a))
    with pytest.raises(implementer.ImplementerError, match="tree #1"):
        implementer.run_implementer(args)
    assert prepared == [] and not (args.root / "seen-claude.json").exists()
    assert not args.output.parent.exists() or not list(args.output.parent.iterdir())


@pytest.mark.parametrize("cause", ["explicit", "unresolved"])
def test_unavailable_claude_in_an_unplaceable_tree_records_its_attempt_without_a_shim_refusal(
        job, monkeypatch, cause):
    # Review thread 4257986260: only a launch that will start a
    # Claude process plans its shim, so the unavailable record survives call 5's case.
    args, _ = claude_job(job, monkeypatch)
    args.root = agents_only(args.root.parent / "tree #1")
    monkeypatch.setattr(implementer.records, "git_directory", lambda root: None)
    if cause == "explicit":
        args.handover_from = "predecessor-bundle"
        args.claude_unavailable_reason = "Claude CLI not installed"
        monkeypatch.setattr(implementer, "resolve_command",
                            lambda *_: pytest.fail("unavailable runtime must not be resolved"))
    else:
        def missing(*_a, **_k):
            raise vendor_cli.CliError("claude was not found on PATH")
        monkeypatch.setattr(implementer, "resolve_command", missing)
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    assert logged["outcome"] == "unavailable"
    if cause == "explicit":
        assert logged["handover"] == {"from_bundle": "predecessor-bundle", "to_vendor": "claude",
                                      "replacement_session": None, "phase": "unavailable"}
    assert "#" not in logged["attempts"][0]["reason"]


def instructions_line(session, files):
    return {"type": "attachment", "sessionId": session,
            "attachment": {"type": "instructions", "files": files}}


def test_launched_claude_records_the_transcript_instruction_files(job, monkeypatch):
    session = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"
    home = Path.home()
    transcript = home / ".claude" / "projects" / "slug" / f"{session}.jsonl"
    tree_file = str(job[0].root.resolve() / "CLAUDE.md")
    args, _ = claude_job(job, monkeypatch, session=session, transcript={"path": str(transcript), "lines": [
        instructions_line(session, [
            {"path": str(home / ".claude" / "CLAUDE.md"), "type": "User", "content": "global words"},
            {"path": tree_file, "type": "Project", "content": "tree rules"}])]})
    assert implementer.run_implementer(args) == 0
    instructions = record(args)["attempts"][0]["environment"]["categories"]["instructions"]
    assert instructions["status"] == "known"
    assert [(v["path"], v["runtime_type"], v["delivered"]) for v in instructions["values"]] == [
        (str(home / ".claude" / "CLAUDE.md"), "User", "this-invocation"),
        (tree_file, "Project", "this-invocation")]
    assert instructions["values"][1]["sha256"] == hashlib.sha256(b"tree rules").hexdigest()
    text = json.dumps(record(args))
    assert "tree rules" not in text and "global words" not in text


def test_resumed_claude_separates_this_invocations_attachment(job, monkeypatch):
    session = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"
    transcript = Path.home() / ".claude" / "projects" / "slug" / f"{session}.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_bytes((json.dumps(instructions_line(session, [
        {"path": "/t/CLAUDE.md", "type": "Project", "content": "a"},
        {"path": "/t/docs/a.md", "type": "Project", "content": "old"}])) + "\n").encode())
    args, _ = claude_job(job, monkeypatch, session=session, transcript={"path": str(transcript), "lines": [
        instructions_line(session, [{"path": "/t/docs/a.md", "type": "Project", "content": "changed"}])]})
    args.resume = session
    assert implementer.run_implementer(args) == 0
    instructions = record(args)["attempts"][0]["environment"]["categories"]["instructions"]
    assert instructions["status"] == "partial"
    assert {v["path"]: v["delivered"] for v in instructions["values"]} == {
        "/t/CLAUDE.md": "earlier-in-session", "/t/docs/a.md": "this-invocation"}


def stream_claude_job(job, monkeypatch, stdout):
    args, scenario = job
    args.vendor = "claude"
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    scenario.write_bytes(json.dumps({"claude": {"stdout": stdout}}).encode())
    return args


@pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
@pytest.mark.parametrize("continuity", ["fresh", "resume", "handover"])
def test_887_R1_1_R2_1_R4_1_every_claude_route_is_protected_and_recorded(job, monkeypatch, stage, continuity):
    from test_launch_controls import SESSION, healthy
    monkeypatch.setenv("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS", "0")
    args = stream_claude_job(job, monkeypatch, healthy().decode("utf-8"))
    args.stage = stage
    if continuity == "resume":
        args.resume = SESSION
    elif continuity == "handover":
        args.session_id = SESSION
    assert implementer.run_implementer(args) == 0
    captured = json.loads((args.root / "seen-claude.json").read_bytes())
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    controls = request["launch_controls"]
    assert captured["background_switch"] == "1"
    assert captured["command_ceiling"] == str(math.floor(request["recipient_allocation_seconds"] * 1000))
    assert controls["command_ceiling_ms"] == int(captured["command_ceiling"])
    assert controls["disallowed_tools"] == ["Monitor", "ScheduleWakeup", "CronCreate", "Workflow"]
    assert "--disallowedTools=Monitor,ScheduleWakeup,CronCreate,Workflow" in captured["argv"]
    sent = base64.b64decode(captured["stdin"])
    assert sent.endswith(b"\n\n" + controls["notice"].encode("utf-8") + b"\n\n"
                         + controls["write_bound_notice"].encode("utf-8"))
    assert controls["write_bound_notice_sha256"] == hashlib.sha256(
        controls["write_bound_notice"].encode("utf-8")).hexdigest()
    assert request["effective_input_sha256"] == hashlib.sha256(sent).hexdigest()
    assert request["prompt_composition"]["effective_input_sha256"] == hashlib.sha256(sent).hexdigest()
    assert record(args)["attempts"][0]["stream_check"]["status"] == "clean"
    # The entrance's composition check reproduces the same bytes from the record.
    import work
    assert work._composition_error(request, None) is None
    request["launch_controls"]["notice"] += "changed"
    assert "launch notice" in work._composition_error(request, None)


def test_887_R4_1_codex_implementer_records_carry_neither_field(job, monkeypatch):
    # A launched session switches background work off itself, so the suite run inside one clears the switch here.
    monkeypatch.delenv("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS", raising=False)
    args, scenario = job
    configure(job, {"stdout": success_events(), "message": "built"})
    assert implementer.run_implementer(args) == 0
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert "launch_controls" not in request
    assert "stream_check" not in record(args)["attempts"][0]
    assert seen(args)["background_switch"] is None


@pytest.mark.parametrize("face", ["daemon", "late-reply"])
def test_887_R3_2_R3_3_refused_turn_publishes_nothing_and_keeps_its_session(job, monkeypatch, capsys, face):
    from test_launch_controls import SESSION, daemon_face, late_reply_face
    raw = daemon_face() if face == "daemon" else late_reply_face()
    args = stream_claude_job(job, monkeypatch, raw.decode("utf-8"))
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    assert logged["outcome"] == "work_outlived_return"
    attempt = logged["attempts"][0]
    assert attempt["outcome"] == "work_outlived_return"
    assert attempt["observed"]["session_id"] == SESSION
    check = attempt["stream_check"]
    expected = ({"task_event_after_return", "task_running_at_return"} if face == "daemon"
                else {"further_reply"})
    assert {cause["kind"] for cause in check["causes"]} == expected
    assert f"result at stdout line {check['return_line']}" in attempt["reason"]
    assert not args.output.exists() and logged["result"]["published_output"] is None
    assert not implementer.records.sidecar(args.output, ".source.bin").read_bytes()
    # Every event is retained, the earlier reply and any later one included.
    assert implementer.records.sidecar(args.output, ".claude.stdout.log").read_bytes() == raw
    assert logged["attempts"][0]["usage"]["dispatch"]["staffing_status"] == "qualified"
    diagnostic = capsys.readouterr().err
    assert "refused turn" in diagnostic and SESSION in diagnostic


def test_887_R3_2_refused_author_resumes_and_is_not_validated(job, monkeypatch):
    from test_launch_controls import daemon_face
    args = stream_claude_job(job, monkeypatch, daemon_face().decode("utf-8"))
    args.stage = "artifact"
    supply_artifact_brief(args)
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    assert logged["outcome"] == "work_outlived_return"
    assert "return_validation" not in logged["result"]
    captured = json.loads((args.root / "seen-claude.json").read_bytes())
    assert captured["background_switch"] == "1"


@pytest.mark.parametrize("decided", [True, False])
def test_906_ac1_ac13_refused_or_unproved_write_fails_the_turn_and_is_recorded(job, tmp_path, monkeypatch,
                                                                               decided):
    args, scenario = job
    args.vendor = "claude"
    monkeypatch.setattr(implementer, "resolve_command",
        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    outside = str(tmp_path / "home" / ".claude" / "settings.json")
    events = [
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "toolu_1", "name": "Write", "input": {"file_path": outside}}]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "toolu_1", "is_error": decided}]}},
        {"type": "result", "subtype": "success", "is_error": False, "session_id": FIXTURE_SESSION,
         "result": "built"},
    ]
    decisions = [{"tool": "Write", "tool_use_id": "toolu_1", "raw": outside, "canonical": outside,
                  "decision": "deny", "reason": "launch write bound: outside"}] if decided else []
    scenario.write_bytes(json.dumps({"claude": {
        "stdout": "\n".join(json.dumps(event) for event in events),
        "guard_decisions": decisions}}).encode())
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    attempt = logged["attempts"][0]
    assert logged["outcome"] == attempt["outcome"] == "error"
    if decided:
        assert attempt["reason"] == f"launch bound refused Write {outside}"
        assert logged["write_guard"]["refusals"][0]["canonical"] == outside
    else:
        assert "write bound unproved: Write" in attempt["reason"]
        assert logged["write_guard"]["unguarded"][0]["tool_use_id"] == "toolu_1"
    # AC-13: the record names exactly what applied.
    assert request["requested"]["permission_boundary"] == implementer.launch_bound.IMPLEMENTER_BOUNDARY
    bound = request["write_bound"]
    assert bound["shell"] == "no OS fence" and bound["file_tools"]["guard_self_test"] == "passed"
    assert bound["file_tools"]["allowed"][0] == str(args.root.resolve())
    assert bound["memory"]["requested"].endswith("CLAUDE_CODE_DISABLE_AUTO_MEMORY=1")
    assert logged["launch_comparison"]["schema_version"] == 1
    # AC-6: the builder is told its bound, and the digest covers the notice.
    captured = json.loads((args.root / "seen-claude.json").read_bytes())
    sent = base64.b64decode(captured["stdin"])
    notice = request["launch_controls"]["write_bound_notice"].encode("utf-8")
    assert sent.endswith(b"\n\n" + notice) and b"no memory store" in notice
    assert captured["guard_config"]["scratchpad"] in notice.decode("utf-8")
    assert captured["argv"][captured["argv"].index("--session-id") + 1] == FIXTURE_SESSION


def test_906_a_launch_that_failed_before_its_process_records_not_launched(job, monkeypatch):
    args, scenario = job
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    args.vendor = "claude"
    args.session_id = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"
    args.handover_state = args.dispatch.with_name("handover.json")
    args.handover_from = "predecessor-bundle"
    args.handover_state.write_bytes(json.dumps({
        "replacement_session": args.session_id, "phase": "reserved"}).encode())
    original = implementer._handover_phase

    def failing(path, session, phase):
        if phase == "running":
            raise implementer.ImplementerError("reservation lost before the process call")
        return original(path, session, phase)

    monkeypatch.setattr(implementer, "_handover_phase", failing)
    with pytest.raises(implementer.ImplementerError, match="reservation lost"):
        implementer.run_implementer(args)
    logged = record(args)
    assert "write_bound" in json.loads(implementer.records.sidecar(
        args.output, ".request.json").read_bytes())
    assert logged["launch_comparison"]["status"] == "not-launched"
    assert logged["launch_comparison"]["findings"] == []


def test_906_recovery_evidence_is_recorded_before_the_comparison_takes_the_cleanup_window(
        job, monkeypatch):
    args, scenario = job
    args.vendor = "claude"
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    scenario.write_bytes(json.dumps({"claude": {"stdout": json.dumps({
        "type": "result", "subtype": "success", "is_error": False,
        "session_id": FIXTURE_SESSION, "result": "built"})}}).encode())
    from test_work import git
    git(args.root, "init")
    (args.root / "fixture.txt").write_bytes(b"committed fixture\n")
    git(args.root, "add", "fixture.txt")
    git(args.root, "-c", "user.name=fixture", "-c", "user.email=f@x", "commit", "-m", "fixture")
    order = []
    snapshot = implementer.lifecycle.content_snapshot

    def recorded_snapshot(*a, **k):
        order.append("snapshot")
        return snapshot(*a, **k)

    def exhausting_comparison(*_a, **_k):
        # A slow comparison that uses up what the cleanup reserve has left.
        order.append("comparison")
        return implementer.launch_bound.unrecorded("after-snapshot had no cleanup window")

    monkeypatch.setattr(implementer.lifecycle, "content_snapshot", recorded_snapshot)
    monkeypatch.setattr(implementer, "_finish_comparison", exhausting_comparison)
    assert implementer.run_implementer(args) == 0
    logged = record(args)
    assert order[-2:] == ["snapshot", "comparison"]
    assert logged["stop_snapshot"]["digest"]
    assert logged["launch_comparison"]["findings"][0]["id"] == "unrecorded"


# ---- the cloud route's switch -------------------------------------------------

def _cloud_record(home, repository):
    path = home / ".tradecraft" / "cloud-builds.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema_version": 1,
                                "practice": {"repository": "Grimblaz-and-Friends/tradecraft"},
                                "repositories": {repository: {
                                    "routine_id": "trig_1", "token_file": str(home / "t.token"),
                                    "setup_record": "s", "set_up_at": "2026-11-05T00:00:00Z"}}}))
    return path


def _comparable(args):
    """The request and the child's command, without the values every launch renews."""
    import re
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    text = json.dumps({"request": request, "argv": seen(args)["argv"]}, sort_keys=True)
    text = text.replace(json.dumps(str(args.output.parent))[1:-1], "<bundle>")
    text = re.sub(r"[0-9a-f]{32}", "<id>", text)
    text = re.sub(r"\d{4}-\d\d-\d\dT[0-9:.+]+(?:Z|[+-]\d\d:\d\d)?", "<time>", text)
    value = json.loads(text)
    value["request"].pop("launch_snapshot", None)
    value["request"].pop("progress_baseline", None)
    # The remaining window measured at launch, a clock reading like a timestamp.
    value["request"].pop("recipient_allocation_seconds", None)
    # The timing split from the call to the launch, also a clock reading.
    value["request"].pop("preflight", None)
    return value


def test_a_codex_launch_is_unchanged_by_the_cloud_record(job, monkeypatch):
    import copy
    base, _ = job
    base.work = "Owner/product#592"
    configure(job, {"stdout": success_events(), "message": "built"})
    runs = []
    for present in (False, True):
        if present:
            _cloud_record(Path.home(), "Owner/product")
        args = copy.copy(base)
        args.output = base.output.parent.parent / f"records-{present}" / "result.md"
        assert implementer.run_implementer(args) == 0
        assert json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())[
            "requested"]["vendor"] == "codex"
        runs.append(_comparable(args))
    assert runs[0] == runs[1]


def test_an_entry_sends_a_claude_launch_to_the_cloud_and_starts_nothing_local(job, monkeypatch):
    args, _ = job
    args.work, args.vendor = "Owner/product#592", "claude"
    record = _cloud_record(Path.home(), "Owner/product")
    calls = {}

    def cloud_run(run_args, _deadline, **kwargs):
        calls.update(kwargs, work=run_args.work)
        return 0

    def forbidden(*_a, **_k):
        raise AssertionError("a cloud launch must not start or resolve a local builder")

    monkeypatch.setattr(implementer.cloud_build, "run", cloud_run)
    monkeypatch.setattr(implementer, "run_process", forbidden)
    monkeypatch.setattr(implementer, "resolve_command", forbidden)
    monkeypatch.setattr(implementer.policy, "claude_prepare", forbidden)
    assert implementer.run_implementer(args) == 0
    assert calls["entry"]["routine_id"] == "trig_1" and calls["preset_failure"] is None
    assert calls["route_source"] == f"record {record} entry Owner/product"
    record.write_text("{")
    calls.clear()
    assert implementer.run_implementer(args) == 0
    assert calls["entry"] is None and "malformed" in calls["preset_failure"]


def test_a_stage_the_route_does_not_carry_stays_local(job, monkeypatch):
    args, _ = job
    args.work, args.vendor, args.stage = "Owner/product#592", "claude", "source-verification"
    _cloud_record(Path.home(), "Owner/product")
    assert implementer._cloud_route(args) is None
    args.stage = "build"
    assert implementer._cloud_route(args)[0]["routine_id"] == "trig_1"


def _run_record(args):
    return json.loads(implementer.records.sidecar(args.output, ".run.json").read_bytes())


@pytest.mark.parametrize("stage, kind", [("build", "branch"), ("review-disposition", "review-disposition")])
def test_894_ac1_a_claude_builder_records_its_allowance_and_armed_check(job, monkeypatch, stage, kind):
    args, scenario = job
    args.vendor, args.stage, args.work = "claude", stage, "o/r#894"
    args.lineage_branch, args.lineage_pull_request = "tradecraft/894-ab", 12
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    scenario.write_bytes(json.dumps({"claude": native_artifact_result("claude", "built")}).encode())
    # A refusal the check logged during the turn is reported, and the turn's outcome holds.
    refusal = {"scope": "parent", "entry": "hook", "command": "gh issue comment 1", "reason": "refused",
               "allowance": {"kind": kind}}
    monkeypatch.setattr(implementer.github_allowance, "refusals", lambda _log: [refusal])
    assert implementer.run_implementer(args) == 0
    run = _run_record(args)
    bound = run["github_write_bound"]
    assert bound["allowance"]["kind"] == kind and bound["allowance"]["repository"] == "o/r"
    assert bound["command_check"]["carrier"] == "pretooluse-hook"
    assert bound["command_check"]["status"] == "armed" and bound["push_credential"] == "kept"
    assert run["github_write_refusals"] == [refusal] and run["outcome"] == "success"
    assert "write_guard" in run
    observed = seen_claude(args)
    assert observed["argv"][observed["argv"].index("--settings") + 1] == args.launch_settings_path
    assert observed["github_write_matchers"] and "Bash|PowerShell" in observed["github_write_matchers"]


def test_894_ac17_a_codex_launch_records_that_no_command_check_ran(job, monkeypatch):
    args, _ = job
    args.vendor, args.work = "codex", "o/r#894"
    configure(job, {"stdout": success_events(), "message": "built\n"})
    captured = {}
    original = implementer.run_process

    def capture(command, **kwargs):
        captured.update(kwargs.get("env") or {})
        return original(command, **kwargs)

    monkeypatch.setattr(implementer, "run_process", capture)
    assert implementer.run_implementer(args) == 0
    bound = _run_record(args)["github_write_bound"]
    assert bound["allowance"]["kind"] == "none"  # no registered branch, so no push
    assert bound["command_check"]["carrier"] == "none" and bound["command_check"]["status"] == "not-run"
    assert "codex-cli test" in bound["command_check"]["reason"]
    assert bound["push_credential"] == "removed"
    # The Codex parent goes unchecked, but the hook its Claude child would carry is proved.
    assert bound["command_check"]["self_test"] == "passed"
    assert captured["ENABLE_CLAUDEAI_MCP_SERVERS"] == "false"
    assert captured["TRADECRAFT_CHILD_SETTINGS"] and captured["GIT_TERMINAL_PROMPT"] == "0"
    # The appended allowance is part of what the entrance's composition check reproduces.
    import work
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert request["github_write_notice"]
    assert work._composition_error(request, None) is None


GRANT = {"marker": 9001, "brief": 7001, "row": 4, "stage": "build", "write": "push",
         "target": "o/r:refs/heads/probe"}


def _granted_turn(args, dispatch_grants):
    args.vendor, args.work = "codex", "o/r#894"
    args.resume = "0199a213-81c0-7800-8aa1-bbab2a035a53"  # a grant rides only a resumed turn
    args.lineage_branch = "tradecraft/894-ab"
    stated = implementer.github_allowance.allowance_for(
        "build", repository="o/r", branch="tradecraft/894-ab", pull_request=None, grants=dispatch_grants)
    args.dispatch.write_bytes(b"Build the change.\n\n" + implementer.github_allowance.sentence(stated).encode())
    args.lifecycle_input = args.dispatch.with_name("lifecycle.json")
    args.lifecycle_input.write_bytes(json.dumps({"github_write_grants": [GRANT]}).encode())


def test_a_granted_turn_that_resumes_no_session_is_refused_before_launch(job):
    # An explicit restart turns the entrance's resumed decision fresh after its grant check.
    args, _ = job
    _granted_turn(args, [GRANT])
    args.resume = None
    configure(job, {"stdout": success_events(), "message": "built\n"})
    with pytest.raises(implementer.ImplementerError, match="rides only a resumed turn"):
        implementer.run_implementer(args)
    assert not (args.root / "seen-codex.json").exists()
    assert not implementer.records.sidecar(args.output, ".request.json").exists()


def test_a_granted_turn_is_told_one_allowance_naming_its_grant(job):
    args, _ = job
    _granted_turn(args, [GRANT])
    configure(job, {"stdout": success_events(), "message": "built\n"})
    assert implementer.run_implementer(args) == 0
    sent = base64.b64decode(seen(args)["stdin"]).decode("utf-8")
    assert sent.count(implementer.github_allowance.SENTENCE_OPENING) == 1
    assert "the granted push o/r:refs/heads/probe" in sent
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert "github_write_notice" not in request


def test_a_granted_turn_is_refused_before_a_cloud_launch(job, monkeypatch):
    args, _ = job
    _granted_turn(args, [GRANT])
    # A fresh turn reaches the cloud route here; a local session's resume would stay local. A
    # cse_ cloud session's resume reaches it too, and the grant is refused before either launches.
    args.vendor, args.resume = "claude", None
    _cloud_record(Path.home(), "o/r")

    def forbidden(*_a, **_k):
        raise AssertionError("a granted turn must not reach the cloud route")

    monkeypatch.setattr(implementer.cloud_build, "run", forbidden)
    with pytest.raises(implementer.ImplementerError, match="cannot ride a cloud launch"):
        implementer.run_implementer(args)


def test_a_broken_cloud_switch_is_reported_before_a_grant(job, monkeypatch):
    # The switch is the fault to fix; naming the grant would send the holder to move the turn.
    args, sent = _cloud_launch(job, monkeypatch, b"Build the change.")
    args.lifecycle_input = args.dispatch.with_name("lifecycle.json")
    args.lifecycle_input.write_bytes(json.dumps({"github_write_grants": [GRANT]}).encode())
    (Path.home() / ".tradecraft" / "cloud-builds.json").write_text("{")
    assert implementer.run_implementer(args) == 0
    assert sent["entry"] is None and "malformed" in sent["preset_failure"]


def test_a_dispatch_stating_another_allowance_is_refused_before_launch(job):
    args, _ = job
    _granted_turn(args, [])  # the dispatch omits the grant the launch holds
    configure(job, {"stdout": success_events(), "message": "built\n"})
    assert implementer.run_implementer(args) == 1
    assert not (args.root / "seen-codex.json").exists()
    # A completed, unlaunched record names the refusal, so no session is left to resume.
    run = _run_record(args)
    assert run["outcome"] == "error" and run.get("completed_at")
    assert [attempt["launched"] for attempt in run["attempts"]] == [False]
    assert "other than the one this launch holds" in run["attempts"][0]["reason"]
    assert "handover" not in run
    # The bound's own record says its check never ran, and why, as the use consumer's does.
    bound = run["github_write_bound"]
    assert bound["command_check"]["status"] == "not-run" and bound["child_settings"] is None
    assert "other than the one this launch holds" in bound["command_check"]["reason"]
    assert bound["push_credential"] == "not-applicable"


def _cloud_launch(job, monkeypatch, dispatch):
    args, _ = job
    args.work, args.vendor, args.stage = "Owner/product#592", "claude", "build"
    args.dispatch.write_bytes(dispatch)
    _cloud_record(Path.home(), "Owner/product")
    sent = {}

    def cloud_run(_args, _deadline, **kwargs):
        sent.update(kwargs)
        return 0

    monkeypatch.setattr(implementer.cloud_build, "run", cloud_run)
    return args, sent


def test_a_cloud_launch_appends_its_routes_sentence_once(job, monkeypatch):
    sentence = implementer.github_allowance.cloud_sentence("build")
    args, sent = _cloud_launch(job, monkeypatch, b"Build the change.")
    assert implementer.run_implementer(args) == 0
    assert sent["effective_prompt"].count(sentence.encode()) == 1
    # The composition digest names the bytes the cloud run is given, notice included, and the
    # notice it appended is the one handed on for its request record.
    assert sent["composition"]["effective_input_sha256"] == hashlib.sha256(
        sent["effective_prompt"]).hexdigest()
    assert sentence.encode() in sent["github_write_notice"]
    args, sent = _cloud_launch(job, monkeypatch, b"Build the change.\n\n" + sentence.encode())
    assert implementer.run_implementer(args) == 0
    assert sent["effective_prompt"].count(sentence.encode()) == 1


def test_a_cloud_launch_refuses_a_dispatch_stating_another_allowance(job, monkeypatch):
    local = implementer.github_allowance.sentence(implementer.github_allowance.allowance_for(
        "build", repository="Owner/product", branch="b", pull_request=None))
    args, sent = _cloud_launch(job, monkeypatch, b"Build the change.\n\n" + local.encode())
    with pytest.raises(implementer.ImplementerError, match="other than the cloud route's"):
        implementer.run_implementer(args)
    assert sent == {}


def test_a_broken_cloud_switch_is_reported_before_the_allowance(job, monkeypatch):
    # With the switch broken the entrance composes the local sentence; the launch reports the
    # switch, the real fault, rather than refusing that sentence as a wrong allowance.
    local = implementer.github_allowance.sentence(implementer.github_allowance.allowance_for(
        "build", repository="Owner/product", branch="b", pull_request=None))
    args, sent = _cloud_launch(job, monkeypatch, b"Build the change.\n\n" + local.encode())
    (Path.home() / ".tradecraft" / "cloud-builds.json").write_text("{")
    assert implementer.run_implementer(args) == 0
    assert sent["entry"] is None and "malformed" in sent["preset_failure"]


# --- Every author and builder comparison reads its own record ---------------

@pytest.mark.parametrize("stage", ["artifact", "build"])
def test_the_claude_stdout_log_reaches_finish(job, monkeypatch, stage):
    args, _ = claude_job(job, monkeypatch)
    # The refs reads go through the process-tree worker, slow on a loaded Windows machine.
    args.stage, args.timeout_seconds = stage, 600
    if stage == "artifact":
        supply_artifact_brief(args)
    seen = []
    original = implementer.launch_bound.Comparison.finish

    def capture(self, seconds, **kwargs):
        seen.append((kwargs.get("record"), any(item["method"] == "git-refs" for item in self.plan)))
        return original(self, seconds, **kwargs)

    monkeypatch.setattr(implementer.launch_bound.Comparison, "finish", capture)
    implementer.run_implementer(args)
    assert seen == [(implementer.records.sidecar(args.output, ".claude.stdout.log"), True)]
    assert record(args)["launch_comparison"]["run_record"]["status"] == "read"


def test_a_refs_comparison_without_its_record_is_held_unrecorded():
    comparison = object.__new__(implementer.launch_bound.Comparison)
    comparison.plan = [{"item": "refs:x", "path": "x", "method": "git-refs"}]
    comparison.before = {}

    class Window:
        def probe(self, *_args, **_kwargs):
            return 5.0

    result = implementer._finish_comparison(comparison, None, Window())
    assert result["status"] == "findings" and result["findings"][0]["id"] == "unrecorded"
    assert "refs comparison needs the run's record" in result["findings"][0]["reason"]


# --- The comparison's allowance ----------------------------------------------

@pytest.mark.parametrize("step", ["crediting", "store", "stream"])
def test_984_a_slow_comparison_step_still_writes_the_completed_record_with_the_return(
        job, monkeypatch, tmp_path, step):
    from allowance_fixture import Slow, check_expired
    args, _ = claude_job(job, monkeypatch)
    args.timeout_seconds = 600  # The refs reads go through the process-tree worker.
    slow = Slow(monkeypatch, tmp_path, seconds=3.0, branch=step == "stream")
    getattr(slow, "slow_" + step)()
    assert implementer.run_implementer(args) == 0
    logged = record(args)
    assert logged["outcome"] == "success" and args.output.read_bytes() == b"built"
    check_expired(slow, logged, step)


def test_984_after_a_ceiling_stop_a_slow_store_read_still_records_before_the_wait_ends(
        job, monkeypatch, tmp_path):
    import time
    from datetime import datetime, timedelta, timezone
    from allowance_fixture import Slow
    args, _ = claude_job(job, monkeypatch)
    args.timeout_seconds = 160  # A reserve whose eighth leaves the final write time.
    slow = Slow(monkeypatch, tmp_path, folders=2)
    store = implementer.records.default_record_root()
    launched = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    for index in range(500):
        (store / f"old-{index}.md.request.json").write_text(json.dumps(
            {"dispatch_id": f"{index:032x}", "root": str(tmp_path / "gone"), "launched_at": launched}))
        # Unfinished, so the walk skips them; last checkpointed long before this run.
        (store / f"old-{index}.md.run.json").write_text(json.dumps({"completed_at": None}))
    slow.slow_store(pause=0.05)  # More reading than will be left.
    raw = json.dumps({"type": "system", "subtype": "init", "session_id": FIXTURE_SESSION}).encode() + b"\n"

    def stopped(command, **kwargs):
        # The recipient ran nearly its whole window: a little more than the reserve is left, and
        # the walk is quick, so the comparing runs until the final write must begin.
        implementer.lifecycle.current_deadline().open_window(time.monotonic() - 148)
        raise subprocess.TimeoutExpired(command, kwargs["timeout"], output=raw, stderr=b"")

    monkeypatch.setattr(implementer, "run_process", stopped)
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    assert slow.deadline is not None, logged.get("launch_comparison")
    assert slow.written is not None and slow.written < slow.deadline.wait_end
    assert logged["completed_at"] and logged["lifecycle"] == "completed"
    assert logged["outcome"] == "interrupted" and logged["interruption_cause"] == "ceiling"
    comparison = logged["launch_comparison"]
    assert comparison["status"] == "findings"
    for item in slow.items:
        entry = slow.coverage(comparison, item)
        assert entry["status"] == "uncompared", entry
        assert "comparison allowance ran out" in entry["reason"]
        assert "the launch's recording window" in entry["reason"]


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
    import time
    import preflight
    with preflight.scope():
        with preflight.part("github"):
            time.sleep(delay)
        return preflight.write_handoff(path)


def test_978_request_record_split(job, tmp_path, monkeypatch):
    # The request record's split ends at its first write and nowhere else.
    # Each delay is bounded by clock readings within the one run, so the preparation's
    # own run-to-run variance cannot decide the result.
    import time
    args, scenario = job
    args.vendor = "claude"
    monkeypatch.setattr(implementer, "resolve_command",
        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    scenario.write_bytes(json.dumps({"claude": {"stdout": json.dumps(
        {"type": "result", "subtype": "success", "is_error": False, "session_id": FIXTURE_SESSION,
         "result": "built"})}}).encode())
    D, slack = 2.0, 0.02  # slack: the split's rounding to hundredths.
    seen = {}
    original_snapshot = implementer.lifecycle.content_snapshot
    original_before = implementer.launch_bound.Comparison.take_before
    original_run = implementer.run_process

    def snapshot(*a, **k):
        if "ii" not in seen:
            time.sleep(D)  # (ii): between launched_at's stamp and the write.
            seen["ii"] = time.monotonic()
        return original_snapshot(*a, **k)

    def before(self, seconds):
        seen["iii"] = time.monotonic()
        time.sleep(D)  # (iii): after the write, in the comparison.
        return original_before(self, seconds)

    def spawn(command, **kwargs):
        seen.setdefault("spawn", time.monotonic())
        return original_run(command, **kwargs)

    monkeypatch.setattr(implementer.lifecycle, "content_snapshot", snapshot)
    monkeypatch.setattr(implementer.launch_bound.Comparison, "take_before", before)
    monkeypatch.setattr(implementer, "run_process", spawn)
    args.preflight_input = entrance_handoff(tmp_path / "handoff.json", D)  # (i)
    started = json.loads(args.preflight_input.read_bytes())["started_monotonic"]
    implementer.run_implementer(args)
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    attempt = record(args)["attempts"][0]
    assert "write_bound" in request
    split = request["preflight"]
    assert_978_split(split, "request-record")
    assert_978_attempt(attempt)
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


def test_978_launcher_refusal_split_before_the_request_record(job, capsys):
    # An implementer that refuses before any request record prints the split from the call.
    import time
    import preflight
    args, _ = job
    handoff = args.dispatch.with_name("handoff.json")
    handoff.write_text(json.dumps({"schema_version": 1, "started_monotonic": time.monotonic() - 2.0,
                                   "parts": {"github": 2.0}, "read_route": {}}), encoding="utf-8")
    args.dispatch.write_bytes(b"   \n")
    assert implementer.main([
        "--dispatch", str(args.dispatch), "--root", str(args.root), "--work", "issue-592",
        "--stage", "build", "--vendor", "codex", "--settings-source", "fixture",
        "--settings-scope", "fixture", "--output", str(args.output), "--timeout-seconds", "60",
        "--model", "fixture-model", "--effort", "high", "--preflight-input", str(handoff),
    ]) == 1
    assert preflight.current() is None
    line = [line for line in capsys.readouterr().err.splitlines() if line.startswith("implementer: refusal ")]
    assert len(line) == 1, line
    refusal = json.loads(line[0][len("implementer: refusal "):])
    assert "dispatch is empty" in refusal["reason"]
    assert_978_split(refusal["preflight"], "handoff")
    assert refusal["preflight"]["total_seconds"] >= 2.0
    assert refusal["preflight"]["parts"]["github_seconds"] == 2.0
    assert not implementer.records.sidecar(args.output, ".request.json").exists()


# --- the stretch stage ------------------------------------------------------------------------

STRETCH_SESSION = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"


def stretch_job(job, monkeypatch, payload):
    args, scenario = job
    args.vendor, args.stage, args.work = "claude", "stretch", "o/r#5"
    args.holder_session_id, args.lineage_branch = "11111111-2222-4333-8444-555555555555", "tradecraft/5-ab"
    subprocess.run(["git", "init", "-q", "-b", args.lineage_branch, str(args.root)], check=True,
                   capture_output=True, stdin=subprocess.DEVNULL)
    monkeypatch.setattr(implementer, "resolve_command",
                        lambda *_: [sys.executable, str(LIB / "tests/seat_cli.py"), "claude", str(scenario)])
    monkeypatch.setattr(implementer, "new_session_id", lambda: STRETCH_SESSION)
    monkeypatch.setattr(implementer.cloud_build, "launch_route", lambda *_a: None)
    scenario.write_bytes(json.dumps({"claude": {"stdout": json.dumps(payload)}}).encode())
    return args


DENIED_SUCCESS = {"type": "result", "subtype": "success", "is_error": False,
                  "session_id": STRETCH_SESSION, "result": "Ready, after one refused call.",
                  "permission_denials": [{"tool_name": "Write", "reason": "denied"}]}


def test_a_stretch_turn_that_recovered_from_a_denial_stands_and_lists_it(job, monkeypatch):
    args = stretch_job(job, monkeypatch, DENIED_SUCCESS)
    assert implementer.run_implementer(args) == 0
    logged = record(args)
    assert logged["outcome"] == "success"
    assert implementer.records.sidecar(args.output, ".source.bin").read_bytes() == b"Ready, after one refused call."
    assert [entry["source"] for entry in logged["refusals"]] == ["permission-denial"]
    assert logged["refusals"][0]["denial"] == {"tool_name": "Write", "reason": "denied"}


def test_the_same_denial_still_fails_a_build(job, monkeypatch):
    args = stretch_job(job, monkeypatch, DENIED_SUCCESS)
    args.stage, args.work = "build", "issue-592"
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    assert logged["outcome"] == "error" and "refusals" not in logged
    assert not args.output.exists()


def test_stretch_refusals_gather_every_source_in_order(tmp_path):
    attempt = {"permission_denials": [{"tool_name": "Bash"}]}
    record_value = {"github_write_refusals": [{"tool": "Bash", "command": "gh issue comment 6",
                                               "reason": "refused", "at": "t"}],
                    "write_guard": {"refusals": [{"tool": "Write", "raw": "x", "canonical": "C:/x",
                                                  "reason": "outside"}], "unguarded": []}}
    log = tmp_path / "guard.jsonl"
    log.write_bytes(b"")
    implementer._stretch_refusals(record_value, attempt, Namespace(stretch_guard_log=log))
    # With no stream to place them, each stays its own entry, the bounds' reports first.
    assert [entry["sources"] for entry in record_value["refusals"]] == [
        ["github-write-bound"], ["file-write-guard"], ["permission-denial"]]
    assert "refusals_unknown" not in record_value


@pytest.mark.parametrize("damage", ["github", "guard"])
def test_an_unreadable_refusal_log_keeps_the_stretch_run_and_says_so(tmp_path, damage):
    record_value = {"github_write_refusals": [], "write_guard": {"refusals": [], "unguarded": []}}
    if damage == "github":
        record_value["github_write_refusals_unknown"] = "1 line(s) of the refusal log could not be read"
    log = tmp_path / ("missing.jsonl" if damage == "guard" else "guard.jsonl")
    if damage == "github":
        log.write_bytes(b"")
    implementer._stretch_refusals(record_value, {}, Namespace(stretch_guard_log=log))
    assert record_value["refusals_unknown"] is True


def test_a_stretch_recipient_is_named_and_a_build_is_not(job, monkeypatch):
    args = stretch_job(job, monkeypatch, {**DENIED_SUCCESS, "permission_denials": []})
    assert implementer.run_implementer(args) == 0
    seen_stretch = json.loads((args.root / "seen-claude.json").read_bytes())["stretch_variables"]
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    assert seen_stretch == {"TRADECRAFT_STRETCH_DISPATCH": request["dispatch_id"],
                            "TRADECRAFT_STRETCH_WORK": "o/r#5"}
    pointer = json.loads((Path.home() / ".tradecraft" / "dispatches" / "stretch-launches"
                          / f"{request['dispatch_id']}.json").read_bytes())
    assert pointer["work"] == "o/r#5" and pointer["session_id"] == STRETCH_SESSION
    build = stretch_job(job, monkeypatch, {**DENIED_SUCCESS, "permission_denials": []})
    build.stage, build.work = "build", "issue-592"
    build.output = build.output.with_name("build.md")
    assert implementer.run_implementer(build) == 0
    assert json.loads((build.root / "seen-claude.json").read_bytes())["stretch_variables"] == {}


CODEX_THREAD = "0199a213-81c0-7800-8aa1-bbab2a035a53"


def codex_stretch(job, monkeypatch, scenario_value, *, lease_seconds=None):
    """The real stretch launcher with the tests' stand-in Codex as its builder."""
    args, scenario = job
    args.vendor, args.stage, args.work = "codex", "stretch", "o/r#5"
    args.holder_session_id, args.lineage_branch = "11111111-2222-4333-8444-555555555555", "tradecraft/5-ab"
    subprocess.run(["git", "init", "-q", "-b", args.lineage_branch, str(args.root)], check=True,
                   capture_output=True, stdin=subprocess.DEVNULL)
    monkeypatch.setattr(implementer.cloud_build, "launch_route", lambda *_a: None)
    # The holder's session, inherited through the entrance, which a Codex builder's commands must not carry.
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", args.holder_session_id)
    configure(job, {"stdout": success_events(CODEX_THREAD), "message": "Ready.", **scenario_value})
    if lease_seconds is not None:
        metadata = args.root.parent / "lifecycle.json"
        metadata.write_bytes(json.dumps({"handoff": {"lease": implementer.lease.block(lease_seconds, 1.0)}}).encode())
        args.lifecycle_input = metadata
        args.timeout_seconds, args.lease_seconds = None, float(lease_seconds)
    return args


def test_1042_a_codex_stretch_runs_under_its_sandbox_reviewer_and_comparison(job, monkeypatch, tmp_path):
    other = tmp_path / "other checkout"
    other.mkdir()
    registry = Path.home() / ".tradecraft" / "implementation-worktrees.json"
    registry.parent.mkdir(parents=True)
    registry.write_bytes(json.dumps({"schema_version": 1, "worktrees": [
        {"active": True, "root": str(other), "repository": "o/r", "issue": 9, "branch": "tradecraft/9-cd"}]}).encode())
    args = codex_stretch(job, monkeypatch, {"steps": [
        {"command": "python -B write.py inside.txt", "write": str(job[0].root / "inside.txt")},
        {"command": "Set-Content outside.txt", "review": "approved", "write": str(other / "outside.txt")},
        {"command": "gh pr merge 5\ngh pr view 5", "review": "declined"}]})
    assert implementer.run_implementer(args) == 0
    request = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())
    logged = record(args)
    store = implementer.records.default_record_root()
    assert request["started_by"] == "launch" and request["requested"]["vendor"] == "codex"
    # C2: the one writable folder, named the same on the record, the command and the thread it started.
    forward = str(store).replace("\\", "/")
    assert request["sandbox"] == {"mode": "workspace-write", "writable_roots": [forward], "approver": "auto_review"}
    argv = seen(args)["argv"]
    roots = [argv[i + 1] for i, flag in enumerate(argv[:-1])
             if flag == "-c" and argv[i + 1].startswith("sandbox_workspace_write.writable_roots")]
    assert roots == ["sandbox_workspace_write.writable_roots=" + json.dumps([forward])] and "\\" not in roots[0]
    startup = next(r for r in seen(args)["requests"] if r["method"] == "thread/start")
    assert (startup["params"]["sandbox"], startup["params"]["approvalsReviewer"]) == ("workspace-write", "auto_review")
    # A stretch names itself to its builder, and the holder's session doesn't reach its commands.
    assert seen(args)["stretch_variables"] == {"TRADECRAFT_STRETCH_DISPATCH": request["dispatch_id"],
                                               "TRADECRAFT_STRETCH_WORK": "o/r#5"}
    pointer = json.loads((store / "stretch-launches" / f"{request['dispatch_id']}.json").read_bytes())
    assert (pointer["vendor"], pointer["session_id"]) == ("codex", CODEX_THREAD)
    # C10: the notice carries the lease, the reviewer and the GitHub sentence, and nothing of Claude's tools.
    notice = request["launch_controls"]["notice"]
    assert "request approval for that same step" in notice and "stop rule" in notice
    assert implementer.github_allowance.CODEX_UNCHECKED in notice and "A refused command fails" not in notice
    assert not any(word in notice for word in ("Bash timeout", "file-editing tools", "background work"))
    # C4(b, c): the comparison ran, and found the write outside the tree and not the one inside it.
    assert request["write_bound"]["file_tools"]["applies"] is False
    assert request["write_bound"]["comparison"]["coverage"]
    found = [entry["path"] for entry in logged["launch_comparison"]["findings"]]
    assert any(path.replace("\\", "/").endswith("outside.txt") for path in found), found
    assert not any(path.replace("\\", "/").endswith("inside.txt") for path in found), found
    # The pointer gains the thread's id after the first snapshot, and that write is the launcher's own.
    assert not any(entry["item"] == "own-pointer" for entry in logged["launch_comparison"]["findings"])
    # C5: its own GitHub calls went unchecked and its launched checks carry the hook.
    bound = logged["github_write_bound"]
    assert bound["command_check"]["status"] == "not-run" and bound["launched_checks"].startswith("checked")
    # C12: each reviewer decision the stream carried.
    assert [(d["status"], d["command"]) for d in logged["reviewer_decisions"]] == [
        ("approved", "Set-Content outside.txt"), ("declined", "gh pr merge 5")]


def test_1042_a_codex_builder_is_told_its_lease_only_where_it_has_one():
    allowance = implementer.github_allowance.allowance_for(
        "stretch", repository="o/r", branch="tradecraft/5-ab", pull_request=None, issue=5)
    leased = implementer.codex_stretch_notice(7200, allowance).decode()
    fixed = implementer.codex_stretch_notice(7200, allowance, leased=False).decode()
    assert "renews while you are healthy" in leased and "renews while you are healthy" not in fixed
    assert "stops you after 7200 seconds" in fixed
    for text in (leased, fixed):
        assert "`decisions`" in text and implementer.github_allowance.CODEX_UNCHECKED in text


def test_1042_a_codex_stretch_whose_lease_ended_is_stopped_by_its_launcher(job, monkeypatch):
    args = codex_stretch(job, monkeypatch, {"sleep": 90}, lease_seconds=600)
    begin = implementer.lease.Follower.begin

    def ended_at_start(follower):
        begin(follower)
        implementer.lease.write(follower.path, "end", "work off the brief", "holder")
    monkeypatch.setattr(implementer.lease.Follower, "begin", ended_at_start)
    implementer.run_implementer(args)
    logged = record(args)
    assert (logged["outcome"], logged["interruption_cause"]) == ("interrupted", "lease-ended")
    assert logged["lease_ended_reason"] == "work off the brief"


@pytest.mark.parametrize("change, reason", [
    ({"holder_session_id": None}, "--holder-session-id"),
    ({"lineage_branch": None}, "--lineage-branch"),
    ({"work": "issue-592"}, "owner/name#n"),
])
def test_a_stretch_launch_that_cannot_run_refuses_before_any_bundle(job, monkeypatch, change, reason):
    args = stretch_job(job, monkeypatch, DENIED_SUCCESS)
    for name, value in change.items():
        setattr(args, name, value)
    with pytest.raises(implementer.ImplementerError, match=re.escape(reason)):
        implementer.run_implementer(args)
    assert not args.output.parent.exists()


def test_a_stretch_launch_for_a_cloud_repository_refuses_before_any_bundle(job, monkeypatch):
    args = stretch_job(job, monkeypatch, DENIED_SUCCESS)
    monkeypatch.setattr(implementer.cloud_build, "launch_route",
                        lambda stage, resume, work: ({"routine": "x"}, "record", None))
    with pytest.raises(implementer.ImplementerError, match="cloud builds keep the relay route"):
        implementer.run_implementer(args)
    assert not args.output.parent.exists()


@pytest.mark.parametrize("state, variable", [("held", None), ("none", "a" * 32)])
def test_a_builder_launches_no_implementer(job, monkeypatch, state, variable):
    args, _ = job
    monkeypatch.setattr(implementer.launch_tree, "stretch_holding",
                        lambda store: implementer.launch_tree.Holding(state, {"dispatch_id": "a" * 32}))
    if variable:
        monkeypatch.setenv("TRADECRAFT_STRETCH_DISPATCH", variable)
    with pytest.raises(implementer.ImplementerError, match="a builder launches no implementer"):
        implementer.run_implementer(args)
    assert not args.output.parent.exists()


def refused_stream(outside, *, unguarded=False):
    """A stretch turn refused a GitHub write, then a file write, then a tool, and finished anyway.

    The call writes its path with forward slashes, as a session does; the guard logs the resolved one.
    """
    written = outside.replace("\\", "/")
    events = [
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "gh issue comment 6 --body x"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_1", "is_error": True}]}},
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "toolu_2", "name": "Write", "input": {"file_path": written}}]}},
        {"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "toolu_2", "is_error": not unguarded}]}},
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "toolu_3", "name": "WebFetch", "input": {"url": "https://example.com"}}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_3", "is_error": True}]}},
        {"type": "result", "subtype": "success", "is_error": False, "session_id": STRETCH_SESSION,
         "result": "Ready, after three refusals.",
         "permission_denials": [{"tool_name": "Bash", "tool_use_id": "toolu_1"},
                                {"tool_name": "Write", "tool_use_id": "toolu_2"},
                                {"tool_name": "WebFetch", "tool_use_id": "toolu_3"}]},
    ]
    return "\n".join(json.dumps(event) for event in events)


@pytest.mark.parametrize("stage", ["stretch", "build"])
def test_1011_three_refused_calls_are_three_entries_in_stream_order(job, tmp_path, monkeypatch, stage):
    args = stretch_job(job, monkeypatch, {})
    outside = str(tmp_path / "home" / ".claude" / "settings.json")
    if stage == "build":
        args.stage, args.work = "build", "issue-592"
    args.scenario = job[1]
    job[1].write_bytes(json.dumps({"claude": {
        "stdout": refused_stream(outside),
        "guard_decisions": [{"tool": "Write", "raw": outside, "canonical": outside,
                             "decision": "deny", "reason": "launch write bound: outside"}],
        "github_decisions": [{"tool": "Bash", "command": "gh issue comment 6 --body x", "decision": "deny",
                              "reason": "a comment on o/r#6"}]}}).encode())
    code = implementer.run_implementer(args)
    logged = record(args)
    if stage == "build":
        assert code == 1 and logged["outcome"] == "error" and not args.output.exists()
        return
    assert code == 0 and logged["outcome"] == "success"
    assert implementer.records.sidecar(args.output, ".source.bin").read_bytes() == b"Ready, after three refusals."
    assert [entry["sources"] for entry in logged["refusals"]] == [
        ["github-write-bound", "permission-denial"], ["file-write-guard", "permission-denial"],
        ["permission-denial"]]


def test_1011_an_unguarded_completed_call_still_fails_a_stretch(job, tmp_path, monkeypatch):
    args = stretch_job(job, monkeypatch, {})
    outside = str(tmp_path / "home" / ".claude" / "settings.json")
    job[1].write_bytes(json.dumps({"claude": {"stdout": refused_stream(outside, unguarded=True),
                                              "guard_decisions": []}}).encode())
    assert implementer.run_implementer(args) == 1
    logged = record(args)
    assert logged["outcome"] == "error"
    assert "write bound unproved: Write" in logged["attempts"][0]["reason"]


def test_1011_one_command_refused_twice_is_two_entries(tmp_path):
    command = "gh issue comment 6 --body x"
    stream = "\n".join(json.dumps(event) for event in [
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": f"toolu_{n}", "name": "Bash", "input": {"command": command}}]}}
        for n in (1, 2)])
    refusal = {"tool": "Bash", "command": command, "reason": "a comment on o/r#6", "at": "t"}
    record_value = {"github_write_refusals": [refusal, dict(refusal)],
                    "write_guard": {"refusals": [], "unguarded": []}}
    attempt = {"permission_denials": [{"tool_name": "Bash", "tool_use_id": "toolu_1"},
                                      {"tool_name": "Bash", "tool_use_id": "toolu_2"}]}
    log = tmp_path / "guard.jsonl"
    log.write_bytes(b"")
    implementer._stretch_refusals(record_value, attempt,
                                  Namespace(stretch_guard_log=log, stretch_stream=stream.encode()))
    assert [entry["sources"] for entry in record_value["refusals"]] == [
        ["github-write-bound", "permission-denial"], ["github-write-bound", "permission-denial"]]


def test_1011_a_refusal_placed_by_its_text_goes_to_the_denied_call(tmp_path):
    path = "D:/outside/notes.txt"
    stream = "\n".join(json.dumps(event) for event in [
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": f"cat {path}"}}]}},
        {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "toolu_2", "name": "Write",
             "input": {"file_path": path, "content": "x"}}]}}])
    record_value = {"github_write_refusals": [], "write_guard": {"refusals": [
        {"tool": "Write", "raw": path, "canonical": "D:\\outside\\notes.txt", "reason": "outside"}],
        "unguarded": []}}
    attempt = {"permission_denials": [{"tool_name": "Write", "tool_use_id": "toolu_2"}]}
    log = tmp_path / "guard.jsonl"
    log.write_bytes(b"")
    implementer._stretch_refusals(record_value, attempt,
                                  Namespace(stretch_guard_log=log, stretch_stream=stream.encode()))
    [entry] = record_value["refusals"]
    assert entry["sources"] == ["file-write-guard", "permission-denial"]
    assert entry["denial"]["tool_use_id"] == "toolu_2"


def _placed(tmp_path, calls, guard, denied):
    stream = "\n".join(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": f"toolu_{n}", "name": name, "input": value}]}})
        for n, (name, value) in enumerate(calls, 1))
    record_value = {"github_write_refusals": [], "write_guard": {"refusals": guard, "unguarded": []}}
    attempt = {"permission_denials": [{"tool_name": "Write", "tool_use_id": f"toolu_{n}"} for n in denied]}
    log = tmp_path / "guard.jsonl"
    log.write_bytes(b"")
    implementer._stretch_refusals(record_value, attempt,
                                  Namespace(stretch_guard_log=log, stretch_stream=stream.encode()))
    return [(entry["sources"], (entry.get("denial") or {}).get("tool_use_id"))
            for entry in record_value["refusals"]]


def test_1011_a_refusal_placed_by_its_text_prefers_the_call_it_names_exactly(tmp_path):
    calls = [("Write", {"file_path": "D:/w/a.py", "content": "x"}),
             ("Write", {"file_path": "D:/w/a.py.bak", "content": "x"})]
    guard = [{"tool": "Write", "raw": "D:/w/a.py", "canonical": "D:\\w\\a.py", "reason": "outside"}]
    # Claude denied only the second call; the guard's refusal is the first call's, so two entries.
    assert _placed(tmp_path, calls, guard, [2]) == [(["file-write-guard"], None),
                                                    (["permission-denial"], "toolu_2")]


def test_1011_a_refusal_whose_text_ties_two_different_calls_stays_unplaced(tmp_path):
    calls = [("Bash", {"command": "cat D:/w/a.py one"}), ("Bash", {"command": "cat D:/w/a.py two"})]
    guard = [{"tool": "Bash", "raw": "D:/w/a.py", "canonical": "D:\\w\\a.py", "reason": "outside"}]
    assert _placed(tmp_path, calls, guard, []) == [(["file-write-guard"], None)]


def test_1011_a_stretch_launch_refuses_a_branch_its_root_has_not_checked_out(job, monkeypatch):
    args = stretch_job(job, monkeypatch, DENIED_SUCCESS)
    args.lineage_branch = "tradecraft/6-other"
    with pytest.raises(implementer.ImplementerError, match="is not the branch checked out"):
        implementer.run_implementer(args)
    assert not implementer.records.sidecar(args.output, ".request.json").exists()


def test_1011_a_stretch_launch_is_told_its_refusals_are_recorded_and_others_keep_their_text():
    from dispatch_lifecycle import claude_write_bound_notice
    other = claude_write_bound_notice("R", "S").decode()
    stretch = claude_write_bound_notice("R", "S", stretch=True).decode()
    assert "a write anywhere else is refused, names the path and fails this turn." in other
    assert "the refusal is recorded and the turn goes on" in stretch and "fails this turn" in stretch
    assert "completed with no guard decision" in stretch
    assert other.replace("a write anywhere else is refused, names the path and fails this turn",
                         __import__("dispatch_lifecycle").STRETCH_REFUSAL) == stretch
    assert "a refused call fails this turn" in implementer.LAUNCH_HELPER_RULE
    assert "a refused call fails this turn" not in implementer.STRETCH_HELPER_RULE
    assert "in this stretch launch the turn goes on" in implementer.STRETCH_HELPER_RULE


@pytest.mark.parametrize("registered, refused", [
    ({"repository": "o/r", "issue": 6, "branch": "tradecraft/5-ab"}, True),
    ({"repository": "o/r", "issue": 5, "branch": "tradecraft/5-other"}, True),
    ({"repository": "o/elsewhere", "issue": 5, "branch": "tradecraft/5-ab"}, True),
    ({"repository": "O/R", "issue": 5, "branch": "tradecraft/5-ab"}, False),
])
def test_1011_a_registered_root_launches_a_stretch_only_for_its_own_work(job, monkeypatch, registered, refused):
    args = stretch_job(job, monkeypatch, DENIED_SUCCESS)
    registry = implementer.launch_bound.registry_path(Path.home())
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.write_text(json.dumps({"schema_version": 1, "worktrees": [
        {"root": str(args.root), "active": True, **registered}]}), encoding="utf-8")
    if refused:
        with pytest.raises(implementer.ImplementerError, match="is registered to"):
            implementer.run_implementer(args)
        assert not implementer.records.sidecar(args.output, ".request.json").exists()
    else:
        implementer._require_own_registration(Path(args.root).resolve(), args.work, args.lineage_branch)


def test_1011_one_command_refused_twice_with_different_descriptions_is_two_placed_entries(tmp_path):
    command = "gh issue comment 1 --repo o/elsewhere --body x"
    stream = "\n".join(json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": f"toolu_{n}", "name": "Bash",
         "input": {"command": command, "description": description}}]}})
        for n, description in ((1, "Comment on another repository"), (2, "Allowed read"),
                               (3, "Try the comment again")))
    stream = stream.replace('"command": "gh issue comment 1 --repo o/elsewhere --body x", '
                            '"description": "Allowed read"', '"command": "git status", "description": "Allowed read"')
    refusal = {"tool": "Bash", "command": command, "reason": "a comment on o/elsewhere#1", "at": "t"}
    record_value = {"github_write_refusals": [refusal, dict(refusal)],
                    "write_guard": {"refusals": [], "unguarded": []}}
    attempt = {"permission_denials": [{"tool_name": "Bash", "tool_use_id": "toolu_1"},
                                      {"tool_name": "Bash", "tool_use_id": "toolu_3"}]}
    log = tmp_path / "guard.jsonl"
    log.write_bytes(b"")
    implementer._stretch_refusals(record_value, attempt,
                                  Namespace(stretch_guard_log=log, stretch_stream=stream.encode()))
    assert [(entry["sources"], entry["denial"]["tool_use_id"]) for entry in record_value["refusals"]] == [
        (["github-write-bound", "permission-denial"], "toolu_1"),
        (["github-write-bound", "permission-denial"], "toolu_3")]


def _hook(script, config, payload):
    """Run a launch's own PreToolUse hook once, as the runtime does, so it writes its own log line."""
    path = config["log"] + ".config.json"
    Path(path).write_text(json.dumps(config), encoding="utf-8")
    flags = ["--hook"] if script == "github_write_guard.py" else []
    subprocess.run([sys.executable, str(LIB / script), *flags, "--config", path],
                   input=json.dumps(payload).encode(), capture_output=True, timeout=60, check=True)
    return json.loads(Path(config["log"]).read_bytes().splitlines()[-1])["at"]


def _logged_refusals(tmp_path, stream, calls, denials):
    """Each call goes through the hook that judges it; the launcher reads both logs as it does after a run."""
    root = tmp_path / "tree"
    root.mkdir(exist_ok=True)
    github_log, file_log = tmp_path / "github.jsonl", tmp_path / "guard.jsonl"
    github_log.write_bytes(b"")
    file_log.write_bytes(b"")
    github = implementer.github_allowance._config(
        implementer.github_allowance.allowance_for("none", repository="o/r", branch=None, pull_request=None),
        scope="build", root=root, log=github_log, child_settings=tmp_path / "child.json")
    guard = implementer.launch_bound.guard_config(root, STRETCH_SESSION, dict(os.environ), file_log, [])
    times = [_hook("github_write_guard.py" if tool == "Bash" else "tree_write_guard.py",
                   github if tool == "Bash" else guard,
                   {"tool_name": tool, "tool_input": tool_input, "cwd": str(root), "session_id": "s",
                    **({"tool_use_id": identity} if identity else {})})
             for tool, tool_input, identity in calls]
    record_value = {}
    implementer.github_allowance.record_refusals(record_value, github_log)
    record_value["write_guard"], _ = implementer.launch_bound.guard_outcome(stream, file_log)
    implementer._stretch_refusals(record_value, {"permission_denials": denials},
                                  Namespace(stretch_guard_log=file_log, stretch_stream=stream))
    return record_value["refusals"], times


def test_1011_each_refusal_carries_the_time_its_source_logged_and_a_denial_alone_none(tmp_path):
    outside = str(tmp_path / "outside" / "settings.json")
    stream = refused_stream(outside).encode()
    refusals, (github_at, file_at) = _logged_refusals(tmp_path, stream, [
        ("Bash", {"command": "gh issue comment 6 --body x"}, "toolu_1"),
        ("Write", {"file_path": outside.replace("\\", "/")}, "toolu_2")],
        [{"tool_name": "Bash", "tool_use_id": "toolu_1"}, {"tool_name": "Write", "tool_use_id": "toolu_2"},
         {"tool_name": "WebFetch", "tool_use_id": "toolu_3"}])
    assert [(entry["sources"], entry["at"]) for entry in refusals] == [
        (["github-write-bound", "permission-denial"], github_at),
        (["file-write-guard", "permission-denial"], file_at), (["permission-denial"], None)]
    for at in (github_at, file_at):
        assert datetime.fromisoformat(at).utcoffset() == timedelta(0)


def test_1011_a_call_two_sources_refused_takes_the_earlier_time_whichever_reported_first(tmp_path):
    outside = (tmp_path / "outside" / "body.md").as_posix()
    command = f"gh issue comment 6 --body-file {outside}"
    stream = json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": command}}]}}).encode()
    # The file guard decides first, but the GitHub bound's report is listed first.
    refusals, (file_at, github_at) = _logged_refusals(tmp_path, stream, [
        ("Write", {"file_path": outside}, None), ("Bash", {"command": command}, None)],
        [{"tool_name": "Bash", "tool_use_id": "toolu_1"}])
    assert file_at < github_at
    [entry] = refusals
    assert entry["sources"] == ["github-write-bound", "file-write-guard", "permission-denial"]
    assert entry["at"] == file_at


@pytest.mark.parametrize("flag, source", [([], "default"), (["--limit-declared"], "declared")])
def test_1011_the_launcher_names_a_limit_its_holder_declared(monkeypatch, flag, source):
    args = implementer.parser().parse_args(["--dispatch", "d", "--root", ".", "--stage", "stretch", "--work", "o/r#5",
                                            "--settings-source", "s", "--settings-scope", "implementer",
                                            "--timeout-seconds", "30000", *flag])
    seen = []
    monkeypatch.setattr(implementer.cap_declaration, "launcher_run", lambda _a, deadline, *_r: seen.append(deadline))
    implementer.run_implementer(args)
    deadline = seen[0]
    deadline.called_epoch = 0.0
    assert implementer.lifecycle.window_line(deadline)["limit_source"] == source


def test_1011_a_stretch_that_recovered_from_refusals_reaches_the_final_pass_with_them(job, tmp_path, monkeypatch):
    import work
    from test_route import HEAD, PLANNED, RULES, fixture, post, readiness_record, with_pull_request
    args = stretch_job(job, monkeypatch, {})
    outside = str(tmp_path / "home" / ".claude" / "settings.json")
    job[1].write_bytes(json.dumps({"claude": {
        "stdout": refused_stream(outside),
        "guard_decisions": [{"tool": "Write", "raw": outside, "canonical": outside,
                             "decision": "deny", "reason": "launch write bound: outside"}],
        "github_decisions": [{"tool": "Bash", "command": "gh issue comment 6 --body x", "decision": "deny",
                              "reason": "a comment on o/r#6"}]}}).encode())
    assert implementer.run_implementer(args) == 0 and record(args)["outcome"] == "success"
    dispatch_id = json.loads(implementer.records.sidecar(args.output, ".request.json").read_bytes())["dispatch_id"]
    state = with_pull_request(fixture(tmp_path / "issue", *PLANNED))
    state.record_root, state.pr["draft"] = args.output.parent, False
    state.floor_public = {"outcome": "ci-met", "head": HEAD}
    # This test is of the refusals, so the cold reading and reach, read from Git history, stand clear.
    monkeypatch.setattr(work, "_cold_reading_decision", lambda *_a: None)
    monkeypatch.setattr(work, "_evaluate_reach", lambda checked: setattr(checked, "reach", {"state": "not-due"}))
    post(state, readiness_record(dispatch_id), 30)
    made = work.decide(state, RULES)
    assert made.stage == "final-pass" and json.loads(made.detail)["record"] is not None
    assert [entry["command"] for entry in work._github_write_report(state)["refusals"]] == [
        "gh issue comment 6 --body x"]
