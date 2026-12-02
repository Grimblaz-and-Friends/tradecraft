#!/usr/bin/env python3
"""Launch or resume an implementer and retain the dispatch evidence.

Usage: python <plugin-root>/lib/dispatch_implementer.py --dispatch FILE --root DIR
       --work ISSUE --stage NAME --settings-source SOURCE --settings-scope SCOPE
       [--resume SESSION_ID --vendor VENDOR] [--artifact-brief FILE]

Artifact launches and resumes require --artifact-brief FILE containing the
affirmed brief comment's text, independently of the dispatch instructions.

Every invocation is a separate record. ``--resume`` is explicit; ``--last`` and
``--ephemeral`` are deliberately absent because either can defeat continuity.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from difflib import SequenceMatcher
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

import dispatch_record as records
import cap_declaration
import artifact_tree
import cloud_build
from dispatch_lifecycle import (CLAUDE_DISALLOWED_ARGUMENT, CLAUDE_DISALLOWED_TOOLS, LEASE_NOTICE,
                                claude_launch_controls, claude_launch_env, claude_launch_notice,
                                claude_stream_check, claude_terminal, claude_write_bound_notice,
                                stream_check_reason, stream_check_record)
import github_allowance
import launch_tree
import launch_bound
import launch_settings
import lease
import preflight
import run_lifecycle as lifecycle
from codex_pytest import implementer_pytest_overrides
from seat_process import run_process
import implementer_environment as environments
import implementer_policy as policy
import keep_warm
import codex_implementer as native_codex
import codex_log
from vendor_cli import CliError, resolve_command
from winio import utf8_stdio

PROFILES = {
    "artifact_author": {
        "codex": ("gpt-6.2-sol", "xhigh"),
        "claude": ("claude-opus-5-5", "high"),
    },
    "implementer": {
        "codex": ("gpt-6.2-sol", "xhigh"),
        "claude": ("claude-opus-5-5", "high"),
    },
}
DEFAULT_MODEL = PROFILES["implementer"]["codex"][0]
DEFAULT_EFFORT = "xhigh"
SESSION = re.compile(r"(?im)^session id:\s*([0-9a-f]{8}-[0-9a-f-]{27,})\s*$")
# Each snapshot of the launch comparison (#906) may take this long; the after
# snapshot is further capped by the cleanup reserve.
COMPARISON_SECONDS = 120


def new_session_id() -> str:
    return str(uuid.uuid4())


class ImplementerError(RuntimeError):
    """The implementer launch cannot produce trustworthy continuation evidence."""


def read_machine_vendor(setting_path: Path | None = None) -> tuple[str, str]:
    """Read the fresh implementer vendor once, including its reportable source."""
    path = setting_path or Path.home() / ".tradecraft" / "implementer-vendor"
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        return "codex", f"absent machine file: {path}"
    except OSError as exc:
        raise ImplementerError(f"cannot read implementer vendor setting {path}: {exc}") from exc
    try:
        vendor = content.decode("utf-8").strip()
    except UnicodeError as exc:
        raise ImplementerError(f"invalid UTF-8 in implementer vendor setting {path}") from exc
    if vendor not in {"codex", "claude"}:
        raise ImplementerError(f"implementer vendor setting {path} must contain codex or claude")
    return vendor, f"machine file {path}: {vendor}"


INSTRUCTION_SHIM_PREFIX = environments.INSTRUCTION_SHIM_PREFIX
# Every Claude launch's own instruction file opens with this rule. The file
# reaches every launch, including one whose prompt the holder wrote by hand,
# where a prompt line would reach only a prompt the entrance composed.
# Design: lib/DESIGN.md#the-launchs-working-copies-and-branches
LAUNCH_HELPER_RULE = (
    "**This launch keeps every helper in this tree.** Run each helper agent "
    "inside this tree: give no Agent call an `isolation` value, use `general-purpose` (or no "
    "`subagent_type`) unless a type's definition is known to set no isolation, and do not use "
    "EnterWorktree. Do not make another working copy or branch from the shell either. The runtime "
    "would put a separate copy under the repository's main checkout, outside this launch's write "
    "bound, where its work goes unchecked. This launch refuses such a call before it runs, and a "
    "refused call fails this turn. Where any other instruction says to give a file-editing helper "
    "its own working copy, this launch's rule governs here. Keep two helpers off the same file at "
    "the same time instead."
)


def _import_path(path: str) -> str:
    """A Claude ``@`` import ends at an unescaped space; a backslash keeps it whole."""
    return path.replace(" ", "\\ ")


def instruction_shim_plan(tree: Path, git_dir: Path | None) -> list[tuple[Path | None, str]]:
    """Where the launch's own instruction file may live, in order, with its import line.

    Every Claude launch gets one carrying ``LAUNCH_HELPER_RULE``. The
    runtime loads a tree's own CLAUDE.md through ``--add-dir``, so such a tree's
    file goes in the invocation's temporary directory (``None``) with no import.
    A tree whose rules live only in AGENTS.md gets an import of it: the
    first placement is the tree's git directory with a relative import; the
    second is the invocation's temporary directory with an absolute import. An
    import containing ``#`` did not deliver in any spiked form, so it is never
    offered. A tree that needs an import and has no placement refuses the launch.
    """
    if (tree / "CLAUDE.md").exists() or (tree / ".claude" / "CLAUDE.md").exists():
        return [(None, "")]
    target = tree / "AGENTS.md"
    if not target.exists():
        return [(None, "")]
    candidates: list[tuple[Path | None, str]] = []
    if git_dir is not None:
        try:
            relative = os.path.relpath(target, git_dir / (INSTRUCTION_SHIM_PREFIX + "x"))
        except ValueError:
            relative = None  # another drive has no relative path
        if relative is not None and "#" not in relative:
            candidates.append((git_dir, "@" + _import_path(relative.replace("\\", "/"))))
    if "#" not in target.as_posix():
        candidates.append((None, "@" + _import_path(target.as_posix())))
    if not candidates:
        raise ImplementerError(
            f"refusing the Claude launch: tree {tree} has AGENTS.md and no CLAUDE.md, and neither "
            "shim placement can import AGENTS.md without '#' in the import path, which the runtime "
            "does not load; relaunch on Codex or move the tree")
    return candidates


# A stretch builder's turn stands after a refusal it recovered from, so its instruction file says so.
STRETCH_HELPER_RULE = LAUNCH_HELPER_RULE.replace(
    "and a refused call fails this turn.",
    "and the refusal is recorded; in this stretch launch the turn goes on.")


@contextmanager
def instruction_shim(candidates: list[tuple[Path | None, str]], temporary: Path, dispatch_id: str,
                     rule: str = LAUNCH_HELPER_RULE):
    """Write the launch's own instruction file for this invocation only, and remove it when it ends."""
    if not candidates:
        yield None
        return
    errors = []
    for parent, line in candidates:
        directory = (parent or temporary) / (INSTRUCTION_SHIM_PREFIX + dispatch_id)
        try:
            directory.mkdir()
        except OSError as exc:
            errors.append(f"{directory}: {exc}")
            continue
        try:
            text = rule + "\n" + (f"\n{line}\n" if line else "")
            (directory / "CLAUDE.md").write_bytes(text.encode("utf-8"))
            yield directory
        finally:
            shutil.rmtree(directory, ignore_errors=True)
        return
    raise ImplementerError("cannot write the launch's instruction file: " + "; ".join(errors))


def _stop_waiting(args: argparse.Namespace, deadline, metadata: dict) -> None:
    """End the waiting sessions this launch replaces, just before it starts its process.

    Any route or vendor counts. A launch that ends before starting anything
    leaves the waiting session the entrance resumes next, so its keep-warm stays.
    Design: lib/DESIGN.md#keeping-a-waiting-session-warm
    """
    held = getattr(args, "keep_warm_held", None)
    if held is None:
        return
    try:
        # A ping in flight is waited for only within what the launch's own deadline leaves; before the
        # window opens, only until the spawn can still fall by the cap's end.
        wait = (max(0.0, deadline.cap_left() - lifecycle.SPAWN_MARGIN_SECONDS)
                if deadline.cap is not None and not deadline.in_window else deadline.remaining())
    except TimeoutError:
        wait = 0.0
    held.enter_context(keep_warm.stop_for_launch(args.work, args.stage, args.resume, wait_seconds=wait,
                                                 instalment=metadata.get("instalment")))


def _keep_warm_settings(path: Path) -> bytes | str:
    """The prepared settings a ping reuses, or why they can't be read.

    Only keep-warm needs them, so a failed read is a keep-warm fault at the
    turn's end and never a failed preparation of the launch.
    """
    try:
        return path.read_bytes()
    except OSError as exc:
        return f"cannot read the prepared settings {path}: {exc}"


def _shim_record(shim: Path | None) -> dict[str, str] | None:
    # An unreadable instruction file must never change the launch, so keep-warm
    # goes without it; the ping then misses only that file, not the cached conversation.
    if shim is None:
        return None
    try:
        return {"directory": str(shim), "text": (shim / "CLAUDE.md").read_bytes().decode("utf-8")}
    except (OSError, UnicodeError):
        return None


def build_command(args: argparse.Namespace, executable: list[str], last_message: Path) -> list[str]:
    if args.vendor == "claude":
        command = [
            *executable, "-p", "--model", args.model, "--effort", args.effort,
            "--output-format", "stream-json", "--verbose", "--permission-mode", "auto",
            "--setting-sources", "user", "--plugin-dir",
            str(Path(__file__).resolve().parent.parent),
            "--strict-mcp-config", "--no-chrome",
            # With the child's ADDITIONAL_CLAUDE_MD, the runtime loads this
            # tree's own root instructions and imports; nothing above it.
            "--add-dir", str(Path(args.root).expanduser().resolve()),
            # One =-joined argument: the flag is variadic and would otherwise
            # swallow whatever argument follows it.
            CLAUDE_DISALLOWED_ARGUMENT,
        ]
        if getattr(args, "instruction_shim", None):
            command.extend(("--add-dir", str(args.instruction_shim)))
        if getattr(args, "launch_settings_path", None):
            command.extend(("--settings", args.launch_settings_path))
        if args.resume:
            command.extend(("--resume", args.resume))
        elif args.session_id:
            command.extend(("--session-id", args.session_id))
        return command
    return native_codex.command(executable, implementer_pytest_overrides(),
                                artifact=getattr(args, "stage", None) == "artifact",
                                writable_roots=([records.default_record_root()]
                                                if getattr(args, "stage", None) == STRETCH else None))


