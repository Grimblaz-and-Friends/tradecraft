"""Read a holder's builder and its checks. Design: tools/holder_pane/README.md#builder-view."""
from __future__ import annotations

import argparse
import ctypes
from datetime import datetime, timezone
import difflib
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import socket
import sys
import tempfile

LIVE_POLL_SECONDS = 5
# An idle answer offers a slower cadence for callers that poll without holder events.
IDLE_POLL_SECONDS = 60
DRAW_BUDGET = 72_000
CHECK_BUDGET = 12_000
BODY_BUDGET = 8_000
# The strip and paging controls share the renderer's limit with the transcript.
CHROME = 1600
ROW_OVERHEAD = 130
OMISSION_NOTICE_ALLOWANCE = 100
REPLY_CHROME = 400
THINKING_CHROME = 330
FOLDED_CHILD_ALLOWANCE = 410
# A nested page needs room for its controls and at least one readable entry.
MINIMUM_CONVERSATION_ALLOWANCE = 900
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x100000
ERROR_INVALID_PARAMETER = 87
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
PROC_START_TIME_AFTER_NAME = 19
CLAUDE = "claude-stream-json"
CODEX = "codex-app-server-v2"
CODEX_EXEC = "codex-exec-json"
FORMS = {CLAUDE, CODEX, CODEX_EXEC}
CLAUDE_RECORDS = {"system", "assistant", "user", "tool_progress", "result", "rate_limit_event", "stream_event"}
MAIN_ARGUMENTS = ("file_path", "notebook_path", "pattern", "path", "skill", "command", "url", "query", "prompt")
QUIET_TOOLS = {"Read", "Grep", "Glob"}
CHECK_COMMAND = re.compile(r"""(?:^|[\\/\s'"])work\.py['"]?\s+run\s+(cold-reader|use|acceptance-criterion|cold-seat)(?=\s|$)""")
NO_BUILDER = "No builder is running"


def obj(value):
    return value if isinstance(value, dict) else {}


def objects(value):
    return [part for part in value if isinstance(part, dict)] if isinstance(value, list) else []


def read_object(path):
    try:
        return obj(json.loads(path.read_bytes()))
    except (OSError, ValueError):
        return {}


def relative_path(record, value):
    return record.parent / value if isinstance(value, str) and value else None


def instant(value):
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return parsed.isoformat()
        except ValueError:
            pass
    return None


