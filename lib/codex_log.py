"""A launched Codex builder's log, read in the form its transport writes, `codex-app-server-v2`.

The launcher keeps the Codex app-server's whole output stream as the launch's log. This reads it as the practice's
readers need it: each step in order, with what it ran, when it began and whether it has ended; when the builder
last did anything; each decision of Codex's own reviewer with the step it judged; and the model, where the stream
names one. The wait, the check-in, the launch comparison and the readiness reading all read through it, so a Codex
builder reads alike to each of them. A record of a kind no reader needs is skipped, never a failure, because Codex
adds notices between releases.
Design: lib/DESIGN.md#a-codex-builder
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import shlex

FORM = "codex-app-server-v2"
# Items that are the builder speaking or thinking, not acting; every other item kind is a step.
NOT_STEPS = frozenset({"agentMessage", "reasoning", "userMessage", "plan"})
REVIEW_STARTED = "item/autoApprovalReview/started"
REVIEW_COMPLETED = "item/autoApprovalReview/completed"


def is_codex_record(record: object) -> bool:
    """Whether a log's first record is this form's: a JSON-RPC message, which carries a method or an id."""
    return isinstance(record, dict) and "type" not in record and ("method" in record or "id" in record)


def records(data: bytes) -> list[dict]:
    """Each whole line that is a JSON object; a line cut short or not an object is skipped."""
    found = []
    for line in data.split(b"\n"):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except (UnicodeError, ValueError):
            continue
        if isinstance(value, dict):
            found.append(value)
    return found


def _moment(record: dict) -> datetime | None:
    params = record.get("params") if isinstance(record.get("params"), dict) else {}
    value = record.get("emittedAtMs", params.get("emittedAtMs"))
    if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value / 1000, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def command_text(value) -> str | None:
    """A command as one string: Codex names it as a string or as its arguments."""
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(part, str) for part in value):
        return shlex.join(value)  # Quoted, so an argument holding a space stays one path to the comparison.
    return None


@dataclass
class Step:
    identity: str | None
    kind: str
    command: str | None
    cwd: str | None
    at: datetime | None
    ended: bool = False
    exit_code: int | None = None
    paths: list[str] = field(default_factory=list)

    @property
    def tool(self) -> str:
        return "Shell" if self.kind == "commandExecution" else self.kind

    @property
    def what(self) -> str:
        if self.command:
            lines = self.command.strip().splitlines()
            return (lines[0] + (" ..." if len(lines) > 1 else "")) if lines else ""
        return ", ".join(self.paths)

    def strings(self) -> list[str]:
        """What the step names, as the comparison reads a call's inputs."""
        return [text for text in (self.command, self.cwd, *self.paths) if text]

    def call(self) -> dict[str, object]:
        """The step in the shape the launch comparison reads a Claude run's tool call, with the folder it ran in,
        against which the comparison resolves the step's relative paths."""
        return {"id": self.identity, "name": self.tool, "agent": None, "strings": self.strings(), "cwd": self.cwd}


@dataclass
class Review:
    status: str | None
    risk: str | None
    at: datetime | None
    target: str | None
    command: str | None

    def record(self) -> dict[str, object]:
        # The first line names the step, as a step's own account does; the launch's log keeps the whole command.
        lines = (self.command or "").strip().splitlines()
        return {"status": self.status, "risk": self.risk, "at": self.at.isoformat() if self.at else None,
                "target": self.target, "command": lines[0] if lines else None}

    @property
    def what(self) -> str | None:
        """The command on one line, since a check-in's reviewer line is one line."""
        lines = (self.command or "").strip().splitlines()
        return (lines[0] + (" ..." if len(lines) > 1 else "")) if lines else None


class Reader:
    """The log read forward, one record at a time; ``feed`` returns the steps a record began."""

    def __init__(self):
        self.steps: list[Step] = []
        self.by_id: dict[str, Step] = {}
        self.reviews: list[Review] = []
        self.replies: list[str] = []
        self.activity: datetime | None = None
        self.model: str | None = None

    def _active(self, at: datetime | None) -> None:
        if at is not None and (self.activity is None or at > self.activity):
            self.activity = at

    def feed(self, record: dict) -> list[Step]:
        result = record.get("result") if isinstance(record.get("result"), dict) else None
        if result is not None and self.model is None:
            # The thread's start or resume answers with the model it runs, where this Codex names one.
            thread = result.get("thread") if isinstance(result.get("thread"), dict) else {}
            named = result.get("model") or thread.get("model")
            if isinstance(named, str) and named.strip():
                self.model = named
        method = record.get("method")
        params = record.get("params") if isinstance(record.get("params"), dict) else {}
        at = _moment(record)
        if method in ("item/started", "item/completed"):
            item = params.get("item") if isinstance(params.get("item"), dict) else {}
            kind = item.get("type")
            if not isinstance(kind, str):
                return []
            self._active(at)
            if kind == "agentMessage":
                if method == "item/completed" and isinstance(item.get("text"), str):
                    self.replies.append(item["text"])
                return []
            if kind in NOT_STEPS:
                return []
            identity = item.get("id") if isinstance(item.get("id"), str) else None
            step = self.by_id.get(identity) if identity is not None else None
            new = []
            if step is None:
                changes = item.get("changes") if isinstance(item.get("changes"), list) else []
                step = Step(identity, kind, command_text(item.get("command")),
                            item.get("cwd") if isinstance(item.get("cwd"), str) else None, at,
                            paths=[change["path"] for change in changes
                                   if isinstance(change, dict) and isinstance(change.get("path"), str)])
                self.steps.append(step)
                if identity is not None:
                    self.by_id[identity] = step
                new.append(step)
            if method == "item/completed":
                step.ended = True
                code = item.get("exitCode")
                step.exit_code = code if isinstance(code, int) and not isinstance(code, bool) else None
            return new
        if method in (REVIEW_STARTED, REVIEW_COMPLETED):
            self._active(at)
            review = params.get("review")
            if method == REVIEW_COMPLETED and isinstance(review, dict):
                # The spike saw these fields without their exact place or spelling, so each is read where a release
                # may put it; a field not found leaves the decision recorded without it.
                target = params.get("targetItemId") or review.get("targetItemId")
                target = target if isinstance(target, str) else None
                command = command_text(params.get("command") or review.get("command"))
                if command is None and target in self.by_id:
                    command = self.by_id[target].command
                risk = review.get("riskLevel") or review.get("risk_level") or review.get("risk")
                status = review.get("status")
                self.reviews.append(Review(status if isinstance(status, str) else None,
                                           risk if isinstance(risk, str) else None, at, target, command))
        return []

    @property
    def finished(self) -> set[str]:
        return {step.identity for step in self.steps if step.ended and step.identity is not None}

    def approvals(self) -> int:
        return sum(review.status == "approved" for review in self.reviews)

    def declines(self) -> list[Review]:
        return [review for review in self.reviews if review.status not in ("approved", None)]


def read(data: bytes) -> Reader:
    reader = Reader()
    for record in records(data):
        reader.feed(record)
    return reader


def calls(data: bytes) -> list[dict]:
    """The run's steps in the shape the launch comparison reads a Claude run's tool calls."""
    return [step.call() for step in read(data).steps]


def review_summary(reader: Reader) -> str:
    """One line for the check-in: the reviewer's approvals and declines since the launch began."""
    declines = reader.declines()
    line = f"Codex's reviewer approved {reader.approvals()} step" + ("" if reader.approvals() == 1 else "s")
    line += f" and declined {len(declines)}"
    if declines:
        line += ": " + "; ".join((review.what or review.target or "a step") for review in declines)
    return line