def _claude_result(raw: bytes, check: dict | None = None, *, refusals_stand: bool = False
                   ) -> tuple[bool, bytes, str | None, str]:
    """(complete, final message, session, failure reason) of a Claude result.

    A reported permission denial fails the result unless ``refusals_stand``, which only a stretch
    builder's launch passes: a builder that recovered from a refusal and finished keeps its return,
    and its run record lists the refusal. Design: lib/DESIGN.md#the-launchs-working-copies-and-branches
    """
    check = claude_stream_check(raw) if check is None else check
    value = check["return"] or claude_terminal(raw)
    if value is None:
        return False, b"", None, "claude returned invalid JSON"
    if not isinstance(value, dict) or value.get("type") != "result":
        return False, b"", None, "claude returned no final result"
    session = value.get("session_id")
    if not isinstance(session, str) or not re.fullmatch(r"[0-9a-f-]{36}", session, re.I):
        session = None
    if check["status"] == "work_outlived_return":
        return False, b"", session, stream_check_reason(check)
    if value.get("permission_denials") and not refusals_stand:
        return False, b"", session, "Claude reported a tool permission denial; see its stdout log"
    if value.get("is_error") is not False or value.get("subtype") != "success":
        return False, b"", session, str(value.get("result") or "claude reported an error")
    message = value.get("result")
    if not isinstance(message, str):
        return False, b"", session, "claude result lacks final text"
    return True, message.encode("utf-8"), session, ""


def _finish_comparison(comparison, error, deadline, *, process_started=True, record=None) -> dict[str, object]:
    """The after-snapshot; one that cannot run is held as unrecorded (#906).

    A launch that failed before its process call ran nothing, so it records
    ``not-launched``. ``attempt["launched"]`` can't decide this: an unresolved
    Windows launch keeps it False though its process may have run.
    """
    if not process_started:
        return launch_bound.not_launched()
    if comparison is None:
        return launch_bound.unrecorded(error or "no comparison was prepared")
    try:
        seconds = deadline.probe(COMPARISON_SECONDS, cleanup=True)
    except TimeoutError as exc:
        return launch_bound.unrecorded(f"after-snapshot had no cleanup window: {exc}")
    try:
        # The run's own stream names what it made.
        return comparison.finish(seconds, record=record)
    except (OSError, RuntimeError, ValueError, TypeError) as exc:
        return launch_bound.unrecorded(f"comparison failed: {type(exc).__name__}: {exc}")


def _handover_phase(path: Path, session: str, phase: str) -> None:
    try:
        value = json.loads(path.read_bytes())
    except (OSError, UnicodeError, ValueError) as exc:
        raise ImplementerError(f"cannot read handover reservation: {path}") from exc
    if not isinstance(value, dict) or value.get("replacement_session") != session:
        raise ImplementerError(f"handover reservation does not match selected session: {path}")
    value["phase"] = phase
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".handover-", delete=False) as stream:
        staged = Path(stream.name)
        stream.write(records.json_bytes(value))
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def _thread_id(events: list[dict[str, object]], stderr: bytes) -> tuple[str | None, str]:
    ids = [event.get("thread_id") for event in events
           if event.get("type") == "thread.started" and isinstance(event.get("thread_id"), str)]
    if ids:
        return ids[-1], "codex JSONL thread.started.thread_id"
    match = SESSION.search(stderr.decode("utf-8", errors="replace"))
    return (match.group(1), "codex stderr session id header") if match else (None, "")


ARTIFACT_BODY_WORDS = 8
ARTIFACT_RETURN_MAX_BYTES = 240_000
ARTIFACT_RETURN_INSTRUCTION = (
    f"Return the whole artifact in at most {ARTIFACT_RETURN_MAX_BYTES:,} UTF-8 bytes, "
    "including the quoted affirmed brief and all artifact text. The bound counts the whole "
    "final message encoded as UTF-8, including whitespace and line endings. Preserve every decision and "
    "acceptance criterion when condensing. If this turn resumes an oversized return, condense "
    "it to the bound and return the whole revised artifact."
)
ARTIFACT_RETURN_REQUIREMENT = (
    "expected the affirmed brief anywhere in the return and an artifact body after it with at least "
    f"{ARTIFACT_BODY_WORDS} non-location words"
)


def _artifact_body_present(tail: str) -> bool:
    """Count prose outside headings, location lines and retrieval instructions."""
    prose = []
    for line in tail.splitlines():
        if re.match(r"^\s*#", line):
            continue
        if re.search(
            r"https?://|file://|[A-Za-z]:[\\/]|(?:^|\s)[/~]\S|"
            r"(?:[\w.-]+[\\/])+[\w.-]+|[\w.-]+\.(?:md|txt|docx|pdf)\b|"
            r"\[[^\]]*\]\([^)]*\)", line, re.IGNORECASE,
        ):
            continue
        if re.search(
            r"\b(?:fetch|retrieve|open|read|see|download|find)\b.*"
            r"\b(?:file|document|artifact|path|link|there|here)\b|"
            r"\b(?:artifact|document|draft|file)\s+(?:is|was|has been)\s+"
            r"(?:in|at|saved|written|located|available|attached)\b", line, re.IGNORECASE,
        ):
            continue
        prose.append(line)
    return len(re.findall(r"[^\W\d_]{2,}", "\n".join(prose))) >= ARTIFACT_BODY_WORDS


def artifact_carried_span(expected: str, returned: str) -> tuple[int, int] | None:
    """Recognize the existing brief/body form and expose its original carried span."""
    def normalize(text: str) -> tuple[str, list[int]]:
        characters, origins = [], []
        offset = 0
        for match in re.finditer(r"[^\r\n]*(?:\r\n|\r|\n|$)", text):
            raw_line = match.group()
            line = raw_line.rstrip("\r\n")
            prefix = re.match(r"^\s*(?:>\s*)+", line)
            start = prefix.end() if prefix else 0
            characters.extend(line[start:])
            origins.extend(range(offset + start, offset + len(line)))
            if len(raw_line) > len(line):
                characters.append("\n")
                origins.append(offset + len(line))
            offset += len(raw_line)
        unquoted = "".join(characters)
        excluded = set()
        for match in re.finditer(r"<!--.*?-->", unquoted, flags=re.DOTALL):
            excluded.update(range(match.start(), match.end()))
        return ("".join(char for index, char in enumerate(characters) if index not in excluded),
                [origin for index, origin in enumerate(origins) if index not in excluded])

    def close(left: str, right: str) -> bool:
        comparison = SequenceMatcher(None, left, right, autojunk=False)
        if comparison.ratio() >= 0.98:
            return True
        edits = sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2
                    in comparison.get_opcodes() if tag != "equal")
        return edits <= 4

    words = normalize(expected)[0].split()
    if not words:
        return None
    text, origins = normalize(returned)
    tokens = list(re.finditer(r"\S+", text))
    brief = " ".join(words)
    anchor_size = min(8, len(words))
    anchor = " ".join(words[:anchor_size])
    for start in range(len(tokens) - len(words) + 1):
        candidate = [token.group() for token in tokens[start:start + len(words)]]
        if close(anchor, " ".join(candidate[:anchor_size])) and close(brief, " ".join(candidate)):
            tail = text[tokens[start + len(words) - 1].end():]
            if _artifact_body_present(tail):
                raw_start = origins[tokens[start].start()]
                # Include the full first brief line, preserving its quote prefix.
                raw_start = max(returned.rfind("\n", 0, raw_start), returned.rfind("\r", 0, raw_start)) + 1
                before = returned[:raw_start].splitlines(keepends=True)
                while before and re.fullmatch(r"\s*(?:>\s*)*", before[-1]):
                    before.pop()
                if before and re.fullmatch(
                        r"\s*(?:>\s*)*<!--\s*tradecraft:affirmed-brief:v1\s*-->\s*", before[-1]):
                    raw_start = sum(len(line) for line in before[:-1])
                return raw_start, len(returned)
    return None


def artifact_opening_carries_brief(expected: str, returned: str) -> bool:
    """Keep the completeness recognizer's boolean calling contract."""
    return artifact_carried_span(expected, returned) is not None


def validate_artifact_return(expected: str, returned: str | bytes) -> dict[str, object]:
    """Bound the native final message before comparing its brief and following prose."""
    message = returned if isinstance(returned, bytes) else returned.encode("utf-8")
    count = len(message)
    if count > ARTIFACT_RETURN_MAX_BYTES:
        reason = (
            f"artifact return has {count:,} UTF-8 bytes; maximum is "
            f"{ARTIFACT_RETURN_MAX_BYTES:,} UTF-8 bytes"
        )
    else:
        text = message.decode("utf-8", errors="replace")
        reason = "" if artifact_opening_carries_brief(expected, text) else (
            ARTIFACT_RETURN_REQUIREMENT if text.strip() else
            "artifact turn completed without final text; " + ARTIFACT_RETURN_REQUIREMENT)
    return {
        "status": "fail" if reason else "pass", "reason": reason,
        "maximum_bytes": ARTIFACT_RETURN_MAX_BYTES,
        "observed_bytes": count,
    }


def _cloud_route(args: argparse.Namespace) -> tuple[dict | None, str, str | None] | None:
    """The cloud route for a set-up repository's Claude launch, or None for local.

    A follow-up goes wherever its session runs: a ``cse_`` session is a cloud
    session, and a UUID session started locally is resumed locally.
    Design: lib/DESIGN.md#the-cloud-route
    """
    return cloud_build.launch_route(args.stage, args.resume, args.work)


STRETCH = "stretch"
STRETCH_DISPATCH = launch_tree.DISPATCH_VARIABLE
STRETCH_WORK = launch_tree.WORK_VARIABLE


def _refuse_inside_a_stretch(args: argparse.Namespace) -> None:
    """A builder launches no implementer: that would be a second writer at its stage.

    Checked before any worktree, branch or bundle exists. A tree check that could not be made
    refuses only where the variable says a stretch is running; otherwise the launch goes on, and
    its request record names the bundle whose check failed.
    Design: lib/DESIGN.md#a-builders-own-checks-and-writes
    """
    holding = launch_tree.stretch_holding(records.default_record_root())
    args.stretch_tree_unknown = None
    if holding.state == "held" or os.environ.get(STRETCH_DISPATCH):
        raise ImplementerError("a builder launches no implementer")
    if holding.state == "unknown":
        args.stretch_tree_unknown = holding.record()


def _validate_stretch(args: argparse.Namespace) -> None:
    """A stretch launch carries one change from handoff to ready: Claude or Codex, local, and named whole.

    Design: lib/DESIGN.md#a-builders-own-checks-and-writes, lib/DESIGN.md#a-codex-builder
    """
    if not args.holder_session_id:
        raise ImplementerError("a stretch launch requires --holder-session-id")
    if not args.lineage_branch:
        raise ImplementerError("a stretch launch requires --lineage-branch")
    if github_allowance.issue_of(args.work) is None:
        raise ImplementerError("a stretch launch requires --work owner/name#n")
    # The cloud route is decided per stage, and `stretch` is not one of its stages, so the question is
    # whether this repository's builds go to the cloud. A resumed session runs where it started, which
    # for a stretch, refused on the cloud from its first launch, is always here.
    if not args.resume and cloud_build.launch_route("build", None, args.work) is not None:
        raise ImplementerError("cloud builds keep the relay route")