def codex_instant(event, params):
    stamp = event.get("emittedAtMs", params.get("emittedAtMs"))
    if isinstance(stamp, (int, float)) and not isinstance(stamp, bool) and stamp > 0:
        try:
            return datetime.fromtimestamp(stamp / 1000, timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            pass
    return None


def chronological(value):
    return datetime.fromisoformat(value).timestamp() if value else -math.inf


def latest(*values):
    return max(values, key=chronological)


def positive(value):
    return value if (isinstance(value, (int, float)) and not isinstance(value, bool)
                     and math.isfinite(value) and value > 0) else None


def shorten(text, limit=120):
    return text if len(text) <= limit else text[:limit - 3] + "..."


def one_line(text):
    return shorten(" ".join(text.split()))


def command_label(command):
    lines = command.strip().splitlines()
    return lines[0] + (" ..." if len(lines) > 1 else "") if lines else ""


def claude_label(argument):
    text = argument.get("description")
    if not isinstance(text, str) or not text.strip():
        text = next((argument[k] for k in MAIN_ARGUMENTS
                     if isinstance(argument.get(k), str) and argument[k].strip()), "")
        if text == argument.get("command"):
            text = command_label(text)
    return one_line(text)


def content_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(part if isinstance(part, str) else str(obj(part).get("text") or "")
                         for part in value)
    return "" if value is None else json.dumps(value, ensure_ascii=False)


def result(text, failed=False, at=None):
    return {"text": text, "lines": len(text.splitlines()), "failed": failed, "at": at}


def command_text(command):
    if isinstance(command, str):
        return command
    if isinstance(command, list) and all(isinstance(part, str) for part in command):
        return shlex.join(command)
    return ""


class Transcript:
    def __init__(self, scope, state):
        self.scope = scope
        self.state = state
        self.rows = state.setdefault("rows", [])
        self.steps = {row["tool_id"]: row for row in self.rows if row.get("tool_id") is not None}

    def append(self, kind, at, parent=None, **fields):
        row = dict(kind=kind, at=at, parent=parent, id=f"{self.scope}/{len(self.rows)}", **fields)
        self.rows.append(row)
        return row

    def step(self, identity, tool, label, at, parent=None, **fields):
        key = identity if isinstance(identity, str) else None
        if key is not None and key in self.steps:
            return self.steps[key]
        row = self.append("step", at, parent, tool_id=key, tool=tool, label=label, **fields)
        if key is not None:
            self.steps[key] = row
        return row

    def active(self, at):
        self.state["activity"] = latest(self.state.get("activity"), at)

    def claude(self, event):
        kind = event.get("type")
        if kind == "result":
            self.state["end"] = event.get("subtype") or "finished"
        if kind not in {"assistant", "user"}:
            return
        at = instant(event.get("timestamp"))
        self.active(at)
        parent = event.get("parent_tool_use_id")
        message = obj(event.get("message"))
        model = message.get("model")
        if kind == "assistant" and isinstance(parent, str) and isinstance(model, str) and model:
            self.state.setdefault("helper_models", {})[parent] = model
        for block in objects(message.get("content")):
            shape = block.get("type")
            if kind == "assistant" and shape in {"text", "thinking"}:
                self.append("reply" if shape == "text" else "thinking", at, parent,
                            text=content_text(block.get(shape)))
            elif kind == "assistant" and shape == "tool_use":
                argument = obj(block.get("input"))
                self.step(block.get("id"), str(block.get("name") or "tool"), claude_label(argument), at,
                          parent, argument=argument, command=command_text(argument.get("command")))
            elif kind == "user" and shape == "tool_result":
                step = self.steps.get(block.get("tool_use_id"))
                if step is not None:
                    step["result"] = result(content_text(block.get("content")), bool(block.get("is_error")), at)

    def codex(self, event, native):
        params = obj(event.get("params")) if native else event
        method = event.get("method") if native else str(event.get("type", "")).replace("item.", "item/")
        at = codex_instant(event, params)
        if method in {"item/autoApprovalReview/started", "item/autoApprovalReview/completed"}:
            self.active(at)
            if method.endswith("/completed"):
                review = obj(params.get("review"))
                if review:
                    self.state.setdefault("reviews", []).append({
                        "target": params.get("targetItemId") or review.get("targetItemId"),
                        "status": review.get("status"), "reason": content_text(review.get("rationale")),
                        "at": at,
                    })
            return
        if method not in {"item/started", "item/completed"}:
            return
        item = obj(params.get("item"))
        kind = item.get("type")
        if not isinstance(kind, str):
            return
        self.active(at)
        final = method == "item/completed"
        identity = item.get("id")
        if kind in {"agentMessage", "agent_message", "reasoning"}:
            if final:
                body = item.get("text")
                if kind == "reasoning" and body is None:
                    body = [*(item.get("summary") or []), *(item.get("content") or [])]
                self.append("thinking" if kind == "reasoning" else "reply", at, text=content_text(body))
            return
        if kind in {"userMessage", "user_message"}:
            return
        command = command_text(item.get("command"))
        changes = objects(item.get("changes"))
        paths = [change["path"] for change in changes if isinstance(change.get("path"), str)]
        command_step = kind in {"commandExecution", "command_execution"}
        file_step = kind in {"fileChange", "file_change"}
        if not (command_step or file_step):
            key = identity if isinstance(identity, str) else None
            if key is None or key not in self.steps:
                # Plans describe upcoming work, so the holder's wait counts only the actions.
                row = self.append("unknown", at, text=one_line(kind), tool_id=key,
                                  wait_tool=kind if kind != "plan" else None)
                if key is not None:
                    self.steps[key] = row
            if final and key is not None:
                self.steps[key]["result"] = result("", at=at)
            return
        row = self.step(identity, "Shell" if command_step else "fileChange",
                        one_line(command_label(command) if command_step else ", ".join(paths)),
                        at, command=command)
        if final:
            code = item.get("exitCode", item.get("exit_code"))
            failed = item.get("status") in {"failed", "declined"} or type(code) is int and code != 0
            diff = "\n".join(change["diff"] for change in changes if isinstance(change.get("diff"), str))
            output = diff if file_step else content_text(item.get("aggregatedOutput", item.get("aggregated_output")))
            if file_step:
                if paths:
                    row["label"] = one_line(", ".join(paths))
                if diff:
                    row["format"] = "diff"
                else:
                    output = "\n".join(paths) + "\nChange text is unavailable"
            row["result"] = result(output, failed, at)


def save_cache(path, state):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            pending = Path(stream.name)
            stream.write(json.dumps(state, separators=(",", ":")).encode("ascii"))
        try:
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)
    except OSError:
        # The source is still readable when two panes contend for a cache replace.
        pass


