"""How a launched builder is doing, read from its launch's own records, and the holder's wait that prints it.

The wait is a read, never a stage: it is not the builder's parent, takes no lock, writes no file and
reads only files on this machine, so a holder runs it in its runtime's background, the owner sees it
there as a running task, and only its end wakes the holder. A leased builder's wait also ends at each
check-in its schedule names, so the holder's turn lands while its conversation is still cached. The
"with builder" decision reads the same facts through `reading`, so the two never disagree.
Design: lib/DESIGN.md#the-builder-route
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import shlex
import sys
import time

import codex_log
import launch_tree
import lease
import run_lifecycle as lifecycle

# Each step shows soon after the builder takes it; a poll opens, reads and closes each file once, so a launcher
# replacing its run record is never held off for longer than one read.
POLL_SECONDS = 5.0
# Often enough that an owner opening the task sees a recent line, rarely enough not to bury the steps.
STATUS_SECONDS = 300.0
# A read that fails while the launcher replaces its record is retried silently; one failing this long is said.
UNREADABLE_SECONDS = 60.0
# Long enough together to outlast a launcher's replace of its record, short enough that a wait with no builder
# still ends at once.
LISTING_TRIES = 3
LISTING_PAUSE_SECONDS = 0.5
# A wait started mid-build, after a restart, opens with the builder's last few steps, enough to show where it
# is without replaying hours of them.
EARLIER_STEPS = 3
WHAT_LIMIT = 120
CLAUDE_FORM = "claude-stream-json"
# The record types of Claude's stream form; a log whose first record is none of them is in another form.
CLAUDE_TYPES = frozenset({"system", "assistant", "user", "tool_progress", "result", "rate_limit_event",
                          "stream_event"})
# What a step acts on, the target before its scope: a file before a folder, a search pattern before the folder it
# searches, so the line names the thing the builder is working on.
MAIN_ARGUMENTS = ("file_path", "notebook_path", "pattern", "path", "skill", "command", "url", "query", "prompt")
HAND_NOT_MEASURED = ("a builder started by hand isn't measured: the owner started that session and sees it "
                     "there, and no launch records its time, limit or steps")
OUTCOME_NOTE = "the run outcome alone says nothing about readiness"
WAIT_SENTENCE = ("Start this in your runtime's background, so that only its end wakes you; don't read its lines "
                 "or check on the builder while it runs, though you may answer the owner meanwhile. It ends at "
                 "each check-in the builder's lease schedules, at the interval its request record names, and "
                 "when the builder ends. At a check-in, run the check-in command its end line names, judge the builder's health "
                 "from that one reading, renew, hold or end its lease, and start the wait again, every time. At "
                 "the builder's end, whichever comes first, its closing message (where its handoff named you "
                 "with --notify) or the wait's end, read the decision once. A closing message can arrive before "
                 "the launch exits. If it comes first and the decision still reads with-builder, keep the wait "
                 "active and act on its end as usual. "
                 "Once the decision shows the builder ended, take the stage it names and ignore a duplicate wake. "
                 "Where the wait exits at once (1: its records can't "
                 "be read; 2: several builders run, so name one with --instalment) or your runtime stops it, "
                 "read the decision once instead and start no loop of waits: the lease bounds the builder "
                 "meanwhile. After a session restart, start it from the command the with-builder decision "
                 "names. Where your runtime has no background task, don't start it: the lease bounds the builder "
                 "and one read of the decision answers the owner.")


def wait_command(repo: str, issue: int, holder_root, plugin_root, instalment: str | None = None,
                 command: str = "wait") -> str:
    """The command a holder starts in its background for this work, written as the handoff writes its commands.

    Its quoting is POSIX's, which the Bash and PowerShell a holder's runtime runs on Windows both read the same
    for a path with no apostrophe in it, and it names `python` as every entrance command does. COMMAND names
    another of the holder's direct commands for the same work, `check-in` or none for the read-only decision.
    """
    argv = ["python", "-B", str(plugin_root).rstrip("/\\") + "/lib/work.py", *([command] if command else []),
            "--repo", repo, "--issue", str(issue), "--root", str(holder_root),
            *(["--instalment", instalment] if instalment else [])]
    return " ".join(shlex.quote(part) for part in argv)


def _moment(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    # A time with no zone can't be set against the clock without guessing its zone, so it reads as unread.
    return moment if moment.tzinfo is not None else None


def _number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None


def _what(tool_input) -> str:
    """The step's own one-line account where it gave one, else its main argument, on one line and cut short."""
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    text = tool_input.get("description")
    if not isinstance(text, str) or not text.strip():
        text = next((tool_input[key] for key in MAIN_ARGUMENTS
                     if isinstance(tool_input.get(key), str) and tool_input[key].strip()), "")
        if text == tool_input.get("command"):
            # A command runs one line after another, so its first is what it starts with; a mark says more followed.
            lines = text.strip().splitlines()
            text = lines[0] + (" ..." if len(lines) > 1 else "") if lines else ""
    return _one_line(text)


