"""A builder-route builder's lease: the file its holder renews, the launcher's follower of it, and the check-in record.

A launched builder runs under a lease its launcher enforces, counted in awake time; its holder checks in on a
wall-clock schedule and renews the lease while the builder is healthy, so a builder that is making progress is never stopped by a timer, and one nobody is checking on stops within one lease.
The lease's figures are the request record's own, written by the entrance, so a fixture writes a short lease
the way the entrance writes a long one and an adopter has no setting to turn.
Design: lib/DESIGN.md#the-builder-route
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import tempfile
import time

import awake_clock

SCHEMA = 1
# The lease outlasts one missed check-in, so a healthy builder runs on; the interval sits inside the time the
# holder's conversation stays cached, so a check-in reads it rather than rewriting it.
LEASE_SECONDS = 7200.0
CHECK_IN_SECONDS = 3000.0
# A leased builder's one command may run a day, set apart from the lease: the lease stops a builder nobody
# renews, and a check stops at its own limit, so a check longer than the lease can run to its end while a stuck
# command still ends within the day. Design: lib/DESIGN.md#the-builder-route
COMMAND_SECONDS = 86400.0
LEASE_FILE = "lease.json"
CHECK_IN_FILE = "check-ins.jsonl"
ACTIONS = ("renew", "hold", "end")
# The launcher's last write once its builder has stopped; a holder's write after it is refused, so nothing renews a
# builder that has already stopped while its record completes.
STOPPED = "stopped"
# A holder's write meets the launcher's read on Windows now and then; the replace is retried this long.
REPLACE_RETRY_SECONDS = 2.0


class LeaseError(ValueError):
    """A lease write refused, with its code."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def block(seconds: float = LEASE_SECONDS, check_in_seconds: float = CHECK_IN_SECONDS,
          command_seconds: float = COMMAND_SECONDS) -> dict:
    """The request record's lease: its length in awake time, the check-in interval in wall time, and the longest
    one command of its builder may run."""
    return {"schema": SCHEMA, "seconds": float(seconds), "check_in_seconds": float(check_in_seconds),
            "command_seconds": float(command_seconds)}


