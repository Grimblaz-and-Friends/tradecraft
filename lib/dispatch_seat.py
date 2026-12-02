#!/usr/bin/env python3
"""Dispatch a fresh, bounded seat and publish its final message.

Usage: python <plugin-root>/lib/dispatch_seat.py --dispatch FILE --root DIR
       --vendor claude --own-vendor codex --work ISSUE --stage NAME
       --settings-source SOURCE --settings-scope SCOPE --classification cold
       --requires read|execute [--output NEW_FILE]

Availability is discovered by trying or reading a machine-local expiring hold.
Only availability failures permit one attempt on the caller's own vendor.
Every job declares whether it requires reading or execution. Claude read mode
exposes Read,Glob,Grep; Claude execute mode also exposes Bash. Claude supplies
no OS sandbox in either mode. The launcher verifies a detached recipient root
and records each attempted boundary. The dispatch owns its job context.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import tomllib
import uuid

import dispatch_record as records
import cap_declaration
import cold_draft
from dispatch_lifecycle import (claude_launch_controls, claude_launch_env, claude_launch_notice,
                                claude_stream_check, claude_terminal, stream_check_reason,
                                stream_check_record)
import github_allowance
import launch_tree
import launch_bound
import launch_settings
import preflight
import run_lifecycle as lifecycle
from codex_pytest import pytest_addopts_override
from vendor_cli import CliError, CliNotFound, resolve_command
import seat_process
from seat_process import run_process
from winio import utf8_stdio

VENDORS = ("codex", "claude")
# Seat defaults follow the owner's 2026-09-29 rulings [D-795].
DEFAULT_MODELS = {
    "codex": "gpt-6.2-sol",
    "claude": "claude-opus-5-5",
}
DEFAULT_CODEX_EFFORT = "xhigh"
CLAUDE_EFFORTS = {"ordinary": "high", "cold": "xhigh", "terminal": "xhigh"}
CLAUDE_READ_TOOLS = "Read,Glob,Grep"
CLAUDE_EXECUTE_TOOLS = "Read,Glob,Grep,Bash"
COMPARISON_SECONDS = 120
GIT_ENVIRONMENT_KEYS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR")


class DispatchError(RuntimeError):
    """A dispatch failed without evidence permitting vendor fallback."""


class WindowsSandboxSelection:
    """The one owner setting a Windows Codex read seat may inherit."""

    def __init__(self, mode, source, unavailable_reason):
        self.mode = mode
        self.source = source
        self.unavailable_reason = unavailable_reason


def is_windows() -> bool:
    return sys.platform == "win32"


def windows_codex_sandbox() -> WindowsSandboxSelection:
    codex_home = os.environ.get("CODEX_HOME")
    if not codex_home:
        config = (Path.home() / ".codex" / "config.toml").resolve()
    else:
        configured_home = Path(codex_home)
        if not configured_home.is_absolute():
            source = f"CODEX_HOME={codex_home!r}"
            reason = (
                "windows.sandbox is unavailable: CODEX_HOME must be an absolute path "
                f"so discovery and launch use the same directory; got {codex_home!r}"
            )
            return WindowsSandboxSelection(None, source, reason)
        config = (configured_home / "config.toml").resolve()
    source = f"{config} key [windows].sandbox"
    try:
        raw = config.read_bytes()
    except FileNotFoundError:
        reason = f"windows.sandbox is unavailable: config file was not found at {config}"
        return WindowsSandboxSelection(None, source, reason)
    except OSError as exc:
        reason = f"windows.sandbox is unavailable: {config} could not be read: {exc}"
        return WindowsSandboxSelection(None, source, reason)
    try:
        configured = tomllib.loads(raw.decode("utf-8"))
    except (UnicodeError, tomllib.TOMLDecodeError) as exc:
        reason = f"windows.sandbox is unavailable: {config} could not be parsed: {exc}"
        return WindowsSandboxSelection(None, source, reason)
    windows = configured.get("windows")
    if not isinstance(windows, dict) or "sandbox" not in windows:
        reason = f"windows.sandbox is missing from {source}"
        return WindowsSandboxSelection(None, source, reason)
    mode = windows["sandbox"]
    if not isinstance(mode, str) or not mode.strip():
        reason = f"windows.sandbox at {source} must be a nonempty string"
        return WindowsSandboxSelection(None, source, reason)
    return WindowsSandboxSelection(mode, source, None)


def default_hold_file() -> Path:
    return Path.home() / ".tradecraft" / "vendor-holds"


def read_holds(path: Path) -> dict[str, datetime]:
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    holds = {}
    for number, line in enumerate(content.splitlines(), 1):
        if not line.strip():
            continue
        try:
            vendor, timestamp = line.split()
            reset = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            if vendor not in VENDORS or vendor in holds or reset.utcoffset() is None:
                raise ValueError()
        except ValueError as exc:
            raise DispatchError(
                f"{path}:{number}: expected one row per vendor: "
                "codex|claude ISO-8601-reset-with-timezone (no comments)"
            ) from exc
        holds[vendor] = reset.astimezone(timezone.utc)
    return holds


def build_command(
    vendor, executable, root, last_message, model, effort, required_capability,
    windows_sandbox=None,
):
    if vendor == "codex":
        command = [*executable, "exec", "--strict-config", "--ignore-user-config",
                   "--ephemeral", "--sandbox", "read-only",
                   "--json", "--color", "never", "--model", model,
                   "--disable", "apps",
                   "-c", "apps._default.enabled=false"]
        if windows_sandbox is not None:
            if windows_sandbox.mode is None:
                raise DispatchError(windows_sandbox.unavailable_reason)
            literal = json.dumps(windows_sandbox.mode, ensure_ascii=False)
            command.extend(("-c", f"windows.sandbox={literal}"))
        command.extend(("-c", f'model_reasoning_effort="{effort}"',
                        "-c", pytest_addopts_override(), "-C", str(root),
                        "--skip-git-repo-check", "--output-last-message",
                        str(last_message), "-"))
        return command
    if required_capability == "read":
        tools = CLAUDE_READ_TOOLS
    elif required_capability == "execute":
        tools = CLAUDE_EXECUTE_TOOLS
    else:
        raise DispatchError(f"unknown required capability: {required_capability}")
    return [*executable, "-p", "--model", model, "--effort", effort,
            "--output-format", "stream-json", "--verbose", "--no-session-persistence", "--safe-mode",
            "--tools", tools, "--allowedTools", tools,
            "--permission-mode", "dontAsk", "--strict-mcp-config"]


def _finish_comparison(comparison, error, deadline, *, process_started=True, record=None):
    # A seat whose compared process call never ran changed nothing (#906).
    if not process_started or (comparison is not None and comparison.before is None):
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


def _vendor_name(text):
    name = text.strip().lower()
    if not name or any(character.isspace() for character in name):
        raise argparse.ArgumentTypeError(f"not a vendor name: {text!r}")
    return name


def can_supply(vendor, required_capability):
    if required_capability == "read":
        return True
    if required_capability == "execute":
        return vendor == "claude"
    raise DispatchError(f"unknown required capability: {required_capability}")


def capability_refusal(vendor, required_capability):
    return f"{vendor} cannot supply required capability {required_capability}; no process was launched"


def permission_boundary(vendor, required_capability, root, windows_sandbox=None, *, compared=False):
    if vendor == "claude":
        if required_capability == "read":
            tools = CLAUDE_READ_TOOLS
        elif required_capability == "execute":
            tools = CLAUDE_EXECUTE_TOOLS
        else:
            raise DispatchError(f"unknown required capability: {required_capability}")
        if compared:
            # A use consumer given a shell is compared before and after (#906).
            return (
                f"Claude tools={tools}; safe_mode=true; permission_mode=dontAsk; "
                "strict_mcp_config=true; file_editing_tools=none; covered items compared before "
                f"and after; shell has no OS fence; detached_root_verified={root}"
            )
        return (
            f"Claude tools={tools}; safe_mode=true; permission_mode=dontAsk; "
            f"strict_mcp_config=true; os_sandbox=none; detached_root_verified={root}"
        )
    if windows_sandbox is not None:
        if windows_sandbox.mode is None:
            return f"Codex permission boundary unavailable before launch: {windows_sandbox.unavailable_reason}"
        selected = (
            f"windows_sandbox={windows_sandbox.mode}; "
            f"windows_sandbox_source={windows_sandbox.source}; "
        )
    else:
        selected = ""
    return (
        "Codex sandbox=read-only; " + selected
        + "user_config=ignored; apps=disabled-by-feature; "
        + f"detached_root_verified={root}"
    )


def git_environment():
    return {key: value for key, value in os.environ.items() if key not in GIT_ENVIRONMENT_KEYS}


def git_diagnostic(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="backslashreplace").strip()
    return text.encode("ascii", errors="backslashreplace").decode("ascii")


def detached_worktree_root(root):
    """Return None for a lawful root, otherwise the reason for its refusal."""
    try:
        # Contained reads: a hung Git leaves no child behind.
        toplevel = seat_process.run_read(
            ["git", "-C", str(root), "rev-parse", "--show-toplevel"], cwd=Path.cwd(),
            timeout=lifecycle.probe_timeout(), env=git_environment(),
            cleanup_deadline=lifecycle.cleanup_deadline(),
        )
        head = seat_process.run_read(
            ["git", "-C", str(root), "symbolic-ref", "-q", "HEAD"], cwd=Path.cwd(),
            timeout=lifecycle.probe_timeout(), env=git_environment(),
            cleanup_deadline=lifecycle.cleanup_deadline(),
        )
    except subprocess.TimeoutExpired:
        return "Git root probe timed out"
    except TimeoutError:
        raise
    except OSError as exc:
        detail = str(exc).encode("ascii", errors="backslashreplace").decode("ascii")
        return f"Git root probe could not start: {detail}"
    if toplevel.returncode != 0:
        diagnostic = git_diagnostic(toplevel.stderr)
        if "not a git repository" in diagnostic.lower():
            return "root is not a Git worktree"
        return f"Git root probe failed: {diagnostic or f'exit {toplevel.returncode}'}"
    try:
        reported_root = Path(toplevel.stdout.decode("utf-8").strip()).resolve()
    except (UnicodeError, OSError):
        return "Git root probe returned an unreadable worktree path"
    if reported_root != root:
        return f"root is not the worktree top level (Git reports {reported_root})"
    if head.returncode == 0:
        return "HEAD is attached to a branch"
    if head.returncode != 1:
        diagnostic = git_diagnostic(head.stderr)
        return f"Git HEAD probe failed: {diagnostic or f'exit {head.returncode}'}"
    return None


def diagnostic_reason(text: str) -> str | None:
    """Recognize complete runtime diagnostic forms, never a keyword in prose."""
    text = text.strip().replace(chr(8217), "'")
    auth = r"(?:Not logged in|Invalid API key|Login expired)(?:\s*[\u00b7.]?\s*Please run /login)?"
    quota = (
        r"(?:You(?:'ve| have) hit your (?:usage |session |weekly |Opus |Sonnet )?limit"
        r"|Usage limit (?:reached|exceeded)|Rate limit (?:reached|exceeded))"
        r"(?:\. Try again (?:tomorrow|later)\.)?"
    )
    if re.fullmatch(auth, text, re.IGNORECASE):
        return "authentication unavailable"
    if re.fullmatch(quota, text, re.IGNORECASE):
        return "usage or rate limit"
    if re.fullmatch(r"API Error: (?:401|429)", text, re.IGNORECASE):
        return "authentication unavailable" if "401" in text[:16] else "usage or rate limit"
    return None


def error_reason(value) -> str | None:
    """Read only a runtime error field/event, not an arbitrary transcript."""
    if isinstance(value, dict):
        code = value.get("code") or value.get("type")
        if code in {"rate_limit", "rate_limit_error", "rate_limit_exceeded", "usage_limit_reached", "insufficient_quota"}:
            return "usage or rate limit"
        if code in {"authentication_failed", "authentication_error", "invalid_api_key", "unauthorized"}:
            return "authentication unavailable"
        for key in ("message", "error"):
            reason = error_reason(value.get(key))
            if reason:
                return reason
    elif isinstance(value, list):
        return next((reason for item in value if (reason := error_reason(item))), None)
    elif isinstance(value, str):
        # Observed Codex failed-event messages. Never apply these prefixes to
        # successful final prose, where the status can be quoted evidence.
        if re.match(r"unexpected status 401 Unauthorized(?::|$)", value):
            return "authentication unavailable"
        if re.match(r"(?:unexpected status 429 Too Many Requests|exceeded retry limit, last status: 429 Too Many Requests)(?::|$)", value):
            return "usage or rate limit"
        if value in {"rate_limit", "rate_limit_error", "rate_limit_exceeded", "usage_limit_reached", "insufficient_quota"}:
            return "usage or rate limit"
        if value in {"authentication_failed", "authentication_error", "invalid_api_key", "unauthorized"}:
            return "authentication unavailable"
        return diagnostic_reason(value)
    return None


def interpret(vendor, result, last_message, check=None):
    """Return (outcome, reason, verdict); an adverse judgement is still success."""
    stdout = result.stdout.decode("utf-8")
    stderr = result.stderr.decode("utf-8", errors="replace")
    message = ""
    failure = None
    if vendor == "claude":
        check = claude_stream_check(result.stdout) if check is None else check
        # Work that outlived the return is never success and never a reason to
        # try another vendor; every event stays in the stdout log.
        if check["status"] == "work_outlived_return":
            return "work_outlived_return", stream_check_reason(check), ""
        payload = check["return"] or claude_terminal(result.stdout)
        if isinstance(payload, dict) and payload.get("type") == "result":
            message = payload.get("result")
            message = message if isinstance(message, str) else ""
            success = payload.get("is_error") is False and payload.get("subtype") == "success"
            if not success:
                failure = error_reason(payload.get("errors")) or error_reason(payload.get("error"))
                if payload.get("api_error_status") in {401, 429}:
                    failure = "authentication unavailable" if payload["api_error_status"] == 401 else "usage or rate limit"
            if payload.get("permission_denials"):
                return "error", "Claude reported a tool permission denial; see its stdout log", ""
        else:
            success = False
    else:
        stream = records.codex_stream_result(result.stdout)
        if stream.valid:
            success = stream.completed and not stream.failed_events
            if not success:
                errors = list(stream.failed_events) or list(stream.error_events)
                failure = error_reason(errors)
        else:
            success = False
        if last_message.is_file() and last_message.read_bytes().strip():
            message = last_message.read_bytes().decode("utf-8")
        elif stream.final_message is not None:
            message = stream.final_message
    # Some CLI versions return a runtime diagnostic as a zero-exit final result.
    if vendor == "claude" or not success:
        failure = failure or diagnostic_reason(message)
    if failure:
        return "unavailable", failure, ""
    if success and message.strip() and (vendor == "codex" or result.returncode == 0):
        return "success", "", message
    if vendor == "codex" and success and not message.strip():
        return "completed_no_output", "turn completed without a final message", ""
    # Plain launch diagnostics have no JSON envelope. Do not scan echoed prompts.
    for diagnostic in (stdout, stderr):
        reason = diagnostic_reason(diagnostic)
        if reason:
            return "unavailable", reason, ""
    return "error", f"{vendor} failed or returned no valid final result (exit {result.returncode}); see logs", ""


sidecar = records.sidecar


def selected_effort(args, vendor):
    if hasattr(args, "resolved_settings"):
        return args.resolved_settings[vendor].effort
    if vendor == "claude" and args.claude_effort is None:
        return CLAUDE_EFFORTS[args.classification]
    if vendor == "codex" and args.codex_effort is None:
        return DEFAULT_CODEX_EFFORT
    return getattr(args, vendor + "_effort")


def selected_model(args, vendor):
    if hasattr(args, "resolved_settings"):
        return args.resolved_settings[vendor].model
    value = getattr(args, vendor + "_model")
    return DEFAULT_MODELS[vendor] if value is None else value


def setting_sources(args, vendor, windows_sandbox=None):
    sources = {
        "vendor": (args.settings_source if vendor == args.vendor else
                   "availability fallback to comparison vendor"),
        "model": (
            getattr(args, vendor + "_model_source") or args.settings_source
            if getattr(args, vendor + "_model") is not None
            else "dispatch_seat default"
        ),
        "effort": (
            getattr(args, vendor + "_effort_source") or args.settings_source
            if getattr(args, vendor + "_effort") is not None
            else "classification mapping" if vendor == "claude"
            else "dispatch_seat default"
        ),
        "classification": args.settings_source,
        "continuity": "dispatch_seat route (fresh)",
        "permission_boundary": args.settings_source,
        "required_capability": args.settings_source,
    }
    if hasattr(args, "resolved_settings"):
        sources.update(model=args.resolved_settings[vendor].model_source,
                       effort=args.resolved_settings[vendor].effort_source)
    if windows_sandbox is not None and windows_sandbox.mode is not None:
        sources["windows_sandbox"] = windows_sandbox.source
    return sources


def compared_launch(args, vendor):
    """Only a Claude use consumer given a shell can write outside its tree (#906)."""
    return vendor == "claude" and args.stage == "use" and args.requires == "execute"


def use_allowance(args):
    return github_allowance.allowance_for(
        "use", repository=github_allowance.repository_of(args.work), branch=None, pull_request=None)


def use_consumer_bound(args, root, temporary, allocation_seconds, prompt):
    """Prepare the use consumer's GitHub write bound, or refuse the launch.

    PROMPT is the bytes the seat launches, so the allowance it states is judged on what the
    session is told, not on a later read of the dispatch file.

    Design: lib/DESIGN.md#the-github-write-bound
    """
    allowance = use_allowance(args)
    base = claude_launch_env(os.environ, allocation_seconds)
    try:
        # No plugin exclusions: the use consumer runs --safe-mode, which loads no plugin list to
        # hand down, and its child's GitHub bound rests on the hook and environment, not plugins.
        bound = github_allowance.prepare(temporary, allowance, carrier="shell-prefix", root=root, env=base)
    except github_allowance.BoundError as exc:
        raise DispatchError(f"the use consumer's GitHub write check could not be prepared: {exc}") from exc
    try:
        told = not github_allowance.needs_notice(allowance, prompt)
    except github_allowance.BoundError as exc:
        raise DispatchError(str(exc)) from exc
    return {**bound, "notice": b"" if told else github_allowance.notice(allowance)}


def request_permission_boundary(args, root, windows_sandbox):
    boundary = permission_boundary(
        args.vendor, args.requires, root,
        windows_sandbox if args.vendor == "codex" else None,
        compared=compared_launch(args, args.vendor),
    )
    if windows_sandbox is not None and args.vendor != "codex":
        fallback = permission_boundary("codex", args.requires, root, windows_sandbox)
        boundary += f"; fallback_codex_if_primary_unavailable=({fallback})"
    return boundary


def selected_role(args):
    role = getattr(args, "role", None)
    if role is None:
        role = ({"use": "use_consumer", "cold-seat": "cold_seat",
                 "cold-reader": "cold_reader"}.get(args.stage)
                or {"ordinary": "ordinary_seat", "cold": "cold_seat",
                    "terminal": "terminal_seat"}[args.classification])
    required = {"ordinary_seat": "ordinary", "cold_seat": "cold",
                "terminal_seat": "terminal", "use_consumer": "cold",
                "cold_reader": "cold"}.get(role)
    if required != args.classification:
        raise DispatchError(f"role {role} does not agree with classification {args.classification}")
    return role


def fallback_plan(primary, own_vendor, required_capability, *, withheld=False):
    if withheld:
        # A cold reader's list is its fallback, so a second fallback would launch a model nobody listed.
        reason = "the caller withholds the fallback; no second attempt"
    elif primary == own_vendor:
        reason = "primary and comparison vendor are the same; no second attempt"
    elif own_vendor not in VENDORS:
        # A hand-started builder's declared vendor is compared against, never launched.
        reason = f"the comparison vendor {own_vendor} has no launcher here; no second attempt"
    elif not can_supply(own_vendor, required_capability):
        reason = capability_refusal(own_vendor, required_capability)
    else:
        reason = None
    return {"condition": "primary availability failure only", "eligible": reason is None,
            "unavailable_reason": reason}


def resolve_settings(args):
    role = selected_role(args)
    needs_defaults = any(getattr(args, vendor + "_" + name) is None
                         for vendor in VENDORS for name in ("model", "effort"))
    bridge = (launch_settings.read_bridge() if needs_defaults else
              launch_settings.Bridge(launch_settings.default_path().resolve()))
    selections = {}
    for vendor in VENDORS:
        selections[vendor] = launch_settings.resolve(
            role, vendor, DEFAULT_MODELS[vendor],
            CLAUDE_EFFORTS[args.classification] if vendor == "claude" else DEFAULT_CODEX_EFFORT,
            "dispatch_seat default", "classification mapping" if vendor == "claude" else "dispatch_seat default",
            bridge=bridge, explicit_model=getattr(args, vendor + "_model"),
            explicit_effort=getattr(args, vendor + "_effort"),
            explicit_model_source=getattr(args, vendor + "_model_source") or args.settings_source,
            explicit_effort_source=getattr(args, vendor + "_effort_source") or args.settings_source,
        )
    args.resolved_settings = selections
    return {"stage": args.stage, "role": role, "continuity": "fresh",
            "primary": selections[args.vendor].as_dict(args.vendor, args.settings_source),
            "fallback": {**(selections[args.own_vendor].as_dict(args.own_vendor, "availability fallback to comparison vendor")
                            if args.own_vendor in VENDORS else {"vendor": args.own_vendor}),
                         **fallback_plan(args.vendor, args.own_vendor, args.requires,
                                         withheld=getattr(args, "no_fallback", False))}}


def spawned_nothing(attempt, deadline, args) -> None:
    """An attempt that started nothing opens no window and names no spawn; the cap runs on."""
    attempt.pop("pre_spawn_seconds", None)
    attempt.pop("pre_spawn_parts", None)
    deadline.withdraw_window()
    lifecycle.write_launch_notice(getattr(args, "launch_notice", None), deadline)


def _steps_before_spawn(args, vendor, comparison):
    """The bounded steps an attempt still takes after the request write: its version read, its
    GitHub write bound's preparation and its before-snapshot."""
    # The version read takes the probe's own bound, since it names none of its own. The seat that
    # carries the bound prepares it, self-test included, only after the request write.
    # Design: lib/DESIGN.md#the-github-write-bound
    return lifecycle.PROBE_DEFAULT_SECONDS + (
        github_allowance.SELF_TEST_SECONDS if compared_launch(args, vendor) else 0) + (
        COMPARISON_SECONDS if comparison is not None and compared_launch(args, vendor) else 0)


def run_dispatch(args, *, now=None) -> int:
    # Who launched this seat is read from the launch tree, before any bundle exists, and no
    # process this seat starts names a stretch launch: it is not the builder, and with the builder's
    # variable it would be judged as one, refused once the launch ends or where its tree can't be
    # checked. Design: lib/DESIGN.md#a-builders-own-checks-and-writes
    try:
        args.launch_attribution = launch_tree.attribution(
            records.default_record_root(), dispatch=getattr(args, "launched_by_dispatch", None),
            session=getattr(args, "launched_by_session", None), origin=getattr(args, "dispatch_origin", None))
    except launch_tree.LaunchRefused as exc:
        raise DispatchError(str(exc)) from exc
    for name in launch_tree.VARIABLES:
        os.environ.pop(name, None)
    cap_seconds = getattr(args, "preflight_cap_seconds", None)
    cap_reason = getattr(args, "preflight_cap_reason", None)
    try:
        lifecycle.validate_cap_flags(cap_seconds, cap_reason)
        deadline = lifecycle.stage_deadline(args.stage, args.timeout_seconds,
                                             started=getattr(args, "invocation_started_monotonic", None),
                                             declared=True, cap=cap_seconds, cap_reason=cap_reason)
    except ValueError as exc:
        raise DispatchError(str(exc)) from exc
    code = cap_declaration.launcher_run(args, deadline, lambda: _launch_dispatch(args, deadline, now), "seat")
    if getattr(args, "return_frame", False):
        _write_return_frame(args)
    return code


FRAME_OPENING = b"tradecraft-return-frame "


def _write_return_frame(args) -> None:
    """The seat's return, as the launcher holds it, as its last stdout output.

    The entrance in builder mode posts these bytes, never the store's copy, which a builder's shell
    can write. Design: lib/DESIGN.md#a-builders-own-checks-and-writes
    """
    value = getattr(args, "frame_return", None) or b""
    record = getattr(args, "frame_record", None) or {}
    header = {"bytes": len(value), "sha256": hashlib.sha256(value).hexdigest(),
              "dispatch_sha256": getattr(args, "frame_dispatch_sha256", None),
              "dispatch_id": getattr(args, "frame_dispatch_id", None),
              "outcome": record.get("outcome") or "error",
              "staffing_status": record.get("staffing_status"),
              "same_vendor_reason": (record.get("staffing_qualification") or {}).get("same_vendor_reason")}
    sys.stdout.flush()
    stream = sys.stdout.buffer
    stream.write(b"\n" + FRAME_OPENING + json.dumps(header, sort_keys=True).encode("ascii") + b"\n" + value)
    stream.flush()


def read_return_frame(output: bytes) -> dict | None:
    """The return frame that ends a launcher's stdout, its bytes checked against its header; None if absent or broken.

    The frame is the launcher's last output, so its header's byte count reaches exactly the end. The
    first opening that does so is the frame: a return holding the opening text, even a whole frame of
    its own, is read as return bytes.
    """
    start = -1
    while (start := output.find(b"\n" + FRAME_OPENING, start + 1)) >= 0:
        line_end = output.find(b"\n", start + 1)
        if line_end < 0:
            return None
        try:
            header = json.loads(output[start + 1 + len(FRAME_OPENING):line_end])
            size = int(header["bytes"])
        except (ValueError, KeyError, TypeError):
            continue
        value = output[line_end + 1:]
        if len(value) == size and hashlib.sha256(value).hexdigest() == header.get("sha256"):
            return {**header, "return": value}
    return None


def _launch_dispatch(args, deadline, now) -> int:
    try:
        deadline.remaining()  # A launch whose cap has ended reserves no bundle.
    except TimeoutError as exc:
        raise DispatchError(str(exc)) from exc
    # This joins the scope `main` opened, and gives a launcher called in process
    # without `main`, as the entrance's tests call it, its own scope seeded from the handoff.
    # Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    seed = preflight.load_handoff(getattr(args, "preflight_input", None))
    with preflight.scope(seed=seed), ExitStack() as preparation, lifecycle.deadline_scope(deadline):
        # Everything before a recipient's spawn that no other part claims; each
        # spawn closes it, so a recipient's own time is never counted here.
        preparation.enter_context(preflight.part("launch_preparation"))
        args.preparation_timer = preparation
        try:
            return _run_dispatch(args, deadline, now=now)
        except TimeoutError as exc:
            raise DispatchError(str(exc)) from exc


def _run_dispatch(args, deadline, *, now=None) -> int:
    plan = resolve_settings(args)
    launch_settings.print_plan(plan, label="seat")
    dispatch = args.dispatch.expanduser().resolve()
    root = args.root.expanduser().resolve()
    output = records.resolved_output(args.output, args.work, args.stage)
    args.output = output
    hold_file = args.hold_file.expanduser().resolve()
    if not root.is_dir():
        raise DispatchError(f"Root is not a directory: {root}")
    root_refusal = detached_worktree_root(root)
    if root_refusal:
        raise DispatchError(f"Root must be the top level of a detached Git worktree: {root}; {root_refusal}")
    if not can_supply(args.vendor, args.requires) and (
        args.own_vendor == args.vendor or args.own_vendor not in VENDORS or not can_supply(args.own_vendor, args.requires)
    ):
        raise DispatchError(capability_refusal(args.vendor, args.requires))
    records.require_output_outside_root(output, root)
    try:
        prompt = cold_draft.read_input(dispatch) if args.stage == "cold-seat" else dispatch.read_bytes()
    except cold_draft.BindingError as exc:
        raise DispatchError(str(exc)) from exc
    args.frame_dispatch_sha256 = hashlib.sha256(prompt).hexdigest()
    if not prompt.decode("utf-8").strip():
        raise DispatchError(f"Dispatch is empty: {dispatch}")
    judged_draft = None
    if args.stage == "cold-seat":
        try:
            producers = getattr(args, "draft_producer", None)
            identity, body = cold_draft.resolve_draft(
                args.work, getattr(args, "draft_comment", None),
                marker_producers=frozenset(producers) if producers is not None else None,
            )
            judged_draft = cold_draft.freeze(identity, body, prompt)
        except (OSError, ValueError) as exc:
            raise DispatchError(str(exc)) from exc
    elif getattr(args, "draft_comment", None) is not None or getattr(args, "draft_producer", None) is not None:
        raise DispatchError("--draft-comment and --draft-producer apply only to cold-seat")
    # Only a hand-started builder's declared vendor may lack a launcher, so a mistyped name is refused rather
    # than read as a different vendor that qualifies a same-vendor seat.
    if args.own_vendor not in VENDORS and getattr(args, "builder_vendor_source", None) != "declared":
        raise DispatchError(
            f"--own-vendor {args.own_vendor} has no launcher without --builder-vendor-source declared")
    if not math.isfinite(args.timeout_seconds) or args.timeout_seconds <= 0:
        raise DispatchError("--timeout-seconds must be finite and positive")
    read_holds(hold_file)
    vendors = [args.vendor]
    if args.own_vendor != args.vendor and args.own_vendor in VENDORS and not getattr(args, "no_fallback", False):
        vendors.append(args.own_vendor)
    codex_sandbox = (
        windows_codex_sandbox()
        if is_windows() and args.requires == "read" and "codex" in vendors
        else None
    )
    for vendor in VENDORS:
        effort = selected_effort(args, vendor)
        if not selected_model(args, vendor).strip() or not effort.strip():
            raise DispatchError(f"{vendor} model and effort must be nonempty")
        explicit = getattr(args, vendor)
        if explicit and getattr(args, vendor + "_unavailable_reason"):
            raise DispatchError(f"{vendor} cannot be both explicit and unavailable")
        codex_preflight_unavailable = (
            vendor == "codex" and codex_sandbox is not None
            and codex_sandbox.unavailable_reason is not None
        )
        if explicit and can_supply(vendor, args.requires) and not codex_preflight_unavailable:
            resolve_command(vendor, explicit)  # invalid overrides fail before spending
    record_path = sidecar(output, ".run.json")
    request_path = sidecar(output, ".request.json")
    input_path = sidecar(output, ".dispatch.bin")
    source_path = sidecar(output, ".source.bin")
    destinations = [output, record_path, request_path, input_path, source_path, *[
        sidecar(output, f".{vendor}.{stream}.log")
        for vendor in VENDORS for stream in ("stdout", "stderr")
    ]]
    for path in destinations:
        if path.resolve() in {dispatch, hold_file}:
            raise DispatchError(f"Output destination is also an input: {path}")
        if path.exists() or path.is_symlink():
            raise DispatchError(f"Refusing existing output: {path}. Choose a new --output path.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with records.reserve_bundle(destinations, output) as streams:
        request = records.request_record(
            dispatch_id=uuid.uuid4().hex, work=args.work, stage=args.stage,
            settings_source=args.settings_source, settings_scope=args.settings_scope,
            vendor=args.vendor,
            model=selected_model(args, args.vendor), effort=selected_effort(args, args.vendor),
            continuity="fresh",
            permission_boundary=request_permission_boundary(args, root, codex_sandbox),
            root=root, classification=args.classification, retry_of=args.retry_of,
            setting_sources=setting_sources(args, args.vendor, codex_sandbox),
        )
        request["requested"]["required_capability"] = args.requires
        request.update(getattr(args, "launch_attribution", None) or {})
        comparison = None
        process_started = False
        if "claude" in vendors and compared_launch(args, "claude"):
            plan_error = None
            try:
                comparison = launch_bound.Comparison(
                    root=root, env=None, launcher_plugin=Path(__file__).resolve().parent.parent,
                    own_output=output, own_request=request_path, holder_session_id=None,
                    dispatch_id=request["dispatch_id"], refs=True,
                    holder_root=getattr(args, "comparison_holder_root", None))
            except (OSError, ValueError, TypeError) as exc:
                plan_error = f"coverage could not be planned: {exc}"
            request["write_bound"] = launch_bound.write_bound_record(
                file_tools=None, memory=None, comparison=comparison, comparison_error=plan_error)
        request["comparison_vendor"] = args.own_vendor
        request["comparison_vendor_source"] = args.own_vendor_source or "caller-selected"
        if args.builder_vendor_source is not None:
            request["builder_vendor_source"] = args.builder_vendor_source
        if args.lineage_branch is not None or args.lineage_pull_request is not None:
            request["lineage_branch"] = args.lineage_branch
            request["lineage_pull_request"] = args.lineage_pull_request
        request["caller_limit_seconds"] = args.timeout_seconds
        # Design: lib/DESIGN.md#a-runs-window-and-the-entrances-cap
        # Every recipient this launch starts, a fallback's included, gets the whole limit from its start.
        request["recipient_allocation_seconds"] = deadline.allotted
        request["preflight_cap"] = deadline.cap_record()
        request["latest_return_at"] = lifecycle.window_line(deadline)["latest_return_at"]
        claude_notice = None
        if "claude" in vendors:
            # One ceiling for the request: a Claude attempt's own allocation is
            # never larger, and the process is stopped there regardless.
            claude_notice = claude_launch_notice(request["recipient_allocation_seconds"])
            request["launch_controls"] = claude_launch_controls(
                request["recipient_allocation_seconds"], claude_notice, disallowed=())
        request["revision_before"] = records.git_revision(root)
        request["input"] = str(input_path)
        if judged_draft is not None:
            request["judged_draft"] = judged_draft
        # The launch is this write: the split ends here, and the first attempt's
        # pre-spawn interval starts here.
        # The last check that can refuse: every attempt's steps after this write must still reach its
        # spawn by the cap's end, so a refusal at the cap never leaves a bundle.
        deadline.require_cap(sum(_steps_before_spawn(args, vendor, comparison) for vendor in vendors)
                             + lifecycle.SPAWN_MARGIN_SECONDS)
        scope = preflight.current()
        request["preflight"] = scope.snapshot("request-record")
        streams[request_path].write(records.json_bytes(request))
        mark = scope.mark()
        streams[request_path].flush()
        streams[input_path].write(prompt)
        streams[input_path].flush()
        streams.mark_ready()
        args.request_recorded = True
        print(f"seat: dispatch {request['dispatch_id']} -> {output}")
        args.frame_dispatch_id = request["dispatch_id"]
        record = {"schema_version": records.SCHEMA_VERSION,
                  "dispatch_id": request["dispatch_id"], "request": str(request_path),
                  "requested_vendor": args.vendor, "own_vendor": args.own_vendor,
                  "own_vendor_source": args.own_vendor_source or "caller-selected",
                  "actual_vendor": None, "fallback_reason": None, "attempts": [],
                  "staffing_status": "unfilled", "staffing_reason": None,
                  "staffing_qualification": {
                      "cross_vendor_satisfied": False, "same_vendor_reason": None,
                  },
                  "result": {"source_output": None,
                             "source_output_unavailable_reason": "no successful final source return",
                             "published_output": None,
                             "published_output_unavailable_reason": "no successful final source return",
                             "assessment": "unassessed"}}
        args.frame_record = record
        pending_logs = {}
        if judged_draft is not None:
            record["judged_draft"] = judged_draft
        record["launched_at"] = request["launched_at"]
        growing = records.GrowingRun(record_path, record, streams)
        verdict = None
        publication_error = None
        published = False

        def flush_logs():
            for path in list(pending_logs):
                streams[path].write(pending_logs.pop(path))
                streams[path].flush()

        try:
            for vendor in vendors:
                # A later attempt's preparation is timed again until its own spawn.
                args.preparation_timer.close()
                args.preparation_timer.enter_context(preflight.part("launch_preparation"))
                model = selected_model(args, vendor)
                effort = selected_effort(args, vendor)
                launch_settings.print_plan({"attempt_vendor": vendor,
                    "settings": args.resolved_settings[vendor].as_dict(vendor, setting_sources(args, vendor)["vendor"])
                }, label="seat attempt")
                attempt = {"vendor": vendor, "model": model, "effort": effort,
                           "classification": args.classification, "launched": False,
                           "exit_code": None, "outcome": "error", "reason": "",
                           "permission_boundary": None,
                           "permission_boundary_unavailable_reason": "attempt was not launched",
                           "setting_sources": setting_sources(
                               args, vendor, codex_sandbox if vendor == "codex" else None
                           )}
                attempt["runtime_version"] = None
                attempt["runtime_version_unavailable_reason"] = "attempt was not launched"
                spawned_before = any(previous.get("launched") for previous in record["attempts"])
                record["attempts"].append(attempt)
                growing.begin_attempt(attempt, vendor,
                    sidecar(output, f".{vendor}.stdout.log"),
                    sidecar(output, f".{vendor}.stderr.log"))
                reset = read_holds(hold_file).get(vendor)
                current = now if now is not None else datetime.now(timezone.utc)
                message = ""
                # A fallback may spawn only by the cap's end. One refused here leaves the primary's window
                # open, so the primary's launch is still recorded whole.
                if spawned_before and deadline.cap_left() <= (
                        _steps_before_spawn(args, vendor, comparison) + lifecycle.SPAWN_MARGIN_SECONDS):
                    outcome, reason = "unavailable", "the entrance's cap ended before this fallback could start"
                elif not can_supply(vendor, args.requires):
                    outcome, reason = "unavailable", capability_refusal(vendor, args.requires)
                elif (
                    vendor == "codex" and codex_sandbox is not None
                    and codex_sandbox.unavailable_reason is not None
                ):
                    outcome, reason = "unavailable", codex_sandbox.unavailable_reason
                elif getattr(args, vendor + "_unavailable_reason"):
                    outcome, reason = "unavailable", getattr(args, vendor + "_unavailable_reason")
                elif reset and reset > current:
                    outcome, reason = "unavailable", f"owner hold until {reset.isoformat()}"
                else:
                    # This attempt's steps come before its own window, so the cap runs again until its spawn,
                    # and the entrance's wait follows it back to the cap, not the earlier attempt's window.
                    if deadline.in_window:
                        deadline.withdraw_window()
                        lifecycle.write_launch_notice(getattr(args, "launch_notice", None), deadline)
                    try:
                        executable = resolve_command(vendor, getattr(args, vendor))
                    except CliNotFound as exc:
                        outcome, reason = "unavailable", str(exc)
                    else:
                        with tempfile.TemporaryDirectory(prefix="tradecraft-seat-") as temp:
                            last_message = Path(temp) / "last.txt"
                            command = build_command(
                                vendor, executable, root, last_message, model, effort, args.requires,
                                codex_sandbox if vendor == "codex" else None,
                            )
                            boundary = permission_boundary(
                                vendor, args.requires, root,
                                codex_sandbox if vendor == "codex" else None,
                                compared=compared_launch(args, vendor),
                            )
                            attempt["command"] = command
                            with preflight.part("vendor"):
                                attempt["runtime_version"] = records.runtime_version(executable)
                            attempt["runtime_version_unavailable_reason"] = (
                                None if attempt["runtime_version"] else "runtime version command returned no value"
                            )
                            github_bound = None
                            # The bound covers the seat that can write: a Claude use consumer
                            # given a shell, the launch compared_launch names. Settings hooks
                            # don't run under --safe-mode, so its check rides the shell prefix.
                            if compared_launch(args, vendor):
                                try:
                                    github_bound = use_consumer_bound(
                                        args, root, Path(temp), request["recipient_allocation_seconds"],
                                        prompt)
                                except DispatchError as exc:
                                    # Refused before launch: the attempt names why, as a launch
                                    # that could not start does, so its record is not left blank.
                                    # No session ran, so no credential was kept or removed.
                                    attempt.update(outcome="error", reason=str(exc))
                                    record["github_write_bound"] = github_allowance.bound_record(
                                        use_allowance(args), carrier="shell-prefix", status="not-run",
                                        reason=f"refused before launch: {exc}", self_test=None,
                                        push_credential="not-applicable", child_settings=None)
                                    raise
                                record["github_write_bound"] = github_bound["record"]
                            returned = False
                            started = time.monotonic()
                            try:
                                record["actual_vendor"] = vendor
                                if comparison is not None and compared_launch(args, vendor):
                                    # The before-snapshot is taken before the recipient starts, so it comes out of
                                    # the cap, clipped to leave the spawn inside it, not out of the recipient's window.
                                    try:
                                        seconds = deadline.probe(COMPARISON_SECONDS)
                                        seconds = max(0.0, min(seconds, deadline.cap_left()
                                                               - lifecycle.SPAWN_MARGIN_SECONDS))
                                    except TimeoutError:
                                        deadline.remaining()
                                        seconds = 0
                                    comparison.take_before(seconds)
                                deadline.open_window()
                                if deadline.window_opened_late_seconds is not None:
                                    record["window_opened_late_seconds"] = deadline.window_opened_late_seconds
                                lifecycle.write_launch_notice(getattr(args, "launch_notice", None), deadline)
                                allocation = deadline.remaining()
                                attempt["allocation_seconds"] = allocation
                                launch_input, launch_env = prompt, None
                                if vendor == "claude":
                                    launch_input = prompt + b"\n\n" + claude_notice
                                    launch_env = claude_launch_env(
                                        os.environ, request["recipient_allocation_seconds"])
                                if github_bound is not None:
                                    launch_env = github_bound["env"]
                                    if github_bound["notice"]:
                                        launch_input = launch_input + b"\n\n" + github_bound["notice"]
                                        record["github_write_notice"] = github_bound["notice"].decode("utf-8")
                                if compared_launch(args, vendor):
                                    process_started = True
                                attempt["pre_spawn_seconds"], attempt["pre_spawn_parts"] = scope.since(mark)
                                args.preparation_timer.close()
                                result = run_process(command, input=launch_input, cwd=root, timeout=allocation,
                                                     env=launch_env,
                                                     on_output=growing.output, on_tick=growing.tick,
                                                     on_launch=growing.launched,
                                                     cleanup_deadline=deadline.cleanup_end)
                            except subprocess.TimeoutExpired as exc:
                                if hasattr(exc, "cleanup_proven"):
                                    record["cleanup_proven"] = exc.cleanup_proven
                                record["interruption_cause"] = "ceiling"
                                result = subprocess.CompletedProcess(command, -1, exc.stdout or b"", exc.stderr or b"")
                                outcome, reason = "error", ""
                                attempt["launched"] = getattr(exc, "launched", True)
                                if getattr(exc, "launch_unresolved", False):
                                    record["launch_unresolved"] = True
                                attempt["permission_boundary"] = boundary
                                attempt["permission_boundary_unavailable_reason"] = None
                            except TimeoutError as exc:
                                record["interruption_cause"] = "ceiling"
                                allocation = 0
                                result = subprocess.CompletedProcess(command, -1, b"", b"")
                                outcome, reason = "error", str(exc)
                            except FileNotFoundError as exc:
                                result = subprocess.CompletedProcess(command, -1, b"", str(exc).encode("utf-8"))
                                outcome, reason = "unavailable", f"{vendor} executable disappeared before launch"
                                spawned_nothing(attempt, deadline, args)
                            except OSError as exc:
                                if hasattr(exc, "cleanup_proven"):
                                    record["cleanup_proven"] = exc.cleanup_proven
                                attempt["launched"] = getattr(exc, "launched", attempt["launched"])
                                if attempt["launched"] is False:
                                    spawned_nothing(attempt, deadline, args)
                                reason = (
                                    f"Cannot launch {vendor}: {exc}. From native Codex on Windows, "
                                    "use approval-managed host execution for the user's CLI/login. "
                                    "The script never elevates itself."
                                )
                                outcome = "error"
                                attempt.update(outcome=outcome, reason=reason)
                                attempt["permission_boundary_unavailable_reason"] = reason
                                records.add_unobserved(attempt, reason)
                                raise DispatchError(reason) from exc
                            else:
                                if hasattr(result, "cleanup_proven"):
                                    record["cleanup_proven"] = result.cleanup_proven
                                returned = True
                                attempt["launched"] = True
                                attempt["permission_boundary"] = boundary
                                attempt["permission_boundary_unavailable_reason"] = None
                            finally:
                                if github_bound is not None:
                                    # Read on every exit, a launch that never started included,
                                    # so the report reads this record's refusals, not unknown.
                                    # A refusal is reported, not held: it changes no outcome.
                                    github_allowance.record_refusals(record, github_bound["log"])
                            # A later attempt is measured from here, because the recipient's run that
                            # just ended is not the launcher's work; after an attempt that started
                            # nothing, the next one's interval keeps this one's preparation.
                            if attempt["launched"]:
                                mark = scope.mark()
                            elapsed = time.monotonic() - started
                            if record.get("interruption_cause") == "ceiling":
                                reason = lifecycle.ceiling_reason(vendor, caller_limit=args.timeout_seconds,
                                                                  allocation=allocation, elapsed=elapsed) + "; no fallback"
                            growing.finish_attempt()
                            attempt["exit_code"] = result.returncode
                            for stream in ("stdout", "stderr"):
                                log = sidecar(output, f".{vendor}.{stream}.log")
                                if streams[log].tell() == 0 and getattr(result, stream):
                                    growing.output(stream, getattr(result, stream))
                                    growing.finish_attempt()
                                attempt[stream] = str(log)
                                attempt[stream + "_encoding"] = "raw-bytes"
                            check = None
                            if vendor == "claude" and attempt["launched"]:
                                check = claude_stream_check(result.stdout)
                                attempt["stream_check"] = stream_check_record(check)
                            if returned:
                                try:
                                    outcome, reason, message = interpret(vendor, result, last_message, check)
                                except (UnicodeError, ValueError) as exc:
                                    reason = f"could not interpret {vendor} return: {exc}"
                                    attempt.update(outcome="error", reason=reason)
                                    records.add_runtime_evidence(
                                        attempt, vendor, result.stdout, "fresh", elapsed
                                    )
                                    raise
                            if attempt["launched"]:
                                records.add_runtime_evidence(
                                    attempt, vendor, result.stdout, "fresh", elapsed
                                )
                attempt.update(outcome=outcome, reason=reason)
                if attempt["permission_boundary"] is None:
                    attempt["permission_boundary_unavailable_reason"] = reason
                if "observed" not in attempt:
                    records.add_unobserved(attempt, reason)
                if record.get("interruption_cause") != "ceiling":
                    growing.checkpoint()
                if outcome == "success":
                    record["actual_vendor"] = vendor
                    if record["fallback_reason"]:
                        message = f"Fallback: {args.vendor} -> {vendor}; reason: {record['fallback_reason']}.\n\n" + message
                    verdict = message.replace("\r\n", "\n").encode("utf-8")
                    break
                if outcome == "completed_no_output":
                    break
                print(f"seat: {vendor}: {reason}", file=sys.stderr)
                if outcome != "unavailable":
                    break
                if vendor == args.vendor:
                    record["fallback_reason"] = reason
                    if "authentication" in reason:
                        if vendor == "claude":
                            print("seat: Claude launches omit --bare because it skips OAuth login lookup.", file=sys.stderr)
                        print("seat: On native Windows Codex, use approval-managed host execution.", file=sys.stderr)
            # No later seat can read this attempt's transcript from its tree.
            flush_logs()
        except (OSError, UnicodeError, ValueError, CliError, DispatchError) as exc:
            record["error"] = str(exc)
            raise
        finally:
            try:
                flush_logs()
            finally:
                record["completed_at"] = datetime.now(timezone.utc).isoformat()
                with lifecycle.cleanup_scope():
                    record["revision_after"] = records.git_revision(root)
                    if "write_bound" in request:
                        record["launch_comparison"] = _finish_comparison(
                            comparison, request["write_bound"]["comparison"].get("unavailable_reason"),
                            deadline, process_started=process_started,
                            record=sidecar(output, ".claude.stdout.log"))
                if verdict is not None:
                    degraded = record["actual_vendor"] == args.own_vendor
                    record["staffing_status"] = "degraded" if degraded else "qualified"
                    record["staffing_reason"] = (
                        args.same_vendor_reason or record["fallback_reason"] if degraded else None
                    )
                    record["staffing_qualification"] = {
                        "cross_vendor_satisfied": not degraded or bool(args.same_vendor_reason),
                        "same_vendor_reason": args.same_vendor_reason if degraded else None,
                        "comparison_vendor": args.own_vendor,
                    }
                    record["outcome"] = "success"
                    args.frame_return = verdict
                    streams[source_path].write(verdict)
                    streams[source_path].flush()
                    record["result"]["source_output"] = str(source_path)
                    record["result"]["source_output_unavailable_reason"] = None
                elif any(attempt["outcome"] == "work_outlived_return"
                         for attempt in record["attempts"]):
                    # Recorded as itself, never as the vendor-availability outcome.
                    record["outcome"] = "work_outlived_return"
                elif any(attempt["outcome"] == "completed_no_output"
                         for attempt in record["attempts"]):
                    record["outcome"] = "completed_no_output"
                elif record.get("error") or any(
                    attempt["outcome"] == "error" for attempt in record["attempts"]
                ):
                    record["outcome"] = "error"
                else:
                    record["outcome"] = "unavailable"
                if record.get("interruption_cause") == "ceiling":
                    record["outcome"] = "interrupted"
                for attempt in record["attempts"]:
                    if attempt["vendor"] == record["actual_vendor"]:
                        attempt_staffing = record["staffing_status"]
                    else:
                        attempt_staffing = "unfilled"
                    records.add_usage_record(
                        attempt, request, completed_at=record["completed_at"],
                        staffing_status=attempt_staffing,
                    )
                for stream in streams.values():
                    stream.close()
                streams.streams.clear()
                if verdict is not None:
                    try:
                        records.publish_output(output, verdict)
                    except OSError as exc:
                        publication_error = exc
                        record["outcome"] = "error"
                        record["error"] = f"could not publish seat result: {exc}"
                        record["result"]["published_output_unavailable_reason"] = record["error"]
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
        if publication_error is not None:
            raise publication_error
        if verdict is not None:
            print(f"seat: {vendor} ({model}, {effort}) -> {output}")
            return 0 if published else 1
        return 1


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        description=(
            "Run a fresh capability-declaring seat; an unavailable vendor falls back once only "
            "when the fallback can supply that capability."
        ),
        epilog=("Holds: one row per vendor, for example 'claude 2026-09-13T00:00:00Z'. "
                "Timezone required; no comments; expired holds are ignored. Keep this file "
                "machine-local and uncommitted. The script only reads it. Both modes use safe mode, "
                "permission mode dontAsk and strict MCP configuration, "
                "and neither has an OS sandbox. Put the job and any evidence already available in the "
                "dispatch; an execute job may produce its own probe evidence. --bare is omitted to "
                "preserve OAuth. "
                "From native Windows Codex use approval-managed host execution for login. "
                "Outputs must be new: verdict, .request.json, .dispatch.bin, .source.bin, "
                ".run.json, and per-vendor .stdout.log/.stderr.log. "
                "Sidecar suffixes append to the full --output filename, including its extension. "
                "Sidecars are reserved before launch; raw transcript bytes and session identities are retained as output arrives. "
                "The source verdict is flushed before atomic publication, which requires same-filesystem hard links. "
                "The run record claims publication only after it succeeds and removes the verdict if finalizing the record fails. "
                "Raw logs declare their encoding in the run record; historical base64 envelopes remain readable. "
                "The run record normalizes runtime model and usage where their scope is known; "
                "the source-native values remain in the logs. Unknown failures and timeouts "
                "do not fall back. The launcher does not elevate or buy credits."),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    cli.add_argument("--dispatch", type=Path, required=True)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--comparison-holder-root", type=Path,
                     help="holder checkout to watch when the launch runs in a consumer tree")
    cli.add_argument("--vendor", choices=VENDORS, required=True)
    # Any vendor a hand-started builder declared; only a launcher vendor is ever a fallback.
    cli.add_argument("--own-vendor", type=_vendor_name, required=True)
    cli.add_argument("--own-vendor-source", help="bundle or record proving the implementer vendor")
    cli.add_argument("--builder-vendor-source", choices=("declared",),
                     help="the comparison vendor is a hand-started builder's declared one, not observed")
    cli.add_argument("--work", required=True, help="issue or other work identifier")
    cli.add_argument("--stage", required=True, help="dispatch stage")
    cli.add_argument("--draft-comment", help="required by cold-seat: the draft comment carried in the dispatch")
    cli.add_argument("--draft-producer", action="append",
                     help="cold-seat entrance's accepted marker producer; repeat for its complete set")
    cli.add_argument("--role", choices=launch_settings.ROLES,
                     help="bridge role; must agree with judgment classification")
    cli.add_argument("--settings-source", required=True, help="issue comment or named default")
    cli.add_argument("--settings-scope", required=True,
                     help="stages and vendor reached by the issue choice or named default")
    cli.add_argument("--retry-of", help="dispatch id of an earlier whole-invocation retry")
    cli.add_argument("--no-fallback", action="store_true",
                     help="run one attempt on --vendor, never the comparison vendor, which still judges staffing")
    cli.add_argument("--lineage-branch", help="implementing branch the judged change lives on")
    cli.add_argument("--lineage-pull-request", type=int, help="implementing pull request judged")
    cli.add_argument(
        "--same-vendor-reason",
        help="stage-local reason a degraded same-vendor return may satisfy this cross-vendor stage",
    )
    cli.add_argument("--classification", choices=records.CLASSIFICATIONS, required=True,
                     help="ordinary, protected cold, or terminal judgment")
    cli.add_argument(
        "--requires", choices=("read", "execute"), required=True,
        help=(
            "Capability the job consumes: read supplies file tools only; execute also supplies command "
            "execution. Existing callers must add --requires read unless the governing lens or assignment "
            "requires commands, in which case add --requires execute. Omission is an error, not a "
            "compatibility default."
        ),
    )
    cli.add_argument("--output", type=Path,
                     help="result path; defaults to the machine-local dispatch store")
    cli.add_argument("--hold-file", type=Path, default=default_hold_file(), help="shared availability holds")
    cli.add_argument(
        "--timeout-seconds", type=float, default=900,
        help=("the time the recipient gets from its start, fallback included; the launcher's own work "
              "before it has a separate cap"),
    )
    cli.add_argument("--preflight-cap-seconds", type=float,
                     help="a cap larger than 900 seconds on the work before the recipient starts")
    cli.add_argument("--preflight-cap-reason", help="why this run declares a larger preflight cap")
    cli.add_argument("--launch-notice", type=Path, help=argparse.SUPPRESS)
    # The entrance's own, in builder mode; recorded, never trusted over the launch tree.
    cli.add_argument("--launched-by-dispatch", help=argparse.SUPPRESS)
    cli.add_argument("--launched-by-session", help=argparse.SUPPRESS)
    cli.add_argument("--dispatch-origin", choices=("entrance",), help=argparse.SUPPRESS)
    # The entrance in builder mode takes the seat's return from this frame, never from the store.
    cli.add_argument("--return-frame", action="store_true", help=argparse.SUPPRESS)
    cli.add_argument("--invocation-started-monotonic", type=float, help=argparse.SUPPRESS)
    cli.add_argument("--preflight-input", type=Path, help=argparse.SUPPRESS)
    for vendor, model in DEFAULT_MODELS.items():
        cli.add_argument("--" + vendor, help="explicit CLI executable")
        cli.add_argument("--" + vendor + "-unavailable-reason",
                         help="record discovery failure without rediscovering the executable")
        cli.add_argument("--" + vendor + "-model", help=f"requested model (default: {model})")
        cli.add_argument("--" + vendor + "-model-source",
                         help="source of the explicitly selected model")
        effort_default = "classification" if vendor == "claude" else DEFAULT_CODEX_EFFORT
        cli.add_argument("--" + vendor + "-effort",
                         help=f"requested reasoning effort (default: {effort_default})")
        cli.add_argument("--" + vendor + "-effort-source",
                         help="source of the explicitly selected effort")
    return cli


def refusal_line(args, scope, exc) -> str:
    """A refusal before the request record carries the split from the call (`until: handoff`).

    Design: lib/DESIGN.md#the-entrances-work-before-a-launch
    """
    if getattr(args, "request_recorded", False):
        return f"seat: {exc}"
    return "seat: refusal " + json.dumps(
        {"reason": str(exc), "preflight": scope.snapshot("handoff")}, ensure_ascii=True, sort_keys=True)


def main(argv=None, *, started=None) -> int:
    utf8_stdio()
    args = parser().parse_args(argv)
    args.print_window = args.preflight_input is None
    if args.invocation_started_monotonic is None and started is not None:
        args.invocation_started_monotonic = started
    with preflight.scope(seed=preflight.load_handoff(args.preflight_input), started=started,
                         clock_start="process" if started is not None else None) as scope:
        try:
            return run_dispatch(args)
        except (OSError, UnicodeError, CliError, records.RecordError, DispatchError,
                launch_settings.SettingsError) as exc:
            print(refusal_line(args, scope, exc), file=sys.stderr)
            return 1


if __name__ == "__main__":
    # The run's clock starts at the process's creation, so module loading is in its split.
    raise SystemExit(main(started=preflight.process_started()))