def _stretch_parts(args, child_env: dict, dispatch_id: str, request_path: Path, record_path: Path,
                   root: Path) -> Path:
    """What a stretch adds to either vendor's launch before its comparison: its variables and its pointer.

    The builder's shell children inherit the first two variables; the worker names its job from the third and
    drops it. The pointer is where the tree check reads which stretch launches may hold a process, written before
    the comparison's first snapshot so its removal or rewrite is held; a fresh Codex launch's names no session until
    its thread starts. Design: lib/DESIGN.md#a-builders-own-checks-and-writes, lib/DESIGN.md#a-codex-builder
    """
    child_env.update({STRETCH_DISPATCH: dispatch_id, STRETCH_WORK: args.work, launch_tree.JOB_VARIABLE: dispatch_id})
    return launch_tree.write_pointer(
        records.default_record_root(), dispatch_id=dispatch_id, work=args.work, request=request_path,
        run=record_path, session_id=args.resume or args.session_id, launcher=lifecycle.process_identity(),
        root=root, vendor=args.vendor)


def _plan_comparison(args, root: Path, env: dict, output: Path, request_path: Path, dispatch_id: str,
                     pointer: Path | None, *, holder_root: Path | None = None):
    """Keep the holder in coverage even when an artifact author runs in an independent copy.

    Design: lib/DESIGN.md#the-launchs-working-copies-and-branches
    """
    try:
        return launch_bound.Comparison(
            root=root, env=env, launcher_plugin=Path(__file__).resolve().parent.parent, own_output=output,
            own_request=request_path, holder_session_id=args.holder_session_id, dispatch_id=dispatch_id,
            refs=True, own_pointer=pointer, own_row_resnapshot=args.stage == STRETCH,
            holder_root=holder_root), None
    except (OSError, ValueError, TypeError) as exc:
        return None, f"coverage could not be planned: {exc}"


def codex_stretch_notice(allocation_seconds: float, allowance: dict, *, leased: bool = True,
                         stated: bool = False) -> bytes:
    """What a Codex builder is told beyond its handoff: its time, its reviewer, and what checks its GitHub calls.

    It says nothing of Claude's tools, which a Codex builder hasn't; a launch with no lease, as a direct one may
    be, is told its fixed stop instead, and one whose dispatch already states its allowance isn't told it twice.
    Design: lib/DESIGN.md#a-codex-builder
    """
    seconds = f"{allocation_seconds:.3f}".rstrip("0").rstrip(".")
    return ("Launcher notice: " + (LEASE_NOTICE.format(seconds=seconds) if leased else
                                   f"This launch stops you after {seconds} seconds, and nobody renews it.\n")
            + "Where your sandbox refuses a step the handoff asks for, request approval for that same step and go "
              "on when Codex's reviewer approves it. A declined check is one you cannot launch, which the handoff's "
              "stop rule names; any other declined step is a write you may not make, which your readiness record's "
              "`decisions` names with why the work needs it.\n"
            + "Launcher GitHub write bound: "
            + ("Your handoff states your GitHub allowance." if stated else github_allowance.sentence(allowance))
            + " " + github_allowance.CODEX_UNCHECKED + "\n").encode("utf-8")


def _require_lineage_branch(root: Path, branch: str) -> None:
    """The branch a stretch builder may push is the one its root has checked out, so the allowance names its own work."""
    try:
        result = subprocess.run(["git", "-C", str(root), "symbolic-ref", "--quiet", "--short", "HEAD"],
                                capture_output=True, stdin=subprocess.DEVNULL, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        raise ImplementerError(f"the branch checked out at {root} could not be read: {exc}") from exc
    current = result.stdout.decode("utf-8", "replace").strip()
    if result.returncode != 0 or current != branch:
        raise ImplementerError(f"--lineage-branch {branch} is not the branch checked out at {root} "
                               f"({current or 'none'})")


def _require_own_registration(root: Path, work: str, branch: str) -> None:
    """A root registered to one change launches a stretch only for that change, so its allowance names no other.

    A root nobody registered has no registration to disagree with, and launching one is how the stage
    is tried on a throwaway repository, so it launches as it is.
    """
    path = launch_bound.registry_path(Path.home())
    rows = launch_bound._registry_rows(path)
    if rows is None:
        raise ImplementerError(f"the implementation registry {path} could not be read")
    target = os.path.normcase(str(root.resolve()))
    for row in rows:
        if row.get("active") is not True or not isinstance(row.get("root"), str):
            continue
        if os.path.normcase(str(Path(row["root"]).resolve())) != target:
            continue
        registered = (str(row.get("repository") or "").casefold(), row.get("issue"), row.get("branch"))
        if registered != (github_allowance.repository_of(work).casefold(), github_allowance.issue_of(work), branch):
            raise ImplementerError(f"{root} is registered to {row.get('repository')}#{row.get('issue')} on "
                                   f"{row.get('branch')}, not {work} on {branch}")


def _spelling(text: str) -> str:
    """A path or command as a match reads it: a guard logs the resolved path, the call the written one."""
    return text.replace("\\", "/").casefold()


def _stream_position(entry: dict, calls: list[tuple[str | None, list[str]]],
                     taken: set[tuple[int, str]] = frozenset(), denied: set[int] = frozenset()) -> int:
    """Where a refusal's call stands among the run's tool calls: by tool-use id, else by its text.

    A call takes one report from each source, so one command refused twice is two entries. A
    refusal placed by its text goes to the first call open to its source whose input holds that text
    exactly, so `a.py` never lands on `a.py.bak`, denied calls first, so an earlier allowed call naming
    the same path never takes it. Where no call holds it exactly, calls that only contain it and tie
    while they differ leave it unplaced rather than merge two refusals. Unplaced refusals sort after
    every call.
    """
    wanted_id = _tool_use_id(entry)
    if wanted_id:
        return next((position for position, (call_id, _) in enumerate(calls) if call_id == wanted_id),
                    len(calls))
    texts = [_spelling(text) for text in entry.get("texts") or () if text]
    open_calls = [(position, leaves) for position, (_, leaves) in enumerate(calls)
                  if (position, entry["source"]) not in taken]
    exact = [call for call in open_calls if any(text == leaf for text in texts for leaf in call[1])]
    partial = [call for call in open_calls if any(text in leaf for text in texts for leaf in call[1])]
    if exact:
        # Calls of one command differ only in fields such as `description`, so an exact match is no tie.
        return ([call for call in exact if call[0] in denied] or exact)[0][0]
    preferred = [call for call in partial if call[0] in denied] or partial
    if preferred and all(leaves == preferred[0][1] for _, leaves in preferred):
        return preferred[0][0]
    return len(calls)


def _tool_use_id(entry: dict) -> str | None:
    denial = entry.get("denial") if isinstance(entry.get("denial"), dict) else {}
    return entry.get("tool_use_id") or denial.get("tool_use_id")


def _stream_calls(stream: bytes) -> list[tuple[str | None, list[str]]]:
    return [(block.get("id"), [_spelling(leaf) for leaf in launch_bound._leaves(block.get("input"))])
            for event in launch_bound._stream_events(stream) for block in launch_bound._blocks(event)
            if block.get("type") == "tool_use"]


def _earliest(*times: object) -> str | None:
    """The earliest of ISO-8601 times as written; a report with no readable time adds none."""
    read = []
    for text in times:
        try:
            moment = datetime.fromisoformat(text) if isinstance(text, str) else None
        except ValueError:
            moment = None
        if moment is not None:
            read.append((moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc), text))
    return min(read)[1] if read else None


def _stretch_refusals(record: dict, attempt: dict, args: argparse.Namespace) -> None:
    """One entry per refused call, in stream order, naming every source that reported it.

    A call the GitHub bound or the file guard refuses is also reported by Claude as a permission
    denial, so the two reports of one call are one entry, at the earliest time any of them gives;
    Claude's denial carries one only where its report does. The run stands after them.
    """
    found: list[dict[str, object]] = []
    for refusal in record.get("github_write_refusals") or ():
        found.append({"source": "github-write-bound", "tool": refusal.get("tool"),
                      "command": refusal.get("command"), "reason": refusal.get("reason"),
                      "at": refusal.get("at"), "texts": [refusal.get("command")]})
    for refusal in (record.get("write_guard") or {}).get("refusals") or ():
        found.append({"source": "file-write-guard", "tool": refusal.get("tool"),
                      "command": refusal.get("canonical") or refusal.get("raw"),
                      "reason": refusal.get("reason"), "at": refusal.get("at"),
                      "texts": [refusal.get("raw"), refusal.get("canonical")]})
    for denial in attempt.get("permission_denials") or ():
        found.append({"source": "permission-denial",
                      "tool": denial.get("tool_name") if isinstance(denial, dict) else None,
                      "reason": "Claude reported a tool permission denial",
                      "at": denial.get("at") if isinstance(denial, dict) else None, "denial": denial})
    calls = _stream_calls(getattr(args, "stretch_stream", b"") or b"")
    merged: dict[int, dict[str, object]] = {}
    unplaced: list[dict[str, object]] = []
    taken: set[tuple[int, str]] = set()
    positions: dict[int, int] = {}
    # Reports that carry a tool-use id are placed first, so one placed by its text knows the denied calls.
    for index, entry in sorted(enumerate(found), key=lambda item: _tool_use_id(item[1]) is None):
        denied = {positions[i] for i in positions if "denial" in found[i]}
        positions[index] = _stream_position(entry, calls, taken, denied)
        taken.add((positions[index], entry["source"]))
    for index, entry in enumerate(found):
        position = positions[index]
        entry.pop("texts", None)
        entry["at"] = _earliest(entry["at"])
        if position == len(calls):
            unplaced.append({**entry, "sources": [entry["source"]]})
            continue
        if position not in merged:
            merged[position] = {**entry, "sources": [entry["source"]]}
            continue
        # The first report of a call names the entry: the bound's, which says what was refused and
        # why, comes before Claude's denial, which says only that a call was denied.
        held = merged[position]
        held["sources"].append(entry["source"])
        held["at"] = _earliest(held["at"], entry["at"])
        if "denial" in entry:
            held["denial"] = entry["denial"]
    record["refusals"] = [merged[position] for position in sorted(merged)] + unplaced
    log = getattr(args, "stretch_guard_log", None)
    if record.get("github_write_refusals_unknown") or (log is not None and not Path(log).is_file()):
        record["refusals_unknown"] = True


def _observe_thread(growing, pointer: Path | None, comparison=None):
    """The thread Codex started, given to the run record and, for a builder, to its pointer, which predates it.

    The comparison takes the pointer's state again after that write, which is the launcher's own.
    """
    if pointer is None:
        return growing.observe

    def observe(session: str, source: str) -> None:
        growing.observe(session, source)
        try:
            launch_tree.name_session(pointer, session)
            if comparison is not None:
                comparison.own_pointer_rewritten()
        except (OSError, ValueError, RuntimeError):
            pass  # The run record still names the session, which a resume reads.
    return observe


def _reviewer_decisions(events: list[dict]) -> list[dict]:
    """Each decision Codex's reviewer made in the turn, so a release report names a decline without the log."""
    reader = codex_log.Reader()
    for event in events:
        reader.feed(event)
    return [review.record() for review in reader.reviews]


