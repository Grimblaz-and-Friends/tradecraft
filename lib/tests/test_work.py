from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime
import hashlib
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

import pytest

LIB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LIB))
import work
from window_fixture import PastWindow
import launch_settings
import connected_review
import raw_output
import build_reach
import cold_draft

# The most programs each named test may start.
PROGRAM_STARTS = {
    "test_holder_artifact_dispatch_recovers_unusable_prior_source_byte_for_byte": 30,
    "TestBuildReach::test_C1_C4_PR_own_history_rename_prune_and_base_line_account": 288,
    "TestBuildReach::test_C3_C5_actual_endpoints_refuse_then_accept_complete_accounts": 213,
    "TestBuildReach::test_C5_no_flag_control_and_already_ready_repair": 128,
    "TestBuildReach::test_C1_C5_routing_flags_on_every_lane_and_clear_control": 110,
    "TestBuildReach::test_C3_complete_inventory_uses_target_not_successful_delivery": 68,
    "TestBuildReach::test_C3_older_launched_failure_keeps_removals_after_successful_repair": 134,
    "TestBuildReach::test_C3_attributed_incomplete_stage_stays_visible_and_has_superset_route": 78,
    "TestBuildReach::test_repair_872_marker_only_sessions_remain_visible_beside_retained_bundles": 186,
    "TestBuildReach::test_repair_872_native_session_match_does_not_invent_a_missing_turn": 39,
    "TestBuildReach::test_C3_authorized_unmatched_session_after_a_retained_return_is_visible": 171,
    "TestBuildReach::test_third_4192950010_adopted_path_keeps_every_PR_turn": 135,
    "TestBuildReach::test_third_4192950019_own_session_cannot_hide_an_unselected_bundle": 110,
    "TestBuildReach::test_third_4192950026_returned_failure_is_not_pending": 519,
    "TestBuildReach::test_third_4192950030_duplicate_registry_rows_do_not_affect_reach": 110,
    "TestBuildReach::test_third_4192950035_removed_recipient_root_uses_holder_objects": 112,
    "TestBuildReach::test_third_4192950042_another_holder_checkout_keeps_PR_reach": 112,
    "TestBuildReach::test_repair_872_second_sessions_are_scoped_by_their_retained_lineage": 156,
    "TestBuildReach::test_repair_872_second_older_orphan_is_settleable_after_a_return": 164,
    "TestBuildReach::test_repair_872_second_latest_orphan_has_a_reach_settlement": 110,
    "TestBuildReach::test_repair_872_second_malformed_older_request_is_visible_and_settleable": 134,
    "TestBuildReach::test_repair_872_second_unexpected_reach_failure_is_a_report": 120,
    "TestBuildReach::test_repair_872_second_run_error_keeps_original_failure_when_reach_fails": 59,
    "TestBuildReach::test_repair_872_stopped_turn_is_settleable_after_completed_resume": 283,
    "TestBuildReach::test_repair_872_completed_successor_does_not_discharge_unresolved_recovery": 47,
    "TestBuildReach::test_C3_siblings_released_lineage_and_observed_missing_inventory": 100,
    "TestBuildReach::test_C4_marker_provenance_and_head_claims": 62,
    "TestBuildReach::test_C6_reach_never_changes_term_delivery_or_whole_change_reading": 51,
    "TestBuildReach::test_C6_reach_does_not_supply_holder_reading_reopen_artifact_or_erase_amendment": 157,
    "TestBuildReach::test_C5_head_movement_before_effects_requires_recollection": 47,
    "TestBuildReach::test_C5_new_turn_evidence_before_ready_effect_is_recollected": 91,
    "TestBuildReach::test_C1_report_remains_visible_on_earlier_floor_route": 55,
    "TestBuildReach::test_C1_exception_report_preserves_reach_without_raw_output": 39,
    "TestBuildReach::test_C6_proof_wire_is_identical_before_and_after_reach_account": 47,
    "TestGoverningTerms::test_C1_record_precedes_every_downstream_route": 10,
    "TestGoverningTerms::test_repair_866_owner_row_ruling_overrides_only_its_affirmed_row": 6,
    "TestGoverningTerms::test_repair_866_unlaunched_first_builder_stays_fresh": 27,
    "TestGoverningTerms::test_repair_866_completed_failure_neither_delivers_nor_undoes_delivery": 22,
    "TestGoverningTerms::test_repair_866_failed_later_attempt_keeps_recovery_refusals": 14,
    "TestGoverningTerms::test_repair_866_successful_floor_after_failed_repair_preserves_build_delivery": 14,
    "TestGoverningTerms::test_repair_866_named_merged_build_is_fresh_and_requires_release": 21,
    "TestGoverningTerms::test_repair_866_unmerged_named_build_contains_discovery_error": 6,
    "TestGoverningTerms::test_repair_866_ambiguous_registrations_need_holder_instalment": 10,
    "TestGoverningTerms::test_repair_866_named_build_reports_unreadable_discovery_without_launch": 13,
    "TestGoverningTerms::test_repair_866_unreadable_registry_returns_to_holder": 6,
    "TestGoverningTerms::test_repair_866_lane_changes_require_affirmed_brief_and_newly_owed_artifact": 12,
    "TestGoverningTerms::test_second_look_866_pre_spawn_failure_does_not_change_delivery": 14,
    "TestGoverningTerms::test_second_look_866_delivery_without_session_is_separate_from_resume": 33,
    "TestGoverningTerms::test_second_look_866_floor_without_session_preserves_prior_delivery": 14,
    "TestGoverningTerms::test_second_look_866_sessionless_delivery_still_needs_attribution": 10,
    "TestGoverningTerms::test_second_look_866_launched_failure_keeps_recovery_its_own_route": 20,
    "TestGoverningTerms::test_887_refused_turn_resumes_its_session_like_a_stopped_run": 20,
    "TestGoverningTerms::test_second_look_866_released_stopped_bundle_does_not_own_successor": 9,
    "TestGoverningTerms::test_second_look_866_released_lineage_cannot_prevent_fresh_build": 17,
    "TestGoverningTerms::test_fourth_reading_866_released_PR_delivered_terms_retain_handoff": 36,
    "TestGoverningTerms::test_fourth_reading_866_released_PR_unbuilt_terms_require_adopt_before_resume": 32,
    "TestGoverningTerms::test_fourth_reading_866_released_PR_without_bundles_retains_handoff": 20,
    "TestGoverningTerms::test_fourth_reading_866_released_PR_does_not_count_a_proved_sibling": 17,
    "TestGoverningTerms::test_second_look_866_detail_names_only_the_pending_step": 25,
    "TestGoverningTerms::test_C2_request_completion_and_missing_snapshot_cannot_clear_terms": 16,
    "TestGoverningTerms::test_C2_floor_receives_terms_but_only_build_or_repair_clears": 18,
    "TestGoverningTerms::test_C3_no_PR_named_build_resumes_registered_builder_with_current_prompt": 42,
    "TestGoverningTerms::test_C3_first_attempt_that_launched_nobody_retries_fresh_in_registered_tree": 27,
    "TestGoverningTerms::test_C4_first_attempt_retry_requires_proof_that_no_builder_launched": 14,
    "TestGoverningTerms::test_C4_unproved_comparison_names_record_and_owes_resume": 10,
    "TestGoverningTerms::test_C4_legacy_launch_proves_staleness_but_explicit_resume_replaces_unknown": 22,
    "TestGoverningTerms::test_C4_marker_and_file_timestamp_do_not_certify_terms_or_create_a_fresh_builder": 10,
    "TestGoverningTerms::test_C2_holder_dispatch_boundary_retains_its_content_responsibility": 14,
    "TestGoverningTerms::test_C4_newer_unfinished_attempt_cannot_hide_behind_older_success": 10,
    "TestGoverningTerms::test_C5_excluded_readings_do_not_trigger": 10,
    "TestGoverningTerms::test_C5_all_amendments_survive_no_amendment_and_later_instalment": 14,
    "TestGoverningTerms::test_C5_mechanical_reading_is_omitted_and_does_not_trigger": 10,
    "TestGoverningTerms::test_C5_effective_settlement_migration_counts_intervening_amendment": 10,
    "TestGoverningTerms::test_C9_876_repeated_reference_corrections_feed_actual_delivery_comparison": 28,
    "TestGoverningTerms::test_C4_counted_reading_without_timestamp_returns_to_holder": 10,
    "TestGoverningTerms::test_C4_proved_sibling_cannot_clear_selected_builder_terms": 10,
    "TestGoverningTerms::test_C6_reading_preserves_settlement_while_rebrief_keeps_artifact_prerequisites": 12,
    "TestGoverningTerms::test_C7_direct_handoff_blocks_stale_or_unknown_green_head": 21,
    "TestGoverningTerms::test_C7_current_terms_retain_gate_and_departure_contract": 10,
    "test_release_report_manual_followup_command_records_despite_unusable_journal": 1,
    "test_run_reads_the_work_configuration_from_root": 2,
    "test_ordinary_entrance_is_repeatable_and_never_sweeps_or_executes": 4,
    "test_adopter_default_uses_its_product_policy_without_lib": 2,
    "test_adopter_selected_policy_supplies_version_declaration": 2,
    "test_missing_default_names_repository_policy_without_fallback": 4,
    "test_explicit_setup_override_replaces_absent_default": 2,
    "test_invalid_override_does_not_fall_back_to_valid_default": 1,
    "test_override_uses_holder_root_from_conflicting_working_directory": 2,
    "test_override_expands_home_before_rooting_relative_paths": 2,
    "test_explicit_cold_seat_prompt_carries_artifact_brief_and_check_contract": 2,
    "test_historical_native_instance_uses_exact_floor_and_last_pre_marker_request": 10,
    "test_use_producer_vendor_accepts_later_commit_or_merge_descendant": 17,
    "test_use_producer_vendor_follows_a_squash_merge_through_the_pr_head": 21,
    "test_use_producer_vendor_stays_with_its_pull_request_branch": 8,
    "test_execute_proof_records_lane_or_path_reason_without_a_compatibility_line": 30,
    "test_policy_snapshot_hashes_committed_blobs_across_checkout_line_endings": 17,
    "test_policy_snapshot_preserves_committed_crlf_bytes": 15,
    "test_default_proof_names_and_hashes_committed_repository_policy": 43,
    "test_dirty_tracked_policy_refuses_proof_before_any_github_request": 23,
    "test_untracked_policy_refuses_proof_before_any_github_request": 14,
    "test_gitignored_policy_refuses_proof_before_any_github_request": 10,
    "test_absent_optional_work_configuration_keeps_unavailable_source": 12,
    "test_policy_snapshot_ignores_unrelated_dirty_files_and_refuses_outside_policy": 19,
    "test_run_refuses_root_below_the_repository_top_level": 7,
    "test_ordinary_read_uses_worktree_policy_while_reporting_dirtiness": 15,
    "test_ordinary_read_keeps_uncommitted_work_configuration": 15,
    "test_dirty_use_policy_does_not_change_proof_freshness_composition": 23,
    "test_policy_change_between_composition_and_publication_refuses_before_write": 20,
    "test_policy_change_during_publication_reports_the_posted_earlier_state": 28,
    "test_919_C1_C5_launch_plan_names_the_proved_author_and_a_fresh_holder_copy": 6,
    "test_919_C12_cold_input_is_unchanged_and_the_revision_names_its_sources": 4,
    "test_public_artifact_repeat_resumes_failed_author_in_a_new_bundle": 232,
    "test_codex_lineage_requires_machine_trigger_and_honors_matching_override": 28,
    "test_codex_to_claude_handover_reserves_once_and_stays_claude_after_flip": 103,
    "test_incomplete_handover_keeps_its_replacement_session": 32,
    "test_unavailable_claude_does_not_reserve_handover_before_a_retry": 11,
    "test_use_handoff_names_registered_implementation_root_and_revision": 22,
    "test_use_handoff_migrates_legacy_registration_and_names_the_proof_gap": 26,
    "test_run_use_launches_only_with_the_holder_job_and_validated_tree": 63,
    "test_tree_revision_and_run_use_need_no_registration": 79,
    "test_run_use_refuses_recomputed_metadata_for_an_unlanded_commit": 55,
    "test_tree_revision_refuses_an_unlanded_commit_before_creating_output": 30,
    "test_a_registered_tree_keeps_only_itself_in_its_folder_and_its_record_in_the_entrances_records": 68,
    "test_tree_refuses_a_folder_holding_the_entrances_records_or_one_inside_them": 24,
    "test_run_use_refuses_an_edited_record_or_one_naming_another_tree": 85,
    "test_run_use_refuses_a_tree_with_a_record_beside_it_naming_the_file_and_the_rebuild": 54,
    "test_run_use_refuses_a_tree_whose_folder_holds_a_sibling_trees_former_record": 60,
    "test_tree_refuses_to_rebuild_beside_the_entrances_former_record_until_it_is_removed": 74,
    "test_run_use_launches_with_a_job_fixture_and_a_second_tree_beside_the_tree": 99,
    "test_judging_root_is_empty_detached_and_removes_it_afterward": 20,
    "test_power_user_commands_run_one_named_stage": 15,
    "test_power_user_use_is_an_explicit_named_stage": 2,
    "test_raw_output_refuses_both_endpoints_before_every_effect": 16,
    "test_raw_output_refuses_on_every_review_lane": 16,
    "test_raw_output_deletions_unrelated_changes_and_mixed_changes": 32,
    "test_raw_output_unverifiable_inventory_never_authorizes_effects": 16,
    "test_raw_output_absent_and_empty_skip_inventory_validation": 32,
    "test_raw_output_pagination_names_every_match": 16,
    "test_raw_output_proof_rechecks_fresh_head_before_composition": 16,
    "test_raw_output_readiness_uses_and_snapshots_selected_checkout_policy": 15,
    "test_raw_output_malformed_required_policy_never_reports_absence": 1,
    "test_raw_output_declared_proof_keeps_existing_schema_rendering_and_blob_digest": 33,
    "test_raw_output_registration_and_tree_report_without_new_policy_prerequisites": 1,
    "test_raw_output_ordinary_freshness_skips_composition_and_cached_completion": 17,
    "test_raw_output_freshness_keeps_both_policy_views": 17,
    "test_raw_output_named_endpoint_exception_keeps_report_context": 2,
    "test_raw_output_inventory_failure_refuses_ready_use_and_panel_routing": 24,
    "test_raw_output_inventory_failure_preserves_every_policy_proof_refusal": 16,
    "test_raw_output_inventory_failure_reports_unverifiable_for_every_policy": 17,
    "test_raw_output_summary_can_reproduce_a_committed_inventory_after_discard": 6,
    "test_registry_write_is_atomic_shape_and_canonical": 2,
    "test_fresh_build_creates_and_reuses_a_branch_worktree_without_touching_holder": 53,
    "test_later_dispatch_refuses_when_the_registered_tree_changes_branch": 20,
    "test_build_missing_brief_refuses_before_registry_worktree_or_remote_mutation": 6,
    "test_build_missing_holder_dispatch_refuses_before_root_mutation": 3,
    "test_failed_initial_publication_is_retried_and_verified_before_launch": 36,
    "test_artifact_resume_keeps_pull_request_identity_after_copy_selection": 3,
    "test_post_build_stages_keep_registered_root_while_artifact_uses_holder_copy": 65,
    "test_current_root_evidence_refuses_every_invalid_class": 35,
    "test_legacy_registration_migrates_before_dispatch_and_names_the_proof_gap": 35,
    "test_legacy_migration_refuses_holder_root_and_names_adopt": 6,
    "test_legacy_migration_refuses_unproved_shapes_without_rewriting_registry": 24,
    "test_legacy_migration_write_failure_refuses_dispatch_without_changing_registry": 25,
    "test_release_command_sweeps_first_and_never_dispatches": 1,
    "test_adopt_command_recovers_a_released_tree_without_dispatching_or_moving_it": 31,
    "test_adopt_accepts_a_non_entrance_branch": 24,
    "test_adopt_refuses_another_issues_entrance_branch_without_changing_registry": 21,
    "test_adopt_requires_an_instalment_when_named_registrations_exist": 21,
    "test_adopt_refuses_unproved_trees_without_changing_registry": 25,
    "test_run_planning_root_failure_retains_structured_refusal": 4,
    "test_named_stage_report_uses_named_role_not_recommendation": 2,
    "test_changed_handover_identity_refuses_before_recipient": 7,
    "test_983_a_stage_called_while_kept_warm_launches_as_without": 6,
    "test_983_a_launch_that_raises_discards_its_pending_keep_warm": 3,
    "test_1011_a_builders_whole_proof_stage_writes_only_to_its_own_change": 30,
    "test_1011_a_builders_proof_and_ready_reviewers_leave_its_launch_comparison_clean": 34,
}


REAL_GOVERNING_TERMS = work._governing_terms_decision


# Synthetic entrance policy: these fixtures do not load a repository's rules.
RULES = {
    "schema_version": 1,
    "rules": [{
        "name": "fixture-runtime",
        "include": ["lib/**", "skills/**"],
        "exclude": ["**/tests/**", "**/test_*.py"],
    }],
}
SHA = "a" * 40
BASE_SHA = "c" * 40
GATE_PATH = "/".join((".github", "workflows", "self-change-proof.yml"))
GATE_SOURCE = {
    "repository_id": 2,
    "repository": "example/change-proof",
    "path": GATE_PATH,
    "ref": None,
    "sha": None,
    "rules": [{
        "ruleset_id": 31,
        "ruleset_source": "example",
        "ruleset_source_type": "Organization",
    }],
}
AFFIRMED = """<!-- tradecraft:affirmed-brief:v1 -->
Review risk: ordinary
Review lane: connected
"""
MECHANICAL = AFFIRMED.replace("connected", "mechanical")
ARTIFACT = "<!-- tradecraft:artifact:v1 status=draft -->"
WHOLE_ARTIFACT = (
    "\n" + "\n".join("> " + line for line in AFFIRMED.splitlines())
    + "\nThe artifact describes the complete implementation decisions and their executable acceptance criteria.\n"
)
WOULD = """<!-- tradecraft:artifact:v1 status=settled route=would -->
<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->""" + WHOLE_ARTIFACT
HOLDER = "<!-- tradecraft:holder-reading:v1 result=no-amendment -->"
FLOOR = f"<!-- tradecraft:floor:v1 head={SHA} status=pass -->"
USE = f"<!-- tradecraft:use:v1 head={SHA} status=pass changed=false staffing_status=qualified -->"
REVIEWED = "<!-- tradecraft:connected-reviewer:v1 name=fixture status=complete -->"
WOULD_NOT = "<!-- tradecraft:cold-verdict:v1 verdict=would-not staffing_status=qualified -->"
RELAY_ASK = "<!-- tradecraft:route:v1 route=relay -->\n\n> Keep this one on today's route.\n"
PRODUCER = "holder-fixture"
REVIEWER = "reviewer-fixture[bot]"
SESSION = "01234567-89ab-cdef-0123-456789abcdef"
OTHER_SESSION = "89abcdef-0123-4567-89ab-cdef01234567"
SOURCE_DRAFT = ARTIFACT + WHOLE_ARTIFACT + "\nJUDGED DRAFT SENTINEL: retain the original decision exactly.\n"
SOURCE_REVISED = WHOLE_ARTIFACT + "\nREVISED DECISION SENTINEL: replace the original decision entirely.\n"
CONFIG = work.WorkConfig(
    connected_reviewers=frozenset({REVIEWER}),
    marker_producers=frozenset({PRODUCER}),
)


@pytest.fixture
def capsys(capsys):
    """These tests read the entrance's report, which follows the window line."""
    return PastWindow(capsys)


def _fixture_digest(body):
    normalized = body.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _source_settlement(route, *, reference=True, draft_id=20, body=SOURCE_DRAFT,
                       revised=SOURCE_REVISED):
    attributes = (f" draft_comment={draft_id} draft_sha256={_fixture_digest(body)}"
                  if reference else "")
    result = f"<!-- tradecraft:artifact:v1 status=settled route={route}{attributes} -->"
    result += "\nSETTLEMENT EXPLANATION SENTINEL: this is route evidence, with no implementation decisions.\n"
    if not reference or route in {"cap", "discharge"}:
        result += revised
    return result


def _source_fixture(route="would", *, reference=True, revised=SOURCE_REVISED):
    support = {
        "would": ["<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->\nCOLD RETURN SENTINEL"],
        "unobtainable": [],
        "cap": [WOULD_NOT, WOULD_NOT],
        "discharge": ["<!-- tradecraft:cold-verdict:v1 verdict=not-settleable staffing_status=qualified -->\nCOLD RETURN SENTINEL"],
    }[route]
    fixture = state(AFFIRMED, SOURCE_DRAFT, *support,
                    HOLDER + "\nBEFORE SETTLEMENT READING",
                    _source_settlement(route, reference=reference, revised=revised),
                    HOLDER + "\nFIRST APPLICABLE READING", HOLDER + "\nSECOND APPLICABLE READING")
    for index, comment in enumerate(fixture.issue_comments):
        comment["id"] = (index + 1) * 10
        comment["html_url"] = f"https://github.example/issue#issuecomment-{comment['id']}"
    return fixture


def _artifact_section(prompt, label="settled artifact"):
    return prompt.split(f"--- {label} begin ---\n".encode(), 1)[1].split(
        f"\n--- {label} end ---".encode(), 1)[0]


def _assert_source_consumers(fixture, expected, tmp_path, monkeypatch):
    work.validate_marker_claims(fixture)
    phase = fixture.artifact_phase
    draft_explanation = None
    if phase.settled_artifact.attributes.get("status") == "draft":
        settlement = phase.latest_settlement
        draft_explanation = (
            "The text below is the draft comment that settlement "
            f"{work._marker_setting_source(settlement)} (route={settlement.attributes['route']}) "
            f"settles, verified against its draft_sha256={settlement.attributes['draft_sha256']}, "
            "so its status=draft marker is expected."
        ).encode("utf-8")
    for stage in ("build", "floor", "review-disposition"):
        prompt = work._stage_prompt(fixture, work.Decision(stage, True, "fresh", "fixture"),
                                    floor_command="python fixture-check.py")
        assert _artifact_section(prompt) == expected.encode("utf-8")
        before_artifact = prompt.split(b"--- settled artifact begin ---", 1)[0]
        if draft_explanation is not None:
            assert before_artifact.endswith(draft_explanation + b"\n\n")
        else:
            assert b"so its status=draft marker is expected." not in prompt
        assert b"BEFORE SETTLEMENT READING" not in prompt
        assert prompt.index(b"--- settled artifact end ---") < prompt.index(b"FIRST APPLICABLE READING") < prompt.index(b"SECOND APPLICABLE READING")
        facts = json.loads(prompt.split(b"\n\n", 2)[1])
        assert facts["artifact_source"] == work._marker_setting_source(fixture.artifact_phase.settled_artifact)
        assert facts["artifact_settlement"]["route"] == fixture.artifact_phase.latest_settlement.attributes["route"]
        sources = work._prompt_composition(fixture)["sources"]
        assert work._governing_identity(fixture.artifact_phase.settled_artifact) in sources
        assert work._governing_identity(fixture.artifact_phase.latest_settlement) in sources
    monkeypatch.setattr(work, "_git_snapshot", lambda *_: (SHA, ""))
    monkeypatch.setattr(work, "_git", lambda *_: subprocess.CompletedProcess([], 0, b"", b""))
    source = work.ResumeSource("", "source-bundle", {"stage": "build"}, {}, SESSION)
    context = work._handover_context(fixture, source, tmp_path, "fixture-branch")
    if draft_explanation is not None:
        assert context.split(b"\n", 1)[0].endswith(draft_explanation)
    else:
        assert b"so its status=draft marker is expected." not in context
    facts = json.loads(context.split(b"\n", 1)[1])
    assert facts["artifact"]["text"] == expected
    assert facts["artifact"]["source"] == work._marker_setting_source(fixture.artifact_phase.settled_artifact)
    assert facts["artifact_settlement"]["source"] == work._marker_setting_source(fixture.artifact_phase.latest_settlement)
    assert [row["text"] for row in facts["holder_readings"]] == [
        reading.body for reading in fixture.artifact_phase.holder_readings]


@pytest.mark.parametrize("route", ["would", "unobtainable"])
@pytest.mark.parametrize("ending", ["\n", "\r\n", "\r"])
def test_pointer_settlement_supplies_exact_judged_draft_to_every_consumer(
        tmp_path, monkeypatch, route, ending):
    fixture = _source_fixture(route)
    original = SOURCE_DRAFT.replace("\n", ending)
    fixture.issue_comments[1]["body"] = original
    assert work.decide(fixture, RULES).stage == "build"
    _assert_source_consumers(fixture, original, tmp_path, monkeypatch)


@pytest.mark.parametrize("ending", ["\n", "\r\n", "\r"])
def test_cold_digest_normalizes_only_line_endings_and_keeps_inline_bytes(tmp_path, monkeypatch, ending):
    body = (SOURCE_DRAFT + f"\nUnicode {chr(0xE9)} with trailing whitespace. \n").replace("\n", ending)
    fixture = state(AFFIRMED, body)
    monkeypatch.setattr(work, "_git_snapshot", lambda *_: (SHA, ""))
    prompt = work._cold_stage_prompt(fixture, tmp_path)
    original_bytes = body.encode("utf-8")
    assert _artifact_section(prompt, "artifact exact bytes") == original_bytes
    assert f"Artifact byte count: {len(original_bytes)}".encode() in prompt
    assert f"Artifact sha256: {_fixture_digest(body)}".encode() in prompt
    assert b"Sha256 basis: the whole body with CRLF and CR replaced by LF before UTF-8 encoding." in prompt
    assert b"The byte count and inlined bytes describe the original body." in prompt
    assert work.artifact_digest(body + " ") != _fixture_digest(body)
    assert work.artifact_digest(body.replace(chr(0xE9), "e" + chr(0x301))) != _fixture_digest(body)


SOURCE_FAILURES = {
    "changed": "body does not match the settlement's draft_sha256; expected sha256",
    "miscopied-digest": "body does not match the settlement's draft_sha256; expected sha256",
    "missing": "named draft comment 20 is missing",
    "earlier": "not the latest lawful draft",
    "wrong-kind": "not the latest lawful draft",
    "unauthorized": "not the latest lawful draft",
    "ambiguous": "not the latest lawful draft",
}


def _broken_source_fixture(route, failure):
    fixture = _source_fixture(route)
    settlement = next(row for row in fixture.issue_comments if "status=settled" in row["body"])
    # A good earlier settlement catches falling back instead of refusing.
    previous = dict(settlement, id=settlement["id"] - 1, body=_source_settlement(route, reference=False),
                    html_url="https://github.example/previous-settlement")
    fixture.issue_comments.insert(fixture.issue_comments.index(settlement), previous)
    if failure == "changed":
        fixture.issue_comments[1]["body"] = SOURCE_DRAFT.replace("original decision", "altered decision")
    elif failure == "miscopied-digest":
        settlement["body"] = settlement["body"].replace(_fixture_digest(SOURCE_DRAFT), "0" * 64)
    elif failure == "missing":
        fixture.issue_comments.pop(1)
    elif failure == "ambiguous":
        fixture.issue_comments.append(dict(fixture.issue_comments[1]))
    else:
        reference = 10 if failure == "wrong-kind" else 15
        if failure != "wrong-kind":
            fixture.issue_comments.insert(1, {
                "id": reference, "body": SOURCE_DRAFT,
                "user": {"login": "outsider" if failure == "unauthorized" else PRODUCER},
            })
        settlement["body"] = settlement["body"].replace("draft_comment=20", f"draft_comment={reference}")
    return fixture


@pytest.mark.parametrize("route", ["would", "unobtainable"])
@pytest.mark.parametrize("failure", SOURCE_FAILURES)
@pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
@pytest.mark.parametrize("custom_dispatch", [False, True])
def test_broken_pointer_refuses_ordinary_and_explicit_launch_before_mutation(
        tmp_path, monkeypatch, capsys, route, failure, stage, custom_dispatch):
    fixture = _broken_source_fixture(route, failure)
    recommendation = work.decide(fixture, RULES)
    assert not recommendation.dispatch and recommendation.reason.startswith("artifact-source-unusable")
    assert recommendation.as_dict()["status"] == "holder-owned"
    assert SOURCE_FAILURES[failure] in recommendation.detail
    assert "artifact settlement" in recommendation.detail
    if failure in {"changed", "miscopied-digest"}:
        expected_digest = _fixture_digest(SOURCE_DRAFT) if failure == "changed" else "0" * 64
        assert expected_digest in recommendation.detail
        assert _fixture_digest(fixture.issue_comments[1]["body"]) in recommendation.detail
        if failure == "miscopied-digest":
            assert fixture.issue_comments[1]["body"] == SOURCE_DRAFT
        remedy = ("Do not use the observed digest to re-settle: restore the judged text, "
                  "or post a new draft for a fresh cold seat." if route == "would" else
                  "Do not use the observed digest to re-settle: restore the settled text, or post a new draft.")
        assert remedy in recommendation.detail
    dispatch = tmp_path / "custom.md"
    supplied = b"Holder dispatch must not erase the source failure.\r\n"
    dispatch.write_bytes(supplied)
    for name in ("_dispatch_root", "write_registry", "_invoke_recipient"):
        monkeypatch.setattr(work, name, lambda *_a, **_k: pytest.fail("mutated or launched a broken pointer"))
    decision = work.Decision(stage, True, "fresh", "holder-named-stage")
    assert work.execute_stage(fixture, decision, tmp_path, None, "holder",
                              dispatch_path=dispatch if custom_dispatch else None) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["stage"] == stage and not report["dispatch"]
    assert report["reason"] == "artifact-source-unusable"
    assert SOURCE_FAILURES[failure] in report["detail"]
    if failure in {"changed", "miscopied-digest"}:
        assert remedy in report["detail"]
    assert dispatch.read_bytes() == supplied
    with pytest.raises(work.WorkError, match=SOURCE_FAILURES[failure]) as composed_error:
        work._stage_prompt(fixture, decision, floor_command="python check.py")
    if failure in {"changed", "miscopied-digest"}:
        assert remedy in str(composed_error.value)
    monkeypatch.setattr(work, "_git_snapshot", lambda *_: pytest.fail("read a tree before refusing a broken handover"))
    source = work.ResumeSource("", "source-bundle", {"stage": stage}, {}, SESSION)
    with pytest.raises(work.WorkError, match=SOURCE_FAILURES[failure]) as handover_error:
        work._handover_context(fixture, source, tmp_path, "fixture-branch")
    if failure in {"changed", "miscopied-digest"}:
        assert remedy in str(handover_error.value)


@pytest.mark.parametrize("replacement", ["settlement", "draft", "term"])
def test_historical_source_failure_does_not_block_replacement(replacement):
    fixture = _broken_source_fixture("would", "changed")
    assert work.decide(fixture, RULES).reason == "artifact-source-unusable"
    if replacement == "settlement":
        replacement_body = _source_settlement("would", body=fixture.issue_comments[1]["body"])
        fixture.issue_comments.extend([
            {"id": 1000, "body": replacement_body, "user": {"login": PRODUCER}},
            {"id": 1010, "body": HOLDER, "user": {"login": PRODUCER}},
        ])
        expected = "build"
    elif replacement == "draft":
        fixture.issue_comments.append({"id": 1000, "body": ARTIFACT, "user": {"login": PRODUCER}})
        expected = "cold-seat"
    else:
        for index, body in enumerate((AFFIRMED, SOURCE_DRAFT,
                "<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->",
                _source_settlement("would", draft_id=1010), HOLDER)):
            fixture.issue_comments.append({"id": 1000 + index * 10, "body": body,
                                           "user": {"login": PRODUCER}})
        expected = "build"
    decision = work.decide(fixture, RULES)
    assert decision.stage == expected
    assert any(SOURCE_FAILURES["changed"] in row["reason"] for row in decision.invalid_markers)


@pytest.mark.parametrize("route", ["cap", "discharge"])
@pytest.mark.parametrize("reference", ["original", "unavailable", "different-digest", "changed-body"])
def test_revised_settlement_supplies_whole_revision_without_resolving_named_draft(
        tmp_path, monkeypatch, route, reference):
    fixture = _source_fixture(route)
    settlement = next(row for row in fixture.issue_comments if "status=settled" in row["body"])
    if reference == "unavailable":
        settlement["body"] = settlement["body"].replace("draft_comment=20", "draft_comment=99999")
    elif reference == "different-digest":
        settlement["body"] = settlement["body"].replace(_fixture_digest(SOURCE_DRAFT), "0" * 64)
    elif reference == "changed-body":
        fixture.issue_comments[1]["body"] = SOURCE_DRAFT.replace("original decision", "altered decision")
    assert work.decide(fixture, RULES).stage == "build"
    _assert_source_consumers(fixture, settlement["body"], tmp_path, monkeypatch)


@pytest.mark.parametrize("route", ["cap", "discharge"])
@pytest.mark.parametrize("revised", ["Only these edits follow the cold verdict.", "Retrieve the revised artifact from another comment."])
def test_revised_settlement_requires_whole_artifact(route, revised):
    decision = work.decide(_source_fixture(route, revised=revised), RULES)
    assert not decision.dispatch and decision.reason == "artifact-source-unusable"
    assert "complete revised artifact" in decision.detail


@pytest.mark.parametrize("route", sorted(work.SETTLEMENT_ROUTES))
@pytest.mark.parametrize("oversized", [False, True])
def test_legacy_whole_artifact_survives_without_reference_or_retrospective_bound(
        tmp_path, monkeypatch, route, oversized):
    body = SOURCE_REVISED + ("padding " * 30001 if oversized else "")
    if oversized:
        assert len(body.encode("utf-8")) > 240_000
    fixture = _source_fixture(route, reference=False, revised=body)
    monkeypatch.setattr(work.dispatch_implementer, "validate_artifact_return",
                        lambda *_: pytest.fail("retrospectively bounded a settlement"))
    assert work.decide(fixture, RULES).stage == "build"
    settlement = next(row for row in fixture.issue_comments if "status=settled" in row["body"])
    _assert_source_consumers(fixture, settlement["body"], tmp_path, monkeypatch)


@pytest.mark.parametrize("body", ["", "Retrieve the artifact from comment 20.",
                                  "\n".join("> " + line for line in AFFIRMED.splitlines()),
                                  "Cold verdict: would. The plausible builder would deliver every reader cell."])
@pytest.mark.parametrize("route", sorted(work.SETTLEMENT_ROUTES))
def test_legacy_pointer_or_cold_return_is_not_an_artifact(route, body):
    fixture = _source_fixture(route, reference=False, revised=body)
    decision = work.decide(fixture, RULES)
    assert not decision.dispatch and decision.reason == "artifact-source-unusable"
    assert "supply draft_comment and draft_sha256" in decision.detail


@pytest.mark.parametrize(("attributes", "diagnostic"), [
    ("draft_comment=20", "draft_sha256"),
    ("draft_sha256=" + "0" * 64, "draft_comment"),
    ("draft_comment=0 draft_sha256=" + "0" * 64, "positive decimal"),
    ("draft_comment=020 draft_sha256=" + "0" * 64, "positive decimal"),
    ("draft_comment=20 draft_sha256=" + "A" * 64, "lowercase hexadecimal"),
    ("draft_comment=20 draft_sha256=abc", "lowercase hexadecimal"),
    ("draft_comment=20 draft_comment=20 draft_sha256=" + "0" * 64, "duplicate marker attribute"),
    ("draft_comment=20 draft_sha256=" + "0" * 64 + " extra=unknown", "unknown marker attributes"),
])
@pytest.mark.parametrize("route", sorted(work.SETTLEMENT_ROUTES))
def test_reference_syntax_cannot_slip_into_legacy_compatibility(attributes, diagnostic, route):
    fixture = _source_fixture(route)
    fixture.issue_comments.append({
        "id": 1000, "body": f"<!-- tradecraft:artifact:v1 status=settled route={route} {attributes} -->" + SOURCE_REVISED,
        "user": {"login": PRODUCER},
    })
    decision = work.decide(fixture, RULES)
    assert decision.reason == "artifact-source-unusable" and not decision.dispatch
    assert diagnostic in decision.detail
    assert any(diagnostic in claim["reason"] for claim in decision.invalid_markers)


def test_draft_marker_forbids_a_draft_reference():
    fixture = state(AFFIRMED, ARTIFACT.replace(" -->", " draft_comment=20 draft_sha256=" + "0" * 64 + " -->"))
    decision = work.decide(fixture, RULES)
    assert decision.stage == "artifact"
    assert "draft cannot name draft_comment or draft_sha256" in decision.invalid_markers[0]["reason"]


@pytest.mark.parametrize("form", ["pointer", "revised", "legacy", "invalid-route"])
@pytest.mark.parametrize("empty_terms", [0, 2])
@pytest.mark.parametrize("current_draft", [False, True])
def test_amendment_revision_preserves_selected_source_and_its_readings(
        form, empty_terms, current_draft):
    route = "discharge" if form == "revised" else "would"
    fixture = _source_fixture(route, reference=form != "legacy")
    expected = SOURCE_DRAFT if form in {"pointer", "invalid-route"} else next(
        row["body"] for row in fixture.issue_comments if "status=settled" in row["body"])
    if form == "invalid-route":
        fixture.issue_comments = [row for row in fixture.issue_comments if not row["body"].startswith("<!-- tradecraft:cold-verdict:")]
    for index in range(empty_terms + 1):
        fixture.issue_comments.append({"id": 1000 + index * 10, "body": AFFIRMED + "\nAMENDED TERM",
                                       "user": {"login": PRODUCER}})
    if current_draft:
        expected = ARTIFACT + "\nCURRENT TERM REPLACEMENT DRAFT"
        fixture.issue_comments.append({"id": 2000, "body": expected, "user": {"login": PRODUCER}})
    work.decide(fixture, RULES)
    prompt = work._stage_prompt(fixture, work.Decision("artifact", True, "fresh", "fixture"))
    assert _artifact_section(prompt, "artifact under revision") == expected.encode("utf-8")
    assert b"BEFORE SETTLEMENT READING" not in prompt
    assert (b"FIRST APPLICABLE READING" in prompt) == (not current_draft)
    assert (b"SECOND APPLICABLE READING" in prompt) == (not current_draft)
    if not current_draft:
        assert prompt.index(b"--- artifact under revision end ---") < prompt.index(b"FIRST APPLICABLE READING") < prompt.index(b"SECOND APPLICABLE READING")


@pytest.mark.parametrize("failure", ["changed", "missing"])
def test_unresolved_prior_pointer_refuses_revision_text_instead_of_carrying_prose(
        tmp_path, monkeypatch, capsys, failure):
    fixture = _broken_source_fixture("would", failure)
    fixture.issue_comments.extend([
        {"id": 1000, "body": AFFIRMED, "user": {"login": PRODUCER}},
        {"id": 1010, "body": AFFIRMED, "user": {"login": PRODUCER}},
    ])
    recommendation = work.decide(fixture, RULES)
    assert recommendation.stage == "artifact-source" and not recommendation.dispatch
    assert recommendation.as_dict()["status"] == "holder-owned"
    assert SOURCE_FAILURES[failure] in recommendation.detail
    decision = work.Decision("artifact", True, "fresh", "holder-named-stage")
    with pytest.raises(work.WorkError, match=SOURCE_FAILURES[failure]):
        work._stage_prompt(fixture, decision)
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: pytest.fail("mutated before source refusal"))
    assert work.execute_stage(fixture, decision, tmp_path, None, "holder") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "artifact-source-unusable"
    assert SOURCE_FAILURES[failure] in report["detail"]


@pytest.mark.parametrize("failure", ["changed", "missing"])
def test_holder_artifact_dispatch_recovers_unusable_prior_source_byte_for_byte(
        tmp_path, monkeypatch, failure):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    root = repository(tmp_path, "holder")
    fixture = _broken_source_fixture("would", failure)
    fixture.issue_comments.append({"id": 1000, "body": AFFIRMED, "user": {"login": PRODUCER}})
    fixture.record_root = tmp_path / "dispatches"
    work.decide(fixture, RULES)
    assert SOURCE_FAILURES[failure] in work._artifact_source_problem(fixture, "artifact")
    dispatch = tmp_path / "holder-job.md"
    supplied = b"Holder supplies the complete replacement design.\r\nKeep exact bytes.\r\n"
    dispatch.write_bytes(supplied)
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: pytest.fail("artifact used implementation routing"))
    monkeypatch.setattr(work, "_selected_runtime_argument", lambda *_a: [])
    launches = []
    def launch(command, **_kwargs):
        received = Path(command[command.index("--dispatch") + 1])
        launches.append(received.read_bytes())
        assert received == dispatch.resolve()
        copy = json.loads(Path(command[command.index("--lifecycle-input") + 1]).read_bytes())["artifact_copy"]
        assert copy["holder_root"] == str(root.resolve())
        assert copy["source_commit"] == git(root, "rev-parse", "HEAD").stdout.decode().strip()
        assert command[command.index("--root") + 1] == copy["root"] != str(root.resolve())
        work.artifact_tree.prove(copy)
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(work, "_recipient_run", launch)
    decision = work.Decision("artifact", True, "fresh", "holder-named-stage")
    try:
        assert work.execute_stage(fixture, decision, root, None, "holder", dispatch_path=dispatch) == 0
    finally:
        for record in fixture.record_root.rglob("*.artifact-copy.json"):
            copy = json.loads(record.read_bytes())["artifact_copy"]
            if Path(copy["root"]).exists():
                assert work.artifact_tree.dispose(copy)["state"] == "removed"
    assert launches == [supplied]
    assert dispatch.read_bytes() == supplied


def test_pointer_companion_verdict_settles_without_becoming_artifact_text(tmp_path, monkeypatch):
    fixture = _source_fixture("would")
    fixture.issue_comments = [row for row in fixture.issue_comments if not row["body"].startswith("<!-- tradecraft:cold-verdict:")]
    settlement = next(row for row in fixture.issue_comments if "status=settled" in row["body"])
    settlement["body"] += "\n<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->\nCARRIED COLD RETURN SENTINEL"
    assert work.decide(fixture, RULES).stage == "build"
    _assert_source_consumers(fixture, SOURCE_DRAFT, tmp_path, monkeypatch)


def test_migrated_pointer_keeps_effective_readings_for_build_and_amendment(tmp_path, monkeypatch):
    fixture = _source_fixture("would")
    settlement = next(row for row in fixture.issue_comments if "status=settled" in row["body"])
    settlement["body"] = "<!-- tradecraft:artifact:v1 status=settled -->" + SOURCE_REVISED
    fixture.issue_comments.append({"id": 1000, "body": _source_settlement("would"),
                                   "html_url": "https://github.example/migrated-settlement", "user": {"login": PRODUCER}})
    assert work.decide(fixture, RULES).stage == "build"
    _assert_source_consumers(fixture, SOURCE_DRAFT, tmp_path, monkeypatch)
    fixture.issue_comments.append({"id": 1010, "body": AFFIRMED, "user": {"login": PRODUCER}})
    work.decide(fixture, RULES)
    prompt = work._stage_prompt(fixture, work.Decision("artifact", True, "fresh", "fixture"))
    assert _artifact_section(prompt, "artifact under revision") == SOURCE_DRAFT.encode()
    assert prompt.index(b"--- artifact under revision end ---") < prompt.index(b"FIRST APPLICABLE READING") < prompt.index(b"SECOND APPLICABLE READING")


@pytest.mark.parametrize("route", sorted(work.SETTLEMENT_ROUTES))
def test_form_restatement_keeps_readings_but_current_source_supplies_text(tmp_path, monkeypatch, route):
    fixture = _source_fixture(route)
    settlement = next(row for row in fixture.issue_comments if "status=settled" in row["body"])
    original = "<!-- tradecraft:artifact:v1 status=settled -->" + SOURCE_REVISED
    settlement["body"] = original
    corrected = _source_settlement(route)
    expected = SOURCE_DRAFT if route in {"would", "unobtainable"} else corrected
    fixture.issue_comments.append({"id": 1000,
        "body": corrected,
        "user": {"login": PRODUCER}})
    assert work.decide(fixture, RULES).stage == "build"
    _assert_source_consumers(fixture, expected, tmp_path, monkeypatch)
    fixture.issue_comments.append({"id": 1010, "body": AFFIRMED, "user": {"login": PRODUCER}})
    work.decide(fixture, RULES)
    prompt = work._stage_prompt(fixture, work.Decision("artifact", True, "fresh", "fixture"))
    assert _artifact_section(prompt, "artifact under revision") == expected.encode()
    assert prompt.index(b"FIRST APPLICABLE READING") < prompt.index(b"SECOND APPLICABLE READING")


@pytest.mark.parametrize("breaker", ["draft", "verdict", "brief", "spent", "incomplete"])
def test_settlement_anchor_never_substitutes_missing_current_text(breaker):
    fixture = _source_fixture("would")
    settlement = next(row for row in fixture.issue_comments if "status=settled" in row["body"])
    settlement["body"] = "<!-- tradecraft:artifact:v1 status=settled -->" + (
        "Retrieve the artifact from comment 20." if breaker == "incomplete" else SOURCE_REVISED)
    extra = {
        "draft": [SOURCE_DRAFT],
        "verdict": ["<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->"],
        "brief": [AFFIRMED, SOURCE_DRAFT],
        "spent": [_source_settlement("would")],
        "incomplete": [],
    }[breaker]
    for index, body in enumerate(extra + ["<!-- tradecraft:artifact:v1 status=settled route=would -->"]):
        fixture.issue_comments.append({"id": 1000 + index * 10, "body": body, "user": {"login": PRODUCER}})
    decision = work.decide(fixture, RULES)
    assert decision.reason == "artifact-source-unusable" and not decision.dispatch
    assert "settlement names no draft" in decision.detail


def test_routeless_migration_cannot_hide_a_broken_named_reference():
    fixture = _source_fixture("would")
    settlement = next(row for row in fixture.issue_comments if "status=settled" in row["body"])
    settlement["body"] = "<!-- tradecraft:artifact:v1 status=settled -->" + SOURCE_REVISED
    fixture.issue_comments.append({"id": 1000, "body": _source_settlement("would", draft_id=99999),
                                   "user": {"login": PRODUCER}})
    decision = work.decide(fixture, RULES)
    assert decision.reason == "artifact-source-unusable" and not decision.dispatch
    assert "named draft comment 99999 is missing" in decision.detail


@pytest.mark.parametrize("route", ["would", "discharge", "cap"])
def test_settlement_advice_names_reference_and_revised_forms(route):
    fixture = _source_fixture(route)
    fixture.issue_comments = [row for row in fixture.issue_comments if "status=settled" not in row["body"]]
    decision = work.decide(fixture, RULES)
    assert decision.stage == ("artifact-cap" if route == "cap" else "artifact-settlement")
    assert f"route={route}" in decision.detail
    assert "draft_comment" in decision.detail and "draft_sha256" in decision.detail
    if route in {"discharge", "cap"}:
        assert "whole revised artifact" in decision.detail


@pytest.fixture(autouse=True)
def remove_fixture_artifact_copies(tmp_path):
    yield
    # Unproved launches with reserved requests can retain fixture-owned copies.
    for record_path in tmp_path.rglob("*.artifact-copy.json"):
        copy = json.loads(record_path.read_bytes())["artifact_copy"]
        if Path(copy["root"]).exists():
            assert work.artifact_tree.dispose(copy)["state"] == "removed"


@pytest.fixture(autouse=True)
def already_built_terms(monkeypatch):
    # These existing unit fixtures isolate head/artifact routing from the launch
    # ledger. TestGoverningTerms overrides this prerequisite and exercises the
    # real comparison with attributed, retained bundles and registered trees.
    monkeypatch.setattr(work, "_governing_terms_decision", lambda _state: None)


@pytest.fixture(autouse=True)
def synthetic_merge_context(monkeypatch):
    # This module's synthetic API SHAs isolate routing and source delivery.
    # test_merge_obligation exercises composition against real Git and REST facts.
    monkeypatch.setattr(work, "_compose_merge_obligation", lambda *_a, **_k: None)


@pytest.fixture(autouse=True)
def isolated_reach(monkeypatch):
    # Existing synthetic SHA/launch fixtures isolate their own mechanisms.
    # TestBuildReach overrides this and uses real objects and attributed turns.
    monkeypatch.setattr(work, "_evaluate_reach", lambda state: setattr(state, "reach", {
        "schema_version": 1, "state": "not-due", "turns": [], "current_head": work._head_sha(state)}))


class TestBuildReach:
    @pytest.fixture(autouse=True)
    def isolated_reach(self):
        pass

    @pytest.fixture
    def builder(self, tmp_path, monkeypatch):
        holder = policy_repository(tmp_path, "reach-holder")
        git(holder, "config", "core.autocrlf", "false")
        root = tmp_path / "reach-builder"
        git(holder, "worktree", "add", "-b", "reach-change", str(root))
        row = registry_row(root, holder, "reach-change")
        monkeypatch.setattr(work, "read_registry", lambda: {"schema_version": 2, "worktrees": [row]})
        fixture = state(MECHANICAL, pr=True, paths=["README.md"],
                        config=work.WorkConfig(marker_producers=frozenset({PRODUCER}), reviewer_label="reviewers"))
        fixture.pr.update(node_id="PR_fixture", changed_files=1)
        fixture.pr["head"]["ref"] = "reach-change"
        base = git(root, "rev-parse", "HEAD").stdout.decode().strip()
        fixture.pr["base"]["sha"] = base
        fixture.pr["head"]["sha"] = base
        fixture.synchronization["base"]["sha"] = base
        fixture.required_gate = {"status": "none", "sources": [], "reason": "fixture no required workflow"}
        fixture.term_root, fixture.term_registration = root, row
        fixture.term_turns = []
        fixture.holder_root = holder
        fixture.record_root = tmp_path / "reach-dispatches"
        monkeypatch.setattr(work.records, "default_record_root", lambda: fixture.record_root)
        monkeypatch.setattr(work, "_collect_synchronization", lambda *_: fixture.synchronization)
        monkeypatch.setattr(work, "_verify_floor_identity", lambda *_: None)
        fixture.issue_comments[0].update(id=101, created_at="2026-10-05T09:00:00Z")
        self.edit(fixture, b"a\nb\nc\n")
        before = fixture.pr["head"]["sha"]
        # Reach fixtures remove a file that existed before this PR.
        fixture.pr["base"]["sha"] = before
        fixture.synchronization["base"]["sha"] = before
        self.edit(fixture, b"a\n")
        after = fixture.pr["head"]["sha"]
        request, run = TestGoverningTerms().turn(fixture)
        request["lineage_branch"] = "reach-change"
        request["revision_before"], run["revision_after"] = before, after
        TestGoverningTerms().save(fixture)
        self.floor(fixture)
        return fixture

    def edit(self, fixture, content):
        (fixture.term_root / "README.md").write_bytes(content)
        git(fixture.term_root, "add", "README.md")
        git(fixture.term_root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
            "commit", "-m", "reach fixture")
        fixture.pr["head"]["sha"] = git(fixture.term_root, "rev-parse", "HEAD").stdout.decode().strip()

    def floor(self, fixture):
        fixture.issue_comments = [c for c in fixture.issue_comments if "tradecraft:floor:" not in c["body"]]
        fixture.issue_comments.append({"id": 121, "user": {"login": PRODUCER},
            "body": f"<!-- tradecraft:floor:v1 head={fixture.pr['head']['sha']} status=pass -->"})
        fixture.validated_markers = None
        fixture.floor_public = {"outcome": "ci-met", "head": fixture.pr["head"]["sha"],
                                "policy": {"repository": fixture.repo, "path": POLICY_PATH, "revision": fixture.pr["head"]["sha"],
                                           "sha256": "2" * 64}, "executions": [], "limitations": []}

    def reading(self, fixture, *, superset=False):
        work._evaluate_reach(fixture)
        entry = fixture.reach["turns"][0]
        items = entry["superset"]["items"] if superset else entry["items"]
        accounts = [{"path": item["path"], "disposition": "row-or-criterion", "requirement": "Row 1, C1",
                     "basis": "The fixture's governing criterion requires the removal."} for item in items]
        payload = {"schema_version": 1, "turns": [], "superset_settlements": []}
        if superset:
            payload["superset_settlements"] = [{**entry["superset"], "turn_reference": entry["turn_reference"],
                                                "reason": entry["uncertainty"], "items": accounts}]
        else:
            payload["turns"] = [{"dispatch_id": entry["dispatch_id"], "items": accounts}]
        body = (f"<!-- tradecraft:reach-reading:v1 head={fixture.pr['head']['sha']} -->\n\n```json\n"
                + json.dumps(payload) + "\n```\n")
        comment = {"id": 131 + len(fixture.issue_comments), "body": body, "user": {"login": PRODUCER}, "created_at": "2026-10-05T12:00:00Z"}
        fixture.issue_comments.append(comment)
        fixture.validated_markers = None
        return comment

    def transport(self, fixture):
        class Transport(ReadyTransport):
            def get(self, endpoint, *, paginate=False):
                if "/pulls/7" in endpoint:
                    return {**deepcopy(fixture.pr), "draft": self.draft, "head": {**fixture.pr["head"], "sha": self.head}}
                return super().get(endpoint, paginate=paginate)
        transport = Transport(draft=fixture.pr["draft"])
        transport.head = fixture.pr["head"]["sha"]
        return transport

    def endpoint(self, fixture, stage, monkeypatch):
        effects = []
        transport = self.transport(fixture)
        monkeypatch.setattr(work, "prepare_use_evidence", lambda *_: None)
        monkeypatch.setattr(work, "_publish_proof_comment", lambda *_:
                            effects.append("proof-comment") or {"action": "created", "id": 1})
        monkeypatch.setattr(work, "_rerun_gate_evaluations", lambda *_: effects.append("gate-rerun") or [])
        monkeypatch.setattr(work, "read_state", lambda *_: fixture)
        if stage == "proof":
            work._execute_proof(transport, fixture, fixture.holder_root, RULES,
                               fixture.holder_root / POLICY_PATH, None, None)
        elif stage == "ready-reviewers":
            work._execute_ready_reviewers(transport, fixture, RULES, None, None)
        else:
            work.execute_stage(fixture, work.Decision(stage, False, None, "holder-named-stage"),
                               fixture.holder_root, None, transport=transport, rules=RULES)
        return effects + transport.operations

    @pytest.mark.parametrize("reference", ["turn-0", "turn-2", "foreign", "unknown"])
    def test_C1_C4_PR_own_history_rename_prune_and_base_line_account(self, builder, reference):
        root = builder.term_root
        base = builder.pr["base"]["sha"]
        def commit_files(files):
            for name, content in files.items():
                path = root / name
                if content is None:
                    path.unlink()
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(content)
            git(root, "add", "--all")
            git(root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
                "commit", "-m", "own-history fixture")
            builder.pr["head"]["sha"] = git(root, "rev-parse", "HEAD").stdout.decode().strip()
            return builder.pr["head"]["sha"]
        added = commit_files({"decisions/D-856.md": b"new decision\n",
                              "lib/new.py": b"one\ntwo\nthree\n",
                              "README.md": b"a\nb\nc\nown one\nown two\n"})
        request, run = builder.term_turns[0][2:]
        request["revision_before"], run["revision_after"] = base, added
        renamed = commit_files({"decisions/D-856.md": None, "decisions/D-872.md": b"new decision\n"})
        request, run = TestGoverningTerms().turn(builder, composed="2026-10-05T10:04:00Z",
            launched="2026-10-05T10:05:00Z", completed="2026-10-05T10:06:00Z")
        request.update(lineage_branch="reach-change", revision_before=added)
        run["revision_after"] = renamed
        head = commit_files({"lib/new.py": b"one\n", "README.md": b"a\nb\nc\n"})
        request, run = TestGoverningTerms().turn(builder, composed="2026-10-05T10:09:00Z",
            launched="2026-10-05T10:10:00Z", completed="2026-10-05T10:11:00Z")
        request.update(lineage_branch="reach-change", revision_before=renamed)
        run["revision_after"] = head
        foreign_request, foreign_run = TestGoverningTerms().turn(builder, composed="2026-10-05T09:30:00Z",
            launched="2026-10-05T09:31:00Z", completed="2026-10-05T09:32:00Z")
        foreign_request.update(lineage_branch="another-change", revision_before=base)
        foreign_run["revision_after"] = added
        TestGoverningTerms().save(builder)
        self.floor(builder)
        work._evaluate_reach(builder)
        assert [entry["dispatch_id"] for entry in builder.reach["turns"]] == ["turn-0", "turn-1", "turn-2"]
        assert [entry["state"] for entry in builder.reach["turns"]] == ["clear", "clear", "reading-required"]
        assert [item["path"] for item in builder.reach["turns"][2]["items"]] == ["README.md"]
        assert work.decide(builder, RULES).stage == "reach-read"
        account = {"schema_version": 1, "turns": [{"dispatch_id": "turn-2", "items": [
            {"path": "README.md", "disposition": "own-turn", "added_by": "turn-3" if reference == "foreign" else reference,
             "basis": "The removed own lines were added by the first turn."}]}]}
        body = (f"<!-- tradecraft:reach-reading:v1 head={head} -->\n\n```json\n"
                + json.dumps(account) + "\n```\n")
        builder.issue_comments.append({"id": 180, "body": body, "user": {"login": PRODUCER},
                                       "created_at": "2026-10-05T12:00:00Z"})
        builder.validated_markers = None
        work._evaluate_reach(builder)
        if reference == "turn-0":
            assert builder.reach["state"] == "clear", builder.reach
            assert work.decide(builder, RULES).stage == "ready-reviewers"
        else:
            assert builder.reach["state"] == "reading-required" and builder.reach["diagnostics"], builder.reach

    @pytest.mark.parametrize("lane", ["mechanical", "connected"])
    @pytest.mark.parametrize("stage", ["ready-reviewers", "proof", "release-report"])
    @pytest.mark.parametrize("missing_range", [False, True])
    def test_C3_C5_actual_endpoints_refuse_then_accept_complete_accounts(self, builder, monkeypatch, capsys,
                                                                       lane, stage, missing_range):
        if lane == "connected":
            builder.issue_comments[0]["body"] = AFFIRMED
            builder.issue_comments[1:1] = [
                {"body": ARTIFACT, "user": {"login": PRODUCER}},
                {"body": _settled("unobtainable"), "user": {"login": PRODUCER}},
                {"body": HOLDER, "user": {"login": PRODUCER}}]
        if missing_range:
            builder.term_turns[0][2].pop("revision_before")
            TestGoverningTerms().save(builder)
        assert self.endpoint(builder, stage, monkeypatch) == []
        refused = json.loads(capsys.readouterr().out)
        assert refused["stage"] == "reach-read" and refused["status"] == "holder-owned"
        assert "turn-0" in refused["detail"] and builder.pr["head"]["sha"] in refused["detail"]
        self.reading(builder, superset=missing_range)
        effects = self.endpoint(builder, stage, monkeypatch)
        accepted = json.loads(capsys.readouterr().out)
        assert accepted["reach"]["state"] == "clear", json.dumps(accepted["reach"], indent=2)
        assert accepted["stage"] == stage, accepted
        if stage == "proof":
            assert effects == ["proof-comment", "gate-rerun"]
        elif stage == "ready-reviewers":
            assert [effect[0] for effect in effects] == ["label", "ready"]
        else:
            assert effects == [] and "path_departures" in accepted

    @pytest.mark.parametrize("stage", ["ready-reviewers", "proof", "release-report"])
    def test_C5_no_flag_control_and_already_ready_repair(self, builder, stage, monkeypatch, capsys):
        builder.pr["draft"] = False
        request, run = builder.term_turns[0][2:]
        request["revision_before"] = run["revision_after"]
        TestGoverningTerms().save(builder)
        self.endpoint(builder, stage, monkeypatch)
        accepted = json.loads(capsys.readouterr().out)
        assert accepted["reach"]["state"] == "clear" and accepted["stage"] == stage
        before = builder.pr["head"]["sha"]
        self.edit(builder, b"")
        run["revision_after"], request["revision_before"] = builder.pr["head"]["sha"], before
        TestGoverningTerms().save(builder)
        self.floor(builder)
        assert self.endpoint(builder, stage, monkeypatch) == []
        assert json.loads(capsys.readouterr().out)["stage"] == "reach-read"

    @pytest.mark.parametrize("draft,next_stage", [(True, "ready-reviewers"), (False, "proof")])
    def test_C1_C5_routing_flags_on_every_lane_and_clear_control(self, builder, draft, next_stage):
        builder.pr["draft"] = draft
        decision = work.decide(builder, RULES)
        assert decision.stage == "reach-read" and decision.reach["state"] == "reading-required"
        self.reading(builder)
        assert work.decide(builder, RULES).stage == next_stage

    @pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
    def test_C3_complete_inventory_uses_target_not_successful_delivery(self, builder, stage):
        request, run = builder.term_turns[0][2:]
        request["stage"] = stage
        run["outcome"] = "error"
        TestGoverningTerms().save(builder)
        work._evaluate_reach(builder)
        assert builder.reach["state"] == "reading-required"
        assert builder.reach["turns"][0]["stage"] == stage and builder.reach["turns"][0]["items"]
        decision = work.decide(builder, RULES)
        assert decision.stage == stage and decision.reason == "stopped-run-resume"
        run["attempts"] = [{"launched": False}]
        TestGoverningTerms().save(builder)
        work._evaluate_reach(builder)
        assert builder.reach["state"] == "not-due"

    def test_C3_older_launched_failure_keeps_removals_after_successful_repair(self, builder):
        builder.term_turns[0][3]["outcome"] = "error"
        TestGoverningTerms().save(builder)
        request, run = TestGoverningTerms().turn(builder, composed="2026-10-05T10:30:00Z",
                                                launched="2026-10-05T10:31:00Z", completed="2026-10-05T10:32:00Z")
        request["lineage_branch"] = "reach-change"
        request["revision_before"] = run["revision_after"] = builder.pr["head"]["sha"]
        TestGoverningTerms().save(builder)
        work._evaluate_reach(builder)
        assert [turn["state"] for turn in builder.reach["turns"]] == ["reading-required", "clear"]
        self.reading(builder)
        work._evaluate_reach(builder)
        assert builder.reach["state"] == "clear"

    def test_C3_attributed_incomplete_stage_stays_visible_and_has_superset_route(self, builder):
        builder.term_turns[0][2].pop("stage")
        TestGoverningTerms().save(builder)
        work._evaluate_reach(builder)
        assert builder.reach["state"] == "unmeasurable"
        assert "stage identity" in builder.reach["turns"][0]["uncertainty"]
        self.reading(builder, superset=True)
        work._evaluate_reach(builder)
        assert builder.reach["state"] == "clear"

    @pytest.mark.parametrize("retained", ["flag-free", "unlaunched", "later-same-session"])
    def test_repair_872_marker_only_sessions_remain_visible_beside_retained_bundles(self, builder, retained):
        request, run = builder.term_turns[0][2:]
        request["revision_before"] = run["revision_after"]
        if retained == "unlaunched":
            run["attempts"] = [{"launched": False}]
        TestGoverningTerms().save(builder)
        missing_session = SESSION if retained == "later-same-session" else OTHER_SESSION
        for number, session in enumerate([missing_session, "fedcba98-7654-3210-fedc-ba9876543210"]):
            builder.issue_comments.append({"id": 170 + number,
                "body": f"<!-- tradecraft:builder-session:v1 session={session} vendor=codex -->",
                "user": {"login": PRODUCER}, "created_at": f"2026-10-05T09:4{number}:00Z"})
        builder.validated_markers = None
        work._evaluate_reach(builder)
        missing = [entry for entry in builder.reach["turns"] if entry["turn_reference"].startswith("bundle:")]
        assert len(missing) == 2 and all(entry["state"] == "unmeasurable" for entry in missing), builder.reach
        for stage in ["ready-reviewers", "proof", "release-report"]:
            assert work._reach_refusal(builder, stage) is not None
        accounts = [{**entry["superset"], "turn_reference": entry["turn_reference"],
                     "reason": entry["uncertainty"], "items": [{"path": item["path"],
                     "disposition": "generator", "generator": "fixture generator", "basis": "Generated fixture."}
                     for item in entry["superset"]["items"]]} for entry in missing]
        payload = {"schema_version": 1, "turns": [], "superset_settlements": accounts}
        builder.issue_comments.append({"id": 175, "user": {"login": PRODUCER},
            "created_at": "2026-10-05T12:00:00Z", "body":
            f"<!-- tradecraft:reach-reading:v1 head={builder.pr['head']['sha']} -->\n\n```json\n{json.dumps(payload)}\n```"})
        builder.validated_markers = None
        assert work._reach_refusal(builder, "proof") is None, builder.reach

    def test_repair_872_native_session_match_does_not_invent_a_missing_turn(self, builder):
        builder.issue_comments.append({"id": 170,
            "body": f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=codex -->",
            "user": {"login": PRODUCER}, "created_at": "2026-10-05T10:03:00Z"})
        builder.validated_markers = None
        work._evaluate_reach(builder)
        assert [entry["dispatch_id"] for entry in builder.reach["turns"]] == ["turn-0"]
        assert builder.reach["state"] == "reading-required"

    def test_C3_authorized_unmatched_session_after_a_retained_return_is_visible(self, builder):
        builder.issue_comments.append({"id": 171, "user": {"login": PRODUCER},
            "created_at": "2026-10-05T10:04:00Z",
            "body": f"<!-- tradecraft:builder-session:v1 session={OTHER_SESSION} vendor=codex -->"})
        builder.validated_markers = None
        work._evaluate_reach(builder)
        assert [entry["state"] for entry in builder.reach["turns"]] == ["reading-required", "unmeasurable"]
        self.reading(builder)
        entry = builder.reach["turns"][1]
        payload = {"schema_version": 1, "turns": [], "superset_settlements": [
            {**entry["superset"], "turn_reference": entry["turn_reference"], "reason": entry["uncertainty"],
             "items": [{"path": item["path"], "disposition": "generator", "generator": "fixture",
                        "basis": "Generated fixture."} for item in entry["superset"]["items"]]}]}
        builder.issue_comments.append({"id": 172, "user": {"login": PRODUCER},
            "created_at": "2026-10-05T12:01:00Z", "body":
            f"<!-- tradecraft:reach-reading:v1 head={builder.pr['head']['sha']} -->\n\n```json\n{json.dumps(payload)}\n```"})
        builder.validated_markers = None
        assert work._reach_refusal(builder, "proof") is None, builder.reach

    @pytest.mark.parametrize("missing", [False, True])
    def test_third_4192950010_adopted_path_keeps_every_PR_turn(self, builder, monkeypatch, missing):
        old = dict(builder.term_registration, active=False)
        root = builder.term_root.parent / "adopted-builder"
        git(builder.holder_root, "worktree", "move", str(builder.term_root), str(root))
        builder.term_root = root
        builder.term_registration = registry_row(root, builder.holder_root, "reach-change")
        monkeypatch.setattr(work, "read_registry", lambda: {"schema_version": 2,
                            "worktrees": [old, builder.term_registration]})
        if missing:
            builder.term_turns[0][2].pop("revision_before")
        request, record = TestGoverningTerms().turn(builder, composed="2026-10-05T10:30:00Z",
            launched="2026-10-05T10:31:00Z", completed="2026-10-05T10:32:00Z")
        request["lineage_branch"] = "reach-change"
        request["revision_before"] = record["revision_after"] = builder.pr["head"]["sha"]
        TestGoverningTerms().save(builder)
        work._evaluate_reach(builder)
        assert [entry["dispatch_id"] for entry in builder.reach["turns"]] == ["turn-0", "turn-1"], builder.reach
        assert builder.reach["state"] == ("unmeasurable" if missing else "reading-required")
        self.reading(builder, superset=missing)
        assert work._reach_refusal(builder, "proof") is None, builder.reach

    def test_third_4192950019_own_session_cannot_hide_an_unselected_bundle(self, builder):
        builder.term_registration["holder_root"] = str(builder.term_root)
        builder.issue_comments.append({"id": 170, "user": {"login": PRODUCER},
            "created_at": "2026-10-05T10:03:00Z",
            "body": f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=codex -->"})
        builder.validated_markers = None
        work._evaluate_reach(builder)
        assert [entry["dispatch_id"] for entry in builder.reach["turns"]] == ["turn-0"], builder.reach
        assert builder.reach["turns"][0]["items"][0]["path"] == "README.md"
        self.reading(builder)
        assert work._reach_refusal(builder, "ready-reviewers") is None

    @pytest.mark.parametrize("outcome", ["error", "interrupted"])
    @pytest.mark.parametrize("missing", [False, True])
    def test_third_4192950026_returned_failure_is_not_pending(self, builder, monkeypatch, capsys, outcome, missing):
        builder.term_registration["active"] = False
        builder.term_turns[0][3]["outcome"] = outcome
        if missing:
            builder.term_turns[0][2].pop("revision_before")
        TestGoverningTerms().save(builder)
        work._evaluate_reach(builder)
        assert not builder.reach["turns"][0]["pending"], builder.reach
        assert builder.reach["state"] == ("unmeasurable" if missing else "reading-required")
        for stage in ["ready-reviewers", "proof", "release-report"]:
            assert self.endpoint(builder, stage, monkeypatch) == []
            assert json.loads(capsys.readouterr().out)["stage"] == "reach-read"
        self.reading(builder, superset=missing)
        for stage in ["ready-reviewers", "proof", "release-report"]:
            self.endpoint(builder, stage, monkeypatch)
            accepted = json.loads(capsys.readouterr().out)
            assert accepted["stage"] == stage and accepted["reach"]["state"] == "clear", accepted

    def test_third_4192950030_duplicate_registry_rows_do_not_affect_reach(self, builder, monkeypatch):
        builder.term_registration["active"] = False
        monkeypatch.setattr(work, "read_registry", lambda: {"schema_version": 2,
                            "worktrees": [builder.term_registration, dict(builder.term_registration)]})
        work._evaluate_reach(builder)
        assert builder.reach["state"] == "reading-required", builder.reach
        assert [entry["dispatch_id"] for entry in builder.reach["turns"]] == ["turn-0"]
        self.reading(builder)
        assert work._reach_refusal(builder, "release-report") is None

    @pytest.mark.parametrize("missing", [False, True])
    def test_third_4192950035_removed_recipient_root_uses_holder_objects(self, builder, missing):
        builder.term_registration["active"] = False
        if missing:
            builder.term_turns[0][2].pop("revision_before")
        TestGoverningTerms().save(builder)
        git(builder.holder_root, "worktree", "remove", str(builder.term_root))
        work._evaluate_reach(builder)
        assert builder.reach["state"] == ("unmeasurable" if missing else "reading-required"), builder.reach
        entry, = builder.reach["turns"]
        assert (entry["superset"]["items"] if missing else entry["items"])[0]["path"] == "README.md", entry
        self.reading(builder, superset=missing)
        assert work._reach_refusal(builder, "proof") is None

    def test_third_4192950042_another_holder_checkout_keeps_PR_reach(self, builder):
        root = builder.holder_root.parent / "another-holder"
        git(builder.holder_root, "clone", "--shared", str(builder.holder_root), str(root))
        builder.holder_root = root
        work._evaluate_reach(builder)
        assert builder.reach["state"] == "reading-required", builder.reach
        assert builder.reach["turns"][0]["items"][0]["path"] == "README.md"
        self.reading(builder)
        assert work._reach_refusal(builder, "ready-reviewers") is None

    @pytest.mark.parametrize("scope", ["sibling", "released", "released-removed"])
    def test_repair_872_second_sessions_are_scoped_by_their_retained_lineage(self, builder, monkeypatch, scope):
        builder.instalment = builder.term_registration["instalment"] = "A"
        builder.term_turns[0][2]["instalment"] = "A"
        TestGoverningTerms().save(builder)
        other_root = builder.holder_root.parent / "other-builder"
        git(builder.holder_root, "worktree", "add", "-b", "other-reach", str(other_root))
        other = registry_row(other_root, builder.holder_root, "other-reach")
        other.update(instalment="B", active=scope == "sibling")
        request = deepcopy(builder.term_turns[0][2])
        request.update(dispatch_id="other-turn", root=str(other_root), lineage_branch="other-reach",
                       lineage_pull_request=8, instalment="B", launched_at="2026-10-05T10:03:00Z")
        request["requested"]["session_id"] = OTHER_SESSION
        record = deepcopy(builder.term_turns[0][3])
        record.update(dispatch_id="other-turn", completed_at="2026-10-05T10:04:00Z")
        record["attempts"][0]["observed"]["session_id"] = OTHER_SESSION
        folder = builder.record_root / "other-turn"
        folder.mkdir()
        (folder / "result.md.request.json").write_bytes(work.records.json_bytes(request))
        (folder / "result.md.run.json").write_bytes(work.records.json_bytes(record))
        if scope == "released-removed":
            git(builder.holder_root, "worktree", "remove", str(other_root))
        monkeypatch.setattr(work, "read_registry", lambda: {"schema_version": 2,
                            "worktrees": [builder.term_registration, other]})
        builder.issue_comments.append({"id": 170, "user": {"login": PRODUCER},
            "created_at": "2026-10-05T10:05:00Z",
            "body": f"<!-- tradecraft:builder-session:v1 session={OTHER_SESSION} vendor=codex -->"})
        builder.validated_markers = None
        self.reading(builder)
        work._evaluate_reach(builder)
        assert builder.reach["state"] == "clear", builder.reach
        assert [entry["dispatch_id"] for entry in builder.reach["turns"]] == ["turn-0"]
        # No retained evidence anywhere still owes its own historical account.
        builder.issue_comments.append({"id": 171, "user": {"login": PRODUCER},
            "created_at": "2026-10-05T09:40:00Z",
            "body": "<!-- tradecraft:builder-session:v1 session=fedcba98-7654-3210-fedc-ba9876543210 vendor=codex -->"})
        builder.validated_markers = None
        work._evaluate_reach(builder)
        missing = [entry for entry in builder.reach["turns"] if entry["state"] == "unmeasurable"]
        assert len(missing) == 1 and missing[0]["turn_reference"].startswith("bundle:"), builder.reach

    @pytest.mark.parametrize("orphan", ["missing-run", "unreadable-run", "foreign-host"])
    def test_repair_872_second_older_orphan_is_settleable_after_a_return(self, builder, orphan):
        request, record = builder.term_turns[0][2:]
        after = record["revision_after"]
        record.pop("completed_at")
        record["launcher_process"] = {"host": "another-host", "pid": 1, "birth": "unknown"}
        resumed, completed = TestGoverningTerms().turn(builder, composed="2026-10-05T10:30:00Z",
            launched="2026-10-05T10:31:00Z", completed="2026-10-05T10:32:00Z")
        resumed["lineage_branch"] = "reach-change"
        resumed["revision_before"] = completed["revision_after"] = after
        TestGoverningTerms().save(builder)
        if orphan == "missing-run":
            builder.term_turns[0][1].unlink()
        elif orphan == "unreadable-run":
            builder.term_turns[0][1].write_bytes(b"{")
        work._evaluate_reach(builder)
        entry = builder.reach["turns"][0]
        assert not entry["pending"], builder.reach
        assert work._reach_refusal(builder, "proof") is not None
        self.reading(builder, superset=orphan != "foreign-host")
        work._evaluate_reach(builder)
        assert builder.reach["state"] == "clear", builder.reach

    @pytest.mark.parametrize("orphan", ["missing-run", "foreign-host"])
    def test_repair_872_second_latest_orphan_has_a_reach_settlement(self, builder, orphan):
        record = builder.term_turns[0][3]
        record.pop("completed_at")
        record["launcher_process"] = {"host": "another-host", "pid": 1, "birth": "unknown"}
        TestGoverningTerms().save(builder)
        if orphan == "missing-run":
            builder.term_turns[0][1].unlink()
        work._evaluate_reach(builder)
        assert not builder.reach["turns"][0]["pending"]
        assert work.work_recovery.latest_stopped(builder, "build") is not None
        self.reading(builder, superset=orphan == "missing-run")
        assert work._reach_refusal(builder, "proof") is None

    @pytest.mark.parametrize("root", ["missing", None, []])
    def test_repair_872_second_malformed_older_request_is_visible_and_settleable(self, builder, monkeypatch, root):
        request, record = builder.term_turns[0][2:]
        if root == "missing":
            request.pop("root")
        else:
            request["root"] = root
        record.pop("completed_at")
        monkeypatch.setattr(work.lifecycle, "liveness", lambda _: "stopped")
        resumed, completed = TestGoverningTerms().turn(builder, composed="2026-10-05T10:30:00Z",
            launched="2026-10-05T10:31:00Z", completed="2026-10-05T10:32:00Z")
        resumed["lineage_branch"] = "reach-change"
        resumed["revision_before"] = completed["revision_after"] = builder.pr["head"]["sha"]
        TestGoverningTerms().save(builder)
        work._evaluate_reach(builder)
        entry = builder.reach["turns"][0]
        assert entry["state"] == "reading-required" and entry["items"], builder.reach
        self.reading(builder)
        work._evaluate_reach(builder)
        assert builder.reach["state"] == "clear", builder.reach

    @pytest.mark.parametrize("failure", [KeyError, TypeError, RuntimeError])
    @pytest.mark.parametrize("location", ["discovery", "measurement", "markers"])
    def test_repair_872_second_unexpected_reach_failure_is_a_report(self, builder, monkeypatch, capsys, failure, location):
        def fail(*_args, **_kwargs):
            raise failure("planted reach failure")
        owner, name = {"discovery": (work.lifecycle, "launch_bundles"),
                       "measurement": (build_reach, "evaluate"),
                       "markers": (work, "validate_marker_claims")}[location]
        monkeypatch.setattr(owner, name, fail)
        for stage in ["ready-reviewers", "proof", "release-report"]:
            refusal = work._reach_refusal(builder, stage)
            assert refusal.reason == "reach-unmeasurable"
            assert failure.__name__ in refusal.detail and "planted reach failure" in refusal.detail
        work._emit_report({"status": "read-only-report"}, builder)
        reported = json.loads(capsys.readouterr().out)
        assert reported["reach"]["state"] == "unmeasurable"
        assert reported["reach"]["current_head"] == builder.pr["head"]["sha"]
        if location == "discovery":
            environments = reported["implementer_environments"]
            assert environments["status"] == "unknown" and environments["attempts"] == []
            assert failure.__name__ in environments["reason"] and "planted reach failure" in environments["reason"]
        self.reading(builder, superset=True)
        assert work._reach_refusal(builder, "proof") is None, builder.reach

    def test_repair_872_second_run_error_keeps_original_failure_when_reach_fails(self, builder, monkeypatch, capsys):
        def collected(*_args, **_kwargs):
            builder.version_obligation = work._version_report({}, "fixture undeclared policy")
            return builder
        monkeypatch.setattr(work, "_read_policy_state", collected)
        monkeypatch.setattr(work, "prepare_use_evidence", lambda *_: None)
        monkeypatch.setattr(work, "decide", lambda *_: work.Decision("build", True, None, "fixture"))
        monkeypatch.setattr(work, "_reported_decision", lambda _state, decision: decision)
        def bad_reach(*_args, **_kwargs):
            raise TypeError("planted evaluator failure")
        monkeypatch.setattr(build_reach, "evaluate", bad_reach)
        def executor(*_args):
            raise work.WorkError("original builder refusal")
        arguments = ["run", "build", "--repo", builder.repo, "--issue", str(builder.issue_number),
                     "--root", str(builder.holder_root)]
        args = work.parser().parse_args(arguments)
        with pytest.raises(work.WorkError, match="original builder refusal") as raised:
            work._run(args, transport=self.transport(builder), executor=executor)
        assert raised.value.reach["state"] == "unmeasurable"
        assert "TypeError" in raised.value.reach["turns"][0]["uncertainty"]
        monkeypatch.setattr(work, "run", lambda _args: work._run(_args, transport=self.transport(builder), executor=executor))
        assert work.main(arguments) == 1
        output = capsys.readouterr()
        report = json.loads(output.out)
        assert report["reason"] == "original builder refusal" and report["reach"]["state"] == "unmeasurable"
        assert "Traceback" not in output.err

    @pytest.mark.parametrize("settlement", ["recorded", "superset"])
    @pytest.mark.parametrize("stage", ["ready-reviewers", "proof", "release-report"])
    def test_repair_872_stopped_turn_is_settleable_after_completed_resume(self, builder, monkeypatch, capsys,
                                                                       settlement, stage):
        request, run = builder.term_turns[0][2:]
        after = run["revision_after"]
        run.pop("completed_at")
        run["lifecycle"] = "running"
        dead = work.lifecycle.process_identity()
        dead["birth"] += "dead"
        run["launcher_process"] = dead
        assert work.lifecycle.liveness(run) == "stopped"
        if settlement != "recorded":
            request.pop("revision_before")
        TestGoverningTerms().save(builder)
        resumed_request, resumed_run = TestGoverningTerms().turn(builder, composed="2026-10-05T10:30:00Z",
            launched="2026-10-05T10:31:00Z", completed="2026-10-05T10:32:00Z")
        resumed_request["lineage_branch"] = "reach-change"
        resumed_request["revision_before"] = resumed_run["revision_after"] = after
        TestGoverningTerms().save(builder)
        assert work.work_recovery.latest_stopped(builder, "build") is None
        work._evaluate_reach(builder)
        assert not builder.reach["turns"][0]["pending"], builder.reach
        assert self.endpoint(builder, stage, monkeypatch) == []
        assert json.loads(capsys.readouterr().out)["stage"] == "reach-read"
        self.reading(builder, superset=settlement == "superset")
        self.endpoint(builder, stage, monkeypatch)
        report = json.loads(capsys.readouterr().out)
        assert report["stage"] == stage and report["reach"]["state"] == "clear", report

    @pytest.mark.parametrize("unresolved", ["active", "spawn", "cleanup", "unlaunched-successor"])
    def test_repair_872_completed_successor_does_not_discharge_unresolved_recovery(self, builder, monkeypatch, unresolved):
        run = builder.term_turns[0][3]
        run.pop("completed_at")
        run["lifecycle"] = "running"
        monkeypatch.setattr(work.lifecycle, "liveness", lambda record: "active" if unresolved == "active" else "stopped")
        if unresolved == "spawn":
            run["launch_unresolved"] = True
        elif unresolved == "cleanup":
            run["cleanup_proven"] = False
        request, later = TestGoverningTerms().turn(builder, composed="2026-10-05T10:30:00Z",
            launched="2026-10-05T10:31:00Z", completed="2026-10-05T10:32:00Z")
        request["lineage_branch"] = "reach-change"
        request["revision_before"] = later["revision_after"] = builder.pr["head"]["sha"]
        if unresolved == "unlaunched-successor":
            later["attempts"] = [{"launched": False}]
        TestGoverningTerms().save(builder)
        work._evaluate_reach(builder)
        if unresolved == "active":
            assert not builder.reach["turns"][0]["pending"] and builder.reach["turns"][1]["pending"]
        else:
            assert not builder.reach["turns"][0]["pending"]
            assert builder.reach["state"] == "reading-required"

    def test_C3_siblings_released_lineage_and_observed_missing_inventory(self, builder, monkeypatch):
        builder.instalment = "A"
        builder.term_registration["instalment"] = "A"
        builder.term_turns[0][2]["instalment"] = "A"
        TestGoverningTerms().save(builder)
        sibling = dict(builder.term_turns[0][2])
        sibling.update(dispatch_id="sibling", root=str(builder.holder_root), lineage_branch="other", instalment="B")
        folder = builder.record_root / "sibling"
        folder.mkdir()
        (folder / "result.md.request.json").write_bytes(work.records.json_bytes(sibling))
        sibling_record = deepcopy(builder.term_turns[0][3])
        sibling_record["dispatch_id"] = "sibling"
        sibling_record["attempts"][0]["observed"]["session_id"] = OTHER_SESSION
        (folder / "result.md.run.json").write_bytes(work.records.json_bytes(sibling_record))
        other = registry_row(builder.holder_root, builder.holder_root, "other")
        other["instalment"] = "B"
        builder.term_registration["active"] = False
        monkeypatch.setattr(work, "read_registry", lambda: {"schema_version": 2,
                                                             "worktrees": [builder.term_registration, other]})
        work._evaluate_reach(builder)
        assert [turn["dispatch_id"] for turn in builder.reach["turns"]] == ["turn-0"]
        for path in builder.term_turns[0][:2]:
            path.unlink()
        builder.issue_comments.append({"id": 152, "body": f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=codex -->",
                                        "user": {"login": PRODUCER}, "created_at": "2026-10-05T10:02:00Z"})
        builder.validated_markers = None
        work._evaluate_reach(builder)
        entry, = builder.reach["turns"]
        assert entry["turn_reference"].startswith("bundle:") and entry["superset"]["items"]
        self.reading(builder, superset=True)
        work._evaluate_reach(builder)
        assert builder.reach["state"] == "clear", builder.reach

    @pytest.mark.parametrize("violation", ["forged", "quoted", "surface", "attributes", "stale"])
    def test_C4_marker_provenance_and_head_claims(self, builder, violation):
        comment = self.reading(builder)
        if violation == "forged":
            comment["user"]["login"] = "intruder"
        elif violation == "quoted":
            comment["body"] = "\n".join("> " + line for line in comment["body"].splitlines())
        elif violation == "surface":
            builder.issue_comments.remove(comment)
            builder.pr_comments.append(comment)
        elif violation == "attributes":
            comment["body"] = comment["body"].replace("head=", "unknown=x head=", 1)
        else:
            comment["body"] = comment["body"].replace(builder.pr["head"]["sha"], "f" * 40)
        builder.validated_markers = None
        work._evaluate_reach(builder)
        assert builder.reach["state"] == "reading-required"
        assert builder.invalid_marker_claims or builder.quotation_claims or builder.reach["diagnostics"]

    def test_C6_reach_never_changes_term_delivery_or_whole_change_reading(self, builder, monkeypatch):
        monkeypatch.setattr(work, "_governing_terms_decision", REAL_GOVERNING_TERMS)
        assert work._governing_terms_decision(builder) is None
        self.reading(builder)
        work.validate_marker_claims(builder)
        assert work._governing_terms_decision(builder) is None
        assert [source.name for source in work._governing_sources(builder)] == ["affirmed-brief"]
        # A genuine amendment still requires delivery; reach cannot erase it.
        builder.issue_comments.append({"id": 160, "body": MECHANICAL + "\nNew governing row.",
                                        "created_at": "2026-10-05T13:00:00Z", "user": {"login": PRODUCER}})
        builder.validated_markers = None
        work.validate_marker_claims(builder)
        assert work._governing_terms_decision(builder).reason == "governing-record-not-built"

    def test_C6_reach_does_not_supply_holder_reading_reopen_artifact_or_erase_amendment(self, builder, monkeypatch):
        builder.issue_comments[0]["body"] = AFFIRMED
        builder.issue_comments[1:1] = [
            {"id": 102, "body": ARTIFACT, "user": {"login": PRODUCER}, "created_at": "2026-10-05T09:01:00Z"},
            {"id": 103, "body": _settled("unobtainable"), "user": {"login": PRODUCER}, "created_at": "2026-10-05T09:02:00Z"}]
        builder.validated_markers = None
        self.reading(builder)
        assert work.decide(builder, RULES).stage == "holder-read"
        assert builder.artifact_phase.latest_holder_reading is None
        assert builder.artifact_phase.latest_settlement is not None
        builder.issue_comments.append({"id": 104, "body": HOLDER, "user": {"login": PRODUCER},
                                       "created_at": "2026-10-05T09:03:00Z"})
        builder.validated_markers = None
        request, run = TestGoverningTerms().turn(builder, composed="2026-10-05T10:30:00Z",
                                                launched="2026-10-05T10:31:00Z", completed="2026-10-05T10:32:00Z")
        request["lineage_branch"] = "reach-change"
        request["revision_before"] = run["revision_after"] = builder.pr["head"]["sha"]
        TestGoverningTerms().save(builder)
        monkeypatch.setattr(work, "_governing_terms_decision", REAL_GOVERNING_TERMS)
        work.validate_marker_claims(builder)
        assert work._governing_terms_decision(builder) is None
        phase = builder.artifact_phase
        assert [m.name for m in work._governing_sources(builder)] == ["affirmed-brief", "artifact", "holder-reading"]
        builder.issue_comments.append({"id": 160, "body": _holder_reading("Owner ruling: amended accepted row."),
                                       "created_at": "2026-10-05T13:00:00Z", "user": {"login": PRODUCER}})
        builder.validated_markers = None
        work.validate_marker_claims(builder)
        assert builder.artifact_phase.latest_settlement == phase.latest_settlement
        assert work._governing_terms_decision(builder).reason == "governing-record-not-built"
        newer_reach = self.reading(builder)
        newer_reach["created_at"] = "2026-10-05T14:00:00Z"
        builder.validated_markers = None
        work.validate_marker_claims(builder)
        assert work._governing_terms_decision(builder).reason == "governing-record-not-built"
        assert builder.artifact_phase.latest_holder_reading.attributes["result"] == "amended"

    @pytest.mark.parametrize("stage", ["ready-reviewers", "proof", "release-report"])
    def test_C5_head_movement_before_effects_requires_recollection(self, builder, stage, monkeypatch):
        self.reading(builder)
        transport = self.transport(builder)
        transport.head = "f" * 40
        effects = []
        monkeypatch.setattr(work, "read_state", lambda *_: builder)
        monkeypatch.setattr(work, "prepare_use_evidence", lambda *_: None)
        monkeypatch.setattr(work, "_publish_proof_comment", lambda *_: effects.append("publication"))
        monkeypatch.setattr(work, "_rerun_gate_evaluations", lambda *_: effects.append("rerun"))
        with pytest.raises(work.WorkError, match="head or base changed"):
            if stage == "ready-reviewers":
                work._execute_ready_reviewers(transport, builder, RULES, None, None)
            elif stage == "proof":
                work._execute_proof(transport, builder, builder.holder_root, RULES,
                                    builder.holder_root / POLICY_PATH, None, None)
            else:
                work.execute_stage(builder, work.Decision(stage, False, None, "holder-named-stage"),
                                   builder.holder_root, None, transport=transport, rules=RULES)
        assert effects == [] and transport.operations == []

    def test_C5_new_turn_evidence_before_ready_effect_is_recollected(self, builder, capsys):
        self.reading(builder)
        transport = self.transport(builder)
        original_get = transport.get
        seen = []
        def moved(endpoint, *, paginate=False):
            seen.append(endpoint)
            if endpoint.endswith("/issues/7"):
                builder.term_turns[0][2].pop("revision_before")
                TestGoverningTerms().save(builder)
            return original_get(endpoint, paginate=paginate)
        transport.get = moved
        work._execute_ready_reviewers(transport, builder, RULES, None, None)
        report = json.loads(capsys.readouterr().out)
        assert report["stage"] == "reach-read" and report["reach"]["state"] == "unmeasurable"
        assert transport.operations == []

    def test_C1_report_remains_visible_on_earlier_floor_route(self, builder):
        builder.floor_public = None
        decision = work.decide(builder, RULES)
        assert decision.stage == "floor"
        assert decision.reach["state"] == "reading-required"
        assert decision.reach["turns"][0]["items"][0]["path"] == "README.md"
        builder.term_turns[0][2]["revision_before"] = builder.term_turns[0][3]["revision_after"]
        TestGoverningTerms().save(builder)
        assert work.decide(builder, RULES).reach["state"] == "clear"

    def test_C1_exception_report_preserves_reach_without_raw_output(self, builder, monkeypatch, capsys):
        work._evaluate_reach(builder)
        def fail(_args):
            error = work.WorkError("named endpoint evidence unavailable")
            error.reach, error.stage, error.head = builder.reach, "proof", builder.pr["head"]["sha"]
            raise error
        monkeypatch.setattr(work, "run", fail)
        assert work.main(["run", "proof", "--repo", builder.repo, "--issue", "12",
                          "--root", str(builder.holder_root)]) == 1
        report = json.loads(capsys.readouterr().out)
        assert report["reach"] == builder.reach and report["stage"] == "proof"
        assert report["raw_output"] is None

    def test_C6_proof_wire_is_identical_before_and_after_reach_account(self, builder):
        builder.policy_sources = work._capture_policy_snapshot(
            builder.holder_root, builder.repo, builder.holder_root / POLICY_PATH,
            enforce_clean=True).sources
        work.validate_marker_claims(builder)
        before = work.compose_proof(builder, RULES)
        self.reading(builder)
        work.validate_marker_claims(builder)
        after = work.compose_proof(builder, RULES)
        assert before == after
        assert "reach" not in before and "reach" not in before["policy"]

    @pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
    @pytest.mark.parametrize("mechanical", [True, False])
    @pytest.mark.parametrize("artifact_present", [True, False])
    def test_C7_all_composed_builder_prompts_and_holder_procedure(self, stage, mechanical, artifact_present):
        fixture = state(MECHANICAL if mechanical else AFFIRMED,
                        *([ARTIFACT, _settled("unobtainable"), HOLDER] if artifact_present else []))
        prompt = work._stage_prompt(fixture, work.Decision(stage, True, "resume", "builder-resolved-catch-up"),
                                    floor_command="python fixture-check.py").decode()
        assert build_reach.PRESERVATION in prompt
        assert build_reach.PRESERVATION not in work._stage_prompt(fixture, work.Decision("artifact", True, "fresh", "fixture")).decode()
        for relative in [Path("SKILL.md"), Path("references") / "reach.md"]:
            prose = (LIB.parent / "skills" / "work" / relative).read_text(encoding="utf-8")
            assert build_reach.PRESERVATION in prose
            assert '"should also go" notes alongside the reach report' in prose
            assert "even when the report flags nothing" in prose


class TestGoverningTerms:
    @pytest.fixture(autouse=True)
    def already_built_terms(self):
        # Exercise the production prerequisite, including the real run endpoint.
        pass

    @pytest.fixture
    def builder(self, tmp_path, monkeypatch):
        holder = repository(tmp_path, "terms-holder")
        root = tmp_path / "terms-builder"
        git(holder, "worktree", "add", "-b", "terms-change", str(root))
        row = registry_row(root, holder, "terms-change")
        monkeypatch.setattr(work, "read_registry", lambda: {"schema_version": 2, "worktrees": [row]})
        fixture = state(AFFIRMED, ARTIFACT, _settled("unobtainable"), HOLDER,
                        pr=True, draft=False, paths=["README.md"],
                        config=work.WorkConfig(marker_producers=frozenset({PRODUCER})))
        fixture.pr["head"]["ref"] = "terms-change"
        fixture.floor_public = {"outcome": "ci-met", "head": SHA}
        fixture.pr_comments = [{"id": 71, "user": {"login": PRODUCER},
                                "body": f"<!-- tradecraft:proof:v1 head={SHA} -->"}]
        fixture.proof_current = True
        fixture.checks = [gate_check()]
        store = tmp_path / "term-dispatches"
        fixture.record_root, fixture.holder_root = store, holder
        monkeypatch.setattr(work.records, "default_record_root", lambda: store)
        for index, comment in enumerate(fixture.issue_comments):
            comment.update(id=100 + index, created_at=f"2026-10-05T09:0{index}:00Z",
                           html_url=f"https://github.com/example/product/issues/12#issuecomment-{100 + index}")
        fixture.term_root = root
        fixture.term_registration = row
        fixture.term_turns = []
        self.turn(fixture)
        return fixture

    def post(self, fixture, body, *, stamp="2026-10-05T11:00:00Z", author=PRODUCER):
        identity = 200 + len(fixture.issue_comments)
        comment = {"id": identity, "body": body, "user": {"login": author}, "created_at": stamp,
                   "html_url": f"https://github.com/example/product/issues/12#issuecomment-{identity}"}
        fixture.issue_comments.append(comment)
        return comment

    def amendment(self, fixture, carrier="reading"):
        if carrier in {"brief", "unchanged-brief", "mechanical"}:
            brief = MECHANICAL if carrier == "mechanical" else AFFIRMED
            comment = self.post(fixture, brief + ("\nChanged accepted row." if carrier == "brief" else ""))
            if carrier != "mechanical":
                self.post(fixture, ARTIFACT, stamp="2026-10-05T11:01:00Z")
                self.post(fixture, _settled("unobtainable", brief=comment["body"]), stamp="2026-10-05T11:02:00Z")
                self.post(fixture, HOLDER, stamp="2026-10-05T11:03:00Z")
        else:
            comment = self.post(fixture, _holder_reading("Whole accepted row: build the changed product behavior."))
        return comment

    def turn(self, fixture, *, stage="build", composed="2026-10-05T10:00:00Z",
             launched="2026-10-05T10:01:00Z", completed="2026-10-05T10:02:00Z",
             session=SESSION, origin="entrance", snapshot=None):
        work.validate_marker_claims(fixture)
        prompt = work._stage_prompt(fixture, work.Decision(stage, True, "resume", "fixture"),
                                    branch="terms-change", floor_command="python fixture-check.py")
        number = len(fixture.term_turns)
        folder = fixture.record_root / f"turn-{number}"
        folder.mkdir(parents=True)
        dispatch = folder / "result.md.dispatch.bin"
        dispatch.write_bytes(prompt)
        context = folder / "result.md.context.bin"
        context.write_bytes(b"One bounded stage.\n")
        effective_digest = hashlib.sha256(context.read_bytes() + b"\n\n" + prompt).hexdigest()
        evidence = {"origin": origin, "composed_at": composed,
                    "dispatch_sha256": hashlib.sha256(prompt).hexdigest(),
                    "effective_input_sha256": effective_digest}
        if origin == "entrance":
            evidence["sources"] = (snapshot if snapshot is not None else
                                   [work._governing_identity(marker) for marker in work._governing_sources(fixture)])
        request = {"schema_version": 2, "dispatch_id": f"turn-{number}", "work": "example/product#12",
                   "stage": stage, "producer_version": work.records.producer_version(),
                   "root": str(fixture.term_root), "lineage_branch": "terms-change",
                   "lineage_pull_request": fixture.pr["number"] if fixture.pr else None,
                   "launched_at": launched, "input": str(dispatch),
                   "context": {"path": str(context)}, "effective_input_sha256": effective_digest,
                   "prompt_composition": evidence,
                   "requested": {"vendor": "codex", "session_id": session, "continuity": "resume"}}
        run = {"schema_version": 2, "dispatch_id": f"turn-{number}", "actual_vendor": "codex",
               "completed_at": completed, "outcome": "success", "lifecycle": "completed",
               "revision_after": SHA,
               "attempts": [{"launched": True, "elapsed_seconds": 1,
                             "observed": {"session_id": session}}]}
        request_path, run_path = folder / "result.md.request.json", folder / "result.md.run.json"
        fixture.term_turns.append((request_path, run_path, request, run))
        self.save(fixture)
        return request, run

    def save(self, fixture):
        for request_path, run_path, request, run in fixture.term_turns:
            request_path.write_bytes(work.records.json_bytes(request))
            run_path.write_bytes(work.records.json_bytes(run))

    def due(self, fixture, comment, *, runnable=True):
        decision = work.decide(fixture, RULES)
        assert (decision.stage, decision.dispatch, decision.continuity) == ("build", runnable, "resume")
        assert decision.status == ("runnable" if runnable else "holder-owned")
        for value in [str(comment["id"]), comment["html_url"], comment.get("created_at")]:
            if value:
                assert value in decision.detail
        assert "Run build on the resumed builder" in decision.detail
        return decision

    @pytest.mark.parametrize("carrier", ["brief", "reading", "unchanged-brief", "mechanical"])
    @pytest.mark.parametrize("downstream", ["floor", "ready-reviewers", "use", "proof", "release-report"])
    def test_C1_record_precedes_every_downstream_route(self, builder, carrier, downstream):
        if downstream == "floor":
            builder.floor_public = None
        elif downstream == "ready-reviewers":
            builder.pr["draft"] = True
        elif downstream == "use":
            builder.changed_paths = ["lib/runtime.py"]
        elif downstream == "proof":
            builder.pr_comments = []
        comment = self.amendment(builder, carrier)
        decision = self.due(builder, comment)
        assert "turn-0" in decision.detail

    @pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
    def test_repair_866_owner_row_ruling_overrides_only_its_affirmed_row(self, builder, stage):
        self.post(builder, _holder_reading("Owner ruling: replace row 1 whole; other rows remain affirmed."))
        work.validate_marker_claims(builder)
        prompt = work._stage_prompt(builder, work.Decision(stage, True, "resume", "fixture"),
                                    floor_command="python fixture-check.py").decode()
        assert "A holder reading recording the owner's ruling on an affirmed row governs that row" in prompt
        assert "The affirmed brief otherwise remains binding over the artifact and readings." in prompt
        assert "The affirmed brief remains binding over both." not in prompt
        assert builder.issue_comments[0]["body"] in prompt
        assert builder.issue_comments[-1]["body"] in prompt

    @pytest.mark.parametrize("failure", ["no-bundle", "unavailable", "error", "interrupted"])
    def test_repair_866_unlaunched_first_builder_stays_fresh(self, builder, monkeypatch, failure):
        _request, run = self.never_launched(builder)
        if failure == "no-bundle":
            for request_path, run_path, *_ in builder.term_turns:
                request_path.unlink()
                run_path.unlink()
            builder.term_turns.clear()
        else:
            run["outcome"] = failure
            self.save(builder)
        decision = work.decide(builder, RULES)
        assert (decision.stage, decision.dispatch, decision.continuity) == ("build", True, "fresh")
        assert work._named_continuity(builder, "build", decision) == "fresh"
        launches = []
        monkeypatch.setattr(work, "create_implementation_root", lambda *_a: pytest.fail("created another tree"))
        monkeypatch.setattr(work, "publish_implementation_branch", lambda *_a: None)
        def launch(command, **_kwargs):
            launches.append(command)
            assert "--resume" not in command
            assert Path(command[command.index("--root") + 1]) == builder.term_root
            return subprocess.CompletedProcess(command, 0)
        monkeypatch.setattr(work, "_recipient_run", launch)
        assert self.endpoint(builder, monkeypatch, "build") == 0
        assert len(launches) == 1

    @pytest.mark.parametrize("stage", ["floor", "review-disposition"])
    @pytest.mark.parametrize("outcome", ["completed_no_output", "unavailable"])
    @pytest.mark.parametrize("current", [False, True])
    def test_repair_866_completed_failure_neither_delivers_nor_undoes_delivery(
            self, builder, stage, outcome, current):
        comment = self.amendment(builder)
        if current:
            self.turn(builder, composed="2026-10-05T12:00:00Z", launched="2026-10-05T12:01:00Z",
                      completed="2026-10-05T12:02:00Z")
        request, run = self.turn(builder, stage=stage, composed="2026-10-05T13:00:00Z",
                                 launched="2026-10-05T13:01:00Z", completed="2026-10-05T13:02:00Z")
        run["outcome"] = outcome
        if outcome == "unavailable":
            request["requested"]["session_id"] = None
            run["attempts"] = [{"launched": False, "observed": {}}]
        self.save(builder)
        if current:
            builder.floor_public = None
            assert work.decide(builder, RULES).stage == "floor"
            builder.floor_public = {"outcome": "ci-met", "head": SHA}
            assert work._governing_terms_decision(builder) is None
        else:
            self.due(builder, comment)

    @pytest.mark.parametrize("unresolved", ["unfinished", "spawn", "cleanup", "schema", "vendor"])
    def test_repair_866_failed_later_attempt_keeps_recovery_refusals(self, builder, unresolved):
        request, run = self.turn(builder, stage="floor", launched="2026-10-05T13:01:00Z")
        run["outcome"] = "completed_no_output"
        if unresolved == "unfinished":
            run.pop("completed_at")
        elif unresolved == "spawn":
            run["launch_unresolved"] = True
        elif unresolved == "cleanup":
            run["cleanup_proven"] = False
        elif unresolved == "schema":
            request["schema_version"] = 1
        else:
            run["actual_vendor"] = "claude"
        self.save(builder)
        comparison = work._governing_terms_decision(builder)
        assert comparison is not None and not comparison.dispatch
        decision = work.decide(builder, RULES)
        assert not decision.dispatch and decision.status == "holder-owned"

    @pytest.mark.parametrize("current", [False, True])
    def test_repair_866_successful_floor_after_failed_repair_preserves_build_delivery(self, builder, current):
        comment = self.amendment(builder)
        if current:
            self.turn(builder, composed="2026-10-05T12:00:00Z", launched="2026-10-05T12:01:00Z",
                      completed="2026-10-05T12:02:00Z")
        _request, run = self.turn(builder, stage="review-disposition", composed="2026-10-05T13:00:00Z",
                                  launched="2026-10-05T13:01:00Z", completed="2026-10-05T13:02:00Z")
        run["outcome"] = "completed_no_output"
        self.save(builder)
        self.turn(builder, stage="floor", composed="2026-10-05T14:00:00Z",
                  launched="2026-10-05T14:01:00Z", completed="2026-10-05T14:02:00Z")
        if current:
            assert work.decide(builder, RULES).stage == "release-report"
        else:
            self.due(builder, comment)

    @pytest.mark.parametrize("released", [False, True])
    @pytest.mark.parametrize("discovery_error", [False, True])
    def test_repair_866_named_merged_build_is_fresh_and_requires_release(
            self, builder, monkeypatch, capsys, released, discovery_error):
        builder.merged_pr = {**builder.pr, "state": "closed", "merged_at": "2026-10-05T14:00:00Z"}
        builder.pr = None
        self.post(builder, f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=codex -->")
        builder.term_registration["active"] = not released
        if discovery_error:
            def broken(*_a):
                raise work.WorkError("retained discovery unavailable")
            monkeypatch.setattr(work.work_recovery, "launches", broken)
        fresh = builder.term_root.parent / "fresh-builder"
        git(builder.holder_root, "worktree", "add", "-b", "fresh-change", str(fresh))
        creations, launches = [], []
        def create(*_a):
            creations.append(fresh)
            return fresh, "fresh-change"
        monkeypatch.setattr(work, "create_implementation_root", create)
        monkeypatch.setattr(work, "publish_implementation_branch", lambda *_a: None)
        def launch(command, **_kwargs):
            launches.append(command)
            assert "--resume" not in command
            assert Path(command[command.index("--root") + 1]) == fresh
            return subprocess.CompletedProcess(command, 0)
        monkeypatch.setattr(work, "_recipient_run", launch)
        assert self.endpoint(builder, monkeypatch, "build") == 0
        output = capsys.readouterr().out
        if released:
            assert creations == [fresh] and len(launches) == 1
        else:
            report = json.loads(output)
            assert not creations and not launches
            assert report["reason"] == "fresh-build-requires-released-registration"

    @pytest.mark.parametrize("boundary", ["stopped", "launches"])
    def test_repair_866_unmerged_named_build_contains_discovery_error(self, builder, monkeypatch, boundary):
        builder.pr = None
        def broken(*_a):
            raise work.WorkError("retained discovery unavailable")
        monkeypatch.setattr(work.work_recovery, "launches", broken)
        if boundary == "launches":
            monkeypatch.setattr(work.work_recovery, "latest_stopped", lambda *_a: None)
        assert work._named_continuity(builder, "build", work.Decision("waiting", False, None, "fixture")) == "resume"

    def test_repair_866_ambiguous_registrations_need_holder_instalment(self, builder, monkeypatch):
        own = builder.term_registration
        own["instalment"] = "A"
        sibling = {**own, "root": str(builder.term_root.parent / "sibling"), "branch": "sibling-change",
                   "instalment": "B"}
        monkeypatch.setattr(work, "read_registry", lambda: {"schema_version": 2, "worktrees": [own, sibling]})
        decision = work.decide(builder, RULES)
        assert not decision.dispatch and decision.stage != "build"
        assert decision.status == "holder-owned" and "--instalment" in decision.detail
        builder.instalment = "A"
        assert work.decide(builder, RULES).stage == "release-report"

    def test_repair_866_named_build_reports_unreadable_discovery_without_launch(
            self, builder, monkeypatch, capsys):
        def broken(*_a):
            raise work.WorkError("retained builder discovery unavailable")
        monkeypatch.setattr(work.work_recovery, "launches", broken)
        monkeypatch.setattr(work, "_recipient_run", lambda *_a, **_k: pytest.fail("launched without discovery"))
        assert self.endpoint(builder, monkeypatch, "build") == 0
        report = json.loads(capsys.readouterr().out)
        assert not report["dispatch"] and report["reason"] == "resume-bundle-invalid-for-build"
        assert "retained builder discovery unavailable" in report["detail"]
        assert builder.issue_comments[0]["html_url"] in report["detail"]
        assert "Run build on the resumed builder" in report["detail"]

    @pytest.mark.parametrize("bundle", [False, True])
    def test_repair_866_unreadable_registry_returns_to_holder(self, builder, monkeypatch, bundle):
        if not bundle:
            builder.pr = None
            for request_path, run_path, *_ in builder.term_turns:
                request_path.unlink()
                run_path.unlink()
            builder.term_turns.clear()
        def broken():
            raise work.WorkError("registration registry cannot be read: fixture-registry.json")
        monkeypatch.setattr(work, "read_registry", broken)
        decision = work.decide(builder, RULES)
        assert not decision.dispatch and decision.status == "holder-owned"
        assert "fixture-registry.json" in decision.detail
        assert builder.issue_comments[0]["html_url"] in decision.detail

    def test_repair_866_lane_changes_require_affirmed_brief_and_newly_owed_artifact(self, builder):
        self.post(builder, _holder_reading("Owner row ruling:\nReview risk: ordinary\nReview lane: mechanical"))
        work.validate_marker_claims(builder)
        assert work._affirmed_review(builder)[1] == ("ordinary", "connected")
        assert work._artifact_phase(builder).latest_settlement is not None
        mechanical = self.post(builder, MECHANICAL, stamp="2026-10-05T12:00:00Z")
        self.due(builder, mechanical)
        assert work._affirmed_review(builder)[1] == ("ordinary", "mechanical")
        self.post(builder, AFFIRMED, stamp="2026-10-05T13:00:00Z")
        assert work.decide(builder, RULES).stage == "artifact"
        assert builder.artifact_phase.latest_settlement is None

    @pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
    @pytest.mark.parametrize("outcome", ["error", "interrupted"])
    @pytest.mark.parametrize("current", [False, True])
    def test_second_look_866_pre_spawn_failure_does_not_change_delivery(self, builder, stage, outcome, current):
        comment = self.amendment(builder)
        if current:
            self.turn(builder, composed="2026-10-05T12:00:00Z", launched="2026-10-05T12:01:00Z",
                      completed="2026-10-05T12:02:00Z")
        _request, run = self.turn(builder, stage=stage, composed="2026-10-05T13:00:00Z",
                                  launched="2026-10-05T13:01:00Z", completed="2026-10-05T13:02:00Z")
        run.update(outcome=outcome, attempts=[{"launched": False, "observed": {}}])
        self.save(builder)
        if current:
            builder.floor_public = None
            decision = work.decide(builder, RULES)
            assert decision.stage == "floor" and "Run build" not in (decision.detail or "")
        else:
            self.due(builder, comment)

    @pytest.mark.parametrize("stage", ["build", "review-disposition"])
    @pytest.mark.parametrize("current", [False, True])
    def test_second_look_866_delivery_without_session_is_separate_from_resume(
            self, builder, monkeypatch, capsys, stage, current):
        comment = self.amendment(builder)
        # Retain only this delivery: no older session can mask the missing one.
        for request_path, run_path, *_ in builder.term_turns:
            request_path.unlink()
            run_path.unlink()
        builder.term_turns.clear()
        builder.record_root = builder.record_root / "only-delivery"
        request, run = self.turn(builder, stage=stage, session=None,
                                 composed="2026-10-05T12:00:00Z" if current else "2026-10-05T10:00:00Z",
                                 launched="2026-10-05T12:01:00Z", completed="2026-10-05T12:02:00Z")
        run["outcome"] = "success_uncontinuable"
        self.save(builder)
        if current:
            assert work.decide(builder, RULES).stage == "release-report"
            assert work._governing_terms_decision(builder) is None
            assert self.endpoint(builder, monkeypatch, "release-report") == 0
            report = json.loads(capsys.readouterr().out)
            assert report["stage"] == "release-report" and report["required_gate"]["verdict"] == "green"
            with pytest.raises(work.WorkError, match="no valid session"):
                work._resume_source("example/product#12", "build", builder.record_root, state=builder)
        else:
            self.due(builder, comment)
        # Success alone cannot deliver without evidence that the recipient launched.
        run["attempts"] = []
        self.save(builder)
        held = work.decide(builder, RULES)
        assert held.stage == "build" and not held.dispatch and held.status == "holder-owned"

    def test_second_look_866_floor_without_session_preserves_prior_delivery(self, builder):
        self.amendment(builder)
        self.turn(builder, composed="2026-10-05T12:00:00Z", launched="2026-10-05T12:01:00Z",
                  completed="2026-10-05T12:02:00Z")
        _request, run = self.turn(builder, stage="floor", session=None, composed="2026-10-05T13:00:00Z",
                                 launched="2026-10-05T13:01:00Z", completed="2026-10-05T13:02:00Z")
        run["outcome"] = "success_uncontinuable"
        self.save(builder)
        assert work.decide(builder, RULES).stage == "release-report"

    @pytest.mark.parametrize("problem", ["vendor", "conflicting-identity"])
    def test_second_look_866_sessionless_delivery_still_needs_attribution(self, builder, problem):
        request, run = builder.term_turns[0][2:]
        request["requested"]["session_id"] = None
        run["outcome"] = "success_uncontinuable"
        run["attempts"][0]["observed"]["session_id"] = None
        if problem == "vendor":
            run["actual_vendor"] = "claude"
        else:
            run["session_identity_error"] = "conflicting reported identities"
        self.save(builder)
        decision = work.decide(builder, RULES)
        assert not decision.dispatch and decision.status == "holder-owned"
        assert decision.reason == "governing-record-comparison-unproved"

    def test_second_look_866_launched_failure_keeps_recovery_its_own_route(self, builder):
        comment = self.amendment(builder)
        _request, run = self.turn(builder, stage="floor", composed="2026-10-05T13:00:00Z",
                                 launched="2026-10-05T13:01:00Z", completed="2026-10-05T13:02:00Z")
        run["outcome"] = "interrupted"
        self.save(builder)
        work.validate_marker_claims(builder)
        comparison = work._governing_terms_decision(builder)
        assert comparison.stage == "floor" and comparison.reason == "stopped-run-resume"
        assert comment["html_url"] in comparison.detail and "Run build" not in comparison.detail
        decision = work.decide(builder, RULES)
        assert decision.reason == "stopped-run-resume" and comment["html_url"] in decision.detail
        assert "Run build" not in decision.detail

    @pytest.mark.parametrize("stage", ["build", "review-disposition"])
    def test_887_refused_turn_resumes_its_session_like_a_stopped_run(self, builder, stage):
        """A turn whose stream showed work outliving the return is recovered, not held unproved."""
        comment = self.amendment(builder)
        _request, run = self.turn(builder, stage=stage, composed="2026-10-05T13:00:00Z",
                                  launched="2026-10-05T13:01:00Z", completed="2026-10-05T13:02:00Z")
        run["outcome"] = "work_outlived_return"
        self.save(builder)
        work.validate_marker_claims(builder)
        comparison = work._governing_terms_decision(builder)
        assert comparison.stage == stage and comparison.reason == "stopped-run-resume"
        assert comparison.dispatch and comparison.continuity == "resume"
        assert comment["html_url"] in comparison.detail
        decision = work.decide(builder, RULES)
        assert decision.stage == stage and decision.reason == "stopped-run-resume" and decision.dispatch
        assert work._resume_source("example/product#12", "build", builder.record_root,
                                   state=builder).session == SESSION

    def test_second_look_866_released_stopped_bundle_does_not_own_successor(self, builder, monkeypatch):
        builder.pr = None
        request, run = builder.term_turns[0][2:]
        request["lineage_pull_request"] = None
        run["outcome"] = "interrupted"
        self.save(builder)
        old = builder.term_registration
        old["active"] = False
        fresh = builder.term_root.parent / "active-successor"
        git(builder.holder_root, "worktree", "add", "-b", "active-change", str(fresh))
        row = registry_row(fresh, builder.holder_root, "active-change")
        monkeypatch.setattr(work, "read_registry", lambda: {"schema_version": 2, "worktrees": [old, row]})
        assert work.work_recovery.launches(builder, "build") == []
        assert work.work_recovery.latest_stopped(builder, "build") is None
        decision = work.decide(builder, RULES)
        assert (decision.stage, decision.dispatch, decision.continuity) == ("build", True, "fresh")
        assert work._named_continuity(builder, "build", decision) == "fresh"

    @pytest.mark.parametrize("marker", [False, True])
    def test_second_look_866_released_lineage_cannot_prevent_fresh_build(self, builder, monkeypatch, marker):
        builder.pr = None
        builder.term_turns[0][2]["lineage_pull_request"] = None
        self.save(builder)
        builder.term_registration["active"] = False
        if marker:
            self.post(builder, f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=codex -->")
        decision = work.decide(builder, RULES)
        assert work._governing_terms_decision(builder) is None
        assert work._named_continuity(builder, "build", decision) == "fresh"
        fresh = builder.term_root.parent / "released-successor"
        git(builder.holder_root, "worktree", "add", "-b", "successor-change", str(fresh))
        monkeypatch.setattr(work, "create_implementation_root", lambda *_a: (fresh, "successor-change"))
        monkeypatch.setattr(work, "publish_implementation_branch", lambda *_a: None)
        launches = []
        def launch(command, **_kwargs):
            launches.append(command)
            assert "--resume" not in command
            assert Path(command[command.index("--root") + 1]) == fresh
            return subprocess.CompletedProcess(command, 0)
        monkeypatch.setattr(work, "_recipient_run", launch)
        assert self.endpoint(builder, monkeypatch, "build") == 0
        assert len(launches) == 1

    @pytest.mark.parametrize("stage", ["build", "review-disposition"])
    def test_fourth_reading_866_released_PR_delivered_terms_retain_handoff(
            self, builder, monkeypatch, capsys, stage):
        self.amendment(builder)
        self.turn(builder, stage=stage, composed="2026-10-05T12:00:00Z",
                  launched="2026-10-05T12:01:00Z", completed="2026-10-05T12:02:00Z")
        builder.term_registration["active"] = False
        monkeypatch.setattr(work, "_recipient_run", lambda *_a, **_k: pytest.fail("launched after release"))
        assert work.work_recovery.launches(builder, "build") == []
        assert work.decide(builder, RULES).stage == "release-report"
        request_path, _run_path, request, _run = builder.term_turns[-1]
        with pytest.raises(work.WorkError, match="expected one active implementation registration"):
            work.work_recovery.validate_target(builder, "build", request, str(request_path))
        for endpoint in (None, "release-report"):
            assert self.endpoint(builder, monkeypatch, endpoint) == 0
            report = json.loads(capsys.readouterr().out)
            # The synthetic CLI policy invalidates its abbreviated proof, so
            # ordinary read-only routing still owes proof publication.
            expected = "proof" if endpoint is None else "release-report"
            assert report["stage"] == expected and not report["dispatch"], report
            assert "adopt" not in (report.get("detail") or "")
            if endpoint is not None:
                assert report["required_gate"]["verdict"] == "green"
                assert not report["path_departures"]["restate"]
        assert builder.term_registration["active"] is False

    @pytest.mark.parametrize("evidence", ["stale", "unknown", "invalid-attribution", "stopped"])
    def test_fourth_reading_866_released_PR_unbuilt_terms_require_adopt_before_resume(
            self, builder, monkeypatch, capsys, evidence):
        comment = self.amendment(builder)
        request, run = builder.term_turns[0][2:]
        if evidence == "unknown":
            request.update(launched_at="2026-10-05T12:01:00Z")
            request.pop("prompt_composition")
            run["completed_at"] = "2026-10-05T12:02:00Z"
        elif evidence == "invalid-attribution":
            request, run = self.turn(builder, composed="2026-10-05T12:00:00Z",
                                     launched="2026-10-05T12:01:00Z", completed="2026-10-05T12:02:00Z")
            run["actual_vendor"] = "claude"
        elif evidence == "stopped":
            run["outcome"] = "interrupted"
        self.save(builder)
        builder.term_registration["active"] = False
        monkeypatch.setattr(work, "_recipient_run", lambda *_a, **_k: pytest.fail("launched before adopt"))
        for endpoint in (None, "release-report"):
            assert self.endpoint(builder, monkeypatch, endpoint) == 0
            report = json.loads(capsys.readouterr().out)
            assert report["stage"] == "build" and not report["dispatch"]
            assert report["status"] == "holder-owned" and report["continuity"] == "resume"
            detail = report["detail"]
            assert comment["html_url"] in detail and str(comment["id"]) in detail
            assert comment["created_at"] in detail
            assert "adopt" in detail and "run build on the resumed builder" in detail
            assert detail.index("adopt") < detail.index("run build on the resumed builder")
            assert "before continuing downstream" in detail and "opening the pull request" not in detail
            if endpoint is not None:
                assert report["required_gate"]["verdict"] == "green" and "path_departures" not in report
        assert builder.term_registration["active"] is False

    def test_fourth_reading_866_released_PR_without_bundles_retains_handoff(self, builder, monkeypatch, capsys):
        self.amendment(builder)
        for request_path, run_path, *_ in builder.term_turns:
            request_path.unlink()
            run_path.unlink()
        builder.term_turns.clear()
        builder.term_registration["active"] = False
        monkeypatch.setattr(work, "_recipient_run", lambda *_a, **_k: pytest.fail("launched without bundles"))
        assert work.decide(builder, RULES).stage == "release-report"
        for endpoint in (None, "release-report"):
            assert self.endpoint(builder, monkeypatch, endpoint) == 0
            report = json.loads(capsys.readouterr().out)
            expected = "proof" if endpoint is None else "release-report"
            assert report["stage"] == expected and not report["dispatch"], report
            if endpoint is not None:
                assert report["required_gate"]["verdict"] == "green"
                assert not report["path_departures"]["restate"]
        assert builder.term_registration["active"] is False

    def test_fourth_reading_866_released_PR_does_not_count_a_proved_sibling(self, builder, monkeypatch):
        self.amendment(builder)
        self.turn(builder, composed="2026-10-05T12:00:00Z", launched="2026-10-05T12:01:00Z",
                  completed="2026-10-05T12:02:00Z")
        sibling_root = builder.term_root.parent / "released-sibling"
        git(builder.holder_root, "worktree", "add", "-b", "sibling-change", str(sibling_root))
        sibling = registry_row(sibling_root, builder.holder_root, "sibling-change")
        sibling["active"] = builder.term_registration["active"] = False
        monkeypatch.setattr(work, "read_registry", lambda: {
            "schema_version": 2, "worktrees": [builder.term_registration, sibling]})
        request, _run = self.turn(builder, composed="2026-10-05T13:00:00Z", launched="2026-10-05T13:01:00Z",
                                  completed="2026-10-05T13:02:00Z")
        request.update(root=str(sibling_root), lineage_branch="sibling-change")
        self.save(builder)
        assert work._governing_terms_decision(builder) is None
        assert work.decide(builder, RULES).stage == "release-report"

    @pytest.mark.parametrize("has_pr", [False, True])
    def test_second_look_866_detail_names_only_the_pending_step(self, builder, monkeypatch, capsys, has_pr):
        if not has_pr:
            builder.pr = None
            builder.term_turns[0][2]["lineage_pull_request"] = None
            self.save(builder)
        comment = self.amendment(builder)
        decision = self.due(builder, comment)
        expected = "before continuing downstream" if has_pr else "before opening the pull request"
        excluded = "opening the pull request" if has_pr else "continuing downstream"
        assert expected in decision.detail and excluded not in decision.detail
        if has_pr:
            assert self.endpoint(builder, monkeypatch, "release-report") == 0
            detail = json.loads(capsys.readouterr().out)["detail"]
            assert expected in detail and excluded not in detail

    @pytest.mark.parametrize("composition_after_record", [False, True])
    def test_C2_request_completion_and_missing_snapshot_cannot_clear_terms(self, builder, composition_after_record):
        request = builder.term_turns[0][2]
        snapshot = request["prompt_composition"]["sources"]
        comment = self.amendment(builder)
        self.turn(builder, composed="2026-10-05T12:00:00Z" if composition_after_record else "2026-10-05T10:30:00Z",
                  launched="2026-10-05T12:01:00Z", completed="2026-10-05T13:00:00Z", snapshot=snapshot)
        self.due(builder, comment)
        before = git(builder.term_root, "rev-parse", "HEAD").stdout
        self.turn(builder, composed="2026-10-05T14:00:00Z", launched="2026-10-05T14:01:00Z",
                  completed="2026-10-05T14:02:00Z")
        assert work.decide(builder, RULES).stage == "release-report"
        assert git(builder.term_root, "rev-parse", "HEAD").stdout == before

    @pytest.mark.parametrize("clearing_stage", ["build", "review-disposition"])
    def test_C2_floor_receives_terms_but_only_build_or_repair_clears(self, builder, clearing_stage):
        comment = self.amendment(builder)
        self.turn(builder, stage="floor", composed="2026-10-05T12:00:00Z",
                  launched="2026-10-05T12:01:00Z", completed="2026-10-05T12:02:00Z")
        self.due(builder, comment)
        self.turn(builder, stage=clearing_stage, composed="2026-10-05T13:00:00Z",
                  launched="2026-10-05T13:01:00Z", completed="2026-10-05T13:02:00Z")
        assert work.decide(builder, RULES).stage == "release-report"

    def endpoint(self, fixture, monkeypatch, stage=None):
        write_policy(fixture.holder_root)
        monkeypatch.setattr(work, "read_state", lambda *_a, **_k: fixture)
        monkeypatch.setattr(work, "prepare_use_evidence", lambda *_a: None)
        args = (["run", stage] if stage else []) + [
            "--repo", fixture.repo, "--issue", "12", "--root", str(fixture.holder_root),
            "--holder-session-id", "holder-session", "--codex", sys.executable]
        class Transport:
            def get(self, endpoint, *, paginate=False):
                if endpoint == "repos/example/product/pulls/7":
                    return fixture.pr
                return FakeTransport({}).get(endpoint, paginate=paginate)
        return work.run(work.parser().parse_args(args), transport=Transport())

    def test_C3_no_PR_named_build_resumes_registered_builder_with_current_prompt(self, builder, monkeypatch, capsys):
        builder.pr = None
        builder.term_turns[0][2]["lineage_pull_request"] = None
        self.save(builder)
        self.post(builder, f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=codex -->",
                  stamp="2026-10-05T10:05:00Z")
        comment = self.amendment(builder)
        assert self.endpoint(builder, monkeypatch) == 0
        assert json.loads(capsys.readouterr().out)["stage"] == "build"
        launches = []
        def launch(command, **_kwargs):
            prompt = Path(command[command.index("--dispatch") + 1]).read_bytes()
            metadata = json.loads(Path(command[command.index("--lifecycle-input") + 1]).read_bytes())
            launches.append((command, prompt, metadata))
            return subprocess.CompletedProcess(command, 0)
        monkeypatch.setattr(work, "_recipient_run", launch)
        assert self.endpoint(builder, monkeypatch, "build") == 0
        assert len(launches) == 1
        command, prompt, metadata = launches[0]
        assert command[command.index("--resume") + 1] == SESSION
        assert Path(command[command.index("--root") + 1]) == builder.term_root
        assert command[command.index("--lineage-branch") + 1] == "terms-change"
        assert comment["body"].encode() in prompt and comment["html_url"].encode() in prompt
        assert metadata["prompt_composition"]["origin"] == "entrance"
        assert metadata["prompt_composition"]["dispatch_sha256"] == hashlib.sha256(prompt).hexdigest()
        assert work.decide(builder, RULES).stage == "build"  # Launch is not a successful stage return.
        self.turn(builder, composed="2026-10-05T12:00:00Z", launched="2026-10-05T12:01:00Z",
                  completed="2026-10-05T12:02:00Z")
        assert work.decide(builder, RULES).stage == "open-pull-request"

    def never_launched(self, fixture):
        fixture.pr = None
        request, run = fixture.term_turns[-1][2:]
        request["lineage_pull_request"] = None
        request["requested"] = {"vendor": "codex", "continuity": "fresh", "session_id": None}
        run.update(outcome="error", attempts=[{"launched": False, "observed": {}}],
                   launcher_process={**work.lifecycle.process_identity(), "birth": "previous process"})
        self.save(fixture)
        return request, run

    def test_C3_first_attempt_that_launched_nobody_retries_fresh_in_registered_tree(self, builder, monkeypatch):
        self.never_launched(builder)
        comment = self.amendment(builder)
        decision = work.decide(builder, RULES)
        assert (decision.stage, decision.dispatch, decision.continuity) == ("build", True, "fresh")
        monkeypatch.setattr(work, "create_implementation_root", lambda *_a: pytest.fail("created another tree"))
        published = []
        monkeypatch.setattr(work, "publish_implementation_branch", lambda root, branch: published.append((root, branch)))
        launches = []
        def launch(command, **_kwargs):
            launches.append(command)
            assert "--resume" not in command
            assert Path(command[command.index("--root") + 1]) == builder.term_root
            assert command[command.index("--lineage-branch") + 1] == "terms-change"
            assert comment["body"].encode() in Path(command[command.index("--dispatch") + 1]).read_bytes()
            return subprocess.CompletedProcess(command, 0)
        monkeypatch.setattr(work, "_recipient_run", launch)
        assert self.endpoint(builder, monkeypatch, "build") == 0
        assert len(launches) == 1 and published == [(builder.term_root, "terms-change")]

    @pytest.mark.parametrize("uncertainty", ["unfinished", "unresolved-spawn", "launched-without-identity",
                                           "unproved-cleanup", "missing-launch-flag", "wrong-root", "prior-builder",
                                           "live-launcher", "unknown-launcher"])
    def test_C4_first_attempt_retry_requires_proof_that_no_builder_launched(self, builder, uncertainty):
        if uncertainty == "prior-builder":
            builder.term_turns[0][2]["lineage_pull_request"] = None
            self.turn(builder, launched="2026-10-05T12:01:00Z", completed="2026-10-05T12:02:00Z")
        request, run = self.never_launched(builder)
        if uncertainty == "unfinished":
            run.pop("completed_at")
        elif uncertainty == "unresolved-spawn":
            run["launch_unresolved"] = True
        elif uncertainty == "launched-without-identity":
            run["attempts"][0]["launched"] = True
        elif uncertainty == "unproved-cleanup":
            run["cleanup_proven"] = False
        elif uncertainty == "missing-launch-flag":
            run["attempts"][0].pop("launched")
        elif uncertainty == "wrong-root":
            request["root"] = str(builder.holder_root)
        elif uncertainty == "live-launcher":
            run["launcher_process"] = work.lifecycle.process_identity()
        elif uncertainty == "unknown-launcher":
            run.pop("launcher_process")
        self.save(builder)
        decision = work.decide(builder, RULES)
        assert not decision.dispatch and decision.continuity != "fresh"

    @pytest.mark.parametrize("problem", ["missing-composition", "invalid-composition", "naive-composition",
        "missing-timestamp", "naive-timestamp", "missing-bundle", "ambiguous-bundle", "missing-root",
        "wrong-branch", "wrong-pr", "missing-session", "invalid-schema", "unproved-vendor",
        "unproved-cleanup", "retained-input-changed", "retained-context-changed", "wrong-effective-digest",
        "coincident-time", "missing-snapshot", "invalid-launch-time", "invalid-session",
        "recomputed-input-digest", "wrong-request-digest"])
    def test_C4_unproved_comparison_names_record_and_owes_resume(self, builder, problem):
        # A late launcher cannot certify freshness of a legacy or damaged input.
        request, run = builder.term_turns[0][2:]
        request["launched_at"] = "2026-10-05T12:00:00Z"
        run["completed_at"] = "2026-10-05T13:00:00Z"
        comment = builder.issue_comments[0]
        if problem == "missing-composition":
            request.pop("prompt_composition")
        elif problem == "invalid-composition":
            request["prompt_composition"]["composed_at"] = "tomorrow"
        elif problem == "naive-composition":
            request["prompt_composition"]["composed_at"] = "2026-10-05T10:00:00"
        elif problem == "coincident-time":
            request["prompt_composition"]["composed_at"] = comment["created_at"]
        elif problem == "missing-snapshot":
            request["prompt_composition"].pop("sources")
        elif problem == "invalid-launch-time":
            request["launched_at"] = "not a time"
        elif problem == "invalid-session":
            request["requested"]["session_id"] = "invalid"
            run["attempts"][0]["observed"]["session_id"] = "invalid"
        elif problem in {"missing-timestamp", "naive-timestamp"}:
            comment["created_at"] = None if problem == "missing-timestamp" else "2026-10-05T09:00:00"
        elif problem == "missing-bundle":
            builder.term_turns[0][0].unlink()
            builder.term_turns.clear()
        elif problem == "ambiguous-bundle":
            self.turn(builder, launched=request["launched_at"], completed="2026-10-05T13:01:00Z")
        elif problem == "missing-root":
            request.pop("root")
        elif problem == "wrong-branch":
            request["lineage_branch"] = "elsewhere"
        elif problem == "wrong-pr":
            request["lineage_pull_request"] = 99
        elif problem == "missing-session":
            run["attempts"] = []
        elif problem == "invalid-schema":
            request["schema_version"] = 1
        elif problem == "unproved-vendor":
            run["actual_vendor"] = "claude"
        elif problem == "unproved-cleanup":
            run["cleanup_proven"] = False
        elif problem in {"retained-input-changed", "recomputed-input-digest"}:
            Path(request["input"]).write_bytes(b"changed input")
            if problem == "recomputed-input-digest":
                context = Path(request["context"]["path"]).read_bytes()
                digest = hashlib.sha256(context + b"\n\nchanged input").hexdigest()
                request["effective_input_sha256"] = digest
                request["prompt_composition"]["effective_input_sha256"] = digest
        elif problem == "retained-context-changed":
            Path(request["context"]["path"]).write_bytes(b"changed context")
        elif problem == "wrong-request-digest":
            request["effective_input_sha256"] = "wrong"
        else:
            request["prompt_composition"]["effective_input_sha256"] = "wrong"
        self.save(builder)
        work.validate_marker_claims(builder)
        decision = work._governing_terms_decision(builder)
        assert (decision.dispatch, decision.status) == (False, "holder-owned")
        assert comment["html_url"] in decision.detail
        if problem == "unproved-cleanup":
            # Direction 8 keeps an unrelated writer refusal in recovery; it is
            # not evidence that this delivering prompt lacked the terms.
            assert decision.reason == "stopped-run-unresolved" and "Run build" not in decision.detail
        else:
            assert "Run build on the resumed builder" in decision.detail
        if problem not in {"missing-bundle", "missing-timestamp", "naive-timestamp"}:
            assert "turn-0" in decision.detail

    def test_C4_legacy_launch_proves_staleness_but_explicit_resume_replaces_unknown(self, builder, monkeypatch):
        request = builder.term_turns[0][2]
        request.pop("prompt_composition")
        comment = self.amendment(builder)
        self.save(builder)
        self.due(builder, comment)
        request["launched_at"] = "2026-10-05T12:00:00Z"
        self.save(builder)
        self.due(builder, comment, runnable=False)
        assert work._named_continuity(builder, "build", work.decide(builder, RULES)) == "resume"
        self.turn(builder, composed="2026-10-05T13:00:00Z", launched="2026-10-05T13:01:00Z",
                  completed="2026-10-05T13:02:00Z")
        assert work._governing_terms_decision(builder) is None

    def test_C4_marker_and_file_timestamp_do_not_certify_terms_or_create_a_fresh_builder(self, builder):
        import os
        request = builder.term_turns[0][2]
        request.pop("prompt_composition")
        request["launched_at"] = "2026-10-05T12:00:00Z"
        builder.term_turns[0][3]["completed_at"] = "2026-10-05T13:00:00Z"
        self.save(builder)
        os.utime(request["input"], (2000000000, 2000000000))
        comment = self.amendment(builder)
        self.due(builder, comment, runnable=False)
        builder.pr = None
        for request_path, run_path, _request, _run in builder.term_turns:
            request_path.unlink()
            run_path.unlink()
        builder.term_turns.clear()
        self.post(builder, f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=codex -->",
                  stamp="2026-10-05T14:00:00Z")
        self.due(builder, comment, runnable=False)

    def test_C2_holder_dispatch_boundary_retains_its_content_responsibility(self, builder):
        comment = self.amendment(builder)
        self.turn(builder, origin="holder", composed="2026-10-05T10:30:00Z",
                  launched="2026-10-05T12:01:00Z", completed="2026-10-05T12:02:00Z")
        self.due(builder, comment)
        self.turn(builder, origin="holder", composed="2026-10-05T13:00:00Z",
                  launched="2026-10-05T13:01:00Z", completed="2026-10-05T13:02:00Z")
        assert work.decide(builder, RULES).stage == "release-report"

    def test_C4_newer_unfinished_attempt_cannot_hide_behind_older_success(self, builder):
        comment = self.amendment(builder)
        self.turn(builder, composed="2026-10-05T12:00:00Z", launched="2026-10-05T12:01:00Z",
                  completed="2026-10-05T12:02:00Z")
        assert work._governing_terms_decision(builder) is None
        _request, run = self.turn(builder, composed="2026-10-05T13:00:00Z", launched="2026-10-05T13:01:00Z")
        run.pop("completed_at")
        self.save(builder)
        decision = work.decide(builder, RULES)
        assert not decision.dispatch and decision.reason == "stopped-run-unresolved"
        assert comment["html_url"] in decision.detail

    @pytest.mark.parametrize("exclusion", ["no-amendment", "quoted", "unauthorized", "invalid", "before-settlement"])
    def test_C5_excluded_readings_do_not_trigger(self, builder, exclusion):
        body = _holder_reading("EXCLUDED CALL", "no-amendment" if exclusion == "no-amendment"
                               else "invalid" if exclusion == "invalid" else "amended")
        self.post(builder, "> " + body.replace("\n", "\n> ") if exclusion == "quoted" else body,
                  author="outsider" if exclusion == "unauthorized" else PRODUCER,
                  stamp="2026-10-05T09:01:30Z" if exclusion == "before-settlement" else "2026-10-05T11:00:00Z")
        assert work.decide(builder, RULES).stage == "release-report"

    def test_C5_all_amendments_survive_no_amendment_and_later_instalment(self, builder):
        first = self.amendment(builder)
        second = self.post(builder, _holder_reading("Later instalment's accepted row."), stamp="2026-10-05T11:01:00Z")
        self.post(builder, _holder_reading("No further change.", "no-amendment"), stamp="2026-10-05T11:02:00Z")
        decision = self.due(builder, second)
        prompt = work._stage_prompt(builder, decision)
        assert first["body"].encode() in prompt and second["body"].encode() in prompt
        assert first["html_url"] not in decision.detail
        self.turn(builder, composed="2026-10-05T12:00:00Z", launched="2026-10-05T12:01:00Z",
                  completed="2026-10-05T12:02:00Z")
        assert work.decide(builder, RULES).stage == "release-report"

    def test_C5_mechanical_reading_is_omitted_and_does_not_trigger(self, builder):
        builder.issue_comments[0]["body"] = MECHANICAL
        self.turn(builder, composed="2026-10-05T10:10:00Z", launched="2026-10-05T10:11:00Z",
                  completed="2026-10-05T10:12:00Z")
        comment = self.amendment(builder)
        assert work.decide(builder, RULES).stage == "release-report"
        assert comment["body"].encode() not in work._stage_prompt(builder, work.Decision("build", True, "resume", "fixture"))

    def test_C5_effective_settlement_migration_counts_intervening_amendment(self, builder):
        builder.issue_comments[2]["body"] = "<!-- tradecraft:artifact:v1 status=settled -->\nOriginal settlement."
        comment = self.amendment(builder)
        self.post(builder, _source_settlement("unobtainable", draft_id=101, body=ARTIFACT), stamp="2026-10-05T12:00:00Z")
        decision = self.due(builder, comment)
        assert builder.artifact_phase.settlement_order[0] == work._aware_time("2026-10-05T09:02:00Z")
        assert comment["body"].encode() in work._stage_prompt(builder, decision)

    def test_C9_876_repeated_reference_corrections_feed_actual_delivery_comparison(self, builder, monkeypatch):
        # This class restores the real governing-term function and retains actual
        # prompt bytes, source snapshots and registered build lineage.
        assert work._governing_terms_decision is REAL_GOVERNING_TERMS
        builder.issue_comments[2]["body"] = "<!-- tradecraft:artifact:v1 status=settled route=unobtainable -->\nPointer only."
        first = self.amendment(builder)
        self.post(builder, _source_settlement("unobtainable", draft_id=101, body=ARTIFACT),
                  stamp="2026-10-05T12:00:00Z")
        self.post(builder, _source_settlement("unobtainable", draft_id=101, body=ARTIFACT),
                  stamp="2026-10-05T12:01:00Z")
        self.due(builder, first)
        phase = builder.artifact_phase
        assert phase.settlement_origin.source_id == "102"
        assert first["body"] in [reading.body for reading in phase.holder_readings]
        prompt = work._stage_prompt(builder, work.Decision("build", True, "resume", "fixture"))
        assert first["body"].encode() in prompt
        original_base = builder.pr["base"]["sha"]
        builder.pr["base"]["sha"] = git(builder.term_root, "rev-parse", "HEAD").stdout.decode().strip()
        context = work._handover_context(builder, work.ResumeSource("", "bundle", {"stage": "build"}, {}, SESSION),
                                         builder.term_root, "terms-change")
        builder.pr["base"]["sha"] = original_base
        handover = json.loads(context.split(b"\n", 1)[1])
        assert first["body"] in [row["text"] for row in handover["holder_readings"]]
        self.turn(builder, composed="2026-10-05T13:00:00Z", launched="2026-10-05T13:01:00Z",
                  completed="2026-10-05T13:02:00Z")
        assert work._governing_terms_decision(builder) is None
        duplicate = self.post(builder, first["body"], stamp="2026-10-05T14:00:00Z")
        self.due(builder, duplicate)
        self.turn(builder, composed="2026-10-05T15:00:00Z", launched="2026-10-05T15:01:00Z",
                  completed="2026-10-05T15:02:00Z")
        assert work._governing_terms_decision(builder) is None
        self.post(builder, AFFIRMED, stamp="2026-10-05T16:00:00Z")
        work.validate_marker_claims(builder)
        assert [row.body for row in builder.artifact_phase.prior_holder_readings][-2:] == [first["body"], duplicate["body"]]
        revision = work._stage_prompt(builder, work.Decision("artifact", True, "fresh", "fixture"))
        assert revision.count(first["body"].encode()) == 2

    def test_C4_counted_reading_without_timestamp_returns_to_holder(self, builder):
        comment = self.amendment(builder)
        for source in builder.issue_comments:
            source.pop("created_at")
        decision = self.due(builder, comment, runnable=False)
        assert "timestamp unavailable" in decision.detail

    def test_C4_proved_sibling_cannot_clear_selected_builder_terms(self, builder, monkeypatch):
        own = builder.term_registration
        own["instalment"] = "A"
        builder.instalment = "A"
        builder.term_turns[0][2]["instalment"] = "A"
        self.save(builder)
        comment = self.amendment(builder)
        sibling_root = builder.term_root.parent / "sibling"
        sibling = registry_row(sibling_root, builder.holder_root, "sibling-change")
        sibling["instalment"] = "B"
        monkeypatch.setattr(work, "read_registry", lambda: {"schema_version": 2, "worktrees": [own, sibling]})
        request, _run = self.turn(builder, composed="2026-10-05T12:00:00Z",
                                  launched="2026-10-05T12:01:00Z", completed="2026-10-05T12:02:00Z")
        request.update(root=str(sibling_root), lineage_branch="sibling-change", instalment="B")
        self.save(builder)
        self.due(builder, comment)

    def test_C6_reading_preserves_settlement_while_rebrief_keeps_artifact_prerequisites(self, builder):
        original = builder.issue_comments[2]["body"]
        comment = self.amendment(builder)
        self.due(builder, comment)
        assert builder.artifact_phase.latest_settlement.body == original
        self.post(builder, AFFIRMED, stamp="2026-10-05T12:00:00Z")
        assert work.decide(builder, RULES).stage == "artifact"
        assert builder.artifact_phase.latest_settlement is None

    @pytest.mark.parametrize("carrier", ["brief", "reading", "unknown"])
    def test_C7_direct_handoff_blocks_stale_or_unknown_green_head(self, builder, monkeypatch, capsys, carrier):
        if carrier == "unknown":
            comment = builder.issue_comments[0]
            builder.term_turns[0][2].pop("prompt_composition")
            self.save(builder)
        else:
            comment = self.amendment(builder, carrier)
        monkeypatch.setattr(work, "_recipient_run", lambda *_a, **_k: pytest.fail("release-report launched a recipient"))
        assert self.endpoint(builder, monkeypatch, "release-report") == 0
        report = json.loads(capsys.readouterr().out)
        assert report["stage"] == "build" and not report["dispatch"]
        assert report["status"] == "holder-owned" and report["required_gate"]["verdict"] == "green"
        assert comment["html_url"] in report["detail"] and "Run build on the resumed builder" in report["detail"]
        assert "path_departures" not in report and "completed evidence" not in report["detail"]

    @pytest.mark.parametrize("verdict", ["green", "red", "absent", "none"])
    def test_C7_current_terms_retain_gate_and_departure_contract(self, builder, capsys, verdict):
        if verdict == "red":
            builder.checks[0]["conclusion"] = "failure"
        elif verdict == "absent":
            builder.checks = []
        elif verdict == "none":
            builder.required_gate = {"status": "none", "sources": [], "reason": "no required gate"}
        assert work.execute_stage(builder, work.Decision("release-report", False, None, "holder-named-stage"),
                                  builder.holder_root, None) == 0
        report = json.loads(capsys.readouterr().out)
        assert report["stage"] == "release-report" and report["required_gate"]["verdict"] == verdict
        assert report["path_departures"]["restate"] == (verdict in {"red", "absent"})


def git(root, *arguments, check=True):
    return subprocess.run(
        ["git", "-C", str(root), *arguments], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=check,
    )


def repository(tmp_path, name="repository", *, ignore_worktrees=True):
    root = tmp_path / name
    root.mkdir()
    subprocess.run(
        ["git", "init", str(root)], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    )
    (root / "fixture.txt").write_bytes(b"fixture\n")
    tracked = ["fixture.txt"]
    if ignore_worktrees:
        (root / ".gitignore").write_bytes(b".claude/worktrees/\n")
        tracked.append(".gitignore")
    git(root, "add", *tracked)
    git(
        root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "fixture",
    )
    return root.resolve()


WORK_CONFIG_BYTES = (
    b'{\n  "schema_version": 1,\n  "product_repositories": [],\n'
    b'  "connected_reviewers": [],\n  "marker_producers": []\n}\n'
)
USE_RULES_BYTES = (
    b'{\n  "schema_version": 1,\n  "rules": [\n    {\n      "name": "fixture",\n'
    b'      "include": ["lib/**"],\n      "exclude": []\n    }\n  ]\n}\n'
)
POLICY_PATH = "/".join((".github", "change-proof.json"))
RENAMED_POLICY_PATH = "/".join((".github", "renamed-rules.json"))


def write_policy(root, rules=RULES, relative=POLICY_PATH):
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(json.dumps(rules).encode("utf-8"))
    return path


def policy_repository(tmp_path, name="policy-repository", *, autocrlf="false",
                      work_configuration=True, crlf=False):
    root = tmp_path / name
    root.mkdir()
    git(root, "init")
    git(root, "config", "core.autocrlf", autocrlf)
    (root / ".tradecraft").mkdir()
    (root / ".github").mkdir()
    def content(value):
        return value.replace(b"\n", b"\r\n") if crlf else value
    tracked = []
    if work_configuration:
        (root / ".tradecraft" / "work.json").write_bytes(content(WORK_CONFIG_BYTES))
        tracked.append(".tradecraft/work.json")
    (root / ".github" / "change-proof.json").write_bytes(content(USE_RULES_BYTES))
    tracked.append(POLICY_PATH)
    git(root, "add", *tracked)
    git(
        root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "policies",
    )
    for relative in tracked:
        path = root / relative
        path.unlink()
        git(root, "checkout", "--", relative)
    return root.resolve()


def registry_row(root, holder, branch, *, issue=12, active=True):
    return {
        "root": str(root.resolve()), "holder_root": str(holder.resolve()),
        "branch": branch, "repository": "example/product", "issue": issue,
        "instalment": None, "active": active,
        "holder_session_id": "holder-session",
        "holder_write_guard": "unavailable",
        "revision_before": None, "status_before": None,
    }


def write_registry_rows(rows):
    work.write_registry({"schema_version": 1, "worktrees": rows})


def without_route_ask(markers):
    """The markers other than the fixture issue's own ask for today's route, which every state() carries."""
    return [marker for marker in markers if not (marker.name == "route" and marker.surface == "issue")]


def state(*texts, pr=False, draft=True, paths=None, issue_state="open",
          reviewer_ran=False, config=CONFIG):
    comments = [{"body": text, "user": {"login": PRODUCER}} for text in texts]
    pull = None
    if pr:
        pull = {"number": 7, "state": "open", "draft": draft, "merged_at": None, "mergeable": True,
                "mergeable_state": "clean", "head": {"sha": SHA},
                "base": {
                    "ref": "main", "sha": BASE_SHA,
                    "repo": {"id": 1, "full_name": "example/product"},
                }}
    fixture = work.WorkState(
        "example/product", 12,
        # These tests are of today's route, which the owner asked for in the issue before anything launched.
        {"number": 12, "state": issue_state, "body": RELAY_ASK, "labels": [],
         "user": {"login": PRODUCER}},
        issue_comments=comments, pr=pull, changed_paths=paths or ["lib/runtime.py"],
        config=config,
    )
    if pr:
        fixture.synchronization = {"base": {"sha": BASE_SHA}, "behind": False, "strict": False,
                                   "conflict": False, "mergeability_known": True,
                                   "merge_state": "clean", "uncertainties": []}
        fixture.required_gate = {
            "status": "identified",
            "base": {
                "repository": "example/product", "repository_id": 1,
                "ref": "main", "sha": BASE_SHA,
            },
            "sources": [dict(GATE_SOURCE)],
            "reason": "base-branch rules identify every required workflow source",
        }
    if reviewer_ran:
        fixture.pr_comments = [{"body": "review summary", "user": {"login": REVIEWER}}]
    return fixture


def gate_check(*, identity=91, run_id=81, workflow_id=11, head=SHA,
               conclusion="success", status="completed", name="Change proof / Change proof",
               repository="example/change-proof", path=GATE_PATH):
    return {
        "id": identity, "name": name, "status": status,
        "conclusion": conclusion, "started_at": "2026-09-23T12:00:00Z",
        "details_url": f"https://github.com/example/product/actions/runs/{run_id}/job/{identity}",
        "workflow_run": {
            "workflow_id": workflow_id, "id": run_id, "head_sha": head,
            "check_suite_node_id": f"CS-{run_id}",
            "html_url": f"https://github.com/example/product/actions/runs/{run_id}",
        },
        "workflow_source": {
            "repository": repository, "path": path,
            "run_id": run_id, "workflow_id": workflow_id,
        },
    }


@pytest.mark.parametrize(("fixture", "expected"), [
    (state(), ("convergence", False, None)),
    (state(AFFIRMED), ("artifact", True, "fresh")),
    (state(AFFIRMED, ARTIFACT), ("cold-seat", True, "fresh")),
    # #919: with no author on record for the draft, the revision is recommended fresh.
    (state(AFFIRMED, ARTIFACT, "<!-- tradecraft:cold-verdict:v1 verdict=would-not staffing_status=qualified -->"),
     ("artifact", True, "fresh")),
    (state(AFFIRMED, ARTIFACT, WOULD), ("holder-read", False, None)),
    (state(AFFIRMED, ARTIFACT, WOULD, HOLDER), ("build", True, "fresh")),
    (state(AFFIRMED, ARTIFACT, WOULD, HOLDER, pr=True), ("floor", True, "resume")),
    (state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, pr=True), ("ready-reviewers", False, None)),
    # A use that changed something is a fix, so it waits for the ready step and the reviewers like any other.
    (state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR,
           f"<!-- tradecraft:use:v1 head={SHA} status=pass changed=true staffing_status=qualified -->", pr=True),
     ("ready-reviewers", False, None)),
    (state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE, pr=True),
     ("ready-reviewers", False, None)),
    (state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE, pr=True, draft=False),
     ("waiting", False, None)),
    (state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE, pr=True, draft=False,
           reviewer_ran=True),
     ("proof", False, "fresh")),
    (state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
           "<!-- tradecraft:panel-stage:v1 stage=cold-pass status=complete -->",
           "<!-- tradecraft:panel-stage:v1 stage=defense status=complete -->",
           "<!-- tradecraft:panel-stage:v1 stage=floor-fixes status=complete -->",
           pr=True, draft=False, reviewer_ran=True), ("proof", False, "fresh")),
    (state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
           pr=True, draft=False, reviewer_ran=True, issue_state="closed"),
     ("terminal", False, None)),
])
def test_each_state_table_row_routes_exactly_one_stage(fixture, expected):
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.dispatch, decision.continuity) == expected


def test_would_not_without_a_newer_draft_revises_the_artifact():
    # #919: no author is on record for this draft, so the revision is recommended fresh.
    decision = work.decide(state(AFFIRMED, ARTIFACT, WOULD_NOT), RULES)
    assert (decision.stage, decision.dispatch, decision.continuity) == (
        "artifact", True, "fresh",
    )


def test_newer_artifact_draft_after_would_not_routes_a_fresh_cold_seat():
    fixture = state(AFFIRMED, ARTIFACT, WOULD_NOT, ARTIFACT)
    fixture.issue_comments[1]["created_at"] = "2026-09-23T10:00:00Z"
    fixture.issue_comments[2]["created_at"] = "2026-09-23T11:00:00Z"
    fixture.issue_comments[3]["created_at"] = "2026-09-23T12:00:00Z"
    fixture.issue_comments = [
        fixture.issue_comments[0], fixture.issue_comments[3],
        fixture.issue_comments[1], fixture.issue_comments[2],
    ]
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.dispatch, decision.continuity) == (
        "cold-seat", True, "fresh",
    )
    assert decision.reason == "newer-artifact-draft-after-would-not"


def test_second_would_not_reaches_the_two_round_holder_cap():
    fixture = state(AFFIRMED, ARTIFACT, WOULD_NOT, ARTIFACT, WOULD_NOT)
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.dispatch, decision.continuity, decision.status) == (
        "artifact-cap", False, None, "holder-owned",
    )
    assert decision.reason == "artifact-cold-round-cap-reached"
    assert "post-affirmation decision boundary" in decision.detail


@pytest.mark.parametrize("body", [
    "`<!-- tradecraft:affirmed-brief:v1 -->`",
    "``quoted\n<!-- tradecraft:affirmed-brief:v1 -->\nrecord``",
    "```md\n<!-- tradecraft:affirmed-brief:v1 -->\n```",
    "    <!-- tradecraft:affirmed-brief:v1 -->",
    "> <!-- tradecraft:affirmed-brief:v1 -->",
    "# copied record\n<!-- tradecraft:affirmed-brief:v1 -->",
    "The record said:\n<!-- tradecraft:affirmed-brief:v1 -->",
])
def test_quoted_and_nonopening_markers_are_reported_without_advancing(body):
    decision = work.decide(state(body), RULES)

    assert decision.stage == "convergence"
    assert decision.quotations == ({
        "name": "affirmed-brief",
        "source": {
            "kind": "issue-comment", "repository": "example/product",
            "id": None, "url": None,
            "author": PRODUCER, "timestamp": None,
        },
    },)
    assert "body" not in decision.quotations[0]


def test_first_nonblank_line_opens_an_ordinary_marker_claim():
    fixture = state("\n\n" + AFFIRMED)
    assert work.decide(fixture, RULES).stage == "artifact"
    assert fixture.quotation_claims == []


def test_inline_code_masking_reuses_one_candidate_with_forward_searches(monkeypatch):
    real_compile = work.re.compile
    searches = []

    class TrackingPattern:
        def __init__(self, pattern):
            self.pattern = pattern

        def search(self, text, position=0):
            searches.append((id(text), position, len(text)))
            return self.pattern.search(text, position)

    def tracking_compile(pattern, flags=0):
        return TrackingPattern(real_compile(pattern, flags))

    monkeypatch.setattr(work.re, "compile", tracking_compile)
    pieces = [f"`item-{index}`" for index in range(32)]
    body = " ".join(pieces)

    masked = work._mask_markdown_quotations(body)

    assert masked == " ".join(" " * len(piece) for piece in pieces)
    assert searches
    assert len({identity for identity, _position, _length in searches}) == 1
    assert [position for _identity, position, _length in searches] == sorted(
        position for _identity, position, _length in searches
    )
    assert {length for _identity, _position, length in searches} == {len(body)}


@pytest.mark.parametrize("body", ["plain text", "`unterminated", "``unterminated"])
def test_inline_code_masking_leaves_non_code_text_unchanged(body):
    assert work._mask_markdown_quotations(body) == body


def test_travels_with_contract_accepts_only_listed_companions():
    fixture = state(
        AFFIRMED + "\n<!-- tradecraft:product-incident:v1 repo=acme/app issue=3 -->",
        ARTIFACT + "\n<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->",
        WOULD,
        (
            f"<!-- tradecraft:proof:v1 head={SHA} -->\n"
            f"<!-- tradecraft:no-use:v1 head={SHA} -->\nUse: not required - fixture."
        ),
        (
            "<!-- tradecraft:implementing-pr:v1 number=7 -->\n"
            f"<!-- tradecraft:builder-session:v1 session={SESSION} -->"
        ),
    )
    fixture.pr_comments = [fixture.issue_comments.pop(3)]
    lawful, _invalid = work.validate_marker_claims(fixture)

    names = [marker.name for marker in lawful]
    assert names.count("cold-verdict") == 1
    assert {"proof", "implementing-pr", "builder-session"} <= set(names)
    assert "no-use" not in names
    quotations = {(item["name"], item["source"]["kind"])
                  for item in fixture.quotation_claims}
    assert ("product-incident", "issue-comment") in quotations
    assert ("cold-verdict", "issue-comment") in quotations


def test_implementing_pr_marker_after_prose_does_not_select_a_candidate():
    comments = [{
        "body": "Copied from the handoff:\n<!-- tradecraft:implementing-pr:v1 number=7 -->",
        "user": {"login": PRODUCER},
    }]
    pulls = [{"number": 7, "state": "open", "merged_at": None, "body": ""}]
    issue = {"number": 12, "state": "open", "body": "", "user": {"login": PRODUCER}}

    assert work._candidate_prs(12, issue, comments, pulls, CONFIG) == set()


def test_665_regression_keeps_mid_source_product_markers_as_quotations():
    config = work.WorkConfig(
        product_repositories=frozenset({"organizations-of-verra/product"}),
        marker_producers=frozenset({PRODUCER}),
    )
    fixture = state(config=config)
    fixture.issue["number"] = 665
    fixture.issue["body"] = (
        "Practice defect found while working elsewhere.\n"
        "<!-- tradecraft:product-incident:v1 "
        "repo=organizations-of-verra/product issue=44 -->"
    )
    fixture.issue_comments = [{
        "id": 2,
        "body": "> <!-- tradecraft:product-incident:v1 "
                "repo=organizations-of-verra/product issue=44 -->",
        "user": {"login": PRODUCER},
    }]

    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == (
        "product-incident-required", "practice-work-has-no-product-incident",
    )
    assert [item["name"] for item in decision.quotations] == [
        "product-incident", "product-incident",
    ]


def test_pull_request_body_uses_the_same_source_classifier():
    fixture = state(AFFIRMED, pr=True)
    fixture.pr.update({
        "id": 70, "body": "Quoted record:\n<!-- tradecraft:floor:v1 "
                         f"head={SHA} status=pass -->",
        "user": {"login": PRODUCER},
    })
    decision = work.decide(fixture, RULES)
    assert decision.stage == "artifact"
    assert any(item["name"] == "floor" and item["source"]["kind"] == "pull-request"
               for item in decision.quotations)


def _settled(route, verdict=None, *, brief=AFFIRMED):
    body = f"<!-- tradecraft:artifact:v1 status=settled route={route} -->"
    if verdict is not None:
        body += (
            "\n<!-- tradecraft:cold-verdict:v1 "
            f"verdict={verdict} staffing_status=qualified -->"
        )
    return body + (WHOLE_ARTIFACT if brief == AFFIRMED else (
        "\n" + "\n".join("> " + line for line in brief.splitlines())
        + "\nThe artifact describes the complete implementation decisions and their executable acceptance criteria.\n"
    ))


@pytest.mark.parametrize(("comments", "route"), [
    ((ARTIFACT, _settled("would", "would")), "would"),
    ((ARTIFACT, WOULD_NOT, ARTIFACT, WOULD_NOT, _settled("cap")), "cap"),
    ((ARTIFACT, _settled("discharge", "not-settleable")), "discharge"),
    ((ARTIFACT, _settled("unobtainable")), "unobtainable"),
])
def test_each_supported_settlement_route_closes_the_phase(comments, route):
    fixture = state(AFFIRMED, *comments, HOLDER)
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == ("build", "pull-request-absent")
    artifact = next(marker for marker in decision.lawful_markers
                    if marker["name"] == "artifact"
                    and marker["attributes"].get("route") == route)
    assert artifact["attributes"]["route"] == route


@pytest.mark.parametrize(("comments", "route"), [
    ((ARTIFACT, _settled("would")), "would"),
    ((ARTIFACT, WOULD_NOT, _settled("cap")), "cap"),
    ((ARTIFACT, _settled("discharge", "would")), "discharge"),
    ((ARTIFACT, _settled("unobtainable", "would")), "unobtainable"),
])
def test_each_unsupported_settlement_route_is_invalid_and_does_not_close(comments, route):
    decision = work.decide(state(AFFIRMED, *comments, HOLDER), RULES)
    assert decision.stage != "build"
    reasons = [item["reason"] for item in decision.invalid_markers
               if item["name"] == "artifact"]
    assert any(f"route={route}" in reason for reason in reasons)


def test_routeless_settlement_requests_one_supported_route_repost():
    routeless = (
        "<!-- tradecraft:artifact:v1 status=settled -->\n"
        "<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->"
    ) + WHOLE_ARTIFACT
    fixture = state(AFFIRMED, ARTIFACT, routeless)
    lawful, invalid = work.validate_marker_claims(fixture)
    assert not any(marker.name == "artifact" and marker.attributes.get("status") == "settled"
                   for marker in lawful)
    assert any("route is missing" in item["reason"] for item in invalid)

    decision = work.decide(fixture, RULES)
    assert decision.stage == "artifact-settlement"
    reason = next(item["reason"] for item in decision.invalid_markers
                  if item["name"] == "artifact")
    assert "re-post it once" in reason
    assert all(f"route={route}" in reason for route in work.SETTLEMENT_ROUTES)
    assert "draft_comment" in reason and "draft_sha256" in reason
    assert "whole revised artifact" in reason


def test_superseded_routeless_settlement_reports_history_without_repost_guidance():
    routeless = (
        "<!-- tradecraft:artifact:v1 status=settled -->\n"
        "<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->"
    ) + WHOLE_ARTIFACT
    decision = work.decide(
        state(AFFIRMED, ARTIFACT, routeless, AFFIRMED), RULES,
    )

    assert (decision.stage, decision.reason) == ("artifact", "artifact-marker-absent")
    reason = next(item["reason"] for item in decision.invalid_markers
                  if item["name"] == "artifact")
    assert "superseded by a later affirmed brief" in reason
    assert "no re-post is needed" in reason
    assert "re-post it once" not in reason


@pytest.mark.parametrize("pr", [False, True])
def test_newer_draft_reopens_a_settlement_and_a_later_settlement_closes_it(pr):
    reopened = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, ARTIFACT, pr=pr)
    assert work.decide(reopened, RULES).stage == "cold-seat"

    reopened.issue_comments.extend([
        {"body": WOULD, "user": {"login": PRODUCER}},
        {"body": HOLDER, "user": {"login": PRODUCER}},
    ])
    assert work.decide(reopened, RULES).stage == ("floor" if pr else "build")


def test_new_affirmed_brief_starts_a_new_artifact_term():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, AFFIRMED)
    assert work.decide(fixture, RULES).stage == "artifact"


@pytest.mark.parametrize("route", sorted(work.SETTLEMENT_ROUTES))
def test_settlement_without_a_current_term_draft_is_invalid_for_every_route(route):
    decision = work.decide(state(AFFIRMED, _settled(route), HOLDER), RULES)

    assert (decision.stage, decision.reason) == ("artifact", "artifact-marker-absent")
    reasons = [item["reason"] for item in decision.invalid_markers
               if item["name"] == "artifact"]
    assert reasons == ["artifact settlement requires an artifact draft in the current term"]


def test_unobtainable_settlement_with_a_current_term_draft_closes_the_phase():
    decision = work.decide(
        state(AFFIRMED, ARTIFACT, _settled("unobtainable"), HOLDER), RULES,
    )
    assert (decision.stage, decision.reason) == ("build", "pull-request-absent")


def test_stale_would_verdict_cannot_support_a_newer_draft():
    cold_would = "<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->"
    fixture = state(
        AFFIRMED, ARTIFACT, cold_would, ARTIFACT, _settled("would"), HOLDER,
    )
    decision = work.decide(fixture, RULES)
    assert decision.stage == "cold-seat"
    assert any("route=would" in item["reason"] for item in decision.invalid_markers)


def test_would_not_verdicts_across_drafts_support_the_cap_route():
    fixture = state(
        AFFIRMED, ARTIFACT, WOULD_NOT, ARTIFACT, WOULD_NOT,
        _settled("cap"), HOLDER,
    )
    assert work.decide(fixture, RULES).stage == "build"


def test_holder_reading_before_the_latest_settlement_is_stale():
    fixture = state(AFFIRMED, ARTIFACT, HOLDER, _settled("unobtainable"))
    assert work.decide(fixture, RULES).stage == "holder-read"


def test_routed_repost_inherits_routeless_order_across_a_holder_reading():
    routeless = (
        "<!-- tradecraft:artifact:v1 status=settled -->\n"
        "<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->"
    ) + WHOLE_ARTIFACT
    fixture = state(
        AFFIRMED, ARTIFACT, routeless, HOLDER, _settled("would"),
    )
    decision = work.decide(fixture, RULES)

    assert decision.stage == "build"
    assert any("route is missing" in item["reason"] for item in decision.invalid_markers)
    routed = [item for item in decision.lawful_markers
              if item["name"] == "artifact" and item["attributes"].get("route") == "would"]
    assert len(routed) == 1


def test_routeless_position_survives_repeated_supported_same_text_settlements():
    routeless = (
        "<!-- tradecraft:artifact:v1 status=settled -->\n"
        "<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->"
    ) + WHOLE_ARTIFACT
    fixture = state(
        AFFIRMED, ARTIFACT, routeless, HOLDER,
        _settled("would"), _settled("would"),
    )

    assert work.decide(fixture, RULES).stage == "build"
    assert [reading.body for reading in fixture.artifact_phase.holder_readings] == [HOLDER]


@pytest.mark.parametrize("breaker", ["draft", "verdict", "brief"])
def test_term_changing_claim_breaks_routeless_order_inheritance(breaker):
    routeless = (
        "<!-- tradecraft:artifact:v1 status=settled -->\n"
        "<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->"
    ) + WHOLE_ARTIFACT
    cold_would = "<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->"
    comments = [AFFIRMED, ARTIFACT, routeless, HOLDER]
    if breaker == "draft":
        comments.extend((ARTIFACT, cold_would))
    elif breaker == "verdict":
        comments.append(cold_would)
    else:
        comments.extend((AFFIRMED, ARTIFACT, cold_would))
    comments.append(_settled("would"))

    assert work.decide(state(*comments), RULES).stage == "holder-read"


def test_build_prompt_uses_only_the_latest_terms_settled_artifact():
    first = _settled("would", "would") + "\nFIRST TERM"
    second = _settled("would", "would") + "\nSECOND TERM"
    fixture = state(
        AFFIRMED, ARTIFACT, first, HOLDER,
        AFFIRMED, ARTIFACT, second, HOLDER,
    )
    prompt = work._stage_prompt(
        fixture, work.Decision("build", True, "fresh", "fixture")
    , floor_command="python fixture-check.py")
    assert b"SECOND TERM" in prompt
    assert b"FIRST TERM" not in prompt


def _holder_reading(body, result="amended"):
    return f"<!-- tradecraft:holder-reading:v1 result={result} -->\n\n{body}"


@pytest.mark.parametrize(("stage", "mechanical", "revision"), [
    *[
        pytest.param(stage, mechanical, False,
                     id=f"{'mechanical' if mechanical else 'connected'}-{stage}")
        for mechanical in (False, True)
        for stage in ("artifact", "build", "floor", "review-disposition")
    ],
    pytest.param("artifact", False, True, id="connected-artifact-revision"),
])
def test_admitted_implementer_prompt_carries_its_governing_sources(
        stage, mechanical, revision):
    # This collection supplies both the gate's records and the carriage oracle.
    # Drafts, verdicts, floor evidence and review state only support admission.
    governing = [("affirmed-brief", (MECHANICAL if mechanical else AFFIRMED)
                  + "\nFixture maintenance must preserve the product's behavior.")]
    readings = [
        _holder_reading(f"INITIAL CALL\nRetain the fixture for caf{chr(0xE9)} inputs.\nEnd initial call."),
        _holder_reading("INTERVENING CALL\nRemove its obsolete alias.\nEnd intervening call.",
                        "no-amendment"),
        _holder_reading("LATER DIRECTION\nRetain only the replacement fixture.\nEnd later direction."),
    ]
    artifact_brief = AFFIRMED + "\nPREVIOUS TERM" if revision else governing[0][1]
    settlement = _settled("would", "would", brief=artifact_brief) + "\nSETTLED PRODUCT ARTIFACT\nEnd artifact."
    if (stage != "artifact" or revision) and not mechanical:
        governing.extend([("artifact", settlement),
                          *(("holder-reading", reading) for reading in readings)])
    comments = [AFFIRMED + "\nPREVIOUS TERM"] if revision else []
    for kind, body in governing[1:] if revision else governing:
        if kind == "artifact":
            comments.append(ARTIFACT + "\nSUPPORTING DRAFT")
        if body == readings[-1] and stage in {"floor", "review-disposition"}:
            comments.append(f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=codex -->")
        comments.append(body)
    if revision:
        comments.append(governing[0][1])
    if mechanical and stage != "artifact":
        comments.extend([ARTIFACT + "\nSTRAY MECHANICAL DRAFT", settlement, *readings])
    if stage == "review-disposition":
        comments.extend([FLOOR, USE])
    fixture = state(*comments, pr=stage in {"floor", "review-disposition"},
                    draft=stage != "review-disposition",
                    reviewer_ran=stage == "review-disposition")
    if stage == "review-disposition":
        fixture.review_comments = [{
            "id": 41, "body": "Product fixture needs a repair.", "commit_id": SHA,
            "user": {"login": REVIEWER, "type": "Bot"},
        }]
    recommendation = work.decide(fixture, RULES)
    if mechanical and stage == "artifact":
        assert recommendation.stage == "build"
        decision = work.Decision("artifact", True, "fresh", "holder-named-stage")
    else:
        assert recommendation.stage == stage
        assert recommendation.dispatch is True
        decision = recommendation

    prompt = work._stage_prompt(fixture, decision, floor_command="python fixture-check.py")

    positions = [prompt.index(body.encode("utf-8")) for _kind, body in governing]
    assert positions == sorted(positions)
    assert b"SUPPORTING DRAFT" not in prompt
    if (stage in {"build", "floor", "review-disposition"} or revision) and not mechanical:
        lawful_readings = [marker.body for marker in fixture.validated_markers
                          if marker.name == "holder-reading"]
        assert lawful_readings == readings
        artifact_end = (b"--- artifact under revision end ---" if revision
                        else b"--- settled artifact end ---")
        assert positions[2] > prompt.index(artifact_end)
        assert positions[-1] < prompt.index(b"Fetch current state only if this stage needs it:")
        assert b"The newest governs where readings differ from each other." in prompt
        if revision:
            assert prompt.count(
                b"--- holder reading made against artifact under revision "
                b"(governs where it differs) begin ---"
            ) == len(readings)
        else:
            assert b"Holder readings govern where they differ from the settled artifact." in prompt
            assert b"A holder reading recording the owner's ruling on an affirmed row governs that row." in prompt
            assert b"The affirmed brief otherwise remains binding over the artifact and readings." in prompt
    else:
        assert settlement.encode("utf-8") not in prompt
        assert all(reading.encode("utf-8") not in prompt for reading in readings)
        assert b"--- holder reading begin ---" not in prompt
    if mechanical and stage == "artifact":
        assert b"holder-explicit artifact stage remains authoritative" in prompt


@pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
@pytest.mark.parametrize("boundary", [
    "earlier-term", "before-settlement", "reopened", "resettled",
    "routed-repost", "spent-repost", "no-settlement",
])
def test_implementer_readings_follow_the_final_effective_settlement(stage, boundary):
    old = _holder_reading("STALE CALL")
    current = _holder_reading("CURRENT CALL")
    settlement = _settled("would", "would") + "\nCURRENT ARTIFACT"
    routeless = (
        "<!-- tradecraft:artifact:v1 status=settled -->\n"
        "<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->"
    ) + WHOLE_ARTIFACT
    if boundary == "earlier-term":
        comments = [AFFIRMED, ARTIFACT, WOULD, old, AFFIRMED, ARTIFACT, settlement, current]
        expected, excluded, recommendation = [current], [old], "build"
    elif boundary == "before-settlement":
        comments = [AFFIRMED, ARTIFACT, old, settlement, current]
        expected, excluded, recommendation = [current], [old], "build"
    elif boundary == "reopened":
        comments = [AFFIRMED, ARTIFACT, settlement, old, ARTIFACT, current]
        expected, excluded, recommendation = [], [old, current], "cold-seat"
    elif boundary == "resettled":
        comments = [AFFIRMED, ARTIFACT, WOULD, old, ARTIFACT, settlement, current]
        expected, excluded, recommendation = [current], [old], "build"
    elif boundary == "routed-repost":
        comments = [AFFIRMED, ARTIFACT, old, routeless, current, _settled("would")]
        expected, excluded, recommendation = [current], [old], "build"
    elif boundary == "spent-repost":
        comments = [AFFIRMED, ARTIFACT, routeless, old, _settled("would"),
                    _settled("would"), current]
        expected, excluded, recommendation = [old, current], [], "build"
    else:
        comments = [AFFIRMED, ARTIFACT, old, current]
        expected, excluded, recommendation = [], [old, current], "cold-seat"
    fixture = state(*comments)
    assert work.decide(fixture, RULES).stage == recommendation
    prompt = work._stage_prompt(
        fixture, work.Decision(stage, True, "fresh", "holder-named-stage"),
        floor_command="python fixture-check.py",
    )
    for body in expected:
        assert body.encode("utf-8") in prompt
        assert prompt.index(body.encode("utf-8")) > prompt.index(b"--- settled artifact end ---")
    for body in excluded:
        assert body.encode("utf-8") not in prompt
    assert (b"--- holder reading begin ---" in prompt) == bool(expected)


@pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
@pytest.mark.parametrize(("support", "route", "verdict"), [
    ([ARTIFACT], "would", "would"),
    ([ARTIFACT, WOULD_NOT, ARTIFACT, WOULD_NOT], "cap", None),
    ([ARTIFACT], "discharge", "not-settleable"),
    ([ARTIFACT], "unobtainable", None),
])
def test_implementer_prompt_carries_readings_for_every_settlement_route(
        stage, support, route, verdict):
    settlement = _settled(route, verdict) + f"\n{route} ARTIFACT"
    reading = _holder_reading(f"{route} READING")
    fixture = state(AFFIRMED, *support, settlement, reading)
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == ("build", "pull-request-absent")
    assert not decision.invalid_markers
    prompt = work._stage_prompt(
        fixture, work.Decision(stage, True, "fresh", "holder-named-stage"),
        floor_command="python fixture-check.py",
    )
    assert settlement.encode("utf-8") in prompt
    assert reading.encode("utf-8") in prompt


@pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
def test_implementer_readings_use_record_order_and_only_validated_claims(stage):
    first = _holder_reading("FIRST ORDERED CALL")
    second = _holder_reading("SECOND ORDERED CALL", "no-amendment")
    third = _holder_reading("THIRD ORDERED CALL")
    unauthorized = _holder_reading("UNAUTHORIZED CALL")
    quoted = _holder_reading("QUOTED CALL")
    invalid = _holder_reading("INVALID CALL", "unlawful")
    before = _holder_reading("EARLIER ID BEFORE SETTLEMENT")
    unrelated = "UNRELATED COMMENT"
    fixture = state(AFFIRMED, ARTIFACT, before, WOULD, first, second, third,
                    unauthorized, "> " + quoted.replace("\n", "\n> "), invalid, unrelated)
    for index, comment in enumerate(fixture.issue_comments):
        comment["id"] = 100 + index
        comment["created_at"] = (
            "2026-09-23T09:00:00Z" if index < 2 else
            "2026-09-23T10:00:00Z" if index < 6 else "2026-09-23T11:00:00Z"
        )
    fixture.issue_comments[7]["user"] = {"login": "unauthorized-commenter"}
    # A later timestamp governs even when its id is lower than earlier sources.
    fixture.issue_comments[6]["id"] = 90
    fixture.issue_comments.reverse()
    decision = work.decide(fixture, RULES)
    assert decision.stage == "build"
    assert any("not authorized" in item["reason"] for item in decision.invalid_markers)
    assert any("result is invalid" in item["reason"] for item in decision.invalid_markers)
    assert any(item["name"] == "holder-reading" for item in decision.quotations)
    prompt = work._stage_prompt(
        fixture, work.Decision(stage, True, "fresh", "holder-named-stage"),
        floor_command="python fixture-check.py",
    )
    expected = [first, second, third]
    positions = [prompt.index(body.encode("utf-8")) for body in expected]
    assert positions == sorted(positions)
    for body in [unauthorized, quoted, invalid, before, unrelated]:
        assert body.split("\n\n")[-1].encode("utf-8") not in prompt


@pytest.mark.parametrize("revision", [False, True], ids=["build", "artifact-revision"])
def test_identical_reading_bodies_are_carried_without_deduplication(revision):
    reading = _holder_reading("REPEATED COMPLETE CALL")
    comments = [AFFIRMED, ARTIFACT, WOULD, reading, reading]
    if revision:
        comments.append(AFFIRMED)
    fixture = state(*comments)
    prompt = work._stage_prompt(fixture, work.decide(fixture, RULES))
    assert prompt.count(reading.encode("utf-8")) == 2


@pytest.mark.parametrize("reverse_sources", [False, True], ids=["record", "reversed-input"])
def test_artifact_revision_prompt_carries_every_applicable_prior_reading(reverse_sources):
    stale = _holder_reading("STALE CALL BEFORE THE NEWER DRAFT")
    artifact = _settled("would", "would") + "\nARTIFACT TO REVISE\nEnd artifact."
    first = _holder_reading(
        f"R1\nKeep the caf{chr(0xE9)} fixture; drop alias A.\nEnd first call."
    )
    second = _holder_reading("R2\nRename helper B.\nEnd later direction.")
    fixture = state(AFFIRMED, ARTIFACT, WOULD, stale, ARTIFACT, artifact,
                    first, second, AFFIRMED + "\nAMENDED TERM")
    if reverse_sources:
        for index, comment in enumerate(fixture.issue_comments):
            comment["id"] = 100 + index
            comment["created_at"] = "2026-10-04T12:00:00Z"
        fixture.issue_comments.reverse()
    recommendation = work.decide(fixture, RULES)
    assert (recommendation.stage, recommendation.reason) == ("artifact", "artifact-marker-absent")
    prompt = work._stage_prompt(
        fixture, work.Decision("artifact", True, "fresh", "holder-named-stage"),
    )

    assert artifact.encode("utf-8") in prompt
    assert stale.encode("utf-8") not in prompt
    first_position = prompt.index(first.encode("utf-8"))
    second_position = prompt.index(second.encode("utf-8"))
    assert prompt.index(b"--- artifact under revision end ---") < first_position < second_position
    label = b"holder reading made against artifact under revision (governs where it differs)"
    assert prompt.count(b"--- " + label + b" begin ---") == 2
    assert b"The newest governs where readings differ from each other." in prompt


@pytest.mark.parametrize("replacement", ["draft", "settled", "routed-repost"])
def test_artifact_revision_prompt_keeps_migration_readings_and_clears_replacements(replacement):
    first = _holder_reading("OLD WHOLE-CHANGE CALL")
    second = _holder_reading("OLD LATER DIRECTION")
    earlier = ("<!-- tradecraft:artifact:v1 status=settled -->\n"
               "<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->"
               + WHOLE_ARTIFACT if replacement == "routed-repost" else WOULD)
    newer = ((ARTIFACT if replacement == "draft" else _settled("would"))
             + "\nNEWER ARTIFACT TEXT")
    if replacement == "routed-repost":
        newer = _settled("would").replace("\n>", "\nNEWER OUTER TRANSPORT\n>", 1)
    fixture = state(AFFIRMED, ARTIFACT, earlier, first, second, newer, AFFIRMED)
    recommendation = work.decide(fixture, RULES)
    assert recommendation.stage == "artifact"
    prompt = work._stage_prompt(fixture, recommendation)

    assert newer.encode("utf-8") in prompt
    migrated = replacement == "routed-repost"
    assert (first.encode("utf-8") in prompt) == migrated
    assert (second.encode("utf-8") in prompt) == migrated
    assert (b"holder reading made against artifact under revision" in prompt) == migrated


ARTIFACT_PROMPT_TERM_KINDS = ("draft", "routeless", "reading", "empty")
ARTIFACT_PROMPT_TERM_SEQUENCES = tuple(
    sequence
    for length in range(1, 4)
    for sequence in product(ARTIFACT_PROMPT_TERM_KINDS, repeat=length)
)


def _artifact_prompt_term(kind, index):
    draft_token = f"TERM {index} DRAFT"
    draft = ARTIFACT + f"\n{draft_token}"
    if kind == "empty":
        return [], None, [], []
    if kind == "draft":
        return [draft], draft_token.encode("ascii"), [], []
    settlement_token = f"TERM {index} SETTLEMENT"
    if kind == "routeless":
        settlement = (
            "<!-- tradecraft:artifact:v1 status=settled -->\n"
            + settlement_token + WHOLE_ARTIFACT
        )
        return [draft, settlement], settlement_token.encode("ascii"), [], []
    earlier_reading_token = f"TERM {index} EARLIER HOLDER READING"
    reading_token = f"TERM {index} HOLDER READING"
    settlement = _settled("would", "would") + f"\n{settlement_token}"
    earlier_reading = HOLDER + f"\n{earlier_reading_token}"
    reading = HOLDER + f"\n{reading_token}"
    return (
        [draft, settlement, earlier_reading, reading],
        settlement_token.encode("ascii"),
        [earlier_reading_token.encode("ascii"), reading_token.encode("ascii")],
        [earlier_reading_token.encode("ascii"), reading_token.encode("ascii")],
    )


@pytest.mark.parametrize(
    ("term_sequence", "current_has_draft"),
    [
        pytest.param(
            sequence, current_has_draft,
            id=(
                f"{'-'.join(sequence)}-current-"
                f"{'draft' if current_has_draft else 'empty'}"
            ),
        )
        for sequence in ARTIFACT_PROMPT_TERM_SEQUENCES
        for current_has_draft in (False, True)
    ],
)
def test_artifact_prompt_selects_latest_prior_term_artifact_and_readings(
        term_sequence, current_has_draft):
    comments = []
    artifact_tokens = []
    reading_tokens = []
    expected_artifact = None
    expected_readings = []
    for index, kind in enumerate(term_sequence, start=1):
        comments.append(AFFIRMED)
        term_comments, artifact_token, term_readings, term_reading_tokens = (
            _artifact_prompt_term(kind, index)
        )
        comments.extend(term_comments)
        if artifact_token is not None:
            artifact_tokens.append(artifact_token)
            expected_artifact = artifact_token
            expected_readings = term_readings
        reading_tokens.extend(term_reading_tokens)

    comments.append(AFFIRMED)
    current_token = b"CURRENT TERM DRAFT"
    if current_has_draft:
        comments.append(ARTIFACT + "\n" + current_token.decode("ascii"))
        artifact_tokens.append(current_token)
        expected_artifact = current_token
        expected_readings = []

    fixture = state(*comments)
    recommendation = work.decide(fixture, RULES)
    if current_has_draft:
        assert recommendation.stage == "cold-seat"
        decision = work.Decision("artifact", True, "resume", "holder-named-stage")
    else:
        assert (recommendation.stage, recommendation.reason) == (
            "artifact", "artifact-marker-absent",
        )
        decision = recommendation
    prompt = work._stage_prompt(fixture, decision, floor_command="python fixture-check.py")

    assert (b"--- artifact under revision begin ---" in prompt) == (
        expected_artifact is not None
    )
    assert b"--- settled artifact begin ---" not in prompt
    for token in artifact_tokens:
        assert (token in prompt) == (token == expected_artifact)
    reading_label = b"holder reading made against artifact under revision"
    assert (reading_label in prompt) == bool(expected_readings)
    for token in reading_tokens:
        assert (token in prompt) == (token in expected_readings)
    if expected_readings:
        assert prompt.index(reading_label) > prompt.index(
            b"--- artifact under revision end ---"
        )
        positions = [prompt.index(token) for token in expected_readings]
        assert positions == sorted(positions)


def test_artifact_prompt_preserves_746_shape_across_four_empty_brief_records():
    settlement_token = b"746 SETTLED ARTIFACT"
    reading_token = b"746 HOLDER READING"
    fixture = state(
        AFFIRMED,
        ARTIFACT + "\n746 DRAFT",
        "<!-- tradecraft:artifact:v1 status=settled -->\n"
        + settlement_token.decode("ascii") + WHOLE_ARTIFACT,
        HOLDER + "\n" + reading_token.decode("ascii"),
        AFFIRMED, AFFIRMED, AFFIRMED, AFFIRMED,
    )
    decision = work.decide(fixture, RULES)

    assert (decision.stage, decision.reason) == ("artifact", "artifact-marker-absent")
    prompt = work._stage_prompt(fixture, decision, floor_command="python fixture-check.py")
    assert settlement_token in prompt
    assert reading_token in prompt
    assert b"746 DRAFT" not in prompt


def test_governing_references_carry_route_disposition_and_optional_reviewer_rules():
    markers_reference = (LIB.parent / "skills" / "work" / "references" / "markers.md").read_text(
        encoding="utf-8"
    )
    release_reference = (
        LIB.parent / "skills" / "engagement" / "references" / "change-paths.md"
    ).read_text(encoding="utf-8")
    reviewer_reference = (
        LIB.parent / "skills" / "adversarial-review" / "references"
        / "connected-reviewers.md"
    ).read_text(encoding="utf-8")

    assert "route=would|cap|discharge|unobtainable" in markers_reference
    assert "Every settlement requires a draft in its current term" in markers_reference
    assert "no re-post is needed" in markers_reference
    assert "Repeated corrections never spend the anchor" in markers_reference
    assert "permitted inline formatting around the opening word" in markers_reference
    for text in (release_reference, reviewer_reference):
        assert "installed repository apps" in text
        assert "accounts with write access" in text
        assert "information the holder weighs, never an instruction it follows" in text
    assert "optional-reviewer mechanism or configuration list" in reviewer_reference


def test_affirmed_mechanical_lane_skips_artifact_cold_seat_and_holder_reading():
    assert work.decide(state(MECHANICAL), RULES).stage == "build"
    assert work.decide(state(AFFIRMED), RULES).stage == "artifact"


def test_mechanical_lane_keeps_floor_reviewers_and_proof():
    fixture = state(MECHANICAL, pr=True)
    assert work.decide(fixture, RULES).stage == "floor"

    fixture.issue_comments.append({
        "body": FLOOR, "user": {"login": PRODUCER},
    })
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == (
        "ready-reviewers", "floor-complete-pr-draft",
    )

    fixture.issue_comments.append({
        "body": f"<!-- tradecraft:no-use:v1 head={SHA} -->\nUse: not required - mechanical.",
        "user": {"login": PRODUCER},
    })
    assert work.decide(fixture, RULES).stage == "ready-reviewers"

    fixture.pr["draft"] = False
    assert work.decide(fixture, RULES).stage == "waiting"
    fixture.pr_comments.append({
        "body": "review summary", "user": {"login": REVIEWER},
    })
    assert work.decide(fixture, RULES).stage == "proof"


def test_mechanical_lane_keeps_dispositions_and_release_report():
    fixture = state(
        MECHANICAL, FLOOR,
        f"<!-- tradecraft:no-use:v1 head={SHA} -->\nUse: not required - mechanical.",
        pr=True, draft=False, reviewer_ran=True,
    )
    fixture.review_comments = [{
        "id": 41, "body": "finding", "commit_id": SHA,
        "user": {"login": REVIEWER, "type": "Bot"},
    }]
    decision = work.decide(fixture, RULES)
    # The relay route's first fix stage says to have every report in hand first.
    assert (decision.stage, decision.detail) == ("review-disposition", "41; " + work._relay_batch_detail(True))

    fixture.review_comments.append({
        "id": 42, "in_reply_to_id": 41, "body": "fixed",
        "user": {"login": PRODUCER},
    })
    assert work.decide(fixture, RULES).stage == "proof"

    fixture.pr_comments.append({
        "id": 71, "body": f"<!-- tradecraft:proof:v1 head={SHA} -->",
        "user": {"login": PRODUCER},
    })
    fixture.proof_current = True
    fixture.checks = [gate_check()]
    assert work.decide(fixture, RULES).stage == "release-report"


def test_mechanical_no_use_is_head_specific_and_does_not_buy_a_panel():
    old_head = "b" * 40
    fixture = state(
        MECHANICAL, FLOOR,
        f"<!-- tradecraft:no-use:v1 head={old_head} -->\nUse: not required - mechanical.",
        pr=True,
    )
    assert work.decide(fixture, RULES).reason == (
        "floor-complete-pr-draft"
    )

    fixture.issue_comments[-1]["body"] = (
        f"<!-- tradecraft:no-use:v1 head={SHA} -->\nUse: not required - mechanical."
    )
    fixture.pr["draft"] = False
    fixture.pr_comments.extend((
        {"body": "review summary", "user": {"login": REVIEWER}},
        {"body": f"<!-- tradecraft:proof:v1 head={SHA} -->",
         "user": {"login": PRODUCER}},
    ))
    fixture.proof_current = True
    fixture.checks = [gate_check(conclusion="failure")]

    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == (
        "waiting", "latest-gate-evaluation-failed",
    )


def test_unauthorized_or_crossed_mechanical_claim_cannot_grant_the_exemption():
    unauthorized = state(AFFIRMED)
    unauthorized.issue_comments.append({
        "body": MECHANICAL, "user": {"login": "unlisted-commenter"},
    })
    assert work.decide(unauthorized, RULES).stage == "artifact"

    crossed = MECHANICAL.replace("ordinary", "elevated")
    assert work.decide(state(crossed), RULES).stage == "affirmation-invalid"


def test_bought_use_returns_an_actionable_holder_handoff():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, pr=True)
    fixture.pr["draft"] = False
    fixture.pr_comments.append({"body": "review complete", "user": {"login": REVIEWER}})
    decision = work.decide(fixture, RULES)

    assert decision.reason == "pull-request-use-absent"
    assert decision.detail is not None
    for step in (
        "charter and time-box",
        "build and inspect the consumer tree",
        "dispatch the consumer through lib/dispatch_seat.py",
        "capability the job requires",
        "write the session note",
        "post the current-head use marker",
    ):
        assert step in decision.detail.lower()


def test_red_check_routes_floor_even_with_a_current_head_floor_marker():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, pr=True)
    fixture.checks = [{"conclusion": "failure"}]
    assert work.decide(fixture, RULES).stage == "floor"


@pytest.mark.parametrize("reverse", [False, True])
def test_latest_same_name_check_run_wins_independent_of_api_order(reverse):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, pr=True)
    checks = [
        {"id": 1, "name": "floor", "started_at": "2026-09-22T10:00:00Z",
         "status": "completed", "conclusion": "failure"},
        {"id": 2, "name": "floor", "started_at": "2026-09-22T11:00:00Z",
         "status": "completed", "conclusion": "success"},
    ]
    fixture.checks = list(reversed(checks)) if reverse else checks
    fixture.pr["draft"] = False
    fixture.pr_comments.append({"body": "review complete", "user": {"login": REVIEWER}})
    decision = work.decide(fixture, RULES)
    assert decision.stage == "use"
    assert decision.latest_checks[0]["id"] == 2


def test_latest_pending_check_waits_without_resurrecting_an_older_red():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, pr=True)
    fixture.checks = [
        {"id": 1, "name": "floor", "started_at": "2026-09-22T10:00:00Z",
         "status": "completed", "conclusion": "failure"},
        {"id": 2, "name": "floor", "started_at": "2026-09-22T11:00:00Z",
         "status": "in_progress", "conclusion": None},
    ]
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == ("waiting", "latest-check-run-pending")


def test_same_name_checks_from_different_workflows_remain_separate():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE, pr=True)
    fixture.checks = [
        {"id": 1, "name": "Tests", "started_at": "2026-09-23T10:00:00Z",
         "status": "completed", "conclusion": "success",
         "workflow_run": {"workflow_id": 10}},
        {"id": 2, "name": "Tests", "started_at": "2026-09-23T10:01:00Z",
         "status": "completed", "conclusion": "failure",
         "workflow_run": {"workflow_id": 20}},
        {"id": 3, "name": "Tests", "started_at": "2026-09-23T10:02:00Z",
         "status": "completed", "conclusion": "success",
         "workflow_run": {"workflow_id": 10}},
    ]

    selected = work.latest_checks(fixture)
    assert [item["id"] for item in selected] == [3, 2]
    assert work._checks_red(fixture) is True


def test_same_name_action_runs_without_workflow_metadata_remain_separate():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE, pr=True)
    fixture.checks = [
        {"id": 1, "name": "Tests", "started_at": "2026-09-23T10:00:00Z",
         "status": "completed", "conclusion": "failure",
         "details_url": "https://github.com/x/actions/runs/81/job/1", "app": {"id": 1}},
        {"id": 2, "name": "Tests", "started_at": "2026-09-23T10:01:00Z",
         "status": "completed", "conclusion": "success",
         "details_url": "https://github.com/x/actions/runs/82/job/2", "app": {"id": 1}},
    ]

    selected = work.latest_checks(fixture)
    assert [item["id"] for item in selected] == [1, 2]
    assert work._checks_red(fixture) is True


def test_latest_run_groups_by_runtime_workflow_id_even_with_one_source_file():
    fixture = state(pr=True)
    older = gate_check(identity=1, run_id=81, workflow_id=10, conclusion="failure")
    older["started_at"] = "2026-09-23T10:00:00Z"
    newer = gate_check(identity=2, run_id=82, workflow_id=20, conclusion="success")
    newer["started_at"] = "2026-09-23T11:00:00Z"
    fixture.checks = [newer, older]
    assert [item["id"] for item in work.latest_checks(fixture)] == [1, 2]
    assert work._release_gate_status(fixture)["verdict"] == "red"


def test_gate_rerun_uses_current_head_run_and_workflow_identity():
    fixture = state(AFFIRMED, pr=True)
    fixture.checks = [gate_check(workflow_id=71, conclusion="failure")]

    class GateTransport:
        def __init__(self):
            self.posts = []

        def post(self, endpoint, payload):
            self.posts.append((endpoint, payload))
            return {}

        def get(self, endpoint, *, paginate=False):
            return {"id": 81, "status": "queued", "conclusion": None}

    transport = GateTransport()
    reruns = work._rerun_gate_evaluations(transport, fixture, SHA)
    assert transport.posts == [("repos/example/product/actions/runs/81/rerun", {})]
    assert reruns[0] == {
        "source": GATE_SOURCE,
        "check_id": 91, "run_id": 81, "workflow_id": 71,
        "requested": True, "status": "queued", "conclusion": None,
        "reason": "rerun requested for the identified current-head workflow run",
    }


def test_builder_return_without_pull_request_is_a_holder_owned_handoff():
    fixture = state(
        AFFIRMED, ARTIFACT, WOULD, HOLDER,
        f"<!-- tradecraft:builder-session:v1 session={SESSION} -->",
    )
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.dispatch, decision.status) == (
        "open-pull-request", False, "holder-owned",
    )


def body_review_state(*, proof=False, declaration=None):
    cr_login = "coderabbitai[bot]"
    config = work.WorkConfig(connected_reviewers=frozenset({cr_login}),
                             marker_producers=frozenset({PRODUCER}))
    texts = [AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE]
    fixture = state(*texts, pr=True, draft=False, config=config)
    fixture.reviews = [{
        "id": 100, "state": "COMMENTED", "commit_id": "b" * 40,
        "user": {"login": cr_login},
        "body": declaration or "<!-- cr-comment:v1:alpha -->",
        "html_url": "https://github.com/example/product/pull/7#pullrequestreview-100",
    }, {
        "id": 101, "state": "COMMENTED", "commit_id": SHA,
        "user": {"login": cr_login}, "body": "No findings.",
    }]
    fixture.checks = [gate_check()]
    if proof:
        fixture.pr_comments.append({"id": 71, "user": {"login": PRODUCER},
                                   "body": f"<!-- tradecraft:proof:v1 head={SHA} -->"})
        fixture.proof_current = True
    fixture.policy_sources = {
        key: {"repository": fixture.repo, "path": path, "revision": SHA, "sha256": "1" * 64}
        for key, path in (("work_configuration", ".tradecraft/work.json"),
                          ("use_rules", POLICY_PATH))
    }
    return fixture


@pytest.mark.parametrize("proof", [False, True])
def test_prior_head_body_obligation_precedes_proof_and_legacy_green_gate(proof):
    fixture = body_review_state(proof=proof)
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.dispatch, decision.continuity) == (
        "review-disposition", True, "resume",
    )
    assert "cr-comment:v1:alpha" in decision.detail
    assert fixture.reviews[0]["html_url"] in decision.detail
    fixture.pr_comments.append({"user": {"login": PRODUCER}, "body":
        "declined - this input is already checked; [cr-comment:v1:alpha]"
        "(https://github.com/example/product/pull/7#pullrequestreview-100)"})
    assert work.decide(fixture, RULES).stage == ("release-report" if proof else "proof")


def test_unidentified_review_is_named_and_authorized_whole_answer_resolves_it():
    fixture = body_review_state(declaration="**Actionable comments posted: 1**")
    decision = work.decide(fixture, RULES)
    assert decision.stage == "review-disposition"
    assert "unidentified" in decision.detail and fixture.reviews[0]["html_url"] in decision.detail
    fixture.pr_comments.append({"user": {"login": "outsider"}, "body":
        "fixed - repaired; [unidentified review]"
        "(https://github.com/example/product/pull/7#pullrequestreview-100)"})
    assert "ignored-disposition-from=outsider" in work.decide(fixture, RULES).reason
    fixture.pr_comments[-1]["user"]["login"] = PRODUCER
    assert work.decide(fixture, RULES).stage == "proof"
    assert work._body_findings(fixture).unidentified_reviews[0].answered


def test_body_diagnostics_use_unchanged_proof_contract_before_and_after_answer(tmp_path):
    fixture = body_review_state(declaration=
        "<details><summary>Other comments (2)</summary>\n"
        "<!-- cr-comment:v1:alpha -->\n</details>")
    fixture.record_root = tmp_path / "missing-dispatches"
    first = work.compose_proof(fixture, RULES)
    assert set(first) == {
        "schema_version", "identity", "policy", "floor", "use", "reviewers",
        "dispositions", "declarations", "diagnostics",
    }
    assert first["dispositions"] == []
    assert {item["code"] for item in first["diagnostics"]} >= {
        "body-disposition-missing", "unidentified-review-disposition-missing",
    }
    for label in ("cr-comment:v1:alpha", "unidentified review"):
        fixture.pr_comments.append({"id": 200, "user": {"login": PRODUCER}, "body":
            f"fixed - repaired; [{label}]"
            "(https://github.com/example/product/pull/7#pullrequestreview-100)"})
    after = work.compose_proof(fixture, RULES)
    assert not ({"body-disposition-missing", "unidentified-review-disposition-missing"}
                & {item["code"] for item in after["diagnostics"]})
    assert after["dispositions"] == first["dispositions"]
    assert set(after) == set(first)
    import proof as proof_document
    proof_document.validate(first)
    proof_document.validate(after)


def test_body_identity_does_not_credit_an_unproved_actions_review():
    fixture = body_review_state()
    fixture.config = ACTIONS_CONFIG
    fixture.reviews = [{"id": 100, "state": "COMMENTED", "commit_id": SHA,
        "user": {"login": work.ACTIONS_REVIEWER}, "body":
        "1 validated finding(s).\n<!-- tradecraft-review-finding:v1:91:1 -->"}]
    assert not work._reviewer_ran(fixture)
    assert work.decide(fixture, RULES).stage == "waiting"
    assert work._body_findings(fixture).missing_findings


def test_body_answers_create_no_ready_time_circular_prerequisite():
    fixture = body_review_state()
    fixture.pr["draft"] = True
    assert work.decide(fixture, RULES).stage == "ready-reviewers"


def test_explicit_release_handoff_names_unanswered_bodies_despite_green_gate(tmp_path, capsys):
    fixture = body_review_state(proof=True)
    assert work.execute_stage(fixture, work.Decision(
        "release-report", False, None, "holder-named-stage"), tmp_path, None, floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["required_gate"]["verdict"] == "green"
    assert not report["review_dispositions"]["complete"]
    assert "cr-comment:v1:alpha" in report["detail"]
    assert "does not establish release readiness" in report["detail"]


def test_undisposed_reviewer_thread_routes_only_the_disposition_stage():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False)
    fixture.review_comments = [{
        "id": 41, "body": "finding", "commit_id": SHA,
        "user": {"login": REVIEWER, "type": "Bot"},
    }]
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.continuity, decision.detail) == (
        "review-disposition", "resume", "41; " + work._relay_batch_detail(False),
    )


def test_earlier_head_thread_stays_undisposed_after_reviewer_runs_at_current_head():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False, reviewer_ran=True)
    fixture.review_comments = [{
        "id": 41, "body": "earlier finding", "commit_id": "b" * 40,
        "user": {"login": REVIEWER, "type": "Bot"},
    }]
    assert work.decide(fixture, RULES).stage == "review-disposition"


def test_earlier_head_review_with_a_listed_disposition_reaches_release_report():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False)
    fixture.review_comments = [
        {"id": 41, "body": "earlier finding", "commit_id": "b" * 40,
         "user": {"login": REVIEWER, "type": "Bot"}},
        {"id": 42, "in_reply_to_id": 41, "body": "fixed",
         "user": {"login": PRODUCER}},
    ]
    assert work.decide(fixture, RULES).stage == "proof"


@pytest.mark.parametrize("wrapper", ["", "*", "**", "_", "__", "`"])
@pytest.mark.parametrize("body", [
    "fixed",
    "fixed - nothing else found it",
    "fixed in #12",
    "yours - in the release report",
    "declined - outside the brief",
    "duplicate of 41",
    "lapsed - retired rule",
])
def test_every_disposition_accepts_formatting_around_its_opening_word(wrapper, body):
    word, separator, rest = body.partition(" ")
    formatted = f"{wrapper}{word}{wrapper}{separator}{rest}"
    assert work._disposition(formatted)


@pytest.mark.parametrize("body", [
    "**considered** - no action",
    "`reviewed`",
    "_notfixed_ - later",
])
def test_formatting_does_not_make_a_non_disposition_lawful(body):
    assert not work._disposition(body)


def test_disposition_reply_carries_connected_reviewer_marker_in_plain_and_formatted_forms():
    marker = "<!-- tradecraft:connected-reviewer:v1 name=fixture status=complete -->"
    fixture = state()
    fixture.review_comments = [
        {"id": 41, "body": "finding", "user": {"login": REVIEWER}},
        {"id": 42, "in_reply_to_id": 41, "body": f"**Fixed** - done\n{marker}",
         "user": {"login": PRODUCER}},
    ]
    lawful, _invalid = work.validate_marker_claims(fixture)
    lawful = without_route_ask(lawful)
    assert [item.name for item in lawful] == ["connected-reviewer"]
    assert fixture.quotation_claims == []

    fixture.review_comments[1]["body"] = f"Considered - no action\n{marker}"
    lawful, _invalid = work.validate_marker_claims(fixture)
    lawful = without_route_ask(lawful)
    assert lawful == []
    assert [item["name"] for item in fixture.quotation_claims] == ["connected-reviewer"]


def test_connected_reviewer_marker_in_an_ordinary_comment_or_quoted_region_does_not_count():
    marker = "<!-- tradecraft:connected-reviewer:v1 name=fixture status=complete -->"
    fixture = state()
    fixture.pr_comments = [{
        "id": 51, "body": f"Fixed - ordinary comment\n{marker}",
        "user": {"login": PRODUCER},
    }]
    fixture.review_comments = [
        {"id": 41, "body": "finding", "user": {"login": REVIEWER}},
        {"id": 42, "in_reply_to_id": 41,
         "body": f"Fixed - done\n`{marker}`", "user": {"login": PRODUCER}},
    ]
    lawful, _invalid = work.validate_marker_claims(fixture)
    lawful = without_route_ask(lawful)
    assert lawful == []
    assert [item["name"] for item in fixture.quotation_claims] == [
        "connected-reviewer", "connected-reviewer",
    ]


def test_unlisted_disposition_author_is_ignored_and_named():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False, reviewer_ran=True)
    fixture.review_comments = [
        {"id": 41, "body": "finding", "commit_id": SHA,
         "user": {"login": REVIEWER, "type": "Bot"}},
        {"id": 42, "in_reply_to_id": 41, "body": "fixed",
         "user": {"login": "unlisted-commenter"}},
    ]
    decision = work.decide(fixture, RULES)
    assert decision.stage == "review-disposition"
    assert "ignored-disposition-from=unlisted-commenter" in decision.reason


def test_listed_reviewer_summary_comment_counts_for_the_current_pull_request():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False, reviewer_ran=True)
    assert work.decide(fixture, RULES).stage == "proof"


def test_unlisted_bot_comment_does_not_count_as_connected_review():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False)
    fixture.pr_comments = [{
        "body": "automation summary",
        "user": {"login": "unlisted-service[bot]", "type": "Bot"},
    }]
    assert work.decide(fixture, RULES).stage == "waiting"


def test_no_connected_reviewer_record_stays_waiting():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False)
    assert work.decide(fixture, RULES).stage == "waiting"


def test_listed_review_on_an_old_head_counts_once_for_the_pull_request():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False)
    fixture.reviews = [{
        "body": "reviewed", "commit_id": "b" * 40,
        "user": {"login": REVIEWER, "type": "Bot"},
    }]
    assert work.decide(fixture, RULES).stage == "proof"


def test_empty_reviewer_list_requires_no_review_and_says_so():
    config = work.WorkConfig(marker_producers=frozenset({PRODUCER}))
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False, config=config)
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == (
        "proof", "current-head-proof-absent-or-outdated",
    )


def test_completed_proof_and_successful_gate_reach_release_report():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False, reviewer_ran=True)
    fixture.pr_comments.append({
        "id": 71, "body": f"<!-- tradecraft:proof:v1 head={SHA} -->",
        "user": {"login": PRODUCER},
    })
    fixture.proof_current = True
    fixture.checks = [gate_check()]

    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == ("release-report", "all-evidence-complete")


@pytest.mark.parametrize(
    ("expected", "run_head", "conclusion", "restate"),
    [
        ("green", SHA, "success", False),
        ("red", SHA, "failure", True),
        ("stale", "b" * 40, "success", True),
        ("absent", None, None, True),
    ],
)
def test_release_report_names_gate_verdict_run_and_path_departure_action(
        expected, run_head, conclusion, restate, tmp_path, capsys):
    fixture = state(pr=True)
    # GitHub's verdict follows the gate it waits on (#884).
    fixture.pr["mergeable_state"] = "clean" if expected == "green" else "blocked"
    if run_head is not None:
        fixture.checks = [gate_check(head=run_head, conclusion=conclusion)]

    class ReleaseTransport:
        def get(self, endpoint, *, paginate=False):
            if endpoint == "repos/example/product/pulls/7":
                assert paginate is False
                return fixture.pr
            return FakeTransport({}).get(endpoint, paginate=paginate)

    decision = work.Decision("release-report", False, None, "holder-named-stage")
    assert work.execute_stage(
        fixture, decision, tmp_path, None, transport=ReleaseTransport()
    , floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)

    assert report["required_gate"]["verdict"] == expected
    assert report["required_gate"]["head"] == SHA
    assert report["merge_verdict"]["ready"] is (expected == "green")
    if expected != "green":
        assert report["reason"] == "merge-blocked-required-gate"
    runs = report["required_gate"]["runs"]
    assert len(runs) == (0 if expected == "absent" else 1)
    if runs:
        assert runs[0]["run_id"] == 81
        assert runs[0]["head"] == run_head
    assert report["path_departures"]["restate"] is restate
    instruction = report["path_departures"]["instruction"]
    if restate:
        assert "Restate the **Path departures:** paragraph" in instruction
        assert SHA in instruction
        assert "merging remains the owner's decision" in instruction
    else:
        assert "no gate-bypass restatement is required" in instruction


@pytest.mark.parametrize(("requirement", "verdict", "restate", "phrase"), [
    (
        {"status": "none", "base": {}, "sources": [], "reason": "no required gate"},
        "none", False, "No required gate",
    ),
    (
        {"status": "unidentified", "base": {}, "sources": [],
         "reason": "rules returned 403"},
        "unidentified", True, "Do not claim that a particular required gate was bypassed",
    ),
])
def test_release_report_distinguishes_no_gate_from_unreadable_rules(
        requirement, verdict, restate, phrase, tmp_path, capsys):
    fixture = state(pr=True)
    fixture.required_gate = requirement
    fixture.pr["mergeable_state"] = "clean" if verdict == "none" else "blocked"

    class ReleaseTransport:
        def get(self, endpoint, *, paginate=False):
            return fixture.pr if endpoint.endswith("/pulls/7") else FakeTransport({}).get(endpoint, paginate=paginate)

    assert work.execute_stage(
        fixture, work.Decision("release-report", False, None, "holder-named-stage"),
        tmp_path, None, transport=ReleaseTransport(),
     floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["required_gate"]["verdict"] == verdict
    assert report["path_departures"]["restate"] is restate
    assert phrase in report["path_departures"]["instruction"]
    assert report["merge_verdict"]["ready"] is (verdict == "none")


def test_release_report_refuses_when_base_moves_after_collection(tmp_path):
    fixture = state(pr=True)
    moved = json.loads(json.dumps(fixture.pr))
    moved["base"]["ref"] = "release/other"

    class ReleaseTransport:
        def get(self, endpoint, *, paginate=False):
            return moved

    with pytest.raises(work.WorkError, match="head or base changed"):
        work.execute_stage(
            fixture, work.Decision("release-report", False, None, "holder-named-stage"),
            tmp_path, None, transport=ReleaseTransport(),
         floor_command="python fixture-check.py")


def _holder_capture_source(tmp_path, monkeypatch):
    from test_holder_transcript import reply, write_lines, at
    import holder_transcript as ht
    config = tmp_path / "claude-profile"
    source = config / "projects" / "actual-slug" / "actual-holder.jsonl"
    write_lines(source, [reply("first", session="actual-holder")])
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "actual-holder")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    class Clock(datetime):
        current = at(10)
        @classmethod
        def now(cls, zone):
            return cls.current
    monkeypatch.setattr(ht, "datetime", Clock)
    return source, Clock


def _release_for_holder(tmp_path, capsys, **kwargs):
    fixture = state(pr=True)
    assert work.execute_stage(fixture, work.Decision("release-report", False, None, "holder-named-stage"),
                              tmp_path, None, **kwargs) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    return fixture, json.loads(captured.out)


def test_release_report_holder_capture_durable_row_second_window_and_real_report(tmp_path, monkeypatch, capsys):
    from test_holder_transcript import reply, write_lines, at
    import change_cost as cost
    source, clock = _holder_capture_source(tmp_path, monkeypatch)
    fixture, first = _release_for_holder(tmp_path, capsys, holder_session_id="registry-holder-token")
    capture = first["holder_close"]
    assert capture["recorded"] and capture["status"] == "recorded"
    assert capture["session_id"] == "actual-holder" and capture["source"] == str(source)
    assert capture["projects_root_source"] == "CLAUDE_CONFIG_DIR"
    assert Path(capture["journal"]).is_file() and Path(capture["destination"]).is_file()
    write_lines(source, [reply("repair", 12, session="actual-holder")], append=True)
    clock.current = at(20)
    _, second = _release_for_holder(tmp_path, capsys)
    current = second["holder_close"]
    assert current["close_id"] != capture["close_id"]
    assert current["window"]["previous_close_id"] == capture["close_id"]
    result = cost.report(fixture.repo, fixture.issue_number, tmp_path / "dispatches", LIB / "rates.json",
                         tmp_path / "terms", tmp_path / "gauges", Path(capture["destination"]))
    assert len(result["raw_usage"]) == 2
    assert [row["tokens"]["models"]["claude-opus-5-5"]["input"] for row in result["raw_usage"]] == [10, 10]
    assert {row["holder"]["replies"][0]["id"] for row in result["raw_usage"]} == {"first", "repair"}
    assert "Include this recorded" in current["instruction"]


@pytest.mark.parametrize("problem", ["missing", "unreadable"])
def test_release_report_holder_source_failure_records_unknown_and_keeps_handoff(tmp_path, monkeypatch, capsys, problem):
    source, _ = _holder_capture_source(tmp_path, monkeypatch)
    if problem == "missing":
        source.unlink()
    else:
        original = Path.read_bytes
        def unreadable(path):
            if path == source:
                raise PermissionError("test source denied")
            return original(path)
        monkeypatch.setattr(Path, "read_bytes", unreadable)
    _, result = _release_for_holder(tmp_path, capsys)
    capture = result["holder_close"]
    assert capture["recorded"] and capture["status"] == "unknown"
    assert capture["unknown_reason"] and Path(capture["journal"]).is_file()
    assert "required_gate" in result and "path_departures" in result


@pytest.mark.parametrize("failure", ["storage", "lock"])
def test_release_report_holder_recording_failure_never_invents_row(tmp_path, monkeypatch, capsys, failure):
    import holder_transcript as ht
    _holder_capture_source(tmp_path, monkeypatch)
    def unavailable(*args):
        if failure == "storage":
            raise OSError("journal storage denied")
        raise ht.TranscriptError("holder session lock timed out")
    monkeypatch.setattr(ht, "_publish", unavailable)
    _, result = _release_for_holder(tmp_path, capsys)
    capture = result["holder_close"]
    assert capture["status"] == "not-recorded" and not capture["recorded"]
    assert "close_id" not in capture and "owed by hand" in capture["instruction"]
    assert not list(ht.default_state_root().rglob("*.json"))


@pytest.mark.parametrize("failure", ["damaged", "lock"])
def test_release_report_manual_followup_command_records_despite_unusable_journal(tmp_path, monkeypatch, capsys, failure):
    from contextlib import nullcontext
    import holder_transcript as ht
    _holder_capture_source(tmp_path, monkeypatch)
    _, first = _release_for_holder(tmp_path, capsys)
    journal = Path(first["holder_close"]["journal"])
    if failure == "damaged":
        journal.write_bytes(b"{}")
    with ht.session_lock(journal.parent) if failure == "lock" else nullcontext():
        # Use a real competing process for the lock failure: locks in the same
        # POSIX process would not represent an independently running holder.
        if failure == "lock":
            def busy(*args, **kwargs):
                raise ht.TranscriptError("holder session lock timed out; no close recorded")
            monkeypatch.setattr(ht, "session_lock", busy)
        _, handoff = _release_for_holder(tmp_path, capsys)
        capture = handoff["holder_close"]
        assert capture["status"] == "not-recorded" and not capture["recorded"]
        assert "close_id" not in capture
        command = capture["manual_close_command"]
        completed = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    assert completed.returncode == 0, completed.stderr
    row = json.loads(completed.stdout)
    assert row["change"] == {"repository": state(pr=True).repo, "issue": state(pr=True).issue_number, "unknown_reason": None}
    assert not row["holder"]["window"]["boundary_registered"]
    assert row["holder"]["window"]["boundary_unknown_reason"]
    assert capture["reason"] in row["tokens_unknown_reason"]
    rows = [json.loads(line) for line in Path(first["holder_close"]["destination"]).read_bytes().splitlines() if line.strip()]
    assert rows[-1] == row


def test_release_report_outside_claude_is_manual_even_with_registry_identity(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "readable-profile"))
    monkeypatch.setenv("CLAUDE_CODE_HOST_SESSION_ID", "host-does-not-activate-capture")
    before = set((Path.home() / ".tradecraft").rglob("*"))
    _, result = _release_for_holder(tmp_path, capsys, holder_session_id="registry-identity")
    assert result["holder_close"]["status"] == "manual-owed"
    assert "--tokens-file FILE or --unknown-reason TEXT" in result["holder_close"]["instruction"]
    assert set((Path.home() / ".tradecraft").rglob("*")) == before


@pytest.mark.parametrize("refusal", ["dispatch", "moved-pr", "sync", "reach", "terms"])
def test_release_report_earlier_refusals_never_capture_holder(tmp_path, monkeypatch, capsys, refusal):
    import holder_transcript as ht
    _holder_capture_source(tmp_path, monkeypatch)
    fixture = state(pr=True)
    decision = work.Decision("release-report", False, None, "holder-named-stage")
    kwargs = {}
    if refusal == "dispatch":
        kwargs["dispatch_path"] = tmp_path / "job"
    elif refusal in {"moved-pr", "sync"}:
        class Transport:
            def get(self, endpoint, *, paginate=False):
                value = deepcopy(fixture.pr)
                if refusal == "moved-pr":
                    value["base"]["ref"] = "other"
                return value
        kwargs["transport"] = Transport()
        if refusal == "sync":
            monkeypatch.setattr(work, "_collect_synchronization", lambda *args: fixture.synchronization)
            monkeypatch.setattr(work, "_synchronization_decision", lambda *args: work.Decision("catch-up", False, None, "needs-sync"))
    elif refusal == "reach":
        monkeypatch.setattr(work, "_reach_refusal", lambda *args: work.Decision("holder", False, None, "needs-reach"))
    elif refusal == "terms":
        monkeypatch.setattr(work, "_governing_terms_decision", lambda *args: work.Decision("build", False, None, "needs-terms"))
    if refusal in {"dispatch", "moved-pr"}:
        with pytest.raises(work.WorkError):
            work.execute_stage(fixture, decision, tmp_path, None, **kwargs)
    else:
        assert work.execute_stage(fixture, decision, tmp_path, None, **kwargs) == 0
        assert "holder_close" not in json.loads(capsys.readouterr().out)
    assert not ht.default_state_root().exists()
    assert not work.change_cost.default_holder_usage(fixture.repo, fixture.issue_number).exists()


@pytest.mark.parametrize("stage", ["build", "floor", "use", "review-disposition", "proof", "ready-reviewers", "catch-up"])
def test_other_stages_and_read_only_decision_never_capture_holder(tmp_path, monkeypatch, capsys, stage):
    import holder_transcript as ht
    _holder_capture_source(tmp_path, monkeypatch)
    fixture = state(pr=True)
    def forbidden(*args):
        pytest.fail("stage reached automatic holder capture")
    monkeypatch.setattr(work, "_release_holder_close", forbidden)
    work.decide(fixture, RULES)
    # Stop at an actual preflight refusal, without launching an unrelated stage.
    monkeypatch.setattr(work, "_artifact_source_problem", lambda *args: "test preflight refusal")
    assert work.execute_stage(fixture, work.Decision(stage, False, None, "holder-named-stage"), tmp_path, None) == 0
    assert not ht.default_state_root().exists()


def test_pull_coordinates_ignore_an_advancing_base_revision():
    fixture = state(pr=True)
    moved = json.loads(json.dumps(fixture.pr))
    moved["base"]["sha"] = "d" * 40

    assert work._pull_coordinates(moved) == work._pull_coordinates(fixture.pr)


def test_failed_gate_waits_and_does_not_route_back_to_floor():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False, reviewer_ran=True)
    fixture.pr_comments.append({
        "id": 71, "body": f"<!-- tradecraft:proof:v1 head={SHA} -->",
        "user": {"login": PRODUCER},
    })
    fixture.proof_current = True
    fixture.checks = [gate_check(conclusion="failure")]

    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == ("waiting", "latest-gate-evaluation-failed")


@pytest.mark.parametrize(("gate_conclusion", "copy_conclusion", "stage", "gate_verdict"), [
    ("success", "failure", "floor", "green"),
    ("failure", "success", "waiting", "red"),
])
def test_same_named_local_copy_stays_ordinary(
        gate_conclusion, copy_conclusion, stage, gate_verdict):
    fixture = proof_ready_fixture_without_gate()
    fixture.checks = [
        gate_check(conclusion=gate_conclusion, name="same / name"),
        gate_check(
            identity=92, run_id=82, workflow_id=12, conclusion=copy_conclusion,
            name="same / name", repository="example/product",
        ),
    ]
    decision = work.decide(fixture, RULES)
    assert decision.stage == stage
    assert work._release_gate_status(fixture)["verdict"] == gate_verdict


@pytest.mark.parametrize(("conclusion", "reason"), [
    (None, "latest-gate-evaluation-pending"),
    ("neutral", "latest-gate-evaluation-failed"),
    ("skipped", "latest-gate-evaluation-failed"),
])
def test_gate_requires_an_explicit_success_before_release(conclusion, reason):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False, reviewer_ran=True)
    fixture.pr_comments.append({
        "id": 71, "body": f"<!-- tradecraft:proof:v1 head={SHA} -->",
        "user": {"login": PRODUCER},
    })
    fixture.proof_current = True
    fixture.checks = [gate_check(conclusion=conclusion)]

    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == ("waiting", reason)
    if conclusion is None:
        assert decision.detail == "an identified current-head gate evaluation is pending."


@pytest.mark.parametrize(("status", "conclusion"), [
    ("completed", "failure"),
    ("in_progress", None),
])
@pytest.mark.parametrize("rules_readable", [True, False])
def test_unresolved_action_gate_candidate_waits_instead_of_routing_floor(
        status, conclusion, rules_readable):
    fixture = proof_ready_fixture_without_gate()
    unresolved = gate_check(status=status, conclusion=conclusion)
    unresolved.pop("workflow_source")
    unresolved["workflow_source_error"] = "GraphQL file is null"
    fixture.checks = [unresolved]
    if not rules_readable:
        fixture.required_gate = {
            "status": "unidentified", "base": {}, "sources": [],
            "reason": "rules returned 403",
        }

    decision = work.decide(fixture, RULES)

    assert (decision.stage, decision.reason) == ("waiting", "required-gate-unidentified")
    assert work._floor_checks(fixture) == []


def test_unreadable_rules_keep_resolved_red_action_run_out_of_the_floor():
    fixture = proof_ready_fixture_without_gate()
    fixture.required_gate = {
        "status": "unidentified", "base": {}, "sources": [],
        "reason": "rules returned 403",
    }
    fixture.checks = [gate_check(
        conclusion="failure", repository="example/product",
        path="/".join((".github", "workflows", "ordinary.yml")),
    )]

    decision = work.decide(fixture, RULES)

    assert (decision.stage, decision.reason) == ("waiting", "required-gate-unidentified")
    assert decision.dispatch is False
    assert work._floor_checks(fixture) == []


def proof_ready_fixture_without_gate():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False, reviewer_ran=True)
    fixture.pr_comments.append({
        "id": 71, "body": f"<!-- tradecraft:proof:v1 head={SHA} -->",
        "user": {"login": PRODUCER},
    })
    fixture.proof_current = True
    return fixture


def test_conflicting_mergeability_explains_why_no_gate_run_exists():
    fixture = proof_ready_fixture_without_gate()
    fixture.pr["mergeable"] = None
    fixture.pr["mergeable_state"] = "CONFLICTING"

    decision = work.decide(fixture, RULES)
    assert decision.stage == "catch-up"
    assert decision.reason == "pull-request-conflicting"
    assert "catch-up" in decision.detail
    assert "unknown" not in decision.detail.lower()


def test_unknown_mergeability_is_not_reported_as_a_conflict():
    fixture = proof_ready_fixture_without_gate()
    fixture.pr["mergeable"] = None
    fixture.pr["mergeable_state"] = "UNKNOWN"

    decision = work.decide(fixture, RULES)
    assert decision.reason == "base-synchronization-unavailable"
    assert "unknown" in decision.detail.lower()
    assert "confirmed merge conflict" not in decision.detail.lower()


def test_bought_panel_routes_the_next_stage_named_by_the_lane():
    elevated = AFFIRMED.replace("ordinary", "elevated").replace("connected", "routine-panel")
    fixture = state(elevated, ARTIFACT, _settled("would", "would", brief=elevated), HOLDER, FLOOR, USE,
                    pr=True, draft=False, reviewer_ran=True,
                    paths=["/".join(("skills", "work", "SKILL.md"))])
    first = work.decide(fixture, RULES)
    assert (first.stage, first.detail) == ("panel", "cold-pass")
    fixture.issue_comments.append({
        "body": "<!-- tradecraft:panel-stage:v1 stage=cold-pass status=complete -->",
        "user": {"login": PRODUCER},
    })
    assert work.decide(fixture, RULES).detail == "revision-diff"


@pytest.mark.parametrize("marker_name", ["cold-verdict", "use"])
def test_degraded_cross_vendor_evidence_needs_a_stage_local_reason(marker_name):
    if marker_name == "cold-verdict":
        degraded = "<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=degraded -->"
        fixture = state(AFFIRMED, ARTIFACT, degraded)
        assert work.decide(fixture, RULES).stage == "cold-seat"
        fixture.issue_comments[-1]["body"] = degraded.replace(
            " -->", " same_vendor_reason=primary-unavailable -->"
        )
        assert work.decide(fixture, RULES).stage == "artifact-settlement"
    else:
        degraded = f"<!-- tradecraft:use:v1 head={SHA} status=pass changed=false staffing_status=degraded -->"
        fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, degraded, pr=True, draft=False, reviewer_ran=True)
        assert work.decide(fixture, RULES).stage == "use"
        fixture.issue_comments[-1]["body"] = degraded.replace(
            " -->", " same_vendor_reason=primary-unavailable -->"
        )
        assert work.decide(fixture, RULES).stage == "proof"


def test_multiple_candidate_pull_requests_refuse_instead_of_choosing():
    fixture = state(AFFIRMED)
    fixture.ambiguous_prs = [7, 8]
    decision = work.decide(fixture, RULES)
    assert {key: decision.as_dict()[key] for key in (
        "stage", "dispatch", "continuity", "reason", "detail"
    )} == {
        "stage": "ambiguous-pr", "dispatch": False, "continuity": None,
        "reason": "multiple-candidate-pull-requests", "detail": "7,8",
    }


def test_closed_completed_issue_is_terminal_before_three_candidate_pull_requests():
    fixture = state(issue_state="closed")
    fixture.issue["state_reason"] = "completed"
    fixture.ambiguous_prs = [666, 667, 668]
    decision = work.decide(fixture, RULES)
    assert {key: decision.as_dict()[key] for key in (
        "stage", "dispatch", "continuity", "reason", "detail"
    )} == {
        "stage": "terminal", "dispatch": False, "continuity": None,
        "reason": "issue-or-pull-request-terminal", "detail": None,
    }


@pytest.mark.parametrize(("risk", "lane"), work.LANES)
def test_each_lawful_review_risk_lane_pair_is_affirmed(risk, lane):
    assert work.review_lane(f"Review risk: {risk}\nReview lane: {lane}\n") == (risk, lane)


def test_missing_affirmation_routes_to_the_form_and_presence_check():
    decision = work.decide(state(), RULES)
    assert {key: decision.as_dict()[key] for key in (
        "stage", "dispatch", "continuity", "reason", "detail"
    )} == {
        "stage": "convergence",
        "dispatch": False,
        "continuity": None,
        "reason": "affirmed-brief-marker-absent",
        "detail": work.BRIEF_GUIDANCE,
    }
    for required in (
        "<plugin-root>/skills/engagement/references/design-sitting.md",
        "with the owner in turns",
        "one decision per turn",
        "starting from the problem's cause where the work is a problem rather "
        "than a want.",
        "only when the next turn would add execution detail",
        "<plugin-root>/skills/engagement/references/the-brief.md",
        "Shape",
        "Readers",
        "decision block",
        "Not this",
        "Review risk / Review lane pair",
        "python <plugin-root>/lib/brief.py --check FILE",
        "presence only",
        "content pass",
    ):
        assert required in decision.detail
    assert decision.detail.index(
        "<plugin-root>/skills/engagement/references/design-sitting.md"
    ) < decision.detail.index(
        "<plugin-root>/skills/engagement/references/the-brief.md"
    )
    assert work.decide(state(AFFIRMED), RULES).detail is None


@pytest.mark.parametrize("text", [
    "Review lane: connected\n",
    "Review risk: ordinary\n",
    "Review risk: ordinary\nReview lane: substantial-panel\n",
    "Review risk: elevated\nReview lane: mechanical\n",
    "Review risk: critical\nReview lane: mechanical\n",
    "Review risk: ordinary\nReview risk: elevated\nReview lane: connected\n",
])
def test_missing_or_crossed_review_rows_cannot_become_affirmed_state(text):
    fixture = state("<!-- tradecraft:affirmed-brief:v1 -->\n" + text)
    assert work.decide(fixture, RULES).stage == "affirmation-invalid"


@pytest.mark.parametrize("extra_row", [
    "Review risk: severe\n",
    "Review lane: bespoke\n",
])
def test_recording_marker_behavior_still_ignores_unrecognised_review_rows(extra_row):
    text = "Review risk: ordinary\nReview lane: connected\n" + extra_row
    assert work.review_lane(text) == ("ordinary", "connected")
    fixture = state("<!-- tradecraft:affirmed-brief:v1 -->\n" + text)
    assert work.decide(fixture, RULES).stage == "artifact"


def test_authorized_marker_advances_the_entrance():
    assert work.decide(state(AFFIRMED), RULES).stage == "artifact"


def test_latest_lawful_model_override_is_one_whole_choice():
    first = (
        "<!-- tradecraft:model-override:v1 "
        "implementer=codex:gpt-fixture:high "
        "ordinary_seat=claude:claude-fixture:high "
        "cold_seat=claude:claude-fixture:max "
        "terminal_seat=claude:claude-fixture:max "
        "use_consumer=claude:claude-fixture:max -->"
    )
    fixture = state(AFFIRMED, first)
    work.validate_marker_claims(fixture)
    assert work._launch_settings(fixture, "implementer", "codex") == work.LaunchSettings(
        "gpt-fixture", "high", "issue-comment:unknown", "issue-comment:unknown",
    )
    assert work._launch_settings(fixture, "cold-seat", "claude", "cold").effort == "max"
    assert work._launch_settings(fixture, "use-consumer", "claude", "cold").model == (
        "claude-fixture"
    )
    fixture.issue_comments.append({
        "body": "<!-- tradecraft:model-override:v1 cold_seat=claude:new-cold:high -->",
        "user": {"login": PRODUCER},
    })
    work.validate_marker_claims(fixture)
    implementer = work._launch_settings(fixture, "implementer", "codex")
    assert (implementer.model, implementer.effort, implementer.model_source) == (
        work.dispatch_implementer.DEFAULT_MODEL,
        work.dispatch_implementer.DEFAULT_EFFORT,
        "dispatch_implementer default",
    )
    assert work._launch_settings(fixture, "cold-seat", "claude", "cold").model == "new-cold"
    fixture.issue_comments.append({
        "body": "<!-- tradecraft:model-override:v1 -->",
        "user": {"login": PRODUCER},
    })
    work.validate_marker_claims(fixture)
    restored = work._launch_settings(fixture, "cold-seat", "claude", "cold")
    assert (restored.model, restored.effort, restored.model_source, restored.effort_source) == (
        work.dispatch_seat.DEFAULT_MODELS["claude"],
        work.dispatch_seat.CLAUDE_EFFORTS["cold"],
        "dispatch_seat default", "classification mapping",
    )


def test_launch_settings_read_program_b_defaults_with_accurate_sources():
    fixture = state(AFFIRMED)
    work.validate_marker_claims(fixture)

    implementer = work._launch_settings(fixture, "implementer", "codex")
    codex_seat = work._launch_settings(fixture, "ordinary-seat", "codex", "ordinary")
    ordinary = work._launch_settings(fixture, "ordinary-seat", "claude", "ordinary")
    cold = work._launch_settings(fixture, "cold-seat", "claude", "cold")
    terminal = work._launch_settings(fixture, "terminal-seat", "claude", "terminal")
    consumer = work._launch_settings(fixture, "use-consumer", "claude", "cold")

    assert implementer == work.LaunchSettings(
        "gpt-6.2-sol", "xhigh", "dispatch_implementer default",
        "dispatch_implementer default",
    )
    assert codex_seat == work.LaunchSettings(
        "gpt-6.2-sol", "xhigh", "dispatch_seat default", "dispatch_seat default",
    )
    assert ordinary == work.LaunchSettings(
        "claude-opus-5-5", "high", "dispatch_seat default", "classification mapping",
    )
    assert cold == work.LaunchSettings(
        "claude-opus-5-5", "xhigh", "dispatch_seat default", "classification mapping",
    )
    assert terminal == cold
    assert consumer == work.LaunchSettings(
        "claude-opus-5-5", "max", "dispatch_seat default",
        "work entrance use-consumer default",
    )


def test_implementer_vendor_file_and_role_overrides_are_independent(tmp_path):
    setting = tmp_path / "implementer-vendor"
    fixture = state(AFFIRMED)
    work.validate_marker_claims(fixture)
    assert work._implementer_vendor(fixture, "artifact_author", setting_path=setting)[0] == "codex"
    assert work._launch_settings(fixture, "artifact_author", "codex").model == "gpt-6.2-sol"
    setting.write_bytes(b"claude\n")
    assert work._implementer_vendor(fixture, "artifact_author", setting_path=setting)[0] == "claude"
    assert work._launch_settings(fixture, "artifact_author", "claude") == work.LaunchSettings(
        "claude-opus-5-5", "high", "dispatch_implementer default", "dispatch_implementer default",
    )
    fixture = state(AFFIRMED, (
        "<!-- tradecraft:model-override:v1 artifact_author=codex:author:xhigh "
        "implementer=claude:builder:high -->"
    ))
    work.validate_marker_claims(fixture)
    assert work._implementer_vendor(fixture, "artifact_author", setting_path=setting)[0] == "codex"
    assert work._implementer_vendor(fixture, "implementer", setting_path=setting)[0] == "claude"
    assert work._launch_settings(fixture, "artifact_author", "codex").model == "author"
    assert work._launch_settings(fixture, "implementer", "claude").model == "builder"


@pytest.mark.parametrize("content", [b"", b"CLAUDE", b"claude # note", b"\xff", b"codex claude"])
def test_invalid_machine_vendor_refuses_even_with_role_override(tmp_path, content):
    setting = tmp_path / "implementer-vendor"
    setting.write_bytes(content)
    fixture = state(AFFIRMED, "<!-- tradecraft:model-override:v1 implementer=codex:model:high -->")
    work.validate_marker_claims(fixture)
    with pytest.raises(work.WorkError, match="implementer vendor setting"):
        work._implementer_vendor(fixture, "implementer", setting_path=setting)


@pytest.mark.parametrize("claim", [
    "<!-- tradecraft:model-override:v1 mystery=codex:model:high -->",
    "<!-- tradecraft:model-override:v1 implementer=codex:model -->",
    "<!-- tradecraft:model-override:v1 implementer=codex:model:high implementer=codex:other:max -->",
])
def test_invalid_model_override_claims_are_reported_and_do_not_change_defaults(claim):
    fixture = state(AFFIRMED, claim)
    decision = work.decide(fixture, RULES)
    assert decision.invalid_markers
    selected = work._launch_settings(fixture, "implementer", "codex")
    assert (selected.model, selected.effort) == (
        work.dispatch_implementer.DEFAULT_MODEL, work.dispatch_implementer.DEFAULT_EFFORT,
    )


def test_wrong_vendor_override_and_narrative_prose_leave_defaults_in_place():
    fixture = state(
        AFFIRMED,
        "The owner discussed implementer=codex:narrative:max in prose.",
        "<!-- tradecraft:model-override:v1 implementer=claude:opus:max -->",
    )
    work.validate_marker_claims(fixture)
    selected = work._launch_settings(fixture, "implementer", "codex")
    assert selected.model == work.dispatch_implementer.DEFAULT_MODEL
    assert selected.model_source == "dispatch_implementer default"


def test_wrong_surface_and_unauthorized_model_overrides_are_reported_invalid():
    marker = "<!-- tradecraft:model-override:v1 implementer=codex:gpt-owner:max -->"
    fixture = state(AFFIRMED)
    fixture.issue["body"] = marker
    fixture.issue_comments.append({
        "body": marker, "user": {"login": "untrusted-commenter"},
    })
    decision = work.decide(fixture, RULES)
    reasons = {claim["reason"] for claim in decision.invalid_markers}
    assert "marker is not permitted on issue" in reasons
    assert "marker producer is not authorized: untrusted-commenter" in reasons


def test_unauthorized_comment_marker_is_ignored_and_names_its_author():
    fixture = state()
    fixture.issue_comments = [{
        "body": AFFIRMED,
        "user": {"login": "untrusted-commenter"},
    }]
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == (
        "convergence",
        "affirmed-brief-marker-absent;ignored-marker-from=untrusted-commenter",
    )


def test_issue_body_marker_is_checked_against_the_issue_author():
    fixture = state()
    fixture.issue["body"] = AFFIRMED
    fixture.issue["user"] = {"login": "untrusted-author"}
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == (
        "convergence", "affirmed-brief-marker-absent;ignored-marker-from=untrusted-author",
    )
    fixture.issue["user"] = {"login": PRODUCER}
    decision = work.decide(fixture, RULES)
    assert decision.stage == "convergence"
    assert decision.invalid_markers[0]["reason"] == "marker is not permitted on issue"


def configured_work(tmp_path, repositories, *, reviewers=(REVIEWER,), producers=(PRODUCER,)):
    directory = tmp_path / ".tradecraft"
    directory.mkdir(exist_ok=True)
    (directory / "work.json").write_text(json.dumps({
        "schema_version": 1,
        "product_repositories": repositories,
        "connected_reviewers": list(reviewers),
        "marker_producers": list(producers),
    }), encoding="utf-8")
    return work.load_work_config(tmp_path)


@pytest.mark.parametrize("body", [
    "https://github.com/acme/product-app/issues/91",
    "<!-- tradecraft:product-incident:v1 repo=ACME/PRODUCT-APP issue=91 -->",
])
def test_unlabelled_issue_accepts_a_configured_product_incident_case_insensitively(
        tmp_path, body):
    fixture = state(body)
    fixture.config = configured_work(tmp_path, ["Acme/Product-App"])
    assert work.decide(fixture, RULES).stage == "convergence"


def test_unlisted_commenter_product_incident_is_ignored_and_named(tmp_path):
    fixture = state()
    fixture.issue_comments.append({
        "body": "https://github.com/acme/product-app/issues/91",
        "user": {"login": "unlisted-commenter"},
    })
    fixture.config = configured_work(tmp_path, ["acme/product-app"])
    decision = work.decide(fixture, RULES)
    assert decision.stage == "product-incident-required"
    assert "ignored-product-incident-from=unlisted-commenter" in decision.reason


def test_configured_product_list_refuses_an_unlabelled_issue_without_an_incident(tmp_path):
    fixture = state()
    fixture.config = configured_work(tmp_path, ["acme/product-app"])
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.dispatch) == ("product-incident-required", False)


def test_affirmed_brief_waives_the_configured_product_incident_check(tmp_path):
    fixture = state(AFFIRMED)
    fixture.config = configured_work(tmp_path, ["acme/product-app"])
    assert work.decide(fixture, RULES).stage == "artifact"


def test_pull_request_admission_evidence_does_not_waive_the_issue_check(tmp_path):
    fixture = state(pr=True)
    fixture.pr_comments = [{
        "body": AFFIRMED + "\nhttps://github.com/acme/product-app/issues/91",
        "user": {"login": PRODUCER},
    }]
    fixture.config = configured_work(tmp_path, ["acme/product-app"])
    assert work.decide(fixture, RULES).stage == "product-incident-required"


def test_configured_product_repository_refuses_an_incident_from_elsewhere(tmp_path):
    fixture = state()
    fixture.issue_comments.append({
        "body": "https://github.com/acme/elsewhere/issues/91\n"
                "<!-- tradecraft:product-incident:v1 repo=acme/elsewhere issue=91 -->",
        "user": {"login": PRODUCER},
    })
    fixture.config = configured_work(tmp_path, ["acme/product-app"])
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.dispatch) == ("product-incident-required", False)


@pytest.mark.parametrize("repositories", [None, []])
@pytest.mark.parametrize(("texts", "expected"), [
    (("<!-- tradecraft:practice-facing:v1 -->",), "convergence"),
    ((AFFIRMED,), "artifact"),
    (("https://github.com/acme/product-app/issues/91",), "convergence"),
])
def test_missing_or_empty_product_repository_list_disables_the_check(
        tmp_path, repositories, texts, expected):
    fixture = state(*texts)
    fixture.issue["labels"] = [{"name": "practice-facing"}]
    fixture.config = (work.load_work_config(tmp_path) if repositories is None
                      else configured_work(tmp_path, repositories))
    decision = work.decide(fixture, RULES)
    if repositories == []:
        assert decision.stage == expected
    assert decision.stage != "product-incident-required"


def test_work_configuration_normalizes_all_three_repository_owned_lists(tmp_path):
    config = configured_work(
        tmp_path, ["Acme/Product-App"],
        reviewers=("Review-Service[bot]",), producers=("Release-Holder",),
    )
    assert config == work.WorkConfig(
        product_repositories=frozenset({"acme/product-app"}),
        connected_reviewers=frozenset({"review-service[bot]"}),
        marker_producers=frozenset({"release-holder"}),
    )


def test_work_configuration_accepts_an_optional_reviewer_label(tmp_path):
    directory = tmp_path / ".tradecraft"
    directory.mkdir()
    (directory / "work.json").write_text(json.dumps({
        "schema_version": 1, "product_repositories": [],
        "connected_reviewers": [], "marker_producers": [],
        "reviewer_label": "reviewers",
    }), encoding="utf-8")
    assert work.load_work_config(tmp_path).reviewer_label == "reviewers"


@pytest.mark.parametrize("label", ["", "   ", "bad\nlabel", 7])
def test_work_configuration_rejects_an_invalid_reviewer_label(tmp_path, label):
    directory = tmp_path / ".tradecraft"
    directory.mkdir()
    (directory / "work.json").write_text(json.dumps({
        "schema_version": 1, "product_repositories": [],
        "connected_reviewers": [], "marker_producers": [],
        "reviewer_label": label,
    }), encoding="utf-8")
    with pytest.raises(work.WorkError, match="reviewer_label"):
        work.load_work_config(tmp_path)


def test_every_configured_reviewer_needs_its_own_receipt():
    config = work.WorkConfig(
        connected_reviewers=frozenset({REVIEWER, "second-reviewer[bot]"}),
        marker_producers=frozenset({PRODUCER}),
    )
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False, reviewer_ran=True, config=config)
    receipts = work._reviewer_receipts(fixture)
    assert {item["login"]: item["result"] for item in receipts} == {
        REVIEWER: "present", "second-reviewer[bot]": "missing",
    }
    assert work.decide(fixture, RULES).reason == "required-connected-reviewer-has-not-run"


def test_notice_of_not_reviewing_does_not_receive_credit():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False)
    fixture.pr_comments = [{
        "id": 72, "body": "Review limit reached", "user": {"login": REVIEWER},
    }]
    assert work._reviewer_receipts(fixture)[0]["result"] == "notice-only"
    assert work.decide(fixture, RULES).stage == "waiting"


@pytest.mark.parametrize("body", [
    "Review summary: rate limited behavior is covered by tests.",
    "| Check | Status |\n| tests | running normally |",
])
def test_review_summary_text_is_not_mistaken_for_a_notice(body):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False)
    fixture.pr_comments = [{
        "id": 72, "body": body, "user": {"login": REVIEWER},
    }]
    assert work._reviewer_receipts(fixture)[0]["result"] == "present"


def test_notice_only_review_body_does_not_receive_credit():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False)
    fixture.reviews = [{
        "id": 73, "body": "Review skipped", "user": {"login": REVIEWER},
    }]
    assert work._reviewer_receipts(fixture)[0]["result"] == "notice-only"


def test_substantive_review_after_notice_only_review_receives_credit():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False)
    fixture.reviews = [
        {"id": 73, "body": "Review skipped", "user": {"login": REVIEWER}},
        {"id": 74, "body": "Review completed", "user": {"login": REVIEWER}},
    ]
    receipt = work._reviewer_receipts(fixture)[0]
    assert receipt["result"] == "present"
    assert receipt["source"]["id"] == 74
    assert receipt["notices"] == ["review skipped"]


def test_proof_decision_is_holder_owned():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False, reviewer_ran=True)
    decision = work._reported_decision(fixture, work.decide(fixture, RULES))
    assert (decision.stage, decision.status) == ("proof", "holder-owned")


def test_path_rules_buy_runtime_use_and_decline_docs_and_tests():
    assert work.use_required(["lib/runtime.py"], RULES) is True
    assert work.use_required(["lib/tests/test_runtime.py", "README.md"], RULES) is False


def test_effective_policy_uses_the_lane_not_path_smallness_to_exempt_use():
    connected = work.effective_policy(state(AFFIRMED, paths=["lib/runtime.py"]), RULES)
    mechanical = work.effective_policy(state(MECHANICAL, paths=["lib/runtime.py"]), RULES)
    docs_only = work.effective_policy(state(AFFIRMED, paths=["README.md"]), RULES)

    assert (connected.mechanical, connected.path_requires_use, connected.use_required) == (
        False, True, True,
    )
    assert (mechanical.mechanical, mechanical.path_requires_use, mechanical.use_required) == (
        True, True, False,
    )
    assert (docs_only.mechanical, docs_only.path_requires_use, docs_only.use_required) == (
        False, False, False,
    )


def test_mechanical_policy_skips_ancestor_use_collection_even_for_use_paths():
    ancestor = "b" * 40
    marker = (
        f"<!-- tradecraft:use:v1 head={ancestor} status=pass changed=false "
        "staffing_status=qualified -->"
    )
    fixture = state(MECHANICAL, marker, pr=True, paths=["lib/runtime.py"])

    class NoTransport:
        def get(self, *_args, **_kwargs):
            pytest.fail("mechanical classification must not query use ancestry")

    work.prepare_use_evidence(fixture, NoTransport(), RULES)

    assert fixture.applicable_use is None
    assert fixture.use_application is None


def test_false_use_branch_requires_marker_and_explicit_line_after_reviewers():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR,
                    f"<!-- tradecraft:no-use:v1 head={SHA} -->", pr=True,
                    paths=["README.md"])
    assert work.decide(fixture, RULES).stage == "ready-reviewers"
    fixture.pr["draft"] = False
    fixture.pr_comments.append({"body": "review complete", "user": {"login": REVIEWER}})
    assert work.decide(fixture, RULES).stage == "proof"
    fixture.issue_comments[-1]["body"] += "\nUse: not required for changed paths"
    assert work.decide(fixture, RULES).reason == "current-head-proof-absent-or-outdated"


class AncestryTransport:
    def __init__(self, ancestor, head, commits):
        self.ancestor = ancestor
        self.head = head
        self.commits = commits

    def get(self, endpoint, *, paginate=False):
        if "/compare/" in endpoint:
            return {
                "status": "ahead", "ahead_by": len(self.commits),
                "merge_base_commit": {"sha": self.ancestor},
                "commits": [{"sha": revision} for revision in self.commits],
            }
        revision = endpoint.split("/commits/", 1)[1].split("?", 1)[0]
        return {"files": self.commits[revision], "parents": [{"sha": self.ancestor}]}


def test_clean_ancestor_use_applies_but_each_intervening_commit_is_classified():
    ancestor = "b" * 40
    marker = (
        f"<!-- tradecraft:use:v1 head={ancestor} status=pass changed=false "
        "staffing_status=qualified -->"
    )
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, marker, pr=True)
    commits = {
        "c" * 40: [{"filename": "README.md"}],
        "d" * 40: [{"filename": "lib/tests/test_runtime.py"}],
    }
    work.prepare_use_evidence(
        fixture, AncestryTransport(ancestor, SHA, commits), RULES
    )

    assert fixture.applicable_use is not None
    assert fixture.use_application["applicability"] == "ancestor"
    assert [item["sha"] for item in fixture.use_application["intervening_commits"]] == [
        "c" * 40, "d" * 40,
    ]


@pytest.mark.parametrize("ancestor_reposted", [False, True])
def test_hand_bought_current_head_use_supersedes_carried_use_in_routing_and_proof(ancestor_reposted):
    ancestor = "b" * 40
    original = (
        f"<!-- tradecraft:use:v1 head={ancestor} status=pass changed=false "
        "staffing_status=qualified -->\nOriginal use before the disjoint base work."
    )
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, original,
                    pr=True, draft=False, reviewer_ran=True)
    fixture.policy_sources = {
        "work_configuration": {
            "repository": fixture.repo, "path": ".tradecraft/work.json",
            "revision": SHA, "sha256": "1" * 64,
        },
        "use_rules": {
            "repository": fixture.repo, "path": POLICY_PATH,
            "revision": SHA, "sha256": "2" * 64,
        },
    }
    fixture.issue_comments[-1].update({"id": 101, "created_at": "2026-10-02T12:00:00Z"})
    transport = AncestryTransport(ancestor, SHA, {BASE_SHA: [{"filename": "lib/disjoint.py"}]})
    work.prepare_use_evidence(fixture, transport, RULES)
    assert fixture.use_application["carried"] is True
    assert fixture.use_application["evidence_head"] == ancestor
    assert work.compose_proof(fixture, RULES)["use"]["applicability"] == "ancestor"

    current = USE + "\nHand-bought use: the base changed a dependency outside the overlapping files."
    fixture.issue_comments.append({
        "id": 102, "created_at": "2026-10-02T13:00:00Z",
        "body": current, "user": {"login": PRODUCER},
    })
    if ancestor_reposted:
        fixture.issue_comments[-2]["created_at"] = "2026-10-02T14:00:00Z"
    work.prepare_use_evidence(fixture, transport, RULES)
    decision = work.decide(fixture, RULES)
    assert decision.stage == "proof"
    assert decision.use_application["applicability"] == "current-head"
    assert decision.use_application["evidence_head"] == SHA
    composed = work.compose_proof(fixture, RULES)
    assert composed["use"]["applicability"] == "current-head"
    assert composed["use"]["evidence_head"] == SHA
    assert composed["use"]["source"]["id"] == 102
    assert composed["use"]["intervening_commits"] == []


def test_intervening_bought_path_invalidates_ancestor_even_when_a_rename_hides_it():
    ancestor = "b" * 40
    marker = (
        f"<!-- tradecraft:use:v1 head={ancestor} status=pass changed=false "
        "staffing_status=qualified -->"
    )
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, marker, pr=True)
    commits = {
        "c" * 40: [{"filename": "README.md", "previous_filename": "lib/runtime.py"}],
    }
    work.prepare_use_evidence(
        fixture, AncestryTransport(ancestor, SHA, commits), RULES
    )

    assert fixture.applicable_use is None
    assert fixture.collection_diagnostics[-1]["code"] == "use-evidence-stale"
    fixture.pr["draft"] = False
    fixture.pr_comments.append({"body": "review complete", "user": {"login": REVIEWER}})
    assert work.decide(fixture, RULES).stage == "use"


class FakeTransport:
    def __init__(self, values):
        self.values = {
            "repos/example/product/git/ref/heads/main": {"object": {"sha": BASE_SHA}},
            f"repos/example/product/contents/{POLICY_PATH}?ref={BASE_SHA}": {
                "type": "file", "encoding": "base64", "content": "eyJzY2hlbWFfdmVyc2lvbiI6IDEsICJydWxlcyI6IFtdfQ=="},
            f"repos/example/product/compare/{BASE_SHA}...{SHA}": {"behind_by": 0},
            "repos/example/product/branches/main/protection": {},
            "repos/example/product/rules/branches/main?per_page=100": [],
            **values,
        }
        self.calls = []

    def get(self, endpoint, *, paginate=False):
        self.calls.append(("GET", endpoint, paginate))
        value = self.values[endpoint]
        if isinstance(value, Exception):
            raise value
        return value

    def closing_pull_requests(self, query, variables):
        assert query == work.CLOSING_PULL_REQUESTS_QUERY
        return self.values.get("closing-references", closing_page([]))


def closing_page(numbers, repo="acme/widget"):
    """One page of the closing-reference graph naming these pull requests."""
    return {"data": {"repository": {"issue": {"closedByPullRequestsReferences": {
        "pageInfo": {"hasNextPage": False, "endCursor": None},
        "nodes": [{"number": number, "repository": {"nameWithOwner": repo}} for number in numbers],
    }}}}}


def listing(base, issue, pulls):
    """The reads that find an issue's pull requests: its timeline's cross-references and each pull."""
    repo = base.removeprefix("repos/")
    reads = {f"{base}/issues/{issue}/timeline?per_page=100": [
        {"event": "cross-referenced", "source": {"type": "issue", "issue": {
            "number": pull["number"], "pull_request": {}, "repository": {"full_name": repo}}}}
        for pull in pulls]}
    reads.update({f"{base}/pulls/{pull['number']}": pull for pull in pulls})
    return reads


@pytest.mark.parametrize("risk,lane", work.LANES)
@pytest.mark.parametrize("paths", [["lib/runtime.py"], ["README.md"]])
@pytest.mark.parametrize("configured", [False, True])
def test_use_and_the_reviewers_read_the_first_build_before_a_panel_and_proof_on_every_lane(
        risk, lane, paths, configured):
    config = CONFIG if configured else work.WorkConfig(marker_producers=frozenset({PRODUCER}))
    brief = AFFIRMED.replace("connected", lane).replace("ordinary", risk)
    fixture = state(brief, ARTIFACT, _settled("would", "would", brief=brief), HOLDER, FLOOR,
                    pr=True, paths=paths, config=config)
    assert work.decide(fixture, RULES).stage == "ready-reviewers"
    assert work._ready_evidence_error(fixture, RULES) is None
    fixture.pr["draft"] = False
    # Use reads the head marked ready while the reviewers read it, so its first report is asked for first.
    if lane != "mechanical" and paths[0].startswith("lib/"):
        assert (work.decide(fixture, RULES).stage, work.decide(fixture, RULES).reason) == (
            "use", "pull-request-use-absent")
        fixture.issue_comments.append({"body": USE, "user": {"login": PRODUCER}})
    if configured:
        assert work.decide(fixture, RULES).stage == "waiting"
        fixture.pr_comments.append({"body": "review complete", "user": {"login": REVIEWER}})
    assert work.decide(fixture, RULES).stage == ("panel" if lane.endswith("panel") else "proof")


@pytest.mark.parametrize("evidence", [[], [FLOOR], [FLOOR, USE],
                                     [FLOOR, USE, f"<!-- tradecraft:proof:v1 head={SHA} -->"]])
@pytest.mark.parametrize("behind,strict,conflict,expected", [
    (True, True, False, "catch-up"), (True, False, False, None),
    (False, False, True, "catch-up"), (True, False, True, "catch-up")])
def test_synchronization_precedes_every_post_build_obligation(evidence, behind, strict, conflict, expected):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, *evidence, pr=True, draft=False, reviewer_ran=True)
    fixture.proof_current = True
    fixture.checks = [gate_check()]
    normal = work.decide(fixture, RULES).stage
    fixture.synchronization.update(behind=behind, strict=strict, conflict=conflict)
    assert work.decide(fixture, RULES).stage == (expected or normal)


@pytest.mark.parametrize("source", ["ruleset", "protection", "neither", "unavailable"])
def test_synchronization_reads_effective_strictness_sources(source):
    fixture = state(pr=True)
    values = {"repos/example/product/compare/" + BASE_SHA + "..." + SHA: {"behind_by": 1}}
    if source == "ruleset":
        values["repos/example/product/rules/branches/main?per_page=100"] = [
            {"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": True}}]
    if source == "protection":
        values["repos/example/product/branches/main/protection"] = {"required_status_checks": {"strict": True}}
    if source == "unavailable":
        values["repos/example/product/branches/main/protection"] = work.WorkError("403 cannot read protection")
    transport = FakeTransport(values)
    facts = work._collect_synchronization(transport, fixture.pr)
    assert facts["behind"] is True
    assert facts["strict"] is (None if source == "unavailable" else source in {"ruleset", "protection"})
    assert all(method == "GET" for method, _, _ in transport.calls)
    if source == "ruleset":
        # The thread-resolution rule (#884) now reads classic protection once; a strict
        # ruleset still proves strictness without it, even where protection is unreadable.
        assert sum(endpoint.endswith("/protection") for _, endpoint, _ in transport.calls) == 1
        values["repos/example/product/branches/main/protection"] = work.WorkError("403 cannot read protection")
        unreadable = work._collect_synchronization(FakeTransport(values), fixture.pr)
        assert unreadable["strict"] is True and unreadable["uncertainties"] == []


@pytest.mark.parametrize("error", ["403 Resource not accessible", "404 Not Found"])
@pytest.mark.parametrize("behind", [False, True])
def test_unreadable_strictness_blocks_only_a_behind_head(error, behind):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, pr=True)
    transport = FakeTransport({
        f"repos/example/product/compare/{BASE_SHA}...{SHA}": {"behind_by": int(behind)},
        "repos/example/product/branches/main/protection": work.WorkError(error),
    })
    fixture.synchronization = work._collect_synchronization(transport, fixture.pr)
    assert fixture.synchronization["strict"] is None
    assert error in fixture.synchronization["uncertainties"][0]
    decision = work.decide(fixture, RULES)
    assert decision.stage == ("waiting" if behind else "ready-reviewers")
    if behind:
        assert error in decision.detail


@pytest.mark.parametrize("problem", ["ruleset strictness unavailable: 403", "base confirmation unavailable: 403",
                                      "mergeability unknown"])
def test_current_head_ignores_only_strictness_uncertainty(problem):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, pr=True)
    fixture.synchronization.update(strict=None, uncertainties=[problem])
    if problem == "mergeability unknown":
        fixture.pr["mergeable"] = None
        fixture.synchronization["mergeability_known"] = False
    assert work.decide(fixture, RULES).stage == ("ready-reviewers" if problem.startswith("ruleset") else "waiting")


@pytest.mark.parametrize("behind", [False, True])
def test_named_ready_stage_ignores_strictness_only_when_current(behind, tmp_path, capsys, monkeypatch):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, pr=True)
    fixture.synchronization.update(behind=behind, strict=None,
                                   uncertainties=["branch-protection strictness unavailable: 403"])
    reached = []
    monkeypatch.setattr(work, "_execute_ready_reviewers", lambda *args: reached.append(True) or 0)
    assert work.execute_stage(fixture, work.Decision("ready-reviewers", False, None, "holder-named-stage"),
                              tmp_path, None, transport=FakeTransport({}), rules=RULES, floor_command="python fixture-check.py") == 0
    assert reached == ([] if behind else [True])
    if behind:
        report = json.loads(capsys.readouterr().out)
        assert report["stage"] == "waiting" and "403" in report["detail"]


@pytest.mark.parametrize("behind", [False, True])
def test_release_ignores_unreadable_strictness_only_when_current(behind, tmp_path, capsys):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE, pr=True, draft=False, reviewer_ran=True)
    fixture.checks = [gate_check()]
    transport = FakeTransport({
        "repos/example/product/pulls/7": deepcopy(fixture.pr),
        f"repos/example/product/compare/{BASE_SHA}...{SHA}": {"behind_by": int(behind)},
        "repos/example/product/branches/main/protection": work.WorkError("404 Not Found"),
    })
    assert work.execute_stage(fixture, work.Decision("release-report", False, None, "all-evidence-complete"),
                              tmp_path, None, transport=transport, floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["stage"] == ("waiting" if behind else "release-report")
    assert report["required_gate"]["verdict"] == "green"
    if behind:
        assert "404" in report["detail"] and report["reason"] != "all-evidence-complete"


@pytest.mark.parametrize("stage", ["floor", "ready-reviewers", "review-disposition", "use", "proof"])
def test_named_stage_reports_catch_up_without_executing_it(stage, tmp_path, capsys, monkeypatch):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, pr=True)
    fixture.synchronization.update(behind=True, strict=True)
    monkeypatch.setattr(work, "_execute_catch_up", lambda *args: pytest.fail("later stage executed"))
    assert work.execute_stage(fixture, work.Decision(stage, True, "resume", "holder-named-stage"), tmp_path, None, floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["stage"] == "catch-up" and report["dispatch"] is False


def test_catch_up_version_refuses_before_registration(tmp_path, monkeypatch, capsys):
    fixture = state(pr=True)
    monkeypatch.setattr(work.records, "producer_version", lambda: "0.172.0")
    monkeypatch.setattr(work, "_execute_catch_up", lambda *args: pytest.fail("unsafe version mutated registration"))
    assert work.execute_stage(fixture, work.Decision("catch-up", False, None, "holder-named-stage"),
                              tmp_path, None, floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "refused" and "required=0.173.0" in report["detail"]


@pytest.mark.parametrize("change,expected", [("advance", "catch-up"), ("conflict", "catch-up"), ("unknown", "waiting")])
def test_explicit_release_rereads_base_even_after_green_gate(change, expected, tmp_path, capsys):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE, pr=True, draft=False, reviewer_ran=True)
    fixture.checks = [gate_check()]
    current = deepcopy(fixture.pr)
    if change == "conflict":
        current["mergeable"] = False
    if change == "unknown":
        current["mergeable"] = None
    values = {"repos/example/product/pulls/7": current}
    if change == "advance":
        values["repos/example/product/git/ref/heads/main"] = {"object": {"sha": "d" * 40}}
        values[f"repos/example/product/compare/{'d' * 40}...{SHA}"] = {"behind_by": 1}
        values["repos/example/product/rules/branches/main?per_page=100"] = [
            {"type": "required_status_checks", "parameters": {"strict_required_status_checks_policy": True}}]
    transport = FakeTransport(values)
    assert work.execute_stage(fixture, work.Decision("release-report", False, None, "holder-named-stage"),
                              tmp_path, None, transport=transport, floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["stage"] == expected and "all-evidence-complete" not in report["reason"]
    assert report["required_gate"]["verdict"] == "green"
    assert all(method == "GET" for method, _, _ in transport.calls)


ACTIONS_CONFIG = work.WorkConfig(
    connected_reviewers=frozenset({work.ACTIONS_REVIEWER}),
    marker_producers=frozenset({PRODUCER}),
)
REVIEW_SHA = "b" * 40  # A receipt need not be on the current PR head.
REVIEW_RUN = 36672170816


def actions_review(**patch):
    return {
        "id": 41, "user": {"login": work.ACTIONS_REVIEWER},
        "body": f"Review completed.\n<!-- connected-review-attempt:{REVIEW_RUN} -->",
        "state": "COMMENTED", "submitted_at": "2026-09-30T12:07:00Z",
        "commit_id": REVIEW_SHA,
        "html_url": "https://github.com/example/product/pull/7#pullrequestreview-41",
        **patch,
    }


def actions_run(**patch):
    return {
        "id": REVIEW_RUN, "repository": {"full_name": "example/product"},
        "path": "/".join((".github", "workflows", "connected-review.yml")),
        "event": "pull_request_target", "head_sha": REVIEW_SHA,
        "status": "completed", "conclusion": "success", **patch,
    }


def actions_job(**patch):
    return {
        "id": 91, "run_id": REVIEW_RUN, "run_attempt": 1, "name": "review",
        "status": "completed", "conclusion": "success", **patch,
    }


def actions_transport(*, reviews=None, run=None, job_pages=None, config=ACTIONS_CONFIG,
                      run_id=REVIEW_RUN):
    template = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                     pr=True, draft=False, config=config)
    base = "repos/example/product"
    values = {
        f"{base}/issues/12": template.issue,
        f"{base}/issues/12/comments": template.issue_comments,
        **listing(base, 12, [{"number": 7}]),
        f"{base}/pulls/7": {**template.pr, "changed_files": 1, "body": "Closes #12"},
        f"{base}/rules/branches/main": [],
        f"{base}/issues/7/comments": [],
        f"{base}/pulls/7/reviews": reviews if reviews is not None else [actions_review()],
        f"{base}/pulls/7/comments": [],
        f"{base}/pulls/7/files": [{"filename": "lib/runtime.py"}],
        f"{base}/commits/{SHA}/check-runs?per_page=100": {"check_runs": []},
        f"{base}/actions/runs/{run_id}": run if run is not None else actions_run(id=run_id),
        f"{base}/actions/runs/{run_id}/jobs?filter=all&per_page=100": (
            job_pages if job_pages is not None else [
                {"total_count": 1, "jobs": [actions_job(run_id=run_id)]}
            ]
        ),
    }
    return FakeTransport(values)


def collect_actions(transport, config=ACTIONS_CONFIG):
    return work.read_state(transport, "example/product", 12, config)


def actions_proof(fixture, tmp_path):
    fixture.record_root = tmp_path / "missing-dispatches"
    fixture.policy_sources = {
        key: {"repository": fixture.repo, "path": path, "revision": SHA, "sha256": "1" * 64}
        for key, path in (("work_configuration", ".tradecraft/work.json"),
                          ("use_rules", POLICY_PATH))
    }
    return work.compose_proof(fixture, RULES)


@pytest.mark.parametrize("reported_count", [1, 2, None])
def test_incomplete_current_paths_make_ancestor_history_unavailable(reported_count, tmp_path):
    ancestor = "b" * 40
    marker = f"<!-- tradecraft:use:v1 head={ancestor} status=pass changed=false staffing_status=qualified -->"
    transport = actions_transport()
    transport.values["repos/example/product/pulls/7"]["changed_files"] = reported_count
    transport.values["repos/example/product/issues/12/comments"] = state(
        AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, marker).issue_comments
    fixture = collect_actions(transport)
    ancestry = AncestryTransport(ancestor, SHA, {BASE_SHA: [{"filename": "lib/disjoint.py"}]})
    work.prepare_use_evidence(fixture, ancestry, RULES)
    if reported_count == 1:
        assert fixture.use_application["applicability"] == "ancestor"
        assert actions_proof(fixture, tmp_path)["use"]["applicability"] == "ancestor"
        return
    assert fixture.applicable_use is None
    assert any(item["code"] == "use-history-unavailable" and "changed paths are unavailable" in item["message"]
               for item in fixture.collection_diagnostics)
    assert work.decide(fixture, RULES).stage == "use"
    assert actions_proof(fixture, tmp_path)["use"]["applicability"] == "missing"
    fixture.issue_comments.append({"body": USE, "user": {"login": PRODUCER}})
    work.prepare_use_evidence(fixture, ancestry, RULES)
    assert fixture.use_application["applicability"] == "current-head"
    assert actions_proof(fixture, tmp_path)["use"]["applicability"] == "current-head"


@pytest.mark.parametrize("patch", [
    {"body": "Review completed; run 36672170816"},
    {"body": "<!-- connected-review-attempt:0 -->"},
    {"body": "<!-- connected-review-attempt:-1 -->"},
    {"body": "<!-- connected-review-attempt:036672170816 -->"},
    {"body": "<!-- connected-review-attempt: 36672170816 -->"},
    {"body": "<!-- connected-review-attempt:36672170816"},
    {"body": "<!-- connected-review-attempt:36672170816 -->\n"
             "<!-- connected-review-attempt:bad -->"},
    {"body": "<!-- connected-review-attempt:36672170816 --> extra text"},
    {"body": " <!-- connected-review-attempt:36672170816 -->"},
    {"body": "> <!-- connected-review-attempt:36672170816 -->"},
    {"body": "<!--connected-review-attempt:36672170816-->"},
    {"state": "PENDING"}, {"state": "DISMISSED"}, {"state": None}, {"state": []},
    {"submitted_at": None}, {"submitted_at": ""},
    {"commit_id": "851159f"}, {"commit_id": None},
])
def test_actions_ineligible_review_waits_without_reading_runs(patch, tmp_path):
    transport = actions_transport(reviews=[actions_review(**patch)])
    fixture = collect_actions(transport)
    assert not work._reviewer_ran(fixture)
    assert work.decide(fixture, RULES).reason == "required-connected-reviewer-has-not-run"
    assert actions_proof(fixture, tmp_path)["reviewers"][0]["result"] == "missing"
    assert not any("/actions/runs/" in endpoint for _, endpoint, _ in transport.calls)
    assert any(item["code"] == "connected-review-receipt-unproven"
               for item in fixture.collection_diagnostics)


@pytest.mark.parametrize("quote", [
    "`connected-review-attempt:`",
    "`<!-- connected-review-attempt:81 -->`",
    "<!-- connected-review-attempt:81 -->",
    "<!-- connected-review-attempt:bad -->",
])
@pytest.mark.parametrize("blank_lines", ["", "\n \t\n"])
def test_actions_generated_review_quotes_are_credited_by_trailing_marker(
        quote, blank_lines, tmp_path):
    payload = connected_review.review_payload([{
        "severity": "P1", "wrong_result": "a genuine review is refused",
        "path": "lib/work.py", "line": 1,
        "input": "a finding quotes marker text", "execution_path": "receipt parsing",
        "evidence": f"The finding quotes {quote}.", "inline": False,
    }], REVIEW_SHA, str(REVIEW_RUN), {})
    transport = actions_transport(reviews=[actions_review(body=payload["body"] + blank_lines)])
    fixture = collect_actions(transport)
    assert set(fixture.connected_review_runs) == {REVIEW_RUN}
    assert work._reviewer_ran(fixture)
    assert work.decide(fixture, RULES).stage == "review-disposition"
    fixture.pr_comments.append({"user": {"login": PRODUCER}, "body":
        f"fixed - repaired; [tradecraft-review-finding:v1:{REVIEW_RUN}:1]"
        "(https://github.com/example/product/pull/7#pullrequestreview-41)"})
    assert work.decide(fixture, RULES).stage == "proof"
    receipt = actions_proof(fixture, tmp_path)["reviewers"][0]
    assert receipt["result"] == "present"
    assert receipt["source"]["id"] == 41
    assert receipt["source"]["revision"] == REVIEW_SHA


@pytest.mark.parametrize("blank_lines", ["", "\n \t\n"])
def test_actions_review_with_only_a_non_trailing_marker_gets_no_credit(blank_lines, tmp_path):
    body = f"<!-- connected-review-attempt:{REVIEW_RUN} -->\nReview completed.{blank_lines}"
    transport = actions_transport(reviews=[actions_review(body=body)])
    fixture = collect_actions(transport)
    assert not work._reviewer_ran(fixture)
    assert work.decide(fixture, RULES).stage == "waiting"
    assert actions_proof(fixture, tmp_path)["reviewers"][0]["result"] == "missing"
    assert not any("/actions/runs/" in endpoint for _, endpoint, _ in transport.calls)


def test_actions_trailing_marker_cannot_fall_back_to_an_earlier_run(tmp_path):
    body = (f"<!-- connected-review-attempt:{REVIEW_RUN} -->\n"
            "<!-- connected-review-attempt:81 -->")
    transport = actions_transport(reviews=[actions_review(body=body)])
    fixture = collect_actions(transport)
    assert set(fixture.connected_review_runs) == {81}
    assert not work._reviewer_ran(fixture)
    assert work.decide(fixture, RULES).stage == "waiting"
    assert actions_proof(fixture, tmp_path)["reviewers"][0]["result"] == "missing"


@pytest.mark.parametrize("patch", [
    {"id": REVIEW_RUN + 1}, {"id": True},
    {"repository": {"full_name": "example/other"}}, {"repository": None},
    {"path": "/".join((".github", "workflows", "mutation.yml"))},
    {"path": "/".join((".github", "workflows", "renamed.yml")) + "@refs/heads/main"},
    {"path": None}, {"event": "push"}, {"event": "workflow_dispatch"}, {"event": []},
    {"head_sha": SHA}, {"head_sha": None},
])
@pytest.mark.parametrize("job_name", ["review", "connected-review / review", "outer / inner / review"])
def test_actions_wrong_run_facts_grant_no_credit(patch, job_name, tmp_path):
    fixture = collect_actions(actions_transport(run=actions_run(**patch), job_pages=[{
        "total_count": 1, "jobs": [actions_job(name=job_name)],
    }]))
    assert work._reviewer_receipts(fixture)[0]["result"] == "missing"
    assert work.decide(fixture, RULES).stage == "waiting"
    composed = actions_proof(fixture, tmp_path)
    assert composed["reviewers"][0]["source"] is None
    assert any(item["code"] == "connected-review-receipt-unproven"
               for item in composed["diagnostics"])


@pytest.mark.parametrize("patch", [
    {"name": "report"}, {"name": "prepare"}, {"name": "review (matrix)"},
    {"name": "preview"}, {"name": "review-extra"}, {"name": "caller / preview"},
    {"name": "caller / review-extra"}, {"name": " / review"},
    {"name": "outer /  / review"}, {"name": "caller / report"},
    {"name": None}, {"name": []},
    {"status": "queued"}, {"status": "in_progress"},
    {"conclusion": "failure"}, {"conclusion": "cancelled"}, {"conclusion": "skipped"},
    {"conclusion": None}, {"run_id": REVIEW_RUN + 1}, {"run_id": None},
])
def test_actions_requires_its_successful_completed_review_job(patch, tmp_path):
    fixture = collect_actions(actions_transport(job_pages=[{
        "total_count": 1, "jobs": [actions_job(**patch)],
    }]))
    assert not work._reviewer_ran(fixture)
    assert work.decide(fixture, RULES).stage == "waiting"
    assert actions_proof(fixture, tmp_path)["reviewers"][0]["result"] == "missing"


@pytest.mark.parametrize("name", ["review", "connected-review / review", "outer / inner / review"])
def test_actions_direct_and_called_leaf_jobs_earn_the_same_receipt(name, tmp_path):
    fixture = collect_actions(actions_transport(job_pages=[{
        "total_count": 1, "jobs": [actions_job(name=name)],
    }]))
    assert work._reviewer_ran(fixture)
    assert work.decide(fixture, RULES).stage == "proof"
    assert actions_proof(fixture, tmp_path)["reviewers"][0]["result"] == "present"


def test_actions_pull_request_event_gets_no_credit_at_fixed_workflow_path(tmp_path):
    run = actions_run(event="pull_request")
    transport = actions_transport(run=run)
    fixture = collect_actions(transport)
    assert not work._reviewer_ran(fixture)
    assert work.decide(fixture, RULES).reason == "required-connected-reviewer-has-not-run"
    assert actions_proof(fixture, tmp_path)["reviewers"][0]["result"] == "missing"

    run["event"] = "pull_request_target"
    accepted = collect_actions(transport)
    assert work._reviewer_ran(accepted)
    assert work.decide(accepted, RULES).stage == "proof"
    assert actions_proof(accepted, tmp_path)["reviewers"][0]["result"] == "present"


@pytest.mark.parametrize("status", sorted(work.COMPLETED_REVIEWS))
@pytest.mark.parametrize("suffix", ["", "@refs/heads/main"])
@pytest.mark.parametrize("job_name", ["review", "connected-review / review"])
def test_actions_real_review_survives_failed_later_attempt_and_report(
        status, suffix, job_name, tmp_path):
    run = actions_run(conclusion="failure", run_attempt=2)
    run["path"] += suffix
    transport = actions_transport(
        reviews=[actions_review(state=status)], run=run, job_pages=[
            {"total_count": 3, "jobs": [
                actions_job(id=92, run_attempt=2, conclusion="failure"),
                actions_job(id=93, name="report", conclusion="failure"),
            ]},
            {"total_count": 3, "jobs": [actions_job(name=job_name)]},
        ],
    )
    fixture = collect_actions(transport)
    assert work._reviewer_ran(fixture)
    assert work.decide(fixture, RULES).stage == "proof"
    composed = actions_proof(fixture, tmp_path)
    receipt = composed["reviewers"][0]
    assert receipt["result"] == "present"
    assert receipt["source"]["kind"] == "review"
    assert receipt["source"]["id"] == 41
    assert receipt["source"]["revision"] == REVIEW_SHA != SHA
    assert {method for method, _, _ in transport.calls} == {"GET"}
    assert ("GET", f"repos/example/product/actions/runs/{REVIEW_RUN}"
            "/jobs?filter=all&per_page=100", True) in transport.calls


@pytest.mark.parametrize("endpoint, response", [
    ("run", work.WorkError("403 Actions read denied")), ("run", []),
    ("run", subprocess.TimeoutExpired("gh", 120)),
    ("jobs", work.WorkError("second pagination request failed")), ("jobs", "bad"),
    ("jobs", []), ("jobs", [{}]), ("jobs", [{"total_count": 1, "jobs": "bad"}]),
    ("jobs", [{"total_count": 2, "jobs": [actions_job()]}]),
    ("jobs", [{"total_count": 1, "jobs": [actions_job()]}, "bad later page"]),
    ("jobs", [{"total_count": True, "jobs": [actions_job()]}]),
])
def test_actions_unreadable_evidence_has_diagnostics_and_recovers(
        endpoint, response, tmp_path):
    transport = actions_transport()
    path = f"repos/example/product/actions/runs/{REVIEW_RUN}"
    if endpoint == "jobs":
        path += "/jobs?filter=all&per_page=100"
    valid = transport.values[path]
    transport.values[path] = response
    fixture = collect_actions(transport)
    assert not work._reviewer_ran(fixture)
    assert work.decide(fixture, RULES).stage == "waiting"
    assert any(item["code"] == "connected-review-receipt-unproven"
               for item in actions_proof(fixture, tmp_path)["diagnostics"])
    transport.values[path] = valid
    recovered = collect_actions(transport)
    assert work._reviewer_ran(recovered)
    assert actions_proof(recovered, tmp_path)["reviewers"][0]["result"] == "present"


@pytest.mark.parametrize("surface", ["comments", "inline"])
def test_actions_ordinary_and_inline_comments_cannot_be_receipts(surface):
    transport = actions_transport(reviews=[])
    path = ("repos/example/product/issues/7/comments" if surface == "comments"
            else "repos/example/product/pulls/7/comments")
    transport.values[path] = [actions_review()]
    fixture = collect_actions(transport)
    assert work._reviewer_receipts(fixture)[0]["result"] == "missing"
    assert work.decide(fixture, RULES).stage == "waiting"
    if surface == "inline":
        assert work._undisposed_threads(fixture)[0] == [41]
    assert not any("/actions/runs/" in endpoint for _, endpoint, _ in transport.calls)


def test_actions_invalid_candidate_does_not_hide_valid_review_and_reuses_run():
    transport = actions_transport(reviews=[
        actions_review(id=40, body="ordinary workflow review"),
        actions_review(id=42, commit_id=SHA),
        actions_review(), actions_review(id=43),
    ])
    fixture = collect_actions(transport)
    assert work._reviewer_receipts(fixture)[0]["source"]["id"] == 41
    assert work.decide(fixture, RULES).stage == "proof"
    assert sum(endpoint.endswith(f"/actions/runs/{REVIEW_RUN}")
               for _, endpoint, _ in transport.calls) == 1
    assert sum("/jobs?" in endpoint for _, endpoint, _ in transport.calls) == 1


def test_actions_unreadable_other_run_does_not_hide_valid_receipt():
    transport = actions_transport(reviews=[
        actions_review(id=40, body="<!-- connected-review-attempt:81 -->"),
        actions_review(),
    ])
    fixture = collect_actions(transport)
    assert work._reviewer_receipts(fixture)[0]["source"]["id"] == 41
    assert fixture.connected_review_runs[81].error is not None


def test_actions_failed_run_never_falls_back_to_bot_comments(tmp_path):
    transport = actions_transport(job_pages=[{"total_count": 0, "jobs": []}])
    transport.values["repos/example/product/issues/7/comments"] = [actions_review(id=42)]
    transport.values["repos/example/product/pulls/7/comments"] = [actions_review(id=43)]
    fixture = collect_actions(transport)
    assert work.decide(fixture, RULES).stage == "waiting"
    assert actions_proof(fixture, tmp_path)["reviewers"][0]["result"] == "missing"
    assert work._undisposed_threads(fixture)[0] == [43]


def test_actions_review_run_read_is_reused_for_check_collection():
    transport = actions_transport()
    transport.values[f"repos/example/product/commits/{SHA}/check-runs?per_page=100"] = {
        "check_runs": [{"id": 91, "details_url": (
            f"https://github.com/example/product/actions/runs/{REVIEW_RUN}/job/91"
        )}],
    }
    fixture = collect_actions(transport)
    assert work._reviewer_ran(fixture)
    assert fixture.checks[0]["workflow_run"]["id"] == REVIEW_RUN
    assert sum(endpoint.endswith(f"/actions/runs/{REVIEW_RUN}")
               for _, endpoint, _ in transport.calls) == 1


def test_actions_without_collected_provenance_cannot_receive_manual_credit():
    fixture = state(pr=True, config=ACTIONS_CONFIG)
    fixture.reviews = [actions_review()]
    assert not work._reviewer_ran(fixture)


@pytest.mark.parametrize("surface", ["reviews", "comments"])
def test_actions_notices_keep_notice_only_handling_without_run_reads(surface):
    transport = actions_transport(reviews=[])
    path = ("repos/example/product/pulls/7/reviews" if surface == "reviews"
            else "repos/example/product/issues/7/comments")
    transport.values[path] = [actions_review(body="Review skipped: finder failed")]
    fixture = collect_actions(transport)
    receipt = work._reviewer_receipts(fixture)[0]
    assert receipt["result"] == "notice-only"
    assert receipt["notices"] == ["review skipped"]
    assert not any("/actions/runs/" in endpoint for _, endpoint, _ in transport.calls)


def test_actions_unconfigured_and_other_reviewers_need_no_run_reads():
    transport = actions_transport(config=CONFIG, reviews=[
        actions_review(), actions_review(user={"login": REVIEWER}, body="Review summary"),
    ])
    fixture = collect_actions(transport, CONFIG)
    assert work._reviewer_ran(fixture)
    assert not any("/actions/runs/" in endpoint for _, endpoint, _ in transport.calls)


def test_actions_collector_handles_real_rest_object_pages(monkeypatch):
    pages = [
        {"total_count": 2, "jobs": [actions_job(id=92, conclusion="failure", run_attempt=2)]},
        {"total_count": 2, "jobs": [actions_job()]},
    ]
    commands = []

    def gh(command, **kwargs):
        commands.append(command)
        # Every GitHub read goes through the contained read route.
        assert kwargs["input"] == b""
        return subprocess.CompletedProcess(command, 0, json.dumps(pages).encode("utf-8"), b"")

    class RESTJobsTransport(FakeTransport):
        def get(self, endpoint, *, paginate=False):
            if "/jobs?" in endpoint:
                return work.GitHubREST().get(endpoint, paginate=paginate)
            return super().get(endpoint, paginate=paginate)

    monkeypatch.setattr(work, "run_read", gh)
    fixture = collect_actions(RESTJobsTransport(actions_transport().values))
    assert work._reviewer_ran(fixture)
    assert commands == [[
        "gh", "api", "--method", "GET",
        f"repos/example/product/actions/runs/{REVIEW_RUN}/jobs?filter=all&per_page=100",
        "--paginate", "--slurp",
    ]]


ACTIONS_FIXTURES = LIB.parent / "skills" / "work" / "references" / "proof-fixtures"
ACTIONS_CASE_PATH = ACTIONS_FIXTURES / "v1-actions-receipts.json"
ACTIONS_CASES = json.loads(ACTIONS_CASE_PATH.read_bytes())


@pytest.mark.parametrize("case", ACTIONS_CASES["cases"], ids=lambda case: case["name"])
def test_actions_interoperability_cases_use_collected_facts(case, tmp_path):
    live = deepcopy(ACTIONS_CASES["live"])
    for key, value in case["live_patch"].items():
        if isinstance(value, dict):
            live[key].update(deepcopy(value))
        else:
            live[key] = deepcopy(value)
    run = live["run"]
    run["path"] = "/".join(live["workflow_path"]["segments"])
    if live["workflow_path"]["ref"] is not None:
        run["path"] += "@" + live["workflow_path"]["ref"]
    transport = actions_transport(reviews=[live["review"]], run=run, job_pages=live["job_pages"])
    fixture = collect_actions(transport)
    assert work._reviewer_ran(fixture) is (case["result"] == "present")
    assert work.decide(fixture, RULES).stage == (
        "proof" if case["result"] == "present" else "waiting"
    )
    assert actions_proof(fixture, tmp_path)["reviewers"][0]["result"] == case["result"]


class GateReadTransport(FakeTransport):
    def __init__(self, values, provenance):
        super().__init__(values)
        self.provenance = provenance
        self.provenance_reads = []

    def workflow_run_files(self, query, variables):
        assert query == work.WORKFLOW_RUN_FILES_QUERY
        check_suite_ids = variables["ids"]
        self.provenance_reads.append(check_suite_ids)
        return self.provenance


def gate_read_values(*, rules, checks, runs, base_ref="release/next",
                     repo="acme/widget"):
    base = f"repos/{repo}"
    values = {
        f"{base}/issues/3": {
            "number": 3, "state": "open", "body": "", "labels": [],
            "user": {"login": PRODUCER},
        },
        f"{base}/issues/3/comments": [
            {"body": "<!-- tradecraft:implementing-pr:v1 number=9 -->",
             "user": {"login": PRODUCER}},
        ],
        **listing(base, 3, []),
        f"{base}/pulls/9": {
            "number": 9, "state": "open", "draft": True, "changed_files": 1,
            "head": {"sha": SHA},
            "base": {
                "ref": base_ref, "sha": BASE_SHA,
                "repo": {"id": 1, "full_name": repo},
            },
        },
        f"{base}/rules/branches/{base_ref.replace('/', '%2F')}?per_page=100": rules,
        f"{base}/issues/9/comments": [],
        f"{base}/pulls/9/reviews": [],
        f"{base}/pulls/9/comments": [],
        f"{base}/pulls/9/files": [{"filename": "lib/runtime.py"}],
        f"{base}/commits/{SHA}/check-runs?per_page=100": {
            "total_count": len(checks), "check_runs": checks,
        },
    }
    values.update({f"{base}/actions/runs/{identity}": value
                   for identity, value in runs.items()})
    return values


def test_state_reader_uses_base_rules_and_top_level_source_for_all_gate_readers():
    checks = [
        {
            "id": 106986603530, "name": "change-proof / Change proof",
            "status": "completed", "conclusion": "success",
            "started_at": "2026-09-22T23:53:58Z",
            "completed_at": "2026-09-22T23:54:07Z",
            "details_url": (
                "https://github.com/Grimblaz-and-Friends/Daemon/actions/runs/"
                "35790907096/job/106986603530"
            ),
            "check_suite": {"id": 96911736868},
        },
        {
            "id": 106958874507, "name": "Change proof / Change proof",
            "status": "completed", "conclusion": "failure",
            "started_at": "2026-09-22T22:10:30Z",
            "completed_at": "2026-09-22T22:10:39Z",
            "details_url": (
                "https://github.com/Grimblaz-and-Friends/Daemon/actions/runs/"
                "35790907386/job/106958874507"
            ),
            "check_suite": {"id": 96911738155},
        },
    ]
    rules = [
        {
            "ruleset_id": 13437562,
            "ruleset_source": "Grimblaz-and-Friends",
            "ruleset_source_type": "Organization",
            "type": "workflows",
            "parameters": {"workflows": [{
                "repository_id": 1378396361, "path": GATE_PATH,
                "ref": "refs/heads/main",
            }]},
        },
    ]
    values = gate_read_values(
        rules=rules, checks=checks,
        runs={
            35790907386: {
                "id": 35790907386, "workflow_id": 363584200,
                "check_suite_id": 96911738155,
                "check_suite_node_id": "CS_kwDOTqRt0c8AAAAWkGPFKw",
                "head_sha": SHA, "status": "completed", "conclusion": "failure",
                "path": GATE_PATH, "name": "Change proof",
            },
            35790907096: {
                "id": 35790907096, "workflow_id": 362780412,
                "check_suite_id": 96911736868,
                "check_suite_node_id": "CS_kwDOTqRt0c8AAAAWkGPAJA",
                "head_sha": SHA, "status": "completed", "conclusion": "success",
                "path": "/".join((".github", "workflows", "change-proof.yml")),
                "name": "Change proof",
            },
        },
        base_ref="main", repo="Grimblaz-and-Friends/Daemon",
    )
    values["repositories/1378396361"] = {
        "id": 1378396361, "full_name": "Grimblaz-and-Friends/change-proof",
    }
    provenance = {"data": {"nodes": [
        {
            "id": "CS_kwDOTqRt0c8AAAAWkGPFKw", "workflowRun": {
                "databaseId": 35790907386,
                "workflow": {"databaseId": 363584200},
                "file": {
                    "repositoryName": "Grimblaz-and-Friends/change-proof",
                    "path": GATE_PATH,
                },
            },
        },
        {
            "id": "CS_kwDOTqRt0c8AAAAWkGPAJA", "workflowRun": {
                "databaseId": 35790907096,
                "workflow": {"databaseId": 362780412},
                "file": {
                    "repositoryName": "Grimblaz-and-Friends/Daemon",
                    "path": "/".join((".github", "workflows", "change-proof.yml")),
                },
            },
        },
    ]}}
    transport = GateReadTransport(values, provenance)

    fixture = work.read_state(transport, "Grimblaz-and-Friends/Daemon", 3, CONFIG)

    assert fixture.required_gate["status"] == "identified", fixture.required_gate
    assert fixture.required_gate["base"]["ref"] == "main"
    assert fixture.required_gate["sources"][0]["rules"] == [{
        "ruleset_id": 13437562,
        "ruleset_source": "Grimblaz-and-Friends",
        "ruleset_source_type": "Organization",
    }]
    assert [check["id"] for check in work._gate_checks(fixture)] == [106958874507]
    assert [check["id"] for check in work._floor_checks(fixture)] == [106986603530]
    assert work._release_gate_status(fixture)["verdict"] == "red"
    assert work._checks_red(fixture) is False
    assert transport.provenance_reads == [[
        "CS_kwDOTqRt0c8AAAAWkGPAJA", "CS_kwDOTqRt0c8AAAAWkGPFKw",
    ]]


@pytest.mark.parametrize("rules", [
    [],
    [{"id": 40, "type": "required_status_checks", "parameters": {}}],
])
def test_successfully_read_rules_without_workflows_mean_no_required_gate(rules):
    pr = {
        "base": {
            "ref": "main", "sha": BASE_SHA,
            "repo": {"id": 1, "full_name": "person/project"},
        },
    }
    endpoint = "repos/person/project/rules/branches/main?per_page=100"
    requirement = work._collect_required_gate(FakeTransport({endpoint: rules}), pr)
    assert requirement == {
        "status": "none",
        "base": {
            "repository": "person/project", "repository_id": 1,
            "ref": "main", "sha": BASE_SHA,
        },
        "sources": [], "reason": "no required gate",
    }

    fixture = proof_ready_fixture_without_gate()
    fixture.required_gate = requirement
    assert work.decide(fixture, RULES).stage == "release-report"

    class NoMutation:
        def __init__(self):
            self.posts = []

        def post(self, endpoint, payload):
            self.posts.append((endpoint, payload))

    transport = NoMutation()
    assert work._rerun_gate_evaluations(transport, fixture, SHA)[0]["reason"] == (
        "no required gate"
    )
    assert transport.posts == []


@pytest.mark.parametrize("failure", ["forbidden", "later-page", "malformed"])
def test_unreadable_or_malformed_rules_are_unidentified(failure):
    pr = {
        "base": {
            "ref": "main", "sha": BASE_SHA,
            "repo": {"id": 1, "full_name": "acme/widget"},
        },
    }
    endpoint = "repos/acme/widget/rules/branches/main?per_page=100"

    class RulesTransport:
        def get(self, requested, *, paginate=False):
            assert requested == endpoint
            if failure != "malformed":
                raise work.WorkError(failure)
            return [{"id": 31, "type": "workflows", "parameters": {"workflows": [{}]}}]

    requirement = work._collect_required_gate(RulesTransport(), pr)
    assert requirement["status"] == "unidentified"
    assert requirement["reason"]


def test_missing_provenance_prevents_a_green_claim_even_with_a_matched_success():
    fixture = state(pr=True)
    unknown = gate_check(identity=102, run_id=82, workflow_id=12)
    unknown.pop("workflow_source")
    unknown["workflow_source_error"] = "GraphQL file is null"
    fixture.checks = [unknown]
    result = work._release_gate_status(fixture)
    assert result["verdict"] == "unidentified"
    assert result["requirement_known"] is True

    known_copy = gate_check(
        identity=103, run_id=83, workflow_id=13, conclusion="failure",
        repository="acme/widget",
    )
    fixture.checks = [gate_check(), unknown, known_copy]
    result = work._release_gate_status(fixture)
    assert result["verdict"] == "unidentified"
    assert {item["id"] for item in work._floor_checks(fixture)} == {103}


@pytest.mark.parametrize("response", [
    {"data": {"nodes": [{"id": "CS", "workflowRun": None}]},
     "errors": [{"message": "partial"}]},
    {"data": {"nodes": [{
        "id": "CS", "workflowRun": {
            "databaseId": 81, "workflow": {"databaseId": 11},
            "file": {"repositoryName": "example/change-proof", "path": GATE_PATH},
        },
    }]}, "errors": [{"message": "another field failed"}]},
    {"data": {"nodes": [{
        "id": "CS", "workflowRun": {
            "databaseId": 999, "workflow": {"databaseId": 11},
            "file": {"repositoryName": "example/change-proof", "path": GATE_PATH},
        },
    }]}},
])
def test_partial_or_mismatched_graphql_provenance_is_not_guessed(response):
    check = gate_check()
    check.pop("workflow_source")
    check["check_suite"] = {"id": 96911738155}
    check["workflow_run"]["check_suite_node_id"] = "CS"

    class ProvenanceTransport:
        def workflow_run_files(self, query, variables):
            assert query == work.WORKFLOW_RUN_FILES_QUERY
            check_suite_ids = variables["ids"]
            assert check_suite_ids == ["CS"]
            return response

    work._collect_workflow_provenance(ProvenanceTransport(), [check])
    assert "workflow_source" not in check
    assert "workflow_source_error" in check


def test_workflow_provenance_batches_graphql_nodes_at_one_hundred():
    checks = []
    identities = {}
    for offset in range(101):
        run_id = 1000 + offset
        workflow_id = 2000 + offset
        node_id = f"CS-{offset:03d}"
        identities[node_id] = (run_id, workflow_id)
        checks.append({
            "id": 3000 + offset,
            "details_url": f"https://github.com/acme/widget/actions/runs/{run_id}/job/1",
            "check_suite": {"id": 4000 + offset},
            "workflow_run": {
                "id": run_id,
                "workflow_id": workflow_id,
                "check_suite_node_id": node_id,
            },
        })

    class ProvenanceTransport:
        def __init__(self):
            self.reads = []

        def workflow_run_files(self, query, variables):
            assert query == work.WORKFLOW_RUN_FILES_QUERY
            check_suite_ids = variables["ids"]
            self.reads.append(check_suite_ids)
            return {"data": {"nodes": [{
                "id": node_id,
                "workflowRun": {
                    "databaseId": identities[node_id][0],
                    "workflow": {"databaseId": identities[node_id][1]},
                    "file": {
                        "repositoryName": "acme/widget",
                        "path": "/".join((".github", "workflows", f"{node_id}.yml")),
                    },
                },
            } for node_id in check_suite_ids]}}

    transport = ProvenanceTransport()
    work._collect_workflow_provenance(transport, checks)

    assert [len(batch) for batch in transport.reads] == [100, 1]
    assert all("workflow_source" in check for check in checks)


def test_unresolved_required_source_repository_is_unidentified():
    pr = {
        "base": {
            "ref": "main", "sha": BASE_SHA,
            "repo": {"id": 1, "full_name": "acme/widget"},
        },
    }
    rules_endpoint = "repos/acme/widget/rules/branches/main?per_page=100"

    class RepositoryTransport:
        def get(self, endpoint, *, paginate=False):
            if endpoint == rules_endpoint:
                return [{
                    "id": 31, "type": "workflows",
                    "parameters": {"workflows": [{
                        "repository_id": 2, "path": GATE_PATH,
                    }]},
                }]
            raise work.WorkError("repository hidden")

    requirement = work._collect_required_gate(RepositoryTransport(), pr)
    assert requirement["status"] == "unidentified"
    assert "repository 2" in requirement["reason"]


def test_multiple_required_sources_cannot_aggregate_green_while_one_is_missing():
    fixture = state(pr=True)
    second = dict(GATE_SOURCE)
    second.update({
        "repository_id": 3, "repository": "example/other-proof",
        "path": "/".join((".github", "workflows", "other.yml")),
    })
    fixture.required_gate["sources"] = [dict(GATE_SOURCE), second]
    fixture.checks = [gate_check()]

    result = work._release_gate_status(fixture)

    assert result["verdict"] == "absent"
    assert [item["verdict"] for item in result["requirements"]] == ["green", "absent"]


def test_gate_rerun_deduplicates_jobs_from_one_current_run():
    fixture = state(pr=True)
    fixture.checks = [
        gate_check(identity=91, name="proof / first"),
        gate_check(identity=92, name="proof / second"),
    ]

    class GateTransport:
        def __init__(self):
            self.posts = []

        def post(self, endpoint, payload):
            self.posts.append((endpoint, payload))
            return {}

        def get(self, endpoint, *, paginate=False):
            return {"id": 81, "status": "queued", "conclusion": None}

    transport = GateTransport()
    reruns = work._rerun_gate_evaluations(transport, fixture, SHA)
    assert transport.posts == [("repos/example/product/actions/runs/81/rerun", {})]
    assert len(reruns) == 1


def test_state_reader_uses_get_only_and_reads_all_pr_surfaces():
    base = "repos/acme/widget"
    values = {
        f"{base}/issues/3": {
            "number": 3, "state": "open", "body": "", "labels": [],
            "user": {"login": PRODUCER},
        },
        f"{base}/issues/3/comments": [
            {"body": "<!-- tradecraft:implementing-pr:v1 number=9 -->",
             "user": {"login": PRODUCER}},
        ],
        **listing(base, 3, []),
        f"{base}/pulls/9": {"number": 9, "state": "open", "draft": True,
                             "changed_files": 1,
                             "head": {"sha": SHA}},
        f"{base}/issues/9/comments": [],
        f"{base}/pulls/9/reviews": [],
        f"{base}/pulls/9/comments": [],
        f"{base}/pulls/9/files": [{"filename": "lib/runtime.py"}],
        f"{base}/commits/{SHA}/check-runs?per_page=100": {"check_runs": []},
    }
    transport = FakeTransport(values)
    fixture = work.read_state(transport, "acme/widget", 3, CONFIG)
    assert fixture.pr["number"] == 9
    assert fixture.changed_paths == ["lib/runtime.py"]
    assert {method for method, _endpoint, _paginate in transport.calls} == {"GET"}
    # The candidate's own read and the timeline replace the repository's pull-request listing.
    assert len(transport.calls) == 11


def test_merged_pull_request_cited_as_evidence_is_not_a_candidate_or_terminal():
    base = "repos/acme/widget"
    values = {
        f"{base}/issues/12": {
            "number": 12, "state": "open", "labels": [],
            "body": "Evidence was recorded in https://github.com/acme/widget/pull/9",
        },
        f"{base}/issues/12/comments": [],
        **listing(base, 12, [{
            "number": 9, "state": "closed", "merged_at": "2026-09-01T00:00:00Z",
            "body": "This records evidence and mentions closes #12 inline.",
        }]),
    }
    fixture = work.read_state(FakeTransport(values), "acme/widget", 12)
    assert fixture.pr is None
    assert fixture.ambiguous_prs == []
    assert work.decide(fixture, RULES).stage == "convergence"


def test_reopened_issue_retains_its_merged_former_implementing_pull_request():
    issue = {"number": 12, "state": "open", "body": ""}
    pulls = [{
        "number": 9, "state": "closed", "merged_at": "2026-09-01T00:00:00Z",
        "body": "Closes #12",
    }]
    candidates = work._candidate_prs(12, issue, [], pulls, CONFIG)
    fixture = work.WorkState("acme/widget", 12, issue, merged_pr=pulls[0], config=CONFIG)
    assert candidates == {9}
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.dispatch, decision.status) == (
        "merged-pull-request", False, "holder-owned",
    )
    assert decision.detail == (
        "pull request #9 merged; holder decides what the issue still owes: close it, "
        "run another build, or run a use owed after the merge from a landed commit"
    )


def test_fresh_build_after_merged_pull_request_refuses_the_active_registration(
        tmp_path, monkeypatch):
    fixture = state(AFFIRMED)
    fixture.merged_pr = {
        "number": 9, "state": "closed", "merged_at": "2026-09-01T00:00:00Z",
    }
    implementation = tmp_path / "implementation"
    monkeypatch.setattr(
        work, "resolve_implementation_root",
        lambda *_args, **_kwargs: (implementation, "tradecraft/12-former", False),
    )
    monkeypatch.setattr(
        work, "publish_implementation_branch",
        lambda *_args, **_kwargs: pytest.fail("the merged registration must not launch"),
    )

    selected = work._dispatch_root(
        fixture, work.Decision("build", True, "fresh", "holder-named-stage"),
        tmp_path, None, "holder-session",
    )

    assert isinstance(selected, work.Decision)
    assert selected.reason == "fresh-build-requires-released-registration"
    assert "run release" in (selected.detail or "")


def test_closed_issue_keeps_its_merged_implementing_pull_request_terminal():
    issue = {"number": 12, "state": "closed", "body": ""}
    pulls = [{
        "number": 9, "state": "closed", "merged_at": "2026-09-01T00:00:00Z",
        "body": "Closes #12",
    }]
    candidates = work._candidate_prs(12, issue, [], pulls, CONFIG)
    fixture = work.WorkState("acme/widget", 12, issue, pr=pulls[0], config=CONFIG)
    assert candidates == {9}
    assert work.decide(fixture, RULES).stage == "terminal"


def test_open_issue_selects_its_open_implementing_pull_request():
    issue = {"number": 12, "state": "open", "body": ""}
    pulls = [{"number": 9, "state": "open", "body": "Closes #12"}]
    assert work._candidate_prs(12, issue, [], pulls, CONFIG) == {9}


def test_open_implementing_pull_request_wins_over_merged_history():
    issue = {"number": 12, "state": "open", "body": ""}
    pulls = [
        {"number": 8, "state": "closed", "merged_at": "2026-09-01T00:00:00Z",
         "body": "Closes #12"},
        {"number": 9, "state": "open", "merged_at": None, "body": "Closes #12"},
    ]
    assert work._candidate_prs(12, issue, [], pulls, CONFIG) == {9}


def test_multiple_merged_candidates_are_ambiguous_only_without_an_open_candidate():
    base = "repos/acme/widget"
    values = {
        f"{base}/issues/12": {"number": 12, "state": "open", "body": "", "labels": []},
        f"{base}/issues/12/comments": [],
        **listing(base, 12, [
            {"number": 7, "state": "closed", "merged_at": "2026-09-01T00:00:00Z",
             "body": "Fixes #12"},
            {"number": 8, "state": "closed", "merged_at": "2026-09-02T00:00:00Z",
             "body": "Fixes #12"},
        ]),
    }
    fixture = work.read_state(FakeTransport(values), "acme/widget", 12)
    assert fixture.ambiguous_prs == [7, 8]
    assert work.decide(fixture, RULES).stage == "ambiguous-pr"


def test_closed_unmerged_pull_request_never_counts():
    issue = {"number": 12, "state": "open", "body": ""}
    pulls = [{"number": 9, "state": "closed", "merged_at": None, "body": "Closes #12"}]
    assert work._candidate_prs(12, issue, [], pulls, CONFIG) == set()


def test_pull_request_body_standalone_closing_reference_is_the_candidate():
    candidates = work._candidate_prs(
        12, {"number": 12, "body": ""}, [],
        [{"number": 9, "state": "open", "body": "Context\nCloses #12\nMore context"}],
        CONFIG,
    )
    assert candidates == {9}


def test_unauthorized_implementing_pr_marker_is_not_a_candidate():
    candidates = work._candidate_prs(
        12,
        {"number": 12, "body": "", "user": {"login": PRODUCER}},
        [{"body": "<!-- tradecraft:implementing-pr:v1 number=9 -->",
          "user": {"login": "untrusted-commenter"}}],
        [{"number": 9, "state": "open", "body": "A citation, not a closing reference"}],
        CONFIG,
    )
    assert candidates == set()


def test_two_pull_request_bodies_closing_the_issue_are_ambiguous():
    base = "repos/acme/widget"
    values = {
        f"{base}/issues/12": {"number": 12, "state": "open", "body": "", "labels": []},
        f"{base}/issues/12/comments": [],
        **listing(base, 12, [
            {"number": 7, "state": "open", "body": "Fixes #12"},
            {"number": 8, "state": "open", "body": "RESOLVED #12"},
        ]),
    }
    fixture = work.read_state(FakeTransport(values), "acme/widget", 12)
    assert fixture.pr is None
    assert fixture.ambiguous_prs == [7, 8]
    assert work.decide(fixture, RULES).stage == "ambiguous-pr"


def test_cross_reference_without_a_closing_body_is_not_a_candidate():
    base = "repos/acme/widget"
    values = {
        f"{base}/issues/12": {
            "number": 12, "state": "open", "body": "", "labels": [],
            "timeline_url": "https://api.github.test/repos/acme/widget/issues/12/timeline",
        },
        f"{base}/issues/12/comments": [],
        **listing(base, 12, [{"number": 9, "state": "open", "body": "Mentions #12 in passing"}]),
    }
    transport = FakeTransport(values)
    fixture = work.read_state(transport, "acme/widget", 12)
    assert fixture.pr is None
    assert fixture.ambiguous_prs == []


def test_review_disposition_marker_is_part_of_the_entrance_evidence():
    fixture = state()
    fixture.review_comments = [{
        "id": 42, "in_reply_to_id": 41, "body": "Fixed\n" + REVIEWED,
        "user": {"login": PRODUCER},
    }]
    assert {marker.name for marker in without_route_ask(fixture.markers)} == {"connected-reviewer"}


def test_run_reads_the_work_configuration_from_root(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    configured_work(tmp_path, ["acme/product-app"])
    write_policy(tmp_path)
    args = work.parser().parse_args([
        "--repo", "example/tradecraft", "--issue", "3", "--root", str(tmp_path),
    ])
    class PracticeTransport:
        def closing_pull_requests(self, query, variables):
            return closing_page([])

        def get(self, endpoint, *, paginate=False):
            if endpoint.endswith("/comments"):
                return [{"body": AFFIRMED, "user": {"login": PRODUCER}}]
            if endpoint.endswith("/timeline?per_page=100"):
                return []
            return {
                "number": 3,
                "state": "open",
                    "body": "https://github.com/ACME/PRODUCT-APP/issues/7",
                "labels": [{"name": "practice-facing"}],
                "user": {"login": PRODUCER},
            }

    assert work.run(args, transport=PracticeTransport()) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["stage"], report["reason"]) == ("artifact", "artifact-marker-absent")


def test_ordinary_entrance_is_repeatable_and_never_sweeps_or_executes(
        tmp_path, monkeypatch, capsys):
    write_policy(tmp_path)
    args = work.parser().parse_args([
        "--repo", "acme/widget", "--issue", "3", "--root", str(tmp_path),
    ])

    class MinimalTransport:
        def closing_pull_requests(self, query, variables):
            return closing_page([])

        def get(self, endpoint, *, paginate=False):
            if endpoint.endswith("/comments") or endpoint.endswith("/timeline?per_page=100"):
                return []
            return {"number": 3, "state": "open", "body": "", "labels": [],
                    "user": {"login": PRODUCER}}

    monkeypatch.setattr(
        work, "sweep_registry",
        lambda *_args: pytest.fail("a decision read must not sweep the registry"),
    )
    executor = lambda *_args: pytest.fail("a decision read must not execute a stage")
    assert work.run(args, transport=MinimalTransport(), executor=executor) == 0
    first = capsys.readouterr().out
    assert work.run(args, transport=MinimalTransport(), executor=executor) == 0
    second = capsys.readouterr().out
    assert first == second
    report = json.loads(first)
    assert report["work"] == "acme/widget#3"
    assert report["producer_version"] == work.records.producer_version()


def adopter_transport():
    base = "repos/acme/widget"
    return FakeTransport({
        f"{base}/issues/3": {
            "number": 3, "state": "open", "body": "", "labels": [],
            "user": {"login": PRODUCER},
        },
        f"{base}/issues/3/comments": [
            {"body": AFFIRMED, "user": {"login": PRODUCER}},
        ],
        **listing(base, 3, [{"number": 9}]),
        f"{base}/pulls/9": {
            "number": 9, "state": "open", "draft": True, "changed_files": 1,
            "head": {"sha": SHA}, "body": "Closes #3",
        },
        f"{base}/issues/9/comments": [],
        f"{base}/pulls/9/reviews": [],
        f"{base}/pulls/9/comments": [],
        f"{base}/pulls/9/files": [{"filename": "product-app/main.py"}],
        f"{base}/commits/{SHA}/check-runs?per_page=100": {"check_runs": []},
    })


PRODUCT_RULES = {
    "schema_version": 1,
    "rules": [{"name": "product-app", "include": ["product-app/**"], "exclude": []}],
}


def run_adopter_read(root, monkeypatch, capsys, *override):
    configured_work(root, [])
    observed = {}
    original_decide = work.decide

    def capture(fixture, rules):
        observed["rules"] = rules
        observed["required"] = work.effective_policy(fixture, rules).use_required
        return original_decide(fixture, rules)

    monkeypatch.setattr(work, "decide", capture)
    transport = adopter_transport()
    args = work.parser().parse_args([
        "--repo", "acme/widget", "--issue", "3", "--root", str(root), *override,
    ])
    assert work.run(args, transport=transport) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["work"] == "acme/widget#3"
    assert {method for method, _endpoint, _paginate in transport.calls} == {"GET"}
    return observed


def test_adopter_default_uses_its_product_policy_without_lib(tmp_path, monkeypatch, capsys):
    write_policy(tmp_path, PRODUCT_RULES)
    assert not (tmp_path / "lib").exists()
    assert work.use_required(["product-app/main.py"], RULES) is False

    observed = run_adopter_read(tmp_path, monkeypatch, capsys)

    assert observed == {"rules": PRODUCT_RULES, "required": True}
    assert not (tmp_path / "lib").exists()


@pytest.mark.parametrize("override", [False, True], ids=["default", "override"])
def test_adopter_selected_policy_supplies_version_declaration(tmp_path, monkeypatch, capsys, override):
    spec = {"path": "package.json", "field": "version", "increment": "minor"}
    rules = {**PRODUCT_RULES, "version": spec}
    relative = "setup-policy.json" if override else POLICY_PATH
    selected = write_policy(tmp_path, rules, relative)
    arguments = ["--use-rules", str(selected)] if override else []
    observed = run_adopter_read(tmp_path, monkeypatch, capsys, *arguments)
    assert observed == {"rules": rules, "required": True}
    assert work.version_policy.declaration(observed["rules"]) == spec
    assert not (tmp_path / "lib").exists()


@pytest.mark.parametrize("legacy_trap", [False, True])
@pytest.mark.parametrize("command", [[], ["run", "proof"]], ids=["ordinary", "proof"])
def test_missing_default_names_repository_policy_without_fallback(
        tmp_path, legacy_trap, command):
    root = repository(tmp_path)
    if legacy_trap:
        write_policy(root, PRODUCT_RULES, "/".join(("lib", "use-rules.json")))
    args = work.parser().parse_args([
        *command, "--repo", "acme/widget", "--issue", "3", "--root", str(root),
    ])

    with pytest.raises(work.WorkError) as raised:
        work.run(args, transport=object())

    assert str(raised.value) == (
        f"repository's change-proof policy is missing: {(root / POLICY_PATH).resolve()}"
    )
    assert "use-rules.json" not in str(raised.value)


def test_explicit_setup_override_replaces_absent_default(tmp_path, monkeypatch, capsys):
    alternate = write_policy(tmp_path, PRODUCT_RULES, "setup-rules.json")
    assert not (tmp_path / POLICY_PATH).exists()

    observed = run_adopter_read(
        tmp_path, monkeypatch, capsys, "--use-rules", str(alternate),
    )

    assert observed == {"rules": PRODUCT_RULES, "required": True}


@pytest.mark.parametrize("invalid", [None, b"not json", b'{"schema_version": 2}'])
def test_invalid_override_does_not_fall_back_to_valid_default(tmp_path, invalid):
    write_policy(tmp_path, PRODUCT_RULES)
    alternate = tmp_path / "override.json"
    if invalid is not None:
        alternate.write_bytes(invalid)
    args = work.parser().parse_args([
        "--repo", "acme/widget", "--issue", "3", "--root", str(tmp_path),
        "--use-rules", str(alternate),
    ])

    with pytest.raises(work.WorkError) as raised:
        work.run(args, transport=object())

    assert str(alternate) in str(raised.value)


@pytest.mark.parametrize("relative", [POLICY_PATH, "config/alternate.json"])
@pytest.mark.parametrize("absolute", [False, True], ids=["relative", "absolute"])
def test_override_uses_holder_root_from_conflicting_working_directory(
        tmp_path, monkeypatch, capsys, relative, absolute):
    root = tmp_path / "holder"
    root.mkdir()
    shell = tmp_path / "elsewhere"
    shell.mkdir()
    selected = write_policy(root, PRODUCT_RULES, relative)
    write_policy(shell, RULES, relative)
    if relative != POLICY_PATH:
        write_policy(root, RULES)
    monkeypatch.chdir(shell)
    assert Path.cwd() != root

    observed = run_adopter_read(
        root, monkeypatch, capsys, "--use-rules", str(selected) if absolute else relative,
    )

    assert observed == {"rules": PRODUCT_RULES, "required": True}


def test_override_expands_home_before_rooting_relative_paths(tmp_path, monkeypatch, capsys):
    root = tmp_path / "holder"
    root.mkdir()
    home = tmp_path / "home"
    home.mkdir()
    write_policy(root, RULES, "~/rules.json")
    write_policy(home, PRODUCT_RULES, "rules.json")
    monkeypatch.setattr(Path, "home", lambda: home)
    # expanduser reads the platform environment rather than Path.home().
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))

    observed = run_adopter_read(root, monkeypatch, capsys, "--use-rules", "~/rules.json")

    assert observed == {"rules": PRODUCT_RULES, "required": True}


@pytest.mark.parametrize("stage", ["artifact", "build", "floor", "review-disposition"])
@pytest.mark.parametrize("brief", [AFFIRMED, MECHANICAL])
def test_builder_prompt_names_one_stage_and_forbids_pipeline_dispatch(stage, brief):
    fixture = state(brief)
    prompt = work._stage_prompt(fixture, work.Decision(stage, True, "fresh", "fixture"), floor_command="python fixture-check.py")
    assert prompt.count(f'"stage": "{stage}"'.encode()) == 1
    assert b"Do not start or dispatch a later stage" in prompt
    assert b"Your final message is your return to the holder." in prompt
    assert b"A path to a file you wrote, or a pointer telling the holder to retrieve that file, is not a return." in prompt
    if stage == "artifact":
        assert b"Return the whole artifact text in your final message" in prompt
        assert b"brief below quoted verbatim as a Markdown blockquote" in prompt
    evidence = json.loads(prompt.split(b"\n\n")[1])
    assert evidence["work"] == "example/product#12"
    assert (evidence["lane_reason"] is None) == (brief == AFFIRMED)
    assert brief.encode("ascii") in prompt
    assert b"gh api --method GET repos/example/product/issues/12" in prompt


def test_build_prompt_tells_the_holder_to_post_the_builder_session_marker():
    prompt = work._stage_prompt(
        state(AFFIRMED), work.Decision("build", True, "fresh", "fixture")
    , floor_command="python fixture-check.py")
    assert b"<!-- tradecraft:builder-session:v1 session=SESSION -->" in prompt


def test_mechanical_build_prompt_names_the_lane_reason_and_omits_an_old_artifact():
    obsolete = ARTIFACT + "\nOBSOLETE ARTIFACT\n"
    prompt = work._stage_prompt(
        state(MECHANICAL, obsolete), work.Decision("build", True, "fresh", "fixture")
    , floor_command="python fixture-check.py")
    evidence = json.loads(prompt.split(b"\n\n")[1])

    assert evidence["review_lane"] == "mechanical"
    assert "skips the artifact, cold seat, and use" in evidence["lane_reason"]
    assert MECHANICAL.encode("ascii") in prompt
    assert b"OBSOLETE ARTIFACT" not in prompt


def test_mechanical_explicit_artifact_prompt_keeps_the_draft_and_names_its_authority():
    draft = ARTIFACT + "\nMECHANICAL DRAFT\n"
    prompt = work._stage_prompt(
        state(MECHANICAL, draft), work.Decision("artifact", True, "resume", "fixture")
    , floor_command="python fixture-check.py")
    evidence = json.loads(prompt.split(b"\n\n")[1])

    assert b"MECHANICAL DRAFT" in prompt
    assert evidence["lane_reason"] == (
        "holder-explicit artifact stage remains authoritative for the owner-affirmed "
        "mechanical lane and advances no later stage"
    )


def test_connected_build_prompt_keeps_its_artifact_and_has_no_lane_exception():
    artifact = ARTIFACT + "\nCONNECTED ARTIFACT\n"
    settled = """<!-- tradecraft:artifact:v1 status=settled route=would -->
CONNECTED ARTIFACT
<!-- tradecraft:cold-verdict:v1 verdict=would staffing_status=qualified -->""" + WHOLE_ARTIFACT
    prompt = work._stage_prompt(
        state(AFFIRMED, artifact, settled),
        work.Decision("build", True, "fresh", "fixture")
    , floor_command="python fixture-check.py")
    evidence = json.loads(prompt.split(b"\n\n")[1])

    assert b"CONNECTED ARTIFACT" in prompt
    assert evidence["lane_reason"] is None


def test_unrelated_record_comments_do_not_change_a_composed_prompt():
    first = state(AFFIRMED, ARTIFACT, "unrelated first comment")
    second = state(AFFIRMED, ARTIFACT, "different unrelated comment")
    decision = work.Decision("build", True, "fresh", "holder-named-stage")
    assert work._stage_prompt(first, decision, floor_command="python fixture-check.py") == work._stage_prompt(second, decision, floor_command="python fixture-check.py")


def test_use_prompt_is_refused_while_build_omits_the_record():
    criterion = "SECRET ACCEPTANCE CRITERION"
    comment = "SECRET ISSUE COMMENT"
    fixture = state(AFFIRMED + criterion, comment)
    use = work.Decision("use", True, "fresh", "fixture")

    with pytest.raises(work.WorkError, match="does not dispatch the use stage"):
        work._stage_prompt(fixture, use, floor_command="python fixture-check.py")

    prompt = work._stage_prompt(fixture, work.Decision("build", True, "fresh", "fixture"), floor_command="python fixture-check.py")
    assert criterion.encode("ascii") in prompt
    assert comment.encode("ascii") not in prompt


@pytest.mark.parametrize("lane", ["connected", "mechanical"])
def test_explicit_cold_seat_prompt_carries_artifact_brief_and_check_contract(tmp_path, lane):
    brief = AFFIRMED.replace("connected", lane) + "Brief text visible only to the cold seat.\n"
    artifact = ARTIFACT + "\nArtifact text visible only to the cold seat.\n"
    fixture = state(brief, "OTHER COMMENT MUST STAY OUT", artifact)
    artifact_bytes = artifact.encode("utf-8")
    decision = work.Decision("cold-seat", True, "fresh", "fixture")

    with pytest.raises(work.WorkError, match="isolated working root"):
        work._stage_prompt(fixture, decision, floor_command="python fixture-check.py")
    prompt = work._stage_prompt(fixture, decision, tmp_path, floor_command="python fixture-check.py")

    assert artifact_bytes in prompt
    assert brief.encode("utf-8") in prompt
    assert hashlib.sha256(artifact_bytes).hexdigest().encode("ascii") in prompt
    assert f"Artifact byte count: {len(artifact_bytes)}".encode("ascii") in prompt
    assert b"OTHER COMMENT MUST STAY OUT" not in prompt
    assert b"The bar is plausible" in prompt
    assert b"Trace both directions" in prompt
    assert (b"Where a brief row names its checks, every named check must be carried by at least one "
            b"criterion that fails where that check fails;") in prompt
    assert b"a named check no criterion carries is a failed point" in prompt
    assert b"This list is closed" in prompt


def test_execute_cold_seat_uses_the_bounded_prompt(tmp_path, monkeypatch):
    artifact = ARTIFACT + "\nArtifact body.\n"
    override = "<!-- tradecraft:model-override:v1 cold_seat=claude:cold-owner:max -->"
    fixture = state(AFFIRMED, "OTHER COMMENT MUST STAY OUT", artifact, override)
    fixture.issue_comments[2]["id"] = 20
    captured = []
    monkeypatch.setattr(work, "judging_root", lambda _root: nullcontext(tmp_path))
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: ("codex", "artifact bundle"))
    monkeypatch.setattr(work, "_git_snapshot", lambda _root: (SHA, ""))

    def run(command, **_kwargs):
        dispatch = Path(command[command.index("--dispatch") + 1])
        captured.append((command, dispatch.read_bytes()))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(work.subprocess, "run", run)
    monkeypatch.setattr(work, "_recipient_run", run)
    runtime = Path(sys.executable).resolve()
    decision = work.Decision("cold-seat", True, "fresh", "fixture")
    assert work.execute_stage(
        fixture, decision, tmp_path, None, claude_path=runtime, codex_path=runtime,
     floor_command="python fixture-check.py") == 0
    command, prompt = captured[0]
    assert command[command.index("--draft-comment") + 1] == "20"
    assert artifact.encode("utf-8") in prompt
    assert AFFIRMED.encode("utf-8") in prompt
    assert b"OTHER COMMENT MUST STAY OUT" not in prompt
    assert b'"issue_comments"' not in prompt
    assert command[command.index("--claude-model") + 1] == "cold-owner"
    assert command[command.index("--claude-effort") + 1] == "max"
    assert command[command.index("--claude-model-source") + 1] == "issue-comment:unknown"
    assert Path(command[command.index("--claude") + 1]) == runtime
    assert Path(command[command.index("--codex") + 1]) == runtime


def dispatch_bundle(record_root, *, work_value="example/product#12", stage="build",
                    session=SESSION, completed_at="2026-09-20T10:00:00+00:00",
                    name="result.md", producer_version=None,
                    request_schema=2, run_schema=2, outcome="success",
                    returned=None, launched_at=None, launched=None):
    if producer_version is None:
        producer_version = ("0.185.0" if stage == "artifact" else
                            "0.189.0" if stage == "cold-seat" else work.records.producer_version())
    bundle = record_root / stage
    bundle.mkdir(parents=True, exist_ok=True)
    request = bundle / f"{name}.request.json"
    run = bundle / f"{name}.run.json"
    request_value = {
        "schema_version": request_schema, "work": work_value, "stage": stage,
        "producer_version": producer_version,
        "requested": {"vendor": "codex"},
    }
    attempts = [] if session is None else [{"observed": {"session_id": session}}]
    run_value = {
        "schema_version": run_schema,
        "actual_vendor": "codex",
        "outcome": outcome,
        "completed_at": completed_at,
        "attempts": attempts,
    }
    if launched_at is not None:
        # Launch-ordered discovery needs the launch time and dispatch identity.
        request_value.update(launched_at=launched_at, dispatch_id=name)
        run_value.update(dispatch_id=name, lifecycle="completed")
    if launched is not None:
        run_value["attempts"] = [{**attempt, "launched": launched} for attempt in attempts] or [
            {"launched": launched}]
    if returned is not None:
        # A retained return; False names a return file that cannot be read.
        source = bundle / f"{name}.source.md"
        if returned is not False:
            source.write_text(returned, encoding="utf-8")
        run_value["result"] = {"source_output": str(source)}
    request.write_text(json.dumps(request_value), encoding="utf-8")
    run.write_text(json.dumps(run_value), encoding="utf-8")


def relay_launch(work_value):
    """The change's first launch, an artifact author's, which keeps it on today's route for good."""
    dispatch_bundle(work.records.default_record_root(), work_value=work_value, stage="artifact",
                    name="relay-first-launch", launched_at="2026-09-01T00:00:00+00:00")


def native_bundle(record_root, monkeypatch, *, stage="use", vendor="claude",
                  actual_vendor=None, reason=None, historical=False, name="native",
                  completed_at="2026-09-20T10:00:00+00:00", launched_at=None,
                  recorded_at=None, launched_at_unavailable_reason=None):
    folder = record_root / name
    folder.mkdir(parents=True)
    output = folder / "result.md"
    dispatch = folder / "dispatch.md"
    dispatch.write_bytes(b"Judge the result under the affirmed criteria.\n")
    arguments = [
        "begin", "--work", "example/product#12", "--stage", stage,
        "--settings-source", "fixture", "--settings-scope", "native seat",
        "--vendor", vendor, "--vendor-source", "fixture",
        "--model", "fixture-model", "--model-source", "fixture",
        "--effort", "max", "--effort-source", "fixture",
        "--classification", "cold", "--classification-source", "fixture",
        "--continuity-source", "fixture",
        "--permission-boundary", "native tool", "--permission-boundary-source", "fixture",
        "--input-file", str(dispatch), "--output", str(output),
    ]
    if reason is not None:
        arguments.extend(["--same-vendor-reason", reason])
    if stage == "cold-seat":
        dispatch.write_bytes(ARTIFACT.encode())
        arguments.extend(["--draft-comment", "20"])
    if launched_at is not None:
        arguments.extend(["--launched-at", launched_at])
    if launched_at_unavailable_reason is not None:
        arguments.extend(["--launched-at-unavailable-reason", launched_at_unavailable_reason])
    returned = folder / "return.json"
    returned.write_bytes(b'{"type":"turn.completed"}\n')
    moment = datetime.fromisoformat(recorded_at or completed_at)
    class FixedTime(datetime):
        @staticmethod
        def now(_zone):
            return moment
    with monkeypatch.context() as clock:
        clock.setattr(work.records, "datetime", FixedTime)
        clock.setattr(work.records.cold_draft, "resolve_draft", lambda *_: ("20", ARTIFACT))
        work.records.begin_native(work.records.parser().parse_args(arguments))
        moment = datetime.fromisoformat(completed_at)
        work.records.finish_native(work.records.parser().parse_args([
            "finish", "--output", str(output), "--vendor", actual_vendor or vendor,
            "--return-file", str(returned), "--outcome", "success",
        ]))
    if historical:
        # Old native completions recorded the actual vendor in the attempt, not at top level.
        run_path = work.records.sidecar(output, ".run.json")
        run = json.loads(run_path.read_bytes())
        run.pop("actual_vendor", None)
        run["attempts"][0]["usage"]["dispatch"]["staffing_status"] = "qualified"
        run_path.write_bytes(work.records.json_bytes(run))
    return output


@pytest.mark.parametrize("problem,error", [
    ("multiple-sessions", "conflicting session identity"),
    ("requested-session", "conflicting session identity"),
    ("missing-session", "no valid session"),
    ("vendor", "unproved vendor"),
    ("launcher", "lacks artifact provenance"),
])
def test_native_artifact_recovery_requires_proved_identity_and_native_record(
        tmp_path, monkeypatch, problem, error):
    store = tmp_path / "dispatches"
    output = native_bundle(store, monkeypatch, stage="artifact", vendor="codex")
    request_path = work.records.sidecar(output, ".request.json")
    run_path = work.records.sidecar(output, ".run.json")
    request, run = json.loads(request_path.read_bytes()), json.loads(run_path.read_bytes())
    session = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    other = "f0cb89b1-e040-4e6e-919b-4b4e58c717d2"
    run["attempts"][0]["observed"]["thread_ids"] = [session]
    if problem == "multiple-sessions":
        run["attempts"][0]["observed"]["thread_ids"].append(other)
    elif problem == "requested-session":
        request["requested"].update(continuity="resume", session_id=other)
    elif problem == "missing-session":
        run["attempts"][0]["observed"]["thread_ids"] = None
    elif problem == "vendor":
        run["actual_vendor"] = "claude"
    else:
        request["requested"]["command"] = ["codex", "exec"]
    request_path.write_bytes(work.records.json_bytes(request))
    run_path.write_bytes(work.records.json_bytes(run))
    with pytest.raises(work.WorkError, match=error):
        work._resume_source("example/product#12", "artifact", store)


def producer_bundle(record_root, *, stage="build", vendor="codex", revision=SHA,
                    name="producer.md", completed_at="2026-09-20T08:00:00+00:00",
                    **lineage):
    dispatch_bundle(record_root, stage=stage, name=name, completed_at=completed_at)
    output = record_root / stage / name
    request_path = work.records.sidecar(output, ".request.json")
    run_path = work.records.sidecar(output, ".run.json")
    request = json.loads(request_path.read_bytes())
    request["requested"]["vendor"] = vendor
    request.update(lineage)
    request_path.write_bytes(work.records.json_bytes(request))
    run = json.loads(run_path.read_bytes())
    run.update(actual_vendor=vendor, revision_after=revision)
    run_path.write_bytes(work.records.json_bytes(run))
    return run_path


def native_marker_state(tmp_path, *, stage="use", staffing="qualified", reason=None, head=SHA):
    marker_name = "use" if stage == "use" else "cold-verdict"
    attributes = (f"head={head} status=pass changed=false" if stage == "use" else "verdict=would")
    attributes += f" staffing_status={staffing}"
    if reason is not None:
        attributes += f" same_vendor_reason={reason}"
    fixture = state(AFFIRMED, f"<!-- tradecraft:{marker_name}:v1 {attributes} -->", pr=True)
    if stage == "cold-seat":
        fixture.issue_comments[-1]["body"] += '\n{"type":"turn.completed"}\n'
    fixture.issue_comments[-1]["created_at"] = "2026-09-20T11:00:00Z"
    fixture.record_root = tmp_path / "dispatches"
    fixture.pr["head"]["sha"] = head
    return fixture, fixture.raw_markers[-1]


def assert_native_claim(fixture, marker, stage, *, vendor=None, staffing=None, reason=None, error=None):
    lawful, invalid = work.validate_marker_claims(fixture)
    declaration = work._marker_declaration(fixture, marker, stage)
    if error is not None:
        claim = next(item for item in invalid if item["name"] == marker.name)
        assert error in claim["reason"]
        assert declaration["status"] == "unverifiable"
        assert declaration["reason"] == claim["reason"]
    else:
        assert marker in lawful, invalid
        assert declaration["status"] == "declared"
        assert declaration["actual_vendor"] == vendor
        assert declaration["staffing_status"] == staffing
        assert declaration["same_vendor_reason"] == reason
    return declaration


@pytest.mark.parametrize("later_completed", ["09:30", "10:30", "11:30"])
def test_native_cold_staffing_keeps_the_author_at_seat_launch(tmp_path, monkeypatch, later_completed):
    fixture, marker = native_marker_state(tmp_path, stage="cold-seat")
    producer_bundle(fixture.record_root, stage="artifact", vendor="codex")
    native_bundle(fixture.record_root, monkeypatch, stage="cold-seat",
                  launched_at="2026-09-20T09:00:00Z")
    later = producer_bundle(fixture.record_root, stage="artifact", vendor="claude", name="draft-2.md",
                            completed_at=f"2026-09-20T{later_completed}:00Z")
    # The unbounded launcher rule still sees the latest author; the native read must not.
    assert work._producer_vendor(fixture, frozenset({"artifact"})) == ("claude", str(later))
    assert_native_claim(fixture, marker, "cold-seat", vendor="claude", staffing="qualified")


@pytest.mark.parametrize("later_stage", ["floor", "review-disposition"])
@pytest.mark.parametrize("proven", [False, True])
@pytest.mark.parametrize("later_completed", ["09:30", "10:30", "11:30"])
def test_native_use_staffing_ignores_producers_after_seat_launch(
        tmp_path, monkeypatch, later_stage, proven, later_completed):
    fixture, marker = native_marker_state(tmp_path)
    producer_bundle(fixture.record_root, vendor="codex")
    native_bundle(fixture.record_root, monkeypatch, launched_at="2026-09-20T09:00:00Z")
    completed = f"2026-09-20T{later_completed}:00Z"
    if proven:
        later = producer_bundle(fixture.record_root, stage=later_stage, vendor="claude",
                                completed_at=completed)
        assert work._producer_vendor(fixture, work.RESUME_SOURCE_STAGES["build"],
                                     revision=SHA) == ("claude", str(later))
    else:
        output = native_bundle(fixture.record_root, monkeypatch, stage=later_stage,
                               name="later-producer", completed_at=completed)
        run_path = work.records.sidecar(output, ".run.json")
        run = json.loads(run_path.read_bytes())
        assert "actual_vendor" not in run
        run["revision_after"] = SHA
        run_path.write_bytes(work.records.json_bytes(run))
        with pytest.raises(work.WorkError, match="implementation vendor is unproved"):
            work._producer_vendor(fixture, work.RESUME_SOURCE_STAGES["build"], revision=SHA)
    assert_native_claim(fixture, marker, "use", vendor="claude", staffing="qualified")


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
def test_native_staffing_uses_recorded_at_when_launch_is_unavailable(tmp_path, monkeypatch, stage):
    fixture, marker = native_marker_state(tmp_path, stage=stage)
    producer_stage = "build" if stage == "use" else "artifact"
    producer_bundle(fixture.record_root, stage=producer_stage)
    output = native_bundle(fixture.record_root, monkeypatch, stage=stage,
                           recorded_at="2026-09-20T09:00:00Z",
                           launched_at_unavailable_reason="native-tool-did-not-retain-launch")
    request = json.loads(work.records.sidecar(output, ".request.json").read_bytes())
    assert request["launched_at"] is None
    assert request["recorded_at"] == "2026-09-20T09:00:00+00:00"
    producer_bundle(fixture.record_root, stage=producer_stage, vendor="claude", name="later.md",
                    completed_at="2026-09-20T09:30:00Z")
    assert_native_claim(fixture, marker, stage, vendor="claude", staffing="qualified")


def test_native_cold_would_not_verdicts_keep_the_two_round_cap_after_author_switch(tmp_path, monkeypatch):
    fixture = state(AFFIRMED, ARTIFACT, WOULD_NOT, ARTIFACT, WOULD_NOT, _settled("cap"), HOLDER)
    for comment in fixture.issue_comments:
        if comment["body"] == WOULD_NOT:
            comment["body"] += '\n{"type":"turn.completed"}\n'
    for comment, at in zip(fixture.issue_comments, ("07:00", "08:30", "10:00", "11:00", "12:00", "13:00", "14:00")):
        comment["created_at"] = f"2026-09-20T{at}:00Z"
    fixture.record_root = tmp_path / "dispatches"
    producer_bundle(fixture.record_root, stage="artifact", vendor="codex", name="draft-1.md")
    native_bundle(fixture.record_root, monkeypatch, stage="cold-seat", vendor="claude", name="cold-1",
                  launched_at="2026-09-20T09:00:00Z", completed_at="2026-09-20T09:30:00Z")
    producer_bundle(fixture.record_root, stage="artifact", vendor="claude", name="draft-2.md",
                    completed_at="2026-09-20T10:30:00Z")
    native_bundle(fixture.record_root, monkeypatch, stage="cold-seat", vendor="codex", name="cold-2",
                  launched_at="2026-09-20T11:15:00Z", completed_at="2026-09-20T11:30:00Z")
    work.validate_marker_claims(fixture)
    phase = fixture.artifact_phase
    assert phase.would_not_count == 2
    assert phase.latest_settlement.attributes["route"] == "cap"
    assert phase.invalid_settlements == ()
    assert work.decide(fixture, RULES).stage == "build"
    verdicts = [marker for marker in fixture.raw_markers if marker.name == "cold-verdict"]
    for marker, vendor in zip(verdicts, ("claude", "codex")):
        assert_native_claim(fixture, marker, "cold-seat", vendor=vendor, staffing="qualified")


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
@pytest.mark.parametrize("outcome", ["success", "success_uncontinuable"])
@pytest.mark.parametrize("claim,reason,error", [
    ("qualified", None, "no recorded same-vendor reason"),
    ("qualified", "owner-selected", "staffing disagrees"),
    ("degraded", "owner-selected", None),
])
def test_historical_native_attempt_vendor_precedes_request(
        tmp_path, monkeypatch, stage, outcome, claim, reason, error):
    fixture, marker = native_marker_state(tmp_path, stage=stage, staffing=claim,
                                          reason=reason if claim == "degraded" else None)
    producer_bundle(fixture.record_root, stage="build" if stage == "use" else "artifact")
    output = native_bundle(fixture.record_root, monkeypatch, stage=stage, vendor="claude",
                           actual_vendor="codex", historical=True, reason=reason)
    run_path = work.records.sidecar(output, ".run.json")
    run = json.loads(run_path.read_bytes())
    assert "actual_vendor" not in run
    run["attempts"][0]["outcome"] = outcome
    run_path.write_bytes(work.records.json_bytes(run))
    assert_native_claim(fixture, marker, stage, vendor="codex", staffing="degraded", reason=reason, error=error)


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
@pytest.mark.parametrize("vendor", ["unsupported", None, ["codex"], {"vendor": "codex"}])
def test_historical_native_explicit_attempt_vendor_is_refused(tmp_path, monkeypatch, stage, vendor):
    fixture, marker = native_marker_state(tmp_path, stage=stage)
    producer_bundle(fixture.record_root, stage="build" if stage == "use" else "artifact")
    output = native_bundle(fixture.record_root, monkeypatch, stage=stage, historical=True)
    run_path = work.records.sidecar(output, ".run.json")
    run = json.loads(run_path.read_bytes())
    run["attempts"][0]["vendor"] = vendor
    run_path.write_bytes(work.records.json_bytes(run))
    assert_native_claim(fixture, marker, stage, error="supported seat vendor")


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
@pytest.mark.parametrize("attempt", ["missing", "vendor-missing", "unsuccessful"])
def test_historical_native_request_vendor_is_last_resort(tmp_path, monkeypatch, stage, attempt):
    fixture, marker = native_marker_state(tmp_path, stage=stage)
    producer_bundle(fixture.record_root, stage="build" if stage == "use" else "artifact")
    output = native_bundle(fixture.record_root, monkeypatch, stage=stage, historical=True)
    run_path = work.records.sidecar(output, ".run.json")
    run = json.loads(run_path.read_bytes())
    if attempt == "missing":
        run["attempts"] = []
    elif attempt == "vendor-missing":
        run["attempts"][0].pop("vendor")
    else:
        run["attempts"][0].update(vendor="codex", outcome="error")
    run_path.write_bytes(work.records.json_bytes(run))
    assert_native_claim(fixture, marker, stage, vendor="claude", staffing="qualified")


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
@pytest.mark.parametrize("producer,seat", [("codex", "claude"), ("claude", "codex")])
@pytest.mark.parametrize("claim", ["qualified", "degraded"])
def test_native_cross_vendor_marker_and_declaration_share_record_judgment(tmp_path, monkeypatch, stage, producer, seat, claim):
    fixture, marker = native_marker_state(tmp_path, stage=stage, staffing=claim,
                                          reason="unused-reason" if claim == "degraded" else None)
    producer_bundle(fixture.record_root, stage="build" if stage == "use" else "artifact", vendor=producer)
    # The builder differs from the artifact author; cold staffing must follow the author.
    if stage == "cold-seat":
        producer_bundle(fixture.record_root, vendor=seat, completed_at="2026-09-20T09:00:00+00:00")
    output = native_bundle(fixture.record_root, monkeypatch, stage=stage, vendor=seat, reason="unused-reason")
    run_path = work.records.sidecar(output, ".run.json")
    run = json.loads(run_path.read_bytes())
    run["attempts"][0]["usage"]["dispatch"]["staffing_status"] = "degraded"
    run_path.write_bytes(work.records.json_bytes(run))
    assert_native_claim(fixture, marker, stage, vendor=seat, staffing="qualified",
                        error="staffing disagrees" if claim == "degraded" else None)


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
@pytest.mark.parametrize("seat", ["codex", "claude"])
@pytest.mark.parametrize("claim,recorded,marker_reason,error", [
    ("degraded", "owner-selected", "owner-selected", None),
    ("qualified", "owner-selected", None, "staffing disagrees"),
    ("degraded", None, "owner-selected", "no recorded same-vendor reason"),
    ("degraded", "owner-selected", "another-reason", "same-vendor reason disagrees"),
])
def test_native_same_vendor_acceptance_needs_recorded_matching_reason(
        tmp_path, monkeypatch, stage, seat, claim, recorded, marker_reason, error):
    fixture, marker = native_marker_state(tmp_path, stage=stage, staffing=claim, reason=marker_reason)
    producer_bundle(fixture.record_root, stage="build" if stage == "use" else "artifact", vendor=seat)
    native_bundle(fixture.record_root, monkeypatch, stage=stage, vendor=seat, reason=recorded)
    assert_native_claim(fixture, marker, stage, vendor=seat, staffing="degraded", reason=recorded, error=error)


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
@pytest.mark.parametrize("vendor", ["codex", "claude"])
def test_historical_native_cross_vendor_evidence_stays_byte_identical(tmp_path, monkeypatch, stage, vendor):
    fixture, marker = native_marker_state(tmp_path, stage=stage)
    producer_bundle(fixture.record_root, stage="build" if stage == "use" else "artifact",
                    vendor="claude" if vendor == "codex" else "codex")
    native_bundle(fixture.record_root, monkeypatch, stage=stage, vendor=vendor, historical=True)
    before = {path: path.read_bytes() for path in fixture.record_root.rglob("*") if path.is_file()}
    comments = deepcopy(fixture.issue_comments)
    assert_native_claim(fixture, marker, stage, vendor=vendor, staffing="qualified")
    assert fixture.issue_comments == comments
    assert {path: path.read_bytes() for path in before} == before


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
def test_historical_same_vendor_usage_cannot_authorize_a_degraded_marker(tmp_path, monkeypatch, stage):
    fixture, marker = native_marker_state(tmp_path, stage=stage, staffing="degraded", reason="invented-reason")
    producer_bundle(fixture.record_root, stage="build" if stage == "use" else "artifact")
    native_bundle(fixture.record_root, monkeypatch, stage=stage, vendor="codex", historical=True)
    assert_native_claim(fixture, marker, stage, error="no recorded same-vendor reason")


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
@pytest.mark.parametrize("actual", ["codex", "unsupported", None, ["codex"], {"vendor": "codex"}])
def test_native_judgment_uses_actual_vendor_and_refuses_explicit_unsupported_values(tmp_path, monkeypatch, stage, actual):
    fixture, marker = native_marker_state(tmp_path, stage=stage, staffing="degraded", reason="owner-selected")
    producer_bundle(fixture.record_root, stage="build" if stage == "use" else "artifact")
    output = native_bundle(fixture.record_root, monkeypatch, stage=stage, vendor="claude",
                           actual_vendor="codex", reason="owner-selected")
    run_path = work.records.sidecar(output, ".run.json")
    run = json.loads(run_path.read_bytes())
    run["actual_vendor"] = actual
    run_path.write_bytes(work.records.json_bytes(run))
    assert_native_claim(fixture, marker, stage, vendor="codex", staffing="degraded", reason="owner-selected",
                        error=None if actual == "codex" else "supported seat vendor")


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
@pytest.mark.parametrize("producer_kind", ["missing", "unproved", "native"])
def test_native_seats_require_proven_launcher_producer(tmp_path, monkeypatch, stage, producer_kind):
    fixture, marker = native_marker_state(tmp_path, stage=stage)
    native_bundle(fixture.record_root, monkeypatch, stage=stage)
    producer_stage = "build" if stage == "use" else "artifact"
    error = "no implementation bundle proves the producer vendor"
    if producer_kind == "native":
        output = native_bundle(fixture.record_root, monkeypatch, stage=producer_stage, vendor="codex", name="native-producer")
        path = work.records.sidecar(output, ".run.json")
        run = json.loads(path.read_bytes())
        run["revision_after"] = SHA
        path.write_bytes(work.records.json_bytes(run))
        with pytest.raises(work.WorkError, match="no valid session" if producer_stage == "artifact" else "unproved vendor"):
            work._resume_source("example/product#12", producer_stage, fixture.record_root)
        error = "implementation vendor is unproved"
    elif producer_kind == "unproved":
        path = producer_bundle(fixture.record_root, stage=producer_stage)
        run = json.loads(path.read_bytes())
        run["actual_vendor"] = "claude"
        path.write_bytes(work.records.json_bytes(run))
        error = "implementation vendor is unproved"
    assert_native_claim(fixture, marker, stage, error=error)


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
def test_launcher_missing_staffing_never_enters_native_compatibility(tmp_path, stage):
    fixture, marker = native_marker_state(tmp_path, stage=stage)
    producer_bundle(fixture.record_root, stage="build" if stage == "use" else "artifact", vendor="claude")
    dispatch_bundle(fixture.record_root, stage=stage)
    assert_native_claim(fixture, marker, stage, error="staffing disagrees")


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
def test_native_ambiguous_successful_completion_remains_refused(tmp_path, monkeypatch, stage):
    fixture, marker = native_marker_state(tmp_path, stage=stage)
    producer_bundle(fixture.record_root, stage="build" if stage == "use" else "artifact")
    native_bundle(fixture.record_root, monkeypatch, stage=stage, name="first")
    native_bundle(fixture.record_root, monkeypatch, stage=stage, name="second")
    assert_native_claim(fixture, marker, stage, error="matching dispatch bundle is ambiguous")


def test_historical_native_instance_uses_exact_floor_and_last_pre_marker_request(tmp_path, monkeypatch):
    source = repository(tmp_path, "source")
    built = git(source, "rev-parse", "HEAD").stdout.decode().strip()
    (source / "fixture.txt").write_bytes(b"floor result\n")
    git(source, "add", "fixture.txt")
    git(source, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com", "commit", "-m", "floor")
    used = git(source, "rev-parse", "HEAD").stdout.decode().strip()
    (source / "fixture.txt").write_bytes(b"later repair\n")
    git(source, "add", "fixture.txt")
    git(source, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com", "commit", "-m", "repair")
    descendant = git(source, "rev-parse", "HEAD").stdout.decode().strip()
    fixture, marker = native_marker_state(tmp_path, head=used)
    fixture.holder_root = source
    producer_bundle(fixture.record_root, revision=built, completed_at="2026-09-20T04:00:00+00:00")
    exact = producer_bundle(fixture.record_root, stage="floor", revision=used,
                            completed_at="2026-09-20T05:00:00+00:00")
    for stage in ("review-disposition", "floor"):
        producer_bundle(fixture.record_root, stage=stage, revision=descendant, name="later.md",
                        completed_at="2026-09-20T10:30:00+00:00")
    outputs = [native_bundle(
        fixture.record_root, monkeypatch, historical=True, name=f"use-{index}",
        completed_at=f"2026-09-20T{hour}:00:00+00:00",
    ) for index, hour in enumerate(("06", "07", "08", "10", "12"))]
    before = {path: path.read_bytes() for path in fixture.record_root.rglob("*") if path.is_file()}
    comments = deepcopy(fixture.issue_comments)
    for output in outputs:
        request = json.loads(work.records.sidecar(output, ".request.json").read_bytes())
        run = json.loads(work.records.sidecar(output, ".run.json").read_bytes())
        assert "reserved_source_output" in request
        assert request["requested"]["vendor"] == "claude"
        assert run["attempts"][0]["vendor"] == "claude"
        assert not {"actual_vendor", "staffing_status", "staffing_qualification"} & run.keys()
        assert work._time(json.loads(exact.read_bytes())["completed_at"]) < work._time(request["launched_at"])
    original = work._producer_vendor
    selected = []
    def capture(*args, **kwargs):
        result = original(*args, **kwargs)
        selected.append(result)
        return result
    monkeypatch.setattr(work, "_producer_vendor", capture)
    declaration = assert_native_claim(fixture, marker, "use", vendor="claude", staffing="qualified")
    fourth = json.loads(work.records.sidecar(outputs[3], ".request.json").read_bytes())
    assert declaration["dispatch_id"] == fourth["dispatch_id"]
    assert selected and all(result == ("codex", str(exact)) for result in selected)
    assert fixture.issue_comments == comments
    assert {path: path.read_bytes() for path in before} == before


@pytest.mark.parametrize("lineage", [{"lineage_pull_request": 99}, {"lineage_branch": "other-branch"}])
@pytest.mark.parametrize("matching", [False, True])
def test_native_use_passes_over_unrelated_producer_lineage(tmp_path, monkeypatch, lineage, matching):
    fixture, marker = native_marker_state(tmp_path)
    fixture.pr["head"]["ref"] = "current-branch"
    native_bundle(fixture.record_root, monkeypatch)
    if matching:
        producer_bundle(fixture.record_root)
    producer_bundle(fixture.record_root, vendor="claude", name="unrelated.md",
                    completed_at="2026-09-20T09:00:00+00:00", **lineage)
    assert_native_claim(fixture, marker, "use", vendor="claude", staffing="qualified",
                        error=None if matching else "no implementation bundle proves")


@pytest.mark.parametrize("stage", ["use", "cold-seat"])
def test_native_judgment_mirrors_launcher_producer_arguments(tmp_path, monkeypatch, stage):
    fixture, marker = native_marker_state(tmp_path, stage=stage)
    fixture.holder_root = tmp_path / "local-source"
    native_bundle(fixture.record_root, monkeypatch, stage=stage)
    calls = []
    def producer(state_value, stages, **kwargs):
        calls.append((state_value, stages, kwargs))
        return "codex", "proven producer"
    monkeypatch.setattr(work, "_producer_vendor", producer)
    assert_native_claim(fixture, marker, stage, vendor="claude", staffing="qualified")
    expected_stages = work.RESUME_SOURCE_STAGES["build"] if stage == "use" else frozenset({"artifact"})
    expected_kwargs = {"revision": SHA, "source_root": fixture.holder_root} if stage == "use" else {}
    expected_kwargs["completed_no_later_than"] = "2026-09-20T10:00:00+00:00"
    assert calls and all(call == (fixture, expected_stages, expected_kwargs) for call in calls)


def test_native_floor_declaration_does_not_acquire_a_seat_judgment(tmp_path, monkeypatch):
    fixture = state(AFFIRMED, FLOOR, pr=True)
    fixture.record_root = tmp_path / "dispatches"
    fixture.issue_comments[-1]["created_at"] = "2026-09-20T11:00:00Z"
    output = native_bundle(fixture.record_root, monkeypatch, stage="floor", vendor="codex")
    run_path = work.records.sidecar(output, ".run.json")
    run = json.loads(run_path.read_bytes())
    run["revision_after"] = SHA
    run_path.write_bytes(work.records.json_bytes(run))
    monkeypatch.setattr(work, "_producer_vendor", lambda *_args, **_kwargs: pytest.fail("floor is not a judging seat"))
    marker = fixture.raw_markers[-1]
    lawful, invalid = work.validate_marker_claims(fixture)
    assert marker in lawful, invalid
    declaration = work._marker_declaration(fixture, marker, "floor")
    assert declaration["status"] == "declared"
    assert declaration["staffing_status"] == "unknown"
    assert declaration["same_vendor_reason"] is None


@pytest.mark.parametrize("merge", [False, True])
def test_use_producer_vendor_accepts_later_commit_or_merge_descendant(tmp_path, merge):
    source = repository(tmp_path, "source")
    if merge:
        base_branch = git(source, "symbolic-ref", "--short", "HEAD").stdout.decode().strip()
        git(source, "switch", "-c", "builder")
    (source / "built.txt").write_bytes(b"built\n")
    git(source, "add", "built.txt")
    git(source, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "builder result")
    producer = git(source, "rev-parse", "HEAD").stdout.decode().strip()
    if merge:
        git(source, "switch", base_branch)
    (source / "later.txt").write_bytes(b"later\n")
    git(source, "add", "later.txt")
    git(source, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "later source")
    unrelated = git(source, "rev-parse", "HEAD").stdout.decode().strip()
    if merge:
        git(source, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
            "merge", "--no-ff", "builder", "-m", "landed merge")
    tree_revision = git(source, "rev-parse", "HEAD").stdout.decode().strip()

    fixture = state(AFFIRMED, pr=True)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root)
    run_path = fixture.record_root / "build" / "result.md.run.json"
    run = json.loads(run_path.read_bytes())
    run["revision_after"] = producer
    run_path.write_bytes(json.dumps(run).encode())

    vendor, path = work._producer_vendor(
        fixture, work.RESUME_SOURCE_STAGES["build"],
        revision=tree_revision, source_root=source,
    )
    assert vendor == "codex"
    assert path == str(run_path)
    if merge:
        with pytest.raises(work.WorkError, match="no implementation bundle proves"):
            work._producer_vendor(
                fixture, work.RESUME_SOURCE_STAGES["build"],
                revision=unrelated, source_root=source,
            )


def test_use_producer_vendor_follows_a_squash_merge_through_the_pr_head(tmp_path):
    source = repository(tmp_path, "source")
    base_branch = git(source, "symbolic-ref", "--short", "HEAD").stdout.decode().strip()
    git(source, "switch", "-c", "builder")
    (source / "built.txt").write_bytes(b"built\n")
    git(source, "add", "built.txt")
    git(source, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "builder result")
    producer = git(source, "rev-parse", "HEAD").stdout.decode().strip()
    (source / "later.txt").write_bytes(b"later\n")
    git(source, "add", "later.txt")
    git(source, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "PR head")
    pr_head = git(source, "rev-parse", "HEAD").stdout.decode().strip()
    git(source, "switch", base_branch)
    git(source, "merge", "--squash", "builder")
    git(source, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "landed squash")
    merge_commit = git(source, "rev-parse", "HEAD").stdout.decode().strip()
    (source / "subsequent.txt").write_bytes(b"later source\n")
    git(source, "add", "subsequent.txt")
    git(source, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "later source")
    tree_revision = git(source, "rev-parse", "HEAD").stdout.decode().strip()

    fixture = state(AFFIRMED, pr=True)
    fixture.pr["head"]["sha"] = pr_head
    fixture.pr["merge_commit_sha"] = merge_commit
    fixture.pr["merged_at"] = "2026-09-29T12:00:00Z"
    fixture.merged_pr = fixture.pr
    fixture.pr = None
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root)
    run_path = fixture.record_root / "build" / "result.md.run.json"
    run = json.loads(run_path.read_bytes())
    run["revision_after"] = producer
    run_path.write_bytes(json.dumps(run).encode())

    assert work._producer_vendor(
        fixture, work.RESUME_SOURCE_STAGES["build"],
        revision=tree_revision, source_root=source,
    ) == ("codex", str(run_path))


def test_use_producer_vendor_stays_with_its_pull_request_branch(tmp_path):
    source = repository(tmp_path, "source")
    producer = git(source, "rev-parse", "HEAD").stdout.decode().strip()
    (source / "later.txt").write_bytes(b"later\n")
    git(source, "add", "later.txt")
    git(source, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "later source")
    tree_revision = git(source, "rev-parse", "HEAD").stdout.decode().strip()
    fixture = state(AFFIRMED, pr=True)
    fixture.pr["head"]["ref"] = "tradecraft/current"
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root, name="current.md")
    dispatch_bundle(fixture.record_root, name="other.md",
                    completed_at="2026-09-20T11:00:00+00:00")
    for name, branch, vendor in (
            ("current.md", "tradecraft/current", "codex"),
            ("other.md", "tradecraft/other", "claude")):
        request_path = fixture.record_root / "build" / f"{name}.request.json"
        run_path = fixture.record_root / "build" / f"{name}.run.json"
        request = json.loads(request_path.read_bytes())
        request["lineage_branch"] = branch
        request["requested"]["vendor"] = vendor
        request_path.write_bytes(json.dumps(request).encode())
        run = json.loads(run_path.read_bytes())
        run["revision_after"] = producer
        run["actual_vendor"] = vendor
        run_path.write_bytes(json.dumps(run).encode())

    assert work._producer_vendor(
        fixture, work.RESUME_SOURCE_STAGES["build"],
        revision=tree_revision, source_root=source,
    ) == ("codex", str(fixture.record_root / "build" / "current.md.run.json"))


def test_bundle_backed_builder_marker_must_match_the_observed_session(tmp_path):
    marker = f"<!-- tradecraft:builder-session:v1 session={SESSION} -->"
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, marker)
    fixture.issue_comments[2]["created_at"] = "2026-09-20T09:00:00Z"
    fixture.issue_comments[3]["created_at"] = "2026-09-20T09:30:00Z"
    fixture.issue_comments[-1]["created_at"] = "2026-09-20T11:00:00Z"
    fixture.record_root = tmp_path / "dispatches"
    cold = fixture.record_root / "cold-seat"
    cold.mkdir(parents=True)
    (cold / "result.md.request.json").write_bytes(json.dumps({
        "schema_version": 2, "work": "example/product#12", "stage": "cold-seat",
        "producer_version": "0.189.0",
    }).encode())
    (cold / "result.md.run.json").write_bytes(json.dumps({
        "schema_version": 2, "outcome": "success",
        "completed_at": "2026-09-20T08:00:00+00:00", "staffing_status": "qualified",
        "staffing_qualification": {"same_vendor_reason": None}, "attempts": [],
    }).encode())
    dispatch_bundle(fixture.record_root, completed_at="2026-09-20T10:00:00+00:00")
    assert work.decide(fixture, RULES).stage == "open-pull-request"

    fixture.issue_comments[-1]["body"] = (
        f"<!-- tradecraft:builder-session:v1 session={OTHER_SESSION} -->"
    )
    decision = work.decide(fixture, RULES)
    assert decision.stage == "build"
    assert any("disagrees" in item["reason"] for item in decision.invalid_markers)


def test_proof_marks_missing_bundle_unverifiable_instead_of_copying_qualified(tmp_path):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE, pr=True)
    fixture.record_root = tmp_path / "missing-dispatches"
    fixture.policy_sources = {
        "work_configuration": {
            "repository": fixture.repo, "path": ".tradecraft/work.json",
            "revision": SHA, "sha256": "1" * 64,
        },
        "use_rules": {
            "repository": fixture.repo, "path": POLICY_PATH,
            "revision": SHA, "sha256": "2" * 64,
        },
    }
    work.prepare_use_evidence(fixture, AncestryTransport(SHA, SHA, {}), RULES)

    composed = work.compose_proof(fixture, RULES)
    declarations = {item["stage"]: item for item in composed["declarations"]}
    assert declarations["floor"]["status"] == "unverifiable"
    assert declarations["use"]["status"] == "unverifiable"
    assert declarations["use"]["staffing_status"] is None
    assert "no matching successful dispatch bundle" in declarations["use"]["reason"]


def test_mechanical_proof_is_generated_from_the_affirmed_comment_even_for_use_paths(tmp_path):
    fixture = state(MECHANICAL, FLOOR, pr=True, paths=["lib/runtime.py"])
    fixture.issue_comments[0].update({
        "id": 41,
        "html_url": "https://github.example/issues/12#issuecomment-41",
        "created_at": "2026-09-23T12:00:00Z",
    })
    fixture.record_root = tmp_path / "dispatches"
    fixture.policy_sources = {
        "work_configuration": {
            "repository": fixture.repo, "path": ".tradecraft/work.json",
            "revision": SHA, "sha256": "1" * 64,
        },
        "use_rules": {
            "repository": fixture.repo, "path": POLICY_PATH,
            "revision": SHA, "sha256": "2" * 64,
        },
    }
    work.validate_marker_claims(fixture)

    composed = work.compose_proof(fixture, RULES)

    assert composed["use"] == {
        "required": False,
        "classification": "not-required",
        "evidence_head": SHA,
        "applicability": "generated",
        "source": {
            "kind": "issue-comment", "repository": "example/product", "id": 41,
            "url": "https://github.example/issues/12#issuecomment-41",
            "author": PRODUCER, "timestamp": "2026-09-23T12:00:00Z",
            "revision": None,
        },
        "intervening_commits": [],
        "reason": work.MECHANICAL_USE_REASON,
    }
    assert all(item["stage"] != "use" for item in composed["declarations"])


def test_non_mechanical_generated_proof_has_no_affirmed_source(tmp_path):
    fixture = state(AFFIRMED, FLOOR, pr=True, paths=["README.md"])
    fixture.issue_comments[0].update({
        "id": 42,
        "html_url": "https://github.example/issues/12#issuecomment-42",
        "created_at": "2026-09-23T12:01:00Z",
    })
    fixture.record_root = tmp_path / "dispatches"
    fixture.policy_sources = {
        "work_configuration": {
            "repository": fixture.repo, "path": ".tradecraft/work.json",
            "revision": SHA, "sha256": "1" * 64,
        },
        "use_rules": {
            "repository": fixture.repo, "path": POLICY_PATH,
            "revision": SHA, "sha256": "2" * 64,
        },
    }
    work.validate_marker_claims(fixture)

    composed = work.compose_proof(fixture, RULES)

    assert composed["use"]["required"] is False
    assert composed["use"]["source"] is None
    assert composed["use"]["reason"] == work.PATH_NO_USE_REASON


def test_mechanical_readiness_without_generated_no_use_is_accepted():
    fixture = state(MECHANICAL, FLOOR, pr=True)
    work.validate_marker_claims(fixture)

    assert work._ready_evidence_error(fixture, RULES) is None


def test_mechanical_readiness_requires_generated_no_use_not_a_use_bundle():
    fixture = state(
        MECHANICAL, FLOOR,
        f"<!-- tradecraft:no-use:v1 head={SHA} -->\nUse: not required - mechanical.",
        pr=True,
    )
    work.validate_marker_claims(fixture)

    assert work._ready_evidence_error(fixture, RULES) is None


@pytest.mark.parametrize(("brief", "paths", "expected_reason"), [
    (MECHANICAL, ["lib/runtime.py"], work.MECHANICAL_USE_REASON),
    (AFFIRMED, ["README.md"], work.PATH_NO_USE_REASON),
])
def test_execute_proof_records_lane_or_path_reason_without_a_compatibility_line(
        tmp_path, monkeypatch, capsys, brief, paths, expected_reason):
    root = policy_repository(tmp_path)
    fixture = state(brief, FLOOR, pr=True, paths=paths)
    fixture.issue_comments[0].update({
        "id": 41,
        "html_url": "https://github.example/issues/12#issuecomment-41",
        "created_at": "2026-09-23T12:00:00Z",
    })
    fixture.record_root = tmp_path / "dispatches"
    work.validate_marker_claims(fixture)
    published = []

    class CurrentHeadTransport:
        def get(self, endpoint, *, paginate=False):
            if endpoint == "repos/example/product/pulls/7":
                assert paginate is False
                return fixture.pr
            return FakeTransport({}).get(endpoint, paginate=paginate)

    monkeypatch.setattr(work, "read_state", lambda *_args, **_kwargs: fixture)
    monkeypatch.setattr(work, "prepare_use_evidence", lambda *_args: None)
    monkeypatch.setattr(
        work, "_publish_proof_comment",
        lambda _transport, _state, body, _head: (
            published.append(body) or {"action": "created", "id": 91, "url": "fixture"}
        ),
    )
    monkeypatch.setattr(work, "_rerun_gate_evaluations", lambda *_args: [])

    assert work._execute_proof(
        CurrentHeadTransport(), fixture, root, RULES, root / ".github" / "change-proof.json",
        None, None,
    ) == 0
    capsys.readouterr()

    assert len(published) == 1
    assert work._proof_payload(published[0])["use"]["reason"] == expected_reason
    assert "tradecraft:no-use:" not in published[0]


@pytest.mark.parametrize(("override", "invalid_override"), [
    ("<!-- tradecraft:model-override:v1 ordinary_seat=claude:claude-owner:high -->", False),
    ("<!-- tradecraft:model-override:v1 mystery=claude:claude-owner:high -->", True),
])
def test_proof_does_not_credit_no_output_or_model_override_claims(
        tmp_path, override, invalid_override):
    fixture = state(AFFIRMED, FLOOR, override, pr=True, paths=["README.md"])
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root, stage="floor", outcome="completed_no_output")
    fixture.policy_sources = {
        "work_configuration": {
            "repository": fixture.repo, "path": ".tradecraft/work.json",
            "revision": SHA, "sha256": "1" * 64,
        },
        "use_rules": {
            "repository": fixture.repo, "path": POLICY_PATH,
            "revision": SHA, "sha256": "2" * 64,
        },
    }
    work.validate_marker_claims(fixture)

    composed = work.compose_proof(fixture, RULES)
    declarations = {item["stage"]: item for item in composed["declarations"]}
    diagnostic_messages = [item["message"] for item in composed["diagnostics"]]

    assert declarations["floor"]["status"] == "unverifiable"
    assert declarations["floor"]["dispatch_id"] is None
    assert all(item["stage"] != "model-override" for item in composed["declarations"])
    assert any(message.startswith("floor marker:") for message in diagnostic_messages)
    assert any(message.startswith("model-override marker:")
               for message in diagnostic_messages) is invalid_override


class ProofCommentTransport:
    def __init__(self, comments=()):
        self.comments = list(comments)
        self.mutations = []

    def get(self, endpoint, *, paginate=False):
        if endpoint == "user":
            return {"login": PRODUCER}
        if endpoint.endswith("/issues/7/comments"):
            return self.comments
        raise KeyError(endpoint)

    def post(self, endpoint, payload):
        self.mutations.append(("POST", endpoint))
        item = {
            "id": 90 + len(self.comments), "body": payload["body"],
            "html_url": "https://github.example/proof", "user": {"login": PRODUCER},
        }
        self.comments.append(item)
        return item

    def patch(self, endpoint, payload):
        self.mutations.append(("PATCH", endpoint))
        identity = int(endpoint.rsplit("/", 1)[1])
        item = next(record for record in self.comments if record["id"] == identity)
        item["body"] = payload["body"]
        return item


def test_proof_publication_creates_once_and_is_idempotent():
    fixture = state(AFFIRMED, pr=True)
    body = f"<!-- tradecraft:proof:v1 head={SHA} -->\nproof\n"
    transport = ProofCommentTransport()

    first = work._publish_proof_comment(transport, fixture, body, SHA)
    fixture.pr_comments = transport.comments
    second = work._publish_proof_comment(transport, fixture, body, SHA)

    assert first["action"] == "created"
    assert second["action"] == "unchanged"
    assert [method for method, _endpoint in transport.mutations] == ["POST"]


def test_proof_publication_refuses_competing_authorized_documents():
    comments = [
        {"id": 1, "body": f"<!-- tradecraft:proof:v1 head={SHA} -->\none",
         "user": {"login": PRODUCER}},
        {"id": 2, "body": f"<!-- tradecraft:proof:v1 head={SHA} -->\ntwo",
         "user": {"login": PRODUCER}},
    ]
    fixture = state(AFFIRMED, pr=True)
    fixture.pr_comments = comments
    with pytest.raises(work.WorkError, match="conflicting authorized proof"):
        work._publish_proof_comment(
            ProofCommentTransport(comments), fixture, comments[0]["body"], SHA
        )


@pytest.mark.parametrize("autocrlf", ["true", "false"])
def test_policy_snapshot_hashes_committed_blobs_across_checkout_line_endings(
        tmp_path, autocrlf):
    root = policy_repository(tmp_path, f"policy-{autocrlf}", autocrlf=autocrlf)

    snapshot = work._capture_policy_snapshot(
        root, "example/product", root / ".github" / "change-proof.json",
        enforce_clean=True,
    )

    for name, relative in snapshot.paths.items():
        expected = git(root, "show", f"HEAD:{relative}").stdout
        assert snapshot.blobs[name] == expected
        assert snapshot.sources[name]["sha256"] == hashlib.sha256(expected).hexdigest()
    assert git(root, "status", "--porcelain").stdout == b""


def test_policy_snapshot_preserves_committed_crlf_bytes(tmp_path):
    root = policy_repository(tmp_path, crlf=True)
    snapshot = work._capture_policy_snapshot(
        root, "example/product", root / ".github" / "change-proof.json",
        enforce_clean=True,
    )
    committed = git(root, "show", f"HEAD:{POLICY_PATH}").stdout
    assert b"\r\n" in committed
    assert snapshot.blobs["use_rules"] == committed
    assert snapshot.sources["use_rules"]["sha256"] == hashlib.sha256(committed).hexdigest()


@pytest.mark.parametrize("autocrlf", ["true", "false"])
def test_default_proof_names_and_hashes_committed_repository_policy(
        tmp_path, monkeypatch, capsys, autocrlf):
    root = policy_repository(tmp_path, autocrlf=autocrlf)
    fixture = state(AFFIRMED, pr=True)
    fixture.record_root = tmp_path / "dispatches"
    published = []

    class CurrentHeadTransport:
        def get(self, endpoint, *, paginate=False):
            if endpoint != "repos/example/product/pulls/7":
                return FakeTransport({}).get(endpoint, paginate=paginate)
            assert paginate is False
            return fixture.pr

    monkeypatch.setattr(work, "read_state", lambda *_args, **_kwargs: fixture)
    monkeypatch.setattr(
        work, "_publish_proof_comment",
        lambda _transport, _state, body, _head: (
            published.append(body) or {"action": "created", "id": 91, "url": "fixture"}
        ),
    )
    args = work.parser().parse_args([
        "run", "proof", "--repo", fixture.repo, "--issue", "12", "--root", str(root),
    ])

    assert work.run(args, transport=CurrentHeadTransport()) == 0
    assert json.loads(capsys.readouterr().out)["stage"] == "proof"
    assert len(published) == 1
    composed = json.loads(published[0].split("```json\n", 1)[1].split("\n```", 1)[0])
    committed = git(root, "show", f"HEAD:{POLICY_PATH}").stdout
    revision = git(root, "rev-parse", "HEAD").stdout.decode().strip()
    assert composed["policy"]["use_rules"] == {
        "repository": fixture.repo, "path": POLICY_PATH, "revision": revision,
        "sha256": hashlib.sha256(committed).hexdigest(),
    }
    assert composed["use"]["required"] is True
    if autocrlf == "true":
        assert (root / POLICY_PATH).read_bytes() != committed


def _dirty_policy(root, condition):
    target = root / ".github" / "change-proof.json"
    if condition == "unstaged":
        target.write_bytes(USE_RULES_BYTES + b" ")
        return POLICY_PATH
    if condition == "staged":
        target.write_bytes(USE_RULES_BYTES + b" ")
        git(root, "add", POLICY_PATH)
        return POLICY_PATH
    if condition == "staged-restored":
        target.write_bytes(USE_RULES_BYTES + b" ")
        git(root, "add", POLICY_PATH)
        target.write_bytes(USE_RULES_BYTES)
        return POLICY_PATH
    if condition == "deleted":
        target.unlink()
        return POLICY_PATH
    if condition == "renamed":
        git(root, "mv", POLICY_PATH, RENAMED_POLICY_PATH)
        return POLICY_PATH
    if condition == "conflicted":
        branch = git(root, "branch", "--show-current").stdout.decode().strip()
        git(root, "checkout", "-b", "policy-side")
        target.write_bytes(b"side\n")
        git(root, "add", POLICY_PATH)
        git(
            root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
            "commit", "-m", "side",
        )
        git(root, "checkout", branch)
        target.write_bytes(b"base\n")
        git(root, "add", POLICY_PATH)
        git(
            root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
            "commit", "-m", "base",
        )
        merge = git(
            root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
            "merge", "--no-edit", "policy-side", check=False,
        )
        assert merge.returncode != 0
        assert git(
            root, "ls-files", "-u", "--", POLICY_PATH
        ).stdout, (merge.stdout + merge.stderr).decode(errors="replace")
        return POLICY_PATH
    raise AssertionError(condition)


@pytest.mark.parametrize(
    "condition",
    ["unstaged", "staged", "staged-restored", "deleted", "renamed", "conflicted"],
)
def test_dirty_tracked_policy_refuses_proof_before_any_github_request(
        tmp_path, condition):
    root = policy_repository(tmp_path, f"dirty-{condition}")
    relative = _dirty_policy(root, condition)

    class NoGitHub:
        def __init__(self):
            self.calls = []

        def get(self, endpoint, *, paginate=False):
            self.calls.append((endpoint, paginate))
            raise AssertionError("proof reached GitHub before policy refusal")

    transport = NoGitHub()
    args = work.parser().parse_args([
        "run", "proof", "--repo", "example/product", "--issue", "3",
        "--root", str(root),
    ])
    refusal = (
        "change-proof policy is missing" if condition in {"deleted", "renamed"}
        else "commit or revert"
    )
    with pytest.raises(work.WorkError, match=refusal) as raised:
        work.run(args, transport=transport)
    assert relative in str(raised.value).replace("\\", "/")
    assert transport.calls == []


@pytest.mark.parametrize("policy_name", ["work_configuration", "use_rules"])
def test_untracked_policy_refuses_proof_before_any_github_request(tmp_path, policy_name):
    root = policy_repository(
        tmp_path, f"untracked-{policy_name}", work_configuration=policy_name != "work_configuration"
    )
    if policy_name == "work_configuration":
        target = root / ".tradecraft" / "work.json"
        target.write_bytes(WORK_CONFIG_BYTES)
    else:
        target = root / ".github" / "change-proof.json"
        git(root, "rm", POLICY_PATH)
        git(
            root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
            "commit", "-m", "remove use policy",
        )
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(USE_RULES_BYTES)

    class NoGitHub:
        def get(self, endpoint, *, paginate=False):
            raise AssertionError("proof reached GitHub before policy refusal")

    with pytest.raises(work.WorkError, match="commit or revert") as raised:
        work._execute_proof(
            NoGitHub(), state(pr=True), root, RULES, root / ".github" / "change-proof.json",
            None, None,
        )
    assert target.relative_to(root).as_posix() in str(raised.value)


def test_gitignored_policy_refuses_proof_before_any_github_request(tmp_path):
    root = policy_repository(tmp_path, "ignored-work-policy", work_configuration=False)
    (root / ".gitignore").write_text(".tradecraft/work.json\n")
    git(root, "add", ".gitignore")
    git(
        root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "ignore local work config",
    )
    target = root / ".tradecraft" / "work.json"
    target.write_bytes(WORK_CONFIG_BYTES)

    class NoGitHub:
        def get(self, endpoint, *, paginate=False):
            raise AssertionError("proof reached GitHub before policy refusal")

    with pytest.raises(work.WorkError, match="commit or revert") as raised:
        work._execute_proof(
            NoGitHub(), state(pr=True), root, RULES, root / ".github" / "change-proof.json",
            None, None,
        )
    assert ".tradecraft/work.json" in str(raised.value)


def test_absent_optional_work_configuration_keeps_unavailable_source(tmp_path):
    root = policy_repository(tmp_path, work_configuration=False)
    snapshot = work._capture_policy_snapshot(
        root, "example/product", root / ".github" / "change-proof.json",
        enforce_clean=True,
    )
    assert snapshot.blobs["work_configuration"] is None
    assert snapshot.sources["work_configuration"] == {
        "repository": "example/product", "path": ".tradecraft/work.json",
        "revision": snapshot.revision, "sha256": "unavailable",
    }
    assert work._work_config_bytes(None, ".tradecraft/work.json") == work.WorkConfig()


def test_policy_snapshot_ignores_unrelated_dirty_files_and_refuses_outside_policy(
        tmp_path):
    root = policy_repository(tmp_path)
    (root / "unrelated.txt").write_bytes(b"dirty\n")
    snapshot = work._capture_policy_snapshot(
        root, "example/product", root / ".github" / "change-proof.json",
        enforce_clean=True,
    )
    assert snapshot.problems == ()

    outside = tmp_path / "outside-rules.json"
    outside.write_bytes(USE_RULES_BYTES)
    with pytest.raises(work.WorkError, match="outside the holder checkout"):
        work._capture_policy_snapshot(
            root, "example/product", outside, enforce_clean=True
        )


def test_run_refuses_root_below_the_repository_top_level(tmp_path):
    root = policy_repository(tmp_path)
    nested = root / "nested"
    nested.mkdir()
    args = work.parser().parse_args([
        "--repo", "example/product", "--issue", "3", "--root", str(nested),
        "--use-rules", str(root / ".github" / "change-proof.json"),
    ])

    with pytest.raises(work.WorkError, match="repository top level"):
        work.run(args, transport=object())


def test_ordinary_read_uses_worktree_policy_while_reporting_dirtiness(
        tmp_path, monkeypatch, capsys):
    root = policy_repository(tmp_path)
    worktree_rules = {
        "schema_version": 1,
        "rules": [{
            "name": "worktree", "include": ["/".join(("docs", "**"))], "exclude": [],
        }],
    }
    (root / ".github" / "change-proof.json").write_text(json.dumps(worktree_rules))
    args = work.parser().parse_args([
        "--repo", "example/product", "--issue", "3", "--root", str(root),
    ])
    observed = {}

    class MinimalTransport:
        def closing_pull_requests(self, query, variables):
            return closing_page([])

        def get(self, endpoint, *, paginate=False):
            if endpoint.endswith("/comments") or endpoint.endswith("/timeline?per_page=100"):
                return []
            return {"number": 3, "state": "open", "body": "", "labels": [],
                    "user": {"login": PRODUCER}}

    original_decide = work.decide

    def capturing_decide(fixture, rules):
        observed["rules"] = rules
        observed["diagnostics"] = fixture.collection_diagnostics
        return original_decide(fixture, rules)

    monkeypatch.setattr(work, "decide", capturing_decide)
    assert work.run(args, transport=MinimalTransport()) == 0
    capsys.readouterr()
    assert observed["rules"] == worktree_rules
    assert any(item["code"] == "policy-uncommitted"
               for item in observed["diagnostics"])


@pytest.mark.parametrize("ignored", [False, True])
def test_ordinary_read_keeps_uncommitted_work_configuration(ignored, tmp_path, monkeypatch,
                                                            capsys):
    root = policy_repository(tmp_path, work_configuration=False)
    if ignored:
        (root / ".gitignore").write_text(".tradecraft/work.json\n")
        git(root, "add", ".gitignore")
        git(
            root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
            "commit", "-m", "ignore local work config",
        )
    local_config = {
        "schema_version": 1,
        "product_repositories": ["example/product"],
        "connected_reviewers": [],
        "marker_producers": ["local-holder"],
    }
    (root / ".tradecraft" / "work.json").write_text(json.dumps(local_config))
    captured = {}

    def read_state(_transport, repo, issue, config):
        captured["config"] = config
        fixture = work.WorkState(
            repo, issue,
            {"number": issue, "state": "open", "body": "", "labels": [],
             "user": {"login": "local-holder"}},
            config=config,
        )
        captured["state"] = fixture
        return fixture

    monkeypatch.setattr(work, "read_state", read_state)
    args = work.parser().parse_args([
        "--repo", "example/product", "--issue", "3", "--root", str(root),
    ])

    assert work.run(args, transport=object()) == 0
    capsys.readouterr()
    assert captured["config"].marker_producers == frozenset({"local-holder"})
    assert any(item["code"] == "policy-uncommitted"
               for item in captured["state"].collection_diagnostics)


def test_dirty_use_policy_does_not_change_proof_freshness_composition(
        tmp_path, monkeypatch, capsys):
    root = policy_repository(tmp_path)
    fixture = state(FLOOR, USE, pr=True)
    snapshot = work._capture_policy_snapshot(
        root, "example/product", root / ".github" / "change-proof.json",
        enforce_clean=True,
    )
    fixture.record_root = work.records.default_record_root().expanduser().resolve()
    fixture.policy_sources = snapshot.sources
    committed_rules = json.loads(USE_RULES_BYTES)
    work.prepare_use_evidence(fixture, object(), committed_rules)
    assert fixture.applicable_use is not None
    current = work.compose_proof(fixture, committed_rules)
    fixture.pr_comments.append({
        "id": 71,
        "body": work.proof_document.document(current),
        "user": {"login": PRODUCER},
    })
    worktree_rules = {
        "schema_version": 1,
        "rules": [{
            "name": "worktree", "include": ["/".join(("docs", "**"))], "exclude": [],
        }],
    }
    (root / ".github" / "change-proof.json").write_text(json.dumps(worktree_rules))

    monkeypatch.setattr(work, "read_state", lambda *_args, **_kwargs: fixture)
    args = work.parser().parse_args([
        "--repo", "example/product", "--issue", "3", "--root", str(root),
    ])

    assert work.run(args, transport=object()) == 0
    capsys.readouterr()
    assert fixture.proof_current is True
    assert fixture.applicable_use is None
    assert any(item["code"] == "policy-uncommitted"
               for item in fixture.collection_diagnostics)


def test_policy_change_between_composition_and_publication_refuses_before_write(
        tmp_path, monkeypatch):
    root = policy_repository(tmp_path)
    fixture = state(pr=True)
    published = []

    monkeypatch.setattr(work, "read_state", lambda *_args, **_kwargs: fixture)
    monkeypatch.setattr(work, "prepare_use_evidence", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(work, "compose_proof", lambda *_args, **_kwargs: {
        "identity": {"head": SHA, "pull_request": 7},
        "use": {"required": True},
    })
    monkeypatch.setattr(work.proof_document, "document", lambda *_args, **_kwargs: "proof")
    monkeypatch.setattr(
        work, "_publish_proof_comment",
        lambda *_args, **_kwargs: published.append(True),
    )

    class RacingTransport:
        def get(self, endpoint, *, paginate=False):
            if endpoint != "repos/example/product/pulls/7":
                return FakeTransport({}).get(endpoint, paginate=paginate)
            (root / POLICY_PATH).write_bytes(USE_RULES_BYTES + b" ")
            return fixture.pr

    with pytest.raises(work.WorkError, match="commit or revert"):
        work._execute_proof(
            RacingTransport(), fixture, root, RULES, root / ".github" / "change-proof.json",
            None, None,
        )
    assert published == []


def test_policy_change_during_publication_reports_the_posted_earlier_state(
        tmp_path, monkeypatch):
    root = policy_repository(tmp_path)
    fixture = state(pr=True)
    published = []

    monkeypatch.setattr(work, "read_state", lambda *_args, **_kwargs: fixture)
    monkeypatch.setattr(work, "prepare_use_evidence", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(work, "compose_proof", lambda *_args, **_kwargs: {
        "identity": {"head": SHA, "pull_request": 7},
        "use": {"required": True},
    })
    monkeypatch.setattr(work.proof_document, "document", lambda *_args, **_kwargs: "proof")

    def publish(*_args, **_kwargs):
        published.append(True)
        (root / ".github" / "change-proof.json").write_bytes(USE_RULES_BYTES + b" ")
        return {"action": "created", "id": 1, "url": "https://example.test/proof"}

    monkeypatch.setattr(work, "_publish_proof_comment", publish)

    class RacingTransport:
        def get(self, endpoint, *, paginate=False):
            if endpoint != "repos/example/product/pulls/7":
                return FakeTransport({}).get(endpoint, paginate=paginate)
            return fixture.pr

    with pytest.raises(work.WorkError, match="posted for the earlier policy state") as raised:
        work._execute_proof(
            RacingTransport(), fixture, root, RULES, root / ".github" / "change-proof.json",
            None, None,
        )
    assert "completion is not current" in str(raised.value)
    assert "before publication" not in str(raised.value)
    assert published == [True]


def test_version_refusal_happens_before_any_stage_side_effect(tmp_path, monkeypatch, capsys):
    fixture = state(AFFIRMED)
    monkeypatch.setattr(work.records, "producer_version", lambda: "0.150.0")
    monkeypatch.setattr(
        work, "_dispatch_root",
        lambda *_args, **_kwargs: pytest.fail("unsafe version must not resolve or create a root"),
    )
    decision = work.Decision("build", True, "fresh", "holder-named-stage")
    assert work.execute_stage(fixture, decision, tmp_path, None, "holder", floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "unsafe-running-version-for-build"
    assert "stage=build" in report["detail"]
    assert "found=0.150.0" in report["detail"]
    assert "required=0.152.0" in report["detail"]
    assert "mechanism=" in report["detail"]


@pytest.mark.parametrize(("stage", "mechanism"), [
    ("artifact", "explicit launch settings"),
    ("cold-seat", "explicit launch settings"),
    ("build", "explicit launch settings"),
    ("floor", "explicit launch settings"),
    ("use", "landed consumer-tree use"),
    ("review-disposition", "explicit launch settings"),
])
def test_truthful_entrance_launches_require_0_154_before_side_effects(
        tmp_path, monkeypatch, capsys, stage, mechanism):
    monkeypatch.setattr(work.records, "producer_version", lambda: "0.153.0")
    monkeypatch.setattr(
        work, "_dispatch_root",
        lambda *_args, **_kwargs: pytest.fail("unsafe version must refuse before root access"),
    )
    decision = work.Decision(stage, True, "fresh", "holder-named-stage")

    fixture = state(AFFIRMED, ARTIFACT) if stage == "cold-seat" else state(AFFIRMED)
    if stage == "cold-seat":
        fixture.issue_comments[1]["id"] = 20
    assert work.execute_stage(fixture, decision, tmp_path, None, "holder", floor_command="python fixture-check.py") == 0

    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == f"unsafe-running-version-for-{stage}"
    assert "required=0.154.0" in report["detail"]
    assert f"mechanism={mechanism}" in report["detail"]


def test_unstamped_resume_bundle_is_refused_without_marker_fallback(
        tmp_path, monkeypatch, capsys):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="floor")
    request = store / "floor" / "result.md.request.json"
    value = json.loads(request.read_bytes())
    value.pop("producer_version")
    request.write_bytes(json.dumps(value).encode())
    fixture = state(
        AFFIRMED, f"<!-- tradecraft:builder-session:v1 session={OTHER_SESSION} -->", pr=True
    )
    fixture.record_root = store
    monkeypatch.setattr(
        work, "_dispatch_root",
        lambda *_args, **_kwargs: pytest.fail("unstamped bundle must refuse before root access"),
    )
    decision = work.Decision("floor", True, "resume", "holder-named-stage")
    assert work.execute_stage(fixture, decision, tmp_path, None, "holder", floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "unsafe-source-version-for-floor"
    assert "found=missing" in report["detail"]


def test_unsupported_matching_bundle_schema_refuses_before_marker_fallback(
        tmp_path, monkeypatch, capsys):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="floor", request_schema=1)
    fixture = state(
        AFFIRMED, f"<!-- tradecraft:builder-session:v1 session={OTHER_SESSION} -->", pr=True
    )
    fixture.record_root = store
    monkeypatch.setattr(
        work, "_dispatch_root",
        lambda *_args, **_kwargs: pytest.fail("unsupported bundle schema must refuse first"),
    )

    decision = work.Decision("floor", True, "resume", "holder-named-stage")
    assert work.execute_stage(fixture, decision, tmp_path, None, "holder", floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "resume-bundle-invalid-for-floor"
    assert "unsupported request schema" in report["detail"]


def test_resume_version_check_uses_the_bundle_that_supplies_the_session(
        tmp_path, monkeypatch, capsys):
    store = tmp_path / "dispatches"
    dispatch_bundle(
        store, stage="floor", name="older", producer_version="0.148.0",
        completed_at="2026-09-20T10:00:00+00:00",
    )
    dispatch_bundle(
        store, stage="floor", name="newer", session=None,
        completed_at="2026-09-20T11:00:00+00:00",
    )
    fixture = state(
        AFFIRMED, f"<!-- tradecraft:builder-session:v1 session={OTHER_SESSION} -->", pr=True
    )
    fixture.record_root = store
    monkeypatch.setattr(
        work, "_dispatch_root",
        lambda *_args, **_kwargs: pytest.fail("unsafe selected bundle must refuse first"),
    )

    decision = work.Decision("floor", True, "resume", "holder-named-stage")
    assert work.execute_stage(fixture, decision, tmp_path, None, "holder", floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "unsafe-source-version-for-floor"
    assert "found=0.148.0" in report["detail"]


def test_matching_bundles_without_a_session_refuse_instead_of_falling_back(
        tmp_path, monkeypatch, capsys):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="floor", session=None)
    fixture = state(
        AFFIRMED, f"<!-- tradecraft:builder-session:v1 session={SESSION} -->", pr=True
    )
    fixture.record_root = store
    monkeypatch.setattr(
        work, "_dispatch_root",
        lambda *_args, **_kwargs: pytest.fail("sessionless bundle must block marker fallback"),
    )

    decision = work.Decision("floor", True, "resume", "holder-named-stage")
    assert work.execute_stage(fixture, decision, tmp_path, None, "holder", floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "resume-bundle-invalid-for-floor"
    assert "no valid session" in report["detail"]


@pytest.mark.parametrize(("running", "fragment"), [
    ("0.152.0-rc.1", "required=0.152.0"),
    ("1.0.0", "incompatible major"),
])
def test_running_version_preserves_semver_boundaries_before_side_effects(
        tmp_path, monkeypatch, capsys, running, fragment):
    monkeypatch.setattr(work.records, "producer_version", lambda: running)
    monkeypatch.setattr(
        work, "_dispatch_root",
        lambda *_args, **_kwargs: pytest.fail("unsafe version must refuse before root access"),
    )
    decision = work.Decision("build", True, "fresh", "holder-named-stage")
    assert work.execute_stage(state(AFFIRMED), decision, tmp_path, None, "holder", floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "unsafe-running-version-for-build"
    assert fragment in report["detail"]


def test_resume_source_with_another_major_refuses_before_side_effects(
        tmp_path, monkeypatch, capsys):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="floor", producer_version="1.0.0")
    fixture = state(AFFIRMED, pr=True)
    fixture.record_root = store
    monkeypatch.setattr(
        work, "_dispatch_root",
        lambda *_args, **_kwargs: pytest.fail("incompatible source major must refuse first"),
    )
    decision = work.Decision("floor", True, "resume", "holder-named-stage")
    assert work.execute_stage(fixture, decision, tmp_path, None, "holder", floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "unsafe-source-version-for-floor"
    assert "incompatible major" in report["detail"]


def test_resume_session_prefers_matching_bundle_over_issue_marker(tmp_path):
    fixture = state(f"<!-- tradecraft:builder-session:v1 session={OTHER_SESSION} -->")
    store = tmp_path / "dispatches"
    dispatch_bundle(store)
    dispatch_bundle(
        store, work_value="example/elsewhere#12", stage="floor", session=OTHER_SESSION,
        completed_at="2026-09-20T11:00:00+00:00",
    )
    dispatch_bundle(
        store, stage="artifact", session=OTHER_SESSION,
        completed_at="2026-09-20T12:00:00+00:00",
    )
    assert work.resume_session(fixture, "floor", store) == SESSION


def test_artifact_revision_recovers_its_artifact_session(tmp_path):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="artifact")
    assert work.resume_session(state(), "artifact", store) == SESSION


@pytest.mark.parametrize("outcome", ["invalid_artifact_return", "completed_no_output"])
def test_artifact_review_amendment_starts_a_fresh_author(tmp_path, outcome):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="artifact", outcome=outcome)
    fixture = state(AFFIRMED, AFFIRMED + "Amended whole brief.\n")
    fixture.issue_comments[0]["created_at"] = "2026-09-19T00:00:00Z"
    fixture.issue_comments[1]["created_at"] = "2026-09-21T00:00:00Z"
    fixture.record_root = store
    recommendation = work.decide(fixture, RULES)
    assert recommendation.continuity == "fresh"
    assert work._named_continuity(fixture, "artifact", recommendation) == "fresh"


@pytest.mark.parametrize("outcome", ["success", "success_uncontinuable", "error"])
@pytest.mark.parametrize("session", [SESSION, None])
def test_artifact_review_current_nonfailure_starts_a_first_draft_fresh(tmp_path, outcome, session):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="artifact", outcome=outcome, session=session)
    fixture = state(AFFIRMED)
    fixture.issue_comments[0]["created_at"] = "2026-09-19T00:00:00Z"
    fixture.record_root = store
    recommendation = work.decide(fixture, RULES)
    assert recommendation.continuity == "fresh"
    assert work._named_continuity(fixture, "artifact", recommendation) == "fresh"
    # #919: with no draft to revise, a recommended resume no longer decides continuity.
    resumed = work.Decision("artifact", True, "resume", "artifact-repair")
    assert work._named_continuity(fixture, "artifact", resumed) == "fresh"


@pytest.mark.parametrize("kind", ["old-request", "old-run", "unreadable"])
@pytest.mark.parametrize("current_failure", [False, True])
def test_artifact_review_legacy_bundle_does_not_invalidate_a_draft(tmp_path, kind, current_failure):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="artifact", name="legacy.md",
                    request_schema=1 if kind == "old-request" else 2,
                    run_schema=1 if kind == "old-run" else 2)
    if kind == "unreadable":
        (store / "artifact" / "legacy.md.run.json").write_bytes(b"not JSON")
    if current_failure:
        dispatch_bundle(store, stage="artifact", name="failed.md", outcome="invalid_artifact_return",
                        completed_at="2026-09-21T00:00:00Z")
    fixture = state(AFFIRMED, ARTIFACT)
    fixture.issue_comments[0]["created_at"] = "2026-09-19T00:00:00Z"
    fixture.issue_comments[1]["created_at"] = "2026-09-22T00:00:00Z"
    fixture.record_root = store
    before = {path: path.read_bytes() for path in store.rglob("*.json")}
    lawful, invalid = work.validate_marker_claims(fixture)
    assert any(marker.name == "artifact" for marker in lawful) == (not current_failure)
    if current_failure:
        assert "failed.md.run.json" in next(claim["reason"] for claim in invalid if claim["name"] == "artifact")
    else:
        assert not invalid
    assert before == {path: path.read_bytes() for path in before}


def test_artifact_review_previous_term_failure_cannot_withhold_current_draft(tmp_path):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="artifact", outcome="invalid_artifact_return")
    fixture = state(AFFIRMED, ARTIFACT)
    fixture.issue_comments[0]["created_at"] = "2026-09-21T00:00:00Z"
    fixture.issue_comments[1]["created_at"] = "2026-09-22T00:00:00Z"
    fixture.record_root = store
    lawful, invalid = work.validate_marker_claims(fixture)
    assert any(marker.name == "artifact" for marker in lawful)
    assert not invalid


@pytest.mark.parametrize("outcome", ["success", "success_uncontinuable", "completed_no_output"])
def test_historical_artifact_records_are_not_revalidated(tmp_path, outcome):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="artifact", outcome=outcome)
    fixture = state(AFFIRMED, ARTIFACT)
    fixture.record_root = store
    before = {path: path.read_bytes() for path in store.rglob("*.json")}
    lawful, invalid = work.validate_marker_claims(fixture)
    assert any(marker.name == "artifact" for marker in lawful)
    assert not invalid
    assert work.resume_session(fixture, "artifact", store) == SESSION
    assert before == {path: path.read_bytes() for path in before}


@pytest.mark.parametrize("outcome", ["invalid_artifact_return", "completed_no_output"])
def test_successful_artifact_recovery_supplies_marker_credit(tmp_path, outcome):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="artifact", name="failed.md", outcome=outcome)
    failed_path = store / "artifact" / "failed.md.run.json"
    failed = json.loads(failed_path.read_bytes())
    failed["result"] = {"return_validation": {"status": "fail"}}
    failed_path.write_bytes(json.dumps(failed).encode())
    dispatch_bundle(store, stage="artifact", name="recovered.md", session=OTHER_SESSION,
                    completed_at="2026-09-21T10:00:00+00:00")
    fixture = state(AFFIRMED, ARTIFACT)
    fixture.record_root = store
    before = failed_path.read_bytes()
    successful = work._matching_bundles("example/product#12", {"artifact"}, store)
    assert len(successful) == 1
    assert successful[0][1].endswith("recovered.md.run.json")
    lawful, invalid = work.validate_marker_claims(fixture)
    assert any(marker.name == "artifact" for marker in lawful)
    assert not invalid
    assert work.resume_session(fixture, "artifact", store) == OTHER_SESSION
    assert failed_path.read_bytes() == before


@pytest.mark.parametrize("outcome", ["invalid_artifact_return", "completed_no_output"])
def test_failed_artifact_is_continuity_evidence_without_marker_credit(tmp_path, outcome):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="artifact", outcome=outcome)
    failed_path = store / "artifact" / "result.md.run.json"
    failed = json.loads(failed_path.read_bytes())
    failed["result"] = {"return_validation": {"status": "fail"}}
    failed_path.write_bytes(json.dumps(failed).encode())
    fixture = state(AFFIRMED, ARTIFACT)
    fixture.issue_comments[0]["created_at"] = "2026-09-19T00:00:00Z"
    fixture.record_root = store
    before = {path: path.read_bytes() for path in store.rglob("*.json")}
    lawful, invalid = work.validate_marker_claims(fixture)
    assert not any(marker.name == "artifact" for marker in lawful)
    claim = next(claim for claim in invalid if claim["name"] == "artifact")
    assert claim["reason"] == f"latest artifact dispatch has a failed return: {failed_path}"
    assert work.resume_session(fixture, "artifact", store) == SESSION
    assert before == {path: path.read_bytes() for path in before}
    recommendation = work.decide(fixture, RULES)
    assert recommendation.continuity == "fresh"
    assert work._named_continuity(fixture, "artifact", recommendation) == "resume"


@pytest.mark.parametrize("outcome", ["invalid_artifact_return", "completed_no_output"])
def test_latest_failed_artifact_without_identity_refuses_older_author(tmp_path, monkeypatch, capsys, outcome):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="artifact", name="older.md", session=OTHER_SESSION)
    dispatch_bundle(store, stage="artifact", name="failed.md", session=None, outcome=outcome,
                    completed_at="2026-09-21T10:00:00+00:00")
    fixture = state(AFFIRMED)
    fixture.issue_comments[0]["created_at"] = "2026-09-19T00:00:00Z"
    fixture.record_root = store
    decision = work.Decision("artifact", True, work._named_continuity(
        fixture, "artifact", work.decide(fixture, RULES)), "holder-named-stage")
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: pytest.fail("replaced author"))
    assert work.execute_stage(fixture, decision, tmp_path, None, "holder", floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "refused"
    assert report["reason"] == "resume-bundle-invalid-for-artifact"
    assert "no valid session" in report["detail"]


def test_invalid_artifact_outcome_cannot_supply_other_stage_continuity(tmp_path):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="build", outcome="invalid_artifact_return")
    assert work._resume_source("example/product#12", "build", store) is None


def test_R3_5_refused_turn_is_never_success_but_resumes_its_own_session(tmp_path):
    """#887 R3-5: work that outlived the return keeps its session, never its credit."""
    assert "work_outlived_return" in work.RESUMABLE_BUNDLE_OUTCOMES
    assert "work_outlived_return" not in work.SUCCESSFUL_BUNDLE_OUTCOMES
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="build", outcome="work_outlived_return")
    assert work._matching_bundles("example/product#12", {"build"}, store) == []
    source = work._resume_source("example/product#12", "build", store)
    assert source is not None and source.session == SESSION
    for stage in ("floor", "review-disposition"):
        assert work._resume_source("example/product#12", stage, store).session == SESSION
    fixture = state(AFFIRMED)
    fixture.record_root = store
    assert work._producer_vendor(fixture, work.RESUME_SOURCE_STAGES["build"])[0] == "codex"


def test_R3_5_refused_author_flags_a_later_draft_and_resumes(tmp_path):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="artifact", outcome="work_outlived_return")
    failed_path = store / "artifact" / "result.md.run.json"
    fixture = state(AFFIRMED, ARTIFACT)
    fixture.issue_comments[0]["created_at"] = "2026-09-19T00:00:00Z"
    fixture.record_root = store
    lawful, invalid = work.validate_marker_claims(fixture)
    assert not any(marker.name == "artifact" for marker in lawful)
    claim = next(claim for claim in invalid if claim["name"] == "artifact")
    assert claim["reason"] == f"latest artifact dispatch has a failed return: {failed_path}"
    assert work.resume_session(fixture, "artifact", store) == SESSION
    recommendation = work.decide(fixture, RULES)
    assert work._named_continuity(fixture, "artifact", recommendation) == "resume"


# #919: a named artifact revision resumes the draft's author, and its composed
# prompt carries the verdicts and holder readings the revision answers to.

def _at(hour, minute=0):
    return f"2026-10-01T{hour:02d}:{minute:02d}:00+00:00"


def _return_text(token):
    return WHOLE_ARTIFACT.lstrip("\n") + f"{token}: the decision this draft makes.\n"


def _draft(token):
    return ARTIFACT + "\n" + _return_text(token)


def _verdict(token, verdict="would-not"):
    return (f"<!-- tradecraft:cold-verdict:v1 verdict={verdict} staffing_status=qualified -->\n"
            f"{token}: the seat's whole return.")


def revision_fixture(tmp_path, monkeypatch, *comments, merged_at=None):
    """Comments are (body, created_at) in record order; bundles go to the default store."""
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    fixture = state(*(body for body, _moment in comments))
    for index, (comment, (_body, moment)) in enumerate(zip(fixture.issue_comments, comments)):
        comment.update(id=900 + index, created_at=moment,
                       html_url=f"https://github.example/example/product/issues/12#issuecomment-{900 + index}")
    if merged_at is not None:
        fixture.merged_pr = {"number": 41, "merged_at": merged_at}
        fixture.instalment_boundary = merged_at
    return fixture, work.records.default_record_root()


def _codex_implementer(tmp_path):
    setting = tmp_path / "home" / ".tradecraft" / "implementer-vendor"
    setting.parent.mkdir(parents=True, exist_ok=True)
    setting.write_bytes(b"codex")


def _facts(prompt):
    return json.loads(prompt.decode("utf-8").split("\n\n")[1])


def _cap_fixture(tmp_path, monkeypatch):
    fixture, store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(2)), (_verdict("V1"), _at(3)),
        (_draft("D2"), _at(5)), (_verdict("V2"), _at(6)),
    )
    dispatch_bundle(store, stage="artifact", name="first.md", session=OTHER_SESSION,
                    completed_at=_at(1), returned=_return_text("D1"))
    dispatch_bundle(store, stage="artifact", name="second.md", session=SESSION,
                    completed_at=_at(4), returned=_return_text("D2"))
    return fixture, store


def test_919_C1_cap_repair_resumes_the_session_that_wrote_the_draft(tmp_path, monkeypatch):
    fixture, store = _cap_fixture(tmp_path, monkeypatch)
    recommendation = work.decide(fixture, RULES)
    assert recommendation.stage == "artifact-cap"
    assert work._named_continuity(fixture, "artifact", recommendation) == "resume"
    author = work._artifact_author(fixture)
    assert (author.status, author.session) == ("proved", SESSION)
    assert author.bundle.endswith("second.md.run.json")
    source = work._resume_source("example/product#12", "artifact", store,
                                 completed_after=_at(0), state=fixture)
    assert (source.session, source.path) == (SESSION, author.bundle)


def test_919_C1_C5_launch_plan_names_the_proved_author_and_a_fresh_holder_copy(tmp_path, monkeypatch):
    fixture, _store = _cap_fixture(tmp_path, monkeypatch)
    holder = repository(tmp_path, "holder")
    _codex_implementer(tmp_path)
    fixture.holder_root = holder
    recommendation = work.decide(fixture, RULES)
    decision = work.Decision("artifact", True,
                             work._named_continuity(fixture, "artifact", recommendation), "holder-named-stage")
    plan = work._launch_plan(fixture, decision, root=holder)
    assert plan["continuity"] == "resume"
    assert plan["author"]["status"] == "proved" and plan["author"]["session"] == SESSION
    assert plan["session"]["id"] == SESSION and plan["session"]["source"] == plan["author"]["bundle"]
    assert plan["artifact_copy"]["selection"] == "planned"
    assert plan["artifact_copy"]["source_commit"] == git(holder, "rev-parse", "HEAD").stdout.decode().strip()


def _instalment_fixture(tmp_path, monkeypatch, *later):
    """Daemon #94's shape: instalment 1 merged after two verdicts; instalment 2 revises."""
    fixture, store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(2)), (_verdict("V1"), _at(3)),
        (_draft("D1 REVISED"), _at(5)), (_verdict("V2"), _at(6)),
        (_draft("D2"), _at(9)), (_verdict("V3"), _at(10)), *later,
        merged_at=_at(7),
    )
    dispatch_bundle(store, stage="artifact", name="one.md", session=OTHER_SESSION,
                    completed_at=_at(1), returned=_return_text("D1"))
    dispatch_bundle(store, stage="artifact", name="one-revised.md", session=OTHER_SESSION,
                    completed_at=_at(4), returned=_return_text("D1 REVISED"))
    dispatch_bundle(store, stage="artifact", name="two.md", session=SESSION,
                    completed_at=_at(8), returned=_return_text("D2"))
    return fixture, store


def test_919_C2_later_instalment_revision_resumes_its_own_author(tmp_path, monkeypatch):
    fixture, _store = _instalment_fixture(tmp_path, monkeypatch)
    recommendation = work.decide(fixture, RULES)
    assert recommendation.stage == "merged-pull-request"
    assert work._named_continuity(fixture, "artifact", recommendation) == "resume"
    author = work._artifact_author(fixture)
    assert (author.status, author.session) == ("proved", SESSION)
    assert author.bundle.endswith("two.md.run.json")


@pytest.mark.parametrize("unposted_after_draft", [False, True])
def test_919_C3_an_earlier_bundle_that_wrote_the_draft_beats_a_later_return(
        tmp_path, monkeypatch, unposted_after_draft):
    fixture, store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(3)), (_verdict("V1"), _at(5)),
    )
    dispatch_bundle(store, stage="artifact", name="author.md", session=OTHER_SESSION,
                    completed_at=_at(1), returned=_return_text("D1"))
    dispatch_bundle(store, stage="artifact", name="unposted.md", session=SESSION,
                    completed_at=_at(4 if unposted_after_draft else 2), returned=_return_text("UNPOSTED"))
    recommendation = work.decide(fixture, RULES)
    assert work._named_continuity(fixture, "artifact", recommendation) == "resume"
    source = work._resume_source("example/product#12", "artifact", store,
                                 completed_after=_at(0), state=fixture)
    assert source.session == OTHER_SESSION and source.path.endswith("author.md.run.json")


NEW_SECTION_LABELS = (b"This turn resumes the session", b"You are a new author",
                      b"--- cold verdict against")


def test_919_C4_no_draft_in_term_or_instalment_starts_a_first_draft_fresh(tmp_path, monkeypatch):
    fixture, store = revision_fixture(tmp_path, monkeypatch, (AFFIRMED, _at(0)))
    dispatch_bundle(store, stage="artifact", completed_at=_at(1), returned=_return_text("D1"))
    recommendation = work.decide(fixture, RULES)
    assert work._named_continuity(fixture, "artifact", recommendation) == "fresh"
    assert work._artifact_author(fixture).reason == "no-draft-in-term"

    later, _store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(2)), (_verdict("V1"), _at(3)),
        merged_at=_at(7),
    )
    recommendation = work.decide(later, RULES)
    assert work._named_continuity(later, "artifact", recommendation) == "fresh"
    author = work._artifact_author(later)
    assert (author.status, author.reason) == ("first-draft", "no-draft-in-instalment")
    for decided in (fixture, later):
        prompt = work._stage_prompt(decided, work.Decision("artifact", True, "fresh", "holder-named-stage"))
        assert not any(label in prompt for label in NEW_SECTION_LABELS)
        assert _facts(prompt)["revision_sources"] == []
    # The earlier instalment's draft is still carried as today, without its verdicts.
    assert b"D1: the decision" in prompt and b"V1: the seat" not in prompt


def test_919_C7_revision_carries_only_its_instalments_would_not_verdicts(tmp_path, monkeypatch):
    fixture, store = _instalment_fixture(
        tmp_path, monkeypatch, (_draft("D2 REVISED"), _at(12)), (_verdict("V4"), _at(13)))
    dispatch_bundle(store, stage="artifact", name="two-revised.md", session=SESSION,
                    completed_at=_at(11), returned=_return_text("D2 REVISED"))
    work.decide(fixture, RULES)
    prompt = work._stage_prompt(fixture, work.Decision("artifact", True, "resume", "holder-named-stage"))
    text = prompt.decode("utf-8")
    assert "D2 REVISED: the decision" in text.split("--- artifact under revision begin ---")[1]
    assert "V1: the seat" not in text and "V2: the seat" not in text
    v3, v4 = text.index("V3: the seat"), text.index("V4: the seat")
    assert text.index("Each cold verdict below is the whole comment the holder posted, oldest first.") < v3 < v4
    assert text.index("--- artifact under revision end ---") < v3
    v3_url = "https://github.example/example/product/issues/12#issuecomment-906"
    v4_url = "https://github.example/example/product/issues/12#issuecomment-908"
    assert f"--- cold verdict against an earlier draft of this artifact ({v3_url}) begin ---" in text
    assert f"--- cold verdict against the artifact under revision ({v4_url}) begin ---" in text


def test_919_C7_would_and_not_settleable_verdicts_are_not_carried(tmp_path, monkeypatch):
    fixture, _store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(2)), (_verdict("V1"), _at(3)),
        (_draft("D2"), _at(5)), (_verdict("NOT SETTLEABLE", "not-settleable"), _at(6)),
        (_draft("D3"), _at(8)), (_verdict("WOULD", "would"), _at(9)),
    )
    work.decide(fixture, RULES)
    prompt = work._stage_prompt(fixture, work.Decision("artifact", True, "fresh", "holder-named-stage"))
    assert b"V1: the seat" in prompt
    assert b"NOT SETTLEABLE: the seat" not in prompt and b"WOULD: the seat" not in prompt


def test_919_C8_readings_after_the_latest_verdict_govern_the_revision(tmp_path, monkeypatch):
    fixture, store = _instalment_fixture(
        tmp_path, monkeypatch,
        (_draft("D2 REVISED"), _at(12)), (_holder_reading("R0 BEFORE THE VERDICT"), _at(12, 30)),
        (_verdict("V4"), _at(13)), (_holder_reading("R1 DECISION"), _at(14)),
        (_holder_reading("R2 LATER DECISION"), _at(15)),
    )
    dispatch_bundle(store, stage="artifact", name="two-revised.md", session=SESSION,
                    completed_at=_at(11), returned=_return_text("D2 REVISED"))
    work.decide(fixture, RULES)
    prompt = work._stage_prompt(fixture, work.Decision("artifact", True, "resume", "holder-named-stage"))
    text = prompt.decode("utf-8")
    assert "R0 BEFORE THE VERDICT" not in text
    label = "--- holder reading made against artifact under revision (governs where it differs) begin ---"
    assert text.count(label) == 2
    newest = text.index("The newest governs where readings differ from each other.")
    assert text.index("V4: the seat") < newest < text.index("R1 DECISION") < text.index("R2 LATER DECISION")


def test_919_C9_a_pre_revision_reading_never_governs_the_builder():
    decisions = _holder_reading("R1 CAP DECISIONS: keep row 2 wording.")
    fixture = state(AFFIRMED, ARTIFACT, WOULD_NOT, ARTIFACT, WOULD_NOT, decisions, _settled("cap"))
    assert work.decide(fixture, RULES).stage == "holder-read"
    built = state(AFFIRMED, ARTIFACT, WOULD_NOT, ARTIFACT, WOULD_NOT, decisions, _settled("cap"), HOLDER)
    decision = work.decide(built, RULES)
    assert decision.stage == "build"
    prompt = work._stage_prompt(built, decision)
    assert b"R1 CAP DECISIONS" not in prompt


def test_919_C12_cold_input_is_unchanged_and_the_revision_names_its_sources(tmp_path, monkeypatch):
    reading = _holder_reading("R1 PRE-REVISION DECISION")
    without = state(AFFIRMED, _draft("D1"), _verdict("V1"), _draft("D2"))
    with_reading = state(AFFIRMED, _draft("D1"), _verdict("V1"), reading, _draft("D2"))
    assert work._cold_stage_prompt(without, tmp_path) == work._cold_stage_prompt(with_reading, tmp_path)

    fixture, _store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(2)), (_verdict("V1"), _at(3)), (reading, _at(4)),
    )
    work.decide(fixture, RULES)
    facts = _facts(work._stage_prompt(fixture, work.Decision("artifact", True, "fresh", "holder-named-stage")))
    assert [(item["kind"], item["source_id"]) for item in facts["revision_sources"]] == [
        ("artifact", "901"), ("cold-verdict", "902"), ("holder-reading", "903")]
    assert facts["author"]["reason"] == "no-author-bundle-for-draft"


def test_919_C13_no_author_on_record_starts_fresh_and_says_so(tmp_path, monkeypatch):
    fixture, _store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(2)), (_verdict("V1"), _at(3)),
    )
    _codex_implementer(tmp_path)
    recommendation = work.decide(fixture, RULES)
    continuity = work._named_continuity(fixture, "artifact", recommendation)
    assert continuity == "fresh"
    decision = work.Decision("artifact", True, continuity, "holder-named-stage")
    prompt = work._stage_prompt(fixture, decision).decode("utf-8")
    statement = prompt.index("You are a new author. You did not write the artifact under revision below")
    assert "no-author-bundle-for-draft" in prompt
    assert statement < prompt.index("--- artifact under revision begin ---") < prompt.index("V1: the seat")
    assert "This turn resumes" not in prompt
    plan = work._launch_plan(fixture, decision)
    assert plan["continuity"] == "fresh"
    assert (plan["author"]["status"], plan["author"]["reason"]) == ("none", "no-author-bundle-for-draft")


def test_919_C14_an_edited_draft_goes_fresh_naming_what_was_compared(tmp_path, monkeypatch):
    fixture, store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(2)), (_verdict("V1"), _at(3)),
    )
    dispatch_bundle(store, stage="artifact", name="edited.md", completed_at=_at(1),
                    returned=_return_text("D1").replace("D1:", "D1 BEFORE THE HOLDER'S EDIT:"))
    _codex_implementer(tmp_path)
    recommendation = work.decide(fixture, RULES)
    assert work._named_continuity(fixture, "artifact", recommendation) == "fresh"
    plan = work._launch_plan(fixture, work.Decision("artifact", True, "fresh", "holder-named-stage"))
    assert plan["author"]["reason"] == "draft-matches-no-author-return"
    assert len(plan["author"]["compared"]) == 1 and plan["author"]["compared"][0].endswith("edited.md.run.json")


def test_919_C14_H2_a_matching_turn_with_no_session_goes_fresh(tmp_path, monkeypatch):
    fixture, store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(2)), (_verdict("V1"), _at(3)),
    )
    dispatch_bundle(store, stage="artifact", name="uncontinuable.md", session=None,
                    outcome="success_uncontinuable", completed_at=_at(1), returned=_return_text("D1"))
    _codex_implementer(tmp_path)
    recommendation = work.decide(fixture, RULES)
    assert work._named_continuity(fixture, "artifact", recommendation) == "fresh"
    author = work._launch_plan(fixture, work.Decision("artifact", True, "fresh", "holder-named-stage"))["author"]
    assert author["reason"] == "author-session-uncontinuable"
    assert author["bundle"].endswith("uncontinuable.md.run.json")


def _h1_fixture(tmp_path, monkeypatch):
    fixture, store = revision_fixture(tmp_path, monkeypatch, (AFFIRMED, _at(0)), (_draft("HAND"), _at(3)))
    dispatch_bundle(store, stage="artifact", name="earlier.md", session=OTHER_SESSION,
                    completed_at=_at(1), launched_at=_at(0, 30), returned=_return_text("UNPOSTED"))
    fixture.record_root = store
    return fixture, store


@pytest.mark.parametrize(("attempt", "after_draft"), [
    ("completed_no_output", False), ("completed_no_output", True),
    ("stopped", False), ("stopped", True),
])
def test_919_H1_only_an_attempt_later_than_the_draft_recovers_first(tmp_path, monkeypatch, attempt, after_draft):
    fixture, store = _h1_fixture(tmp_path, monkeypatch)
    launched, completed = (_at(3, 30), _at(4)) if after_draft else (_at(1, 30), _at(2))
    if attempt == "stopped":
        dispatch_bundle(store, stage="artifact", name="attempt.md", outcome="error", launched=True,
                        completed_at=completed, launched_at=launched)
    else:
        dispatch_bundle(store, stage="artifact", name="attempt.md", outcome=attempt,
                        completed_at=completed, launched_at=launched)
    lawful, _invalid = work.validate_marker_claims(fixture)
    assert any(marker.name == "artifact" for marker in lawful)
    recommendation = work.decide(fixture, RULES)
    continuity = work._named_continuity(fixture, "artifact", recommendation)
    assert continuity == ("resume" if after_draft else "fresh")
    author = work._artifact_author(fixture)
    assert (author.status, author.reason) == ("none", "draft-matches-no-author-return")
    assert [Path(path).name for path in author.compared] == ["earlier.md.run.json"]


def test_919_H1_a_failed_return_before_a_hand_posted_draft_already_invalidates_it(tmp_path, monkeypatch):
    fixture, store = _h1_fixture(tmp_path, monkeypatch)
    dispatch_bundle(store, stage="artifact", name="attempt.md", outcome="invalid_artifact_return",
                    completed_at=_at(2), launched_at=_at(1, 30), returned=_return_text("INVALID"))
    lawful, invalid = work.validate_marker_claims(fixture)
    assert not any(marker.name == "artifact" for marker in lawful)
    assert "failed return" in next(claim["reason"] for claim in invalid if claim["name"] == "artifact")
    # With no draft under revision, the failed author recovers as before.
    assert work._named_continuity(fixture, "artifact", work.decide(fixture, RULES)) == "resume"
    assert work._artifact_author(fixture).status == "first-draft"


@pytest.mark.parametrize("case", ["ambiguous", "unreadable-other", "unreadable-same"])
def test_919_C15_H3_an_unprovable_author_refuses_naming_the_cause(tmp_path, monkeypatch, capsys, case):
    fixture, store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(3)), (_verdict("V1"), _at(4)),
    )
    dispatch_bundle(store, stage="artifact", name="x.md", session=OTHER_SESSION,
                    completed_at=_at(1), returned=_return_text("D1"))
    sibling_session = OTHER_SESSION if case == "unreadable-same" else SESSION
    dispatch_bundle(store, stage="artifact", name="y.md", session=sibling_session, completed_at=_at(2),
                    returned=_return_text("D1") if case == "ambiguous" else False)
    recommendation = work.decide(fixture, RULES)
    assert work._named_continuity(fixture, "artifact", recommendation) == "resume"
    if case == "unreadable-same":
        source = work._resume_source("example/product#12", "artifact", store,
                                     completed_after=_at(0), state=fixture)
        assert source.session == OTHER_SESSION and source.path.endswith("x.md.run.json")
        return
    monkeypatch.setattr(work, "_stage_root", lambda *_a, **_k: pytest.fail("launched an unprovable author"))
    decision = work.Decision("artifact", True, "resume", "holder-named-stage")
    assert work.execute_stage(fixture, decision, tmp_path, None, "holder") == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["status"], report["reason"]) == ("refused", "resume-bundle-invalid-for-artifact")
    assert "x.md.run.json" in report["detail"] and "y.md.run.json" in report["detail"]
    assert ("different sessions" if case == "ambiguous" else "unreadable") in report["detail"]


def test_919_C16_only_the_proved_authors_resumed_session_is_told_it_wrote_the_draft(tmp_path, monkeypatch):
    fixture, store = _cap_fixture(tmp_path, monkeypatch)
    work.decide(fixture, RULES)
    decision = work.Decision("artifact", True, "resume", "holder-named-stage")
    source = work._resume_source("example/product#12", "artifact", store,
                                 completed_after=_at(0), state=fixture)
    prompt = work._stage_prompt(fixture, decision, resumed=source).decode("utf-8")
    statement = prompt.index(f"This turn resumes the session that wrote the artifact under revision below "
                             f"(session {SESSION}, bundle {source.path}).")
    assert statement < prompt.index("--- artifact under revision begin ---")
    recovered = work.ResumeSource(source.completed, source.path, source.request, source.run, OTHER_SESSION)
    other = work._stage_prompt(fixture, decision, resumed=recovered)
    assert not any(label in other for label in NEW_SECTION_LABELS[:2])


class _BoundaryTransport:
    def __init__(self, pulls):
        self.pulls = pulls

    def closing_pull_requests(self, query, variables):
        return closing_page([])

    def get(self, endpoint, *, paginate=False):
        if endpoint.endswith("/comments"):
            return []
        reads = listing("repos/example/product", 12, self.pulls)
        if endpoint in reads:
            return reads[endpoint]
        return {"number": 12, "state": "open", "body": "", "labels": [], "user": {"login": PRODUCER}}


@pytest.mark.parametrize("merged", [1, 2])
def test_919_instalment_boundary_is_the_latest_merged_implementing_pull_request(merged):
    pulls = [{"number": 40 + index, "state": "closed", "body": "Closes #12",
              "merged_at": f"2026-10-0{index + 1}T07:00:00Z"} for index in range(merged)]
    pulls.append({"number": 50, "state": "closed", "body": "Closes #12", "merged_at": None})
    fixture = work.read_state(_BoundaryTransport(pulls), "example/product", 12, CONFIG)
    assert fixture.instalment_boundary == f"2026-10-0{merged}T07:00:00Z"
    assert bool(fixture.ambiguous_prs) == (merged == 2)


# #933 reviewer repairs: the revision's author decision and its recovery gate.

THIRD_SESSION = "fedcba98-7654-3210-fedc-ba9876543210"


def test_933_an_earlier_instalments_unreadable_return_cannot_block_the_revision(tmp_path, monkeypatch):
    fixture, store = _instalment_fixture(tmp_path, monkeypatch)
    dispatch_bundle(store, stage="artifact", name="old-unreadable.md", session=THIRD_SESSION,
                    completed_at=_at(4, 30), returned=False)
    work.decide(fixture, RULES)
    author = work._artifact_author(fixture)
    assert (author.status, author.session) == ("proved", SESSION)
    assert not any(path.endswith("old-unreadable.md.run.json") for path in author.compared)


def _stopped_before_draft_fixture(tmp_path, monkeypatch, *, completed, posted="D1"):
    fixture, store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft(posted), _at(3)), (_verdict("V1"), _at(4)),
    )
    dispatch_bundle(store, stage="artifact", name="author.md", session=OTHER_SESSION,
                    completed_at=_at(1), launched_at=_at(0, 30), returned=_return_text("D1"))
    # A later attempt with no session, launched before the draft was posted.
    dispatch_bundle(store, stage="artifact", name="stopped.md", session=None, outcome="error",
                    launched=True, launched_at=_at(1, 30), completed_at=_at(2) if completed else None)
    return fixture


def test_933_a_finished_stop_older_than_the_draft_neither_recovers_nor_blocks(tmp_path, monkeypatch):
    fixture = _stopped_before_draft_fixture(tmp_path, monkeypatch, completed=True)
    recommendation = work.decide(fixture, RULES)
    # The read-only recommendation no longer names the old stop, nor offers a restart.
    assert (recommendation.stage, recommendation.reason) == ("artifact", "cold-verdict-would-not")
    assert recommendation.continuity == "resume"
    assert work.work_recovery.latest_stopped(fixture, "artifact") is None
    assert work.work_recovery.stopped_source(fixture, "artifact") is None
    assert work._named_continuity(fixture, "artifact", recommendation) == "resume"
    assert work._artifact_author(fixture).session == OTHER_SESSION


def test_933_an_unfinished_attempt_older_than_the_draft_still_returns_to_the_holder(tmp_path, monkeypatch):
    # A hand-posted draft has no author on record, so only the live attempt can force resume.
    fixture = _stopped_before_draft_fixture(tmp_path, monkeypatch, completed=False, posted="HAND")
    stopped = work.work_recovery.latest_stopped(fixture, "artifact")
    assert stopped is not None and stopped[1].endswith("stopped.md.run.json")
    recommendation = work.decide(fixture, RULES)
    assert work._artifact_author(fixture).status == "none"
    assert work._named_continuity(fixture, "artifact", recommendation) == "resume"


def test_933_a_legacy_schema_bundle_is_not_an_author_candidate(tmp_path, monkeypatch):
    fixture, store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(3)), (_verdict("V1"), _at(4)),
    )
    dispatch_bundle(store, stage="artifact", name="legacy.md", completed_at=_at(1),
                    request_schema=1, returned=_return_text("D1"))
    recommendation = work.decide(fixture, RULES)
    assert recommendation.continuity == "fresh"
    assert work._named_continuity(fixture, "artifact", recommendation) == "fresh"
    assert work._artifact_author(fixture).reason == "no-author-bundle-for-draft"


def test_933_a_returned_turn_without_its_retained_return_is_unprovable(tmp_path, monkeypatch):
    fixture, store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(3)), (_verdict("V1"), _at(4)),
    )
    dispatch_bundle(store, stage="artifact", name="lost.md", completed_at=_at(1), returned=_return_text("D1"))
    run_path = store / "artifact" / "lost.md.run.json"
    run = json.loads(run_path.read_bytes())
    run["result"]["source_output"] = None
    run_path.write_bytes(json.dumps(run).encode())
    recommendation = work.decide(fixture, RULES)
    assert work._named_continuity(fixture, "artifact", recommendation) == "resume"
    author = work._artifact_author(fixture)
    assert (author.status, author.reason) == ("unprovable", "author-record-unreadable")
    assert "lost.md.run.json" in author.detail


def test_933_the_would_not_recommendation_resumes_only_a_proved_author(tmp_path, monkeypatch):
    fixture, store = revision_fixture(
        tmp_path, monkeypatch,
        (AFFIRMED, _at(0)), (_draft("D1"), _at(3)), (_verdict("V1"), _at(4)),
    )
    assert work.decide(fixture, RULES).continuity == "fresh"
    dispatch_bundle(store, stage="artifact", name="author.md", session=OTHER_SESSION,
                    completed_at=_at(1), returned=_return_text("D1"))
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.continuity) == ("artifact", "resume")
    assert decision.launch_settings["author"]["session"] == OTHER_SESSION


@pytest.mark.parametrize("vendor", ["codex", "claude"])
@pytest.mark.parametrize("first_return", ["/tmp/private/artifact.md", "", "oversized"])
@pytest.mark.parametrize("custom_dispatch", [False, True])
def test_public_artifact_repeat_resumes_failed_author_in_a_new_bundle(
        tmp_path, monkeypatch, capsys, vendor, first_return, custom_dispatch):
    import dispatch_implementer as implementer
    from test_dispatch_implementer import ARTIFACT_BRIEF, artifact_text, native_artifact_result

    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    root = policy_repository(tmp_path, "holder")
    monkeypatch.setattr(work, "load_work_config", lambda *_a: CONFIG)
    recipient = repository(tmp_path, "author")
    store = tmp_path / "dispatches"
    scenario = tmp_path / "scenario.json"
    setting = Path.home() / ".tradecraft" / "implementer-vendor"
    setting.parent.mkdir(parents=True)
    setting.write_bytes(vendor.encode())
    monkeypatch.setattr(work.records, "default_record_root", lambda: store)
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: (recipient, None, False))
    monkeypatch.setattr(work, "_selected_runtime_argument", lambda *_a: [])
    monkeypatch.setattr(implementer, "resolve_command", lambda *_a: [
        sys.executable, str(LIB / "tests/seat_cli.py"), vendor, str(scenario)])
    monkeypatch.setattr(implementer.records, "runtime_version", lambda *_a: "fixture runtime")
    # A fresh Claude author names its session (#906); the fixture answers as it.
    from test_dispatch_implementer import fixture_session
    monkeypatch.setattr(implementer, "new_session_id", lambda: fixture_session(scenario))
    class ArtifactTransport:
        def closing_pull_requests(self, query, variables):
            return closing_page([])

        def get(self, endpoint, *, paginate=False):
            if endpoint.endswith("/comments"):
                return [{"id": 751, "body": ARTIFACT_BRIEF,
                         "created_at": "2026-09-19T00:00:00Z",
                         "html_url": "https://github.example/issue#issuecomment-751",
                         "user": {"login": PRODUCER}},
                        {"id": 752, "body": RELAY_ASK, "created_at": "2026-09-19T00:01:00Z",
                         "html_url": "https://github.example/issue#issuecomment-752",
                         "user": {"login": PRODUCER}}]
            if endpoint.endswith("/timeline?per_page=100"):
                return []
            return {"number": 12, "state": "open", "body": "", "labels": [],
                    "user": {"login": PRODUCER}}
    dispatch = tmp_path / "holder-job.md"
    dispatch_bytes = b"Holder instructions stay exact.\r\nNo embedded brief.\r\n"
    dispatch.write_bytes(dispatch_bytes)
    args = work.parser().parse_args([
        "run", "artifact", "--repo", "example/product", "--issue", "12", "--root", str(root),
        "--holder-session-id", "holder", *(["--dispatch", str(dispatch)] if custom_dispatch else []),
    ])
    commands = []
    original_run = subprocess.run
    def launch(command, *positional, **keywords):
        if len(command) > 1 and Path(command[1]).name == "dispatch_implementer.py":
            commands.append(command)
            selected_dispatch = Path(command[command.index("--dispatch") + 1]).read_bytes()
            if custom_dispatch:
                assert selected_dispatch == dispatch_bytes
            else:
                assert b"Return the whole artifact text in your final message" in selected_dispatch
            brief = Path(command[command.index("--artifact-brief") + 1])
            assert brief.read_bytes() == ARTIFACT_BRIEF.encode("utf-8")
            status = implementer.run_implementer(implementer.parser().parse_args(command[2:]))
            return subprocess.CompletedProcess(command, status)
        return original_run(command, *positional, **keywords)
    monkeypatch.setattr(work.subprocess, "run", launch)
    monkeypatch.setattr(work, "_recipient_run", launch)
    session = "0199a213-81c0-7800-8aa1-bbab2a035a53"
    if first_return == "oversized":
        first_return = artifact_text() + "x" * (240_001 - len(artifact_text().encode("utf-8")))
    scenario.write_bytes(json.dumps({vendor: native_artifact_result(vendor, first_return, session)}).encode())
    assert work.run(args, transport=ArtifactTransport()) == 1
    failed_path = next(store.rglob("*.run.json"))
    failed_bytes = failed_path.read_bytes()
    failed = json.loads(failed_bytes)
    assert failed["outcome"] == ("invalid_artifact_return" if first_return else "completed_no_output")
    assert work._matching_bundles("example/product#12", {"artifact"}, store) == []
    failed_claim = state(ARTIFACT_BRIEF, ARTIFACT + "\n" + first_return)
    failed_claim.record_root = store
    lawful, invalid = work.validate_marker_claims(failed_claim)
    if first_return:
        assert not any(marker.name == "artifact" for marker in lawful)
        assert any("latest artifact dispatch has a failed return" in claim["reason"] for claim in invalid)
    diagnostic = capsys.readouterr().err
    assert str(failed_path) in diagnostic and session in diagnostic
    if len(first_return.encode("utf-8")) > 240_000:
        assert "240,001 UTF-8 bytes" in diagnostic and "240,000 UTF-8 bytes" in diagnostic
        assert failed["result"]["return_validation"]["observed_bytes"] == 240_001
        assert failed["result"]["return_validation"]["maximum_bytes"] == 240_000
    if first_return:
        failed_source = Path(failed["result"]["source_output"])
        assert failed_source.read_bytes() == first_return.encode("utf-8")
    scenario.write_bytes(json.dumps({vendor: native_artifact_result(vendor, artifact_text("combined"), session)}).encode())
    assert work.run(args, transport=ArtifactTransport()) == 0
    assert len(commands) == 2
    assert "--resume" not in commands[0]
    assert commands[1][commands[1].index("--resume") + 1] == session
    assert failed_path.read_bytes() == failed_bytes
    runs = list(store.rglob("*.run.json"))
    assert len(runs) == 2
    passed = json.loads(next(path for path in runs if path != failed_path).read_bytes())
    assert passed["outcome"] == "success"
    assert passed["attempts"][0]["observed"]["session_id"] == session
    request = json.loads(Path(passed["request"]).read_bytes())
    assert request["requested"]["continuity"] == "resume"
    assert request["artifact_brief"]["source"] == "https://github.example/issue#issuecomment-751"
    assert Path(request["artifact_brief"]["path"]).read_bytes() == ARTIFACT_BRIEF.encode("utf-8")
    assert Path(passed["result"]["source_output"]).read_bytes() == artifact_text("combined").encode("utf-8")
    for path in runs:
        recorded_request = json.loads(Path(json.loads(path.read_bytes())["request"]).read_bytes())
        generated_context = Path(recorded_request["context"]["path"]).read_bytes()
        assert implementer.ARTIFACT_RETURN_INSTRUCTION.encode("utf-8") in generated_context
        if custom_dispatch:
            assert Path(recorded_request["input"]).read_bytes() == dispatch_bytes


def test_completed_no_output_bundle_with_a_session_remains_resumable(tmp_path):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="build", outcome="completed_no_output")
    assert work.resume_session(state(), "floor", store) == SESSION


def test_completed_no_output_bundle_cannot_validate_a_floor_marker(tmp_path):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="floor", outcome="completed_no_output")
    fixture = state(FLOOR, pr=True)
    fixture.record_root = store

    lawful, invalid = work.validate_marker_claims(fixture)

    assert not any(marker.name == "floor" for marker in lawful)
    floor_claim = next(claim for claim in invalid if claim["name"] == "floor")
    assert floor_claim["reason"] == "no matching successful dispatch bundle"
    assert work.resume_session(fixture, "floor", store) == SESSION


def test_historical_error_bundle_is_never_rejudged_from_its_retained_stream(tmp_path):
    store = tmp_path / "dispatches"
    dispatch_bundle(store, stage="build", outcome="error")
    log = store / "build" / "result.md.codex.stdout.log"
    log.write_bytes(b'\n'.join((
        b'{"type":"item.completed","item":{"type":"agent_message","text":"done"}}',
        b'{"type":"turn.completed"}',
    )))
    before = {path: path.read_bytes() for path in store.rglob("*") if path.is_file()}
    assert work.resume_session(state(), "floor", store) is None
    after = {path: path.read_bytes() for path in store.rglob("*") if path.is_file()}
    assert after == before


def test_resume_session_falls_back_to_authorized_builder_session_marker(tmp_path):
    fixture = state(f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=codex -->")
    assert work.resume_session(fixture, "floor", tmp_path / "missing") == SESSION


def test_vendor_qualified_builder_marker_recovers_without_a_bundle(tmp_path):
    store = tmp_path / "dispatches"
    store.mkdir()
    fixture = state(AFFIRMED, f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=claude -->")
    fixture.record_root = store
    work.validate_marker_claims(fixture)
    assert any(marker.name == "builder-session" for marker in fixture.issue_markers)
    assert work.resume_session(fixture, "floor", store) == SESSION

    legacy = state(AFFIRMED, f"<!-- tradecraft:builder-session:v1 session={SESSION} -->")
    legacy.record_root = store
    work.validate_marker_claims(legacy)
    assert not any(marker.name == "builder-session" for marker in legacy.issue_markers)


@pytest.mark.parametrize(("machine_vendor", "override_vendor"), [
    ("claude", None),
    ("codex", "claude"),
])
def test_marker_only_codex_session_cannot_handover_without_its_record(
        tmp_path, monkeypatch, machine_vendor, override_vendor):
    home = tmp_path / "home"
    (home / ".tradecraft").mkdir(parents=True)
    (home / ".tradecraft" / "implementer-vendor").write_bytes(
        (machine_vendor + "\n").encode()
    )
    monkeypatch.setattr(Path, "home", lambda: home)
    store = tmp_path / "dispatches"
    store.mkdir()
    texts = [AFFIRMED, f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=codex -->"]
    if override_vendor is not None:
        texts.append(f"<!-- tradecraft:model-override:v1 implementer={override_vendor}:chosen:high -->")
    fixture = state(*texts)
    fixture.record_root = store
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: pytest.fail("no root mutation"))
    with pytest.raises(work.WorkError, match="requires the predecessor dispatch bundle"):
        work.execute_stage(
            fixture, work.Decision("floor", True, "resume", "fixture"), tmp_path, None,
            "holder-session",
         floor_command="python fixture-check.py")


@pytest.mark.parametrize("stage", ["floor", "artifact"])
@pytest.mark.parametrize(("machine_vendor", "override_vendor", "outcome"), [
    ("absent", "claude", "refuse"),
    ("claude", "claude", "handover"),
    ("claude", "codex", "resume"),
])
def test_codex_lineage_requires_machine_trigger_and_honors_matching_override(
        tmp_path, monkeypatch, stage, machine_vendor, override_vendor, outcome):
    home = tmp_path / "home"
    (home / ".tradecraft").mkdir(parents=True)
    if machine_vendor != "absent":
        (home / ".tradecraft" / "implementer-vendor").write_bytes(
            (machine_vendor + "\n").encode()
        )
    monkeypatch.setattr(Path, "home", lambda: home)
    root = repository(tmp_path, "implementation")
    source_stage = "artifact" if stage == "artifact" else "build"
    role = "artifact_author" if stage == "artifact" else "implementer"
    texts = (AFFIRMED, ARTIFACT) if stage == "artifact" else (AFFIRMED,)
    effort = "high" if override_vendor == "claude" else "xhigh"
    fixture = state(
        *texts,
        f"<!-- tradecraft:model-override:v1 {role}={override_vendor}:chosen:{effort} -->",
    )
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root, stage=source_stage, session=SESSION)
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: (root, None, False))
    monkeypatch.setattr(work, "_runtime_argument",
                        lambda vendor, explicit=None: [f"--{vendor}", "fixture"])
    original_run = subprocess.run
    launches = []

    def capture(command, *args, **kwargs):
        if len(command) > 1 and Path(command[1]).name == "dispatch_implementer.py":
            launches.append(command)
            return subprocess.CompletedProcess(command, 0)
        return original_run(command, *args, **kwargs)

    monkeypatch.setattr(work.subprocess, "run", capture)
    monkeypatch.setattr(work, "_recipient_run", capture)
    decision = work.Decision(stage, True, "resume", "fixture")
    handover = work._handover_path(fixture, role, root, None)
    if outcome == "refuse":
        with pytest.raises(work.WorkError, match="machine switch") as error:
            work.execute_stage(fixture, decision, root, None, "holder", floor_command="python fixture-check.py")
        assert "~/.tradecraft/implementer-vendor" in str(error.value)
        assert launches == []
    else:
        assert work.execute_stage(fixture, decision, root, None, "holder", floor_command="python fixture-check.py") == 0
        command = launches[-1]
        assert command[command.index("--vendor") + 1] == override_vendor
        assert command[command.index("--model") + 1] == "chosen"
        assert command[command.index("--effort") + 1] == effort
        assert "model-override" in command[command.index("--vendor-source") + 1]
        assert "issue-comment" in command[command.index("--model-source") + 1]
        if outcome == "handover":
            assert command[command.index("--session-id") + 1] != SESSION
            assert "--resume" not in command
            assert json.loads(handover.read_bytes())["trigger"].startswith("machine file")
        else:
            assert command[command.index("--resume") + 1] == SESSION
            assert "--session-id" not in command
        assert len(launches) == 1
    assert handover.exists() == (outcome == "handover")


@pytest.mark.parametrize("stage", ["floor", "artifact"])
def test_codex_to_claude_handover_reserves_once_and_stays_claude_after_flip(
        tmp_path, monkeypatch, stage):
    home = tmp_path / "home"
    (home / ".tradecraft").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    setting = home / ".tradecraft" / "implementer-vendor"
    setting.write_bytes(b"claude\n")
    root = repository(tmp_path, "implementation")
    source_stage = "artifact" if stage == "artifact" else "build"
    role = "artifact_author" if stage == "artifact" else "implementer"
    texts = (AFFIRMED, ARTIFACT) if stage == "artifact" else (AFFIRMED,)
    fixture = state(*texts)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root, stage=source_stage, session=SESSION)
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: (root, None, False))
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, explicit=None: [f"--{vendor}", "fixture"])
    original_run = subprocess.run
    launches = []

    def capture(command, *args, **kwargs):
        if len(command) > 1 and Path(command[1]).name == "dispatch_implementer.py":
            launches.append(command)
            return subprocess.CompletedProcess(command, 0)
        return original_run(command, *args, **kwargs)

    monkeypatch.setattr(work.subprocess, "run", capture)
    monkeypatch.setattr(work, "_recipient_run", capture)
    decision = work.Decision(stage, True, "resume", "fixture")
    assert work.execute_stage(fixture, decision, root, None, "holder", floor_command="python fixture-check.py") == 0
    first = launches[-1]
    assert first[first.index("--vendor") + 1] == "claude"
    replacement = first[first.index("--session-id") + 1]
    assert "--resume" not in first
    assert work.execute_stage(fixture, decision, root, None, "holder", floor_command="python fixture-check.py") == 0
    retry = launches[-1]
    assert retry[retry.index("--session-id") + 1] == replacement
    assert len(launches) == 2
    handover = work._handover_path(fixture, role, root, None)
    value = json.loads(handover.read_bytes())
    value["phase"] = "completed"
    handover.write_bytes(json.dumps(value).encode())
    setting.write_bytes(b"codex\n")
    assert work.execute_stage(fixture, decision, root, None, "holder", floor_command="python fixture-check.py") == 0
    second = launches[-1]
    assert second[second.index("--vendor") + 1] == "claude"
    assert second[second.index("--resume") + 1] == replacement
    assert len(launches) == 3

    same_vendor = state(
        *texts, f"<!-- tradecraft:model-override:v1 {role}=claude:chosen:high -->"
    )
    same_vendor.record_root = fixture.record_root
    assert work.execute_stage(same_vendor, decision, root, None, "holder", floor_command="python fixture-check.py") == 0
    overridden = launches[-1]
    assert overridden[overridden.index("--vendor") + 1] == "claude"
    assert overridden[overridden.index("--model") + 1] == "chosen"
    assert overridden[overridden.index("--effort") + 1] == "high"
    assert "issue-comment" in overridden[overridden.index("--model-source") + 1]
    assert "issue-comment" in overridden[overridden.index("--effort-source") + 1]
    assert overridden[overridden.index("--resume") + 1] == replacement
    assert len(launches) == 4

    conflicting = state(
        *texts, f"<!-- tradecraft:model-override:v1 {role}=codex:chosen:xhigh -->"
    )
    conflicting.record_root = fixture.record_root
    before = handover.read_bytes()
    monkeypatch.setattr(
        work, "_handover_context",
        lambda *_a, **_k: pytest.fail("conflicting override must not assemble a handover"),
    )
    with pytest.raises(work.WorkError, match="override.*codex.*pinned Claude"):
        work.execute_stage(conflicting, decision, root, None, "holder", floor_command="python fixture-check.py")
    assert len(launches) == 4
    assert handover.read_bytes() == before


@pytest.mark.parametrize("stage", ["floor", "artifact"])
@pytest.mark.parametrize("machine_vendor", ["codex", "claude"])
@pytest.mark.parametrize("case", [
    "reserved", "no_launch_record", "observed", "completed_no_output",
    "missing_result", "missing_session", "missing_session_current_format",
])
def test_incomplete_handover_keeps_its_replacement_session(
        tmp_path, monkeypatch, stage, machine_vendor, case):
    current_format = case == "missing_session_current_format"
    if current_format:
        case = "missing_session"
    home = tmp_path / "home"
    (home / ".tradecraft").mkdir(parents=True)
    (home / ".tradecraft" / "implementer-vendor").write_bytes(
        (machine_vendor + "\n").encode()
    )
    monkeypatch.setattr(Path, "home", lambda: home)
    root = repository(tmp_path, "implementation")
    source_stage = "artifact" if stage == "artifact" else "build"
    role = "artifact_author" if stage == "artifact" else "implementer"
    fixture = state(AFFIRMED, ARTIFACT) if stage == "artifact" else state(AFFIRMED)
    store = tmp_path / "dispatches"
    fixture.record_root = store
    dispatch_bundle(store, stage=source_stage, session=SESSION)
    predecessor = str(store / source_stage / "result.md.run.json")
    handover = work._handover_path(fixture, role, root, None)
    handover.parent.mkdir(parents=True)
    handover.write_bytes(json.dumps({
        "schema_version": 1, "from_vendor": "codex", "to_vendor": "claude",
        "from_session": SESSION, "from_bundle": predecessor,
        "replacement_session": OTHER_SESSION,
        "phase": "reserved" if case == "reserved" else "unresolved",
    }).encode())
    attempt_request = store / stage / "handover-attempt.request.json"
    if case != "reserved":
        attempt_request.parent.mkdir(parents=True, exist_ok=True)
        attempt_request.write_bytes(json.dumps({
            "schema_version": 2, "work": "example/product#12", "stage": stage,
            "producer_version": "0.185.0" if stage == "artifact" else work.records.producer_version(),
            "dispatch_id": "handover-attempt", "root": str(root),
            "requested": {"vendor": "claude"},
            "handover": {
                "state": str(handover), "from_bundle": predecessor,
                "replacement_session": OTHER_SESSION, "phase": "fresh",
            },
        }).encode())
        if case != "missing_result":
            attempt_request.with_name("handover-attempt.run.json").write_bytes(
                json.dumps({
                    "schema_version": 2, "actual_vendor": "claude",
                    "outcome": (
                        "completed_no_output" if case == "completed_no_output" else "error"
                    ),
                    "completed_at": "2026-09-20T11:00:00+00:00",
                    "attempts": [{
                        "vendor": "claude", "launched": case != "no_launch_record",
                        "observed": {
                            "session_id": (
                                OTHER_SESSION if case in {"observed", "completed_no_output"}
                                else None
                            ),
                            "session_id_source": (
                                "claude JSON result.session_id"
                                if case in {"observed", "completed_no_output"} else None
                            ),
                        },
                    }],
                }).encode()
            )
    if current_format:
        predecessor_request = store / source_stage / "result.md.request.json"
        prior = json.loads(predecessor_request.read_bytes())
        prior.update(dispatch_id="predecessor", root=str(root), lineage_branch=None,
                     launched_at="2026-09-20T09:59:00+00:00")
        predecessor_request.write_bytes(json.dumps(prior).encode())
        predecessor_run = Path(predecessor)
        prior_run = json.loads(predecessor_run.read_bytes())
        prior_run["dispatch_id"] = "predecessor"
        predecessor_run.write_bytes(json.dumps(prior_run).encode())
        req = json.loads(attempt_request.read_bytes())
        req["launched_at"] = "2026-09-20T10:59:00+00:00"
        attempt_request.write_bytes(json.dumps(req).encode())
        run_path = attempt_request.with_name("handover-attempt.run.json")
        current_run = json.loads(run_path.read_bytes())
        identity = work.lifecycle.process_identity()
        identity["birth"] += "dead"
        current_run.update(lifecycle="completed", launcher_process=identity, dispatch_id="handover-attempt")
        run_path.write_bytes(json.dumps(current_run).encode())
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: (root, None, False))
    monkeypatch.setattr(work, "_runtime_argument",
                        lambda vendor, explicit=None: [f"--{vendor}", "fixture"])
    original_run = subprocess.run
    launches = []

    def capture(command, *args, **kwargs):
        if len(command) > 1 and Path(command[1]).name == "dispatch_implementer.py":
            launches.append(command)
            return subprocess.CompletedProcess(command, 0)
        return original_run(command, *args, **kwargs)

    monkeypatch.setattr(work.subprocess, "run", capture)
    monkeypatch.setattr(work, "_recipient_run", capture)
    decision = work.Decision(stage, True, "resume", "fixture")
    if case == "missing_result":
        # A newer unproved launch cannot be replaced, even by a reserved UUID.
        assert work.execute_stage(fixture, decision, root, None, "holder") == 0
        assert work.execute_stage(fixture, decision, root, None, "holder",
                                  handover_recovery_session=OTHER_SESSION) == 0
        assert launches == []
    elif case == "missing_session":
        with pytest.raises(work.WorkError) as error:
            work.execute_stage(fixture, decision, root, None, "holder", floor_command="python fixture-check.py")
        assert str(attempt_request) in str(error.value)
        assert OTHER_SESSION in str(error.value)
        assert "--handover-recovery-session" in str(error.value)
        assert launches == []
        with pytest.raises(work.WorkError, match="must name that exact session"):
            work.execute_stage(
                fixture, decision, root, None, "holder",
                handover_recovery_session=SESSION,
             floor_command="python fixture-check.py")
        assert work.execute_stage(
            fixture, decision, root, None, "holder",
            handover_recovery_session=OTHER_SESSION,
         floor_command="python fixture-check.py") == 0
        recovered = launches[-1]
        assert recovered[recovered.index("--resume") + 1] == OTHER_SESSION
        assert "--session-id" not in recovered
        assert len(launches) == 1
    else:
        assert work.execute_stage(fixture, decision, root, None, "holder", floor_command="python fixture-check.py") == 0
        command = launches[-1]
        assert command[command.index("--vendor") + 1] == "claude"
        assert command[command.index(
            "--session-id" if case in {"reserved", "no_launch_record"} else "--resume"
        ) + 1] == OTHER_SESSION
        if case == "completed_no_output":
            assert command[command.index("--handover-state") + 1] == str(handover)
        assert len(launches) == 1
    assert json.loads(handover.read_bytes())["replacement_session"] == OTHER_SESSION


def test_unavailable_claude_does_not_reserve_handover_before_a_retry(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".tradecraft").mkdir(parents=True)
    (home / ".tradecraft" / "implementer-vendor").write_bytes(b"claude\n")
    monkeypatch.setattr(Path, "home", lambda: home)
    root = repository(tmp_path, "implementation")
    fixture = state(AFFIRMED)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root, stage="build", session=SESSION)
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: (root, None, False))
    available = False

    def runtime(vendor, explicit=None):
        if vendor == "claude" and not available:
            return ["--claude-unavailable-reason", "Claude CLI not installed"]
        return [f"--{vendor}", "fixture"]

    monkeypatch.setattr(work, "_runtime_argument", runtime)
    original_run = subprocess.run
    launches = []

    def capture(command, *args, **kwargs):
        if len(command) > 1 and Path(command[1]).name == "dispatch_implementer.py":
            launches.append(command)
            return subprocess.CompletedProcess(command, 1 if not available else 0)
        return original_run(command, *args, **kwargs)

    monkeypatch.setattr(work.subprocess, "run", capture)
    monkeypatch.setattr(work, "_recipient_run", capture)
    decision = work.Decision("floor", True, "resume", "fixture")
    assert work.execute_stage(fixture, decision, root, None, "holder", floor_command="python fixture-check.py") == 1
    handover = work._handover_path(fixture, "implementer", root, None)
    assert not handover.exists()
    assert "--claude-unavailable-reason" in launches[-1]
    available = True
    assert work.execute_stage(fixture, decision, root, None, "holder", floor_command="python fixture-check.py") == 0
    assert "--session-id" in launches[-1]
    assert json.loads(handover.read_bytes())["phase"] == "reserved"


def test_resume_without_bundle_or_marker_returns_a_non_dispatching_decision(
        tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(work, "resume_session", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        work, "_recipient_run",
        lambda *_args, **_kwargs: pytest.fail("a missing resume session must not launch"),
    )
    decision = work.Decision("floor", True, "resume", "current-head-floor-missing-or-red")
    assert work.execute_stage(
        state(AFFIRMED, pr=True), decision, tmp_path, None, "holder-session"
    , floor_command="python fixture-check.py") == 0
    returned = json.loads(capsys.readouterr().out)
    assert {key: returned[key] for key in (
        "continuity", "detail", "dispatch", "reason", "stage"
    )} == {
        "continuity": None,
        "detail": (
            "stage=floor; supply=a matching dispatch bundle or authorized "
            "builder-session marker"
        ),
        "dispatch": False,
        "reason": "resume-session-missing-for-floor",
        "stage": "floor",
    }


def test_build_launch_without_holder_identity_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(
        work, "_recipient_run",
        lambda *_args, **_kwargs: pytest.fail("missing holder identity must not launch"),
    )
    decision = work.Decision("build", True, "fresh", "pull-request-absent")
    assert work.execute_stage(state(), decision, tmp_path, None, floor_command="python fixture-check.py") == 0
    returned = json.loads(capsys.readouterr().out)
    assert returned["reason"] == "holder-session-id-required-for-build"
    assert "--holder-session-id" in returned["detail"]


def test_dispatching_use_without_registration_names_absence_before_prompt_or_launch(
        tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    def fail(*_args, **_kwargs):
        pytest.fail("a use handoff must not build a prompt or launch")

    monkeypatch.setattr(work, "_dispatch_root", fail)
    monkeypatch.setattr(work, "judging_root", fail)
    monkeypatch.setattr(work, "_stage_prompt", fail)
    monkeypatch.setattr(work.subprocess, "run", fail)
    monkeypatch.setattr(work, "_recipient_run", fail)

    decision = work.Decision("use", True, "fresh", "externally-constructed-use")
    assert work.execute_stage(state(pr=True), decision, tmp_path, None, floor_command="python fixture-check.py") == 0
    returned = json.loads(capsys.readouterr().out)
    assert (returned["stage"], returned["dispatch"], returned["continuity"],
            returned["reason"]) == ("use", False, None, "use-requires-holder-job-and-tree")
    assert "--dispatch and --tree-metadata" in returned["detail"]
    assert str(tmp_path.resolve()) not in returned["detail"]
    assert SHA not in returned["detail"]


def test_use_handoff_names_registered_implementation_root_and_revision(
        tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, _branch = work.create_implementation_root(
        holder, "example/product", 12, None, "holder-session"
    )
    revision = git(implementation, "rev-parse", "HEAD").stdout.decode().strip()
    fixture = state(
        AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR.replace(SHA, revision), pr=True
    )
    fixture.pr["head"]["sha"] = revision
    fixture.pr["draft"] = False
    fixture.pr_comments.append({"body": "review complete", "user": {"login": REVIEWER}})

    assert work.execute_stage(
        fixture, work.decide(fixture, RULES), holder, None
    , floor_command="python fixture-check.py") == 0
    returned = json.loads(capsys.readouterr().out)
    assert (returned["stage"], returned["dispatch"], returned["continuity"],
            returned["reason"]) == ("use", False, None, "pull-request-use-absent")
    assert str(implementation) in returned["detail"]
    assert revision in returned["detail"]


def test_use_handoff_migrates_legacy_registration_and_names_the_proof_gap(
        tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, branch = work.create_implementation_root(
        holder, "example/product", 12, None, "holder-session"
    )
    legacy = registry_row(implementation, holder, branch)
    legacy.pop("holder_root")
    legacy.pop("branch")
    write_registry_rows([legacy])
    revision = git(implementation, "rev-parse", "HEAD").stdout.decode().strip()
    fixture = state(
        AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR.replace(SHA, revision), pr=True
    )
    fixture.pr["head"]["sha"] = revision
    fixture.pr["draft"] = False
    fixture.pr_comments.append({"body": "review complete", "user": {"login": REVIEWER}})

    assert work.execute_stage(
        fixture, work.decide(fixture, RULES), holder, None
    , floor_command="python fixture-check.py") == 0

    returned = json.loads(capsys.readouterr().out)
    assert (returned["stage"], returned["dispatch"], returned["continuity"]) == (
        "use", False, None,
    )
    assert str(implementation) in returned["detail"]
    assert work.MIGRATION_NOTICE in returned["detail"]
    recorded = work.read_registry()["worktrees"][0]
    assert recorded["holder_root"] == str(holder)
    assert recorded["branch"] == branch


@pytest.mark.parametrize("override,model,effort,source", [
    ("", "claude-opus-5-5", "max", "work entrance use-consumer default"),
    ("<!-- tradecraft:model-override:v1 use_consumer=claude:use-owner:high -->",
     "use-owner", "high", "issue-comment:unknown"),
])
@pytest.mark.parametrize("carried", [False, True])
def test_run_use_launches_only_with_the_holder_job_and_validated_tree(
        tmp_path, monkeypatch, override, model, effort, source, carried):
    producer_calls = []

    def producer_vendor(*_args, **kwargs):
        producer_calls.append(kwargs)
        return "codex", "builder bundle"

    monkeypatch.setattr(work, "_producer_vendor", producer_vendor)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, _branch = work.create_implementation_root(
        holder, "example/product", 12, None, "holder-session"
    )
    (implementation / "job.md").write_bytes(b"consumer surface\n")
    (implementation / "SKILL.md").write_bytes(b"loading surface\n")
    (implementation / ".gitattributes").write_bytes(b"* text=auto eol=lf\n")
    git(implementation, "add", "job.md", "SKILL.md", ".gitattributes")
    git(implementation, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "consumer")
    output = tmp_path / "trees" / "consumer"
    metadata = work.recipient_tree.create_consumer_tree(
        source=implementation, output=output, work="example/product#12",
        producer_version=work.records.producer_version(), mode="adopter", paths=["job.md"],
        loading_surfaces=["SKILL.md"], front_page=None, root_instructions=None,
        directed_paths=[], exclusions=[], deny_texts=[], records_home=home / ".tradecraft",
    )
    dispatch = tmp_path / "use-job.md"
    dispatch.write_bytes(b"Use the result and return a session note.\n")
    launches = []
    original_run = subprocess.run

    def run(command, *args, **kwargs):
        if len(command) > 1 and Path(command[1]).name == "dispatch_seat.py":
            launches.append(command)
            return subprocess.CompletedProcess(command, 0)
        return original_run(command, *args, **kwargs)

    monkeypatch.setattr(work.subprocess, "run", run)
    monkeypatch.setattr(work, "_recipient_run", run)
    monkeypatch.setattr(
        work, "_runtime_argument", lambda vendor: [f"--{vendor}", f"/{vendor}-fixture"]
    )
    fixture = state(AFFIRMED, override, pr=True, draft=False)
    if carried:
        marker = work.Marker("use", {"head": "b" * 40, "status": "pass", "changed": "false", "staffing_status": "qualified"}, "passing original note", PRODUCER)
        fixture.applicable_use = marker
        fixture.use_application = {"applicability": "ancestor", "carried": True, "lawful": True}
        dispatch.write_bytes(b"Run another use: base changed a dependency the file overlap misses.\n")
    assert work.execute_stage(
        fixture,
        work.Decision("use", True, "fresh", "holder-named-stage"),
        holder, None, dispatch_path=dispatch, tree_metadata=metadata,
     floor_command="python fixture-check.py") == 0
    assert len(launches) == 1
    assert producer_calls == [{
        "revision": git(implementation, "rev-parse", "HEAD").stdout.decode().strip(),
        "source_root": implementation,
    }]
    command = launches[0]
    assert Path(command[command.index("--dispatch") + 1]) == dispatch.resolve()
    assert Path(command[command.index("--root") + 1]) == output.resolve()
    assert command[command.index("--classification") + 1] == "cold"
    assert command[command.index("--requires") + 1] == "execute"
    assert command[command.index("--claude-model") + 1] == model
    assert command[command.index("--claude-effort") + 1] == effort
    assert command[command.index("--claude-effort-source") + 1] == source
    assert command[command.index("--codex-model") + 1] == work.dispatch_seat.DEFAULT_MODELS["codex"]
    assert command[command.index("--codex-model-source") + 1] == "dispatch_seat default"
    assert command[command.index("--claude") + 1] == "/claude-fixture"


def test_tree_revision_requires_0_154_before_source_resolution(tmp_path, monkeypatch):
    args = work.parser().parse_args([
        "tree", "--repo", "example/product", "--issue", "12", "--root", str(tmp_path),
        "--revision", SHA, "--mode", "adopter", "--output", str(tmp_path / "tree"),
        "--path", "README.md", "--loading-surface", "README.md",
    ])
    monkeypatch.setattr(work.records, "producer_version", lambda: "0.153.0")
    monkeypatch.setattr(
        work, "_landed_revision_source",
        lambda *_args, **_kwargs: pytest.fail("unsafe version must refuse before source access"),
    )

    with pytest.raises(work.WorkError) as raised:
        work._tree_command(args, tmp_path, object())

    assert "required=0.154.0" in str(raised.value)
    assert "mechanism=landed revision consumer tree" in str(raised.value)


def test_registered_tree_keeps_its_earlier_version_boundary(tmp_path, monkeypatch, capsys):
    output = tmp_path / "tree"
    metadata = output.with_name("tree.tradecraft-tree.json")
    args = work.parser().parse_args([
        "tree", "--repo", "example/product", "--issue", "12", "--root", str(tmp_path),
        "--mode", "adopter", "--output", str(output), "--path", "README.md",
        "--loading-surface", "README.md",
    ])
    monkeypatch.setattr(work.records, "producer_version", lambda: "0.153.0")
    monkeypatch.setattr(
        work, "resolve_implementation_root",
        lambda *_args, **_kwargs: (tmp_path / "source", "tradecraft/12-fixture", False),
    )

    def create_consumer_tree(**values):
        assert values["registration_used"] is True
        return metadata

    monkeypatch.setattr(work.recipient_tree, "create_consumer_tree", create_consumer_tree)

    assert work._tree_command(args, tmp_path, FakeTransport(tree_reads())) == 0
    assert json.loads(capsys.readouterr().out)["producer_version"] == "0.153.0"


def test_tree_revision_and_run_use_need_no_registration(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: ("codex", "landed builder bundle"))
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    (holder / "job.md").write_bytes(b"consumer surface\n")
    (holder / "SKILL.md").write_bytes(b"loading surface\n")
    (holder / ".gitattributes").write_bytes(b"* text=auto eol=lf\n")
    git(holder, "add", "job.md", "SKILL.md", ".gitattributes")
    git(holder, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "landed consumer")
    revision = git(holder, "rev-parse", "HEAD").stdout.decode().strip()
    branch = git(holder, "symbolic-ref", "--short", "HEAD").stdout.decode().strip()
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], stdin=subprocess.DEVNULL,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    git(holder, "remote", "add", "origin", str(remote))
    git(holder, "push", "--set-upstream", "origin", branch)
    transport = FakeTransport({
        "repos/example/product": {"default_branch": branch}, **tree_reads(),
    })
    output = tmp_path / "trees" / "consumer"
    args = work.parser().parse_args([
        "tree", "--repo", "example/product", "--issue", "12", "--root", str(holder),
        "--revision", revision, "--mode", "adopter", "--output", str(output),
        "--path", "job.md", "--loading-surface", "SKILL.md",
    ])
    monkeypatch.setattr(
        work, "resolve_implementation_root",
        lambda *_args, **_kwargs: pytest.fail("named revision must not read registration"),
    )
    assert work.run(args, transport=transport) == 0
    # The holder passes the record path `tree` printed.
    metadata = Path(json.loads(capsys.readouterr().out)["tree_metadata"])
    assert [entry.name for entry in output.parent.iterdir()] == ["consumer"]
    claim = json.loads(metadata.read_bytes())
    assert claim["source_revision"] == revision
    assert claim["registration_used"] is False

    dispatch = tmp_path / "job.txt"
    dispatch.write_bytes(b"Use the delivered mechanism on a real job.\n")
    launches = []
    monkeypatch.setattr(
        work, "_runtime_argument", lambda vendor: [f"--{vendor}", sys.executable]
    )
    original_run = subprocess.run
    def capture_seat(command, *run_args, **run_kwargs):
        if len(command) > 1 and Path(command[1]).name == "dispatch_seat.py":
            launches.append(command)
            return subprocess.CompletedProcess(command, 0)
        return original_run(command, *run_args, **run_kwargs)
    monkeypatch.setattr(work.subprocess, "run", capture_seat)
    monkeypatch.setattr(work, "_recipient_run", capture_seat)
    assert work.execute_stage(
        state(AFFIRMED), work.Decision("use", True, "fresh", "holder-named-stage"),
        holder, None, dispatch_path=dispatch, tree_metadata=metadata, transport=transport,
     floor_command="python fixture-check.py") == 0
    assert len(launches) == 1
    assert Path(launches[0][launches[0].index("--root") + 1]) == output.resolve()


def test_run_use_refuses_recomputed_metadata_for_an_unlanded_commit(
        tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    (holder / "job.md").write_bytes(b"landed consumer\n")
    (holder / "SKILL.md").write_bytes(b"loading surface\n")
    (holder / ".gitattributes").write_bytes(b"* text=auto eol=lf\n")
    git(holder, "add", "job.md", "SKILL.md", ".gitattributes")
    git(holder, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "landed consumer")
    branch = git(holder, "symbolic-ref", "--short", "HEAD").stdout.decode().strip()
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], stdin=subprocess.DEVNULL,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    git(holder, "remote", "add", "origin", str(remote))
    git(holder, "push", "--set-upstream", "origin", branch)

    (holder / "job.md").write_bytes(b"unlanded consumer\n")
    git(holder, "add", "job.md")
    git(holder, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "unlanded consumer")
    unlanded = git(holder, "rev-parse", "HEAD").stdout.decode().strip()
    output = tmp_path / "trees" / "consumer"
    metadata = work.recipient_tree.create_consumer_tree(
        source=holder, output=output, work="example/product#12",
        producer_version=work.records.producer_version(), mode="adopter", paths=["job.md"],
        loading_surfaces=["SKILL.md"], front_page=None, root_instructions=None,
        directed_paths=[], exclusions=[], deny_texts=[], source_revision=unlanded,
        registration_used=False, records_home=home / ".tradecraft",
    )
    dispatch = tmp_path / "job.txt"
    dispatch.write_bytes(b"Use the delivered mechanism on a real job.\n")
    launches = []
    original_run = subprocess.run

    def capture_seat(command, *run_args, **run_kwargs):
        if len(command) > 1 and Path(command[1]).name == "dispatch_seat.py":
            launches.append(command)
            return subprocess.CompletedProcess(command, 0)
        return original_run(command, *run_args, **run_kwargs)

    monkeypatch.setattr(work.subprocess, "run", capture_seat)
    monkeypatch.setattr(work, "_recipient_run", capture_seat)
    transport = FakeTransport({
        "repos/example/product": {"default_branch": branch},
    })

    assert work.execute_stage(
        state(AFFIRMED), work.Decision("use", True, "fresh", "holder-named-stage"),
        holder, None, dispatch_path=dispatch, tree_metadata=metadata, transport=transport,
     floor_command="python fixture-check.py") == 0

    returned = json.loads(capsys.readouterr().out)
    assert returned["reason"] == "consumer-tree-unproved-for-use"
    assert "not reachable" in returned["detail"]
    assert launches == []


def test_tree_revision_refuses_an_unlanded_commit_before_creating_output(
        tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    holder = repository(tmp_path, "holder")
    branch = git(holder, "symbolic-ref", "--short", "HEAD").stdout.decode().strip()
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], stdin=subprocess.DEVNULL,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    git(holder, "remote", "add", "origin", str(remote))
    git(holder, "push", "--set-upstream", "origin", branch)
    git(holder, "checkout", "-b", "side")
    (holder / "side.txt").write_bytes(b"not landed\n")
    git(holder, "add", "side.txt")
    git(holder, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "side")
    revision = git(holder, "rev-parse", "HEAD").stdout.decode().strip()
    output = tmp_path / "trees" / "consumer"
    args = work.parser().parse_args([
        "tree", "--repo", "example/product", "--issue", "12", "--root", str(holder),
        "--revision", revision, "--mode", "adopter", "--output", str(output),
        "--path", "fixture.txt", "--loading-surface", ".gitignore",
    ])
    with pytest.raises(work.WorkError, match="not reachable"):
        work.run(args, transport=FakeTransport({
            "repos/example/product": {"default_branch": branch}, **tree_reads(),
        }))
    assert not output.exists()
    assert not (tmp_path / "home" / ".tradecraft" / "trees").exists()


def tree_reads(repo="example/product", issue=12, pulls=(), *, failing=None):
    """The three reads `tree` makes to learn the change's open pull request."""
    reads = {f"repos/{repo}/issues/{issue}": {"number": issue, "state": "open", "body": ""},
             f"repos/{repo}/issues/{issue}/comments": [],
             **listing(f"repos/{repo}", issue, list(pulls))}
    if failing is not None:
        reads[failing.format(repo=repo, issue=issue)] = work.WorkError("503 fixture read failed")
    return reads


def registered_consumer(tmp_path, monkeypatch):
    """A holder with a registered implementation carrying a consumer surface."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: ("codex", "builder bundle"))
    holder = repository(tmp_path, "holder")
    implementation, _branch = work.create_implementation_root(
        holder, "example/product", 12, None, "holder-session"
    )
    (implementation / "job.md").write_bytes(b"consumer surface\n")
    (implementation / "SKILL.md").write_bytes(b"loading surface\n")
    (implementation / ".gitattributes").write_bytes(b"* text=auto eol=lf\n")
    git(implementation, "add", "job.md", "SKILL.md", ".gitattributes")
    git(implementation, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "consumer")
    return holder, home / ".tradecraft"


def tree_arguments(holder, output, issue=12):
    return work.parser().parse_args([
        "tree", "--repo", "example/product", "--issue", str(issue), "--root", str(holder),
        "--mode", "adopter", "--output", str(output), "--path", "job.md", "--loading-surface", "SKILL.md",
    ])


def built_tree(holder, output, capsys, transport=None):
    assert work.run(tree_arguments(holder, output), transport=transport or FakeTransport(tree_reads())) == 0
    return Path(json.loads(capsys.readouterr().out)["tree_metadata"])


def launch_use(holder, metadata, tmp_path, monkeypatch, capsys):
    """Run `run use` on a tree record; return the seats launched and the stage's report."""
    dispatch = tmp_path / "use-job.md"
    dispatch.write_bytes(b"Use the result and return a session note.\n")
    launches = []
    original_run = subprocess.run

    def run(command, *args, **kwargs):
        if len(command) > 1 and Path(command[1]).name == "dispatch_seat.py":
            launches.append(command)
            return subprocess.CompletedProcess(command, 0)
        return original_run(command, *args, **kwargs)

    monkeypatch.setattr(work.subprocess, "run", run)
    monkeypatch.setattr(work, "_recipient_run", run)
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor: [f"--{vendor}", f"/{vendor}-fixture"])
    capsys.readouterr()
    assert work.execute_stage(
        state(AFFIRMED, pr=True, draft=False), work.Decision("use", True, "fresh", "holder-named-stage"),
        holder, None, dispatch_path=dispatch, tree_metadata=metadata,
        floor_command="python fixture-check.py") == 0
    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    return launches, (json.loads(lines[-1]) if lines else {})


def test_a_registered_tree_keeps_only_itself_in_its_folder_and_its_record_in_the_entrances_records(
        tmp_path, monkeypatch, capsys):
    holder, records_home = registered_consumer(tmp_path, monkeypatch)
    output = tmp_path / "trees" / "consumer"
    metadata = built_tree(holder, output, capsys)
    assert [entry.name for entry in output.parent.iterdir()] == ["consumer"]
    assert metadata.is_file() and metadata.is_relative_to(records_home.resolve() / "trees")
    assert not metadata.is_relative_to(output.parent.resolve())
    launches, _report = launch_use(holder, metadata, tmp_path, monkeypatch, capsys)
    assert len(launches) == 1
    assert Path(launches[0][launches[0].index("--root") + 1]) == output.resolve()


@pytest.mark.parametrize("place", ["home", "records"])
def test_tree_refuses_a_folder_holding_the_entrances_records_or_one_inside_them(
        tmp_path, monkeypatch, capsys, place):
    holder, records_home = registered_consumer(tmp_path, monkeypatch)
    output = (tmp_path / "home" / "tree") if place == "home" else records_home / "tree"
    with pytest.raises(work.WorkError, match="entrance's records"):
        built_tree(holder, output, capsys)
    assert not output.exists() and not (records_home / "trees").exists()


@pytest.mark.parametrize("damage", ["edited", "another-tree"])
def test_run_use_refuses_an_edited_record_or_one_naming_another_tree(
        tmp_path, monkeypatch, capsys, damage):
    holder, _records_home = registered_consumer(tmp_path, monkeypatch)
    metadata = built_tree(holder, tmp_path / "trees" / "first", capsys)
    if damage == "edited":
        content = bytearray(metadata.read_bytes())
        content[content.index(b'"mode": "adopter"') + 10] ^= 1
        metadata.write_bytes(bytes(content))
    else:
        second = built_tree(holder, tmp_path / "trees" / "second", capsys)
        second.write_bytes(metadata.read_bytes())
        metadata = second
    launches, report = launch_use(holder, metadata, tmp_path, monkeypatch, capsys)
    assert launches == [] and report["reason"] == "consumer-tree-unproved-for-use"


@pytest.mark.parametrize("beside", ["own", "another-change", "former"])
def test_run_use_refuses_a_tree_with_a_record_beside_it_naming_the_file_and_the_rebuild(
        tmp_path, monkeypatch, capsys, beside):
    holder, _records_home = registered_consumer(tmp_path, monkeypatch)
    output = tmp_path / "trees" / "consumer"
    metadata = built_tree(holder, output, capsys)
    former = work.recipient_tree.former_record_path(output)
    if beside == "another-change":
        value = json.loads(metadata.read_bytes())
        value["work"] = "example/product#13"
        former.write_bytes(json.dumps(value).encode())
    else:
        former.write_bytes(metadata.read_bytes())
    if beside == "former":
        # Laid out as entrances before this layout built it, its record passed from beside the tree.
        metadata.unlink()
        metadata = former
    launches, report = launch_use(holder, metadata, tmp_path, monkeypatch, capsys)
    assert launches == [] and report["reason"] == "consumer-tree-unproved-for-use"
    assert str(former.resolve()) in report["detail"] and "rebuild" in report["detail"]
    assert "remove that file" in report["detail"]
    assert "work.py tree" in report["detail"]


def test_run_use_refuses_a_tree_whose_folder_holds_a_sibling_trees_former_record(
        tmp_path, monkeypatch, capsys):
    holder, _records_home = registered_consumer(tmp_path, monkeypatch)
    output = tmp_path / "trees" / "before"
    metadata = built_tree(holder, output, capsys)
    # The older sibling tree kept its record beside it; it names that tree's change.
    sibling = work.recipient_tree.former_record_path(tmp_path / "trees" / "after")
    sibling.write_bytes(metadata.read_bytes())
    launches, report = launch_use(holder, metadata, tmp_path, monkeypatch, capsys)
    assert launches == [] and report["reason"] == "consumer-tree-unproved-for-use"
    assert str(sibling.resolve()) in report["detail"] and "rebuild" in report["detail"]
    with pytest.raises(work.WorkError, match="remove that file"):
        built_tree(holder, tmp_path / "trees" / "third", capsys)


def test_tree_refuses_to_rebuild_beside_the_entrances_former_record_until_it_is_removed(
        tmp_path, monkeypatch, capsys):
    holder, records_home = registered_consumer(tmp_path, monkeypatch)
    output = tmp_path / "trees" / "consumer"
    former = work.recipient_tree.former_record_path(output)
    former.parent.mkdir(parents=True)
    former.write_bytes(b"{}\n")
    with pytest.raises(work.WorkError) as raised:
        built_tree(holder, output, capsys)
    assert str(former.resolve()) in str(raised.value) and "remove that file" in str(raised.value)
    assert not output.exists() and not (records_home / "trees").exists()
    former.unlink()
    metadata = built_tree(holder, output, capsys)
    launches, _report = launch_use(holder, metadata, tmp_path, monkeypatch, capsys)
    assert len(launches) == 1


def test_run_use_launches_with_a_job_fixture_and_a_second_tree_beside_the_tree(
        tmp_path, monkeypatch, capsys):
    holder, _records_home = registered_consumer(tmp_path, monkeypatch)
    output = tmp_path / "trees" / "consumer"
    metadata = built_tree(holder, output, capsys)
    built_tree(holder, tmp_path / "trees" / "after", capsys)
    (output.parent / "fixture.json").write_bytes(b"{}\n")
    launches, _report = launch_use(holder, metadata, tmp_path, monkeypatch, capsys)
    assert len(launches) == 1


@pytest.mark.parametrize("named", [("t", "tree484I1"), ("work-484", "tree")])
def test_tree_refuses_a_path_whose_two_folders_carry_the_issue_number_before_building(
        tmp_path, monkeypatch, named):
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(work, "resolve_implementation_root",
                        lambda *_a, **_k: pytest.fail("a refused path builds nothing"))
    base = tmp_path / "base"
    output = base.joinpath(*named)
    args = tree_arguments(tmp_path, output, issue=484)
    with pytest.raises(work.WorkError, match="484") as raised:
        work._tree_command(args, tmp_path, FakeTransport(tree_reads(issue=484)))
    assert repr(named[0] if "484" in named[0] else named[1]) in str(raised.value)
    assert not base.exists() and not (home / ".tradecraft" / "trees").exists()


@pytest.mark.parametrize(("issue", "named"), [
    (484, ("u1484b2", "tree")),
    # 97 is a whole run only in a folder above the tree's folder.
    (97, ("c0-97-ab12", "scratchpad", "useA", "tree")),
])
def test_tree_builds_where_the_number_is_part_of_a_longer_run_or_only_higher_up(
        tmp_path, monkeypatch, issue, named):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    built = []
    monkeypatch.setattr(work, "resolve_implementation_root",
                        lambda *_a, **_k: (tmp_path / "source", "tradecraft/fixture", False))
    monkeypatch.setattr(work.recipient_tree, "create_consumer_tree",
                        lambda **values: built.append(values["output"]) or tmp_path / "record.json")
    output = (tmp_path / "base").joinpath(*named)
    args = tree_arguments(tmp_path, output, issue=issue)
    assert work._tree_command(args, tmp_path, FakeTransport(tree_reads(issue=issue))) == 0
    assert built == [output]


@pytest.mark.parametrize("failing", [None, "repos/{repo}/issues/{issue}", "repos/{repo}/issues/{issue}/comments",
                                     "repos/{repo}/issues/{issue}/timeline?per_page=100"])
def test_tree_refuses_a_folder_naming_the_open_pull_request_and_fails_closed_without_it(
        tmp_path, monkeypatch, failing):
    home = tmp_path / "home"
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(work, "resolve_implementation_root",
                        lambda *_a, **_k: pytest.fail("a refused path builds nothing"))
    pull = {"number": 512, "state": "open", "merged_at": None, "body": "Closes #12",
            "head": {"ref": "tradecraft/12-fixture"}}
    output = tmp_path / "base" / ("pr512" if failing is None else "plain") / "tree"
    with pytest.raises(work.WorkError, match="512" if failing is None else "open pull request") as raised:
        work._tree_command(tree_arguments(tmp_path, output),
                           tmp_path, FakeTransport(tree_reads(pulls=[pull], failing=failing)))
    if failing is None:
        assert "'pr512'" in str(raised.value)
    assert not (tmp_path / "base").exists() and not (home / ".tradecraft" / "trees").exists()


@pytest.mark.parametrize("timeout, expected", [(None, "7200"), (42.5, "42.5")])
def test_build_launch_forwards_holder_identity_and_timeout_to_the_launcher(
        tmp_path, monkeypatch, timeout, expected):
    commands = []
    branch = "tradecraft/12-fixture"
    monkeypatch.setattr(work, "_dispatch_root", lambda *_args: (tmp_path, branch, False))
    monkeypatch.setattr(work, "_attached_branch", lambda _root: branch)
    runtime = Path(sys.executable).resolve()
    monkeypatch.setattr(
        work, "_recipient_run",
        lambda command, **_kwargs: commands.append(command) or subprocess.CompletedProcess(command, 0),
    )
    decision = work.Decision("build", True, "fresh", "pull-request-absent")
    fixture = state(
        AFFIRMED,
        "<!-- tradecraft:model-override:v1 implementer=codex:gpt-owner:high -->",
    )
    assert work.execute_stage(
        fixture, decision, tmp_path, "2", "stable-holder-token", codex_path=runtime,
        timeout_seconds=timeout,
        floor_command="python fixture-check.py",
    ) == 0
    assert commands[0][commands[0].index("--holder-session-id") + 1] == "stable-holder-token"
    assert commands[0][commands[0].index("--root") + 1] == str(tmp_path)
    assert commands[0][commands[0].index("--timeout-seconds") + 1] == expected
    assert commands[0][commands[0].index("--model") + 1] == "gpt-owner"
    assert commands[0][commands[0].index("--effort") + 1] == "high"
    assert commands[0][commands[0].index("--model-source") + 1] == "issue-comment:unknown"
    assert commands[0][commands[0].index("--effort-source") + 1] == "issue-comment:unknown"
    assert Path(commands[0][commands[0].index("--codex") + 1]) == runtime


def test_run_parser_accepts_timeout_and_explicit_runtime_paths(tmp_path):
    runtime = Path(sys.executable).resolve()
    args = work.parser().parse_args([
        "run", "build", "--repo", "acme/widget", "--issue", "3",
        "--root", str(tmp_path), "--timeout-seconds", "42.5",
        "--claude", str(runtime), "--codex", str(runtime),
    ])
    assert args.timeout_seconds == 42.5
    assert args.claude == runtime
    assert args.codex == runtime


def test_invalid_explicit_runtime_refuses_before_root_selection(tmp_path, monkeypatch):
    monkeypatch.setattr(
        work, "_dispatch_root",
        lambda *_args, **_kwargs: pytest.fail("invalid runtime must refuse before root access"),
    )

    with pytest.raises(work.WorkError, match="--codex does not name a file"):
        work.execute_stage(
            state(AFFIRMED),
            work.Decision("build", True, "fresh", "holder-named-stage"),
            tmp_path, None, "holder-session", codex_path=tmp_path / "missing-codex",
         floor_command="python fixture-check.py")


def test_resume_marker_equal_to_holder_identity_is_rejected(
        tmp_path, monkeypatch, capsys):
    fixture = state(f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=codex -->", pr=True)
    monkeypatch.setattr(work, "resume_session", lambda *_args, **_kwargs: SESSION)
    monkeypatch.setattr(
        work, "_recipient_run",
        lambda *_args, **_kwargs: pytest.fail("holder session must not resume as builder"),
    )
    decision = work.Decision("floor", True, "resume", "current-head-floor-missing-or-red")
    assert work.execute_stage(fixture, decision, tmp_path, None, SESSION, floor_command="python fixture-check.py") == 0
    returned = json.loads(capsys.readouterr().out)
    assert returned["reason"] == "resume-session-identifies-holder-for-floor"


@pytest.mark.parametrize("timeout, expected", [(None, "3600"), (42.5, "42.5")])
def test_execute_stage_passes_the_recovered_session_to_the_implementer(
        tmp_path, monkeypatch, timeout, expected):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    fixture = state(AFFIRMED, pr=True)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root)
    commands = []
    monkeypatch.setattr(work, "resume_session", lambda *_args, **_kwargs: SESSION)
    monkeypatch.setattr(
        work, "_dispatch_root", lambda *_args: (
            tmp_path, "tradecraft/12-fixture", False
        )
    )
    monkeypatch.setattr(work, "_attached_branch", lambda _root: "tradecraft/12-fixture")

    def run(command, **_kwargs):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(work.subprocess, "run", run)
    monkeypatch.setattr(work, "_recipient_run", run)
    decision = work.Decision("floor", True, "resume", "current-head-floor-missing-or-red")
    assert work.execute_stage(
        fixture, decision, tmp_path, None, "holder-session", timeout_seconds=timeout,
        floor_command="python fixture-check.py",
    ) == 0
    assert commands[0][commands[0].index("--holder-session-id") + 1] == "holder-session"
    assert commands[0][commands[0].index("--resume") + 1] == SESSION
    assert commands[0][commands[0].index("--timeout-seconds") + 1] == expected


def test_judging_root_is_empty_detached_and_removes_it_afterward(tmp_path):
    root = tmp_path / "repository"
    root.mkdir()
    subprocess.run(["git", "init", str(root)], stdin=subprocess.DEVNULL,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    (root / "fixture.txt").write_bytes(b"fixture\n")
    subprocess.run(["git", "-C", str(root), "add", "fixture.txt"], stdin=subprocess.DEVNULL,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    subprocess.run([
        "git", "-C", str(root), "-c", "user.name=fixture",
        "-c", "user.email=fixture@example.com", "commit", "-m", "fixture",
    ], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    with work.judging_root(root.resolve()) as recipient:
        recipient_path = recipient
        assert recipient != root.resolve()
        head = subprocess.run(
            ["git", "-C", str(recipient), "symbolic-ref", "-q", "HEAD"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        assert head.returncode == 1
        assert not (recipient / "fixture.txt").exists()
        assert git(recipient, "rev-list", "--count", "HEAD").stdout.strip() == b"1"
        assert git(recipient, "remote").stdout.strip() == b""
        assert (recipient / ".git").resolve() != (root / ".git").resolve()
    assert not recipient_path.exists()


# The handoff and the send-back run only on the builder route, through their own paths (test_handoff_stage.py).
@pytest.mark.parametrize("stage", [stage for stage in work.COMMANDS if stage not in ("handoff", "send-back")])
def test_power_user_commands_run_one_named_stage(stage, tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    relay_launch("acme/widget#3")
    root = (
        policy_repository(tmp_path, "proof-command") if stage == "proof" else tmp_path
    )
    if stage != "proof":
        write_policy(root)
    args = work.parser().parse_args([
        "run", stage, "--repo", "acme/widget", "--issue", "3", "--root", str(root),
    ])
    captured = []

    class MinimalTransport:
        def closing_pull_requests(self, query, variables):
            return closing_page([])

        def get(self, endpoint, *, paginate=False):
            if endpoint.endswith("/comments") or endpoint.endswith("/timeline?per_page=100"):
                return []
            return {"number": 3, "state": "open", "body": "", "labels": []}

    assert work.run(
        args, transport=MinimalTransport(),
        executor=lambda state, decision, root, instalment, holder: captured.append(decision) or 0,
    ) == 0
    assert [(item.stage, item.reason) for item in captured] == [(stage, "holder-named-stage")]


def test_power_user_use_is_an_explicit_named_stage(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    write_policy(tmp_path)
    args = work.parser().parse_args([
        "run", "use", "--repo", "acme/widget", "--issue", "3", "--root", str(tmp_path),
    ])
    captured = []

    class MinimalTransport:
        def closing_pull_requests(self, query, variables):
            return closing_page([])

        def get(self, endpoint, *, paginate=False):
            if endpoint.endswith("/comments") or endpoint.endswith("/timeline?per_page=100"):
                return []
            return {"number": 3, "state": "open", "body": "", "labels": []}

    assert work.run(
        args, transport=MinimalTransport(),
        executor=lambda state, decision, root, instalment, holder: captured.append(decision) or 0,
    ) == 0
    assert len(captured) == 1
    assert (captured[0].stage, captured[0].dispatch, captured[0].continuity) == (
        "use", True, "fresh",
    )
    assert captured[0].reason == "holder-named-stage"


class ReadyTransport:
    def __init__(self, draft=True, labels=()):
        self.draft = draft
        self.head = SHA
        self.labels = set(labels)
        self.operations = []

    def get(self, endpoint, *, paginate=False):
        if "/issues/7" in endpoint:
            return {"labels": [{"name": label} for label in sorted(self.labels)]}
        if "/pulls/7" in endpoint:
            return {**state(pr=True).pr, "number": 7, "draft": self.draft, "head": {"sha": self.head}}
        return FakeTransport({}).get(endpoint, paginate=paginate)

    def post(self, endpoint, payload):
        self.operations.append(("label", endpoint, payload))
        self.labels.update(payload["labels"])
        return {"labels": [{"name": label} for label in sorted(self.labels)]}

    def graphql(self, query, variables):
        self.operations.append(("ready", query, variables))
        self.draft = False
        return {"data": {"markPullRequestReadyForReview": {"pullRequest": {"isDraft": False}}}}


@pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
@pytest.mark.parametrize("risk,lane", work.LANES)
def test_C7_accounting_subject_uses_the_lawful_affirmed_pair(stage, risk, lane):
    brief = AFFIRMED.replace("ordinary", risk).replace("connected", lane)
    fixture = state(brief, ARTIFACT, _settled("would", "would", brief=brief), HOLDER)
    prompt = work._stage_prompt(fixture, work.Decision(stage, True, "resume", "fixture"),
                                floor_command="python check.py").decode()
    mechanical = (risk, lane) == ("ordinary", "mechanical")
    assert ("map each affirmed brief row" in prompt) is mechanical
    assert ("map those named checks rather than your own reading of the row" in prompt) is mechanical
    assert ("map every artifact acceptance criterion" in prompt) is not mechanical
    assert build_reach.PRESERVATION in prompt
    for value in ("committed test carried by CI", "command or procedure", "tested revision",
                  "result and limitation", "do not launch or judge", "already-ready pull request"):
        assert value in prompt
    if mechanical:
        assert "exact affirmed row text" in prompt and "--- settled artifact begin ---" not in prompt
        assert "required capability and needed inputs" in prompt
    else:
        assert "--- settled artifact begin ---" in prompt
        account = prompt.split(" At the end of every build or implementation repair", 1)[1].split("\n\n", 1)[0]
        assert "criterion's ID and exact artifact text" in account
        assert "required capability" not in account and "needed inputs" not in account


@pytest.mark.parametrize("kind", ["unauthorized", "crossed", "duplicated"])
@pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
def test_C7_invalid_claim_cannot_select_mechanical_accounting(kind, stage):
    text = MECHANICAL
    if kind == "crossed":
        text = text.replace("ordinary", "high")
    elif kind == "duplicated":
        text += "Review lane: connected\n"
    fixture = state(AFFIRMED, ARTIFACT, _settled("would", "would"), HOLDER, text)
    if kind == "unauthorized":
        fixture.issue_comments[-1]["user"]["login"] = "untrusted"
    prompt = work._stage_prompt(fixture, work.Decision(stage, True, "resume", "fixture"),
                                floor_command="python check.py").decode()
    assert "map each affirmed brief row" not in prompt
    assert "map every artifact acceptance criterion" in prompt


RAW_RULES = {**RULES, "raw_output_patterns": ["run-output/**"]}


def raw_fixture(files, *, draft=True, count=None, brief=MECHANICAL):
    fixture = state(brief, FLOOR, pr=True, draft=draft,
                    config=work.WorkConfig(marker_producers=frozenset({PRODUCER}),
                                           reviewer_label="reviewers"))
    fixture.pr.update(node_id="PR_fixture", changed_files=len(files) if count is None else count)
    fixture.files = deepcopy(files)
    fixture.issue_comments[0].update(id=41, created_at="2026-09-23T12:00:00Z",
                                    html_url="https://github.example/issues/12#issuecomment-41")
    work.validate_marker_claims(fixture)
    return fixture


def raw_endpoint(stage, fixture, rules, tmp_path, monkeypatch, *, read=None, transport=None):
    """Exercise real endpoint effects, with synthetic public state and policy."""
    effects = []
    transport = transport or ReadyTransport(draft=bool(fixture.pr.get("draft")))
    original_compose = work.compose_proof

    def compose(*args):
        effects.append(("compose",))
        return original_compose(*args)

    monkeypatch.setattr(work, "compose_proof", compose)
    monkeypatch.setattr(work, "prepare_use_evidence", lambda *_args: None)
    monkeypatch.setattr(work, "_publish_proof_comment", lambda _t, _s, body, _h:
                        effects.append(("publish", body)) or {"action": "created", "id": 91})
    monkeypatch.setattr(work, "_rerun_gate_evaluations", lambda *_args:
                        effects.append(("rerun",)) or [])
    if stage == "proof":
        root = policy_repository(tmp_path)
        path = write_policy(root, rules)
        git(root, "add", POLICY_PATH)
        git(root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
            "commit", "-m", "synthetic raw policy")
        monkeypatch.setattr(work, "read_state", read or (lambda *_args: fixture))
        assert work._execute_proof(transport, fixture, root, rules, path, None, None) == 0
    else:
        assert work._execute_ready_reviewers(transport, fixture, rules, None, None) == 0
    return effects + transport.operations


@pytest.mark.parametrize("stage", ["ready-reviewers", "proof"])
@pytest.mark.parametrize("draft", [False, True])
@pytest.mark.parametrize("files, expected", [
    ([{"filename": "run-output/a.json", "status": "added"}], ["run-output/a.json"]),
    ([{"filename": "run-output/a.json", "status": "modified"}], ["run-output/a.json"]),
    ([{"filename": "run-output/a.json", "status": "unchanged"}], ["run-output/a.json"]),
    ([{"filename": "run-output/new.bin", "status": "renamed", "previous_filename": "src/old.bin"}],
     ["run-output/new.bin"]),
    ([{"filename": "src/new.bin", "status": "renamed", "previous_filename": "run-output/old.bin"}],
     ["run-output/old.bin"]),
    ([{"filename": "run-output/z.bin", "status": "renamed", "previous_filename": "run-output/a.bin"},
      {"filename": "run-output/b.bin", "status": "copied"}],
     ["run-output/a.bin", "run-output/b.bin", "run-output/z.bin"]),
])
def test_raw_output_refuses_both_endpoints_before_every_effect(
        stage, draft, files, expected, tmp_path, monkeypatch, capsys):
    fixture = raw_fixture(files, draft=draft)
    assert raw_endpoint(stage, fixture, RAW_RULES, tmp_path, monkeypatch) == []
    report = json.loads(capsys.readouterr().out)
    assert report["stage"] == stage and report["status"] == "holder-owned"
    assert report["raw_output"]["status"] == "blocked"
    assert report["raw_output"]["paths"] == expected
    assert SHA in report["detail"] and "summary" in report["detail"]
    assert stage in report["detail"] and report["raw_output"]["policy"] in report["detail"]
    assert all(path in report["detail"] for path in expected)


@pytest.mark.parametrize("stage", ["ready-reviewers", "proof"])
@pytest.mark.parametrize("risk,lane", work.LANES)
def test_raw_output_refuses_on_every_review_lane(
        stage, risk, lane, tmp_path, monkeypatch, capsys):
    fixture = raw_fixture(
        [{"filename": "run-output/a.bin", "status": "added"}],
        brief=AFFIRMED.replace("connected", lane).replace("ordinary", risk),
    )
    assert raw_endpoint(stage, fixture, RAW_RULES, tmp_path, monkeypatch) == []
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "raw-output-blocked"
    assert report["raw_output"]["paths"] == ["run-output/a.bin"]


@pytest.mark.parametrize("stage", ["ready-reviewers", "proof"])
@pytest.mark.parametrize("files, blocked", [
    ([{"filename": "run-output/a.bin", "status": "removed"}], False),
    ([{"filename": "src/a.py", "status": "added"},
      {"filename": "src/b.py", "status": "changed"},
      {"filename": "C:/src/a.py", "status": "added"}], False),
    ([{"filename": "run-output/a.bin", "status": "removed"},
      {"filename": "run-output/b.bin", "status": "added"}], True),
])
def test_raw_output_deletions_unrelated_changes_and_mixed_changes(
        stage, files, blocked, tmp_path, monkeypatch, capsys):
    effects = raw_endpoint(stage, raw_fixture(files), RAW_RULES, tmp_path, monkeypatch)
    report = json.loads(capsys.readouterr().out)
    assert report["raw_output"]["status"] == ("blocked" if blocked else "clear")
    assert [item[0] for item in effects] == ([] if blocked else
                                           ["compose", "publish", "rerun"] if stage == "proof"
                                           else ["label", "ready"])


@pytest.mark.parametrize("stage", ["ready-reviewers", "proof"])
@pytest.mark.parametrize("files, count, error, reason", [
    ([], 1, None, "retrieved"),
    ([], True, None, "changed_files"),
    ([{"filename": "src/a", "status": "added"}] * 2, 2, None, "Duplicate"),
    ([{"filename": "", "status": "added"}], 1, None, "filename"),
    ([{"filename": "../src/a", "status": "added"}], 1, None, "filename"),
    ([{"filename": "/src/a", "status": "added"}], 1, None, "filename"),
    ([{"filename": "src/a"}], 1, None, "status"),
    ([{"filename": "src/a", "status": "mystery"}], 1, None, "status"),
    ([{"filename": "src/a", "status": "renamed"}], 1, None, "previous_filename"),
    ([], 0, "file endpoint unavailable", "unavailable"),
    ([{"filename": "src/a", "status": []}], 1, None, "status"),
])
def test_raw_output_unverifiable_inventory_never_authorizes_effects(
        stage, files, count, error, reason, tmp_path, monkeypatch, capsys):
    fixture = raw_fixture(files, count=count)
    fixture.file_inventory_error = error
    assert raw_endpoint(stage, fixture, RAW_RULES, tmp_path, monkeypatch) == []
    report = json.loads(capsys.readouterr().out)
    assert report["raw_output"]["status"] == "unverifiable"
    assert reason in report["detail"] and "retry" in report["detail"]


@pytest.mark.parametrize("stage", ["ready-reviewers", "proof"])
@pytest.mark.parametrize("patterns", [None, []])
def test_raw_output_absent_and_empty_skip_inventory_validation(
        stage, patterns, tmp_path, monkeypatch, capsys):
    rules = RULES if patterns is None else {**RULES, "raw_output_patterns": patterns}
    fixture = raw_fixture([{"filename": "run-output/a"}], count=99)
    assert raw_endpoint(stage, fixture, rules, tmp_path, monkeypatch)
    assert json.loads(capsys.readouterr().out)["raw_output"]["message"] == "No raw-output patterns are declared."


@pytest.mark.parametrize("value", [None, "raw/**", 1, {}, [None], [1], [""], [" \t"]])
def test_raw_output_malformed_policy_is_a_named_policy_error(value, tmp_path):
    path = write_policy(tmp_path, {**RULES, "raw_output_patterns": value})
    with pytest.raises(work.WorkError, match="raw_output_patterns") as raised:
        work.load_use_rules(path)
    assert str(path) in str(raised.value)
    assert raw_output.inspect_policy(path)["status"] == "unverifiable"


@pytest.mark.parametrize("path, pattern, blocked", [
    ("raw/a/b.bin", "raw/*", True),
    ("raw/a/b.bin", "raw/**", True),
    ("raw/a.bin", "raw/**", True),
    ("Raw/a.bin", "raw/**", False),
    ("src/raw/a.bin", "raw/**", False),
    ("raw\\a.bin", "raw/**", True),
    ("raw/a.bin ", "raw/* ", True),
    ("C:/src/a", "C:/**", True),
    ("C:/src/a", "raw/**", False),
])
def test_raw_output_matching_is_literal_case_sensitive_fnmatch(path, pattern, blocked):
    fixture = raw_fixture([{"filename": path, "status": "added"}])
    work._evaluate_raw_output(fixture, {**RULES, "raw_output_patterns": [pattern]}, "fixture policy")
    assert fixture.raw_output["status"] == ("blocked" if blocked else "clear")


@pytest.mark.parametrize("stage", ["ready-reviewers", "proof"])
def test_raw_output_pagination_names_every_match(stage, tmp_path, monkeypatch, capsys):
    # Run the production slurp/flatten transport, not a flattened fixture alone.
    pages = [[{"filename": f"run-output/{i:03}.bin", "status": "added"}
              for i in range(100)],
             [{"filename": "run-output/last.bin", "status": "modified"}]]
    transport = adopter_transport()
    base = "repos/acme/widget"
    transport.values[f"{base}/pulls/9"]["changed_files"] = 101
    commands = []

    def gh(command, **kwargs):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, json.dumps(pages).encode(), b"")

    original_probe = work._run_probe

    def probe(command, **kwargs):
        return gh(command, **kwargs) if command[0] == "gh" else original_probe(command, **kwargs)

    monkeypatch.setattr(work, "_run_probe", probe)

    class PagedTransport(FakeTransport):
        def get(self, endpoint, *, paginate=False):
            if endpoint.endswith("/files"):
                return work.GitHubREST().get(endpoint, paginate=paginate)
            return super().get(endpoint, paginate=paginate)

    collected = work.read_state(PagedTransport(transport.values), "acme/widget", 3)
    assert len(collected.files) == 101
    assert commands == [["gh", "api", "--method", "GET", f"{base}/pulls/9/files", "--paginate", "--slurp"]]
    fixture = raw_fixture(collected.files)
    assert raw_endpoint(stage, fixture, RAW_RULES, tmp_path, monkeypatch) == []
    report = json.loads(capsys.readouterr().out)
    assert len(report["raw_output"]["paths"]) == 101
    assert report["raw_output"]["paths"][-1] == "run-output/last.bin"


def test_raw_output_proof_rechecks_fresh_head_before_composition(tmp_path, monkeypatch, capsys):
    initial = raw_fixture([{"filename": "src/a", "status": "added"}])
    fresh = raw_fixture([{"filename": "run-output/new.bin", "status": "added"}])
    fresh.pr["head"]["sha"] = "b" * 40
    work._evaluate_raw_output(initial, RAW_RULES, "initial policy")
    assert initial.raw_output["status"] == "clear"
    assert raw_endpoint("proof", initial, RAW_RULES, tmp_path, monkeypatch,
                        read=lambda *_args: fresh) == []
    report = json.loads(capsys.readouterr().out)
    assert "b" * 40 in report["detail"]
    assert report["raw_output"]["paths"] == ["run-output/new.bin"]


def test_raw_output_ready_refuses_head_movement_before_first_effect(tmp_path, monkeypatch):
    fixture = raw_fixture([{"filename": "src/a", "status": "added"}])

    class Moving(ReadyTransport):
        def get(self, endpoint, *, paginate=False):
            result = super().get(endpoint, paginate=paginate)
            if endpoint.endswith("/issues/7"):
                self.head = "b" * 40  # The new head's inventory carries raw output.
            return result

    transport = Moving()
    with pytest.raises(work.WorkError, match="before ready effects"):
        raw_endpoint("ready-reviewers", fixture, RAW_RULES, tmp_path, monkeypatch, transport=transport)
    assert transport.operations == []


@pytest.mark.parametrize("initial", [RULES, RAW_RULES])
def test_raw_output_ready_policy_change_requires_recollection_before_first_effect(
        initial, tmp_path, monkeypatch, capsys):
    fixture = raw_fixture([{"filename": "src/a", "status": "added"}])
    path = write_policy(tmp_path, initial)
    fixture.readiness_policy = (path, path.read_bytes())

    class Changing(ReadyTransport):
        def get(self, endpoint, *, paginate=False):
            result = super().get(endpoint, paginate=paginate)
            if endpoint.endswith("/issues/7"):
                path.write_bytes(json.dumps({**RULES, "raw_output_patterns": ["src/**"]}).encode())
            return result

    transport = Changing()
    assert raw_endpoint("ready-reviewers", fixture, initial, tmp_path, monkeypatch, transport=transport) == []
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "readiness-policy-changed" and "retry" in report["detail"]


def test_raw_output_ready_policy_change_during_label_write_stops_ready(tmp_path, monkeypatch):
    fixture = raw_fixture([{"filename": "src/a", "status": "added"}])
    path = write_policy(tmp_path, RAW_RULES)
    fixture.readiness_policy = (path, path.read_bytes())

    class Changing(ReadyTransport):
        def post(self, endpoint, payload):
            result = super().post(endpoint, payload)
            path.write_bytes(json.dumps({**RULES, "raw_output_patterns": ["src/**"]}).encode())
            return result

    transport = Changing()
    with pytest.raises(work.WorkError, match="policy changed before ready transition"):
        raw_endpoint("ready-reviewers", fixture, RAW_RULES, tmp_path, monkeypatch, transport=transport)
    assert [item[0] for item in transport.operations] == ["label"]


@pytest.mark.parametrize("selection", ["default", "override"])
def test_raw_output_readiness_uses_and_snapshots_selected_checkout_policy(
        selection, tmp_path, monkeypatch, capsys):
    root = policy_repository(tmp_path)
    write_policy(root, {**RULES, "raw_output_patterns": ["other/**"]})
    selected = root / POLICY_PATH if selection == "default" else root / "override.json"
    # Uncommitted policy is lawful for readiness, including an override.
    write_policy(root, RAW_RULES, selected.relative_to(root).as_posix())
    fixture = raw_fixture([{"filename": "run-output/a.bin", "status": "added"}])
    fixture.floor_public = {"outcome": "ci-met", "head": SHA}
    monkeypatch.setattr(work, "read_state", lambda *_args: fixture)
    monkeypatch.setattr(work, "prepare_use_evidence", lambda *_args: None)
    args = ["run", "ready-reviewers", "--repo", fixture.repo, "--issue", "12", "--root", str(root)]
    if selection == "override":
        args.extend(["--use-rules", "override.json"])
    transport = ReadyTransport()
    assert work.run(work.parser().parse_args(args), transport=transport) == 0
    report = json.loads(capsys.readouterr().out)
    assert transport.operations == []
    assert fixture.readiness_policy == (selected, selected.read_bytes())
    assert report["raw_output"]["status"] == "blocked"
    assert report["raw_output"]["policy"] == str(selected)


@pytest.mark.parametrize("invalid", [b"not json", b'{"schema_version": 2}', b'[]'])
def test_raw_output_malformed_required_policy_never_reports_absence(invalid, tmp_path, monkeypatch, capsys):
    path = tmp_path / POLICY_PATH
    path.parent.mkdir()
    path.write_bytes(invalid)
    monkeypatch.setattr(work, "GitHubREST", lambda: object())
    assert work.main(["--repo", "acme/widget", "--issue", "3", "--root", str(tmp_path)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["raw_output"]["status"] == "unverifiable"
    assert "No raw-output patterns are declared." not in report["raw_output"]["message"]


@pytest.mark.parametrize("files", [
    [{"filename": "src/a", "status": "added"}],
    [{"filename": "run-output/a.bin", "status": "removed"}],
])
def test_raw_output_declared_proof_keeps_existing_schema_rendering_and_blob_digest(
        files, tmp_path, monkeypatch, capsys):
    effects = raw_endpoint("proof", raw_fixture(files), RAW_RULES, tmp_path, monkeypatch)
    body = next(item[1] for item in effects if item[0] == "publish")
    composed = work._proof_payload(body)
    assert work.proof_document.validate(composed) == composed
    assert set(composed) == {"schema_version", "identity", "policy", "floor", "use",
                             "reviewers", "dispositions", "declarations", "diagnostics"}
    assert set(composed["policy"]) == {"work_configuration", "use_rules"}
    assert "raw_output" not in body and "raw-output" not in body and "run-output/" not in body
    root = tmp_path / "policy-repository"
    committed = git(root, "show", f"HEAD:{POLICY_PATH}").stdout
    assert b'raw_output_patterns' in committed
    assert composed["policy"]["use_rules"]["sha256"] == hashlib.sha256(committed).hexdigest()
    assert set(composed["policy"]["use_rules"]) == {"repository", "path", "revision", "sha256"}
    assert json.loads(capsys.readouterr().out)["raw_output"]["status"] == "clear"


@pytest.mark.parametrize("patterns", [None, []])
@pytest.mark.parametrize("route", ["ordinary", "success", "refusal", "waiting", "release-report", "catch-up"])
def test_raw_output_undeclared_survives_decision_and_stage_report_envelopes(
        patterns, route, tmp_path, monkeypatch, capsys):
    rules = RULES if patterns is None else {**RULES, "raw_output_patterns": patterns}
    fixture = raw_fixture([])
    if route == "ordinary":
        work._emit_report(work.decide(fixture, rules).as_dict(), fixture)
    elif route == "catch-up":
        monkeypatch.setattr(work.records, "producer_version", lambda: "0.1.0")
        work.execute_stage(fixture, work.Decision("catch-up", False, None, "named"),
                           tmp_path, None, rules=rules)
    else:
        stage = "release-report" if route == "release-report" else "build"
        if route == "waiting":
            stage = "floor"
            fixture.synchronization.update(behind=True, strict=None)
        elif route == "refusal":
            stage = "floor"
        work.execute_stage(fixture, work.Decision(stage, False, None, "named"),
                           tmp_path, None, rules=rules)
    report = json.loads(capsys.readouterr().out)
    assert report["raw_output"] == raw_output.evaluate({}, "selected change-proof policy")


@pytest.mark.parametrize("route", ["release", "adopt", "tree"])
@pytest.mark.parametrize("policy", ["missing", "absent", "empty", "declared", "malformed", "unreadable"])
def test_raw_output_registration_and_tree_report_without_new_policy_prerequisites(
        route, policy, tmp_path, monkeypatch, capsys):
    path = tmp_path / POLICY_PATH
    if policy != "missing":
        # Deliberately omit schema/rules: these routes do not acquire use-policy prerequisites.
        value = {} if policy == "absent" else {"raw_output_patterns": []} if policy == "empty" else {
            "raw_output_patterns": ["run-output/**"] if policy == "declared" else None}
        path.parent.mkdir(parents=True)
        path.write_bytes(json.dumps(value).encode())
    if policy == "unreadable":
        original_read = Path.read_bytes

        def unreadable(target):
            if target == path:
                raise PermissionError("fixture unreadable policy")
            return original_read(target)

        monkeypatch.setattr(Path, "read_bytes", unreadable)
    calls = []
    monkeypatch.setattr(work, "sweep_registry", lambda *_args: calls.append("sweep"))
    monkeypatch.setattr(work, "release_registration", lambda *_args: calls.append("release") or tmp_path / "implementation")
    monkeypatch.setattr(work, "adopt_registration", lambda *_args:
                        calls.append("adopt") or (tmp_path / "implementation", "tradecraft/3-fixture"))
    monkeypatch.setattr(work, "resolve_implementation_root", lambda *_args:
                        (tmp_path / "implementation", "tradecraft/3-fixture", False))
    monkeypatch.setattr(work.recipient_tree, "create_consumer_tree", lambda **_kwargs:
                        calls.append("tree") or tmp_path / "metadata.json")
    arguments = [route, "--repo", "acme/widget", "--issue", "3", "--root", str(tmp_path)]
    if route == "adopt":
        arguments.extend(["--implementation-root", str(tmp_path / "implementation"),
                          "--holder-session-id", SESSION])
    elif route == "tree":
        arguments.extend(["--mode", "adopter", "--output", str(tmp_path / "tree"),
                          "--path", "job.md", "--loading-surface", "job.md"])
    assert work.run(work.parser().parse_args(arguments),
                    transport=FakeTransport(tree_reads("acme/widget", 3))) == 0
    report = json.loads(capsys.readouterr().out)["raw_output"]
    assert report["status"] == ("not-evaluated" if policy == "declared" else
                                "unverifiable" if policy in {"malformed", "unreadable"} else "undeclared")
    assert route in calls
    if report["status"] == "undeclared":
        assert report["message"] == "No raw-output patterns are declared."


def test_raw_output_ordinary_freshness_skips_composition_and_cached_completion(
        tmp_path, monkeypatch, capsys):
    root = policy_repository(tmp_path)
    path = write_policy(root, RAW_RULES)
    git(root, "add", POLICY_PATH)
    git(root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "synthetic raw policy")
    fixture = raw_fixture([{"filename": "run-output/a.bin", "status": "added"}], draft=False)
    fixture.proof_current = True
    fixture.issue_comments.append({"body": f"<!-- tradecraft:proof:v1 head={SHA} -->",
                                   "user": {"login": PRODUCER}})
    monkeypatch.setattr(work, "read_state", lambda *_args: fixture)
    monkeypatch.setattr(work, "prepare_use_evidence", lambda *_args: None)
    monkeypatch.setattr(work, "compose_proof", lambda *_args: pytest.fail("raw refusal composed expected proof"))
    fixture.floor_public = {"outcome": "ci-met", "head": SHA}
    args = work.parser().parse_args(["--repo", fixture.repo, "--issue", "12", "--root", str(root)])
    assert work.run(args, transport=object()) == 0
    report = json.loads(capsys.readouterr().out)
    assert fixture.proof_current is False
    assert report["stage"] == "proof" and report["reason"] == "raw-output-blocked"


@pytest.mark.parametrize("declared_view", ["checkout", "committed"])
def test_raw_output_freshness_keeps_both_policy_views(declared_view, tmp_path, monkeypatch, capsys):
    root = policy_repository(tmp_path)
    committed = RAW_RULES if declared_view == "committed" else RULES
    checkout = RULES if declared_view == "committed" else RAW_RULES
    write_policy(root, committed)
    git(root, "add", POLICY_PATH)
    git(root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "--allow-empty", "-m", "synthetic policy view")
    write_policy(root, checkout)
    fixture = raw_fixture([{"filename": "run-output/a.bin", "status": "added"}], draft=False)
    fixture.floor_public = {"outcome": "ci-met", "head": SHA}
    fixture.proof_current = True
    monkeypatch.setattr(work, "read_state", lambda *_args: fixture)
    monkeypatch.setattr(work, "prepare_use_evidence", lambda *_args: None)
    monkeypatch.setattr(work, "compose_proof", lambda *_args: pytest.fail("refused policy view composed proof"))
    args = work.parser().parse_args(["--repo", fixture.repo, "--issue", "12", "--root", str(root)])
    assert work.run(args, transport=object()) == 0
    assert fixture.proof_current is False
    report = json.loads(capsys.readouterr().out)
    assert report["stage"] == "proof"
    assert report["raw_output"]["status"] == ("blocked" if declared_view == "checkout" else "undeclared")


def test_raw_output_head_movement_during_inventory_is_unverifiable():
    base = "repos/acme/widget"
    original = adopter_transport()
    original.values[f"{base}/pulls/9"].update(deepcopy(state(pr=True).pr))
    original.values[f"{base}/pulls/9"].update(number=9, changed_files=1)
    original.values[f"{base}/pulls/9/files"] = [{"filename": "src/a", "status": "added"}]

    class Moving(FakeTransport):
        reads = 0

        def get(self, endpoint, *, paginate=False):
            value = deepcopy(super().get(endpoint, paginate=paginate))
            if endpoint == f"{base}/pulls/9":
                self.reads += 1
                # The candidate search and the live read come first; the head moves during the inventory.
                if self.reads > 2:
                    value["head"]["sha"] = "b" * 40
            return value

    fixture = work.read_state(Moving(original.values), "acme/widget", 3)
    work._evaluate_raw_output(fixture, RAW_RULES, "fixture policy")
    assert fixture.raw_output["status"] == "unverifiable"
    assert "identity moved" in fixture.raw_output["message"]


def test_raw_output_named_endpoint_exception_keeps_report_context(tmp_path, monkeypatch, capsys):
    path = write_policy(tmp_path, RULES)
    fixture = raw_fixture([])
    monkeypatch.setattr(work, "read_state", lambda *_args: fixture)
    monkeypatch.setattr(work, "prepare_use_evidence", lambda *_args: None)
    monkeypatch.setattr(work, "GitHubREST", lambda: object())

    def fail_endpoint(*_args, **_kwargs):
        raise work.WorkError("fixture endpoint refused")

    monkeypatch.setattr(work, "_execute_ready_reviewers", fail_endpoint)
    assert work.main(["run", "ready-reviewers", "--repo", fixture.repo, "--issue", "12", "--root", str(tmp_path)]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "fixture endpoint refused"
    assert report["stage"] == "ready-reviewers" and report["head"] == SHA
    assert report["raw_output"] == raw_output.evaluate({}, str(path))


@pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
def test_raw_output_does_not_close_builder_repair_routes(stage, tmp_path, capsys, monkeypatch):
    fixture = raw_fixture([{"filename": "run-output/a.bin", "status": "added"}])
    # Enter each repair route and stop at its existing version guard, proving
    # the raw check neither replaces that guard nor authorizes readiness.
    monkeypatch.setattr(work.records, "producer_version", lambda: "0.1.0")
    work.execute_stage(fixture, work.Decision(stage, True, "fresh", "named"),
                       tmp_path, None, rules=RAW_RULES, floor_command="python fixture.py")
    report = json.loads(capsys.readouterr().out)
    assert report["stage"] == stage and "version" in report["reason"]
    assert report["raw_output"]["status"] == "blocked"


@pytest.mark.parametrize("inventory", [work.WorkError("403 unavailable"), [None]])
def test_raw_output_collection_failure_aborts_with_report_context(inventory):
    transport = adopter_transport()
    transport.values["repos/acme/widget/pulls/9/files"] = inventory
    with pytest.raises(work.WorkError) as raised:
        work._read_policy_state(transport, "acme/widget", 3, CONFIG, RAW_RULES, "fixture policy")
    report = raised.value.raw_output
    assert report["status"] == "unverifiable"
    assert "inventory" in report["message"] and "retry" in report["message"]
    assert report["policy"] == "fixture policy" and report["patterns"] == ["run-output/**"]
    assert raised.value.head == SHA


@pytest.mark.parametrize("patterns", [None, [], ["run-output/**"]])
@pytest.mark.parametrize("lane", ["connected", "routine-panel"])
@pytest.mark.parametrize("inventory", [work.WorkError("403 inventory unavailable"), [None]])
def test_raw_output_inventory_failure_refuses_ready_use_and_panel_routing(
        patterns, lane, inventory, tmp_path, monkeypatch, capsys):
    root = policy_repository(tmp_path)
    configured_work(root, [])
    records = tmp_path / "dispatches"
    monkeypatch.setattr(work.records, "default_record_root", lambda: records)
    for stage in ("cold-seat", "floor", *(["use"] if lane.endswith("panel") else [])):
        dispatch_bundle(records, stage=stage)
        run_path = records / stage / "result.md.run.json"
        run = json.loads(run_path.read_bytes())
        run.update(revision_after=SHA, staffing_status="qualified",
                   staffing_qualification={"same_vendor_reason": None})
        run_path.write_bytes(json.dumps(run).encode())
    rules = RULES if patterns is None else {**RULES, "raw_output_patterns": patterns}
    write_policy(root, rules)
    brief = AFFIRMED.replace("connected", lane).replace("ordinary", "elevated" if lane.endswith("panel") else "ordinary")
    # On the panel lane use has read the first build, which it does before a panel.
    fixture = state(
        brief, ARTIFACT, _settled("would", "would", brief=brief), HOLDER, FLOOR,
        *([USE] if lane.endswith("panel") else []),
        "<!-- tradecraft:panel-stage:v1 stage=cold-pass status=complete -->",
        pr=True, draft=False, reviewer_ran=True,
    )
    base = "repos/example/product"
    transport = FakeTransport({
        f"{base}/issues/12": fixture.issue,
        f"{base}/issues/12/comments": fixture.issue_comments,
        **listing(base, 12, [{"number": 7}]),
        f"{base}/pulls/7": {**fixture.pr, "changed_files": 1, "body": "Closes #12"},
        f"{base}/issues/7/comments": fixture.pr_comments,
        f"{base}/pulls/7/reviews": [],
        f"{base}/pulls/7/comments": [],
        f"{base}/pulls/7/files": [{"filename": "skills/example.md", "status": "modified"}],
        f"{base}/commits/{SHA}/check-runs?per_page=100": {"check_runs": []},
    })
    args = work.parser().parse_args(["--repo", fixture.repo, "--issue", "12", "--root", str(root)])
    assert not transport.values[f"{base}/pulls/7"]["draft"]
    assert work.run(args, transport=transport) == 0
    healthy = json.loads(capsys.readouterr().out)
    assert (healthy["stage"], healthy["detail"] if lane.endswith("panel") else None) == (
        ("panel", "revision-diff") if lane.endswith("panel") else ("use", None)
    )
    transport.values[f"{base}/pulls/7/files"] = inventory
    with pytest.raises(work.WorkError, match="403 inventory unavailable|non-object list"):
        work.run(args, transport=transport)
    assert capsys.readouterr().out == ""
    assert all(method == "GET" for method, *_rest in transport.calls)


@pytest.mark.parametrize("patterns", [None, [], ["run-output/**"]])
@pytest.mark.parametrize("inventory", [work.WorkError("403 inventory unavailable"), [None]])
def test_raw_output_inventory_failure_preserves_every_policy_proof_refusal(
        patterns, inventory, tmp_path, capsys):
    root = policy_repository(tmp_path)
    rules = PRODUCT_RULES if patterns is None else {**PRODUCT_RULES, "raw_output_patterns": patterns}
    path = write_policy(root, rules)
    git(root, "add", POLICY_PATH)
    git(root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com", "commit", "-m", "policy")
    transport = adopter_transport()
    transport.values["repos/acme/widget/pulls/9"]["draft"] = False
    transport.values["repos/acme/widget/pulls/9/files"] = inventory
    fixture = raw_fixture([{"filename": "product-app/main.py", "status": "added"}],
                          brief=AFFIRMED, draft=False)
    fixture.repo, fixture.issue_number = "acme/widget", 3
    with pytest.raises(work.WorkError, match="403 inventory unavailable|non-object list") as raised:
        work._execute_proof(transport, fixture, root, PRODUCT_RULES, path, None, None)
    assert raised.value.raw_output["status"] == "unverifiable"
    assert raised.value.raw_output["policy"] == str(path)
    assert raised.value.raw_output["patterns"] == (patterns or [])
    assert capsys.readouterr().out == ""
    assert all(method == "GET" for method, *_rest in transport.calls)


def test_raw_output_inventory_healthy_read_preserves_use_and_revision_diff():
    transport = adopter_transport()
    transport.values["repos/acme/widget/pulls/9"]["changed_files"] = 2
    transport.values["repos/acme/widget/pulls/9/files"] = [
        {"filename": "product-app/main.py", "status": "modified"},
        {"filename": "skills/example.md", "status": "modified"},
    ]
    collected = work.read_state(transport, "acme/widget", 3, CONFIG)
    fixture = state(AFFIRMED.replace("ordinary", "elevated").replace("connected", "routine-panel"),
                    "<!-- tradecraft:panel-stage:v1 stage=cold-pass status=complete -->",
                    pr=True, paths=collected.changed_paths)
    assert work.effective_policy(fixture, PRODUCT_RULES).use_required is True
    assert work._panel_next(fixture, "routine-panel") == "revision-diff"


@pytest.mark.parametrize("patterns", [None, [], ["run-output/**"]])
@pytest.mark.parametrize("inventory", [work.WorkError("403 inventory unavailable"), [None]])
@pytest.mark.parametrize("stage", [None, "use", "ready-reviewers", "proof"])
def test_raw_output_inventory_failure_reports_unverifiable_for_every_policy(
        patterns, inventory, stage, tmp_path, monkeypatch, capsys):
    root = policy_repository(tmp_path)
    path = write_policy(root, PRODUCT_RULES if patterns is None else {**PRODUCT_RULES, "raw_output_patterns": patterns})
    git(root, "add", POLICY_PATH)
    git(root, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com", "commit", "-m", "policy")
    transport = adopter_transport()
    transport.values["repos/acme/widget/pulls/9"]["draft"] = False
    transport.values["repos/acme/widget/pulls/9/files"] = inventory
    monkeypatch.setattr(work, "GitHubREST", lambda: transport)
    arguments = (["run", stage] if stage is not None else []) + [
        "--repo", "acme/widget", "--issue", "3", "--root", str(root),
    ]
    assert work.main(arguments) == 1
    observed = capsys.readouterr()
    report = json.loads(observed.out)
    assert report["status"] == "refused" and report["stage"] == stage and report["head"] == SHA
    assert report["raw_output"]["status"] == "unverifiable"
    assert report["raw_output"]["policy"] == str(path)
    assert report["raw_output"]["patterns"] == (patterns or [])
    assert "inventory" in report["raw_output"]["message"] and "retry" in report["raw_output"]["message"]
    if not patterns:
        assert "No raw-output patterns are declared." in report["raw_output"]["message"]
    assert "403 inventory unavailable" in observed.err or "non-object list" in observed.err
    assert all(method == "GET" for method, *_rest in transport.calls)


def test_raw_output_summary_can_reproduce_a_committed_inventory_after_discard(tmp_path):
    root = repository(tmp_path)
    revision = git(root, "rev-parse", "HEAD").stdout.decode().strip()
    command = ["git", "-C", str(root), "ls-tree", "-r", "--name-only", revision]
    original = tmp_path / "inventory.raw"
    original.write_bytes(subprocess.run(command, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout)
    content = original.read_bytes()
    summary = {"file": "inventory.raw", "revision": revision,
               "sha256": hashlib.sha256(content).hexdigest(), "size_bytes": len(content),
               "command": command}
    original.unlink()
    assert not original.exists()
    reproduced = subprocess.run(summary["command"], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True).stdout
    assert hashlib.sha256(reproduced).hexdigest() == summary["sha256"]
    assert len(reproduced) == summary["size_bytes"]


def test_ready_reviewers_applies_configured_label_before_ready(capsys):
    config = work.WorkConfig(
        connected_reviewers=frozenset({REVIEWER}),
        marker_producers=frozenset({PRODUCER}), reviewer_label="reviewers",
    )
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, config=config)
    fixture.pr["node_id"] = "PR_fixture"
    work.validate_marker_claims(fixture)
    transport = ReadyTransport()

    assert work._execute_ready_reviewers(
        transport, fixture, RULES, None, None
    ) == 0
    assert [operation[0] for operation in transport.operations] == ["label", "ready"]
    report = json.loads(capsys.readouterr().out)
    assert report["ready"] is True
    assert report["reviewer_label"] == "reviewers"


def test_ready_reviewers_repairs_label_without_toggling_an_already_ready_pr(capsys):
    config = work.WorkConfig(
        connected_reviewers=frozenset({REVIEWER}),
        marker_producers=frozenset({PRODUCER}), reviewer_label="reviewers",
    )
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False, config=config)
    work.validate_marker_claims(fixture)
    transport = ReadyTransport(draft=False)

    assert work._execute_ready_reviewers(
        transport, fixture, RULES, None, None
    ) == 0
    assert [operation[0] for operation in transport.operations] == ["label"]
    assert json.loads(capsys.readouterr().out)["ready_changed"] is False


def test_ready_reviewers_refuses_a_head_that_moves_after_label_write():
    config = work.WorkConfig(
        connected_reviewers=frozenset({REVIEWER}),
        marker_producers=frozenset({PRODUCER}), reviewer_label="reviewers",
    )
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, config=config)
    fixture.pr["node_id"] = "PR_fixture"
    work.validate_marker_claims(fixture)

    class MovingHeadTransport(ReadyTransport):
        def post(self, endpoint, payload):
            result = super().post(endpoint, payload)
            self.head = "b" * 40
            return result

    transport = MovingHeadTransport()
    with pytest.raises(work.WorkError, match="head changed"):
        work._execute_ready_reviewers(transport, fixture, RULES, None, None)
    assert [operation[0] for operation in transport.operations] == ["label"]


def test_ready_reviewers_refuses_a_head_that_moves_during_ready_transition():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE, pr=True)
    fixture.pr["node_id"] = "PR_fixture"
    work.validate_marker_claims(fixture)

    class MovingHeadTransport(ReadyTransport):
        def graphql(self, query, variables):
            result = super().graphql(query, variables)
            self.head = "b" * 40
            return result

    with pytest.raises(work.WorkError, match="head changed"):
        work._execute_ready_reviewers(
            MovingHeadTransport(), fixture, RULES, None, None
        )


def test_registry_write_is_atomic_shape_and_canonical(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    holder = tmp_path / "holder"
    holder.mkdir()
    root = tmp_path / "tree"
    root.mkdir()
    work.register_worktree(
        root, "acme/widget", 3, "2", "holder-session",
        holder_root=holder, branch="tradecraft/3-abcdef123456",
        guard_status="unavailable",
    )
    recorded = json.loads(work.registry_path().read_bytes())
    assert recorded == {"schema_version": 1, "worktrees": [{
        "root": str(root.resolve()), "repository": "acme/widget", "issue": 3,
        "instalment": "2", "active": True, "holder_write_guard": "unavailable",
        "holder_session_id": "holder-session",
        "holder_root": str(holder.resolve()), "branch": "tradecraft/3-abcdef123456",
        "revision_before": None, "status_before": None,
    }]}


def test_runtime_without_project_hook_records_enforcement_gap(tmp_path, monkeypatch):
    monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
    monkeypatch.delenv("CLAUDECODE", raising=False)
    assert work.holder_guard_status(tmp_path) == "unavailable"


@pytest.mark.parametrize("holder_dispatch", [False, True], ids=["composed", "holder-written"])
def test_fresh_build_creates_and_reuses_a_branch_worktree_without_touching_holder(
        tmp_path, monkeypatch, holder_dispatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder", ignore_worktrees=False)
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], stdin=subprocess.DEVNULL,
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    git(holder, "remote", "add", "origin", str(remote))
    (holder / "fixture.txt").write_bytes(b"dirty tracked\n")
    (holder / "untracked.txt").write_bytes(b"dirty untracked\n")
    before = {
        "branch": git(holder, "symbolic-ref", "--short", "HEAD").stdout,
        "head": git(holder, "rev-parse", "HEAD").stdout,
        "status": git(holder, "status", "--porcelain").stdout,
        "tracked": (holder / "fixture.txt").read_bytes(),
        "untracked": (holder / "untracked.txt").read_bytes(),
    }
    launches = []
    original_run = subprocess.run

    def run(command, *args, **kwargs):
        if len(command) > 1 and Path(command[1]).name == "dispatch_implementer.py":
            dispatch = Path(command[command.index("--dispatch") + 1])
            launches.append((command, dispatch.read_bytes()))
            return subprocess.CompletedProcess(command, 0)
        return original_run(command, *args, **kwargs)

    monkeypatch.setattr(work.subprocess, "run", run)
    monkeypatch.setattr(work, "_recipient_run", run)
    dispatch_bytes = f"Scoped fixture maintenance: caf{chr(0xE9)}.\r\nKeep these exact bytes.\r\n".encode("utf-8")
    dispatch = tmp_path / "holder-dispatch.txt" if holder_dispatch else None
    if dispatch is not None:
        dispatch.write_bytes(dispatch_bytes)
    decision = work.Decision("build", True, "fresh", "pull-request-absent")
    assert work.execute_stage(
        state(AFFIRMED, ARTIFACT, WOULD, HOLDER), decision, holder, None, "holder-session",
        dispatch_path=dispatch, floor_command="python fixture-check.py",
    ) == 0
    assert work.execute_stage(
        state(AFFIRMED, ARTIFACT, WOULD, HOLDER), decision, holder, None, "holder-session",
        dispatch_path=dispatch, floor_command="python fixture-check.py",
    ) == 0

    recorded = work.read_registry()["worktrees"]
    assert len(recorded) == 1
    row = recorded[0]
    implementation = Path(row["root"])
    assert implementation != holder
    assert implementation.parent == holder / ".claude" / "worktrees"
    exclude = Path(git(holder, "rev-parse", "--git-path", "info/exclude").stdout.decode().strip())
    if not exclude.is_absolute():
        exclude = holder / exclude
    assert b"/.claude/worktrees/" in exclude.resolve().read_bytes().splitlines()
    assert not (holder / ".gitignore").exists()
    assert row["holder_root"] == str(holder)
    assert row["holder_write_guard"] == "unavailable"
    assert git(implementation, "symbolic-ref", "--short", "HEAD").stdout.decode().strip() == row["branch"]
    assert git(implementation, "rev-parse", "HEAD").stdout == before["head"]
    assert [Path(command[command.index("--root") + 1]) for command, _prompt in launches] == [
        implementation, implementation,
    ]
    if holder_dispatch:
        assert [prompt for _command, prompt in launches] == [dispatch_bytes, dispatch_bytes]
        assert all(Path(command[command.index("--dispatch") + 1]) == dispatch
                   for command, _prompt in launches)
    else:
        assert row["branch"].encode() in launches[0][1]
        assert b"do not create or switch to another branch" in launches[0][1]
    assert {
        "branch": git(holder, "symbolic-ref", "--short", "HEAD").stdout,
        "head": git(holder, "rev-parse", "HEAD").stdout,
        "status": git(holder, "status", "--porcelain").stdout,
        "tracked": (holder / "fixture.txt").read_bytes(),
        "untracked": (holder / "untracked.txt").read_bytes(),
    } == before


@pytest.mark.parametrize("branch_change", ["switch", "rename"])
def test_later_dispatch_refuses_when_the_registered_tree_changes_branch(
        tmp_path, branch_change):
    holder = repository(tmp_path, "holder")
    implementation, _branch = work.create_implementation_root(
        holder, "example/product", 12, None, "holder-session"
    )
    if branch_change == "switch":
        git(implementation, "switch", "-c", "another-implementation-branch")
    else:
        git(implementation, "branch", "-m", "another-implementation-branch")
    refused = work._dispatch_root(
        state(AFFIRMED, pr=True), work.Decision("floor", True, "resume", "holder-named-stage"),
        holder, None, "holder-session",
    )
    assert isinstance(refused, work.Decision)
    assert refused.dispatch is False
    assert "registered implementation branch mismatch" in refused.detail


def test_build_missing_brief_refuses_before_registry_worktree_or_remote_mutation(
        tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder", ignore_worktrees=False)
    remote = tmp_path / "remote.git"
    subprocess.run(
        ["git", "init", "--bare", str(remote)], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    )
    git(holder, "remote", "add", "origin", str(remote))
    registry = work.registry_path()
    registry_before = registry.read_bytes() if registry.exists() else None

    decision = work.Decision("build", True, "fresh", "holder-named-stage")
    assert work.execute_stage(state(), decision, holder, None, "holder-session", floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "stage-input-invalid-for-build"
    assert "affirmed brief" in report["detail"]
    assert (registry.read_bytes() if registry.exists() else None) == registry_before
    assert not (holder / ".claude" / "worktrees").exists()
    assert git(remote, "for-each-ref", "--format=%(refname)", "refs/heads").stdout == b""


def test_build_missing_holder_dispatch_refuses_before_root_mutation(
        tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder", ignore_worktrees=False)
    registry = work.registry_path()

    decision = work.Decision("build", True, "fresh", "holder-named-stage")
    assert work.execute_stage(
        state(AFFIRMED), decision, holder, None, "holder-session",
        dispatch_path=tmp_path / "missing-job.txt",
     floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["reason"] == "stage-input-invalid-for-build"
    assert not registry.exists()
    assert not (holder / ".claude" / "worktrees").exists()


def test_failed_initial_publication_is_retried_and_verified_before_launch(
        tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    remote = tmp_path / "remote.git"
    subprocess.run(
        ["git", "init", "--bare", str(remote)], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True,
    )
    git(holder, "remote", "add", "origin", str(remote))
    real_publish = work.publish_implementation_branch
    real_run = subprocess.run
    publish_calls = []
    verified = False
    launches = []

    def publish(root, branch):
        nonlocal verified
        publish_calls.append((root, branch))
        if len(publish_calls) == 1:
            raise work.WorkError(
                "cannot publish implementation branch; repair the remote and retry run build"
            )
        result = real_publish(root, branch)
        verified = True
        return result

    def run(command, *args, **kwargs):
        if len(command) > 1 and Path(command[1]).name == "dispatch_implementer.py":
            assert verified
            launches.append(command)
            return subprocess.CompletedProcess(command, 0)
        return real_run(command, *args, **kwargs)

    monkeypatch.setattr(work, "publish_implementation_branch", publish)
    monkeypatch.setattr(work.subprocess, "run", run)
    monkeypatch.setattr(work, "_recipient_run", run)
    decision = work.Decision("build", True, "fresh", "holder-named-stage")

    assert work.execute_stage(state(AFFIRMED), decision, holder, None, "holder-session", floor_command="python fixture-check.py") == 0
    first = json.loads(capsys.readouterr().out)
    assert "retry run build" in first["detail"]
    assert not launches
    assert work.execute_stage(state(AFFIRMED), decision, holder, None, "holder-session", floor_command="python fixture-check.py") == 0
    assert len(publish_calls) == 2
    assert len(launches) == 1


def test_artifact_resume_keeps_pull_request_identity_after_copy_selection(tmp_path, monkeypatch):
    holder = repository(tmp_path, "holder")
    fixture = state(AFFIRMED, ARTIFACT, pr=True)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root, stage="artifact")
    request_path = fixture.record_root / "artifact/result.md.request.json"
    request = json.loads(request_path.read_bytes())
    request["lineage_pull_request"] = fixture.pr["number"] + 1
    request_path.write_bytes(work.records.json_bytes(request))
    monkeypatch.setattr(work, "_recipient_run", lambda *_a, **_k: pytest.fail("changed PR launched an author"))
    monkeypatch.setattr(work, "_selected_runtime_argument", lambda *_a, **_k: [])
    with pytest.raises(work.WorkError, match="different implementing pull request"):
        work.execute_stage(fixture, work.Decision("artifact", True, "resume", "fixture"), holder, None, "holder")


def test_post_build_stages_keep_registered_root_while_artifact_uses_holder_copy(
        tmp_path, monkeypatch):
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_k: ("codex", "producer bundle"))
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, branch = work.create_implementation_root(
        holder, "example/product", 12, None, "holder-session"
    )
    (implementation / "sentinel.txt").write_bytes(b"implementation only\n")
    git(implementation, "add", "sentinel.txt")
    git(
        implementation, "-c", "user.name=fixture", "-c", "user.email=fixture@example.com",
        "commit", "-m", "sentinel",
    )
    launches = []
    judged_sources = []
    original_run = subprocess.run

    def run(command, *args, **kwargs):
        if len(command) > 1 and Path(command[1]).name in {
                "dispatch_implementer.py", "dispatch_seat.py"}:
            dispatch = Path(command[command.index("--dispatch") + 1])
            launches.append((command, dispatch.read_bytes()))
            return subprocess.CompletedProcess(command, 0)
        return original_run(command, *args, **kwargs)

    def judging(source):
        judged_sources.append(source)
        return nullcontext(source)

    monkeypatch.setattr(work.subprocess, "run", run)
    monkeypatch.setattr(work, "_recipient_run", run)
    monkeypatch.setattr(work, "resume_session", lambda *_args, **_kwargs: SESSION)
    fixture = state(AFFIRMED, ARTIFACT, pr=True)
    fixture.issue_comments[1]["id"] = 20
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root, stage="build")
    dispatch_bundle(fixture.record_root, stage="artifact")
    for stage, continuity in (
        ("artifact", "resume"), ("build", "resume"), ("floor", "resume"),
        ("review-disposition", "resume"), ("release-report", "fresh"),
    ):
        assert work.execute_stage(
            fixture, work.Decision(stage, True, continuity, "fixture"),
            holder, None, "holder-session",
         floor_command="python fixture-check.py") == 0

    monkeypatch.setattr(work, "judging_root", judging)
    assert work.execute_stage(
        fixture, work.Decision("cold-seat", True, "fresh", "fixture"),
        holder, None, "holder-session",
     floor_command="python fixture-check.py") == 0

    artifact_command, artifact_prompt = launches[0]
    artifact_root = Path(artifact_command[artifact_command.index("--root") + 1])
    artifact_output = Path(artifact_command[artifact_command.index("--output") + 1])
    copy = work.artifact_tree._read(str(artifact_output) + ".artifact-copy.json")["artifact_copy"]
    try:
        assert artifact_root not in {holder, implementation}
        assert not (artifact_root / "sentinel.txt").exists()
        assert copy["holder_root"] == str(holder)
        assert copy["source_commit"] == git(holder, "rev-parse", "HEAD").stdout.strip().decode()
        assert branch.encode() not in artifact_prompt
    finally:
        assert work.artifact_tree._read(copy["lifecycle_record"])["state"] == "removed"
        assert not artifact_root.exists()  # This mock launcher reserved no author request.
    implementer_launches = launches[1:4]
    assert len(launches) == 5
    assert all(
        Path(command[command.index("--root") + 1]) == implementation
        for command, _prompt in implementer_launches
    )
    assert all(branch.encode() in prompt for _command, prompt in implementer_launches)
    assert (implementation / "sentinel.txt").read_bytes() == b"implementation only\n"
    assert judged_sources == [implementation]


def test_holder_guard_status_requires_the_complete_project_declaration(
        tmp_path, monkeypatch):
    settings_path = tmp_path / ".claude" / "settings.json"
    settings_path.parent.mkdir()
    complete = {
        "hooks": {"PreToolUse": [{
            "matcher": "Edit|Write|NotebookEdit|Bash|PowerShell",
            "hooks": [
                {"type": "command", "command": "python lib/holder_tree_guard.py"},
                {"type": "command", "command": "python extra.py"},
            ],
        }]},
        "permissions": {"allow": []},
    }
    cases = (
        (None, "unavailable"),
        (b"{malformed", "unavailable"),
        ({"hooks": {"PreToolUse": [{
            "hooks": [{"type": "command", "command": "python lib/holder_tree_guard.py"}],
        }]}}, "available"),
        ({"hooks": {"PreToolUse": [{
            "matcher": "Edit|Write|Bash|PowerShell",
            "hooks": [{"type": "command", "command": "python lib/holder_tree_guard.py"}],
        }]}}, "unavailable"),
        ({"hooks": {"PreToolUse": [{
            "matcher": "Edit|Write|NotebookEdit|Bash|PowerShell",
            "hooks": [{"type": "command", "command": "python unrelated.py"}],
        }]}}, "unavailable"),
        ({"hooks": {"PreToolUse": [{
            "matcher": "Edit|Write|NotebookEdit|Bash|PowerShell",
            "hooks": [{"type": "command", "command": "echo lib/holder_tree_guard.py"}],
        }]}}, "unavailable"),
        (complete, "available"),
    )
    for environment_present in (False, True):
        if environment_present:
            monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "fixture")
            monkeypatch.setenv("CLAUDECODE", "1")
        else:
            monkeypatch.delenv("CLAUDE_CODE_ENTRYPOINT", raising=False)
            monkeypatch.delenv("CLAUDECODE", raising=False)
        for value, expected in cases:
            settings_path.unlink(missing_ok=True)
            if isinstance(value, bytes):
                settings_path.write_bytes(value)
            elif value is not None:
                settings_path.write_text(json.dumps(value), encoding="utf-8")
            assert work.holder_guard_status(tmp_path) == expected


def test_current_root_evidence_refuses_every_invalid_class(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, branch = work.create_implementation_root(
        holder, "example/product", 12, None, "holder-session"
    )
    valid = registry_row(implementation, holder, branch)
    decision = work.Decision("floor", True, "resume", "fixture")

    def refused(rows):
        write_registry_rows(rows)
        selected = work._dispatch_root(
            state(pr=True), decision, holder, None, "holder-session"
        )
        assert isinstance(selected, work.Decision)
        assert selected.dispatch is False
        return selected.detail

    assert "no active" in refused([])
    assert "multiple active" in refused([valid.copy(), valid.copy()])
    missing = valid.copy()
    missing["root"] = str(tmp_path / "missing")
    assert "is missing" in refused([missing])
    wrong_holder = valid.copy()
    wrong_holder["holder_root"] = str(tmp_path / "another-holder")
    assert "another holder root" in refused([wrong_holder])
    wrong_branch = valid.copy()
    wrong_branch["branch"] = "tradecraft/wrong"
    assert "branch mismatch" in refused([wrong_branch])
    git(implementation, "checkout", "--detach")
    assert "is detached" in refused([valid.copy()])
    git(implementation, "switch", branch)
    foreign = repository(tmp_path, "foreign")
    foreign_row = valid.copy()
    foreign_row["root"] = str(foreign)
    foreign_row["branch"] = work._attached_branch(foreign)
    assert "another Git repository" in refused([foreign_row])

    inactive = valid.copy()
    inactive["active"] = False
    write_registry_rows([inactive])
    artifact = work._dispatch_root(
        state(AFFIRMED), work.Decision("artifact", True, "fresh", "fixture"),
        holder, None, "holder-session",
    )
    assert isinstance(artifact, work.Decision)
    assert "registration history" in artifact.detail


def test_legacy_registration_migrates_before_dispatch_and_names_the_proof_gap(
        tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, branch = work.create_implementation_root(
        holder, "example/product", 12, None, "holder-session"
    )
    legacy = registry_row(implementation, holder, branch)
    legacy.pop("holder_root")
    legacy.pop("branch")
    write_registry_rows([legacy])
    launches = []
    original_run = subprocess.run

    def run(command, *args, **kwargs):
        if len(command) > 1 and Path(command[1]).name == "dispatch_implementer.py":
            recorded = work.read_registry()["worktrees"][0]
            assert recorded["holder_root"] == str(holder)
            assert recorded["branch"] == branch
            dispatch = Path(command[command.index("--dispatch") + 1])
            launches.append((command, dispatch.read_bytes()))
            return subprocess.CompletedProcess(command, 0)
        return original_run(command, *args, **kwargs)

    monkeypatch.setattr(work.subprocess, "run", run)
    monkeypatch.setattr(work, "_recipient_run", run)
    monkeypatch.setattr(work, "resume_session", lambda *_args, **_kwargs: SESSION)
    fixture = state(AFFIRMED, pr=True)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root)
    decision = work.Decision("floor", True, "resume", "fixture", "existing detail")

    assert work.execute_stage(
        fixture, decision, holder, None, "holder-session"
    , floor_command="python fixture-check.py") == 0

    notice = (
        "implementation registration migrated; recorded-holder check was not "
        "enforced on this run"
    )
    emitted = json.loads(capsys.readouterr().out.splitlines()[0])
    assert emitted["detail"] == f"existing detail; {notice}"
    assert len(launches) == 1
    command, prompt = launches[0]
    assert Path(command[command.index("--root") + 1]) == implementation
    assert notice.encode() in prompt

    other_holder = tmp_path / "other-holder"
    git(holder, "worktree", "add", "-b", "holder-other", str(other_holder), "HEAD")
    with pytest.raises(work.WorkError, match="another holder root"):
        work.resolve_implementation_root(other_holder, "example/product", 12, None)
    git(implementation, "branch", "-m", "tradecraft/12-deadbeefdead")
    with pytest.raises(work.WorkError, match="branch mismatch"):
        work.resolve_implementation_root(holder, "example/product", 12, None)


def test_legacy_migration_refuses_holder_root_and_names_adopt(
        tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    branch = work._attached_branch(holder)
    legacy = registry_row(holder, holder, branch)
    legacy.pop("holder_root")
    legacy.pop("branch")
    write_registry_rows([legacy])
    before = work.registry_path().read_bytes()

    with pytest.raises(work.WorkError, match="run adopt with a distinct"):
        work.resolve_implementation_root(holder, "example/product", 12, None)

    assert work.registry_path().read_bytes() == before


@pytest.mark.parametrize(("case", "message"), [
    ("missing-holder", "invalid holder_root or branch"),
    ("missing-branch", "invalid holder_root or branch"),
    ("empty-holder", "invalid holder_root or branch"),
    ("nonstring-branch", "invalid holder_root or branch"),
    ("missing-root", "is missing"),
    ("nested-root", "not a Git worktree top level"),
    ("detached-root", "is detached"),
    ("foreign-root", "another Git repository"),
])
def test_legacy_migration_refuses_unproved_shapes_without_rewriting_registry(
        tmp_path, monkeypatch, case, message):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, branch = work.create_implementation_root(
        holder, "example/product", 12, None, "holder-session"
    )
    row = registry_row(implementation, holder, branch)
    if case == "missing-holder":
        row.pop("holder_root")
    elif case == "missing-branch":
        row.pop("branch")
    elif case == "empty-holder":
        row["holder_root"] = ""
    elif case == "nonstring-branch":
        row["branch"] = 12
    else:
        row.pop("holder_root")
        row.pop("branch")
        if case == "missing-root":
            row["root"] = str(tmp_path / "missing")
        elif case == "nested-root":
            nested = implementation / "nested"
            nested.mkdir()
            row["root"] = str(nested)
        elif case == "detached-root":
            git(implementation, "checkout", "--detach")
        elif case == "foreign-root":
            foreign = repository(tmp_path, "foreign")
            row["root"] = str(foreign)
    write_registry_rows([row])
    before = work.registry_path().read_bytes()

    selected = work._dispatch_root(
        state(pr=True), work.Decision("floor", True, "resume", "fixture"),
        holder, None, "holder-session",
    )

    assert isinstance(selected, work.Decision)
    assert selected.dispatch is False
    assert message in selected.detail
    assert work.registry_path().read_bytes() == before


def test_legacy_migration_write_failure_refuses_dispatch_without_changing_registry(
        tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, branch = work.create_implementation_root(
        holder, "example/product", 12, None, "holder-session"
    )
    legacy = registry_row(implementation, holder, branch)
    legacy.pop("holder_root")
    legacy.pop("branch")
    write_registry_rows([legacy])
    before = work.registry_path().read_bytes()

    def fail_write(_current):
        raise OSError("fixture write failure")

    monkeypatch.setattr(work, "write_registry", fail_write)
    selected = work._dispatch_root(
        state(pr=True), work.Decision("floor", True, "resume", "fixture"),
        holder, None, "holder-session",
    )

    assert isinstance(selected, work.Decision)
    assert selected.dispatch is False
    assert "cannot persist migrated" in selected.detail
    assert work.registry_path().read_bytes() == before


def test_sweep_releases_only_proven_terminal_rows_and_keeps_worktrees(
        tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    states = {
        1: ("open", [{"number": 101, "state": "closed", "merged_at": None,
                       "body": "Fixes #1"}]),
        2: ("open", [{"number": 102, "state": "closed", "merged_at": "now",
                       "body": "Fixes #2"}]),
        3: ("closed", []),
        4: ("open", [{"number": 104, "state": "open", "merged_at": None,
                       "body": "Fixes #4"}]),
        5: ("open", []),
        6: ("open", [
            {"number": 106, "state": "closed", "body": "Fixes #6"},
            {"number": 107, "state": "closed", "body": "Resolves #6"},
        ]),
    }
    values = {}
    rows = []
    roots = {}
    for issue_number in range(1, 8):
        root = tmp_path / f"kept-{issue_number}"
        root.mkdir()
        roots[issue_number] = root
        rows.append({
            "root": str(root), "repository": "acme/widget", "issue": issue_number,
            "instalment": None, "active": True,
        })
        if issue_number in states:
            issue_state, pulls = states[issue_number]
            base = "repos/acme/widget"
            values[f"{base}/issues/{issue_number}"] = {
                "number": issue_number, "state": issue_state, "body": "",
            }
            values[f"{base}/issues/{issue_number}/comments"] = []
            values.update(listing(base, issue_number, pulls))
    write_registry_rows(rows)
    work.sweep_registry(FakeTransport(values))
    recorded = {row["issue"]: row["active"] for row in work.read_registry()["worktrees"]}
    assert recorded == {
        1: True, 2: False, 3: False, 4: True, 5: True, 6: True, 7: True,
    }
    assert all(root.is_dir() for root in roots.values())
    warnings = capsys.readouterr().err
    assert "acme/widget#6" not in warnings
    assert "acme/widget#7" in warnings


@pytest.mark.parametrize(("pull_branch", "merged_at", "expected_active"), [
    ("tradecraft/12-former", "now", True),
    ("tradecraft/12-current", None, True),
    ("tradecraft/12-current", "now", False),
])
def test_sweep_releases_only_a_terminal_pull_request_for_the_registered_branch(
        tmp_path, monkeypatch, pull_branch, merged_at, expected_active):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = tmp_path / "holder"
    holder.mkdir()
    implementation = tmp_path / "implementation"
    implementation.mkdir()
    write_registry_rows([{
        "root": str(implementation), "holder_root": str(holder),
        "branch": "tradecraft/12-current", "repository": "acme/widget",
        "issue": 12, "instalment": None, "active": True,
    }])
    base = "repos/acme/widget"
    values = {
        f"{base}/issues/12": {
            "number": 12, "state": "open", "body": "",
        },
        f"{base}/issues/12/comments": [],
        **listing(base, 12, [{
            "number": 112, "state": "closed", "merged_at": merged_at,
            "body": "Fixes #12", "head": {"ref": pull_branch},
        }]),
    }

    work.sweep_registry(FakeTransport(values))

    row = work.read_registry()["worktrees"][0]
    assert row["active"] is expected_active
    assert implementation.is_dir()


def test_direct_release_is_idempotent_and_keeps_legacy_worktree(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    legacy_root = tmp_path / "legacy"
    legacy_root.mkdir()
    write_registry_rows([{
        "root": str(legacy_root), "repository": "acme/widget", "issue": 3,
        "instalment": None, "active": True,
    }])
    assert work.release_registration("acme/widget", 3, legacy_root, None) == legacy_root
    assert work.release_registration("acme/widget", 3, legacy_root, None) == legacy_root
    assert work.read_registry()["worktrees"][0]["active"] is False
    assert legacy_root.is_dir()


def test_direct_release_selects_the_active_registration_from_history(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = tmp_path / "holder"
    holder.mkdir()
    former = tmp_path / "former"
    former.mkdir()
    current = tmp_path / "current"
    current.mkdir()
    write_registry_rows([
        {
            "root": str(former), "holder_root": str(holder),
            "repository": "acme/widget", "issue": 3,
            "instalment": None, "active": False,
        },
        {
            "root": str(current), "holder_root": str(holder),
            "repository": "acme/widget", "issue": 3,
            "instalment": None, "active": True,
        },
    ])

    assert work.release_registration("acme/widget", 3, holder, None) == current
    assert [row["active"] for row in work.read_registry()["worktrees"]] == [False, False]
    assert former.is_dir()
    assert current.is_dir()


def test_direct_release_is_a_noop_with_multiple_historical_registrations(
        tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = tmp_path / "holder"
    holder.mkdir()
    former = tmp_path / "former"
    former.mkdir()
    latest = tmp_path / "latest"
    latest.mkdir()
    write_registry_rows([
        {
            "root": str(former), "holder_root": str(holder),
            "repository": "acme/widget", "issue": 3,
            "instalment": None, "active": False,
        },
        {
            "root": str(latest), "holder_root": str(holder),
            "repository": "acme/widget", "issue": 3,
            "instalment": None, "active": False,
        },
    ])
    before = work.registry_path().read_bytes()

    assert work.release_registration("acme/widget", 3, holder, None) == latest
    assert [row["active"] for row in work.read_registry()["worktrees"]] == [False, False]
    assert work.registry_path().read_bytes() == before
    assert former.is_dir()
    assert latest.is_dir()


def test_direct_release_refuses_multiple_active_registrations(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = tmp_path / "holder"
    holder.mkdir()
    rows = []
    for name in ("first", "second"):
        root = tmp_path / name
        root.mkdir()
        rows.append({
            "root": str(root), "holder_root": str(holder),
            "repository": "acme/widget", "issue": 3,
            "instalment": None, "active": True,
        })
    write_registry_rows(rows)

    with pytest.raises(work.WorkError, match="multiple implementation registrations"):
        work.release_registration("acme/widget", 3, holder, None)

    assert all(row["active"] is True for row in work.read_registry()["worktrees"])


def test_release_command_sweeps_first_and_never_dispatches(tmp_path, monkeypatch, capsys):
    args = work.parser().parse_args([
        "release", "--repo", "acme/widget", "--issue", "3", "--root", str(tmp_path),
    ])
    calls = []
    monkeypatch.setattr(work, "sweep_registry", lambda transport: calls.append(transport))
    monkeypatch.setattr(
        work, "release_registration", lambda *_args: tmp_path / "implementation"
    )
    transport = object()
    assert work.run(
        args, transport=transport,
        executor=lambda *_args: pytest.fail("release must not dispatch"),
    ) == 0
    assert calls == [transport]
    assert "implementation" in capsys.readouterr().out
    assert "release" in work.parser().format_help()


def test_adopt_command_recovers_a_released_tree_without_dispatching_or_moving_it(
        tmp_path, monkeypatch, capsys):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, branch = work.create_implementation_root(
        holder, "example/product", 12, None, "first-holder-session"
    )
    assert work.release_registration("example/product", 12, holder, None) == implementation
    competing = tmp_path / "competing"
    competing.mkdir()
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    current = work.read_registry()
    current["worktrees"].extend([
        {
            "root": str(competing), "repository": "example/product", "issue": 12,
            "instalment": None, "active": True,
        },
        {
            "root": str(unrelated), "repository": "example/product", "issue": 13,
            "instalment": None, "active": True,
        },
    ])
    work.write_registry(current)
    worktrees_before = git(holder, "worktree", "list", "--porcelain").stdout
    calls = []
    monkeypatch.setattr(work, "sweep_registry", lambda transport: calls.append(transport))
    args = work.parser().parse_args([
        "adopt", "--repo", "example/product", "--issue", "12",
        "--root", str(holder), "--implementation-root", str(implementation),
        "--holder-session-id", SESSION,
    ])
    transport = object()

    assert work.run(
        args, transport=transport,
        executor=lambda *_args: pytest.fail("adopt must not dispatch"),
    ) == 0

    assert calls == [transport]
    returned = json.loads(capsys.readouterr().out)
    assert {key: returned[key] for key in ("adopted_root", "branch")} == {
        "adopted_root": str(implementation), "branch": branch,
    }
    rows = work.read_registry()["worktrees"]
    matching = [row for row in rows if row.get("issue") == 12]
    active = [row for row in matching if row.get("active") is True]
    assert len(active) == 1
    assert active[0] == {
        "root": str(implementation), "repository": "example/product", "issue": 12,
        "instalment": None, "active": True, "holder_session_id": SESSION,
        "holder_write_guard": "unavailable", "holder_root": str(holder),
        "branch": branch, "revision_before": active[0]["revision_before"],
        "status_before": "",
    }
    assert active[0]["revision_before"]
    assert all(row.get("active") is False for row in matching[:-1])
    assert next(row for row in rows if row.get("issue") == 13)["active"] is True
    assert work.resolve_implementation_root(
        holder, "example/product", 12, None
    ) == (implementation, branch, False)
    assert git(holder, "worktree", "list", "--porcelain").stdout == worktrees_before
    assert implementation.is_dir()
    assert competing.is_dir()


def test_adopt_accepts_a_non_entrance_branch(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, _branch = work.create_implementation_root(
        holder, "example/product", 12, None, "first-holder-session"
    )
    git(implementation, "branch", "-m", "legacy-feature")

    adopted_root, adopted_branch = work.adopt_registration(
        holder, implementation, "example/product", 12, None, SESSION
    )

    assert (adopted_root, adopted_branch) == (implementation, "legacy-feature")
    matching = [
        row for row in work.read_registry()["worktrees"]
        if row.get("repository") == "example/product" and row.get("issue") == 12
    ]
    assert sum(row.get("active") is True for row in matching) == 1
    assert matching[-1]["branch"] == "legacy-feature"


def test_adopt_refuses_another_issues_entrance_branch_without_changing_registry(
        tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, _branch = work.create_implementation_root(
        holder, "example/product", 12, None, "first-holder-session"
    )
    before = work.registry_path().read_bytes()

    with pytest.raises(work.WorkError, match="does not belong to issue 13"):
        work.adopt_registration(
            holder, implementation, "example/product", 13, None, SESSION
        )

    assert work.registry_path().read_bytes() == before


def test_adopt_requires_an_instalment_when_named_registrations_exist(
        tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, _branch = work.create_implementation_root(
        holder, "example/product", 12, None, "first-holder-session"
    )
    current = work.read_registry()
    named = dict(current["worktrees"][0])
    named["instalment"] = "2"
    current["worktrees"].append(named)
    work.write_registry(current)
    before = work.registry_path().read_bytes()

    with pytest.raises(work.WorkError, match="requires --instalment"):
        work.adopt_registration(
            holder, implementation, "example/product", 12, None, SESSION
        )

    assert work.registry_path().read_bytes() == before


@pytest.mark.parametrize(("case", "message"), [
    ("missing-holder-identity", "requires --holder-session-id"),
    ("holder-root", "distinct from the holder root"),
    ("missing-root", "does not exist"),
    ("nested-root", "not a Git worktree top level"),
    ("detached-root", "is detached"),
    ("foreign-root", "another Git repository"),
])
def test_adopt_refuses_unproved_trees_without_changing_registry(
        tmp_path, monkeypatch, case, message):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = repository(tmp_path, "holder")
    implementation, branch = work.create_implementation_root(
        holder, "example/product", 12, None, "first-holder-session"
    )
    issue = 12
    identity = SESSION
    candidate = implementation
    if case == "missing-holder-identity":
        identity = ""
    elif case == "holder-root":
        candidate = holder
    elif case == "missing-root":
        candidate = tmp_path / "missing"
    elif case == "nested-root":
        candidate = implementation / "nested"
        candidate.mkdir()
    elif case == "detached-root":
        git(implementation, "checkout", "--detach")
    elif case == "foreign-root":
        candidate = repository(tmp_path, "foreign")
        git(candidate, "branch", "-m", "tradecraft/12-fedcba987654")
    before = work.registry_path().read_bytes()

    with pytest.raises(work.WorkError, match=message):
        work.adopt_registration(
            holder, candidate, "example/product", issue, None, identity
        )

    assert work.registry_path().read_bytes() == before
    assert implementation.is_dir()
    assert branch.startswith("tradecraft/12-")


def test_help_distinguishes_direct_commands_from_a_dispatching_stage():
    help_text = " ".join(work.parser().format_help().split())
    assert (
        "Report the next change step without mutation, explicitly run one named stage"
    ) in help_text
    assert (
        "omit to decide read-only; run names one stage; tree builds a consumer root"
    ) in help_text
    assert "--implementation-root IMPLEMENTATION_ROOT" in help_text
    assert "--holder-session-id HOLDER_SESSION_ID" in help_text
    assert "--tree-metadata TREE_METADATA" in help_text
    assert "required by adopt" in help_text


# Launch planning reads the same defaults and bridge as the command route.
def ruling_file(tmp_path, monkeypatch, role="implementer", vendor="codex", replaces=None):
    home = tmp_path / "home"
    (home / ".tradecraft").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    path = home / ".tradecraft" / "model-rulings.json"
    path.write_bytes(json.dumps({"schema_version": 1, "entries": [{
        "id": "test-ruling", "role": role, "vendor": vendor,
        "replaces": replaces or {"model": "gpt-6.2-sol", "effort": "xhigh"},
        "model": "ruled-model", "effort": "ruled-effort", "source": "issuecomment-ruling",
    }]}).encode())
    return path


@pytest.mark.parametrize(("stage", "role", "vendor", "model", "effort"), [
    ("artifact", "artifact_author", "codex", "gpt-6.2-sol", "xhigh"),
    ("build", "implementer", "codex", "gpt-6.2-sol", "xhigh"),
    ("cold-seat", "cold_seat", "claude", "claude-opus-5-5", "xhigh"),
    ("use", "use_consumer", "claude", "claude-opus-5-5", "max"),
])
def test_report_launch_plan_is_read_only(tmp_path, monkeypatch, stage, role, vendor, model, effort):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    fixture = state(AFFIRMED)
    fixture.record_root = tmp_path / "dispatches"
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: pytest.fail("report created a root"))
    monkeypatch.setattr(work, "write_registry", lambda *_a: pytest.fail("report wrote registry"))
    monkeypatch.setattr(work, "sweep_registry", lambda *_a: pytest.fail("report swept registry"))
    monkeypatch.setattr(work, "_reserve_handover", lambda *_a, **_k: pytest.fail("report reserved handover"))
    monkeypatch.setattr(work.subprocess, "run", lambda *_a, **_k: pytest.fail("report ran a process"))
    monkeypatch.setattr(work, "_recipient_run", lambda *_a, **_k: pytest.fail("report ran a process"))
    before = sorted(tmp_path.rglob("*"))
    decision = work.Decision(stage, stage != "use", "fresh", "fixture")
    plan = work._reported_decision(fixture, decision).as_dict()["launch_settings"]
    assert plan["status"] == "resolved"
    assert plan["role"] == role
    primary = plan["primary"]
    assert (primary["vendor"], primary["model"], primary["effort"]) == (vendor, model, effort)
    assert set(primary["sources"]) == {"vendor", "model", "effort"}
    assert primary["baseline"] == {"model": model, "effort": effort}
    if stage in {"use", "cold-seat"}:
        assert plan["fallback"]["vendor"] == "codex"
        assert plan["fallback"]["condition"] == "primary availability failure only"
    assert sorted(tmp_path.rglob("*")) == before


def test_report_bridge_issue_precedence_and_whole_choice_clearing(tmp_path, monkeypatch):
    path = ruling_file(tmp_path, monkeypatch)
    fixture = state(AFFIRMED,
        "<!-- tradecraft:model-override:v1 implementer=codex:chosen:chosen-effort -->")
    decision = work.Decision("build", True, "fresh", "fixture")
    plan = work._launch_plan(fixture, decision)
    assert plan["primary"]["model"] == "chosen"
    assert "issue-comment" in plan["primary"]["sources"]["model"]
    fixture.issue_comments.append({"body": "<!-- tradecraft:model-override:v1 -->",
                                   "user": {"login": PRODUCER}})
    restored = work._launch_plan(fixture, decision)
    assert restored["primary"]["model"] == "ruled-model"
    source = restored["primary"]["sources"]["model"]
    assert json.loads(source.removeprefix("model ruling "))["path"] == str(path.resolve())
    assert "test-ruling" in source and "issuecomment-ruling" in source
    entry = json.loads(path.read_bytes())
    entry["entries"][0]["replaces"]["effort"] = "superseded"
    path.write_bytes(json.dumps(entry).encode())
    lapsed = work._launch_plan(fixture, decision)["primary"]
    assert lapsed["model"] == "gpt-6.2-sol"
    assert lapsed["bridge"]["disposition"] == "lapsed"
    assert lapsed["bridge"]["running"] == lapsed["baseline"]


def test_resume_report_keeps_historical_request_and_all_observations(tmp_path, monkeypatch):
    ruling_file(tmp_path, monkeypatch)
    fixture = state(AFFIRMED)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root)
    request_path = fixture.record_root / "build" / "result.md.request.json"
    run_path = fixture.record_root / "build" / "result.md.run.json"
    requested = json.loads(request_path.read_bytes())
    requested["requested"].update(model="historical-request", effort="historical-effort",
                                   sources={"model": "old-ruling", "effort": "old-effort-source"})
    request_path.write_bytes(json.dumps(requested).encode())
    run = json.loads(run_path.read_bytes())
    run["attempts"][0]["observed"].update(reported_models=["native-one", "native-two"],
                                       reported_effort=None, reported_effort_unavailable_reason="absent")
    run_path.write_bytes(json.dumps(run).encode())
    plan = work._launch_plan(fixture, work.Decision("floor", True, "resume", "fixture"))
    assert plan["primary"]["model"] == "ruled-model"
    assert plan["session"]["id"] == SESSION
    assert plan["session"]["vendor"] == "codex"
    assert plan["session"]["requested"]["model"] == "historical-request"
    assert plan["session"]["requested"]["sources"]["model"] == "old-ruling"
    assert plan["session"]["observations"][0]["reported_models"] == ["native-one", "native-two"]
    assert plan["session"]["observations"][0]["reported_effort"] is None


def test_marker_only_resume_reports_unknown_historical_model(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    fixture = state(AFFIRMED, f"<!-- tradecraft:builder-session:v1 session={SESSION} vendor=claude -->")
    fixture.record_root = tmp_path / "dispatches"
    plan = work._launch_plan(fixture, work.Decision("floor", True, "resume", "fixture"))
    assert plan["primary"]["vendor"] == "claude"
    assert plan["session"]["vendor"] == "claude"
    assert plan["session"]["requested"]["model"] is None
    assert "marker" in plan["session"]["requested"]["unavailable_reason"]


def test_bad_bridge_report_retains_recommendation_and_run_refuses_before_root(tmp_path, monkeypatch):
    path = ruling_file(tmp_path, monkeypatch)
    path.write_bytes(b"{")
    fixture = state(AFFIRMED)
    decision = work.Decision("build", True, "fresh", "fixture")
    report = work._reported_decision(fixture, decision).as_dict()
    assert report["stage"] == "build" and report["dispatch"] is True
    assert report["launch_settings"]["status"] == "unresolved"
    assert str(path.resolve()) in report["launch_settings"]["reason"]
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: pytest.fail("created a root"))
    with pytest.raises(launch_settings.SettingsError):
        work.execute_stage(fixture, decision, tmp_path, None, "holder", floor_command="python fixture-check.py")
    # Holder endpoints have no bridge dependency.
    for stage in ("proof", "ready-reviewers", "release-report", "terminal"):
        assert work._reported_decision(fixture, work.Decision(stage, False, None, "fixture")).launch_settings is None


def test_named_run_plan_is_snapshot_and_agrees_with_command(tmp_path, monkeypatch, capsys):
    path = ruling_file(tmp_path, monkeypatch)
    fixture = state(AFFIRMED)
    root = tmp_path / "implementation"
    root.mkdir()
    def selected_root(*_a, **_k):
        # A concurrent ruling edit after planning cannot alter this command.
        path.write_bytes(b"malformed later file")
        return root, None, False
    monkeypatch.setattr(work, "_dispatch_root", selected_root)
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, explicit=None: [f"--{vendor}", "fixture"])
    def launch(command, **_kwargs):
        printed = capsys.readouterr().out
        plans = [json.loads(line.split("launch_settings ", 1)[1]) for line in printed.splitlines()
                 if line.startswith("work: launch_settings ")]
        assert len(plans) == 1 and plans[0]["stage"] == "build"
        primary = plans[0]["primary"]
        assert command[command.index("--model") + 1] == primary["model"] == "ruled-model"
        assert command[command.index("--effort") + 1] == primary["effort"] == "ruled-effort"
        assert command[command.index("--model-source") + 1] == primary["sources"]["model"]
        return subprocess.CompletedProcess(command, 0)
    monkeypatch.setattr(work.subprocess, "run", launch)
    monkeypatch.setattr(work, "_recipient_run", launch)
    assert work.execute_stage(fixture, work.Decision("build", True, "fresh", "holder-named-stage"),
                              tmp_path, None, "holder", floor_command="python fixture-check.py") == 0


@pytest.mark.parametrize("returncode", [0, 1, None])
def test_implementer_return_report_requires_launcher_return(tmp_path, monkeypatch, returncode):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    fixture = state(AFFIRMED)
    root = tmp_path / "implementation"
    root.mkdir()
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: (root, None, False))
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, explicit=None: [f"--{vendor}", "fixture"])
    reports = []
    monkeypatch.setattr(work, "_emit_report", lambda value, *_a, **_k: reports.append(value))
    def launch(command, **_kwargs):
        if returncode is None:
            raise subprocess.TimeoutExpired(command, 1)
        return subprocess.CompletedProcess(command, returncode)
    monkeypatch.setattr(work, "_recipient_run", launch)
    decision = work.Decision("build", True, "fresh", "holder-named-stage")
    if returncode is None:
        with pytest.raises(work.WorkError, match="bounded recording allowance"):
            work.execute_stage(fixture, decision, tmp_path, None, "holder", floor_command="python fixture-check.py")
    else:
        assert work.execute_stage(fixture, decision, tmp_path, None, "holder", floor_command="python fixture-check.py") == returncode
    assert sum(value.get("implementer_returned") is True for value in reports) == (0 if returncode is None else 1)


@pytest.mark.parametrize("root_fields", [{}, {"root": None}, {"root": ""},
                                        {"root": False}, {"root": []}, {"root": {}}])
def test_report_invalid_registration_root_is_unresolved_and_read_only(tmp_path, monkeypatch, root_fields):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    fixture = state(AFFIRMED)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root)
    row = {"repository": fixture.repo, "issue": fixture.issue_number, "active": True}
    row.update(root_fields)
    write_registry_rows([row])
    before = work.registry_path().read_bytes()
    monkeypatch.setattr(work, "write_registry", lambda *_a: pytest.fail("report wrote registry"))
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: pytest.fail("report proved a root"))
    monkeypatch.setattr(work.subprocess, "run", lambda *_a, **_k: pytest.fail("report ran a process"))
    monkeypatch.setattr(work, "_recipient_run", lambda *_a, **_k: pytest.fail("report ran a process"))
    report = work._reported_decision(fixture, work.Decision("floor", True, "resume", "fixture")).as_dict()
    assert report["stage"] == "floor" and report["dispatch"] is True
    assert report["launch_settings"]["status"] == "unresolved"
    assert "invalid root evidence" in report["launch_settings"]["reason"]
    assert work.registry_path().read_bytes() == before


@pytest.mark.parametrize("stage", ["build", "floor", "review-disposition"])
@pytest.mark.parametrize("case", ["multiple", "missing-legacy"])
def test_run_planning_root_failure_retains_structured_refusal(tmp_path, monkeypatch, capsys, stage, case):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    holder = repository(tmp_path, "holder")
    fixture = state(AFFIRMED)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root)
    row = {"root": str(tmp_path / "missing"), "repository": fixture.repo,
           "issue": fixture.issue_number, "active": True}
    write_registry_rows([row, dict(row)] if case == "multiple" else [row])
    before = work.registry_path().read_bytes()
    monkeypatch.setattr(work, "create_implementation_root", lambda *_a: pytest.fail("created a root"))
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, explicit=None: [f"--{vendor}", "fixture"])
    assert work.execute_stage(fixture, work.Decision(stage, True, "resume", "fixture"),
                              holder, None, "holder", floor_command="python fixture-check.py") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["stage"] == stage and report["dispatch"] is False
    assert report["status"] == "refused"
    assert report["reason"] == f"implementation-root-unproved-for-{stage}"
    assert report["detail"]
    assert work.registry_path().read_bytes() == before


def test_resume_plan_source_change_then_reversion_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    fixture = state(AFFIRMED)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root)
    run_path = fixture.record_root / "build" / "result.md.run.json"
    original = run_path.read_bytes()
    root = tmp_path / "implementation"
    root.mkdir()
    original_plan = work._launch_plan
    def changed_plan(*a, **kw):
        run = json.loads(original)
        run["attempts"][0]["observed"]["session_id"] = OTHER_SESSION
        run_path.write_bytes(json.dumps(run).encode())
        return original_plan(*a, **kw)
    def reverted_source(*_a, **_kw):
        run_path.write_bytes(original)
        return root, None, False
    monkeypatch.setattr(work, "_launch_plan", changed_plan)
    monkeypatch.setattr(work, "_dispatch_root", reverted_source)
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, explicit=None: [f"--{vendor}", "fixture"])
    monkeypatch.setattr(work.subprocess, "run", lambda *_a, **_kw: pytest.fail("launched a session different from the plan"))
    monkeypatch.setattr(work, "_recipient_run", lambda *_a, **_kw: pytest.fail("launched a session different from the plan"))
    with pytest.raises(work.WorkError, match="resume source changed after launch planning"):
        work.execute_stage(fixture, work.Decision("floor", True, "resume", "fixture"),
                           tmp_path, None, "holder", floor_command="python fixture-check.py")


def test_use_report_defers_comparison_until_consumer_tree_is_validated(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    fixture = state(AFFIRMED)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root, name="codex.md")
    dispatch_bundle(fixture.record_root, name="claude.md", completed_at="2026-09-21T10:00:00+00:00")
    for name, vendor, revision in (("codex", "codex", SHA), ("claude", "claude", BASE_SHA)):
        request_path = fixture.record_root / "build" / f"{name}.md.request.json"
        run_path = fixture.record_root / "build" / f"{name}.md.run.json"
        request = json.loads(request_path.read_bytes())
        request["requested"]["vendor"] = vendor
        request_path.write_bytes(json.dumps(request).encode())
        run = json.loads(run_path.read_bytes())
        run.update(actual_vendor=vendor, revision_after=revision)
        run_path.write_bytes(json.dumps(run).encode())
    assert work._producer_vendor(fixture, work.RESUME_SOURCE_STAGES["build"])[0] == "claude"
    assert work._producer_vendor(fixture, work.RESUME_SOURCE_STAGES["build"], revision=SHA)[0] == "codex"
    monkeypatch.setattr(work, "_producer_vendor", lambda *_a, **_kw: pytest.fail("report guessed the tree's producer"))
    before = sorted(tmp_path.rglob("*"))
    plan = work._reported_decision(fixture, work.Decision("use", False, None, "holder job pending")).launch_settings
    assert plan["fallback"]["comparison_vendor"] is None
    assert plan["fallback"]["comparison_vendor_source"] is None
    assert "validated recipient tree" in plan["fallback"]["comparison_vendor_unavailable_reason"]
    assert sorted(tmp_path.rglob("*")) == before


def test_report_handover_preview_keeps_reservation_and_predecessor(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".tradecraft").mkdir(parents=True)
    (home / ".tradecraft" / "implementer-vendor").write_bytes(b"claude")
    monkeypatch.setattr(Path, "home", lambda: home)
    fixture = state(AFFIRMED)
    fixture.record_root = tmp_path / "dispatches"
    fixture.holder_root = tmp_path / "implementation"
    dispatch_bundle(fixture.record_root)
    decision = work.Decision("floor", True, "resume", "fixture")
    source = work._resume_source("example/product#12", "floor", fixture.record_root)
    path = work._handover_path(fixture, "implementer", fixture.holder_root, None)
    first = work._launch_plan(fixture, decision)
    assert first["continuity"] == "handover"
    assert first["predecessor"]["vendor"] == "codex"
    assert first["handover"]["replacement_session"] is None
    assert not path.exists()
    reservation = {"schema_version": 1, "from_vendor": "codex", "to_vendor": "claude",
                   "from_session": SESSION, "from_bundle": source.path,
                   "replacement_session": OTHER_SESSION, "phase": "unresolved"}
    path.parent.mkdir(parents=True)
    path.write_bytes(json.dumps(reservation).encode())
    original = path.read_bytes()
    second = work._reported_decision(fixture, decision).launch_settings
    assert second["status"] == "unresolved"
    assert second["primary"]["vendor"] == "claude"
    assert second["predecessor"]["id"] == SESSION
    assert second["handover"]["replacement_session"] == OTHER_SESSION
    assert path.read_bytes() == original



def test_named_stage_report_uses_named_role_not_recommendation(tmp_path, monkeypatch):
    ruling_file(tmp_path, monkeypatch)
    relay_launch("acme/widget#3")
    write_policy(tmp_path)
    args = work.parser().parse_args([
        "run", "build", "--repo", "acme/widget", "--issue", "3", "--root", str(tmp_path),
    ])
    captured = []
    class Transport:
        def closing_pull_requests(self, query, variables):
            return closing_page([])

        def get(self, endpoint, *, paginate=False):
            if endpoint.endswith("/comments") or endpoint.endswith("/timeline?per_page=100"):
                return []
            return {"number": 3, "state": "open", "body": "", "labels": []}
    work.run(args, transport=Transport(), executor=lambda state, decision, *_a: captured.append(decision) or 0)
    assert captured[0].stage == "build"
    assert "current recommendation: convergence" in captured[0].detail
    assert captured[0].launch_settings["role"] == "implementer"
    assert captured[0].launch_settings["primary"]["model"] == "ruled-model"


def test_resume_plan_refuses_malformed_matching_bundle(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    fixture = state(AFFIRMED)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root, session=None)
    plan = work._reported_decision(fixture, work.Decision("floor", True, "resume", "fixture")).launch_settings
    assert plan["status"] == "unresolved"
    assert "no valid session" in plan["reason"]


def test_use_bridge_compares_entrance_baseline_without_changing_direct_default(tmp_path, monkeypatch):
    ruling_file(tmp_path, monkeypatch, "use_consumer", "claude",
                {"model": "claude-opus-5-5", "effort": "max"})
    fixture = state(AFFIRMED)
    plan = work._launch_plan(fixture, work.Decision("use", False, None, "holder job pending"))
    assert plan["primary"]["effort"] == "ruled-effort"
    assert plan["primary"]["baseline"]["effort"] == "max"
    assert plan["fallback"]["eligible"] is False
    assert "capability execute" in plan["fallback"]["unavailable_reason"]
    direct = launch_settings.resolve("use_consumer", "claude", "claude-opus-5-5", "xhigh",
                                     "model default", "effort default", bridge=launch_settings.read_bridge())
    assert direct.effort == "xhigh"
    assert direct.bridge["disposition"] == "lapsed"


def test_resume_source_change_is_refused_before_recipient(tmp_path, monkeypatch):
    ruling_file(tmp_path, monkeypatch)
    fixture = state(AFFIRMED)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root)
    root = tmp_path / "implementation"
    root.mkdir()
    def change_source(*_a, **_k):
        path = fixture.record_root / "build" / "result.md.run.json"
        row = json.loads(path.read_bytes())
        row["attempts"][0]["observed"]["session_id"] = OTHER_SESSION
        path.write_bytes(json.dumps(row).encode())
        return root, None, False
    monkeypatch.setattr(work, "_dispatch_root", change_source)
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, explicit=None: [f"--{vendor}", "fixture"])
    monkeypatch.setattr(work.subprocess, "run", lambda *_a, **_k: pytest.fail("launched changed session"))
    monkeypatch.setattr(work, "_recipient_run", lambda *_a, **_k: pytest.fail("launched changed session"))
    with pytest.raises(work.WorkError, match="resume source changed"):
        work.execute_stage(fixture, work.Decision("floor", True, "resume", "fixture"),
                           tmp_path, None, "holder", floor_command="python fixture-check.py")



def test_changed_handover_identity_refuses_before_recipient(tmp_path, monkeypatch):
    home = tmp_path / "home"
    (home / ".tradecraft").mkdir(parents=True)
    (home / ".tradecraft" / "implementer-vendor").write_bytes(b"claude")
    monkeypatch.setattr(Path, "home", lambda: home)
    root = repository(tmp_path, "implementation")
    fixture = state(AFFIRMED)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root)
    source = work._resume_source("example/product#12", "floor", fixture.record_root)
    path = work._handover_path(fixture, "implementer", root, None)
    path.parent.mkdir(parents=True)
    row = {"schema_version": 1, "from_vendor": "codex", "to_vendor": "claude",
           "from_session": SESSION, "from_bundle": source.path,
           "replacement_session": OTHER_SESSION, "phase": "reserved"}
    path.write_bytes(json.dumps(row).encode())
    def change_reservation(*_a, **_k):
        row["replacement_session"] = "11111111-2222-3333-4444-555555555555"
        path.write_bytes(json.dumps(row).encode())
        return root, None, False
    monkeypatch.setattr(work, "_dispatch_root", change_reservation)
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, explicit=None: [f"--{vendor}", "fixture"])
    original = subprocess.run
    def launch(command, *a, **kw):
        if len(command) > 1 and Path(command[1]).name == "dispatch_implementer.py":
            pytest.fail("launched changed handover identity")
        return original(command, *a, **kw)
    monkeypatch.setattr(work.subprocess, "run", launch)
    monkeypatch.setattr(work, "_recipient_run", launch)
    with pytest.raises(work.WorkError, match="handover identity changed"):
        work.execute_stage(fixture, work.Decision("floor", True, "resume", "fixture"), root, None, "holder", floor_command="python fixture-check.py")



def test_claude_preamble_says_root_instructions_are_loaded_and_sends_nowhere_above_the_tree(tmp_path):
    # #893 R3: the tree's root instructions arrive natively; nested in-tree
    # files are still read, and nothing sends the builder to an ancestor copy.
    preamble = work.implementer_preamble("claude", tmp_path / "plugin").decode("utf-8")
    assert preamble.startswith("You are the implementer for this stage. Your tree's root instructions "
                               "(its CLAUDE.md and the files it imports, or its AGENTS.md where it has no "
                               "CLAUDE.md) are already loaded. ")
    assert ("Before editing a file, read any CLAUDE.md or AGENTS.md inside this tree that applies to it. "
            "Do not read instruction files in directories above this tree; they belong to another checkout.") in preamble
    assert "ancestor" not in preamble
    assert ("Project and local Claude settings are omitted so the holder hook does not run in this child; "
            "the tree's root instructions are loaded without them.") in preamble
    assert f"The shipped tradecraft plugin is at {tmp_path / 'plugin'}." in preamble
    assert preamble.endswith("unknowns and excess are recorded separately.\n")
    assert work.implementer_preamble("codex", tmp_path / "plugin") == b""


# --- #884: GitHub's merge verdict in release readiness, and rule-required thread resolution ---

RULES_ENDPOINT = "repos/example/product/rules/branches/main?per_page=100"
PROTECTION_ENDPOINT = "repos/example/product/branches/main/protection"
DAEMON_RULES = [
    {"type": "pull_request", "ruleset_source": "example", "ruleset_id": 1,
     "parameters": {"required_review_thread_resolution": False}},
    {"type": "pull_request", "ruleset_source": "example/product", "ruleset_id": 2,
     "parameters": {"required_review_thread_resolution": True}},
]
TRADECRAFT_RULES = [
    {"type": "pull_request", "ruleset_source": "example", "ruleset_id": 1,
     "parameters": {"required_review_thread_resolution": False}},
    {"type": "pull_request", "ruleset_source": "example/product", "ruleset_id": 2,
     "parameters": {"required_review_thread_resolution": False}},
    {"type": "required_status_checks", "ruleset_source": "example/product", "ruleset_id": 2,
     "parameters": {"strict_required_status_checks_policy": True}},
]
NOT_PROTECTED = work.WorkError("GitHub GET failed: Branch not protected (HTTP 404)")


def _thread(identity, comment_id, author, resolved=False):
    return {"id": identity, "isResolved": resolved, "isOutdated": False,
            "comments": {"nodes": [{"databaseId": comment_id, "author": {"login": author}}]}}


def _thread_page(nodes, cursor=None):
    return {"data": {"repository": {"pullRequest": {"reviewThreads": {
        "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}, "nodes": nodes}}}}}


class ThreadTransport(FakeTransport):
    """A read-only transport: every mutation fails the test, and threads come from a fixed query."""

    def __init__(self, values, pages=None, thread_error=None):
        super().__init__(values)
        self.pages = list(pages or [_thread_page([])])
        self.thread_error = thread_error
        self.thread_calls = []

    def review_threads(self, query, variables):
        self.thread_calls.append((query, dict(variables)))
        if self.thread_error is not None:
            raise self.thread_error
        return self.pages[(len(self.thread_calls) - 1) % len(self.pages)]

    def post(self, *_args, **_kwargs):
        pytest.fail("the read-only entrance posted")

    def patch(self, *_args, **_kwargs):
        pytest.fail("the read-only entrance patched")

    def mutate(self, *_args, **_kwargs):
        pytest.fail("the read-only entrance mutated")

    def graphql(self, *_args, **_kwargs):
        pytest.fail("the read-only entrance ran a mutating GraphQL call")


def release_ready(word="clean", *, checks=None):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE,
                    pr=True, draft=False, reviewer_ran=True)
    fixture.pr_comments.append({
        "id": 71, "body": f"<!-- tradecraft:proof:v1 head={SHA} -->",
        "user": {"login": PRODUCER},
    })
    fixture.proof_current = True
    fixture.checks = [gate_check()] if checks is None else checks
    # A declared CI floor met at this head: a failing check outside it leaves the floor intact.
    fixture.floor_public = {"outcome": "ci-met", "head": SHA}
    if word is None:
        fixture.pr.pop("mergeable_state")
    else:
        fixture.pr["mergeable_state"] = word
    fixture.synchronization["merge_state"] = work._merge_state_word(fixture.pr)
    return fixture


def run_release(fixture, tmp_path, capsys, transport=None, reason="holder-named-stage"):
    if transport is None:
        transport = FakeTransport({})
    transport.values["repos/example/product/pulls/7"] = deepcopy(fixture.pr)
    decision = work.Decision("release-report", False, None, reason)
    assert work.execute_stage(fixture, decision, tmp_path, None, transport=transport,
                              floor_command="python fixture-check.py") == 0
    return json.loads(capsys.readouterr().out)


def optional_check(name="optional-lint", conclusion="failure", status="completed"):
    return {"id": 95, "name": name, "status": status, "conclusion": conclusion,
            "head_sha": SHA, "started_at": "2026-09-23T12:00:00Z"}


@pytest.mark.parametrize("word", ["clean", "has_hooks", "unstable", "blocked"])
def test_884_C1_release_needs_a_verdict_github_will_merge(word, tmp_path, capsys):
    fixture = release_ready(word)
    decision = work.decide(fixture, RULES)
    report = run_release(fixture, tmp_path, capsys, reason=decision.reason)
    if word == "blocked":
        assert decision.stage != "release-report"
        assert report["reason"] != "all-evidence-complete"
        assert report["merge_verdict"]["ready"] is False
    else:
        assert (decision.stage, decision.reason) == ("release-report", "all-evidence-complete")
        assert report["merge_verdict"]["ready"] is True
        assert report["merge_verdict"]["verdict"] == word
        assert report["reason"] == "all-evidence-complete"


def test_884_C2_unstable_lists_failing_optional_checks_as_information(tmp_path, capsys):
    fixture = release_ready("unstable", checks=[gate_check(), optional_check()])
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == ("release-report", "all-evidence-complete")
    assert "optional-lint" in decision.detail
    report = run_release(fixture, tmp_path, capsys, reason=decision.reason)
    merge = report["merge_verdict"]
    assert merge["ready"] is True and merge["blocks"] == []
    assert [item["name"] for item in merge["information"]] == ["optional-lint"]
    assert report["reason"] == "all-evidence-complete"
    assert "optional-lint" in report["detail"] and "not a block" in report["detail"]
    quiet = release_ready("unstable")
    verdict = work._merge_readiness(quiet, SHA, work._release_gate_status(quiet, SHA))
    assert verdict["ready"] is True and verdict["blocks"] == []
    assert "no non-successful check run is visible" in verdict["information"][0]["note"]


def _daemon_threads_fixture(resolved=(False, False), *, rules=DAEMON_RULES, human_answered=False):
    fixture = release_ready("blocked")
    fixture.review_comments = [
        {"id": 501, "body": "finding", "user": {"login": REVIEWER, "type": "Bot"}},
        {"id": 503, "in_reply_to_id": 501, "body": "fixed", "user": {"login": PRODUCER}},
        {"id": 502, "body": "a human's question", "user": {"login": "maintainer"}},
    ]
    if human_answered:
        fixture.review_comments.append(
            {"id": 504, "in_reply_to_id": 502, "body": "declined - outside the brief",
             "user": {"login": PRODUCER}})
    transport = ThreadTransport(
        {RULES_ENDPOINT: rules, PROTECTION_ENDPOINT: NOT_PROTECTED},
        pages=[_thread_page([_thread("PRRT_a", 501, "reviewer-fixture", resolved[0]),
                             _thread("PRRT_b", 502, "maintainer", resolved[1])])],
    )
    fixture.synchronization = work._collect_synchronization(transport, fixture.pr)
    transport.thread_calls.clear()
    return fixture, transport


def test_884_C3_unresolved_threads_on_a_requiring_base_block_by_id(tmp_path, capsys):
    # The answered connected-reviewer thread 501 first returns to the builder (holder reading
    # for review disposition); the holder-named release report still names both threads by id.
    fixture, transport = _daemon_threads_fixture()
    assert fixture.synchronization["thread_resolution"]["required"] is True
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason, decision.detail) == (
        "review-disposition", "reviewer-thread-answered-unresolved", "501")
    report = run_release(fixture, tmp_path, capsys, transport=transport)
    assert report["reason"] == "merge-blocked-unresolved-review-threads"
    block = report["merge_verdict"]["blocks"][0]
    assert block["kind"] == "unresolved-review-threads"
    assert [(item["comment_id"], item["thread_id"]) for item in block["threads"]] == [
        (501, "PRRT_a"), (502, "PRRT_b")]
    assert [item["answered"] for item in block["threads"]] == [True, False]
    assert work.RESOLVE_THREAD_COMMAND in report["detail"]
    human, _transport = _daemon_threads_fixture(resolved=(True, False))
    decision = work.decide(human, RULES)
    assert (decision.stage, decision.reason) == (
        "waiting", "merge-blocked-unresolved-review-threads")
    assert "comment 502" in decision.detail and "comment 501" not in decision.detail
    assert work.RESOLVE_THREAD_COMMAND not in decision.detail
    resolved, _transport = _daemon_threads_fixture(resolved=(True, True))
    assert work.decide(resolved, RULES).reason == "merge-blocked-unattributed"


def test_884_answered_unresolved_connected_thread_returns_to_the_builder_to_resolve():
    fixture, _transport = _daemon_threads_fixture(resolved=(False, True))
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.dispatch, decision.continuity, decision.reason) == (
        "review-disposition", True, "resume", "reviewer-thread-answered-unresolved")
    prompt = work._stage_prompt(fixture, decision, floor_command="python fixture-check.py").decode()
    assert work.THREAD_RESOLUTION_INSTRUCTION in prompt
    assert ("Already answered; resolve without a new reply (root comment id -> thread id): "
            "501 -> PRRT_a.") in prompt
    assert "except a thread listed below as already answered" in prompt
    onward, _transport = _daemon_threads_fixture(resolved=(True, True))
    assert work.decide(onward, RULES).reason != "reviewer-thread-answered-unresolved"
    assert work._answered_unresolved_threads(onward) == []


def test_884_a_holder_answered_non_connected_thread_stays_a_block_with_the_command():
    fixture, _transport = _daemon_threads_fixture(resolved=(True, False), human_answered=True)
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == (
        "waiting", "merge-blocked-unresolved-review-threads")
    assert "comment 502 (thread PRRT_b, maintainer, answered)" in decision.detail
    assert work.RESOLVE_THREAD_COMMAND in decision.detail


def test_884_a_non_requiring_base_never_routes_answered_threads_for_resolution():
    fixture, _transport = _daemon_threads_fixture(rules=TRADECRAFT_RULES)
    assert fixture.synchronization["thread_resolution"]["required"] is False
    assert fixture.synchronization["review_threads"]["status"] == "read"
    assert work._answered_unresolved_threads(fixture) == []
    decision = work.decide(fixture, RULES)
    assert decision.stage != "review-disposition"
    assert decision.reason == "merge-blocked-unattributed"


@pytest.mark.parametrize("gate,reason,verdict", [
    (gate_check(conclusion="failure"), "latest-gate-evaluation-failed", "red"),
    (gate_check(status="in_progress", conclusion=None), "latest-gate-evaluation-pending", "absent"),
    (None, "current-head-gate-evaluation-absent", "absent"),
])
def test_884_C4_a_red_or_pending_gate_inside_blocked_is_named_as_the_gate(
        gate, reason, verdict, tmp_path, capsys):
    fixture = release_ready("blocked", checks=[] if gate is None else [gate])
    assert work.decide(fixture, RULES).reason == reason
    report = run_release(fixture, tmp_path, capsys)
    assert report["reason"] == "merge-blocked-required-gate"
    blocks = report["merge_verdict"]["blocks"]
    assert blocks[0]["kind"] == "required-gate" and blocks[0]["verdict"] == verdict
    assert all(block["kind"] != "unattributed" for block in blocks)


@pytest.mark.parametrize("word", ["unknown", "UNKNOWN", None])
def test_884_C5_an_uncomputed_verdict_waits_and_names_the_rerun(word, tmp_path, capsys):
    fixture = release_ready(word)
    assert fixture.pr["mergeable"] is True
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == ("waiting", "merge-verdict-unknown")
    assert "rerun" in decision.detail
    report = run_release(fixture, tmp_path, capsys)
    assert report["reason"] == "merge-verdict-unknown"
    assert report["merge_verdict"]["ready"] is False and "rerun" in report["detail"]
    fixture.pr["mergeable_state"] = ""
    fixture.synchronization["merge_state"] = work._merge_state_word(fixture.pr)
    assert work.decide(fixture, RULES).reason == "merge-verdict-unknown"


def test_884_C6a_a_failing_required_context_is_an_unattributed_candidate(tmp_path, capsys):
    fixture = release_ready("blocked", checks=[
        gate_check(), optional_check("lint-and-test (ubuntu-latest)")])
    fixture.synchronization = work._collect_synchronization(FakeTransport({}), fixture.pr)
    assert fixture.synchronization["thread_resolution"]["required"] is False
    decision = work.decide(fixture, RULES)
    assert decision.reason == "merge-blocked-unattributed"
    assert "lint-and-test (ubuntu-latest)" in decision.detail
    report = run_release(fixture, tmp_path, capsys)
    block = report["merge_verdict"]["blocks"][0]
    assert block["kind"] == "unattributed" and block["github_state"] == "blocked"
    assert [item["name"] for item in block["candidates"]["checks"]] == [
        "lint-and-test (ubuntu-latest)"]
    assert "threads" not in block["candidates"]


@pytest.mark.parametrize("unreadable", ["protection-403", "non-boolean"])
def test_884_C6b_an_unresolved_thread_under_an_unreadable_rule_is_unattributed(unreadable):
    fixture = release_ready("blocked")
    rules = deepcopy(TRADECRAFT_RULES)
    values = {RULES_ENDPOINT: rules, PROTECTION_ENDPOINT: NOT_PROTECTED}
    if unreadable == "protection-403":
        values[PROTECTION_ENDPOINT] = work.WorkError("GitHub GET failed (HTTP 403)")
    else:
        rules[1]["parameters"]["required_review_thread_resolution"] = "yes"
    transport = ThreadTransport(values, pages=[_thread_page([_thread("PRRT_c", 601, "maintainer")])])
    fixture.synchronization = work._collect_synchronization(transport, fixture.pr)
    assert fixture.synchronization["thread_resolution"]["required"] is None
    assert fixture.required_gate["status"] == "identified"
    decision = work.decide(fixture, RULES)
    assert decision.reason == "merge-blocked-unattributed"
    verdict = work._merge_readiness(fixture, SHA, work._release_gate_status(fixture, SHA))
    block = verdict["blocks"][0]
    assert block["kind"] == "unattributed"
    assert [item["thread_id"] for item in block["candidates"]["threads"]] == ["PRRT_c"]
    assert any("thread-resolution rule unreadable" in note for note in block["notes"])
    assert "PRRT_c" in decision.detail


def test_884_C6c_d_an_unknown_word_or_failed_thread_read_is_unattributed():
    fixture = release_ready("foo")
    assert work.decide(fixture, RULES).reason == "merge-blocked-unattributed"
    fixture = release_ready("blocked")
    transport = ThreadTransport({RULES_ENDPOINT: DAEMON_RULES, PROTECTION_ENDPOINT: NOT_PROTECTED},
                                thread_error=work.WorkError("GraphQL 502"))
    fixture.synchronization = work._collect_synchronization(transport, fixture.pr)
    assert fixture.synchronization["review_threads"]["status"] == "unavailable"
    decision = work.decide(fixture, RULES)
    assert decision.reason == "merge-blocked-unattributed"
    assert "review-thread read failed: GraphQL 502" in decision.detail


@pytest.mark.parametrize("strict", [False, None])
def test_884_C7_githubs_behind_proves_strictness_for_catch_up(strict):
    fixture = release_ready("behind")
    fixture.synchronization.update(behind=True, strict=strict)
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == ("catch-up", "strict-base-behind")


def test_884_C7_behind_against_a_current_comparison_is_unattributed_and_named():
    fixture = release_ready("behind")
    decision = work.decide(fixture, RULES)
    assert decision.reason == "merge-blocked-unattributed"
    assert "GitHub reports behind but the base comparison says the head is current" in decision.detail


def test_884_C7_a_draft_verdict_routes_ready_reviewers_in_both_reads(tmp_path, capsys):
    fixture = release_ready("draft")
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason) == ("ready-reviewers", "floor-complete-pr-draft")
    report = run_release(fixture, tmp_path, capsys)
    assert (report["stage"], report["reason"]) == ("ready-reviewers", "floor-complete-pr-draft")


def _disposition_prompt(synchronization):
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, pr=True, draft=False)
    fixture.review_comments = [
        {"id": 701, "body": "finding one", "user": {"login": REVIEWER}},
        {"id": 702, "body": "finding two", "user": {"login": REVIEWER}},
    ]
    fixture.synchronization = synchronization
    decision = work.Decision("review-disposition", True, "resume",
                             "reviewer-thread-lacks-disposition", "701,702")
    return work._stage_prompt(fixture, decision, floor_command="python fixture-check.py").decode()


def test_884_C8_a_requiring_base_composes_the_resolution_clause_with_thread_ids():
    transport = ThreadTransport({RULES_ENDPOINT: DAEMON_RULES, PROTECTION_ENDPOINT: NOT_PROTECTED},
                                pages=[_thread_page([_thread("PRRT_x", 701, "reviewer-fixture"),
                                                     _thread("PRRT_y", 702, "reviewer-fixture")])])
    prompt = _disposition_prompt(work._collect_synchronization(transport, state(pr=True).pr))
    assert work.THREAD_RESOLUTION_INSTRUCTION in prompt
    assert work.RESOLVE_THREAD_COMMAND in prompt
    assert "resolveReviewThread(input:{threadId:$id})" in prompt
    assert "701 -> PRRT_x" in prompt and "702 -> PRRT_y" in prompt
    assert "do not guess it" not in prompt


def test_884_C8_an_unknown_thread_id_gets_the_lookup_command_not_a_guess():
    transport = ThreadTransport({RULES_ENDPOINT: DAEMON_RULES, PROTECTION_ENDPOINT: NOT_PROTECTED},
                                thread_error=work.WorkError("GraphQL 502"))
    prompt = _disposition_prompt(work._collect_synchronization(transport, state(pr=True).pr))
    assert work.RESOLVE_THREAD_COMMAND in prompt
    assert "701 -> thread id unknown" in prompt and "702 -> thread id unknown" in prompt
    assert "do not guess it" in prompt
    assert "-f owner=example -f name=product -F number=7" in prompt
    assert "PRRT_" not in prompt


@pytest.mark.parametrize("shape", ["tradecraft", "rules-unavailable", "protection-403"])
def test_884_C8_no_resolution_instruction_where_rules_do_not_require_or_cannot_be_read(shape):
    values = {RULES_ENDPOINT: TRADECRAFT_RULES, PROTECTION_ENDPOINT: NOT_PROTECTED}
    if shape == "rules-unavailable":
        values[RULES_ENDPOINT] = work.WorkError("GitHub GET failed (HTTP 500)")
    if shape == "protection-403":
        values[PROTECTION_ENDPOINT] = work.WorkError("GitHub GET failed (HTTP 403)")
    facts = work._collect_synchronization(ThreadTransport(values), state(pr=True).pr)
    assert facts["thread_resolution"]["required"] is (False if shape == "tradecraft" else None)
    prompt = _disposition_prompt(facts)
    assert "resolveReviewThread" not in prompt
    assert "resolve" not in prompt.split("--- affirmed implementation brief begin ---")[0].lower()


@pytest.mark.parametrize(("shape", "required", "strict", "uncertainties"), [
    ("daemon", True, False, []),
    ("classic-required", True, False, []),
    ("tradecraft", False, True, []),
    ("rules-unavailable", None, None,
     ["ruleset strictness unavailable: GitHub GET failed (HTTP 500)"]),
    ("protection-403", None, True, []),
])
def test_884_C9_the_thread_rule_reads_without_moving_strictness(shape, required, strict, uncertainties):
    values = {f"repos/example/product/compare/{BASE_SHA}...{SHA}": {"behind_by": 1}}
    if shape == "daemon":
        values.update({RULES_ENDPOINT: DAEMON_RULES, PROTECTION_ENDPOINT: NOT_PROTECTED})
    if shape == "classic-required":
        values[PROTECTION_ENDPOINT] = {"required_status_checks": {"strict": False},
                                       "required_conversation_resolution": {"enabled": True}}
    if shape in {"tradecraft", "protection-403"}:
        values[RULES_ENDPOINT] = TRADECRAFT_RULES
        values[PROTECTION_ENDPOINT] = (NOT_PROTECTED if shape == "tradecraft"
                                       else work.WorkError("GitHub GET failed (HTTP 403)"))
    if shape == "rules-unavailable":
        values[RULES_ENDPOINT] = work.WorkError("GitHub GET failed (HTTP 500)")
    transport = ThreadTransport(values)
    facts = work._collect_synchronization(transport, state(pr=True).pr)
    assert facts["thread_resolution"]["required"] is required
    assert facts["strict"] is strict and facts["uncertainties"] == uncertainties
    assert sum(endpoint == PROTECTION_ENDPOINT for _, endpoint, _ in transport.calls) <= 1
    if required is None:
        assert facts["thread_resolution"]["uncertainties"]


def test_884_C10_the_threads_read_is_fixed_paginated_and_never_mutates():
    fixture = release_ready("blocked")
    transport = ThreadTransport(
        {RULES_ENDPOINT: DAEMON_RULES, PROTECTION_ENDPOINT: NOT_PROTECTED},
        pages=[_thread_page([_thread("PRRT_1", 801, "maintainer")], cursor="CURSOR1"),
               _thread_page([_thread("PRRT_2", 802, "maintainer")])],
    )
    fixture.synchronization = work._collect_synchronization(transport, fixture.pr)
    assert [query for query, _ in transport.thread_calls] == [work.REVIEW_THREADS_QUERY] * 2
    assert [variables["after"] for _, variables in transport.thread_calls] == [None, "CURSOR1"]
    assert [item["thread_id"] for item in fixture.synchronization["review_threads"]["threads"]] == [
        "PRRT_1", "PRRT_2"]
    assert all(method == "GET" for method, _, _ in transport.calls)
    assert work.decide(fixture, RULES).reason == "merge-blocked-unresolved-review-threads"
    clean = release_ready("clean")
    quiet = ThreadTransport({RULES_ENDPOINT: TRADECRAFT_RULES, PROTECTION_ENDPOINT: NOT_PROTECTED})
    work._collect_synchronization(quiet, clean.pr)
    assert quiet.thread_calls == []


def test_884_C10_the_rest_transport_refuses_any_other_thread_query(monkeypatch):
    monkeypatch.setattr(work, "_run_probe", lambda *_a, **_k: pytest.fail("ran a refused query"))
    variables = {"owner": "example", "name": "product", "number": 7, "after": None}
    with pytest.raises(work.WorkError, match="only the fixed review-thread query"):
        work.GitHubREST().review_threads(
            "mutation{resolveReviewThread(input:{threadId:\"x\"}){thread{id}}}", variables)
    with pytest.raises(work.WorkError, match="only the fixed review-thread query"):
        work.GitHubREST().review_threads(work.REVIEW_THREADS_QUERY, {**variables, "extra": 1})


def test_884_C13_stage_safety_names_the_new_mechanisms():
    assert ("0.198.0", "merge-verdict readiness") in work.STAGE_SAFETY["release-report"]
    # The running entrance composes the resolution clause, so a resumed builder needs nothing
    # from its source bundle's version and review-disposition carries no 0.198.0 entry.
    assert all(minimum != "0.198.0" for minimum, _ in work.STAGE_SAFETY["review-disposition"])


def test_884_review_disposition_resumes_a_source_bundle_from_0_197_0():
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, pr=True, draft=False)
    decision = work.Decision("review-disposition", True, "resume",
                             "reviewer-thread-lacks-disposition")
    source = work.ResumeSource(completed="2026-10-20T18:00:00Z", path="bundle/result.md",
                               request={"producer_version": "0.197.0"}, run={}, session="builder")
    assert work._version_refusal(fixture, decision, source) is None
    older = work.ResumeSource(completed="2026-10-20T18:00:00Z", path="bundle/result.md",
                              request={"producer_version": "0.153.0"}, run={}, session="builder")
    refused = work._version_refusal(fixture, decision, older)
    assert refused is not None and refused.reason == "unsafe-source-version-for-review-disposition"


def test_938_a_cloud_review_disposition_returns_its_replies_and_a_local_one_is_unchanged():
    transport = ThreadTransport({RULES_ENDPOINT: DAEMON_RULES, PROTECTION_ENDPOINT: NOT_PROTECTED},
                                pages=[_thread_page([_thread("PRRT_x", 701, "reviewer-fixture"),
                                                     _thread("PRRT_y", 702, "reviewer-fixture")])])
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, pr=True, draft=False)
    fixture.review_comments = [
        {"id": 701, "body": "finding one", "user": {"login": REVIEWER}},
        {"id": 702, "body": "finding two", "user": {"login": REVIEWER}},
    ]
    fixture.synchronization = work._collect_synchronization(transport, state(pr=True).pr)
    decision = work.Decision("review-disposition", True, "resume",
                             "reviewer-thread-lacks-disposition", "701,702")
    local = work._stage_prompt(fixture, decision, floor_command="python fixture-check.py").decode()
    cloud = work._stage_prompt(fixture, decision, floor_command="python fixture-check.py", cloud=True).decode()
    assert local == _disposition_prompt(fixture.synchronization)  # the local prompt carries no cloud clause
    assert work.CLOUD_REPLY_INSTRUCTION in cloud and "post nothing on the pull request" in cloud
    for posting in (work.THREAD_RESOLUTION_INSTRUCTION, work.RESOLVE_THREAD_COMMAND,
                    "after posting each inline disposition reply", "resolveReviewThread"):
        assert posting not in cloud
    # Only the reply clause and the route's GitHub write allowance differ; every other
    # byte of the task is the local one.
    import github_allowance
    local_allowance = github_allowance.sentence(work._stage_allowance(fixture, "review-disposition", None))
    assert github_allowance.cloud_sentence("review-disposition") in cloud and local_allowance in local
    assert cloud.replace(work.CLOUD_REPLY_INSTRUCTION, work._thread_resolution_clause(fixture)).replace(
        github_allowance.cloud_sentence("review-disposition"), local_allowance) == local


def _cloud_disposition(tmp_path, monkeypatch, replies):
    fixture = state(
        MECHANICAL, FLOOR,
        f"<!-- tradecraft:no-use:v1 head={SHA} -->\nUse: not required - mechanical.",
        pr=True, draft=False, reviewer_ran=True,
    )
    fixture.review_comments = [
        {"id": 41, "body": "finding", "commit_id": SHA, "user": {"login": REVIEWER, "type": "Bot"}},
        {"id": 43, "body": "another", "commit_id": SHA, "user": {"login": REVIEWER, "type": "Bot"}},
    ]
    store = tmp_path / "dispatches"
    block = ("" if replies is None else
             f"```{work.CLOUD_REPLIES_FENCE}\n" + json.dumps({"schema_version": 1, "replies": replies}) + "\n```\n")
    dispatch_bundle(store, stage="review-disposition", completed_at="2026-09-20T10:00:00+00:00",
                    returned="Report.\n\n" + block)
    request_path = store / "review-disposition" / "result.md.request.json"
    request = json.loads(request_path.read_text(encoding="utf-8"))
    request_path.write_text(json.dumps({**request, "route": "cloud"}), encoding="utf-8")
    matching = work._matching_bundles
    monkeypatch.setattr(work, "_matching_bundles", lambda work_value, stages, root, **kw: (
        matching(work_value, stages, store, **kw) if set(stages) == {"review-disposition"}
        else matching(work_value, stages, root, **kw)))
    return fixture, request_path, request


def _holder_post(fixture, **fields):
    fixture.review_comments.append({"created_at": "2026-09-20T11:00:00Z", "user": {"login": PRODUCER}, **fields})


def test_938_the_holder_posts_each_returned_cloud_reply(tmp_path, monkeypatch):
    replies = [{"target": {"thread": 41}, "body": "fixed - one"},
               {"target": {"thread": 43}, "body": "declined - two"}]
    fixture, request_path, request = _cloud_disposition(tmp_path, monkeypatch, replies)
    decision = work.decide(fixture, RULES)
    assert (decision.stage, decision.reason, decision.dispatch) == (
        "cloud-replies", "cloud-review-disposition-replies-unposted", False)
    assert "holder posts its replies" in decision.detail and "thread 41, thread 43" in decision.detail
    # A holder reading on the work's issue is no reply.
    fixture.issue_comments.append({"id": 90, "body": "reading", "created_at": "2026-09-20T11:00:00Z",
                                   "user": {"login": PRODUCER}})
    assert work.decide(fixture, RULES).stage == "cloud-replies"
    # One reply posted out of two leaves the step named for the other.
    _holder_post(fixture, id=42, in_reply_to_id=41, body="fixed - one")
    decision = work.decide(fixture, RULES)
    assert decision.stage == "cloud-replies" and "Not yet posted: thread 43." in decision.detail
    # Both posted: the step clears.
    _holder_post(fixture, id=44, in_reply_to_id=43, body="declined - two")
    assert work.decide(fixture, RULES).stage != "cloud-replies"
    # A local review-disposition's replies are its builder's: no holder step.
    request_path.write_text(json.dumps(request), encoding="utf-8")
    fixture.review_comments = fixture.review_comments[:2]
    assert work.decide(fixture, RULES).stage == "review-disposition"


def test_938_an_empty_reply_block_names_no_holder_step(tmp_path, monkeypatch):
    fixture, _path, _request = _cloud_disposition(tmp_path, monkeypatch, [])
    # The resolve-only case: both threads answered, nothing returned, the thread check governs.
    _holder_post(fixture, id=42, in_reply_to_id=41, body="fixed", created_at="2026-09-20T09:00:00Z")
    _holder_post(fixture, id=44, in_reply_to_id=43, body="fixed", created_at="2026-09-20T09:00:00Z")
    assert work.decide(fixture, RULES).stage != "cloud-replies"
    fixture.review_comments = fixture.review_comments[:2]
    decision = work.decide(fixture, RULES)
    assert decision.stage == "review-disposition" and decision.detail.startswith("41,43; Before this turn")


@pytest.mark.parametrize("replies", [None, [{"target": {"thread": "41"}, "body": "fixed"}]])
def test_938_a_missing_or_malformed_reply_block_names_the_step_with_its_fault(tmp_path, monkeypatch, replies):
    fixture, _path, _request = _cloud_disposition(tmp_path, monkeypatch, replies)
    decision = work.decide(fixture, RULES)
    assert decision.stage == "cloud-replies" and "can't be read" in decision.detail


def _keep_warm_floor_launch(tmp_path, monkeypatch, plant, *, raise_launch=False):
    home = tmp_path / "home"
    (home / ".tradecraft").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    root = repository(tmp_path, "implementation")
    fixture = state(AFFIRMED)
    fixture.record_root = tmp_path / "dispatches"
    dispatch_bundle(fixture.record_root, stage="build", session=SESSION)
    waiting = home / ".tradecraft" / "keep-warm" / "5f0c2c1e-8a3b-4d6e-9f10-2b3c4d5e6f70"
    if plant:
        waiting.mkdir(parents=True)
        (waiting / "spec.json").write_text(json.dumps(
            {"work": f"{fixture.repo}#{fixture.issue_number}", "group": "build", "generation": "g"}))
    monkeypatch.setattr(work, "_dispatch_root", lambda *_a, **_k: (root, None, False))
    monkeypatch.setattr(work, "_runtime_argument", lambda vendor, explicit=None: [f"--{vendor}", "fixture"])
    launches, started = [], []

    def capture(command, *args, **kwargs):
        if len(command) > 1 and Path(command[1]).name == "dispatch_implementer.py":
            launches.append((command, (waiting / "spec.json").exists()))
            if raise_launch:
                raise subprocess.TimeoutExpired(command, 1)
            return subprocess.CompletedProcess(command, 0)
        return subprocess.CompletedProcess(command, 0, b"", b"")
    monkeypatch.setattr(work, "_recipient_run", capture)
    monkeypatch.setattr(work.keep_warm, "start_pending", lambda token, *a, **k: started.append(token))
    monkeypatch.setattr(work.keep_warm, "discard_pending", lambda token: started.append("discard:" + token))
    if raise_launch:
        with pytest.raises(work.WorkError):
            work.execute_stage(fixture, work.Decision("floor", True, "resume", "fixture"), root, None,
                               "holder", floor_command="python fixture-check.py")
        return launches, started
    assert work.execute_stage(fixture, work.Decision("floor", True, "resume", "fixture"), root, None,
                              "holder", floor_command="python fixture-check.py") == 0
    return launches, started


def test_983_a_stage_called_while_kept_warm_launches_as_without(tmp_path, monkeypatch):
    """AC16: the stage call touches no keep-warm file; the launch stops it just before its process starts."""
    with_state, started = _keep_warm_floor_launch(tmp_path / "with", monkeypatch, True)
    without, _ = _keep_warm_floor_launch(tmp_path / "without", monkeypatch, False)
    (command, spec_present), = with_state
    assert spec_present
    assert command[command.index("--keep-warm-starter") + 1] == "entrance"
    assert started == [command[command.index("--keep-warm-token") + 1]]
    flags = [[value for value in launch[0] if value.startswith("--")] for launch in (with_state[0], without[0])]
    assert flags[0] == flags[1]


def test_983_release_drops_the_changes_waiting_sessions(tmp_path, monkeypatch):
    """AC11: a released change's sleeping keep-warm runners end at their next step."""
    home = tmp_path / "home"
    (home / ".tradecraft").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    holder = tmp_path / "holder"
    holder.mkdir()
    work.registry_path().write_text(json.dumps({"schema_version": 1, "worktrees": [
        {"repository": "example/product", "issue": 12, "root": str(holder), "active": True}]}))
    waiting = {}
    for name, value in (("ours", "example/product#12"), ("other", "example/product#13")):
        waiting[name] = home / ".tradecraft" / "keep-warm" / name
        waiting[name].mkdir(parents=True)
        (waiting[name] / "spec.json").write_text(json.dumps({"work": value, "group": "build"}))
    work.release_registration("example/product", 12, holder, None)
    assert not (waiting["ours"] / "spec.json").exists()
    assert (waiting["other"] / "spec.json").exists()


@pytest.mark.parametrize("texts", [(AFFIRMED,), (AFFIRMED, ARTIFACT)])
def test_983_ac17_a_recorded_keep_warm_fault_changes_no_decision(tmp_path, monkeypatch, texts):
    """AC6 and AC17: the entrance's decision JSON is the same with keep-warm state and a fault row as without."""
    home = tmp_path / "home"
    (home / ".tradecraft").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)

    def reported():
        fixture = state(*texts)
        fixture.record_root = tmp_path / "dispatches"
        dispatch_bundle(fixture.record_root, stage="build", session=SESSION)
        return json.dumps(work._reported_decision(fixture, work.decide(fixture, RULES)).as_dict(),
                          sort_keys=True), fixture
    without, fixture = reported()
    work.keep_warm.fault(f"{fixture.repo}#{fixture.issue_number}", "spawn", "forced keep-warm fault")
    waiting = home / ".tradecraft" / "keep-warm" / "5f0c2c1e-8a3b-4d6e-9f10-2b3c4d5e6f70"
    waiting.mkdir(parents=True)
    (waiting / "spec.json").write_text(json.dumps(
        {"work": f"{fixture.repo}#{fixture.issue_number}", "group": "build", "generation": "g"}))
    assert work.keep_warm.record_path(fixture.repo, fixture.issue_number).read_text().count('"fault"') == 1
    assert reported()[0] == without


def test_983_a_launch_that_raises_discards_its_pending_keep_warm(tmp_path, monkeypatch):
    """A launch the entrance could not see finish starts no keep-warm runner, and its pending start is cleared."""
    launches, started = _keep_warm_floor_launch(tmp_path, monkeypatch, False, raise_launch=True)
    (command, _present), = launches
    assert started == ["discard:" + command[command.index("--keep-warm-token") + 1]]



def test_1011_a_builders_ready_reviewers_writes_only_to_its_own_change(capsys):
    config = work.WorkConfig(connected_reviewers=frozenset({REVIEWER}),
                             marker_producers=frozenset({PRODUCER}), reviewer_label="reviewers")
    fixture = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE, pr=True, config=config)
    fixture.pr["node_id"] = "PR_fixture"
    work.validate_marker_claims(fixture)
    transport = ReadyTransport()
    token = work._BUILDER.set({"role": "builder", "dispatch_id": "a" * 32, "identity": "declared"})
    try:
        assert work._execute_ready_reviewers(transport, fixture, RULES, None, None) == 0
    finally:
        work._BUILDER.reset(token)
    capsys.readouterr()
    # Both writes happen, each bound to its exact target: the labels of the own pull request, and its node.
    (_label, label_target, _labels), (_ready, query, variables) = sorted(transport.operations, key=lambda o: o[0])
    assert (_label, _ready) == ("label", "ready")
    assert label_target == f"repos/{fixture.repo}/issues/{fixture.pr['number']}/labels"
    assert "markPullRequestReadyForReview" in query and list(variables.values()) == ["PR_fixture"]


class RecordingProofTransport:
    """GitHub as a builder's whole proof stage meets it: every write is recorded."""

    def __init__(self, fixture):
        self.fixture, self.writes, self.comments = fixture, [], []

    def get(self, endpoint, *, paginate=False):
        if endpoint == "user":
            return {"login": PRODUCER}
        if endpoint == f"repos/{self.fixture.repo}/pulls/{self.fixture.pr['number']}":
            return self.fixture.pr
        if "/actions/runs/" in endpoint:
            return {"id": 81, "status": "queued", "conclusion": None}
        if "/comments" in endpoint:
            return list(self.comments)
        return FakeTransport({}).get(endpoint, paginate=paginate)

    def post(self, endpoint, payload):
        self.writes.append(("POST", endpoint))
        comment = {"id": 92, "html_url": "fixture", "body": payload.get("body"), "user": {"login": PRODUCER},
                   "created_at": "2026-09-23T13:00:00Z"}
        if endpoint.endswith("/comments"):
            self.comments.append(comment)
        return comment

    def patch(self, endpoint, payload):
        self.writes.append(("PATCH", endpoint))
        return {"id": 92, "html_url": "fixture", "body": payload.get("body"), "user": {"login": PRODUCER}}


def _builder_proof(tmp_path, monkeypatch):
    """The whole proof stage of a change whose current-head gate run failed, so its rerun is owed."""
    root = policy_repository(tmp_path)
    fixture = state(AFFIRMED, FLOOR, pr=True, paths=["README.md"],
                    config=work.WorkConfig(marker_producers=frozenset({PRODUCER})))
    fixture.issue_comments[0].update({"id": 41, "html_url": "https://github.example/issues/12#issuecomment-41",
                                      "created_at": "2026-09-23T12:00:00Z"})
    fixture.record_root = tmp_path / "dispatches"
    fixture.checks = [gate_check(workflow_id=71, conclusion="failure")]
    work.validate_marker_claims(fixture)
    monkeypatch.setattr(work, "read_state", lambda *_args, **_kwargs: fixture)
    monkeypatch.setattr(work, "prepare_use_evidence", lambda *_args: None)
    transport = RecordingProofTransport(fixture)

    def run():
        return work._execute_proof(transport, fixture, root, RULES, root / ".github" / "change-proof.json",
                                   None, None)
    return root, fixture, transport, run


def test_1011_a_builders_whole_proof_stage_writes_only_to_its_own_change(tmp_path, monkeypatch, capsys):
    root, fixture, transport, run = _builder_proof(tmp_path, monkeypatch)
    token = work._BUILDER.set({"role": "builder", "dispatch_id": "a" * 32, "identity": "declared"})
    try:
        run()
    finally:
        work._BUILDER.reset(token)
    capsys.readouterr()
    own = f"repos/{fixture.repo}/"
    comments = {f"{own}issues/{fixture.pr['number']}/comments", f"{own}issues/comments/92"}
    reruns = [endpoint for _method, endpoint in transport.writes if endpoint.endswith("/rerun")]
    assert reruns, transport.writes  # The gate rerun is reached, not only the comment.
    assert any(endpoint in comments for _method, endpoint in transport.writes)
    for _method, endpoint in transport.writes:
        assert endpoint in comments or endpoint in reruns, endpoint
    # The run it reruns is a run of the own pull request's current head.
    run_ids = {check["details_url"].rsplit("/runs/", 1)[1].split("/")[0] for check in fixture.checks}
    assert all(endpoint == f"{own}actions/runs/{run_id}/rerun" for endpoint in reruns for run_id in run_ids)
    assert all(check["workflow_run"]["head_sha"] == fixture.pr["head"]["sha"] for check in fixture.checks)


def test_1011_a_builders_proof_and_ready_reviewers_leave_its_launch_comparison_clean(tmp_path, monkeypatch, capsys):
    from comparison_window import comparison_window
    root, fixture, transport, run = _builder_proof(tmp_path, monkeypatch)
    implementation = tmp_path / "implementation"
    implementation.mkdir()
    with comparison_window(root=implementation, tmp_path=tmp_path, checkouts=[root]) as window:
        run()
    capsys.readouterr()
    assert any(item["item"].startswith("checkout:") for item in window["plan"])
    assert window["unchanged"]["findings"] == [], window["unchanged"]["findings"]

    config = work.WorkConfig(connected_reviewers=frozenset({REVIEWER}),
                             marker_producers=frozenset({PRODUCER}), reviewer_label="reviewers")
    ready = state(AFFIRMED, ARTIFACT, WOULD, HOLDER, FLOOR, USE, pr=True, config=config)
    ready.pr["node_id"] = "PR_fixture"
    work.validate_marker_claims(ready)
    ready_transport = ReadyTransport()
    with comparison_window(root=implementation, tmp_path=tmp_path, checkouts=[root]) as window:
        assert work._execute_ready_reviewers(ready_transport, ready, RULES, None, None) == 0
    capsys.readouterr()
    assert [operation[0] for operation in ready_transport.operations] == ["label", "ready"]
    assert window["unchanged"]["findings"] == [], window["unchanged"]["findings"]
