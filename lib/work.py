#!/usr/bin/env python3
"""Read GitHub work state and dispatch exactly one stage."""
from __future__ import annotations

import argparse
import base64
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
import fnmatch
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shlex
import subprocess
import sys
import tempfile
import time
from typing import Callable
import urllib.parse
import uuid

import brief as brief_rows
import builder_wait
import check_in
import codex_log
from brief import LANES, review_lane
from source_claims import (
    attribute_error,
    DISPOSITIONS,
    MARKER,
    ATTRIBUTE,
    SETTLEMENT_ROUTES,
    TRAVELS_WITH,
    POSITIVE_INTEGER,
    Marker,
    SourceClassification,
    _mask_markdown_quotations,
    _first_content_span,
    _first_content_line,
    _block_quoted_line,
    _marker_from_match,
    _classify_sources,
    markers,
    _strip_opening_word_formatting,
    _strip_balanced_markdown_wrapper,
    _disposition,
)
import cold_draft
import cold_reader
from connected_review import is_review_job
import dispatch_record as records
import cap_declaration
from dispatch_lifecycle import NOT_COMPLETED, NOT_LAUNCHED, NOT_RECORDED
import artifact_tree
import github_allowance
import handoff
import readiness
import reader_list
import launch_bound
import launch_tree
import lease
import run_lifecycle as lifecycle
import work_recovery
import cloud_build
import detached
import dispatch_implementer
import dispatch_seat
import launch_settings as setting_resolution
from launch_settings import LaunchSettings
import proof as proof_document
import ci_floor
import recipient_tree
import review_findings
import vendor_cli
import use_history
import version_policy
import raw_output
import route_report
import reviewers_read
import build_reach
import change_cost
import holder_transcript
import keep_warm
import preflight
from winio import utf8_stdio
import seat_process
from seat_process import run_inherited_process, run_read


def _run_probe(command, **kwargs):
    """Contain every read the entrance makes, the decide's included, as the recipient's processes are.

    Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    """
    return run_read(command, input=kwargs.get("input") or b"",
                    cwd=kwargs.get("cwd", Path.cwd()), timeout=kwargs["timeout"],
                    env=kwargs.get("env"), cleanup_deadline=lifecycle.cleanup_deadline(),
                    writes=kwargs.get("writes", False))

COMMANDS = (
    "artifact", "cold-seat", "build", "floor", "use",
    "review-disposition", "proof", "ready-reviewers", "release-report", "catch-up", "cold-reader",
    "acceptance-criterion", "handoff", "send-back",
)
# A stage whose sentence `allowance` prints though the entrance launches no such stage: the holder
# writes a stretch builder's dispatch, and the sentence it carries must be the launch's own.
ALLOWANCE_ONLY_STAGES = ("stretch",)
# `wait` reads a launched builder's records and writes nothing, `check-in` reads how it is doing and `lease`
# renews, holds or ends its lease: none is a stage, so the holder-quiet reading never counts them as the holder
# acting on the change, and none is refused while the builder runs. Design: lib/DESIGN.md#the-builder-route
DIRECT_COMMANDS = ("release", "adopt", "run", "tree", "allowance", "wait", "check-in", "lease")
CLI_COMMANDS = DIRECT_COMMANDS
USE_HOLDER_DETAIL = (
    "Charter and time-box the experience session under its procedure; "
    "build and inspect the consumer tree as the isolation reference prescribes; dispatch the "
    "consumer through lib/dispatch_seat.py with the capability the job requires; write the "
    "session note and post the current-head use marker."
)
MECHANICAL_USE_REASON = (
    "the owner-affirmed mechanical lane exempts use even when changed paths match the "
    "schema-version-1 use policy"
)
PATH_NO_USE_REASON = (
    "no changed path matches an include without also matching an exclude in the "
    "schema-version-1 use policy"
)
BRIEF_GUIDANCE = (
    "Design the implementation brief with the owner in turns per "
    "<plugin-root>/skills/engagement/references/design-sitting.md, one decision per "
    "turn, starting from the problem's cause where the work is a problem rather "
    "than a want. Bring the whole item only when "
    "the next turn would add execution detail, in "
    "<plugin-root>/skills/engagement/references/the-brief.md's form: Shape, Readers, "
    "a decision block, Not this, and exactly one lawful Review risk / Review lane pair. "
    "Before putting the item, run python <plugin-root>/lib/brief.py --check FILE. The "
    "command checks presence only; the reference's content pass still runs."
)
MIGRATION_NOTICE = (
    "implementation registration migrated; recorded-holder check was not "
    "enforced on this run"
)
BRANCH_PLACEHOLDER = "__TRADECRAFT_IMPLEMENTATION_BRANCH__"
CLOSING_REFERENCE = re.compile(
    r"(?im)^\s*(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?)\s+#([1-9][0-9]*)\s*$"
)
ISSUE_URL = re.compile(
    r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/([1-9][0-9]*)",
    re.I,
)
REPOSITORY_NAME = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\Z")
GITHUB_LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\[bot\])?\Z")
SESSION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f-]{27,}\Z", re.I)


def _session_shaped(session: object, request: object = None, *, vendor: object = None) -> bool:
    """A resumable session id: a UUID, or a Claude cloud session's id from a cloud source.

    A cloud id is accepted from a bundle the cloud route recorded, or from a Claude
    builder-session marker, and its resume always continues that cloud session.
    Design: lib/DESIGN.md#the-cloud-route
    """
    if not isinstance(session, str):
        return False
    if SESSION_ID.fullmatch(session):
        return True
    if isinstance(request, dict):
        cloud = request.get("route") == "cloud"
    else:
        cloud = vendor == "claude"
    return cloud and cloud_build.CLOUD_SESSION.fullmatch(session) is not None


WORK_EVIDENCE_MARKERS = frozenset({
    "affirmed-brief", "artifact", "cold-verdict", "holder-reading", "floor", "use",
    "connected-reviewer", "panel-stage", "product-incident", "implementing-pr",
    "builder-session", "model-override", "proof", "reach-reading", "launch-account", "route",
    "readiness", "send-back",
})
RED_CONCLUSIONS = {
    "action_required", "cancelled", "failure", "stale", "startup_failure", "timed_out",
}
PENDING_CHECK_STATUSES = {"queued", "in_progress", "pending", "requested", "waiting"}
REVIEW_NOTICE_PATTERNS = (
    ("Review limit reached", re.compile(r"^\s*review limit reached\b", re.I | re.M)),
    ("rate limited", re.compile(r"^\s*(?:review(?:er)?\s+)?rate limited\b", re.I | re.M)),
    ("review limited", re.compile(
        r"^\s*(?:the\s+)?review (?:was |is )?limited\b|^\s*limited review\b",
        re.I | re.M,
    )),
    ("review skipped", re.compile(
        r"^\s*(?:the\s+)?review (?:was |is )?skipped\b|^\s*skipped review\b",
        re.I | re.M,
    )),
    ("Ask your admin to upgrade for code reviews", re.compile(
        r"^\s*ask your admin to upgrade for code reviews\b", re.I | re.M,
    )),
    ("Running", re.compile(
        r"^\|(?:[^|\n]*\|)*\s*running\s*\|(?:[^|\n]*\|)*\s*$", re.I | re.M,
    )),
)
HEAD_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z", re.I)
ACTIONS_REVIEWER = "github-actions[bot]"
CONNECTED_REVIEW_PATH = "/".join((".github", "workflows", "connected-review.yml"))
CONNECTED_REVIEW_RUN = re.compile(r"<!-- connected-review-attempt:([1-9][0-9]*) -->")
COMPLETED_REVIEWS = frozenset({"COMMENTED", "APPROVED", "CHANGES_REQUESTED"})
NEW_MECHANISM_VERSION = "0.152.0"
PROOF_MECHANISM_VERSION = "0.153.0"
TRUTHFUL_ENTRANCE_VERSION = "0.154.0"
VENDOR_IMPLEMENTER_VERSION = "0.159.0"
REGISTERED_ROOT_VERSION = "0.149.0"
COLD_READER_VERSION = "0.206.0"
DEFAULT_STAGE_TIMEOUT_SECONDS = lifecycle.DEFAULT_STAGE_TIMEOUT_SECONDS
DEFAULT_BUILD_TIMEOUT_SECONDS = lifecycle.DEFAULT_BUILD_TIMEOUT_SECONDS
TOTAL_BUILD_BUDGET_SECONDS = lifecycle.TOTAL_BUILD_BUDGET_SECONDS
STAGE_SAFETY = {
    "artifact": (
        (NEW_MECHANISM_VERSION, "bounded prompt and explicit run"),
        (TRUTHFUL_ENTRANCE_VERSION, "explicit launch settings and runtime executable"),
    ),
    "cold-seat": (
        (NEW_MECHANISM_VERSION, "neutral cold root and explicit run"),
        (TRUTHFUL_ENTRANCE_VERSION, "explicit launch settings and runtime executables"),
    ),
    "build": (
        (NEW_MECHANISM_VERSION, "bounded prompt, branch publication and explicit run"),
        (TRUTHFUL_ENTRANCE_VERSION, "explicit launch settings and runtime executable"),
    ),
    "floor": (
        (REGISTERED_ROOT_VERSION, "registered implementation root"),
        (NEW_MECHANISM_VERSION, "bounded prompt and explicit run"),
        (TRUTHFUL_ENTRANCE_VERSION, "explicit launch settings and runtime executable"),
    ),
    "use": (
        (NEW_MECHANISM_VERSION, "validated consumer tree and explicit run"),
        (TRUTHFUL_ENTRANCE_VERSION,
         "landed consumer-tree use and explicit launch settings and runtime executables"),
    ),
    "review-disposition": (
        (REGISTERED_ROOT_VERSION, "registered implementation root"),
        (NEW_MECHANISM_VERSION, "bounded prompt and explicit run"),
        (TRUTHFUL_ENTRANCE_VERSION, "explicit launch settings and runtime executable"),
    ),
    "proof": ((PROOF_MECHANISM_VERSION, "composed proof publication"),),
    "ready-reviewers": ((PROOF_MECHANISM_VERSION, "configured reviewer readiness"),),
    "release-report": (
        (NEW_MECHANISM_VERSION, "holder-owned release report"),
        ("0.198.0", "merge-verdict readiness"),
    ),
    "catch-up": (("0.173.0", "holder-owned checked catch-up"),),
    "cold-reader": ((COLD_READER_VERSION, "isolated cold reading of the change"),),
    "acceptance-criterion": (("0.218.0", "a criterion reader composed from the settled artifact"),),
    "handoff": (("0.219.0", "a composed handoff to a detached or hand-started builder"),),
    "send-back": (("0.219.0", "one send-back to the builder that reported ready"),),
}
MARKER_CONTRACTS: dict[str, dict[str, object]] = {
    "affirmed-brief": {"required": set(), "optional": set(),
                       "surfaces": {"issue-comment"}},
    "artifact": {"required": {"status"}, "optional": {"route", "draft_comment", "draft_sha256", "author", "vendor"},
                 "surfaces": {"issue-comment"}},
    "cold-verdict": {"required": {"verdict", "staffing_status"},
                     "optional": {"same_vendor_reason"},
                     "surfaces": {"issue-comment"}},
    "holder-reading": {"required": {"result"}, "optional": set(),
                       "surfaces": {"issue-comment"}},
    "reach-reading": {"required": {"head"}, "optional": set(),
                      "surfaces": {"issue-comment"}},
    "launch-account": {"required": {"dispatch"}, "optional": set(),
                       "surfaces": {"issue-comment"}},
    "builder-session": {"required": {"session"}, "optional": {"vendor"},
                        "surfaces": {"issue-comment"}},
    "floor": {"required": {"head", "status"}, "optional": set(),
              "surfaces": {"issue-comment", "pull-request-comment"}},
    "use": {"required": {"head", "status", "changed", "staffing_status"},
            "optional": {"same_vendor_reason"},
            "surfaces": {"issue-comment", "pull-request-comment"}},
    "no-use": {"required": {"head"}, "optional": set(),
               "surfaces": {"issue-comment", "pull-request-comment"}},
    "cold-reading": {"required": {"head", "status", "staffing_status"},
                     "optional": {"same_vendor_reason"},
                     "surfaces": {"issue-comment", "pull-request-comment"}},
    "proof": {"required": {"head"}, "optional": set(),
              "surfaces": {"pull-request-comment"}},
    "connected-reviewer": {"required": {"name", "status"}, "optional": set(),
                           "surfaces": {"review-comment", "pull-request-comment"}},
    "panel-stage": {"required": {"stage", "status"}, "optional": set(),
                    "surfaces": {"issue-comment"}},
    "product-incident": {"required": {"repo", "issue"}, "optional": set(),
                         "surfaces": {"issue", "issue-comment"}},
    "implementing-pr": {"required": {"number"}, "optional": set(),
                        "surfaces": {"issue-comment"}},
    "readiness": {"required": {"head", "status", "dispatch"}, "optional": set(),
                  "surfaces": {"issue-comment"}},
    "send-back": {"required": {"dispatch"}, "optional": set(),
                  "surfaces": {"issue-comment"}},
    "model-override": {
        "required": set(),
        "optional": {
            "artifact_author", "implementer", "ordinary_seat", "cold_seat", "terminal_seat",
            "use_consumer", "cold_reader",
        },
        "surfaces": {"issue-comment"},
    },
    "route": {"required": {"route"}, "optional": set(), "surfaces": {"issue", "issue-comment"}},
}
ROUTES = frozenset({"relay", "builder"})
MODEL_OVERRIDE_ROLES = {
    "artifact_author": "artifact_author",
    "implementer": "implementer",
    "ordinary-seat": "ordinary_seat",
    "cold-seat": "cold_seat",
    "terminal-seat": "terminal_seat",
    "use-consumer": "use_consumer",
    "cold-reader": "cold_reader",
}
RESUME_SOURCE_STAGES = {
    "artifact": frozenset({"artifact"}),
    "build": frozenset({"build", "floor", "review-disposition"}),
    "floor": frozenset({"build", "floor", "review-disposition"}),
    "review-disposition": frozenset({"build", "floor", "review-disposition"}),
}
SUCCESSFUL_BUNDLE_OUTCOMES = frozenset({"success", "success_uncontinuable"})
# A turn refused because work outlived its return is never success, but it
# stays its own session's resume source (#887).
RESUMABLE_BUNDLE_OUTCOMES = SUCCESSFUL_BUNDLE_OUTCOMES | {
    "completed_no_output", "invalid_artifact_return", "work_outlived_return",
}
# Outcomes whose turn returned text the launcher retains as its source output.
RETURNED_BUNDLE_OUTCOMES = SUCCESSFUL_BUNDLE_OUTCOMES | {"invalid_artifact_return"}
WORKFLOW_RUN_FILES_QUERY = """query($ids:[ID!]!){
  nodes(ids:$ids){
    ... on CheckSuite {
      id
      workflowRun {
        databaseId
        workflow { databaseId }
        file { path repositoryName }
      }
    }
  }
}"""
REVIEW_THREADS_QUERY = """query($owner:String!,$name:String!,$number:Int!,$after:String){
  repository(owner:$owner,name:$name){
    pullRequest(number:$number){
      reviewThreads(first:100,after:$after){
        pageInfo { hasNextPage endCursor }
        nodes {
          id
          isResolved
          isOutdated
          comments(first:1){ nodes { databaseId author { login } } }
        }
      }
    }
  }
}"""
CLOSING_PULL_REQUESTS_QUERY = """query($owner:String!,$name:String!,$number:Int!,$after:String){
  repository(owner:$owner,name:$name){
    issue(number:$number){
      closedByPullRequestsReferences(first:100,includeClosedPrs:true,after:$after){
        pageInfo { hasNextPage endCursor }
        nodes { number repository { nameWithOwner } }
      }
    }
  }
}"""
RESOLVE_THREAD_COMMAND = (
    "gh api graphql -f query='mutation($id:ID!){resolveReviewThread(input:{threadId:$id})"
    "{thread{isResolved}}}' -f id=THREAD_ID"
)
THREAD_RESOLUTION_INSTRUCTION = (
    " The base branch's rules require review threads to be resolved before GitHub will merge. "
    "In this same turn, after posting each inline disposition reply, whatever its disposition, "
    "resolve that reply's thread with exactly this command, putting the thread id in place of "
    "THREAD_ID:\n" + RESOLVE_THREAD_COMMAND + "\n"
    "Resolve no thread you did not answer in this turn, except a thread listed below as already "
    "answered; a body finding has no thread."
)
# A cloud run's own GitHub posts may be refused by its safety screen, so the holder posts what it
# returns. Design: lib/DESIGN.md#the-cloud-route
CLOUD_REPLIES_FENCE = "tradecraft-cloud-replies"
CLOUD_REPLY_INSTRUCTION = (
    " This run is a cloud session: post nothing on the pull request and resolve no thread; the holder "
    "posts your replies exactly as you return them and resolves each thread it answers. End your report "
    "with every reply, in one fenced block whose info string is `" + CLOUD_REPLIES_FENCE + "`, holding one "
    "JSON object: {\"schema_version\": 1, \"replies\": [...]}. Each reply is {\"target\": T, \"body\": B}. "
    "T is {\"thread\": ROOT_COMMENT_ID} for an inline thread, the id of the thread's root comment, or "
    "{\"conversation\": true} for a body finding or an unidentified review. B is the reply's whole exact "
    "text, opening with its bare disposition word, with any finding identity and source link the contract "
    "requires, and with the connected-reviewer completion marker on that reviewer's final reply."
)
# GitHub's mergeable_state words it will merge on; `unstable` means only non-required checks fail.
MERGEABLE_STATES = frozenset({"clean", "has_hooks", "unstable"})
NON_FAILING_CONCLUSIONS = frozenset({"success", "neutral", "skipped"})


class WorkError(RuntimeError):
    """The entrance cannot preserve its read-only, single-stage contract."""


class _LaunchRootError(WorkError):
    """Read-only planning could not prove the registered root's shape."""


@dataclass(frozen=True)
class WorkConfig:
    product_repositories: frozenset[str] = frozenset()
    connected_reviewers: frozenset[str] = frozenset()
    marker_producers: frozenset[str] = frozenset()
    reviewer_label: str | None = None


@dataclass
class ReviewRunEvidence:
    run: dict[str, object] | None = None
    jobs: list[dict[str, object]] = field(default_factory=list)
    error: str | None = None


@dataclass
class WorkState:
    repo: str
    issue_number: int
    issue: dict[str, object]
    issue_comments: list[dict[str, object]] = field(default_factory=list)
    pr: dict[str, object] | None = None
    merged_pr: dict[str, object] | None = None
    instalment_boundary: str | None = None
    pr_comments: list[dict[str, object]] = field(default_factory=list)
    reviews: list[dict[str, object]] = field(default_factory=list)
    review_comments: list[dict[str, object]] = field(default_factory=list)
    checks: list[dict[str, object]] = field(default_factory=list)
    files: list[dict[str, object]] = field(default_factory=list)
    changed_paths: list[str] = field(default_factory=list)
    ambiguous_prs: list[int] = field(default_factory=list)
    config: WorkConfig = field(default_factory=WorkConfig)
    record_root: Path | None = None
    validated_markers: list[Marker] | None = None
    invalid_marker_claims: list[dict[str, object]] = field(default_factory=list)
    quotation_claims: list[dict[str, object]] = field(default_factory=list)
    artifact_phase: ArtifactPhase | None = None
    artifact_author: ArtifactAuthor | None = None
    selected_bundles: dict[tuple[int, int], tuple | None] = field(default_factory=dict)
    # The cold-reading `open`s found valid so far, each binding the reading it quotes, so no later `open` binds it.
    bound_opens: dict[tuple[int, int], str] = field(default_factory=dict)
    cold_judgments: dict[tuple[int, int], dict[str, object]] = field(default_factory=dict)
    collection_diagnostics: list[dict[str, object]] = field(default_factory=list)
    connected_review_runs: dict[int, ReviewRunEvidence] = field(default_factory=dict)
    required_gate: dict[str, object] | None = None
    policy_sources: dict[str, dict[str, str]] = field(default_factory=dict)
    applicable_use: Marker | None = None
    use_application: dict[str, object] | None = None
    proof_current: bool | None = None
    holder_root: Path | None = None
    instalment: str | None = None
    synchronization: dict[str, object] | None = None
    floor_public: dict[str, object] | None = None
    floor_policy_bytes: bytes | None = None
    raw_output: dict[str, object] | None = None
    file_inventory_error: str | None = None
    version_obligation: dict[str, object] | None = None
    proof_version_obligation: dict[str, object] | None = None
    readiness_policy: tuple[Path, bytes] | None = None
    reach: dict[str, object] | None = None
    # The run's own decision, kept so a stage reading it, such as the release report, reads the state it was made on.
    recommendation: object | None = None

    @property
    def issue_sources(self) -> list[tuple[str, str]]:
        values = [(str(self.issue.get("body") or ""), _author(self.issue))]
        values.extend((str(item.get("body") or ""), _author(item))
                      for item in self.issue_comments)
        return values

    @property
    def sources(self) -> list[tuple[str, str]]:
        values = self.issue_sources
        for records_from_surface in (self.pr_comments, self.reviews, self.review_comments):
            values.extend((str(item.get("body") or ""), _author(item))
                          for item in records_from_surface)
        return values

    @property
    def issue_markers(self) -> list[Marker]:
        selected = (self.validated_markers if self.validated_markers is not None
                    else self.raw_markers)
        return [marker for marker in selected
                if marker.surface in {"issue", "issue-comment", "unknown"}]

    @property
    def markers(self) -> list[Marker]:
        return (self.validated_markers if self.validated_markers is not None
                else self.raw_markers)

    @property
    def raw_markers(self) -> list[Marker]:
        return _authorized_markers(_state_markers(self), self.config.marker_producers)

    @property
    def ignored_markers(self) -> list[Marker]:
        return [marker for marker in _state_markers(self)
                if marker.author.lower() not in self.config.marker_producers]


@dataclass(frozen=True)
class Decision:
    stage: str
    dispatch: bool
    continuity: str | None
    reason: str
    detail: str | None = None
    work: str | None = None
    producer_version: str = field(default_factory=records.producer_version)
    status: str | None = None
    lawful_markers: tuple[dict[str, object], ...] = ()
    invalid_markers: tuple[dict[str, object], ...] = ()
    quotations: tuple[dict[str, object], ...] = ()
    latest_checks: tuple[dict[str, object], ...] = ()
    launch_settings: dict[str, object] | None = None
    synchronization: dict[str, object] | None = None
    use_application: dict[str, object] | None = None

    floor: dict[str, object] | None = None
    raw_output: dict[str, object] | None = None
    reach: dict[str, object] | None = None
    version_obligation: dict[str, object] | None = None
    proof_version_obligation: dict[str, object] | None = None
    artifact_interpretation: dict[str, object] | None = None
    # Report data only: a reason returned to a builder that the handoff's steps don't answer.
    unlisted_builder_reason: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "work": self.work,
            "producer_version": self.producer_version,
            "stage": self.stage,
            "dispatch": self.dispatch,
            "status": self.status or _decision_status(self),
            "continuity": self.continuity,
            "reason": self.reason,
            "detail": self.detail,
            "lawful_markers": list(self.lawful_markers),
            "invalid_markers": list(self.invalid_markers),
            "quotations": list(self.quotations),
            "latest_checks": list(self.latest_checks),
            "launch_settings": self.launch_settings,
            "synchronization": self.synchronization,
            "use_application": self.use_application,
            "floor": self.floor,
            "raw_output": self.raw_output,
            "version_obligation": self.version_obligation,
            "proof_version_obligation": self.proof_version_obligation,
            "reach": self.reach,
            "artifact_interpretation": self.artifact_interpretation,
            **({"unlisted_builder_reason": self.unlisted_builder_reason} if self.unlisted_builder_reason else {}),
        }


@dataclass(frozen=True)
class EffectivePolicy:
    risk: str | None
    lane: str | None
    mechanical: bool
    path_requires_use: bool
    use_required: bool
    use_reason: str
    affirmed: Marker | None


@dataclass(frozen=True)
class ResumeSource:
    completed: str
    path: str
    request: dict[str, object]
    run: dict[str, object]
    session: str


@dataclass(frozen=True)
class PolicySnapshot:
    revision: str
    sources: dict[str, dict[str, str]]
    blobs: dict[str, bytes | None]
    paths: dict[str, str]
    problems: tuple[str, ...] = ()


def _use_holder_decision(reason: str) -> Decision:
    return Decision("use", False, None, reason, USE_HOLDER_DETAIL)


class GitHubREST:
    """Authenticated GitHub requests through the user's gh credential store."""

    @staticmethod
    def _call(command, **kwargs):
        # One wrapper times every request, so no GitHub read escapes the split by another route.
        with preflight.part("github"):
            return _run_probe(command, **kwargs)

    def get(self, endpoint: str, *, paginate: bool = False) -> object:
        command = ["gh", "api", "--method", "GET", endpoint]
        if paginate:
            command.extend(("--paginate", "--slurp"))
        result = self._call(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=lifecycle.probe_timeout(120),
        )
        if result.returncode:
            diagnostic = result.stderr.decode("utf-8", errors="backslashreplace").strip()
            error = WorkError(f"GitHub GET failed for {endpoint}: {diagnostic or result.returncode}")
            status = re.search(r"\(HTTP ([0-9]{3})\)", diagnostic)
            error.http_status = int(status[1]) if status else None
            raise error
        try:
            value = json.loads(result.stdout.decode("utf-8"))
        except (UnicodeError, ValueError) as exc:
            raise WorkError(f"GitHub GET returned invalid JSON for {endpoint}") from exc
        if paginate:
            if not isinstance(value, list):
                raise WorkError(f"GitHub paginated GET returned a non-list for {endpoint}")
            pages = value
            if pages and all(isinstance(page, list) for page in pages):
                return [item for page in pages for item in page]
        return value

    def mutate(self, method: str, endpoint: str, payload: dict[str, object]) -> object:
        if method not in {"POST", "PATCH"}:
            raise WorkError(f"unsupported GitHub mutation method: {method}")
        command = ["gh", "api", "--method", method, endpoint, "--input", "-"]
        # The caller parses the response, so one cut short is refused as any read is rather than parsed
        # as whole; a Git write is passed as a write because its caller reads only its exit status.
        result = self._call(
            command, input=json.dumps(payload, ensure_ascii=True).encode("utf-8"),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=lifecycle.probe_timeout(120),
        )
        if result.returncode:
            diagnostic = result.stderr.decode("utf-8", errors="backslashreplace").strip()
            raise WorkError(
                f"GitHub {method} failed for {endpoint}: {diagnostic or result.returncode}"
            )
        if not result.stdout.strip():
            return {}
        try:
            return json.loads(result.stdout.decode("utf-8"))
        except (UnicodeError, ValueError) as exc:
            raise WorkError(f"GitHub {method} returned invalid JSON for {endpoint}") from exc

    def post(self, endpoint: str, payload: dict[str, object]) -> object:
        return self.mutate("POST", endpoint, payload)

    def patch(self, endpoint: str, payload: dict[str, object]) -> object:
        return self.mutate("PATCH", endpoint, payload)

    def graphql(self, query: str, variables: dict[str, object]) -> object:
        return self.mutate("POST", "graphql", {"query": query, "variables": variables})

    def workflow_run_files(self, query: str, variables: dict[str, object]) -> object:
        """Run the fixed read-only query that identifies workflow-run source files."""
        if query != WORKFLOW_RUN_FILES_QUERY or set(variables) != {"ids"}:
            raise WorkError("workflow provenance accepts only the fixed run-file query")
        check_suite_ids = variables["ids"]
        if (not isinstance(check_suite_ids, list)
                or not all(isinstance(item, str) for item in check_suite_ids)):
            raise WorkError("workflow provenance requires check suite node identities")
        payload = {
            "query": WORKFLOW_RUN_FILES_QUERY,
            "variables": {"ids": check_suite_ids},
        }
        result = self._call(
            ["gh", "api", "graphql", "--input", "-"],
            input=json.dumps(payload, ensure_ascii=True).encode("utf-8"),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=lifecycle.probe_timeout(120),
        )
        if result.returncode:
            diagnostic = result.stderr.decode("utf-8", errors="backslashreplace").strip()
            raise WorkError(
                "GitHub GraphQL workflow provenance read failed: "
                f"{diagnostic or result.returncode}"
            )
        try:
            return json.loads(result.stdout.decode("utf-8"))
        except (UnicodeError, ValueError) as exc:
            raise WorkError("GitHub GraphQL workflow provenance returned invalid JSON") from exc

    def review_threads(self, query: str, variables: dict[str, object]) -> object:
        """Run the fixed read-only query that lists a pull request's review threads."""
        if query != REVIEW_THREADS_QUERY or set(variables) != {"owner", "name", "number", "after"}:
            raise WorkError("review-thread reading accepts only the fixed review-thread query")
        owner, name, number, after = (
            variables["owner"], variables["name"], variables["number"], variables["after"]
        )
        if (not isinstance(owner, str) or not owner or not isinstance(name, str) or not name
                or type(number) is not int or number <= 0
                or (after is not None and not isinstance(after, str))):
            raise WorkError("review-thread reading requires a repository, number and cursor")
        payload = {
            "query": REVIEW_THREADS_QUERY,
            "variables": {"owner": owner, "name": name, "number": number, "after": after},
        }
        result = self._call(
            ["gh", "api", "graphql", "--input", "-"],
            input=json.dumps(payload, ensure_ascii=True).encode("utf-8"),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=lifecycle.probe_timeout(120),
        )
        if result.returncode:
            diagnostic = result.stderr.decode("utf-8", errors="backslashreplace").strip()
            raise WorkError(
                f"GitHub GraphQL review-thread read failed: {diagnostic or result.returncode}"
            )
        try:
            return json.loads(result.stdout.decode("utf-8"))
        except (UnicodeError, ValueError) as exc:
            raise WorkError("GitHub GraphQL review-thread read returned invalid JSON") from exc

    def closing_pull_requests(self, query: str, variables: dict[str, object]) -> object:
        """Run the fixed read-only query naming the pull requests that close one issue.

        Design: lib/DESIGN.md#the-entrances-work-before-a-launch
        """
        if (query != CLOSING_PULL_REQUESTS_QUERY
                or set(variables) != {"owner", "name", "number", "after"}):
            raise WorkError("closing-reference reading accepts only the fixed closing-reference query")
        owner, name, number, after = (
            variables["owner"], variables["name"], variables["number"], variables["after"]
        )
        if (not isinstance(owner, str) or not owner or not isinstance(name, str) or not name
                or type(number) is not int or number <= 0
                or (after is not None and not isinstance(after, str))):
            raise WorkError("closing-reference reading requires a repository, number and cursor")
        payload = {
            "query": CLOSING_PULL_REQUESTS_QUERY,
            "variables": {"owner": owner, "name": name, "number": number, "after": after},
        }
        result = self._call(
            ["gh", "api", "graphql", "--input", "-"],
            input=json.dumps(payload, ensure_ascii=True).encode("utf-8"),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=lifecycle.probe_timeout(120),
        )
        if result.returncode:
            diagnostic = result.stderr.decode("utf-8", errors="backslashreplace").strip()
            raise WorkError(
                f"GitHub GraphQL closing-reference read failed: {diagnostic or result.returncode}"
            )
        try:
            return json.loads(result.stdout.decode("utf-8"))
        except (UnicodeError, ValueError) as exc:
            raise WorkError("GitHub GraphQL closing-reference read returned invalid JSON") from exc


def _dict(value: object, endpoint: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise WorkError(f"GitHub GET returned a non-object for {endpoint}")
    return value


def _list(value: object, endpoint: str) -> list[dict[str, object]]:
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise WorkError(f"GitHub GET returned a non-object list for {endpoint}")
    return value


def _get_list(transport: GitHubREST, endpoint: str) -> list[dict[str, object]]:
    return _list(transport.get(endpoint, paginate=True), endpoint)


def _author(item: dict[str, object]) -> str:
    user = item.get("user")
    login = user.get("login") if isinstance(user, dict) else None
    return str(login).lower() if isinstance(login, str) and login else "unknown"


def _authorized_markers(found: list[Marker], producers: frozenset[str]) -> list[Marker]:
    return [marker for marker in found if marker.author.lower() in producers]


def _marker_sources(items: list[dict[str, object]], surface: str) -> list[tuple]:
    sources: list[tuple] = []
    for item in items:
        text = str(item.get("body") or "")
        timestamp = item.get("created_at") or item.get("submitted_at")
        identity = item.get("id")
        url = item.get("html_url")
        sources.append((
            text, _author(item), surface,
            str(identity) if identity is not None else None,
            str(timestamp) if isinstance(timestamp, str) else None,
            str(url) if isinstance(url, str) else None,
            surface == "review-comment" and isinstance(item.get("in_reply_to_id"), int),
        ))
    return sources


def _state_sources(state: WorkState) -> list[tuple]:
    issue_timestamp = state.issue.get("created_at")
    issue_url = state.issue.get("html_url")
    sources: list[tuple] = [(
        str(state.issue.get("body") or ""), _author(state.issue), "issue",
        str(state.issue.get("id")) if state.issue.get("id") is not None else None,
        str(issue_timestamp) if isinstance(issue_timestamp, str) else None,
        str(issue_url) if isinstance(issue_url, str) else None,
        False,
    )]
    sources.extend(_marker_sources(state.issue_comments, "issue-comment"))
    if state.pr is not None:
        pr_timestamp = state.pr.get("created_at")
        pr_url = state.pr.get("html_url")
        sources.append((
            str(state.pr.get("body") or ""), _author(state.pr), "pull-request",
            str(state.pr.get("id")) if state.pr.get("id") is not None else None,
            str(pr_timestamp) if isinstance(pr_timestamp, str) else None,
            str(pr_url) if isinstance(pr_url, str) else None,
            False,
        ))
    sources.extend(_marker_sources(state.pr_comments, "pull-request-comment"))
    sources.extend(_marker_sources(state.reviews, "review"))
    sources.extend(_marker_sources(state.review_comments, "review-comment"))
    return sources


def _state_markers(state: WorkState) -> list[Marker]:
    return list(_classify_sources(_state_sources(state)).claims)


def _marker_candidate_numbers(issue: dict[str, object], comments: list[dict[str, object]],
                              config: WorkConfig) -> set[int]:
    """Numbers that authorized `implementing-pr` markers in issue comments name."""
    found: set[int] = set()
    sources: list[tuple] = [(
        str(issue.get("body") or ""), _author(issue), "issue", None, None, None,
    )]
    sources.extend((str(item.get("body") or ""), _author(item), "issue-comment",
                    None, None, None) for item in comments)
    for marker in _authorized_markers(markers(sources), config.marker_producers):
        number = marker.attributes.get("number", "")
        if (marker.name == "implementing-pr" and marker.surface == "issue-comment"
                and _attribute_error(marker) is None
                and _marker_value_error(marker) is None
                and number.isdigit() and int(number) > 0):
            found.add(int(number))
    return found


def _candidate_pr_classes(issue_number: int, issue: dict[str, object],
                          comments: list[dict[str, object]], pulls: list[dict[str, object]],
                          config: WorkConfig) -> tuple[set[int], set[int]]:
    found: set[int] = set()
    if isinstance(issue.get("pull_request"), dict):
        found.add(issue_number)
    found |= _marker_candidate_numbers(issue, comments, config)
    for pull in pulls:
        number = pull.get("number")
        body = str(pull.get("body") or "")
        if isinstance(number, int) and any(
            int(match.group(1)) == issue_number for match in CLOSING_REFERENCE.finditer(body)
        ):
            found.add(number)
    open_candidates = {
        int(pull["number"]) for pull in pulls
        if isinstance(pull.get("number"), int)
        and str(pull.get("state") or "").lower() == "open"
    } & found
    merged_candidates = {
        int(pull["number"]) for pull in pulls
        if isinstance(pull.get("number"), int) and bool(pull.get("merged_at"))
    } & found
    return open_candidates, merged_candidates


def _candidate_prs(issue_number: int, issue: dict[str, object],
                   comments: list[dict[str, object]], pulls: list[dict[str, object]],
                   config: WorkConfig, *, include_closed: bool = False) -> set[int]:
    """Return the winning candidate class; the retained argument is compatibility-only."""
    del include_closed
    open_candidates, merged_candidates = _candidate_pr_classes(
        issue_number, issue, comments, pulls, config
    )
    return open_candidates or merged_candidates


def _same_repository(name: object, repo: str) -> bool:
    return isinstance(name, str) and name.lower() == repo.lower()


def _timeline_pull_numbers(transport: GitHubREST, repo: str, issue_number: int) -> set[int]:
    """Pull requests in this repository that cross-reference the issue on its timeline."""
    endpoint = f"repos/{repo}/issues/{issue_number}/timeline?per_page=100"
    found: set[int] = set()
    for event in _get_list(transport, endpoint):
        source = event.get("source") if event.get("event") == "cross-referenced" else None
        item = source.get("issue") if isinstance(source, dict) else None
        if not isinstance(item, dict) or not isinstance(item.get("pull_request"), dict):
            continue
        repository = item.get("repository")
        name = repository.get("full_name") if isinstance(repository, dict) else None
        number = item.get("number")
        # A pull request in another repository can mention the issue but never implements it here.
        if (_same_repository(name, repo) and isinstance(number, int)
                and not isinstance(number, bool) and number > 0):
            found.add(number)
    return found


def _closing_pull_numbers(transport: GitHubREST, repo: str, issue_number: int) -> set[int]:
    """Pull requests in this repository that GitHub's closing-reference graph links to the issue."""
    owner, _, name = repo.partition("/")
    found: set[int] = set()
    after: str | None = None
    while True:
        value = transport.closing_pull_requests(CLOSING_PULL_REQUESTS_QUERY, {
            "owner": owner, "name": name, "number": issue_number, "after": after,
        })
        if not isinstance(value, dict) or value.get("errors"):
            raise WorkError(f"GitHub GraphQL closing-reference read failed for {repo}#{issue_number}")
        data = value.get("data")
        repository = data.get("repository") if isinstance(data, dict) else None
        issue = repository.get("issue") if isinstance(repository, dict) else None
        connection = issue.get("closedByPullRequestsReferences") if isinstance(issue, dict) else None
        nodes = connection.get("nodes") if isinstance(connection, dict) else None
        page = connection.get("pageInfo") if isinstance(connection, dict) else None
        if not isinstance(nodes, list) or not isinstance(page, dict):
            raise WorkError(f"GitHub GraphQL closing-reference read is malformed for {repo}#{issue_number}")
        for node in nodes:
            node_repository = node.get("repository") if isinstance(node, dict) else None
            number = node.get("number") if isinstance(node, dict) else None
            if (isinstance(node_repository, dict)
                    and _same_repository(node_repository.get("nameWithOwner"), repo)
                    and isinstance(number, int) and not isinstance(number, bool) and number > 0):
                found.add(number)
        if page.get("hasNextPage") is not True:
            return found
        cursor = page.get("endCursor")
        # A candidate on the unread page would go unseen and a second builder could start beside it.
        if not isinstance(cursor, str) or not cursor:
            raise WorkError(f"GitHub GraphQL closing-reference read for {repo}#{issue_number} "
                            "reports another page but names no cursor to read it; run again")
        after = cursor


def _implementing_candidates(transport: GitHubREST, repo: str, issue_number: int,
                             issue: dict[str, object], comments: list[dict[str, object]],
                             config: WorkConfig) -> list[dict[str, object]]:
    """Fetch every pull request that may implement the issue, found from the issue itself.

    The result feeds `_candidate_pr_classes`, which classifies what it is given: the issue
    itself and authorized markers count as they are, and a timeline or closing-graph pull
    request counts only when its current body closes the issue. No request lists the
    repository's pull requests, a collection that grows without bound.

    Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    """
    is_pull = isinstance(issue.get("pull_request"), dict)
    named = _marker_candidate_numbers(issue, comments, config)
    numbers = set(named) | ({issue_number} if is_pull else set())
    numbers |= _timeline_pull_numbers(transport, repo, issue_number)
    # The closing graph is an issue's; a pull request's own number resolves to no issue there.
    if not is_pull:
        numbers |= _closing_pull_numbers(transport, repo, issue_number)
    pulls: list[dict[str, object]] = []
    for number in sorted(numbers):
        endpoint = f"repos/{repo}/pulls/{number}"
        try:
            pulls.append(_dict(transport.get(endpoint), endpoint))
        except WorkError as exc:
            # A marker naming a number that is no pull request names nothing to classify, so it is absent.
            if getattr(exc, "http_status", None) == 404 and number in named:
                continue
            raise
    return pulls


ACTION_RUN = re.compile(r"/actions/runs/([1-9][0-9]*)(?:/|\?|\Z)")


def _action_run_id(check: dict[str, object]) -> int | None:
    url = check.get("details_url")
    match = ACTION_RUN.search(url) if isinstance(url, str) else None
    return int(match.group(1)) if match else None


def _get_check_runs(transport: GitHubREST, endpoint: str) -> tuple[list[dict[str, object]], int | None]:
    value = transport.get(endpoint, paginate=True)
    pages = value if isinstance(value, list) else [value]
    runs: list[dict[str, object]] = []
    totals: list[int] = []
    for page in pages:
        if not isinstance(page, dict):
            raise WorkError(f"GitHub check-runs GET returned a non-object page for {endpoint}")
        total = page.get("total_count")
        if isinstance(total, int) and not isinstance(total, bool):
            totals.append(total)
        runs.extend(_list(page.get("check_runs", []), endpoint))
    return runs, max(totals) if totals else None


def _gate_base(pr: dict[str, object]) -> tuple[dict[str, object] | None, str | None]:
    base = pr.get("base")
    repository = base.get("repo") if isinstance(base, dict) else None
    name = repository.get("full_name") if isinstance(repository, dict) else None
    repository_id = repository.get("id") if isinstance(repository, dict) else None
    ref = base.get("ref") if isinstance(base, dict) else None
    sha = base.get("sha") if isinstance(base, dict) else None
    if (not isinstance(name, str) or not name or not isinstance(repository_id, int)
            or isinstance(repository_id, bool) or not isinstance(ref, str) or not ref):
        return None, "pull request base repository, repository id, or ref is unavailable"
    return {
        "repository": name,
        "repository_id": repository_id,
        "ref": ref,
        "sha": sha if isinstance(sha, str) and sha else None,
    }, None


def _pull_coordinates(pr: dict[str, object]) -> dict[str, object]:
    head = pr.get("head")
    head_sha = head.get("sha") if isinstance(head, dict) else None
    base, problem = _gate_base(pr)
    if not isinstance(head_sha, str) or not head_sha or base is None:
        raise WorkError(
            "pull request head or base metadata is unavailable"
            + (f": {problem}" if problem else "")
        )
    return {
        "head": head_sha,
        "base": {
            "repository": base["repository"],
            "repository_id": base["repository_id"],
            "ref": base["ref"],
        },
    }


def _unidentified_gate(base: dict[str, object] | None, reason: str,
                       sources: list[dict[str, object]] | None = None) -> dict[str, object]:
    return {
        "status": "unidentified", "base": base, "sources": sources or [],
        "reason": reason,
    }


def _collect_required_gate(transport: GitHubREST,
                           pr: dict[str, object]) -> dict[str, object]:
    base, problem = _gate_base(pr)
    if base is None:
        return _unidentified_gate(None, problem or "pull request base is unavailable")
    encoded_ref = urllib.parse.quote(str(base["ref"]), safe="")
    endpoint = (
        f"repos/{base['repository']}/rules/branches/{encoded_ref}?per_page=100"
    )
    try:
        rules = _list(transport.get(endpoint, paginate=True), endpoint)
    except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
        return _unidentified_gate(base, f"cannot read base-branch rules from {endpoint}: {exc}")
    found: dict[tuple[int, str], dict[str, object]] = {}
    for rule in rules:
        if rule.get("type") != "workflows":
            continue
        parameters = rule.get("parameters")
        workflows = parameters.get("workflows") if isinstance(parameters, dict) else None
        if not isinstance(workflows, list) or not workflows:
            return _unidentified_gate(
                base, "a required-workflow rule has no valid workflows list",
                list(found.values()),
            )
        for workflow in workflows:
            repository_id = workflow.get("repository_id") if isinstance(workflow, dict) else None
            path = workflow.get("path") if isinstance(workflow, dict) else None
            if (not isinstance(repository_id, int) or isinstance(repository_id, bool)
                    or repository_id <= 0 or not isinstance(path, str) or not path):
                return _unidentified_gate(
                    base, "a required-workflow rule has an invalid repository id or path",
                    list(found.values()),
                )
            key = (repository_id, path)
            source = found.setdefault(key, {
                "repository_id": repository_id,
                "repository": None,
                "path": path,
                "ref": workflow.get("ref") if isinstance(workflow.get("ref"), str) else None,
                "sha": workflow.get("sha") if isinstance(workflow.get("sha"), str) else None,
                "rules": [],
            })
            evidence = {
                "ruleset_id": (
                    rule.get("ruleset_id")
                    if isinstance(rule.get("ruleset_id"), int) else None
                ),
                "ruleset_source": (
                    rule.get("ruleset_source")
                    if isinstance(rule.get("ruleset_source"), str) else None
                ),
                "ruleset_source_type": (
                    rule.get("ruleset_source_type")
                    if isinstance(rule.get("ruleset_source_type"), str) else None
                ),
            }
            if evidence not in source["rules"]:
                source["rules"].append(evidence)
    if not found:
        return {
            "status": "none", "base": base, "sources": [],
            "reason": "no required gate",
        }
    resolved: dict[int, str] = {}
    for repository_id in sorted({key[0] for key in found}):
        repository_endpoint = f"repositories/{repository_id}"
        try:
            repository = _dict(transport.get(repository_endpoint), repository_endpoint)
        except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
            return _unidentified_gate(
                base, f"cannot resolve required-workflow repository {repository_id}: {exc}",
                list(found.values()),
            )
        returned_id = repository.get("id")
        full_name = repository.get("full_name")
        if (returned_id != repository_id or not isinstance(full_name, str)
                or not full_name):
            return _unidentified_gate(
                base, f"required-workflow repository {repository_id} returned invalid identity",
                list(found.values()),
            )
        resolved[repository_id] = full_name
    sources = []
    for key in sorted(found, key=lambda item: (item[0], item[1])):
        source = found[key]
        source["repository"] = resolved[key[0]]
        source["rules"] = sorted(
            source["rules"],
            key=lambda item: (
                str(item.get("ruleset_id") or ""),
                str(item.get("ruleset_source") or ""),
            ),
        )
        sources.append(source)
    return {
        "status": "identified", "base": base, "sources": sources,
        "reason": "base-branch rules identify every required workflow source",
    }


def _merge_state_word(pr: dict[str, object]) -> str | None:
    value = pr.get("mergeable_state")
    return value.lower() if isinstance(value, str) and value else None


def _collect_thread_rule(rule: dict[str, object],
                         rules: list[dict[str, object]] | None,
                         classic_protection) -> None:
    """Whether the base branch's rules require resolved review threads: True, False or None.

    Its errors stay in the rule's own uncertainties so an unreadable thread rule never
    becomes a synchronization wait where strictness is unaffected.
    """
    uncertainties = rule["uncertainties"]
    sources = rule["sources"]
    required = False
    if rules is not None:
        for item in rules:
            if item.get("type") != "pull_request":
                continue
            parameters = item.get("parameters")
            value = (parameters.get("required_review_thread_resolution")
                     if isinstance(parameters, dict) else None)
            sources.append({
                "source": "ruleset",
                "ruleset_id": item.get("ruleset_id") if isinstance(item.get("ruleset_id"), int) else None,
                "ruleset_source": (item.get("ruleset_source")
                                   if isinstance(item.get("ruleset_source"), str) else None),
                "required": value if type(value) is bool else None,
            })
            if value is True:
                required = True
            elif value is not False:
                uncertainties.append("a pull_request rule has no boolean required_review_thread_resolution")
    if required:
        rule["required"] = True
        return
    protection, error = classic_protection()
    if error is not None:
        if (isinstance(error, WorkError) and "404" in str(error)
                and "branch not protected" in str(error).lower()):
            sources.append({"source": "branch-protection", "required": False})
        else:
            uncertainties.append(f"branch-protection thread-resolution rule unavailable: {error}")
    else:
        setting = protection.get("required_conversation_resolution")
        enabled = setting.get("enabled") if isinstance(setting, dict) else None
        if enabled is True:
            sources.append({"source": "branch-protection", "required": True})
            rule["required"] = True
            return
        if setting is None or enabled is False:
            sources.append({"source": "branch-protection", "required": False})
        else:
            uncertainties.append("branch protection has no boolean required_conversation_resolution")
    if rules is not None and not uncertainties:
        rule["required"] = False


def _collect_review_threads(transport: GitHubREST, pr: dict[str, object],
                            base: dict[str, object]) -> dict[str, object]:
    """Read every review thread through the fixed read-only query; never mutate."""
    reader = getattr(transport, "review_threads", None)
    if not callable(reader):
        return {"status": "unavailable", "threads": [],
                "error": "GitHub transport cannot read review threads"}
    owner, _, name = str(base.get("repository") or "").partition("/")
    number = pr.get("number")
    if not owner or not name or type(number) is not int:
        return {"status": "unavailable", "threads": [],
                "error": "pull-request repository or number is unavailable"}
    threads: list[dict[str, object]] = []
    after: str | None = None
    try:
        for _page in range(100):
            response = reader(REVIEW_THREADS_QUERY,
                              {"owner": owner, "name": name, "number": number, "after": after})
            if not isinstance(response, dict) or response.get("errors"):
                raise WorkError("review-thread response is not an error-free object")
            connection = (((response.get("data") or {}).get("repository") or {})
                          .get("pullRequest") or {}).get("reviewThreads")
            if not isinstance(connection, dict) or not isinstance(connection.get("nodes"), list):
                raise WorkError("review-thread response has no reviewThreads nodes")
            for node in connection["nodes"]:
                thread_id = node.get("id") if isinstance(node, dict) else None
                resolved = node.get("isResolved") if isinstance(node, dict) else None
                if not isinstance(thread_id, str) or type(resolved) is not bool:
                    raise WorkError("a review thread has no id or resolution state")
                first = ((node.get("comments") or {}).get("nodes") or [None])[0]
                comment_id = first.get("databaseId") if isinstance(first, dict) else None
                author = (first.get("author") or {}).get("login") if isinstance(first, dict) else None
                threads.append({
                    "comment_id": comment_id if type(comment_id) is int else None,
                    "thread_id": thread_id,
                    "author": author.lower() if isinstance(author, str) else None,
                    "outdated": node.get("isOutdated") is True,
                    "resolved": resolved,
                })
            page = connection.get("pageInfo")
            if not isinstance(page, dict) or page.get("hasNextPage") is not True:
                return {"status": "read", "threads": threads, "error": None}
            after = page.get("endCursor")
            if not isinstance(after, str) or not after:
                raise WorkError("review-thread page has no end cursor")
        raise WorkError("review-thread pagination did not finish")
    except (AttributeError, KeyError, OSError, TypeError, UnicodeError, ValueError,
            WorkError) as exc:
        return {"status": "unavailable", "threads": [], "error": f"review-thread read failed: {exc}"}


def _collect_synchronization(transport: GitHubREST, pr: dict[str, object]) -> dict[str, object]:
    base, problem = _gate_base(pr)
    result: dict[str, object] = {
        "base": base, "head": (pr.get("head") or {}).get("sha"),
        "behind": None, "strict": None, "conflict": (
            pr.get("mergeable") is False
            or str(pr.get("mergeable_state") or "").lower() in {"dirty", "conflicting"}
        ), "mergeability_known": isinstance(pr.get("mergeable"), bool),
        "merge_state": _merge_state_word(pr),
        "uncertainties": [],
        "thread_resolution": {"required": None, "sources": [], "uncertainties": []},
        "review_threads": {"status": "not-read", "threads": [], "error": None},
    }
    if base is None:
        result["uncertainties"] = [problem]
        result["thread_resolution"]["uncertainties"] = [problem]
        return result
    encoded = urllib.parse.quote(str(base["ref"]), safe="")
    prefix = f"repos/{base['repository']}"
    protection_cache: list[tuple[dict[str, object] | None, Exception | None]] = []

    def classic_protection() -> tuple[dict[str, object] | None, Exception | None]:
        # Strictness and the thread rule share one read of classic protection.
        if not protection_cache:
            try:
                protection_cache.append((_dict(
                    transport.get(f"{prefix}/branches/{encoded}/protection"),
                    "branch protection"), None))
            except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
                protection_cache.append((None, exc))
        return protection_cache[0]
    try:
        tip = _dict(transport.get(f"{prefix}/git/ref/heads/{encoded}"), "base ref")
        revision = _dict(tip.get("object"), "base ref object").get("sha")
        if not isinstance(revision, str) or HEAD_SHA.fullmatch(revision) is None:
            raise WorkError("base ref has no full revision")
        result["base"] = {**base, "sha": revision}
        comparison = _dict(transport.get(
            f"{prefix}/compare/{revision}...{result['head']}"
        ), "base comparison")
        behind = comparison.get("behind_by")
        if type(behind) is not int or behind < 0:
            raise WorkError("base comparison has no behind count")
        result["behind"] = behind > 0
    except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
        result["uncertainties"].append(f"base reachability unavailable: {exc}")
    strict_values = []
    rules_read: list[dict[str, object]] | None = None
    try:
        rules = _list(transport.get(f"{prefix}/rules/branches/{encoded}?per_page=100",
                                    paginate=True), "base rules")
        rules_read = rules
        for rule in rules:
            if rule.get("type") == "required_status_checks":
                strict = (rule.get("parameters") or {}).get("strict_required_status_checks_policy")
                if type(strict) is not bool:
                    raise WorkError("status-check rule has no strictness value")
                strict_values.append(strict)
        strict_values.append(False)
    except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
        result["uncertainties"].append(f"ruleset strictness unavailable: {exc}")
        if rules_read is None:
            result["thread_resolution"]["uncertainties"].append(
                f"ruleset thread-resolution rule unavailable: {exc}")
    if not any(strict_values):
        # A readable strict ruleset already proves the requirement. Classic
        # protection can add it, but its endpoint may require administration.
        try:
            protection, protection_error = classic_protection()
            if protection_error is not None:
                raise protection_error
            checks = protection.get("required_status_checks")
            strict = checks.get("strict") if isinstance(checks, dict) else False
            if type(strict) is not bool:
                raise WorkError("branch protection has no strictness value")
            strict_values.append(strict)
        except WorkError as exc:
            # A generic Not Found may hide permissions; only the specific absence counts.
            if "404" in str(exc) and "branch not protected" in str(exc).lower():
                strict_values.append(False)
            else:
                result["uncertainties"].append(f"branch-protection strictness unavailable: {exc}")
        except (KeyError, OSError, UnicodeError, ValueError) as exc:
            result["uncertainties"].append(f"branch-protection strictness unavailable: {exc}")
    if any(strict_values):
        result["strict"] = True
    elif len(strict_values) >= 2 and not result["uncertainties"]:
        result["strict"] = False
    _collect_thread_rule(result["thread_resolution"], rules_read, classic_protection)
    if (result["thread_resolution"]["required"] is True
            or result["merge_state"] == "blocked"):
        result["review_threads"] = _collect_review_threads(transport, pr, base)
    try:
        confirmed = _dict(transport.get(f"{prefix}/git/ref/heads/{encoded}"), "confirmed base ref")
        if (confirmed.get("object") or {}).get("sha") != (result.get("base") or {}).get("sha"):
            result["uncertainties"].append("base tip moved during synchronization collection; reread")
    except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
        result["uncertainties"].append(f"base confirmation unavailable: {exc}")
    return result


def _synchronization_decision(state: WorkState) -> Decision | None:
    if state.pr is None:
        return None
    facts = state.synchronization or {}
    conflict = (facts.get("conflict") is True or state.pr.get("mergeable") is False
                or str(state.pr.get("mergeable_state") or "").lower() in {"dirty", "conflicting"})
    # GitHub's own `behind` verdict proves a rule requires the branch current.
    if conflict or (facts.get("behind") is True and (
            facts.get("strict") is True or facts.get("merge_state") == "behind")):
        return Decision("catch-up", False, None,
                        "pull-request-conflicting" if conflict else "strict-base-behind",
                        "Run the holder-owned catch-up; other conflicts return to the builder.")
    uncertainties = [message for message in facts.get("uncertainties", [])
                     if facts.get("behind") is not False or not str(message).startswith(
                         ("ruleset strictness unavailable:", "branch-protection strictness unavailable:"))]
    if (not facts or facts.get("behind") is None
            or (facts.get("behind") is not False and facts.get("strict") is None)
            or facts.get("mergeability_known") is not True
            or not isinstance(state.pr.get("mergeable"), bool) or uncertainties):
        return Decision("waiting", False, None, "base-synchronization-unavailable",
                        "; ".join(facts.get("uncertainties") or ["base synchronization or mergeability is unknown"]))
    return None


def _provenance_error(check: dict[str, object], message: str) -> None:
    check["workflow_source_error"] = message


def _collect_workflow_provenance(transport: GitHubREST,
                                 checks: list[dict[str, object]]) -> None:
    suites: dict[str, list[dict[str, object]]] = {}
    for check in checks:
        if _action_run_id(check) is None:
            continue
        run = check.get("workflow_run")
        if not isinstance(run, dict):
            _provenance_error(check, "REST workflow run is unavailable")
            continue
        node_id = run.get("check_suite_node_id")
        if not isinstance(node_id, str) or not node_id:
            _provenance_error(check, "workflow run check suite node identity is unavailable")
            continue
        suites.setdefault(node_id, []).append(check)
    if not suites:
        return
    reader = getattr(transport, "workflow_run_files", None)
    if not callable(reader):
        for grouped in suites.values():
            for check in grouped:
                _provenance_error(check, "GitHub transport cannot read workflow provenance")
        return
    suite_ids = sorted(suites)
    for offset in range(0, len(suite_ids), 100):
        batch = suite_ids[offset:offset + 100]
        try:
            response = reader(WORKFLOW_RUN_FILES_QUERY, {"ids": batch})
        except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
            for node_id in batch:
                for check in suites[node_id]:
                    _provenance_error(check, f"workflow provenance read failed: {exc}")
            continue
        if not isinstance(response, dict):
            for node_id in batch:
                for check in suites[node_id]:
                    _provenance_error(check, "workflow provenance response is not an object")
            continue
        data = response.get("data")
        nodes = data.get("nodes") if isinstance(data, dict) else None
        if not isinstance(nodes, list):
            for node_id in batch:
                for check in suites[node_id]:
                    _provenance_error(check, "workflow provenance response has no nodes list")
            continue
        if response.get("errors"):
            for node_id in batch:
                for check in suites[node_id]:
                    _provenance_error(check, "workflow provenance response contains GraphQL errors")
            continue
        by_id = {
            str(node.get("id")): node for node in nodes
            if isinstance(node, dict) and isinstance(node.get("id"), str)
        }
        for node_id in batch:
            node = by_id.get(node_id)
            workflow_run = node.get("workflowRun") if isinstance(node, dict) else None
            workflow = workflow_run.get("workflow") if isinstance(workflow_run, dict) else None
            file = workflow_run.get("file") if isinstance(workflow_run, dict) else None
            for check in suites[node_id]:
                rest = check.get("workflow_run")
                run_id = _action_run_id(check)
                rest_workflow_id = rest.get("workflow_id") if isinstance(rest, dict) else None
                graph_run_id = (
                    workflow_run.get("databaseId") if isinstance(workflow_run, dict) else None
                )
                graph_workflow_id = (
                    workflow.get("databaseId") if isinstance(workflow, dict) else None
                )
                path = file.get("path") if isinstance(file, dict) else None
                repository = file.get("repositoryName") if isinstance(file, dict) else None
                if (graph_run_id != run_id or graph_workflow_id != rest_workflow_id
                        or not isinstance(path, str) or not path
                        or not isinstance(repository, str) or not repository):
                    _provenance_error(
                        check,
                        "workflow provenance is missing or disagrees with REST identity",
                    )
                    continue
                check["workflow_source"] = {
                    "repository": repository, "path": path,
                    "run_id": graph_run_id, "workflow_id": graph_workflow_id,
                }


def read_state(transport: GitHubREST, repo: str, issue_number: int,
               config: WorkConfig | None = None) -> WorkState:
    work_config = config or WorkConfig()
    base = f"repos/{repo}"
    issue_endpoint = f"{base}/issues/{issue_number}"
    issue = _dict(transport.get(issue_endpoint), issue_endpoint)
    issue_comments = _get_list(transport, f"{issue_endpoint}/comments")
    pulls = _implementing_candidates(transport, repo, issue_number, issue, issue_comments, work_config)
    open_candidates, merged_candidates = _candidate_pr_classes(
        issue_number, issue, issue_comments, pulls, work_config
    )
    candidates = sorted(open_candidates or merged_candidates)
    state = WorkState(repo, issue_number, issue, issue_comments, config=work_config)
    # A later instalment's revision begins after the latest merged instalment,
    # whether or not another candidate is open or ambiguous.
    merged_times = [
        str(pull["merged_at"]) for pull in pulls
        if pull.get("number") in merged_candidates and _aware_time(pull.get("merged_at")) is not None
    ]
    state.instalment_boundary = max(merged_times, key=_aware_time) if merged_times else None
    if len(candidates) > 1:
        state.ambiguous_prs = candidates
        return state
    if not candidates:
        return state
    number = candidates[0]
    if not open_candidates:
        state.merged_pr = next(pull for pull in pulls if pull.get("number") == number)
        return state
    pr_endpoint = f"{base}/pulls/{number}"
    state.pr = _dict(transport.get(pr_endpoint), pr_endpoint)
    state.required_gate = _collect_required_gate(transport, state.pr)
    if state.required_gate.get("status") == "unidentified":
        state.collection_diagnostics.append({
            "code": "required-gate-unidentified",
            "message": str(state.required_gate.get("reason") or "required gate is unidentified"),
            "source": None,
        })
    state.pr_comments = _get_list(transport, f"{base}/issues/{number}/comments")
    state.reviews = _get_list(transport, f"{pr_endpoint}/reviews")
    _collect_connected_review_runs(transport, state)
    state.review_comments = _get_list(transport, f"{pr_endpoint}/comments")
    try:
        files = _get_list(transport, f"{pr_endpoint}/files")
    except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
        error = WorkError(f"Cannot collect PR file inventory: {exc}")
        error.file_inventory_error = str(error)
        error.head = _head_sha(state)
        error.version_pr = state.pr
        raise error from exc
    state.files = files
    paths: list[str] = []
    for item in files:
        for field_name in ("filename", "previous_filename"):
            path = item.get(field_name)
            if isinstance(path, str) and path not in paths:
                paths.append(path)
    state.changed_paths = paths
    changed_files = state.pr.get("changed_files")
    if not isinstance(changed_files, int) or isinstance(changed_files, bool) or changed_files < 0:
        state.collection_diagnostics.append({
            "code": "changed-file-count-unavailable",
            "message": "pull request changed_files is missing or invalid",
            "source": None,
        })
    elif len(files) != changed_files:
        state.collection_diagnostics.append({
            "code": "changed-files-incomplete",
            "message": f"pull reports {changed_files} changed files; retrieved {len(files)}",
            "source": None,
        })
    head = state.pr.get("head")
    sha = head.get("sha") if isinstance(head, dict) else None
    if isinstance(sha, str) and sha:
        checks_endpoint = f"{base}/commits/{sha}/check-runs?per_page=100"
        state.checks, check_total = _get_check_runs(transport, checks_endpoint)
        if check_total is not None and len(state.checks) != check_total:
            state.collection_diagnostics.append({
                "code": "check-runs-incomplete",
                "message": f"head reports {check_total} check runs; retrieved {len(state.checks)}",
                "source": None,
            })
        workflow_runs: dict[int, dict[str, object]] = {}
        for check in state.checks:
            run_id = _action_run_id(check)
            if run_id is None:
                continue
            if run_id not in workflow_runs:
                run_endpoint = f"{base}/actions/runs/{run_id}"
                try:
                    evidence = state.connected_review_runs.get(run_id)
                    if evidence is not None:
                        if evidence.run is None:
                            raise WorkError(evidence.error or "review run is unavailable")
                        workflow_runs[run_id] = evidence.run
                    else:
                        workflow_runs[run_id] = _dict(transport.get(run_endpoint), run_endpoint)
                except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
                    state.collection_diagnostics.append({
                        "code": "workflow-run-unavailable",
                        "message": f"cannot read workflow run {run_id}: {exc}",
                        "source": None,
                    })
                    continue
            check["workflow_run"] = workflow_runs[run_id]
        _collect_workflow_provenance(transport, state.checks)
        seen_provenance_errors: set[str] = set()
        for check in state.checks:
            problem = check.get("workflow_source_error")
            if not isinstance(problem, str) or problem in seen_provenance_errors:
                continue
            seen_provenance_errors.add(problem)
            state.collection_diagnostics.append({
                "code": "workflow-provenance-unavailable",
                "message": problem,
                "source": None,
            })
    live_pr = _dict(transport.get(pr_endpoint), pr_endpoint)
    state.synchronization = _collect_synchronization(transport, live_pr)
    try:
        old_head_repo = ((state.pr.get("head") or {}).get("repo") or {}).get("full_name")
        new_head_repo = ((live_pr.get("head") or {}).get("repo") or {}).get("full_name")
        if (_pull_coordinates(live_pr) != _pull_coordinates(state.pr)
                or old_head_repo != new_head_repo):
            state.synchronization["uncertainties"].append("pull-request identity moved during collection; reread")
            state.file_inventory_error = "Pull-request identity moved during file collection"
    except WorkError as exc:
        state.synchronization["uncertainties"].append(str(exc))
        state.file_inventory_error = str(exc)
    state.pr = live_pr
    collect_floor(state, transport)
    return state


def _work_config(value: object, source: str) -> WorkConfig:
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise WorkError(f"work configuration must be a schema-version-1 object: {source}")
    fields = ("product_repositories", "connected_reviewers", "marker_producers")
    if any(not isinstance(value.get(name), list) for name in fields):
        raise WorkError("work configuration must carry product, reviewer and marker-producer lists")
    products: set[str] = set()
    for repository in value["product_repositories"]:
        if not isinstance(repository, str) or REPOSITORY_NAME.fullmatch(repository) is None:
            raise WorkError("each product repository must be an owner/repository string")
        products.add(repository.lower())
    identities: dict[str, frozenset[str]] = {}
    for field_name in ("connected_reviewers", "marker_producers"):
        normalized: set[str] = set()
        for login in value[field_name]:
            if not isinstance(login, str) or GITHUB_LOGIN.fullmatch(login) is None:
                raise WorkError(f"each {field_name} entry must be a GitHub login")
            normalized.add(login.lower())
        identities[field_name] = frozenset(normalized)
    label = value.get("reviewer_label")
    if label is not None and (
            not isinstance(label, str) or not label.strip() or len(label) > 50
            or any(character in label for character in "\r\n")):
        raise WorkError("reviewer_label must be null or a nonempty single-line string of at most 50 characters")
    return WorkConfig(
        product_repositories=frozenset(products),
        connected_reviewers=identities["connected_reviewers"],
        marker_producers=identities["marker_producers"],
        reviewer_label=label.strip() if isinstance(label, str) else None,
    )


def _work_config_bytes(content: bytes | None, source: str) -> WorkConfig:
    if content is None:
        return WorkConfig()
    try:
        value = json.loads(content)
    except (UnicodeError, ValueError) as exc:
        raise WorkError(f"cannot read work configuration: {source}") from exc
    return _work_config(value, source)


def load_work_config(root: Path) -> WorkConfig:
    path = root / ".tradecraft" / "work.json"
    if not path.exists():
        return WorkConfig()
    try:
        return _work_config_bytes(path.read_bytes(), str(path))
    except OSError as exc:
        raise WorkError(f"cannot read work configuration: {path}") from exc


def has_product_incident(state: WorkState, product_repos: frozenset[str]) -> bool:
    if any(marker.name == "product-incident" and marker.attributes.get("repo", "").lower()
           in product_repos and marker.attributes.get("issue", "").isdigit()
           and int(marker.attributes["issue"]) > 0
           for marker in state.issue_markers):
        return True
    return any(author in state.config.marker_producers
               and match.group(1).lower() in product_repos
               for text, author in state.issue_sources for match in ISSUE_URL.finditer(text))


def _head_sha(state: WorkState) -> str | None:
    head = state.pr.get("head") if state.pr else None
    sha = head.get("sha") if isinstance(head, dict) else None
    return sha if isinstance(sha, str) and sha else None


def _current_marker(state: WorkState, name: str, **attributes: str) -> Marker | None:
    for marker in reversed(state.markers):
        if marker.name == name and all(marker.attributes.get(key) == value for key, value in attributes.items()):
            return marker
    return None


def _marker_recency(marker: Marker, position: int) -> tuple[datetime, int, int]:
    timestamp = _time(marker.timestamp) or datetime.min.replace(tzinfo=timezone.utc)
    source_id = int(marker.source_id) if marker.source_id and marker.source_id.isdigit() else 0
    return timestamp, source_id, position


def staffing_qualified(marker: Marker) -> bool:
    if marker.attributes.get("staffing_status") != "degraded":
        return True
    return bool(marker.attributes.get("same_vendor_reason"))


def _attribute_error(marker: Marker) -> str | None:
    return attribute_error(marker, MARKER_CONTRACTS.get(marker.name))


def _marker_value_error(marker: Marker) -> str | None:
    values = marker.attributes
    if marker.name == "artifact":
        status = values.get("status")
        route = values.get("route")
        if status not in {"draft", "settled"}:
            return "artifact status is invalid"
        if status == "draft" and route is not None:
            return "artifact draft cannot name a settlement route"
        reference = {key for key in ("draft_comment", "draft_sha256") if key in values}
        if status == "draft" and reference:
            return "artifact draft cannot name draft_comment or draft_sha256"
        if status != "draft" and ("author" in values or "vendor" in values):
            return "artifact settlement cannot name author or vendor"
        if values.get("author", "holder") != "holder":
            return "artifact draft author must be holder"
        if values.get("vendor", "claude") not in {"claude", "codex"}:
            return "artifact draft vendor must be claude or codex"
        if len(reference) == 1:
            return "missing marker attributes: " + ("draft_sha256" if "draft_comment" in reference else "draft_comment")
        if reference:
            if POSITIVE_INTEGER.fullmatch(values["draft_comment"]) is None:
                return "artifact draft_comment must be a positive decimal issue-comment id"
            if re.fullmatch(r"[0-9a-f]{64}", values["draft_sha256"]) is None:
                return "artifact draft_sha256 must be a lowercase hexadecimal sha256"
        if route is not None and route not in SETTLEMENT_ROUTES:
            return "artifact settlement route is invalid"
    if marker.name == "cold-verdict":
        if values.get("verdict") not in {"would", "would-not", "not-settleable"}:
            return "cold verdict is invalid"
        if values.get("staffing_status") not in {"qualified", "degraded"}:
            return "cold staffing status is invalid"
        same = values.get("same_vendor_reason")
        if (values.get("staffing_status") == "degraded") != bool(same):
            return "degraded cold staffing requires one same-vendor reason"
    if marker.name == "holder-reading" and values.get("result") not in {
            "no-amendment", "amended"}:
        return "holder reading result is invalid"
    if marker.name == "builder-session" and not _session_shaped(
            values.get("session", ""), vendor=values.get("vendor")):
        return "builder session is neither UUID-shaped nor a Claude cloud session id"
    if marker.name == "builder-session" and values.get("vendor", "codex") not in {
            "codex", "claude"}:
        return "builder session vendor is invalid"
    if marker.name in {"floor", "use", "no-use", "proof", "reach-reading", "cold-reading"} and HEAD_SHA.fullmatch(
            values.get("head", "")) is None:
        return "marker head is not a full hexadecimal revision"
    if marker.name == "reach-reading":
        try:
            build_reach.payload(marker.body)
        except build_reach.ReachError as exc:
            return str(exc)
    if marker.name == "launch-account":
        if re.fullmatch(r"[0-9a-f]{32}", values.get("dispatch", "")) is None:
            return "launch account dispatch is not a dispatch id"
        try:
            launch_account_payload(marker.body)
        except Exception as exc:  # any comment's text can raise; it makes that comment malformed, never the read
            return str(exc) or type(exc).__name__
    if marker.name == "floor" and values.get("status") != "pass":
        return "floor status is invalid"
    if marker.name == "use":
        if values.get("status") != "pass" or values.get("changed") not in {"true", "false"}:
            return "use status or changed value is invalid"
        if values.get("staffing_status") not in {"qualified", "degraded"}:
            return "use staffing status is invalid"
        same = values.get("same_vendor_reason")
        if (values.get("staffing_status") == "degraded") != bool(same):
            return "degraded use staffing requires one same-vendor reason"
    if marker.name == "cold-reading":
        if values.get("status") not in {"open", "clean"}:
            return "cold-reading status is invalid"
        if values.get("staffing_status") not in {"qualified", "degraded"}:
            return "cold-reading staffing status is invalid"
        if (values.get("staffing_status") == "degraded") != bool(values.get("same_vendor_reason")):
            return "degraded cold-reading staffing requires one same-vendor reason"
    if marker.name == "no-use" and "Use: not required" not in marker.body:
        return "no-use marker lacks its required prose"
    if marker.name == "connected-reviewer" and (
            not values.get("name") or values.get("status") != "complete"):
        return "connected-reviewer claim is invalid"
    if marker.name == "panel-stage" and (
            values.get("stage") not in {
                "cold-pass", "revision-diff", "four-seat-panel", "defense", "judge",
                "floor-fixes",
            } or values.get("status") != "complete"):
        return "panel stage claim is invalid"
    if marker.name == "product-incident" and (
            REPOSITORY_NAME.fullmatch(values.get("repo", "")) is None
            or POSITIVE_INTEGER.fullmatch(values.get("issue", "")) is None):
        return "product incident identity is invalid"
    if marker.name == "implementing-pr" and POSITIVE_INTEGER.fullmatch(
            values.get("number", "")) is None:
        return "implementing pull request number is invalid"
    if marker.name == "readiness":
        return readiness.marker_error(values, marker.body)
    if marker.name == "send-back" and re.fullmatch(r"[0-9a-f]{32}", values.get("dispatch", "")) is None:
        return "send-back dispatch is not a dispatch id"
    if marker.name == "model-override":
        for value in values.values():
            parts = value.split(":")
            if (len(parts) != 3 or parts[0] not in {"codex", "claude"}
                    or any(not part or re.search(r"[\s:]", part) for part in parts[1:])):
                return "model override value is invalid"
    if marker.name == "route":
        if values.get("route") not in ROUTES:
            return "route must be relay or builder"
        if not any(re.match(r"^ {0,3}>[ \t]*\S", line) for line in marker.body.splitlines()):
            # The marker carries the owner's own words, so a bare marker is no owner's ask.
            return "route marker quotes no owner's words"
    return None


def _native_staffing(state: WorkState, marker: Marker,
                     request: dict[str, object], run: dict[str, object]
                     ) -> dict[str, object] | None:
    """Judge native seats against the producer available when they launched."""
    if marker.name not in {"use", "cold-verdict"} or "reserved_source_output" not in request:
        return None
    requested = request.get("requested")
    if "actual_vendor" in run:
        vendor = run["actual_vendor"]
    else:
        actual = next((
            attempt for attempt in reversed(run.get("attempts", []))
            if isinstance(attempt, dict) and attempt.get("outcome") in (
                "success", "success_uncontinuable",
            )
        ), None)
        vendor = (actual["vendor"] if actual is not None and "vendor" in actual else
                  requested.get("vendor") if isinstance(requested, dict) else None)
    if vendor not in ("codex", "claude"):
        raise WorkError("native seat bundle does not prove a supported seat vendor")
    launched_at = request.get("launched_at")
    if launched_at is None:
        launched_at = request.get("recorded_at")
    if marker.name == "use":
        producer, _source = _producer_vendor(
            state, RESUME_SOURCE_STAGES["build"],
            revision=marker.attributes["head"], source_root=state.holder_root,
            completed_no_later_than=launched_at,
        )
    else:
        judged = request.get("judged_draft")
        producer, _source = _plan_producer_vendor(
            state, _draft_by_comment(state, judged.get("comment_id")) if isinstance(judged, dict) else None,
            completed_no_later_than=launched_at,
        )
    degraded = vendor == producer
    reason = request.get("same_vendor_reason") if degraded else None
    if degraded and (not isinstance(reason, str) or not reason):
        raise WorkError("native same-vendor seat has no recorded same-vendor reason")
    return {
        "actual_vendor": vendor,
        "staffing_status": "degraded" if degraded else "qualified",
        "same_vendor_reason": reason,
    }


def _retained_return_path(bundle: tuple) -> Path | None:
    _completed, path, _request, run = bundle
    result = run.get("result")
    source = result.get("source_output") if isinstance(result, dict) else None
    if not isinstance(source, str) or not source:
        return None
    source_path = Path(source)
    return source_path if source_path.is_absolute() else Path(path).parent / source_path


def _return_match_length(returned: str, body: str) -> int:
    """Measure a whole-line return match outside tradecraft marker comments."""
    def normalized(text: str) -> str:
        return "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")).rstrip("\n")
    returned = normalized(MARKER.sub("", returned))
    comment = normalized(MARKER.sub("", body))
    if returned and "\n" + returned + "\n" in "\n" + comment + "\n":
        return len(returned)
    return 0


def _cold_return_match_length(bundle: tuple, body: str) -> int:
    """Measure a whole-line source return match outside tradecraft marker comments."""
    source_path = _retained_return_path(bundle)
    if source_path is None:
        return 0
    try:
        returned = cold_draft.read_input(source_path).decode("utf-8")
    except (OSError, ValueError):
        return 0
    return _return_match_length(returned, body)


def _selected_marker_bundle(state: WorkState, marker: Marker, stages: set[str]) -> tuple | None:
    key = (marker.source_order, marker.occurrence_order)
    if key in state.selected_bundles:
        return state.selected_bundles[key]
    if state.record_root is None:
        state.selected_bundles[key] = None
        return None
    matched = _matching_bundles(
        f"{state.repo}#{state.issue_number}", stages, state.record_root,
        completed_no_later_than=marker.timestamp,
    )
    if not matched:
        if marker.name == "builder-session" and marker.attributes.get("vendor") in {"codex", "claude"}:
            state.selected_bundles[key] = None
            return None
        raise WorkError("no matching successful dispatch bundle")
    if marker.name == "cold-verdict":
        latest = matched[-1]
        paired = []
        for bundle in matched:
            try:
                cold_draft._historical(bundle[2].get("producer_version"))
            except ValueError:
                continue
            length = _cold_return_match_length(bundle, marker.body)
            if length:
                paired.append((length, bundle))
        if paired:
            longest = max(length for length, _bundle in paired)
            matched = [bundle for length, bundle in paired if length == longest]
            if len(matched) > 1:
                bindings = []
                for _completed, path, request, run in matched:
                    try:
                        bindings.append(cold_draft.completed_binding(request, run))
                    except (OSError, ValueError) as exc:
                        raise WorkError(f"cold verdict bundle {path}: {exc}") from exc
                if any(binding != bindings[0] for binding in bindings[1:]):
                    paths = ", ".join(bundle[1] for bundle in matched)
                    raise WorkError(f"cold verdict matching returns are ambiguous: equally long returns "
                                    f"have different bindings; bundles: {paths}")
        else:
            try:
                historical = cold_draft._historical(latest[2].get("producer_version"))
            except ValueError as exc:
                raise WorkError(f"cold verdict bundle {latest[1]}: {exc}") from exc
            if not historical:
                raise WorkError(f"cold verdict has no matching retained source return; "
                                f"post the seat's whole return with the marker; latest candidate bundle: {latest[1]}")
    completed, _path, _request, _run = matched[-1]
    if len(matched) > 1 and matched[-2][0] == completed:
        raise WorkError("matching dispatch bundle is ambiguous")
    state.selected_bundles[key] = matched[-1]
    return matched[-1]


def _cold_judgment(state: WorkState, marker: Marker) -> dict[str, object]:
    key = (marker.source_order, marker.occurrence_order)
    if key in state.cold_judgments:
        return state.cold_judgments[key]
    selected = _selected_marker_bundle(state, marker, {"cold-seat"})
    binding = None
    path = None
    if selected is not None:
        _completed, path, request, run = selected
        try:
            binding = cold_draft.completed_binding(request, run)
        except (OSError, ValueError) as exc:
            raise WorkError(f"cold verdict bundle {path}: {exc}") from exc
    evidence = {
        "verdict": marker.as_dict(), "verdict_source": _marker_setting_source(marker), "bundle": path,
        "comment_id": binding["comment_id"] if binding else None,
        "sha256": binding["sha256"] if binding else None,
        "binding_status": "bound" if binding else "judged digest unrecorded",
    }
    state.cold_judgments[key] = evidence
    return evidence


def _bundle_marker_error(state: WorkState, marker: Marker) -> str | None:
    if marker.name == "cold-reading":
        # The gate reads every reading from its store, so a reading can't skip its bundle.
        return _cold_reading_marker_error(state, marker)
    if state.record_root is None:
        return None
    if marker.name == "artifact" and marker.attributes.get("status") == "draft":
        terms = [term for term in state.issue_markers if term.name == "affirmed-brief"
                 and _public_marker_valid(state, term) and _source_order(term) < _source_order(marker)]
        term = max(terms, key=_source_order) if terms else None
        try:
            authors = _matching_bundles(
                f"{state.repo}#{state.issue_number}", {"artifact"}, state.record_root,
                completed_no_later_than=marker.timestamp, outcomes=RESUMABLE_BUNDLE_OUTCOMES,
                completed_after=term.timestamp if term else None, schema_policy="skip",
            )
        except WorkError:
            return None
        if authors:
            _completed, path, _request, run = authors[-1]
            result = run.get("result")
            validation = result.get("return_validation") if isinstance(result, dict) else None
            if (run.get("outcome") in {"invalid_artifact_return", "work_outlived_return"}
                    or isinstance(validation, dict) and validation.get("status") == "fail"):
                return f"latest artifact dispatch has a failed return: {path}"
    stages = {
        "builder-session": {"build", "stretch"},  # a stretch carries the builder route's build turns
        "floor": {"floor"},
        "cold-verdict": {"cold-seat"},
        "use": {"use"},
    }.get(marker.name)
    if stages is None:
        return None
    try:
        selected = _selected_marker_bundle(state, marker, stages)
    except WorkError as exc:
        return str(exc)
    if selected is None:
        return None
    _completed, path, request, run = selected
    if marker.name == "cold-verdict":
        try:
            _cold_judgment(state, marker)
        except WorkError as exc:
            return str(exc)
    if marker.name == "builder-session":
        sessions = []
        for attempt in run.get("attempts", []):
            observed = attempt.get("observed") if isinstance(attempt, dict) else None
            session = observed.get("session_id") if isinstance(observed, dict) else None
            if isinstance(session, str):
                sessions.append(session)
        if not sessions or sessions[-1].casefold() != marker.attributes["session"].casefold():
            return "builder-session claim disagrees with its build bundle"
        requested = request.get("requested")
        vendor = requested.get("vendor") if isinstance(requested, dict) else None
        actual_vendor = run.get("actual_vendor")
        if vendor not in {"codex", "claude"} or actual_vendor != vendor:
            return "builder-session bundle does not prove its vendor"
        if marker.attributes.get("vendor") and marker.attributes["vendor"] != actual_vendor:
            return "builder-session vendor disagrees with its build bundle"
    if marker.name == "floor":
        if run.get("revision_after") != marker.attributes["head"]:
            return "floor head disagrees with its successful bundle"
    if marker.name in {"cold-verdict", "use"}:
        try:
            native = _native_staffing(state, marker, request, run)
        except WorkError as exc:
            return str(exc)
        staffing = native["staffing_status"] if native else run.get("staffing_status")
        if staffing != marker.attributes["staffing_status"]:
            return f"{marker.name} staffing disagrees with its seat bundle"
        qualification = run.get("staffing_qualification")
        bundled_reason = (native["same_vendor_reason"] if native else
                          qualification.get("same_vendor_reason")
                          if isinstance(qualification, dict) else None)
        if marker.attributes.get("same_vendor_reason") != bundled_reason:
            return f"{marker.name} same-vendor reason disagrees with its seat bundle"
    return None


def _builder_floor_error(state: WorkState, marker: Marker) -> str | None:
    """A builder's floor needs no floor bundle: its comment carries the handoff's floor command and its output.

    The holder supplied that command at the handoff, so the builder can only run it, never choose it.
    Design: lib/DESIGN.md#the-builder-route
    """
    rows = lifecycle.launch_bundles(state.record_root or records.default_record_root(),
                                    f"{state.repo}#{state.issue_number}", {"stretch"})
    commands = {row[2]["handoff"]["floor_command"] for row in rows if isinstance(row[2].get("handoff"), dict)
                and isinstance(row[2]["handoff"].get("floor_command"), str) and row[2]["handoff"]["floor_command"]}
    body = MARKER.sub("", marker.body)
    # The command stands in its own block and the output after it, so naming the command proves no run.
    for command in commands:
        found = re.search(r"(?m)^```[^\n]*\n" + re.escape(command) + r"\n```[ \t]*$", body)
        if found and body[found.end():].strip():
            return None
    return "builder floor does not carry its handoff's floor command and that command's output"


def _route_claim_error(marker: Marker, on_route) -> str | None:
    """A claim one route doesn't take: a holder-written plan on the relay, a holder reading on the builder route.

    Design: lib/DESIGN.md#the-builder-route
    """
    if (marker.name == "artifact" and marker.attributes.get("author") == "holder"
            and on_route() == "relay"):
        return "holder-draft-on-relay-route"
    if marker.name == "holder-reading" and on_route() == "builder":
        # The builder route's holder wrote the plan, so a reading of it by the holder checks nothing.
        return "not-read-on-builder-route"
    return None


def validate_marker_claims(state: WorkState) -> tuple[list[Marker], list[dict[str, object]]]:
    # Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    with preflight.part("markers"):
        return _validate_marker_claims(state)


def _validate_marker_claims(state: WorkState) -> tuple[list[Marker], list[dict[str, object]]]:
    lawful: list[Marker] = []
    invalid: list[dict[str, object]] = []
    state.artifact_phase = None
    state.artifact_author = None
    state.selected_bundles = {}
    state.bound_opens = {}
    state.cold_judgments = {}
    classified = _classify_sources(_state_sources(state))
    state.quotation_claims = [
        _quotation_claim(state, marker) for marker in classified.quotations
    ]
    route_name: list[str | None] = []

    def on_route() -> str | None:
        # Read once, and only when a claim depends on the route; one that can't be read invalidates nothing.
        if not route_name:
            try:
                route_name.append(str(_route(state)["name"]))
            except WorkError:
                route_name.append(None)
        return route_name[0]

    for marker in sorted(classified.claims, key=_source_order):
        contract = MARKER_CONTRACTS.get(marker.name)
        if contract is None:
            continue
        error = None
        if marker.author.lower() not in state.config.marker_producers:
            error = f"marker producer is not authorized: {marker.author}"
        if error is None:
            error = _attribute_error(marker)
        if error is None and marker.surface != "unknown" and marker.surface not in contract["surfaces"]:
            error = f"marker is not permitted on {marker.surface}"
        if error is None:
            error = _marker_value_error(marker)
        if error is None:
            error = (_builder_floor_error(state, marker) if marker.name == "floor" and on_route() == "builder"
                     else _bundle_marker_error(state, marker))
        if error is None:
            error = _route_claim_error(marker, on_route)
        if error is None:
            lawful.append(marker)
        else:
            claim = marker.as_dict()
            claim["reason"] = error
            invalid.append(claim)
    state.validated_markers = lawful
    state.invalid_marker_claims = invalid
    phase = _artifact_phase(state)
    _apply_artifact_invalids(state, phase)
    state.artifact_phase = phase
    return state.validated_markers, state.invalid_marker_claims


def _quotation_claim(state: WorkState, marker: Marker) -> dict[str, object]:
    return {
        "name": marker.name,
        "source": {
            "kind": marker.surface,
            "repository": state.repo,
            "id": int(marker.source_id) if marker.source_id and marker.source_id.isdigit()
            else marker.source_id,
            "url": marker.url,
            "author": marker.author,
            "timestamp": marker.timestamp,
        },
    }


@dataclass(frozen=True)
class ArtifactPhase:
    latest_draft: Marker | None
    prior_artifact: Marker | None
    prior_artifact_error: str | None
    prior_holder_readings: tuple[Marker, ...]
    latest_settlement: Marker | None
    settled_artifact: Marker | None
    source_error: str | None
    settlement_order: tuple[datetime, int, int] | None
    latest_holder_reading: Marker | None
    holder_reading_order: tuple[datetime, int, int] | None
    holder_readings: tuple[Marker, ...]
    current_verdicts: tuple[Marker, ...]
    would_not_count: int
    invalid_settlements: tuple[tuple[Marker, str], ...]
    settlement_origin: Marker | None = None
    judgments: tuple[dict[str, object], ...] = ()
    # A revision answers only its own instalment's drafts (#919); the cap count
    # above still spans the term (#928).
    revision_draft: Marker | None = None
    revision_verdicts: tuple[Marker, ...] = ()
    revision_readings: tuple[Marker, ...] = ()


def _source_order(marker: Marker) -> tuple[datetime, int, int]:
    return _marker_recency(marker, marker.source_order)


def _settlement_posting_guidance(route: str | None = None) -> str:
    reference = "draft_comment=COMMENT_ID draft_sha256=SHA256"
    if route in {"would", "unobtainable"}:
        return f"Post a settled artifact marker with route={route} and {reference}, naming the latest lawful draft."
    if route in {"discharge", "cap"}:
        return (f"Post a settled artifact marker with route={route} and {reference}, "
                "carrying the whole revised artifact with its affirmed brief and following body.")
    return (f"For route=would or route=unobtainable, supply {reference} to name the latest lawful draft; "
            f"for route=discharge or route=cap, supply {reference} and carry the whole revised "
            "artifact with its affirmed brief and following body.")


def _settlement_error(route: str | None, current_verdicts: list[Marker],
                      would_not_count: int, has_draft: bool) -> str | None:
    if not has_draft:
        return "artifact settlement requires an artifact draft in the current term"
    if route is None:
        return (
            "settled artifact route is missing; re-post it once with the route supported "
            "by the record. " + _settlement_posting_guidance()
        )
    verdicts = [marker.attributes.get("verdict") for marker in current_verdicts]
    if route == "would" and (not verdicts or verdicts[-1] != "would"):
        return "artifact settlement route=would requires the latest verdict for the latest draft to be would"
    if route == "cap" and (
            would_not_count < 2 or any(verdict == "would" for verdict in verdicts)):
        return (
            "artifact settlement route=cap requires two qualifying would-not verdicts "
            "in the term and no would verdict for the latest draft"
        )
    if route == "discharge" and "not-settleable" not in verdicts:
        return (
            "artifact settlement route=discharge requires a qualifying not-settleable "
            "verdict for the latest draft"
        )
    if route == "unobtainable" and verdicts:
        return (
            "artifact settlement route=unobtainable requires no qualifying verdict for "
            "the latest draft"
        )
    return None


def artifact_digest(body: str) -> str:
    """Hash the GitHub comment body on the cold seat and settlement's shared LF basis."""
    return cold_draft.artifact_digest(body)


def _settlement_artifact(state: WorkState, settlement: Marker, brief: Marker,
                         latest_draft: Marker | None,
                         judgment: dict[str, object] | None = None) -> tuple[Marker | None, str | None]:
    """Select text independently of route support; reject bare pointers lacking the quoted brief."""
    reference = settlement.attributes.get("draft_comment")
    route = settlement.attributes.get("route")
    identity = _marker_setting_source(settlement)
    prefix = f"artifact settlement {identity}: "
    if reference is not None and route in {"would", "unobtainable"}:
        matches = [row for row in state.issue_comments if str(row.get("id")) == reference]
        if not matches:
            return None, prefix + f"named draft comment {reference} is missing"
        if (len(matches) != 1 or latest_draft is None or latest_draft.surface != "issue-comment"
                or latest_draft.source_id != reference or latest_draft.body != matches[0].get("body")):
            return None, prefix + f"named comment {reference} is not the latest lawful draft in the settlement's term"
        expected = settlement.attributes["draft_sha256"]
        observed = artifact_digest(latest_draft.body)
        judged = judgment.get("sha256") if route == "would" and judgment else None
        if judged is not None:
            if judgment["comment_id"] != reference:
                return None, (prefix + f"named draft {reference} differs from the judgment's draft "
                              f"{judgment['comment_id']} in bundle {judgment['bundle']}")
            if observed != judged:
                return None, (prefix + f"draft comment {reference} was edited after its verdict "
                              f"{judgment['verdict_source']} (bundle {judgment['bundle']}); judged sha256 {judged}, "
                              f"observed sha256 {observed}, settlement sha256 {expected}. "
                              "Restore the judged text, or post a new draft for a fresh cold seat.")
            if expected != judged:
                return None, (prefix + f"settlement digest was miscopied while draft comment {reference} "
                              f"is unchanged; judged sha256 {judged} (bundle {judgment['bundle']}). "
                              f"Re-settle with the judged digest {judged}; a new cold seat is unnecessary.")
        if expected != observed:
            return None, (prefix + f"draft comment {reference} body does not match the settlement's "
                          "draft_sha256; expected sha256 "
                          f"{expected}, observed sha256 {observed}. "
                          + ("The judged digest is unrecorded, preventing distinction between editing and copying; "
                             "historical compatibility still requires a matching body digest. "
                             "Do not use the observed digest to re-settle: restore the judged text, "
                             "or post a new draft for a fresh cold seat."
                             if route == "would" else "Do not use the observed digest to re-settle: "
                             "restore the settled text, or post a new draft."))
        return latest_draft, None
    if route == "would" and judgment and judgment.get("sha256") is not None:
        return None, prefix + "bound would judgment requires draft_comment and draft_sha256 to name its judged draft"
    if dispatch_implementer.artifact_opening_carries_brief(brief.body, settlement.body):
        return settlement, None
    if reference is not None:
        return None, prefix + "revised settlement does not carry a complete revised artifact with its affirmed brief and following body"
    return None, (prefix + "settlement names no draft and does not carry a complete artifact; "
                  "supply draft_comment and draft_sha256 to name the draft. "
                  + _settlement_posting_guidance(route))


def _settlement_identity(state: WorkState, marker: Marker, brief: Marker,
                         draft: Marker | None, route: str,
                         judgment: dict[str, object] | None, *,
                         infer_draft: bool = False) -> tuple | None:
    """Admit only supported text, the named form omissions, or a bound miscopy."""
    candidate = replace(marker, attributes={**marker.attributes, "route": route})
    _text, error = _settlement_artifact(state, candidate, brief, draft, judgment)
    span = dispatch_implementer.artifact_carried_span(brief.body, marker.body)
    if route in {"discharge", "cap"} or (
            not infer_draft and error is None and _text is candidate
            and "draft_comment" not in marker.attributes):
        if error is not None or span is None:
            return None
        return "carried", marker.body[span[0]:span[1]].encode("utf-8")
    # The caller admits draft routes only when their route support has a draft.
    if error is not None:
        form_omission = "draft_comment" not in marker.attributes and (
            span is None or route == "would" and "bound would judgment requires draft_comment and draft_sha256" in error
        )
        miscopy = "settlement digest was miscopied" in error
        if not form_omission and not miscopy:
            return None
    observed = artifact_digest(draft.body)
    judged = judgment.get("sha256") if route == "would" and judgment else None
    if judged is not None and (judgment["comment_id"] != draft.source_id or observed != judged):
        return None
    identity = draft.source_id or (draft.source_order, draft.occurrence_order)
    return "draft", identity, judged or observed


def _artifact_phase(state: WorkState) -> ArtifactPhase:
    selected = list(state.markers)
    # A malformed new reference cannot disappear into compatibility or expose an
    # older accepted settlement. Its intrinsic diagnostic is already reported.
    selected.extend(
        marker for marker in _classify_sources(_state_sources(state)).claims
        if marker.name == "artifact" and marker.attributes.get("status") == "settled"
        and marker.surface == "issue-comment" and marker.author.lower() in state.config.marker_producers
        and any(key in marker.attributes for key in ("draft_comment", "draft_sha256"))
        and (_attribute_error(marker) or _marker_value_error(marker))
        and state.validated_markers is not None
    )
    groups: dict[int, list[Marker]] = {}
    for marker in selected:
        groups.setdefault(marker.source_order, []).append(marker)
    ordered_groups = sorted(
        groups.values(), key=lambda group: _source_order(group[0])
    )
    active = False
    latest_draft: Marker | None = None
    prior_artifact: Marker | None = None
    prior_artifact_error: str | None = None
    prior_holder_readings: tuple[Marker, ...] = ()
    current_artifact_text: Marker | None = None
    current_artifact_error: str | None = None
    current_artifact_order: tuple[datetime, int, int] | None = None
    term_brief: Marker | None = None
    latest_draft_identity: tuple[int, int] | None = None
    latest_settlement: Marker | None = None
    settled_artifact: Marker | None = None
    source_error: str | None = None
    settlement_order: tuple[datetime, int, int] | None = None
    latest_holder_reading: Marker | None = None
    holder_reading_order: tuple[datetime, int, int] | None = None
    holder_readings: list[Marker] = []
    verdicts: list[tuple[Marker, tuple[int, int] | None]] = []
    invalid: list[tuple[Marker, str]] = []
    anchors: dict[tuple, tuple[Marker, tuple[datetime, int, int]]] = {}
    settlement_origin: Marker | None = None
    drafts: dict[tuple[int, int], Marker] = {}

    for group in ordered_groups:
        if any(marker.name == "affirmed-brief" for marker in group):
            if active:
                invalid = [
                    (
                        marker,
                        (
                            "settled artifact route is missing in a term superseded by "
                            "a later affirmed brief; no re-post is needed"
                        ),
                    )
                    if marker.attributes.get("route") is None
                    and "route is missing" in reason
                    else (marker, reason)
                    for marker, reason in invalid
                ]
                if current_artifact_order is not None:
                    prior_artifact = current_artifact_text
                    prior_artifact_error = current_artifact_error
                    prior_holder_readings = tuple(
                        reading for reading in holder_readings
                        if _source_order(reading) > current_artifact_order
                    )
            active = True
            term_brief = next(marker for marker in group if marker.name == "affirmed-brief")
            latest_draft = None
            current_artifact_text = None
            current_artifact_error = None
            current_artifact_order = None
            latest_draft_identity = None
            latest_settlement = None
            settled_artifact = None
            source_error = None
            settlement_order = None
            latest_holder_reading = None
            holder_reading_order = None
            holder_readings = []
            verdicts = []
            anchors = {}
            settlement_origin = None
            drafts = {}
            continue
        if not active:
            continue
        events = sorted(group, key=lambda marker: marker.occurrence_order)
        if any(marker.name == "artifact" and marker.attributes.get("status") == "settled"
               for marker in events):
            events = (
                [marker for marker in events if marker.name == "cold-verdict"]
                + [marker for marker in events if marker.name != "cold-verdict"]
            )
        order = _source_order(group[0])
        for marker in events:
            if marker.name == "artifact" and marker.attributes.get("status") == "draft":
                latest_draft = marker
                current_artifact_text = marker
                current_artifact_error = None
                current_artifact_order = order
                latest_draft_identity = (marker.source_order, marker.occurrence_order)
                drafts[latest_draft_identity] = marker
                latest_settlement = None
                settled_artifact = None
                source_error = None
                settlement_order = None
                anchors = {}
                settlement_origin = None
            elif marker.name == "cold-verdict" and staffing_qualified(marker):
                if latest_draft is not None:
                    verdicts.append((marker, latest_draft_identity))
                    anchors = {}
            elif marker.name == "artifact" and marker.attributes.get("status") == "settled":
                syntax_error = _attribute_error(marker) or _marker_value_error(marker)
                if syntax_error:
                    current_artifact_text = None
                    current_artifact_order = order
                    current_artifact_error = f"artifact settlement {_marker_setting_source(marker)}: {syntax_error}"
                    source_error = current_artifact_error
                    continue
                current = [
                    verdict for verdict, draft_identity in verdicts
                    if draft_identity == latest_draft_identity and latest_draft is not None
                ]
                would_not_count = sum(
                    verdict.attributes.get("verdict") == "would-not"
                    for verdict, _draft_identity in verdicts
                )
                route = marker.attributes.get("route")
                judgment = _cold_judgment(state, current[-1]) if current else None
                current_artifact_text, current_artifact_error = _settlement_artifact(
                    state, marker, term_brief, latest_draft, judgment,
                )
                current_artifact_order = order
                error = _settlement_error(
                    route, current, would_not_count, latest_draft is not None,
                )
                identity = None
                # A missing route earns only positions supported at this event,
                # rather than borrowing a judgment from a later settlement.
                for candidate_route in sorted(SETTLEMENT_ROUTES) if route is None else [route]:
                    if _settlement_error(candidate_route, current, would_not_count, latest_draft is not None) is None:
                        # A route omission selects no consumable text yet. It can
                        # anchor the applicable draft as well as whole carried text.
                        infer_options = (False, True) if route is None and candidate_route in {"would", "unobtainable"} else (False,)
                        for infer_draft in infer_options:
                            candidate_identity = _settlement_identity(
                                state, marker, term_brief, latest_draft, candidate_route, judgment,
                                infer_draft=infer_draft,
                            )
                            if candidate_identity is not None:
                                anchors.setdefault(candidate_identity, (marker, order))
                                if route == candidate_route:
                                    identity = candidate_identity
                if current_artifact_error is not None:
                    source_error = current_artifact_error
                    invalid.append((marker, current_artifact_error))
                if error is not None:
                    invalid.append((marker, error))
                    if route is not None and latest_settlement is not None:
                        source_error = current_artifact_error or f"artifact settlement {_marker_setting_source(marker)}: {error}"
                        # This claim never settled the term. Keep its last effective
                        # text for revision, while source_error blocks consumption.
                        current_artifact_text = settled_artifact
                        current_artifact_error = None
                        current_artifact_order = settlement_order
                    continue
                if current_artifact_error is not None:
                    continue
                effective_order = order
                settlement_origin = marker
                if identity is not None:
                    settlement_origin, effective_order = anchors[identity]
                latest_settlement = marker
                settled_artifact = current_artifact_text
                source_error = None
                settlement_order = effective_order
                current_artifact_order = effective_order
            elif marker.name == "holder-reading":
                latest_holder_reading = marker
                holder_reading_order = order
                holder_readings.append(marker)

    current_verdicts = tuple(
        verdict for verdict, draft_identity in verdicts
        if draft_identity == latest_draft_identity and latest_draft is not None
    )
    would_not_count = sum(
        verdict.attributes.get("verdict") == "would-not"
        for verdict, _draft_identity in verdicts
    )
    revision_draft = (latest_draft if latest_draft is not None
                      and _after_instalment_boundary(state, latest_draft) else None)
    revision_verdicts: tuple[Marker, ...] = ()
    revision_readings: tuple[Marker, ...] = ()
    if revision_draft is not None:
        revision_verdicts = tuple(
            verdict for verdict, draft_identity in verdicts
            if verdict.attributes.get("verdict") == "would-not"
            and draft_identity in drafts and _after_instalment_boundary(state, drafts[draft_identity])
        )
        cutoff = max([_source_order(revision_draft)]
                     + [_source_order(verdict) for verdict in current_verdicts])
        revision_readings = tuple(
            reading for reading in holder_readings if _source_order(reading) > cutoff
        )
    return ArtifactPhase(
        latest_draft=latest_draft,
        prior_artifact=prior_artifact,
        prior_artifact_error=prior_artifact_error,
        prior_holder_readings=prior_holder_readings,
        latest_settlement=latest_settlement,
        settled_artifact=settled_artifact,
        source_error=source_error,
        settlement_order=settlement_order,
        latest_holder_reading=latest_holder_reading,
        holder_reading_order=holder_reading_order,
        holder_readings=tuple(
            reading for reading in holder_readings
            if settlement_order is not None and _source_order(reading) > settlement_order
        ),
        current_verdicts=current_verdicts,
        would_not_count=would_not_count,
        invalid_settlements=tuple(invalid),
        settlement_origin=settlement_origin,
        judgments=tuple(_cold_judgment(state, verdict) for verdict, _identity in verdicts),
        revision_draft=revision_draft,
        revision_verdicts=revision_verdicts,
        revision_readings=revision_readings,
    )


def _after_instalment_boundary(state: WorkState, draft: Marker) -> bool:
    boundary = _aware_time(state.instalment_boundary)
    if boundary is None:
        return True
    posted = _aware_time(draft.timestamp)
    return posted is not None and posted > boundary


@dataclass(frozen=True)
class ArtifactAuthor:
    """Who wrote the draft under revision, decided from that draft's own history (#919)."""
    status: str
    reason: str
    detail: str
    draft: str | None = None
    bundle: str | None = None
    session: str | None = None
    compared: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        return {"status": self.status, "reason": self.reason, "detail": self.detail,
                "draft": self.draft, "bundle": self.bundle, "session": self.session,
                "compared": list(self.compared)}


def _bundle_sessions(request: dict[str, object], run: dict[str, object], *, native: bool) -> list[str]:
    sessions: list[str] = []
    attempts = run.get("attempts")
    for attempt in attempts if isinstance(attempts, list) else []:
        observed = attempt.get("observed") if isinstance(attempt, dict) else None
        session = observed.get("session_id") if isinstance(observed, dict) else None
        if _session_shaped(session, request):
            sessions.append(session)
        if native and isinstance(observed, dict) and isinstance(observed.get("thread_ids"), list):
            sessions.extend(value for value in observed["thread_ids"]
                            if isinstance(value, str) and SESSION_ID.fullmatch(value))
    return sessions


def _author_session(bundle: tuple) -> str | None:
    _completed, _path, request, run = bundle
    if run.get("outcome") == "success_uncontinuable":
        return None
    sessions = _bundle_sessions(request, run, native=artifact_tree.native_recording(request))
    return sessions[-1] if sessions else None


def _artifact_author(state: WorkState) -> ArtifactAuthor:
    if state.artifact_author is None:
        state.artifact_author = _prove_artifact_author(state)
    return state.artifact_author


def _prove_artifact_author(state: WorkState) -> ArtifactAuthor:
    if state.validated_markers is None:
        validate_marker_claims(state)
    phase = state.artifact_phase or _artifact_phase(state)
    draft = phase.revision_draft
    if draft is None:
        if phase.latest_draft is None:
            return ArtifactAuthor("first-draft", "no-draft-in-term",
                                  "the current term has no draft; this stage writes its first draft")
        return ArtifactAuthor(
            "first-draft", "no-draft-in-instalment",
            f"the term's latest draft {_marker_setting_source(phase.latest_draft)} predates the latest "
            f"merged implementing pull request ({state.instalment_boundary}); this stage writes the "
            "instalment's first draft")
    source = _marker_setting_source(draft)
    term, _lane = _affirmed_review(state)
    work_value = f"{state.repo}#{state.issue_number}"
    # An earlier instalment's returns cannot write, or block, this draft.
    starts = [value for value in (term.timestamp if term else None, state.instalment_boundary)
              if _aware_time(value) is not None]
    try:
        bundles = _matching_bundles(
            work_value, frozenset({"artifact"}),
            state.record_root or records.default_record_root().expanduser().resolve(),
            outcomes=RESUMABLE_BUNDLE_OUTCOMES,
            completed_after=max(starts, key=_aware_time) if starts else None,
            completed_no_later_than=draft.timestamp, schema_policy="skip",
        )
        bundles = work_recovery.authored(work_recovery.scoped(state, bundles),
                                         state=state, work_value=work_value)
    except (WorkError, OSError) as exc:
        return ArtifactAuthor("unprovable", "author-record-unreadable",
                              f"author records for draft {source} cannot be read: {exc}", draft=source)
    compared: list[str] = []
    unreadable: list[tuple] = []
    paired: list[tuple[int, tuple]] = []
    for bundle in bundles:
        returned_path = _retained_return_path(bundle)
        if returned_path is None:
            result = bundle[3].get("result")
            if bundle[3].get("outcome") in RETURNED_BUNDLE_OUTCOMES and isinstance(result, dict) and (
                    "source_output" in result):
                # A returned turn whose retained return is missing is corrupt evidence.
                compared.append(bundle[1])
                unreadable.append(bundle)
            continue  # A turn that recorded no return wrote no draft.
        compared.append(bundle[1])
        try:
            returned = cold_draft.read_input(returned_path).decode("utf-8")
        except (OSError, ValueError):
            unreadable.append(bundle)
            continue
        length = _return_match_length(returned, draft.body)
        if length:
            paired.append((length, bundle))
    named = tuple(compared)
    if paired:
        longest = max(length for length, _bundle in paired)
        best = [bundle for length, bundle in paired if length == longest]
        if len({_author_session(bundle) for bundle in best}) > 1:
            return ArtifactAuthor(
                "unprovable", "draft-author-ambiguous",
                f"draft {source} matches equally long returns from different sessions; bundles: "
                + ", ".join(bundle[1] for bundle in best), draft=source, compared=named)
        chosen = best[-1]
        session = _author_session(chosen)
        # An unreadable return could be an equally long match from another session.
        if any(session is None or _author_session(bundle) != session for bundle in unreadable):
            return ArtifactAuthor(
                "unprovable", "author-record-unreadable",
                f"draft {source} matches bundle {chosen[1]}, but unreadable author returns from "
                "another or unknown session cannot be excluded: "
                + ", ".join(bundle[1] for bundle in unreadable), draft=source, compared=named)
        if session is None:
            return ArtifactAuthor(
                "none", "author-session-uncontinuable",
                f"draft {source} was written by bundle {chosen[1]}, whose turn reported no "
                "resumable session", draft=source, bundle=chosen[1], compared=named)
        return ArtifactAuthor(
            "proved", "draft-matches-author-return",
            f"draft {source} matches the retained return of bundle {chosen[1]} (session {session})",
            draft=source, bundle=chosen[1], session=session, compared=named)
    if unreadable:
        return ArtifactAuthor(
            "unprovable", "author-record-unreadable",
            f"no readable author return matches draft {source}, and these returns cannot be read: "
            + ", ".join(bundle[1] for bundle in unreadable), draft=source, compared=named)
    if not compared:
        return ArtifactAuthor(
            "none", "no-author-bundle-for-draft",
            f"no launched author bundle in this term, holder and instalment retained a return "
            f"before draft {source}", draft=source)
    return ArtifactAuthor(
        "none", "draft-matches-no-author-return",
        f"draft {source} matches no retained author return, so it was edited or posted by hand; "
        "compared: " + ", ".join(compared), draft=source, compared=named)


def _later_than_revision_draft(state: WorkState, order: object, run: dict[str, object]) -> bool:
    """Recover an attempt first only when it is later than the draft under revision."""
    phase = state.artifact_phase or _artifact_phase(state)
    draft = phase.revision_draft
    posted = _aware_time(draft.timestamp) if draft is not None else None
    if posted is None:
        return True
    if (not run.get("completed_at") or run.get("launch_unresolved") or run.get("recovery_error")
            or run.get("cleanup_proven") is False):
        # A live or unresolved attempt returns to the holder rather than gaining a second writer.
        return True
    moment = _aware_time(run.get("completed_at")) or _aware_time(order)
    return moment is None or moment > posted


def _apply_artifact_invalids(state: WorkState, phase: ArtifactPhase) -> None:
    invalid_ids = {id(marker) for marker, _reason in phase.invalid_settlements}
    for marker, reason in phase.invalid_settlements:
        claim = marker.as_dict()
        claim["reason"] = reason
        state.invalid_marker_claims.append(claim)
    if state.validated_markers is not None:
        state.validated_markers = [
            marker for marker in state.validated_markers if id(marker) not in invalid_ids
        ]


def _artifact_source_problem(state: WorkState, stage: str) -> str | None:
    phase = state.artifact_phase or _artifact_phase(state)
    if stage == "artifact":
        return phase.prior_artifact_error if phase.latest_draft is None else None
    _brief, lane = _affirmed_review(state)
    if stage in {"build", "floor", "review-disposition"} and lane != ("ordinary", "mechanical"):
        return phase.source_error
    return None


def _marker_setting_source(marker: Marker) -> str:
    return marker.url or f"{marker.surface}:{marker.source_id or 'unknown'}"


def _aware_time(value: object) -> datetime | None:
    """Cross-record ordering needs a timezone, never the machine's local zone."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return moment.astimezone(timezone.utc) if moment.tzinfo is not None else None
    except ValueError:
        return None


def _governing_sources(state: WorkState) -> list[Marker]:
    brief, pair = _affirmed_review(state)
    if brief is None:
        return []
    sources = [brief]
    if pair != ("ordinary", "mechanical"):
        phase = state.artifact_phase or _artifact_phase(state)
        if phase.latest_settlement is not None:
            sources.append(phase.latest_settlement)
            if phase.settled_artifact is not None and phase.settled_artifact is not phase.latest_settlement:
                sources.append(phase.settled_artifact)
            sources.extend(phase.holder_readings)
    return sources


def _governing_identity(marker: Marker) -> dict[str, object]:
    return {
        "kind": marker.name, "surface": marker.surface, "source_id": marker.source_id,
        "timestamp": marker.timestamp,
        "body_sha256": hashlib.sha256(marker.body.encode("utf-8")).hexdigest(),
    }


def _prompt_composition(state: WorkState) -> dict[str, object]:
    # These identities come from the same frozen state as _stage_prompt, not a
    # later collection whose timestamps might precede this composition clock.
    sources = [_governing_identity(marker) for marker in _governing_sources(state)]
    return {"origin": "entrance", "composed_at": datetime.now(timezone.utc).isoformat(),
            "sources": sources}


def _composition_error(request: dict[str, object], record: Marker) -> str | None:
    evidence = request.get("prompt_composition")
    if not isinstance(evidence, dict):
        return "prompt composition evidence is missing"
    composed = _aware_time(evidence.get("composed_at"))
    launched = _aware_time(request.get("launched_at"))
    if composed is None or launched is None or composed > launched:
        return "prompt composition time is invalid or later than launcher request"
    if evidence.get("origin") not in {"entrance", "holder"}:
        return "prompt composition origin is unproved"
    try:
        prompt = Path(request["input"]).read_bytes()
        context_record = request.get("context")
        context = Path(context_record["path"]).read_bytes() if context_record else b""
    except (OSError, KeyError, TypeError, ValueError):
        return "retained composition input is missing or unreadable"
    if hashlib.sha256(prompt).hexdigest() != evidence.get("dispatch_sha256"):
        return "composition evidence differs from retained dispatch"
    effective = context + b"\n\n" + prompt if context else prompt
    controls = request.get("launch_controls")
    if controls is not None:
        # A Claude launch closes its effective input with the #887 notice.
        notice = controls.get("notice") if isinstance(controls, dict) else None
        if (not isinstance(notice, str)
                or hashlib.sha256(notice.encode("utf-8")).hexdigest() != controls.get("notice_sha256")):
            return "retained launch notice is missing or differs from its digest"
        effective += b"\n\n" + notice.encode("utf-8")
        # An author or builder launch then states its write bound (#906).
        bound = controls.get("write_bound_notice")
        if bound is not None or "write_bound_notice_sha256" in controls:
            if (not isinstance(bound, str) or hashlib.sha256(bound.encode("utf-8")).hexdigest()
                    != controls.get("write_bound_notice_sha256")):
                return "retained write-bound notice is missing or differs from its digest"
            effective += b"\n\n" + bound.encode("utf-8")
    github_notice = request.get("github_write_notice")
    if isinstance(github_notice, str):
        # A Codex or cloud launch appends its allowance last (a Claude one carries it inside the
        # write-bound notice), and the effective digest covers it.
        effective += b"\n\n" + github_notice.encode("utf-8")
    digest = hashlib.sha256(effective).hexdigest()
    if digest != request.get("effective_input_sha256") or digest != evidence.get("effective_input_sha256"):
        return "composition evidence differs from retained effective input"
    if evidence["origin"] == "entrance":
        sources = evidence.get("sources")
        if not isinstance(sources, list):
            return "frozen governing source identities are missing"
        if _governing_identity(record) not in sources:
            return "governing record was absent from the frozen prompt snapshot"
    return None


def _validate_builder_turn(state: WorkState, turn: tuple, *, include_released: bool = False) -> None:
    _order, path, request, run = turn
    work_recovery.validate_target(state, "build", request, path, include_released=include_released)
    requested = request.get("requested") or {}
    if (lifecycle.stopped(run) or run.get("outcome") not in SUCCESSFUL_BUNDLE_OUTCOMES
            or not any(attempt.get("launched") is True for attempt in run.get("attempts", [])
                       if isinstance(attempt, dict))):
        raise WorkError("builder attempt did not successfully return")
    if (run.get("recovery_error") or run.get("session_identity_error")
            or requested.get("vendor") not in {"codex", "claude"}
            or run.get("actual_vendor") != requested.get("vendor")):
        raise WorkError("builder delivery attribution is unproved")
    # A completed recipient can deliver its input without a resumable session.
    # Session-bearing successes still owe the existing identity consistency check.
    if run.get("outcome") != "success_uncontinuable":
        session = lifecycle.recovery_session(request, run)
        if not _session_shaped(session, request):
            raise WorkError("builder session identity is invalid")


def _first_build_never_launched(state: WorkState, turns: list[tuple]) -> bool:
    """A proved pre-spawn failure leaves no builder session to resume."""
    if state.pr is not None or any(marker.name == "builder-session" for marker in state.issue_markers):
        return False
    for _order, path, request, run in turns:
        attempts = run.get("attempts")
        requested = request.get("requested")
        if (request["stage"] != "build" or not isinstance(requested, dict) or requested.get("continuity") != "fresh"
                or not isinstance(attempts, list) or not attempts
                or any(not isinstance(attempt, dict) or attempt.get("launched") is not False for attempt in attempts)
                or run.get("outcome") not in {"error", "interrupted", "unavailable"}
                # Unavailable runtimes also prove no first recipient exists.
                # Keep restartable's identity, cleanup and liveness requirements;
                # this does not broaden its explicit replacement contract.
                or not work_recovery.restartable(request, {**run, "outcome": "error"})):
            return False
        try:
            work_recovery.validate_target(state, "build", request, path)
        except (WorkError, OSError, ValueError):
            return False
    return True


def _completed_non_delivery(request: dict, run: dict) -> bool:
    """A resolved failed turn neither delivers nor retracts prior delivery."""
    requested = request.get("requested")
    return (isinstance(requested, dict) and requested.get("vendor") in {"codex", "claude"}
            and run.get("actual_vendor") == requested["vendor"]
            and run.get("lifecycle") == "completed" and bool(run.get("completed_at"))
            and (run.get("outcome") in {"completed_no_output", "unavailable"}
                 or isinstance(run.get("attempts"), list) and bool(run["attempts"])
                 and all(isinstance(attempt, dict) and attempt.get("launched") is False
                         for attempt in run["attempts"]))
            and not lifecycle.stopped(run) and not run.get("recovery_error")
            and not run.get("session_identity_error"))


def _governing_terms_decision(state: WorkState) -> Decision | None:
    """An existing head cannot certify terms posted after its builder's input."""
    sources = _governing_sources(state)
    records_to_build = [marker for marker in sources if marker.name == "affirmed-brief"
                        or marker.name == "holder-reading" and marker.attributes["result"] == "amended"]
    if not records_to_build:
        return None
    record = max(records_to_build, key=_source_order)
    identity = (f"{record.name} {record.surface}:{record.source_id or 'unknown'}"
                f" ({record.url or 'URL unavailable'}) at {record.timestamp or 'timestamp unavailable'}")
    try:
        builder_route = _route(state)["name"] == "builder"
    except WorkError:
        builder_route = False  # an unreadable route is refused by every stage that reads it
    if builder_route:
        # A stretch proves delivery of the brief and plan its handoff block names; a resume copies its launch's.
        brief, lane = _affirmed_review(state)
        try:
            # The mechanical lane hands off the brief alone, so its block names no plan.
            plan = None if lane == ("ordinary", "mechanical") else _settled_artifact_text(state, "plan-unsettled")[1]
        except BuilderRefused:
            plan = ""  # no settled plan, so no block names it
        if any((request.get("handoff") or {}).get("brief_comment") == brief.source_id
               and (request.get("handoff") or {}).get("artifact_comment") == plan
               for request in _term_stretches(state)):
            return None
        return Decision("handoff", False, None, "governing-record-not-handed",
                        f"Governing record {identity}; no stretch of this term was handed the current brief "
                        "and plan. Run handoff to hand them to the builder.", status="holder-owned")
    released_pr = False

    def result(proved_stale: bool, evidence: str) -> Decision:
        next_step = "continuing downstream" if state.pr is not None else "opening the pull request"
        dispatch = proved_stale and not released_pr
        remedy = ("Run adopt for the implementation tree, then run build on the resumed builder"
                  if released_pr else "Run build on the resumed builder")
        return Decision(
            "build", dispatch, "resume",
            "governing-record-not-built" if proved_stale else "governing-record-comparison-unproved",
            f"Governing record {identity}; {evidence}. {remedy} "
            f"to implement the current terms before {next_step}.",
            status="runnable" if dispatch else "holder-owned",
        )

    try:
        registered = _change_rows(state.repo, state.issue_number, state.instalment, active_only=True)
        if not registered and state.pr is None:
            return None  # Released history does not create a current builder obligation.
        released_pr = not registered and state.pr is not None
        if state.instalment is None and len(registered) > 1:
            return Decision(
                "implementation-scope", False, None, "implementation-instalment-required",
                f"Governing record {identity}; multiple active implementation registrations "
                "need holder scope. Run the entrance with --instalment before selecting a builder.",
                status="holder-owned",
            )
        turns = (work_recovery.launches(state, "build", include_released=True) if released_pr
                 else work_recovery.launches(state, "build"))
    except (WorkError, OSError, ValueError) as exc:
        return result(False, f"builder discovery is unproved: {exc}")
    if not turns:
        if released_pr:
            return None  # No retained delivery evidence adds no obligation to the open PR.
        if (state.pr is None
                and not any(marker.name == "builder-session" for marker in state.issue_markers)):
            return None  # The first build retains its fresh route.
        return result(False, "no relevant builder bundle proves the prompt boundary")
    if _first_build_never_launched(state, turns):
        return None  # Retry the first builder in its existing registered tree.
    turns = list(turns)
    if lifecycle.stopped(turns[-1][3]):
        if released_pr:
            return result(False, f"builder bundle {turns[-1][1]} is stopped or unresolved")
        recovery = work_recovery.recommend(state, Decision("build", True, "resume", "builder-recovery"))
        try:
            detail = json.loads(recovery.detail or "")
        except ValueError:
            detail = None
        return replace(recovery, detail=(json.dumps({**detail, "governing_record": identity}, ensure_ascii=True)
                                         if isinstance(detail, dict) else
                                         f"{recovery.detail}; governing record {identity}; delivery waits for recovery"))
    while turns and _completed_non_delivery(turns[-1][2], turns[-1][3]):
        _order, path, request, _run = turns[-1]
        try:
            work_recovery.validate_target(state, "build", request, path, include_released=released_pr)
        except (WorkError, OSError, ValueError) as exc:
            return result(False, f"failed builder bundle {path} has unproved attribution: {exc}")
        turns.pop()
    if not turns:
        return result(False, "no successful builder turn proves delivery of the governing record")
    latest = turns[-1]
    if len(turns) > 1 and turns[-2][0] == latest[0]:
        return result(False, f"latest builder attempts have ambiguous launch order: {turns[-2][1]}, {latest[1]}")
    # A newer unfinished attempt stays visible even if an older turn is green.
    try:
        _validate_builder_turn(state, latest, include_released=released_pr)
    except (WorkError, ValueError, OSError) as exc:
        return result(False, f"builder bundle {latest[1]} is unproved: {exc}")
    # Floor prompts ask for a command result, not implementation. Retain their
    # lineage/recovery evidence above, but only build or repair can clear terms.
    implementing = [turn for turn in turns if turn[2]["stage"] in {"build", "review-disposition"}
                    and turn[3].get("outcome") in SUCCESSFUL_BUNDLE_OUTCOMES]
    if not implementing:
        return result(True, f"bundle {latest[1]} is a floor turn, not a build or repair turn")
    selected = implementing[-1]
    if len(implementing) > 1 and implementing[-2][0] == selected[0]:
        return result(False, f"build/repair launch order is ambiguous: {implementing[-2][1]}, {selected[1]}")
    _order, path, request, run = selected
    try:
        if selected != latest:
            _validate_builder_turn(state, selected, include_released=released_pr)
    except (WorkError, ValueError, OSError) as exc:
        return result(False, f"builder bundle {path} is unproved: {exc}")
    record_time = _aware_time(record.timestamp)
    if record_time is None:
        return result(False, f"record has no timezone-aware timestamp; builder bundle {path}")
    # The old launcher boundary is later than composition, so it proves only
    # staleness. Neither a late launch nor a completion can establish freshness.
    launch_time = _aware_time(request.get("launched_at"))
    if launch_time is not None and launch_time < record_time:
        return result(True, f"build/repair bundle {path} launched at {request['launched_at']} before the record")
    error = _composition_error(request, record)
    if error is not None:
        # Absence from the frozen entrance snapshot proves non-delivery.
        stale = error == "governing record was absent from the frozen prompt snapshot"
        return result(stale, f"build/repair bundle {path}: {error}")
    composed = _aware_time(request["prompt_composition"]["composed_at"])
    if composed < record_time:
        return result(True, f"build/repair bundle {path} composed at {composed.isoformat()} before the record")
    if composed == record_time:
        return result(False, f"build/repair bundle {path} and record timestamps coincide; ordering is unproved")
    if state.pr is None:
        return Decision("open-pull-request", False, None, "builder-returned-without-pull-request",
                        "Open the implementing pull request from the registered implementation branch.")
    return None


def _launch_settings(state: WorkState, role: str, vendor: str,
                     classification: str | None = None, *,
                     bridge: setting_resolution.Bridge | None = None) -> LaunchSettings:
    if role not in MODEL_OVERRIDE_ROLES:
        raise WorkError(f"unknown launch role: {role}")
    if vendor == "codex":
        if role in {"artifact_author", "implementer"}:
            model, effort = dispatch_implementer.PROFILES[role][vendor]
            model_source = effort_source = "dispatch_implementer default"
        else:
            model = dispatch_seat.DEFAULT_MODELS["codex"]
            effort = dispatch_seat.DEFAULT_CODEX_EFFORT
            model_source = effort_source = "dispatch_seat default"
    elif vendor == "claude":
        if role in {"artifact_author", "implementer"}:
            model, effort = dispatch_implementer.PROFILES[role][vendor]
            model_source = effort_source = "dispatch_implementer default"
        else:
            if classification not in records.CLASSIFICATIONS:
                raise WorkError("Claude seat settings require a judgment classification")
            model = dispatch_seat.DEFAULT_MODELS["claude"]
            model_source = "dispatch_seat default"
            if role == "use-consumer":
                effort = "max"
                effort_source = "work entrance use-consumer default"
            else:
                effort = dispatch_seat.CLAUDE_EFFORTS[classification]
                effort_source = "classification mapping"
    else:
        raise WorkError(f"unknown launch vendor: {vendor}")
    explicit_model = explicit_effort = explicit_source = None
    override = next((marker for marker in reversed(state.issue_markers)
                     if marker.name == "model-override"), None)
    if override is not None:
        value = override.attributes.get(MODEL_OVERRIDE_ROLES[role])
        if value:
            selected_vendor, selected_model, selected_effort = value.split(":")
            if selected_vendor == vendor:
                explicit_model = selected_model
                explicit_effort = selected_effort
                explicit_source = _marker_setting_source(override)
    return setting_resolution.resolve(
        MODEL_OVERRIDE_ROLES[role], vendor, model, effort, model_source, effort_source,
        bridge=bridge if bridge is not None else setting_resolution.read_bridge(),
        explicit_model=explicit_model, explicit_effort=explicit_effort,
        explicit_model_source=explicit_source, explicit_effort_source=explicit_source,
    )


def _implementer_vendor(state: WorkState, role: str, *,
                        setting_path: Path | None = None) -> tuple[str, str, bool, str, str]:
    """Resolve one fresh choice, validating the machine file even under an override."""
    try:
        machine_vendor, machine_source = dispatch_implementer.read_machine_vendor(setting_path)
    except dispatch_implementer.ImplementerError as exc:
        raise WorkError(str(exc)) from exc
    override = next((marker for marker in reversed(state.issue_markers)
                     if marker.name == "model-override"), None)
    value = override.attributes.get(MODEL_OVERRIDE_ROLES[role]) if override else None
    if value:
        return (value.split(":", 1)[0],
                f"model-override {role}: {_marker_setting_source(override)}", True,
                machine_vendor, machine_source)
    return machine_vendor, machine_source, False, machine_vendor, machine_source


def _handover_path(state: WorkState, role: str, root: Path, branch: str | None) -> Path:
    identity = json.dumps({
        "work": f"{state.repo}#{state.issue_number}", "role": role,
        "root": str(root.resolve()), "branch": branch,
        "pull_request": state.pr.get("number") if state.pr else None,
    }, ensure_ascii=True, sort_keys=True).encode("ascii")
    store = state.record_root or records.default_record_root()
    return store.expanduser().resolve() / "handovers" / (hashlib.sha256(identity).hexdigest() + ".json")


def _settled_draft_explanation(phase: ArtifactPhase) -> str | None:
    artifact = phase.settled_artifact
    settlement = phase.latest_settlement
    if artifact is None or artifact.attributes.get("status") != "draft" or settlement is None:
        return None
    return (
        "The text below is the draft comment that settlement "
        f"{_marker_setting_source(settlement)} (route={settlement.attributes['route']}) "
        f"settles, verified against its draft_sha256={settlement.attributes['draft_sha256']}, "
        "so its status=draft marker is expected."
    )


def _handover_context(state: WorkState, source: ResumeSource, root: Path,
                      branch: str | None) -> bytes:
    """Keep the handover's source record and live tree evidence separate from dispatch bytes."""
    if state.validated_markers is None:
        validate_marker_claims(state)
    source_stage = str(source.request.get("stage"))
    problem = _artifact_source_problem(state, source_stage)
    if problem:
        raise WorkError(problem)
    revision, status = _git_snapshot(root)
    if not revision:
        raise WorkError("handover requires a readable implementation revision")
    brief, _lane = _affirmed_review(state)
    if brief is None:
        raise WorkError("handover requires the affirmed implementation brief")
    phase = state.artifact_phase or _artifact_phase(state)
    artifact = (
        phase.latest_draft or phase.prior_artifact
        if source_stage == "artifact" else phase.settled_artifact
    )
    if source.request.get("stage") == "artifact" and artifact is None:
        raise WorkError("artifact handover requires the artifact under revision")
    source_request = source.request.get("requested")
    facts = {
        "handover": "codex-to-claude", "source_bundle": source.path,
        "source_dispatch": source.request.get("dispatch_id"),
        "source_session": source.session, "source_vendor": "codex",
        "root": str(root.resolve()), "branch": branch,
        "revision": revision, "status": status,
        "source_request": source_request,
        "pull_request": state.pr.get("number") if state.pr else None,
        "affirmed_brief": {"source": _marker_setting_source(brief), "text": brief.body},
        "artifact": (
            {"source": _marker_setting_source(artifact), "text": artifact.body}
            if artifact else None
        ),
        "artifact_settlement": (
            {"source": _marker_setting_source(phase.latest_settlement),
             "route": phase.latest_settlement.attributes["route"]}
            if phase.latest_settlement and source_stage != "artifact" else None
        ),
        "holder_readings": [
            {"source": _marker_setting_source(reading), "text": reading.body}
            for reading in (phase.prior_holder_readings if source_stage == "artifact"
                            and phase.latest_draft is None else
                            () if source_stage == "artifact" else phase.holder_readings)
        ],
        "issue_records": [
            {"id": row.get("id"), "body": row.get("body"), "url": row.get("html_url")}
            for row in state.issue_comments if isinstance(row.get("body"), str)
        ],
    }
    unstaged = _git(["diff", "--binary"], root)
    staged = _git(["diff", "--cached", "--binary"], root)
    if unstaged.returncode or staged.returncode:
        raise WorkError("handover cannot read uncommitted implementation diff")
    facts["unstaged_diff"] = unstaged.stdout.decode("utf-8", errors="backslashreplace")
    facts["staged_diff"] = staged.stdout.decode("utf-8", errors="backslashreplace")
    if state.pr is not None:
        base = state.pr.get("base")
        base_sha = base.get("sha") if isinstance(base, dict) else None
        if not isinstance(base_sha, str) or not HEAD_SHA.fullmatch(base_sha):
            raise WorkError("handover requires the implementing pull request base revision")
        diff = _git(["diff", "--binary", f"{base_sha}...HEAD"], root)
        if diff.returncode:
            raise WorkError("handover cannot read the current pull request diff")
        facts["pull_request_diff"] = diff.stdout.decode("utf-8", errors="backslashreplace")
    findings = [
        {"id": row.get("id"), "body": row.get("body"), "url": row.get("html_url")}
        for rows in (state.reviews, state.review_comments, state.pr_comments)
        for row in rows if isinstance(row.get("body"), str) and row.get("body")
    ]
    facts["findings"] = findings
    draft_explanation = _settled_draft_explanation(phase) if source_stage != "artifact" else None
    return (
        "Implementer handover. Continue exactly the named stage. Preserve uncommitted work; "
        "do not reset the tree. The exact affirmed brief and artifact follow in the dispatch."
        + (" " + draft_explanation if draft_explanation else "") + "\n"
        + json.dumps(facts, ensure_ascii=True, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")


def _handover_attempts(path: Path, source: ResumeSource,
                       session: str) -> list[tuple[Path, dict[str, object],
                                                   dict[str, object] | None]]:
    attempts = []
    # Its directory is the dispatch store's root, which the run's index already holds.
    index = lifecycle.store_index(path.parent.parent)
    try:
        if index is None:
            requests = ((request_path, _json_object(request_path))
                        for request_path in path.parent.parent.rglob("*.request.json"))
            read_run = _json_object
        else:
            requests = ((request_path, value) for request_path, _raw, value in index.requests(
                where=lambda value: isinstance(value, dict) and isinstance(value.get("handover"), dict)))

            def read_run(run_path):
                value = index.run(run_path)[1]
                return value if isinstance(value, dict) else None
        for request_path, request in requests:
            handover = request.get("handover") if request else None
            if not isinstance(handover, dict):
                continue
            if (handover.get("state") != str(path)
                    or handover.get("from_bundle") != source.path
                    or handover.get("replacement_session") != session):
                continue
            source_stage = source.request.get("stage")
            allowed_stages = RESUME_SOURCE_STAGES.get(
                source_stage, frozenset({source_stage})
            )
            requested = request.get("requested")
            if (request.get("schema_version") != records.SCHEMA_VERSION
                    or request.get("work") != source.request.get("work")
                    or request.get("stage") not in allowed_stages
                    or not isinstance(requested, dict)
                    or requested.get("vendor") != "claude"
                    or handover.get("phase") not in {"fresh", "resume"}):
                raise WorkError(f"handover attempt bundle is inconsistent: {request_path}")
            run_path = request_path.with_name(
                request_path.name.removesuffix(".request.json") + ".run.json"
            )
            attempts.append((request_path, request, read_run(run_path)))
    except OSError as exc:
        raise WorkError(f"cannot inspect handover dispatch bundles below {path.parent.parent}") from exc
    return sorted(attempts, key=lambda item: (str(item[1].get("started_at") or ""), str(item[0])))


def _reserve_handover(path: Path, source: ResumeSource, trigger: str, *,
                      recovery_session: str | None = None) -> tuple[dict[str, object], bool,
                                                                     str | None]:
    if recovery_session is not None and not path.is_file():
        raise WorkError(f"no recorded handover at {path} to recover")
    record = {
        "schema_version": 1, "from_vendor": "codex", "to_vendor": "claude",
        "from_session": source.session, "from_bundle": source.path,
        "trigger": trigger, "replacement_session": str(uuid.uuid4()),
        "phase": "reserved",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as stream:
            stream.write(records.json_bytes(record))
            stream.flush()
            os.fsync(stream.fileno())
        return record, True, None
    except FileExistsError:
        return _inspect_handover(path, source, recovery_session=recovery_session)


def _inspect_handover(path: Path, source: ResumeSource, *,
                      recovery_session: str | None = None) -> tuple[dict[str, object], bool, str | None]:
    """Inspect a reservation and native results without allocating or writing."""
    value = _json_object(path)
    if (value is None or value.get("schema_version") != 1
            or value.get("from_bundle") != source.path
            or value.get("from_session") != source.session
            or value.get("to_vendor") != "claude"
            or not isinstance(value.get("replacement_session"), str)
            or SESSION_ID.fullmatch(value["replacement_session"]) is None):
        raise WorkError(f"handover reservation is unresolved: {path}")
    session = value["replacement_session"]
    if recovery_session is not None and recovery_session != session:
        raise WorkError(
            f"handover {path} reserves Claude session {session}; "
            f"--handover-recovery-session must name that exact session"
        )
    if value.get("phase") == "completed":
        if recovery_session is not None:
            raise WorkError(f"handover {path} is complete; omit recovery for session {session}")
        return value, False, None
    attempts = _handover_attempts(path, source, session)
    attempt_path, request, _run = attempts[-1] if attempts else (None, None, None)
    retry_of = request.get("dispatch_id") if request else None
    bundle = str(attempt_path) if attempt_path else f"missing (predecessor {source.path})"
    proved_session = False
    possible_launch = value.get("phase") != "reserved" and not attempts
    for request_path, attempt_request, run in attempts:
        rows = run.get("attempts") if run else None
        row = rows[0] if isinstance(rows, list) and len(rows) == 1 else None
        launched = row.get("launched") if isinstance(row, dict) else None
        observed = row.get("observed") if isinstance(row, dict) else None
        session_id = observed.get("session_id") if isinstance(observed, dict) else None
        session_source = (observed.get("session_id_source")
                          if isinstance(observed, dict) else None)
        proved_run = (
            run is not None and run.get("schema_version") == records.SCHEMA_VERSION
            and run.get("actual_vendor") == "claude"
            and (run.get("request") is None
                 or run.get("request") == str(request_path))
            and isinstance(row, dict) and row.get("vendor") == "claude"
            and isinstance(launched, bool)
        )
        if (proved_run and launched is True and session_id == session
                and session_source == "claude JSON result.session_id"):
            proved_session = True
        elif proved_run and launched is False and session_id is None:
            continue
        elif (run is None and value.get("phase") == "reserved"
              and attempt_request["handover"]["phase"] == "fresh"):
            continue
        else:
            possible_launch = True
            bundle = str(request_path)
    if proved_session:
        return value, False, retry_of if isinstance(retry_of, str) else None
    if not possible_launch:
        if recovery_session is not None:
            raise WorkError(
                f"handover {path} has no launched session; omit recovery for {session}"
            )
        return value, True, retry_of if isinstance(retry_of, str) else None
    if recovery_session is not None:
        return value, False, retry_of if isinstance(retry_of, str) else None
    raise WorkError(
        f"handover {path} is {value.get('phase') or 'unrecorded'}; "
        f"bundle {bundle}; reserved Claude session {session} has no proved "
        "native session result. Inspect Claude's saved session for that UUID; "
        f"if it exists, rerun this stage with --handover-recovery-session {session} "
        "to resume it. If it does not exist, return the unresolved bundle "
        "and UUID to the owner; do not start a new session."
    )

def _runtime_argument(vendor: str, explicit: Path | None = None) -> list[str]:
    try:
        path = vendor_cli.resolve_executable_path(
            vendor, str(explicit) if explicit is not None else None,
        )
    except vendor_cli.CliError as exc:
        if explicit is not None:
            raise WorkError(str(exc)) from exc
        return [f"--{vendor}-unavailable-reason", str(exc)]
    return [f"--{vendor}", str(path)]


def _selected_runtime_argument(vendor: str, explicit: Path | None) -> list[str]:
    return _runtime_argument(vendor, explicit) if explicit is not None else _runtime_argument(vendor)


def _setting_arguments(vendor: str, settings: LaunchSettings) -> list[str]:
    return [
        f"--{vendor}-model", settings.model,
        f"--{vendor}-effort", settings.effort,
        f"--{vendor}-model-source", settings.model_source,
        f"--{vendor}-effort-source", settings.effort_source,
    ]


def _seat_launch_arguments(state: WorkState, role: str, classification: str, *,
                           claude_path: Path | None = None,
                           codex_path: Path | None = None,
                           plan: dict[str, object] | None = None) -> list[str]:
    arguments: list[str] = ["--role", MODEL_OVERRIDE_ROLES[role]]
    bridge = setting_resolution.read_bridge() if plan is None else None
    explicit_paths = {"claude": claude_path, "codex": codex_path}
    for vendor in dispatch_seat.VENDORS:
        if plan is None:
            settings = _launch_settings(state, role, vendor, classification, bridge=bridge)
        else:
            row = plan["vendors"][vendor]
            settings = LaunchSettings(row["model"], row["effort"],
                                      row["sources"]["model"], row["sources"]["effort"])
        arguments.extend(_setting_arguments(vendor, settings))
        arguments.extend(_selected_runtime_argument(vendor, explicit_paths[vendor]))
    return arguments


def _use_rules(value: object, source: str) -> dict[str, object]:
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise WorkError(f"use rules must be a schema-version-1 object: {source}")
    rules = value.get("rules")
    if not isinstance(rules, list) or not rules:
        raise WorkError("use rules must contain a nonempty rules list")
    for rule in rules:
        if not isinstance(rule, dict) or not isinstance(rule.get("include"), list) or not isinstance(rule.get("exclude"), list):
            raise WorkError("each use rule must carry include and exclude lists")
    try:
        version_policy.declaration(value)
    except ValueError as exc:
        raise WorkError(f"invalid use-policy version declaration: {exc}") from exc
    try:
        raw_output.declaration(value, source)
    except ValueError as exc:
        raise WorkError(str(exc)) from exc
    return value


def _use_rules_bytes(content: bytes, source: str) -> dict[str, object]:
    try:
        value = json.loads(content)
    except (UnicodeError, ValueError) as exc:
        raise WorkError(f"cannot read use rules: {source}") from exc
    return _use_rules(value, source)


def load_use_rules(path: Path) -> dict[str, object]:
    try:
        return _use_rules_bytes(path.read_bytes(), str(path))
    except OSError as exc:
        raise WorkError(f"cannot read use rules: {path}") from exc


def use_required(paths: list[str], rules: dict[str, object]) -> bool:
    normalized = [path.replace("\\", "/") for path in paths]
    for rule in rules["rules"]:
        includes = rule["include"]
        excludes = rule["exclude"]
        for path in normalized:
            if any(fnmatch.fnmatchcase(path, pattern) for pattern in includes) and not any(
                fnmatch.fnmatchcase(path, pattern) for pattern in excludes
            ):
                return True
    return False


def _affirmed_review(state: WorkState) -> tuple[Marker | None, tuple[str, str] | None]:
    affirmed = [marker for marker in state.issue_markers if marker.name == "affirmed-brief"]
    marker = affirmed[-1] if affirmed else None
    return marker, review_lane(marker.body) if marker is not None else None


def effective_policy(state: WorkState, rules: dict[str, object]) -> EffectivePolicy:
    """Return the brief-authorized lane and the one effective use classification."""
    affirmed, pair = _affirmed_review(state)
    path_requires_use = use_required(state.changed_paths, rules)
    mechanical = pair == ("ordinary", "mechanical")
    return EffectivePolicy(
        risk=pair[0] if pair else None,
        lane=pair[1] if pair else None,
        mechanical=mechanical,
        path_requires_use=path_requires_use,
        use_required=path_requires_use and not mechanical,
        use_reason=MECHANICAL_USE_REASON if mechanical else PATH_NO_USE_REASON,
        affirmed=affirmed,
    )


def _public_marker_valid(state: WorkState, marker: Marker) -> bool:
    contract = MARKER_CONTRACTS.get(marker.name)
    return bool(
        contract is not None
        and marker.author.lower() in state.config.marker_producers
        and marker.surface in contract["surfaces"]
        and _attribute_error(marker) is None
        and _marker_value_error(marker) is None
    )


def _ancestor_application(transport: GitHubREST, state: WorkState, ancestor: str,
                          head: str, rules: dict[str, object]) -> dict[str, object]:
    inventory_problems = [item["message"] for item in state.collection_diagnostics
                          if item.get("code") in {"changed-file-count-unavailable", "changed-files-incomplete"}]
    if inventory_problems:
        raise WorkError("current pull-request changed paths are unavailable: " + "; ".join(inventory_problems))
    facts = state.synchronization or {}
    base = facts.get("base") or (state.pr or {}).get("base") or {}
    revision = base.get("sha")
    if not isinstance(revision, str) or HEAD_SHA.fullmatch(revision) is None:
        return {"applicable": False, "reason": "observed base tip is unavailable"}
    return use_history.application(transport, state.repo, ancestor, head, revision,
                                   rules, use_required, state.changed_paths)


def prepare_use_evidence(state: WorkState, transport: GitHubREST,
                         rules: dict[str, object]) -> None:
    """Resolve current or lawful ancestor use evidence without mutating GitHub."""
    validate_marker_claims(state)
    state.applicable_use = None
    state.use_application = None
    head = _head_sha(state)
    if head is None or not effective_policy(state, rules).use_required:
        return
    try:
        builder_route = _route(state)["name"] == "builder"
    except WorkError:
        builder_route = False  # the decision reports the unreadable route; the relay's evidence is read here
    if builder_route:
        _prepare_builder_use(state, transport, rules, head)
        return
    candidates = [
        marker for marker in _state_markers(state)
        if marker.name == "use" and _public_marker_valid(state, marker)
        and marker.attributes.get("status") == "pass"
        and marker.attributes.get("changed") == "false"
    ]
    indexed = list(enumerate(candidates))
    indexed.sort(key=lambda item: (
        item[1].attributes.get("head") == head, _marker_recency(item[1], item[0])
    ), reverse=True)
    for _position, marker in indexed:
        evidence_head = marker.attributes.get("head")
        if evidence_head == head:
            state.applicable_use = marker
            state.use_application = {
                "applicability": "current-head", "evidence_head": head,
                "intervening_commits": [], "reason": "use evidence names the current head",
                "lawful": marker in state.markers,
            }
            return
        try:
            application = _ancestor_application(
                transport, state, str(evidence_head), head, rules
            )
        except (KeyError, TypeError, OSError, UnicodeError, ValueError, WorkError) as exc:
            state.collection_diagnostics.append({
                "code": "use-history-unavailable",
                "message": f"cannot establish use ancestry from {evidence_head}: {exc}",
                "source": _marker_source(state, marker),
            })
            continue
        if application.get("applicable"):
            state.applicable_use = marker
            state.use_application = {
                "applicability": "ancestor", "evidence_head": evidence_head,
                **application, "lawful": marker in state.markers,
            }
            return
        state.use_application = {**application, "applicability": "missing", "lawful": False}
        state.collection_diagnostics.append({
            "code": "use-evidence-stale",
            "message": str(application.get("reason") or "use evidence is not applicable"),
            "source": _marker_source(state, marker),
        })


def _builder_use_reports(state: WorkState) -> list[dict[str, object]]:
    """The builder's counting composed use reports whose seat succeeded, newest first."""
    try:
        checks = builder_checks(state) or {}
    except (OSError, ValueError, WorkError):
        return []  # an accounting that can't be made proves no use
    return [entry for entry in reversed(checks.get("check_reports", [])) if entry.get("counts")
            and entry.get("stage") == "use" and entry.get("outcome") == "success"]


def _prepare_builder_use(state: WorkState, transport: GitHubREST, rules: dict[str, object], head: str) -> None:
    """On the builder route, the use evidence is a counting composed use report at the head or a lawful ancestor.

    Design: lib/DESIGN.md#the-builder-route
    """
    for entry in _builder_use_reports(state):
        evidence_head = entry.get("head")
        if evidence_head == head:
            state.use_application = {"applicability": "current-head", "evidence_head": head,
                                     "intervening_commits": [], "report": entry.get("comment"),
                                     "reason": "use report names the current head", "lawful": True}
            return
        try:
            application = _ancestor_application(transport, state, str(evidence_head), head, rules)
        except (KeyError, TypeError, OSError, UnicodeError, ValueError, WorkError) as exc:
            state.collection_diagnostics.append({
                "code": "use-history-unavailable",
                "message": f"cannot establish use ancestry from {evidence_head}: {exc}",
                "source": {"kind": "issue-comment", "id": entry.get("comment")},
            })
            continue
        if application.get("applicable"):
            state.use_application = {"applicability": "ancestor", "evidence_head": evidence_head,
                                     **application, "report": entry.get("comment"), "lawful": True}
            return


def _builder_use_counts(state: WorkState, sha: str) -> bool:
    """Whether a counting composed use report stands at this head, or at an ancestor the use rules accepted."""
    application = state.use_application or {}
    if application.get("report") is not None and application.get("lawful"):
        return True
    return any(entry.get("head") == sha for entry in _builder_use_reports(state))


def _check_workflow_identity(check: dict[str, object]) -> object:
    run = check.get("workflow_run")
    workflow_id = run.get("workflow_id") if isinstance(run, dict) else None
    if workflow_id is not None:
        return workflow_id
    run_id = _action_run_id(check)
    if run_id is not None:
        # Without workflow metadata, keep distinct runs distinct rather than let one
        # same-name producer mask another. The collection diagnostic explains why
        # genuine reruns could not be collapsed to their shared workflow.
        return f"unresolved-run-{run_id}"
    app = check.get("app")
    app_identity = app.get("id") if isinstance(app, dict) else None
    return app_identity or "unknown-producer"


def _check_group(check: dict[str, object]) -> tuple[str, str]:
    return str(check.get("name") or ""), str(_check_workflow_identity(check))


def _gate_requirement(state: WorkState) -> dict[str, object]:
    if state.required_gate is not None:
        return state.required_gate
    return _unidentified_gate(
        _gate_base(state.pr)[0] if state.pr is not None else None,
        "required-workflow rules were not collected",
    )


def _check_matches_gate_source(check: dict[str, object],
                               source: dict[str, object]) -> bool:
    provenance = check.get("workflow_source")
    repository = provenance.get("repository") if isinstance(provenance, dict) else None
    path = provenance.get("path") if isinstance(provenance, dict) else None
    required_repository = source.get("repository")
    required_path = source.get("path")
    return (
        isinstance(repository, str)
        and isinstance(required_repository, str)
        and repository.casefold() == required_repository.casefold()
        and isinstance(path, str)
        and isinstance(required_path, str)
        and path == required_path
    )


def _matched_gate_checks(state: WorkState) -> list[dict[str, object]]:
    requirement = _gate_requirement(state)
    sources = requirement.get("sources")
    if requirement.get("status") != "identified" or not isinstance(sources, list):
        return []
    return [
        check for check in latest_checks(state)
        if any(isinstance(source, dict) and _check_matches_gate_source(check, source)
               for source in sources)
    ]


def latest_checks(state: WorkState) -> list[dict[str, object]]:
    selected: dict[tuple[str, str], dict[str, object]] = {}
    for check in state.checks:
        group = _check_group(check)
        identity = check.get("id")
        numeric_identity = identity if isinstance(identity, int) else -1
        key = (str(check.get("started_at") or ""), numeric_identity)
        current = selected.get(group)
        if current is None:
            selected[group] = check
            continue
        current_id = current.get("id")
        current_key = (
            str(current.get("started_at") or ""),
            current_id if isinstance(current_id, int) else -1,
        )
        if key > current_key:
            selected[group] = check
    return [selected[group] for group in sorted(selected)]


def _floor_base_tip(transport: GitHubREST, pr: dict[str, object]) -> tuple[dict, str]:
    base, problem = _gate_base(pr)
    if base is None:
        raise WorkError(problem or "floor base is unavailable")
    ref = urllib.parse.quote(str(base["ref"]), safe="")
    endpoint = f"repos/{base['repository']}/git/ref/heads/{ref}"
    value = _dict(transport.get(endpoint), endpoint)
    tip = _dict(value.get("object"), "floor base ref").get("sha")
    if not isinstance(tip, str) or HEAD_SHA.fullmatch(tip) is None:
        raise WorkError("floor base tip has no full revision")
    return {**base, "sha": tip}, endpoint


def _floor_blob(transport: GitHubREST, repository: str, tip: str) -> bytes | None:
    path = "/".join((".github", "change-proof.json"))
    endpoint = f"repos/{repository}/contents/{path}?ref={tip}"
    try:
        value = _dict(transport.get(endpoint), endpoint)
    except WorkError as exc:
        if "404" not in str(exc):
            raise
        # A hidden permissions failure is not a confirmed absent declaration.
        tree_sha = tip
        segments = path.split("/")
        for index, segment in enumerate(segments):
            tree_endpoint = f"repos/{repository}/git/trees/{tree_sha}"
            tree = _dict(transport.get(tree_endpoint), tree_endpoint)
            if tree.get("truncated") is not False:
                raise WorkError("base policy absence cannot be proved by an incomplete tree") from exc
            entries = [entry for entry in _list(tree.get("tree"), tree_endpoint)
                       if entry.get("path") == segment]
            if not entries:
                return None
            if len(entries) != 1:
                raise WorkError("base policy path has ambiguous tree entries") from exc
            entry = entries[0]
            if index == len(segments) - 1:
                raise WorkError("base policy exists but could not be read") from exc
            if entry.get("type") in {"blob", "commit"}:
                return None
            sha = entry.get("sha")
            if entry.get("type") != "tree" or not isinstance(sha, str) or HEAD_SHA.fullmatch(sha) is None:
                raise WorkError("base policy path has an unreadable tree identity") from exc
            tree_sha = sha
    if value.get("type") != "file" or value.get("encoding") != "base64":
        raise WorkError("base floor policy is not a readable Git blob")
    content = value.get("content")
    if not isinstance(content, str):
        raise WorkError("base floor policy has no blob bytes")
    try:
        blob = base64.b64decode("".join(content.split()), validate=True)
    except ValueError as exc:
        raise WorkError("base floor policy has invalid blob bytes") from exc
    return blob


def collect_floor(state: WorkState, transport: GitHubREST, *,
                  observed_at: datetime | None = None) -> None:
    """Retain base authority and one public selection for every entrance consumer."""
    head = _head_sha(state)
    report = {"base": None, "policy": None, "policy_status": "unreadable", "declaration": None,
              "head": head, "outcome": "unverifiable", "checks": [],
              "executions": [], "excluded": [], "limitations": [],
              "observed_at": (observed_at or datetime.now(timezone.utc)).isoformat()}
    state.floor_public = report
    state.floor_policy_bytes = None
    try:
        if state.pr is None or head is None:
            raise WorkError("floor requires a pull request and full head")
        base, endpoint = _floor_base_tip(transport, state.pr)
        report["base"] = base
        blob = _floor_blob(transport, base["repository"], base["sha"])
        state.floor_policy_bytes = blob
        report["policy_status"] = "absent" if blob is None else "read"
        report["policy"] = None if blob is None else {
            "repository": base["repository"], "path": "/".join((".github", "change-proof.json")),
            "revision": base["sha"], "sha256": hashlib.sha256(blob).hexdigest(),
        }
        policy = {} if blob is None else json.loads(blob)
        if not isinstance(policy, dict) or blob is not None and policy.get("schema_version") != 1:
            raise WorkError("base floor policy must be a schema-version-1 object")
        declaration = ci_floor.declaration(policy)
        report["declaration"] = declaration
        if declaration["jobs"]:
            gates = [check for check in _matched_gate_checks(state) if ci_floor._is_proof_job(check)]
            selection = ci_floor.collect(
                transport, state.repo, head, declaration, None, None,
                observed_at or datetime.fromisoformat(report["observed_at"]),
                gate_run_ids=frozenset(_action_run_id(check) for check in gates),
            )
            report.update(outcome=selection.outcome, checks=selection.checks,
                          executions=selection.executions, excluded=selection.excluded,
                          limitations=[finding.requirement for finding in selection.findings])
            for execution in report["executions"]:
                execution["head"] = head
                execution["url"] = (f"https://github.com/{state.repo}/actions/runs/{execution['run_id']}"
                                    if execution["run_id"] else None)
        else:
            report["outcome"] = "builder"
        confirmed = _dict(transport.get(endpoint), endpoint)
        if _dict(confirmed.get("object"), endpoint).get("sha") != base["sha"]:
            raise WorkError("floor base tip moved during collection; reread")
        pull_endpoint = f"repos/{state.repo}/pulls/{state.pr['number']}"
        confirmed_pull = _dict(transport.get(pull_endpoint), pull_endpoint)
        if _pull_coordinates(confirmed_pull) != _pull_coordinates(state.pr):
            raise WorkError("floor head or base moved during collection; reread")
    except (AttributeError, KeyError, OSError, TypeError, UnicodeError, ValueError, WorkError) as exc:
        report["outcome"] = "unverifiable"
        report["limitations"].append(str(exc) or type(exc).__name__)


def floor_evaluation(state: WorkState) -> dict[str, object]:
    """Use the same obligation and lawful marker in routing, proof and readiness."""
    report = dict(state.floor_public or {"outcome": "builder", "head": _head_sha(state)})
    head = _head_sha(state)
    marker = _current_marker(state, "floor", head=head or "", status="pass")
    outcome = report["outcome"]
    if state.floor_public is not None and report.get("head") != head:
        outcome = "unverifiable"
        report["limitations"] = ["floor was collected at another head; reread"]
    if outcome == "builder":
        if _checks_red(state):
            outcome = "builder-red"
        elif marker is None:
            outcome = "builder-missing"
        elif _checks_pending(state):
            outcome = "pending"
        else:
            outcome = "builder-met"
    elif outcome == "fallback" and marker is not None:
        outcome = "builder-met"
    report.update(outcome=outcome, satisfied=outcome in {"ci-met", "builder-met"})
    return report


def _floor_detail(evaluation: dict[str, object]) -> str:
    details = list(evaluation.get("limitations", []))
    for execution in evaluation.get("executions", []):
        if execution["state"] == "success":
            continue
        details.append(
            f"{execution['workflow']} job {execution['job']!r} at {execution['head']} "
            f"run #{execution['run_id']} attempt #{execution['attempt']} "
            f"check #{execution['check_id']}: {execution['state']} "
            f"({execution['conclusion']}); {execution['url']}"
        )
    if evaluation["outcome"] in {"blocked", "stalled", "unverifiable"}:
        details.append(
            "The holder determines the route: use run build with --dispatch FILE to resume "
            "the recorded builder only for a failure caused by the change, carrying workflow, "
            "job, run, attempt and failing log lines; run floor cannot clear a declared red. "
            "For a failure outside the change, rerun once using the entrance's proof reference "
            "for the prior issue comment and rerun limit; fix a pull-request-body failure in "
            "the body using that reference's edited-event or one-rerun procedure; "
            "investigate a stalled runner from the "
            "named public execution. Restore unavailable public facts before continuing."
        )
    return "; ".join(details)


def _verify_floor_identity(transport: GitHubREST, state: WorkState,
                           pr: dict[str, object]) -> None:
    if state.floor_public is None:
        return
    base = state.floor_public.get("base")
    if not isinstance(base, dict) or state.floor_public.get("head") != (pr.get("head") or {}).get("sha"):
        raise WorkError("floor authority or head is unavailable; recollect")
    current, _endpoint = _floor_base_tip(transport, pr)
    if current != base:
        raise WorkError("floor base tip moved; recollect before reporting completion")


def _floor_checks(state: WorkState) -> list[dict[str, object]]:
    checks = latest_checks(state)
    gates = {id(check) for check in _matched_gate_checks(state)}
    requirement_status = _gate_requirement(state).get("status")
    unresolved = {
        id(check) for check in checks
        if _action_run_id(check) is not None
        and (
            requirement_status == "unidentified"
            or (
                requirement_status == "identified"
                and isinstance(check.get("workflow_source_error"), str)
            )
        )
    }
    return [
        check for check in checks
        if id(check) not in gates and id(check) not in unresolved
    ]


def _gate_checks(state: WorkState) -> list[dict[str, object]]:
    return _matched_gate_checks(state)


def _checks_red(state: WorkState) -> bool:
    return any(str(check.get("conclusion") or "").lower() in RED_CONCLUSIONS
               for check in _floor_checks(state))


def _checks_pending(state: WorkState) -> bool:
    return any(str(check.get("status") or "").lower() in PENDING_CHECK_STATUSES
               for check in _floor_checks(state))


def _decision_status(decision: Decision) -> str:
    if decision.dispatch:
        return "runnable"
    if decision.stage in {"artifact-cap", "artifact-settlement", "open-pull-request",
                          "merged-pull-request", "holder-read", "handoff", "stretch-stopped", "final-pass",
                          "ready-reviewers", "proof", "use", "release-report", "catch-up",
                          "ambiguous-pr", "panel", "floor-blocked", "floor-stalled", "floor-unverifiable"}:
        return "holder-owned"
    if decision.stage == "terminal":
        return "terminal"
    if "version" in decision.reason or "refused" in decision.reason or "unproved" in decision.reason:
        return "refused"
    return "waiting"


def _reported_decision(state: WorkState, decision: Decision) -> Decision:
    if state.reach is None:
        _evaluate_reach(state)
    try:
        plan = _launch_plan(state, decision)
    except (WorkError, artifact_tree.ArtifactTreeError, setting_resolution.SettingsError, OSError, ValueError) as exc:
        plan = {"status": "unresolved", "stage": decision.stage, "reason": str(exc)}
    return replace(
        decision,
        work=f"{state.repo}#{state.issue_number}",
        producer_version=records.producer_version(),
        status=decision.status or _decision_status(decision),
        lawful_markers=tuple(marker.as_dict() for marker in state.markers),
        invalid_markers=tuple(state.invalid_marker_claims),
        quotations=tuple(state.quotation_claims),
        latest_checks=tuple(latest_checks(state)),
        launch_settings=plan, synchronization=state.synchronization,
        use_application=state.use_application, floor=floor_evaluation(state),
        raw_output=state.raw_output, reach=state.reach,
        version_obligation=state.version_obligation,
        proof_version_obligation=state.proof_version_obligation,
        artifact_interpretation=_artifact_interpretation(state),
    )


def _artifact_interpretation(state: WorkState) -> dict[str, object]:
    phase = state.artifact_phase or _artifact_phase(state)
    return {
        "settlement": phase.latest_settlement.as_dict() if phase.latest_settlement else None,
        "effective_origin": phase.settlement_origin.as_dict() if phase.settlement_origin else None,
        "qualifying_verdicts": list(phase.judgments),
    }


def _emit_report(payload: dict[str, object], state: WorkState | None = None, *,
                 raw: dict[str, object] | None = None, flush: bool = False) -> None:
    if state is not None:
        _evaluate_reach(state)
        payload = {**payload, "reach": state.reach,
                   "version_obligation": state.version_obligation,
                   "proof_version_obligation": state.proof_version_obligation}
        payload = {**payload, "implementer_environments": _implementer_environments(state),
                   "launch_findings": _evaluate_launch_findings(state),
                   "github_write_bound": _github_write_report(state)}
        try:
            checks = builder_checks(state)
        except Exception as exc:
            # The accounting informs the report and gates nothing, so its failure never costs the report.
            checks = {"unknown": f"{type(exc).__name__}: {exc}"}
        if checks is not None:
            payload = {**payload, "builder_checks": checks}
        try:
            route = _route(state)
        except Exception as exc:
            # Like the check accounting, the route reading informs the report and never costs it.
            route = {"name": None, "reason": "unknown", "error": f"{type(exc).__name__}: {exc}"}
        payload = {**payload, "route": route}
        try:
            reading = readiness_reading(state, checks if isinstance(checks, dict) and "unknown" not in checks
                                        else None)
        except Exception as exc:
            reading = {"unknown": f"{type(exc).__name__}: {exc}"}
        if reading is not None:
            payload = {**payload, "readiness": reading}
    if payload.get("raw_output") is None:
        payload = {**payload, "raw_output": raw if raw is not None else
                   state.raw_output if state is not None else None}
    if "preflight" not in payload and preflight.current() is not None:
        # Each report carries the split, so a slow run shows which part spent its time before the launch.
        payload = {**payload, "preflight": _reported_split()}
    print(json.dumps(payload, ensure_ascii=True, sort_keys=True), flush=flush)


def implementer_preamble(vendor: str, plugin_root: Path) -> bytes:
    """The launcher context ahead of a Claude implementer's dispatch; Codex has none.

    The tree's root instructions arrive natively (#893), so the builder is sent
    only to nested instruction files inside its tree, never to an ancestor
    checkout's copy from another commit.
    """
    if vendor != "claude":
        return b""
    return (
        "You are the implementer for this stage. Your tree's root instructions (its CLAUDE.md "
        "and the files it imports, or its AGENTS.md where it has no CLAUDE.md) are already "
        "loaded. Before editing a file, read any CLAUDE.md or AGENTS.md inside this tree that "
        "applies to it. Do not read instruction files in directories above this tree; they "
        "belong to another checkout. "
        f"The shipped tradecraft plugin is at {plugin_root}. "
        "Project and local Claude settings are omitted so the holder hook does not "
        "run in this child; the tree's root instructions are loaded without them. User sources "
        "retain global instructions and permission settings; native memory is switched off "
        "(#906). Strict MCP, no Chrome and targeted plugin overrides "
        "request no MCP servers, connectors, browser or desktop control, and only "
        "tradecraft plus runtime built-in plugins. claude.ai account skills may still "
        "appear; they are not excluded and are recorded as excess. Actual holdings, "
        "unknowns and excess are recorded separately.\n"
    ).encode("utf-8")


def cloud_preamble(practice: str) -> bytes:
    """The launcher context ahead of a cloud implementer's task, which runs on a remote machine.

    It tells the run to read the product's instruction files itself, since their native loading in
    the cloud is untested.

    Design: lib/DESIGN.md#the-cloud-route
    """
    ceiling = int(cloud_build.CLOUD_ENVIRONMENT["BASH_MAX_TIMEOUT_MS"]) // 1000
    return (
        "You are the implementer for this stage, running as a Claude Code cloud session. Before "
        "acting, read the product clone's root CLAUDE.md, or its AGENTS.md where it has no CLAUDE.md, "
        "and the files it imports; before editing a file, read any CLAUDE.md or AGENTS.md inside the "
        "clone that applies to it. "
        f"The shipped tradecraft practice is at {cloud_build.cloud_practice_path(practice)}. "
        "This session runs on a remote machine that cannot reach the owner's: no write guard, launch "
        "comparison or memory setting applies to it. Its environment switches background work off and "
        f"lets one command run at most {ceiling} seconds, for every stage.\n"
    ).encode("utf-8")


def _instruction_report(observed):
    """Each instruction file a launch recorded, without its content."""
    categories = observed.get("categories") if isinstance(observed.get("categories"), dict) else {}
    value = categories.get("instructions") if isinstance(categories.get("instructions"), dict) else {}
    return {"status": value.get("status", "unknown"), "reason": value.get("reason"),
            "files": [{key: entry.get(key) for key in
                       ("path", "runtime_type", "sha256", "delivered", "launcher_shim")}
                      for entry in value.get("values") or [] if isinstance(entry, dict)]}


def _unrecorded_status(run, attempt):
    """Why a Claude attempt holds no #887 field, from what its record shows."""
    if attempt.get("launched") is not True:
        return NOT_LAUNCHED
    if run.get("lifecycle") != "completed":
        return NOT_COMPLETED
    return NOT_RECORDED


def _launch_controls_report(request, run, attempt):
    """What a Claude launch applied (#887); an older record says it holds nothing."""
    if (attempt.get("vendor") or (request.get("requested") or {}).get("vendor")) != "claude":
        return None
    if request.get("route") == "cloud":
        # A cloud launch's controls live in its routine. Design: lib/DESIGN.md#the-cloud-route
        check = ((attempt.get("cloud") or {}).get("cloud_checks") or {}).get("environment") or {}
        return {"status": "cloud-environment", "reason": cloud_build.ROUTINE_CONTROLS_REASON,
                "expected": dict(cloud_build.CLOUD_ENVIRONMENT), "seen": check.get("seen"),
                "disallowed_tools": list(cloud_build.ROUTINE_DISALLOWED_TOOLS)}
    controls = request.get("launch_controls")
    if not isinstance(controls, dict):
        # Controls are written with the request, before a local launch, so only an
        # unlaunched attempt or an older launcher leaves them absent.
        return {"status": NOT_LAUNCHED if attempt.get("launched") is not True else NOT_RECORDED}
    return {"status": "recorded", **{key: controls.get(key) for key in (
        "background_tasks", "background_tasks_source", "command_ceiling_ms",
        "command_ceiling_source", "disallowed_tools", "notice_sha256")}}


def _stream_check_report(run, attempt):
    if attempt.get("vendor") != "claude":
        return None
    if attempt.get("source_format") == "claude-cloud-routine":
        # The cloud route reads the report branch, not a stream. Design: lib/DESIGN.md#the-cloud-route
        return {"status": "not-applicable", "reason": "the cloud route reads no runtime stream"}
    check = attempt.get("stream_check")
    if not isinstance(check, dict):
        return {"status": _unrecorded_status(run, attempt)}
    return {key: check.get(key) for key in (
        "status", "reason", "return_line", "turn_end_line", "result_lines", "causes",
        "backgrounded_tasks_observed")}


def _implementer_environments(state):
    """Read existing scoped attempts, without runtime/account discovery or mutation."""
    import implementer_environment as environment
    try:
        rows = lifecycle.launch_bundles(state.record_root or records.default_record_root(),
            f"{state.repo}#{state.issue_number}",
            frozenset({"artifact", "build", "floor", "review-disposition"}))
        rows = work_recovery.scoped(state, rows, include_released=True)
    except Exception as exc:
        return {"status": "unknown", "reason": type(exc).__name__ + ": " + str(exc), "attempts": []}
    values = []
    for _order, bundle, request, run in rows:
        attempts = run.get("attempts")
        if not isinstance(attempts, list) or not attempts:
            attempts = [{}]
        for index, attempt in enumerate(attempts):
            if not isinstance(attempt, dict):
                attempt = {}
            observed = attempt.get("environment")
            if not isinstance(observed, dict) or observed.get("schema_version") != 1:
                observed = environment.unknown(
                    "producer did not record an observed launch environment",
                    vendor=attempt.get("vendor") or run.get("actual_vendor"))
            else:
                categories = observed.get("categories")
                categories = categories if isinstance(categories, dict) else {}
                malformed = {name for name in environment.CATEGORIES
                    if not environment.valid_category(categories.get(name))}
                if malformed:
                    excess = observed.get("excess")
                    excess = excess if isinstance(excess, list) else []
                    observed = {**observed, "categories": {name: (
                        environment.category(reason="malformed observed launch environment")
                        if name in malformed else categories[name]) for name in environment.CATEGORIES},
                        "observation_error": "malformed environment categories: " + ", ".join(sorted(malformed)),
                        "excess": [value for value in excess
                            if isinstance(value, dict) and value.get("category") not in malformed]}
            values.append({"bundle": bundle, "dispatch_id": request.get("dispatch_id"),
                "stage": request.get("stage"), "attempt": index,
                "vendor": attempt.get("vendor") or run.get("actual_vendor"),
                "session_id": (attempt.get("observed") or {}).get("session_id")
                    if isinstance(attempt.get("observed"), dict) else observed.get("session_id"),
                "turn_id": observed.get("turn_id"),
                "lifecycle": run.get("lifecycle") or "unknown",
                "outcome": attempt.get("outcome") or run.get("outcome") or "unknown",
                "record_error": run.get("recovery_error"),
                "instructions": _instruction_report(observed),
                "launch_controls": _launch_controls_report(request, run, attempt),
                "stream_check": _stream_check_report(run, attempt),
                "write_bound": _write_bound_report(request, run, attempt),
                "launch_comparison": _launch_comparison_report(request, run, attempt),
                **_cloud_report(request, attempt),
                "environment": observed})
    return {"status": "known", "attempts": values}


def _reach_readings(state: WorkState) -> list[Marker]:
    # Reach has an intrinsic issue-comment contract, independent of bundle and
    # artifact validation. It must remain readable when another evaluator fails.
    return [marker for marker in _state_markers(state) if marker.name == "reach-reading"
            and marker.author.lower() in state.config.marker_producers
            and marker.surface == "issue-comment"
            and _attribute_error(marker) is None and _marker_value_error(marker) is None]


def _evaluate_reach(state: WorkState) -> None:
    """PR identity selects reach; registrations continue to own execution only."""
    # Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    with preflight.part("removals"):
        _evaluate_reach_in_part(state)


def _evaluate_reach_in_part(state: WorkState) -> None:
    head = None
    lineage = None
    pr = state.pr or state.merged_pr
    readings = []
    try:
        head = (pr.get("head") or {}).get("sha") if pr else None
        readings = _reach_readings(state)
        if state.validated_markers is None:
            validate_marker_claims(state)
        branch = (pr.get("head") or {}).get("ref") if pr else None
        # A stretch carries the builder route's turns, so its removals are measured as a build's are.
        inventory = lifecycle.launch_bundles(
            state.record_root or records.default_record_root(), f"{state.repo}#{state.issue_number}",
            RESUME_SOURCE_STAGES["build"] | {"stretch"}, include_missing_stage=True)
        observed_sessions = [marker for marker in _state_markers(state) if marker.name == "builder-session"
                             and marker.surface in {"issue", "issue-comment"}
                             and _public_marker_valid(state, marker)]
        # Missing PR/Git identity is not missing turn evidence when no builder
        # has launched or been observed for this change.
        if not any(not build_reach.never_launched(row[3]) for row in inventory) and not observed_sessions:
            state.reach = build_reach.evaluate(
                [], readings, root=state.holder_root, head=head, pr=pr, run=_git,
                lineage={"branch": branch, "instalment": state.instalment}, instalment=state.instalment)
            return
        if pr and (not isinstance(branch, str) or not branch):
            raise WorkError("implementing PR head branch is unavailable; restore PR identity and retry")
        if not pr:
            branches = {row.get("branch") for row in _change_rows(
                state.repo, state.issue_number, state.instalment, active_only=True) if row.get("branch")}
            if len(branches) == 1:
                branch = branches.pop()
                head = _git_text(["rev-parse", "--verify", "refs/heads/" + branch],
                                 state.holder_root, "inspect pre-PR reach branch")
            elif branches:
                raise WorkError("registered pre-PR branch is ambiguous; open/select the implementing PR")
        lineage = {"branch": branch, "instalment": state.instalment}
        selected = []
        for order, bundle, request, record in inventory:
            named_branch = request.get("lineage_branch")
            if branch and isinstance(named_branch, str) and named_branch and named_branch != branch:
                continue
            if state.instalment is not None and request.get("instalment") not in {None, state.instalment}:
                continue
            if not branch:
                continue
            error = None if named_branch == branch else "missing PR branch attribution"
            if state.instalment is not None and request.get("instalment") is None:
                error = "missing selected instalment attribution"
            selected.append((order, bundle, request, record, error))
        # Only the latest actual turn can remain pending for reach. Historical
        # dead/incomplete evidence is measured or settled, never kept in recovery.
        actual = [row for row in selected if not build_reach.never_launched(row[3])]
        latest = actual[-1][1] if actual else None
        turns = []
        own = (builder_mode() or {}).get("dispatch_id")
        for order, bundle, request, record, error in selected:
            pending = False
            if own and head and request.get("dispatch_id") == own:
                # A builder reads its own live launch up to the head it reports, so it can settle its reach
                # before ready-reviewers and proof; a holder's read still sees the launch pending. A live launch has
                # no run record yet, so its absence isn't an error here. Design: lib/DESIGN.md#the-builder-route
                record = {**{key: value for key, value in (record or {}).items() if key != "recovery_error"},
                          "revision_after": head}
            elif bundle == latest:
                pending = (bool(record.get("launch_unresolved")) or record.get("cleanup_proven") is False
                           or lifecycle.liveness(record) == "active"
                           or isinstance(record.get("recipient_process"), dict) and lifecycle.liveness(
                               {"launcher_process": record["recipient_process"]}) == "active")
            turns.append((order, bundle, request, record, error, pending))
        for observed in observed_sessions:
            # A native bundle on any branch of this issue accounts for its own
            # session. A truly unmatched authorized session remains uncertainty.
            if any(_reach_session_matches(observed, request, record)
                   for _order, _bundle, request, record in inventory):
                continue
            if not branch:
                continue
            reference = f"{observed.surface}:{observed.source_id or observed.attributes['session']}"
            turns.append((observed.timestamp or "unknown", reference, {"stage": "build"},
                          {"completed_at": observed.timestamp},
                          "observed builder has no retained PR turn/range inventory", False))
        turns.sort(key=lambda turn: (turn[0], turn[1]))
        state.reach = build_reach.evaluate(
            turns, readings, root=state.holder_root, head=head, pr=pr, run=_git,
            lineage=lineage, instalment=state.instalment)
    except Exception as exc:
        limit = _time_ran_out(exc)
        # Time running out is not missing evidence, so it never reads as something to restore.
        reason = (REACH_STOPPED + limit if limit is not None
                  else f"reach evaluation unproved: {type(exc).__name__}: {exc}")
        state.reach = build_reach.uncertainty(
            reason, readings, root=state.holder_root, head=head, pr=pr, run=_git,
            lineage=lineage, instalment=state.instalment)


def _time_ran_out(exc: BaseException) -> str | None:
    """The limit that stopped a reach evaluation, or None when something other than time did.

    Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    """
    if not isinstance(exc, (TimeoutError, subprocess.TimeoutExpired, build_reach.ReachTimeout)):
        return None
    return build_reach.limit_reached(exc)


REACH_STOPPED = "reach evaluation stopped: time ran out: "
# An uncertainty is the error's type name and its message; each prefix is read from its text's home.
REACH_TIMEOUT_PREFIXES = (
    f"{build_reach.ReachTimeout.__name__}: {build_reach.TIME_RAN_OUT}",
    f"{build_reach.ReachError.__name__}: {REACH_STOPPED}",
)


def _reach_timeout_limit(uncertainty: object) -> str | None:
    """The limit an owed turn's uncertainty names when time, not evidence, stopped it."""
    if isinstance(uncertainty, str):
        for prefix in REACH_TIMEOUT_PREFIXES:
            if uncertainty.startswith(prefix):
                return uncertainty[len(prefix):]
    return None


def _reach_advice(owed: list[dict[str, object]]) -> str:
    """Advice chosen per cause: time ran out, or evidence is unavailable and must be restored.

    Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    """
    timed_out: dict[str, list[str]] = {}
    unavailable: list[str] = []
    for turn in owed:
        # A turn's own measurement and its pull-request superset each fail for one of the two causes.
        for trouble in (turn.get("uncertainty"), turn.get("superset_error")):
            if not trouble:
                continue
            limit = _reach_timeout_limit(trouble)
            causes = timed_out.setdefault(limit, []) if limit is not None else unavailable
            if str(turn["turn"]) not in causes:
                causes.append(str(turn["turn"]))
    # --timeout-seconds lengthens only the run's limit, so a read stopped by its own bound is not told to raise it.
    advice = [f"For {', '.join(turns)}: time ran out ({limit}); "
              + ("--timeout-seconds does not lengthen that bound; run again when the machine is less loaded, "
                 "or check why Git reads slowly in that repository."
                 if limit.startswith(build_reach.OWN_BOUND) else
                 # The cap is lengthened only by declaring a larger one; --timeout-seconds leaves it.
                 "declare a larger cap for this run with --preflight-cap-seconds and --preflight-cap-reason, "
                 "or run again when the machine is less loaded."
                 if limit.startswith("the entrance's") else "raise the limit and run again.")
              for limit, turns in timed_out.items()]
    if unavailable:
        advice.append(f"For {', '.join(unavailable)}: restore unavailable objects/read capability "
                      "and retry.")
    return "".join(" " + item for item in advice)


def _reach_session_matches(observed: Marker, request: dict, record: dict) -> bool:
    requested = request.get("requested") or {}
    vendor = requested.get("vendor") if isinstance(requested, dict) else None
    native = [attempt["observed"].get("session_id") for attempt in (record.get("attempts") or [])
              if isinstance(attempt, dict) and attempt.get("launched") is True
              and isinstance(attempt.get("observed"), dict)]
    identity = record.get("session_identity")
    if isinstance(identity, dict):
        native.append(identity.get("session_id"))
    returned, posted = build_reach.moment(record.get("completed_at")), build_reach.moment(observed.timestamp)
    return bool(returned is not None and posted is not None and returned <= posted
                and vendor in {"codex", "claude"} and vendor == record.get("actual_vendor")
                and observed.attributes.get("vendor", vendor) == vendor
                and any(isinstance(session, str) and session.casefold() == observed.attributes["session"].casefold()
                        for session in native))


def _reach_refusal(state: WorkState, stage: str) -> Decision | None:
    _evaluate_reach(state)
    report = state.reach or {}
    if report.get("state") in {"not-due", "clear"}:
        return None
    owed = [{"turn": turn["turn_reference"], "head": turn["after"],
             "paths": turn["outstanding_paths"], "uncertainty": turn["uncertainty"],
             "superset_error": turn.get("superset_error")}
            for turn in report.get("turns", []) if turn["state"] != "clear"]
    return Decision(
        "reach-read", False, None, "reach-" + str(report.get("state")),
        f"Before {stage} at head {report.get('current_head')}, the holder owes reach-reading coverage "
        + json.dumps(owed or report.get("diagnostics"), ensure_ascii=True, sort_keys=True)
        + ". Account for the computed current-head PR superset." + _reach_advice(owed)
        + " Read the builder's returned should-also-go notes alongside "
        "the report, including flag-free turns. Existing live/stopped recovery remains separate.",
        status="holder-owned")


# `none-found`: the holder inspected what the finding names and found no change
# needing a party, which is the true account of an uncompared or unrecorded one.
# `cloud-check`: a failed cloud attempt check the holder verified; its basis names the check.
LAUNCH_ACCOUNT_PARTIES = frozenset({"owner", "plugin-update", "session", "builder-damage",
                                    "none-found", "cloud-check"})
LAUNCH_ACCOUNT_FIELDS = frozenset({"id", "party", "basis", "session", "owner_report", "practice_issue"})
LAUNCH_FINDING_STAGES = frozenset({"artifact", "build", "floor", "review-disposition", "use", "stretch"})
# `cloud-not-run`: a cloud builder cannot reach this machine, so it has nothing to compare.
LAUNCH_CLEAR_STATUSES = frozenset({"clean", "not-launched", "cloud-not-run"})


def _cloud_check_findings(run: dict, request: dict | None = None) -> list[dict]:
    # Design: lib/DESIGN.md#the-cloud-route
    """A failed cloud attempt check holds the next stage like a launch finding."""
    findings = []
    for attempt in run.get("attempts") or []:
        cloud = attempt.get("cloud") if isinstance(attempt, dict) else None
        checks = cloud.get("cloud_checks") if isinstance(cloud, dict) else None
        for name, check in sorted((checks or {}).items()):
            if isinstance(check, dict) and check.get("ok") is False:
                if name == "local_tree":
                    # Only the tree releases this hold: an account can't make a stale tree current.
                    if _tree_contains_tip(request, check.get("tip")):
                        continue
                    findings.append({"id": "cloud-check:local_tree", "item": "cloud_checks.local_tree",
                                     "path": str(cloud.get("report_branch") or ""), "change": "failed",
                                     "reason": json.dumps(check.get("reason") or "failed", ensure_ascii=True),
                                     "released_by": "tree"})
                    continue
                detail = (check.get("faults") or check.get("commits_without_marker")
                          or check.get("reason") or "failed")
                findings.append({"id": f"cloud-check:{name}", "item": f"cloud_checks.{name}",
                                 "path": str(cloud.get("report_branch") or ""), "change": "failed",
                                 "reason": json.dumps(detail, ensure_ascii=True, sort_keys=True)})
    return findings


def _tree_contains_tip(request: dict | None, tip: object) -> bool:
    """Whether the launch's local tree now contains the branch tip the cloud returned."""
    root = (request or {}).get("root")
    if not isinstance(tip, str) or not isinstance(root, str) or not Path(root).is_dir():
        return False
    return _git(["merge-base", "--is-ancestor", tip, "HEAD"], Path(root)).returncode == 0


PRACTICE_ISSUE = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#[1-9][0-9]*\Z")


def launch_account_payload(body: str) -> dict[str, object]:
    """One exact fenced object naming each finding's party (#906)."""
    blocks = re.findall(r"(?m)^```json[ \t]*\r?\n([\s\S]*?)^```[ \t]*\r?$", body)
    if len(blocks) != 1:
        raise ValueError("launch account needs exactly one fenced JSON object")
    try:
        value = json.loads(blocks[0])
    except ValueError as exc:
        raise ValueError("invalid launch account JSON: " + str(exc)) from exc
    if (not isinstance(value, dict) or set(value) != {"schema_version", "findings"}
            or type(value["schema_version"]) is not int or value["schema_version"] != 1
            or not isinstance(value["findings"], list)):
        raise ValueError("invalid launch account schema")
    seen = set()
    for entry in value["findings"]:
        if not isinstance(entry, dict) or set(entry) - LAUNCH_ACCOUNT_FIELDS:
            raise ValueError("launch account finding has an unknown field")
        identity, party = entry.get("id"), entry.get("party")
        if not isinstance(identity, str) or not identity or identity in seen:
            raise ValueError("launch account finding ids must be unique and nonempty")
        seen.add(identity)
        if party not in LAUNCH_ACCOUNT_PARTIES:
            raise ValueError("launch account party is unknown")
        if not isinstance(entry.get("basis"), str) or not entry["basis"].strip():
            raise ValueError("launch account finding has no basis")
        required = {"session": ("session",),
                    "builder-damage": ("owner_report", "practice_issue")}.get(party, ())
        for name in required:
            if not isinstance(entry.get(name), str) or not entry[name].strip():
                raise ValueError(f"launch account {party} finding requires {name}")
        if party == "builder-damage" and PRACTICE_ISSUE.fullmatch(entry["practice_issue"]) is None:
            raise ValueError("launch account practice_issue must be owner/repo#n")
        if party == "cloud-check" and (not identity.startswith("cloud-check:")
                                       or identity.split(":", 1)[1] not in entry["basis"]):
            raise ValueError("a cloud-check account answers a cloud-check finding and its basis names the check")
    return value


def _launch_accounts(state: WorkState) -> list[Marker]:
    # Design: lib/DESIGN.md#launch-accounts
    """Every launch-account claim, in posting order; whether one counts is judged per launch."""
    found = [marker for marker in _state_markers(state) if marker.name == "launch-account"]
    # Posting time, never an edit, decides which naming governs.
    return [marker for _key, marker in sorted(
        ((_marker_recency(marker, position), marker) for position, marker in enumerate(found)),
        key=lambda pair: pair[0])]


def _account_fault(state: WorkState, marker: Marker) -> tuple[str, str] | None:
    # Design: lib/DESIGN.md#launch-accounts
    """Why a launch-account comment counts toward no launch at all, in validate_marker_claims' order."""
    if marker.author.lower() not in state.config.marker_producers:
        return "untrusted-author", f"marker producer is not authorized: {marker.author}"
    error = _attribute_error(marker)
    if error is not None:
        return "malformed", error
    if marker.surface != "issue-comment":
        return "wrong-surface", f"marker is not permitted on {marker.surface}"
    error = _marker_value_error(marker)
    if error is not None:
        return "malformed", error
    return None


def _account_names(marker: Marker) -> list[str] | None:
    try:
        return [finding["id"] for finding in launch_account_payload(marker.body)["findings"]]
    except Exception:  # an untrusted comment's text can raise anything; only that comment goes unread
        return None


def _launch_account_reading(accounts: list[tuple], dispatch: object, findings: list[dict],
                            flagged: set, recorded_at: datetime | None) -> dict[str, object]:
    # Design: lib/DESIGN.md#launch-accounts
    """Which comments count toward one launch, which governs each finding, and what is still owed."""
    governing: dict[str, str] = {}
    namings: dict[str, int] = {}
    counted, uncounted = [], []
    for marker, fault, names in accounts:
        other = marker.attributes.get("dispatch")
        readable = re.fullmatch(r"[0-9a-f]{32}", other or "") is not None
        if other != dispatch and readable and not flagged.intersection(names or ()):
            continue  # a comment for another launch concerns this one only when it names this launch's findings
        source = f"{marker.surface}:{marker.source_id}"
        posted = _time(marker.timestamp)
        reason = fault
        if reason is None and other != dispatch:
            reason = "another-launch", f"its dispatch is {other}"
        if reason is None and (recorded_at is None or posted is None or posted <= recorded_at):
            if posted is None:
                reason = "before-findings", f"its posting time could not be read: {marker.timestamp!r}"
            elif recorded_at is None:
                reason = "before-findings", "the time this launch's findings were recorded could not be read"
            else:
                reason = "before-findings", (f"posted at {marker.timestamp}, not after the findings were "
                                             f"recorded at {recorded_at.isoformat()}")
        if reason is None:
            # A comment naming what its launch didn't flag was most likely written for another, so none of it counts.
            unflagged = sorted(set(names) - flagged)
            if unflagged:
                # Ten ids at most: a comment written for another launch could name thousands.
                reason = "names-unflagged", (f"names {len(unflagged)} id(s) the launch didn't flag: "
                                             + ", ".join(unflagged[:10]))
        entry = {"source": source, "author": marker.author, "posted": marker.timestamp}
        if reason is not None:
            uncounted.append({**entry, "reason": reason[0], "detail": reason[1]})
            continue
        counted.append(entry)
        for identity in names:
            governing[identity] = source
            namings[identity] = namings.get(identity, 0) + 1
    owed = []
    for finding in findings:
        if finding.get("released_by") == "tree" or finding.get("id") not in governing:
            value = {key: finding.get(key) for key in ("id", "item", "path", "change")}
            if finding.get("released_by"):
                value["released_by"] = finding["released_by"]
            owed.append(value)
    # Only repeats are listed in governing, because listing every finding would double a flood's report.
    return {"owed": owed, "accounts": counted, "uncounted": uncounted,
            "governing": {key: value for key, value in governing.items() if namings[key] > 1}}


def _local_tree_failed(run: dict) -> bool:
    for attempt in run.get("attempts") or []:
        cloud = attempt.get("cloud") if isinstance(attempt, dict) else None
        checks = cloud.get("cloud_checks") if isinstance(cloud, dict) else None
        check = checks.get("local_tree") if isinstance(checks, dict) else None
        if isinstance(check, dict) and check.get("ok") is False:
            return True
    return False


def _evaluate_launch_findings(state: WorkState) -> dict[str, object]:
    # Design: lib/DESIGN.md#launch-accounts
    """Each writing launch's comparison, and whether the holder has accounted for it."""
    try:
        rows = lifecycle.launch_bundles(state.record_root or records.default_record_root(),
                                        f"{state.repo}#{state.issue_number}", LAUNCH_FINDING_STAGES)
        accounts = [(marker, _account_fault(state, marker), _account_names(marker))
                    for marker in _launch_accounts(state)]
    except Exception as exc:
        return {"schema_version": 1, "status": "unproved",
                "reason": f"{type(exc).__name__}: {exc}", "bundles": []}
    bundles = []
    for _order, bundle, request, run in rows:
        if state.instalment is not None and request.get("instalment") not in {None, state.instalment}:
            continue
        entry = {"bundle": bundle, "dispatch_id": request.get("dispatch_id"),
                 "stage": request.get("stage")}
        if not isinstance(request.get("write_bound"), dict):
            bundles.append({**entry, "state": "not-recorded", "status": launch_bound.NOT_RECORDED})
            continue
        comparison = run.get("launch_comparison")
        if not isinstance(comparison, dict) and lifecycle.liveness(run) == "active":
            # A launch still running has written no comparison yet; it owes no
            # account, and the live-launch routing still governs it.
            bundles.append({**entry, "state": "running",
                            "status": "not yet recorded: the launch is running"})
            continue
        # Read once, so a tree that moves mid-evaluation can't leave a held bundle with no findings.
        cloud_findings = _cloud_check_findings(run, request) if isinstance(comparison, dict) else []
        if not isinstance(comparison, dict):
            findings = [{"id": "unrecorded", "item": "comparison", "path": "",
                         "change": "unrecorded",
                         "reason": "the request has a write-bound baseline but the run record has no comparison"}]
            status = "unrecorded"
        elif comparison.get("status") in LAUNCH_CLEAR_STATUSES and not cloud_findings:
            bundles.append({**entry, "state": "clear", "findings": [],
                            "attributed": comparison.get("attributed") or [],
                            "listed": comparison.get("listed") or []})
            continue
        else:
            findings = [finding for finding in comparison.get("findings") or [] if isinstance(finding, dict)]
            findings += cloud_findings
            status = "account-required"
        flagged = {finding.get("id") for finding in findings}
        if isinstance(comparison, dict) and _local_tree_failed(run):
            # A local-tree finding the tree has since released still counts as flagged,
            # so a comment that named it while it was owed keeps counting.
            flagged.add("cloud-check:local_tree")
        # An account counts only once its findings exist: after the run completed,
        # or, for an unrecorded comparison, after the launch began.
        recorded_at = _time(run.get("completed_at") if isinstance(comparison, dict)
                            else request.get("launched_at"))
        reading = _launch_account_reading(accounts, request.get("dispatch_id"), findings, flagged, recorded_at)
        # A comparison that isn't clear holds even with no findings listed, until a counting comment exists.
        released = not reading["owed"] and (findings or reading["accounts"])
        bundles.append({**entry, "state": "accounted" if released else status, "findings": findings,
                        "attributed": (comparison or {}).get("attributed") or [],
                        "listed": (comparison or {}).get("listed") or [], **reading})
    held = [value for value in bundles if value["state"] in {"account-required", "unrecorded"}]
    return {"schema_version": 1, "status": "held" if held else "clear", "bundles": bundles}


def _launch_account_refusal(state: WorkState, stage: str) -> Decision | None:
    # Design: lib/DESIGN.md#launch-accounts
    report = _evaluate_launch_findings(state)
    if report["status"] == "clear":
        return None
    if report["status"] == "unproved":
        detail = f"Before {stage}, launch findings could not be read: {report['reason']}."
    else:
        owed = [{"bundle": value["bundle"], "dispatch_id": value["dispatch_id"], "state": value["state"],
                 "owed": value["owed"], "accounts": [account["source"] for account in value["accounts"]],
                 "uncounted": value["uncounted"]}
                for value in report["bundles"] if value["state"] in {"account-required", "unrecorded"}]
        detail = (f"Before {stage}, the holder owes a launch-account for each launch comparison finding "
                  + json.dumps(owed, ensure_ascii=True, sort_keys=True)
                  + ". Name every finding's party; builder damage names where the owner was told "
                  "and the practice's product-incident filing. An account may run across several "
                  "comments for the same launch, the later naming governing a repeat; a finding "
                  "released by the tree stays listed until the tree contains the returned tip "
                  "(launch-findings reference).")
    return Decision("launch-account", False, None, "launch-findings-unaccounted", detail,
                    status="holder-owned")


def _cloud_report(request, attempt):
    # Design: lib/DESIGN.md#the-cloud-route
    """A cloud attempt's route, profile mark, checks and practice drift."""
    if request.get("route") != "cloud":
        return {"route": "local"} if (attempt.get("vendor") == "claude") else {}
    cloud = attempt.get("cloud") if isinstance(attempt.get("cloud"), dict) else {}
    practice = (request.get("cloud") or {}).get("practice") or {}
    profile = cloud.get("profile") if isinstance(cloud.get("profile"), dict) else {}
    value = {"route": "cloud", "cloud_session": cloud.get("session_id"),
             "cloud_profile": profile or None, "off_profile": profile.get("off_profile"),
             "permission_mode": profile.get("permission_mode"),
             "cloud_checks": cloud.get("cloud_checks"), "ledger_check": cloud.get("ledger_check"),
             "attempt_fault": attempt.get("fault"),
             "instructions_applied": request.get("instructions_applied"),
             "instructions_loaded": cloud.get("instructions_loaded")}
    if "session_loaded" in practice:
        value["practice_drift"] = {"drift": practice.get("drift"),
                                   "session_loaded": practice.get("session_loaded"),
                                   "installed_at_send": practice.get("installed_at_send")}
    return value


def _write_bound_report(request, run, attempt):
    """What bound a Claude author or builder launch held (#906)."""
    if (attempt.get("vendor") or (request.get("requested") or {}).get("vendor")) != "claude":
        return None
    bound = request.get("write_bound")
    if isinstance(bound, dict):
        return {"status": "recorded", **bound}
    return {"status": _unrecorded_status(run, attempt).replace("#887", "#906")}


def _launch_comparison_report(request, run, attempt):
    if (attempt.get("vendor") or (request.get("requested") or {}).get("vendor")) != "claude":
        return None
    comparison = run.get("launch_comparison")
    if isinstance(comparison, dict):
        return comparison
    if isinstance(request.get("write_bound"), dict) and run.get("lifecycle") == "completed":
        return {"status": "unrecorded"}
    return {"status": _unrecorded_status(run, attempt).replace("#887", "#906")}


def _evaluate_raw_output(state: WorkState, rules: dict[str, object], source: str) -> None:
    state.raw_output = raw_output.evaluate(
        rules, source, pr=state.pr, files=state.files,
        inventory_error=state.file_inventory_error,
    )


VERSION_REFUSALS = frozenset({"blocked", "unverifiable"})


def _version_report(rules: dict, source: str, *, view: str = "selected") -> dict:
    result = {"policy": source, "policy_view": view,
              "policy_sha256": None,
              "declaration": rules.get("version"), "paths": [], "base": None, "head": None,
              "target": None, "owed": None, "met": None,
              "status": "not-evaluated", "message": "No implementing PR inventory to evaluate."}
    try:
        result["declaration"] = version_policy.declaration(rules)
    except ValueError as exc:
        return _version_unknown(result, str(exc))
    if result["declaration"] is None:
        result.update(status="undeclared", owed=False, message="No version is declared.")
    return result


def _version_unknown(report: dict, reason: str, *, builder_repair: bool = False) -> dict:
    report.update(status="unverifiable", met=None, error=reason,
                  remedy="builder-repair" if builder_repair else "recollect",
                  message=reason + ("; return the head-file repair to the builder with run build."
                                    if builder_repair else
                                    "; restore the named evidence, recollect and retry."))
    return report


def _version_needs_builder(report: dict | None) -> bool:
    report = report or {}
    return (report.get("status") == "blocked"
            or (report.get("status") == "unverifiable" and report.get("remedy") == "builder-repair"))


def _version_inventory(state: WorkState, rules: dict, spec: dict | None = None,
                       field_only=None) -> tuple[list[str], bool, bool, str | None]:
    """Feed the shared owing count, with removals and both rename names retained."""
    records = []
    seen = set()
    problems = []
    if state.file_inventory_error:
        problems.append(state.file_inventory_error)
    count = state.pr.get("changed_files")
    if type(count) is not int or count < 0:
        problems.append("PR changed_files is missing or invalid")
    elif len(state.files) != count:
        problems.append(f"PR reports {count} changed files; retrieved {len(state.files)}")
    for item in state.files:
        if not isinstance(item, dict):
            problems.append("PR file record is not an object")
            continue
        name = raw_output._path(item.get("filename"))
        if name is None:
            problems.append("PR file record has no usable filename")
            continue
        if name in seen:
            problems.append(f"Duplicate PR filename: {name}")
        seen.add(name)
        record = {"status": item.get("status"), "filename": name, "previous_filename": None}
        status = item.get("status")
        if not isinstance(status, str) or status not in raw_output.STATUSES:
            problems.append(f"Missing or unknown PR file status for {name}")
        if status == "renamed":
            previous = raw_output._path(item.get("previous_filename"))
            if previous is None:
                problems.append(f"Renamed PR file has no previous_filename: {name}")
            else:
                record["previous_filename"] = previous
        records.append(record)
    problem = "; ".join(problems) or None
    declared_changed = spec is not None and any(
        spec["path"] in (record["filename"], record["previous_filename"]) for record in records)
    # An incomplete inventory grants no field-only exemption.
    check = field_only if field_only is not None and problem is None else (lambda: False)
    paths, declared_field_only = version_policy.owing(
        records, spec, lambda path: use_required([path], rules), check)
    return paths, declared_field_only, declared_changed, problem


def _version_merge_base(transport: GitHubREST, pr: dict, evidence: dict) -> tuple[dict, str, str]:
    """Read the base tip once and the merge base GitHub's PR file list is taken against."""
    head = (pr.get("head") or {}).get("sha")
    if not isinstance(head, str) or HEAD_SHA.fullmatch(head) is None:
        raise WorkError("version head has no full revision")
    if "tip" not in evidence:
        evidence["tip"] = _floor_base_tip(transport, pr)
    base, _endpoint = evidence["tip"]
    if "merge_base" not in evidence:
        endpoint = f"repos/{base['repository']}/compare/{base['sha']}...{head}"
        common = _dict(_dict(transport.get(endpoint), endpoint).get("merge_base_commit"), endpoint).get("sha")
        if not isinstance(common, str) or HEAD_SHA.fullmatch(common) is None:
            raise WorkError("version merge base has no full revision")
        evidence["merge_base"] = common
    return base, evidence["merge_base"], head


def _version_report_field_only(transport: GitHubREST | None, pr: dict, spec: dict,
                               evidence: dict) -> bool:
    """Judge field-only confinement on the merge-base and head trees the file list describes.

    Evidence that cannot be read is recorded and makes the report unverifiable; it never
    makes the change owe. Content that was read but is not valid JSON still counts.
    """
    try:
        if transport is None:
            raise WorkError("version evidence needs the entrance's read-only GitHub transport")
        base, common, head = _version_merge_base(transport, pr, evidence)
        repository = ((pr.get("head") or {}).get("repo") or {}).get("full_name")
        if not isinstance(repository, str) or not repository:
            raise WorkError("version head repository is unavailable")
        before = _version_blob(transport, base["repository"], common, spec)
        after = _version_blob(transport, repository, head, spec)
    except (AttributeError, KeyError, OSError, TypeError, UnicodeError, ValueError, WorkError) as exc:
        evidence["field_only_error"] = (
            f"field-only version evidence for {spec['path']} field {spec['field']}: "
            f"{exc or type(exc).__name__}")
        return False
    try:
        return version_policy.only_version(before, after, spec)
    except (UnicodeError, ValueError):
        return False


def _version_coordinates(pr: dict, *, require_head_repository: bool = True) -> dict:
    coordinates = _pull_coordinates(pr)
    head = pr.get("head") or {}
    repository = (head.get("repo") or {}).get("full_name")
    if ((require_head_repository and (not isinstance(repository, str) or not repository))
            or HEAD_SHA.fullmatch(str(coordinates["head"])) is None):
        raise WorkError("version head repository or full SHA is unavailable")
    return {**coordinates, "head_repository": repository}


class _VersionContentError(WorkError):
    """Pinned version-file content needs a change, rather than another collection."""


def _version_path_absent(transport: GitHubREST, repository: str, sha: str, path: str) -> bool:
    segments = path.split("/")
    for index, segment in enumerate(segments):
        endpoint = f"repos/{repository}/git/trees/{sha}"
        tree = _dict(transport.get(endpoint), endpoint)
        if tree.get("truncated") is not False:
            raise WorkError("version file absence cannot be proved by an incomplete tree")
        entries = _list(tree.get("tree"), endpoint)
        names = [entry.get("path") for entry in entries]
        if (any(not isinstance(name, str) or not name or "/" in name for name in names)
                or len(set(names)) != len(names)):
            raise WorkError("version file absence has malformed or duplicate tree paths")
        entry = next((entry for entry in entries if entry["path"] == segment), None)
        if entry is None:
            return True
        if index == len(segments) - 1:
            return False
        if entry.get("type") in {"blob", "commit"}:
            return True
        sha = entry.get("sha")
        if entry.get("type") != "tree" or not isinstance(sha, str) or HEAD_SHA.fullmatch(sha) is None:
            raise WorkError("version file absence has an unreadable tree identity")
    return False


def _version_blob(transport: GitHubREST, repository: str, sha: str, spec: dict, *,
                  confirm_absence: bool = False) -> bytes:
    path = urllib.parse.quote(spec["path"], safe="/")
    endpoint = f"repos/{repository}/contents/{path}?ref={sha}"
    try:
        value = _dict(transport.get(endpoint), endpoint)
    except WorkError as exc:
        if (confirm_absence and getattr(exc, "http_status", None) == 404
                and _version_path_absent(transport, repository, sha, spec["path"])):
            raise _VersionContentError("declared version file is missing at the pinned revision") from exc
        raise
    if value.get("type") != "file" or value.get("encoding") != "base64":
        raise WorkError(f"declared version file is not a readable blob: {endpoint}")
    content = value.get("content")
    if not isinstance(content, str):
        raise WorkError(f"declared version file has no bytes: {endpoint}")
    return base64.b64decode("".join(content.split()), validate=True)


def _assess_version(state: WorkState, rules: dict, source: str,
                    transport: GitHubREST | None, *, view: str = "selected",
                    composition: bool = False, pinned_base: str | None = None,
                    policy_bytes: bytes | None = None) -> dict:
    report = _version_report(rules, source, view=view)
    if policy_bytes is not None:
        report["policy_sha256"] = hashlib.sha256(policy_bytes).hexdigest()
    spec = report["declaration"]
    if spec is None or report["status"] == "unverifiable":
        return report
    if state.pr is None and not composition:
        return report
    problem = None
    declared_changed = False
    evidence: dict = {}
    if state.pr is not None:
        paths, field_only, declared_changed, problem = _version_inventory(
            state, rules, spec, lambda: _version_report_field_only(transport, state.pr, spec, evidence))
        report.update(paths=paths, owed=True if paths else None if problem else False,
                      declared_field_only=field_only, declared_changed=declared_changed)
        head = state.pr.get("head") or {}
        report["head"] = {"repository": (head.get("repo") or {}).get("full_name"),
                          "sha": head.get("sha"), "value": None}
        base, _ = _gate_base(state.pr)
        report["base"] = {**base, "sha": None, "value": None} if base else None
        if problem and not composition:
            return _version_unknown(report, problem)
        if evidence.get("field_only_error"):
            # Unread evidence leaves owing unknown; recollect rather than count the file.
            report["owed"] = None
            return _version_unknown(report, evidence["field_only_error"])
    try:
        if transport is None:
            raise WorkError("version evidence needs the entrance's read-only GitHub transport")
        if state.pr is not None:
            require_head_repository = composition or report["owed"] is not False or declared_changed
            expected = _version_coordinates(state.pr, require_head_repository=require_head_repository)
            # Confirm inventory identity even when no path matches.
            pull_endpoint = f"repos/{state.repo}/pulls/{state.pr['number']}"
            current = _dict(transport.get(pull_endpoint), pull_endpoint)
            if _version_coordinates(current, require_head_repository=require_head_repository) != expected:
                raise WorkError("version PR identity moved after inventory collection")
            if not report["owed"] and not composition and not declared_changed:
                report.update(status="not-required", message=(
                    "Complete PR inventory matches no use-rule path; no version bump is owed. "
                    "Base/head version values were not needed or read."))
                return report
            fresh_tip = _floor_base_tip(transport, state.pr)
            if "tip" in evidence and evidence["tip"][0]["sha"] != fresh_tip[0]["sha"]:
                raise WorkError("version base tip moved during collection")
            evidence["tip"] = fresh_tip
            base, base_endpoint = fresh_tip
            basis = "actual PR base tip"
        else:
            repository_endpoint = f"repos/{state.repo}"
            repository = _dict(transport.get(repository_endpoint), repository_endpoint)
            ref = repository.get("default_branch")
            if not isinstance(ref, str) or not ref:
                raise WorkError("repository default branch is unavailable before first build")
            base, base_endpoint = _floor_base_tip(transport, {
                "base": {"ref": ref, "repo": {"full_name": state.repo, "id": repository.get("id")}}})
            basis = "default-branch tip before a PR exists"
        report["base"] = {**base, "basis": basis, "value": None}
        if pinned_base is not None and base["sha"] != pinned_base:
            raise WorkError("version base tip differs from the pinned merge obligation; retry composition")
        try:
            content = _version_blob(transport, base["repository"], base["sha"], spec)
            report["base"]["value"] = version_policy.document(content, spec)[spec["field"]]
            report["target"] = version_policy.increment(content, spec)
        except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
            raise WorkError(f"base version evidence for {spec['path']} field {spec['field']}: {exc}") from exc
        unowed = state.pr is not None and not report["owed"] and not composition
        if unowed:
            report["target"] = report["base"]["value"]
        head_problem = None
        if not composition:
            try:
                content = _version_blob(transport, expected["head_repository"], expected["head"], spec,
                                        confirm_absence=True)
            except _VersionContentError as exc:
                head_problem = str(exc)
            except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
                raise WorkError(f"head version evidence for {spec['path']} field {spec['field']}: {exc}") from exc
            else:
                try:
                    report["head"]["value"] = version_policy.document(content, spec)[spec["field"]]
                except (UnicodeError, ValueError) as exc:
                    head_problem = str(exc)
        if unowed and head_problem is None and report["head"]["value"] != report["base"]["value"]:
            # Row 3: only a head that differs from the base tip needs the merge base, to show
            # it kept a value it never touched. A merge-base value that cannot be read as a
            # version cannot show that, so the head counts as moved.
            try:
                _, common, _ = _version_merge_base(transport, state.pr, evidence)
                content = _version_blob(transport, base["repository"], common, spec)
            except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
                raise WorkError(f"merge-base version evidence for {spec['path']} field {spec['field']}: {exc}") from exc
            try:
                kept = version_policy.document(content, spec)[spec["field"]]
            except (UnicodeError, ValueError):
                kept = None
            report["merge_base"] = {"sha": common, "value": kept}
        confirmed = _dict(transport.get(base_endpoint), base_endpoint)
        if _dict(confirmed.get("object"), base_endpoint).get("sha") != base["sha"]:
            raise WorkError("version base tip moved during collection")
        if state.pr is not None:
            confirmed_pull = _dict(transport.get(pull_endpoint), pull_endpoint)
            if _version_coordinates(confirmed_pull) != expected:
                raise WorkError("version PR identity moved during collection")
        if composition:
            return report
        if head_problem is not None:
            return _version_unknown(
                report, f"head version evidence for {spec['path']} field {spec['field']}: {head_problem}",
                builder_repair=True)
        if unowed:
            head, held = report["head"]["value"], report["base"]["value"]
            kept = (report.get("merge_base") or {}).get("value")
            if head != held and head != kept:
                unread = (", and the merge base's value cannot be read to show it was kept"
                          if kept is None else "")
                report.update(status="blocked", met=False, unowed=True, message=(
                    f"{spec['path']} field {spec['field']}: no version is owed; head {head} "
                    f"moves the base's value {held}{unread}; restore {held}."))
            else:
                report.update(status="not-required", unowed=False, message=(
                    "no version is owed; the declared field holds the base's value" if head == held else
                    "no version is owed; the declared field is unchanged from the merge base"))
            return report
        met = version_policy.parts(report["head"]["value"]) >= version_policy.parts(report["target"])
        report.update(status="satisfied" if met else "blocked", met=met,
                      message=f"{spec['path']} field {spec['field']}: base {report['base']['value']}, "
                              f"head {report['head']['value']}, target {report['target']}; "
                              + ("owed version is met." if met else "owed version is below target."))
    except (AttributeError, KeyError, OSError, TypeError, UnicodeError, ValueError, WorkError) as exc:
        return _version_unknown(report, str(exc) or type(exc).__name__)
    return report


def _version_obligation_refusal(state: WorkState, stage: str) -> Decision | None:
    report = state.version_obligation or {}
    if report.get("status") not in VERSION_REFUSALS:
        return None
    spec = report.get("declaration")
    spec = spec if isinstance(spec, dict) else {}
    context = (f"{spec.get('path')} field {spec.get('field')}: "
               f"base {(report.get('base') or {}).get('value')}, "
               f"head {(report.get('head') or {}).get('value')}, target {report.get('target')}.")
    if report["status"] == "blocked" and report.get("unowed"):
        problem = report["message"]
        prefix = f"{spec.get('path')} field {spec.get('field')}: "
        if problem.startswith(prefix):
            problem = problem[len(prefix):]
    elif report["status"] == "blocked":
        problem = "owed version is below target."
    else:
        problem = report.get("error") or report["message"]
        for side in ("base", "head"):
            prefix = f"{side} version evidence for {spec.get('path')} field {spec.get('field')}: "
            if problem.startswith(prefix):
                problem = f"{side} version evidence: " + problem[len(prefix):]
                break
    remedy = (f"Return this repair to the builder with run build, then retry {stage}."
              if _version_needs_builder(report) else f"Recollect version evidence and retry {stage}.")
    return Decision(stage, False, None, "version-obligation-" + report["status"],
                    f"{stage}: {context} {problem} {remedy}", status="holder-owned")


def _verify_version_identity(transport: GitHubREST, state: WorkState, pr: dict, *,
                             performed: str = "") -> None:
    report = state.version_obligation or {}
    if report.get("declaration") is None:
        return
    try:
        coordinates = _version_coordinates(
            pr, require_head_repository=report.get("owed") is not False or bool(report.get("declared_changed")))
        head, basis = report.get("head") or {}, report.get("base") or {}
        if (coordinates["head"] != head.get("sha")
                or coordinates["head_repository"] != head.get("repository")
                or any(coordinates["base"].get(key) != basis.get(key)
                       for key in ("repository", "repository_id", "ref"))):
            raise WorkError("version head repository, head or base identity moved")
        if report.get("owed") or (report.get("base") or {}).get("sha"):
            base, _ = _floor_base_tip(transport, pr)
            expected = report.get("base") or {}
            if any(base.get(key) != expected.get(key) for key in ("repository", "repository_id", "ref", "sha")):
                raise WorkError("version base tip moved")
    except (AttributeError, KeyError, TypeError, ValueError, WorkError) as exc:
        state.version_obligation = _version_unknown(dict(report), str(exc))
        error = WorkError(str(exc) + ("; " + performed if performed else "")
                          + "; recollect version evidence and retry before completion")
        error.version_obligation = state.version_obligation
        raise error from exc


def _compose_version_instruction(state: WorkState, transport: GitHubREST | None,
                                 rules: dict | None, source: str,
                                 obligation: MergeObligation | None = None) -> str:
    if rules is None:
        return ""
    report = _assess_version(state, rules, source, transport, composition=True,
                             pinned_base=obligation.pinned if obligation else None,
                             policy_bytes=state.readiness_policy[1] if state.readiness_policy else None)
    if report["status"] == "undeclared":
        return ""
    if report["status"] == "unverifiable" or report["target"] is None:
        error = WorkError("Cannot compose the conditional version instruction: " + report["message"])
        error.version_obligation = report
        raise error
    spec, base = report["declaration"], report["base"]
    groups = [{"include": rule["include"], "exclude": rule["exclude"]} for rule in rules["rules"]]
    prescribed = obligation.version_adjustment if obligation is not None else None
    reason = f" ({prescribed['reason']})" if prescribed is not None and prescribed.get("reason") else ""
    # A prescription settles only the merge commit; later work in the turn can change what
    # the final diff owes, so both final-diff branches below always stay in force.
    prescription = (f"The merge obligation's prescribed version value {prescribed['value']} governs "
                    f"the merge commit{reason}; the final-diff rules here govern what you return. "
                    if prescribed is not None else "")
    return (f" Conditional version obligation: JSON file {json.dumps(spec['path'])}, top-level field "
            f"{json.dumps(spec['field'])}; {base['basis']} {base['repository']}:{base['ref']} "
            f"at {base['sha']} carries {base['value']}; target {report['target']} "
            f"({spec['increment']} increment, lower parts reset). " + prescription +
            "If the final PR diff touches a path matched by these use-rule groups, including removals "
            "and both names of a rename, set that field to the target; retain a valid value already "
            "at least that target and do not downgrade it. An installed copy keyed on an unmoved "
            "version misses the shipped change. Excludes apply within their own group only: "
            + json.dumps(groups, ensure_ascii=True, sort_keys=True)
            + ". The declared file counts only when it changes beyond that field; a change confined "
            "to the field owes nothing by itself. If the final PR diff owes no version, keep the field "
            f"at the base's value {base['value']}; a pull request that owes none but moves it is "
            "returned before readiness and proof."
            + " Current matching paths: " + json.dumps(report["paths"], ensure_ascii=True) + ".")


def _read_policy_state(transport: GitHubREST, repo: str, issue_number: int,
                       config: WorkConfig, rules: dict[str, object] | None,
                       source: str, *, view: str = "selected",
                       policy_bytes: bytes | None = None) -> WorkState:
    """Add report context to collection errors without returning partial state."""
    try:
        state = read_state(transport, repo, issue_number, config)
        if rules is not None:
            state.version_obligation = _assess_version(state, rules, source, transport,
                                                       view=view, policy_bytes=policy_bytes)
        return state
    except (OSError, UnicodeError, ValueError, WorkError) as exc:
        declaration = raw_output.evaluate(rules or {}, source)
        failure = getattr(exc, "file_inventory_error", None)
        if failure is not None:
            absence = " " + str(declaration["message"]) if declaration["status"] == "undeclared" else ""
            exc.raw_output = raw_output.report(
                "unverifiable", str(failure) + "; recollect the PR file inventory and retry." + absence,
                source, declaration["patterns"],
            )
        else:
            exc.raw_output = declaration
        report = _version_report(rules or {}, source, view=view)
        if policy_bytes is not None:
            report["policy_sha256"] = hashlib.sha256(policy_bytes).hexdigest()
        partial = getattr(exc, "version_pr", None)
        if isinstance(partial, dict):
            head = partial.get("head") or {}
            report["head"] = {"repository": (head.get("repo") or {}).get("full_name"),
                              "sha": head.get("sha"), "value": None}
            base, _ = _gate_base(partial)
            report["base"] = {**base, "sha": None, "value": None} if base else None
        if report["status"] != "undeclared":
            report = _version_unknown(report, str(exc))
        exc.version_obligation = report
        raise


def _raw_output_refusal(state: WorkState, stage: str) -> Decision | None:
    report = state.raw_output or {}
    if report.get("status") not in raw_output.REFUSALS:
        return None
    remedy = (
        "Have the builder remove every named file from the PR change and return its "
        f"raw-output summary; then rerun {stage}."
        if report["status"] == "blocked" else
        f"Recollect the selected policy and complete PR file inventory, then retry {stage}."
    )
    return Decision(stage, False, None, "raw-output-" + str(report["status"]),
                    f"{stage} at head {_head_sha(state)} with policy {report.get('policy')}: "
                    + str(report["message"]) + " " + remedy, status="holder-owned")


def _public_source(state: WorkState, item: dict[str, object], kind: str,
                   *, revision: str | None = None) -> dict[str, object]:
    timestamp = item.get("created_at") or item.get("submitted_at")
    item_revision = item.get("commit_id")
    return {
        "kind": kind,
        "repository": state.repo,
        "id": item.get("id"),
        "url": item.get("html_url") if isinstance(item.get("html_url"), str) else None,
        "author": _author(item),
        "timestamp": str(timestamp) if isinstance(timestamp, str) else None,
        "revision": (
            str(item_revision) if isinstance(item_revision, str) else revision
        ),
    }


def _marker_source(state: WorkState, marker: Marker) -> dict[str, object]:
    return {
        "kind": marker.surface,
        "repository": state.repo,
        "id": int(marker.source_id) if marker.source_id and marker.source_id.isdigit()
        else marker.source_id,
        "url": marker.url,
        "author": marker.author,
        "timestamp": marker.timestamp,
        "revision": marker.attributes.get("head"),
    }


def _review_notice(body: str) -> str | None:
    leading_nonblank = "\n".join(
        line for line in body.splitlines() if line.strip()
    ).splitlines()[:3]
    lead = "\n".join(leading_nonblank)
    for name, pattern in REVIEW_NOTICE_PATTERNS:
        subject = body if name == "Running" else lead
        if pattern.search(subject):
            return name
    return None


def _connected_review_run_id(review: dict[str, object]) -> int:
    status = review.get("state")
    if (not isinstance(status, str) or status not in COMPLETED_REVIEWS
            or not isinstance(review.get("submitted_at"), str)
            or not review["submitted_at"]):
        raise WorkError("not a submitted completed pull-request review")
    commit = review.get("commit_id")
    if not isinstance(commit, str) or HEAD_SHA.fullmatch(commit) is None:
        raise WorkError("review has no full commit identity")
    body = str(review.get("body") or "")
    trailing = next((line for line in reversed(body.splitlines()) if line.strip()), "")
    match = CONNECTED_REVIEW_RUN.fullmatch(trailing)
    if match is None:
        raise WorkError("review has a missing or malformed trailing run marker")
    try:
        return int(match.group(1))
    except ValueError as exc:
        raise WorkError("review run id is invalid") from exc


def _connected_review_run_error(repo: str, run_id: int, run: object) -> str | None:
    if (not isinstance(run, dict) or type(run.get("id")) is not int
            or run["id"] != run_id):
        return "workflow run id does not match the review marker"
    repository = run.get("repository")
    name = repository.get("full_name") if isinstance(repository, dict) else None
    if not isinstance(name, str) or name.lower() != repo.lower():
        return "workflow run belongs to another or unidentified repository"
    path = run.get("path")
    if not isinstance(path, str) or path.split("@", 1)[0] != CONNECTED_REVIEW_PATH:
        return "workflow run is not the fixed connected-review workflow file"
    event = run.get("event")
    if event != "pull_request_target":
        return "workflow run was not triggered by pull_request_target"
    return None


def _connected_review_jobs(transport: GitHubREST, endpoint: str) -> list[dict[str, object]]:
    pages = transport.get(endpoint, paginate=True)
    if isinstance(pages, dict):
        pages = [pages]
    if not isinstance(pages, list) or not pages:
        raise WorkError(f"GitHub jobs GET returned no object pages for {endpoint}")
    jobs: list[dict[str, object]] = []
    totals: set[int] = set()
    for value in pages:
        page = _dict(value, endpoint)
        count = page.get("total_count")
        if type(count) is not int or count < 0:
            raise WorkError(f"GitHub jobs GET returned an invalid total_count for {endpoint}")
        totals.add(count)
        jobs.extend(_list(page.get("jobs"), endpoint))
    if totals != {len(jobs)}:
        raise WorkError(f"GitHub jobs GET returned incomplete or inconsistent pages for {endpoint}")
    return jobs


def _connected_review_receipt_error(state: WorkState, review: dict[str, object]) -> str | None:
    try:
        run_id = _connected_review_run_id(review)
    except WorkError as exc:
        return str(exc)
    evidence = state.connected_review_runs.get(run_id)
    if evidence is None:
        return "workflow run evidence was not collected"
    if evidence.error is not None:
        return evidence.error
    problem = _connected_review_run_error(state.repo, run_id, evidence.run)
    if problem is not None:
        return problem
    if evidence.run.get("head_sha") != review["commit_id"]:
        return "workflow run head does not match the review commit"
    if not any(type(job.get("run_id")) is int and job["run_id"] == run_id
               and is_review_job(job.get("name")) and job.get("status") == "completed"
               and job.get("conclusion") == "success" for job in evidence.jobs):
        return "workflow run has no completed successful review job in any attempt"
    return None


def _collect_connected_review_runs(transport: GitHubREST, state: WorkState) -> None:
    if ACTIONS_REVIEWER not in {login.lower() for login in state.config.connected_reviewers}:
        return
    for review in state.reviews:
        if (_author(review) != ACTIONS_REVIEWER
                or _review_notice(str(review.get("body") or "")) is not None):
            continue
        try:
            run_id = _connected_review_run_id(review)
        except WorkError as exc:
            problem = str(exc)
        else:
            if run_id not in state.connected_review_runs:
                evidence = ReviewRunEvidence()
                state.connected_review_runs[run_id] = evidence
                endpoint = f"repos/{state.repo}/actions/runs/{run_id}"
                try:
                    evidence.run = _dict(transport.get(endpoint), endpoint)
                    evidence.error = _connected_review_run_error(state.repo, run_id, evidence.run)
                    if evidence.error is None:
                        evidence.jobs = _connected_review_jobs(
                            transport, f"{endpoint}/jobs?filter=all&per_page=100"
                        )
                except (KeyError, OSError, UnicodeError, ValueError, WorkError,
                        subprocess.SubprocessError) as exc:
                    evidence.error = f"cannot read review workflow evidence: {exc}"
            problem = _connected_review_receipt_error(state, review)
        if problem is not None:
            state.collection_diagnostics.append({
                "code": "connected-review-receipt-unproven",
                "message": f"{ACTIONS_REVIEWER} review {review.get('id')}: {problem}",
                "source": _public_source(state, review, "review"),
            })


def _reviewer_receipts(state: WorkState) -> list[dict[str, object]]:
    receipts: list[dict[str, object]] = []
    for reviewer in sorted(state.config.connected_reviewers):
        receipt = None
        notices: list[str] = []
        for kind, items in (
                ("review", state.reviews), ("review-comment", state.review_comments)):
            for item in items:
                if _author(item) != reviewer.lower():
                    continue
                notice = (
                    _review_notice(str(item.get("body") or ""))
                    if kind == "review" else None
                )
                if notice is not None:
                    if notice not in notices:
                        notices.append(notice)
                    continue
                if reviewer.lower() == ACTIONS_REVIEWER and (
                        kind != "review" or _connected_review_receipt_error(state, item) is not None):
                    continue
                receipt = _public_source(state, item, kind)
                break
            if receipt is not None:
                break
        if receipt is None:
            for item in state.pr_comments:
                if _author(item) != reviewer.lower():
                    continue
                notice = _review_notice(str(item.get("body") or ""))
                if notice is None:
                    if reviewer.lower() == ACTIONS_REVIEWER:
                        continue
                    receipt = _public_source(state, item, "pull-request-comment")
                    break
                if notice not in notices:
                    notices.append(notice)
        receipts.append({
            "login": reviewer,
            "result": "present" if receipt else "notice-only" if notices else "missing",
            "source": receipt,
            "notices": notices,
        })
    return receipts


def _reviewer_ran(state: WorkState) -> bool:
    return all(item["result"] == "present" for item in _reviewer_receipts(state))


def cloud_replies(text: str) -> list[dict]:
    """The replies a cloud review-disposition returned, from its report's one reply block."""
    blocks = re.findall(r"(?ms)^```" + re.escape(CLOUD_REPLIES_FENCE) + r"[ \t]*\r?\n(.*?)^```[ \t]*\r?$", text)
    if len(blocks) != 1:
        raise ValueError(f"the report holds {len(blocks)} `{CLOUD_REPLIES_FENCE}` blocks, not one")
    try:
        value = json.loads(blocks[0])
    except ValueError as exc:
        raise ValueError(f"the `{CLOUD_REPLIES_FENCE}` block is not JSON: {exc}") from exc
    replies = value.get("replies") if isinstance(value, dict) and value.get("schema_version") == 1 else None
    if not isinstance(replies, list):
        raise ValueError(f"the `{CLOUD_REPLIES_FENCE}` block has no schema 1 `replies` list")
    for reply in replies:
        target = reply.get("target") if isinstance(reply, dict) else None
        thread = target.get("thread") if isinstance(target, dict) else None
        conversation = target.get("conversation") if isinstance(target, dict) else None
        if (not isinstance(reply, dict) or not isinstance(reply.get("body"), str) or not reply["body"].strip()
                or not ((isinstance(thread, int) and not isinstance(thread, bool)) or conversation is True)):
            raise ValueError(f"a `{CLOUD_REPLIES_FENCE}` reply needs a thread or conversation target and a body")
    return replies


def _cloud_replies_pending(state: WorkState) -> str | None:
    """The holder's step after a cloud review-disposition returns, while a returned reply is unposted.

    A cloud run posts nothing, so its replies wait in its report's reply block. A reply counts as
    posted once a marker producer has replied in its thread, or posted its text in the pull
    request's conversation, after the run completed. A thread left unresolved is the thread check's.
    Design: lib/DESIGN.md#the-cloud-route
    """
    if state.pr is None:
        return None
    bundles = _matching_bundles(f"{state.repo}#{state.issue_number}", {"review-disposition"},
                                state.record_root or records.default_record_root())
    if not bundles:
        return None
    completed, path, request, run = bundles[-1]
    if request.get("route") != "cloud":
        return None
    finished = _time(run.get("completed_at"))
    if finished is None:
        return None
    result = run.get("result") or {}
    output = result.get("published_output") or result.get("source_output")
    step = (f"The cloud review-disposition {path} returned its replies in {output}, in its "
            f"`{CLOUD_REPLIES_FENCE}` block. Post each reply exactly as returned, to the thread or the "
            "pull-request conversation it names, resolve each thread you answer, and post the completion "
            "marker where a reply carries it. A cloud run posts nothing on the pull request, so the holder "
            "posts its replies.")
    try:
        replies = cloud_replies(Path(output).read_text(encoding="utf-8"))
    except (OSError, TypeError, ValueError) as exc:
        return f"{step} Its replies can't be read: {exc}."
    producer_posts = [
        item for item in [*state.review_comments, *state.pr_comments]
        if _author(item) in state.config.marker_producers
        and (_time(item.get("created_at") if isinstance(item.get("created_at"), str) else None)
             or finished) > finished]
    unposted = []
    for reply in replies:
        thread = reply["target"].get("thread")
        if thread is not None:
            posted = any(item.get("in_reply_to_id") == thread for item in producer_posts)
        else:
            posted = any(item.get("in_reply_to_id") is None and isinstance(item.get("body"), str)
                         and item["body"].strip() == reply["body"].strip() for item in producer_posts)
        if not posted:
            unposted.append(f"thread {thread}" if thread is not None else "the conversation")
    if not unposted:
        return None
    return f"{step} Not yet posted: {', '.join(unposted)}."


def _undisposed_threads(state: WorkState) -> tuple[list[int], list[str]]:
    replies: dict[int, list[dict[str, object]]] = {}
    for item in state.review_comments:
        parent = item.get("in_reply_to_id")
        if isinstance(parent, int):
            replies.setdefault(parent, []).append(item)
    missing: list[int] = []
    ignored: set[str] = set()
    for item in state.review_comments:
        identity = item.get("id")
        if not isinstance(identity, int) or item.get("in_reply_to_id") is not None:
            continue
        if _author(item) not in state.config.connected_reviewers:
            continue
        disposed = False
        for reply in replies.get(identity, []):
            if not _disposition(str(reply.get("body") or "")):
                continue
            author = _author(reply)
            if author in state.config.marker_producers:
                disposed = True
            else:
                ignored.add(author)
        if not disposed:
            missing.append(identity)
    return missing, sorted(ignored)


def _panel_next(state: WorkState, lane: str) -> str | None:
    if lane in {"connected", "mechanical"}:
        return None
    paths = state.changed_paths
    if lane == "routine-panel":
        stages = ["cold-pass"]
        if any(path.startswith("skills/") and path.endswith(".md") for path in paths):
            stages.append("revision-diff")
        stages.extend(("defense", "floor-fixes"))
    else:
        stages = ["four-seat-panel", "defense", "judge", "floor-fixes"]
    completed = {
        marker.attributes.get("stage") for marker in state.markers
        if marker.name == "panel-stage" and marker.attributes.get("status") == "complete"
    }
    return next((stage for stage in stages if stage not in completed), None)


def _ignored_marker_suffix(state: WorkState) -> str:
    authors = sorted({marker.author for marker in state.ignored_markers})
    return f";ignored-marker-from={','.join(authors)}" if authors else ""


def _ignored_disposition_suffix(state: WorkState) -> str:
    _missing, authors = _undisposed_threads(state)
    authors = sorted(set(authors) | set(_body_findings(state).ignored_authors))
    return f";ignored-disposition-from={','.join(authors)}" if authors else ""


def _body_findings(state: WorkState) -> review_findings.Classification:
    number = state.pr.get("number") if state.pr else None
    return review_findings.classify(
        state.repo, number if isinstance(number, int) else 0,
        [review for review in state.reviews if not _review_notice(str(review.get("body") or ""))],
        state.review_comments, state.pr_comments,
        state.config.connected_reviewers, state.config.marker_producers, _disposition,
    )


def _body_disposition_detail(state: WorkState, bodies: review_findings.Classification) -> str:
    assert state.pr is not None
    details = [
        f"{finding.reviewer} {finding.identity}: "
        + ", ".join(review_findings.review_url(state.repo, state.pr["number"], source)
                    for source in finding.sources)
        for finding in bodies.missing_findings
    ]
    details.extend(
        "unidentified: "
        + review_findings.review_url(state.repo, state.pr["number"], item.review)
        + " (" + "; ".join(item.reasons) + ")"
        for item in bodies.missing_reviews
    )
    return "; ".join(details)


def _ignored_product_incident_suffix(state: WorkState) -> str:
    authors = sorted({
        author
        for text, author in state.issue_sources
        if author not in state.config.marker_producers
        and any(match.group(1).lower() in state.config.product_repositories
                for match in ISSUE_URL.finditer(text))
    })
    return f";ignored-product-incident-from={','.join(authors)}" if authors else ""


# Design: lib/DESIGN.md#the-cold-reader (COLD_READING_REVIEW through _seat_report)

COLD_READING_REVIEW = (
    "A cold reader who never saw the issue, the brief or the pull request read this change, and the "
    "holder posted its account below with the holder's review against the brief. Review the account "
    "for the reasons you decided while building, and list each misreading. Fix every flag the holder "
    "didn't accept, every misreading you list and every misreading the holder lists, in the code or in "
    "the design document "
    "or decision record, preferring the code. Where the account says `Can tell: no`, write the "
    "decision record the change then owes, or, where it already writes one, make that record say why. "
    "Never edit or restate the account. A flag the entrance lists as outside the change needs nothing. "
    "Return your review of it."
)


def _cold_reading_source(state: WorkState) -> Path:
    return state.record_root or records.default_record_root().expanduser().resolve()


def _records_home(state: WorkState | None) -> Path:
    """The entrance's records, where `tree`, `run use` and the cold reader keep every tree's record."""
    # One derivation, so `run use` and the gate find a record where the tree's builder put it.
    store = _cold_reading_source(state) if state is not None else (
        records.default_record_root().expanduser().resolve())
    return store.parent


def _cold_readings(state: WorkState, refused: list[dict[str, object]] | None = None) -> list[dict[str, object]]:
    """Every reading of this pull request whose return passes the current form check, oldest first.

    `refused`, when given, gathers this pull request's returns the form check refuses, oldest first,
    each with its first form error, so an `open` quoting one can be told why it isn't a reading.
    """
    work = f"{state.repo}#{state.issue_number}"
    store = _cold_reading_source(state)
    damaged = _damaged_cold_reader_record(store, work)
    if damaged is not None:
        raise WorkError(f"cold-reader record cannot be parsed: {damaged}")
    pr = state.pr or {}
    number, branch = pr.get("number"), (pr.get("head") or {}).get("ref")
    readings = []
    for completed, path, request, run in _matching_bundles(work, {"cold-reader"}, store):
        # Another pull request for the same issue has its own change, so its readings don't count here.
        if "lineage_pull_request" in request or "lineage_branch" in request:
            if request.get("lineage_pull_request") != number or request.get("lineage_branch") != branch:
                continue
        source = _retained_return_path((completed, path, request, run))
        root = request.get("root")
        # A damaged record could hide the reading it holds, so it holds the gate instead of vanishing.
        if source is None or not isinstance(root, str):
            raise WorkError(f"cold-reader bundle lacks its retained return or reading root: {path}")
        try:
            returned = source.read_text("utf-8")
            metadata = cold_reader.load_metadata(cold_reader.reading_record(Path(root), _records_home(state)))
        except (OSError, UnicodeError, cold_reader.ColdReaderError) as exc:
            raise WorkError(f"cold-reader bundle cannot be read: {path}: {exc}") from exc
        # The current form check refuses this return, so it isn't a reading, whatever the stage said when it ran.
        errors = cold_reader.account_errors(metadata, returned)
        if errors:
            if refused is not None:
                refused.append({"id": path, "completed_at": completed, "request": request, "return": returned,
                                "head": metadata.get("head"), "error": errors[0]})
            continue
        # An entrance older than the lineage rule records none; such a reading counts only when this
        # change's history holds the head it read.
        if "lineage_branch" not in request and not _cold_reading_in_history(state, metadata.get("head"), path):
            continue
        account = cold_reader.parse_account(returned, cold_reader.mode_of(metadata))
        readings.append({"id": path, "completed_at": completed, "request": request, "run": run,
                         "return": returned, "coverage": metadata["coverage"], "record": metadata,
                         "whole": bool(metadata.get("whole")), "head": metadata.get("head"),
                         "account": account, "flags": cold_reader.reading_flags(metadata, account)})
    # A first reading owes two accounts, so a round left with one, its other seat failed or still reading, is no
    # reading yet: the gate orders the first reading again rather than close on one reader.
    seats: dict[str, int] = {}
    for reading in readings:
        # Only the stage seals a reader, and only it launches a pair; a record with none is a round of its own.
        if reading["record"].get("reader") and cold_reader.mode_of(reading["record"]) == "first":
            seats[cold_reader.round_of(reading["record"])] = seats.get(cold_reader.round_of(reading["record"]), 0) + 1
    return [reading for reading in readings if seats.get(cold_reader.round_of(reading["record"]), 2) >= 2]


def _damaged_cold_reader_record(store: Path, work: str) -> Path | None:
    """A cold-reader run or request record that won't parse, so its reading can't be judged."""
    if not store.is_dir():
        return None
    slug = re.sub(r"[^A-Za-z0-9]+", "-", work).strip("-").lower()
    index = lifecycle.store_index(store)
    if index is None:
        run_paths = store.rglob("*.run.json")
        pair = lambda run_path, request_path: (_json_object(run_path), _json_object(request_path))
    else:
        # Design: lib/DESIGN.md#the-entrances-work-before-a-launch
        # A parsed request for another stage or change can never name a damaged cold-reader record,
        # so only damaged requests and this change's cold-reader requests are kept, and only the
        # latter's runs are read.
        listed = set(index.requests_listing())
        kept = {path: value for path, _raw, value in index.requests(
            where=lambda value: not isinstance(value, dict)
            or (value.get("stage") == "cold-reader" and str(value.get("work") or "").lower() == work.lower()))}
        run_paths = index.runs_listing()

        def pair(run_path, request_path):
            if request_path in listed and request_path not in kept:
                return {}, {}
            request = kept.get(request_path)
            if not isinstance(request, dict):
                return None, None
            run = index.run(run_path)[1]
            return (run if isinstance(run, dict) else None), request
    for run_path in run_paths:
        request_path = run_path.with_name(run_path.name.removesuffix(".run.json") + ".request.json")
        run, request = pair(run_path, request_path)
        if run is not None and request is not None:
            continue
        if request is not None:
            if request.get("stage") == "cold-reader" and str(request.get("work") or "").lower() == work.lower():
                return run_path
        elif "cold-reader" in run_path.parent.name.lower() and slug in run_path.parent.name.lower():
            return request_path
    return None


def _cold_reading_in_history(state: WorkState, head: object, bundle: str) -> bool:
    current = _head_sha(state)
    if current is None:
        return True  # With no pull request there is no change for another one's reading to stand in for.
    if not isinstance(head, str) or state.holder_root is None:
        raise WorkError(f"cannot place cold-reader bundle in this change's history: {bundle}")
    result = _git(["merge-base", "--is-ancestor", head, current], state.holder_root)
    if result.returncode not in {0, 1}:
        raise WorkError(f"cannot place cold-reader bundle in this change's history: {bundle}: "
                        f"{_git_failure(result)}")
    return result.returncode == 0


def _cold_reading_marker_error(state: WorkState, marker: Marker) -> str | None:
    """Tie an `open` reading to the seat return it quotes whole; a hand-corrected account fails.

    Correcting the account would hide the gap the reading exists to find.
    """
    refused: list[dict[str, object]] = []
    try:
        found = _cold_readings(state, refused)
    except WorkError as exc:
        return f"cold-reading unverifiable: {exc}"
    posted = _time(marker.timestamp)
    # Without its posting time a marker can't be ordered against the reading it claims.
    if posted is None:
        return "cold-reading marker has no posting time"
    readings = [reading for reading in found if _time(reading["completed_at"]) <= posted]
    if marker.attributes["status"] == "open":
        readings = [reading for reading in readings
                    if _return_match_length(reading["return"], marker.body)]
        if not readings:
            # A holder told only that its quote differs goes looking for a copying error, not the refusal.
            try:
                quoted = [entry for entry in refused if _time(entry["completed_at"]) <= posted
                          and _return_match_length(entry["return"], marker.body)
                          and ("lineage_branch" in entry["request"]
                               or _cold_reading_in_history(state, entry["head"], entry["id"]))]
            except WorkError as exc:
                return f"cold-reading unverifiable: {exc}"
            if quoted:
                return ("cold-reading account quotes a cold-reader return the form check refuses, so it is "
                        "not a reading: " + quoted[-1]["error"])
            return "cold-reading account differs from every retained cold-reader return"
    if not readings:
        return "no cold-reader return precedes this cold-reading marker"
    key = (marker.source_order, marker.occurrence_order)

    def staffed(reading: dict) -> bool:
        run = reading["run"]
        qualification = run.get("staffing_qualification")
        reason = qualification.get("same_vendor_reason") if isinstance(qualification, dict) else None
        return ((run.get("staffing_status"), reason)
                == (marker.attributes["staffing_status"], marker.attributes.get("same_vendor_reason")))
    if marker.attributes["status"] == "open":
        # Two readers of a round can return the same account, so an `open` binds a reading no earlier valid `open` bound.
        bound = {reading_id for earlier, reading_id in state.bound_opens.items() if earlier < key}
        unbound = [reading for reading in readings if reading["id"] not in bound]
        if not unbound:
            return "cold-reading account quotes a cold-reader return an earlier open already posted"
        # Where readers returned the same account, the line naming the reader and the staffing tell them apart.
        selected = max(reversed(unbound), key=lambda reading: (_reader_label(reading) in marker.body, staffed(reading)))
        if marker.attributes["head"] != selected["head"]:
            return "cold-reading open head differs from the head its reading read"
        _accepted, errors = cold_reader.acceptances(marker.body, selected["flags"])
        if errors:
            return "cold-reading " + errors[0]
    else:
        # A `clean` closes the latest round, whose readers can be staffed differently, so it is checked against the one
        # whose staffing it names.
        members = [reading for reading in readings
                   if cold_reader.round_of(reading["record"]) == cold_reader.round_of(readings[-1]["record"])]
        selected = max(reversed(members), key=staffed)
    run = selected["run"]
    if run.get("staffing_status") != marker.attributes["staffing_status"]:
        return "cold-reading staffing disagrees with its seat bundle"
    qualification = run.get("staffing_qualification")
    reason = qualification.get("same_vendor_reason") if isinstance(qualification, dict) else None
    if marker.attributes.get("same_vendor_reason") != reason:
        return "cold-reading same-vendor reason disagrees with its seat bundle"
    # Recorded only once every check passes, so a set-aside `open` reserves nothing for a corrected one.
    state.selected_bundles[key] = (selected["completed_at"], selected["id"], selected["request"], selected["run"])
    if marker.attributes["status"] == "open":
        state.bound_opens[key] = selected["id"]
    return None


def _cold_reading_due(state: WorkState) -> bool:
    """A reading is owed once a builder turn exists: without one, no builder can be resumed for its fixes."""
    if any(marker.name == "builder-session" for marker in state.issue_markers):
        return True
    try:
        # A stretch carries the builder route's build turns, so it makes a reading due as a build does.
        inventory = lifecycle.launch_bundles(
            _cold_reading_source(state), f"{state.repo}#{state.issue_number}",
            RESUME_SOURCE_STAGES["build"] | {"stretch"}, include_missing_stage=True)
    except (OSError, ValueError, WorkError):
        return True  # The gate fails closed: an unreadable inventory can't prove no builder ran.
    return any(not build_reach.never_launched(row[3]) for row in inventory)


def _builder_turn_after(state: WorkState, opened: Marker | list[Marker]) -> tuple | None:
    """The completed builder turn launched after every `open` of `opened` whose frozen prompt carried each."""
    opens = opened if isinstance(opened, list) else [opened]
    times = [_time(marker.timestamp) for marker in opens]
    posted = None if any(value is None for value in times) else max(times)
    accounts = [MARKER.sub("", marker.body) for marker in opens]
    for completed, path, request, run in reversed(_matching_bundles(
            f"{state.repo}#{state.issue_number}", RESUME_SOURCE_STAGES["build"],
            _cold_reading_source(state), outcomes=SUCCESSFUL_BUNDLE_OUTCOMES)):
        # A turn that returned nothing never reviewed the reading, whatever its prompt carried.
        returned = _retained_return_path((completed, path, request, run))
        if returned is None or not returned.is_file():
            continue
        launched = _time(request.get("launched_at") or request.get("recorded_at"))
        if posted is None or launched is None or launched <= posted:
            continue
        prompt = Path(path).with_name(Path(path).name.removesuffix(".run.json") + ".dispatch.bin")
        try:
            text = prompt.read_bytes().decode("utf-8", errors="replace")
        except OSError as exc:
            raise WorkError(f"builder bundle's frozen prompt cannot be read: {path}: {exc}") from exc
        if all(_return_match_length(account, text) for account in accounts):
            return completed, path, request, run
    return None


def _cold_reading_plan(state: WorkState, sha: str) -> dict[str, object]:
    base = ((state.pr or {}).get("base") or {}).get("sha")
    if state.holder_root is None or not isinstance(base, str):
        raise WorkError("the holder root or the pull request base is unavailable")
    present = cold_reader.current(state.holder_root, base, sha)
    readings = _cold_readings(state)
    opened = _opened_readings(state, readings)
    for reading in readings:
        marker = opened.get(reading["id"])
        reading["accepted"] = ({} if marker is None
                               else cold_reader.acceptances(marker.body, reading["flags"])[0])
    return {"present": present, "readings": readings, "opened": opened,
            "assessment": cold_reader.assess(readings, present, state.holder_root)}


def _latest_round(readings: list[dict[str, object]]) -> list[dict[str, object]]:
    """The readings of the latest reading's round, by seat; a reading recorded before rounds is a round of one."""
    latest = cold_reader.round_of(readings[-1]["record"])
    members = [reading for reading in readings if cold_reader.round_of(reading["record"]) == latest]
    return sorted(members, key=lambda reading: reading["record"].get("seat") or 1)


def _reader_label(reading: dict[str, object]) -> str:
    """The one line naming a reading's reader, which opens its `open` after the marker."""
    record = reading["record"]
    reader = record.get("reader") if isinstance(record.get("reader"), dict) else None
    if reader is None:
        return "the reader"
    return f"Reader {record.get('seat') or 1}: {reader['vendor']} {reader['model']} at {reader['effort']}"


def _opened_readings(state: WorkState, readings: list[dict[str, object]]) -> dict[str, Marker]:
    """Each reading's latest valid `open` comment, by reading."""
    ids = {reading["id"] for reading in readings}
    opened = {}
    for marker in state.markers:
        selected = state.selected_bundles.get((marker.source_order, marker.occurrence_order))
        if (marker.name == "cold-reading" and marker.attributes["status"] == "open"
                and selected is not None and selected[1] in ids):
            opened[selected[1]] = marker
    return opened


def _reading_summary(reading: dict[str, object], assessment: dict[str, object]) -> str:
    """What a reading leaves standing that its poster can't see in the account: verdicts and flags outside the change."""
    flags = reading["flags"]
    placed = assessment["placements"][reading["id"]]
    outside = [f"{cold_reader.flag_line(flags[position])} ({entry['reason']})"
               for position, entry in enumerate(placed) if not entry["stands"]]
    verdicts = [f"{flag_id} {value['verdict']}" for flag_id, value in sorted(
        reading["account"].get("verdicts", {}).items(), key=lambda item: int(item[0][1:]))]
    parts = []
    if verdicts:
        parts.append(" Earlier flags judged: " + "; ".join(verdicts)
                     + ". A `not-answered` one stands as this reading's flag and is accepted by the usual line.")
    if outside:
        parts.append(" Outside the change, so standing nowhere and needing no acceptance: " + "; ".join(outside)
                     + ".")
    return "".join(parts)


def _cold_reading_unverifiable(sha: str, problem: object) -> Decision:
    return Decision("cold-reading-unverifiable", False, None, "cold-reading-unverifiable",
                    f"The cold reading cannot be judged at head {sha}: {problem}. Restore the named "
                    "bundle or fetch the pull request's head and base into the holder root, and retry.",
                    status="holder-owned")


def _set_aside(state: WorkState, markers: list[Marker], reason: str) -> None:
    # Only the gate works out coverage, flags and the builder's turn, so it, not marker validation,
    # judges whether a `clean` stands.
    for marker in markers:
        claim = marker.as_dict()
        claim["reason"] = reason
        state.invalid_marker_claims.append(claim)


def _cold_reading_decision(state: WorkState, sha: str) -> Decision | None:
    """Hold proof and the release report until a current, clean cold reading covers the change."""
    if not _cold_reading_due(state):
        return None
    markers = [marker for marker in state.markers if marker.name == "cold-reading"]
    try:
        plan = _cold_reading_plan(state, sha)
    except (cold_reader.ColdReaderError, WorkError, OSError) as exc:
        opens = [marker for marker in markers if marker.attributes["status"] == "open"]
        newest = max(opens, key=_source_order) if opens else None
        _set_aside(state, [marker for marker in markers if marker.attributes["status"] == "clean"
                           and (newest is None or _source_order(marker) > _source_order(newest))],
                   "cold-reading clean while the reading can't be judged")
        return _cold_reading_unverifiable(sha, exc)
    readings, assessment = plan["readings"], plan["assessment"]
    if not readings:
        return Decision("cold-reader", True, "fresh", "cold-reading-absent",
                        json.dumps({"covered": sorted(plan["present"]["change_set"]), "mode": "first"}))
    opened = plan["opened"]
    # The latest round is every reader launched with the latest reading; each is posted and reviewed on its own.
    members = _latest_round(readings)
    unposted = [reading for reading in members if reading["id"] not in opened]
    if unposted:
        newest = max(opened.values(), key=_source_order) if opened else None
        _set_aside(state, [marker for marker in markers if marker.attributes["status"] == "clean"
                           and (newest is None or _source_order(marker) > _source_order(newest))],
                   "cold-reading clean before the latest reading was posted")
        each = len(members) > 1
        return Decision(
            "cold-reading-post", False, None, "cold-reading-post-owed",
            ("Post each reader's account of this reading in its own comment, in seat order: "
             if each else "Post the cold reader's account ")
            + "; ".join(f"{_reader_label(reading)} from {reading['id']}" for reading in unposted)
            + (". Each" if each else ", whole and verbatim in one comment, that")
            + f" opens with <!-- tradecraft:cold-reading:v1 head={unposted[0]['head']} status=open "
            "staffing_status=... -->" + (", then one line naming its reader, then the account whole and verbatim"
                                         if each else "")
            + ", and beneath it, under \"Holder's review against the brief\", each "
            "misreading, the route for each flag worth another round and any `Can tell: no`, and one "
            f"`Accepted: path:lines {cold_reader.EM_DASH} KIND {cold_reader.EM_DASH} reason` line for "
            "each flag you accept." + "".join(_reading_summary(reading, assessment) for reading in unposted),
            status="holder-owned")
    reviews = [opened[reading["id"]] for reading in members]
    review = max(reviews, key=_source_order)
    # A clean posted before the latest open closes an older reading, so only later ones are judged.
    closing = [marker for marker in markers if marker.attributes["status"] == "clean"
               and _source_order(marker) > _source_order(review)]
    try:
        builder_route = _route(state)["name"] == "builder"
    except WorkError:
        builder_route = False
    # On the builder route one stretch posts the open, reviews it and posts the clean, so no later build
    # turn carries the open; a clean after it, at the head, closes it.
    try:
        turn = None if builder_route else _builder_turn_after(state, reviews)
    except (WorkError, OSError) as exc:
        _set_aside(state, closing, "cold-reading clean while the builder's review can't be read")
        return _cold_reading_unverifiable(sha, exc)
    # A flag outside the change needs nothing, so only a standing one the holder didn't accept is routed.
    routed = any(reading["account"]["can_tell"] is False or any(
        assessment["placements"][reading["id"]][position]["stands"] and position not in reading.get("accepted", {})
        for position in range(len(reading["flags"]))) for reading in members)
    # The builder is resumed only for what the latest `open` routed to it; anything else goes to its reread.
    if turn is None and routed and not builder_route:
        _set_aside(state, closing, "cold-reading clean before a builder turn received its open reading")
        return Decision("build", True, "resume", "cold-reading-review-owed",
                        ",".join(_marker_setting_source(item) for item in sorted(reviews, key=_source_order)))
    if assessment["standing_no"]:
        _set_aside(state, closing, "cold-reading clean while a Can tell: no stands")
        return Decision("cold-reader", True, "fresh", "cold-reading-why-owed",
                        json.dumps({"covered": assessment["owed"], "mode": "why-check"}))
    if assessment["stale"] or assessment["flags"]:
        stale = bool(assessment["stale"])
        _set_aside(state, closing, "cold-reading clean over a path with lines no reading has read" if stale
                   else "cold-reading clean while a flag stands")
        return Decision("cold-reader", True, "fresh",
                        "cold-reading-stale" if stale else "cold-reading-flag-reread",
                        json.dumps({"covered": assessment["owed"], "mode": "fix-check"}))
    reviewed = _time(turn[0] if turn is not None else review.timestamp)
    valid = [marker for marker in closing if marker.attributes["head"] == sha
             and reviewed is not None and _time(marker.timestamp) is not None
             and reviewed <= _time(marker.timestamp)]
    _set_aside(state, [marker for marker in closing if marker not in valid],
               "cold-reading clean is not at the current head after the builder's review")
    if valid:
        return None
    return Decision(
        "cold-reading-close", False, None, "cold-reading-close",
        f"Post <!-- tradecraft:cold-reading:v1 head={sha} status=clean "
        "staffing_status=... --> quoting the builder's review in one line, or saying every flag was "
        "accepted where no builder turn followed the reading, unless a misreading still stands.",
        status="holder-owned")


def _reader_kind(mechanical: bool) -> str:
    return "affirmed brief row" if mechanical else "artifact criterion"


def _relay_batch_detail(mechanical: bool) -> str:
    # The entrance reads no relay-route criterion report, so the first fix stage carries the wait in words.
    kind = _reader_kind(mechanical)
    return (f"Before this turn, have the use report where use is owed and every {kind} fresh reader's report in "
            "hand, and send "
            f"their findings with the reviewers' in this one turn: the entrance reads no {kind} report on this "
            "route, so it cannot hold the turn on them.")


def _relay_reading_detail(mechanical: bool) -> str:
    kind = _reader_kind(mechanical)
    return (f"Before the reader runs, every {kind} fresh reader has reported and its findings are answered, and "
            f"your account of every {kind} is recorded: the entrance reads no {kind} report on this route, so it "
            "cannot hold the reading on them.")


def _owed_readers(state: WorkState) -> list[dict[str, object]] | None:
    """Each criterion or row reader the term's latest handoff owed, or None where no handoff names its owed checks."""
    owed = next((block["owed_checks"] for block in (request.get("handoff") for request in
                                                     reversed(_term_stretches(state)))
                 if isinstance(block, dict) and isinstance(block.get("owed_checks"), list)), None)
    if owed is None:
        return None
    return [{"criterion": check.get("criterion"), "row": check.get("row")} for check in owed
            if isinstance(check, dict) and check.get("stage") == "acceptance-criterion"]


def _counts_as_reader_report(entry: dict, builders: set) -> bool:
    """A criterion or row report the decision and the release report both count: counting, from this term's
    builder, and its seat succeeded."""
    return (bool(entry.get("counts")) and entry.get("builder") in builders
            and entry.get("stage") == "acceptance-criterion" and entry.get("outcome") == "success")


def _unreported_readers(state: WorkState) -> list[dict[str, object]]:
    """On the builder route, each criterion or row reader the handoff owed with no counting report from this
    term's builder, at any head: the fix batch waits for every first report, not for a report at the head."""
    owed = _owed_readers(state)
    if owed is None:
        # The final pass names an unreadable owed list itself, and a hold on a list nobody can read would hold the
        # reading for good, so nothing is held on it here.
        return []
    builders = {request.get("dispatch_id") for request in _term_stretches(state)}
    try:
        reports = (builder_checks(state) or {}).get("check_reports", [])
    except (OSError, ValueError, WorkError):
        reports = []  # an accounting that can't be read proves no report, so every owed reader is still owed
    reported = {(entry.get("criterion"), entry.get("row")) for entry in reports
                if _counts_as_reader_report(entry, builders)}
    return [reader for reader in owed if (reader["criterion"], reader["row"]) not in reported]


def _use_reported(state: WorkState, builder_route: bool) -> bool:
    """Whether a use has reported on this pull request at all, whatever its head; whether use evidence stands at
    the head is asked after the cold reading."""
    if builder_route:
        builders = {request.get("dispatch_id") for request in _term_stretches(state)}
        return any(entry.get("builder") in builders for entry in _builder_use_reports(state))
    # A use posted before the pull request opened read no commit it holds. A time that can't be read is taken as
    # after opening: that lets only the reading run before such a use, and proof stays held on use at the head.
    opened = _time((state.pr or {}).get("created_at"))
    return any(marker.name == "use" and (opened is None or (_time(marker.timestamp) or opened) >= opened)
               for marker in state.markers)


def _owed_before_reading(state: WorkState, *, mechanical: bool, use_bought: bool, lane: str,
                         builder_route: bool) -> Decision | None:
    """The first stage still owed before the cold reading, in the one order every route and lane takes ("The order
    of the checks" in the design section below); None once the reading is owed.

    The decision's chain and `run cold-reader` both ask it, so a reading named early is refused rather than run
    ahead of the reviewers and use. Design: lib/DESIGN.md#the-cold-reader
    """
    if bool((state.pr or {}).get("draft")) or (state.synchronization or {}).get("merge_state") == "draft":
        return Decision("ready-reviewers", False, None, "floor-complete-pr-draft", _draft_ready_detail(mechanical))
    if builder_route:
        unreported = _unreported_readers(state)
        if unreported:
            names = ", ".join(f"row {entry['row']}" if entry["row"] is not None else str(entry["criterion"])
                              for entry in unreported)
            return Decision("acceptance-criterion", False, None,
                            "row-report-absent" if mechanical else "criterion-report-absent",
                            f"No counting report from this term's builder for {names}: launch each reader "
                            "through run acceptance-criterion before answering any finding.")
    if use_bought and not _use_reported(state, builder_route):
        if builder_route:
            return Decision("use", False, None, "pull-request-use-report-absent",
                            "No counting composed use report on this pull request: run use while the reviewers "
                            "read, before answering any finding.")
        return Decision("use", False, None, "pull-request-use-absent", USE_HOLDER_DETAIL)
    if state.config.connected_reviewers and not _reviewer_ran(state):
        return Decision("waiting", False, None, "required-connected-reviewer-has-not-run")
    pending = _cloud_replies_pending(state)
    if pending is not None:
        return Decision("cloud-replies", False, None, "cloud-review-disposition-replies-unposted", pending,
                        status="holder-owned")
    batch = "" if builder_route else "; " + _relay_batch_detail(mechanical)
    threads, _ignored_dispositions = _undisposed_threads(state)
    if threads:
        return Decision("review-disposition", True, "resume", "reviewer-thread-lacks-disposition",
                        ",".join(str(identity) for identity in threads) + batch)
    bodies = _body_findings(state)
    if bodies.missing_findings or bodies.missing_reviews:
        return Decision("review-disposition", True, "resume", "reviewer-body-lacks-disposition",
                        _body_disposition_detail(state, bodies) + batch)
    answered_unresolved = _answered_unresolved_threads(state)
    if answered_unresolved:
        return Decision("review-disposition", True, "resume", "reviewer-thread-answered-unresolved",
                        ",".join(str(thread["comment_id"]) for thread in answered_unresolved))
    sha = _head_sha(state)
    latest_use = next((marker for marker in reversed(state.markers) if marker.name == "use"), None)
    # A use that changed something is a fix, so on the relay route it waits for the reviewers like any other.
    if (not builder_route and latest_use is not None and latest_use.attributes.get("head") == sha
            and latest_use.attributes.get("changed") == "true"):
        return Decision("build", True, "resume", "use-finding-changed-behavior-or-instructions",
                        batch.removeprefix("; "))
    panel_stage = _panel_next(state, lane)
    if panel_stage:
        return Decision("panel", False, None, "bought-panel-incomplete", panel_stage)
    return None


def _seat_vendor(state: WorkState, role: str) -> tuple[str, str]:
    """The vendor a judging role launches on: its latest per-issue override, else Claude."""
    # Validation sets aside an override naming any vendor but Claude or Codex, so none reaches the launch.
    if state.validated_markers is None:
        validate_marker_claims(state)
    override = next((marker for marker in reversed(state.issue_markers)
                     if marker.name == "model-override"), None)
    value = override.attributes.get(MODEL_OVERRIDE_ROLES[role]) if override is not None else None
    if value:
        return value.split(":")[0], _marker_setting_source(override)
    return "claude", f"work entrance {role} default"


# The reading runs after the reviewers, use and the criterion readers have reported and been answered, so it
# holds only what comes after it. Design: lib/DESIGN.md#the-cold-reader
COLD_READING_HELD_STAGES = frozenset({"proof", "release-report"})


def _cold_reading_hold(state: WorkState, decision: Decision) -> Decision | None:
    """A named stage the gate holds refuses without effect, since naming a stage skips `_decide`."""
    sha = _head_sha(state)
    if sha is None:
        return None
    if state.validated_markers is None:
        validate_marker_claims(state)
    gate = _cold_reading_decision(state, sha)
    if gate is None:
        return None
    return replace(decision, dispatch=False, continuity=None, status="refused", reason="cold-reading-holds",
                   detail=f"The cold reading holds this stage at head {sha}: run {gate.stage} "
                   f"({gate.reason}) first. {gate.detail or ''}".rstrip())


def _held_by_cold_reading(state: WorkState, stage: str) -> bool:
    """Report the hold and say so; each held stage asks only after its own refusals, whose fixes come first."""
    if stage not in COLD_READING_HELD_STAGES:
        return False
    held = _cold_reading_hold(state, Decision(stage, False, None, "holder-named-stage"))
    if held is not None:
        _emit_report(_reported_decision(state, held).as_dict(), state)
    return held is not None


def _cold_reading_builder_vendor(state: WorkState, sha: str) -> tuple[str, str]:
    """The builder's vendor from its bundle, else from the latest lawful `builder-session` marker.

    A stretch builder's is its own launch's, so a reading runs in a change's first launch.
    """
    builder = builder_mode()
    if builder is not None:
        return _holding_launch_vendor(builder)
    try:
        return _producer_vendor(state, RESUME_SOURCE_STAGES["build"], revision=sha,
                                source_root=state.holder_root)
    except WorkError as exc:
        if state.validated_markers is None:
            validate_marker_claims(state)
        session = next((marker for marker in reversed(state.issue_markers)
                        if marker.name == "builder-session"
                        and marker.attributes.get("vendor") in {"claude", "codex"}), None)
        if session is None:
            raise WorkError(f"no build bundle or builder-session marker proves the builder's vendor: {exc}") from exc
        return session.attributes["vendor"], _marker_setting_source(session)


def _owed_cold_reading(state: WorkState) -> list[Marker] | None:
    """Every posted `open` of the latest reading's round that no builder turn has yet received, or None."""
    if state.validated_markers is None:
        validate_marker_claims(state)
    # Fails closed like the gate: a damaged reading stops the prompt rather than leaving it out.
    readings = _cold_readings(state)
    opened = _opened_readings(state, readings)
    latest = next((marker for marker in reversed(state.markers)
                   if marker.name == "cold-reading" and marker.attributes.get("status") == "open"), None)
    if latest is None:
        return None
    selected = state.selected_bundles.get((latest.source_order, latest.occurrence_order))
    reading = next((item for item in readings if selected is not None and item["id"] == selected[1]), None)
    members = ([member for member in readings
                if cold_reader.round_of(member["record"]) == cold_reader.round_of(reading["record"])]
               if reading is not None else [])
    owed = sorted((opened[member["id"]] for member in members if member["id"] in opened), key=_source_order) or [latest]
    return None if _builder_turn_after(state, owed) is not None else owed


def _cold_reading_measures(state: WorkState) -> dict[str, object]:
    """Each reading's flags, the acceptances and the run's settings, for the release report.

    The owner judges the acceptances from this, so it is read from the records, not recounted. On the builder
    route the builder writes them, so each reading names whose they are.
    """
    if state.validated_markers is None:
        validate_marker_claims(state)
    try:
        readings = _cold_readings(state)
        accepted_by = "builder" if _route(state)["name"] == "builder" else "holder"
    except WorkError as exc:
        return {"status": "unverifiable", "detail": str(exc), "readings": []}
    opened = _opened_readings(state, readings)
    cache = {}
    for reading in readings:
        marker = opened.get(reading["id"])
        reading["accepted"] = {} if marker is None else cold_reader.acceptances(marker.body, reading["flags"])[0]
        reading["posted"] = marker is not None
        # A flag outside the change needs nothing, so the report lists it apart and never among the accepted.
        reading["placed"] = cold_reader.placement(reading, None if state.holder_root is None and reading["record"].get(
            "schema_version") not in cold_reader.SEALED_VERSIONS else cold_reader.record_lines(
                state.holder_root, reading, cache))
    return {"status": "read", "readings": reading_rows(readings, accepted_by)}


def reading_rows(readings: list[dict], accepted_by: str) -> list[dict[str, object]]:
    """The release report's row for each reading, from its record, account, acceptances, placement and run.

    Each reading carries `accepted`, `posted` and `placed` beside what `_cold_readings` gives it, so a fixture
    can print the rows the release report would. Design: lib/DESIGN.md#the-cold-reader
    """
    rounds: dict[str, list[dict]] = {}
    for reading in readings:
        rounds.setdefault(cold_reader.round_of(reading["record"]), []).append(reading)
    try:
        rates = change_cost.load_rates(Path(__file__).with_name("rates.json"))
    except (OSError, ValueError, change_cost.CostError) as exc:
        rates, rates_error = None, str(exc)
    else:
        rates_error = None
    rows = []
    for reading in readings:
        flags, accepted, placed = reading["flags"], reading["accepted"], reading["placed"]
        attempt = next((item for item in reversed((reading.get("run") or {}).get("attempts") or [])
                        if isinstance(item, dict) and item.get("outcome") in SUCCESSFUL_BUNDLE_OUTCOMES), {})
        record = reading["record"]
        stands = [position for position, entry in enumerate(placed) if entry["stands"]]
        earlier = {flag["id"]: flag for flag in record.get("earlier_flags") or []}
        rows.append({
            "bundle": reading["id"], "head": reading["head"], "whole": bool(reading["record"].get("whole")),
            # A version 1 reading may have reread only some files, so the owner is told it is one rather than a first.
            "mode": (cold_reader.mode_of(record) if record.get("schema_version") in cold_reader.SEALED_VERSIONS
                     else "version-1"),
            "posted": reading["posted"], "can_tell": reading["account"]["can_tell"],
            "checked": [{"flag": cold_reader.earlier_line(earlier[flag_id]), "verdict": value["verdict"],
                         "why": value["why"]}
                        for flag_id, value in sorted(reading["account"].get("verdicts", {}).items(),
                                                     key=lambda item: int(item[0][1:])) if flag_id in earlier],
            "flags": [cold_reader.flag_line(flags[position]) for position in stands],
            "outside": [{"flag": cold_reader.flag_line(flags[position]), "reason": entry["reason"]}
                        for position, entry in enumerate(placed) if not entry["stands"]],
            "accepted": [{"flag": cold_reader.flag_line(flags[position]), "reason": reason}
                         for position, reason in sorted(accepted.items()) if position in stands],
            "accepted_by": accepted_by,
            # Routing is the posted `open`'s act, so a reading nobody posted has routed nothing.
            "routed": [cold_reader.flag_line(flags[position]) for position in stands
                       if position not in accepted] if reading["posted"] else [],
            "vendor": attempt.get("vendor"), "model": attempt.get("model"), "effort": attempt.get("effort"),
            "duration_seconds": attempt.get("elapsed_seconds"),
            **_reader_measures(reading, rounds, readings, accepted, placed, attempt, rates, rates_error),
        })
    return rows


def _reader_measures(reading: dict, rounds: dict, readings: list[dict], accepted: dict, placed: list[dict],
                     attempt: dict, rates: list[dict] | None, rates_error: str | None) -> dict[str, object]:
    """Each reader's own figures, so the owner can keep two readers, drop to one or change which two.

    Design: lib/DESIGN.md#the-cold-reader
    """
    record = reading["record"]
    members = rounds[cold_reader.round_of(record)]
    others = [member for member in members if member is not reading]
    raised = reading["account"]["flags"]
    # Shared by the rule a flag is placed by: the same path, and lines that meet, or no lines on either.
    def meets(flag: dict, other: dict) -> bool:
        if flag["path"] != other["path"]:
            return False
        mine, theirs = cold_reader.flag_ranges(flag.get("lines")), cold_reader.flag_ranges(other.get("lines"))
        if not mine and not theirs:
            return True
        return any(low <= end and start <= high for low, high in mine for start, end in theirs)
    shared = (None if not others else
              sum(1 for flag in raised if any(meets(flag, other) for member in others for other in member["account"]["flags"])))
    return {
        "round": cold_reader.round_of(record), "seat": record.get("seat"),
        "one_model": cold_reader.one_model([member["record"] for member in members]),
        "reader": record.get("reader"), "cost": _reading_cost(attempt, rates, rates_error),
        "raised": len(raised), "shared": shared,
        "fixed": sum(1 for position, entry in enumerate(placed)
                     if entry["stands"] and _answered_later(reading, position, readings)),
        "accepted_count": sum(1 for position in accepted if placed[position]["stands"]),
    }


def _answered_later(reading: dict, position: int, readings: list[dict]) -> bool:
    """Whether a later reread found a flag answered, following it through each reread that left it standing."""
    digest = reading["record"]["metadata_sha256"]
    for later in readings[readings.index(reading) + 1:]:
        for earlier in later["record"].get("earlier_flags") or []:
            if (earlier.get("reading"), earlier.get("position")) != (digest, position):
                continue
            verdict = (later["account"].get("verdicts") or {}).get(earlier["id"], {}).get("verdict")
            if verdict == "answered":
                return True
            carried = next((index for index, flag in enumerate(later["flags"]) if flag.get("carries") == earlier["id"]),
                           None)
            return carried is not None and _answered_later(later, carried, readings)
    return False


def _reading_cost(attempt: dict, rates: list[dict] | None, rates_error: str | None) -> dict[str, object]:
    """A reading priced from its own bundle's usage, since on the builder route its cost is otherwise the builder's."""
    if rates is None:
        return {"status": "unknown", "reason": f"the price table could not be read: {rates_error}"}
    usage = attempt.get("usage")
    if not isinstance(usage, dict):
        return {"status": "unknown", "reason": "the reading's bundle records no usage"}
    try:
        value = change_cost.rate_card_equivalent(usage, rates)
    except (KeyError, TypeError, ValueError) as exc:
        return {"status": "unknown", "reason": f"the reading's usage could not be priced: {exc}"}
    if value.get("status") != "known":
        return {"status": "unknown", "reason": value.get("reason") or "; ".join(value.get("reasons") or [])
                or "the reading's usage could not be priced"}
    return {"status": "known", "amount": value["amount"], "currency": value.get("currency"),
            "floor_reasons": value.get("floor_reasons") or []}


def _reading_placement_report(metadata: dict, returned: str) -> dict[str, object]:
    """Each earlier flag's verdict and each flag outside the change, so whoever posts the reading sees what stands."""
    account = cold_reader.parse_account(returned, cold_reader.mode_of(metadata))
    reading = {"record": metadata, "flags": cold_reader.reading_flags(metadata, account)}
    # Every record this run builds seals its lines, so no source is read for them.
    placed = cold_reader.placement(reading, cold_reader.record_lines(Path("."), reading, {}))
    return {"verdicts": {flag_id: value["verdict"] for flag_id, value in account["verdicts"].items()},
            "standing": [cold_reader.flag_line(flag) for flag, entry in zip(reading["flags"], placed)
                         if entry["stands"]],
            "outside": [{"flag": cold_reader.flag_line(flag), "reason": entry["reason"]}
                        for flag, entry in zip(reading["flags"], placed) if not entry["stands"]]}


def _execute_cold_reader(state: WorkState, decision: Decision, *, dispatch_path: Path | None,
                         tree_metadata: Path | None, timeout_seconds: float | None,
                         claude_path: Path | None, codex_path: Path | None,
                         transport: GitHubREST | None = None, rules: dict[str, object] | None = None) -> int:
    # The holder holds the brief, so a dispatch it wrote could aim the reader.
    if dispatch_path is not None or tree_metadata is not None:
        raise WorkError("run cold-reader composes its own prompt and tree; it accepts no "
                        "--dispatch or --tree-metadata")
    refused = _version_refusal(state, replace(decision, continuity=None), None)
    if refused is not None:
        _emit_report(_reported_decision(state, refused).as_dict(), state)
        return 0
    sha = _head_sha(state)
    branch = ((state.pr or {}).get("head") or {}).get("ref")
    if sha is None or not isinstance(branch, str):
        refusal = replace(decision, dispatch=False, continuity=None, status="refused",
                          reason="cold-reader-requires-pull-request",
                          detail="A cold reading reads an open implementing pull request's head.")
        _emit_report(_reported_decision(state, refusal).as_dict(), state)
        return 0
    effective_timeout = timeout_seconds if timeout_seconds is not None else DEFAULT_STAGE_TIMEOUT_SECONDS
    if not math.isfinite(effective_timeout) or effective_timeout <= 0:
        raise WorkError("--timeout-seconds must be finite and positive")
    # Without this a session naming the stage would run the reading ahead of the reviewers and use.
    try:
        builder_route = _route(state)["name"] == "builder"
    except WorkError as exc:
        # Which reports hold the reading depends on the route, so a reading whose route can't be read waits.
        refusal = replace(decision, dispatch=False, continuity=None, status="refused", reason="route-unreadable",
                          detail=str(exc))
        _emit_report(_reported_decision(state, refusal).as_dict(), state)
        return 0
    _brief, lane_pair = _affirmed_review(state)
    mechanical = lane_pair == ("ordinary", "mechanical")
    # Without the rules, use is taken as bought unless the lane exempts it, so the reading never runs ahead of a
    # use it can't rule out.
    use_bought = effective_policy(state, rules).use_required if rules is not None else not mechanical
    before = _owed_before_reading(state, mechanical=mechanical, use_bought=use_bought,
                                  lane=lane_pair[1] if lane_pair else "", builder_route=builder_route)
    if before is not None:
        refusal = replace(decision, dispatch=False, continuity=None, status="refused",
                          reason="cold-reading-not-yet-owed",
                          detail=f"The cold reading runs once the reviewers, use and the criterion readers have "
                          f"reported and every finding is answered; take {before.stage} ({before.reason}) first. "
                          f"{before.detail or ''}".rstrip())
        _emit_report(_reported_decision(state, refusal).as_dict(), state)
        return 0
    gate = _cold_reading_decision(state, sha)
    if gate is not None and gate.reason == "cold-reading-unverifiable":
        _emit_report(_reported_decision(state, replace(decision, dispatch=False, continuity=None, status="refused",
                     reason=gate.reason, detail=gate.detail)).as_dict(), state)
        return 0
    # Only the gate knows which paths are owed a reading, so a run it didn't order would read the wrong ones.
    if gate is None or gate.stage != "cold-reader":
        refusal = replace(decision, dispatch=False, continuity=None, status="refused",
                          reason="cold-reading-not-owed",
                          detail="The gate owes no reading at this head; it recommends "
                          + (f"{gate.stage} ({gate.reason})" if gate is not None else "no cold-reading step") + ".")
        _emit_report(_reported_decision(state, refusal).as_dict(), state)
        return 0
    # The gate's own assessment orders the reading: its mode, its paths and, for a reread, what it judges.
    try:
        order = _cold_reading_plan(state, sha)["assessment"]["order"]
    except (cold_reader.ColdReaderError, WorkError, OSError) as exc:
        _emit_report(_reported_decision(state, replace(decision, dispatch=False, continuity=None, status="refused",
                     reason="cold-reading-unverifiable", detail=str(exc))).as_dict(), state)
        return 0
    covered = order["covered"]
    work = f"{state.repo}#{state.issue_number}"
    # Staffing is judged against the builder, so a reading whose builder nothing proves never starts.
    try:
        own_vendor, own_source = _cold_reading_builder_vendor(state, sha)
    except WorkError as exc:
        _emit_report(_reported_decision(state, replace(decision, dispatch=False, continuity=None, status="refused",
                     reason="cold-reading-unverifiable", detail=str(exc))).as_dict(), state)
        return 0
    # The readers are picked before any tree is built, so a list that can't be read leaves nothing behind.
    explicit_paths = {"claude": claude_path, "codex": codex_path}
    try:
        pick = _pick_readers(state, 2 if order["mode"] == "first" else 1, explicit_paths)
    except (reader_list.ReaderListError, dispatch_seat.DispatchError, setting_resolution.SettingsError) as exc:
        _emit_report(_reported_decision(state, replace(decision, dispatch=False, continuity=None, status="refused",
                     reason="cold-reading-readers-refused", detail=str(exc))).as_dict(), state)
        return 0
    standard = (Path(__file__).resolve().parent.parent / "skills" / "authoring" / "references"
                / "code-reasons.md").read_text("utf-8")
    round_id = uuid.uuid4().hex
    builder = builder_mode()
    context = {"state": state, "decision": decision, "sha": sha, "branch": branch, "work": work, "order": order,
               "covered": covered, "own_vendor": own_vendor, "own_source": own_source, "standard": standard,
               "round": round_id, "timeout": effective_timeout, "paths": explicit_paths, "builder": builder}
    # The handoff ends the entrance's launch preparation once, before either launch, so neither closes it mid-run.
    preparation, _store = _PREPARATION.get() or (None, None)
    if preparation is not None:
        preparation.close()
    seats = _read_round(context, pick)
    if seats is None:
        return 0
    code = 0
    reports = []
    for seat in seats:
        final = seat["attempts"][-1]
        if builder is not None and final.get("errors") == []:
            # Posted only once its form holds, so a reading refused for its form is never posted as a reading.
            held = cold_reader.tree_held(final["metadata"], state.holder_root)
            final["posted"] = _post_check_report(transport or GitHubREST(), state, check_report_body(
                stage="cold-reader", frame=final["frame"], head=sha, tree="held" if held else "changed",
                criterion=None, declared=_declared_builder(builder)))
            if final["posted"]["status"] in REPORT_NOT_COUNTED:
                # A reading whose report never landed counts for nothing, so its run says so, as a composed check's does.
                code = 1
        reports.append(_seat_report(seat, builder is not None))
    passed = [report for report in reports if report["form"] == "pass"]
    first = seats[0]["attempts"][-1]["metadata"]
    _emit_report({
        "schema_version": 1, "work": work, "stage": "cold-reader", "round": round_id,
        "bundle": reports[0]["bundle"], "head": sha, "covered": covered, "whole": first["whole"],
        "residue": first["residue"], "mode": first["mode"],
        "form": "pass" if len(passed) == len(reports) else "fail",
        "form_errors": next((report["form_errors"] for report in reports if report["form_errors"]), []),
        # A reread's one reading keeps its placement at the top, so whoever posts it reads it where it always is.
        **({key: reports[0][key] for key in ("verdicts", "standing", "outside") if key in reports[0]}
           if len(reports) == 1 else {}),
        "readers": reports,
    }, state)
    # One account short is no reading the gate counts, so the stage reports it as failed for its caller to rerun.
    return code or (0 if len(passed) == len(reports) else 1)


def _reader_override(state: WorkState) -> reader_list.Entry | None:
    """The latest per-issue `cold_reader` override, which reads first in every reading of its change."""
    if state.validated_markers is None:
        validate_marker_claims(state)
    override = next((marker for marker in reversed(state.issue_markers)
                     if marker.name == "model-override"), None)
    value = override.attributes.get(MODEL_OVERRIDE_ROLES["cold-reader"]) if override is not None else None
    if not value:
        return None
    vendor, model, effort = value.split(":")
    return reader_list.Entry(vendor, model, effort)


def _reader_unavailable(entry: reader_list.Entry, holds: dict, paths: dict) -> str | None:
    """Why an entry can't launch, as far as anything short of launching it can show, or None."""
    reset = holds.get(entry.vendor)
    if reset is not None and reset > datetime.now(timezone.utc):
        return f"owner hold until {reset.isoformat()}"
    try:
        runtime = _runtime_argument(entry.vendor, paths.get(entry.vendor))
    except WorkError as exc:
        return f"no {entry.vendor} launcher: {exc}"
    if runtime[0].endswith("-unavailable-reason"):
        return f"no {entry.vendor} launcher: {runtime[1]}"
    if entry.vendor == "codex" and dispatch_seat.is_windows():
        sandbox = dispatch_seat.windows_codex_sandbox()
        if sandbox.unavailable_reason is not None:
            return sandbox.unavailable_reason
    return None


def _pick_readers(state: WorkState, count: int, paths: dict) -> reader_list.Pick:
    """A reading's readers from the machine's list, or the shipped one, its per-issue override first.

    Design: lib/DESIGN.md#the-cold-reader
    """
    entries, source = reader_list.read_list()
    holds = dispatch_seat.read_holds(dispatch_seat.default_hold_file())
    pick = reader_list.pick(entries, source, count, lambda entry: _reader_unavailable(entry, holds, paths),
                            override=_reader_override(state))
    bridge = setting_resolution.read_bridge()
    pick.readers = [_ruled_reader(reader, bridge) for reader in pick.readers]
    return pick


def _ruled_reader(reader: dict, bridge: setting_resolution.Bridge) -> dict:
    """A list reader with a machine ruling applied, as a ruling replaces a default it names; an override wins."""
    if reader["source"] == reader_list.OVERRIDE_SOURCE:
        return reader
    settings = setting_resolution.resolve(
        "cold_reader", reader["vendor"], reader["model"], reader["effort"], reader["source"], reader["source"],
        bridge=bridge)
    if (settings.model, settings.effort) == (reader["model"], reader["effort"]):
        return reader
    return {**reader, "model": settings.model, "effort": settings.effort, "ruling": settings.model_source}


def _read_round(context: dict, pick: reader_list.Pick) -> list[dict] | None:
    """Launch every seat of one round at once, each replaced by the next entry while it ends with no account.

    Each seat is its own thread, so the two readers start together and neither waits on the other's return.
    Design: lib/DESIGN.md#the-cold-reader
    """
    import contextvars
    import threading
    lock = threading.Lock()
    remaining = list(pick.remaining)
    seats = [{"seat": number, "reader": reader, "attempts": [], "survivor_used": False, "failed": False}
             for number, reader in enumerate(pick.readers, 1)]

    def replacement(seat: dict, failed: dict) -> dict | None:
        with lock:
            passed = [*seat["reader"]["passed_over"], {"place": seat["reader"]["place"],
                                                       "entry": _entry_text(seat["reader"]),
                                                       "reason": failed["ending"]}]
            if remaining:
                place, entry = remaining.pop(0)
                return _ruled_reader(reader_list.reader(entry, place, pick.source, passed),
                                     setting_resolution.read_bridge())
            # With no entry left, a surviving reader's entry reads in this seat's place, once.
            others = [other for other in seats if other is not seat and not other["failed"]]
            if others and not seat["survivor_used"]:
                seat["survivor_used"] = True
                return {**others[0]["reader"], "passed_over": passed}
            seat["failed"] = True
            return None

    def run(seat: dict) -> None:
        retry_of = None
        try:
            while True:
                attempt = _launch_reader(context, seat, retry_of)
                seat["attempts"].append(attempt)
                if attempt.get("refused") or attempt["errors"] == []:
                    return
                successor = replacement(seat, attempt)
                if successor is None:
                    return
                seat["reader"], retry_of = successor, attempt.get("dispatch")
        except BaseException as exc:  # noqa: BLE001 - raised again on the entrance's own thread
            seat["exception"], seat["failed"] = exc, True

    threads = [threading.Thread(target=contextvars.copy_context().run, args=(run, seat), daemon=True)
               for seat in seats]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    raised = next((seat["exception"] for seat in seats if "exception" in seat), None)
    if raised is not None:
        raise raised
    refused = next((attempt for seat in seats for attempt in seat["attempts"] if attempt.get("refused")), None)
    if refused is not None:
        _emit_report(_reported_decision(context["state"], refused["refused"]).as_dict(), context["state"])
        return None
    return seats


def _entry_text(reader: dict) -> str:
    return f"{reader['vendor']}:{reader['model']}:{reader['effort']}"


def _launch_reader(context: dict, seat: dict, retry_of: str | None) -> dict:
    """Build one reader's tree and record, compose its prompt and launch its seat once, on its entry alone."""
    state, decision, sha = context["state"], context["decision"], context["sha"]
    reader = seat["reader"]
    home = _records_home(state)
    place = home / "cold-reader" / uuid.uuid4().hex
    # The reader works in its tree's folder, so that folder holds the tree alone and sits outside the records.
    # The tree is kept after the run, so what the reader saw can be inspected when a holder disputes a flag.
    reading = Path(tempfile.mkdtemp(prefix="tradecraft-reading-")) / "reading"
    numbers = [state.issue_number] + ([state.pr["number"]] if isinstance(state.pr.get("number"), int) else [])
    try:
        metadata_path = cold_reader.build_tree(
            source=state.holder_root, output=reading, work=context["work"],
            producer_version=records.producer_version(), base_tip=state.pr["base"]["sha"],
            head=sha, covered=context["covered"], branch=context["branch"], numbers=numbers, records_home=home,
            order=context["order"], reader=reader, round_id=context["round"], seat=seat["seat"])
        metadata = cold_reader.load_metadata(metadata_path)
    except cold_reader.ColdReaderError as exc:
        recipient_tree.remove_tree(reading.parent)
        return {"refused": replace(decision, dispatch=False, continuity=None, status="refused",
                                   reason="cold-reading-tree-refused", detail=str(exc))}
    except OSError:
        # A tree whose record never stood can't be judged, so nothing of it is kept.
        recipient_tree.remove_tree(reading.parent)
        raise
    diff = metadata_path.with_suffix(".diff")
    place.mkdir(parents=True, exist_ok=True)
    prompt = place / "prompt.md"
    # A reread's excerpts are composed from its sealed record and the source, as its recomposition composes them.
    excerpts = (cold_reader.reading_excerpts(state.holder_root, metadata)
                if metadata.get("excerpts") == "inline" else None)
    prompt.write_bytes(cold_reader.compose_prompt(
        metadata, context["standard"],
        diff.read_text("utf-8", errors="replace") if metadata["diff"] == "inline" else None, excerpts))
    output = records.resolved_output(None, context["work"], "cold-reader")
    # The run's printed return time is the first launch's; every later launch takes the stage's whole limit from its start.
    deadline = ((lifecycle.current_deadline() if seat["seat"] == 1 and not seat["attempts"] else None)
                or lifecycle.stage_deadline("cold-reader", context["timeout"]))
    late = _later_reader_outlasts(deadline) if deadline is not lifecycle.current_deadline() else None
    if late is not None:
        # The shell would cut the whole reading with nothing posted, so this launch is refused before it starts.
        recipient_tree.remove_tree(reading.parent)
        return {"refused": replace(decision, dispatch=False, continuity=None, status="refused",
                                   reason="check-outlasts-command-limit", detail=late)}
    vendor = reader["vendor"]
    launch_plan = _launch_plan(state, decision, resolve_comparison=False)
    settings = setting_resolution.LaunchSettings(
        reader["model"], reader["effort"], reader.get("ruling") or reader["source"],
        reader.get("ruling") or reader["source"])
    launch_plan["vendors"][vendor] = settings.as_dict(vendor, reader["source"])
    launch_plan["primary"] = launch_plan["vendors"][vendor]
    # A seat landing on the builder's vendor must record why, or no `open` can validate.
    same_vendor = ("owner-selected-claude-implementer" if context["own_vendor"] == "claude"
                   else "owner-selected-codex-cold-reader" if vendor == "codex"
                   else "cold-reader-fell-back-to-builder-vendor")
    own_vendor, staffing = _seat_staffing(context["builder"], context["own_vendor"], vendor, same_vendor)
    launch_plan["fallback"] = {**launch_plan["vendors"].get(own_vendor, {"vendor": own_vendor}),
                               **dispatch_seat.fallback_plan(vendor, own_vendor, "read", withheld=True),
                               "comparison_vendor_source": context["own_source"]}
    state_pr = state.pr
    source = "cold reader " + json.dumps({key: reader[key] for key in ("source", "place", "passed_over")},
                                         ensure_ascii=True, sort_keys=True)
    command = [
        sys.executable, str(Path(__file__).resolve().parent / "dispatch_seat.py"),
        "--dispatch", str(prompt), "--root", str(reading),
        "--work", context["work"], "--stage", "cold-reader", "--output", str(output),
        "--settings-source", source, "--settings-scope", "cold-reader",
        "--vendor", vendor, "--own-vendor", own_vendor, "--own-vendor-source", context["own_source"],
        "--classification", "cold", "--requires", "read", "--no-fallback",
        "--timeout-seconds", f"{context['timeout']:g}", *staffing,
        "--lineage-branch", context["branch"], *(["--lineage-pull-request", str(state_pr["number"])]
                                                 if isinstance(state_pr.get("number"), int) else []),
        *(["--retry-of", retry_of] if retry_of else []),
        *_seat_launch_arguments(state, "cold-reader", "cold", claude_path=context["paths"]["claude"],
                                codex_path=context["paths"]["codex"], plan=launch_plan),
    ]
    builder = context["builder"]
    if builder is not None:
        # A builder's reading is framed and posted from this run. Design: lib/DESIGN.md#a-builders-own-checks-and-writes
        command.extend(("--return-frame", "--launched-by-dispatch", builder["dispatch_id"],
                        *(("--launched-by-session", builder["session_id"]) if builder.get("session_id") else ()),
                        "--dispatch-origin", "entrance"))
    setting_resolution.print_plan(launch_plan, label="work")
    captured = bytearray()
    try:
        launched = _invoke_recipient(command, deadline,
                                     **({"runner": _framed_recipient_run(captured)} if builder is not None else {}))
    except (WorkError, lifecycle.RunTimeout, OSError) as exc:
        launched, failure = 1, str(exc)
    else:
        failure = None
    frame = dispatch_seat.read_return_frame(bytes(captured)) if builder is not None else None
    if builder is not None:
        returned = frame["return"].decode("utf-8", "replace") if frame and frame.get("return") else None
    else:
        try:
            returned = output.read_text("utf-8")
        except OSError:
            returned = None
    errors = (["the seat returned no account"] if returned is None
              else cold_reader.account_errors(metadata, returned))
    request = _json_object(output.with_name(output.name + ".request.json")) or {}
    run = _json_object(output.with_name(output.name + ".run.json")) or {}
    return {"metadata": metadata, "output": output, "returned": returned, "errors": errors, "frame": frame,
            "code": launched, "dispatch": request.get("dispatch_id"), "reader": reader,
            "ending": _reader_ending(run, errors, failure)}


def _reader_ending(run: dict, errors: list[str], failure: str | None) -> str | None:
    """How a reader ended without an account the form check takes, as the record of its replacement names it."""
    if not errors:
        return None
    outcome = run.get("outcome")
    reason = next((attempt.get("reason") for attempt in reversed(run.get("attempts") or [])
                   if isinstance(attempt, dict) and attempt.get("reason")), None)
    if outcome == "interrupted" or run.get("interruption_cause") == "ceiling":
        return "timed out" + (f": {reason}" if reason else "")
    if outcome == "unavailable":
        return "unavailable" + (f": {reason}" if reason else "")
    if outcome in SUCCESSFUL_BUNDLE_OUTCOMES and errors != ["the seat returned no account"]:
        return "its account failed the form check: " + errors[0]
    return "ended with no return" + (f" ({outcome})" if outcome else "") + (f": {failure or reason}"
                                                                            if failure or reason else "")


def _seat_report(seat: dict, builder: bool) -> dict:
    """One seat's part of the stage's report: its reader, each launch it took, and its final reading's placement."""
    final = seat["attempts"][-1]
    metadata, returned, errors = final["metadata"], final["returned"], final["errors"]
    return {
        "seat": seat["seat"], "reader": final["reader"], "bundle": str(final["output"]),
        "form": "fail" if errors else "pass", "form_errors": errors,
        "replaced": [{"bundle": str(attempt["output"]), "dispatch": attempt.get("dispatch"),
                      "ending": attempt["ending"]} for attempt in seat["attempts"][:-1]],
        **({} if errors else _reading_placement_report(metadata, returned)),
        **({"check_report": final.get("posted") or {"status": "not-posted",
                                                    "reason": "the reading failed its form check"}}
           if builder else {}),
    }


def decide(state: WorkState, rules: dict[str, object]) -> Decision:
    _evaluate_raw_output(state, rules, str((state.raw_output or {}).get("policy") or "selected change-proof policy"))
    if state.version_obligation is None:
        state.version_obligation = _assess_version(state, rules, "selected change-proof policy", None)
    decision = _decide(state, rules)
    if decision.reason.startswith(("stopped-run-", "stopped-handover-")):
        return decision  # Recovery already selected its route before the terms comparison.
    try:
        recovered = work_recovery.recommend(state, decision)
    except (WorkError, OSError, ValueError) as exc:
        if not decision.reason.startswith("governing-record-"):
            raise
        # The comparison already returned unreadable discovery to the holder;
        # recovery's second registry read must not turn that return into an abort.
        return replace(decision, dispatch=False, status="holder-owned",
                       detail=f"{decision.detail} Recovery discovery is also unproved: {exc}")
    if decision.reason.startswith("governing-record-") and recovered != decision:
        try:
            detail = json.loads(recovered.detail or "")
        except ValueError:
            detail = None
        retained_detail = (json.dumps({**detail, "governing_record": decision.detail}, ensure_ascii=True)
                           if isinstance(detail, dict)
                           else (recovered.detail or "") + "; " + decision.detail)
        recovered = replace(recovered, detail=retained_detail)
    return recovered


# The reasons the entrance returns a builder between the handoff and its ready record. Each is answered by a
# step of the handoff's text (handoff.ANSWERS); a reason returned that isn't here is flagged on the decision,
# and the suite fails on the flag. Design: lib/DESIGN.md#the-builder-route
BUILDER_MODE_REASONS = frozenset({
    "builder-live", "builder-stopped", "cannot-launch", "ready-record-not-at-head",
    # A builder stopped by its lease, lapsed or ended by its holder, and one that stopped at the change's Shape.
    "lease-lapsed", "lease-ended", "shape-stop",
    # A Codex builder whose turn a request from Codex's stream ended.
    "launcher-reached-request",
    "builder-returned-without-pull-request", "base-moved-after-ready", "base-synchronization-unavailable",
    "ready-reported", "owed-at-ready", "launch-findings-unaccounted",
    "declared-floor-blocked", "declared-floor-stalled", "declared-floor-unverifiable", "latest-check-run-pending",
    "current-head-floor-missing-or-red",
    "cold-reading-absent", "cold-reading-why-owed", "cold-reading-stale", "cold-reading-flag-reread",
    "cold-reading-post-owed", "cold-reading-close", "cold-reading-unverifiable", "cold-reading-not-yet-owed",
    "criterion-report-absent", "row-report-absent", "pull-request-use-report-absent",
    "floor-complete-pr-draft", "required-connected-reviewer-has-not-run", "reviewer-thread-lacks-disposition",
    "reviewer-body-lacks-disposition", "reviewer-thread-answered-unresolved", "bought-panel-incomplete",
    "current-head-use-report-absent", "current-head-proof-absent-or-outdated",
    "version-obligation-blocked", "version-obligation-unverifiable", "raw-output-blocked", "raw-output-unverifiable",
    "reach-pending", "reach-unmeasurable", "reach-reading-required",
    "current-head-gate-evaluation-absent", "latest-gate-evaluation-pending", "required-gate-unidentified",
    "required-gate-evaluation-stale", "latest-gate-evaluation-failed", "latest-gate-evaluation-not-successful",
    "merge-verdict-unknown", "merge-blocked-required-gate", "merge-blocked-unattributed",
    "merge-blocked-unresolved-review-threads",
    # A brief that vanished under a running builder: it stops, since nothing affirms the change it carries.
    "affirmed-brief-marker-absent",
    # The holder's to settle: the builder writes nothing more and tells the holder.
    "issue-or-pull-request-terminal", "multiple-candidate-pull-requests",
})
# Every unlisted reason this process returned a builder; the test suite fails on any.
UNLISTED_BUILDER_REASONS: set[str] = set()


def _unlisted_builder_reason(reason: str) -> str | None:
    base = reason.split(";", 1)[0]
    if base in BUILDER_MODE_REASONS:
        return None
    UNLISTED_BUILDER_REASONS.add(base)
    return base


def _decide(state: WorkState, rules: dict[str, object]) -> Decision:
    decision = _decide_unflagged(state, rules)
    if builder_mode() is not None:
        unlisted = _unlisted_builder_reason(decision.reason)
        if unlisted is not None:
            decision = replace(decision, unlisted_builder_reason=unlisted)
    return decision


def _decide_unflagged(state: WorkState, rules: dict[str, object]) -> Decision:
    validate_marker_claims(state)
    state.reach = None
    # The stage a reach refusal held, so the final pass can tell the builder's ready step or proof from the
    # holder's release report.
    held_by_reach: dict[str, str] = {}

    def result(stage: str, dispatch: bool, continuity: str | None, reason: str,
               detail: str | None = None, status: str | None = None) -> Decision:
        if stage not in {"terminal", "ambiguous-pr", "merged-pull-request"}:
            # A launch comparison finding holds every next stage (#906).
            refusal = _launch_account_refusal(state, stage)
            if refusal is not None:
                return _reported_decision(state, refusal)
        if stage in {"ready-reviewers", "panel", "use", "proof", "release-report"}:
            for assessment in (state.version_obligation, state.proof_version_obligation):
                if _version_needs_builder(assessment):
                    refusal = _version_obligation_refusal(replace(state, version_obligation=assessment), stage)
                    prefix = "Committed proof policy: " if assessment is state.proof_version_obligation else ""
                    return _reported_decision(state, Decision(
                        "build", True, "resume", refusal.reason, prefix + refusal.detail))
        if stage in {"ready-reviewers", "proof", "release-report"}:
            refusal = _reach_refusal(state, stage)
            if refusal is not None:
                held_by_reach["stage"] = stage
                return _reported_decision(state, refusal)
        if stage in {"ready-reviewers", "proof"}:
            refusal = _version_obligation_refusal(state, stage) or _raw_output_refusal(state, stage)
            if refusal is not None:
                return _reported_decision(state, refusal)
        suffix = (_ignored_marker_suffix(state) + _ignored_disposition_suffix(state)
                  + _ignored_product_incident_suffix(state))
        return _reported_decision(
            state, Decision(stage, dispatch, continuity, reason + suffix, detail, status=status)
        )

    if str(state.issue.get("state") or "").lower() == "closed":
        return result("terminal", False, None, "issue-or-pull-request-terminal")
    if state.ambiguous_prs:
        joined = ",".join(str(number) for number in state.ambiguous_prs)
        return result("ambiguous-pr", False, None, "multiple-candidate-pull-requests", joined)
    if state.merged_pr is not None:
        number = state.merged_pr.get("number")
        return result(
            "merged-pull-request", False, None,
            "implementing-pull-request-merged-while-issue-open",
            f"pull request #{number} merged; holder decides what the issue still owes: "
            "close it, run another build, or run a use owed after the merge from a landed commit",
        )
    if state.pr and (state.pr.get("merged_at") or str(state.pr.get("state") or "").lower() == "closed"):
        return result("terminal", False, None, "issue-or-pull-request-terminal")
    affirmed = [marker for marker in state.issue_markers if marker.name == "affirmed-brief"]
    products = state.config.product_repositories
    if products and not affirmed and not has_product_incident(state, products):
        return result("product-incident-required", False, None, "practice-work-has-no-product-incident")
    if not affirmed:
        return result(
            "convergence", False, None, "affirmed-brief-marker-absent", BRIEF_GUIDANCE
        )
    lane_pair = review_lane(affirmed[-1].body)
    if lane_pair is None:
        return result("affirmation-invalid", False, None, "review-risk-lane-missing-or-mismatched")
    _risk, lane = lane_pair
    policy = effective_policy(state, rules)
    phase = state.artifact_phase or _artifact_phase(state)
    try:
        builder_route = _route(state)["name"] == "builder"
    except WorkError as exc:
        # A broken switch reads as neither route, so no later stage can be decided.
        return result("route", False, None, "route-unreadable", str(exc), status="holder-owned")

    def artifact(continuity: str, reason: str) -> Decision:
        if builder_route:
            # No author is launched on the builder route; the holder writes the plan itself.
            return result("artifact", False, None, reason, BUILDER_ROUTE_ARTIFACT_DETAIL, status="holder-owned")
        return result("artifact", True, continuity, reason)

    if not policy.mechanical:
        if phase.source_error:
            return result("artifact-source", False, None, "artifact-source-unusable",
                          phase.source_error, status="holder-owned")
        if phase.latest_draft is None and phase.latest_settlement is None:
            if phase.prior_artifact_error:
                return result("artifact-source", False, None, "artifact-source-unusable",
                              phase.prior_artifact_error + "; supply a holder-written run artifact "
                              "--dispatch with the replacement text, or repair the prior source.",
                              status="holder-owned")
            return artifact("fresh", "artifact-marker-absent")
        if phase.latest_settlement is None:
            current_verdicts = list(phase.current_verdicts)
            current_values = [marker.attributes.get("verdict") for marker in current_verdicts]
            if (phase.would_not_count >= 2
                    and "would" not in current_values):
                return result(
                    "artifact-cap", False, None, "artifact-cold-round-cap-reached",
                    "Two qualifying would-not verdicts reached the cold-seat cap; the holder "
                    "applies the post-affirmation decision boundary. " + _settlement_posting_guidance("cap"),
                )
            if not current_verdicts:
                return result(
                    "cold-seat", True, "fresh",
                    "newer-artifact-draft-after-would-not"
                    if phase.would_not_count else "qualifying-cold-verdict-absent",
                )
            latest_verdict = current_verdicts[-1].attributes.get("verdict")
            if latest_verdict == "would-not":
                if builder_route:
                    return artifact("resume", "cold-verdict-would-not")
                # The draft's own history decides, as it does for the named stage (#919).
                return result("artifact", True, _named_continuity(
                    state, "artifact", Decision("artifact", True, "resume", "cold-verdict-would-not")),
                    "cold-verdict-would-not")
            route = "would" if latest_verdict == "would" else "discharge"
            detail = (
                _settlement_posting_guidance(route) + " Invalid settlement "
                "claims, if any, are listed in invalid_markers."
            )
            return result(
                "artifact-settlement", False, None,
                f"supported-artifact-settlement-route-{route}-absent", detail,
            )
        reading_is_current = (
            phase.latest_holder_reading is not None
            and phase.holder_reading_order is not None
            and phase.settlement_order is not None
            and phase.holder_reading_order > phase.settlement_order
        )
        if not reading_is_current and not builder_route:
            # The builder route owes no holder reading: the holder wrote the plan it would read.
            return result("holder-read", False, None, "whole-change-holder-reading-absent")
    def chain(sha: str) -> Decision:
        """The gates from ready-reviewers on, which the builder route also takes once a ready record stands:
        what the reviewers, use and the criterion readers owe, then the cold reading, then use at the head,
        proof and release. Design: lib/DESIGN.md#the-cold-reader"""
        reviewers = state.config.connected_reviewers
        bought = policy.use_required
        before = _owed_before_reading(state, mechanical=policy.mechanical, use_bought=bought, lane=lane,
                                      builder_route=builder_route)
        if before is not None:
            return result(before.stage, before.dispatch, before.continuity, before.reason, before.detail,
                          before.status)
        cold = _cold_reading_decision(state, sha)
        if cold is not None:
            detail = cold.detail
            if cold.stage == "cold-reader" and not builder_route:
                # The builder route has held the reading on the criterion reports; the relay holder holds it.
                detail = json.dumps({**json.loads(detail), "before_reading": _relay_reading_detail(policy.mechanical)},
                                    ensure_ascii=True)
            return result(cold.stage, cold.dispatch, cold.continuity, cold.reason, detail, cold.status)
        if builder_route:
            # The builder's composed use report is the use evidence here; a `use` marker counts for nothing.
            if bought and not _builder_use_counts(state, sha):
                return result("use", False, None, "current-head-use-report-absent",
                              "No counting composed use report with outcome success at this head or an "
                              "ancestor the use rules accept.")
        else:
            current_use = _current_marker(state, "use", head=sha, status="pass")
            applicable_use = state.applicable_use or current_use
            applicable_lawful = (
                bool(state.use_application.get("lawful")) if state.use_application is not None
                else applicable_use in state.markers if applicable_use is not None else False
            )
            if bought and (
                    applicable_use is None or not applicable_lawful
                    or not staffing_qualified(applicable_use)):
                return result("use", False, None, "current-head-use-absent", USE_HOLDER_DETAIL)
        current_proof = _current_marker(state, "proof", head=sha)
        if (current_proof is None or state.proof_current is False
                or (state.raw_output or {}).get("status") in raw_output.REFUSALS
                or (state.version_obligation or {}).get("status") in VERSION_REFUSALS
                or (state.proof_version_obligation or {}).get("status") in VERSION_REFUSALS):
            if (state.proof_version_obligation or {}).get("status") in VERSION_REFUSALS:
                failed = replace(state, version_obligation=state.proof_version_obligation)
                refusal = _version_obligation_refusal(failed, "proof")
                return result("proof", False, None, refusal.reason,
                              "Committed proof policy: " + refusal.detail)
            return result("proof", False, "fresh", "current-head-proof-absent-or-outdated")
        gate = _release_gate_status(state, sha)
        verdict = gate["verdict"]
        if verdict == "absent":
            detail = str(gate["reason"]).rstrip()
            if detail and detail[-1] not in ".!?":
                detail += "."
            if gate.get("pending"):
                return result(
                    "waiting", False, None, "latest-gate-evaluation-pending", detail
                )
            return result("waiting", False, None, "current-head-gate-evaluation-absent", detail)
        if verdict == "unidentified":
            return result(
                "waiting", False, None, "required-gate-unidentified", str(gate["reason"])
            )
        if verdict == "stale":
            return result(
                "waiting", False, None, "required-gate-evaluation-stale", str(gate["reason"])
            )
        if verdict == "red":
            return result(
                "waiting", False, None, "latest-gate-evaluation-failed", str(gate["reason"])
            )
        if verdict not in {"green", "none"}:
            return result(
                "waiting", False, None, "latest-gate-evaluation-not-successful",
                str(gate["reason"]),
            )
        merge = _merge_readiness(state, sha, gate)
        if merge["reason"] == "merge-verdict-unknown":
            return result("waiting", False, None, "merge-verdict-unknown", merge["detail"])
        if merge["reason"] == "merge-blocked-required-gate":
            return result("waiting", False, None, "merge-blocked-required-gate", merge["detail"])
        if merge["reason"] == "merge-blocked-unresolved-review-threads":
            return result("waiting", False, None, "merge-blocked-unresolved-review-threads",
                          merge["detail"])
        if merge["reason"] == "merge-blocked-unattributed":
            return result("waiting", False, None, "merge-blocked-unattributed", merge["detail"])
        reason = "all-evidence-complete" if reviewers else "all-evidence-complete;no-connected-reviewer-configured"
        return result("release-report", False, None, reason, merge["detail"])

    def final_pass(builder: Decision) -> Decision:
        if builder.stage != "final-pass":
            return result(builder.stage, builder.dispatch, builder.continuity, builder.reason,
                          builder.detail, builder.status)
        sha = str(_head_sha(state))
        # The relay's floor hold comes before the chain here too, so a ready record that skipped it is named as
        # owed rather than read through; the chain holds the cold reading in its place.
        evaluation = floor_evaluation(state)
        outcome = evaluation["outcome"]
        if outcome in {"blocked", "stalled", "unverifiable"}:
            return result("floor-" + outcome, False, None, "declared-floor-" + outcome, _floor_detail(evaluation))
        if outcome == "pending":
            return result("waiting", False, None, "latest-check-run-pending", _floor_detail(evaluation) or None)
        made = (Decision("floor", True, "resume", "current-head-floor-missing-or-red", _floor_detail(evaluation) or None)
                if outcome in {"fallback", "builder-missing", "builder-red"} else chain(sha))
        # Each check the handoff owed that the record doesn't name is owed whatever the chain or merge reads.
        reading = readiness_reading(state, builder_checks(state)) or {}
        rest = _owed_unnamed(state, {"checks": reading.get("checks") or [], "rows": reading.get("rows") or []},
                             str(reading.get("head")), _record_launch(state, str(reading.get("dispatch")))[0],
                             use_owed=effective_policy(state, rules).use_required) if reading.get("record") else []
        # A handoff that can't give its owed checks leaves the list unread, never clear: the final pass says so.
        unread = rest if isinstance(rest, dict) else None
        rest = rest if isinstance(rest, list) else []
        readers = _unreported_readers(state) if made.stage == "acceptance-criterion" else []
        # The chain already names its own stage, and each reader with no report, so each is listed once.
        chained_checks = ({("acceptance-criterion", entry["criterion"], entry["row"]) for entry in readers}
                          | {(made.stage, None, None)})
        rest = [entry for entry in rest
                if (entry.get("stage"), entry.get("criterion"), entry.get("row")) not in chained_checks]
        if made.stage == "release-report" and not rest:
            # The final pass stands until the holder runs release-report, so its send-back stays open.
            detail = builder.detail if unread is None else json.dumps(
                {**json.loads(builder.detail), "owed_list": unread}, ensure_ascii=True)
            return result("final-pass", False, None, "ready-reported", detail, status="holder-owned")
        # Reach holds the ready step, which comes straight after the floor, so reach owed on the builder's stage
        # is listed with the checks the record doesn't yet name, not lost behind them.
        owed_stage = made.stage in BUILDER_OWED_STAGES or (
            made.stage == "reach-read" and held_by_reach.get("stage") in {"ready-reviewers", "proof"})
        if not owed_stage and made.stage != "release-report" and not rest:
            return made
        # The holder is refused these on the builder route, so the ready record owed them: its final pass
        # names what the builder left, for the holder to send back.
        # In this route's own words: a version bump is a commit the builder owes, and readying reviewers is its.
        chained = ([{"stage": "builder-commit" if made.stage == "build" else made.stage, "criterion": None,
                     "row": None, "reason": made.reason,
                     "detail": None if made.stage in {"build", "ready-reviewers"} else made.detail}]
                   if owed_stage else [])
        if readers:
            # One entry per reader, as the record's unnamed checks are listed, so each owed check reads once.
            chained = [{"stage": "acceptance-criterion", "criterion": entry["criterion"], "row": entry["row"],
                        "reason": made.reason, "detail": None} for entry in readers]
        listed = chained + rest
        # `owed_chain` is the chain's own stage alone, so a reader adding the unnamed checks counts each once; where
        # the chain names several readers it is the first, as the chain names one stage, and `owed_list` has all.
        owed = {**json.loads(builder.detail), "owed_at_ready": listed[0], "owed_list": listed if unread is None
                else {**unread, "listed": listed}, "owed_chain": chained[0] if chained else None}
        return result("final-pass", False, None, "owed-at-ready", json.dumps(owed, ensure_ascii=True),
                      status="holder-owned")

    if builder_route:
        builder = _builder_route_decision(state)
        if builder.stage == "with-builder":
            # The builder's read-back shows what the final pass will read once it ends, holds and chain included.
            ended = final_pass(_builder_route_decision(state, as_ended=True))
            unlisted = _unlisted_builder_reason(ended.reason)
            detail = {**json.loads(builder.detail),
                      "if_ended": {"stage": ended.stage, "reason": ended.reason, "detail": ended.detail,
                                   **({"unlisted_builder_reason": unlisted} if unlisted else {})}}
            builder = replace(builder, detail=json.dumps(detail, ensure_ascii=True))
        return final_pass(builder)
    terms = _governing_terms_decision(state)
    if terms is not None:
        return result(terms.stage, terms.dispatch, terms.continuity, terms.reason, terms.detail, terms.status)
    if state.pr is None:
        if any(marker.name == "builder-session" for marker in state.issue_markers):
            return result(
                "open-pull-request", False, None, "builder-returned-without-pull-request",
                "Open the implementing pull request from the registered implementation branch.",
            )
        return result("build", True, "fresh", "pull-request-absent")
    sync = _synchronization_decision(state)
    if sync is not None:
        return result(sync.stage, sync.dispatch, sync.continuity, sync.reason, sync.detail)
    sha = _head_sha(state)
    if sha is None:
        return result("floor", True, "resume", "pull-request-head-sha-absent")
    evaluation = floor_evaluation(state)
    outcome = evaluation["outcome"]
    if outcome in {"blocked", "stalled", "unverifiable"}:
        return result("floor-" + outcome, False, None, "declared-floor-" + outcome,
                      _floor_detail(evaluation))
    if outcome in {"fallback", "builder-missing", "builder-red"}:
        return result("floor", True, "resume", "current-head-floor-missing-or-red",
                      _floor_detail(evaluation) or None)
    if outcome == "pending":
        return result("waiting", False, None, "latest-check-run-pending", _floor_detail(evaluation) or None)
    return chain(sha)


# The stages a builder-route holder doesn't run once a ready record stands, so the builder owed them at
# ready: those refused to the holder on this route, and readying reviewers, which the builder does there.
BUILDER_OWED_STAGES = frozenset({"build", "artifact", "floor", "review-disposition", "proof", "use",
                                 "ready-reviewers", "acceptance-criterion", "cold-reader", "cold-reading-post",
                                 "cold-reading-close"})
BUILDER_ROUTE_ARTIFACT_DETAIL = ("the holder writes or revises the plan and posts it as a draft "
                                 "marked `author=holder vendor=claude` or `vendor=codex`")


# A stopped builder goes on by its holder's restart once one check-in reads it progressing; a Shape stop, which
# says the agreed change is the wrong change, a builder in a bad state, and one that ended with neither a commit nor
# a check go to the owner, since restarting the last would only run the same end again. Each stopped decision names
# its way. Design: lib/DESIGN.md#the-builder-route
HOLDER_RESTART_WAY = ("run check-in once, unless the check-in just taken already shows this stop, then run handoff "
                      "--resume-reason TEXT where its reading shows the builder "
                      "progressing, a commit pushed or a check reported since its last launch began; a progressing "
                      "builder whose reading names only a state an earlier \"let it go on\" covers restarts with that "
                      "answer as its reason, and one in another bad state, or one that ended on its own with neither "
                      "a commit nor a check, goes to the owner with the reading and a recommendation")
OWNER_DIRECTION_WAY = ("run handoff --resume-reason TEXT carrying the owner's direction, once the owner gives it")
SHAPE_WAY = "the owner's: a Shape stop goes to the owner, and the builder resumes on the owner's word"


def _lease_stop(state: WorkState) -> tuple[str, str | None] | None:
    """How the term's last builder launch was stopped by its lease, with the holder's reason for an end, or None."""
    stretches = _term_stretch_rows(state)
    run = (stretches[-1][3] or {}) if stretches else {}
    cause = run.get("interruption_cause")
    if cause in ("lease-lapsed", "lease-ended"):
        return cause, run.get("lease_ended_reason")
    return None


def _launcher_reached_request(state: WorkState) -> str | None:
    """The request Codex's stream sent the launcher, which ended the term's last builder launch's turn, or None.

    The launcher answers such a request for nobody and fails the turn, so the builder stopped on its own; the
    holder meets it as any builder's own stop. Design: lib/DESIGN.md#a-codex-builder
    """
    stretches = _term_stretch_rows(state)
    method = ((stretches[-1][3] or {}) if stretches else {}).get("launcher_reached_request")
    return method if isinstance(method, str) and method.strip() else None


def _term_stretch_rows(state: WorkState) -> list[tuple]:
    term, _lane = _affirmed_review(state)
    return lifecycle.launch_bundles(state.record_root or records.default_record_root(),
                                    f"{state.repo}#{state.issue_number}", {"stretch"},
                                    after=term.timestamp if term else None)


def _watch_command(state: WorkState, pointer: dict) -> str:
    """The wait a launch is watched by: the holder's --root, this entrance, and the launch's own instalment.

    The handed-off report and the decision both compose it here, so the two never name different commands; the
    instalment is the launch's alone, since the wait picks out a launch by the instalment its request names.
    Design: lib/DESIGN.md#the-builder-route
    """
    return builder_wait.wait_command(state.repo, state.issue_number, state.holder_root,
                                     Path(__file__).resolve().parent.parent,
                                     builder_wait.launch_instalment(pointer))


def _builder_reading(state: WorkState, pointer: dict) -> dict[str, object]:
    """How one live builder is doing, read as the wait reads it, and the wait's command; a hand-started one isn't measured.

    Design: lib/DESIGN.md#the-builder-route
    """
    if pointer.get("hand") is True:
        return {"dispatch": pointer.get("dispatch_id"), "measured": False, "reason": builder_wait.HAND_NOT_MEASURED}
    values = builder_wait.read_once(pointer)
    return {"dispatch": pointer.get("dispatch_id"), **values, "wait": _watch_command(state, pointer)}


def _builder_route_decision(state: WorkState, *, as_ended: bool = False) -> Decision:
    """The next stage once the plan is settled on the builder route, from its stretch and readiness record.

    Design: lib/DESIGN.md#the-builder-route
    """
    work = f"{state.repo}#{state.issue_number}"
    store = state.record_root or records.default_record_root()
    live = [pointer for pointer in launch_tree.live_launches(store)
            if str(pointer.get("work", "")).lower() == work.lower()]
    if live and not as_ended:
        # The decision adds what it will read once the builder ends, so the builder can read its record back.
        detail: dict[str, object] = {"live": "; ".join(
            f"hand-started record {pointer['dispatch_id']} is open, awaiting its readiness record or "
            "run handoff --ended-reason" if pointer.get("hand") is True else
            f"stretch launch {pointer['dispatch_id']} is still running; wait for its readiness record"
            for pointer in live)}
        builders = [_builder_reading(state, pointer) for pointer in live]
        # One builder is the ordinary case, read at the detail's top level; only several need a list to tell apart.
        if len(builders) == 1:
            detail.update(builders[0])
        else:
            detail["builders"] = builders
        return Decision("with-builder", False, None, "builder-live", json.dumps(detail, ensure_ascii=True),
                        status="waiting")
    term, _lane = _affirmed_review(state)
    if not lifecycle.launch_bundles(store, work, {"stretch"}, after=term.timestamp if term else None):
        return Decision("handoff", False, None, "handoff-due",
                        "No stretch launch of this work in this term; compose the handoff and launch the builder.",
                        status="holder-owned", launch_settings=_handoff_launch_plan(state, None, safe=True))
    reading = readiness_reading(state, builder_checks(state)) or {}
    stopped = reading.get("status") == "stopped"
    stop = (reading.get("stop") or {}) if stopped else {}
    shape = stop.get("kind") == "shape"
    stopped_by_lease = _lease_stop(state)

    def stopped_record() -> Decision:
        return Decision("stretch-stopped", False, None,
                        "shape-stop" if shape else "cannot-launch" if stop.get("kind") == "cannot-launch"
                        else "builder-stopped",
                        json.dumps({"record": reading.get("record"), "stop": stop,
                                    "way_on": SHAPE_WAY if shape else HOLDER_RESTART_WAY}, ensure_ascii=True),
                        status="holder-owned")

    def lease_stopped(cause: str, ended: str | None) -> Decision:
        return Decision("stretch-stopped", False, None, cause, json.dumps(
            {"record": reading.get("record"), **({"stop": stop} if stopped else {}),
             "detail": (f"the holder ended the builder's lease: {ended}" if cause == "lease-ended" else
                        "nobody renewed the builder's lease in time, so its launcher stopped it"),
             "way_on": OWNER_DIRECTION_WAY if cause == "lease-ended" else HOLDER_RESTART_WAY}, ensure_ascii=True),
            status="holder-owned")
    # A lease the holder ended waits on the owner's direction whatever record the builder posted first, so the
    # holder never restarts it on its own; only a Shape stop, the owner's too, keeps its own way.
    if stopped_by_lease is not None and stopped_by_lease[0] == "lease-ended" and not shape:
        return lease_stopped(*stopped_by_lease)
    # The last launch's own stopped record says why it stopped, so it outranks a lapse; a record that names no
    # launch is read as the last one's, since the reading names one only to tell two launches apart.
    if stopped and reading.get("from_last_launch", True):
        return stopped_record()
    reached = _launcher_reached_request(state)
    if reached is not None and not (reading.get("status") == "ready" and reading.get("from_last_launch")):
        # Said as the builder's own stop, so no holder reads it as a stop that waits on anyone's word.
        return Decision("stretch-stopped", False, None, "launcher-reached-request", json.dumps(
            {"record": reading.get("record"), **({"stop": stop} if stopped else {}), "request": reached,
             "detail": f"the builder's turn ended on its own: Codex's stream sent the launcher a request, {reached}, "
                       "that the launcher answers for no one, so the turn failed",
             "way_on": HOLDER_RESTART_WAY}, ensure_ascii=True), status="holder-owned")
    # A lapse outranks an earlier launch's ready record: the builder that ran last is the one that stopped.
    if stopped_by_lease is not None and not (reading.get("status") == "ready" and reading.get("from_last_launch")):
        return lease_stopped(*stopped_by_lease)
    if stopped:
        return stopped_record()
    if reading.get("status") == "ready" and state.pr is None:
        # The stretch is the builder turn here, so a ready builder with no pull request owes one, as on the relay.
        return Decision("open-pull-request", False, None, "builder-returned-without-pull-request",
                        "Open the implementing pull request from the registered implementation branch.",
                        status="holder-owned")
    if reading.get("status") == "ready" and not reading.get("from_last_launch"):
        return Decision("stretch-stopped", False, None, "builder-stopped", json.dumps(
            {"record": reading.get("record"), "detail": "the term's last builder launch ended with no record of "
             "its own", "way_on": HOLDER_RESTART_WAY}, ensure_ascii=True), status="holder-owned")
    if reading.get("status") != "ready" or not reading.get("at_head"):
        not_at_head = reading.get("status") == "ready"
        return Decision("stretch-stopped", False, None,
                        "ready-record-not-at-head" if not_at_head else "builder-stopped",
                        json.dumps({"record": reading.get("record"), "head": reading.get("head"),
                                    "current_head": _head_sha(state), "way_on": HOLDER_RESTART_WAY} if not_at_head
                                   else {"record": None, "invalid": reading.get("invalid", []),
                                         "way_on": HOLDER_RESTART_WAY},
                                   ensure_ascii=True),
                        status="holder-owned")
    sync = _synchronization_decision(state)
    if sync is not None and sync.stage == "catch-up":
        return Decision("catch-up", False, None, "base-moved-after-ready",
                        "The holder's run catch-up resumes the builder to catch up with the base.",
                        status="holder-owned")
    if sync is not None:
        return sync  # Synchronization that can't be read holds, as it does on the relay route.
    return Decision("final-pass", False, None, "ready-reported",
                    json.dumps({"record": reading.get("record"), "reconciled": reading.get("reconciled"),
                                "unreconciled": reading.get("unreconciled"),
                                "send_back_spent": bool(_send_back_launches(state))}, ensure_ascii=True),
                    status="holder-owned")


def _draft_ready_detail(mechanical: bool) -> str:
    # Marking ready means the planned build is complete, not that the other checks have passed: they run after it.
    return ("Mark the pull request ready for its reviewers: the planned build is complete and the floor passes "
            "at this head. Run use where it is owed and every " + _reader_kind(mechanical) + " fresh reader at "
            "this same head "
            "while the reviewers read; no cold reading is owed before this step, and no finding is answered "
            "until every report is in.")


def registry_path() -> Path:
    return Path.home() / ".tradecraft" / "implementation-worktrees.json"


def read_registry() -> dict[str, object]:
    destination = registry_path()
    try:
        current = (json.loads(destination.read_bytes()) if destination.is_file()
                   else {"schema_version": 1, "worktrees": []})
    except (OSError, UnicodeError, ValueError) as exc:
        raise WorkError(f"cannot read implementation worktree registry: {destination}") from exc
    if (not isinstance(current, dict) or current.get("schema_version") != 1
            or not isinstance(current.get("worktrees"), list)
            or not all(isinstance(row, dict) for row in current["worktrees"])):
        raise WorkError("implementation worktree registry has an unsupported shape")
    return current


def write_registry(current: dict[str, object]) -> None:
    destination = registry_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    content = (json.dumps(current, ensure_ascii=True, indent=2) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(mode="wb", dir=destination.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(content)
        stream.flush()
    try:
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


def _git_snapshot(path: Path) -> tuple[str | None, str | None]:
    values = []
    for arguments in (("rev-parse", "HEAD"), ("status", "--porcelain")):
        result = _run_probe(
            ["git", "-C", str(path), *arguments], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=lifecycle.probe_timeout(),
        )
        values.append(result.stdout.decode("utf-8", errors="backslashreplace") if result.returncode == 0 else None)
    revision = values[0].strip() if values[0] else None
    return revision, values[1]


def holder_guard_status(holder_root: Path) -> str:
    settings = _json_object(holder_root / ".claude" / "settings.json")
    hooks = settings.get("hooks") if settings else None
    declarations = hooks.get("PreToolUse") if isinstance(hooks, dict) else None
    if not isinstance(declarations, list):
        return "unavailable"
    write_surfaces = {"Edit", "Write", "NotebookEdit", "Bash", "PowerShell"}
    for declaration in declarations:
        if not isinstance(declaration, dict):
            continue
        if "matcher" not in declaration:
            declared = write_surfaces
        else:
            matcher = declaration.get("matcher")
            declared = set(matcher.split("|")) if isinstance(matcher, str) else set()
        command_hooks = declaration.get("hooks")
        if not write_surfaces.issubset(declared) or not isinstance(command_hooks, list):
            continue
        for hook in command_hooks:
            if (not isinstance(hook, dict) or hook.get("type") != "command"
                    or not isinstance(hook.get("command"), str)):
                continue
            try:
                tokens = shlex.split(hook["command"].replace("\\", "/"))
            except ValueError:
                continue
            normalized = [token.removeprefix("./") for token in tokens]
            executable = Path(normalized[0]).name.casefold() if normalized else ""
            if (executable in {"python", "python.exe", "python3", "python3.exe",
                               "py", "py.exe"}
                    and "lib/holder_tree_guard.py" in normalized[1:]):
                return "available"
    return "unavailable"


def _registration_row(path: Path, repo: str, issue: int, instalment: str | None,
                      holder_session_id: str, *, holder_root: Path, branch: str,
                      guard_status: str | None = None) -> dict[str, object]:
    target = path.expanduser().resolve()
    holder = holder_root.expanduser().resolve()
    revision, status = _git_snapshot(target)
    return {
        "root": str(target), "repository": repo, "issue": issue,
        "instalment": instalment, "active": True,
        "holder_session_id": holder_session_id,
        "holder_write_guard": guard_status or holder_guard_status(holder),
        "holder_root": str(holder), "branch": branch,
        "revision_before": revision, "status_before": status,
    }


def register_worktree(path: Path, repo: str, issue: int, instalment: str | None,
                      holder_session_id: str, *, holder_root: Path, branch: str,
                      guard_status: str | None = None) -> None:
    target = path.expanduser().resolve()
    current = read_registry()
    rows = [row for row in current["worktrees"] if not (
        isinstance(row, dict) and str(row.get("root") or "").lower() == str(target).lower()
    )]
    rows.append(_registration_row(
        target, repo, issue, instalment, holder_session_id,
        holder_root=holder_root, branch=branch, guard_status=guard_status,
    ))
    current["worktrees"] = rows
    write_registry(current)


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(str(left.resolve())) == os.path.normcase(str(right.resolve()))


def _path_inside(path: Path, parent: Path) -> bool:
    try:
        path.expanduser().resolve().relative_to(parent.expanduser().resolve())
    except ValueError:
        return False
    return True


def _git_text(command: list[str], root: Path, purpose: str) -> str:
    result = _git(command, root)
    if result.returncode:
        raise WorkError(f"cannot {purpose}: {_git_failure(result)}")
    return result.stdout.decode("utf-8", errors="backslashreplace").strip()


def _git_top_level(root: Path, purpose: str) -> Path:
    top = Path(_git_text(["rev-parse", "--show-toplevel"], root, purpose))
    return top.expanduser().resolve()


def _git_common_directory(root: Path) -> Path:
    value = Path(_git_text(["rev-parse", "--git-common-dir"], root,
                           "inspect Git common directory"))
    return (value if value.is_absolute() else root / value).resolve()


def _ensure_implementation_parent_ignored(holder_root: Path) -> None:
    value = Path(_git_text(
        ["rev-parse", "--git-path", "info/exclude"], holder_root,
        "locate repository exclude file",
    ))
    destination = (value if value.is_absolute() else holder_root / value).resolve()
    try:
        existing = destination.read_bytes() if destination.is_file() else b""
    except OSError as exc:
        raise WorkError(f"cannot read repository exclude file: {destination}") from exc
    pattern = b"/.claude/worktrees/"
    if pattern in existing.splitlines():
        return
    separator = b"" if not existing or existing.endswith((b"\n", b"\r")) else b"\n"
    content = existing + separator + pattern + b"\n"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="wb", dir=destination.parent, delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(content)
        stream.flush()
    try:
        os.replace(temporary, destination)
    except OSError as exc:
        raise WorkError(f"cannot write repository exclude file: {destination}") from exc
    finally:
        temporary.unlink(missing_ok=True)


def _attached_branch(root: Path) -> str:
    result = _git(["symbolic-ref", "--quiet", "--short", "HEAD"], root)
    if result.returncode == 1:
        raise WorkError(f"implementation root is detached: {root}")
    if result.returncode:
        raise WorkError(f"cannot inspect implementation branch: {_git_failure(result)}")
    branch = result.stdout.decode("utf-8", errors="backslashreplace").strip()
    if not branch:
        raise WorkError(f"implementation root has no attached branch: {root}")
    return branch


def canonical_holder_root(root: Path) -> Path:
    holder = root.expanduser().resolve()
    if not holder.is_dir():
        raise WorkError(f"holder root does not exist: {holder}")
    top = _git_top_level(holder, "inspect holder Git top level")
    if not _same_path(top, holder):
        raise WorkError(f"holder root is not a Git worktree top level: {holder}")
    return holder


def _selected_remote(root: Path, purpose: str) -> str:
    remotes = [line for line in _git_text(["remote"], root, "list Git remotes").splitlines()
               if line]
    upstream = _git(["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"], root)
    if upstream.returncode == 0:
        tracking = upstream.stdout.decode("utf-8", errors="backslashreplace").strip()
        selected = next((remote for remote in remotes
                         if tracking.startswith(remote + "/")), None)
    else:
        selected = remotes[0] if len(remotes) == 1 else None
    if selected is None:
        raise WorkError(
            f"cannot {purpose}: select one tracked remote or leave exactly one remote"
        )
    return selected


def _landed_revision_source(transport: GitHubREST, repo: str, root: Path,
                            revision: str) -> tuple[Path, str]:
    holder = canonical_holder_root(root)
    if _git_text(["status", "--porcelain"], holder, "inspect holder status"):
        raise WorkError("holder source root must be clean")
    remote = _selected_remote(holder, "select landed-revision remote")
    repository_endpoint = f"repos/{repo}"
    repository = _dict(transport.get(repository_endpoint), repository_endpoint)
    default_branch = repository.get("default_branch")
    if not isinstance(default_branch, str) or not default_branch:
        raise WorkError("repository has no readable default branch")
    fetched = _git([
        "fetch", "--no-tags", remote,
        f"+refs/heads/{default_branch}:refs/remotes/{remote}/{default_branch}",
    ], holder)
    if fetched.returncode:
        raise WorkError(f"cannot refresh remote default branch: {_git_failure(fetched)}")
    advertised = _git([
        "ls-remote", "--heads", remote, f"refs/heads/{default_branch}",
    ], holder)
    if advertised.returncode:
        raise WorkError(f"cannot verify remote default branch: {_git_failure(advertised)}")
    fields = advertised.stdout.decode("ascii", errors="replace").strip().split()
    remote_head = _git_text(
        ["rev-parse", "--verify", f"refs/remotes/{remote}/{default_branch}^{{commit}}"],
        holder, "resolve refreshed remote default branch",
    )
    if len(fields) != 2 or fields[0] != remote_head:
        raise WorkError("refreshed default branch does not match its remote head")
    resolved = _git_text(
        ["rev-parse", "--verify", f"{revision}^{{commit}}"],
        holder, "resolve named consumer-tree revision",
    )
    reachable = _git(["merge-base", "--is-ancestor", resolved, remote_head], holder)
    if reachable.returncode == 1:
        raise WorkError("named revision is not reachable from the remote default branch head")
    if reachable.returncode:
        raise WorkError(f"cannot prove named revision reachability: {_git_failure(reachable)}")
    return holder, resolved


def _change_rows(repo: str, issue: int, instalment: str | None,
                 *, active_only: bool) -> list[dict[str, object]]:
    rows = read_registry()["worktrees"]
    return [row for row in rows if (
        (not active_only or row.get("active") is True)
        and _row_matches_change(row, repo, issue, instalment)
    )]


def _row_matches_change(row: dict[str, object], repo: str, issue: int,
                        instalment: str | None) -> bool:
    return (
        str(row.get("repository") or "").casefold() == repo.casefold()
        and row.get("issue") == issue
        and (instalment is None or row.get("instalment") == instalment)
    )


def _dispatch_inside_registered_root(path: Path, repo: str, issue: int,
                                     instalment: str | None) -> bool:
    for row in read_registry()["worktrees"]:
        root_value = row.get("root")
        if (row.get("active") is True and _row_matches_change(row, repo, issue, instalment)
                and isinstance(root_value, str) and root_value
                and _path_inside(path, Path(root_value))):
            return True
    return False


def _validate_implementation_row(row: dict[str, object], holder_root: Path, *,
                                 enforce_recorded_holder: bool = True) -> tuple[Path, str]:
    root_value = row.get("root")
    holder_value = row.get("holder_root")
    branch_value = row.get("branch")
    if not all(isinstance(value, str) and value for value in (
            root_value, holder_value, branch_value)):
        raise WorkError("active registration has invalid holder_root or branch evidence")
    implementation_root = Path(root_value).expanduser().resolve()
    recorded_holder = Path(holder_value).expanduser().resolve()
    if enforce_recorded_holder and not _same_path(recorded_holder, holder_root):
        raise WorkError(
            f"active registration belongs to another holder root: {recorded_holder}"
        )
    if not implementation_root.is_dir():
        raise WorkError(f"registered implementation root is missing: {implementation_root}")
    implementation_top = _git_top_level(
        implementation_root, "inspect implementation Git top level"
    )
    if not _same_path(implementation_top, implementation_root):
        raise WorkError(
            f"registered implementation root is not a Git worktree top level: {implementation_root}"
        )
    branch = _attached_branch(implementation_root)
    if branch != branch_value:
        raise WorkError(
            f"registered implementation branch mismatch: expected {branch_value}, found {branch}"
        )
    if not _same_path(
        _git_common_directory(implementation_root), _git_common_directory(holder_root)
    ):
        raise WorkError("registered implementation root belongs to another Git repository")
    return implementation_root, branch


def resolve_implementation_root(holder_root: Path, repo: str, issue: int,
                                instalment: str | None, *,
                                migrate: bool = True) -> tuple[Path, str, bool] | None:
    current = read_registry()
    matches = [row for row in current["worktrees"] if (
        row.get("active") is True and _row_matches_change(row, repo, issue, instalment)
    )]
    if not matches:
        return None
    if len(matches) != 1:
        raise WorkError(f"multiple active implementation roots match {repo}#{issue}")
    holder = canonical_holder_root(holder_root)
    row = matches[0]
    has_holder = "holder_root" in row
    has_branch = "branch" in row
    if not has_holder and not has_branch:
        root_value = row.get("root")
        if not isinstance(root_value, str) or not root_value:
            raise WorkError("active legacy registration has invalid root evidence")
        implementation_root = Path(root_value).expanduser().resolve()
        if not implementation_root.is_dir():
            raise WorkError(
                f"registered implementation root is missing: {implementation_root}"
            )
        implementation_top = _git_top_level(
            implementation_root, "inspect implementation Git top level"
        )
        if not _same_path(implementation_top, implementation_root):
            raise WorkError(
                "registered implementation root is not a Git worktree top level: "
                f"{implementation_root}"
            )
        if _same_path(implementation_root, holder):
            raise WorkError(
                "legacy registration names the holder root; run adopt with a distinct "
                "implementation root"
            )
        branch = _attached_branch(implementation_root)
        if not _same_path(
            _git_common_directory(implementation_root), _git_common_directory(holder)
        ):
            raise WorkError("registered implementation root belongs to another Git repository")
        migrated = dict(row)
        migrated["holder_root"] = str(holder)
        migrated["branch"] = branch
        resolved_root, resolved_branch = _validate_implementation_row(
            migrated, holder, enforce_recorded_holder=False
        )
        if migrate:
            row.update({"holder_root": str(holder), "branch": branch})
            try:
                write_registry(current)
            except OSError as exc:
                raise WorkError("cannot persist migrated implementation registration") from exc
        return resolved_root, resolved_branch, True
    implementation_root, branch = _validate_implementation_row(row, holder)
    return implementation_root, branch, False


def create_implementation_root(holder_root: Path, repo: str, issue: int,
                               instalment: str | None,
                               holder_session_id: str) -> tuple[Path, str]:
    holder = canonical_holder_root(holder_root)
    revision = _git_text(["rev-parse", "HEAD"], holder, "inspect holder HEAD")
    suffix = secrets.token_hex(6)
    branch = f"tradecraft/{issue}-{suffix}"
    target = holder / ".claude" / "worktrees" / f"issue-{issue}-{suffix}"
    _ensure_implementation_parent_ignored(holder)
    target.parent.mkdir(parents=True, exist_ok=True)
    # The cap is checked after the add here, so a refusal removes only a worktree and branch this add made.
    added = _git_unchecked(["worktree", "add", "-b", branch, str(target), "HEAD"], holder)
    if added.returncode:
        raise WorkError(f"cannot create implementation worktree: {_git_failure(added)}")
    try:
        lifecycle.after_write()
        implementation_root, attached_branch = _validate_implementation_row({
            "root": str(target), "holder_root": str(holder), "branch": branch,
        }, holder)
        created_revision = _git_text(
            ["rev-parse", "HEAD"], implementation_root, "inspect implementation HEAD"
        )
        if created_revision != revision:
            raise WorkError(
                "created implementation worktree does not begin at the holder revision"
            )
        # The registration reads the worktree before its one write, so a refusal raised here comes
        # before the row exists; once the row is written the worktree stays, named by it.
        register_worktree(
            implementation_root, repo, issue, instalment, holder_session_id,
            holder_root=holder, branch=attached_branch,
        )
    except lifecycle.PreflightCapExceeded:
        _discard_unregistered_worktree(holder, target, branch)
        raise
    return implementation_root, attached_branch


def _discard_unregistered_worktree(holder: Path, target: Path, branch: str) -> None:
    """A worktree refused at the cap before its registry row was written goes with the refusal:
    registering it would begin new work after the cap, and left unregistered it would be an orphan
    the next run never reuses."""
    with lifecycle.cleanup_scope():
        for command in (["worktree", "remove", "--force", str(target)], ["branch", "-D", branch]):
            try:
                result = _git(command, holder)
            except (OSError, subprocess.SubprocessError) as exc:
                print(f"work: {' '.join(command[:2])} after the cap failed: {exc}", file=sys.stderr)
                continue
            # A removal that exits nonzero leaves the worktree or branch behind, so it is said aloud.
            if result.returncode:
                print(f"work: {' '.join(command[:2])} after the cap failed: {_git_failure(result)}",
                      file=sys.stderr)


def publish_implementation_branch(root: Path, branch: str) -> str:
    retry = (
        "repair the remote selection, authentication, or connectivity and retry run build; "
        "the registered branch will be published and verified before launch"
    )
    try:
        remote = _selected_remote(root, "publish implementation branch")
    except WorkError as exc:
        raise WorkError(f"{exc}; {retry}") from exc
    pushed = _git(["push", "--set-upstream", remote,
                   f"HEAD:refs/heads/{branch}"], root)
    if pushed.returncode:
        raise WorkError(
            f"cannot publish implementation branch: {_git_failure(pushed)}; {retry}"
        )
    local = _git_text(["rev-parse", "HEAD"], root, "inspect published branch revision")
    remote_head = _git(["ls-remote", "--heads", remote, f"refs/heads/{branch}"], root)
    if remote_head.returncode:
        raise WorkError(
            f"cannot verify implementation branch: {_git_failure(remote_head)}; {retry}"
        )
    fields = remote_head.stdout.decode("ascii", errors="replace").strip().split()
    if len(fields) != 2 or fields[0] != local:
        raise WorkError(
            f"cannot verify implementation branch: expected {local} at {remote}/{branch}; {retry}"
        )
    return remote


def adopt_registration(holder_root: Path, implementation_root: Path, repo: str,
                       issue: int, instalment: str | None,
                       holder_session_id: str) -> tuple[Path, str]:
    holder_identity = holder_session_id.strip()
    if not holder_identity:
        raise WorkError("adopt requires --holder-session-id")
    holder = canonical_holder_root(holder_root)
    target = implementation_root.expanduser().resolve()
    if not target.is_dir():
        raise WorkError(f"implementation root does not exist: {target}")
    if _same_path(target, holder):
        raise WorkError("implementation root must be distinct from the holder root")
    top = _git_top_level(target, "inspect implementation Git top level")
    if not _same_path(top, target):
        raise WorkError(f"implementation root is not a Git worktree top level: {target}")
    branch = _attached_branch(target)
    if not _same_path(_git_common_directory(target), _git_common_directory(holder)):
        raise WorkError("implementation root belongs to another Git repository")
    entrance_branch = re.fullmatch(
        r"tradecraft/([1-9][0-9]*)-[0-9a-f]{12}", branch
    )
    if entrance_branch is not None and int(entrance_branch.group(1)) != issue:
        raise WorkError(
            f"implementation branch does not belong to issue {issue}: {branch}"
        )
    current = read_registry()
    if instalment is None and any(
            str(row.get("repository") or "").casefold() == repo.casefold()
            and row.get("issue") == issue
            and row.get("instalment") is not None
            for row in current["worktrees"]):
        raise WorkError(
            "adopt requires --instalment because named instalment registrations exist "
            f"for {repo}#{issue}"
        )
    adopted = _registration_row(
        target, repo, issue, instalment, holder_identity,
        holder_root=holder, branch=branch,
    )
    for row in current["worktrees"]:
        if _row_matches_change(row, repo, issue, instalment):
            row["active"] = False
    current["worktrees"].append(adopted)
    write_registry(current)
    return target, branch


def release_registration(repo: str, issue: int, holder_root: Path,
                         instalment: str | None) -> Path:
    holder = holder_root.expanduser().resolve()
    current = read_registry()
    matches = [row for row in current["worktrees"] if (
        str(row.get("repository") or "").casefold() == repo.casefold()
        and row.get("issue") == issue
        and (instalment is None or row.get("instalment") == instalment)
        and isinstance(row.get("root"), str)
        and _same_path(Path(str(row.get("holder_root") or row["root"])), holder)
    )]
    if not matches:
        raise WorkError(f"no implementation registration matches {repo}#{issue}")
    active_matches = [row for row in matches if row.get("active") is True]
    if len(active_matches) > 1:
        raise WorkError(f"multiple implementation registrations match {repo}#{issue}")
    if active_matches:
        selected = active_matches[0]
        selected["active"] = False
        write_registry(current)
    else:
        selected = matches[-1]
    # A released change gets no more turns, so its waiting sessions get no more
    # pings; each runner ends at its next step.
    # Design: lib/DESIGN.md#keeping-a-waiting-session-warm
    keep_warm.drop_work(f"{repo}#{issue}", instalment)
    return Path(str(selected["root"])).expanduser().resolve()


def sweep_registry(transport: GitHubREST) -> None:
    current = read_registry()
    changed = False
    for row in current["worktrees"]:
        if row.get("active") is not True:
            continue
        repo = row.get("repository")
        issue_number = row.get("issue")
        if not isinstance(repo, str) or not isinstance(issue_number, int):
            print("work: warning: active registry row has invalid change identity",
                  file=sys.stderr)
            continue
        try:
            base = f"repos/{repo}"
            issue_endpoint = f"{base}/issues/{issue_number}"
            issue = _dict(transport.get(issue_endpoint), issue_endpoint)
            comments = _get_list(transport, f"{issue_endpoint}/comments")
            config_root = Path(str(row.get("holder_root") or row.get("root") or ""))
            config = load_work_config(config_root.expanduser().resolve())
            pulls = _implementing_candidates(transport, repo, issue_number, issue, comments, config)
            candidates = sorted(_candidate_prs(
                issue_number, issue, comments, pulls, config, include_closed=True
            ))
            registered_branch = row.get("branch")
            if isinstance(registered_branch, str) and registered_branch:
                matching_candidates = []
                for candidate in candidates:
                    pull = next((item for item in pulls
                                 if item.get("number") == candidate), None)
                    if pull is None:
                        raise WorkError("implementing pull request state is absent")
                    head = pull.get("head")
                    pull_branch = head.get("ref") if isinstance(head, dict) else None
                    if not isinstance(pull_branch, str) or not pull_branch:
                        raise WorkError("implementing pull request branch is absent")
                    if pull_branch == registered_branch:
                        matching_candidates.append(candidate)
                candidates = matching_candidates
            if len(candidates) > 1:
                raise WorkError("multiple implementing pull requests are terminal candidates")
            if candidates:
                pull = next((item for item in pulls
                             if item.get("number") == candidates[0]), None)
                if pull is None:
                    raise WorkError("implementing pull request state is absent")
                terminal = bool(pull.get("merged_at")) or str(
                    pull.get("state") or ""
                ).lower() == "closed"
                if terminal:
                    row["active"] = False
                    changed = True
            elif str(issue.get("state") or "").lower() == "closed":
                row["active"] = False
                changed = True
        except (KeyError, OSError, UnicodeError, ValueError, WorkError) as exc:
            print(
                f"work: warning: cannot determine terminal state for {repo}#{issue_number}: {exc}",
                file=sys.stderr,
            )
    if changed:
        write_registry(current)


# The implementer stages that can write, so the entrance composes each one's prompt with its
# allowance sentence. The use consumer is bounded too, but the holder writes its dispatch and its
# seat launcher appends the notice, so it joins this set only in the allowance command, which
# prints the sentence a holder-written dispatch carries.
# Design: lib/DESIGN.md#the-github-write-bound (GITHUB_BOUND_STAGES through validated_grants)
GITHUB_BOUND_STAGES = frozenset({"artifact", "build", "floor", "review-disposition"})
CLOUD_GRANT_REFUSED = "allowance --cloud: a write grant cannot ride a cloud launch"


def _stage_allowance(state: WorkState, stage: str, branch: str | None,
                     grants=()) -> dict[str, object]:
    pr_number = state.pr.get("number") if state.pr else None
    return github_allowance.allowance_for(
        stage, repository=state.repo, branch=branch,
        pull_request=pr_number if isinstance(pr_number, int) else None, grants=grants)


def _github_write_report(state: WorkState) -> dict[str, object]:
    """Refusals and grants recorded by this term's bounded launches; gates nothing."""
    try:
        # Every stage: the launcher arms the bound for any implementer stage it is given, so a
        # refusal can come from one outside GITHUB_BOUND_STAGES; a launch it did not bound adds nothing.
        rows = lifecycle.launch_bundles(state.record_root or records.default_record_root(),
            f"{state.repo}#{state.issue_number}", None)
        rows = work_recovery.scoped(state, rows, include_released=True)
    except Exception as exc:
        # This rides on every entrance and release report, so any failure reading records is
        # reported here, as unknown with its error, and never stops the report it rides on.
        return {"status": "unknown", "reason": type(exc).__name__ + ": " + str(exc),
                "refusals": [], "grants": []}
    refusals, grants, unread = [], [], []
    for _order, _bundle, request, run in rows:
        identity = {"dispatch_id": request.get("dispatch_id"), "stage": request.get("stage")}
        bound = run.get("github_write_bound")
        if run.get("github_write_refusals_unknown"):
            unread.append(f"{identity['dispatch_id']}: {run['github_write_refusals_unknown']}")
        elif ("github_write_refusals" not in run and isinstance(bound, dict)
              and bound.get("child_settings")):
            # A launch that prepared child settings prepared a log with them, which its own check
            # or its children's writes to, even a Codex launch whose own check did not run. A
            # launcher that died, or is still running, before reading that log has not shown
            # what was refused; a cloud run prepared none, so it stays as it is.
            unread.append(f"{identity['dispatch_id']}: its refusals were never read from its log")
        for entry in run.get("github_write_refusals") or ():
            if isinstance(entry, dict):
                refusals.append({**identity, **{key: entry.get(key) for key in (
                    "scope", "entry", "command", "reason", "allowance")}})
        allowance = bound.get("allowance") if isinstance(bound, dict) else None
        for grant in (allowance or {}).get("grants") or ():
            if isinstance(grant, dict):
                grants.append({**identity, **grant})
    if unread:
        # A launch whose log was lost may have refused more than its record shows.
        return {"status": "unknown", "reason": "a launch's refusal log could not be read: "
                + "; ".join(unread), "refusals": refusals, "grants": grants}
    # "read": the lists are complete for the scoped launches; each refusal was refused, not made.
    return {"status": "read", "refusals": refusals, "grants": grants}


def validated_grants(state: WorkState, comment_ids, stage: str, continuity: str | None
                     ) -> list[dict[str, object]]:
    """The write grants a resumed turn may carry, or a refusal before anything launches."""
    if not comment_ids:
        return []
    brief, _pair = _affirmed_review(state)
    if brief is None or not str(brief.source_id or "").isdigit():
        raise WorkError("--grant requires an affirmed brief comment")
    comments = {str(comment.get("id")): comment for comment in state.issue_comments}
    accepted = []
    for comment_id in comment_ids:
        comment = comments.get(str(comment_id))
        body = comment.get("body") if comment else None
        if not isinstance(body, str):
            raise WorkError(f"--grant {comment_id}: no such comment on the issue")
        # As with every marker that advances the entrance, only a configured producer's counts.
        if _author(comment).lower() not in state.config.marker_producers:
            raise WorkError(f"--grant {comment_id} refused: its author is not a configured marker producer")
        try:
            grant = github_allowance.parse_grant(int(comment_id), body)
            accepted.append(github_allowance.validate_grant(
                grant, brief_comment=int(brief.source_id), brief_body=brief.body, stage=stage,
                resumed=continuity == "resume", repository=state.repo))
        except github_allowance.GrantError as exc:
            raise WorkError(f"--grant {comment_id} refused: {exc}") from exc
    return accepted


def _check_account(mechanical: bool) -> str:
    """What a build or repair turn runs and returns for each check it owes; one text for both lanes."""
    # A small repair shouldn't rerun a long check that nothing since its last run can reach.
    # Design: lib/DESIGN.md#a-relay-turns-own-checks
    if mechanical:
        noun, ident = "row", "row number"
        mapping = (
            " At the end of every build or implementation repair (including reviewer disposition, "
            "use findings, or a floor turn changing implementation), map each affirmed brief row "
            "to a committed test carried by CI, a check you can run, or an owed fresh reader. "
            "Where a row names its checks after `Checks:` in the owner's cell, map those named checks "
            "rather than your own reading of the row; map a row that names none as before. "
            "Commit executable obligations as tests where feasible."
        )
        fresh = (
            " Return each owed fresh-reader row's number and exact affirmed row text, required capability "
            "and needed inputs for a separate holder-launched recorded seat; do not launch or judge that reader."
        )
    else:
        noun, ident = "criterion", "ID"
        mapping = (
            " At the end of every build or implementation repair (including reviewer disposition, "
            "use findings, or a floor turn changing implementation), map every artifact acceptance "
            "criterion to a committed test carried by CI, a check you can run, or an owed fresh reader. "
            "Commit executable criteria as tests when they can be tests."
        )
        fresh = (
            " Return each owed fresh-reader criterion's ID and exact artifact text "
            "for a separate holder-launched recorded seat; do not launch or judge that reader."
        )
    return mapping + (
        f" For each remaining builder-executable {noun}, run its check at this turn's final head "
        "when it has no earlier result in this change that you can cite by revision, or when anything "
        "changed since the revision it last ran at can affect it: this turn's commits, an earlier "
        "turn's, or a merge of the base. Where you cannot rule out that a change affects it, run it. "
        f"Run every {noun} that a holder reading in this dispatch, or the holder's own text sent with "
        "it, names to be run, whatever your own view, unless an earlier turn of yours already ran it after "
        "receiving that reading. "
        f"Return each {noun} you ran with its {ident}, command or procedure, tested revision, result "
        f"and limitation. Return every other builder-executable {noun} too, with its {ident}, the "
        "revision it last ran at, its result there, and why nothing changed since that revision can "
        "affect it; the holder reads each such reason and has the check run where it does not hold."
    ) + fresh + (
        f" Owe this whole account, every {noun} run at the final head or returned from its last run "
        "with its reason, after every repair, even on an already-ready pull request."
    )


def _stage_prompt(state: WorkState, decision: Decision, root: Path | None = None,
                  branch: str | None = None, *, floor_command: str | None = None,
                  merge_obligation: MergeObligation | None = None,
                  version_instruction: str = "",
                  resumed: ResumeSource | None = None,
                  merge_script: str | None = None, cloud: bool = False,
                  grants=()) -> bytes:
    if decision.stage == "use":
        raise WorkError("the entrance does not dispatch the use stage; return it to the holder")
    if decision.stage == "cold-seat":
        if root is None:
            raise WorkError("cold-seat dispatch requires its isolated working root")
        return _cold_stage_prompt(state, root)
    if state.validated_markers is None:
        validate_marker_claims(state)
    brief, lane_pair = _affirmed_review(state)
    mechanical = lane_pair == ("ordinary", "mechanical")
    instruction = (
        "Perform exactly the stage named in this dispatch and return to the holder. "
        "Do not start or dispatch a later stage."
        " Your final message is your return to the holder. A path to a file you wrote, "
        "or a pointer telling the holder to retrieve that file, is not a return."
    )
    if decision.stage == "artifact":
        instruction += (
            " Return the whole artifact text in your final message, opening with the affirmed "
            "implementation brief below quoted verbatim as a Markdown blockquote."
        )
    if decision.stage == "build":
        instruction += (
            " Tell the holder to post <!-- tradecraft:builder-session:v1 session=SESSION --> "
            "on the issue using the session id printed by the launcher."
        )
    if branch is not None:
        instruction += _branch_instruction(branch)
    if decision.stage == "build":
        instruction += (
            " Build and validate the affirmed work and any supplied settled artifact, commit "
            "the finished change, push the supplied branch, and then return to the holder."
        )
    if decision.stage == "floor":
        if not isinstance(floor_command, str) or not floor_command.strip() or "\x00" in floor_command:
            raise WorkError("composed run floor requires --floor-command with the exact repository command")
        instruction += (
            " Run this exact floor command:\n" + floor_command + "\n"
            "Return the actual tested head, command, output and result, and on success return "
            "<!-- tradecraft:floor:v1 head=TESTED_HEAD status=pass --> for the holder to post. "
            "A failed command produces no passing marker line."
        )
    if decision.stage in {"build", "floor", "review-disposition"}:
        instruction += " " + build_reach.PRESERVATION
        instruction += version_instruction
        instruction += _check_account(mechanical)
    if decision.stage == "review-disposition":
        instruction += CLOUD_REPLY_INSTRUCTION if cloud else _thread_resolution_clause(state)
    if decision.stage in GITHUB_BOUND_STAGES:
        # Design: lib/DESIGN.md#the-github-write-bound
        instruction += " " + (github_allowance.cloud_sentence(decision.stage) if cloud else github_allowance.sentence(
            _stage_allowance(state, decision.stage, branch, grants)))
    explicit_artifact = decision.stage == "artifact"
    phase = state.artifact_phase or _artifact_phase(state)
    problem = _artifact_source_problem(state, decision.stage)
    if problem:
        raise WorkError(problem)
    prior_holder_readings = ()
    if mechanical and not explicit_artifact:
        artifact = None
    elif explicit_artifact:
        artifact = phase.latest_draft or phase.prior_artifact
        if phase.latest_draft is None and artifact is not None:
            prior_holder_readings = phase.prior_holder_readings
    else:
        artifact = phase.settled_artifact
    if brief is None:
        raise WorkError(f"{decision.stage} dispatch requires an authorized affirmed brief")
    author = _artifact_author(state) if explicit_artifact else None
    revision = explicit_artifact and artifact is not None and artifact is phase.revision_draft
    revision_sources = (
        [artifact, *phase.revision_verdicts, *phase.revision_readings] if revision else []
    )
    pr_number = state.pr.get("number") if state.pr else None
    facts = {
        "schema_version": 1,
        "work": f"{state.repo}#{state.issue_number}",
        "producer_version": records.producer_version(),
        "stage": decision.stage,
        "continuity": decision.continuity,
        "reason": decision.reason,
        "detail": decision.detail,
        "pull_request": pr_number,
        "head": _head_sha(state),
        "artifact_source": _marker_setting_source(artifact) if artifact else None,
        "artifact_settlement": (
            {"source": _marker_setting_source(phase.latest_settlement),
             "route": phase.latest_settlement.attributes["route"],
             "effective_origin": _marker_setting_source(phase.settlement_origin)
             if phase.settlement_origin else None}
            if phase.latest_settlement and not explicit_artifact and not mechanical else None
        ),
        "review_risk": lane_pair[0] if lane_pair else None,
        "review_lane": lane_pair[1] if lane_pair else None,
        "lane_reason": (
            "holder-explicit artifact stage remains authoritative for the owner-affirmed "
            "mechanical lane and advances no later stage"
            if mechanical and explicit_artifact
            else "owner-affirmed mechanical lane skips the artifact, cold seat, and use"
            if mechanical
            else None
        ),
        "author": author.as_dict() if author is not None else None,
        "revision_sources": [_governing_identity(marker) for marker in revision_sources],
    }
    fetches = [
        f"gh api --method GET repos/{state.repo}/issues/{state.issue_number}",
        f"gh api --method GET --paginate repos/{state.repo}/issues/{state.issue_number}/comments",
    ]
    if isinstance(pr_number, int):
        fetches.extend((
            f"gh api --method GET repos/{state.repo}/pulls/{pr_number}",
            f"gh api --method GET --paginate repos/{state.repo}/issues/{pr_number}/comments",
        ))
    sections = [
        instruction,
        json.dumps(facts, ensure_ascii=True, indent=2, sort_keys=True),
        "--- affirmed implementation brief begin ---\n" + brief.body
        + "\n--- affirmed implementation brief end ---",
    ]
    if merge_obligation is not None:
        sections.insert(0, merge_obligation.prompt(branch or BRANCH_PLACEHOLDER, merge_script))
    if artifact is not None:
        artifact_label = "artifact under revision" if explicit_artifact else "settled artifact"
        draft_explanation = _settled_draft_explanation(phase) if not explicit_artifact else None
        if draft_explanation:
            sections.append(draft_explanation)
        if revision and decision.continuity == "resume" and author.status == "proved" and (
                resumed is not None and resumed.session == author.session):
            sections.append(
                f"This turn resumes the session that wrote the artifact under revision below "
                f"(session {author.session}, bundle {author.bundle}). Revise your draft against "
                "the cold verdicts and holder readings that follow it."
            )
        elif revision and decision.continuity == "fresh" and author.status == "none":
            sections.append(
                "You are a new author. You did not write the artifact under revision below, and no "
                f"author session for it could be resumed ({author.reason}: {author.detail}). Read it "
                "whole, then revise it against the cold verdicts and holder readings that follow it."
            )
        sections.append(
            f"--- {artifact_label} begin ---\n" + artifact.body
            + f"\n--- {artifact_label} end ---"
        )
    if revision and phase.revision_verdicts:
        sections.append(
            "Each cold verdict below is the whole comment the holder posted, oldest first. "
            "Repair what each one names."
        )
        current = {id(verdict) for verdict in phase.current_verdicts}
        for verdict in phase.revision_verdicts:
            verdict_label = (
                f"cold verdict against the artifact under revision ({_marker_setting_source(verdict)})"
                if id(verdict) in current else
                f"cold verdict against an earlier draft of this artifact ({_marker_setting_source(verdict)})"
            )
            sections.append(
                f"--- {verdict_label} begin ---\n" + verdict.body
                + f"\n--- {verdict_label} end ---"
            )
    if revision and phase.revision_readings:
        prior_holder_readings = phase.revision_readings
    if prior_holder_readings:
        reading_label = (
            "holder reading made against artifact under revision "
            "(governs where it differs)"
        )
        sections.append(
            "The newest governs where readings differ from each other."
        )
        for reading in prior_holder_readings:
            sections.append(
                f"--- {reading_label} begin ---\n" + reading.body
                + f"\n--- {reading_label} end ---"
            )
    if (decision.stage in {"build", "floor", "review-disposition"}
            and not mechanical and phase.holder_readings):
        sections.append(
            "Holder readings govern where they differ from the settled artifact. "
            "The newest governs where readings differ from each other. "
            "A holder reading recording the owner's ruling on an affirmed row governs that row. "
            "The affirmed brief otherwise remains binding over the artifact and readings."
        )
        for reading in phase.holder_readings:
            sections.append(
                "--- holder reading begin ---\n" + reading.body
                + "\n--- holder reading end ---"
            )
    # These stages all resume the one builder, so whichever turn runs next carries the reading and is its review.
    if decision.stage in {"build", "floor", "review-disposition"}:
        # Each reader of the round is its own reading, so each `open` travels whole in its own section.
        for owed in _owed_cold_reading(state) or []:
            sections.append(COLD_READING_REVIEW + "\n\n--- cold reading begin ---\n" + owed.body
                            + "\n--- cold reading end ---")
    sections.append("Fetch current state only if this stage needs it:\n" + "\n".join(fetches))
    return ("\n\n".join(sections) + "\n").encode("utf-8")


def _thread_resolution_clause(state: WorkState) -> str:
    """Where the base branch's rules require it, the answering turn resolves each thread."""
    facts = state.synchronization or {}
    if (facts.get("thread_resolution") or {}).get("required") is not True:
        return ""
    read = facts.get("review_threads") or {}
    known = {
        thread.get("comment_id"): thread.get("thread_id")
        for thread in (read.get("threads") or [])
        if isinstance(thread, dict) and isinstance(thread.get("comment_id"), int)
        and isinstance(thread.get("thread_id"), str)
    } if read.get("status") == "read" else {}
    unanswered, _ignored = _undisposed_threads(state)
    clause = THREAD_RESOLUTION_INSTRUCTION
    if unanswered:
        clause += " Unanswered inline threads (root comment id -> thread id): " + "; ".join(
            f"{identity} -> {known.get(identity) or 'thread id unknown'}" for identity in unanswered
        ) + "."
    answered = _answered_unresolved_threads(state)
    if answered:
        clause += (
            " Already answered; resolve without a new reply (root comment id -> thread id): "
            + "; ".join(f"{thread['comment_id']} -> {thread['thread_id']}" for thread in answered)
            + "."
        )
    if any(identity not in known for identity in unanswered):
        owner, _, name = state.repo.partition("/")
        number = state.pr.get("number") if state.pr else None
        clause += (
            " Where a thread id is unknown, do not guess it: read it with exactly this command "
            "and take the id of the thread whose first comment's databaseId is the root comment "
            "id:\ngh api graphql -f query='query($owner:String!,$name:String!,$number:Int!)"
            "{repository(owner:$owner,name:$name){pullRequest(number:$number){reviewThreads"
            "(first:100){nodes{id isResolved comments(first:1){nodes{databaseId}}}}}}}' "
            f"-f owner={owner} -f name={name} -F number={number}\n"
        )
    return clause


def _branch_instruction(branch: str) -> str:
    return (
        f" The entrance placed this change on branch {branch}. Remain on that branch; "
        "do not create or switch to another branch."
    )


def _bind_prompt_branch(prompt: bytes, branch: str | None) -> bytes:
    placeholder = BRANCH_PLACEHOLDER.encode("ascii")
    if branch is not None:
        return prompt.replace(placeholder, branch.encode("utf-8"))
    return prompt.replace(_branch_instruction(BRANCH_PLACEHOLDER).encode("utf-8"), b"")


def _cold_stage_prompt(state: WorkState, root: Path) -> bytes:
    if state.validated_markers is None:
        validate_marker_claims(state)
    phase = state.artifact_phase or _artifact_phase(state)
    artifact = phase.latest_draft
    brief = next((marker for marker in reversed(state.issue_markers)
                  if marker.name == "affirmed-brief"), None)
    if artifact is None or brief is None:
        raise WorkError("cold-seat dispatch requires authorized artifact and affirmed-brief comments")
    artifact_bytes = artifact.body.encode("utf-8")
    digest = artifact_digest(artifact.body)
    revision, _status = _git_snapshot(root)
    commit = revision or "no commit is present; report what the working root contains"
    opening = (
        "Judge only the artifact and affirmed implementation brief in this dispatch. "
        "Do not read the issue thread, dispatch another seat, or continue into another stage.\n"
        f"Working root: {root.resolve()}\n"
        f"Commit to confirm before reading: {commit}\n"
        "Injected always-on text from outside this working root and dispatch is not governing text.\n"
        f"Artifact sha256: {digest}\n"
        "Sha256 basis: the whole body with CRLF and CR replaced by LF before UTF-8 encoding.\n"
        "The byte count and inlined bytes describe the original body.\n"
        f"Artifact byte count: {len(artifact_bytes)}\n\n"
        "--- artifact exact bytes begin ---\n"
    ).encode("utf-8")
    middle = (
        "\n--- artifact exact bytes end ---\n\n"
        "--- affirmed implementation brief begin ---\n"
    ).encode("utf-8")
    procedure = (
        "\n--- affirmed implementation brief end ---\n\n"
        "The bar is plausible: decide whether a plausible builder holding only these two texts "
        "would deliver every implementation-brief reader cell not marked unchanged.\n"
        "Return exactly one verdict: would; would not, naming each failed claim, criterion, or "
        "choice one line each; or not settleable, naming the unsettled readings and what turns "
        "on the owner's choice. Name the artifact sha256, byte count, and confirmed commit.\n"
        "Trace both directions: every non-unchanged reader cell has a criterion, and every "
        "criterion names a reader cell or is explicitly labelled execution detail.\n"
        "Where a brief row names its checks, every named check must be carried by at least one "
        "criterion that fails where that check fails; a named check no criterion carries is a "
        "failed point.\n"
        "Apply the closed-fork test against the brief, not the withheld issue: not settleable "
        "applies only when a criterion turns on an owner choice the brief does not settle.\n"
        "Between rounds the draft carries only one line per adverse-verdict point. The pull "
        "request carries verdict and revision status and what adverse verdicts changed; a "
        "decision entry, or the pull request where none is warranted, carries a false earlier "
        "claim and its retraction; a decision entry carries abandoned drafting approaches. "
        "This list is closed.\n"
    ).encode("utf-8")
    return b"".join((opening, artifact_bytes, middle, brief.body.encode("utf-8"), procedure))


# Git commands here that change a repository, working copy or remote; their callers read only the exit status.
GIT_WRITES = (("worktree", "add"), ("worktree", "remove"), ("branch", "-D"), ("push",), ("fetch",), ("merge",),
              ("add",))


def _git_writes(command: list[str]) -> bool:
    return any(tuple(command[:len(prefix)]) == prefix for prefix in GIT_WRITES)


def _git(command: list[str], root: Path) -> subprocess.CompletedProcess[bytes]:
    result = _git_unchecked(command, root)
    if _git_writes(command):
        lifecycle.after_write()
    return result


def _git_unchecked(command: list[str], root: Path) -> subprocess.CompletedProcess[bytes]:
    """A Git command without the cap's check after a write, for a caller that checks it itself."""
    environment = {
        key: value for key, value in os.environ.items()
        if key not in {"GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"}
    }
    writes = _git_writes(command)
    # A write that exited 0 stands even when a held pipe cut its output short; a read's output must be whole.
    # A write before the launch is not cut at the cap's end, only at the printed return less the reserve.
    result = _run_probe(
        ["git", "-C", str(root), *command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, env=environment, writes=writes,
        timeout=lifecycle.write_timeout(120) if writes else lifecycle.probe_timeout(120),
    )
    return result


def _git_failure(result: subprocess.CompletedProcess[bytes]) -> str:
    return result.stderr.decode("utf-8", errors="backslashreplace").strip() or str(result.returncode)


@contextmanager
def judging_root(root: Path):
    try:
        with recipient_tree.neutral_judging_root(root) as recipient:
            yield recipient
    except recipient_tree.RecipientTreeError as exc:
        raise WorkError(str(exc)) from exc


def _json_object(path: Path) -> dict[str, object] | None:
    try:
        value = json.loads(path.read_bytes())
    except (OSError, UnicodeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def _time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _matching_bundles(
    work_value: str, stages: set[str] | frozenset[str], record_root: Path, *,
    completed_no_later_than: str | None = None,
    completed_after: str | None = None,
    outcomes: frozenset[str] | None = SUCCESSFUL_BUNDLE_OUTCOMES,
    schema_policy: str = "strict",
) -> list[tuple[str, str, dict[str, object], dict[str, object]]]:
    candidates: list[tuple[str, str, dict[str, object], dict[str, object]]] = []
    if not record_root.is_dir():
        return candidates
    boundary = _time(completed_no_later_than)
    term_start = _time(completed_after)
    index = lifecycle.store_index(record_root)
    try:
        if index is None:
            run_paths = record_root.rglob("*.run.json")
            pair = lambda run_path, request_path: (_json_object(run_path), _json_object(request_path))
        else:
            # Design: lib/DESIGN.md#the-entrances-work-before-a-launch
            # Only this change's requests for these stages are copied, and only their runs are read;
            # any other request is skipped below whatever its run holds, so the result is unchanged.
            wanted = {path: value for path, _raw, value in index.requests(
                where=lambda value: isinstance(value, dict)
                and str(value.get("work") or "").lower() == work_value.lower()
                and isinstance(value.get("stage"), str) and value.get("stage") in stages)}
            run_paths = index.runs_listing()

            def pair(run_path, request_path):
                request = wanted.get(request_path)
                if request is None:
                    return None, None
                run = index.run(run_path)[1]
                return (run if isinstance(run, dict) else None), request
        for run_path in run_paths:
            request_name = run_path.name.removesuffix(".run.json") + ".request.json"
            run, request = pair(run_path, run_path.with_name(request_name))
            if run is None or request is None:
                continue
            if (str(request.get("work") or "").lower() != work_value.lower()
                    or request.get("stage") not in stages):
                continue
            completed = str(run.get("completed_at") or "")
            completed_time = _time(completed)
            if completed_time is None:
                continue
            if term_start is not None and (completed_time is None or completed_time <= term_start):
                continue
            unsupported_request = request.get("schema_version") != records.SCHEMA_VERSION
            unsupported_run = run.get("schema_version") != records.SCHEMA_VERSION
            # Draft credit ignores historical schemas; discovery defers proof to resume selection.
            if schema_policy == "skip" and (unsupported_request or unsupported_run):
                continue
            if schema_policy != "defer" and unsupported_request:
                raise WorkError(
                    f"matching dispatch bundle has unsupported request schema: {run_path}"
                )
            if schema_policy != "defer" and unsupported_run:
                raise WorkError(
                    f"matching dispatch bundle has unsupported run schema: {run_path}"
                )
            if outcomes is not None and run.get("outcome") not in outcomes:
                continue
            if run.get("outcome") == "invalid_artifact_return" and request.get("stage") != "artifact":
                continue
            if boundary is not None and (completed_time is None or completed_time > boundary):
                continue
            candidates.append((completed, str(run_path), request, run))
    except OSError:
        return []
    return sorted(candidates)


def _latest_public_marker(state: WorkState, name: str, **attributes: str) -> Marker | None:
    candidates = [
        marker for marker in _state_markers(state)
        if marker.name == name and _public_marker_valid(state, marker)
        and all(marker.attributes.get(key) == value for key, value in attributes.items())
    ]
    return max(
        enumerate(candidates), key=lambda item: _marker_recency(item[1], item[0])
    )[1] if candidates else None


def _check_head(state: WorkState, check: dict[str, object]) -> str | None:
    for source in (check.get("workflow_run"), check.get("check_suite")):
        head = source.get("head_sha") if isinstance(source, dict) else None
        if isinstance(head, str) and head:
            return head
    direct = check.get("head_sha")
    return direct if isinstance(direct, str) and direct else _head_sha(state)


def _check_record(state: WorkState, check: dict[str, object]) -> dict[str, object]:
    app = check.get("app")
    workflow = check.get("workflow_run")
    run_id = _action_run_id(check)
    return {
        "id": check.get("id") if isinstance(check.get("id"), int) else None,
        "name": str(check.get("name") or "unnamed check"),
        "app_id": app.get("id") if isinstance(app, dict) and isinstance(app.get("id"), int) else None,
        "app_slug": app.get("slug") if isinstance(app, dict) and isinstance(app.get("slug"), str) else None,
        "workflow_id": (
            workflow.get("workflow_id") if isinstance(workflow, dict)
            and isinstance(workflow.get("workflow_id"), int) else None
        ),
        "run_id": run_id,
        "url": (
            workflow.get("html_url") if isinstance(workflow, dict)
            and isinstance(workflow.get("html_url"), str)
            else check.get("details_url") if isinstance(check.get("details_url"), str) else None
        ),
        "head": _check_head(state, check),
        "status": str(check.get("status")) if check.get("status") is not None else None,
        "conclusion": (
            str(check.get("conclusion")) if check.get("conclusion") is not None else None
        ),
        "started_at": (
            str(check.get("started_at")) if check.get("started_at") is not None else None
        ),
        "completed_at": (
            str(check.get("completed_at")) if check.get("completed_at") is not None else None
        ),
    }


def _release_gate_status(state: WorkState, head: str | None = None) -> dict[str, object]:
    current_head = head or _head_sha(state)
    requirement = _gate_requirement(state)
    status = requirement.get("status")
    if status == "none":
        return {
            "verdict": "none", "head": current_head, "runs": [],
            "requirements": [], "reason": "no required gate",
            "requirement_known": True, "pending": False,
        }
    if status != "identified":
        return {
            "verdict": "unidentified", "head": current_head, "runs": [],
            "requirements": [],
            "reason": str(requirement.get("reason") or "required gate is unidentified"),
            "requirement_known": False, "pending": False,
        }
    sources = requirement.get("sources")
    if not isinstance(sources, list) or not sources:
        return {
            "verdict": "unidentified", "head": current_head, "runs": [],
            "requirements": [], "reason": "required-workflow sources are malformed",
            "requirement_known": False, "pending": False,
        }
    selected = latest_checks(state)
    unknown = [
        check for check in selected
        if _action_run_id(check) is not None
        and isinstance(check.get("workflow_source_error"), str)
    ]
    evaluations: list[dict[str, object]] = []
    all_runs: list[dict[str, object]] = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        matches = [
            check for check in selected if _check_matches_gate_source(check, source)
        ]
        runs = [_check_record(state, check) for check in matches]
        all_runs.extend(runs)
        current = [
            check for check in matches if current_head is not None
            and _check_head(state, check) == current_head
        ]
        current_failures = [
            check for check in current
            if str(check.get("status") or "").lower() not in PENDING_CHECK_STATUSES
            and check.get("conclusion") is not None
            and str(check.get("conclusion") or "").lower() != "success"
        ]
        pending = any(
            str(check.get("status") or "").lower() in PENDING_CHECK_STATUSES
            or check.get("conclusion") is None for check in current
        )
        if current_failures:
            verdict = "red"
            reason = "an identified current-head gate evaluation finished unsuccessfully"
        elif any(_check_head(state, check) != current_head for check in matches):
            verdict = "stale"
            reason = "identified gate evidence names an older pull-request head"
        elif pending:
            verdict = "absent"
            reason = "the identified current-head gate evaluation is pending"
        elif unknown:
            verdict = "unidentified"
            reason = (
                "workflow provenance is unavailable for a run that could be the "
                "required source"
            )
        elif current and all(
                str(check.get("conclusion") or "").lower() == "success"
                for check in current):
            verdict = "green"
            reason = "the identified gate source succeeded at the current head"
        else:
            verdict = "absent"
            reason = "the required source has no visible evaluation"
        evaluations.append({
            "source": source, "verdict": verdict, "runs": runs, "reason": reason,
            "pending": pending,
        })
    verdicts = {str(item["verdict"]) for item in evaluations}
    if "unidentified" in verdicts:
        verdict = "unidentified"
        reason = "provenance cannot identify every required gate evaluation"
    elif "red" in verdicts:
        verdict = "red"
        reason = "an identified current-head gate evaluation finished unsuccessfully"
    elif "stale" in verdicts:
        verdict = "stale"
        reason = "identified gate evidence names an older pull-request head"
    elif "absent" in verdicts:
        verdict = "absent"
        if any(bool(item.get("pending")) for item in evaluations):
            reason = "an identified current-head gate evaluation is pending"
        else:
            reason = "a required gate source lacks a successful current-head evaluation"
    else:
        verdict = "green"
        reason = "every required gate source succeeded at the current head"
    return {
        "verdict": verdict, "head": current_head, "runs": all_runs,
        "requirements": evaluations, "reason": reason,
        "requirement_known": True,
        "pending": any(bool(item.get("pending")) for item in evaluations),
    }


def _thread_answered(state: WorkState, comment_id: int) -> bool:
    # The same reply rule `_undisposed_threads` applies to a connected reviewer's thread.
    return any(
        reply.get("in_reply_to_id") == comment_id
        and _disposition(str(reply.get("body") or ""))
        and _author(reply) in state.config.marker_producers
        for reply in state.review_comments
    )


def _unresolved_review_threads(state: WorkState) -> list[dict[str, object]]:
    read = (state.synchronization or {}).get("review_threads") or {}
    authors = {item.get("id"): _author(item) for item in state.review_comments
               if isinstance(item.get("id"), int)}
    unresolved = []
    for thread in read.get("threads") or []:
        if not isinstance(thread, dict) or thread.get("resolved") is not False:
            continue
        comment_id = thread.get("comment_id")
        unresolved.append({
            "comment_id": comment_id,
            "thread_id": thread.get("thread_id"),
            "author": authors.get(comment_id) or thread.get("author"),
            "outdated": thread.get("outdated") is True,
            "answered": isinstance(comment_id, int) and _thread_answered(state, comment_id),
        })
    return unresolved


def _answered_unresolved_threads(state: WorkState) -> list[dict[str, object]]:
    """Connected-reviewer threads already answered but left open where the rules require resolution.

    Answered before resolution shipped, or after a failed resolve, they have no other stage
    that clears them, so they return to the builder to resolve without a new reply.
    """
    if ((state.synchronization or {}).get("thread_resolution") or {}).get("required") is not True:
        return []
    roots = {
        item.get("id") for item in state.review_comments
        if isinstance(item.get("id"), int) and item.get("in_reply_to_id") is None
        and _author(item) in state.config.connected_reviewers
    }
    return [thread for thread in _unresolved_review_threads(state)
            if thread["comment_id"] in roots and thread["answered"]]


def _non_successful_checks(state: WorkState, head: str | None) -> list[dict[str, object]]:
    return [
        _check_record(state, check) for check in latest_checks(state)
        if head is not None and _check_head(state, check) == head and (
            str(check.get("status") or "").lower() in PENDING_CHECK_STATUSES
            or check.get("conclusion") is None
            or str(check.get("conclusion")).lower() not in NON_FAILING_CONCLUSIONS)
    ]


def _thread_label(thread: dict[str, object]) -> str:
    return (f"comment {thread.get('comment_id')} (thread {thread.get('thread_id')}, "
            f"{thread.get('author') or 'unknown author'}, "
            f"{'answered' if thread.get('answered') else 'unanswered'})")


def _check_label(check: dict[str, object]) -> str:
    return f"{check.get('name')} ({check.get('conclusion') or check.get('status') or 'pending'})"


def _merge_readiness(state: WorkState, head: str | None,
                     gate: dict[str, object]) -> dict[str, object]:
    """Whether GitHub will merge this head, and what blocks it when it will not."""
    facts = state.synchronization or {}
    word = facts.get("merge_state")
    word = word if isinstance(word, str) and word else None
    shown = head or "unknown-current-head"
    verdict: dict[str, object] = {
        "verdict": word, "ready": False, "reason": None, "blocks": [],
        "information": [], "detail": None,
    }
    if word in MERGEABLE_STATES:
        verdict["ready"] = True
        if word == "unstable":
            failing = _non_successful_checks(state, head)
            verdict["information"] = failing or [{
                "note": "GitHub reports unstable but no non-successful check run is "
                        "visible at this head",
            }]
            verdict["detail"] = (
                f"GitHub will merge head {shown} (unstable); its failing optional checks are "
                "information, not a block: "
                + (", ".join(_check_label(check) for check in failing) if failing
                   else "no non-successful check run is visible at this head") + "."
            )
        return verdict
    if word is None or word == "unknown":
        verdict["reason"] = "merge-verdict-unknown"
        verdict["detail"] = (
            f"GitHub has not yet computed whether it will merge head {shown}; rerun the "
            "read-only entrance, or `run release-report`, once GitHub has computed it."
        )
        return verdict
    blocks: list[dict[str, object]] = []
    if gate.get("verdict") not in {"green", "none"}:
        blocks.append({"kind": "required-gate", "verdict": gate.get("verdict"),
                       "reason": gate.get("reason")})
    rule = facts.get("thread_resolution") or {}
    read = facts.get("review_threads") or {}
    unresolved = _unresolved_review_threads(state)
    if rule.get("required") is True and read.get("status") == "read" and unresolved:
        blocks.append({"kind": "unresolved-review-threads", "threads": unresolved})
    if not blocks:
        notes: list[str] = []
        candidates: dict[str, object] = {"checks": _non_successful_checks(state, head)}
        if rule.get("required") is None:
            candidates["threads"] = unresolved
            notes.extend(f"thread-resolution rule unreadable: {message}"
                         for message in rule.get("uncertainties") or ["no reason recorded"])
        if read.get("status") == "unavailable":
            notes.append(str(read.get("error") or "review-thread read failed"))
        if word == "behind":
            notes.append("GitHub reports behind but the base comparison says the head is "
                         "current; reread")
        blocks.append({"kind": "unattributed", "github_state": word,
                       "candidates": candidates, "notes": notes})
    verdict["blocks"] = blocks
    verdict["reason"] = "merge-blocked-" + str(blocks[0]["kind"])
    named = []
    for block in blocks:
        if block["kind"] == "required-gate":
            named.append(f"the required gate is {block['verdict']} ({block['reason']})")
        elif block["kind"] == "unresolved-review-threads":
            named.append("unresolved review threads: "
                         + "; ".join(_thread_label(thread) for thread in block["threads"]))
            if any(thread.get("answered") for thread in block["threads"]):
                named.append("resolve each answered thread with: " + RESOLVE_THREAD_COMMAND)
        else:
            parts = [f"GitHub reports {word} for a reason the entrance cannot attribute"]
            checks = block["candidates"]["checks"]
            if checks:
                parts.append("non-successful checks at this head: "
                             + ", ".join(_check_label(check) for check in checks))
            threads = block["candidates"].get("threads")
            if threads:
                parts.append("unresolved review threads under an unreadable thread rule: "
                             + "; ".join(_thread_label(thread) for thread in threads))
            parts.extend(block["notes"])
            named.append("unattributed: " + "; ".join(parts))
    verdict["detail"] = (
        f"GitHub will not merge head {shown} (mergeable_state {word}). Blocks: "
        + " | ".join(named) + ". GitHub may hold a further block the entrance cannot see; "
        "clear these and rerun the read-only entrance, or `run release-report`, to name it."
    )
    return verdict


def _unverifiable_declaration(stage: str, reason: str) -> dict[str, object]:
    return {
        "stage": stage, "status": "unverifiable", "reason": reason,
        "dispatch_id": None, "completed_at": None, "revision": None,
        "requested_vendor": None, "requested_model": None, "requested_effort": None,
        "requested_classification": None, "actual_vendor": None,
        "actual_model": None, "actual_effort": None, "fallback_reason": None,
        "staffing_status": None, "same_vendor_reason": None,
    }


def _cloud_declared_profile(attempt) -> tuple[str | None, str | None]:
    """The one model and effort a cloud attempt's own transcript showed, or None where it showed several.

    Design: lib/DESIGN.md#the-cloud-route
    """
    seen = ((attempt.get("cloud") or {}).get("profile") or {}) if isinstance(attempt, dict) else {}
    models = seen.get("model") if isinstance(seen.get("model"), list) else []
    effort = seen.get("effort")
    return (models[0] if len(models) == 1 else None,
            effort if isinstance(effort, str) and effort != cloud_build.NO_EFFORT_LABEL else None)


def _marker_declaration(state: WorkState, marker: Marker | None,
                        stage: str) -> dict[str, object]:
    if marker is None:
        return _unverifiable_declaration(stage, f"{stage} public source is missing")
    error = _bundle_marker_error(state, marker)
    if error is not None:
        return _unverifiable_declaration(stage, error)
    if state.record_root is None:
        return _unverifiable_declaration(stage, "dispatch record root is unavailable")
    matched = _matching_bundles(
        f"{state.repo}#{state.issue_number}", frozenset({stage}), state.record_root,
        completed_no_later_than=marker.timestamp,
    )
    if not matched:
        return _unverifiable_declaration(stage, "no matching successful dispatch bundle")
    _completed, _path, request, run = matched[-1]
    requested = request.get("requested")
    if not isinstance(requested, dict):
        return _unverifiable_declaration(stage, "matching dispatch request is incomplete")
    attempts = [attempt for attempt in run.get("attempts", []) if isinstance(attempt, dict)]
    try:
        native = _native_staffing(state, marker, request, run)
    except WorkError as exc:
        return _unverifiable_declaration(stage, str(exc))
    actual_vendor = native["actual_vendor"] if native else run.get("actual_vendor")
    actual = next((
        attempt for attempt in reversed(attempts)
        if attempt.get("vendor") == actual_vendor and attempt.get("outcome") in {
            "success", "success_uncontinuable",
        }
    ), None)
    if actual is None:
        actual = next((attempt for attempt in reversed(attempts)
                       if attempt.get("outcome") in {"success", "success_uncontinuable"}), None)
    observed = actual.get("observed") if isinstance(actual, dict) else None
    usage = actual.get("usage") if isinstance(actual, dict) else None
    usage_dispatch = usage.get("dispatch") if isinstance(usage, dict) else None
    cloud_model, cloud_effort = _cloud_declared_profile(actual)
    qualification = native if native else run.get("staffing_qualification")
    staffing_status = native["staffing_status"] if native else run.get("staffing_status")
    if native is None and staffing_status is None and isinstance(usage_dispatch, dict):
        staffing_status = usage_dispatch.get("staffing_status")
    return {
        "stage": stage, "status": "declared", "reason": None,
        "dispatch_id": str(request.get("dispatch_id")) if request.get("dispatch_id") else None,
        "completed_at": str(run.get("completed_at")) if run.get("completed_at") else None,
        "revision": str(run.get("revision_after")) if run.get("revision_after") else None,
        "requested_vendor": (
            str(requested.get("vendor")) if requested.get("vendor") else None
        ),
        "requested_model": str(requested.get("model")) if requested.get("model") else None,
        "requested_effort": (
            str(requested.get("effort")) if requested.get("effort") else None
        ),
        "requested_classification": (
            str(requested.get("classification")) if requested.get("classification") else None
        ),
        "actual_vendor": (
            str(actual_vendor) if native else
            str(actual.get("vendor")) if isinstance(actual, dict) and actual.get("vendor")
            else str(actual_vendor) if actual_vendor else None
        ),
        "actual_model": (
            str(actual.get("model")) if isinstance(actual, dict) and actual.get("model")
            else cloud_model
        ),
        "actual_effort": (
            str(observed.get("effort")) if isinstance(observed, dict) and observed.get("effort")
            else str(actual.get("effort")) if isinstance(actual, dict) and actual.get("effort")
            else cloud_effort
        ),
        "fallback_reason": (
            str(run.get("fallback_reason")) if run.get("fallback_reason") else None
        ),
        "staffing_status": str(staffing_status) if staffing_status else None,
        "same_vendor_reason": (
            str(qualification.get("same_vendor_reason"))
            if isinstance(qualification, dict) and qualification.get("same_vendor_reason") else None
        ),
    }


def _proof_dispositions(state: WorkState) -> list[dict[str, object]]:
    replies: dict[int, list[dict[str, object]]] = {}
    for item in state.review_comments:
        parent = item.get("in_reply_to_id")
        if isinstance(parent, int):
            replies.setdefault(parent, []).append(item)
    result: list[dict[str, object]] = []
    for item in state.review_comments:
        identity = item.get("id")
        if (not isinstance(identity, int) or item.get("in_reply_to_id") is not None
                or _author(item) not in state.config.connected_reviewers):
            continue
        reply = next((
            candidate for candidate in replies.get(identity, [])
            if _author(candidate) in state.config.marker_producers
            and _disposition(str(candidate.get("body") or ""))
        ), None)
        result.append({
            "thread_id": identity,
            "reviewer": _author(item),
            "source": _public_source(state, item, "review-comment"),
            "reply": _public_source(state, reply, "review-comment") if reply else None,
        })
    return result


def _invalid_marker_diagnostic(state: WorkState,
                               claim: dict[str, object]) -> dict[str, object]:
    source = {
        "kind": str(claim.get("surface") or "unknown"),
        "repository": state.repo,
        "id": int(claim["source_id"]) if str(claim.get("source_id") or "").isdigit()
        else claim.get("source_id"),
        "url": claim.get("url") if isinstance(claim.get("url"), str) else None,
        "author": None,
        "timestamp": claim.get("timestamp") if isinstance(claim.get("timestamp"), str) else None,
        "revision": None,
    }
    return {
        "code": "invalid-marker-claim",
        "message": f"{claim.get('name', 'unknown')} marker: {claim.get('reason', 'invalid')}",
        "source": source,
    }


def _proof_diagnostics(state: WorkState, floor: Marker | None,
                       use_marker: Marker | None, bought: bool,
                       reviewers: list[dict[str, object]],
                       dispositions: list[dict[str, object]]) -> list[dict[str, object]]:
    diagnostics = [dict(item) for item in state.collection_diagnostics]
    diagnostics.extend(_invalid_marker_diagnostic(state, claim)
                       for claim in state.invalid_marker_claims
                       if claim.get("name") != "proof")
    evaluation = floor_evaluation(state)
    if floor is None and evaluation["outcome"] in {
        "fallback", "builder-missing", "builder-red", "builder-met",
    }:
        diagnostics.append({
            "code": "floor-missing", "message": "current-head floor source is missing",
            "source": None,
        })
    if state.floor_public is not None:
        for execution in evaluation.get("executions", []):
            if execution["state"] == "fallback":
                diagnostics.append({"code": "floor-nonexecution", "message":
                    f"{execution['workflow']} job {execution['job']!r} did not execute successfully "
                    f"at {evaluation['head']}; run #{execution['run_id']} attempt #{execution['attempt']}",
                    "source": None})
        if evaluation["outcome"] in {"blocked", "stalled", "pending", "unverifiable"}:
            diagnostics.append({"code": "floor-" + evaluation["outcome"],
                                "message": _floor_detail(evaluation) or evaluation["outcome"],
                                "source": None})
    if bought and use_marker is None:
        diagnostics.append({
            "code": "use-missing", "message": "required applicable use source is missing",
            "source": None,
        })
    for reviewer in reviewers:
        if reviewer["result"] != "present":
            diagnostics.append({
                "code": "reviewer-missing",
                "message": f"{reviewer['login']} has no credited completed review",
                "source": reviewer["source"],
            })
    for disposition in dispositions:
        if disposition["reply"] is None:
            diagnostics.append({
                "code": "disposition-missing",
                "message": f"review thread {disposition['thread_id']} has no authorized disposition",
                "source": disposition["source"],
            })
    bodies = _body_findings(state)
    for finding in bodies.missing_findings:
        diagnostics.append({
            "code": "body-disposition-missing",
            "message": f"body finding {finding.identity} has no authorized disposition",
            "source": _public_source(state, finding.sources[0], "review"),
        })
    for item in bodies.missing_reviews:
        diagnostics.append({
            "code": "unidentified-review-disposition-missing",
            "message": f"unidentified review {item.review['id']} has no authorized disposition: "
            + "; ".join(item.reasons),
            "source": _public_source(state, item.review, "review"),
        })
    return diagnostics


def _launch_declaration(stage: str, row: tuple | None) -> dict[str, object]:
    """A declaration read from the launch that made the evidence, where no stage bundle of its own exists."""
    if row is None:
        return _unverifiable_declaration(stage, f"no {stage} launch is recorded")
    _order, _path, request, run = row
    run, requested = run or {}, request.get("requested") or {}
    return {**_unverifiable_declaration(stage, ""), "status": "declared", "reason": None,
            "dispatch_id": request.get("dispatch_id"), "completed_at": run.get("completed_at"),
            "requested_vendor": requested.get("vendor"), "requested_model": requested.get("model"),
            "requested_effort": requested.get("effort"), "requested_classification": requested.get("classification"),
            "actual_vendor": run.get("actual_vendor"), "staffing_status": run.get("staffing_status"),
            "same_vendor_reason": (run.get("staffing_qualification") or {}).get("same_vendor_reason")}


# The required gate judges a use or floor source by the marker its comment opens with, so a proof naming any
# other is refused here, before its pull request meets the gate; the list is also what a test can hold to a case.
# Design: lib/DESIGN.md#what-a-proof-names-as-its-sources
PROOF_SOURCE_MARKERS = {"use": frozenset({"use", "check-report", "affirmed-brief"}), "floor": frozenset({"floor"})}


def _refuse_unlisted_source(state: WorkState, section: str, source: dict[str, object] | None) -> None:
    kind, identity = (source or {}).get("kind"), (source or {}).get("id")
    held = (state.issue_comments if kind == "issue-comment"
            else state.pr_comments if kind == "pull-request-comment" else [])
    record = next((item for item in held if item.get("id") == identity), None) if identity is not None else None
    if record is None:
        return  # a source the state holds no comment for is the gate's to refuse, by the record it finds
    found = markers(_marker_sources([record], str(kind)))
    opening = found[0].name if found else None
    if opening not in PROOF_SOURCE_MARKERS[section]:
        raise WorkError(
            f"proof would name {kind} #{identity} as its {section} source, which opens with "
            + (f"a {opening} marker" if opening else "no marker") + f"; a {section} source opens with "
            + " or ".join(sorted(PROOF_SOURCE_MARKERS[section])))


def compose_proof(state: WorkState, rules: dict[str, object]) -> dict[str, object]:
    if state.pr is None or not isinstance(state.pr.get("number"), int):
        raise WorkError("proof requires one implementing pull request")
    head = _head_sha(state)
    if head is None:
        raise WorkError("proof requires a full pull-request head revision")
    if not state.policy_sources:
        raise WorkError("proof policy source identities are unavailable")
    evaluation = floor_evaluation(state)
    ci_met = evaluation["outcome"] == "ci-met"
    floor = None if ci_met else _latest_public_marker(state, "floor", head=head, status="pass")
    policy = effective_policy(state, rules)
    bought = policy.use_required
    use_marker = state.applicable_use if bought else None
    application = state.use_application or {}
    reviewers = _reviewer_receipts(state)
    dispositions = _proof_dispositions(state)
    # On the builder route use is the counting composed use report, and the floor the builder's own marker,
    # each declared from the launch that made it, as the route's decision reads them.
    work, store = f"{state.repo}#{state.issue_number}", state.record_root or records.default_record_root()
    try:
        builder_route = _route(state)["name"] == "builder"
    except WorkError:
        builder_route = False
    report = next((entry for entry in _builder_use_reports(state) if entry.get("comment") == application.get("report")),
                  None) if builder_route and use_marker is None else None
    if bought and report is not None:
        comment = next(item for item in state.issue_comments if item.get("id") == report["comment"])
        use = {"required": True, "classification": "required", "evidence_head": application.get("evidence_head"),
               "applicability": str(application.get("applicability")),
               "source": {"kind": "issue-comment", "repository": state.repo, "id": report["comment"],
                          "url": comment.get("html_url"), "author": _author(comment),
                          "timestamp": comment.get("created_at"), "revision": report.get("head")},
               "intervening_commits": application.get("intervening_commits", []),
               "reason": str(application.get("reason")) if application.get("reason") else None}
    elif bought:
        use = {
            "required": True, "classification": "required",
            "evidence_head": use_marker.attributes.get("head") if use_marker else None,
            "applicability": str(application.get("applicability") or "missing"),
            "source": _marker_source(state, use_marker) if use_marker else None,
            "intervening_commits": application.get("intervening_commits", []),
            "reason": str(application.get("reason")) if application.get("reason") else None,
        }
    else:
        use = {
            "required": False, "classification": "not-required", "evidence_head": head,
            "applicability": "generated",
            "source": (
                _marker_source(state, policy.affirmed)
                if policy.mechanical else None
            ),
            "intervening_commits": [], "reason": policy.use_reason,
        }
    builder_owed = not state.floor_public or not (state.floor_public.get("declaration") or {}).get("jobs") or state.floor_public["outcome"] == "fallback"
    # Declared from the request alone: the run record gains its end later, which would outdate a posted proof.
    stretches = [(*row[:3], None) for row in lifecycle.launch_bundles(store, work, {"stretch"})] if builder_route else []
    declarations = ([(_launch_declaration("floor", stretches[-1] if stretches else None) if builder_route and floor
                      else _marker_declaration(state, floor, "floor"))] if builder_owed else [])
    if bought and report is not None:
        declarations.append(_launch_declaration("use", next((row for row in lifecycle.launch_bundles(
            store, work, {"use"}) if row[2].get("dispatch_id") == report["dispatch"]), None)))
    elif bought:
        declarations.append(_marker_declaration(state, use_marker, "use"))
    _refuse_unlisted_source(state, "use", use["source"])
    _refuse_unlisted_source(state, "floor", _marker_source(state, floor) if floor else None)
    evidence = {
        "schema_version": 1,
        "identity": {
            "work": f"{state.repo}#{state.issue_number}", "repository": state.repo,
            "issue": state.issue_number, "pull_request": int(state.pr["number"]),
            "head": head, "producer_version": records.producer_version(),
        },
        "policy": {**state.policy_sources, **({"floor": state.floor_public["policy"]}
                    if state.floor_public is not None
                    and state.floor_public.get("policy_status") != "unreadable" else {})},
        "floor": {
            "head": head if ci_met else floor.attributes.get("head") if floor else None,
            "source": _marker_source(state, floor) if floor else None,
            "checks": (state.floor_public["checks"] if state.floor_public is not None
                       and (state.floor_public.get("declaration") or {}).get("jobs")
                       else [_check_record(state, check) for check in _floor_checks(state)]),
        },
        "use": use, "reviewers": reviewers, "dispositions": dispositions,
        "declarations": declarations,
        # Only whether use has a source matters to the diagnostics, so the counting report stands for a marker.
        "diagnostics": _proof_diagnostics(
            state, floor, use_marker or report, bought, reviewers, dispositions
        ),
    }
    try:
        return proof_document.compose(evidence)
    except proof_document.ProofError as exc:
        raise WorkError(f"cannot compose version-one proof: {exc}") from exc


def _proof_payload(body: str) -> dict[str, object] | None:
    marker = "```json\n"
    if marker not in body:
        return None
    payload, separator, _tail = body.split(marker, 1)[1].partition("\n```")
    if not separator:
        return None
    try:
        value = json.loads(payload)
        return proof_document.validate(value)
    except (ValueError, proof_document.ProofError):
        return None


def set_proof_freshness(state: WorkState, expected: dict[str, object]) -> None:
    head = _head_sha(state)
    marker = _latest_public_marker(state, "proof", head=head or "")
    if marker is None:
        state.proof_current = False
        return
    payload = _proof_payload(marker.body)
    state.proof_current = bool(
        payload is not None
        and proof_document.canonical_json(payload) == proof_document.canonical_json(expected)
    )


def _resume_source(work_value: str, stage: str, record_root: Path, *,
                   completed_after: str | None = None, state: WorkState | None = None) -> ResumeSource | None:
    latest = lifecycle.launch_bundles(record_root, work_value,
        RESUME_SOURCE_STAGES.get(stage, frozenset({stage})), after=completed_after)
    if state is not None:
        latest = work_recovery.scoped(state, latest)
    if stage == "artifact":
        latest = work_recovery.authored(latest, state=state, work_value=work_value)
    if (stage == "artifact" and latest and latest[-1][2].get("artifact_copy") is not None
            and not lifecycle.stopped(latest[-1][3])
            and latest[-1][3].get("outcome") not in RESUMABLE_BUNDLE_OUTCOMES):
        raise WorkError(f"latest artifact bundle has no proved continuable return: {latest[-1][1]}")
    if latest and lifecycle.stopped(latest[-1][3]) and (
            stage != "artifact" or state is None
            or _later_than_revision_draft(state, latest[-1][0], latest[-1][3])):
        if state is not None:
            predecessor = work_recovery.handover_predecessor(state, latest[-1])
            if predecessor is not None:
                latest = [predecessor]
        order, path, request, run = latest[-1]
        try:
            session = lifecycle.recovery_session(request, run)
        except ValueError as exc:
            raise WorkError(f"stopped bundle {path}: {exc}") from exc
        if not _session_shaped(session, request):
            raise WorkError(f"stopped bundle {path}: invalid session identity")
        if stage == "artifact":
            try:
                artifact_tree.validate_resume(request, run, path,
                    holder=state.holder_root if state else None, work=work_value,
                    instalment=state.instalment if state else None)
            except artifact_tree.ArtifactTreeError as exc:
                raise WorkError(str(exc)) from exc
        return ResumeSource(order, path, request, run, session)
    allowed_stages = RESUME_SOURCE_STAGES.get(stage, frozenset({stage}))
    matched = _matching_bundles(
        work_value, allowed_stages, record_root, outcomes=RESUMABLE_BUNDLE_OUTCOMES,
        completed_after=completed_after,
    )
    if state is not None:
        matched = work_recovery.scoped(state, matched)
    if stage == "artifact":
        matched = work_recovery.authored(matched, state=state, work_value=work_value)
    selected = matched[-1:] if stage == "artifact" else matched
    if stage == "artifact" and state is not None and not (
            matched and matched[-1][3].get("outcome") not in SUCCESSFUL_BUNDLE_OUTCOMES
            and _later_than_revision_draft(state, matched[-1][0], matched[-1][3])):
        # A failed attempt after the draft recovers as before; otherwise the
        # draft under revision names its author (#919).
        author = _artifact_author(state)
        if author.status == "unprovable":
            raise WorkError(author.detail)
        if author.status == "proved":
            selected = [bundle for bundle in matched if bundle[1] == author.bundle]
            if not selected:
                raise WorkError(f"proved author bundle is not a continuable resume source: {author.bundle}")
    candidates: list[ResumeSource] = []
    for completed, run_path, request, run in selected:
        if stage == "artifact":
            try:
                artifact_tree.validate_resume(request, run, run_path,
                    holder=state.holder_root if state else None, work=work_value,
                    instalment=state.instalment if state else None)
            except artifact_tree.ArtifactTreeError as exc:
                raise WorkError(str(exc)) from exc
        if run.get("cleanup_proven") is False:
            raise WorkError(f"descendant cleanup is unproved in bundle: {run_path}")
        requested = request.get("requested")
        vendor = requested.get("vendor") if isinstance(requested, dict) else None
        actual = run.get("actual_vendor")
        attempts = run.get("attempts")
        native = stage == "artifact" and artifact_tree.native_recording(request)
        if native and "actual_vendor" not in run and isinstance(attempts, list):
            native_vendors = [attempt.get("vendor") for attempt in attempts
                              if isinstance(attempt, dict) and attempt.get("launched") is True]
            if native_vendors and all(value in ("codex", "claude") for value in native_vendors):
                actual = native_vendors[0] if len(set(native_vendors)) == 1 else None
        if vendor not in {"codex", "claude"} or actual not in {"codex", "claude"} or vendor != actual:
            raise WorkError(f"matching dispatch bundle has unproved vendor: {run_path}")
        if not isinstance(attempts, list):
            continue
        sessions = _bundle_sessions(request, run, native=native)
        if native:
            identities = set(sessions)
            if len(identities) > 1 or (identities and requested.get("session_id")
                                      and requested["session_id"] not in identities):
                raise WorkError(f"native artifact bundle has conflicting session identity: {run_path}")
        if sessions:
            candidates.append(ResumeSource(
                completed, run_path, request, run, sessions[-1]
            ))
    if matched and not candidates:
        raise WorkError("matching dispatch bundles supply no valid session")
    return max(candidates, key=lambda item: (item.completed, item.path)) if candidates else None


def _producer_vendor(state: WorkState, stages: frozenset[str], *,
                     revision: str | None = None,
                     source_root: Path | None = None,
                     completed_no_later_than: str | None = None) -> tuple[str, str]:
    def ancestor(older: str, newer: str, bundle: str) -> bool:
        result = _git(["merge-base", "--is-ancestor", older, newer], source_root)
        if result.returncode not in {0, 1}:
            raise WorkError(
                f"cannot prove implementation ancestry for bundle {bundle}: "
                f"{_git_failure(result)}"
            )
        return result.returncode == 0

    store = state.record_root or records.default_record_root().expanduser().resolve()
    matches = _matching_bundles(
        f"{state.repo}#{state.issue_number}", stages, store,
        outcomes=RESUMABLE_BUNDLE_OUTCOMES,
        completed_no_later_than=completed_no_later_than,
    )
    integration = state.pr or state.merged_pr
    for _completed, path, request, run in reversed(matches):
        prior_pr = request.get("lineage_pull_request")
        current_pr = integration.get("number") if integration else None
        if prior_pr is not None and current_pr is not None and prior_pr != current_pr:
            continue
        prior_branch = request.get("lineage_branch")
        head = integration.get("head") if integration else None
        current_branch = head.get("ref") if isinstance(head, dict) else None
        if prior_branch and current_branch and prior_branch != current_branch:
            continue
        if revision is not None:
            producer_revision = run.get("revision_after")
            if producer_revision != revision:
                if (source_root is None or not isinstance(producer_revision, str)
                        or not HEAD_SHA.fullmatch(producer_revision)):
                    continue
                if not ancestor(producer_revision, revision, path):
                    pr = integration or {}
                    merged = pr.get("merge_commit_sha")
                    head = pr.get("head")
                    pr_head = head.get("sha") if isinstance(head, dict) else None
                    if (not pr.get("merged_at") or not isinstance(merged, str)
                            or not HEAD_SHA.fullmatch(merged)
                            or not isinstance(pr_head, str) or not HEAD_SHA.fullmatch(pr_head)
                            or not ancestor(merged, revision, path)
                            or not (producer_revision == pr_head
                                    or ancestor(producer_revision, pr_head, path))):
                        continue
        requested = request.get("requested")
        vendor = requested.get("vendor") if isinstance(requested, dict) else None
        actual = run.get("actual_vendor")
        if vendor in {"codex", "claude"} and vendor == actual:
            return vendor, path
        raise WorkError(f"implementation vendor is unproved in bundle: {path}")
    raise WorkError(
        f"no implementation bundle proves the producer vendor"
        + (f" at revision {revision}" if revision else "")
    )


# A cold seat judging a plan its holder wrote, on that holder's own vendor, records this as its reason.
HOLDER_PLAN_REASON = "holder-written-plan"


def _plan_producer_vendor(state: WorkState, draft: Marker | None, *, in_run: bool = False,
                          completed_no_later_than: str | None = None) -> tuple[str, str]:
    """The vendor a cold seat is judged against: a holder-written draft's own marker, else the author's bundle.

    A holder-written plan has no author bundle, so its marker's `vendor` is the only record of who wrote it.
    Design: lib/DESIGN.md#the-builder-route
    """
    if draft is None or draft.attributes.get("author") != "holder":
        return _producer_vendor(state, frozenset({"artifact"}), completed_no_later_than=completed_no_later_than)
    vendor = draft.attributes.get("vendor")
    if vendor is None:
        raise WorkError(f"holder-written draft marker {draft.source_id} names no vendor; "
                        "re-post the draft with `vendor=claude` or `vendor=codex`")
    if in_run and vendor == "codex" and os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip():
        # A Claude session running the seat can't be the Codex holder its draft names.
        raise WorkError(f"holder-vendor-disagrees: holder-written draft marker {draft.source_id} names codex, "
                        "but this run is a Claude session")
    return vendor, f"holder-written draft marker {draft.source_id}"


def _draft_by_comment(state: WorkState, comment_id: object) -> Marker | None:
    return next((marker for marker in state.issue_markers if marker.name == "artifact"
                 and marker.attributes.get("status") == "draft" and marker.source_id == str(comment_id)), None)


def _bundle_session(work_value: str, stage: str, record_root: Path, *, state=None) -> str | None:
    source = _resume_source(work_value, stage, record_root, state=state)
    return source.session if source is not None else None


def resume_session(state: WorkState, stage: str, record_root: Path | None = None) -> str | None:
    work_value = f"{state.repo}#{state.issue_number}"
    bundled = _bundle_session(
        work_value, stage, record_root or records.default_record_root().expanduser().resolve(), state=state
    )
    if bundled:
        return bundled
    if stage == "artifact":
        return None
    sessions = [(marker.attributes.get("session"), marker.attributes.get("vendor"))
                for marker in state.issue_markers
                if marker.name == "builder-session" and marker.attributes.get("vendor")]
    return next((session for session, vendor in reversed(sessions)
                 if _session_shaped(session, vendor=vendor)), None)


def _session_settings(source: ResumeSource) -> dict[str, object]:
    requested = source.request["requested"]
    sources = source.request.get("setting_sources", {})
    if not sources:
        sources = requested.get("sources", {})
    observations = [attempt["observed"] for attempt in source.run.get("attempts", [])
                    if isinstance(attempt, dict) and isinstance(attempt.get("observed"), dict)
                    and attempt["observed"].get("session_id") == source.session]
    return {"id": source.session, "source": source.path, "vendor": requested.get("vendor"),
            "requested": {"model": requested.get("model"), "effort": requested.get("effort"),
                          "sources": sources,
                          "unavailable_reason": (None if requested.get("model") and requested.get("effort")
                                                 else "source bundle did not record model or effort")},
            "observations": observations}


def _handover_session_settings(path: Path, source: ResumeSource,
                               reservation: dict[str, object]) -> dict[str, object]:
    session = reservation["replacement_session"]
    for request_path, request, run in reversed(_handover_attempts(path, source, session)):
        if run and any(isinstance(attempt, dict) and
                       isinstance(attempt.get("observed"), dict) and
                       attempt["observed"].get("session_id") == session
                       for attempt in run.get("attempts", [])):
            return _session_settings(ResumeSource("", str(request_path), request, run, session))
    return {"id": session, "vendor": "claude", "source": str(path),
            "requested": {"model": None, "effort": None, "sources": {},
                          "unavailable_reason": "recovery supplies no recorded model or effort"},
            "observations": []}


def _launch_plan(state: WorkState, decision: Decision, *, root: Path | None = None,
                 recovery_session: str | None = None,
                 resolve_comparison: bool = True) -> dict[str, object] | None:
    """Plan a recipient using only reads; execution still proves its preconditions."""
    if decision.stage == "handoff" and decision.reason.split(";", 1)[0] == "handoff-due":
        # The holder sees the builder's vendor, model and effort, with their sources, before it hands off.
        return _handoff_launch_plan(state, None, safe=True)
    implementer = decision.stage in {"artifact", "build", "floor", "review-disposition"}
    judging = decision.stage in {"cold-seat", "use", "cold-reader"}
    if not (implementer or judging) or (not decision.dispatch and decision.stage != "use"):
        return None
    bridge = setting_resolution.read_bridge()
    role = ("artifact_author" if decision.stage == "artifact" else "implementer") if implementer else (
        decision.stage if decision.stage in {"cold-seat", "cold-reader"} else "use-consumer")
    plan = {"status": "resolved", "stage": decision.stage, "role": MODEL_OVERRIDE_ROLES[role],
            "continuity": decision.continuity or "fresh"}
    if decision.stage == "artifact":
        plan["author"] = _artifact_author(state).as_dict()
    if judging:
        settings = {vendor: _launch_settings(state, role, vendor, "cold", bridge=bridge).as_dict(
            vendor, f"work entrance {role} route" if vendor == "claude" else "availability fallback to comparison vendor"
        ) for vendor in dispatch_seat.VENDORS}
        # The reader launches on its role's resolved vendor, so the reported plan must name that one.
        primary = _seat_vendor(state, "cold-reader")[0] if decision.stage == "cold-reader" else "claude"
        plan.update(primary=settings[primary], vendors=settings)
        try:
            if not resolve_comparison or decision.stage == "use":
                raise WorkError("comparison vendor awaits validated recipient tree")
            if decision.stage == "cold-seat":
                phase = state.artifact_phase
                own, own_source = _plan_producer_vendor(state, phase.latest_draft if phase else None)
            else:
                own, own_source = _producer_vendor(state, RESUME_SOURCE_STAGES["build"])
            fallback = {**settings[own], **dispatch_seat.fallback_plan(primary, own,
                        "read" if decision.stage in {"cold-seat", "cold-reader"} else "execute"),
                        "comparison_vendor_source": own_source}
        except WorkError as exc:
            other = "codex" if primary == "claude" else "claude"
            eligibility = dispatch_seat.fallback_plan(primary, other,
                          "read" if decision.stage in {"cold-seat", "cold-reader"} else "execute")
            fallback = {**settings[other], **eligibility,
                        "eligible": None if eligibility["eligible"] else False,
                        "comparison_vendor": None, "comparison_vendor_source": None,
                        "comparison_vendor_unavailable_reason": str(exc)}
        plan["fallback"] = fallback
        return plan
    vendor, vendor_source, overridden, machine, machine_source = _implementer_vendor(state, role)
    source = None
    if decision.continuity == "resume":
        source = _resume_source(f"{state.repo}#{state.issue_number}", decision.stage,
                                state.record_root or records.default_record_root().expanduser().resolve(), state=state)
        if source is not None:
            plan["session"] = _session_settings(source)
            pinned = source.request["requested"]["vendor"]
        else:
            markers = [marker for marker in state.issue_markers if marker.name == "builder-session"
                       and marker.attributes.get("vendor") and decision.stage != "artifact"]
            marker = markers[-1] if markers else None
            if marker is None:
                raise WorkError("resume has no proving bundle or authorized vendor-qualified marker")
            pinned = marker.attributes["vendor"]
            plan["session"] = {"id": marker.attributes["session"], "vendor": pinned,
                "source": _marker_setting_source(marker), "requested": {"model": None, "effort": None,
                "sources": {}, "unavailable_reason": "marker supplies no historical model or effort"},
                "observations": []}
        prior_root = source.request.get("root") if source else None
        prior_branch = source.request.get("lineage_branch") if source else None
        selected_root = Path(prior_root) if isinstance(prior_root, str) and prior_root else root or state.holder_root
        if decision.stage == "artifact" and source is not None:
            copy = artifact_tree.provenance(source.request, source.path)
            if copy:
                selected_root = Path(copy["handover_root"])
                prior_branch = copy.get("handover_branch")
        rows = (_change_rows(state.repo, state.issue_number, state.instalment, active_only=True)
                if decision.stage != "artifact" else [])
        if rows:
            if len(rows) != 1:
                raise _LaunchRootError("multiple active implementation roots prevent launch planning")
            root_value = rows[0].get("root")
            if not isinstance(root_value, str) or not root_value:
                raise _LaunchRootError("active registration has invalid root evidence")
            selected_root = Path(root_value)
            try:
                prior_branch = rows[0].get("branch") or prior_branch or _attached_branch(selected_root)
            except WorkError as exc:
                raise _LaunchRootError(str(exc)) from exc
            if source is not None:
                recorded_root = source.request.get("root")
                if recorded_root and not _same_path(Path(recorded_root), selected_root):
                    raise WorkError("resume bundle belongs to a different implementation root")
                recorded_branch = source.request.get("lineage_branch")
                if recorded_branch and prior_branch and recorded_branch != prior_branch:
                    raise WorkError("resume bundle belongs to a different implementation branch")
        if source and state.pr:
            recorded_pr = source.request.get("lineage_pull_request")
            if recorded_pr is not None and recorded_pr != state.pr.get("number"):
                raise WorkError("resume bundle belongs to a different implementing pull request")
        handover_path = (_handover_path(state, role, selected_root, prior_branch)
                         if source and selected_root is not None else None)
        recorded = handover_path is not None and handover_path.is_file()
        if pinned == "claude":
            if overridden and vendor != pinned:
                raise WorkError("model override conflicts with pinned Claude implementer session")
            vendor, vendor_source = pinned, f"pinned Claude session from {source.path if source else 'builder-session marker'}"
            if source and isinstance(source.request.get("handover"), dict):
                carried = source.request["handover"]
                reservation = _json_object(handover_path) if handover_path else None
                if (reservation is None or carried.get("state") != str(handover_path)
                        or reservation.get("schema_version") != 1
                        or reservation.get("from_bundle") != carried.get("from_bundle")
                        or reservation.get("replacement_session") != source.session
                        or reservation.get("to_vendor") != "claude"):
                    raise WorkError("Claude resume bundle disagrees with handover lineage")
                plan["handover"] = {"state": str(handover_path), **reservation,
                                    "replacement_continuity": "resume"}
        elif recorded or (pinned == "codex" and vendor == "claude"):
            if source is None:
                raise WorkError("Codex-to-Claude handover requires the predecessor dispatch bundle")
            effective_pin = "claude" if recorded else "codex"
            machine_handover = not recorded and machine == vendor == "claude"
            if overridden and vendor != effective_pin and not machine_handover:
                if recorded:
                    raise WorkError(f"{vendor_source} selects {vendor}, but the recorded handover "
                                    "has a pinned Claude session; the override cannot change its vendor")
                raise WorkError("model override conflicts with pinned Codex session; a per-issue "
                                "entry alone cannot hand over. Ask the owner to set ~/.tradecraft/implementer-vendor "
                                "to claude for a machine switch, then rerun")
            plan["continuity"] = "handover"
            plan["predecessor"] = plan.pop("session")
            vendor = "claude"
            if recorded:
                try:
                    reservation, fresh, _retry = _inspect_handover(
                        handover_path, source, recovery_session=recovery_session)
                except WorkError as exc:
                    reservation, fresh = _json_object(handover_path) or {}, None
                    plan.update(status="unresolved", reason=str(exc))
                vendor_source = f"recorded handover {handover_path}"
                plan["handover"] = {"state": str(handover_path), **reservation,
                                    "replacement_continuity": ("fresh" if fresh is True else
                                                               "resume" if fresh is False else "unresolved")}
                if fresh is False:
                    plan["session"] = _handover_session_settings(handover_path, source, reservation)
                if recovery_session:
                    vendor_source += f"; holder-confirmed Claude session {recovery_session}"
            else:
                plan["handover"] = {"state": str(handover_path) if handover_path else None,
                                    "replacement_session": None, "phase": "not-reserved",
                                    "trigger": machine_source, "replacement_continuity": "fresh"}
        elif pinned != vendor:
            raise WorkError(f"selected {vendor} conflicts with pinned {pinned} session")
    plan["primary"] = _launch_settings(state, role, vendor, bridge=bridge).as_dict(vendor, vendor_source)
    if decision.stage == "artifact":
        copy_source = _artifact_copy_source(state, source)
        try:
            copy = (artifact_tree.validate_resume(copy_source.request, copy_source.run, copy_source.path,
                    holder=root or state.holder_root, work=f"{state.repo}#{state.issue_number}",
                    instalment=state.instalment) if copy_source else None)
        except artifact_tree.ArtifactTreeError as exc:
            raise WorkError(str(exc)) from exc
        recovery = (artifact_tree.retained_recovery(copy)
                    if copy and not artifact_tree.accepted(copy_source.run) else None)
        if copy and not artifact_tree.accepted(copy_source.run) and recovery is None:
            plan["artifact_copy"] = {**copy, "selection": "retained", "verified": False}
        else:
            holder = root or state.holder_root
            captured = None
            if holder is not None:
                try:
                    with artifact_tree.isolated_git_environment():
                        holder, captured = artifact_tree.source(holder)
                except (artifact_tree.ArtifactTreeError, OSError, TimeoutError, subprocess.TimeoutExpired) as exc:
                    plan["artifact_source_unavailable_reason"] = str(exc)
                    plan.update(status="unresolved", reason=str(exc))
            plan["artifact_copy"] = {"selection": "planned", "root": None,
                "holder_root": str(holder) if holder else None, "source_commit": captured,
                "committed_only": True, "remotes": None, "verified": False}
        plan["artifact_copy"].update(lfs_mode="pointers", lfs_pointer_count=None,
                                    history_blobs="holder-available; checkout-only hydration")
        if recovery:
            plan["artifact_copy_recovery"] = recovery
        if copy_source and copy is None and artifact_tree.native_recording(copy_source.request):
            plan["artifact_native_recovery"] = {"bundle": copy_source.path,
                "message": "native recording has no copy to keep; resume in a fresh committed copy",
                "loose_files_imported": False}
        plan["permission_boundary"] = (
            "workspace-write with automatic approval review; copy is the recipient root"
            if vendor == "codex" else "Claude auto permission mode; copy is the recipient root; "
            "file tools confined to the copy and session scratchpad by a launch path check; covered "
            "items compared before and after; shell commands have no OS fence")
    return plan


def _version_key(value: str) -> tuple[object, ...] | None:
    if records.SEMANTIC_VERSION.fullmatch(value) is None:
        return None
    precedence = value.split("+", 1)[0]
    core, separator, prerelease = precedence.partition("-")
    major, minor, patch = (int(part) for part in core.split("."))
    if not separator:
        return major, minor, patch, 1, ()
    identifiers: list[tuple[int, int | str]] = []
    for identifier in prerelease.split("."):
        if identifier.isdigit():
            if len(identifier) > 1 and identifier.startswith("0"):
                return None
            identifiers.append((0, int(identifier)))
        else:
            identifiers.append((1, identifier))
    return major, minor, patch, 0, tuple(identifiers)


def _version_refusal(state: WorkState, decision: Decision,
                     source: ResumeSource | None = None) -> Decision | None:
    requirements = STAGE_SAFETY.get(decision.stage)
    if not requirements:
        return None
    found = records.producer_version()
    found_key = _version_key(found)
    for minimum, mechanism in requirements:
        minimum_key = _version_key(minimum)
        incompatible_major = (
            found_key is not None and minimum_key is not None
            and found_key[0] != minimum_key[0]
        )
        if (found_key is None or minimum_key is None or incompatible_major
                or found_key < minimum_key):
            qualifier = "; incompatible major" if incompatible_major else ""
            return _reported_decision(state, Decision(
                decision.stage, False, None, f"unsafe-running-version-for-{decision.stage}",
                f"stage={decision.stage}; found={found}; required={minimum}; "
                f"mechanism={mechanism}{qualifier}",
                status="refused",
            ))
    if decision.continuity != "resume" or source is None:
        return None
    source_version = source.request.get("producer_version")
    source_key = _version_key(source_version) if isinstance(source_version, str) else None
    minimum, mechanism = max(requirements, key=lambda item: _version_key(item[0]) or (0, 0, 0))
    minimum_key = _version_key(minimum)
    incompatible_major = (
        source_key is not None and found_key is not None and source_key[0] != found_key[0]
    )
    if (source_key is None or minimum_key is None or incompatible_major
            or source_key < minimum_key):
        found_source = source_version if isinstance(source_version, str) else "missing"
        qualifier = "; incompatible major" if incompatible_major else ""
        return _reported_decision(state, Decision(
            decision.stage, False, None, f"unsafe-source-version-for-{decision.stage}",
            f"stage={decision.stage}; found={found_source}; required={minimum}; "
            f"mechanism={mechanism}{qualifier}",
            status="refused",
        ))
    return None


def _missing_resume_decision(state: WorkState, decision: Decision) -> Decision:
    supply = ("a matching artifact dispatch bundle" if decision.stage == "artifact"
              else "a matching dispatch bundle or authorized builder-session marker")
    return Decision(
        decision.stage, False, None,
        f"resume-session-missing-for-{decision.stage}{_ignored_marker_suffix(state)}",
        f"stage={decision.stage}; supply={supply}",
    )


def _holder_identity_decision(state: WorkState, decision: Decision, reason: str) -> Decision:
    suffix = _ignored_marker_suffix(state) + _ignored_disposition_suffix(state)
    return Decision(
        decision.stage, False, None, reason + suffix,
        "pass --holder-session-id with the runtime session id or a stable holder token",
    )


def _implementation_root_decision(state: WorkState, decision: Decision,
                                  detail: str) -> Decision:
    return Decision(
        decision.stage, False, None,
        f"implementation-root-unproved-for-{decision.stage}{_ignored_marker_suffix(state)}",
        detail,
    )


def _dispatch_root(state: WorkState, decision: Decision, holder_root: Path,
                   instalment: str | None,
                   holder_session_id: str) -> tuple[Path, str | None, bool] | Decision:
    try:
        resolved = resolve_implementation_root(
            holder_root, state.repo, state.issue_number, instalment
        )
        if resolved is not None:
            if decision.stage == "build" and decision.continuity == "fresh":
                if state.merged_pr is not None:
                    return Decision(
                        "build", False, None, "fresh-build-requires-released-registration",
                        "An active registration remains for the merged implementation; run "
                        "release for this work before naming another fresh build.",
                        status="refused",
                    )
                implementation_root, branch, _migrated = resolved
                publish_implementation_branch(implementation_root, branch)
            return resolved
        if decision.stage == "build" and decision.continuity == "fresh":
            implementation_root, branch = create_implementation_root(
                holder_root, state.repo, state.issue_number, instalment,
                holder_session_id,
            )
            publish_implementation_branch(implementation_root, branch)
            return implementation_root, branch, False
    except WorkError as exc:
        return _implementation_root_decision(state, decision, str(exc))
    if decision.stage in {"artifact", "cold-seat"}:
        if _change_rows(state.repo, state.issue_number, instalment, active_only=False):
            return _implementation_root_decision(
                state, decision,
                "the change has implementation registration history but no active root",
            )
        return holder_root.expanduser().resolve(), None, False
    return _implementation_root_decision(
        state, decision,
        f"no active implementation registration matches {state.repo}#{state.issue_number}",
    )


def _resolved_use_holder_decision(state: WorkState, decision: Decision, holder_root: Path,
                                  instalment: str | None) -> Decision:
    try:
        resolved = resolve_implementation_root(
            holder_root, state.repo, state.issue_number, instalment
        )
    except WorkError:
        resolved = None
    if resolved is None:
        detail = (
            "No active registered implementation root resolves for this change and holder; "
            "repair the registration and run the entrance again instead of archiving the "
            "--root holder checkout."
        )
    else:
        implementation_root, _branch, migrated = resolved
        detail = (
            f"Registered implementation root: {implementation_root}; archive and record the "
            f"session against revision {_head_sha(state)}. {USE_HOLDER_DETAIL}"
        )
        if migrated:
            detail = f"{detail} {MIGRATION_NOTICE}"
    return Decision("use", False, None, decision.reason, detail)


def _policy_relative_path(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as exc:
        raise WorkError(f"policy path is outside the holder checkout: {path}") from exc


def _require_repository_top_level(root: Path) -> None:
    top = _git_top_level(root, "resolve repository top level")
    if not _same_path(root, top):
        raise WorkError(f"--root must be the repository top level: {top}")


def _refuse_nested_repository_root(root: Path) -> None:
    result = _git(["rev-parse", "--show-toplevel"], root)
    if result.returncode:
        return
    top = Path(result.stdout.decode("utf-8", errors="backslashreplace").strip()).resolve()
    if not _same_path(root, top):
        raise WorkError(f"--root must be the repository top level: {top}")


def _policy_status(root: Path, relative: str) -> bytes:
    result = _git([
        "status", "--porcelain=v1", "-z", "--untracked-files=all",
        "--ignored=matching", "--",
        f":(literal){relative}",
    ], root)
    if result.returncode:
        raise WorkError(f"cannot inspect policy status for {relative}: {_git_failure(result)}")
    return result.stdout


def _policy_blob(root: Path, revision: str, relative: str) -> bytes | None:
    listed = _git([
        "ls-tree", "-z", "--full-tree", revision, "--", f":(literal){relative}",
    ], root)
    if listed.returncode:
        raise WorkError(f"cannot inspect committed policy {relative}: {_git_failure(listed)}")
    identity = _listed_blob(listed.stdout, relative)
    if identity is None:
        return None
    blob = _git(["cat-file", "blob", identity], root)
    if blob.returncode:
        raise WorkError(f"cannot read committed policy {relative}: {_git_failure(blob)}")
    return blob.stdout


def _listed_blob(listing: bytes, relative: str) -> str | None:
    """The blob id `git ls-tree -z` names for one path, or None when the path is absent."""
    records_found = [record for record in listing.split(b"\0") if record]
    if not records_found:
        return None
    if len(records_found) != 1:
        raise WorkError(f"committed policy path is ambiguous: {relative}")
    identity, separator, found_path = records_found[0].partition(b"\t")
    fields = identity.split()
    if not separator or len(fields) != 3 or fields[1] != b"blob":
        raise WorkError(f"committed policy is not a blob: {relative}")
    decoded_path = found_path.decode("utf-8", errors="surrogateescape")
    if decoded_path != relative:
        raise WorkError(f"committed policy lookup returned another path: {relative}")
    return fields[2].decode("ascii")


def _capture_policy_snapshot(root: Path, repo: str, use_rules_path: Path, *,
                             enforce_clean: bool) -> PolicySnapshot:
    _require_repository_top_level(root)
    revision = _git_text(["rev-parse", "HEAD"], root, "resolve policy revision")
    if HEAD_SHA.fullmatch(revision) is None:
        raise WorkError("policy checkout HEAD is not a full commit revision")
    requested = {
        "work_configuration": root / ".tradecraft" / "work.json",
        "use_rules": use_rules_path,
    }
    sources: dict[str, dict[str, str]] = {}
    blobs: dict[str, bytes | None] = {}
    paths: dict[str, str] = {}
    problems: list[str] = []
    for name, path in requested.items():
        relative = _policy_relative_path(root, path)
        paths[name] = relative
        try:
            dirty = _policy_status(root, relative)
            if dirty:
                problem = f"policy {relative} has uncommitted changes; commit or revert it before proof"
                if enforce_clean:
                    raise WorkError(problem)
                problems.append(problem)
            blob = _policy_blob(root, revision, relative)
            if blob is None and name != "work_configuration":
                raise WorkError(f"policy {relative} has no committed blob at revision {revision}")
        except WorkError as exc:
            exc.policy_input = name
            raise
        blobs[name] = blob
        sources[name] = {
            "repository": repo, "path": relative, "revision": revision,
            "sha256": hashlib.sha256(blob).hexdigest() if blob is not None else "unavailable",
        }
    return PolicySnapshot(revision, sources, blobs, paths, tuple(problems))


def _verify_policy_snapshot(root: Path, repo: str, use_rules_path: Path,
                            expected: PolicySnapshot, *, posted: bool = False,
                            enforce_clean: bool = True) -> None:
    try:
        current = _capture_policy_snapshot(
            root, repo, use_rules_path, enforce_clean=enforce_clean
        )
    except WorkError as exc:
        if posted:
            error = WorkError(
                "the proof document was posted for the earlier policy state and completion "
                f"is not current: {exc}"
            )
            error.policy_input = getattr(exc, "policy_input", None)
            raise error from exc
        raise
    if current.revision != expected.revision:
        error = WorkError("the proof document was posted for the earlier policy revision and completion "
                          "is not current" if posted else
                          "policy checkout HEAD changed before publication; recompose and retry")
        if current.blobs["use_rules"] != expected.blobs["use_rules"]:
            error.policy_input = "use_rules"
        raise error
    if current.sources != expected.sources or current.blobs != expected.blobs:
        error = WorkError("the proof document was posted for the earlier policy state and completion "
                          "is not current" if posted else
                          "policy snapshot changed before publication; recompose and retry")
        if current.blobs["use_rules"] != expected.blobs["use_rules"]:
            error.policy_input = "use_rules"
        raise error


def _transport_mutation(transport: GitHubREST, name: str, *args) -> object:
    operation = getattr(transport, name, None)
    if not callable(operation):
        raise WorkError(f"GitHub transport does not support {name}")
    return operation(*args)


def _proof_comment_records(state: WorkState, head: str) -> list[dict[str, object]]:
    records_found: list[dict[str, object]] = []
    for item in state.pr_comments:
        item_markers = markers(_marker_sources([item], "pull-request-comment"))
        if any(marker.name == "proof" and marker.attributes.get("head") == head
               and _public_marker_valid(state, marker) for marker in item_markers):
            records_found.append(item)
    return records_found


def _publish_proof_comment(transport: GitHubREST, state: WorkState,
                           body: str, head: str) -> dict[str, object]:
    if state.pr is None or not isinstance(state.pr.get("number"), int):
        raise WorkError("proof publication requires one implementing pull request")
    existing = _proof_comment_records(state, head)
    if len(existing) > 1:
        raise WorkError("conflicting authorized proof documents exist for the current head")
    actor_value = _dict(transport.get("user"), "user")
    actor_login = actor_value.get("login")
    actor = str(actor_login).lower() if isinstance(actor_login, str) else "unknown"
    if actor not in state.config.marker_producers:
        raise WorkError(f"authenticated GitHub user is not a configured marker producer: {actor}")
    action = "created"
    response: object
    if existing:
        current = existing[0]
        if _author(current) != actor:
            raise WorkError("the current-head proof document belongs to another producer")
        if str(current.get("body") or "") == body:
            response = current
            action = "unchanged"
        else:
            identity = current.get("id")
            if not isinstance(identity, int):
                raise WorkError("the command-owned proof comment has no numeric identity")
            endpoint = f"repos/{state.repo}/issues/comments/{identity}"
            action = "updated"
            try:
                response = _transport_mutation(transport, "patch", endpoint, {"body": body})
            except WorkError:
                response = {}
    else:
        endpoint = f"repos/{state.repo}/issues/{int(state.pr['number'])}/comments"
        try:
            response = _transport_mutation(transport, "post", endpoint, {"body": body})
        except WorkError:
            response = {}
    endpoint = f"repos/{state.repo}/issues/{int(state.pr['number'])}/comments"
    comments = _get_list(transport, endpoint)
    matches = [
        item for item in comments
        if _author(item) == actor and str(item.get("body") or "") == body
    ]
    if len(matches) != 1:
        raise WorkError(
            "proof publication could not be confirmed after rereading the comment record"
        )
    confirmed = matches[0]
    if isinstance(response, dict) and response.get("id") not in {None, confirmed.get("id")}:
        raise WorkError("proof publication response disagrees with the confirmed comment")
    return {
        "action": action,
        "id": confirmed.get("id"),
        "url": confirmed.get("html_url"),
    }


def _rerun_gate_evaluations(transport: GitHubREST, state: WorkState,
                            head: str) -> list[dict[str, object]]:
    results: list[dict[str, object]] = []
    gate = _release_gate_status(state, head)
    requirements = gate.get("requirements")
    if gate["verdict"] == "none":
        return [{
            "source": None, "check_id": None, "run_id": None, "workflow_id": None,
            "requested": False, "status": None, "conclusion": None,
            "reason": "no required gate",
        }]
    if not isinstance(requirements, list) or not requirements:
        return [{
            "source": None, "check_id": None, "run_id": None, "workflow_id": None,
            "requested": False, "status": None, "conclusion": None,
            "reason": str(gate["reason"]),
        }]
    requested_runs: set[int] = set()
    selected = latest_checks(state)
    for requirement in requirements:
        source = requirement.get("source") if isinstance(requirement, dict) else None
        verdict = requirement.get("verdict") if isinstance(requirement, dict) else None
        matches = [
            check for check in selected
            if isinstance(source, dict) and _check_matches_gate_source(check, source)
        ]
        if verdict in {"unidentified", "absent", "stale"} or not matches:
            results.append({
                "source": source, "check_id": None, "run_id": None,
                "workflow_id": None, "requested": False, "status": None,
                "conclusion": None,
                "reason": str(requirement.get("reason") or gate["reason"]),
            })
            continue
        for check in matches:
            run_id = _action_run_id(check)
            workflow = check.get("workflow_run")
            workflow_id = workflow.get("workflow_id") if isinstance(workflow, dict) else None
            run_head = workflow.get("head_sha") if isinstance(workflow, dict) else None
            row = {
                "source": source, "check_id": check.get("id"), "run_id": run_id,
                "workflow_id": workflow_id, "requested": False,
                "status": check.get("status"), "conclusion": check.get("conclusion"),
            }
            if run_id is None or workflow_id is None or run_head != head:
                row["reason"] = "current-head workflow identity is unavailable"
                results.append(row)
                continue
            if run_id in requested_runs:
                continue
            requested_runs.add(run_id)
            status = str(check.get("status") or "").lower()
            if status in PENDING_CHECK_STATUSES:
                row["reason"] = "current-head gate run is already pending"
                results.append(row)
                continue
            endpoint = f"repos/{state.repo}/actions/runs/{run_id}/rerun"
            _transport_mutation(transport, "post", endpoint, {})
            refreshed_endpoint = f"repos/{state.repo}/actions/runs/{run_id}"
            refreshed = _dict(transport.get(refreshed_endpoint), refreshed_endpoint)
            row.update({
                "requested": True,
                "status": refreshed.get("status"),
                "conclusion": refreshed.get("conclusion"),
                "reason": "rerun requested for the identified current-head workflow run",
            })
            results.append(row)
    return results


class _VersionConflict(WorkError):
    """A supported probe established residual or unsupported content conflict."""


def _conflict_stages(content: bytes) -> dict[str, dict[int, tuple[str, str]]]:
    """Parse Git's NUL-delimited stage records, never its conflict prose."""
    if content and not content.endswith(b"\0"):
        raise WorkError("invalid conflict stages: missing NUL terminator")
    paths: dict[str, dict[int, tuple[str, str]]] = {}
    for entry in content.split(b"\0")[:-1]:
        identity, separator, raw_path = entry.partition(b"\t")
        fields = identity.split(b" ")
        if (not separator or len(fields) != 3 or not raw_path
                or re.fullmatch(rb"[0-7]{6}", fields[0]) is None
                or re.fullmatch(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})", fields[1]) is None
                or fields[2] not in {b"1", b"2", b"3"}):
            raise WorkError("invalid conflict stage record")
        try:
            path = raw_path.decode("utf-8")
        except UnicodeError as exc:
            raise WorkError("conflict path is not UTF-8") from exc
        stage = int(fields[2])
        stages = paths.setdefault(path, {})
        if stage in stages:
            raise WorkError("invalid conflict stages: duplicate path and stage")
        stages[stage] = (fields[0].decode("ascii"), fields[1].decode("ascii"))
    return paths


def _version_conflict_shape(stages: dict[int, tuple[str, str]]) -> None:
    """Refuse a version conflict the field cannot resolve: a replacement or a mode change."""
    modes = {mode for mode, _oid in stages.values()}
    if set(stages) != {1, 2, 3} or len(modes) != 1 or not modes <= {"100644", "100755"}:
        raise _VersionConflict("version conflict includes a replacement or mode change")


def _version_stage_document(spec: dict, stage: int, content: bytes) -> tuple[bytes, str | None]:
    """One stage of a version conflict with its field set to a placeholder, and the field stage 2 carried."""
    try:
        ours = version_policy.document(content, spec)[spec["field"]] if stage == 2 else None
        return version_policy.replace_field(content, spec, "0.0.0"), ours
    except ValueError as exc:
        raise _VersionConflict(f"version conflict has unsupported JSON: {exc}") from exc


def _version_merge_result(merged: subprocess.CompletedProcess[bytes], spec: dict,
                          base_version: str | None, ours: str) -> bytes:
    """Read `git merge-file`'s answer: the resolved bytes with the base's value, or why not."""
    if 0 < merged.returncode <= 127:
        if not merged.stdout:
            raise WorkError(f"cannot classify version conflict: {_git_failure(merged)}")
        raise _VersionConflict("version file conflicts outside the declared field")
    if merged.returncode:
        raise WorkError(f"cannot classify version conflict: {_git_failure(merged)}")
    try:
        return version_policy.replace_field(
            merged.stdout, spec, str(base_version if base_version is not None else ours))
    except ValueError as exc:
        raise _VersionConflict(f"invalid resolved version content: {exc}") from exc


def _version_conflict_content(root: Path, spec: dict,
                              stages: dict[int, tuple[str, str]],
                              base_version: str | None) -> tuple[bytes, str]:
    """Resolve a field-only conflict, returning its bytes and the field as the PR side carried it."""
    _version_conflict_shape(stages)
    contents = []
    for stage in (1, 2, 3):
        result = _git(["cat-file", "blob", stages[stage][1]], root)
        if result.returncode:
            raise WorkError(f"cannot read version conflict blob: {_git_failure(result)}")
        content, carried = _version_stage_document(spec, stage, result.stdout)
        contents.append(content)
        if stage == 2:
            ours = carried
    with tempfile.TemporaryDirectory(prefix="tradecraft-version-") as directory:
        paths = [Path(directory) / name for name in ("base", "ours", "theirs")]
        for target, content in zip(paths, contents):
            target.write_bytes(content)
        merged = _git(["merge-file", "--stdout", str(paths[1]), str(paths[0]), str(paths[2])], root)
    return _version_merge_result(merged, spec, base_version, ours), ours


def _catch_up_version_conflict(root: Path, spec: dict, base_version: str | None) -> str:
    path = spec["path"]
    listed = _git(["ls-files", "-u", "-z", "--", f":(literal){path}"], root)
    if listed.returncode:
        raise WorkError(f"cannot read version conflict stages: {_git_failure(listed)}")
    stages = _conflict_stages(listed.stdout).get(path, {})
    content, ours = _version_conflict_content(root, spec, stages, base_version)
    target = root / path
    if target.is_symlink() or not _path_inside(target, root):
        raise WorkError("version file resolves outside the implementation root")
    target.write_bytes(content)
    _git_text(["add", "--", f":(literal){path}"], root, "stage resolved version field")
    return ours


def _base_ref_endpoint(base: dict) -> str:
    """The REST endpoint of the base branch's tip; the ref is one encoded path segment."""
    encoded = urllib.parse.quote(str(base["ref"]), safe="")
    return f"repos/{base['repository']}/git/ref/heads/{encoded}"


def _pinned_revision(record: object, endpoint: str, purpose: str) -> str:
    """The tip GitHub gave for the base, which must be a whole commit id."""
    pinned = _dict(_dict(record, endpoint).get("object"), endpoint).get("sha")
    if not isinstance(pinned, str) or HEAD_SHA.fullmatch(pinned) is None:
        raise WorkError(f"{purpose} base has no full revision")
    return pinned


def _fetched_base(fetched: str, pinned: str, purpose: str) -> None:
    """What was fetched must be the tip GitHub gave, or the base moved in between."""
    if fetched != pinned:
        raise WorkError(f"{purpose} base moved during fetch; reread and retry")


def _pin_merge_base(transport: GitHubREST, base: dict, root: Path,
                     purpose: str) -> tuple[str, str]:
    endpoint = _base_ref_endpoint(base)
    pinned = _pinned_revision(transport.get(endpoint), endpoint, purpose)
    remote = _selected_remote(root, f"select {purpose} remote")
    fetched = _git(["fetch", "--no-tags", remote, f"refs/heads/{base['ref']}"], root)
    if fetched.returncode:
        raise WorkError(f"cannot fetch {purpose} base: {_git_failure(fetched)}")
    _fetched_base(_git_text(["rev-parse", "FETCH_HEAD"], root, "verify fetched base"), pinned, purpose)
    return pinned, endpoint


def _declared_base(content: bytes | None, spec: dict) -> tuple[bytes | None, str | None]:
    """The declared version file at the base and its field; both None when the base has no such file."""
    if content is None:
        return None, None
    try:
        return content, version_policy.document(content, spec)[spec["field"]]
    except (UnicodeError, ValueError) as exc:
        raise WorkError(f"declared base version is unreadable: {exc}") from exc


def _declared_base_value(root: Path, pinned: str, spec: dict) -> tuple[bytes | None, str | None]:
    return _declared_base(_policy_blob(root, pinned, spec["path"]), spec)


LOCAL_VERSION_STATUSES = {"M": "modified", "A": "added", "D": "removed", "T": "changed"}


def _merged_change_records(listing: bytes) -> list[dict]:
    """Read `git diff --raw -z` of the merged result against the pinned base: the PR file list once pushed.

    Modes are read (--raw) because GitHub reports a mode change as `changed`, which is
    never an ordinary modification; `--name-status` alone would call it `M`.
    """
    fields = listing.split(b"\0")
    if fields[-1] != b"" or len(fields) % 2 != 1:
        raise WorkError("invalid merged-result change records")
    records = []
    for identity, raw in zip(fields[:-1:2], fields[1:-1:2]):
        parts = identity.decode("ascii", errors="replace").split(" ")
        if len(parts) != 5 or not parts[0].startswith(":"):
            raise WorkError(f"unexpected merged-result change record: {identity!r}")
        old_mode, new_mode, letter = parts[0][1:], parts[1], parts[4]
        status = LOCAL_VERSION_STATUSES.get(letter)
        if status is None or not raw:
            raise WorkError(f"unexpected merged-result change record: {identity!r}")
        if status == "modified" and old_mode != new_mode:
            status = "changed"
        try:
            name = raw.decode("utf-8")
        except UnicodeError as exc:
            raise WorkError("merged-result path is not UTF-8") from exc
        records.append({"status": status, "filename": name, "previous_filename": None})
    return records


def _local_version_records(root: Path, pinned: str, merged: str) -> list[dict]:
    result = _git(["diff", "--no-renames", "--raw", "-z", pinned, merged], root)
    if result.returncode:
        raise WorkError(f"cannot read merged-result changes: {_git_failure(result)}")
    return _merged_change_records(result.stdout)


def _side_field(spec: dict, content: bytes | None) -> str | None:
    """The field a conflict side carried, or None when that side's file cannot be read as the declaration."""
    if content is None:
        return None
    try:
        return version_policy.document(content, spec)[spec["field"]]
    except (UnicodeError, ValueError):
        return None


def _conflict_side_field(root: Path, spec: dict, stages: dict[int, tuple[str, str]]) -> str | None:
    """Read the field the pull request side (stage 2) carried into a conflict, if it can be read."""
    ours = stages.get(2)
    if ours is None:
        return None
    result = _git(["cat-file", "blob", ours[1]], root)
    return _side_field(spec, None if result.returncode else result.stdout)


def _owing_records(records: list[dict], conflicted: tuple[str, ...]) -> list[dict]:
    """The merged result's records, with each path still left to the builder counted as changed.

    Merge-ort can leave the base's content at a conflicted path (a modify/delete), so the
    tree diff alone would miss the pull request's change there.
    """
    named = {record["filename"] for record in records}
    return records + [{"status": "changed", "filename": name, "previous_filename": None}
                      for name in sorted(set(conflicted) - named)]


def _version_owing(records: list[dict], spec: dict, rules: dict,
                   field_only: bool | None) -> tuple[list[str], bool] | None:
    """The owing count the next report applies, or None when it turns on whether the declared
    file changed only in its field and field_only has not been given."""
    asked = []

    def answer() -> bool:
        asked.append(True)
        return bool(field_only)

    paths, declared_field_only = version_policy.owing(
        records, spec, lambda name: use_required([name], rules), answer)
    return None if asked and field_only is None else (paths, declared_field_only)


def _field_only(base_content: bytes | None, after: bytes | Exception | None, spec: dict) -> bool:
    """Whether the merged declared file differs from the base's only in its field.

    after is the merged file's bytes, None when absent, or the error reading it.
    A placeholder written into the field cannot affect this: only_version drops that member.
    """
    if base_content is None or after is None or isinstance(after, Exception):
        return False
    try:
        return version_policy.only_version(base_content, after, spec)
    except (UnicodeError, ValueError):
        return False


def _carried_field(spec: dict, after: bytes | Exception | None) -> str | None:
    """The field as the pull request side carried it into a merge without a field conflict."""
    if isinstance(after, Exception):
        raise after
    return _side_field(spec, after)


def _version_decision(spec: dict, *, paths: list[str], declared_field_only: bool,
                      field_conflicted: bool, base_content: bytes | None, base_value: str | None,
                      pr_value: str | None, base_changed: bool | None) -> dict:
    """Decide the declared field for a merge from its owing paths.

    base_changed says whether the base changed the declared file since the merge base; it is
    asked only when paths owe a version, and is None otherwise.
    """
    if paths:
        if base_changed:
            if base_content is None:
                raise WorkError("declared base version file is unavailable")
            value = version_policy.increment(base_content, spec)
            reason = (f"owed ({', '.join(paths)}); base changed the declared file: "
                      f"base {base_value} incremented to {value}")
        else:
            value = None
            kept = f"the change's version {pr_value}" if pr_value is not None else "the change's version"
            reason = (f"owed ({', '.join(paths)}); base did not change the declared file: "
                      f"{kept} is kept for the report to judge")
    elif field_conflicted or pr_value != base_value:
        if base_value is None:
            raise WorkError("declared base version file is unavailable")
        value = base_value
        reason = f"not owed: field set back to the base's {base_value}" + (
            f" (the change carried {pr_value})" if pr_value is not None else "")
    else:
        value = None
        reason = f"not owed: field already holds the base's {base_value}"
    return {"owed": bool(paths), "paths": paths, "declared_field_only": declared_field_only,
            "field_conflicted": field_conflicted, "base_value": base_value, "pr_value": pr_value,
            "value": value, "reason": reason}


def _merge_version_decision(root: Path, start: str, pinned: str, spec: dict | None,
                            rules: dict, *, merged: str, declared_override: bytes | None = None,
                            field_conflicted: bool = False, pr_value: str | None = None,
                            conflicted: tuple[str, ...] = (),
                            base: tuple[bytes | None, str | None] | None = None) -> dict | None:
    """Decide the declared field for a merge from the one owing count the next report applies.

    conflicted names the paths still left to the builder: the pull request side changed each
    of them, whatever content the dry run left there, so each counts as a changed record.
    base is the declared file at the pinned base and its field, when the caller has read them.
    Design: lib/DESIGN.md#the-merge-obligation
    """
    if spec is None:
        return None
    path = spec["path"]
    base_content, base_value = base if base is not None else _declared_base_value(root, pinned, spec)
    records = _owing_records(_local_version_records(root, pinned, merged), conflicted)
    after: bytes | Exception | None = declared_override
    owing = _version_owing(records, spec, rules, None)
    if declared_override is None and (not field_conflicted or owing is None):
        try:
            after = _policy_blob(root, merged, path)
        except (OSError, UnicodeError, ValueError, WorkError) as exc:
            after = exc
    paths, declared_field_only = owing or _version_owing(
        records, spec, rules, _field_only(base_content, after, spec))
    if not field_conflicted:
        pr_value = _carried_field(spec, after)
    base_changed = None
    if paths:
        common = _git_text(["merge-base", start, pinned], root, "read merge base")
        base_changed = bool(_git_text(
            ["diff", "--no-renames", "--name-only", "-z", common, pinned,
             "--", f":(literal){path}"], root, "read base-side version changes"))
    return _version_decision(spec, paths=paths, declared_field_only=declared_field_only,
                             field_conflicted=field_conflicted, base_content=base_content,
                             base_value=base_value, pr_value=pr_value, base_changed=base_changed)


def _cloud_practice(state, stage, vendor, resumed=None, session=None) -> str | None:
    """The practice repository a launch's cloud session runs from, or None for a local launch.

    It reads the launcher's own routing decision. Design: lib/DESIGN.md#the-cloud-route
    """
    if vendor != "claude":
        return None
    session = session or getattr(resumed, "session", None)
    route = cloud_build.launch_route(stage, session, f"{state.repo}#{state.issue_number}")
    if route is None:
        return None
    entry, _source, refusal = route
    if entry is not None:
        return entry["practice"]["repository"]
    if refusal is not None:
        return None  # the launcher refuses a broken switch, so nothing runs
    return _session_practice(state, session, resumed)


def _session_practice(state, session: str, resumed=None) -> str:
    """The practice a cloud session runs from: its own records first, as the switch may be gone."""
    def recorded():
        yield ((getattr(resumed, "request", None) or {}).get("cloud") or {}).get("practice") or {}
        try:
            root = getattr(state, "record_root", None) or records.default_record_root()
            for request, _run in cloud_build.session_attempts(root, session):
                yield (request.get("cloud") or {}).get("practice") or {}
            yield (cloud_build.read_record(cloud_build.record_path()) or {}).get("practice") or {}
        except (OSError, cloud_build.CloudError):
            return

    for practice in recorded():
        if isinstance(practice.get("repository"), str) and practice["repository"]:
            return practice["repository"]
    # No record names it only when the session's starting record is missing, and the launcher then
    # refuses the follow-up before sending anything, so no run reads this guess.
    return cloud_build.DEFAULT_PRACTICE


def _cloud_merge_script(state, stage, vendor, resumed=None, session=None) -> str | None:
    """The persist script's path in a cloud run's practice clone, when the launch goes to the cloud."""
    practice = _cloud_practice(state, stage, vendor, resumed, session)
    return None if practice is None else cloud_build.cloud_practice_path(
        practice, "skills", "persist-changes", "scripts", "persist.py")


@dataclass(frozen=True)
class MergeObligation:
    head: str
    repository: str
    ref: str
    pinned: str
    conflicts: tuple[str, ...]
    version_adjustment: dict | None

    def prompt(self, branch: str, script: str | None = None) -> str:
        # A cloud run finds the script in its practice clone, not under this machine's plugin root.
        script = PurePosixPath(script) if script else (
            Path(__file__).resolve().parents[1] / "skills" / "persist-changes" / "scripts" / "persist.py")
        lines = [
            "Merge obligation: do this before the implementation or reviewer repairs in this turn.",
            "When nothing else in this dispatch asks for implementation or repairs, "
            "the merge is this turn's whole work.",
            "",
            f"Merge the pinned base commit {self.pinned} from {self.repository}:{self.ref}",
            "into the supplied implementation branch. Do not rebase.",
            f"Run: git merge --no-commit --no-ff {self.pinned}",
            "",
            "Files requiring builder conflict resolution:",
        ]
        lines.extend(json.dumps(path, ensure_ascii=True) for path in self.conflicts)
        if not self.conflicts:
            lines.append("None: no conflicts outside the declared field.")
        if self.version_adjustment is not None:
            spec = self.version_adjustment
            lines.extend(("", "Declared version adjustment:",
                f"Set {json.dumps(spec['path'])}'s top-level JSON field "
                f"{json.dumps(spec['field'])} to {json.dumps(spec['value'])} in this merge."))
            if spec.get("reason"):
                lines.append(f"Reason: {spec['reason']}.")
        lines.extend(("", "Resolve the conflicts, validate the merged result, and land it through",
                      "persist-changes on the supplied branch before returning to the holder.",
                      f"Persist-changes script (absolute path): {json.dumps(script.as_posix())}",
                      f"Required argument: --expect-branch {json.dumps(branch)}",
                      "Run that script with Python from the implementation root, with "
                      "-m followed by your merge commit message."))
        return "\n".join(lines)


def _obligation_prospective(resolved: tuple | None, stage: str, continuity: str | None,
                            repo: str, issue: int) -> bool:
    """Whether the obligation is composed for a build root not yet created: only a fresh build may be."""
    if resolved is not None:
        return False
    if stage != "build" or continuity != "fresh":
        raise WorkError(f"no active implementation registration matches {repo}#{issue}")
    return True


def _obligation_lineage(request: dict, root_matches: bool | None, branch: str | None,
                        number: object) -> None:
    """A resume bundle must belong to this implementation root, branch and pull request.

    root_matches is whether the bundle's root is this root, or None when it names none.
    """
    prior_branch = request.get("lineage_branch")
    prior_pr = request.get("lineage_pull_request")
    if root_matches is False:
        raise WorkError("resume bundle belongs to a different implementation root")
    if prior_branch and branch and prior_branch != branch:
        raise WorkError("resume bundle belongs to a different implementation branch")
    if prior_pr is not None and prior_pr != number:
        raise WorkError("resume bundle belongs to a different implementing pull request")


def _obligation_number(pr: dict, context: bool) -> int:
    """The implementing pull request's number; context is whether GitHub and the policy were supplied."""
    if not context:
        raise WorkError("merge obligation requires the entrance GitHub and policy context")
    number = pr.get("number")
    if not isinstance(number, int) or isinstance(number, bool):
        raise WorkError("merge obligation requires one implementing pull request")
    return number


def _obligation_base(current: object, endpoint: str, number: int, repo: str,
                     branch: str | None, prospective: bool) -> dict:
    """The base of a pull request that can take a merge obligation: open, unmerged, and on the registered branch."""
    current = _dict(current, endpoint)
    if (current.get("number") != number or current.get("state") != "open"
            or current.get("merged_at") or current.get("merged") is True):
        raise WorkError("merge obligation requires the still-open implementing pull request")
    base = _pull_coordinates(current)["base"]
    head = _dict(current.get("head"), endpoint)
    if not prospective:
        head_repository = _dict(head.get("repo"), endpoint)
        if head.get("ref") != branch or head_repository.get("full_name") != repo:
            raise WorkError("merge obligation pull request does not name the registered repository and branch")
    return base


def _dry_merge_command(start: str, pinned: str, prospective: bool) -> list[str]:
    # A new worktree receives the committed destination attributes, not loose holder edits.
    return ([f"--attr-source={start}"] if prospective else []) + [
        "merge-tree", "--write-tree", "--no-messages", "-z", start, pinned]


def _dry_merge_tree(merged: subprocess.CompletedProcess[bytes]) -> tuple[str, bytes]:
    """Read `git merge-tree --write-tree -z`: the tree it wrote and its stage records."""
    if merged.returncode not in {0, 1}:
        raise WorkError(f"merge-obligation dry run failed: {_git_failure(merged)}")
    tree, separator, stages = merged.stdout.partition(b"\0")
    if not separator or re.fullmatch(rb"(?:[0-9a-f]{40}|[0-9a-f]{64})", tree) is None:
        raise WorkError("invalid merge-obligation dry-run tree result")
    return tree.decode("ascii"), stages


def _dry_merge_conflicts(returncode: int, stages: bytes) -> dict[str, dict[int, tuple[str, str]]] | None:
    """The conflicted paths a dry merge listed, or None for a clean merge, which owes nothing."""
    conflicts = _conflict_stages(stages)
    if returncode == 0:
        if conflicts:
            raise WorkError("invalid clean merge-obligation result has conflict stages")
        return None
    if not conflicts:
        raise WorkError("invalid conflicted merge-obligation result has no affected paths")
    return conflicts


def _obligation_conflicts(conflicts: dict, spec: dict | None, field_resolved: bool) -> tuple[str, ...]:
    """The paths left to the builder: every conflict but a version file whose field alone conflicted."""
    return tuple(path for path in conflicts
                 if not (field_resolved and spec is not None and path == spec["path"]))


def _obligation_adjustment(spec: dict | None, decision: dict | None) -> dict | None:
    """The version adjustment a merge obligation prescribes, when the decision sets a value."""
    if spec is None or decision is None or decision["value"] is None:
        return None
    return {**spec, "value": decision["value"], "owed": decision["owed"], "reason": decision["reason"]}


def _compose_merge_obligation(state: WorkState, decision: Decision, holder: Path,
                               instalment: str | None, source: ResumeSource | None,
                               transport: GitHubREST | None,
                               rules: dict | None) -> MergeObligation | None:
    """Ask git and GitHub what a merge obligation turns on, and hand each answer to its decision.

    Design: lib/DESIGN.md#the-merge-obligation
    """
    try:
        resolved = resolve_implementation_root(
            holder, state.repo, state.issue_number, instalment, migrate=False)
        prospective = _obligation_prospective(
            resolved, decision.stage, decision.continuity, state.repo, state.issue_number)
        if prospective:
            root, branch = canonical_holder_root(holder), None
        else:
            root, branch, _legacy = resolved
        if source is not None:
            prior_root = source.request.get("root")
            _obligation_lineage(
                source.request,
                _same_path(Path(prior_root), root) if isinstance(prior_root, str) and prior_root else None,
                branch, state.pr.get("number"))
    except WorkError as exc:
        raise _LaunchRootError(str(exc)) from exc
    try:
        number = _obligation_number(state.pr, transport is not None and rules is not None)
        endpoint = f"repos/{state.repo}/pulls/{number}"
        base = _obligation_base(transport.get(endpoint), endpoint, number, state.repo, branch, prospective)
        start = _git_text(["rev-parse", "--verify", "HEAD^{commit}"], root,
                          "read merge-obligation implementation head")
        pinned, _endpoint = _pin_merge_base(transport, base, root, "merge obligation")
        spec = version_policy.declaration(rules)
        merged = _git(_dry_merge_command(start, pinned, prospective), root)
        tree, stages = _dry_merge_tree(merged)
        checked_tree = _git(["cat-file", "-e", tree + "^{tree}"], root)
        if checked_tree.returncode:
            raise WorkError(f"cannot read merge-obligation result tree: {_git_failure(checked_tree)}")
        conflicts = _dry_merge_conflicts(merged.returncode, stages)
        if conflicts is None:
            return None
        remaining, version = tuple(conflicts), None
        if spec:
            declared = _declared_base_value(root, pinned, spec)
            field_conflicted, pr_value, override = spec["path"] in conflicts, None, None
            if field_conflicted:
                # Decide on the field as the PR side carried it, before any placeholder;
                # read it even when the conflict turns out not to be field-only.
                pr_value = _conflict_side_field(root, spec, conflicts[spec["path"]])
                try:
                    override, pr_value = _version_conflict_content(
                        root, spec, conflicts[spec["path"]], declared[1])
                except _VersionConflict:
                    pass
            remaining = _obligation_conflicts(conflicts, spec, override is not None)
            version = _merge_version_decision(
                root, start, pinned, spec, rules, merged=tree,
                declared_override=override, field_conflicted=field_conflicted, pr_value=pr_value,
                conflicted=remaining, base=declared)
        return MergeObligation(start, str(base["repository"]), str(base["ref"]), pinned,
                               tuple(sorted(remaining)), _obligation_adjustment(spec, version))
    except (KeyError, OSError, UnicodeError, ValueError, subprocess.SubprocessError) as exc:
        raise WorkError(f"cannot derive merge obligation: {exc}") from exc


def _catch_up_conflicts(root: Path) -> list[str]:
    result = _git(["diff", "--name-only", "--diff-filter=U", "-z"], root)
    if result.returncode:
        raise WorkError(f"cannot read catch-up conflicts: {_git_failure(result)}")
    try:
        return [path.decode("utf-8") for path in result.stdout.split(b"\0") if path]
    except UnicodeError as exc:
        raise WorkError("catch-up conflict path is not UTF-8") from exc


def _catch_up_merge_outcome(prepared: subprocess.CompletedProcess[bytes], conflicts: list[str],
                            had_conflicts: bool, residual: str | None) -> None:
    """A prepared catch-up merge lands only with nothing left conflicted; what is left goes to the builder."""
    if conflicts:
        detail = "builder-required: conflicts outside the declared field: " + ", ".join(
            json.dumps(path, ensure_ascii=True) for path in conflicts)
        raise WorkError(detail + (f"; {residual}" if residual else ""))
    if prepared.returncode and not had_conflicts:
        raise WorkError(f"catch-up merge failed: {_git_failure(prepared)}")


def _execute_catch_up(transport: GitHubREST, state: WorkState, holder: Path,
                      instalment: str | None, holder_session_id: str | None,
                      rules: dict[str, object]) -> int:
    if not holder_session_id or not holder_session_id.strip():
        raise WorkError("catch-up requires --holder-session-id")
    resolved = resolve_implementation_root(holder, state.repo, state.issue_number, instalment)
    if resolved is None:
        raise WorkError("catch-up requires an active implementation registration")
    root, branch, _migrated = resolved
    registry = read_registry()
    row = next(row for row in registry["worktrees"] if row.get("active") is True
               and _same_path(Path(str(row["root"])), root))
    if row.get("holder_session_id") != holder_session_id.strip():
        raise WorkError("catch-up holder identity differs from the registration")
    if state.pr is None or not isinstance(state.pr.get("number"), int):
        raise WorkError("catch-up requires one implementing pull request")
    endpoint = f"repos/{state.repo}/pulls/{state.pr['number']}"
    current = _dict(transport.get(endpoint), endpoint)
    expected = _pull_coordinates(current)
    head_data = current.get("head") or {}
    if head_data.get("ref") != branch or (head_data.get("repo") or {}).get("full_name") != state.repo:
        raise WorkError("catch-up pull request does not name the registered repository and branch")
    start = _git_text(["rev-parse", "HEAD"], root, "read catch-up starting head")
    revision, status = _git_snapshot(root)
    merge_path = Path(_git_text(["rev-parse", "--git-path", "MERGE_HEAD"], root, "locate merge state"))
    if not merge_path.is_absolute():
        merge_path = root / merge_path
    if revision != start or status != "" or merge_path.exists():
        raise WorkError("catch-up refuses dirty content or an unexplained merge state")
    remote = _selected_remote(root, "select catch-up remote")
    tracking = _git_text(["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"], root,
                         "prove catch-up upstream")
    if tracking != f"{remote}/{branch}":
        raise WorkError("catch-up upstream differs from the registered branch")
    remote_head = _git_text(["ls-remote", "--heads", remote, f"refs/heads/{branch}"], root,
                            "read remote catch-up head").split()
    attempt_path = _git_common_directory(root) / "tradecraft-catch-up" / (hashlib.sha256(branch.encode()).hexdigest() + ".json")
    attempt = _json_object(attempt_path) or {}
    if start != expected["head"] or not remote_head or remote_head[0] != start:
        if attempt.get("result") == start and attempt.get("start") == expected["head"]:
            _emit_report({"stage": "catch-up", "status": "refused", "dispatch": False,
                              "reason": "checked-commit-publication-recovery-required",
                              "head": start, "detail": "Use the existing persist push-failure route; no second merge or bump."}, state)
            return 0
        raise WorkError("catch-up local, remote and pull-request heads differ")
    base = expected["base"]
    pinned, base_endpoint = _pin_merge_base(transport, base, root, "catch-up")
    reachable = _git(["merge-base", "--is-ancestor", pinned, start], root)
    if reachable.returncode == 0:
        _emit_report({"stage": "catch-up", "dispatch": False, "status": "holder-owned",
                          "reason": "already-up-to-date", "starting_head": start, "pinned_base": pinned,
                          "head": start}, state)
        return 0
    if reachable.returncode != 1:
        raise WorkError("catch-up cannot prove base reachability")
    spec = version_policy.declaration(rules)
    placeholder = None
    if spec:
        try:
            _content, placeholder = _declared_base_value(root, pinned, spec)
        except WorkError:
            placeholder = None
    attempt_path.parent.mkdir(parents=True, exist_ok=True)
    attempt = {"start": start, "base": pinned, "branch": branch, "result": None}
    attempt_path.write_bytes((json.dumps(attempt, sort_keys=True) + "\n").encode("utf-8"))
    prepared = _git(["merge", "--no-commit", "--no-ff", pinned], root)
    if not merge_path.exists():
        raise WorkError(f"catch-up merge was not prepared: {_git_failure(prepared)}")
    try:
        conflicts = _catch_up_conflicts(root)
        had_conflicts = bool(conflicts)
        residual = None
        field_conflicted, pr_value = False, None
        if spec and spec["path"] in conflicts:
            # The base's value is only a placeholder; the decision reads the PR side's field.
            try:
                pr_value = _catch_up_version_conflict(root, spec, placeholder)
                field_conflicted = True
            except _VersionConflict as exc:
                residual = str(exc)
            conflicts = _catch_up_conflicts(root)
        _catch_up_merge_outcome(prepared, conflicts, had_conflicts, residual)
        decision = None
        if spec:
            merged = _git_text(["write-tree"], root, "record the catch-up merged result")
            decision = _merge_version_decision(root, start, pinned, spec, rules, merged=merged,
                                               field_conflicted=field_conflicted, pr_value=pr_value)
            decision["policy_sha256"] = (hashlib.sha256(state.readiness_policy[1]).hexdigest()
                                         if state.readiness_policy else None)
        new_version = decision["value"] if decision else None
        if new_version is not None:
            target = root / spec["path"]
            if target.is_symlink() or not _path_inside(target, root):
                raise WorkError("declared version file is not an in-root regular file")
            try:
                content = version_policy.replace_field(target.read_bytes(), spec, str(new_version))
            except (OSError, UnicodeError, ValueError) as exc:
                raise WorkError("builder-required: the declared version field cannot be set in the "
                                f"merged result: {exc}") from exc
            target.write_bytes(content)
            _git_text(["add", "--", f":(literal){spec['path']}"], root, "stage catch-up version")
        latest = _dict(transport.get(endpoint), endpoint)
        latest_base = _dict(transport.get(base_endpoint), base_endpoint)
        if (_pull_coordinates(latest) != expected or latest_base.get("object", {}).get("sha") != pinned
                or _attached_branch(root) != branch
                or _git_text(["rev-parse", "HEAD"], root, "verify catch-up head") != start):
            raise WorkError("catch-up head or base moved before landing")
        script = Path(__file__).resolve().parents[1] / "skills" / "persist-changes" / "scripts" / "persist.py"
        landed = subprocess.run([sys.executable, str(script), "--expect-branch", branch,
                                 "-m", f"Catch up {branch} with its pinned base"], cwd=root,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        preflight.refresh()  # The landing script moved the branch.
        resulting = _git_text(["rev-parse", "HEAD"], root, "read catch-up result")
        attempt["result"] = resulting
        attempt_path.write_bytes((json.dumps(attempt, sort_keys=True) + "\n").encode("utf-8"))
        report = {"schema_version": 1, "stage": "catch-up", "dispatch": False,
                  "status": "holder-owned" if landed.returncode == 0 else "refused",
                  "starting_head": start, "pinned_base": pinned, "head": resulting,
                  "version_adjustment": {**spec, "value": new_version} if new_version is not None else None,
                  "version_decision": decision,
                  "landing": landed.stdout.decode("utf-8", errors="backslashreplace").strip(),
                  "landing_error": landed.stderr.decode("utf-8", errors="backslashreplace").strip()}
        report_state = state
        if landed.returncode == 0:
            row["revision_before"], row["status_before"] = _git_snapshot(root)
            write_registry(registry)
            fresh = _read_policy_state(
                transport, state.repo, state.issue_number, state.config, rules,
                str((state.raw_output or {}).get("policy") or "selected change-proof policy"),
            )
            fresh.record_root = state.record_root
            fresh.holder_root, fresh.instalment = state.holder_root or holder, state.instalment
            prepare_use_evidence(fresh, transport, rules)
            report["use_application"] = fresh.use_application
            report["next"] = decide(fresh, rules).as_dict()
            report["raw_output"] = fresh.raw_output
            report_state = fresh
        _emit_report(report, report_state)
        return 0
    except WorkError as exc:
        if str(exc).startswith("builder-required:"):
            _emit_report({"stage": "catch-up", "dispatch": False, "status": "holder-owned",
                              "reason": "builder-required", "detail": str(exc), "conflicts": conflicts,
                              "starting_head": start, "pinned_base": pinned,
                              "next": {"stage": "build", "continuity": "resume"}}, state)
            return 0
        raise
    finally:
        if merge_path.exists() and _git_text(["rev-parse", "HEAD"], root, "check unfinished catch-up") == start:
            aborted = _git(["merge", "--abort"], root)
            if aborted.returncode:
                raise WorkError(f"catch-up could not remove its merge state: {_git_failure(aborted)}")


def _execute_proof(transport: GitHubREST, state: WorkState, root: Path,
                   rules: dict[str, object], use_rules_path: Path,
                   dispatch_path: Path | None, tree_metadata: Path | None) -> int:
    if dispatch_path is not None or tree_metadata is not None:
        raise WorkError("run proof accepts no caller-supplied proof body, dispatch, or tree")
    snapshot = _capture_policy_snapshot(
        root, state.repo, use_rules_path, enforce_clean=True
    )
    effective_config = _work_config_bytes(
        snapshot.blobs["work_configuration"], snapshot.paths["work_configuration"]
    )
    use_blob = snapshot.blobs["use_rules"]
    if use_blob is None:
        raise WorkError("committed use policy is unavailable")
    effective_rules = _use_rules_bytes(use_blob, snapshot.paths["use_rules"])
    fresh = _read_policy_state(transport, state.repo, state.issue_number, effective_config,
                              effective_rules, str(use_rules_path), view="committed", policy_bytes=use_blob)
    fresh.record_root = state.record_root
    fresh.holder_root, fresh.instalment = state.holder_root or root, state.instalment
    fresh.policy_sources = snapshot.sources
    _evaluate_raw_output(fresh, effective_rules, str(use_rules_path))
    try:
        return _publish_current_proof(transport, fresh, root, effective_rules, use_rules_path, snapshot)
    except (OSError, UnicodeError, ValueError, WorkError) as exc:
        if (getattr(exc, "policy_input", None) == "use_rules"
                and (fresh.version_obligation or {}).get("declaration") is not None):
            if getattr(exc, "version_obligation", None) is None:
                exc.version_obligation = _version_unknown(dict(fresh.version_obligation), str(exc))
        raise


def _publish_current_proof(transport: GitHubREST, fresh: WorkState, root: Path,
                           effective_rules: dict, use_rules_path: Path,
                           snapshot: PolicySnapshot) -> int:
    refusal = _version_obligation_refusal(fresh, "proof") or _raw_output_refusal(fresh, "proof")
    if refusal is not None:
        _emit_report(_reported_decision(fresh, refusal).as_dict(), fresh)
        return 0
    sync = _synchronization_decision(fresh)
    if sync is not None:
        _emit_report(_reported_decision(fresh, sync).as_dict(), fresh)
        return 0
    if _held_by_cold_reading(fresh, "proof"):
        return 0
    prepare_use_evidence(fresh, transport, effective_rules)
    if fresh.pr is not None and (fresh.version_obligation or {}).get("declaration") is not None:
        endpoint = f"repos/{fresh.repo}/pulls/{fresh.pr['number']}"
        _verify_version_identity(transport, fresh, _dict(transport.get(endpoint), endpoint))
        _verify_policy_snapshot(root, fresh.repo, use_rules_path, snapshot)
    composed = compose_proof(fresh, effective_rules)
    head = str(composed["identity"]["head"])
    pull_number = int(composed["identity"]["pull_request"])
    if fresh.pr is None:
        raise WorkError("proof requires one implementing pull request")
    expected_pull = _pull_coordinates(fresh.pr)
    pull_endpoint = f"repos/{fresh.repo}/pulls/{pull_number}"
    before = _dict(transport.get(pull_endpoint), pull_endpoint)
    _verify_version_identity(transport, fresh, before)
    if _pull_coordinates(before) != expected_pull:
        raise WorkError(
            "pull-request head or base changed before proof publication; recompose and retry"
        )
    _verify_floor_identity(transport, fresh, before)
    before_state = replace(fresh, pr=before, synchronization=_collect_synchronization(transport, before))
    sync = _synchronization_decision(before_state)
    if sync is not None:
        _emit_report(_reported_decision(before_state, sync).as_dict(), before_state)
        return 0
    refusal = _reach_refusal(before_state, "proof")
    if refusal is not None:
        _emit_report(_reported_decision(before_state, refusal).as_dict(), before_state)
        return 0
    body = proof_document.document(composed, floor_context=floor_evaluation(fresh))
    _verify_policy_snapshot(root, fresh.repo, use_rules_path, snapshot)
    if (fresh.version_obligation or {}).get("declaration") is not None:
        _verify_version_identity(transport, fresh, _dict(transport.get(pull_endpoint), pull_endpoint))
    publication = _publish_proof_comment(transport, fresh, body, head)
    after = _dict(transport.get(pull_endpoint), pull_endpoint)
    _verify_version_identity(transport, fresh, after,
        performed=f"proof comment {publication.get('url') or publication.get('id')} was published and is preserved")
    if _pull_coordinates(after) != expected_pull:
        raise WorkError(
            "pull-request head or base changed during proof publication; the posted document is "
            "preserved for the older identity and completion is not current"
        )
    _verify_floor_identity(transport, fresh, after)
    _verify_policy_snapshot(
        root, fresh.repo, use_rules_path, snapshot, posted=True
    )
    after_state = replace(fresh, pr=after, synchronization=_collect_synchronization(transport, after))
    sync = _synchronization_decision(after_state)
    if sync is not None:
        _emit_report({**_reported_decision(after_state, sync).as_dict(), "comment": publication}, after_state)
        return 0
    reruns = _rerun_gate_evaluations(transport, fresh, head)
    _emit_report({
        "schema_version": 1, "work": f"{fresh.repo}#{fresh.issue_number}",
        "producer_version": records.producer_version(), "stage": "proof",
        "status": "holder-owned", "head": head, "comment": publication,
        "gate_reruns": reruns,
    }, fresh)
    return 0


def _ready_evidence_error(state: WorkState, rules: dict[str, object]) -> str | None:
    if state.pr is None:
        return "ready-reviewers requires one implementing pull request"
    head = _head_sha(state)
    if head is None:
        return "ready-reviewers requires a full pull-request head revision"
    if not floor_evaluation(state)["satisfied"]:
        return "ready-reviewers requires a current-head floor and no failed or pending floor run"
    return None


def _execute_ready_reviewers(transport: GitHubREST, state: WorkState,
                             rules: dict[str, object], dispatch_path: Path | None,
                             tree_metadata: Path | None) -> int:
    if dispatch_path is not None or tree_metadata is not None:
        raise WorkError("run ready-reviewers accepts no dispatch or consumer tree")
    source = str(state.readiness_policy[0]) if state.readiness_policy else "selected change-proof policy"
    _evaluate_raw_output(state, rules, source)
    state.version_obligation = _assess_version(state, rules, source, transport,
        policy_bytes=state.readiness_policy[1] if state.readiness_policy else None)
    refusal = _version_obligation_refusal(state, "ready-reviewers") or _raw_output_refusal(state, "ready-reviewers")
    if refusal is not None:
        _emit_report(_reported_decision(state, refusal).as_dict(), state)
        return 0
    error = _ready_evidence_error(state, rules)
    if error is not None:
        raise WorkError(error)
    assert state.pr is not None
    validated_head = _head_sha(state)
    assert validated_head is not None
    number = int(state.pr["number"])
    endpoint = f"repos/{state.repo}/pulls/{number}"
    live_pr = _dict(transport.get(endpoint), endpoint)
    _verify_version_identity(transport, state, live_pr)
    if _pull_coordinates(live_pr) != _pull_coordinates(state.pr):
        raise WorkError("pull-request head or base changed before ready evidence validation")
    _verify_floor_identity(transport, state, live_pr)
    live = replace(state, pr=live_pr, synchronization=_collect_synchronization(transport, live_pr))
    sync = _synchronization_decision(live)
    if sync is not None:
        _emit_report(_reported_decision(live, sync).as_dict(), state)
        return 0
    label = state.config.reviewer_label
    label_applied = False
    issue_endpoint = f"repos/{state.repo}/issues/{number}"
    issue_record = _dict(transport.get(issue_endpoint), issue_endpoint)
    labels = {
        str(item.get("name")) for item in issue_record.get("labels", [])
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    }
    # The inventory belongs to the validated head. Recheck it after all reads
    # that precede the first readiness effect, including policy-byte stability.
    before_effect = _dict(transport.get(endpoint), endpoint)
    _verify_version_identity(transport, state, before_effect)
    if _pull_coordinates(before_effect) != _pull_coordinates(state.pr):
        raise WorkError("pull-request head or base changed before ready effects; recollect and retry")
    _verify_floor_identity(transport, state, before_effect)
    refusal = _reach_refusal(state, "ready-reviewers")
    if refusal is not None:
        _emit_report(_reported_decision(state, refusal).as_dict(), state)
        return 0
    if state.readiness_policy is not None:
        path, content = state.readiness_policy
        try:
            unchanged = path.read_bytes() == content
        except OSError:
            unchanged = False
        if not unchanged:
            if (state.version_obligation or {}).get("declaration") is not None:
                state.version_obligation = _version_unknown(dict(state.version_obligation),
                    "Selected policy bytes changed before ready effects")
            state.raw_output = raw_output.report(
                "unverifiable", "Selected policy bytes changed or became unreadable; recollect and retry.", str(path))
            retry = Decision("ready-reviewers", False, None, "readiness-policy-changed",
                             "Selected policy changed before ready effects; recollect and retry ready-reviewers.",
                             status="holder-owned")
            _emit_report(_reported_decision(state, retry).as_dict(), state)
            return 0
    # Reach and policy reads can outlive the earlier basis check.
    if (state.version_obligation or {}).get("declaration") is not None:
        _verify_version_identity(transport, state, _dict(transport.get(endpoint), endpoint))
    if label is not None and label not in labels:
        _transport_mutation(
            transport, "post", f"{issue_endpoint}/labels", {"labels": [label]}
        )
        label_applied = True
    verified_issue = _dict(transport.get(issue_endpoint), issue_endpoint)
    verified_labels = {
        str(item.get("name")) for item in verified_issue.get("labels", [])
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    }
    if label is not None and label not in verified_labels:
        raise WorkError("reviewer label write returned without the configured label being present")
    pull_endpoint = f"repos/{state.repo}/pulls/{number}"
    current_pull = _dict(transport.get(pull_endpoint), pull_endpoint)
    _verify_version_identity(transport, state, current_pull,
        performed="reviewer label was applied; ready transition is unconfirmed" if label_applied else "")
    current_head = current_pull.get("head")
    current_sha = current_head.get("sha") if isinstance(current_head, dict) else None
    if current_sha != validated_head:
        raise WorkError(
            "pull-request head changed after ready evidence validation; "
            "retry ready-reviewers on the new head"
        )
    _verify_floor_identity(transport, state, current_pull)
    ready_changed = False
    if bool(state.pr.get("draft")):
        if state.readiness_policy is not None:
            path, content = state.readiness_policy
            try:
                unchanged = path.read_bytes() == content
            except OSError:
                unchanged = False
            if not unchanged:
                if (state.version_obligation or {}).get("declaration") is not None:
                    state.version_obligation = _version_unknown(dict(state.version_obligation),
                        "Selected policy bytes changed before ready transition")
                state.raw_output = raw_output.report(
                    "unverifiable", "Selected policy changed before ready transition; recollect and retry.", str(path))
                raise WorkError("selected policy changed before ready transition; recollect and retry")
        node_id = state.pr.get("node_id")
        if not isinstance(node_id, str) or not node_id:
            detail = " after applying the reviewer label" if label_applied else ""
            raise WorkError(f"pull request has no GraphQL node identity{detail}")
        query = (
            "mutation($id:ID!){markPullRequestReadyForReview(input:{pullRequestId:$id})"
            "{pullRequest{isDraft}}}"
        )
        if (state.version_obligation or {}).get("declaration") is not None:
            _verify_version_identity(transport, state, _dict(transport.get(pull_endpoint), pull_endpoint),
                performed="reviewer label was applied; ready transition is unconfirmed" if label_applied else "")
        _transport_mutation(transport, "graphql", query, {"id": node_id})
        ready_changed = True
    verified_pull = _dict(transport.get(pull_endpoint), pull_endpoint)
    _verify_version_identity(transport, state, verified_pull,
        performed="ready transition was requested; completion is unconfirmed" if ready_changed else
                  "reviewer label was applied; completion is unconfirmed" if label_applied else "")
    verified_head = verified_pull.get("head")
    verified_sha = verified_head.get("sha") if isinstance(verified_head, dict) else None
    if verified_sha != validated_head:
        raise WorkError(
            "pull-request head changed during the ready transition; "
            "readiness is not confirmed for the validated head"
        )
    _verify_floor_identity(transport, state, verified_pull)
    if bool(verified_pull.get("draft")):
        detail = " reviewer label is present;" if label is not None else ""
        raise WorkError(f"ready transition could not be confirmed;{detail} retry ready-reviewers")
    _emit_report({
        "schema_version": 1, "work": f"{state.repo}#{state.issue_number}",
        "producer_version": records.producer_version(), "stage": "ready-reviewers",
        "status": "holder-owned", "pull_request": number,
        "reviewer_label": label, "label_applied": label_applied,
        "ready_changed": ready_changed, "ready": True,
    }, state)
    return 0


def _recipient_run(command, *, timeout, cleanup_deadline, on_tick=None):
    return run_inherited_process(command, cwd=Path.cwd(), timeout=timeout,
                                 cleanup_deadline=cleanup_deadline, on_tick=on_tick)


def _refused_at_cap(notice):
    try:
        return json.loads(Path(notice).read_text(encoding="utf-8")).get("refused_at_cap") is True
    except (OSError, ValueError, AttributeError):
        return False


def _window_follower(notice, deadline):
    """Follow the launcher's window through its notice, so the wait ends by its recipient's end."""
    # Design: lib/DESIGN.md#a-runs-window-and-the-entrances-cap
    seen = [None]

    def tick():
        # The notice is compared by its content: two writes within the clock's resolution keep one time.
        try:
            content = notice.read_bytes()
        except OSError:
            content = None
        if content is None or content == seen[0]:
            return None  # The wait keeps its bound until the launcher's window changes.
        seen[0] = content
        opened = lifecycle.read_launch_notice(notice)
        if opened is None:
            deadline.withdraw_window()
        elif opened is not ...:
            deadline.open_window(opened)
        return deadline.wait_end, deadline.end - deadline.reserve / 8
    return tick


# The open stage's launch-preparation timer, which the handoff to a launcher stops, and its store.
_PREPARATION: ContextVar[tuple[ExitStack, Path | None] | None] = ContextVar(
    "tradecraft_work_preparation", default=None)
# Where the scope keeps the launch's split once the launcher returns.
_LAUNCHED_SPLIT = ("work", "launched-split")


def _reported_split():
    """The split a report prints: to the recipient's spawn after a launch, else to this report."""
    # Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    opened = preflight.current()
    if opened is None:
        return None
    return opened.memo.get(_LAUNCHED_SPLIT) or opened.snapshot("report")


def _launched_split(command, store, launched_after):
    """This launch's split to its recipient's spawn, read from the bundle its launcher wrote.

    Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    """
    def argument(name):
        return command[command.index(name) + 1] if name in command[:-1] else None
    work_value, stage, output = argument("--work"), argument("--stage"), argument("--output")
    if not work_value or not stage:
        return None
    # A launcher writes its bundle beside the output it was given, else in the default store.
    where = (Path(output).parent if output else
             Path(store) if store is not None else records.default_record_root().expanduser().resolve())
    # Only a bundle launched after this call can be this launch's own.
    for _order, run_path, request, run in lifecycle.launch_bundles(where, work_value, {stage}, after=launched_after):
        split = request.get("preflight")
        if not isinstance(split, dict) or split.get("until") != "request-record":
            continue
        _note_cap_outcome(cap_declaration.bundle_outcome(run), bundle=run_path)
        attempts = run.get("attempts")
        for attempt in attempts if isinstance(attempts, list) else []:
            # Only an attempt that spawned, or whose spawn is unresolved, names the spawn line.
            if (isinstance(attempt, dict) and attempt.get("pre_spawn_seconds") is not None
                    and attempt.get("launched") is not False):
                return preflight.combine(split, attempt["pre_spawn_seconds"], attempt.get("pre_spawn_parts"))
        # No recipient was spawned: the split ends at the request record.
        return split
    return None


def _note_launched_split(command, store, launched_after):
    opened = preflight.current()
    if opened is None:
        return
    try:
        split = _launched_split(command, store, launched_after)
    except (AttributeError, OSError, TypeError, ValueError):
        split = None  # An old or unreadable bundle leaves the report's own split.
    if split is None:
        opened.memo.pop(_LAUNCHED_SPLIT, None)
    else:
        opened.memo[_LAUNCHED_SPLIT] = split


def _invoke_recipient(command, deadline, runner=None):
    deadline.remaining()
    preparation, store = _PREPARATION.get() or (None, None)
    if preparation is not None:
        preparation.close()  # The handoff ends the entrance's launch preparation.
    # The launcher counts the same cap from the same call.
    if deadline.cap_declared and "--preflight-cap-seconds" not in command:
        command.extend(("--preflight-cap-seconds", repr(deadline.cap),
                        "--preflight-cap-reason", deadline.cap_reason))
    if "--invocation-started-monotonic" not in command:
        command.extend(("--invocation-started-monotonic", str(deadline.started)))
    # Let the child spend its recording reserve, then stop a stuck launcher
    # with time still left for the entrance's own containment and return.
    wait_end = deadline.wait_end
    with tempfile.TemporaryDirectory(prefix="tradecraft-preflight-") as temporary:
        # The launcher continues this run's split from the entrance's handoff.
        handoff = Path(temporary) / "preflight.json"
        if "--preflight-input" not in command and preflight.write_handoff(handoff):
            command.extend(("--preflight-input", str(handoff)))
        notice = Path(temporary) / "launch-notice.json"
        if "--launch-notice" not in command:
            command.extend(("--launch-notice", str(notice)))
        launched_after = datetime.now(timezone.utc).isoformat()
        try:
            return (runner or _recipient_run)(command, timeout=max(0, wait_end - time.monotonic()),
                                  cleanup_deadline=deadline.end - deadline.reserve / 8,
                                  on_tick=_window_follower(notice, deadline)).returncode
        except subprocess.TimeoutExpired:
            raise WorkError("launcher exceeded its bounded recording allowance; retained bundle may be unfinished") from None
        finally:
            # The launcher wrote its bundle; the run's store index reads what changed.
            preflight.refresh()
            _note_launched_split(command, store, launched_after)
            if _refused_at_cap(notice):
                _CAP_OUTCOME.set(_kept_outcome("the launcher refused at the entrance's cap",
                                               {"outcome": "refused-at-cap"}))


def _seat_returned(decision, command, deadline):
    code = _invoke_recipient(command, deadline)
    if preflight.current() is not None:
        # A seat's stage prints no report of its own after the return; this line carries its split.
        _emit_report({"stage": decision.stage, "recipient_returned": True}, flush=True)
    return code


def _open_stage_work_window():
    """A stage that launches nobody: its own work begins, and its limit is counted from here."""
    # Everything before this point is reading and deciding, so a refusal here changed nothing.
    deadline = lifecycle.current_deadline()
    if deadline is not None:
        deadline.require_cap()
        deadline.open_window()


def _release_holder_close(state):
    manual = (
        "Holder close is still owed by hand: python <plugin-root>/lib/change_cost.py "
        f"holder-close --repo {state.repo} --issue {state.issue_number} --vendor VENDOR "
        "with --tokens-file FILE or --unknown-reason TEXT; include its row in the release report."
    )
    if not os.environ.get("CLAUDE_CODE_SESSION_ID", "").strip():
        return {"status": "manual-owed", "recorded": False, "instruction": manual}
    destination = change_cost.default_holder_usage(state.repo, state.issue_number)
    try:
        row = change_cost.holder_close(state.repo, state.issue_number, "claude", None,
                                       None, None, destination)
    except (OSError, ValueError, change_cost.CostError, holder_transcript.TranscriptError) as exc:
        command = [sys.executable, str(Path(change_cost.__file__).resolve()), "holder-close",
                   "--repo", state.repo, "--issue", str(state.issue_number), "--vendor", "claude",
                   "--unknown-reason", f"Automatic transcript close could not be recorded: {exc}"]
        return {"status": "not-recorded", "recorded": False, "reason": str(exc),
                "manual_close_command": command,
                "instruction": manual + " The manual_close_command records this failure explicitly even if the session boundary cannot be registered."}
    holder = row["holder"]
    return {"status": holder["status"], "recorded": True, "close_id": row["dispatch"]["id"],
            "destination": str(destination), "journal": holder.get("journal"),
            "session_id": holder.get("session_id"), "window": holder.get("window"),
            "source": row.get("raw_source"), "projects_root": holder["projects_root"],
            "projects_root_source": holder["projects_root_source"],
            "unknown_reason": row.get("tokens_unknown_reason"), "gaps": holder.get("gaps", []),
            "recovered_closes": holder.get("recovered_closes", []),
            "materialization_error": row.get("materialization_error"),
            "instruction": "Include this recorded holder-close row and any recovered earlier close in the release report."}


def execute_stage(state, decision, *args, **kwargs):
    # Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    # From the decision to the handoff the entrance's time is launch preparation.
    with ExitStack() as preparation:
        preparation.enter_context(preflight.part("launch_preparation"))
        token = _PREPARATION.set((preparation, getattr(state, "record_root", None)))
        try:
            return _prepared_stage(state, decision, *args, **kwargs)
        finally:
            _PREPARATION.reset(token)


def _prepared_stage(state, decision, *args, **kwargs):
    if decision.stage == "artifact":
        with artifact_tree.isolated_git_environment():
            try:
                return _execute_stage(state, decision, *args, **kwargs)
            except artifact_tree.ArtifactTreeError as exc:
                refusal = replace(decision, dispatch=False, continuity=None, status="holder-owned",
                                  reason="artifact-copy-unproved", detail=str(exc))
                _emit_report(_reported_decision(state, refusal).as_dict(), state)
                return 0
    return _execute_stage(state, decision, *args, **kwargs)


@contextmanager
def _stage_root(state, decision, root, instalment, holder, source):
    if decision.stage != "artifact":
        yield _dispatch_root(state, decision, root, instalment, holder), None
        return
    store = (state.record_root or records.default_record_root()).expanduser().resolve()
    output = store / ("artifact-" + uuid.uuid4().hex) / "result.md"
    forbidden = [Path(row["root"]) for row in read_registry().get("worktrees", [])
                 if isinstance(row, dict) and isinstance(row.get("root"), str)]
    copy_source = _artifact_copy_source(state, source)
    try:
        with artifact_tree.checkout(root, output, work=f"{state.repo}#{state.issue_number}",
                instalment=instalment, holder_session_id=holder, predecessor=copy_source,
                forbidden=forbidden) as (copy, invoked, record):
            yield (Path(copy["root"]), None, False), (copy, invoked, record, output)
    finally:
        # The copy's disposal ran a child that may have changed the store.
        preflight.refresh()


def _artifact_copy_source(state, source):
    if source is not None:
        latest = work_recovery.latest_stopped(state, "artifact")
        if latest is not None:
            predecessor = work_recovery.handover_predecessor(state, latest)
            if predecessor is not None and predecessor[1] == source.path:
                # Native-session recovery selects the predecessor's identity;
                # the interrupted replacement still owns its retained copy.
                return ResumeSource(*latest, source.session)
    return source


def _execute_stage(state: WorkState, decision: Decision, root: Path, instalment: str | None,
                  holder_session_id: str | None = None, *, dispatch_path: Path | None = None,
                  draft_comment: str | None = None,
                  tree_metadata: Path | None = None,
                  timeout_seconds: float | None = None,
                  transport: GitHubREST | None = None,
                  claude_path: Path | None = None,
                  codex_path: Path | None = None,
                  handover_recovery_session: str | None = None,
                  budget_override_reason: str | None = None,
                  restart_unresolved_reason: str | None = None,
                  rules: dict[str, object] | None = None,
                  use_rules_path: Path | None = None,
                  floor_command: str | None = None,
                  github_write_grants: list[dict[str, object]] | None = None) -> int:
    if state.raw_output is None and rules is not None:
        _evaluate_raw_output(state, rules, str(use_rules_path or "selected change-proof policy"))
    if state.validated_markers is None:
        validate_marker_claims(state)
    refusal = _launch_account_refusal(state, decision.stage)
    if refusal is not None:
        _emit_report(_reported_decision(state, refusal).as_dict(), state)
        return 0
    if draft_comment is not None and decision.stage != "cold-seat":
        raise WorkError("--draft-comment applies only to cold-seat")
    if decision.stage == "cold-seat" and dispatch_path is None:
        draft = state.artifact_phase.latest_draft
        if draft is None or not draft.source_id or POSITIVE_INTEGER.fullmatch(draft.source_id) is None:
            raise WorkError("cold-seat requires the current term's latest lawful draft comment id")
        if draft_comment is not None and draft_comment != draft.source_id:
            raise WorkError("--draft-comment must name the current term's latest lawful draft")
        if draft.attributes.get("author") == "holder":
            _plan_producer_vendor(state, draft, in_run=True)  # its refusals come before any tree is built
    source_problem = (None if decision.stage == "artifact" and dispatch_path is not None else
                      _artifact_source_problem(state, decision.stage))
    if source_problem:
        refusal = replace(decision, dispatch=False, continuity=None, status="refused",
                          reason="artifact-source-unusable", detail=source_problem)
        _emit_report(_reported_decision(state, refusal).as_dict(), state)
        return 0
    if decision.stage == "catch-up":
        refused = _version_refusal(state, replace(decision, continuity=None), None)
        if refused is not None:
            _emit_report(_reported_decision(state, refused).as_dict(), state)
            return 0
        if dispatch_path is not None or tree_metadata is not None or claude_path is not None or codex_path is not None:
            raise WorkError("run catch-up accepts no dispatch, tree or recipient executable")
        if transport is None or rules is None:
            raise WorkError("run catch-up requires the entrance GitHub and policy context")
        builder = builder_mode()
        if builder is not None:
            if holder_session_id:
                raise WorkError("a builder's catch-up takes its holder session from its own launch; "
                                "give no --holder-session-id")
            holder_session_id = _holding_launch_holder_session(builder)
        _open_stage_work_window()
        return _execute_catch_up(transport, state, root, instalment, holder_session_id, rules)
    if decision.stage == "cold-reader":
        return _execute_cold_reader(state, decision, dispatch_path=dispatch_path,
                                    tree_metadata=tree_metadata, timeout_seconds=timeout_seconds,
                                    claude_path=claude_path, codex_path=codex_path, transport=transport,
                                    rules=rules)
    if decision.stage in {"floor", "use", "review-disposition", "proof", "ready-reviewers"}:
        sync = _synchronization_decision(state)
        if sync is not None:
            _emit_report(_reported_decision(state, sync).as_dict(), state)
            return 0
    if decision.stage == "floor" and dispatch_path is None and (
            not isinstance(floor_command, str) or not floor_command.strip() or "\x00" in floor_command):
        refusal = replace(decision, dispatch=False, continuity=None, status="holder-owned",
                          reason="floor-command-missing",
                          detail="Supply --floor-command with the exact repository command.")
        _emit_report(_reported_decision(state, refusal).as_dict(), state)
        return 0
    effective_timeout = (
        timeout_seconds if timeout_seconds is not None else
        DEFAULT_BUILD_TIMEOUT_SECONDS if decision.stage == "build" else
        DEFAULT_STAGE_TIMEOUT_SECONDS
    )
    if not math.isfinite(effective_timeout) or effective_timeout <= 0:
        raise WorkError("--timeout-seconds must be finite and positive")
    if budget_override_reason is not None and (decision.stage != "build" or not budget_override_reason.strip()):
        raise WorkError("budget override requires a build stage and nonempty reason")
    timeout_argument = f"{effective_timeout:g}"
    deadline = lifecycle.current_deadline() or lifecycle.stage_deadline(decision.stage, effective_timeout)
    merged_fresh_build = (decision.stage == "build" and decision.continuity == "fresh"
                          and state.merged_pr is not None)
    recovery_info = None
    restart_source = None
    if restart_unresolved_reason is not None:
        restart_source = work_recovery.latest_stopped(state, decision.stage, explicit_restart=True)
        if (not restart_unresolved_reason.strip() or restart_source is None
                or not work_recovery.restartable(restart_source[2], restart_source[3])):
            raise WorkError("restart requires a dead completed fresh failure with no reported session and a nonempty reason")
        work_recovery.validate_target(state, decision.stage, restart_source[2], restart_source[1], restart=True)
        if decision.stage == "artifact":
            prior_copy = artifact_tree.provenance(restart_source[2], restart_source[1])
            if prior_copy and Path(prior_copy["root"]).exists():
                print("artifact-copy: " + json.dumps({"state": "restart_residue",
                    "remaining_path": prior_copy["root"], "bundle": restart_source[1],
                    "reason": "explicit restart uses a fresh copy; stopped copy is not reused"}, ensure_ascii=True), flush=True)
        decision = replace(decision, continuity="fresh")
    if restart_source is None and decision.stage in RESUME_SOURCE_STAGES:
        try:
            stopped = work_recovery.latest_stopped(state, decision.stage)
            if stopped is not None and (decision.stage != "artifact"
                                        or _later_than_revision_draft(state, stopped[0], stopped[3])) and (
                    not merged_fresh_build or stopped[2].get("lineage_pull_request") is None):
                decision = replace(decision, continuity="resume")
                merged_fresh_build = False
        except (WorkError, OSError, ValueError) as exc:
            if not merged_fresh_build:
                refusal = Decision(decision.stage, False, None, f"resume-bundle-invalid-for-{decision.stage}",
                                   f"{exc}; {decision.detail}" if decision.detail else str(exc), status="refused")
                _emit_report(_reported_decision(state, refusal).as_dict(), state)
                return 0
    implementer_role = "artifact_author" if decision.stage == "artifact" else "implementer"
    selected_vendor = "codex"
    vendor_source = ""
    role_overridden = False
    machine_vendor: str | None = None
    machine_source = ""
    handover = False
    for vendor, path in (("claude", claude_path), ("codex", codex_path)):
        if path is not None:
            _runtime_argument(vendor, path)
    resume_source: ResumeSource | None = None
    if decision.continuity == "resume":
        record_root = state.record_root or records.default_record_root().expanduser().resolve()
        try:
            resume_source = _resume_source(
                f"{state.repo}#{state.issue_number}", decision.stage, record_root,
                completed_after=(_affirmed_review(state)[0].timestamp
                                 if decision.stage == "artifact" and _affirmed_review(state)[0] else None), state=state,
            )
            stopped_source = work_recovery.stopped_source(state, decision.stage)
            if stopped_source is not None and (
                    decision.stage != "artifact"
                    or _later_than_revision_draft(state, stopped_source.completed, stopped_source.run)):
                resume_source = stopped_source
                recovery_info = work_recovery.info(state, stopped_source)
        except WorkError as exc:
            refused = _reported_decision(state, Decision(
                decision.stage, False, None,
                f"resume-bundle-invalid-for-{decision.stage}", str(exc), status="refused",
            ))
            _emit_report(refused.as_dict(), state)
            return 0
    refused = _version_refusal(state, decision, resume_source)
    if refused is not None:
        _emit_report(_reported_decision(state, refused).as_dict(), state)
        return 0
    if decision.dispatch and decision.stage in {"artifact", "build", "floor", "review-disposition"}:
        found = records.producer_version()
        if (_version_key(found) or ()) < (_version_key(VENDOR_IMPLEMENTER_VERSION) or ()):
            refused = _reported_decision(state, Decision(
                decision.stage, False, None, f"unsafe-running-version-for-{decision.stage}",
                f"stage={decision.stage}; found={found}; required={VENDOR_IMPLEMENTER_VERSION}; "
                "mechanism=vendor-aware implementer launch", status="refused",
            ))
            _emit_report(refused.as_dict(), state)
            return 0
        (selected_vendor, vendor_source, role_overridden,
         machine_vendor, machine_source) = _implementer_vendor(state, implementer_role)
        pinned_vendor = None
        if resume_source is not None:
            requested = resume_source.request.get("requested")
            pinned_vendor = requested.get("vendor") if isinstance(requested, dict) else None
        elif decision.continuity == "resume" and decision.stage != "artifact":
            markers = [m for m in state.issue_markers if m.name == "builder-session"]
            if markers:
                pinned_vendor = markers[-1].attributes.get("vendor")
                if pinned_vendor is None:
                    raise WorkError(
                        "builder-session marker has no proving bundle or vendor; "
                        "post an authorized vendor-qualified marker from the original runtime record"
                    )
        if pinned_vendor == "claude":
            if role_overridden and selected_vendor != "claude":
                raise WorkError("model override conflicts with pinned Claude implementer session")
            selected_vendor = "claude"
            vendor_source = f"pinned Claude session from {resume_source.path if resume_source else 'builder-session marker'}"
        elif pinned_vendor == "codex" and selected_vendor == "claude":
            if resume_source is None:
                raise WorkError(
                    "Codex-to-Claude handover requires the predecessor dispatch bundle; "
                    "a vendor-qualified marker alone does not carry its record"
                )
        elif pinned_vendor and pinned_vendor != selected_vendor:
            raise WorkError(f"selected {selected_vendor} conflicts with pinned {pinned_vendor} session")
    if decision.stage == "proof":
        if transport is None or rules is None or use_rules_path is None:
            raise WorkError("run proof requires the entrance GitHub and policy context")
        _open_stage_work_window()
        return _execute_proof(
            transport, state, root, rules, use_rules_path, dispatch_path, tree_metadata
        )
    if decision.stage == "ready-reviewers":
        if transport is None or rules is None:
            raise WorkError("run ready-reviewers requires the entrance GitHub and policy context")
        _open_stage_work_window()
        return _execute_ready_reviewers(
            transport, state, rules, dispatch_path, tree_metadata
        )
    if decision.stage == "release-report":
        if dispatch_path is not None:
            raise WorkError("run release-report refuses --dispatch because it launches nobody")
        report = _reported_decision(state, replace(
            decision, dispatch=False, continuity=None, status="holder-owned",
            detail=(decision.detail or
                    "Write and deliver the release report from the completed evidence; launch nobody."),
        ))
        _open_stage_work_window()
        current_head = _head_sha(state)
        fresh_sync = state
        if (transport is not None and state.pr is not None
                and isinstance(state.pr.get("number"), int)):
            endpoint = f"repos/{state.repo}/pulls/{int(state.pr['number'])}"
            current_pr = _dict(transport.get(endpoint), endpoint)
            live = _pull_coordinates(current_pr)
            if live != _pull_coordinates(state.pr):
                raise WorkError(
                    "pull-request head or base changed before release reporting; "
                    "reread and retry"
                )
            current_head = str(live["head"])
            fresh_sync = replace(state, pr=current_pr,
                                 synchronization=_collect_synchronization(transport, current_pr))
            sync = _synchronization_decision(fresh_sync)
            if sync is not None:
                _emit_report({**_reported_decision(fresh_sync, sync).as_dict(),
                                  "required_gate": _release_gate_status(state, current_head)}, state)
                return 0
        required_gate = _release_gate_status(state, current_head)
        merge_verdict = _merge_readiness(
            replace(state, synchronization=fresh_sync.synchronization), current_head, required_gate,
        )
        refusal = _reach_refusal(state, "release-report")
        if refusal is not None:
            _emit_report(_reported_decision(state, refusal).as_dict(), state)
            return 0
        terms = _governing_terms_decision(state)
        if terms is not None:
            refusal = replace(terms, dispatch=False, status="holder-owned")
            _emit_report({**_reported_decision(state, refusal).as_dict(),
                          "required_gate": required_gate}, state)
            return 0
        if (fresh_sync.synchronization or {}).get("merge_state") == "draft":
            _brief, lane_pair = _affirmed_review(state)
            draft = Decision("ready-reviewers", False, None, "floor-complete-pr-draft",
                             _draft_ready_detail(lane_pair == ("ordinary", "mechanical")))
            _emit_report({**_reported_decision(fresh_sync, draft).as_dict(),
                          "required_gate": required_gate}, state)
            return 0
        if _held_by_cold_reading(state, "release-report"):
            return 0
        verdict = required_gate["verdict"]
        head = required_gate["head"] or "unknown-current-head"
        if verdict == "green":
            path_departures = {
                "restate": False,
                "instruction": (
                    "The required gate is green at this head; no gate-bypass "
                    "restatement is required."
                ),
            }
        elif verdict == "none":
            path_departures = {
                "restate": False,
                "instruction": "No required gate; no gate-bypass restatement is required.",
            }
        elif verdict == "unidentified" and not required_gate["requirement_known"]:
            path_departures = {
                "restate": True,
                "instruction": (
                    f"Restate the **Path departures:** paragraph at head {head}, recording "
                    "that the base-branch rules could not identify whether a gate was required "
                    f"and why ({required_gate['reason']}). Do not claim that a particular "
                    "required gate was bypassed; merging remains the owner's decision."
                ),
            }
        elif verdict == "unidentified":
            path_departures = {
                "restate": True,
                "instruction": (
                    f"Restate the **Path departures:** paragraph at head {head}, recording "
                    f"the unverified required-gate departure and why ({required_gate['reason']}). "
                    "Merging remains the owner's decision."
                ),
            }
        else:
            path_departures = {
                "restate": True,
                "instruction": (
                    f"Restate the **Path departures:** paragraph at head {head}, "
                    f"recording the required gate bypass ({verdict}) and its reason. "
                    "This records the bypass and does not forbid it; merging remains "
                    "the owner's decision."
                ),
            }
        payload = report.as_dict()
        threads, ignored = _undisposed_threads(state)
        bodies = _body_findings(state)
        payload["review_dispositions"] = {
            "complete": not (threads or bodies.missing_findings or bodies.missing_reviews),
            "unanswered_threads": threads,
            "unanswered_body_findings": [
                {"reviewer": item.reviewer, "identity": item.identity,
                 "sources": [review_findings.review_url(state.repo, state.pr["number"], source)
                             for source in item.sources]}
                for item in bodies.missing_findings
            ],
            "unanswered_unidentified_reviews": [
                review_findings.review_url(state.repo, state.pr["number"], item.review)
                for item in bodies.missing_reviews
            ],
            "ignored_authors": sorted(set(ignored) | set(bodies.ignored_authors)),
        }
        if not payload["review_dispositions"]["complete"]:
            payload["detail"] = (
                "Connected-reviewer answers are incomplete; the gate verdict does not "
                "establish release readiness. Report the unanswered obligations: "
                + (",".join(str(identity) for identity in threads) + "; " if threads else "")
                + _body_disposition_detail(state, bodies)
            )
        if not merge_verdict["ready"]:
            # A report GitHub will not merge never says all evidence is complete.
            payload["reason"] = merge_verdict["reason"]
            payload["detail"] = (
                str(merge_verdict["detail"]) + " " + payload["detail"]
                if not payload["review_dispositions"]["complete"]
                else merge_verdict["detail"]
            )
        elif merge_verdict["detail"] and str(merge_verdict["detail"]) not in str(payload["detail"]):
            payload["detail"] = str(payload["detail"]) + " " + str(merge_verdict["detail"])
        payload.update({
            "merge_verdict": merge_verdict,
            "required_gate": required_gate,
            "path_departures": path_departures,
            "holder_close": _release_holder_close(state),
            "cold_readings": _cold_reading_measures(state),
            "declared_caps": declared_caps(f"{state.repo}#{state.issue_number}", state.record_root),
            "reviewers_read": _reviewers_read_report(state, transport, rules),
        })
        if _route(state)["name"] == "builder":
            # The comparison names the order each of its changes ran under, read from what happened to it.
            payload["builder_route"] = _builder_route_report(
                state, rules, order=reviewers_read.order_of(payload["reviewers_read"]))
        _emit_report(payload, state)
        return 0
    if decision.stage == "use" and decision.dispatch:
        launch_plan = _launch_plan(state, decision, resolve_comparison=False)
        if dispatch_path is None or tree_metadata is None:
            refused_use = _reported_decision(state, Decision(
                "use", False, None, "use-requires-holder-job-and-tree",
                "run use requires --dispatch and --tree-metadata", status="refused",
            ))
            _emit_report(refused_use.as_dict(), state)
            return 0
        try:
            claim = recipient_tree.load_consumer_tree_metadata(
                tree_metadata, work=f"{state.repo}#{state.issue_number}"
            )
            if claim.get("registration_used", True):
                resolved = resolve_implementation_root(
                    root, state.repo, state.issue_number, instalment
                )
                if resolved is None:
                    raise WorkError(
                        f"no active implementation registration matches {state.repo}#{state.issue_number}"
                    )
                source_root, _branch, _migrated = resolved
            else:
                revision = claim.get("source_revision")
                if not isinstance(revision, str):
                    raise recipient_tree.RecipientTreeError(
                        "consumer-tree metadata lacks its source revision"
                    )
                source_root, _resolved_revision = _landed_revision_source(
                    transport or GitHubREST(), state.repo, root, revision,
                )
            consumer_root = recipient_tree.validate_consumer_tree(
                tree_metadata, work=f"{state.repo}#{state.issue_number}",
                source=source_root, records_home=_records_home(state), claim=claim,
            )
        except (WorkError, recipient_tree.RecipientTreeError) as exc:
            refused_use = _reported_decision(state, Decision(
                "use", False, None, "consumer-tree-unproved-for-use", str(exc), status="refused",
            ))
            _emit_report(refused_use.as_dict(), state)
            return 0
        dispatch = dispatch_path.expanduser().resolve()
        if _path_inside(dispatch, source_root):
            raise WorkError("use dispatch file must be outside the selected source root")
        if not dispatch.is_file() or not dispatch.read_bytes().strip():
            raise WorkError(f"use dispatch file is absent or empty: {dispatch}")
        here = Path(__file__).resolve().parent
        own_vendor, own_vendor_source = _producer_vendor(
            state, RESUME_SOURCE_STAGES["build"],
            revision=str(claim.get("source_revision")) if claim.get("source_revision") else None,
            source_root=source_root,
        )
        command = [
            sys.executable, str(here / "dispatch_seat.py"),
            "--dispatch", str(dispatch), "--root", str(consumer_root),
            # A consumer tree has no registration of its own. Design: lib/DESIGN.md#the-launchs-working-copies-and-branches
            "--comparison-holder-root", str(root),
            "--work", f"{state.repo}#{state.issue_number}", "--stage", "use",
            "--settings-source", "work entrance use-consumer route",
            "--settings-scope", "use-consumer", "--vendor", "claude", "--own-vendor", own_vendor,
            "--own-vendor-source", own_vendor_source,
            "--classification", "cold", "--requires", "execute",
            "--timeout-seconds", timeout_argument,
            *(["--same-vendor-reason", "owner-selected-claude-implementer"]
              if own_vendor == "claude" else []),
            *_seat_launch_arguments(
                state, "use-consumer", "cold",
                claude_path=claude_path, codex_path=codex_path,
                plan=launch_plan,
            ),
        ]
        launch_plan["fallback"] = {**launch_plan["vendors"][own_vendor],
            **dispatch_seat.fallback_plan("claude", own_vendor, "execute"),
            "comparison_vendor_source": own_vendor_source}
        setting_resolution.print_plan(launch_plan, label="work")
        return _seat_returned(decision, command, deadline)
    if decision.stage == "use" and decision.detail == USE_HOLDER_DETAIL:
        decision = _resolved_use_holder_decision(state, decision, root, instalment)
    if not decision.dispatch:
        _emit_report(_reported_decision(state, decision).as_dict(), state)
        return 0
    uses_implementer = decision.stage != "cold-seat"
    holder_identity = holder_session_id.strip() if holder_session_id else ""
    if uses_implementer and not holder_identity:
        refused = _holder_identity_decision(
            state, decision, f"holder-session-id-required-for-{decision.stage}"
        )
        _emit_report(_reported_decision(state, refused).as_dict(), state)
        return 0
    session = None
    if decision.continuity == "resume":
        session = (resume_source.session if resume_source is not None
                   else resume_session(state, decision.stage, state.record_root))
        if session is None:
            _emit_report(_reported_decision(
                state, _missing_resume_decision(state, decision)).as_dict(), state)
            return 0
        if holder_identity and session.casefold() == holder_identity.casefold():
            refused = _holder_identity_decision(
                state, decision, f"resume-session-identifies-holder-for-{decision.stage}"
            )
            _emit_report(_reported_decision(state, refused).as_dict(), state)
            return 0
    prepared_prompt: bytes | None = None
    version_instruction = ""
    prepared_dispatch: Path | None = None
    prompt_composition: dict[str, object] | None = None
    artifact_brief: Marker | None = None
    if uses_implementer:
        try:
            if decision.stage == "artifact":
                artifact_brief, _ = _affirmed_review(state)
                if artifact_brief is None:
                    raise WorkError("artifact dispatch requires an authorized affirmed brief")
            if dispatch_path is None:
                obligation = (_compose_merge_obligation(
                    state, decision, root, instalment, resume_source, transport, rules)
                    if decision.stage in {"build", "review-disposition"} and state.pr is not None else None)
                if decision.stage in {"build", "floor", "review-disposition"}:
                    version_instruction = _compose_version_instruction(
                        state, transport, rules, str(use_rules_path or "selected change-proof policy"), obligation)
                prepared_prompt = _stage_prompt(
                    state, decision, branch=BRANCH_PLACEHOLDER, floor_command=floor_command,
                    merge_obligation=obligation,
                    version_instruction=version_instruction, resumed=resume_source,
                    merge_script=_cloud_merge_script(state, decision.stage, selected_vendor, resume_source, session),
                    cloud=_cloud_practice(state, decision.stage, selected_vendor, resume_source, session) is not None,
                    grants=github_write_grants or (),
                )
                if decision.stage in {"build", "floor", "review-disposition"}:
                    prompt_composition = _prompt_composition(state)
            else:
                prepared_dispatch = dispatch_path.expanduser().resolve()
                if (not prepared_dispatch.is_file()
                        or not prepared_dispatch.read_bytes().strip()):
                    raise WorkError(
                        f"dispatch file is absent or empty: {prepared_dispatch}"
                    )
                if _dispatch_inside_registered_root(
                        prepared_dispatch, state.repo, state.issue_number, instalment):
                    raise WorkError(
                        "dispatch file must be outside the registered implementation root"
                    )
        except _LaunchRootError as exc:
            refused = _implementation_root_decision(state, decision, str(exc))
            _emit_report(_reported_decision(state, refused).as_dict(), state)
            return 0
        except WorkError as exc:
            if getattr(exc, "version_obligation", None) is not None:
                state.version_obligation = exc.version_obligation
            refused = _reported_decision(state, Decision(
                decision.stage, False, None,
                f"stage-input-invalid-for-{decision.stage}", str(exc), status="refused",
            ))
            _emit_report(refused.as_dict(), state)
            return 0
    try:
        launch_plan = _launch_plan(state, decision, root=root,
                                   recovery_session=handover_recovery_session)
    except _LaunchRootError as exc:
        refused = _implementation_root_decision(state, decision, str(exc))
        _emit_report(_reported_decision(state, refused).as_dict(), state)
        return 0
    if launch_plan is not None and launch_plan["status"] == "unresolved":
        raise WorkError(launch_plan["reason"])
    # Establish budget authority before registration or branch publication.
    prior_rows = _change_rows(state.repo, state.issue_number, instalment, active_only=True)
    budget_root = (None if merged_fresh_build else
                   Path(str(prior_rows[0]["root"])) if len(prior_rows) == 1 else
                   Path(resume_source.request["root"]) if resume_source and resume_source.request.get("root") else None)
    budget_branch = (prior_rows[0].get("branch") if len(prior_rows) == 1 else
                     resume_source.request.get("lineage_branch") if resume_source else None)
    account = lifecycle.runtime_account(work_recovery.launches(state, "build"),
                                       root=budget_root, branch=budget_branch) if budget_root else lifecycle.runtime_account([])
    # Design: lib/DESIGN.md#a-runs-window-and-the-entrances-cap
    # The recipient gets its whole limit (or ceiling), whatever the entrance spent before it.
    allocation = deadline.allotted
    if decision.stage == "build":
        try:
            allocation = lifecycle.allocation(account, allocation, override_reason=budget_override_reason)
        except ValueError as exc:
            refused = _reported_decision(state, Decision("build", False, "resume", "build-budget-holder-owned",
                json.dumps({"reason": str(exc), "account": account}, ensure_ascii=True), status="holder-owned"))
            _emit_report(refused.as_dict(), state)
            return 0
    deadline.remaining()  # The cap is checked before any registration, worktree or copy is made.
    with _stage_root(state, decision, root, instalment, holder_identity, resume_source) as (selected, artifact_run):
        if isinstance(selected, Decision):
            _emit_report(_reported_decision(state, selected).as_dict(), state)
            return 0
        dispatch_root, branch, migrated = selected
        if resume_source is not None and decision.stage != "artifact":
            prior_root = resume_source.request.get("root")
            if isinstance(prior_root, str) and prior_root and not _same_path(
                    Path(prior_root), dispatch_root):
                raise WorkError("resume bundle belongs to a different implementation root")
            prior_branch = resume_source.request.get("lineage_branch")
            if prior_branch and branch and prior_branch != branch:
                raise WorkError("resume bundle belongs to a different implementation branch")
        if resume_source is not None:
            prior_pr = resume_source.request.get("lineage_pull_request")
            current_pr = state.pr.get("number") if state.pr else None
            if prior_pr is not None and current_pr is not None and prior_pr != current_pr:
                raise WorkError("resume bundle belongs to a different implementing pull request")
        handover_record: dict[str, object] | None = None
        handover_new = False
        handover_context = b""
        handover_state_path: Path | None = None
        handover_runtime: list[str] | None = None
        handover_unavailable = False
        handover_retry_of: str | None = None
        handover_branch = artifact_run[0].get("handover_branch") if artifact_run else branch
        if (artifact_run and resume_source is not None
                and artifact_tree.provenance(resume_source.request, resume_source.path) is None):
            handover_branch = resume_source.request.get("lineage_branch")
        if prepared_dispatch is not None and _path_inside(prepared_dispatch, dispatch_root):
            raise WorkError("dispatch file must be outside the registered implementation root")
        if (uses_implementer and decision.continuity == "resume" and resume_source is not None
                and resume_source.request.get("requested", {}).get("vendor") == "codex"):
            handover_root = (Path(artifact_run[0]["handover_root"]) if artifact_run else dispatch_root)
            handover_state_path = _handover_path(state, implementer_role, handover_root, handover_branch)
            recorded_handover = handover_state_path.is_file()
            if handover_recovery_session is not None and not recorded_handover:
                raise WorkError(f"no recorded handover at {handover_state_path} to recover")
            effective_pin = "claude" if recorded_handover else "codex"
            machine_handover = (
                not recorded_handover and machine_vendor == "claude"
                and selected_vendor == "claude"
            )
            if role_overridden and selected_vendor != effective_pin and not machine_handover:
                if recorded_handover:
                    raise WorkError(
                        f"{vendor_source} selects {selected_vendor}, but the recorded handover "
                        "has a pinned Claude session; the override cannot change its vendor"
                    )
                raise WorkError(
                    "model override conflicts with pinned Codex session; a per-issue "
                    "entry alone cannot hand over. Ask the owner to set ~/.tradecraft/implementer-vendor "
                    "to claude for a machine switch, then rerun"
                )
            handover = machine_handover
            if handover or recorded_handover:
                handover_context = _handover_context(state, resume_source, dispatch_root, branch)
                if handover and not handover_state_path.exists():
                    handover_runtime = _selected_runtime_argument("claude", claude_path)
                    handover_unavailable = handover_runtime[0] == "--claude-unavailable-reason"
                if not handover_unavailable:
                    handover_record, handover_new, handover_retry_of = _reserve_handover(
                        handover_state_path, resume_source, machine_source,
                        recovery_session=handover_recovery_session,
                    )
                selected_vendor = "claude"
                vendor_source = (vendor_source if not recorded_handover or handover_unavailable else
                                 f"recorded handover {handover_state_path}")
                if handover_recovery_session is not None:
                    vendor_source += f"; holder-confirmed Claude session {handover_recovery_session}"
        elif (uses_implementer and decision.continuity == "resume"
              and resume_source is not None
              and resume_source.request.get("requested", {}).get("vendor") == "claude"
              and isinstance(resume_source.request.get("handover"), dict)):
            source_handover = resume_source.request["handover"]
            handover_root = (Path(artifact_run[0]["handover_root"]) if artifact_run else dispatch_root)
            handover_state_path = _handover_path(state, implementer_role, handover_root, handover_branch)
            if source_handover.get("state") != str(handover_state_path):
                raise WorkError("Claude resume bundle names a different handover lineage")
            handover_record = _json_object(handover_state_path)
            if (handover_record is None or handover_record.get("schema_version") != 1
                    or handover_record.get("from_bundle") != source_handover.get("from_bundle")
                    or handover_record.get("replacement_session") != session
                    or handover_record.get("to_vendor") != "claude"):
                raise WorkError(
                    f"Claude resume bundle disagrees with handover {handover_state_path}"
                )
            if handover_record.get("phase") == "completed":
                handover_record = None
            else:
                handover_retry_of = resume_source.request.get("dispatch_id")
            if handover_recovery_session is not None:
                raise WorkError("Claude resume bundle already proves the reserved session; omit recovery")
        elif handover_recovery_session is not None:
            raise WorkError("--handover-recovery-session requires an incomplete Codex-to-Claude handover")
        if migrated:
            detail = (
                f"{decision.detail}; {MIGRATION_NOTICE}"
                if decision.detail else MIGRATION_NOTICE
            )
            decision = Decision(
                decision.stage, decision.dispatch, decision.continuity,
                decision.reason, detail,
            )
            if prepared_prompt is not None:
                try:
                    obligation = (_compose_merge_obligation(
                        state, decision, root, instalment, resume_source, transport, rules)
                        if decision.stage in {"build", "review-disposition"} and state.pr is not None else None)
                    if decision.stage in {"build", "floor", "review-disposition"}:
                        version_instruction = _compose_version_instruction(
                            state, transport, rules, str(use_rules_path or "selected change-proof policy"), obligation)
                    prepared_prompt = _stage_prompt(
                        state, decision, branch=BRANCH_PLACEHOLDER, floor_command=floor_command,
                        merge_obligation=obligation,
                        version_instruction=version_instruction, resumed=resume_source,
                        merge_script=_cloud_merge_script(state, decision.stage, selected_vendor, resume_source, session),
                        cloud=_cloud_practice(state, decision.stage, selected_vendor, resume_source, session) is not None,
                        grants=github_write_grants or (),
                    )
                except WorkError as exc:
                    if getattr(exc, "version_obligation", None) is not None:
                        state.version_obligation = exc.version_obligation
                    refused = Decision(decision.stage, False, None,
                        f"stage-input-invalid-for-{decision.stage}", str(exc), status="refused")
                    _emit_report(_reported_decision(state, refused).as_dict(), state)
                    return 0
                if decision.stage in {"build", "floor", "review-disposition"}:
                    prompt_composition = _prompt_composition(state)
            _emit_report(_reported_decision(state, decision).as_dict(), state)
        here = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(prefix="tradecraft-work-") as temporary:
            dispatch = prepared_dispatch or Path(temporary) / "dispatch.txt"
            if decision.stage == "cold-seat":
                if dispatch_path is not None:
                    raise WorkError("cold-seat uses the exact bounded artifact-and-brief prompt")
                with judging_root(dispatch_root) as recipient:
                    own_vendor, own_vendor_source = _plan_producer_vendor(state, draft, in_run=True)
                    holder_plan = draft.attributes.get("author") == "holder"
                    prompt = _stage_prompt(state, decision, recipient, floor_command=floor_command)
                    dispatch.write_bytes(prompt)
                    common = [
                        "--dispatch", str(dispatch), "--root", str(recipient),
                        "--work", f"{state.repo}#{state.issue_number}", "--stage", decision.stage,
                        "--draft-comment", draft.source_id,
                        "--settings-source", "work entrance cold-seat route",
                        "--settings-scope", "cold-seat",
                        "--timeout-seconds", timeout_argument,
                    ]
                    for producer in sorted(state.config.marker_producers):
                        common.extend(["--draft-producer", producer])
                    command = [sys.executable, str(here / "dispatch_seat.py"), *common,
                                "--vendor", "claude", "--own-vendor", own_vendor,
                                "--own-vendor-source", own_vendor_source,
                                "--classification", "cold", "--requires", "read",
                                *(["--same-vendor-reason", HOLDER_PLAN_REASON if holder_plan
                                   else "owner-selected-claude-implementer"]
                                  if own_vendor == "claude" else []),
                                *_seat_launch_arguments(
                                    state, "cold-seat", "cold",
                                    claude_path=claude_path, codex_path=codex_path,
                                    plan=launch_plan,
                                )]
                    launch_plan["fallback"] = {**launch_plan["vendors"][own_vendor],
                        **dispatch_seat.fallback_plan("claude", own_vendor, "read"),
                        "comparison_vendor_source": own_vendor_source}
                    setting_resolution.print_plan(launch_plan, label="work")
                    return _seat_returned(decision, command, deadline)
            else:
                if branch is not None:
                    branch = _attached_branch(dispatch_root)
                if prepared_prompt is not None:
                    bound_prompt = _bind_prompt_branch(prepared_prompt, branch)
                    dispatch.write_bytes(bound_prompt)
                    if prompt_composition is not None:
                        prompt_composition["dispatch_sha256"] = hashlib.sha256(bound_prompt).hexdigest()
                common = [
                    "--dispatch", str(dispatch), "--root", str(dispatch_root),
                    "--work", f"{state.repo}#{state.issue_number}", "--stage", decision.stage,
                    "--settings-source", "work entrance implementer route",
                    "--settings-scope", implementer_role,
                    "--timeout-seconds", timeout_argument,
                ]
                metadata = {
                    "instalment": instalment,
                    "github_write_grants": github_write_grants or [],
                    "recovery_restart_reason": restart_unresolved_reason,
                    "recovery_restart_bundle": restart_source[1] if restart_source else None,
                    "recipient_allocation_seconds": allocation,
                    "budget_account_before": account,
                    "budget_override_reason": budget_override_reason,
                }
                if prompt_composition is not None:
                    metadata["prompt_composition"] = prompt_composition
                if artifact_run:
                    copy, invoked, copy_record, output = artifact_run
                    metadata["artifact_copy"] = copy
                    common.extend(("--output", str(output)))
                    launch_plan["artifact_copy"] = {**copy, "verified": True,
                        "selection": copy_record["selection"], "lfs_mode": "pointers",
                        "lfs_pointer_count": copy_record["lfs_pointer_count"],
                        "history_blobs": copy_record["history_blobs"]}
                    if copy_record.get("recovery"):
                        _emit_report({"artifact_copy_recovery": copy_record["recovery"]}, state, flush=True)
                    if copy_record["native_recovery"]:
                        _emit_report({"artifact_native_recovery": {
                            "bundle": resume_source.path, "loose_files_imported": False,
                            "message": "native recording has no copy to keep; resume in a fresh committed copy"}},
                            state, flush=True)
                    elif copy_record["legacy_recovery"]:
                        _emit_report({"artifact_legacy_recovery": {
                            "bundle": resume_source.path, "loose_files_imported": False}}, state, flush=True)
                    if copy_record.get("residues"):
                        _emit_report({"artifact_predecessor_residues": copy_record["residues"]}, state, flush=True)
                if restart_source and restart_source[2].get("budget_lineage"):
                    metadata["budget_lineage"] = restart_source[2]["budget_lineage"]
                if resume_source is not None:
                    metadata["predecessor_bundle"] = resume_source.path
                    if resume_source.request.get("budget_lineage"):
                        metadata["budget_lineage"] = resume_source.request["budget_lineage"]
                    if selected_vendor == resume_source.request["requested"]["vendor"]:
                        metadata["retained_session_id"] = resume_source.session
                        metadata["retained_session_source"] = resume_source.path
                if recovery_info is not None:
                    metadata["progress_baseline"] = recovery_info["stop_snapshot"]
                    metadata["predecessor_stop_snapshot"] = recovery_info["stop_snapshot"]
                    _emit_report({"stopped_run": recovery_info}, state, flush=True)
                metadata_path = Path(temporary) / "lifecycle.json"
                metadata_path.write_bytes(records.json_bytes(metadata))
                common.extend(("--lifecycle-input", str(metadata_path),
                               "--invocation-started-monotonic", str(deadline.started)))
                if artifact_brief is not None:
                    brief_file = Path(temporary) / "artifact-brief.txt"
                    brief_file.write_bytes(artifact_brief.body.encode("utf-8"))
                    common.extend((
                        "--artifact-brief", str(brief_file), "--artifact-brief-source",
                        artifact_brief.url or artifact_brief.source_id or artifact_brief.surface,
                    ))
                if branch:
                    common.extend(("--lineage-branch", branch))
                if state.pr and isinstance(state.pr.get("number"), int):
                    common.extend(("--lineage-pull-request", str(state.pr["number"])))
                planned = launch_plan["primary"]
                if planned["vendor"] != selected_vendor:
                    raise WorkError("implementer lineage changed after launch planning; reread and retry")
                if decision.continuity == "resume":
                    planned_source = launch_plan.get("predecessor") or launch_plan.get("session") or {}
                    source_root = state.record_root or records.default_record_root().expanduser().resolve()
                    # The run's index answers from what planning read, so another writer's change since
                    # then shows only once the index rereads what changed on disk.
                    source_index = lifecycle.store_index(source_root)
                    if source_index is not None:
                        source_index.mark_stale()
                    current_source = (_resume_source(
                        f"{state.repo}#{state.issue_number}", decision.stage, source_root, state=state)
                        if resume_source is not None else None)
                    if (planned_source.get("id") != session
                            or (resume_source is not None and (
                                current_source != resume_source
                                or planned_source.get("source") != resume_source.path))):
                        raise WorkError("resume source changed after launch planning; reread and retry")
                settings = LaunchSettings(planned["model"], planned["effort"],
                                          planned["sources"]["model"], planned["sources"]["effort"])
                command = [sys.executable, str(here / "dispatch_implementer.py"), *common,
                           "--vendor", selected_vendor, "--vendor-source", vendor_source,
                            "--model", settings.model, "--effort", settings.effort,
                            "--model-source", settings.model_source,
                            "--effort-source", settings.effort_source,
                             *(handover_runtime if handover_runtime is not None else
                               _selected_runtime_argument(
                                   selected_vendor, claude_path if selected_vendor == "claude" else codex_path
                               )),
                            "--holder-session-id", holder_identity]
                # The entrance starts a waiting session's keep-warm itself, after
                # its own cleanup. Design: lib/DESIGN.md#keeping-a-waiting-session-warm
                keep_warm_token = uuid.uuid4().hex
                command.extend(("--keep-warm-starter", "entrance", "--keep-warm-token", keep_warm_token))
                if handover_retry_of is not None:
                    command.extend(("--retry-of", handover_retry_of))
                if selected_vendor in {"claude", "codex"}:
                    context = Path(temporary) / "context.txt"
                    cloud_practice = _cloud_practice(state, decision.stage, selected_vendor, resume_source,
                                                     session)
                    # A cloud run's task file describes the cloud; a local run's describes this machine.
                    preamble = (cloud_preamble(cloud_practice) if cloud_practice
                                else implementer_preamble(selected_vendor, here.parent))
                    window = (work_recovery.instruction(recovery_info, metadata["recipient_allocation_seconds"])
                              if recovery_info else
                              f"Available recipient time is at most {metadata['recipient_allocation_seconds']:g} seconds. Leave useful work in the tree if the window ends. Perform only the named stage.\n".encode("utf-8"))
                    copy_context = ((
                        f"Artifact root: {copy['root']}. Independent committed-only copy of holder "
                        f"{copy['holder_root']} at {copy['source_commit']}; remotes: []. "
                        "Uncommitted holder files are not imported. Failed turns keep this copy; "
                        "accepted returns dispose of it. "
                        f"LFS content remains as {copy_record['lfs_pointer_count']} tracked pointer paths. "
                        "Only this checkout's missing blobs are fetched; older blobs absent from the holder "
                        "remain unavailable after remote removal. "
                        + (copy_record["recovery"]["message"] + " " if copy_record.get("recovery") else "")
                        + ("Codex uses workspace-write with automatic approval review.\n" if selected_vendor == "codex"
                           else "Claude starts here. Its file tools write only in this copy and its "
                           "session scratchpad; shell commands have no OS fence, and the launch "
                           "compares covered items before and after.\n")
                    ).encode("utf-8") if artifact_run and not cloud_practice else b"")
                    context.write_bytes(preamble + handover_context + copy_context + window)
                    command.extend(("--context", str(context)))
                if handover_record is not None:
                    command.extend(("--handover-state", str(handover_state_path),
                                    "--handover-from", str(handover_record["from_bundle"])))
                    if handover_new:
                        command.extend(("--session-id", str(handover_record["replacement_session"])))
                    else:
                        command.extend(("--resume", str(handover_record["replacement_session"])))
                elif handover_unavailable:
                    command.extend(("--handover-from", resume_source.path))
                elif decision.continuity == "resume":
                    command.extend(("--resume", session))
                _emit_report({
                    "stage": decision.stage, "implementer_role": implementer_role,
                    "selected_vendor": selected_vendor, "vendor_source": vendor_source,
                    "model": settings.model, "effort": settings.effort,
                    "model_source": settings.model_source, "effort_source": settings.effort_source,
                    "continuity": "handover" if handover_record or handover_unavailable else decision.continuity,
                    "handover_state": str(handover_state_path) if handover_record else None,
                }, state, flush=True)
                if handover_record is not None:
                    planned_session = launch_plan.get("handover", {}).get("replacement_session")
                    if planned_session and planned_session != handover_record["replacement_session"]:
                        raise WorkError("handover identity changed after launch planning; reread and retry")
                    launch_plan["handover"] = {"state": str(handover_state_path), **handover_record,
                        "replacement_continuity": "fresh" if handover_new else "resume"}
                    if not handover_new:
                        launch_plan["session"] = _handover_session_settings(
                            handover_state_path, resume_source, handover_record)
                setting_resolution.print_plan(launch_plan, label="work")
                if artifact_run:
                    invoked["value"] = True
                try:
                    result = _invoke_recipient(command, deadline)
                except BaseException:
                    # A launch the entrance couldn't see finish starts no keep-warm.
                    keep_warm.discard_pending(keep_warm_token)
                    raise
                keep_warm.start_pending(keep_warm_token)
                _emit_report({"stage": decision.stage, "implementer_returned": True}, state, flush=True)
                return result


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        description=(
            "Report the next change step without mutation, explicitly run one named stage, "
            "build a consumer tree, or manage one implementation registration."
        )
    )
    cli.add_argument(
        "command", nargs="?", choices=CLI_COMMANDS,
        help=(
            "omit to decide read-only; run names one stage; tree builds a consumer root; "
            "release and adopt manage a registration without dispatching; wait watches this "
            "change's launched builder until it ends"
        ),
    )
    cli.add_argument("stage", nargs="?", choices=COMMANDS + ALLOWANCE_ONLY_STAGES + lease.ACTIONS,
                     help="the single stage required after the run command, or lease's action: renew, hold "
                          "or end")
    cli.add_argument("--repo", required=True)
    cli.add_argument("--issue", required=True, type=int)
    cli.add_argument("--root", required=True, type=Path)
    cli.add_argument("--instalment")
    cli.add_argument(
        "--holder-session-id",
        help=(
            "required by adopt and by any stage that launches or resumes a builder; use the "
            "runtime session id or a stable holder token"
        ),
    )
    cli.add_argument(
        "--implementation-root", type=Path,
        help="existing entrance worktree to register with adopt",
    )
    cli.add_argument("--dispatch", type=Path,
                     help="holder-authored dispatch file outside the implementation root")
    cli.add_argument("--draft-comment", help="cold-seat only: must agree with the automatically selected draft")
    cli.add_argument("--floor-command", help="exact repository command for a composed run floor dispatch")
    cli.add_argument("--tree-metadata", type=Path,
                     help="the record path tree printed; required by run use")
    cli.add_argument("--job-from-artifact", action="store_true",
                     help="run use in builder mode: the job is the settled artifact's Use session job")
    cli.add_argument("--criterion", help="run acceptance-criterion: the settled artifact's criterion id")
    cli.add_argument("--row", type=int,
                     help="run acceptance-criterion on the mechanical lane, as a builder: the brief row to read")
    cli.add_argument(
        "--timeout-seconds", type=float,
        help="the time the recipient gets, from its start (default 28800 for handoff, 7200 for build, "
             "3600 otherwise)",
    )
    cli.add_argument("--preflight-cap-seconds", type=float,
                     help="a cap larger than 900 seconds on the entrance's own work before the recipient starts")
    cli.add_argument("--preflight-cap-reason", help="why this run declares a larger preflight cap; required with it")
    cli.add_argument("--budget-override-reason",
                     help="reason for this build, or this handoff's stretch, beyond its runtime budget")
    cli.add_argument("--notify", help="run handoff: who the builder tells when it is ready or stopped")
    cli.add_argument("--reason", help="lease: why the holder renews, holds or ends the builder's lease")
    cli.add_argument("--preview", action="store_true",
                     help="run handoff: print the text, allowance and launch plan, and make nothing")
    cli.add_argument("--by-hand", help="run handoff: VENDOR:MODEL of a builder the owner starts by hand")
    cli.add_argument("--resume-reason", help="run handoff: resume the stopped builder, for this reason")
    cli.add_argument("--ended-reason", help="run handoff: complete a hand-started builder's record, for this reason")
    cli.add_argument("--cloud", action="store_true",
                     help="with allowance: print the cloud route's sentence, for a launch the cloud route takes")
    cli.add_argument("--grant", action="append", type=int, default=[],
                     help="a write-grant marker comment id for a resumed implementer turn, with run or "
                          "allowance (repeatable)")
    cli.add_argument("--pull-request", type=int,
                     help="allowance only: the pull request a review-disposition sentence names")
    cli.add_argument("--claude", type=Path,
                     help="explicit Claude executable for run instead of discovery")
    cli.add_argument("--codex", type=Path,
                     help="explicit Codex executable for run instead of discovery")
    cli.add_argument("--restart-unresolved-reason", help="explicit fresh replacement of a dead completed failure with no reported session")
    cli.add_argument("--handover-recovery-session",
                     help="reserved Claude session confirmed by the holder for an unresolved handover")
    cli.add_argument("--mode", choices=("adopter", "repository-session"))
    cli.add_argument("--output", type=Path)
    cli.add_argument("--revision", help="landed commit to archive without a registration")
    cli.add_argument("--path", action="append", default=[])
    cli.add_argument("--loading-surface", action="append", default=[])
    cli.add_argument("--front-page")
    cli.add_argument("--root-instructions")
    cli.add_argument("--directed-path", action="append", default=[])
    cli.add_argument("--exclude-record", action="append", default=[])
    cli.add_argument("--deny-text", action="append", default=[])
    cli.add_argument("--use-rules", type=Path)
    return cli


def _named_continuity(state: WorkState, stage: str, recommendation: Decision) -> str:
    merged_build = stage == "build" and state.merged_pr is not None
    try:
        if stage == "build" and state.pr is None and not _change_rows(
                state.repo, state.issue_number, state.instalment, active_only=True):
            return "fresh"
        if stage in RESUME_SOURCE_STAGES:
            stopped = work_recovery.latest_stopped(state, stage)
            if (stopped is not None and (not merged_build or stopped[2].get("lineage_pull_request") is None)
                    and (stage != "artifact" or _later_than_revision_draft(state, stopped[0], stopped[3]))):
                return "resume"
    except (WorkError, OSError, ValueError):
        # Let the named stage's existing refusal report discovery uncertainty.
        return "fresh" if merged_build else "resume"
    if merged_build:
        # Without a stopped further lineage, release the old registration first.
        return "fresh"
    if stage == "artifact":
        # The draft under revision decides, whatever stage is recommended (#919).
        # An unprovable author resumes so that the resume route refuses and names it.
        author = _artifact_author(state)
        continuity = "resume" if author.status in {"proved", "unprovable"} else "fresh"
        term, _ = _affirmed_review(state)
        if term is None or _time(term.timestamp) is None:
            return continuity
        try:
            bundles = _matching_bundles(
                f"{state.repo}#{state.issue_number}", frozenset({"artifact"}),
                state.record_root or records.default_record_root().expanduser().resolve(),
                outcomes=None, completed_after=term.timestamp, schema_policy="defer",
            )
            bundles = work_recovery.authored(work_recovery.scoped(state, bundles),
                state=state, work_value=f"{state.repo}#{state.issue_number}")
        except WorkError:
            return continuity
        if bundles and bundles[-1][3].get("outcome") in {
                "invalid_artifact_return", "completed_no_output", "work_outlived_return"} and (
                _later_than_revision_draft(state, bundles[-1][0], bundles[-1][3])):
            # The resume route refuses an unproved session rather than replacing the failed author.
            return "resume"
        return continuity
    if recommendation.stage == stage and recommendation.continuity is not None:
        return recommendation.continuity
    if stage in {"cold-seat", "use", "proof", "ready-reviewers", "release-report", "catch-up",
                 "cold-reader"}:
        return "fresh"
    if stage == "build":
        try:
            return "resume" if (state.pr is not None
                                or any(marker.name == "builder-session" for marker in state.issue_markers)
                                or work_recovery.launches(state, "build")) else "fresh"
        except (WorkError, OSError, ValueError):
            return "resume"
    return "resume"


# Design: lib/DESIGN.md#consumer-trees (_tree_command and _refuse_tree_path_naming)
def _tree_command(args: argparse.Namespace, root: Path, transport: GitHubREST) -> int:
    if args.stage is not None:
        raise WorkError("tree does not accept a stage")
    if args.mode is None or args.output is None:
        raise WorkError("tree requires --mode and --output")
    current = records.producer_version()
    required, mechanism = (
        (TRUTHFUL_ENTRANCE_VERSION, "landed revision consumer tree")
        if args.revision is not None else
        (NEW_MECHANISM_VERSION, "verified neutral consumer tree")
    )
    if (_version_key(current) or (0, 0, 0)) < (_version_key(required) or (0, 0, 0)):
        raise WorkError(
            f"tree: found={current}; required={required}; mechanism={mechanism}"
        )
    output = args.output.expanduser().resolve()
    # The issue number first, since it needs no network.
    _refuse_tree_path_naming(output, [args.issue])
    try:
        base = f"repos/{args.repo}"
        issue_endpoint = f"{base}/issues/{args.issue}"
        # Only an open pull request is the change under test; a merged one is work already landed, such as
        # an earlier instalment.
        issue = _dict(transport.get(issue_endpoint), issue_endpoint)
        comments = _get_list(transport, f"{issue_endpoint}/comments")
        config = load_work_config(root)
        open_numbers, _merged = _candidate_pr_classes(
            args.issue, issue, comments,
            _implementing_candidates(transport, args.repo, args.issue, issue, comments, config), config,
        )
    except (WorkError, OSError, ValueError) as exc:
        # Without the open pull request's number the path can't be cleared of it, so nothing is built.
        raise WorkError(
            "tree: cannot establish the open pull request's number, so the tree's path "
            f"can't be checked: {exc}"
        ) from exc
    _refuse_tree_path_naming(output, sorted(open_numbers))
    if args.revision is not None:
        source, source_revision = _landed_revision_source(
            transport, args.repo, root, args.revision
        )
        registration_used = False
    else:
        resolved = resolve_implementation_root(root, args.repo, args.issue, args.instalment)
        if resolved is None:
            raise WorkError(f"no active implementation registration matches {args.repo}#{args.issue}")
        source, _branch, _migrated = resolved
        source_revision = None
        registration_used = True
    try:
        metadata = recipient_tree.create_consumer_tree(
            source=source, output=args.output,
            work=f"{args.repo}#{args.issue}", producer_version=current,
            mode=args.mode, paths=args.path,
            loading_surfaces=args.loading_surface,
            front_page=args.front_page, root_instructions=args.root_instructions,
            directed_paths=args.directed_path, exclusions=args.exclude_record,
            deny_texts=args.deny_text,
            source_revision=source_revision, registration_used=registration_used,
            records_home=_records_home(None),
        )
    except recipient_tree.RecipientTreeError as exc:
        raise WorkError(str(exc)) from exc
    _emit_report({
        "schema_version": 1, "work": f"{args.repo}#{args.issue}",
        "producer_version": current, "tree_metadata": str(metadata),
    }, raw=raw_output.inspect_policy(_selected_policy_path(args, root)))
    return 0


def _allowance_command(args: argparse.Namespace, grants=(), *, state: WorkState,
                       root: Path) -> int:
    """Print the allowance sentence a holder-written dispatch for STAGE carries.

    It takes the branch from the registered implementation tree and the pull request from the
    issue, as the launcher will, and refuses a tree or pull request other than those: the
    launcher refuses a dispatch stating any other allowance. Design: lib/DESIGN.md#the-github-write-bound
    """
    if args.stage not in GITHUB_BOUND_STAGES | {"use", "stretch"}:
        raise WorkError("allowance requires an implementer stage, use or stretch: "
                        + ", ".join(sorted(GITHUB_BOUND_STAGES | {"use", "stretch"})))
    if args.stage == "stretch" and getattr(args, "cloud", False):
        raise WorkError("allowance stretch --cloud: cloud builds keep the relay route")
    if args.stage == "stretch" and (grants or getattr(args, "grant", None)):
        raise WorkError("allowance stretch: a stretch builder's writes are its own change's, and take no grant")
    if getattr(args, "cloud", False):
        # A cloud launch is told its route's sentence, which carries no grant and no branch of
        # this tree; the launcher refuses a grant on that route.
        if args.stage == "use":
            raise WorkError("allowance --cloud: the use consumer never takes the cloud route")
        if grants or getattr(args, "grant", None):
            raise WorkError(CLOUD_GRANT_REFUSED)
        print(github_allowance.cloud_sentence(args.stage))
        return 0
    branch = None
    if args.stage not in ("artifact", "use"):
        if args.implementation_root is None and args.stage != "stretch":
            raise WorkError(f"allowance {args.stage} requires --implementation-root, the tree whose "
                            "branch the step may push")
        registered = resolve_implementation_root(root, args.repo, args.issue, args.instalment,
                                                 migrate=False)
        if registered is None and args.implementation_root is None:
            raise WorkError("allowance stretch: this change has no registered implementation tree yet")
        # A stretch's tree may be left to the registration, so a holder's shell never names the
        # tree its guard protects.
        if registered is None or args.implementation_root is not None and not _same_path(
                registered[0], args.implementation_root.expanduser().resolve()):
            raise WorkError(f"allowance {args.stage}: --implementation-root is not this change's "
                            "registered implementation tree, which the launch pushes from")
        branch = registered[1]
    number = state.pr.get("number") if state.pr else None
    if args.stage == "review-disposition" and number is None:
        raise WorkError("allowance review-disposition: this issue has no pull request yet, so the "
                        "step has no thread to answer")
    if args.pull_request is not None and args.pull_request != number:
        if number is None:
            raise WorkError(f"allowance: --pull-request {args.pull_request}: this issue has no pull "
                            "request yet, and the launch holds none")
        raise WorkError(f"allowance: --pull-request {args.pull_request} is not this issue's pull "
                        f"request ({number}), which the launch holds")
    pull_request = number
    if args.stage == "stretch":
        handed = _handed_allowance(state, args.repo, args.issue)
        if isinstance(handed, str):
            print(handed)
            return 0
        print(f"work: allowance stretch: {handed['reason']}; the sentence is computed from the change as it "
              "stands", file=sys.stderr)
    allowance = github_allowance.allowance_for(
        args.stage, repository=args.repo, branch=branch, pull_request=pull_request, grants=grants,
        issue=args.issue)
    print(github_allowance.sentence(allowance))
    return 0


def _handed_allowance(state: WorkState, repo: str, issue: int) -> str | dict:
    """The allowance sentence as the term's last handoff carried it, recomposed from its handoff block.

    A builder holds the sentence it was handed; one computed later names a pull request it never received.
    """
    handed = _term_stretches(state)
    if not handed:
        return {"reason": "no handoff of this term yet"}
    request = handed[-1]
    block = request.get("handoff") if isinstance(request.get("handoff"), dict) else {}
    branch = block.get("branch") or request.get("lineage_branch")
    if not branch:
        return {"reason": "the handoff block names no branch"}
    return github_allowance.sentence(github_allowance.allowance_for(
        "stretch", repository=repo, branch=branch, pull_request=block.get("pull_request"), issue=issue),
        hand=request.get("started_by") == "hand")


def _refuse_tree_path_naming(output: Path, numbers: list[int]) -> None:
    """Refuse a tree whose folder, or the folder it sits in, carries a change number as a whole run."""
    # The consumer's commands carry these two names; folders higher up are named by the runtime, and a
    # session id's random digits would refuse holders by chance.
    for name in (output.name, output.parent.name):
        for number in numbers:
            if re.search(rf"(?<![0-9]){number}(?![0-9])", name):
                raise WorkError(
                    f"tree: the folder name {name!r} carries the change's number {number}; name the tree "
                    "and the folder it sits in without the change's issue or pull-request number"
                )


# --- builder mode: the entrance run from inside a stretch launch's process tree ------------
# Design: lib/DESIGN.md#a-builders-own-checks-and-writes

# The checks a builder runs as its tools, and the writes to its own change; every other stage is the
# holder's. The read-only decision is open to anyone.
BUILDER_STAGES = frozenset({"cold-reader", "use", "acceptance-criterion", "proof", "ready-reviewers",
                            "catch-up"})
_BUILDER: ContextVar[dict | None] = ContextVar("tradecraft_builder_mode", default=None)


class BuilderRefused(WorkError):
    """Builder mode refused this run before any other read or write."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code


def builder_mode() -> dict | None:
    """This run's builder: the holding launch's dispatch and session and how its identity stands."""
    return _BUILDER.get()


def _builder_identity(args: argparse.Namespace) -> dict | None:
    """The stretch launch whose tree holds this process, checked against the variable, the work and the session.

    The tree, not the variable, decides whether a run is a builder's. With the variable unset, a
    check that could not be made leaves the run in holder mode, and its report names the bundle;
    with it set, the run refuses. An empty session variable is an absent one.
    """
    holding = launch_tree.stretch_holding(records.default_record_root())
    variable = os.environ.get(launch_tree.DISPATCH_VARIABLE)
    if holding.state == "unknown":
        if variable:
            raise BuilderRefused("launch-tree-unknown", f"the tree check of the stretch launch whose "
                                 f"request is {holding.launch.get('request')} could not be made: {holding.reason}")
        args.stretch_tree_check = holding.record()
        print("work: stretch tree check " + json.dumps(args.stretch_tree_check, ensure_ascii=True), flush=True)
        return None
    if holding.state == "none":
        if variable:
            raise BuilderRefused("builder-identity-unproved", f"{launch_tree.DISPATCH_VARIABLE} names "
                                 f"{variable}, but no live stretch launch's tree holds this process")
        return None
    launch = holding.launch
    if variable and variable != launch["dispatch_id"]:
        raise BuilderRefused("builder-identity-unproved", f"{launch_tree.DISPATCH_VARIABLE} names {variable}, "
                             f"but the launch whose tree holds this process is {launch['dispatch_id']}")
    work = f"{args.repo}#{args.issue}"
    if str(launch.get("work", "")).lower() != work.lower():
        raise BuilderRefused("builder-identity-unproved", f"the launch holding this process carries "
                             f"{launch.get('work')}, not {work}")
    if holding.hand:
        # A hand-started builder's session is declared, never proved; only the holder's own is refused.
        try:
            session = launch_tree.hand_session(launch)
        except launch_tree.LaunchRefused as exc:
            raise BuilderRefused(exc.code, exc.detail) from exc
        return {"role": "builder", "dispatch_id": launch["dispatch_id"], "session_id": session,
                "identity": "declared", "root": launch.get("root"), "request": launch.get("request"),
                "work": launch.get("work")}
    if launch.get("vendor") == "codex":
        # Codex gives its commands no session variable, and one they carry is the holder's, inherited through the
        # launcher; the tree and the pointer are the proof, so no session is compared. lib/DESIGN.md#a-codex-builder
        return {"role": "builder", "dispatch_id": launch["dispatch_id"], "session_id": launch.get("session_id"),
                "identity": "declared", "vendor": "codex", "session_compared": False,
                "session_not_compared_reason": launch_tree.SESSION_NOT_COMPARED, "root": launch.get("root"),
                "request": launch.get("request"), "work": launch.get("work")}
    session = os.environ.get("CLAUDE_CODE_SESSION_ID") or None
    if session and session != launch.get("session_id"):
        raise BuilderRefused("builder-identity-unproved", f"this session {session} is not the launch's "
                             f"session {launch.get('session_id')}")
    return {"role": "builder", "dispatch_id": launch["dispatch_id"], "session_id": launch.get("session_id"),
            "identity": "proved" if session else "declared", "root": launch.get("root"),
            "request": launch.get("request"), "work": launch.get("work")}


def _builder_stage(args: argparse.Namespace) -> None:
    """Refuse every command a builder may not run, before it reads or writes anything."""
    named = args.stage if args.command in ("run", "allowance") else args.command
    if getattr(args, "grant", None):
        raise BuilderRefused("stage-not-the-builders", "a builder uses no write grant")
    if args.command is None or (args.command == "allowance" and not args.grant):
        return
    if args.command == "run" and args.stage in BUILDER_STAGES:
        return
    raise BuilderRefused("stage-not-the-builders", f"{named or args.command} is the holder's; a builder runs "
                         f"only {', '.join(sorted(BUILDER_STAGES))} and the read-only decision")


def _builder_root(args: argparse.Namespace, builder: dict) -> None:
    """--root must be the holder checkout under which the launch's implementation root is registered.

    The run then selects that registration, so a check never resolves another instalment's root.
    """
    root = args.root.expanduser().resolve()
    target = os.path.normcase(str(Path(builder["root"]).resolve())) if builder.get("root") else None
    for row in read_registry()["worktrees"]:
        if target and os.path.normcase(str(Path(row.get("root", "")).resolve())) == target:
            if os.path.normcase(str(Path(row.get("holder_root", "")).resolve())) == os.path.normcase(str(root)):
                named = getattr(args, "instalment", None)
                if named is not None and named != row.get("instalment"):
                    raise BuilderRefused("builder-root-mismatch", f"--instalment {named} names another "
                                         f"registration than the launch's ({row.get('instalment')})")
                args.instalment = row.get("instalment")
                return
            raise BuilderRefused("builder-root-mismatch", f"--root {root} is not the holder checkout "
                                 f"{row.get('holder_root')} of the launch's implementation root")
    raise BuilderRefused("builder-root-mismatch", f"the launch's implementation root {builder.get('root')} "
                         "is not registered")


def _enter_builder_mode(args: argparse.Namespace):
    """Identity, then the stage table, then the root; on success the run's builder, with the variables removed.

    Removing them from this process's environment means nothing the entrance starts names the launch.
    A seat is not the builder, and a process carrying the builder's variable would be judged as the
    builder wherever it is read: refused once the launch ends, or where its tree can't be checked.
    """
    builder = _builder_identity(args)
    if builder is None:
        return None
    _builder_stage(args)
    if args.command == "run":
        _builder_root(args, builder)
        _builder_check_inputs(args)
    for name in launch_tree.VARIABLES:
        os.environ.pop(name, None)
    return _BUILDER.set(builder)


# What a builder's checks read and are told comes from the settled artifact and the entrance, never
# from the builder. Design: lib/DESIGN.md#a-builders-own-checks-and-writes
CRITERION_PREAMBLE = (
    "You are a fresh reader judging one acceptance criterion of a built change. Judge whether the "
    "criterion below holds of the built result in the tree named here. Return pass, fail or unable, "
    "with the evidence you read or ran. Change nothing.\n"
)
# On the mechanical lane no plan names criteria, so a reader judges each brief row instead.
ROW_PREAMBLE = (
    "You are a fresh reader judging one row of an affirmed implementation brief against a built change. "
    "Judge whether the change in the tree named here carries the row below. Return pass, fail or unable, "
    "with the evidence you read or ran. Change nothing.\n"
)
ROW_DISPATCH = re.compile(r"\n\nRow ([0-9]+):\n\n")
MECHANICAL_HANDOFF_REASON = (
    "The owner affirmed this change's risk and lane as ordinary / mechanical, so the brief records a "
    "determinate correction and no plan is owed; build from the brief's rows."
)
CRITERION_OPENING = re.compile(r"^[ \t]*(?:[-*+][ \t]+)?\*\*([A-Z][A-Za-z]*[0-9]+(?:\.[0-9]+)?)\.\*\*", re.M)
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^(\s*)(`{3,}|~{3,})")
FRESH_READER = re.compile(r"Fresh reader:\s*(read|execute)\s+(?:(tree)\b|consumer tree\s+([a-z0-9-]+))")
TREE_DECLARATION_KEYS = {"mode", "paths", "loading_surfaces", "front_page", "root_instructions",
                         "directed_paths", "exclusions", "deny_texts"}


def _fenced_lines(lines: list[str]) -> set[int]:
    """The indexes of lines inside a fenced block, its fences included: an example, never the plan's own text."""
    fenced, fence = set(), None
    for index, line in enumerate(lines):
        if fence is None:
            opening = FENCE.match(line)
            if opening is not None:
                fence = opening.group(2)
                fenced.add(index)
            continue
        fenced.add(index)
        stripped = line.strip()
        if stripped.startswith(fence[0] * len(fence)) and not stripped.strip(fence[0]):
            fence = None
    return fenced


def _fenced_under(text: str, heading: str, code: str) -> str:
    """The first fenced block directly under the one heading whose text is exactly ``heading``."""
    lines = text.splitlines(keepends=True)
    fenced = _fenced_lines(lines)
    found = [index for index, line in enumerate(lines) if index not in fenced
             and (match := HEADING.match(line.rstrip("\r\n"))) and match.group(1) == heading]
    if len(found) != 1:
        raise BuilderRefused(code, f"the settled artifact carries {len(found)} headings {heading!r}; it must carry one")
    index = found[0] + 1
    while index < len(lines) and not lines[index].strip():
        index += 1
    opening = FENCE.match(lines[index]) if index < len(lines) else None
    if opening is None:
        raise BuilderRefused(code, f"no fenced block stands directly under the heading {heading!r}")
    fence = opening.group(2)
    body = []
    for line in lines[index + 1:]:
        if line.strip().startswith(fence[0] * len(fence)) and not line.strip().strip(fence[0]):
            return "".join(body)
        body.append(line)
    raise BuilderRefused(code, f"the fenced block under {heading!r} never closes")


def artifact_use_job(artifact: str) -> bytes:
    """The use consumer's job: the fenced block under the settled artifact's `Use session job` heading."""
    return _fenced_under(artifact, "Use session job", "artifact-use-job-absent").encode("utf-8")


def artifact_criterion(artifact: str, identifier: str) -> str:
    """A criterion's verbatim text: from its `**ID.**` opening to the next opening or heading.

    An opening or heading inside a fenced block is an example the criterion carries, not a boundary.
    """
    lines = artifact.splitlines(keepends=True)
    fenced = _fenced_lines(lines)
    starts, offset = [], 0
    for line in lines:
        starts.append(offset)
        offset += len(line)
    outside = {start for index, start in enumerate(starts) if index not in fenced}
    openings = [match for match in CRITERION_OPENING.finditer(artifact) if match.start() in outside]
    own = [match for match in openings if match.group(1) == identifier]
    if len(own) != 1:
        raise BuilderRefused("artifact-criterion-unresolved",
                             f"the settled artifact opens criterion {identifier} {len(own)} times")
    start = own[0].start()
    following = [match.start() for match in openings if match.start() > start]
    following.extend(match.start() for match in re.finditer(r"^#{1,6}\s", artifact, re.M)
                     if match.start() > start and match.start() in outside)
    return artifact[start:min(following, default=len(artifact))].rstrip() + "\n"


def criterion_reader(criterion: str) -> tuple[str, str | None]:
    """(capability, consumer tree name or None for the change's own tree) a criterion's fresh reader needs.

    A fenced `Fresh reader:` line is an example the criterion carries, so it is read past.
    """
    lines = criterion.splitlines(keepends=True)
    fenced = _fenced_lines(lines)
    # Read line by line, so a directive is never joined across a fenced block.
    match = next(filter(None, (FRESH_READER.search(line.rstrip("\n"))
                               for index, line in enumerate(lines) if index not in fenced)), None)
    if match is None:
        raise BuilderRefused("criterion-owes-no-fresh-reader", "the criterion names no `Fresh reader:` line")
    return match.group(1), match.group(3)


def artifact_tree_declaration(artifact: str, name: str) -> dict[str, object]:
    """A consumer tree declaration: one JSON object of create_consumer_tree's caller parameters."""
    if not re.fullmatch(r"[a-z0-9-]+", name):
        raise BuilderRefused("artifact-tree-declaration-unresolved", f"{name!r} is not a declaration name")
    code = "artifact-tree-declaration-unresolved"
    block = _fenced_under(artifact, f"Consumer tree declaration {name}", code)
    try:
        value = json.loads(block)
    except ValueError as exc:
        raise BuilderRefused(code, f"declaration {name} is not JSON: {exc}") from exc
    if not isinstance(value, dict) or "mode" not in value or set(value) - TREE_DECLARATION_KEYS:
        raise BuilderRefused(code, f"declaration {name} must be one object with `mode` and only "
                             f"{', '.join(sorted(TREE_DECLARATION_KEYS))}")
    return {"block_sha256": hashlib.sha256(block.encode("utf-8")).hexdigest(), **value}


def _check_conditions(tree: str, capability: str) -> str:
    """What a check's reader is told of its tree and its return; the folder around the tree is its working space."""
    # The head is named, but the tree is built fresh: its history is its own and holds no such commit.
    lines = ["The tree is a snapshot of the head commit with a history of its own.",
             f"Return at most {CHECK_RETURN_BYTES:,} UTF-8 bytes."]
    if capability == "execute":
        lines.insert(0, f"The tree must stay as built: write nothing in it. Write what you make in "
                        f"{Path(tree).parent}, the folder around it, with shell commands, use your session "
                        "scratchpad for file-tool writes, and run Python with -B. A tree found changed when "
                        "you return doesn't count.")
    return "\n".join(lines) + "\n"


def compose_check_dispatch(stage: str, inputs: dict[str, object]) -> bytes:
    """The one composer of a builder-mode use or criterion dispatch; the same inputs give the same bytes."""
    head, tree = str(inputs["head"]), str(inputs["tree"])
    # Each ends its conditions with the fixed return tail its findings are counted from.
    if stage == "use":
        return (bytes(inputs["job"]) + f"\n\nHead: {head}\nTree: {tree}\n\n"
                f"{_check_conditions(tree, 'execute')}{readiness.RETURN_TAILS['use']}\n".encode("utf-8"))
    if stage == "acceptance-criterion" and "row" in inputs:
        return (ROW_PREAMBLE + f"\nCapability: read\nHead: {head}\nTree: {tree}\n{_check_conditions(tree, 'read')}"
                f"{readiness.RETURN_TAILS['acceptance-criterion']}\n\nRow {inputs['row']}:\n\n"
                f"{inputs['row_text']}\n").encode("utf-8")
    if stage == "acceptance-criterion":
        return (CRITERION_PREAMBLE + f"\nCapability: {inputs['capability']}\nHead: {head}\n"
                f"Tree: {tree}\n{_check_conditions(tree, str(inputs['capability']))}"
                f"{readiness.RETURN_TAILS['acceptance-criterion']}\n\n"
                f"Criterion:\n\n{inputs['criterion']}").encode("utf-8")
    raise WorkError(f"compose_check_dispatch: {stage} is composed elsewhere")


def fresh_reader_criteria(artifact: str) -> list[str]:
    """The ids, in order, of the settled artifact's criteria whose text names a `Fresh reader:` line."""
    lines = artifact.splitlines(keepends=True)
    fenced = _fenced_lines(lines)
    starts, offset = [], 0
    for line in lines:
        starts.append(offset)
        offset += len(line)
    outside = {start for index, start in enumerate(starts) if index not in fenced}
    found = []
    for match in CRITERION_OPENING.finditer(artifact):
        identifier = match.group(1)
        if match.start() not in outside or identifier in found:
            continue
        # Read outside fences, as the reader's own composition reads the directive.
        try:
            criterion_reader(artifact_criterion(artifact, identifier))
        except BuilderRefused:
            continue
        found.append(identifier)
    return found


def _staged(state: WorkState) -> bool:
    """Whether the change lands in instalments, named by the handoff or shown by a merged earlier one, so no
    instalment's pull request closes the issue."""
    return getattr(state, "instalment_boundary", None) is not None or bool(getattr(state, "instalment", None))


def _handoff_inputs(state: WorkState, floor_command: str | None):
    """The affirmed brief, the settled plan and its comment, and the owed checks.

    On the mechanical lane there is no plan: every brief row is owed its own reader, and use is exempt.
    """
    brief, lane = _affirmed_review(state)
    if brief is None:
        raise BuilderRefused("brief-absent", "the change has no affirmed brief")
    if lane == ("ordinary", "mechanical"):
        rows = brief_rows.rows(brief.body)
        numbers = [number for number, _text in rows]
        if len(numbers) != len(set(numbers)):
            raise BuilderRefused("brief-rows-repeated", "the affirmed brief numbers two rows alike, so a "
                                 "row's reader can't be told which it reads")
        checks = handoff.owed_checks(criteria=[], mechanical=True, rows=rows,
                                     use_owed=False, floor_command=floor_command)
        return brief, None, None, checks
    artifact, comment = _settled_artifact_text(state, "plan-unsettled")
    try:
        artifact_use_job(artifact)
        use_owed = True
    except BuilderRefused:
        use_owed = False
    checks = handoff.owed_checks(criteria=fresh_reader_criteria(artifact), use_owed=use_owed,
                                 floor_command=floor_command)
    return brief, artifact, comment, checks


def compose_handoff_for(state: WorkState, *, branch: str, holder_root: Path, plugin_root: Path,
                        notify: str | None, floor_command: str | None, hand: dict | None = None,
                        staged: bool | None = None) -> bytes:
    """The handoff a builder of this change receives, composed from the issue's own records alone.

    The same records give the same bytes, so a handoff the builder received can be recomposed and
    compared. Design: lib/DESIGN.md#the-builder-route
    """
    brief, artifact, _comment, checks = _handoff_inputs(state, floor_command)
    allowance = github_allowance.sentence(github_allowance.allowance_for(
        "stretch", repository=state.repo, branch=branch,
        pull_request=state.pr.get("number") if state.pr else None, issue=state.issue_number),
        hand=hand is not None)
    return handoff.compose_handoff(
        brief=brief.body, artifact=artifact, lane_reason=None if artifact is not None else MECHANICAL_HANDOFF_REASON,
        checks=checks, allowance=allowance, repo=state.repo, issue=state.issue_number,
        holder_root=str(holder_root), plugin_root=str(plugin_root), notify=notify, hand=hand,
        staged=_staged(state) if staged is None else staged)


def _builder_check_inputs(args: argparse.Namespace) -> None:
    """In builder mode a check's instructions and tree are never the caller's."""
    if args.command != "run" or args.stage not in ("use", "acceptance-criterion"):
        return
    if args.dispatch is not None:
        raise BuilderRefused("builder-may-not-write-a-check's-instructions",
                             f"run {args.stage} composes its dispatch from the settled artifact")
    if args.tree_metadata is not None:
        raise BuilderRefused("stage-composes-its-own-tree",
                             f"run {args.stage} builds its tree from the settled artifact's declaration")
    if args.stage == "use" and not args.job_from_artifact:
        raise WorkError("run use in builder mode requires --job-from-artifact")


TREE_NAME_LETTERS = str.maketrans("0123456789", "ghijklmnop")
REPORT_MARKER = "tradecraft:check-report:v1"
NO_RETURN_LINE = "No return was retained; see the bundle."
REPORT_POST_ATTEMPTS = 3
# GitHub refuses a larger comment, counted in UTF-8 bytes; a check's return is bounded below it, as the
# artifact stage's is, leaving room for the marker.
COMMENT_LIMIT_BYTES = 262_144
CHECK_RETURN_BYTES = 240_000
OVERSIZED_LINE = "The return was too large to post: {size} bytes."


def _settled_artifact_text(state: WorkState, missing: str) -> tuple[str, str | None]:
    phase = state.artifact_phase or _artifact_phase(state)
    if phase.source_error:
        # The earlier settled text is kept for revision only; a check never reads it as governing.
        raise BuilderRefused("artifact-source-unusable", phase.source_error)
    marker = phase.settled_artifact
    if marker is None:
        raise BuilderRefused(missing, "the change has no settled artifact")
    return marker.body, marker.source_id


def _check_tree(state: WorkState, source: Path, artifact: str, artifact_comment: str | None,
                name: str, built_by: str | None) -> tuple[Path, Path, dict]:
    """Build a check's consumer tree from the settled artifact's declaration, in a directory the entrance names."""
    declared = artifact_tree_declaration(artifact, name)
    # No digits, so the name can never carry the change's issue or pull-request number. The tree sits in a
    # folder of its own, the reader's working space, so a reader that runs commands can write without
    # changing the tree its report is judged on.
    letters = lambda: secrets.token_hex(8).translate(TREE_NAME_LETTERS)  # noqa: E731
    output = Path(tempfile.gettempdir()) / f"tradecraft-check-{letters()}" / f"tradecraft-tree-{letters()}"
    numbers = [state.issue_number, *([state.pr["number"]] if state.pr and state.pr.get("number") else [])]
    _refuse_tree_path_naming(output, numbers)
    output.parent.mkdir()
    work = f"{state.repo}#{state.issue_number}"
    try:
        metadata = recipient_tree.create_consumer_tree(
            source=source, output=output, work=work, producer_version=records.producer_version(),
            mode=declared["mode"], paths=list(declared.get("paths") or []),
            loading_surfaces=list(declared.get("loading_surfaces") or []),
            front_page=declared.get("front_page"), root_instructions=declared.get("root_instructions"),
            directed_paths=list(declared.get("directed_paths") or []),
            exclusions=list(declared.get("exclusions") or []),
            deny_texts=list(declared.get("deny_texts") or []),
            records_home=_records_home(None))
        claim = recipient_tree.load_consumer_tree_metadata(metadata, work=work)
        root = recipient_tree.validate_consumer_tree(metadata, work=work, source=source,
                                                    records_home=_records_home(None), claim=claim)
    except recipient_tree.RecipientTreeError as exc:
        # A check whose tree can't be built leaves no folder behind, as a refused check leaves no tree.
        recipient_tree.remove_tree(output.parent)
        raise WorkError(f"the check's consumer tree could not be built: {exc}") from exc
    # Beside the tree's own record, which its digest seals: what declared it and which launch built it.
    origin = {"declaration": {"name": name, "artifact_comment": artifact_comment,
                              "sha256": declared["block_sha256"]},
              "built_by": {"dispatch_id": built_by}, "source_revision": claim.get("source_revision")}
    origins = metadata.parent.parent / "tree-origins"
    origins.mkdir(parents=True, exist_ok=True)
    records.write_json(origins / metadata.name, origin)
    return root, metadata, claim


def _change_tree(state: WorkState, source: Path, head: str, branch: str) -> tuple[Path, Path, dict]:
    """The change's own tree at head, for a criterion whose fresh reader reads the change itself.

    Built as the cold reader's reading tree is: every changed file and what its pointers name, in one
    neutral commit, with the same second check when the seat returns.
    """
    base = ((state.pr or {}).get("base") or {}).get("sha")
    if not isinstance(base, str):
        raise WorkError("a criterion read on the change's own tree needs its pull request's base")
    reading = Path(tempfile.mkdtemp(prefix="tradecraft-reading-")) / "reading"
    numbers = [state.issue_number, *([state.pr["number"]] if isinstance(state.pr.get("number"), int) else [])]
    try:
        metadata_path = cold_reader.build_tree(
            source=source, output=reading, work=f"{state.repo}#{state.issue_number}",
            producer_version=records.producer_version(), base_tip=base, head=head, covered=None,
            branch=branch, numbers=numbers, records_home=_records_home(None))
        metadata = cold_reader.load_metadata(metadata_path)
    except cold_reader.ColdReaderError as exc:
        recipient_tree.remove_tree(reading.parent)
        raise WorkError(f"the change's tree could not be built for the criterion: {exc}") from exc
    return Path(metadata["tree_root"]), metadata_path, metadata


def _tree_held(state: WorkState, source: Path, metadata: Path, claim: dict) -> bool:
    """The second check of a check's tree, when its seat returns: unedited, and the source still at its revision."""
    try:
        recipient_tree.validate_consumer_tree(metadata, work=f"{state.repo}#{state.issue_number}",
                                              source=source, records_home=_records_home(None), claim=claim)
    except recipient_tree.RecipientTreeError:
        return False
    return True


def _framed_recipient_run(captured: bytearray):
    """A recipient runner that forwards the launcher's stdout and keeps it, so its return frame can be read."""
    def runner(command, *, timeout, cleanup_deadline, on_tick=None):
        # Forwarding is safe here though the inherited wait avoids it: the frame can only be read from a
        # captured stream, and what it forwards to is the builder's own tool pipe, whose timeout bounds a
        # stalled reader.
        def forward(name, chunk):
            if name == "stdout":
                captured.extend(chunk)
                sys.stdout.buffer.write(chunk)
                sys.stdout.buffer.flush()
            else:
                sys.stderr.buffer.write(chunk)
                sys.stderr.buffer.flush()
        # The wait follows the launcher's window, as the inherited wait does, so the recipient keeps its whole limit.
        return seat_process.run_process(command, input=b"", cwd=str(Path.cwd()), timeout=timeout,
                                        on_output=forward, cleanup_deadline=cleanup_deadline,
                                        on_window=on_tick)
    return runner


def check_report_body(*, stage: str, frame: dict | None, head: str, tree: str,
                      criterion: str | None, row: int | None = None, declared: bool = False) -> str:
    """The comment the entrance posts: the marker, a blank line, and the frame's return bytes."""
    frame = frame or {}
    attributes = [f"stage={stage}", f"dispatch={frame.get('dispatch_id') or 'unknown'}", f"head={head}",
                  f"dispatch_sha256={frame.get('dispatch_sha256') or 'unknown'}", f"tree={tree}",
                  # A seat whose launcher left no frame proved no staffing, so it is never `qualified`.
                  f"staffing_status={frame.get('staffing_status') or 'degraded'}"]
    if frame.get("same_vendor_reason"):
        attributes.append(f"same_vendor_reason={frame['same_vendor_reason']}")
    if criterion:
        attributes.append(f"criterion={criterion}")
    if row is not None:
        attributes.append(f"row={row}")
    if declared:
        # The seat was staffed against a vendor the owner declared, not one a launch log observed.
        attributes.append("builder_vendor=declared")
    attributes.append(f"outcome={frame.get('outcome') or 'error'}")
    returned = frame.get("return") or b""
    text = returned.decode("utf-8", "replace") if returned else NO_RETURN_LINE
    return f"<!-- {REPORT_MARKER} {' '.join(attributes)} -->\n\n{text}"


def _post_check_report(github, state: WorkState, body: str) -> dict[str, object]:
    """Post a builder check's report, retried within the run because a report posted later would be
    read from the store, which the builder can write. A post that landed but answered with an error
    is posted again: the two comments are byte-identical and name one bundle, so both count or
    neither does, and counting a bundle's findings once is for the gates that read the reports."""
    endpoint = f"repos/{state.repo}/issues/{state.issue_number}/comments"
    status = "posted"
    if len(body.encode("utf-8")) > COMMENT_LIMIT_BYTES:
        # GitHub would refuse it on every attempt, so the marker goes up with the return's size, and doesn't count.
        marker, _, returned = body.partition("\n\n")
        body = f"{marker}\n\n{OVERSIZED_LINE.format(size=len(returned.encode('utf-8')))}"
        status = "check-report-oversized"
    posted = _post_comment(github, endpoint, body)
    return {"status": status, **posted} if "comment" in posted else {"status": "check-report-unposted", **posted}


def _post_comment(github, endpoint: str, body: str) -> dict[str, object]:
    """One comment posted in up to REPORT_POST_ATTEMPTS tries: its ``comment`` id, or the ``errors``."""
    errors = []
    for _attempt in range(REPORT_POST_ATTEMPTS):
        try:
            posted = github.post(endpoint, {"body": body})
            return {"comment": posted.get("id") if isinstance(posted, dict) else None}
        except (OSError, ValueError, WorkError) as exc:
            errors.append(str(exc))
    return {"errors": errors}


def _holding_launch_holder_session(builder: dict) -> str:
    """The holder session the builder's own launch names: a launch's request, or a hand record's handoff.

    A builder never names it on its command line, because the registration check it passes is the holder's.
    """
    request = builder.get("request")
    try:
        record = json.loads(Path(str(request)).read_bytes())
    except (OSError, ValueError) as exc:
        raise WorkError(f"the holding stretch launch's request {request} could not be read: {exc}") from exc
    handoff = record.get("handoff") if isinstance(record, dict) else None
    session = (record.get("holder_session_id") if isinstance(record, dict) else None) or (
        handoff.get("holder_session_id") if isinstance(handoff, dict) else None)
    if not isinstance(session, str) or not session.strip():
        raise WorkError(f"the holding stretch launch's request {request} names no holder session")
    return session


def _holding_launch_request(builder: dict) -> dict:
    request = builder.get("request")
    try:
        record = json.loads(Path(str(request)).read_bytes())
    except (OSError, ValueError) as exc:
        raise WorkError(f"the holding stretch launch's request {request} could not be read: {exc}") from exc
    if not isinstance(record, dict):
        raise WorkError(f"the holding stretch launch's request {request} is not an object")
    return record


def check_outlasts(latest_return_seconds: float, cap_seconds: float, ceiling_ms: int,
                   spent_seconds: float = 0.0) -> dict | None:
    # The shell would cut a check past the ceiling only at its end, with nothing posted.
    # Design: lib/DESIGN.md#the-builder-route
    limit = ceiling_ms / 1000
    if latest_return_seconds <= limit:
        return None
    return {"command_limit_seconds": limit, "latest_return_seconds": latest_return_seconds,
            "longest_timeout_seconds": lifecycle.longest_limit(limit - spent_seconds - cap_seconds)}


def _builder_command_ceiling_ms(*, say: bool = False) -> int | None:
    # A record that can't be read gives none: the guard saves a wasted run and is no authority over it.
    builder = builder_mode()
    if builder is None:
        return None
    try:
        # The ceiling the launcher applied, as it recorded it; the environment isn't the entrance's to read.
        controls = _holding_launch_request(builder).get("launch_controls")
    except WorkError as exc:
        if say:
            print(f"work: the builder's one-command limit was not read, so this check's length was not compared "
                  f"with it: {exc}", flush=True)
        return None
    ceiling = controls.get("command_ceiling_ms") if isinstance(controls, dict) else None
    return None if isinstance(ceiling, bool) or not isinstance(ceiling, int) or ceiling <= 0 else ceiling


def _outlasting_detail(stage: str, found: dict, ceiling: int, what: str) -> str:
    longest = found["longest_timeout_seconds"]
    # The plan's figure is the check's: a limit cut below it runs a different check, so that case is a stop.
    return (f"run {stage}: {what} {found['latest_return_seconds']:g} seconds after the call, past this builder's "
            f"one-command limit of {found['command_limit_seconds']:g} seconds ({ceiling} ms), so the shell would "
            "cut it before it returns; nothing more was made. "
            + (f"The longest --timeout-seconds that fits at this cap is {longest:g}. Give the check a limit that "
               "fits only where the settled plan allows one; where its figure is longer, the check can't be run as "
               "planned in one command, which the handoff's stop rule reports as a `cannot-launch` stop naming this "
               "check." if longest is not None else
               "No --timeout-seconds fits at this cap, so the check can't be run in one command, which the "
               "handoff's stop rule reports as a `cannot-launch` stop naming this check."))


def _refuse_outlasting_check(args: argparse.Namespace, window: dict) -> None:
    ceiling = _builder_command_ceiling_ms(say=True)
    if ceiling is None:
        return
    cap = (window.get("preflight_cap") or {}).get("seconds") or 0.0
    found = check_outlasts(window["latest_return_seconds"], cap, ceiling)
    if found is not None:
        raise BuilderRefused("check-outlasts-command-limit",
                             _outlasting_detail(args.stage, found, ceiling, "this check's latest return is"))


def _later_reader_outlasts(deadline) -> str | None:
    ceiling = _builder_command_ceiling_ms()
    opened = lifecycle.current_deadline()
    if ceiling is None or opened is None:
        return None
    spent = time.monotonic() - opened.started
    found = check_outlasts(spent + deadline.latest_return_seconds(), deadline.cap or 0.0, ceiling, spent)
    return None if found is None else _outlasting_detail(
        "cold-reader", found, ceiling, "a replacement reader launched now would return as late as")


def _holding_launch_vendor(builder: dict) -> tuple[str, str]:
    """The builder's vendor, from its own launch's request record: a first launch has no completed bundle.

    A hand-started builder's is the vendor the owner declared, as recorded, whatever its name.
    """
    record = _holding_launch_request(builder)
    vendor = (record.get("requested") or {}).get("vendor")
    declared = record.get("started_by") == "hand"
    if not isinstance(vendor, str) or not vendor.strip() or (not declared and vendor not in ("claude", "codex")):
        raise WorkError(f"the holding stretch launch's request {builder.get('request')} names no vendor")
    return vendor, f"holding stretch launch request {builder.get('request')}"


def _declared_builder(builder: dict | None) -> bool:
    """Whether the builder's vendor is one the owner declared for a hand-started builder, not one observed."""
    return builder is not None and _holding_launch_request(builder).get("started_by") == "hand"


def _seat_staffing(builder: dict | None, own_vendor: str, seat_vendor: str,
                   launched_reason: str | None) -> tuple[str, list[str]]:
    """The seat's comparison vendor and its staffing arguments against the builder's vendor.

    A declared vendor is compared ignoring case: equal to the seat's, the seat is degraded for that reason. The
    reason is always passed, since a seat that falls back to the declared vendor is degraded for it too, and the
    launcher records a reason only for a degraded seat.
    """
    if not _declared_builder(builder):
        return own_vendor, ["--same-vendor-reason", launched_reason] if launched_reason else []
    return own_vendor.strip().lower(), ["--builder-vendor-source", "declared",
                                        "--same-vendor-reason", "declared-builder-vendor"]


def _row_to_read(state: WorkState, args: argparse.Namespace, builder: dict | None) -> tuple[int, str] | None:
    """The brief row a row reader reads, refused before any tree, bundle or write where it can't be read."""
    row = getattr(args, "row", None)
    if row is None or args.stage != "acceptance-criterion":
        return None
    if builder is None:
        raise BuilderRefused("stage-not-the-builders", "run acceptance-criterion --row is a builder's check on "
                             "the mechanical lane; the holder launches criteria by --criterion")
    if args.criterion is not None:
        raise BuilderRefused("row-and-criterion", "give --row or --criterion, not both")
    brief, lane = _affirmed_review(state)
    if lane != ("ordinary", "mechanical"):
        raise BuilderRefused("row-reader-off-lane", "a row reader runs only on the ordinary / mechanical lane; "
                             "on any other lane the settled plan's criteria carry the rows")
    text = dict(brief_rows.rows(brief.body)).get(row) if brief is not None else None
    if text is None:
        raise BuilderRefused("brief-row-absent", f"the affirmed brief has no row {row}")
    return row, text


def _builder_check(state: WorkState, args: argparse.Namespace, root: Path, github,
                   timeout_argument: str, rules: dict[str, object] | None = None,
                   use_rules_path: Path | None = None) -> int:
    """A use or criterion check whose dispatch and tree come from the settled artifact, never its caller.

    It passes the holds a named stage passes before anything is built or launched. In builder mode
    the entrance posts the seat's report from the launcher's frame inside this run.
    Design: lib/DESIGN.md#a-builders-own-checks-and-writes
    """
    stage = args.stage
    builder = builder_mode()
    row = _row_to_read(state, args, builder)
    if state.raw_output is None and rules is not None:
        _evaluate_raw_output(state, rules, str(use_rules_path or "selected change-proof policy"))
    if state.validated_markers is None:
        validate_marker_claims(state)
    named = Decision(stage, True, None, "holder-named-stage", "")
    for refused in (_launch_account_refusal(state, stage), _version_refusal(state, named)):
        if refused is not None:
            _emit_report(_reported_decision(state, refused).as_dict(), state)
            return 0
    # As the use stage does: a conflicted or behind branch goes to catch-up before any check of it.
    sync = _synchronization_decision(state)
    if sync is not None:
        _emit_report(_reported_decision(state, sync).as_dict(), state)
        return 0
    resolved = resolve_implementation_root(root, state.repo, state.issue_number, state.instalment)
    if resolved is None:
        raise WorkError(f"no active implementation registration matches {state.repo}#{state.issue_number}")
    source = resolved[0]
    if builder is not None and not _same_path(source, Path(str(builder.get("root")))):
        raise BuilderRefused("builder-root-mismatch", f"the selected implementation root {source} is not "
                             f"the launch's {builder.get('root')}")
    head = _git(["rev-parse", "HEAD"], source).stdout.decode("ascii").strip()
    if stage == "use":
        artifact, comment = _settled_artifact_text(state, "artifact-use-job-absent")
        job = artifact_use_job(artifact)
        tree_name, capability, criterion_id = "use", "execute", None
    elif row is not None:
        # The row's reader reads the change's own tree at head; nothing the builder names changes either.
        tree_name, capability, criterion_id = None, "read", None
    else:
        criterion_id = args.criterion
        if not criterion_id:
            raise WorkError("run acceptance-criterion requires --criterion ID")
        artifact, comment = _settled_artifact_text(state, "artifact-criterion-unresolved")
        criterion = artifact_criterion(artifact, criterion_id)
        capability, tree_name = criterion_reader(criterion)
    # Every refusal comes before the tree is built, so a refused check leaves no tree or origin behind.
    own_vendor, own_vendor_source = (_holding_launch_vendor(builder) if builder is not None else
                                     _producer_vendor(state, RESUME_SOURCE_STAGES["build"] | {"stretch"},
                                                      revision=head, source_root=source))
    # The use consumer's staffing plan, with its fallback against the builder's vendor, as the use
    # stage prints it; a criterion reader is staffed the same way.
    launch_plan = _launch_plan(state, Decision("use", True, None, "holder-named-stage", ""),
                               resolve_comparison=False)
    own_vendor, staffing = _seat_staffing(builder, own_vendor, "claude", "owner-selected-claude-implementer"
                                          if own_vendor == "claude" else None)
    launch_plan["fallback"] = {**launch_plan["vendors"].get(own_vendor, {"vendor": own_vendor}),
                               **dispatch_seat.fallback_plan("claude", own_vendor, capability),
                               "comparison_vendor_source": own_vendor_source}
    if tree_name is None:
        consumer_root, metadata, reading = _change_tree(state, source, head, resolved[1])
        held_now = lambda: cold_reader.tree_held(reading, source)  # noqa: E731
    else:
        consumer_root, metadata, claim = _check_tree(state, source, artifact, comment, tree_name,
                                                     builder["dispatch_id"] if builder else None)
        held_now = lambda: _tree_held(state, source, metadata, claim)  # noqa: E731
    inputs = ({"job": job, "head": head, "tree": consumer_root} if stage == "use" else
              {"row": row[0], "row_text": row[1], "head": head, "tree": consumer_root} if row is not None else
              {"criterion": criterion, "capability": capability, "head": head, "tree": consumer_root})
    dispatch_bytes = compose_check_dispatch(stage, inputs)
    with tempfile.TemporaryDirectory(prefix="tradecraft-check-") as temporary:
        dispatch = Path(temporary) / "dispatch.md"
        dispatch.write_bytes(dispatch_bytes)
        setting_resolution.print_plan(launch_plan, label="work")
        here = Path(__file__).resolve().parent
        command = [
            sys.executable, str(here / "dispatch_seat.py"),
            "--dispatch", str(dispatch), "--root", str(consumer_root),
            # A use consumer's neutral root cannot identify its holder. Design: lib/DESIGN.md#the-launchs-working-copies-and-branches
            *(["--comparison-holder-root", str(root)] if stage == "use" else []),
            "--work", f"{state.repo}#{state.issue_number}", "--stage", stage,
            "--settings-source", f"work entrance {stage} route",
            "--settings-scope", "use-consumer" if stage == "use" else "criterion-reader",
            "--vendor", "claude", "--own-vendor", own_vendor, "--own-vendor-source", own_vendor_source,
            "--classification", "cold", "--requires", capability, "--timeout-seconds", timeout_argument,
            "--return-frame", *staffing,
            *(["--launched-by-dispatch", builder["dispatch_id"], "--dispatch-origin", "entrance",
               *(["--launched-by-session", builder["session_id"]] if builder.get("session_id") else [])]
              if builder else []),
            *_seat_launch_arguments(state, "use-consumer", "cold", claude_path=args.claude,
                                    codex_path=args.codex, plan=launch_plan),
        ]
        captured = bytearray()
        code = _invoke_recipient(command, lifecycle.current_deadline(), runner=_framed_recipient_run(captured))
    frame = dispatch_seat.read_return_frame(bytes(captured))
    held = held_now()
    body = check_report_body(stage=stage, frame=frame, head=head, tree="held" if held else "changed",
                             criterion=criterion_id, row=row[0] if row is not None else None,
                             declared=_declared_builder(builder))
    posted = _post_check_report(github, state, body) if builder else {"status": "not-posted-outside-builder-mode"}
    _emit_report({"stage": stage, "recipient_returned": True, "head": head,
                  "tree": "held" if held else "changed", "tree_metadata": str(metadata),
                  "frame": None if frame is None else {k: v for k, v in frame.items() if k != "return"},
                  "check_report": posted}, state)
    return code if posted["status"] not in REPORT_NOT_COUNTED else 1


CHECK_STAGES = frozenset({"use", "acceptance-criterion", "cold-reader"})
# A launch whose report never landed, or landed without its return, counts for nothing, and its run exits nonzero.
REPORT_NOT_COUNTED = frozenset({"check-report-unposted", "check-report-oversized"})
REPORT_MARKER_LINE = re.compile(r"\A<!--\s*tradecraft:check-report:v1\s+(.*?)\s*-->\n\n", re.S)


def _bundle_file(run_path: Path, suffix: str) -> Path:
    return run_path.with_name(run_path.name[:-len(".run.json")] + suffix)


def recompose_check(state: WorkState, request: dict) -> tuple[bytes | None, str | None, str]:
    """The dispatch the entrance would compose for a builder's check bundle, its head, and why not when it can't.

    Use and criterion checks are recomposed from the current settled artifact and the tree record the
    bundle's root names; a reading from its reading record and the entrance's own standard.
    """
    root = request.get("root")
    if not isinstance(root, str):
        return None, None, "the bundle names no tree"
    home = _records_home(None)
    stage = request.get("stage")
    try:
        if stage == "cold-reader":
            return _recompose_reading(state, Path(root), home)
        try:
            claim = recipient_tree.load_consumer_tree_metadata(
                recipient_tree.record_path(Path(root), home), work=f"{state.repo}#{state.issue_number}")
            head = claim.get("source_revision")
        except recipient_tree.RecipientTreeError:
            if stage != "acceptance-criterion":
                raise
            # A criterion read on the change's own tree has a reading record instead.
            head = cold_reader.load_metadata(cold_reader.reading_record(Path(root), home)).get("head")
        if stage == "acceptance-criterion":
            dispatch = _bundle_file(Path(request["_run_path"]), ".dispatch.bin").read_bytes().decode(
                "utf-8", "replace")
            # A row reader's change is on the mechanical lane, which has no settled artifact to look up.
            if dispatch.startswith(ROW_PREAMBLE):
                return _recompose_row(state, dispatch, head, Path(root))
        artifact, _comment = _settled_artifact_text(state, "artifact-use-job-absent")
        if stage == "use":
            stale = _stale_declaration(artifact, Path(root), home, "use")
            if stale:
                return None, head, stale
            return compose_check_dispatch("use", {"job": artifact_use_job(artifact), "head": head,
                                                  "tree": Path(root)}), head, ""
        named = CRITERION_OPENING.search(dispatch.split("\nCriterion:\n\n", 1)[-1])
        if named is None:
            return None, head, "the dispatch names no criterion"
        criterion = artifact_criterion(artifact, named.group(1))
        capability, tree_name = criterion_reader(criterion)
        stale = _stale_declaration(artifact, Path(root), home, tree_name) if tree_name else ""
        if stale:
            return None, head, stale
        return compose_check_dispatch("acceptance-criterion", {
            "criterion": criterion, "capability": capability, "head": head, "tree": Path(root)}), head, ""
    except (OSError, ValueError, KeyError, WorkError, recipient_tree.RecipientTreeError,
            cold_reader.ColdReaderError) as exc:
        return None, None, str(exc)


def _recompose_row(state: WorkState, dispatch: str, head: str | None,
                   root: Path) -> tuple[bytes | None, str | None, str]:
    """A row reader's dispatch, recomposed from the row it names and the affirmed brief as it stands."""
    named = ROW_DISPATCH.search(dispatch)
    if named is None:
        return None, head, "the dispatch names no row"
    brief, lane = _affirmed_review(state)
    if lane != ("ordinary", "mechanical"):
        return None, head, "the change is not on the mechanical lane"
    text = dict(brief_rows.rows(brief.body)).get(int(named.group(1))) if brief is not None else None
    if text is None:
        return None, head, f"the affirmed brief has no row {named.group(1)}"
    return compose_check_dispatch("acceptance-criterion", {"row": int(named.group(1)), "row_text": text,
                                                           "head": head, "tree": root}), head, ""


def _stale_declaration(artifact: str, root: Path, home: Path, name: str) -> str:
    """Why a check's tree wasn't built from the current artifact's declaration of ``name``, or ''."""
    metadata = recipient_tree.record_path(root, home)
    try:
        origin = json.loads((metadata.parent.parent / "tree-origins" / metadata.name).read_bytes())
        declared = origin["declaration"]
    except (OSError, ValueError, KeyError, TypeError):
        return "the tree's origin record is missing"
    if declared.get("name") != name:
        return f"the tree was built from declaration {declared.get('name')}, not {name}"
    if declared.get("sha256") != artifact_tree_declaration(artifact, name)["block_sha256"]:
        return f"the tree was built from an earlier declaration {name}"
    return ""


def _recompose_reading(state: WorkState, root: Path, home: Path) -> tuple[bytes | None, str | None, str]:
    """A reading's prompt, rebuilt from its sealed reading record and a diff regenerated from the source.

    The kept diff sits in the store, which a builder's shell can write, so it is never trusted here.
    """
    metadata = cold_reader.load_metadata(cold_reader.reading_record(root, home))
    head, base = metadata.get("head"), metadata.get("base")
    if os.path.normcase(str(Path(metadata.get("tree_root", "")).resolve())) != os.path.normcase(str(root.resolve())):
        return None, head, "the reading record names another tree"
    source = getattr(state, "holder_root", None)
    if source is None:
        return None, head, "no source to regenerate the reading's diff from"
    present = cold_reader.current(Path(source), base, head)
    covered = sorted(metadata.get("coverage") or {})
    outside = [path for path in covered if path not in present["change_set"]]
    if outside or present["base"] != base:
        return None, head, "the reading's coverage is not in the change set at its base and head"
    # Read as the launch reads its kept diff, text-mode, so the same bytes compose the same prompt.
    diff = None if metadata.get("diff") != "inline" else cold_reader.reading_diff(
        Path(source), base, head, covered, raw=metadata.get("schema_version") in cold_reader.SEALED_VERSIONS).decode(
        "utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    # A reread's excerpts come from its sealed lines and the source at its head, never from a kept file.
    excerpts = (cold_reader.reading_excerpts(Path(source), metadata)
                if metadata.get("excerpts") == "inline" else None)
    standard = (Path(__file__).resolve().parent.parent / "skills" / "authoring" / "references"
                / "code-reasons.md").read_text("utf-8")
    return cold_reader.compose_prompt(metadata, standard, diff, excerpts), head, ""


def builder_checks(state: WorkState) -> dict[str, object] | None:
    """Each builder check bundle's dispatch against its recomposition, and which posted reports count.

    A report counts only when its digest is the recomposed dispatch's, its bundle is a stretch
    builder's of this work, its stage, head, staffing and outcome are the bundle's, its tree held,
    and the store's return equals the posted text. Nothing here gates a stage.
    Design: lib/DESIGN.md#a-builders-own-checks-and-writes
    """
    store = state.record_root or records.default_record_root()
    work = f"{state.repo}#{state.issue_number}"
    mentions = [c for c in state.issue_comments if isinstance(c.get("body"), str)
                and REPORT_MARKER in c["body"]]
    # Only a comment that opens on the unquoted marker posts a report; one that quotes it is set aside.
    comments = [c for c in mentions if _posts_check_report(c["body"])]
    quotations = [_report_quotation(state, c) for c in mentions if not _posts_check_report(c["body"])]
    rows = lifecycle.launch_bundles(store, work, CHECK_STAGES | {"stretch"})
    stretches = {request.get("dispatch_id") for _o, _p, request, _r in rows if request.get("stage") == "stretch"}
    hand_started = {request.get("dispatch_id") for _o, _p, request, _r in rows
                    if request.get("stage") == "stretch" and request.get("started_by") == "hand"}
    bundles = {}
    for _order, run_path, request, run in rows:
        if request.get("stage") in CHECK_STAGES and isinstance(request.get("launched_by"), dict):
            bundles[request.get("dispatch_id")] = (Path(run_path), {**request, "_run_path": str(run_path)}, run or {})
    if not bundles and not mentions:
        return None
    dispatches, recomposed = [], {}
    for dispatch_id, (run_path, request, _run) in bundles.items():
        composed, head, problem = recompose_check(state, request)
        try:
            actual = _bundle_file(run_path, ".dispatch.bin").read_bytes()
        except OSError:
            actual = None
        status = "composed" if composed is not None and actual == composed else "differs"
        recomposed[dispatch_id] = (composed, head, status)
        dispatches.append({"bundle": str(run_path), "stage": request.get("stage"), "status": status,
                           "dispatch": dispatch_id, "outcome": (_run or {}).get("outcome"),
                           "builder": request["launched_by"].get("dispatch_id"),
                           **({"reason": problem} if problem else {})})
    reports = []
    config = getattr(state, "config", None)
    producers = config.marker_producers if config is not None else frozenset()
    for comment in comments:
        found = REPORT_MARKER_LINE.match(comment["body"])
        attributes = dict(part.split("=", 1) for part in found.group(1).split() if "=" in part) if found else {}
        reasons = []
        if _author(comment) not in {producer.lower() for producer in producers}:
            # The entrance posts under a configured marker-producer login; any other author is a claim.
            reasons.append("not from a configured marker producer")
        bundle = bundles.get(attributes.get("dispatch"))
        if found is None:
            reasons.append("malformed")
        elif bundle is None:
            reasons.append("names no builder check bundle")
        else:
            run_path, request, run = bundle
            composed, head, status = recomposed[attributes["dispatch"]]
            if status != "composed" or attributes.get("dispatch_sha256") != hashlib.sha256(composed).hexdigest():
                reasons.append("dispatch does not recompose")
            if request["launched_by"].get("dispatch_id") not in stretches:
                reasons.append("not a stretch builder's of this work")
            expected = {"stage": request.get("stage"), "head": head, "outcome": run.get("outcome"),
                        "staffing_status": run.get("staffing_status"),
                        # Absent on both sides where the bundle has no reason, as the frame posts it.
                        "same_vendor_reason": (run.get("staffing_qualification") or {}).get("same_vendor_reason")}
            reasons.extend(f"{key} differs" for key, value in expected.items() if attributes.get(key) != value)
            # The row and criterion a report names are its dispatch's own, as the composed dispatch states them.
            dispatched = (composed.decode("utf-8", "replace")
                          if composed is not None and request.get("stage") == "acceptance-criterion" else "")
            row = ROW_DISPATCH.search(dispatched) if dispatched.startswith(ROW_PREAMBLE) else None
            criterion = (CRITERION_OPENING.search(dispatched.split("\nCriterion:\n\n", 1)[-1])
                         if dispatched.startswith(CRITERION_PREAMBLE) else None)
            if attributes.get("row") != (row.group(1) if row else None):
                reasons.append("row differs")
            if attributes.get("criterion") != (criterion.group(1) if criterion else None):
                reasons.append("criterion differs")
            # A declared builder vendor is lawful only where the seat was staffed against a hand-started record.
            if "builder_vendor" in attributes and request["launched_by"].get("dispatch_id") not in hand_started:
                reasons.append("builder_vendor outside a hand-started record")
            if attributes.get("tree") != "held":
                reasons.append("tree=changed")
            try:
                stored = _bundle_file(run_path, ".source.bin").read_bytes().decode("utf-8", "replace")
            except OSError:
                stored = NO_RETURN_LINE
            posted_text = comment["body"][found.end():]
            if re.fullmatch(re.escape(OVERSIZED_LINE).replace(r"\{size\}", "[0-9]+"), posted_text):
                reasons.append("return too large to post")
            elif stored != posted_text:
                reasons.append("store-and-posted-differ")
        # The builder is named whatever the reasons, so a differing report still reaches row check 3.2.
        entry = {"comment": comment.get("id"), "dispatch": attributes.get("dispatch"),
                 "counts": not reasons, "invalid": reasons,
                 "builder": bundle[1]["launched_by"].get("dispatch_id") if bundle else None}
        if not reasons:
            # A counting report's findings, read from the return tail its composed dispatch fixed.
            stage = bundle[1].get("stage")
            # A reading's flags are placed from the sealed record its dispatch recomposed from, so a flag outside
            # the change is listed apart and no record owes it an entry.
            record = (_report_reading_record(bundle[1], getattr(state, "holder_root", None))
                      if stage == "cold-reader" else None)
            counted = (readiness.report_findings(stage, posted_text, record, getattr(state, "holder_root", None))
                       if stage in readiness.RETURN_TAILS else [])
            entry.update({"stage": stage, "head": attributes.get("head"), "criterion": attributes.get("criterion"),
                          "row": int(attributes["row"]) if str(attributes.get("row", "")).isdigit() else None,
                          "outcome": attributes.get("outcome"),
                          "findings": [item["finding"] for item in counted], "finding_texts": [
                              item.get("text") for item in counted]})
            if record is not None and not cold_reader.account_errors(record, posted_text):
                entry["outside"] = cold_reader.counted_findings(
                    record, posted_text, getattr(state, "holder_root", None))[1]
                # Each earlier flag with the reread's verdict on it, so a check-in counts a flag not answered
                # round after round. Design: lib/DESIGN.md#the-builder-route
                mode = cold_reader.mode_of(record)
                verdicts = cold_reader.parse_account(posted_text, mode)["verdicts"]
                # The round names the readers launched together for one reading, so a check-in counts a
                # two-seat first reading as one round.
                entry["reading"] = {"mode": mode, "round": record.get("round"), "earlier": [
                    {"id": flag["id"], "flag": cold_reader.flag_line(flag),
                     "verdict": (verdicts.get(flag["id"]) or {}).get("verdict")}
                    for flag in record.get("earlier_flags") or []]}
        reports.append(entry)
    return {"check_dispatches": dispatches, "check_reports": reports, "quotations": quotations}


def _report_reading_record(request: dict, source: Path | None) -> dict | None:
    """The sealed reading record a cold-reader bundle's tree names, or None where it can't be trusted.

    The record sits in the store, which a builder's shell can write, so its lines count only once they
    are recomputed from the source; otherwise every flag the report lists stays a finding.
    """
    try:
        record = cold_reader.load_metadata(cold_reader.reading_record(Path(request["root"]), _records_home(None)))
    except (KeyError, TypeError, OSError, cold_reader.ColdReaderError):
        return None
    return record if source is not None and cold_reader.lines_hold(record, Path(source)) else None


def _posts_check_report(body: str) -> bool:
    """Whether a comment's first content is the unquoted check-report marker, as the entrance posts it."""
    span = _first_content_span(body)
    if span is None:
        return False
    masked = _mask_markdown_quotations(body)
    return any((found.start(), found.end()) == span and found.group(1).lower() == "check-report"
               for found in MARKER.finditer(masked))


def _report_quotation(state: WorkState, comment: dict[str, object]) -> dict[str, object]:
    identity, timestamp, url = comment.get("id"), comment.get("created_at"), comment.get("html_url")
    return {"name": "check-report", "source": {
        "kind": "issue-comment", "repository": state.repo, "id": identity, "url": url,
        "author": _author(comment), "timestamp": timestamp}}


def _head_contains(state: WorkState) -> tuple[Callable[[str], bool | None], dict[str, str]]:
    """Whether a commit is the pull request's head or an ancestor of it, asked of GitHub once per commit in
    a reading.

    The builder's commits live on its pushed branch, so the holder's checkout needn't hold them. An answer
    GitHub can't give is None, never True, and its error is kept by commit.
    """
    head, answers, errors = _head_sha(state), {}, {}

    def reachable(commit: str) -> bool | None:
        if commit == head:
            return True
        if commit not in answers:
            try:
                compared = GitHubREST().get(f"repos/{state.repo}/compare/{commit}...{head}")
                status = compared.get("status") if isinstance(compared, dict) else None
                answers[commit] = status in ("ahead", "identical") if status else None
                if status is None:
                    errors[commit] = "GitHub's comparison named no status"
            except WorkError as exc:
                # GitHub knows no such commit on this repository: it can't be in the head.
                answers[commit] = False if getattr(exc, "http_status", None) in (404, 422) else None
                if answers[commit] is None:
                    errors[commit] = str(exc)
        return answers[commit]

    return reachable, errors


def _launch_log_form(run_path: Path) -> str | None:
    """The form the launch's last attempt wrote its log in, as its run record names it."""
    attempts = [attempt for attempt in (_json_object(run_path) or {}).get("attempts") or ()
                if isinstance(attempt, dict)]
    return attempts[-1].get("source_format") if attempts else None


def _readiness_vendor_model(payload: dict, request: dict, run_path: Path | None) -> dict[str, object]:
    """The vendor and model that built, observed in the builder's own log where it can be read, else declared."""
    builder = payload.get("builder") or {}
    declared = {"vendor": builder.get("vendor"), "model": builder.get("model")}
    observed, log, reason = None, "absent", None
    if request.get("started_by") == "hand":
        usage = builder.get("usage_log")
        if isinstance(usage, str) and usage.strip() and Path(usage).is_file():
            # The path is the builder's to declare; it is only read, to observe the pair.
            seen = change_cost.hand_started_vendor_model(Path(usage), declared["vendor"])
            if seen.get("status") == "observed":
                observed = {"vendor": seen.get("vendor"), "model": seen.get("model"), "models": seen.get("models")}
            else:
                log, reason = "unreadable", seen.get("reason")
        else:
            reason = "the readiness record names no usage log that exists"
    else:
        vendor = (request.get("requested") or {}).get("vendor")
        stdout = _bundle_file(run_path, f".{vendor}.stdout.log") if run_path is not None else None
        try:
            raw = stdout.read_bytes() if stdout is not None and stdout.exists() else None
        except OSError as exc:
            raw, reason = None, f"the launch's log could not be read: {exc}"
        if raw is not None and vendor == "codex" and _launch_log_form(run_path) == codex_log.FORM:
            # A launched Codex builder's log is the app-server's stream, read in its own form; one naming no model
            # leaves the declared pair. Design: lib/DESIGN.md#a-codex-builder
            model = codex_log.read(raw).model
            if model:
                observed = {"vendor": vendor, "model": model, "models": [model]}
            else:
                log, reason = "unreadable", "the launch's Codex stream names no model"
        elif raw is not None:
            models = records.runtime_evidence(str(vendor), raw, "fresh").get("reported_models") or []
            if models:
                observed = {"vendor": vendor, "model": models[0] if len(models) == 1 else None, "models": models}
            else:
                log, reason = "unreadable", "the launch's log reports no model"
        elif reason is None:
            reason = "the launch left no log"
        else:
            log = "unreadable"
    if observed is not None:
        differs = (str(declared["vendor"] or "").lower() != str(observed["vendor"] or "").lower()
                   or (observed["model"] is not None and declared["model"] != observed["model"]))
        return {"source": "observed", "log": "readable", **observed,
                "declared_differs": declared if differs else None}
    return {"source": "declared", "log": log, "reason": reason, **declared, "declared_differs": None}


def readiness_reading(state: WorkState, checks: dict[str, object] | None) -> dict[str, object] | None:
    """The governing readiness record, read against the check reports its builder launched.

    The builder route's decision, refusals and handoff read it. Each fixed finding's commit is asked of
    GitHub against the head. Design: lib/DESIGN.md#the-builder-route
    """
    posted = [marker for marker in state.issue_markers if marker.name == "readiness"
              and marker.surface == "issue-comment" and _attribute_error(marker) is None]
    # Validation drops an unlawful record before this reads the markers, so its reason is kept from there.
    invalid = [{"comment": claim.get("source_id"), "reason": claim.get("reason")}
               for claim in state.invalid_marker_claims if claim.get("name") == "readiness"]
    if not posted and not invalid:
        return None
    lawful = [marker for marker in posted if _marker_value_error(marker) is None]
    invalid += [{"comment": marker.source_id, "reason": _marker_value_error(marker)}
                for marker in posted if _marker_value_error(marker) is not None]
    # A resume is its own record under a new dispatch.
    stretches = {request.get("dispatch_id") for request in _term_stretches(state)}
    invalid += [{"comment": marker.source_id, "reason": "dispatch is no stretch of this term"}
                for marker in lawful if marker.attributes["dispatch"] not in stretches]
    lawful = [marker for marker in lawful if marker.attributes["dispatch"] in stretches]
    if not lawful:
        return {"record": None, "invalid": invalid}
    record = max(lawful, key=_source_order)
    values = record.attributes
    payload = readiness.payload(record.body, values["status"])
    dispatch = values["dispatch"]
    checks = checks or {}
    named = {entry.get("report") for entry in payload["checks"]}
    reports = [{"report": int(entry["comment"]) if str(entry["comment"]).isdigit() else entry["comment"],
                "stage": entry["stage"], "findings": entry["findings"],
                "named": entry["comment"] in named or str(entry["comment"]) in {str(n) for n in named}}
               for entry in checks.get("check_reports", [])
               if entry.get("counts") and entry.get("builder") in stretches]
    reachable, unverified = _head_contains(state)
    reconciled = readiness.reconcile(payload, reports, reachable)
    bundles = {entry.get("dispatch"): entry for entry in checks.get("check_dispatches", [])}
    posted_reports = {str(entry.get("comment")): entry for entry in checks.get("check_reports", [])}
    readings = {str(marker.source_id): marker for marker in _reach_readings(state)}

    def launched_by_builder(entry: dict) -> bool:
        # A named check is tied to its own composed launch and counting report; only the floor and reach have
        # no launch to name, and reach names its own reading at that head where it flagged anything.
        if not entry.get("dispatch"):
            if entry["stage"] == "reach" and entry["report"] is not None:
                reading = readings.get(str(entry["report"]))
                return reading is not None and reading.attributes.get("head") == entry["head"]
            return entry["stage"] == "floor" or (entry["stage"] == "reach" and entry["report"] is None)
        bundle, report = bundles.get(entry["dispatch"]) or {}, posted_reports.get(str(entry["report"])) or {}
        return (bundle.get("status") == "composed" and bundle.get("builder") in stretches
                and bundle.get("stage") == entry["stage"] and report.get("counts") is True
                and report.get("dispatch") == entry["dispatch"] and report.get("head") == entry["head"]
                and report.get("criterion") == entry["criterion"] and report.get("row") == entry.get("row"))

    launched = all(launched_by_builder(entry) for entry in payload["checks"])
    errored = [key for key, entry in bundles.items() if entry.get("outcome") == "error"
               and entry.get("builder") in stretches]
    return {"record": record.source_id, "head": values["head"], "status": values["status"],
            "at_head": values["head"] == _head_sha(state), "dispatch": dispatch,
            "dispatch_is_this_works_stretch": dispatch in stretches,
            # A record from an earlier launch doesn't answer a later one, such as a send-back that stopped silent.
            "from_last_launch": dispatch == (_term_stretches(state) or [{}])[-1].get("dispatch_id"),
            "reconciled": reconciled["reconciled"], "unreconciled": reconciled["unreconciled"],
            "reachability": reconciled["reachability"], "unverified": unverified, "launched_by_builder": launched,
            "vendor_model": _readiness_vendor_model(payload, *_record_launch(state, dispatch)),
            "relaunches": readiness.relaunches(payload["checks"], errored),
            "stop": payload["stop"], "declines": [entry for entry in payload["findings"]
                                                  if entry["disposition"] == "declined"],
            "decisions": payload["decisions"], "refusals": payload["refusals"],
            "builder": payload["builder"], "checks": payload["checks"], "rows": payload["rows"],
            "invalid": invalid}


def _reach_flagged(state: WorkState) -> bool:
    """Whether reach flagged anything at the head, so the builder owed a reach reading; a pending or
    unmeasurable reach flagged nothing a reading could answer."""
    return (state.reach or {}).get("state") == "reading-required"


def _owed_unnamed(state: WorkState, payload: dict, head: str, request: dict, *,
                  use_owed: bool, before: str | None = None) -> list[dict] | dict:
    """Each check the handoff owed that the record doesn't name, and on the mechanical lane each row left unread,
    by reports posted before the comment ``before`` where it is given; each row is listed once.

    The owed checks come from the handoff block the builder's launch or hand record carries.
    """
    block = request.get("handoff") if isinstance(request.get("handoff"), dict) else None
    owed = block.get("owed_checks") if block is not None else None
    if not isinstance(owed, list) or not all(isinstance(check, dict) for check in owed):
        source = "hand record's" if request.get("started_by") == "hand" else "launch's"
        return {"status": "unknown", "reason": f"the {source} handoff block names no owed checks"}
    named = payload.get("checks") or []

    def has(stage: str, **match) -> bool:
        return any(entry.get("stage") == stage and all(entry.get(key) == value for key, value in match.items())
                   for entry in named)

    listed = []
    for check in owed:
        stage = check.get("stage")
        if stage == "acceptance-criterion":
            row = check.get("row")
            missing = not (has(stage, row=row) if row is not None else has(stage, criterion=check.get("criterion")))
        elif stage == "use":
            missing = use_owed and not has("use")
        elif stage == "floor":
            # Without a floor command the floor is the declared CI jobs, which the chain reads; the record has
            # no floor marker to name.
            missing = check.get("floor_command") is not None and not has("floor")
        elif stage == "reach":
            missing = _reach_flagged(state) and not any(entry.get("stage") == "reach" and entry.get("report")
                                                        for entry in named)
        elif stage == "cold-reader":
            # Each reader of the latest round posts its own report, so the record names every one of them.
            reports = _latest_round_reports(state, before)
            unnamed = [dispatch for dispatch in reports if not has(stage, dispatch=dispatch)]
            listed += [{"stage": stage, "criterion": None, "row": None, "dispatch": dispatch,
                        "reason": "owed-unnamed"} for dispatch in unnamed]
            missing = not reports and not has(stage)
        else:
            # Readying reviewers and proof are the chain's to name at the head, and a record can't name either.
            missing = False
        if missing:
            listed.append({"stage": stage, "criterion": check.get("criterion"), "row": check.get("row"),
                           "reason": "owed-unnamed"})
    brief, lane = _affirmed_review(state)
    if lane == ("ordinary", "mechanical") and brief is not None:
        numbers = [number for number, _text in brief_rows.rows(brief.body)]
        reports = (builder_checks(state) or {}).get("check_reports", [])
        # A row is read only by a reader that returned, and only by a report that stood when the record posted.
        read = {entry.get("row") for entry in reports if entry.get("counts") and entry.get("head") == head
                and entry.get("stage") == "acceptance-criterion" and entry.get("outcome") == "success"
                and (before is None or str(entry.get("comment")).isdigit() and int(entry["comment"]) < int(before))}
        # Every row is owed its own reader at the record's head, whatever the builder's mapping says.
        listed += [{"stage": "acceptance-criterion", "criterion": None, "row": number, "reason": "row-unread"}
                   for number in numbers if number not in read]
        listed += [{"stage": "rows", "criterion": None, "row": number, "reason": "row-unmapped"}
                   for number in readiness.unmapped_rows(payload, numbers)]
        rank = {"row-unread": 0, "owed-unnamed": 1, "row-unmapped": 2}
        first = {}
        for entry in sorted((entry for entry in listed if entry["row"] is not None), key=lambda e: rank[e["reason"]]):
            first.setdefault(entry["row"], entry)
        listed = [entry for entry in listed if entry["row"] is None or first[entry["row"]] is entry]
    return listed


def _latest_round_reports(state: WorkState, before: str | None = None) -> list[str]:
    """The dispatch of each counting reading report of the latest round a builder launched, by launch, among the
    reports posted before the comment `before` where it is given, as a ready record read later was posted.

    Design: lib/DESIGN.md#the-cold-reader
    """
    reports = [entry for entry in (builder_checks(state) or {}).get("check_reports", [])
               if entry.get("counts") and entry.get("stage") == "cold-reader"
               and (before is None or str(entry.get("comment")).isdigit() and int(entry["comment"]) < int(before))]
    if not reports:
        return []
    placed = {}
    store = state.record_root or records.default_record_root()
    for _order, _path, request, _run in lifecycle.launch_bundles(store, f"{state.repo}#{state.issue_number}",
                                                                 {"cold-reader"}):
        try:
            record = cold_reader.load_metadata(cold_reader.reading_record(Path(str(request.get("root"))),
                                                                          _records_home(state)))
        except (OSError, cold_reader.ColdReaderError):
            continue
        placed[request.get("dispatch_id")] = (cold_reader.round_of(record), str(request.get("launched_at") or ""))
    counted = [entry["dispatch"] for entry in reports if entry.get("dispatch") in placed]
    if not counted:
        return []
    latest = placed[max(counted, key=lambda dispatch: placed[dispatch][1])][0]
    return list(dict.fromkeys(dispatch for dispatch in counted if placed[dispatch][0] == latest))


def _owed_line(recommendation: Decision) -> str:
    """What a final pass's detail says the ready record left owed, or that its owed list couldn't be read."""
    if recommendation.stage != "final-pass" or not recommendation.detail:
        return ""
    try:
        detail = json.loads(recommendation.detail)
    except ValueError:
        return ""
    owed = detail.get("owed_list")
    unread = owed if isinstance(owed, dict) else None
    listed = (unread or {}).get("listed") or [] if unread is not None else (
        owed or ([detail["owed_at_ready"]] if detail.get("owed_at_ready") else []))
    parts = ["{stage}{name} ({reason})".format(
        stage=entry.get("stage"), reason=entry.get("reason"),
        name=f" {entry['criterion']}" if entry.get("criterion") else
        f" row {entry['row']}" if entry.get("row") is not None else "") for entry in listed]
    if unread is not None:
        parts.append(f"the handoff's owed checks could not be read ({unread.get('reason')})")
    return "; owed at ready: " + "; ".join(parts) if parts else ""


def _builder_route_owed(state: WorkState, payload: dict, head: str, request: dict, *,
                        chain_entry: dict | None, use_owed: bool, before: str | None = None) -> list[dict] | dict:
    """What a ready record left owed at its head: the chain's first owed stage, then each owed check it
    doesn't name, then on the mechanical lane each unread or unmapped row. Merge readiness is the holder's.

    Design: lib/DESIGN.md#the-builder-route
    """
    rest = _owed_unnamed(state, payload, head, request, use_owed=use_owed, before=before)
    if isinstance(rest, dict):
        return rest
    return ([{**chain_entry, "reason": chain_entry.get("reason")}] if chain_entry else []) + rest


def _ready_records(state: WorkState) -> list[Marker]:
    stretches = {request.get("dispatch_id") for request in _term_stretches(state)}
    return sorted((marker for marker in state.issue_markers if marker.name == "readiness"
                   and marker.surface == "issue-comment" and _attribute_error(marker) is None
                   and _marker_value_error(marker) is None and marker.attributes.get("status") == "ready"
                   and marker.attributes.get("dispatch") in stretches), key=_source_order)


def _owed_at_ready(state: WorkState, chain_entry: dict | None, use_owed: bool) -> dict:
    """``owed_at_ready`` at the term's first and last ready records; the chain is read at the current head
    only, so the first record's list holds what its own record and handoff show. Each record is read by the
    reports posted before it, so a reader launched after it doesn't clear a row from it; the decision reads
    what is owed now."""
    ready = _ready_records(state)
    if not ready:
        return {"first": None, "last": None}

    def at(marker, chain, before=None):
        try:
            payload = readiness.payload(marker.body, "ready")
        except readiness.ReadinessError as exc:
            return {"status": "unknown", "reason": f"the ready record could not be read: {exc}"}
        request, _path = _record_launch(state, marker.attributes["dispatch"])
        return _builder_route_owed(state, payload, marker.attributes["head"], request, chain_entry=chain,
                                   use_owed=use_owed, before=before)

    def posted(marker):
        return marker.source_id if str(marker.source_id).isdigit() else None

    owed = {"first": at(ready[0], chain_entry if len(ready) == 1 else None, posted(ready[0])),
            "last": at(ready[-1], chain_entry, posted(ready[-1]))}
    if len(ready) > 1:
        # Said, not left empty: the first record's list holds its unnamed checks and rows, never a chain stage.
        owed["first_chain"] = {"status": "not-read", "reason": "the chain is read at the current head only, so "
                               "the stage it stopped at for the first ready record isn't read"}
    return owed


def _handoff_window(request: dict) -> tuple[str | None, str | None, str | None]:
    """The holder's session and when it handed off, from a launch's request or a hand record; else the reason."""
    if request.get("started_by") == "hand":
        session, start = request.get("holder_session_id"), request.get("handed_off_at")
        if not session or not start:
            return None, None, "the hand record names no holder session or handoff time"
        return session, start, None
    session = request.get("holder_session_id") or (request.get("handoff") or {}).get("holder_session_id")
    if not session or not request.get("launched_at"):
        return None, None, "the stretch's request names no holder session or launch time"
    return session, request["launched_at"], None


def _after_ready_class(request: dict) -> str:
    """Which launch the holder may make after a ready record this bundle is, by its stage or role."""
    handed = request.get("handoff") if isinstance(request.get("handoff"), dict) else {}
    stage = str(request.get("stage") or "")
    if "send_back" in handed:
        return "send-back"
    if "catch_up_resume" in handed:
        return "catch-up-resume"
    if stage == "panel" or stage.startswith("panel-") or str(request.get("role") or "").startswith("panel"):
        return "bought-panel"
    if stage == "source-verification" or request.get("settings_scope") == "source-verification":
        return "source-verification"
    return "other"


def _holder_windows(state: WorkState, first: dict | None) -> tuple[dict, dict]:
    """``holder_quiet`` between the handoff and the first ready record, and ``holder_after_ready`` after it."""
    ready = _ready_records(state)
    if first is None:
        unknown = {"status": "unknown", "reason": "no handoff of this term"}
        return unknown, unknown
    session, start, why = _handoff_window(first)
    end = ready[0].timestamp if ready else datetime.now(timezone.utc).isoformat()
    change = (state.repo, state.issue_number, (state.pr or {}).get("number"))
    builder = [first.get("dispatch_id"), first.get("session_id")]
    quiet = (holder_transcript.handoff_quiet(session, start, end, builder=builder, change=change) if why is None
             else {"status": "unknown", "reason": why})
    if not ready:
        return quiet, {"status": "unknown", "reason": "no ready record"}
    store = state.record_root or records.default_record_root()
    work = f"{state.repo}#{state.issue_number}"
    builders = {request.get("dispatch_id") for request in _term_stretches(state)}
    bundles = [{"dispatch": request.get("dispatch_id"), "stage": request.get("stage"), "bundle": str(path),
                "class": _after_ready_class(request)}
               for _order, path, request, _run in lifecycle.launch_bundles(store, work, None, after=ready[0].timestamp)
               if (request.get("launched_by") or {}).get("dispatch_id") not in builders
               and request.get("started_by") != "hand"]
    if why is not None:
        return quiet, {"bundles": bundles, "transcript": {"status": "unknown", "reason": why}}
    transcript = holder_transcript.launch_calls(session, ready[0].timestamp, datetime.now(timezone.utc).isoformat())
    # A stage or launcher the holder runs leaves a bundle of its own, classed above, or none where it launches
    # nobody or names another change, so only a session no bundle accounts for counts here.
    calls = [call for call in transcript["calls"] if {"agent", "session"} & set(call["kinds"])]
    status = "found" if calls else "none" if transcript["status"] == "found" else transcript["status"]
    return quiet, {"bundles": bundles, "transcript": {**transcript, "status": status, "calls": calls}}


def _decline_reason(body: str) -> str | None:
    """The reason after the dash of an answer that opens `declined`, its source link left out, or None."""
    first = next((line.strip() for line in body.splitlines() if line.strip()), "")
    # Read as the gates read an answer: the opening word's formatting dropped, an em dash taken as a hyphen.
    first = _strip_opening_word_formatting(first).replace(chr(0x2014), "-")
    if not first.lower().startswith("declined -"):
        return None
    return review_findings.MARKDOWN_LINK.sub("", first.partition("-")[2]).strip(" ;:.,-") or None


def _reviewer_declines(state: WorkState) -> list[dict]:
    """Every connected reviewer's finding the pull request answers `declined`, with the reason after the dash.

    An answer counts only where the disposition gates read it as one, through their own readers, so the
    report and the gates can't disagree about which answers stand.
    """
    producers = {login.lower() for login in state.config.marker_producers}
    reviewers = {login.lower() for login in state.config.connected_reviewers}
    roots = {comment.get("id"): comment for comment in state.review_comments}
    reviews = {review.get("id"): review for review in state.reviews}
    number = (state.pr or {}).get("number")
    declines = []
    for reply in state.review_comments:
        root, body = roots.get(reply.get("in_reply_to_id")), str(reply.get("body") or "")
        reason = _decline_reason(body)
        if (root is None or reason is None or not _disposition(body) or _author(reply) not in producers
                or _author(root) not in reviewers):
            continue
        declines.append({"kind": "inline", "reviewer": _author(root), "finding": f"thread {root.get('id')}",
                         "reason": reason, "link": reply.get("html_url")})
    for comment in state.pr_comments:
        body = str(comment.get("body") or "")
        reason = _decline_reason(body)
        if (reason is None or _author(comment) not in producers
                or not review_findings._bare_disposition(body, _disposition)):
            continue
        text = review_findings.live_markup(body)
        links = [link for link in review_findings.REVIEW_LINK.finditer(text)
                 if link[1].lower() == state.repo.lower() and int(link[2]) == number]
        if len(links) != 1:
            continue  # the gates take an answer naming one source review, and so does this
        label = next((label for label, url in review_findings.MARKDOWN_LINK.findall(text) if url == links[0][0]),
                     None)
        identity = label is not None and review_findings.IDENTITY.fullmatch(label)
        review = reviews.get(int(links[0][3]))
        if review is None or _author(review) not in reviewers:
            continue  # only a connected reviewer's finding is a reviewer's decline
        declines.append({"kind": "body-finding" if identity else "whole-review",
                         "reviewer": _author(review) if review else None,
                         "finding": label if identity else links[0][0],
                         "reason": reason, "link": comment.get("html_url")})
    return declines


def _stretch_seconds(stretches: list) -> list[dict]:
    """Each stretch launch's elapsed seconds beside its limit, or a leased one's awake running time and renewals,
    since its lease, not a limit, bounded it; a hand-started builder's no launch measured.
    Design: lib/DESIGN.md#the-builder-route"""
    measured = []
    for _order, _path, request, run in stretches:
        if request.get("started_by") == "hand":
            measured.append({"dispatch": request.get("dispatch_id"), "status": "not-applicable",
                             "reason": "a builder started by hand has no launch whose length the entrance measured"})
            continue
        try:
            elapsed = (datetime.fromisoformat(str((run or {}).get("completed_at")))
                       - datetime.fromisoformat(str(request.get("launched_at")))).total_seconds()
        except (TypeError, ValueError):
            elapsed = None
        leased = lease.of(request)
        held = (run or {}).get("lease") if isinstance((run or {}).get("lease"), dict) else {}
        bound = ({"lease_seconds": leased["seconds"], "awake_seconds_run": held.get("awake_seconds_run"),
                  "renewals": held.get("renewals"), "holds": held.get("holds")} if leased is not None
                 else {"limit_seconds": request.get("caller_limit_seconds")})
        measured.append({"dispatch": request.get("dispatch_id"), "elapsed_seconds": elapsed, **bound,
                         **({} if elapsed is not None else {"status": "unknown",
                                                            "reason": "the launch has not completed"})})
    return measured


# The launches whose first one fixes a change's route for good; seats and readers decide nothing.
ROUTE_STAGES = {"stretch": "builder", "artifact": "relay", "build": "relay"}


def _route(state: WorkState) -> dict[str, object]:
    """The route a change takes, by the first rule that applies: a cloud build keeps the relay, the
    work's first launch decides for good, the owner's latest route marker, else the builder.

    Design: lib/DESIGN.md#the-builder-route
    """
    work = f"{state.repo}#{state.issue_number}"
    asks = [marker for marker in state.issue_markers if marker.name == "route"
            and marker.surface in {"issue", "issue-comment"} and _attribute_error(marker) is None
            and _marker_value_error(marker) is None]
    ask = max(asks, key=_source_order) if asks else None
    # An ask in the issue body has no comment id, so the reading names the body.
    ask_id = (int(ask.source_id) if ask.source_id and ask.source_id.isdigit() else ask.source_id or ask.surface
              ) if ask is not None else None
    name = reason = chosen = None
    cloud = cloud_build.launch_route("build", None, work)
    if cloud is not None:
        refusal = cloud[2]
        if refusal is not None:
            raise WorkError(refusal)  # a broken switch never quietly reads as either route
        name, reason = "relay", "cloud"
    else:
        rows = lifecycle.launch_bundles(state.record_root or records.default_record_root(), work,
                                        set(ROUTE_STAGES))
        if rows:
            name, reason = ROUTE_STAGES[rows[0][2]["stage"]], "in-flight"
            # A handoff records how its route was chosen; a launch with no such record has it inferred.
            chosen = ((rows[0][2].get("handoff") or {}).get("route_chosen") if isinstance(
                rows[0][2].get("handoff"), dict) else None) or _route_chosen(asks, rows[0][2], name)
    if name is None:
        name, reason = (ask.attributes["route"], "owner-asked") if ask is not None else ("builder", "default")
    overruled = ({"asked": ask.attributes["route"], "marker": ask_id}
                 if ask is not None and reason != "owner-asked" and ask.attributes["route"] != name else None)
    # The marker names the ask the change's route answers, in flight too, so a release report shows it.
    return {"name": name, "reason": reason, "chosen": chosen or reason,
            "marker": ask_id if ask is not None and ask.attributes["route"] == name else None,
            "overruled": overruled}


def _route_chosen(asks: list[Marker], first: dict, name: str) -> str:
    """How a change in flight came to its route, read from what the issue shows at its first launch.

    Once a change has launched its route reads `in-flight`, which can't tell a default from an ask; the asks
    posted before the first launch can. The issue body is there from the issue's opening, so its ask stood before
    any launch; a comment whose time can't be read is counted as before it, since a launch reads no comment's time.
    """
    launched = _aware_time(first.get("launched_at"))
    before = [marker for marker in asks if marker.surface == "issue" or (
        launched is not None and (_aware_time(marker.timestamp) or launched) <= launched)]
    asked = max(before, key=_source_order) if before else None
    if asked is not None:
        return "owner-asked" if asked.attributes["route"] == name else "overruled"
    # With no ask, a builder launch took the default; a relay launch with none was taken by no rule here.
    return "default" if name == "builder" else "unasked"


class RouteRefused(WorkError):
    """A holder's named stage that the change's route doesn't run, refused before anything is launched."""

    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code


# The relay's launches, which the builder route makes through its builder instead.
RELAY_ONLY_STAGES = frozenset({"build", "artifact", "floor", "review-disposition"})
# A marker moves only a change whose route no earlier rule fixed, so the advice is given only there.
MARKER_REASONS = frozenset({"owner-asked", "default"})


def _route_ask(route: dict, other: str) -> str:
    if route["reason"] not in MARKER_REASONS:
        return f"; the {route['reason']} rule fixes it, so no `route` marker moves it"
    return (f". Post the `route` marker (`<!-- tradecraft:route:v1 route={other} -->` quoting the owner's "
            f"words) at the owner's word, before anything is launched, to take the {other} route")


def _refuse_off_route(state: WorkState, stage: str) -> None:
    """Refuse a holder's named stage that the builder route doesn't run, before any tree, bundle or write.

    Design: lib/DESIGN.md#the-builder-route
    """
    try:
        route = _route(state)
    except WorkError as exc:
        raise RouteRefused("route-unreadable", f"run {stage}: {exc}") from exc
    if route["name"] != "builder":
        if stage in ("handoff", "send-back"):
            raise RouteRefused("route-is-relay", f"run {stage}: this change is on the relay route "
                               f"({route['reason']}); its builds launch through run build"
                               + _route_ask(route, "builder"))
        return
    if stage in RELAY_ONLY_STAGES:
        raise RouteRefused("route-is-builder", f"run {stage}: this change is on the builder route "
                           f"({route['reason']})" + _route_ask(route, "relay"))
    if stage in ("proof", "ready-reviewers"):
        raise RouteRefused("stage-is-the-builders", f"run {stage}: on the builder route the builder runs it "
                           "from its own tree")
    if stage == "release-report":
        reading = readiness_reading(state, builder_checks(state)) or {}
        if reading.get("status") != "ready" or not reading.get("at_head") or not reading.get("from_last_launch"):
            raise RouteRefused("no-ready-record-at-head", "run release-report: on the builder route the "
                               "release report waits for a lawful ready readiness record at the current head "
                               f"{_head_sha(state)}")


# --- the handoff: the holder hands a builder-route change to its builder ---------------------------
# Design: lib/DESIGN.md#the-builder-route

# The stretch's own limit: one builder carries the change from handoff to ready, so it is not cut to
# the relay's build lineage.
DEFAULT_STRETCH_TIMEOUT_SECONDS = 28800.0
HANDOFF_OPTIONS = ("notify", "by_hand", "resume_reason", "ended_reason")
RESUME_LINE = ("You are resumed as this change's builder after your stretch stopped. Read your last "
               "readiness record and the change's state, then carry the change on to ready under the "
               "handoff you were given: post proof and then a new readiness record.")
LAUNCH_CONFIRM_POLL_SECONDS = 0.2
# A launcher's own steps before its request record are bounded by its own cap; this is only the
# entrance's wait for them, cut at the entrance's cap. The exit code goes to a file because a detached
# spawn gives the entrance no exit status to wait on.
LAUNCHER_EXIT_WRAPPER = ("import subprocess,sys;r=subprocess.call(sys.argv[2:]);"
                         "open(sys.argv[1],'w').write(str(r))")


class HandoffRefused(RouteRefused):
    """A handoff refused before anything is created, or after, with what this call made removed."""


def _stretch_launcher() -> list[str]:
    """The stretch launcher's command; a test replaces it with a stand-in."""
    return [sys.executable, "-B", str(Path(__file__).resolve().parent / "dispatch_implementer.py")]


def _stretch_window(path: Path) -> dict:
    prefix = "implementer: window "
    try:
        line = next((line[len(prefix):] for line in path.read_bytes().decode("utf-8", "replace").splitlines()
                     if line.startswith(prefix)), "")
        value = json.loads(line)
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _launch_unconfirmed_detail(out: Path) -> str:
    # The detached launcher has its own cap, so the entrance's expired clock cannot date its end.
    started = lease.moment(_stretch_window(out).get("called_at"))
    # A detached stretch takes the default cap and may only just have started when its window is unreadable.
    cap = timedelta(seconds=lifecycle.PREFLIGHT_CAP_SECONDS)
    if started is None:
        retry_at = (datetime.now(timezone.utc) + cap).isoformat(timespec="seconds")
        timing = (f"the launcher's start time is still unreadable; if it is still starting, use {retry_at} "
                  "for the next prompt and read its files again then")
    else:
        timing = f"the launcher's own cap ends at {(started + cap).isoformat()}"
    return ("the launcher wrote no request record and pointer within the entrance's cap; "
            f"{timing}. In this turn, read the bundle's launcher.out, launcher.err and launcher.exit, "
            "then read the decision once to confirm the launch. This read is for launch confirmation only. "
            "The wait's schedule governs check-ins once the builder starts. "
            "Follow the stretch reference's launch-unconfirmed instructions.")


def _live_builders(state: WorkState) -> list[dict]:
    """The live stretch launches and hand-started records of this work."""
    work = f"{state.repo}#{state.issue_number}"
    store = state.record_root or records.default_record_root()
    return [pointer for pointer in launch_tree.live_launches(store)
            if str(pointer.get("work", "")).lower() == work.lower()]


def _complete_readied_hand_records(state: WorkState) -> None:
    """A live hand-started record whose dispatch a lawful readiness record names is completed.

    The owner's builder has no process whose end would end its record, so its readiness record does.
    """
    hand = [pointer for pointer in _live_builders(state) if pointer.get("hand") is True]
    if not hand:
        return
    reading = readiness_reading(state, builder_checks(state)) or {}
    if reading.get("status") not in ("ready", "stopped"):
        return
    store = state.record_root or records.default_record_root()
    for pointer in hand:
        if pointer["dispatch_id"] == reading.get("dispatch"):
            try:
                launch_tree.complete_hand_record(store, pointer["dispatch_id"], completed_by="readiness")
            except ValueError:
                pass  # Another run completed it first; the record is written once.


def _refuse_with_builder(state: WorkState, args: argparse.Namespace) -> None:
    """While a builder of this work is live, the holder's named stages wait for it.

    The handoff decides its own refusals, because its resume and ended reasons act on a builder.
    """
    if args.stage == "handoff" or (args.stage == "send-back" and _send_back_launches(state)
                                   and not _send_back_markers(state)):
        return  # a launched send-back's missing marker is posted while its builder works
    live = _live_builders(state)
    if live:
        raise RouteRefused("with-builder", f"run {args.stage}: the builder of dispatch "
                           + ", ".join(str(pointer["dispatch_id"]) for pointer in live)
                           + " is live; wait for its readiness record")


def _handoff_flags(args: argparse.Namespace) -> None:
    """The handoff's own options, refused on any other command."""
    handoff_run = args.command == "run" and args.stage == "handoff"
    if getattr(args, "preview", False) and not handoff_run:
        raise WorkError("--preview requires run handoff")
    if getattr(args, "row", None) is not None and not (args.command == "run" and args.stage == "acceptance-criterion"):
        raise WorkError("--row requires run acceptance-criterion")
    named = [name for name in HANDOFF_OPTIONS if getattr(args, name, None) is not None]
    if named and not handoff_run:
        raise WorkError("--" + named[0].replace("_", "-") + " requires run handoff")
    if not handoff_run:
        return
    for name in named:
        if not str(getattr(args, name)).strip():
            raise WorkError("--" + name.replace("_", "-") + " must be nonempty")
    if args.resume_reason is not None and args.ended_reason is not None:
        raise WorkError("--resume-reason and --ended-reason are two different acts; give one")
    if args.preview and (args.resume_reason or args.ended_reason or args.dispatch) is not None:
        raise WorkError("--preview makes nothing and prints the composed text; it takes no --resume-reason, "
                        "--ended-reason or --dispatch")
    if args.by_hand is not None and (":" not in args.by_hand or not all(
            part.strip() for part in args.by_hand.split(":", 1))):
        raise WorkError("--by-hand takes VENDOR:MODEL")
    limit = args.timeout_seconds if args.timeout_seconds is not None else DEFAULT_STRETCH_TIMEOUT_SECONDS
    if limit > DEFAULT_STRETCH_TIMEOUT_SECONDS and args.budget_override_reason is None:
        raise HandoffRefused("limit-above-default", f"--timeout-seconds {limit:g} is above the stretch's "
                             f"{DEFAULT_STRETCH_TIMEOUT_SECONDS:g}; give --budget-override-reason")


def _refuse_fixed_limit(args: argparse.Namespace, stage: str) -> None:
    """A launched builder runs under a lease its holder renews, so a fixed figure on its launch is refused.

    A fixed limit would bring back the stop the lease removes; only a hand-started record, which the owner runs,
    still takes one. Design: lib/DESIGN.md#the-builder-route
    """
    named = [flag for flag, value in (("--timeout-seconds", args.timeout_seconds),
                                      ("--budget-override-reason", args.budget_override_reason)) if value is not None]
    if named:
        raise HandoffRefused("stretch-is-leased", f"run {stage}: {' and '.join(named)} can't be given: the builder "
                             f"runs under a lease of {lease.LEASE_SECONDS:g} awake seconds that its holder renews "
                             f"at each check-in, every {lease.CHECK_IN_SECONDS:g} seconds, while it is healthy")


def _handoff_block(state: WorkState, args: argparse.Namespace, composed: bytes, limit: float | None,
                   common: dict) -> dict:
    """What the stretch's request record says of the handoff it carried, and the roots it was composed with.

    A launched builder's block carries no limit: its launch writes the lease. A hand-started one keeps its limit.
    """
    brief, artifact, comment, checks = _handoff_inputs(state, args.floor_command)
    return {"brief_comment": brief.source_id, "artifact_comment": comment,
            "artifact_sha256": hashlib.sha256(artifact.encode("utf-8")).hexdigest() if artifact else None,
            "composed_sha256": hashlib.sha256(composed).hexdigest(),
            "holder_written": args.dispatch is not None, "notify": args.notify, "owed_checks": checks,
            "pull_request": state.pr.get("number") if state.pr else None,
            **({"timeout_seconds": limit, "override_reason": args.budget_override_reason} if limit is not None
               else {}),
            "floor_command": args.floor_command, "holder_root": str(common["holder_root"]),
            "plugin_root": str(common["plugin_root"]), "route_chosen": _route(state)["chosen"],
            "staged": _staged(state)}


def _handoff_launch_plan(state: WorkState, by_hand: str | None, *, safe: bool = False) -> dict[str, object]:
    """The builder's vendor, model and effort, each with its source, and who starts it: the launcher for either
    vendor, the owner only by ``--by-hand``. Design: lib/DESIGN.md#a-codex-builder

    With ``safe``, a plan that can't be read is reported with its reason instead of refused.
    """
    if by_hand is not None:
        vendor, model = (part.strip() for part in by_hand.split(":", 1))
        return {"started_by": "hand", "vendor": vendor, "model": model, "effort": "not recorded",
                "sources": {"vendor": "--by-hand", "model": "--by-hand", "effort": "not recorded"}}
    try:
        vendor, vendor_source = _implementer_vendor(state, "implementer")[:2]
    except WorkError as exc:
        if safe:
            return {"status": "unknown", "reason": str(exc)}
        raise
    model, effort = dispatch_implementer.PROFILES["implementer"].get(vendor, (None, None))
    model_source = effort_source = "handoff default"
    try:
        # Resolved as a relay build's are, so an issue's model-override reaches the builder too.
        settings = _launch_settings(state, "implementer", vendor)
        model, effort = settings.model, settings.effort
        model_source, effort_source = settings.model_source, settings.effort_source
    except (OSError, ValueError, KeyError, WorkError) as exc:
        if vendor == "codex" and not safe:
            raise WorkError(f"the Codex builder's model could not be resolved: {exc}") from exc
    return {"started_by": "launch", "vendor": vendor, "model": str(model),
            "effort": effort, "sources": {"vendor": vendor_source, "model": model_source, "effort": effort_source}}


def _handoff_vendor(state: WorkState, args: argparse.Namespace) -> tuple[str, str, bool]:
    """The builder's vendor, model and whether the owner starts it by hand; the vendor's source is kept on args."""
    plan = _handoff_launch_plan(state, args.by_hand)
    args.handoff_vendor_source, args.handoff_plan = plan["sources"]["vendor"], plan
    return plan["vendor"], plan["model"], plan["started_by"] == "hand"


HANDOFF_LOCK_STALE_SECONDS = lifecycle.PREFLIGHT_CAP_SECONDS + lifecycle.MINIMUM_CLEANUP_RESERVE_SECONDS


@contextmanager
def _handoff_lock(store: Path, work: str):
    """One handoff of a work at a time: a lock file made exclusively, held until this call returns.

    A lock past the expiry it carries was left by a run that can no longer launch.
    """
    directory = store / "handoff-locks"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (hashlib.sha256(work.lower().encode("utf-8")).hexdigest() + ".lock")
    # The run can launch until its cap ends and clean up for its reserve after, so its lock stands until then.
    deadline = lifecycle.current_deadline()
    left = (deadline.cap_left() + deadline.reserve if deadline is not None and deadline.cap is not None
            else HANDOFF_LOCK_STALE_SECONDS)
    # Each holding names itself in the file, so only the call that holds the lock releases it.
    token = json.dumps({"holding": f"{os.getpid()} {uuid.uuid4().hex}",
                        "expires_at": time.time() + max(left, 0.0)}).encode("ascii")
    refused = HandoffRefused("handoff-in-progress", f"run handoff: another handoff of {work} holds {path}; "
                             "wait for it to return")

    def create() -> bool:
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            return False
        os.write(descriptor, token)
        os.close(descriptor)
        return True

    if not create():
        try:
            judged = path.read_bytes()
            try:
                expires = float(json.loads(judged)["expires_at"])
            except (ValueError, TypeError, KeyError):
                expires = path.stat().st_mtime + HANDOFF_LOCK_STALE_SECONDS
            stale = time.time() > expires
            if stale:
                # Renaming the lock away is a step only one call can take. A lock that isn't the one judged
                # stale was made fresh since, so it goes back and this call refuses.
                moved = path.with_name(path.name + f".stale-{uuid.uuid4().hex}")
                os.rename(path, moved)
                if moved.read_bytes() != judged:
                    try:
                        os.link(moved, path)
                    except FileExistsError:
                        pass
                    stale = False
                moved.unlink()
        except FileNotFoundError:
            stale = False
        if not stale or not create():
            raise refused
        print(f"work: took over a stale handoff lock {path}", file=sys.stderr)
    try:
        yield path
    finally:
        try:
            if path.read_bytes() == token:
                path.unlink()
        except FileNotFoundError:
            pass


def _preview_handoff(state: WorkState, args: argparse.Namespace, store: Path, holder_root: Path) -> int:
    """Print what run handoff would hand off and how it would launch, making nothing."""
    plan = _handoff_launch_plan(state, args.by_hand)
    hand = ({"tree": "TREE", "branch": "BRANCH", "store": str(store), "dispatch": "DISPATCH"}
            if plan["started_by"] == "hand" else None)
    composed = compose_handoff_for(state, branch="BRANCH", holder_root=holder_root,
                                   plugin_root=Path(__file__).resolve().parent.parent, notify=args.notify,
                                   floor_command=args.floor_command, hand=hand)
    allowance = github_allowance.sentence(github_allowance.allowance_for(
        "stretch", repository=state.repo, branch="BRANCH",
        pull_request=state.pr.get("number") if state.pr else None, issue=state.issue_number), hand=hand is not None)
    _emit_report({"stage": "handoff", "status": "preview", "launch_settings": plan, "allowance": allowance}, state,
                 flush=True)
    sys.stdout.flush()
    sys.stdout.buffer.write(b"work: handoff text preview follows\n" + composed)
    sys.stdout.flush()
    return 0


def _discard_handoff_tree(holder: Path, made: dict) -> None:
    """Remove what this handoff made: its worktree, local branch, registration row and published branch.

    The published branch goes only while its remote tip is still the one this call pushed; otherwise
    it is named, because someone else's push is not this call's to delete.
    """
    root, branch = Path(made["root"]), made["branch"]
    with lifecycle.cleanup_scope():
        remote, pushed = made.get("remote"), made.get("published")
        if remote and pushed:
            listed = _git(["ls-remote", "--heads", remote, f"refs/heads/{branch}"], root)
            tip = (listed.stdout.decode("ascii", "replace").split() or [None])[0] if not listed.returncode else None
            # The lease holds the delete to the tip read, so a branch another writer advanced stays.
            removed = (_git(["push", f"--force-with-lease=refs/heads/{branch}:{pushed}", remote, "--delete", branch],
                            root)
                       if tip == pushed else None)
            if removed is None or removed.returncode:
                print(f"work: the published branch {remote}/{branch} was left; remove it by hand",
                      file=sys.stderr)
        for command in (["worktree", "remove", "--force", str(root)], ["branch", "-D", branch]):
            result = _git(command, holder)
            if result.returncode:
                print(f"work: {' '.join(command[:2])} after the refused handoff failed: "
                      f"{_git_failure(result)}", file=sys.stderr)
        current = read_registry()
        current["worktrees"] = [row for row in current["worktrees"]
                                if not (isinstance(row.get("root"), str) and _same_path(Path(row["root"]), root))]
        write_registry(current)


def _handoff_tree(state: WorkState, holder: Path, instalment: str | None,
                  holder_identity: str) -> tuple[Path, str, dict | None]:
    """The fresh build's tree: a registration reused and republished, else made and published.

    Returns what this call made, for a later refusal to remove, or None for a reused registration.
    """
    resolved = resolve_implementation_root(holder, state.repo, state.issue_number, instalment)
    if resolved is not None:
        implementation_root, branch, _migrated = resolved
        publish_implementation_branch(implementation_root, branch)
        return implementation_root, branch, None
    implementation_root, branch = create_implementation_root(
        holder, state.repo, state.issue_number, instalment, holder_identity)
    made = {"root": str(implementation_root), "branch": branch}
    try:
        made["remote"] = publish_implementation_branch(implementation_root, branch)
        made["published"] = _git_text(["rev-parse", "HEAD"], implementation_root, "read the published head")
    except BaseException as exc:
        _discard_handoff_tree(canonical_holder_root(holder), made)
        if isinstance(exc, WorkError) and "remote" not in made:
            # A push can land and then fail its check, so the branch is named for the owner's cleanup.
            raise WorkError(f"{exc}; branch {branch} may be published") from exc
        raise
    return implementation_root, branch, made


def _execute_handoff(state: WorkState, args: argparse.Namespace, holder_root: Path) -> int:
    """Hand a builder-route change to its builder: a detached stretch launch, or a hand-started record.

    Every refusal before the tree is made creates nothing; one after it removes what this call made.
    Design: lib/DESIGN.md#the-builder-route
    """
    work = f"{state.repo}#{state.issue_number}"
    store = (state.record_root or records.default_record_root()).expanduser().resolve()
    holder_identity = (args.holder_session_id or "").strip()
    if not holder_identity:
        raise HandoffRefused("holder-session-id-required", "run handoff: pass --holder-session-id, the "
                             "holder's own session, which the builder can never be")
    if state.validated_markers is None:
        validate_marker_claims(state)
    decision = Decision("handoff", True, "fresh", "holder-named-stage")
    for refusal in (_launch_account_refusal(state, "handoff"), _version_refusal(state, decision)):
        if refusal is not None:
            _emit_report(_reported_decision(state, refusal).as_dict(), state)
            return 0
    live = _live_builders(state)
    if args.ended_reason is not None:
        return _end_hand_record(state, args, store, live)
    if getattr(args, "preview", False):
        try:
            _handoff_inputs(state, args.floor_command)
        except BuilderRefused as exc:
            raise HandoffRefused(exc.code, f"run handoff: {str(exc).split(': ', 1)[-1]}") from exc
        return _preview_handoff(state, args, store, holder_root)
    with _handoff_lock(store, work):
        return _execute_handoff_held(state, args, holder_root, store)


def _execute_handoff_held(state: WorkState, args: argparse.Namespace, holder_root: Path, store: Path) -> int:
    """The handoff under its work's lock, from the live-builder check to the stretch pointer or hand record."""
    work = f"{state.repo}#{state.issue_number}"
    holder_identity = (args.holder_session_id or "").strip()
    # Read under the lock, so a handoff that finished while this one waited is seen.
    live = _live_builders(state)
    if live:
        raise HandoffRefused("builder-live", "run handoff: the builder of dispatch "
                             + ", ".join(str(pointer["dispatch_id"]) for pointer in live) + " is live")
    term, _lane = _affirmed_review(state)
    try:
        _handoff_inputs(state, args.floor_command)
    except BuilderRefused as exc:
        raise HandoffRefused(exc.code, f"run handoff: {str(exc).split(': ', 1)[-1]}") from exc
    spent = lifecycle.launch_bundles(store, work, {"stretch"}, after=term.timestamp if term else None)
    if args.resume_reason is not None:
        return _resume_handoff(state, args, store, holder_root, spent)
    reading = readiness_reading(state, builder_checks(state)) or {}
    if spent or reading.get("status") == "ready":
        raise HandoffRefused("handoff-spent", "run handoff: this term's builder has already been handed the "
                             "change; resume it with --resume-reason, or end a hand-started one with "
                             "--ended-reason")
    limit = args.timeout_seconds if args.timeout_seconds is not None else DEFAULT_STRETCH_TIMEOUT_SECONDS
    vendor, model, by_hand = _handoff_vendor(state, args)
    if not by_hand:
        # Refused by the builder's resolved mode, before any tree is made: a launched builder of either vendor is
        # leased, and only a --by-hand one keeps its limit. Design: lib/DESIGN.md#a-codex-builder
        _refuse_fixed_limit(args, "handoff")
    supplied = None
    if args.dispatch is not None:
        supplied = args.dispatch.expanduser().resolve()
        if not supplied.is_file() or not supplied.read_bytes().strip():
            raise HandoffRefused("dispatch-absent", f"run handoff: the dispatch file is absent or empty: {supplied}")
        if _dispatch_inside_registered_root(supplied, state.repo, state.issue_number, args.instalment):
            raise HandoffRefused("dispatch-inside-tree", "run handoff: the dispatch file must be outside "
                                 "the implementation tree")
    deadline = lifecycle.current_deadline()
    if deadline is not None:
        deadline.remaining()  # The cap is checked before any registration, worktree or push.
    try:
        implementation_root, branch, made = _handoff_tree(state, holder_root, args.instalment, holder_identity)
    except WorkError as exc:
        raise HandoffRefused("tree-unproved", f"run handoff: {exc}") from exc
    try:
        plugin = Path(__file__).resolve().parent.parent
        common = {"branch": branch, "holder_root": holder_root, "plugin_root": plugin,
                  "notify": args.notify, "floor_command": args.floor_command}
        if by_hand:
            return _hand_handoff(state, args, store, implementation_root, branch, vendor, model, limit,
                                 holder_identity, common, supplied)
        composed = compose_handoff_for(state, **common)
        block = _handoff_block(state, args, composed, None, common)
        return _launch_stretch(state, args, store, implementation_root, branch, block,
                               supplied.read_bytes() if supplied else composed, holder_identity)
    except BaseException as exc:
        # Once the launcher is spawned the tree may be a builder's; only its exit before its pointer gives it back.
        spawned = getattr(args, "stretch_spawned", False) and getattr(exc, "code", None) != "launcher-did-not-start"
        if made is not None and not spawned:
            _discard_handoff_tree(canonical_holder_root(holder_root), made)
        raise


def _hand_handoff(state, args, store, implementation_root, branch, vendor, model, limit, holder_identity,
                  common, supplied) -> int:
    """Record a builder the owner starts by hand and print the text the owner pastes; start nothing."""
    dispatch_id = uuid.uuid4().hex
    hand = {"tree": str(implementation_root), "branch": branch, "store": str(store), "dispatch": dispatch_id}
    composed = compose_handoff_for(state, **common, hand=hand)
    block = _handoff_block(state, args, composed, limit, common)
    block.update(dispatch=dispatch_id, tree=str(implementation_root), branch=branch, store=str(store),
                 holder_session_id=holder_identity)
    written = launch_tree.write_hand_record(store, work=f"{state.repo}#{state.issue_number}", vendor=vendor,
                                            model=model, handoff=block)
    text = supplied.read_bytes() if supplied else composed
    _note_cap_outcome("handed-off", bundle=str(written["request"]))
    _emit_report({"stage": "handoff", "status": "handed-off", "started_by": "hand", "dispatch": dispatch_id,
                  "vendor": vendor, "model": model, "tree": str(implementation_root), "branch": branch,
                  "request": str(written["request"]), "pointer": str(written["pointer"])}, state, flush=True)
    sys.stdout.flush()
    sys.stdout.buffer.write(b"work: handoff text for the owner to paste follows\n" + text
                            + (b"" if text.endswith(b"\n") else b"\n"))
    sys.stdout.flush()
    return 0


def _end_hand_record(state: WorkState, args: argparse.Namespace, store: Path, live: list[dict]) -> int:
    """The owner's builder ended without a ready record: its hand-started record is completed with the reason."""
    launched = [pointer for pointer in live if pointer.get("hand") is not True]
    if launched:
        raise HandoffRefused("ended-reason-is-for-a-hand-record", "run handoff: the launched stretch "
                             + ", ".join(str(pointer["dispatch_id"]) for pointer in launched)
                             + " is live and ends with its own process")
    hand = [pointer for pointer in live if pointer.get("hand") is True]
    if not hand:
        raise HandoffRefused("no-live-hand-record", "run handoff --ended-reason: no hand-started record "
                             "of this work is live")
    ended = [str(launch_tree.complete_hand_record(store, pointer["dispatch_id"], completed_by="ended-reason",
                                                  reason=args.ended_reason)) for pointer in hand]
    _emit_report({"stage": "handoff", "status": "ended", "dispatch": [p["dispatch_id"] for p in hand],
                  "run": ended, "reason": args.ended_reason}, state)
    return 0


def _resume_handoff(state, args, store, holder_root, spent) -> int:
    """Resume a stopped stretch with the reason, or reopen a stopped hand-started one; nothing resumes alone."""
    if not spent:
        raise HandoffRefused("nothing-to-resume", "run handoff --resume-reason: no stretch of this work has "
                             "stopped in this term")
    # A ready builder is resumed only by the one send-back or a catch-up, so it is sent back at most once.
    stage = _builder_route_decision(state).stage
    if stage != "stretch-stopped":
        spent_back = bool(_send_back_launches(state) and _send_back_markers(state))
        way = {"final-pass": SEND_BACK_SPENT if spent_back else "send it back once with run send-back",
               "catch-up": "run catch-up resumes it to catch up"}.get(stage, f"the decision reads {stage}")
        raise HandoffRefused("builder-not-stopped", f"run handoff --resume-reason: the builder has not stopped; "
                             f"{way}")
    _order, path, request, run = spent[-1]
    continuation = (RESUME_LINE + "\n\nThe holder's reason: " + args.resume_reason.strip() + "\n").encode("utf-8")
    handed = request.get("handoff") if isinstance(request.get("handoff"), dict) else {}
    if request.get("started_by") == "hand":
        reopened = dict(_handed_block(request), dispatch=uuid.uuid4().hex, resume_of=request.get("dispatch_id"),
                        resume_reason=args.resume_reason)
        written = launch_tree.write_hand_record(
            store, work=f"{state.repo}#{state.issue_number}", vendor=request["requested"]["vendor"],
            model=request["requested"]["model"], handoff=reopened)
        _emit_report({"stage": "handoff", "status": "resumed", "started_by": "hand",
                      "dispatch": written["dispatch_id"], "resume_of": request.get("dispatch_id"),
                      "request": str(written["request"])}, state, flush=True)
        sys.stdout.buffer.write(b"work: continuation for the owner to paste follows\n" + continuation
                                + f"export {launch_tree.DISPATCH_VARIABLE}={written['dispatch_id']}\n".encode("ascii"))
        sys.stdout.flush()
        return 0
    _refuse_fixed_limit(args, "handoff")  # A launched restart is leased; a reopened hand record returned above.
    root, branch = request.get("root"), request.get("lineage_branch")
    try:
        session = lifecycle.recovery_session(request, run)
    except ValueError:
        session = None
    # A restart is leased like every launch the entrance makes, a pre-lease launch's included: the lease is its own.
    block = dict(_handed_block(request), resume_reason=args.resume_reason, resume_of=request.get("dispatch_id"))
    # The builder resumes on the vendor its last launch ran, and a Codex one on the thread that launch observed.
    vendor = (request.get("requested") or {}).get("vendor")
    if session and _session_shaped(session, request):
        return _launch_stretch(state, args, store, Path(root), branch, block, continuation,
                               args.holder_session_id.strip(), resume=session, vendor=vendor)
    if work_recovery.restartable(request, run):
        # The launch left no session to resume, a Codex one dead before its thread started included; the recovery
        # route restarts it fresh with the reason, composed from what its handoff carried, since a resume's own
        # flags name none of it. Design: lib/DESIGN.md#a-codex-builder
        composed = compose_handoff_for(
            state, branch=branch, holder_root=handed.get("holder_root") or holder_root,
            plugin_root=handed.get("plugin_root") or Path(__file__).resolve().parent.parent,
            notify=handed.get("notify") if args.notify is None else args.notify,
            floor_command=handed.get("floor_command") if args.floor_command is None else args.floor_command,
            staged=handed.get("staged"))
        block.update(recovery_restart_reason=args.resume_reason, recovery_restart_bundle=path)
        return _launch_stretch(state, args, store, Path(root), branch, block, composed,
                               args.holder_session_id.strip(), vendor=vendor)
    raise HandoffRefused("stretch-not-resumable", f"run handoff --resume-reason: the stopped stretch {path} "
                         "has no session to resume and is not one the recovery route restarts")


def _launch_stretch(state, args, store, implementation_root, branch, block, text, holder_identity,
                    *, resume: str | None = None, after: Callable[[str], dict] | None = None,
                    vendor: str | None = None) -> int:
    """Start the stretch launcher detached and return once its request record and pointer exist.

    Every launch runs under its own lease, written into its block, which the launcher enforces and the holder
    renews. AFTER, given the new dispatch id, returns what it adds to the report; one carrying ``error`` fails
    the run. VENDOR is the resumed launch's own; a fresh handoff takes its plan's. Design:
    lib/DESIGN.md#the-builder-route and lib/DESIGN.md#a-codex-builder
    """
    work = f"{state.repo}#{state.issue_number}"
    block = {**{key: value for key, value in block.items() if key not in ("timeout_seconds", "override_reason")},
             "lease": lease.block()}
    bundle = store / f"handoff-{uuid.uuid4().hex}"
    bundle.mkdir(parents=True)
    output = bundle / "result.md"
    dispatch = bundle / "dispatch.txt"
    dispatch.write_bytes(text)
    metadata = bundle / "lifecycle.json"
    lifecycle_fields = {"instalment": args.instalment, "handoff": block}
    if block.get("recovery_restart_reason"):
        lifecycle_fields.update(recovery_restart_reason=block["recovery_restart_reason"],
                                recovery_restart_bundle=block["recovery_restart_bundle"])
    metadata.write_bytes(records.json_bytes(lifecycle_fields))
    exit_file, out, err = bundle / "launcher.exit", bundle / "launcher.out", bundle / "launcher.err"
    plan = getattr(args, "handoff_plan", None) or {}
    vendor = vendor or plan.get("vendor") or "claude"
    # The launcher is given only the executable of the vendor it launches, as the holder named it.
    executable = getattr(args, vendor, None) if vendor in ("claude", "codex") else None
    command = [*_stretch_launcher(), "--dispatch", str(dispatch), "--root", str(implementation_root),
               "--work", work, "--stage", "stretch",
               # The launch spends what the preview and the decision showed, so its record names the source of
               # each value the plan chose: the vendor's machine file or override, and the model's and effort's.
               "--settings-source", getattr(args, "handoff_vendor_source", None) or "work entrance handoff route",
               *(arg for key in ("model", "effort") if plan.get(key)
                 for arg in (f"--{key}", str(plan[key]), f"--{key}-source", plan["sources"][key])),
               "--settings-scope", "implementer", "--lease-seconds", f"{block['lease']['seconds']:g}",
               "--vendor", vendor,
               "--holder-session-id", holder_identity, "--lineage-branch", branch, "--output", str(output),
               "--lifecycle-input", str(metadata),
               # The launcher's sentence names the pull request as the composed one does, or it refuses the text.
               *(["--lineage-pull-request", str(state.pr["number"])] if (state.pr or {}).get("number") else []),
               *([f"--{vendor}", str(executable)] if executable is not None else []),
               *(["--resume", resume] if resume else [])]
    deadline = lifecycle.current_deadline()
    if deadline is not None:
        deadline.require_cap()
    environment = launch_tree.without_variables(dict(os.environ))
    detached.spawn([sys.executable, "-B", "-c", LAUNCHER_EXIT_WRAPPER, str(exit_file), *command],
                   cwd=bundle, env=environment, stdout=out, stderr=err)
    args.stretch_spawned = True
    request_path = records.sidecar(output, ".request.json")
    while True:
        request = _json_object(request_path) if request_path.is_file() else None
        dispatch_id = request.get("dispatch_id") if isinstance(request, dict) else None
        if dispatch_id and (launch_tree.pointer_directory(store) / f"{dispatch_id}.json").is_file():
            break
        if exit_file.is_file():
            detail = err.read_bytes().decode("utf-8", "replace").strip()[-2000:] if err.is_file() else ""
            raise HandoffRefused("launcher-did-not-start", f"run handoff: the stretch launcher exited "
                                 f"{exit_file.read_text(encoding='ascii').strip()} before its pointer: {detail}")
        if deadline is not None and deadline.cap_left() <= 0:
            # The launcher may still be starting; its tree is not this call's to remove.
            _emit_report({"stage": args.stage, "status": "launch-unconfirmed", "bundle": str(bundle),
                          "detail": _launch_unconfirmed_detail(out)}, state)
            return 1
        time.sleep(LAUNCH_CONFIRM_POLL_SECONDS)
    window = _stretch_window(out)
    if window:
        window["lease"] = {**block["lease"], "note": "the latest return holds only where nobody renews the lease; "
                           "a builder renewed at each check-in runs on to ready"}
        print("implementer: window " + json.dumps(window, ensure_ascii=True), flush=True)
    _note_cap_outcome("handed-off", bundle=str(request_path))
    added = after(dispatch_id) if after is not None else {}
    # A resume, a send-back and a catch-up resume are the same builder running again, after the handoff the
    # holder's wait starts from, so each names the wait as the first launch does.
    wait = _watch_command(state, {"request": str(request_path)})
    _emit_report({"stage": args.stage, "status": "handed-off", "started_by": "launch", "dispatch": dispatch_id,
                  "resume": resume, "tree": str(implementation_root), "branch": branch,
                  "request": str(request_path), "records": str(bundle),
                  "launcher_output": str(out), "launcher_errors": str(err), "wait": wait,
                  "wait_how": builder_wait.WAIT_SENTENCE, **added}, state)
    return 1 if added.get("error") else 0


# --- after ready: one send-back and the catch-up resume, both to the builder that reported ready -----
# Design: lib/DESIGN.md#the-builder-route

# A hand-started record's send-back and catch-up limit, and the release report's default for one from before the
# lease: a launched resume runs under the lease and takes no figure.
DEFAULT_SEND_BACK_TIMEOUT_SECONDS = 3600.0
SEND_BACK_HEADER = (b"Re-run the checks your changes make stale, answer each point, post proof and then "
                    b"a new readiness record.\n\n")
CATCH_UP_LINE = (b"Catch up with the base, re-run what the merge makes stale, and on the mechanical lane every "
                 b"row's reader at the new head, post proof and a new readiness record.\n")
# The holder repeats no check the record shows was run and launches no review after the ready report; its one
# further word to the builder is the send-back. The catch-up resume, release report and a bought panel stay open.
FINAL_PASS_LAUNCHES = frozenset({"cold-seat", "use", "cold-reader", "acceptance-criterion"})


def _refuse_final_pass_launch(state: WorkState, args: argparse.Namespace, recommendation: Decision) -> None:
    fresh_handoff = args.stage == "handoff" and args.resume_reason is None and args.ended_reason is None
    if not (args.stage in FINAL_PASS_LAUNCHES or fresh_handoff):
        return
    # The final pass starts at the ready record, whatever the chain after it is waiting for.
    if recommendation.stage == "final-pass" or (
            _route(state)["name"] == "builder" and _builder_route_decision(state).stage == "final-pass"):
        raise RouteRefused("final-pass-launches-nothing", f"run {args.stage}: a ready record stands at the "
                           "head, and the final pass launches nothing; send the builder back once instead")


# What one resume adds to its block; the next copies the handoff without them, so each is counted once.
RESUME_KEYS = ("send_back", "catch_up_resume", "resume_reason", "resume_limit", "recovery_restart_reason",
               "recovery_restart_bundle")


def _handed_block(request: dict) -> dict:
    handed = request.get("handoff") if isinstance(request.get("handoff"), dict) else {}
    return {name: value for name, value in handed.items() if name not in RESUME_KEYS}


def _record_launch(state: WorkState, dispatch: str) -> tuple[dict, Path | None]:
    """The request record and run path of the stretch launch a readiness record names."""
    for _order, path, request, _run in lifecycle.launch_bundles(
            state.record_root or records.default_record_root(), f"{state.repo}#{state.issue_number}", {"stretch"}):
        if request.get("dispatch_id") == dispatch:
            return request, Path(path)
    return {}, None


def _term_stretches(state: WorkState) -> list[dict]:
    term, _lane = _affirmed_review(state)
    return [row[2] for row in lifecycle.launch_bundles(state.record_root or records.default_record_root(),
            f"{state.repo}#{state.issue_number}", {"stretch"}, after=term.timestamp if term else None)]


SEND_BACK_SPENT = "this term's one send-back is spent; what stays open goes into the release report for the owner"


def _send_back_launches(state: WorkState) -> list[dict]:
    """The send-back is spent by its launch, so a marker that failed to post can't re-arm it."""
    return [request for request in _term_stretches(state) if "send_back" in (request.get("handoff") or {})]


def _send_back_markers(state: WorkState) -> list[Marker]:
    """This term's lawful send-back markers, oldest first."""
    term, _lane = _affirmed_review(state)
    return sorted((marker for marker in state.issue_markers if marker.name == "send-back"
                   and marker.surface == "issue-comment" and _attribute_error(marker) is None
                   and _marker_value_error(marker) is None
                   and (term is None or _source_order(marker) > _source_order(term))), key=_source_order)


def _resume_limit(args: argparse.Namespace) -> dict:
    """A hand-started record's send-back or catch-up limit, which the release report lists above its default.

    A launched resume runs under the lease as the first launch does, and `_resume_ready_builder` refuses a figure
    for it once it knows the builder was launched.
    """
    limit = args.timeout_seconds if args.timeout_seconds is not None else DEFAULT_SEND_BACK_TIMEOUT_SECONDS
    if limit > DEFAULT_SEND_BACK_TIMEOUT_SECONDS and args.budget_override_reason is None:
        raise RouteRefused("limit-above-default", f"run {args.stage}: --timeout-seconds {limit:g} is above its "
                           f"{DEFAULT_SEND_BACK_TIMEOUT_SECONDS:g}; give --budget-override-reason")
    return {"timeout_seconds": limit, "override_reason": args.budget_override_reason}


def _resume_ready_builder(state: WorkState, args: argparse.Namespace, text: bytes, key: str, record: dict,
                          after: Callable[[str], dict] | None = None) -> int:
    """Resume this term's last stretch with TEXT: its own session, or a reopened hand-started record whose
    text is printed for the owner. RECORD goes into the new record's handoff block under KEY."""
    work = f"{state.repo}#{state.issue_number}"
    store = (state.record_root or records.default_record_root()).expanduser().resolve()
    decision = Decision(args.stage, True, "resume", "holder-named-stage")
    for refusal in (_launch_account_refusal(state, args.stage), _version_refusal(state, decision)):
        if refusal is not None:
            _emit_report(_reported_decision(state, refusal).as_dict(), state)
            return 0
    term, _lane = _affirmed_review(state)
    spent = lifecycle.launch_bundles(store, work, {"stretch"}, after=term.timestamp if term else None)
    if not spent:
        raise RouteRefused("nothing-to-resume", f"run {args.stage}: no stretch of this work in this term")
    _order, _path, request, run = spent[-1]
    handed = _handed_block(request)
    if request.get("started_by") != "hand":
        _refuse_fixed_limit(args, args.stage)
        record = {name: value for name, value in record.items() if name not in ("timeout_seconds", "override_reason")}
    block = dict(handed, resume_of=request.get("dispatch_id"), **{key: record})
    if request.get("started_by") == "hand":
        block["dispatch"] = uuid.uuid4().hex
        written = launch_tree.write_hand_record(store, work=work, vendor=request["requested"]["vendor"],
                                                model=request["requested"]["model"], handoff=block)
        _note_cap_outcome("handed-off", bundle=str(written["request"]))
        added = after(written["dispatch_id"]) if after is not None else {}
        _emit_report({"stage": args.stage, "status": "resumed", "started_by": "hand",
                      "dispatch": written["dispatch_id"], "resume_of": request.get("dispatch_id"),
                      "request": str(written["request"]), **added}, state, flush=True)
        sys.stdout.buffer.write(f"work: {args.stage} text for the owner to paste follows\n".encode("ascii") + text
                                + (b"" if text.endswith(b"\n") else b"\n") + f"export {launch_tree.DISPATCH_VARIABLE}={written['dispatch_id']}\n".encode("ascii"))
        sys.stdout.flush()
        return 1 if added.get("error") else 0
    holder = (args.holder_session_id or "").strip() or request.get("holder_session_id") or handed.get(
        "holder_session_id")
    if not holder:
        raise RouteRefused("holder-session-id-required", f"run {args.stage}: pass --holder-session-id")
    try:
        session = lifecycle.recovery_session(request, run)
    except ValueError:
        session = None
    if not (session and _session_shaped(session, request)):
        raise RouteRefused("builder-not-resumable", f"run {args.stage}: the stretch {request.get('dispatch_id')} "
                           "left no session to resume")
    return _launch_stretch(state, args, store, Path(request["root"]), request.get("lineage_branch"), block, text,
                           holder, resume=session, after=after,
                           vendor=(request.get("requested") or {}).get("vendor"))


def _execute_send_back(state: WorkState, args: argparse.Namespace, github) -> int:
    """The holder's one send-back of the term: its text, under the fixed header, to the builder that reported
    ready, and posted on the issue with the send-back marker. Design: lib/DESIGN.md#the-builder-route"""
    launched = _send_back_launches(state)
    if launched and _send_back_markers(state):
        raise RouteRefused("send-back-spent", "run send-back: " + SEND_BACK_SPENT)
    # Read before the gates after ready: a panel's or late reviewer's finding is what a send-back carries.
    ready = _builder_route_decision(state)
    if not launched and ready.stage != "final-pass":
        raise RouteRefused("not-at-final-pass", f"run send-back: the decision is {ready.stage}, "
                           "not final-pass")
    supplied = args.dispatch.expanduser().resolve() if args.dispatch is not None else None
    words = supplied.read_bytes() if supplied is not None and supplied.is_file() else b""
    if not words.strip():
        raise RouteRefused("dispatch-absent", "run send-back: --dispatch must name a nonempty file")
    try:
        holder_text = words.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RouteRefused("dispatch-not-utf-8", f"run send-back: {exc}") from exc
    marker = "<!-- tradecraft:send-back:v1 dispatch={} -->\n\n"
    if len(words) + len(marker.format("0" * 32)) > COMMENT_LIMIT_BYTES:
        raise RouteRefused("send-back-oversized", "run send-back: the text would pass GitHub's comment limit")
    limit = _resume_limit(args)

    def post(dispatch_id: str) -> dict:
        posted = _post_comment(github, f"repos/{state.repo}/issues/{state.issue_number}/comments",
                               marker.format(dispatch_id) + holder_text)
        return ({"send_back_marker": posted["comment"]} if "comment" in posted else
                {"error": "send-back-unposted", "errors": posted["errors"]})
    if launched:  # its marker never posted: post it with the same text
        sent = launched[0]
        if hashlib.sha256(words).hexdigest() != sent["handoff"]["send_back"].get("dispatch_sha256"):
            raise RouteRefused("send-back-text-differs", "run send-back: --dispatch is not the launched text")
        added = post(sent["dispatch_id"])
        _emit_report({"stage": "send-back", "status": "marker-posted", **added}, state)
        return 1 if added.get("error") else 0
    record = {**limit, "dispatch_sha256": hashlib.sha256(words).hexdigest()}
    return _resume_ready_builder(state, args, SEND_BACK_HEADER + words, "send_back", record, post)


def _catch_up_resume(state: WorkState, args: argparse.Namespace, recommendation: Decision) -> int:
    """On the builder route the holder's catch-up merges nothing: it resumes the ready builder with the fixed
    line, carrying no text of the holder's, so it spends no send-back."""
    if recommendation.stage != "catch-up":
        raise RouteRefused("catch-up-not-due", f"run catch-up: the decision is {recommendation.stage}; on the "
                           "builder route the holder's catch-up only resumes a ready builder whose base moved")
    record = {**_resume_limit(args), "base": ((state.synchronization or {}).get("base") or {}).get("sha")}
    return _resume_ready_builder(state, args, CATCH_UP_LINE, "catch_up_resume", record)


def _handoff_plan_reading(state: WorkState, first: tuple | None) -> dict:
    """Whether the handoff the stretch received is the one the entrance composes from the same inputs."""
    if first is None:
        return {"reading": "unknown", "reason": "no handoff stretch in this term"}
    run_path, request = first
    block = request.get("handoff") if isinstance(request.get("handoff"), dict) else {}
    if block.get("holder_written"):
        return {"reading": "differs", "reason": "holder-written"}
    composed_by = request.get("producer_version")
    if composed_by != records.producer_version():
        return {"reading": "unknown", "reason": f"composed-by-another-version: {composed_by} "
                f"composed it and {records.producer_version()} runs"}
    hand = ({name: block.get(name) for name in ("tree", "branch", "store", "dispatch")}
            if request.get("started_by") == "hand" else None)
    try:
        number = block.get("pull_request")
        recomposed = compose_handoff_for(
            replace(state, pr={"number": number} if number else None),
            # Recomposed with the roots the text was composed with, so another checkout reads it the same.
            branch=block.get("branch") or request.get("lineage_branch"),
            holder_root=block.get("holder_root") or state.holder_root,
            plugin_root=block.get("plugin_root") or Path(__file__).resolve().parent.parent, notify=block.get("notify"),
            floor_command=block.get("floor_command"), hand=hand, staged=block.get("staged"))
        # A hand-started builder's text was printed, not kept; its record names the text's digest.
        received = (block.get("composed_sha256") if hand is not None else
                    hashlib.sha256(_bundle_file(Path(run_path), ".dispatch.bin").read_bytes()).hexdigest())
    except (OSError, ValueError, WorkError) as exc:
        return {"reading": "unknown", "reason": str(exc)}
    if received is None:
        return {"reading": "unknown", "reason": "the hand-started record names no handoff digest"}
    if received == hashlib.sha256(recomposed).hexdigest():
        return {"reading": "composed", "reason": None}
    return {"reading": "differs", "reason": "altered"}


def _reviewers_read_report(state: WorkState, transport: GitHubREST | None,
                           rules: dict[str, object] | None = None) -> dict:
    """The release report's section on the head the reviewers read and what followed it, on either route.

    Only the release report reads the timeline, so the ordinary decision makes no such read.
    Design: lib/DESIGN.md#the-cold-reader
    """
    unknown = reviewers_read.unknown
    pr = state.pr or {}
    head, number = _head_sha(state), pr.get("number")
    if transport is None or not isinstance(number, int) or head is None:
        ready = unknown("no pull request or GitHub connection to read the timeline from")
        timeline = None
    else:
        try:
            timeline = reviewers_read.fetch_timeline(transport, state.repo, number)
            ready = reviewers_read.ready_head(timeline)
        except (WorkError, OSError, ValueError, KeyError, TypeError) as exc:
            # A timeline GitHub won't serve, or serves malformed, leaves the head unknown, never guessed.
            timeline, ready = None, unknown(f"the pull request's timeline could not be read: {exc!r}")
    work = f"{state.repo}#{state.issue_number}"
    store = state.record_root or records.default_record_root()
    term, lane_pair = _affirmed_review(state)
    try:
        builder_route = _route(state)["name"] == "builder"
    except WorkError as exc:
        builder_route, route_error = None, str(exc)
    launches = lifecycle.launch_bundles(store, work, RESUME_SOURCE_STAGES["build"] | {"stretch"},
                                        after=term.timestamp if term else None)
    first = launches[0][2] if launches else {}
    build_began = first.get("handed_off_at") if first.get("started_by") == "hand" else first.get("launched_at")
    try:
        # Every launch for this pull request is listed, whatever its return, so one before the ready step counts
        # toward the order even where the form check refused what it returned. One recorded with no lineage counts
        # where this change's history holds the head it read, as the gate counts such a reading.
        # A launch whose run never recorded its end still read, so launches are read, not completed bundles.
        cold_launches = []
        lineage = (pr.get("number"), (pr.get("head") or {}).get("ref"))
        for _order, path, request, run in lifecycle.launch_bundles(_cold_reading_source(state), work,
                                                                   {"cold-reader"}):
            if build_reach.never_launched(run or {}):
                continue
            recorded = (request.get("lineage_pull_request"), request.get("lineage_branch"))
            if recorded == (None, None):
                read = cold_reader.load_metadata(cold_reader.reading_record(
                    Path(str(request.get("root"))), _records_home(state))).get("head")
                if not _cold_reading_in_history(state, read, path):
                    continue
            elif recorded != lineage:
                continue
            cold_launches.append(request.get("launched_at"))
        readings = _cold_readings(state)
        # The first reading is dated by its launch alone, since its completion comes later than what it read before;
        # of a round's readers, the earliest launched.
        opening = (min((reading for reading in readings if cold_reader.round_of(reading["record"])
                        == cold_reader.round_of(readings[0]["record"])),
                       key=lambda reading: str(reading["request"].get("launched_at") or "")) if readings else None)
        first_reading = ({"head": opening["head"], "launched_at": opening["request"].get("launched_at")}
                         if readings else
                         unknown("a cold reader was launched for this pull request, but no return of it passed the "
                                 "form check") if cold_launches else None)
    except (WorkError, OSError, cold_reader.ColdReaderError) as exc:
        # An unreadable reading record leaves the count and the first reading unknown, never zero.
        cold_launches, first_reading = None, unknown(f"the cold readings could not be read: {exc}")
    def reviewed(event: dict) -> bool:
        # A review counts as the reviewer's look by the receipt rule `_reviewer_receipts` applies, so a notice that it
        # skipped or is rate-limited, or an Actions review whose receipt fails, is not taken for it.
        if _review_notice(str(event.get("body") or "")) is not None:
            return False
        if str(((event.get("user") or {}).get("login")) or "").lower() != ACTIONS_REVIEWER:
            return True
        review = next((item for item in state.reviews if item.get("id") == event.get("id")), None)
        return review is not None and _connected_review_receipt_error(state, review) is None

    reviews = reviewers_read.first_reviews(timeline or [], sorted(state.config.connected_reviewers), reviewed)
    created = {str(comment.get("id")): comment.get("created_at") for comment in state.issue_comments}
    # Without the rules, use is taken as owed unless the lane exempts it, so an unread use is never read as none owed.
    use_owed = (effective_policy(state, rules).use_required if rules is not None
                else lane_pair != ("ordinary", "mechanical"))
    reports, unread = [], []
    for reviewer in sorted(state.config.connected_reviewers):
        reports.append({"name": f"reviewer {reviewer}", "at": (reviews.get(reviewer) or {}).get("at")})
    if builder_route:
        builders = {request.get("dispatch_id") for request in _term_stretches(state)}
        # A report counts here as it does for the decision: counting, from this term's builder, its seat succeeded.
        try:
            checked = (builder_checks(state) or {}).get("check_reports", [])
        except (OSError, ValueError, WorkError) as exc:
            # An accounting that can't be read leaves each report's time unread, never guessed.
            checked, unread = [], [f"the builder's check reports ({exc})"]
        uses = [entry for entry in checked if entry.get("counts") and entry.get("builder") in builders
                and entry.get("stage") == "use" and entry.get("outcome") == "success"]
        if uses:
            reports.append({"name": "use", "at": created.get(str(uses[0].get("comment")))})
        elif use_owed:
            unread.append("the use report (none counts on this pull request)")
        owed = _owed_readers(state)
        if owed is None:
            # An owed list nobody can read is unread, never clear.
            unread.append("the criterion and row reports (the handoff names no owed checks)")
        for reader in owed or []:
            name = f"row {reader['row']}" if reader["row"] is not None else f"criterion {reader['criterion']}"
            found = next((entry for entry in checked if _counts_as_reader_report(entry, builders)
                          and (entry.get("criterion"), entry.get("row")) == (reader["criterion"], reader["row"])), None)
            reports.append({"name": name, "at": created.get(str(found.get("comment"))) if found else None})
    elif builder_route is None:
        # Which reports the entrance can read depends on the route, so an unreadable one leaves them unread.
        unread = [f"the reports the route owes (the route could not be read: {route_error})"]
    else:
        opened = _time(pr.get("created_at"))
        uses = sorted((marker for marker in state.markers if marker.name == "use"
                       and (opened is None or (_time(marker.timestamp) or opened) >= opened)), key=_source_order)
        if uses:
            reports.append({"name": "use", "at": uses[0].timestamp})
        elif use_owed:
            unread.append("the use report (no use marker on this pull request)")
        # The relay holder's fresh readers report to it, not to the entrance, so their times are unread here: each
        # brief row's on the mechanical lane, as the first fix stage asks for them, and each criterion's otherwise.
        term_brief = term.body if term is not None else ""
        if lane_pair == ("ordinary", "mechanical"):
            unread += [f"row {number}" for number, _text in brief_rows.rows(term_brief)]
        else:
            try:
                artifact, _comment = _settled_artifact_text(state, "artifact-criterion-unresolved")
                unread += [f"criterion {criterion}" for criterion in fresh_reader_criteria(artifact)]
            except WorkError as exc:
                unread.append(f"the plan's criteria ({exc})")
    root = Path(state.holder_root) if state.holder_root is not None else None
    if ready.get("status") == "read" and root is not None:
        base = str((pr.get("base") or {}).get("sha") or "")
        commits = reviewers_read.commits_between(root, ready["head"], head, base)
        changed = reviewers_read.numstat(root, ready["head"], head)
    else:
        why = ready.get("reason") or "the holder's checkout is not known"
        commits, changed = unknown(why), unknown(why)
    return reviewers_read.section(
        ready=ready, build_began=build_began, cold_launches=cold_launches, commits=commits, reports=reports,
        unread_reports=unread, first_reading=first_reading, changed_after=changed,
        other_reviewer_heads=reviewers_read.other_heads(ready, reviews))


def _codex_reviewer_launches(stretches: list[tuple]) -> list[dict]:
    """Each stretch launch as the release report reads Codex's reviewer over it, from its request and run record."""
    return [{"dispatch": request.get("dispatch_id"), "vendor": (request.get("requested") or {}).get("vendor"),
             "started_by": request.get("started_by"), "reviewer_decisions": (run or {}).get("reviewer_decisions")}
            for _order, _path, request, run in stretches]


def _builder_route_report(state: WorkState, rules: dict[str, object] | None = None,
                          order: dict | None = None) -> dict:
    """The release report's ``builder_route`` from what the entrance holds; what it doesn't read is None,
    which route_report reads as unknown with a reason. Design: lib/DESIGN.md#the-builder-route"""
    work = f"{state.repo}#{state.issue_number}"
    store = state.record_root or records.default_record_root()
    term, _lane = _affirmed_review(state)
    after = term.timestamp if term else None
    stretches = lifecycle.launch_bundles(store, work, {"stretch"}, after=after)
    blocks = [(request, request.get("handoff") if isinstance(request.get("handoff"), dict) else {})
              for _order, _path, request, _run in stretches]
    first = next(((row[1], row[2]) for row, (_request, block) in zip(stretches, blocks)
                  if not block.get("resume_of")), None)
    hand = next((request for request, _block in reversed(blocks) if request.get("started_by") == "hand"), None)
    checks = builder_checks(state)
    reading = readiness_reading(state, checks)
    marks = _send_back_markers(state)
    # The send-back's ready record is the one its own launch posted, whenever its marker was posted.
    sent = {request.get("dispatch_id") for request in _send_back_launches(state)}
    later = [marker for marker in state.issue_markers if marker.name == "readiness"
             and marker.surface == "issue-comment" and marker.attributes.get("dispatch") in sent
             and _attribute_error(marker) is None and _marker_value_error(marker) is None
             and marker.attributes.get("status") == "ready"]
    limits = [{"stage": stage, "dispatch": request.get("dispatch_id"), "timeout_seconds": part["timeout_seconds"],
               "override_reason": part.get("override_reason")}
              for request, block in blocks
              for stage, part, default in (("handoff", {} if block.get("resume_of") else block,
                                            DEFAULT_STRETCH_TIMEOUT_SECONDS),
                                           ("send-back", block.get("send_back") or {},
                                            DEFAULT_SEND_BACK_TIMEOUT_SECONDS),
                                           ("catch-up", block.get("catch_up_resume") or {},
                                            DEFAULT_SEND_BACK_TIMEOUT_SECONDS),
                                           ("resume", block.get("resume_limit") or {},
                                            DEFAULT_STRETCH_TIMEOUT_SECONDS))
              if isinstance(part.get("timeout_seconds"), (int, float)) and part["timeout_seconds"] > default]
    # The term's check-ins, each matched to the holder turn that ran this change's check-in in the transcript of the
    # session that launched its builder; only a matched turn is priced apart from the holder's other replies.
    term_launches = {request.get("dispatch_id") for _o, _p, request, _r in stretches}
    rows = [row for row in lease.rows(lease.check_in_record(state.repo, state.issue_number))
            if row.get("dispatch") in term_launches]
    turns, unread, opened_by = [], [], {}
    for _o, _p, request, _r in stretches if rows else ():
        session, launched, _why = _handoff_window(request)
        if session is not None and request.get("started_by") != "hand":
            opened_by.setdefault(session, launched)
    for session, launched in opened_by.items():
        read = holder_transcript.check_in_turns(session, launched, datetime.now(timezone.utc).isoformat(),
                                                change=(state.repo, state.issue_number))
        turns += read["turns"]
        if read["status"] == "unknown":
            unread.append(read["reason"])
    matched = route_report.matched_check_in_turns(rows, turns)
    try:
        check_in_cost = change_cost.check_in_cost(matched)
    except (OSError, ValueError, change_cost.CostError) as exc:
        check_in_cost = {"turns": [], "total": {"status": "unknown", "reason": f"the check-ins' cost: {exc}"}}
    check_ins = route_report.check_ins(
        rows, turns={"status": "unknown" if unread or (rows and not opened_by) else "found", "turns": turns,
                     "reason": "; ".join(unread) or (
                         "no launch names its holder session" if rows and not opened_by else None)},
        cost=check_in_cost, launches=[
            {"dispatch": request.get("dispatch_id"), "launched_at": request.get("launched_at"),
             "completed_at": (run or {}).get("completed_at"),
             "interruption_cause": (run or {}).get("interruption_cause"),
             "lease_ended_reason": (run or {}).get("lease_ended_reason"), "lease": (run or {}).get("lease"),
             "resume_of": block.get("resume_of"), "resume_reason": block.get("resume_reason"),
             "recovery_restart_reason": block.get("recovery_restart_reason")}
            for (_o, _p, request, run), (_request, block) in zip(stretches, blocks)])
    try:
        usage = change_cost.default_holder_usage(state.repo, state.issue_number)
        replies = [reply for row in change_cost._read_jsonl(usage)
                   for reply in (row.get("holder") or {}).get("replies") or ()]
        # A hand-started builder has no launch to start at, so its hand record says when the holder handed off.
        split = (first[1].get("handed_off_at") if first[1].get("started_by") == "hand"
                 else first[1].get("launched_at")) if first else None
        usage_log = ((reading or {}).get("builder") or {}).get("usage_log") if hand is not None else None
        cost = change_cost.route_split(
            holder_replies=replies, start=datetime.fromisoformat(str(split).replace("Z", "+00:00")) if split else None,
            builder_bundles=[row for row in stretches if row[2].get("started_by") != "hand"],
            seat_bundles=lifecycle.launch_bundles(store, work, None),
            hand_usage_log=Path(usage_log) if isinstance(usage_log, str) and Path(usage_log).is_file() else None,
            hand_vendor=str((hand.get("requested") or {}).get("vendor") or "").lower() if hand else None,
            apart={identity for turn in matched for identity in turn["reply_ids"]})
        if not usage.is_file():
            # No closed holder transcript is not a holder that spent nothing.
            cost.update({name: {"status": "unknown", "reason": f"no holder usage record: {usage}"}
                         for name in ("holder_before", "holder_after")})
    except (OSError, ValueError, TypeError, AttributeError, KeyError, change_cost.CostError,
            holder_transcript.TranscriptError) as exc:
        cost = {name: {"status": "unknown", "reason": f"the route's cost could not be read: {exc}"}
                for name in route_report.COST_FIGURES}
    if isinstance(cost.get("holder_before"), dict):
        # Said beside the figure, so no reader takes it for the plan's cost alone.
        cost["holder_before"]["window"] = "the holder session's whole history before the handoff, with no lower bound"
    try:
        # Counted from the switch file's start, so a change first handed off before it isn't entered.
        opened = next(iter(lifecycle.launch_bundles(store, work, {"stretch"})), None)
        comparison = change_cost.route_comparison(work, first_launch=opened and (
            opened[2].get("handed_off_at") if opened[2].get("started_by") == "hand" else opened[2].get("launched_at")),
            order=order)
    except (OSError, ValueError, change_cost.CostError) as exc:
        comparison = {"status": "unknown", "reason": str(exc)}
    records_by_launch = {}
    for marker in sorted((marker for marker in state.issue_markers if marker.name == "readiness"
                          and marker.surface == "issue-comment" and _attribute_error(marker) is None
                          and _marker_value_error(marker) is None), key=_source_order):
        records_by_launch[marker.attributes["dispatch"]] = marker  # the latest of each launch's records
    launches = []
    for _o, _p, request, run in stretches:
        posted = records_by_launch.get(request.get("dispatch_id"))
        try:
            reported = readiness.payload(posted.body, posted.attributes["status"])["refusals"] if posted else []
        except readiness.ReadinessError:
            reported = []
        launches.append({"dispatch": request.get("dispatch_id"), "reported": reported, "logged": [
            entry for entry in (run or {}).get("refusals") or () if isinstance(entry, dict)]})
    chain_entry, use_owed = None, True
    if rules is not None:
        # The run's decision, where it made one, so the report and the decision read one state.
        made = getattr(state, "recommendation", None) or decide(state, rules)
        if made.reason == "owed-at-ready":
            chain_entry = json.loads(made.detail).get("owed_chain")
        use_owed = effective_policy(state, rules).use_required
    quiet, after_ready = _holder_windows(state, first[1] if first else None)
    return route_report.builder_route(
        route=_route(state), readiness=reading,
        owed_at_ready=_owed_at_ready(state, chain_entry, use_owed), holder_quiet=quiet,
        holder_after_ready=after_ready, reviewer_declines=_reviewer_declines(state),
        stretch_seconds=_stretch_seconds(stretches), check_ins=check_ins,
        codex_reviewer=route_report.codex_reviewer(_codex_reviewer_launches(stretches)),
        lane=route_report.MECHANICAL_LANE if _lane == ("ordinary", "mechanical") else None,
        send_back={"count": len(_send_back_launches(state)), "marker": marks[-1].source_id if marks else None,
                   "second_ready_head": max(later, key=_source_order).attributes["head"] if later else None},
        catch_up_resumes=[{"dispatch": request.get("dispatch_id"), "resume_of": block.get("resume_of"),
                           "launched_at": request.get("launched_at"),
                           "base": (block.get("catch_up_resume") or {}).get("base")}
                          for request, block in blocks if "catch_up_resume" in block],
        handoff_plan=_handoff_plan_reading(state, first),
        plan_writer_launches=[{"dispatch": request.get("dispatch_id"), "bundle": str(path)}
                              for _order, path, request, _run in lifecycle.launch_bundles(
                                  store, work, {"artifact"}, after=after)],
        limits=limits, cost_split=cost, route_comparison=comparison,
        refusals={"stretch": [entry for launch in launches for entry in launch["logged"]], "launches": launches},
        hand_record=None if hand is None else {"dispatch": hand.get("dispatch_id"),
                                               "ran_under": hand.get("ran_under")},
        check_dispatches=(checks or {}).get("check_dispatches"), check_reports=(checks or {}).get("check_reports"),
        stretch_outcome=(stretches[-1][3] or {}).get("outcome") if stretches else None) | {
        "resumes": [{"dispatch": request.get("dispatch_id"), "reason": block["resume_reason"]}
                    for request, block in blocks if block.get("resume_reason") is not None],
        "ended": [{"dispatch": request.get("dispatch_id"), "reason": run.get("reason")}
                  for _o, _p, request, run in stretches if (run or {}).get("completed_by") == "ended-reason"]}


def run(
    args: argparse.Namespace, *, transport: GitHubREST | None = None,
    executor: Callable[..., int] = execute_stage,
) -> int:
    # Before any other read or write: a run inside a stretch launch's tree is the builder's.
    token = _enter_builder_mode(args)
    try:
        if args.command == "wait":
            return _wait_command(args)
        if args.command == "lease":
            return _lease_command(args)
        if args.stage in lease.ACTIONS:
            raise WorkError(f"{args.stage} is lease's action: run lease {args.stage}")
        if getattr(args, "reason", None) is not None:
            raise WorkError("--reason requires lease")
        return _run_entry(args, transport=transport, executor=executor)
    finally:
        if token is not None:
            _BUILDER.reset(token)


def _wait_command(args: argparse.Namespace) -> int:
    """Watch this work's launched builder from its local records alone, until it ends or its limit passes.

    It reads no GitHub and runs no Git, so it is dispatched before every other read. Its --root names the
    holder's checkout as every entrance call does, though the wait reads nothing there. Design:
    lib/DESIGN.md#the-builder-route
    """
    if args.stage is not None:
        raise WorkError("wait does not accept a stage")
    return builder_wait.wait(records.default_record_root().expanduser().resolve(), args.repo, args.issue,
                             instalment=args.instalment, holder_root=args.root.expanduser().resolve(),
                             plugin_root=Path(__file__).resolve().parent.parent)


def _leased_launch(store: Path, work: str, instalment: str | None, *, reading: bool = False) -> tuple[dict, dict]:
    """The launch a lease command or check-in acts on: the work's live launched builder, scoped by instalment.

    With READING, as a check-in asks, the last launch once its builder has stopped, and a launch from before the
    lease too, so a holder returning to any stopped builder reads its health the way a check-in does before
    restarting it. Each refusal names why there is nothing to act on. Design: lib/DESIGN.md#the-builder-route
    """
    found = [pointer for pointer in launch_tree.live_launches(store)
             if str(pointer.get("work", "")).lower() == work.lower()]
    if instalment is not None:
        found = [pointer for pointer in found if builder_wait.launch_instalment(pointer) == instalment]
    launched = [pointer for pointer in found if pointer.get("hand") is not True]
    if len(launched) > 1:
        raise RouteRefused("several-builders", f"{len(launched)} launched builders of {work} are running; name "
                           "one with --instalment")
    if not launched:
        if found:
            raise RouteRefused("hand-started-not-leased", f"the builder of {work} was started by hand: the owner "
                               "started that session and sees it there, and no lease bounds it")
        bundles = lifecycle.launch_bundles(store, work, {"stretch"})
        if instalment is not None:
            bundles = [row for row in bundles if (row[2].get("instalment") or (row[2].get("handoff") or {}).get(
                "instalment")) == instalment]
        if not bundles:
            raise RouteRefused("no-live-builder", f"no builder of {work} has been launched")
        _order, run_path, request, _run = bundles[-1]
        if request.get("started_by") == "hand":
            raise RouteRefused("hand-started-not-leased", f"the builder of {work} was started by hand: the owner "
                               "started that session and sees it there, and no lease bounds it")
        if reading:
            return {"dispatch_id": request.get("dispatch_id"), "request": str(_bundle_file(
                Path(run_path), ".request.json")), "run": str(run_path), "work": work}, request
        if lease.of(request) is None:
            raise RouteRefused("launch-has-no-lease", f"the builder launch {request.get('dispatch_id')} was made "
                               "before the lease and keeps its fixed limit; it has no lease to renew")
        raise RouteRefused("builder-stopped", f"the builder launch {request.get('dispatch_id')} has ended; "
                           "read the decision once and take the way on it names")
    pointer = launched[0]
    request = json.loads(Path(pointer["request"]).read_bytes())
    if lease.of(request) is None and not reading:
        raise RouteRefused("launch-has-no-lease", f"the builder launch {pointer['dispatch_id']} was made before "
                           "the lease and keeps its fixed limit; it has no lease to renew")
    return pointer, request


def _lease_command(args: argparse.Namespace) -> int:
    """Renew, hold or end the live builder's lease: one write to its lease file and one row to the check-in record.

    It reads no GitHub and runs no Git, as the wait doesn't. Design: lib/DESIGN.md#the-builder-route
    """
    if args.stage not in lease.ACTIONS:
        raise WorkError("lease takes one action: renew, hold or end")
    if not (args.reason or "").strip():
        raise WorkError("lease requires --reason, naming what the holder read")
    work = f"{args.repo}#{args.issue}"
    store = records.default_record_root().expanduser().resolve()
    pointer, request = _leased_launch(store, work, args.instalment)
    run_path = Path(pointer["run"])
    try:
        run_record = json.loads(run_path.read_bytes())
    except (OSError, ValueError):
        run_record = {}
    held = run_record.get("lease") if isinstance(run_record.get("lease"), dict) else {}
    # A lease that lapsed stopped its builder at the launcher's tick, though its record may still be completing.
    if run_record.get("completed_at") or (held and held.get("awake_seconds_left", 1) <= 0):
        raise RouteRefused("builder-stopped", f"the builder launch {pointer['dispatch_id']} has stopped"
                           + (": its lease lapsed" if held.get("awake_seconds_left", 1) <= 0 else "")
                           + "; read the decision once and take the way on it names")
    try:
        entry = lease.write(lease.path_for(pointer["request"]), args.stage, args.reason.strip(),
                            (args.holder_session_id or "").strip() or None)
    except lease.LeaseError as exc:
        raise RouteRefused(exc.code, f"the builder launch {pointer['dispatch_id']}: {exc}; read the decision "
                           "once and take the way on it names") from exc
    lease.append(lease.check_in_record(args.repo, args.issue), {
        "kind": "lease", "at": entry["at"], "dispatch": pointer["dispatch_id"], "instalment": args.instalment,
        "action": args.stage, "reason": entry["reason"], "sequence": entry["sequence"],
        "holder_session": entry["holder_session"]})
    _emit_report({"command": "lease", "action": args.stage, "dispatch": pointer["dispatch_id"],
                  "sequence": entry["sequence"], "reason": entry["reason"], "lease": lease.of(request),
                  "status": "written"})
    return 0


CHECK_IN_READ_TRIES = 5
CHECK_IN_READ_PAUSE_SECONDS = 0.2


def _progress_since(state: WorkState, launch: builder_wait.Launch, reports: list | None) -> dict | None:
    """What the builder has done since this launch began: commits at the pull request's head and check reports
    posted, each counted from the launch's builder start, so the holder can tell a progressing builder from one
    that ended with neither. Design: lib/DESIGN.md#the-builder-route
    """
    started = launch.builder_started
    if started is None:
        return None
    posted = {str(comment.get("id")): comment.get("created_at") for comment in state.issue_comments}
    checks = 0
    for report in reports or ():
        when = builder_wait._moment(posted.get(str(report.get("comment"))))
        if report.get("counts") and when is not None and when > started:
            checks += 1
    commits = None
    # The pull request's head, or the launch's own branch before a pull request names one.
    head = _head_sha(state) or (launch.request or {}).get("lineage_branch")
    root = (launch.request or {}).get("root")
    if head and root and Path(str(root)).is_dir():
        # Counted in the builder's registered tree, which holds the pushed head's commits where the holder's
        # checkout may not have fetched them; the commits are the change, its working files not yet.
        counted = _git_unchecked(["rev-list", "--count", f"--since={started.isoformat()}", head], Path(str(root)))
        if not counted.returncode and counted.stdout.strip().isdigit():
            commits = int(counted.stdout.strip())
    return {"since": started.isoformat().replace("+00:00", "Z"), "commits": commits, "checks": checks}


def _check_in_command(state: WorkState, args: argparse.Namespace) -> int:
    """Print the check-in reading from this run's one read of the change, and record it; launch and post nothing.

    `builder_checks` and the floor are read once here, so the reading and its counts come from one state.
    Design: lib/DESIGN.md#the-builder-route
    """
    work = f"{state.repo}#{state.issue_number}"
    store = state.record_root or records.default_record_root()
    pointer, _request = _leased_launch(store, work, args.instalment, reading=True)
    launch = builder_wait.Launch(pointer)
    # The launcher replaces its run record while the builder runs, and Windows refuses a read that meets the
    # replace, so the read is tried again for a moment rather than failing the check-in.
    for attempt in range(CHECK_IN_READ_TRIES):
        try:
            launch.read_request()
            launch.read_run()
            break
        except PermissionError:
            if attempt == CHECK_IN_READ_TRIES - 1:
                raise
            time.sleep(CHECK_IN_READ_PAUSE_SECONDS)
    if launch.log is not None:
        try:
            launch.log.read()
        except OSError:
            pass
    now = datetime.now(timezone.utc)
    values = builder_wait.reading(launch, now)
    checks = builder_checks(state) or {}
    found = check_in.checks(checks.get("check_reports"))
    floor = check_in.floor_state(floor_evaluation(state))
    record = lease.check_in_record(state.repo, state.issue_number)
    earlier = [row for row in lease.rows(record) if row.get("kind") == "check-in"
               and row.get("dispatch") == pointer["dispatch_id"]]
    running_step = builder_wait.running(launch, now)
    named = check_in.names(found, floor, earlier[-1].get("floor") if earlier else None, running_step,
                           (lease.of(launch.request) or {}).get("seconds"))
    run_record = launch.run or {}
    ended = (f"{run_record['completed_at']}: {run_record.get('lifecycle') or 'completed'}, "
             f"{run_record.get('outcome') or 'no outcome recorded'}"
             + (f", {run_record['interruption_cause']}" if run_record.get("interruption_cause") else "")
             + (f" ({run_record['lease_ended_reason']})" if run_record.get("lease_ended_reason") else "")
             if run_record.get("completed_at") else None)
    builder = {"work": work, "dispatch": pointer["dispatch_id"], "head": _head_sha(state), "ended": ended,
               "last_steps": [step.text() for step in (launch.log.steps[-check_in.LAST_STEPS:]
                                                        if launch.log else [])],
               "progress": _progress_since(state, launch, checks.get("check_reports")),
               "running": running_step,
               # A Codex builder's reviewer decisions since its launch began; None for a Claude builder's log.
               "reviewer": builder_wait.reviewer_line(launch), **values}
    text = check_in.compose(builder, found, floor, named)
    lease.append(record, check_in.row(now, builder, args.instalment, text, named, floor))
    sys.stdout.write(text)
    sys.stdout.flush()
    return 0


def _run_entry(
    args: argparse.Namespace, *, transport: GitHubREST | None,
    executor: Callable[..., int],
) -> int:
    if getattr(args, "draft_comment", None) is not None and (args.command != "run" or args.stage != "cold-seat"):
        raise WorkError("--draft-comment requires run cold-seat")
    reason = getattr(args, "budget_override_reason", None)
    if reason is not None and (args.command != "run"
                               or args.stage not in ("build", "handoff", "send-back", "catch-up")
                               or not reason.strip()):
        raise WorkError("--budget-override-reason requires a named build, handoff, send-back or builder-route "
                        "catch-up and nonempty reason")
    _handoff_flags(args)
    cap_seconds = getattr(args, "preflight_cap_seconds", None)
    cap_reason = getattr(args, "preflight_cap_reason", None)
    if (cap_seconds is not None or cap_reason is not None) and (args.command != "run" or args.stage is None):
        raise WorkError("--preflight-cap-seconds applies only to a named run stage")
    if args.command == "run" and args.stage is not None:
        try:
            lifecycle.validate_cap_flags(cap_seconds, cap_reason)
        except ValueError as exc:
            raise WorkError(str(exc)) from exc
        limit = args.timeout_seconds if args.timeout_seconds is not None else (
            # A launched builder's window is its lease's; a hand-started one keeps the stretch's default.
            lease.LEASE_SECONDS if args.stage == "handoff" and args.ended_reason is None and args.by_hand is None
            else DEFAULT_STRETCH_TIMEOUT_SECONDS if args.stage == "handoff" and args.ended_reason is None else
            DEFAULT_BUILD_TIMEOUT_SECONDS if args.stage == "build" else DEFAULT_STAGE_TIMEOUT_SECONDS)
        if not math.isfinite(limit) or limit <= 0:
            raise WorkError("--timeout-seconds must be finite and positive")
        opened = preflight.current()
        # The stage's deadline and the run's timing split share the run's one clock.
        deadline = lifecycle.stage_deadline(args.stage, limit, started=opened.started if opened else None,
                                            declared=args.timeout_seconds is not None,
                                            cap=cap_seconds, cap_reason=cap_reason)
        # Design: lib/DESIGN.md#a-runs-window-and-the-entrances-cap
        # The stage's first output names the latest time it can return, before any read but a builder's limit.
        window = lifecycle.window_line(deadline)
        _refuse_outlasting_check(args, window)
        declaration = (cap_declaration.write(_records_home(None), f"{args.repo}#{args.issue}", args.stage,
                                             deadline, window)
                       if deadline.cap_declared and not getattr(args, "preview", False) else None)
        window["cap_record"] = str(declaration) if declaration else None
        print("work: window " + json.dumps(window, ensure_ascii=True), flush=True)
        outcome_token = _CAP_OUTCOME.set(None)
        try:
            with lifecycle.deadline_scope(deadline):
                if args.stage == "artifact":
                    with artifact_tree.isolated_git_environment():
                        code = _run(args, transport=transport, executor=executor)
                else:
                    code = _run(args, transport=transport, executor=executor)
        except lifecycle.PreflightCapExceeded as exc:
            cap_declaration.outcome(declaration, _kept_outcome(str(exc), {"outcome": "refused-at-cap"}))
            if getattr(exc, "stage", None) is None:
                exc.stage = args.stage
            raise
        except BaseException as exc:
            cap_declaration.outcome(declaration, _kept_outcome(str(exc), {"outcome": "failed", "error": str(exc)}))
            raise
        else:
            cap_declaration.outcome(declaration, _ran_outcome(args.stage, deadline, code))
        finally:
            _CAP_OUTCOME.reset(outcome_token)
        return code
    return _run(args, transport=transport, executor=executor)


_CAP_OUTCOME: ContextVar[dict | None] = ContextVar("tradecraft_cap_outcome", default=None)


def _note_cap_outcome(outcome: str, **detail) -> None:
    """A run that learns its outcome before returning names it, as a launch names its bundle."""
    _CAP_OUTCOME.set({"outcome": outcome, **detail})


def _kept_outcome(error: str, unnoted: dict) -> dict:
    """A refusal or error after an outcome was noted keeps that outcome and its bundle, adding the error,
    so the report lists the run once; with nothing noted it records `unnoted`."""
    noted = _CAP_OUTCOME.get()
    return {**noted, "error": error} if noted else unnoted


def _ran_outcome(stage, deadline, code):
    noted = _CAP_OUTCOME.get()
    if noted is not None:
        return noted
    if stage in lifecycle.STAGE_WORK_STAGES and deadline.in_window:
        # The stage reached its own work; whether that work succeeded is its exit status.
        return {"outcome": "completed"} if code == 0 else {"outcome": "failed", "error": f"exit status {code}"}
    return {"outcome": "held" if code == 0 else "refused"}


def declared_caps(work: str, store: Path | None) -> list[dict]:
    """Every declared cap for the work, from its declaration files and its request records."""
    rows = cap_declaration.read(_records_home(None), work)

    def same(path):
        # One bundle may be spelled differently by the declaration and by the store's own listing.
        return os.path.normcase(str(Path(path).resolve()))
    seen = {same(row["bundle"]) for row in rows if row.get("bundle")}
    if store is not None and Path(store).is_dir():
        stages = set(lifecycle.REPAIR_STAGES) | {"artifact", "build", "cold-seat", "use", "cold-reader"}
        for _order, run_path, request, _run_record in lifecycle.launch_bundles(store, work, stages):
            cap = request.get("preflight_cap")
            # A launch the entrance made is already listed by its declaration file, through its bundle. A
            # launcher called directly writes its file under its own records home, which need not be this
            # one, so its request record is where this report finds it.
            if isinstance(cap, dict) and cap.get("source") == "declared" and same(run_path) not in seen:
                rows.append({"record": str(run_path), "stage": request.get("stage"),
                             "called_at": request.get("launched_at"), "preflight_cap": cap,
                             "outcome": cap_declaration.bundle_outcome(_run_record), "bundle": str(run_path),
                             "reason_code": None, "error": None})
    return rows


def _selected_policy_path(args: argparse.Namespace, root: Path) -> Path:
    path = args.use_rules.expanduser() if args.use_rules is not None else root / ".github" / "change-proof.json"
    return (path if path.is_absolute() else root / path).resolve()


def _run(
    args: argparse.Namespace, *, transport: GitHubREST | None = None,
    executor: Callable[..., int] = execute_stage,
) -> int:
    root = args.root.expanduser().resolve()
    _refuse_nested_repository_root(root)
    github = transport or GitHubREST()
    if args.command == "release":
        if args.stage is not None:
            raise WorkError("release does not accept a stage")
        sweep_registry(github)
        released = release_registration(args.repo, args.issue, root, args.instalment)
        _emit_report({
            "schema_version": 1, "work": f"{args.repo}#{args.issue}",
            "producer_version": records.producer_version(), "released_root": str(released),
        }, raw=raw_output.inspect_policy(_selected_policy_path(args, root)))
        return 0
    if args.command == "adopt":
        if args.stage is not None:
            raise WorkError("adopt does not accept a stage")
        sweep_registry(github)
        if args.implementation_root is None:
            raise WorkError("adopt requires --implementation-root")
        adopted, branch = adopt_registration(
            root, args.implementation_root, args.repo, args.issue, args.instalment,
            args.holder_session_id or "",
        )
        _emit_report({"schema_version": 1, "work": f"{args.repo}#{args.issue}",
             "producer_version": records.producer_version(),
             "adopted_root": str(adopted), "branch": branch}, raw=raw_output.inspect_policy(_selected_policy_path(args, root)))
        return 0
    if args.command == "tree":
        return _tree_command(args, root, github)
    # A grant allows a write only to a resumed turn of its own stage, and the use consumer is a
    # fresh session every time, so no grant can reach it.
    if getattr(args, "grant", None) and (args.command not in ("run", "allowance")
                                         or args.stage not in GITHUB_BOUND_STAGES):
        raise WorkError("--grant requires run or allowance of an implementer stage")
    if args.command not in ("run", "allowance") and args.stage is not None:
        raise WorkError("a stage is accepted only after the run or allowance command")
    if args.command == "run" and args.stage is None:
        raise WorkError("run requires a stage")
    if args.command == "run" and args.stage in ALLOWANCE_ONLY_STAGES:
        raise WorkError(f"run {args.stage}: the entrance launches no {args.stage}; allowance prints its sentence")
    if args.command == "run" and args.stage == "catch-up" and args.implementation_root is not None:
        raise WorkError("run catch-up accepts no caller-supplied implementation root")
    if args.restart_unresolved_reason is not None and (
            args.command != "run" or args.stage not in RESUME_SOURCE_STAGES):
        raise WorkError("--restart-unresolved-reason requires an implementer run stage")
    if args.handover_recovery_session is not None and (
            args.command != "run" or args.stage not in {
                "artifact", "build", "floor", "review-disposition",
            }):
        raise WorkError("--handover-recovery-session requires an implementer run stage")
    use_rules_path = _selected_policy_path(args, root)
    if args.use_rules is None and not use_rules_path.exists():
        raise WorkError(f"repository's change-proof policy is missing: {use_rules_path}")
    proof_preflight: PolicySnapshot | None = None
    if args.command == "run" and args.stage == "proof":
        proof_preflight = _capture_policy_snapshot(
            root, args.repo, use_rules_path, enforce_clean=True
        )
    config = load_work_config(root)
    try:
        selected_policy_bytes = use_rules_path.read_bytes()
        rules = _use_rules_bytes(selected_policy_bytes, str(use_rules_path))
    except (OSError, WorkError) as exc:
        error = WorkError(f"cannot read use rules: {use_rules_path}" if isinstance(exc, OSError) else str(exc))
        error.raw_output = raw_output.report("unverifiable", str(error), str(use_rules_path))
        try:
            invalid_policy = json.loads(selected_policy_bytes)
        except (NameError, UnicodeError, ValueError):
            invalid_policy = {}
        error.version_obligation = _version_unknown(
            _version_report(invalid_policy if isinstance(invalid_policy, dict) else {}, str(use_rules_path)),
            str(error))
        raise error from exc
    policy_snapshot = proof_preflight
    policy_problem: str | None = None
    if policy_snapshot is None:
        try:
            policy_snapshot = _capture_policy_snapshot(
                root, args.repo, use_rules_path, enforce_clean=False
            )
        except WorkError as exc:
            policy_problem = str(exc)
    try:
        state = _read_policy_state(github, args.repo, args.issue, config, rules, str(use_rules_path),
                                   policy_bytes=selected_policy_bytes)
    except (OSError, UnicodeError, ValueError, WorkError) as exc:
        exc.stage = args.stage
        raise
    state.record_root = records.default_record_root().expanduser().resolve()
    state.holder_root = root
    state.instalment = args.instalment
    state.readiness_policy = (use_rules_path, selected_policy_bytes)
    if args.command == "run" and builder_mode() is None:
        try:
            if not getattr(args, "preview", False):  # A preview makes and closes nothing.
                _complete_readied_hand_records(state)
            _refuse_off_route(state, args.stage)
            _refuse_with_builder(state, args)
        except WorkError as exc:
            exc.stage = args.stage
            raise
    state.version_obligation["policy_sha256"] = hashlib.sha256(selected_policy_bytes).hexdigest()
    _evaluate_raw_output(state, rules, str(use_rules_path))
    policy_diagnostics: list[dict[str, object]] = []
    if policy_snapshot is not None:
        state.policy_sources = policy_snapshot.sources
        for problem in policy_snapshot.problems:
            policy_diagnostics.append({
                "code": "policy-uncommitted", "message": problem, "source": None,
            })
    elif policy_problem is not None:
        policy_diagnostics.append({
            "code": "policy-source-unavailable", "message": policy_problem, "source": None,
        })
    freshness_rules = rules
    freshness_state = state
    has_freshness_context = (
        state.pr is not None and _head_sha(state) is not None and bool(state.policy_sources)
    )
    if has_freshness_context:
        if policy_snapshot is not None:
            use_blob = policy_snapshot.blobs["use_rules"]
            if use_blob is not None:
                freshness_rules = _use_rules_bytes(
                    use_blob, policy_snapshot.paths["use_rules"]
                )
        if freshness_rules != rules:
            freshness_state = replace(
                state, collection_diagnostics=list(state.collection_diagnostics)
            )
            prepare_use_evidence(freshness_state, github, freshness_rules)
    prepare_use_evidence(state, github, rules)
    if has_freshness_context and policy_snapshot is not None:
        state.proof_version_obligation = _assess_version(
            freshness_state, freshness_rules, str(use_rules_path), github, view="committed",
            policy_bytes=policy_snapshot.blobs["use_rules"])
        if state.version_obligation.get("declaration") is not None:
            try:
                if use_rules_path.read_bytes() != selected_policy_bytes:
                    raise WorkError("Selected policy bytes changed before proof freshness")
            except (OSError, WorkError) as exc:
                state.version_obligation = _version_unknown(dict(state.version_obligation), str(exc))
        if state.proof_version_obligation.get("declaration") is not None:
            try:
                # Dirty selected bytes may legitimately differ from the committed
                # view. Confirm the pinned snapshot without imposing clean proof.
                _verify_policy_snapshot(root, args.repo, use_rules_path, policy_snapshot,
                                        enforce_clean=False)
            except WorkError as exc:
                state.proof_version_obligation = _version_unknown(
                    dict(state.proof_version_obligation), str(exc))
    if (has_freshness_context and state.raw_output["status"] not in raw_output.REFUSALS
            and state.version_obligation["status"] not in VERSION_REFUSALS
            and (state.proof_version_obligation or {}).get("status") not in VERSION_REFUSALS
            and raw_output.evaluate(
            freshness_rules, str(use_rules_path), pr=freshness_state.pr,
            files=freshness_state.files,
            inventory_error=freshness_state.file_inventory_error)["status"] not in raw_output.REFUSALS):
        version_state = replace(freshness_state, version_obligation=state.proof_version_obligation)
        try:
            if (version_state.pr is not None
                    and (version_state.version_obligation or {}).get("declaration") is not None):
                endpoint = f"repos/{state.repo}/pulls/{version_state.pr['number']}"
                _verify_version_identity(github, version_state, _dict(github.get(endpoint), endpoint))
        except WorkError:
            state.proof_version_obligation = version_state.version_obligation
            state.proof_current = False
        else:
            expected_proof = compose_proof(freshness_state, freshness_rules)
            set_proof_freshness(state, expected_proof)
    elif state.pr is not None and _head_sha(state) is not None:
        state.proof_current = False
    state.collection_diagnostics.extend(policy_diagnostics)
    if args.command == "check-in":
        if args.stage is not None:
            raise WorkError("check-in does not accept a stage")
        return _check_in_command(state, args)
    recommendation = decide(state, rules)
    state.recommendation = recommendation
    if args.command == "allowance":
        if getattr(args, "cloud", False) and args.grant:
            # No grant rides the cloud route, so that is the refusal, not the grant's own validity.
            raise WorkError(CLOUD_GRANT_REFUSED)
        # The sentence is the one the launch holds: its grants are validated exactly as run --grant
        # will, and its branch and pull request are the registered tree's and the issue's.
        grants = validated_grants(state, args.grant, args.stage,
                                  _named_continuity(state, args.stage, recommendation))
        return _allowance_command(args, grants, state=state, root=root)
    if args.command is None:
        _emit_report(recommendation.as_dict(), state)
        return 0
    holder_resume = builder_mode() is None and (
        args.stage == "send-back" or (args.stage == "catch-up" and _route(state)["name"] == "builder"))
    if args.stage == "catch-up" and args.budget_override_reason is not None and not holder_resume:
        # Only the builder route's catch-up resume carries a limit to raise; a merge has none.
        raise WorkError("--budget-override-reason requires a named build, handoff, send-back or builder-route "
                        "catch-up and nonempty reason")
    if args.stage == "handoff" or holder_resume or (builder_mode() is None and (
            recommendation.stage == "final-pass" or args.stage in FINAL_PASS_LAUNCHES)):
        try:
            if builder_mode() is None:
                _refuse_final_pass_launch(state, args, recommendation)
            if args.stage == "send-back":
                return _execute_send_back(state, args, github)
            if holder_resume:
                return _catch_up_resume(state, args, recommendation)
            if args.stage == "handoff":
                return _execute_handoff(state, args, root)
        except WorkError as exc:
            exc.stage = args.stage
            raise
    if getattr(args, "job_from_artifact", False) and (args.stage != "use" or builder_mode() is None):
        raise WorkError("--job-from-artifact applies only to a builder's run use")
    # A stand-in executor is handed the named decision as every stage's is; only the real one composes.
    if executor is execute_stage and (
            args.stage == "acceptance-criterion" or (args.stage == "use" and builder_mode() is not None)):
        limit = args.timeout_seconds if args.timeout_seconds is not None else DEFAULT_STAGE_TIMEOUT_SECONDS
        if not math.isfinite(limit) or limit <= 0:
            raise WorkError("--timeout-seconds must be finite and positive")
        return _builder_check(state, args, root, github, f"{limit:g}", rules, use_rules_path)
    decision = _reported_decision(state, Decision(
        args.stage, args.stage not in {"proof", "ready-reviewers", "release-report", "catch-up"},
        _named_continuity(state, args.stage, recommendation),
        "holder-named-stage",
        f"current recommendation: {recommendation.stage} ({recommendation.reason})"
        + (f"; {recommendation.detail}" if recommendation.reason.startswith("governing-record-")
           and recommendation.detail else "")
        # A named run at the final pass says what the ready record left owed, as the read-only decision does.
        + _owed_line(recommendation),
    ))
    grants = validated_grants(state, getattr(args, "grant", None), decision.stage, decision.continuity)
    try:
        if executor is execute_stage:
            return executor(
                state, decision, root, args.instalment, args.holder_session_id,
                dispatch_path=args.dispatch, tree_metadata=args.tree_metadata,
                draft_comment=args.draft_comment,
                timeout_seconds=args.timeout_seconds, transport=github,
                budget_override_reason=args.budget_override_reason,
                restart_unresolved_reason=args.restart_unresolved_reason,
                claude_path=args.claude, codex_path=args.codex,
                handover_recovery_session=args.handover_recovery_session,
                rules=rules, use_rules_path=use_rules_path, floor_command=args.floor_command,
                github_write_grants=grants,
            )
        return executor(state, decision, root, args.instalment, args.holder_session_id)
    except (OSError, UnicodeError, ValueError, WorkError, subprocess.TimeoutExpired) as exc:
        if getattr(exc, "raw_output", None) is None:
            exc.raw_output = state.raw_output
        if getattr(exc, "version_obligation", None) is None:
            exc.version_obligation = state.version_obligation
        exc.proof_version_obligation = state.proof_version_obligation
        _evaluate_reach(state)
        exc.reach = state.reach
        exc.stage = args.stage
        if getattr(exc, "head", None) is None:
            exc.head = _head_sha(state)
        raise


def main(argv: list[str] | None = None, *, started: float | None = None) -> int:
    utf8_stdio()
    # Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    # One scope per run, so each read and each store record is taken once and the split covers the whole run.
    with preflight.scope(started=started, clock_start="process" if started is not None else None):
        try:
            return run(parser().parse_args(argv))
        except (OSError, UnicodeError, ValueError, WorkError, subprocess.TimeoutExpired) as exc:
            # A refusal at the cap is always reported, so the holder reads its reason with the stage's report.
            if (getattr(exc, "raw_output", None) is not None or getattr(exc, "reach", None) is not None
                    or getattr(exc, "version_obligation", None) is not None
                    or isinstance(exc, lifecycle.PreflightCapExceeded)):
                _emit_report({"status": "refused", "reason": str(exc),
                              "stage": getattr(exc, "stage", None), "head": getattr(exc, "head", None),
                              "version_obligation": getattr(exc, "version_obligation", None),
                              "proof_version_obligation": getattr(exc, "proof_version_obligation", None),
                              "reach": getattr(exc, "reach", None)},
                             raw=getattr(exc, "raw_output", None))
            print(f"work: {exc}", file=sys.stderr)
            split = _reported_split()
            if split is not None:
                print("work: preflight " + json.dumps(split, ensure_ascii=True, sort_keys=True), file=sys.stderr)
            return 1


if __name__ == "__main__":
    # The run's clock starts at the process's creation, so module loading is in its split.
    raise SystemExit(main(started=preflight.process_started()))