def _spawned_nothing(attempt, deadline, args) -> None:
    """An attempt that started nothing opens no window and names no spawn; the cap runs on.

    Design: lib/DESIGN.md#a-runs-window-and-the-entrances-cap
    """
    attempt.pop("pre_spawn_seconds", None)
    attempt.pop("pre_spawn_parts", None)
    deadline.withdraw_window()
    lifecycle.write_launch_notice(getattr(args, "launch_notice", None), deadline)


def run_implementer(args: argparse.Namespace) -> int:
    leased = getattr(args, "lease_seconds", None)
    if leased is not None:
        # A fixed figure on a leased launch would bring back the stop the lease removes.
        # Design: lib/DESIGN.md#the-builder-route
        if args.stage != STRETCH:
            raise ImplementerError("--lease-seconds is for a stretch launch")
        if args.timeout_seconds is not None or getattr(args, "limit_declared", False):
            raise ImplementerError("a leased stretch takes no --timeout-seconds: its lease bounds it")
        if not math.isfinite(leased) or leased <= 0:
            raise ImplementerError("--lease-seconds must be finite and positive")
        # The lease, not one command's limit, bounds the builder's run, so the lease is its allocation.
        args.timeout_seconds = leased
    if args.timeout_seconds is None:
        args.timeout_seconds = (lifecycle.DEFAULT_BUILD_TIMEOUT_SECONDS if args.stage in ("build", STRETCH)
                                else lifecycle.DEFAULT_STAGE_TIMEOUT_SECONDS)
    cap_seconds = getattr(args, "preflight_cap_seconds", None)
    cap_reason = getattr(args, "preflight_cap_reason", None)
    try:
        lifecycle.validate_cap_flags(cap_seconds, cap_reason)
    except ValueError as exc:
        raise ImplementerError(str(exc)) from exc
    deadline = lifecycle.stage_deadline(args.stage, args.timeout_seconds,
                                         started=getattr(args, "invocation_started_monotonic", None),
                                         declared=True if getattr(args, "limit_declared", False) else None,
                                         cap=cap_seconds, cap_reason=cap_reason)
    return cap_declaration.launcher_run(args, deadline, lambda: _launch_implementer(args, deadline),
                                        "implementer")


def _launch_implementer(args: argparse.Namespace, deadline) -> int:
    deadline.remaining()  # A launch whose cap has ended reserves no bundle.
    # The launch's environment changes are read against the launcher's own,
    # taken before an artifact launch sanitizes it.
    if getattr(args, "keep_warm_env", None) is None:
        args.keep_warm_env = dict(os.environ)
    args.keep_warm_pending = None
    # This joins the scope `main` opened, and gives a launcher called in process
    # without `main`, as the entrance's tests call it, its own scope seeded from the handoff.
    # Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    seed = preflight.load_handoff(getattr(args, "preflight_input", None))
    with preflight.scope(seed=seed), ExitStack() as preparation, lifecycle.deadline_scope(deadline), \
            ExitStack() as held:
        # Everything before the recipient's spawn that no other part claims; the
        # spawn closes it, so the recipient's own time is never counted here.
        preparation.enter_context(preflight.part("launch_preparation"))
        args.preparation_timer = preparation
        # Holds a resumed session's ping lock until the launch returns.
        args.keep_warm_held = held
        if args.stage == "artifact":
            with artifact_tree.isolated_git_environment():
                code = _run_implementer(args, deadline)
        else:
            code = _run_implementer(args, deadline)
    if args.keep_warm_pending is not None:
        # Started directly, the launcher is the outermost process: its last act,
        # after its own cleanup. Design: lib/DESIGN.md#keeping-a-waiting-session-warm
        keep_warm.start_runner(args.keep_warm_pending, args.keep_warm_env)
    return code