def _one_line(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= WHAT_LIMIT else text[:WHAT_LIMIT - 3] + "..."


# Only Claude's shell tools name a timeout; a Codex step's log names none.
SHELL_TOOLS = ("Bash", "PowerShell")
# What Claude's shell gives a command whose call names no timeout.
DEFAULT_COMMAND_SECONDS = 120.0
# Known by the command that runs it, so a check-in reads no stage's records to tell a check.
CHECK = re.compile(r"work\.py['\"]?\s+run\s+([a-z][a-z-]*)")
# Read as the entrance's float parser reads it, so an exponent doesn't cut the figure short.
CHECK_LIMIT = re.compile(r"--timeout-seconds(?:=|\s+)['\"]?([0-9.eE+-]+)")
CHECK_CAP = re.compile(r"--preflight-cap-seconds(?:=|\s+)['\"]?([0-9.eE+-]+)")
# So another command's flags, on a later line or after a separator, can't set the check's.
INVOCATION_END = re.compile(r"(?<![\\`])\n|&&|\|\||;|\|")


class Step:
    def __init__(self, tool: str, what: str, helper: bool, at: datetime | None, identity: str | None,
                 command: str | None = None, timeout: float | None = None):
        self.tool, self.what, self.helper, self.at, self.identity = tool, what, helper, at, identity
        self.command, self.timeout_ms = command, timeout

    def text(self) -> str:
        return f"{self.tool}: {self.what}" if self.what else self.tool


class Log:
    """A builder's log read forward from where the last read stopped: its steps, and when it last did anything.

    Each read opens, reads and closes the file. ``form`` is the attempt's ``source_format``, which the launcher
    names as it starts the attempt; a record that names none is read by its first record rather than refused, so
    a log from a writer that records no format still shows its steps if it is Claude's stream form or Codex's.
    A Codex builder's log is read through ``codex_log``, so its steps print as a Claude builder's do and quiet
    counts from its last step, reply or reviewer decision (lib/DESIGN.md#a-codex-builder).
    """

    def __init__(self, path, form: str | None = None):
        self.path = Path(path) if path else None
        self.offset, self.partial = 0, b""
        self.steps: list[Step] = []
        self.seen: set[str] = set()
        self.finished: set[str] = set()
        self.activity: datetime | None = None
        self.readable = None if form is None else form in (CLAUDE_FORM, codex_log.FORM)
        self.codex = codex_log.Reader() if form == codex_log.FORM else None

    def read(self) -> list[Step]:
        """The steps appended since the last read; OSError when the file can't be read."""
        if self.path is None:
            raise OSError("the run record names no builder log yet")
        with self.path.open("rb") as stream:
            stream.seek(self.offset)
            data = stream.read()
        self.offset += len(data)
        lines = (self.partial + data).split(b"\n")
        self.partial = lines.pop()
        new = []
        for raw in lines:
            if not raw.strip():
                continue
            try:
                record = json.loads(raw)
            except ValueError:
                record = None
            if self.readable is None:
                if codex_log.is_codex_record(record):
                    self.codex = codex_log.Reader()
                self.readable = self.codex is not None or (
                    isinstance(record, dict) and record.get("type") in CLAUDE_TYPES)
            if self.readable and isinstance(record, dict):
                new.extend(self._codex(record) if self.codex is not None else self._record(record))
        if self.codex is not None:
            self.finished = self.codex.finished
            # An activity carried from an earlier attempt stands until this log shows a later one.
            if self.codex.activity is not None and (self.activity is None or self.codex.activity > self.activity):
                self.activity = self.codex.activity
        return new

    def _codex(self, record: dict) -> list[Step]:
        # Its command goes with it, so a check it runs is read as one; Codex's log names no command timeout.
        new = [Step(step.tool, _one_line(step.what), False, step.at, step.identity, step.command)
               for step in self.codex.feed(record)]
        self.steps.extend(new)
        return new

    def _record(self, record: dict) -> list[Step]:
        kind = record.get("type")
        if kind not in ("assistant", "user"):
            return []  # Heartbeats and system records keep the file fresh while nothing begins or ends.
        at = _moment(record.get("timestamp"))
        if at is not None and (self.activity is None or at > self.activity):
            self.activity = at
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        blocks = [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []
        if kind == "user":
            self.finished.update(block.get("tool_use_id") for block in blocks
                                 if block.get("type") == "tool_result" and isinstance(block.get("tool_use_id"), str))
            return []
        new = []
        for block in blocks:
            if block.get("type") != "tool_use":
                continue
            identity = block.get("id") if isinstance(block.get("id"), str) else None
            # Counted by its id, so a record written twice is one step and the count matches the log's ids.
            if identity is not None and identity in self.seen:
                continue
            if identity is not None:
                self.seen.add(identity)
            tool, tool_input = str(block.get("name") or "tool"), block.get("input")
            shell = tool in SHELL_TOOLS and isinstance(tool_input, dict)
            command = tool_input.get("command") if shell and isinstance(tool_input.get("command"), str) else None
            timeout = _number(tool_input.get("timeout")) if shell else None
            step = Step(tool, _what(tool_input), record.get("parent_tool_use_id") is not None, at, identity,
                        command, timeout)
            self.steps.append(step)
            new.append(step)
        return new


class Launch:
    """One launched builder's pointer, request and run record: the run record read whole on every read, the
    request once, since the launcher writes it once."""

    def __init__(self, pointer: dict):
        self.pointer = pointer
        self.request: dict | None = None
        self.run: dict = {}
        self.run_written: datetime | None = None
        self.log: Log | None = None

    def read_request(self) -> None:
        if self.request is None:
            value = json.loads(Path(self.pointer["request"]).read_bytes())
            if not isinstance(value, dict):
                raise ValueError("the request record is not an object")
            self.request = value

    def read_run(self) -> None:
        """The run record as it stands; a launch whose launcher hasn't written it yet reads as empty."""
        path = Path(self.pointer["run"])
        try:
            value = json.loads(path.read_bytes())
            written = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        except FileNotFoundError:
            value, written = {}, None
        if not isinstance(value, dict):
            raise ValueError("the run record is not an object")
        self.run, self.run_written = value, written
        attempts = value.get("attempts")
        attempt = attempts[-1] if isinstance(attempts, list) and attempts and isinstance(attempts[-1], dict) else {}
        path = attempt.get("stdout")
        if path and (self.log is None or self.log.path != Path(path)):
            # A new attempt writes a new log; its steps are read from its start, and the builder was last active
            # when an attempt before it was, not when the launch began. A first read of a retried launch reads the
            # earlier logs back to the latest that shows activity, so a fresh read and a long wait agree.
            previous = self.log
            self.log = Log(path, attempt.get("source_format"))
            if previous is None:
                for earlier in reversed(attempts[:-1]):
                    if not isinstance(earlier, dict) or not earlier.get("stdout"):
                        continue
                    previous = Log(earlier["stdout"], earlier.get("source_format"))
                    try:
                        previous.read()
                    except OSError:
                        pass
                    if previous.activity is not None:
                        break
            if previous is not None:
                self.log.activity = previous.activity

    @property
    def started(self) -> datetime | None:
        return _moment(self.run.get("launched_at")) or _moment((self.request or {}).get("launched_at"))

    @property
    def lease(self) -> dict | None:
        """The launch's lease, or None for one from before the lease, which keeps its fixed limit."""
        return lease.of(self.request)

    @property
    def limit(self) -> float | None:
        if self.lease is not None:
            return None  # A leased builder has no fixed limit: its lease is renewed while it is healthy.
        # The launch's own limit first: a resume carries the first launch's handoff block, whose limit isn't its own.
        request = self.request or {}
        handoff = request.get("handoff") if isinstance(request.get("handoff"), dict) else {}
        return _number(request.get("caller_limit_seconds")) or _number(handoff.get("timeout_seconds"))

    @property
    def builder_started(self) -> datetime | None:
        """When the builder itself started, which can be minutes after the launch while its launcher prepares.

        A lease records its start directly. Otherwise the launcher counts its elapsed checkpoint from that start,
        so the record's write time less that count is the start, held between the launch and its preflight cap.
        """
        held = self.run.get("lease")
        started = _moment(held.get("started_at")) if self.lease is not None and isinstance(held, dict) else None
        if started is not None:
            return started
        launched = self.started
        elapsed = _number(self.run.get("elapsed_checkpoint_seconds"))
        if launched is None or elapsed is None or self.run_written is None:
            return launched
        cap = (self.request or {}).get("preflight_cap")
        cap = _number(cap.get("seconds")) if isinstance(cap, dict) else None
        latest = launched + timedelta(seconds=cap or lifecycle.PREFLIGHT_CAP_SECONDS)
        return min(max(self.run_written - timedelta(seconds=elapsed), launched), latest)

    @property
    def bound(self) -> datetime | None:
        """The builder's own start plus its limit plus the stage's cleanup reserve, after which the wait ends.

        The launcher stops its builder at that limit, counted from the builder's start, and completes the record
        within the reserve, so the wait ends no earlier than the builder and runs no later than its window.
        """
        start = self.builder_started
        if start is None or self.limit is None:
            return None
        return start + timedelta(seconds=self.limit + lifecycle.cleanup_reserve(self.limit))

    @property
    def completed(self) -> bool:
        return bool(self.run.get("completed_at"))

    def stopped(self) -> bool:
        # A run record not yet written names no launcher, and with none the launch would read as stopped at once;
        # the pointer names it from the launch's start.
        state = dict(self.run)
        state.setdefault("launcher_process", self.pointer.get("launcher_process"))
        return lifecycle.liveness(state) == "stopped"


def reading(launch: Launch, now: datetime) -> dict[str, object]:
    """The facts the wait's status line and the "with builder" decision both show, from one read of the records.

    Running time shares the start used for the limit and check-in schedule. Quiet counts from the log's latest
    assistant or user record, when the builder last began or finished a step or wrote a reply (for a Codex
    builder, also when its reviewer judged a step), never the log's last write, which heartbeats keep fresh.
    """
    end = _moment(launch.run.get("completed_at")) or now
    started = launch.builder_started
    log = launch.log
    last = log.steps[-1] if log and log.steps else None
    # Without logged activity, quiet includes the time the holder spent waiting through setup.
    since = (log.activity if log and log.activity else None) or launch.started
    running_step = None
    if last is not None and _unfinished(log, last) and last.at is not None and not launch.completed:
        running_step = max(0, int((end - last.at).total_seconds()))
    readable = None if log is None else log.readable
    leased = launch.lease
    held = launch.run.get("lease") if isinstance(launch.run.get("lease"), dict) else {}
    return {
        "started_at": started.isoformat() if started else None,
        "running_seconds": max(0, int((end - started).total_seconds())) if started else None,
        "limit_seconds": launch.limit,
        **({"lease_seconds": leased["seconds"], "renewals": held.get("renewals", 0),
            "awake_seconds_run": held.get("awake_seconds_run"),
            # Read from the launcher's last checkpoint; before its first, the whole lease is left.
            "awake_seconds_left": held.get("awake_seconds_left", leased["seconds"])} if leased else {}),
        "quiet_seconds": max(0, int((end - since).total_seconds())) if since else None,
        # A launch with no log yet has taken no step; only a log in another form has steps that can't be read.
        "steps": 0 if log is None else len(log.steps) if readable is not False else None,
        "last_step": last.text() if last is not None else None,
        "last_step_running_seconds": running_step,
    }


def _flag(pattern: re.Pattern, invocation: str) -> float | None:
    """The flag's last value in the invocation, as the entrance's argument parser keeps the last."""
    found = pattern.findall(invocation)
    try:
        return _number(float(found[-1])) if found else None
    except ValueError:
        return None


def check_of(command: str | None) -> dict | None:
    found = CHECK.search(command or "")
    if found is None:
        return None
    rest = command[found.end():]
    end = INVOCATION_END.search(rest)
    invocation = rest[:end.start()] if end else rest
    limit = _flag(CHECK_LIMIT, invocation) or lifecycle.DEFAULT_STAGE_TIMEOUT_SECONDS
    cap = _flag(CHECK_CAP, invocation) or lifecycle.PREFLIGHT_CAP_SECONDS
    return {"stage": found.group(1), "limit_seconds": limit,
            "latest_return_seconds": cap + limit + lifecycle.cleanup_reserve(limit)}


def _unfinished(log: Log, step: Step) -> bool:
    return step.identity is not None and step.identity not in log.finished


def running(launch: Launch, now: datetime) -> dict | None:
    log = launch.log
    last = next((step for step in reversed(log.steps) if not step.helper), None) if log else None
    # A stopped builder's step isn't running, whatever its log last said.
    if last is None or last.at is None or not _unfinished(log, last) or launch.completed or launch.stopped():
        return None
    held = launch.run.get("lease") if isinstance(launch.run.get("lease"), dict) else {}
    awake, started = _number(held.get("awake_seconds_run")), launch.builder_started
    # Understated, never overstated, so a sleep never makes a working step stuck.
    standby = max(0.0, (now - started).total_seconds() - awake) if awake is not None and started else 0.0

    def ran(step: Step) -> dict:
        wall = max(0, int((now - step.at).total_seconds()))
        return {"running_seconds": wall, "awake_running_seconds": max(0, int(wall - standby))}
    given = last.timeout_ms / 1000 if last.timeout_ms is not None else None
    value = {"step": last.text(), **ran(last), "timeout_seconds": given, "check": None}
    check = check_of(last.command)
    if check is not None:
        value["check"] = {**check, **ran(last)}
    else:
        # The builder waits on one step at a time, so a helper's running check begun inside it is what it waits on.
        helped = next((step for step in reversed(log.steps) if step.helper and step.at is not None
                       and step.at >= last.at and _unfinished(log, step) and check_of(step.command)), None)
        if helped is not None:
            value["check"] = {**check_of(helped.command), **ran(helped), "helper": True}
    if last.tool in SHELL_TOOLS and given is None:
        value["timeout_seconds"], value["timeout_default"] = DEFAULT_COMMAND_SECONDS, True
    return value


def read_once(pointer: dict, now: datetime | None = None) -> dict[str, object]:
    """``reading`` of a live launch from one read of its records, or ``reading_error`` saying what couldn't be read."""
    launch = Launch(pointer)
    try:
        launch.read_request()
        launch.read_run()
        if launch.log is not None:
            launch.log.read()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"reading_error": f"{exc}"}
    return reading(launch, now or datetime.now(timezone.utc))


def reviewer_line(launch: Launch) -> str | None:
    """The check-in's line on Codex's own reviewer, its approvals and declines since the launch began; None for a
    builder whose log isn't Codex's, which has no such reviewer.

    The launch's current log is the one already read; an earlier attempt's Codex log is read whole here, since a
    retry starts a new log and its reviewer decisions still count. Design: lib/DESIGN.md#a-codex-builder
    """
    log = launch.log
    if log is None or log.codex is None:
        return None
    attempts = launch.run.get("attempts") if isinstance(launch.run.get("attempts"), list) else []
    every = codex_log.Reader()
    for attempt in attempts:
        if (isinstance(attempt, dict) and attempt.get("stdout") and Path(attempt["stdout"]) != log.path
                and attempt.get("source_format") == codex_log.FORM):
            try:
                every.reviews.extend(codex_log.read(Path(attempt["stdout"]).read_bytes()).reviews)
            except OSError:
                pass  # A log since removed has no decisions left to count.
    every.reviews.extend(log.codex.reviews)
    return codex_log.review_summary(every)


def _span(seconds) -> str:
    minutes = int(seconds) // 60
    return f"{minutes // 60}h{minutes % 60:02d}m" if minutes >= 60 else f"{minutes}m"


_lease_span = lease.span


def status_line(work: str, values: dict, *, step_cut_off: bool = False) -> str:
    running = "running " + (_span(values["running_seconds"]) if values["running_seconds"] is not None else "for an "
                            "unread time")
    if values.get("lease_seconds"):
        renewals = values.get("renewals") or 0
        left = values.get("awake_seconds_left")
        limit = (f" wall under a {_lease_span(values['lease_seconds'])} awake-time lease, renewed {renewals} time"
                 + ("" if renewals == 1 else "s") + (f", {_lease_span(left)} awake left" if left is not None else ""))
    else:
        limit = f" of {_span(values['limit_seconds'])}" if values["limit_seconds"] else " of an unread limit"
    quiet = f"quiet {_span(values['quiet_seconds'])}" if values["quiet_seconds"] is not None else "quiet unread"
    steps = ("steps unreadable" if values["steps"] is None else
             f"{values['steps']} step" + ("" if values["steps"] == 1 else "s"))
    line = f"builder for {work}: {running}{limit}, {quiet}, {steps}"
    if values["last_step"]:
        line += f"; last: {values['last_step']}"
        if step_cut_off:
            line += " (cut off)"
        elif values["last_step_running_seconds"] is not None:
            line += f" (running {_span(values['last_step_running_seconds'])})"
    return line


class Waiter:
    """The wait's loop over one launch: steps as they come, a status line every ``STATUS_SECONDS``, and one end line.

    CHECK_INS is the change's check-in record, whose latest check-in for this launch sets the next one a leased
    wait ends at; NEXT names the commands its end lines give, as {"check-in": ..., "decision": ...}.
    """

    def __init__(self, work: str, launch: Launch, *, out, clock, sleep, check_ins=None, next_commands=None):
        self.work, self.launch, self.out, self.clock, self.sleep = work, launch, out, clock, sleep
        self.check_ins = check_ins
        self.next = next_commands or {}
        self.failing: dict[str, list] = {}
        self.form_said = False
        self.earlier_steps_shown = False

    def say(self, text: str) -> None:
        self.out.write(f"{self.clock().astimezone().strftime('%H:%M:%S')} {text}\n")
        self.out.flush()

    def _try(self, name: str, path, action) -> bool:
        """Run one read; a failure is said once it has lasted ``UNREADABLE_SECONDS``, and again only after a success."""
        try:
            action()
        except (OSError, ValueError, KeyError, TypeError) as exc:
            since = self.failing.setdefault(name, [self.clock(), False])
            if not since[1] and (self.clock() - since[0]).total_seconds() >= UNREADABLE_SECONDS:
                since[1] = True
                self.say(f"can't read the {name} {path}: {exc}; still trying")
            return False
        self.failing.pop(name, None)
        return True

    def _steps(self, log: Log | None = None) -> None:
        log = log or self.launch.log
        if log is None:
            return
        before = len(log.steps)
        if not self._try("builder log", log.path, log.read):
            return
        if log.readable is False and not self.form_said:
            self.form_said = True
            self.say("the builder's log isn't in Claude's stream form, so its steps can't be read; status lines only")
        if not self.earlier_steps_shown:
            # A log the wait couldn't read at its start opens as a start would, rather than replaying every step.
            self.earlier_steps_shown = True
            for step in log.steps[-EARLIER_STEPS:]:
                self.say(f"earlier step: {step.text()}")
            return
        for step in log.steps[before:]:
            self.say(f"{'helper step' if step.helper else 'step'}: {step.text()}")

    def _status(self) -> None:
        self.say(status_line(self.work, reading(self.launch, self.clock())))

    def _ended(self, text: str, then: str = "decision", *, builder_ended: bool = False) -> int:
        self._steps()
        log = self.launch.log
        # The wait can end while the builder runs on, and a failed final log read may hide a step's result.
        step_cut_off = bool(builder_ended and "builder log" not in self.failing
                            and log and log.steps and _unfinished(log, log.steps[-1]))
        status = status_line(self.work, reading(self.launch, self.clock()), step_cut_off=step_cut_off)
        command = self.next.get(then)
        follow = ((f"; run {command}" if then == "check-in" else f"; read the decision once: {command}")
                  if command else "")
        self.say(f"{text}; {status}{follow}")
        return 0

    def check_in_due(self) -> datetime | None:
        """The next scheduled check-in of a leased launch, from its builder's start and its latest check-in."""
        lease_value, start = self.launch.lease, self.launch.builder_started
        if lease_value is None or start is None:
            return None
        latest = (lease.latest_check_in(self.check_ins, self.launch.pointer.get("dispatch_id"))
                  if self.check_ins is not None else None)
        return lease.next_check_in(start, lease_value["check_in_seconds"], latest)

    def run(self) -> int:
        launch = self.launch
        self._try("request record", launch.pointer.get("request"), launch.read_request)
        self._try("run record", launch.pointer.get("run"), launch.read_run)
        log = launch.log
        self.earlier_steps_shown = log is not None and self._try("builder log", log.path, log.read)
        if self.earlier_steps_shown and log.readable is False:
            self.form_said = True
            self.say("the builder's log isn't in Claude's stream form, so its steps can't be read; "
                     "status lines only")
        self._status()
        for step in (log.steps[-EARLIER_STEPS:] if self.earlier_steps_shown else []):
            self.say(f"earlier step: {step.text()}")
        next_status = self.clock() + timedelta(seconds=STATUS_SECONDS)
        while True:
            if launch.request is None:
                self._try("request record", launch.pointer.get("request"), launch.read_request)
            had_log = launch.log
            self._try("run record", launch.pointer.get("run"), launch.read_run)
            if launch.log is not had_log and had_log is not None:
                # A step can land in the old log after the last poll and before the switch, so its unread tail
                # is shown first, and its activity stands until the new log shows any.
                self._steps(had_log)
                launch.log.activity = max(filter(None, (launch.log.activity, had_log.activity)), default=None)
                self.say("the builder started a new attempt; its steps follow from the new log")
            if launch.completed:
                return self._ended(self._outcome(), builder_ended=True)
            if launch.stopped():
                # The launcher may have completed the record as it exited; read it once more before saying it didn't.
                self._try("run record", launch.pointer.get("run"), launch.read_run)
                if launch.completed:
                    return self._ended(self._outcome(), builder_ended=True)
                return self._ended("the builder's launch ended without completing its record", builder_ended=True)
            now = self.clock()
            bound = launch.bound
            if bound is not None and now >= bound:
                return self._ended(f"the builder's limit has passed: {_span(launch.limit)} and the "
                                   f"{lifecycle.cleanup_reserve(launch.limit):g}-second reserve since it started; "
                                   "the wait ends without stopping it")
            due = self.check_in_due()
            if due is not None and now >= due:
                return self._ended(f"a check-in is due: its schedule named {due.astimezone().strftime('%H:%M:%S')} "
                                   "local time; "
                                   "the wait ends and the builder runs on", "check-in")
            if due is not None:
                bound = due if bound is None else min(bound, due)
            self._steps()
            if self.clock() >= next_status:
                self._status()
                next_status = self.clock() + timedelta(seconds=STATUS_SECONDS)
            pause = POLL_SECONDS
            if bound is not None:
                # A sleep past the bound would keep the wait running after the builder's limit and reserve.
                pause = min(pause, max(0.0, (bound - self.clock()).total_seconds()))
            self.sleep(pause)

    def _outcome(self) -> str:
        run = self.launch.run
        cause = f", {run['interruption_cause']}" if run.get("interruption_cause") else ""
        return (f"the builder's run ended: {run.get('lifecycle') or 'completed'}, "
                f"{run.get('outcome') or 'no outcome recorded'}{cause} ({OUTCOME_NOTE})")


def _launched(store: Path, work: str, instalment: str | None) -> tuple[list[dict], list[dict]]:
    """This work's live launched builders and live hand-started records, scoped by instalment when one is named."""
    found = [pointer for pointer in launch_tree.live_launches(store)
             if str(pointer.get("work", "")).lower() == work.lower()]
    if instalment is not None:
        found = [pointer for pointer in found if launch_instalment(pointer) == instalment]
    return ([pointer for pointer in found if pointer.get("hand") is not True],
            [pointer for pointer in found if pointer.get("hand") is True])


def _last_ended(store: Path, work: str, instalment: str | None = None) -> str | None:
    """How this work's latest builder launch ended, of the instalment named where one is; one that died leaves its
    record open, and is named as such."""
    bundles = lifecycle.launch_bundles(store, work, {"stretch"})
    if instalment is not None:
        bundles = [bundle for bundle in bundles if (bundle[2].get("instalment") or (
            bundle[2].get("handoff") if isinstance(bundle[2].get("handoff"), dict) else {}).get("instalment"))
            == instalment]
    if not bundles:
        return None
    _order, _path, request, run = bundles[-1]
    if not run.get("completed_at"):
        return f"its latest builder launch, {request.get('dispatch_id')}, ended without completing its record"
    cause = f", {run['interruption_cause']}" if run.get("interruption_cause") else ""
    return (f"its latest builder launch, {request.get('dispatch_id')}, ended at {run['completed_at']}: "
            f"{run.get('lifecycle') or 'completed'}, {run.get('outcome') or 'no outcome recorded'}{cause} "
            f"({OUTCOME_NOTE})")


def wait(store, repo: str, issue: int, *, instalment: str | None = None, out=None, clock=None, sleep=None,
         holder_root=None, plugin_root=None, check_ins=None) -> int:
    """Watch this work's launched builder until it ends, a leased one's check-in falls due, or a pre-lease one's
    limit passes; one line and exit 0 when none runs.

    Exits nonzero only when the record store can't be opened, or several launched builders of this work
    run and no instalment names one. HOLDER_ROOT and PLUGIN_ROOT compose the commands its end lines name, and
    CHECK_INS is the change's check-in record, its own by default.
    """
    out = out or sys.stdout
    clock = clock or (lambda: datetime.now(timezone.utc))
    sleep = sleep or time.sleep
    work = f"{repo}#{issue}"
    store = Path(store)

    def say(text):
        out.write(f"{clock().astimezone().strftime('%H:%M:%S')} {text}\n")
        out.flush()

    directory = launch_tree.pointer_directory(store)
    try:
        if store.exists():
            if not store.is_dir():
                raise NotADirectoryError(f"{store} is not a directory")
            if directory.exists():
                os.listdir(directory)
    except OSError as exc:
        say(f"can't open the record store {store}: {exc}")
        return 1
    # A launcher rewrites its run record by replace, and a listing that meets one skips the launch as unreadable,
    # so the launches are read again before the wait says none runs.
    for attempt in range(LISTING_TRIES):
        launched, hand = _launched(store, work, instalment)
        if launched or hand or attempt == LISTING_TRIES - 1:
            break
        sleep(LISTING_PAUSE_SECONDS)
    if len(launched) > 1:
        say(f"{len(launched)} launched builders of {work} are running ("
            + ", ".join(pointer["dispatch_id"] for pointer in launched) + "); name one with --instalment")
        return 2
    if launched:
        named = {}
        if holder_root is not None:
            plugin = plugin_root or Path(__file__).resolve().parent.parent
            chosen = launch_instalment(launched[0])
            named = {"check-in": wait_command(repo, issue, holder_root, plugin, chosen, "check-in"),
                     "decision": wait_command(repo, issue, holder_root, plugin, chosen, "")}
        return Waiter(work, Launch(launched[0]), out=out, clock=clock, sleep=sleep,
                      check_ins=check_ins if check_ins is not None else lease.check_in_record(repo, issue),
                      next_commands=named).run()
    if hand:
        say(f"the builder of {work} was started by hand and isn't watched: the owner started that session and "
            "sees it there")
        return 0
    ended = _last_ended(store, work, instalment)
    # Its builder has ended, so the holder's next step is the one the decision names, as at any wait's end.
    plugin = plugin_root or Path(__file__).resolve().parent.parent
    decision = (f"; read the decision once: {wait_command(repo, issue, holder_root, plugin, instalment, '')}"
                if holder_root is not None and ended else "")
    say(f"no launched builder of {work} is running" + (f"; {ended}" if ended else "") + decision)
    return 0


def launch_instalment(pointer: dict) -> str | None:
    """The instalment a launch's request names, or its handoff block, so its wait command watches that launch."""
    try:
        request = json.loads(Path(pointer["request"]).read_bytes())
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not isinstance(request, dict):
        return None
    handoff = request.get("handoff") if isinstance(request.get("handoff"), dict) else {}
    return request.get("instalment") or handoff.get("instalment")