def _positive(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if math.isfinite(value) and value > 0 else None


def of(request: dict | None) -> dict | None:
    """The launch's lease as its request record carries it, or None for a launch from before the lease.

    A block written before the command figure was set apart from the lease reads with the lease's own length.
    """
    handoff = (request or {}).get("handoff")
    value = handoff.get("lease") if isinstance(handoff, dict) else None
    if not isinstance(value, dict) or value.get("schema") != SCHEMA:
        return None
    seconds, interval = _positive(value.get("seconds")), _positive(value.get("check_in_seconds"))
    if seconds is None or interval is None:
        return None
    command = _positive(value.get("command_seconds"))
    return {"schema": SCHEMA, "seconds": seconds, "check_in_seconds": interval,
            "command_seconds": seconds if command is None else command}


def path_for(request_path) -> Path:
    """The lease file sits in the stretch's own bundle, beside its request record, and dies with its records."""
    return Path(request_path).parent / LEASE_FILE


def read(path) -> dict | None:
    try:
        value = json.loads(Path(path).read_bytes())
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) and isinstance(value.get("sequence"), int) else None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _replace(path: Path, value: dict) -> None:
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".lease-", delete=False) as stream:
        staged = Path(stream.name)
        stream.write((json.dumps(value, ensure_ascii=True) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    end = time.monotonic() + REPLACE_RETRY_SECONDS
    while True:
        try:
            os.replace(staged, path)
            return
        except PermissionError:
            if time.monotonic() >= end:
                staged.unlink(missing_ok=True)
                raise
            time.sleep(0.05)


def start(path) -> None:
    """The launcher's first write, made only where no write stands, so it never undoes a holder's."""
    path = Path(path)
    try:
        descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return
    with os.fdopen(descriptor, "wb") as stream:
        stream.write((json.dumps({"schema_version": SCHEMA, "sequence": 0, "at": _now(), "holder_session": None,
                                  "action": "start", "reason": None}, ensure_ascii=True) + "\n").encode("utf-8"))


def write(path, action: str, reason: str, holder_session: str | None) -> dict:
    """The holder's renewal, hold or end, numbered after the write it replaces."""
    if action not in ACTIONS:
        raise LeaseError("unknown-lease-action", f"lease {action}: the actions are {', '.join(ACTIONS)}")
    path = Path(path)
    current = read(path)
    if current is not None and current.get("action") in (STOPPED, "end"):
        raise LeaseError("builder-stopped", "the builder has stopped" + (
            ": its holder ended its lease" if current["action"] == "end" else f": {current.get('reason')}"))
    entry = {"schema_version": SCHEMA, "sequence": (current["sequence"] if current else 0) + 1, "at": _now(),
             "holder_session": holder_session, "action": action, "reason": reason}
    _replace(path, entry)
    return entry


def close(path, reason: str) -> None:
    """The launcher's terminal write, made as soon as its builder's process has ended, before its record completes."""
    path = Path(path)
    current = read(path)
    if current is not None and current.get("action") == STOPPED:
        return
    _replace(path, {"schema_version": SCHEMA, "sequence": (current["sequence"] if current else 0) + 1, "at": _now(),
                    "holder_session": None, "action": STOPPED, "reason": reason})


class Follower:
    """The launcher's follower of its lease file, asked by `run_process` every quarter second.

    It moves the builder's stop to the last renewal (or the start) plus the lease, in awake time, converted to a
    monotonic deadline at each tick, so a standby that moves the monotonic clock but not the awake one is undone
    at the first tick after it and before any stop. It moves the launcher's own deadline with it, so the
    launcher's cleanup after a long run still has its reserve.
    """

    def __init__(self, path, seconds: float, deadline, *, awake=None, monotonic=None):
        self.path, self.seconds, self.deadline = Path(path), float(seconds), deadline
        self.awake = awake or awake_clock.awake_seconds
        self.monotonic = monotonic or time.monotonic
        self.clock = awake_clock.SOURCE if awake is None else "injected"
        self.seen: bytes | None = None
        self.sequence = 0
        self.started: float | None = None
        self.started_at: str | None = None
        self.base: float | None = None
        self.renewals = self.holds = 0
        self.last_renewal_at: str | None = None
        self.ended: str | None = None
        self.left = self.seconds

    def begin(self) -> None:
        """At the builder's start: its awake reading. The file is this launch's own, so a holder's write made
        before the start, an end above all, is acted on at the first tick."""
        if self.started is not None:
            return  # A later attempt of the same launch runs under the same lease.
        start(self.path)
        self.started = self.base = self.awake()
        self.started_at = _now()

    def _read(self) -> None:
        try:
            content = self.path.read_bytes()
        except OSError:
            return
        # Compared by content: two writes within the clock's resolution keep one time.
        if content == self.seen:
            return
        self.seen = content
        try:
            entry = json.loads(content)
        except ValueError:
            return
        if not isinstance(entry, dict) or not isinstance(entry.get("sequence"), int):
            return
        if entry["sequence"] <= self.sequence:
            return
        self.sequence = entry["sequence"]
        action = entry.get("action")
        if action == "renew" and self.ended is None:
            self.base = self.awake()
            self.renewals += 1
            self.last_renewal_at = entry.get("at")
        elif action == "hold":
            self.holds += 1
        elif action == "end":
            self.ended = str(entry.get("reason") or "")

    def tick(self):
        if self.started is None:
            self.begin()
        self._read()
        now = self.monotonic()
        self.left = self.base + self.seconds - self.awake()
        stop = now if self.ended is not None else now + max(0.0, self.left)
        self.deadline.end = stop + self.deadline.reserve
        return stop, self.deadline.cleanup_end

    @property
    def cause(self) -> str:
        return "lease-ended" if self.ended is not None else "lease-lapsed"

    def record(self) -> dict:
        """The run record's lease block, rewritten with the record's own checkpoints."""
        value = {"seconds": self.seconds, "started_at": self.started_at, "renewals": self.renewals, "holds": self.holds,
                 "awake_seconds_run": round(self.awake() - self.started, 3) if self.started is not None else 0.0,
                 "awake_seconds_left": round(max(0.0, self.left), 3), "last_renewal_at": self.last_renewal_at,
                 "awake_clock": self.clock}
        if self.ended is not None:
            value["ended_reason"] = self.ended
        return value


def span(seconds) -> str:
    """A lease figure as the wait and the check-in both print it, with seconds where a fixture's short lease
    would otherwise round its time left away."""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 600:
        return f"{seconds // 60}m{seconds % 60:02d}s"
    minutes = seconds // 60
    return f"{minutes // 60}h{minutes % 60:02d}m" if minutes >= 60 else f"{minutes}m"


def change_root(repo: str, issue) -> Path:
    # Beside keep-warm's record, so a change's local records sit together.
    return Path.home() / ".tradecraft" / "changes" / Path(repo) / str(issue)


def check_in_record(repo: str, issue) -> Path:
    return change_root(repo, issue) / CHECK_IN_FILE


def append(path, row: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("ab") as stream:
        stream.write((json.dumps(row, ensure_ascii=True, sort_keys=True) + "\n").encode("utf-8"))


def rows(path) -> list[dict]:
    """The check-in record's rows, in order; a line that can't be read is passed over, never guessed at."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return []
    found = []
    for line in data.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            found.append(row)
    return found


def moment(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def next_check_in(start: datetime, interval: float, latest: datetime | None) -> datetime:
    """The first scheduled check-in after the latest one made, counted in wall time from the builder's start.

    Neither a renewal nor a hold moves the schedule, so a wait restarted after either ends at the next one, and
    one restarted after a missed check-in ends at once.
    """
    after = latest if latest is not None and latest > start else start
    count = math.floor((after - start).total_seconds() / interval) + 1
    return start + timedelta(seconds=count * interval)


def latest_check_in(path, dispatch: str) -> datetime | None:
    times = [moment(row.get("at")) for row in rows(path) if row.get("kind") == "check-in"
             and row.get("dispatch") == dispatch]
    times = [value for value in times if value is not None]
    return max(times) if times else None