def detect_form(event):
    if event.get("type") in CLAUDE_RECORDS:
        return CLAUDE
    if "type" not in event and ("method" in event or "id" in event):
        return CODEX
    if str(event.get("type", "")).startswith(("thread.", "turn.", "item.")):
        return CODEX_EXEC
    return None


def read_log(path, form, cache, scope):
    if path is None or form and form not in FORMS:
        return {"form": form}
    cache_path = cache / (hashlib.sha256(scope.encode("utf-8")).hexdigest() + ".json")
    state = read_object(cache_path)
    try:
        with path.open("rb") as stream:
            stat = os.fstat(stream.fileno())
            first = stream.readline()
            if not first.endswith(b"\n"):
                return {"form": form}
            stamp = [str(path), form, stat.st_dev, stat.st_ino, hashlib.sha256(first).hexdigest()]
            offset = state.get("offset", 0)
            if state.get("stamp") != stamp or type(offset) is not int or not 0 <= offset <= stat.st_size:
                state, offset = {"form": form, "stamp": stamp}, 0
            stream.seek(offset)
            transcript = Transcript(scope, state)
            for raw in stream:
                if not raw.endswith(b"\n"):
                    break  # Its bytes are read again once the writer finishes the line.
                offset += len(raw)
                try:
                    event = obj(json.loads(raw))
                except ValueError:
                    continue  # A fully written malformed line must not hide later replies.
                active_form = state.get("form") or detect_form(event)
                state["form"] = active_form
                if active_form == CLAUDE:
                    transcript.claude(event)
                elif active_form in {CODEX, CODEX_EXEC}:
                    transcript.codex(event, active_form == CODEX)
    except OSError:
        return {"form": form, "unavailable": True}
    if offset != state.get("offset"):
        state["offset"] = offset
        save_cache(cache_path, state)
    return state


def attempt_log(run, run_path, cache, identity):
    attempts = objects(run.get("attempts"))
    if not attempts:
        return {}
    # A retry keeps the previous quiet time until the current attempt has activity.
    activity = None
    for index in range(len(attempts) - 1, -1, -1):
        attempt = attempts[index]
        form = attempt.get("source_format")
        path = relative_path(run_path, attempt.get("stdout"))
        log = read_log(path, form, cache, f"{identity}/{index}")
        if index == len(attempts) - 1:
            current = log
        activity = latest(activity, log.get("activity"))
        if activity is not None:
            break
    current["activity"] = activity
    return current