def _run_implementer(args: argparse.Namespace, deadline) -> int:
    role = "artifact_author" if args.stage == "artifact" else "implementer"
    machine_vendor, machine_source = read_machine_vendor()
    if args.vendor is None:
        if args.resume:
            raise ImplementerError("direct resume requires --vendor from the recorded session")
        if args.vendor_source:
            raise ImplementerError("--vendor-source requires --vendor")
        args.vendor, args.vendor_source = machine_vendor, machine_source
    elif not args.vendor_source:
        args.vendor_source = f"explicit --vendor {args.vendor}"
    if args.vendor not in ("codex", "claude"):
        raise ImplementerError(f"unknown implementer vendor: {args.vendor}")
    _refuse_inside_a_stretch(args)
    if args.stage == STRETCH:
        _validate_stretch(args)
    if args.model is not None and not args.model.strip():
        raise ImplementerError("--model must be nonempty when supplied")
    if args.effort is not None and not args.effort.strip():
        raise ImplementerError("--effort must be nonempty when supplied")
    selected_path = getattr(args, args.vendor)
    unavailable_reason = getattr(args, f"{args.vendor}_unavailable_reason")
    if selected_path and unavailable_reason:
        raise ImplementerError(f"{args.vendor} cannot be both explicit and unavailable")
    explicit_executable = resolve_command(args.vendor, selected_path) if selected_path else None
    profile_model, profile_effort = PROFILES[role][args.vendor]
    bridge = (launch_settings.read_bridge() if args.model is None or args.effort is None
              else launch_settings.Bridge(launch_settings.default_path().resolve()))
    settings = launch_settings.resolve(
        role, args.vendor, profile_model, profile_effort,
        "dispatch_implementer default", "dispatch_implementer default", bridge=bridge,
        explicit_model=args.model, explicit_effort=args.effort,
        explicit_model_source=args.model_source or args.settings_source,
        explicit_effort_source=args.effort_source or args.settings_source,
    )
    args.model, args.effort = settings.model, settings.effort
    launch_settings.print_plan({
        "stage": args.stage, "role": role, "continuity": "resume" if args.resume else "fresh",
        "primary": settings.as_dict(args.vendor, args.vendor_source),
    }, label="implementer")
    root = args.root.expanduser().resolve()
    dispatch = args.dispatch.expanduser().resolve()
    if not root.is_dir():
        raise ImplementerError(f"root is not a directory: {root}")
    if args.stage == STRETCH:
        _require_lineage_branch(root, args.lineage_branch)
        _require_own_registration(root, args.work, args.lineage_branch)
    prompt = dispatch.read_bytes()
    if not prompt.decode("utf-8").strip():
        raise ImplementerError(f"dispatch is empty: {dispatch}")
    artifact_brief = b""
    if args.stage == "artifact":
        if args.artifact_brief is None:
            raise ImplementerError(
                "artifact stage requires --artifact-brief FILE containing the affirmed brief comment's text"
            )
        artifact_brief = args.artifact_brief.read_bytes()
        if not artifact_brief.decode("utf-8").strip():
            raise ImplementerError("artifact brief must be nonempty UTF-8 text")
    elif args.artifact_brief is not None:
        raise ImplementerError("--artifact-brief is only valid for the artifact stage")
    context = (args.context.read_bytes() if args.context else b"")
    if context:
        context.decode("utf-8")
    if args.stage == "artifact":
        instruction = ARTIFACT_RETURN_INSTRUCTION.encode("utf-8")
        context = context + b"\n\n" + instruction if context else instruction
    effective_prompt = context + b"\n\n" + prompt if context else prompt
    input_composed_at = datetime.now(timezone.utc).isoformat()
    if args.resume and not args.resume.strip():
        raise ImplementerError("--resume must be a nonempty explicit session id")
    if args.resume and args.session_id:
        raise ImplementerError("--session-id is for a fresh session")
    if args.session_id and args.vendor != "claude":
        raise ImplementerError("--session-id is only supported for Claude")
    if args.handover_state and (not args.handover_from or not (args.session_id or args.resume)):
        raise ImplementerError("handover requires a predecessor bundle and replacement session")
    if (args.handover_from and not args.handover_state
            and not (args.vendor == "claude" and unavailable_reason is not None
                     and not args.resume and not args.session_id)):
        raise ImplementerError("handover without a reservation requires an unavailable Claude attempt")
    if args.holder_session_id and args.resume == args.holder_session_id:
        raise ImplementerError("a builder session cannot also identify the holder session")
    if not math.isfinite(args.timeout_seconds) or args.timeout_seconds <= 0:
        raise ImplementerError("--timeout-seconds must be finite and positive")
    metadata = {}
    lifecycle_input = getattr(args, "lifecycle_input", None)
    if lifecycle_input:
        metadata = json.loads(lifecycle_input.read_bytes())
        if not isinstance(metadata, dict):
            raise ImplementerError("lifecycle input must be an object")
    if "handoff" in metadata and (args.stage != STRETCH or not isinstance(metadata["handoff"], dict)):
        # The entrance's handoff record names what a stretch carried; no other stage carries one.
        raise ImplementerError("a handoff record is only valid for a stretch launch")
    recorded_lease = lease.of(metadata)
    if (recorded_lease or {}).get("seconds") != getattr(args, "lease_seconds", None):
        # The lease the wait and the holder read is the record's, so the launcher enforces that one alone.
        raise ImplementerError("a stretch's --lease-seconds must be the lease its handoff record carries")
    # A check may need longer than the lease, which still bounds the builder. Design: lib/DESIGN.md#the-builder-route
    command_seconds = recorded_lease["command_seconds"] if recorded_lease else None
    copy = metadata.get("artifact_copy")
    if args.stage == "artifact" and copy is None:
        raise ImplementerError("artifact requires entrance-owned copy lifecycle; use work.py run artifact")
    if copy is not None:
        if args.stage != "artifact":
            raise ImplementerError("artifact copy provenance is only valid for artifact")
        try:
            output = records.resolved_output(args.output, args.work, args.stage)
            artifact_tree.provenance({"artifact_copy": copy, "root": str(root), "work": args.work,
                "instalment": metadata.get("instalment"), "holder_session_id": args.holder_session_id},
                str(records.sidecar(output, ".run.json")))
            artifact_tree.prove(copy)
        except (artifact_tree.ArtifactTreeError, KeyError, TypeError) as exc:
            raise ImplementerError(f"invalid artifact copy: {exc}") from exc
        if str(root) != copy["root"]:
            raise ImplementerError("launcher root disagrees with artifact copy")
    composition = metadata.get("prompt_composition")
    if composition is not None:
        if (not isinstance(composition, dict) or composition.get("origin") != "entrance"
                or composition.get("dispatch_sha256") != hashlib.sha256(prompt).hexdigest()
                or not isinstance(composition.get("sources"), list)):
            raise ImplementerError("entrance composition evidence differs from frozen dispatch")
        try:
            composed = datetime.fromisoformat(composition["composed_at"].replace("Z", "+00:00"))
            frozen = datetime.fromisoformat(input_composed_at)
            if composed > frozen:
                raise ValueError("unproved prompt boundary")
        except (KeyError, AttributeError, TypeError, ValueError) as exc:
            raise ImplementerError("entrance composition time is invalid") from exc
        composition = dict(composition)
    else:
        # Holder dispatches keep their supplied bytes and responsibility. This
        # clock proves when their effective input froze, not source inclusion.
        composition = {"origin": "holder", "composed_at": input_composed_at,
                       "dispatch_sha256": hashlib.sha256(prompt).hexdigest()}
    composition["effective_input_sha256"] = hashlib.sha256(effective_prompt).hexdigest()
    budget_reason = getattr(args, "budget_override_reason", None) or metadata.get("budget_override_reason")
    if budget_reason is not None and (args.stage != "build" or not isinstance(budget_reason, str) or not budget_reason.strip()):
        raise ImplementerError("budget override requires a build stage and a nonempty reason")
    if copy is None:
        output = records.resolved_output(args.output, args.work, args.stage)
    records.require_output_outside_root(output, root)
    args.output = output
    if args.vendor == "claude":
        route = _cloud_route(args)
        if route is not None:
            entry, route_source, refusal = route
            cloud_notice = b""
            # A route that is itself refused, such as a broken switch, is reported as that, not
            # as a grant or an allowance its holder would otherwise go and change.
            # Design: lib/DESIGN.md#the-github-write-bound
            if refusal is None:
                if metadata.get("github_write_grants"):
                    # The cloud routine's fixed text forbids every write beyond the change and
                    # report branches, so a cloud turn could not honour a grant.
                    raise ImplementerError(
                        "a write grant cannot ride a cloud launch: its routine allows no write beyond the "
                        "change and report branches; run the granted turn locally or return it to the owner")
                try:
                    # The context reaches the run too, so a sentence there counts as stated.
                    cloud_notice = github_allowance.cloud_notice(args.stage, effective_prompt)
                except github_allowance.BoundError as exc:
                    raise ImplementerError(str(exc)) from exc
                if cloud_notice:
                    effective_prompt = effective_prompt + b"\n\n" + cloud_notice
                    # As on the local paths, the digest names the bytes the run is given.
                    composition["effective_input_sha256"] = hashlib.sha256(effective_prompt).hexdigest()
                _stop_waiting(args, deadline, metadata)
            return cloud_build.run(
                args, deadline, entry=entry, route_source=route_source,
                effective_prompt=effective_prompt, prompt=prompt, context=context,
                artifact_brief=artifact_brief, metadata=metadata, composition=composition,
                settings_sources={"vendor": args.vendor_source, "model": settings.model_source,
                                  "effort": settings.effort_source},
                validate=validate_artifact_return, preset_failure=refusal,
                github_write_notice=cloud_notice)
    if metadata.get("github_write_grants") and not args.resume:
        # A grant answers a request the step itself returned, so only its resumed turn may carry
        # one. The entrance checks this before an explicit restart can turn its decision fresh,
        # so the launcher, which knows the final continuity, checks it again.
        raise ImplementerError("a write grant rides only a resumed turn of its step, and this launch "
                               "resumes no session; resume the step or launch it without the grant")
    request_path = records.sidecar(output, ".request.json")
    record_path = records.sidecar(output, ".run.json")
    input_path = records.sidecar(output, ".dispatch.bin")
    source_path = records.sidecar(output, ".source.bin")
    stdout_path = records.sidecar(output, f".{args.vendor}.stdout.log")
    stderr_path = records.sidecar(output, f".{args.vendor}.stderr.log")
    context_path = records.sidecar(output, ".context.bin") if context else None
    brief_path = records.sidecar(output, ".artifact-brief.bin") if artifact_brief else None
    protocol_path = records.sidecar(output, ".codex.stdin.jsonl") if args.vendor == "codex" else None
    destinations = [
        output, request_path, record_path, input_path, source_path, stdout_path, stderr_path
    ]
    if context_path:
        destinations.append(context_path)
    if brief_path:
        destinations.append(brief_path)
    if protocol_path:
        destinations.append(protocol_path)
    inputs = {dispatch}
    if brief_path:
        inputs.add(args.artifact_brief.resolve())
    for path in destinations:
        if path.resolve() in inputs:
            raise ImplementerError(f"output destination is also an input: {path}")
        if path.exists() or path.is_symlink():
            raise ImplementerError(f"refusing existing output: {path}")
    executable = explicit_executable
    if executable is None and unavailable_reason is None:
        try:
            executable = resolve_command(args.vendor, None)
        except CliError as exc:
            unavailable_reason = str(exc)
    # Only a launch that will start a Claude process plans its shim; an
    # unavailable attempt keeps its recorded bundle and handover phase.
    shim_plan = (instruction_shim_plan(root, records.git_directory(root))
                 if args.vendor == "claude" and executable is not None and unavailable_reason is None
                 else [])
    guarded = args.vendor == "claude" and executable is not None and unavailable_reason is None
    if guarded and not args.resume and not args.session_id:
        # The session scratchpad is derived from the session id, so a fresh
        # launch always names its own (#906).
        args.session_id = new_session_id()
    dispatch_id = uuid.uuid4().hex
    output.parent.mkdir(parents=True, exist_ok=True)
    continuity = "resume" if args.resume else "fresh"
    with records.reserve_bundle(destinations, output) as streams:
        with tempfile.TemporaryDirectory(prefix=environments.INVOCATION_TEMPORARY_PREFIX) as temporary, \
                instruction_shim(shim_plan, Path(temporary), dispatch_id,
                                 STRETCH_HELPER_RULE if args.stage == STRETCH else LAUNCH_HELPER_RULE) as shim:
            args.instruction_shim = shim
            last_message = Path(temporary) / "last.txt"
            child_env = artifact_tree.environment() if args.stage == "artifact" else None
            intent = {"status": "unprepared", "disabled_plugin_ids": [], "allowed_plugins": []}
            preparation_error = None
            # The GitHub write bound. Design: lib/DESIGN.md#the-github-write-bound
            allowance = github_allowance.allowance_for(
                args.stage, repository=github_allowance.repository_of(args.work),
                branch=args.lineage_branch, pull_request=args.lineage_pull_request,
                grants=metadata.get("github_write_grants") or (),
                issue=github_allowance.issue_of(args.work))
            # Read once, before preparation, so the Codex bound record names the same version.
            with preflight.part("vendor"):
                runtime_version = records.runtime_version(executable) if executable is not None else None
            prepared_settings = None
            if executable is not None and unavailable_reason is None:
                try:
                    if args.vendor == "claude":
                        intent, child_env = policy.claude_prepare(executable, root, deadline, temporary,
                            Path(__file__).resolve().parent.parent, env=child_env,
                            write_guard={"root": root, "session": args.resume or args.session_id},
                            github_bound={"allowance": allowance, "root": root,
                                          "session": args.resume or args.session_id})
                        args.launch_settings_path = intent["settings_path"]
                        prepared_settings = _keep_warm_settings(Path(intent["settings_path"]))
                    else:
                        try:
                            codex_bound = github_allowance.prepare_codex(
                                allowance, dict(os.environ if child_env is None else child_env),
                                runtime_version, temporary=temporary, root=root)
                        except github_allowance.BoundError as exc:
                            raise policy.PreparationError(str(exc)) from exc
                        child_env = codex_bound["env"]
                        with preflight.part("vendor"):
                            intent = policy.codex_prepare(executable, root, deadline, env=child_env)
                            config = native_codex.read_config(build_command(args, executable, last_message),
                                                             root, deadline, env=child_env)
                        intent["github_write_bound"] = {"record": codex_bound["record"],
                                                        "log": codex_bound["log"]}
                        intent["thread_config"] = policy.restriction_config(config, intent)
                        intent["discovery_sources"].append("Codex native config/read for recipient cwd")
                    intent["status"] = "prepared"
                except TimeoutError:
                    # No useful launch window is not a prepared failed attempt.
                    # Keep the reservation unpublished so prior stopped work
                    # remains the latest resumable invocation.
                    raise
                except (OSError, subprocess.TimeoutExpired, ValueError, TypeError, AttributeError, UnicodeError) as exc:
                    # A probe stopped at the edge of the caller's window is the
                    # same missing launch window; only a failure leaving a
                    # useful window is an ordinary recorded preparation failure.
                    deadline.remaining()
                    preparation_error = "implementer preparation failed: " + str(exc)
                    intent["status"] = "failed"
                    intent["reason"] = preparation_error
            github_notice = b""
            refused_bound = None
            if preparation_error is None and intent.get("github_write_bound"):
                # Refused like a failed preparation, so the run records it unlaunched and no
                # session is left to resume.
                try:
                    if github_allowance.needs_notice(allowance, effective_prompt):
                        github_notice = github_allowance.notice(allowance)
                except github_allowance.BoundError as exc:
                    preparation_error = str(exc)
                    intent["status"] = "failed"
                    intent["reason"] = preparation_error
                    # The run record says why the armed check never ran, as the use consumer's does;
                    # no log was read, so it names no child settings to read one from, and no
                    # session ran with the prepared environment, so no credential was kept or removed.
                    prepared = intent["github_write_bound"]["record"]
                    refused_bound = {**prepared, "child_settings": None,
                                     "push_credential": "not-applicable", "command_check": {
                        **prepared["command_check"], "status": "not-run",
                        "reason": f"refused before launch: {exc}"}}
            command = (
                build_command(args, executable, last_message)
                if executable is not None else None
            )
            request = records.request_record(
                dispatch_id=dispatch_id, work=args.work, stage=args.stage,
                settings_source=args.settings_source, settings_scope=args.settings_scope,
                vendor=args.vendor, model=args.model,
                effort=args.effort, continuity=continuity,
                permission_boundary=(
                    "workspace-write with native on-request/auto_review"
                    if args.vendor == "codex" else
                    launch_bound.IMPLEMENTER_BOUNDARY
                ),
                root=root, requested_session_id=args.resume, command=command,
                retry_of=args.retry_of,
                holder_session_id=args.holder_session_id,
                setting_sources={
                    "vendor": args.vendor_source,
                    "model": settings.model_source,
                    "effort": settings.effort_source,
                    "continuity": f"launcher route ({continuity})",
                    "permission_boundary": "dispatch_implementer route",
                },
            )
            request["implementer_role"] = role
            if args.stage == STRETCH:
                request["started_by"] = "launch"
            if getattr(args, "stretch_tree_unknown", None):
                request["stretch_tree_check"] = args.stretch_tree_unknown
            # The bound's record holds this launch's temporary paths, so it lives in the run
            # record; the request stays comparable across launches of the same work.
            request["environment_request"] = {key: value for key, value in intent.items()
                                              if key != "github_write_bound"}
            request["transport"] = "codex-app-server-v2" if args.vendor == "codex" else "claude-stream-json"
            request["lineage_branch"] = args.lineage_branch
            request["lineage_pull_request"] = args.lineage_pull_request
            request.update({key: metadata[key] for key in (
                "instalment", "recovery_restart_reason", "recovery_restart_bundle",
                "budget_lineage", "budget_account_before", "budget_override_reason",
                "progress_baseline", "predecessor_bundle", "predecessor_stop_snapshot",
                "retained_session_id", "retained_session_source",
                "artifact_copy", "handoff",
            ) if key in metadata})
            request["caller_limit_seconds"] = args.timeout_seconds
            request["stage_ceiling_seconds"] = (
                lifecycle.DEFAULT_STAGE_TIMEOUT_SECONDS if args.stage in lifecycle.REPAIR_STAGES else None)
            # Design: lib/DESIGN.md#a-runs-window-and-the-entrances-cap
            # The recipient gets its whole limit (or ceiling) from its start, whatever came before.
            allocation = 0 if preparation_error else deadline.allotted
            supplied = metadata.get("recipient_allocation_seconds")
            if supplied is not None:
                if not isinstance(supplied, (int, float)) or not math.isfinite(supplied) or supplied <= 0:
                    raise ImplementerError("recipient allocation must be finite and positive")
                allocation = min(allocation, supplied)
            request["recipient_allocation_seconds"] = allocation
            request["preflight_cap"] = deadline.cap_record()
            request["latest_return_at"] = lifecycle.window_line(deadline)["latest_return_at"]
            request["budget_override_reason"] = budget_reason
            github_bound = intent.get("github_write_bound") if command is not None and not preparation_error else None
            if args.vendor == "claude" and command is not None and not preparation_error:
                # The notice is part of the effective input; its digest covers it.
                notice = claude_launch_notice(allocation, leased=getattr(args, "lease_seconds", None) is not None,
                                              command_seconds=command_seconds)
                effective_prompt = effective_prompt + b"\n\n" + notice
                composition["effective_input_sha256"] = hashlib.sha256(effective_prompt).hexdigest()
                child_env = claude_launch_env(child_env, allocation, command_seconds)
                pointer = (_stretch_parts(args, child_env, dispatch_id, request_path, record_path, root)
                           if args.stage == STRETCH else None)
                guard = intent["write_guard"]["config"]
                bound_notice = claude_write_bound_notice(guard["root"], launch_bound.allowed_scratchpad(guard),
                                                         stretch=args.stage == STRETCH)
                # A Claude launch already carries a write-bound notice recorded in launch_controls,
                # so its GitHub allowance rides inside that one notice and record.
                bound_notice += github_notice
                effective_prompt = effective_prompt + b"\n\n" + bound_notice
                composition["effective_input_sha256"] = hashlib.sha256(effective_prompt).hexdigest()
                request["launch_controls"] = claude_launch_controls(
                    allocation, notice, disallowed=CLAUDE_DISALLOWED_TOOLS,
                    write_bound_notice=bound_notice, command_seconds=command_seconds)
                write_guard_log = Path(intent["write_guard"]["log"])
                args.stretch_guard_log = write_guard_log
                comparison, comparison_error = _plan_comparison(
                    args, root, child_env, output, request_path, dispatch_id, pointer,
                    holder_root=Path(copy["holder_root"]) if copy else None)
                request["write_bound"] = launch_bound.write_bound_record(
                    file_tools=launch_bound.file_tools_record(intent["write_guard"], intent["override_sha256"]),
                    memory=launch_bound.memory_record(), comparison=comparison, comparison_error=comparison_error)
            if args.vendor == "codex" and args.stage == STRETCH and command is not None and not preparation_error:
                # Design: lib/DESIGN.md#a-codex-builder
                notice = codex_stretch_notice(allocation, allowance,
                                              leased=getattr(args, "lease_seconds", None) is not None,
                                              stated=not github_notice)
                effective_prompt = effective_prompt + b"\n\n" + notice
                composition["effective_input_sha256"] = hashlib.sha256(effective_prompt).hexdigest()
                request["launch_controls"] = {"notice": notice.decode("utf-8"),
                                              "notice_sha256": hashlib.sha256(notice).hexdigest()}
                github_notice = b""  # Its allowance rides inside that notice, as a Claude builder's does.
                request["sandbox"] = native_codex.stretch_sandbox(records.default_record_root())
                # Its commands are not a Claude session, so they carry none: the holder's would be inherited.
                child_env = {name: value for name, value in child_env.items()
                             if name != "CLAUDE_CODE_SESSION_ID"}
                pointer = _stretch_parts(args, child_env, dispatch_id, request_path, record_path, root)
                args.stretch_pointer = pointer
                comparison, comparison_error = _plan_comparison(args, root, child_env, output, request_path,
                                                                dispatch_id, pointer)
                request["write_bound"] = launch_bound.write_bound_record(
                    file_tools=launch_bound.codex_file_tools_record(), memory=None, comparison=comparison,
                    comparison_error=comparison_error)
                if github_bound is not None:
                    github_bound["record"]["launched_checks"] = github_allowance.CODEX_LAUNCHED_CHECKS
            # Codex gets no write-bound notice, so its allowance is appended and recorded alone.
            if github_bound is not None and args.vendor == "codex" and github_notice:
                effective_prompt = effective_prompt + b"\n\n" + github_notice
                composition["effective_input_sha256"] = hashlib.sha256(effective_prompt).hexdigest()
                request["github_write_notice"] = github_notice.decode("utf-8")
            if args.stage != "artifact":
                request.setdefault("budget_lineage", hashlib.sha256(
                    (args.work + str(root) + str(args.lineage_branch)).encode("utf-8")).hexdigest())
                snapshot_timeout = deadline.probe()
                try:
                    request["launch_snapshot"] = lifecycle.content_snapshot(root, timeout=snapshot_timeout)
                except TimeoutError as exc:
                    deadline.remaining()  # A slow snapshot is recorded; an exhausted window is not.
                    request["launch_snapshot"] = {"digest": None, "unavailable_reason": str(exc)}
                request.setdefault("progress_baseline", request["launch_snapshot"])
            request["context"] = (
                {"path": str(context_path), "sha256": hashlib.sha256(context).hexdigest()}
                if context_path else None
            )
            request["effective_input_sha256"] = hashlib.sha256(effective_prompt).hexdigest()
            request["prompt_composition"] = composition
            if brief_path:
                request["artifact_brief"] = {
                    "path": str(brief_path),
                    "source": args.artifact_brief_source or str(args.artifact_brief.resolve()),
                    "sha256": hashlib.sha256(artifact_brief).hexdigest(),
                }
            if args.handover_state:
                request["handover"] = {
                    "state": str(args.handover_state), "from_bundle": args.handover_from,
                    "to_vendor": args.vendor, "replacement_session": args.session_id or args.resume,
                    "phase": "fresh" if args.session_id else "resume",
                }
            elif args.handover_from and unavailable_reason and args.vendor == "claude":
                request["handover"] = {
                    "from_bundle": args.handover_from, "to_vendor": "claude",
                    "replacement_session": None, "phase": "unavailable",
                }
            request["runtime_version"] = runtime_version
            request["runtime_version_unavailable_reason"] = (
                unavailable_reason if executable is None else
                None if request["runtime_version"] else "runtime version command returned no value"
            )
            request["revision_before"] = records.git_revision(root)
            if copy is not None:
                try:
                    artifact_tree.provenance(request, record_path)
                except artifact_tree.ArtifactTreeError as exc:
                    raise ImplementerError(str(exc)) from exc
            request["input"] = str(input_path)
            # The launch is this write: the split ends here, and each attempt's
            # pre-spawn interval starts here.
            # The last check that can refuse a local launch: every step after this write must still
            # reach the spawn by the cap's end, so a refusal at the cap never leaves a bundle.
            deadline.require_cap((COMPARISON_SECONDS if "write_bound" in request and comparison is not None else 0)
                                 + lifecycle.SPAWN_MARGIN_SECONDS)
            scope = preflight.current()
            request["preflight"] = scope.snapshot("request-record")
            streams[request_path].write(records.json_bytes(request))
            mark = scope.mark()
            streams[request_path].flush()
            streams[input_path].write(prompt)
            streams[input_path].flush()
            if context_path:
                streams[context_path].write(context)
                streams[context_path].flush()
            if brief_path:
                streams[brief_path].write(artifact_brief)
                streams[brief_path].flush()
            # Version and revision probes swallow their own timeouts. Recheck
            # the window before publishing, so an exhausted caller limit leaves
            # no bundle that would displace an earlier stopped, resumable run.
            deadline.remaining()
            streams.mark_ready()
            args.request_recorded = True
            print(f"implementer: dispatch {request['dispatch_id']} -> {output}")
            attempt: dict[str, object] = {
                "vendor": args.vendor, "launched": False, "exit_code": None,
                "outcome": "error", "reason": "",
                "stdout": str(stdout_path), "stderr": str(stderr_path),
                "source_format": request["transport"],
                "environment": environments.unknown("runtime not yet observed", vendor=args.vendor,
                                                       version=request["runtime_version"]),
            }
            record: dict[str, object] = {
                "schema_version": records.SCHEMA_VERSION,
                "dispatch_id": request["dispatch_id"], "request": str(request_path),
                "actual_vendor": args.vendor, "attempts": [attempt],
                "result": {"source_output": None,
                           "source_output_unavailable_reason": "no completed final source return",
                           "published_output": None,
                           "published_output_unavailable_reason": "no completed final source return",
                           "assessment": "unassessed"},
            }
            if "handover" in request:
                record["handover"] = request["handover"]
            if github_bound is not None:
                record["github_write_bound"] = github_bound["record"]
            elif refused_bound is not None:
                record["github_write_bound"] = refused_bound
            record["launched_at"] = request["launched_at"]
            growing = records.GrowingRun(record_path, record, streams,
                expected=args.resume or args.session_id, holder=args.holder_session_id,
                retained=request.get("retained_session_id"),
                retained_source=request.get("retained_session_source"))
            growing.begin_attempt(attempt, args.vendor, stdout_path, stderr_path)
            if unavailable_reason is not None or preparation_error:
                failure = preparation_error or unavailable_reason
                outcome = "error" if preparation_error else "unavailable"
                attempt.update(outcome=outcome, reason=failure)
                attempt["environment"] = environments.unknown("unlaunched: " + failure,
                    vendor=args.vendor, version=request["runtime_version"])
                records.add_unobserved(attempt, failure)
                record["outcome"] = outcome
                record["completed_at"] = datetime.now(timezone.utc).isoformat()
                record["revision_after"] = records.git_revision(root)
                records.add_usage_record(
                    attempt, request, completed_at=record["completed_at"],
                    staffing_status="unfilled",
                )
                for stream in streams.values():
                    stream.close()
                streams.streams.clear()
                growing.finish()
                print(
                    f"implementer: {args.vendor} (source {args.vendor_source}) unavailable: "
                    f"{failure}", file=sys.stderr,
                )
                return 1
            if "write_bound" in request:
                if comparison is not None:
                    try:
                        seconds = deadline.probe(COMPARISON_SECONDS)
                        if not deadline.in_window:
                            seconds = max(0.0, min(seconds, deadline.cap_left()
                                                   - lifecycle.SPAWN_MARGIN_SECONDS))
                    except TimeoutError:
                        deadline.remaining()  # An exhausted window is not a recorded comparison.
                        seconds = 0
                    comparison.take_before(seconds)
            process_started = False
            verdict: bytes | None = None
            source_ready = False
            publication_error: OSError | None = None
            published = False
            return_code = 1
            started = time.monotonic()
            ceiling = False
            native = None
            if args.vendor == "codex":
                native = native_codex.NativeTurn(args=args, prompt=effective_prompt, intent=intent,
                    environment=attempt["environment"], stdout_path=stdout_path,
                    observe=_observe_thread(growing, getattr(args, "stretch_pointer", None),
                                            comparison if "write_bound" in request else None),
                    transcript=streams[protocol_path], cwd=root)
            if args.vendor == "claude":
                projects = environments.claude_projects(child_env)
                known = args.resume or args.session_id
                offset = environments.transcript_size(projects, known) if known else 0
                if offset is None and not args.resume:
                    offset = 0
            pending_environment = b""
            environment_line = 0
            def capture(name, chunk):
                nonlocal pending_environment, environment_line
                if native:
                    native.output(name, chunk)
                elif name == "stdout":
                    pending_environment += chunk
                    while b"\n" in pending_environment:
                        line, pending_environment = pending_environment.split(b"\n", 1)
                        environment_line += 1
                        try:
                            event = json.loads(line)
                        except (UnicodeError, ValueError):
                            continue
                        if isinstance(event, dict) and environments.claude_init(attempt["environment"], event,
                                path=stdout_path, line=environment_line,
                                allowed=[v["id"] for v in intent["allowed_plugins"]]):
                            growing.identity_changed = True
                growing.output(name, chunk)
            # One follower for the launch, so a later attempt runs under the lease the first began.
            follower = getattr(args, "lease_follower", None) or (
                lease.Follower(lease.path_for(request_path), args.lease_seconds, deadline,
                               **getattr(args, "lease_clocks", None) or {})
                if getattr(args, "lease_seconds", None) is not None else None)
            args.lease_follower = follower

            def checkpoint():
                if native:
                    native.refresh()
                if follower is not None and follower.started is not None:
                    record["lease"] = follower.record()
                growing.tick()
            # Bound before the turn, so the record's last steps can read it whether or not it ran.
            result = None
            try:
                try:
                    if args.handover_state:
                        _handover_phase(
                            args.handover_state, args.session_id or args.resume, "running"
                        )
                    # Just before the spawn, so a launch that starts nothing leaves keep-warm as it was;
                    # before the window opens, so a wait for a ping in flight is the launcher's time, not the
                    # recipient's.
                    _stop_waiting(args, deadline, metadata)
                    deadline.open_window()
                    if deadline.window_opened_late_seconds is not None:
                        record["window_opened_late_seconds"] = deadline.window_opened_late_seconds
                    lifecycle.write_launch_notice(getattr(args, "launch_notice", None), deadline)
                    allocation = min(allocation, deadline.remaining())
                    attempt["allocation_seconds"] = allocation
                    if follower is not None:
                        # The lease counts from the builder's start; its follower moves the stop from there.
                        follower.begin()
                    attempt["pre_spawn_seconds"], attempt["pre_spawn_parts"] = scope.since(mark)
                    args.preparation_timer.close()
                    process_started = True
                    result = run_process(command, input=native.input if native else effective_prompt, cwd=root, timeout=allocation,
                                         env=child_env,
                                         on_output=capture, on_tick=checkpoint,
                                         on_launch=growing.launched,
                                         cleanup_deadline=deadline.cleanup_end,
                                         on_window=follower.tick if follower is not None else None)
                except subprocess.TimeoutExpired as exc:
                    if hasattr(exc, "cleanup_proven"):
                        record["cleanup_proven"] = exc.cleanup_proven
                    ceiling = True
                    record["interruption_cause"] = "ceiling" if follower is None else follower.cause
                    if follower is not None and follower.ended is not None:
                        record["lease_ended_reason"] = follower.ended
                    result = subprocess.CompletedProcess(command, -1, exc.stdout or b"", exc.stderr or b"")
                    reason = ""
                    attempt["launched"] = getattr(exc, "launched", True)
                    if getattr(exc, "launch_unresolved", False):
                        record["launch_unresolved"] = True
                except TimeoutError as exc:
                    ceiling = True
                    record["interruption_cause"] = "ceiling"
                    result = subprocess.CompletedProcess(command, -1, b"", b"")
                    reason = str(exc)
                    allocation = 0
                except OSError as exc:
                    if hasattr(exc, "cleanup_proven"):
                        record["cleanup_proven"] = exc.cleanup_proven
                    attempt["launched"] = getattr(exc, "launched", attempt["launched"])
                    if attempt["launched"] is False:
                        _spawned_nothing(attempt, deadline, args)
                    result = subprocess.CompletedProcess(command, -1, b"", str(exc).encode("utf-8"))
                    reason = f"cannot launch {args.vendor}: {exc}"
                    record["error"] = reason
                else:
                    if hasattr(result, "cleanup_proven"):
                        record["cleanup_proven"] = result.cleanup_proven
                    reason = ""
                    attempt["launched"] = True
                for name, path in (("stdout", stdout_path), ("stderr", stderr_path)):
                    if streams[path].tell() == 0 and getattr(result, name):
                        capture(name, getattr(result, name))
                growing.finish_attempt()
                if native:
                    native.finish()
                elif pending_environment.strip():
                    try:
                        event = json.loads(pending_environment)
                    except (UnicodeError, ValueError):
                        event = None
                    if isinstance(event, dict):
                        environments.claude_init(attempt["environment"], event, path=stdout_path,
                            line=environment_line + 1,
                            allowed=[v["id"] for v in intent["allowed_plugins"]])
                elapsed = time.monotonic() - started
                if follower is not None and follower.started is not None:
                    record["lease"] = follower.record()
                    try:
                        lease.close(follower.path, follower.cause if ceiling else "the builder's turn ended")
                    except OSError:
                        pass  # The record's completion still says it stopped; the holder's write is refused by it.
                if ceiling and follower is not None:
                    reason = (f"{args.vendor} stopped: its holder ended its lease: {follower.ended}"
                              if follower.ended is not None else
                              f"{args.vendor} stopped: its {args.lease_seconds:g}-second lease lapsed after "
                              f"{follower.renewals} renewal(s); measured elapsed {elapsed:.2f}s")
                elif ceiling:
                    reason = lifecycle.ceiling_reason(args.vendor, caller_limit=args.timeout_seconds,
                                                       allocation=allocation, elapsed=elapsed)
                attempt["exit_code"] = result.returncode
                outlived = False
                if args.vendor == "claude":
                    check = claude_stream_check(result.stdout)
                    if attempt["launched"]:
                        attempt["stream_check"] = stream_check_record(check)
                    outlived = check["status"] == "work_outlived_return"
                    complete, message, session_id, failure_reason = _claude_result(
                        result.stdout, check, refusals_stand=args.stage == STRETCH)
                    session_source = "claude JSON result.session_id" if session_id else ""
                    if "write_bound" in request and attempt["launched"]:
                        record["write_guard"], guard_failure = launch_bound.guard_outcome(
                            result.stdout, write_guard_log)
                        if args.stage == STRETCH:
                            # A deny wrote nothing, so it stands; an unproved write still fails.
                            guard_failure = "; ".join(
                                f"write bound unproved: {u['tool']} {u['raw']} completed with no guard decision"
                                for u in record["write_guard"]["unguarded"])
                        if guard_failure:
                            # A refused or unproved write fails the turn like a denial.
                            complete = False
                            reason = "; ".join(value for value in (reason, guard_failure) if value)
                    if outlived:
                        pass
                    elif result.returncode != 0:
                        complete = False
                        failure_reason = f"claude exited {result.returncode}: {failure_reason}"
                else:
                    if native.valid and native.completed and not ceiling:
                        # Completion is owned by the stream; process status remains evidence.
                        reason = ""
                    # Only a session this invocation's runtime returned carries
                    # the native label; an inherited id keeps its own source.
                    session_id = native.session
                    session_source = "Codex native startup response.thread.id" if session_id else ""
                    message = (native.final_message or "").encode("utf-8")
                    complete = native.valid and native.completed
                    if native.client_request is not None:
                        # The holder meets it as the builder's own stop. Design: lib/DESIGN.md#a-codex-builder
                        record["launcher_reached_request"] = native.client_request
                    if args.stage == STRETCH:
                        record["reviewer_decisions"] = _reviewer_decisions(native.events)
                    failure_reason = native.error or "Codex native stream returned no completed current turn"
                retained = record.get("session_identity", {})
                if not session_id:
                    session_id = retained.get("session_id")
                    session_source = (retained.get("source") or "") if session_id else ""
                reason = record.get("session_identity_error") or reason
                if args.holder_session_id and session_id == args.holder_session_id:
                    reason = "runtime returned the holder session as the builder session"
                    session_id = None
                    session_source = ""
                if attempt["launched"]:
                    if native:
                        attempt["observed"] = native.evidence(continuity)
                        attempt["elapsed_seconds"] = elapsed
                    else:
                        records.add_runtime_evidence(attempt, args.vendor, result.stdout, continuity, elapsed)
                    if args.vendor == "claude":
                        terminal = claude_terminal(result.stdout)
                        if isinstance(terminal, dict):
                            attempt["permission_denials"] = terminal.get("permission_denials")
                            attempt["model_usage"] = terminal.get("modelUsage")
                            attempt["native_cost"] = terminal.get("total_cost_usd")
                else:
                    records.add_unobserved(attempt, reason)
                    attempt["environment"] = environments.unknown("unlaunched: " + reason,
                        vendor=args.vendor, version=request["runtime_version"])
                attempt["observed"]["session_id"] = session_id
                attempt["observed"]["session_id_source"] = session_source or None
                if args.vendor == "claude" and attempt["launched"]:
                    environments.claude_instructions(attempt["environment"], projects=projects,
                        session=session_id, offset=offset, resumed=bool(args.resume), shim=shim,
                        git_dir=records.git_directory(root))
                if args.resume and session_id and session_id != args.resume:
                    reason = f"returned session id {session_id} does not match requested resume {args.resume}"
                if args.session_id and session_id and session_id != args.session_id:
                    reason = f"returned session id {session_id} does not match reserved session {args.session_id}"
                if complete and message.strip() and not reason:
                    verdict = (message if artifact_brief else message.replace(b"\r\n", b"\n"))
                    if session_id:
                        attempt.update(outcome="success", reason="")
                        record["outcome"] = "success"
                        return_code = 0
                    else:
                        attempt.update(
                            outcome="success_uncontinuable",
                            reason=f"{args.vendor} completed but returned no session identity; this turn cannot be resumed",
                        )
                        record["outcome"] = "success_uncontinuable"
                elif complete and not message.strip() and not reason:
                    attempt.update(
                        outcome="completed_no_output",
                        reason="turn completed without a final message",
                    )
                    record["outcome"] = "completed_no_output"
                elif outlived and not ceiling and not reason:
                    # Never success, but still this session's resume source.
                    attempt.update(outcome="work_outlived_return", reason=failure_reason)
                    record["outcome"] = "work_outlived_return"
                else:
                    attempt.update(
                        outcome="interrupted" if ceiling else "error",
                        reason=reason or failure_reason,
                    )
                    record["outcome"] = "interrupted" if ceiling else "error"
                if artifact_brief and complete and not reason:
                    validation = validate_artifact_return(
                        artifact_brief.decode("utf-8"), message
                    )
                    record["result"]["return_validation"] = validation
                    if validation["status"] == "fail" and message.strip():
                        record["outcome"] = "invalid_artifact_return"
                        record["reason"] = validation["reason"]
                        return_code = 1
                if verdict is not None:
                    streams[source_path].write(verdict)
                    streams[source_path].flush()
                    source_ready = True
                    record["result"]["source_output"] = str(source_path)
                    record["result"]["source_output_unavailable_reason"] = None
            finally:
                record.setdefault("outcome", "error")
                if attempt["outcome"] == "error" and not attempt["reason"]:
                    attempt["reason"] = str(record.get("error") or "implementer did not complete")
                if "observed" not in attempt:
                    records.add_unobserved(attempt, attempt["reason"])
                record["completed_at"] = datetime.now(timezone.utc).isoformat()
                if github_bound is not None and github_bound.get("log"):
                    # A refusal is reported, not held: it changes no outcome.
                    github_allowance.record_refusals(record, github_bound["log"])
                if args.stage == STRETCH:
                    args.stretch_stream = result.stdout if result is not None else b""
                    _stretch_refusals(record, attempt, args)
                with lifecycle.cleanup_scope():
                    record["revision_after"] = records.git_revision(root)
                    if args.stage != "artifact":
                        try:
                            record["stop_snapshot"] = lifecycle.content_snapshot(root, timeout=deadline.probe(cleanup=True))
                        except TimeoutError as exc:
                            record["stop_snapshot"] = {"digest": None, "unavailable_reason": str(exc)}
                    if "write_bound" in request:
                        # After recovery's own evidence, with whatever cleanup window remains.
                        record["launch_comparison"] = _finish_comparison(
                            comparison, comparison_error, deadline, process_started=process_started,
                            record=stdout_path)
                records.add_usage_record(
                    attempt, request, completed_at=record["completed_at"],
                    staffing_status=(
                        "qualified" if record["outcome"] in {
                            "success", "success_uncontinuable", "completed_no_output",
                            "invalid_artifact_return", "work_outlived_return",
                        }
                        else "unfilled"
                    ),
                )
                for stream in streams.values():
                    stream.close()
                streams.streams.clear()
                if source_ready:
                    try:
                        records.publish_output(output, verdict)
                    except OSError as exc:
                        publication_error = exc
                        record["outcome"] = "error"
                        record["error"] = f"could not publish implementer result: {exc}"
                        record["result"]["published_output_unavailable_reason"] = record["error"]
                        return_code = 1
                    else:
                        published = True
                        record["result"]["published_output"] = str(output)
                        record["result"]["published_output_unavailable_reason"] = None
                try:
                    growing.finish()
                except Exception:
                    if published:
                        output.unlink(missing_ok=True)
                    raise
                if args.handover_state:
                    _handover_phase(
                        args.handover_state, args.session_id or args.resume,
                        "completed" if (
                            return_code == 0 and published
                            or (attempt["observed"].get("session_id") == (args.session_id or args.resume)
                                and record["outcome"] in {"invalid_artifact_return", "completed_no_output",
                                                         "work_outlived_return"})
                        ) else "unresolved",
                    )
            if publication_error is not None:
                raise publication_error
            validation = record["result"].get("return_validation")
            if isinstance(validation, dict) and validation["status"] == "fail":
                session_note = attempt["observed"].get("session_id") or "unavailable"
                print(
                    f"implementer: failed artifact return: {validation['reason']}; "
                    f"bundle {record_path}; author session {session_note}; "
                    "holder: repeat run artifact to resume the recorded author",
                    file=sys.stderr,
                )
            elif record["outcome"] == "work_outlived_return":
                session_note = attempt["observed"].get("session_id") or "unavailable"
                print(
                    f"implementer: refused turn: {attempt['reason']}; bundle {record_path}; "
                    f"session {session_note}; nothing was published, and the next run of this "
                    "stage resumes this session",
                    file=sys.stderr,
                )
            elif source_ready:
                session_note = attempt["observed"].get("session_id") or "unavailable"
                print(f"implementer: {args.vendor} ({args.model}, {args.effort}; source {request['requested']['sources']['vendor']}) session {session_note} -> {output}")
            else:
                print(f"implementer: {attempt['reason']}", file=sys.stderr)
            if args.vendor == "claude":
                # The run record is final; nothing here changes this launch's result,
                # so even building the turn's facts is a keep-warm fault if it fails.
                try:
                    turn = {
                        "vendor": args.vendor, "cloud": False, "launched": attempt["launched"],
                        "session": args.resume or args.session_id,
                        "observed_session": attempt["observed"].get("session_id"),
                        "outcome": record["outcome"], "cleanup_proven": record.get("cleanup_proven"),
                        "launch_unresolved": record.get("launch_unresolved"),
                        "session_identity_error": record.get("session_identity_error"),
                        "stage": args.stage, "work": args.work, "root": str(root),
                        "instalment": metadata.get("instalment"),
                        "fallback_root": copy.get("holder_root") if copy else None,
                        "plugin_root": str(Path(__file__).resolve().parent.parent),
                        "command": command, "settings_bytes": prepared_settings,
                        "env_start": args.keep_warm_env, "env_child": child_env,
                        "shim": _shim_record(shim), "lineage_pull_request": args.lineage_pull_request,
                        "dispatch_id": dispatch_id, "completed_at": record["completed_at"],
                        "stdout_path": str(stdout_path), "projects": str(projects), "model": args.model,
                        "starter": args.keep_warm_starter, "start_token": args.keep_warm_token,
                    }
                except Exception as exc:
                    keep_warm.fault(args.work, "start", f"{type(exc).__name__}: {exc}",
                                    session=args.resume or args.session_id)
                    turn = None
                pending = keep_warm.after_turn(turn) if turn is not None else None
                if pending is not None and args.keep_warm_starter != "entrance":
                    args.keep_warm_pending = pending
            return return_code


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        description="Run a recorded Codex or Claude implementer turn; resume an explicit session id.",
        epilog=(
            "A fresh direct launch reads ~/.tradecraft/implementer-vendor unless --vendor is "
            "supplied; a named resume requires --vendor from its recorded session. Codex uses "
            "native app-server with automatic approval review; Claude uses auto mode and stream-json. Neither route "
            "uses --ephemeral, --last, a read-only sandbox, or vendor fallback. Outputs default "
            "to the machine-local .tradecraft dispatch store and must be new. A successful turn "
            "without a returned session id publishes its result but exits nonzero because it "
            "cannot be continued."
            " Artifact launches and resumes require --artifact-brief FILE containing the "
            "affirmed brief comment's text."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    cli.add_argument("--dispatch", type=Path, required=True)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--work", required=True)
    cli.add_argument("--stage", required=True)
    cli.add_argument("--settings-source", required=True)
    cli.add_argument("--settings-scope", required=True)
    cli.add_argument("--retry-of", help="dispatch id of an earlier whole-invocation retry")
    cli.add_argument("--holder-session-id", help="holding session that must remain distinct")
    cli.add_argument("--output", type=Path)
    cli.add_argument("--resume")
    cli.add_argument("--session-id", help="reserved identity for a fresh Claude handover")
    cli.add_argument("--vendor", choices=("codex", "claude"),
                     help="explicit vendor; a fresh direct launch otherwise reads the machine file")
    cli.add_argument("--vendor-source", help="source of the selected implementer vendor")
    cli.add_argument("--context", type=Path, help="separate launcher context, retained beside dispatch bytes")
    cli.add_argument("--artifact-brief", type=Path,
                     help="required for artifact launches and resumes: affirmed brief comment text as a file, retained verbatim")
    cli.add_argument("--artifact-brief-source", help="source locator of the authorized affirmed brief")
    cli.add_argument("--handover-state", type=Path)
    cli.add_argument("--handover-from", help="predecessor bundle for a recorded handover")
    cli.add_argument("--lineage-branch", help="registered branch carrying this lineage")
    cli.add_argument("--lineage-pull-request", type=int, help="implementing pull request")
    cli.add_argument("--model", help=f"requested model (default: {DEFAULT_MODEL})")
    cli.add_argument("--effort", help=f"requested effort (default: {DEFAULT_EFFORT})")
    cli.add_argument("--model-source", help="source of the explicitly selected model")
    cli.add_argument("--effort-source", help="source of the explicitly selected effort")
    cli.add_argument("--codex", help="explicit Codex CLI executable")
    cli.add_argument("--claude", help="explicit Claude CLI executable")
    cli.add_argument("--codex-unavailable-reason",
                     help="refuse without rediscovering a missing Codex executable")
    cli.add_argument("--claude-unavailable-reason",
                     help="refuse without rediscovering a missing Claude executable")
    cli.add_argument("--timeout-seconds", type=float,
                     help="the time the recipient gets from its start; build defaults to 7200, "
                          "other stages to 3600")
    # The entrance passes every limit, so it says which one its holder declared.
    cli.add_argument("--limit-declared", action="store_true", help=argparse.SUPPRESS)
    cli.add_argument("--lease-seconds", type=float,
                     help="a stretch only: the builder runs under a lease of this many awake seconds, which its "
                          "holder renews through the bundle's lease file, in place of a fixed limit")
    cli.add_argument("--preflight-cap-seconds", type=float,
                     help="a cap larger than 900 seconds on the work before the recipient starts")
    cli.add_argument("--preflight-cap-reason", help="why this run declares a larger preflight cap")
    cli.add_argument("--launch-notice", type=Path, help=argparse.SUPPRESS)
    cli.add_argument("--invocation-started-monotonic", type=float, help=argparse.SUPPRESS)
    cli.add_argument("--lifecycle-input", type=Path, help=argparse.SUPPRESS)
    cli.add_argument("--preflight-input", type=Path, help=argparse.SUPPRESS)
    cli.add_argument("--budget-override-reason")
    cli.add_argument("--keep-warm-starter", choices=("entrance",),
                     help="leave a waiting session's keep-warm for the entrance to start after its cleanup")
    cli.add_argument("--keep-warm-token", help="names the pending keep-warm start for the entrance")
    return cli


def refusal_line(args: argparse.Namespace, scope, exc: BaseException) -> str:
    """A refusal before the request record carries the split from the call (`until: handoff`).

    Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    """
    if getattr(args, "request_recorded", False):
        return f"implementer: {exc}"
    return "implementer: refusal " + json.dumps(
        {"reason": str(exc), "preflight": scope.snapshot("handoff")}, ensure_ascii=True, sort_keys=True)


def main(argv: list[str] | None = None, *, started: float | None = None) -> int:
    utf8_stdio()
    args = parser().parse_args(argv)
    args.print_window = args.preflight_input is None
    if args.invocation_started_monotonic is None and started is not None:
        args.invocation_started_monotonic = started
    with preflight.scope(seed=preflight.load_handoff(args.preflight_input), started=started,
                         clock_start="process" if started is not None else None) as scope:
        try:
            return run_implementer(args)
        except (OSError, UnicodeError, ValueError, CliError, records.RecordError, ImplementerError) as exc:
            print(refusal_line(args, scope, exc), file=sys.stderr)
            return 1


if __name__ == "__main__":
    # The run's clock starts at the process's creation, so module loading is in its split.
    raise SystemExit(main(started=preflight.process_started()))