def windows_birth(pid):
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.GetProcessTimes.argtypes = [wintypes.HANDLE, *([ctypes.POINTER(wintypes.FILETIME)] * 4)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        if ctypes.get_last_error() == ERROR_INVALID_PARAMETER:
            raise ProcessLookupError(pid)
        raise OSError("process identity is unreadable")
    try:
        state = kernel.WaitForSingleObject(handle, 0)
        if state == WAIT_OBJECT_0:
            raise ProcessLookupError(pid)
        times = [wintypes.FILETIME() for _ in range(4)]
        if state != WAIT_TIMEOUT or not kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            raise OSError("process identity is unreadable")
        return str(times[0].dwHighDateTime << 32 | times[0].dwLowDateTime)
    finally:
        kernel.CloseHandle(handle)


def stopped(identity):
    identity = obj(identity)
    pid = identity.get("pid")
    if identity.get("host") != socket.gethostname() or type(pid) is not int or pid <= 0 or not identity.get("birth"):
        return False  # Wait treats an unresolved identity as still held.
    try:
        if os.name == "nt":
            birth = windows_birth(pid)
        elif Path("/proc").is_dir():
            fields = Path(f"/proc/{pid}/stat").read_bytes().rsplit(b")", 1)[1].split()
            if fields[0] == b"Z":
                return True
            birth = fields[PROC_START_TIME_AFTER_NAME].decode("ascii")
        else:
            os.kill(pid, 0)
            return False  # The pane has no portable in-process birth-time read on this host.
    except (FileNotFoundError, ProcessLookupError):
        return True
    except (OSError, ValueError, IndexError):
        return False
    return birth != identity["birth"]


def launch_running(pointer, run):
    if run.get("completed_at"):
        return False
    if not stopped(run.get("launcher_process", pointer.get("launcher_process"))):
        return True
    # A stopped launcher can leave a recipient alive.
    return "recipient_process" in run and not stopped(run["recipient_process"])


def launch_records(store, session):
    for path in (store / "stretch-launches").glob("*.json"):
        pointer = read_object(path)
        request_path = relative_path(path, pointer.get("request"))
        run_path = relative_path(path, pointer.get("run"))
        if request_path is None or run_path is None or not pointer.get("dispatch_id"):
            continue
        request = read_object(request_path)
        if session and request.get("holder_session_id") == session:
            yield pointer, request, read_object(run_path), run_path


def strip(pointer, request, run, log, running):
    handoff = obj(request.get("handoff"))
    started = instant(run.get("launched_at")) or instant(request.get("launched_at"))
    ended = instant(run.get("completed_at"))
    steps = [row for row in log.get("rows", []) if row["kind"] == "step" or row.get("wait_tool")]
    last = steps[-1] if steps else {}
    tool = last.get("wait_tool") or last.get("tool")
    label = ": ".join(part for part in (tool, last.get("label")) if part) or None
    current = label if running and last.get("tool_id") is not None and last.get("at") and "result" not in last else None
    lease = obj(handoff.get("lease"))
    seconds = positive(lease.get("seconds")) if lease.get("schema") == 1 and positive(lease.get("check_in_seconds")) else None
    held = obj(run.get("lease"))
    work = str(pointer.get("work") or request.get("work") or "")
    instalment = request.get("instalment") or handoff.get("instalment")
    completion = None if running else ", ".join(
        str(value) for value in (run.get("lifecycle") or ("completed" if ended else "stopped"),
                                 run.get("outcome") or run.get("builder_disposition"),
                                 run.get("interruption_cause")) if value)
    return {
        "change": shorten("#" + work.split("#", 1)[1] if "#" in work else work),
        "instalment": shorten(str(instalment)) if instalment else None,
        "started_at": started, "ended_at": ended, "activity_at": log.get("activity") or started,
        "steps": None if log.get("form") and log["form"] not in FORMS else len(steps),
        "last_step": label, "running_step": current, "step_started_at": last.get("at") if current else None,
        "lease_seconds": seconds, "awake_seconds_left": held.get("awake_seconds_left", seconds),
        "limit_seconds": None if seconds else positive(request.get("caller_limit_seconds")) or positive(handoff.get("timeout_seconds")),
        "completion": completion, "log_end": log.get("end"),
    }


def seat_records(store, work, stages):
    for stage in sorted(stages):
        for path in sorted(store.glob(f"*-{stage}-*/*.request.json")):
            request = read_object(path)
            if request.get("work") != work or request.get("stage") != stage:
                continue
            run_path = path.with_name(path.name.removesuffix(".request.json") + ".run.json")
            yield request, read_object(run_path), run_path


def match_seats(store, pointer, rows, cache, now):
    steps = {}
    for row in rows:
        stage = CHECK_COMMAND.search(row.get("command", ""))
        if stage and row.get("at"):
            steps.setdefault(stage[1], []).append(row)
    matched = {}
    for request, run, path in seat_records(store, pointer.get("work"), steps):
        stage = request["stage"]
        at = instant(run.get("launched_at")) or instant(request.get("launched_at"))
        identity = request.get("dispatch_id")
        owner = obj(request.get("launched_by")).get("dispatch_id")
        if not identity or not at or owner and owner != pointer["dispatch_id"]:
            continue
        launched = chronological(at)
        preceding = [step for step in steps[stage] if chronological(step["at"]) <= launched]
        eligible = [step for step in preceding if launched <= chronological(obj(step.get("result")).get("at") or now)]
        # A detached shell can return before the seat's own launch is recorded.
        if not eligible and owner:
            eligible = preceding
        if not eligible:
            continue
        step = max(eligible, key=lambda row: chronological(row["at"]))
        requested = obj(request.get("requested"))
        attempt = next(iter(reversed(objects(run.get("attempts")))), {})
        vendor = run.get("actual_vendor") or attempt.get("vendor") or requested.get("vendor") or "unknown vendor"
        model = attempt.get("model") or requested.get("model") or "unknown model"
        log = attempt_log(run, path, cache, str(identity))
        state = "running" if launch_running({}, run) else "ended"
        label = f"{stage} | {vendor} | {model} | {state}"
        child = {"id": f"check/{identity}", "kind": "conversation", "label": one_line(label)}
        if log.get("form") and log["form"] not in FORMS:
            child["label"] = one_line(f"{label} | unsupported log form {log['form']}")
        else:
            child["children"] = conversation(log)
        matched.setdefault(step["id"], []).append(child)
    return matched


def conversation(log, checks=None):
    children = {}
    reviews = {}
    helper_models = log.get("helper_models", {})
    for row in log.get("rows", []):
        children.setdefault(row["parent"], []).append(row)
    for review in log.get("reviews", []):
        if isinstance(review["target"], str) and review["status"] is not None:
            reviews.setdefault(review["target"], []).append(review)

    def arrange(parent):
        output, quiet = [], []
        for original in children.get(parent, []):
            row = dict(original)
            if row["kind"] == "step":
                tool_id = row["tool_id"]
                nested = list((checks or {}).get(row["id"], []))
                if tool_id is not None and children.get(tool_id) and tool_id != parent:
                    model = helper_models.get(tool_id) or obj(row.get("argument")).get("model") or "unknown model"
                    state = "ended" if "result" in row else "running"
                    nested.insert(0, {"id": row["id"] + "/helper", "kind": "conversation",
                                      "label": one_line(f"{row['tool']} helper | Claude | {model} | {state}"),
                                      "children": arrange(tool_id)})
                row["children"] = nested
                row["reviews"] = reviews.get(tool_id, [])
            if row.get("tool") in QUIET_TOOLS:
                quiet.append(row)
                continue
            flush(quiet, output)
            output.append(row)
        flush(quiet, output)
        return output

    return arrange(None)


def flush(quiet, output):
    if len(quiet) == 1:
        output.extend(quiet)
    elif quiet:
        output.append({"id": quiet[0]["id"] + "/reads", "kind": "group", "cursor_alias": quiet[0]["id"],
                       "label": f"{len(quiet)} reads and searches", "children": quiet.copy()})
    quiet.clear()


def edit_diff(argument):
    path = str(argument.get("file_path") or argument.get("notebook_path") or "file")
    old, new = argument.get("old_string"), argument.get("new_string")
    if not isinstance(new, str):
        new = argument.get("content")
    if not isinstance(new, str):
        return ""
    before = old.splitlines() if isinstance(old, str) else []
    return "\n".join(difflib.unified_diff(before, new.splitlines(),
                                         fromfile=path, tofile=path, lineterm=""))


def text_width(text):
    # The renderer counts JavaScript string units, including both halves of an astral character.
    return len(text.encode("utf-16-le", errors="surrogatepass")) // 2


def abbreviate(text, allowance):
    if text_width(text) <= allowance:
        return text
    lines = text.splitlines(keepends=True)
    edge = max(0, (allowance - OMISSION_NOTICE_ALLOWANCE) // 2)
    head, tail = [], []
    remaining = edge
    for line in lines:
        width = text_width(line)
        if width > remaining:
            break
        head.append(line)
        remaining -= width
    remaining = edge
    for line in reversed(lines[len(head):]):
        width = text_width(line)
        if width > remaining:
            break
        tail.append(line)
        remaining -= width
    omitted = len(lines) - len(head) - len(tail)
    notice = f"\n... {omitted} lines omitted ...\n"
    return "".join(head) + notice[:max(0, allowance)] + "".join(reversed(tail))


def split_replies(rows, budget):
    # Keep the builder's words intact across the drawing limit.
    limit = budget - REPLY_CHROME
    for row in rows:
        if row["kind"] != "reply" or text_width(row["text"]) <= limit:
            yield row
            continue
        pending = row["text"]
        part = 0
        while pending:
            end = len(pending)
            if text_width(pending) > limit:
                # Slicing encoded units can split a surrogate pair.
                head = pending.encode("utf-16-le", errors="surrogatepass")[:limit * 2]
                if 0xD800 <= int.from_bytes(head[-2:], "little") <= 0xDBFF:
                    head = head[:-2]
                split = len(head.decode("utf-16-le", errors="surrogatepass"))
                end = pending.rfind("\n", 0, split) + 1 or split
            yield dict(row, id=f"{row['id']}/part/{part}", text=pending[:end], continued=True)
            pending = pending[end:]
            part += 1


def draw_cost(row):
    # Reserve space for UI labels, page controls, and code/result state around each payload.
    cost = ROW_OVERHEAD + sum(text_width(row.get(key) or "") for key in (
        "text", "at", "tool", "label", "command", "diff", "reason", "state", "decision"))
    cost += text_width(obj(row.get("result")).get("text", ""))
    cost += sum(draw_cost(child) for child in row.get("children", []))
    cost += sum(draw_cost(child) for child in obj(row.get("window")).get("entries", []))
    return cost


class Drawing:
    def __init__(self, query):
        self.open = {key for key in query.get("open", []) if isinstance(key, str)}
        self.pages = obj(query.get("pages"))
        self.everything = query.get("everything") is True

    def row(self, row, allowance, auto):
        drawn = {key: row[key] for key in ("id", "kind", "at", "label", "tool", "continued") if key in row}
        kind = row["kind"]
        opened = row["id"] in self.open or auto and self.everything
        if kind in {"reply", "unknown", "thinking"}:
            drawn["text"] = row["text"] if kind != "thinking" else (
                abbreviate(row["text"], min(BODY_BUDGET, allowance - THINKING_CHROME))
                if opened else one_line(row["text"]))
        if kind == "thinking":
            drawn.update(open=opened, label=one_line(row["text"]))
        if kind == "step":
            res = row.get("result")
            reviews = row.get("reviews", [])
            children = row.get("children", [])
            drawn["open"] = opened
            drawn["state"] = ("FAILED" if res and res["failed"] else f"{res['lines']} lines" if res
                              else "declined" if any(review["status"] != "approved" for review in reviews) else "running")
            decisions = ["approved outside the sandbox" if review["status"] == "approved" else "declined"
                         for review in reviews]
            drawn["decision"] = shorten(", ".join(decisions))
            if opened:
                diff = edit_diff(obj(row.get("argument")))
                command = row.get("command", "")
                output = res["text"] if res is not None else ""
                reason = "\n".join(review["reason"] for review in reviews)
                sections = sum(bool(text) for text in (diff, command, output, reason))
                remaining = max(0, allowance - draw_cost(drawn))
                # Reserve room so opening a command cannot crowd out its own checks.
                content_budget = remaining // 2 if children else remaining
                body = min(BODY_BUDGET, content_budget // max(1, sections))
                if diff:
                    drawn["diff"] = abbreviate(diff, body)
                    if drawn["diff"] == diff:
                        drawn["diff_format"] = "diff"
                if command:
                    drawn["command"] = abbreviate(command, body)
                if res is not None:
                    drawn["result"] = dict(res, text=abbreviate(output, body))
                    if row.get("format") == "diff" and drawn["result"]["text"] == output:
                        drawn["format"] = "diff"
                if reviews:
                    drawn["reason"] = abbreviate(reason, body)
            if children:
                child_budget = allowance - draw_cost(drawn)
                if len(children) * FOLDED_CHILD_ALLOWANCE > child_budget:
                    children = [{"id": row["id"] + "/checks", "kind": "group",
                                 "label": f"{len(children)} checks and helpers", "children": children}]
                drawn["children"] = [self.row(child, child_budget // len(children), auto) for child in children]
        if kind in {"group", "conversation"} and "children" in row:
            drawn["open"] = opened
            if opened and allowance > MINIMUM_CONVERSATION_ALLOWANCE:
                nested_budget = min(CHECK_BUDGET, allowance - draw_cost(drawn))
                drawn["window"] = self.page(row["children"], row["id"], nested_budget, auto)
        return drawn

    def page(self, rows, identity, budget, auto=True):
        rows = list(split_replies(rows, budget))
        before = obj(self.pages.get(identity)).get("before")
        end = next((n for n, row in enumerate(rows)
                    if before and before in (row["id"], row.get("cursor_alias"))), len(rows))
        available = budget
        page, closed = [], 0
        for row in reversed(rows[:end]):
            if row.get("continued") and page:
                break
            # Projection gets a fixed share so a cursor remains stable as new rows arrive.
            allowance = budget if row["kind"] == "reply" else min(budget, CHECK_BUDGET + BODY_BUDGET)
            drawn = self.row(row, allowance, auto)
            cost = draw_cost(drawn)
            if auto and self.everything and cost > available:
                compact = self.row(row, allowance, False)
                if draw_cost(compact) <= available:
                    closed += count_open(drawn) - count_open(compact)
                    drawn, cost = compact, draw_cost(compact)
            if cost > available:
                break
            page.append(drawn)
            available -= cost
            if row.get("continued"):
                break
        start = end - len(page)
        return {"entries": list(reversed(page)), "above": start, "after": end < len(rows),
                "earlier": rows[start]["id"] if 0 < start < end else None, "closed": closed}


def count_open(row):
    return (int(bool(row.get("open"))) + sum(count_open(child) for child in row.get("children", []))
            + sum(count_open(child) for child in obj(row.get("window")).get("entries", [])))


def view(query, home=None, now=None):
    home = home if home is not None else Path.home()
    now = (now or datetime.now(timezone.utc)).isoformat()
    root = home / ".tradecraft"
    store = root / "dispatches"
    cache = root / "status" / ".pane" / "builder-view"
    launches, ended, hand = [], [], False
    for bundle in launch_records(store, query.get("session_id")):
        pointer, request, run, _ = bundle
        if pointer.get("hand"):
            hand |= not bool(run.get("completed_at"))
        elif launch_running(pointer, run):
            launches.append(bundle)
        else:
            ended.append(bundle)
    running = bool(launches)
    answer = {"running": running, "poll_seconds": LIVE_POLL_SECONDS if running else IDLE_POLL_SECONDS,
              "message": NO_BUILDER, "strip": None, "dispatch": None, "others": max(0, len(launches) - 1),
              "window": {"entries": [], "above": 0, "after": False, "earlier": None, "closed": 0}}
    if not running and hand:
        answer["message"] = "A builder started by hand is seen where you started it"
        if not ended or not query.get("dispatch"):
            return answer
    if not (launches or ended):
        return answer
    pointer, request, run, path = max(launches or ended, key=lambda item: (
        chronological(instant(item[2].get("launched_at")) or instant(item[1].get("launched_at"))),
        str(item[0]["dispatch_id"])))
    identity = str(pointer["dispatch_id"])
    log = attempt_log(run, path, cache, identity)
    answer.update(strip=strip(pointer, request, run, log, running), dispatch=identity)
    if log.get("unavailable"):
        answer["log_unavailable"] = True
    if running:
        answer["message"] = ("Builder log unavailable" if log.get("unavailable") else
                             "Unsupported builder log form" if log.get("form") and log["form"] not in FORMS else "")
    # Keep the final page in a pane that was watching this launch.
    if running or query.get("dispatch") == identity:
        checks = match_seats(store, pointer, log.get("rows", []), cache, now)
        answer["window"] = Drawing(query).page(conversation(log, checks), "launch", DRAW_BUDGET - CHROME)
    return answer


def main(argv=None, stdin=None, stdout=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", newline="")
    parser = argparse.ArgumentParser(description="Read launch records for the builder view.")
    parser.add_argument("action", choices=["view"])
    parser.parse_args(argv)
    query = obj(json.load(stdin if stdin is not None else sys.stdin))
    print(json.dumps(view(query)), file=stdout if stdout is not None else sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
