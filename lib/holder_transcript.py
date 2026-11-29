"""Token-only Claude transcript snapshots, serialized holder close evidence, and a holder's acts over a window."""
from __future__ import annotations

from collections.abc import Collection
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import time
import uuid


TOKEN_CLASSES = frozenset({"input", "output", "cache_read", "cache_creation", "cache_write_5m", "cache_write_1h"})


class TranscriptError(RuntimeError):
    """Evidence or its durable close history cannot support an exact window."""


class _PublicationError(OSError):
    def __init__(self, reason, published):
        super().__init__(reason)
        self.published = published


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.utcoffset() is not None else None


def projects_directory(explicit=None):
    if explicit is not None:
        return Path(explicit).expanduser().resolve(), "--claude-projects"
    configured = os.environ.get("CLAUDE_CONFIG_DIR", "")
    if configured:
        return (Path(configured).expanduser() / "projects").resolve(), "CLAUDE_CONFIG_DIR"
    return (Path.home() / ".claude" / "projects").resolve(), "home"


def session_identity(explicit=None):
    value = explicit if explicit is not None else os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    # IDs are basenames, never path expressions. Native UUIDs and fixture IDs fit.
    if value in {".", ".."} or any(char in value for char in '/\\:\x00'):
        raise TranscriptError("Claude session identity is not a usable basename")
    return value


def default_state_root():
    return Path.home() / ".tradecraft" / "holder-sessions"


def _bytes(value):
    return (json.dumps(value, ensure_ascii=True, separators=(",", ":")) + "\n").encode("utf-8")


@contextmanager
def session_lock(directory, timeout=10):
    """An OS advisory lock is released even when its owner process dies."""
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "session.lock").open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"\0")
            stream.flush()
        deadline = time.monotonic() + timeout
        while True:
            try:
                stream.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as exc:
                if time.monotonic() >= deadline:
                    raise TranscriptError("holder session lock timed out; no close recorded") from exc
                time.sleep(0.05)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _publish(directory, entry):
    destination = directory / (entry["id"] + ".json")
    temporary = directory / (entry["id"] + ".tmp")
    published = False
    try:
        with temporary.open("xb") as stream:
            stream.write(_bytes(entry))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, destination)
        published = True
        if os.name != "nt":
            descriptor = os.open(directory, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
    except OSError as exc:
        raise _PublicationError(str(exc), published) from exc
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def _entries(directory, session=None):
    entries = []
    for path in sorted(directory.glob("*.json")):
        try:
            entry = json.loads(path.read_bytes())
        except (OSError, ValueError) as exc:
            raise TranscriptError(f"cannot read holder session journal: {path}: {exc}") from exc
        if (not isinstance(entry, dict) or entry.get("schema_version") != 1
                or entry.get("kind") not in {"close", "late-replies"}
                or entry.get("id") != path.stem
                or not isinstance(entry.get("row"), dict)
                or not isinstance(entry.get("destination"), str)
                or (session is not None and entry.get("session_id") != session)):
            raise TranscriptError(f"damaged or unsupported holder session journal: {path}")
        row = entry["row"]
        holder, dispatch = row.get("holder"), row.get("dispatch")
        if (not isinstance(holder, dict) or not isinstance(dispatch, dict)
                or holder.get("schema_version") != 1 or holder.get("session_id") != entry.get("session_id")
                or ledger_problem(holder) is not None or dispatch.get("id") != entry["id"]):
            raise TranscriptError(f"damaged holder journal row: {path}")
        entries.append(entry)
    return entries


def ledger_problem(holder):
    if (not isinstance(holder, dict) or holder.get("schema_version") != 1
            or holder.get("source_kind") not in {"transcript", "supplied"}
            or not isinstance(holder.get("window"), dict)
            or not isinstance(holder.get("replies"), list) or not isinstance(holder.get("gaps"), list)):
        return "holder transcript ledger has a damaged or unsupported shape"
    identities = set()
    for reply in holder["replies"]:
        if (not isinstance(reply, dict) or not isinstance(reply.get("id"), str) or not reply["id"]
                or reply["id"] in identities or timestamp(reply.get("timestamp")) is None
                or not isinstance(reply.get("model"), str) or not reply["model"]
                or not isinstance(reply.get("tokens"), dict)
                or not isinstance(reply.get("additional_native_classes"), dict)
                or not (reply.get("agent_id") is None or isinstance(reply.get("agent_id"), str))):
            return "holder transcript ledger has malformed or duplicate reply evidence"
        identities.add(reply["id"])
        counts = reply["tokens"]
        if (set(counts) != TOKEN_CLASSES
                or any(type(count) is not int or count < 0 for count in counts.values())
                or counts["cache_write_5m"] + counts["cache_write_1h"] != counts["cache_creation"]):
            return f"holder transcript ledger reply {reply['id']} has invalid duration/token populations"
    for gap in holder["gaps"]:
        if (not isinstance(gap, dict) or not isinstance(gap.get("source"), str)
                or not isinstance(gap.get("reason"), str)
                or (gap.get("reply_id") is not None and not isinstance(gap["reply_id"], str))
                or (gap.get("timestamp") is not None and timestamp(gap["timestamp"]) is None)):
            return "holder transcript ledger has malformed gap evidence"
    return None


def _history(entries):
    closes = {entry["id"]: entry for entry in entries if entry["kind"] == "close"}
    ordered = []
    previous = None
    while len(ordered) < len(closes):
        following = [entry for entry in closes.values()
                     if entry["row"].get("holder", {}).get("window", {}).get("previous_close_id") == previous]
        if len(following) != 1:
            raise TranscriptError("holder close history is damaged or branched; no boundary reset")
        entry = following[0]
        window = entry["row"].get("holder", {}).get("window", {})
        end = timestamp(window.get("closed_at"))
        start = timestamp(window.get("previous_close_at"))
        prior_end = timestamp(ordered[-1]["row"]["holder"]["window"]["closed_at"]) if ordered else None
        if (end is None or start != prior_end or (start is not None and end < start)
                or (window.get("previous_close_at") is not None and start is None)):
            raise TranscriptError("holder close history has invalid time boundaries")
        ordered.append(entry)
        previous = entry["id"]
    for entry in entries:
        if entry["kind"] == "late-replies" and entry.get("original_close_id") not in closes:
            raise TranscriptError("late-recording receipt has no committed original close")
    return ordered


def _counter(value, name):
    if type(value) is not int or value < 0:
        raise TranscriptError(f"{name} is not a nonnegative integer token count")
    return value


def _population(usage):
    names = {"input_tokens": "input", "output_tokens": "output",
             "cache_read_input_tokens": "cache_read", "cache_creation_input_tokens": "cache_creation"}
    counts = {target: _counter(usage.get(source), source) for source, target in names.items()}
    durations = usage.get("cache_creation")
    if counts["cache_creation"] == 0 and (durations is None or durations == {}):
        durations = {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": 0}
    if not isinstance(durations, dict):
        raise TranscriptError("positive cache writes have no duration breakdown")
    counts["cache_write_5m"] = _counter(durations.get("ephemeral_5m_input_tokens"), "five-minute cache writes")
    counts["cache_write_1h"] = _counter(durations.get("ephemeral_1h_input_tokens"), "one-hour cache writes")
    if counts["cache_write_5m"] + counts["cache_write_1h"] != counts["cache_creation"]:
        raise TranscriptError("cache write duration counts disagree with aggregate cache writes")
    ignored = {*names, "cache_creation", "iterations", "output_tokens_details",
               "input_tokens_details", "thinking_tokens", "service_tier", "inference_geo"}
    extras = {}
    for name, value in usage.items():
        if name in ignored or _money_name(name):
            continue
        if name == "server_tool_use" and value is None:
            continue
        if name == "server_tool_use" and not isinstance(value, dict):
            raise TranscriptError("server_tool_use billable counters are not an object")
        if isinstance(value, dict):
            positive = {}
            for key, count in value.items():
                if _money_name(key):
                    continue
                if key.endswith(("_tokens", "Tokens", "_requests")) or name == "server_tool_use":
                    _counter(count, f"{name}.{key}")
                if isinstance(count, (int, float)) and not isinstance(count, bool) and count > 0:
                    positive[key] = count
            if positive:
                extras[name] = positive
        else:
            if name.endswith(("_tokens", "Tokens", "_requests")):
                _counter(value, name)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
                extras[name] = value
    return counts, extras


def call_classes(usage):
    """One model call's native ``usage`` as token classes and extra counters."""
    return _population(usage)


def _money_name(name):
    return any(word in name.lower() for word in ("amount", "cost", "currency", "usd", "price"))


def _fingerprint(reply):
    return {key: reply[key] for key in ("model", "tokens", "additional_native_classes")}


def _transcript_paths(projects, session):
    """The session's one main transcript, then its subagent transcripts."""
    candidates = [directory / (session + ".jsonl") for directory in projects.iterdir()
                  if directory.is_dir() and (directory / (session + ".jsonl")).is_file()] if projects.exists() else []
    if len(candidates) != 1:
        raise TranscriptError(f"holder transcript {'not found' if not candidates else 'ambiguous'}: {projects}/*/{session}.jsonl")
    main = candidates[0].resolve()
    children = main.parent / session / "subagents"
    return [main, *sorted(children.glob("agent-*.jsonl"))]


def snapshot(projects, session):
    paths = _transcript_paths(projects, session)
    main = paths[0]
    replies = {}
    invalid_ids = set()
    gaps = []
    sources = []
    child_references = []
    for path in paths:
        agent = path.stem.removeprefix("agent-") if path != main else None
        try:
            data = path.read_bytes()
            data.decode("utf-8")
        except (OSError, UnicodeError) as exc:
            if path == main:
                raise TranscriptError(f"cannot read holder transcript: {path}: {exc}") from exc
            gaps.append({"source": str(path), "timestamp": None, "reason": f"cannot read subagent transcript: {exc}"})
            continue
        sources.append({"path": str(path), "size_bytes": len(data),
                        "sha256": hashlib.sha256(data).hexdigest(), "agent_id": agent})
        for number, line in enumerate(data.splitlines(), 1):
            if not line.strip():
                continue
            location = f"{path}:{number}"
            try:
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise TranscriptError("record is not a JSON object")
            except (ValueError, TranscriptError) as exc:
                gaps.append({"source": location, "timestamp": None, "reason": f"incomplete or malformed transcript record: {exc}"})
                continue
            when = timestamp(record.get("timestamp"))
            result = record.get("toolUseResult")
            if path == main and isinstance(result, dict) and isinstance(result.get("agentId"), str):
                child_references.append((result["agentId"], location, record.get("timestamp") if when else None))
            if record.get("type") == "system" and record.get("subtype") == "compact_boundary":
                gaps.append({"source": location, "timestamp": record.get("timestamp") if when else None,
                             "reason": "compaction request usage is not identifiable in this transcript"})
            if record.get("type") != "assistant":
                continue
            message = record.get("message")
            usage = message.get("usage") if isinstance(message, dict) else None
            if usage is None:
                # Interrupted assistant records cannot establish their consumption.
                gaps.append({"source": location, "timestamp": record.get("timestamp") if when else None,
                             "reason": "assistant record has no usage"})
                continue
            identity = message.get("id")
            try:
                if not isinstance(identity, str) or not identity.strip():
                    raise TranscriptError("usage-bearing reply has no message id")
                model = message.get("model")
                if not isinstance(model, str) or not model.strip():
                    raise TranscriptError("usage-bearing reply has no observed model")
                if when is None:
                    raise TranscriptError("usage-bearing reply has no timezone-aware timestamp")
                if record.get("sessionId") != session:
                    raise TranscriptError("usage-bearing reply has a different or missing parent session identity")
                if agent is not None and record.get("agentId") != agent:
                    raise TranscriptError("subagent file and native agent identity disagree")
                if not isinstance(usage, dict):
                    raise TranscriptError("reply usage is not an object")
                counts, extras = _population(usage)
                reply = {"id": identity, "timestamp": when.isoformat(), "model": model,
                         "tokens": counts, "additional_native_classes": extras,
                         "agent_id": agent, "sources": [location]}
                old = replies.get(identity)
                if old is not None:
                    if (_fingerprint(old) != _fingerprint(reply)
                            or (old["agent_id"] is not None and agent is not None and old["agent_id"] != agent)):
                        raise TranscriptError(f"conflicting usage/model/agent for message id {identity}")
                    old["timestamp"] = min(timestamp(old["timestamp"]), when).isoformat()
                    old["agent_id"] = old["agent_id"] or agent
                    old["sources"].append(location)
                else:
                    replies[identity] = reply
            except TranscriptError as exc:
                if isinstance(identity, str) and identity:
                    invalid_ids.add(identity)
                gaps.append({"source": location, "timestamp": record.get("timestamp") if when else None,
                             "reason": str(exc), "reply_id": identity if isinstance(identity, str) else None})
    for identity in invalid_ids:
        replies.pop(identity, None)
    observed_agents = {item["agent_id"] for item in sources if item["agent_id"] is not None}
    for agent, location, when in child_references:
        if agent not in observed_agents:
            gaps.append({"source": location, "timestamp": when,
                         "reason": f"referenced subagent {agent} has no readable transcript snapshot"})
    return main, list(replies.values()), gaps, sources


def aggregate(replies):
    models = {}
    for reply in replies:
        population = models.setdefault(reply["model"], {})
        for name, count in reply["tokens"].items():
            population[name] = population.get(name, 0) + count
    return {"models": models}


def additional_counts(replies):
    models = {}
    for reply in replies:
        if not reply["additional_native_classes"]:
            continue
        population = models.setdefault(reply["model"], {})
        for name, value in reply["additional_native_classes"].items():
            previous = population.get(name)
            if previous is not None and isinstance(previous, dict) != isinstance(value, dict):
                # Each reply retains the original count. Do not invent an
                # aggregate across incompatible vendor field shapes.
                population.setdefault("unresolved_populations", []).append({name: value})
                continue
            if isinstance(value, dict):
                nested = population.setdefault(name, {})
                for key, count in value.items():
                    nested[key] = nested.get(key, 0) + count
            else:
                population[name] = population.get(name, 0) + value
    return models


def _in_window(when, lower, upper):
    return when is not None and (lower is None or lower < when) and when <= upper


def _row(repo, issue, model, identity, session, root, root_source, destination, window,
         source, replies, gaps, sources, failure):
    return {
        "change": {"repository": repo, "issue": issue, "unknown_reason": None},
        "dispatch": {"id": identity, "requested_vendor": "claude", "actual_vendor": "claude",
                     "stage": "holder-close", "continuity": "fresh", "staffing_status": "qualified",
                     "launched_at": window["closed_at"], "completed_at": window["closed_at"]},
        "model": {"requested": model, "reported": sorted({reply["model"] for reply in replies}),
                  "reported_unknown_reason": failure},
        "tokens": None if failure else aggregate(replies), "tokens_unknown_reason": failure,
        "additional_native_classes": additional_counts(replies), "scope": "invocation",
        "source_field": "Claude transcript message.usage", "raw_source": str(source) if source else None,
        "runtime_version": None, "runtime_version_unknown_reason": "runtime version was not captured from transcript metadata",
        "holder": {"schema_version": 1, "source_kind": "transcript", "session_id": session,
                   "projects_root": str(root), "projects_root_source": root_source,
                   "destination": str(destination), "window": window, "attribution": "attributed by time",
                   "status": "unknown" if failure or (gaps and not replies) else "recorded",
                   "observed_empty": not failure and not gaps and not replies,
                   "replies": replies, "snapshots": sources, "gaps": gaps},
    }


def _materialize(destination, row):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("ab") as stream:
        # A separator lets a committed journal recover a preceding torn line.
        stream.write(b"\n" + _bytes(row))
        stream.flush()
        os.fsync(stream.fileno())


def _supplied_without_boundary(row, destination, session, requested_session, session_source, root, root_source, reason):
    """Keep caller evidence usable without pretending its boundary was registered."""
    row["holder"] = {
        "schema_version": 1, "source_kind": "supplied", "session_id": session,
        "requested_session_id": requested_session, "session_id_source": session_source,
        "projects_root": str(root), "projects_root_source": root_source,
        "destination": str(destination), "replies": [], "gaps": [],
        "attribution": "supplied counters; declared scope",
        "window": {"previous_close_id": None, "previous_close_at": None,
                   "closed_at": row["dispatch"]["completed_at"], "boundary_registered": False,
                   "boundary_unknown_reason": reason},
    }
    _materialize(destination, row)
    return row


def close(repo, issue, destination, *, model=None, session_id=None, projects=None,
          state_root=None, now=None, supplied_row=None, lock_timeout=10):
    root, root_source = projects_directory(projects)
    requested_session = session_id if session_id is not None else os.environ.get("CLAUDE_CODE_SESSION_ID")
    session_source = "--session-id" if session_id is not None else "CLAUDE_CODE_SESSION_ID"
    destination = Path(destination).resolve()
    try:
        session = session_identity(session_id)
        identity_error = None
    except TranscriptError as exc:
        session, identity_error = None, str(exc)
    state_root = Path(state_root) if state_root is not None else default_state_root()
    if session is None:
        if supplied_row is not None:
            return _supplied_without_boundary(supplied_row, destination, session, requested_session,
                                              session_source, root, root_source,
                                              identity_error or "Claude session identity is unavailable")
        captured = now or datetime.now(timezone.utc)
        window = {"previous_close_id": None, "previous_close_at": None, "closed_at": captured.isoformat(),
                  "lower_exclusive": True, "upper_inclusive": True, "boundary_registered": False}
        row = _row(repo, issue, model, "holder-close-" + uuid.uuid4().hex, None, root, root_source,
                   destination, window, None, [], [], [], identity_error or "Claude session identity is unavailable")
        row["holder"].update(requested_session_id=requested_session, session_id_source=session_source,
                              attempted_source=str(root))
        _materialize(destination, row)
        return row
    directory = state_root / hashlib.sha256(session.encode("utf-8")).hexdigest()
    with ExitStack() as locks:
        try:
            locks.enter_context(session_lock(directory, lock_timeout))
            entries = _entries(directory, session)
            history = _history(entries)
        except (OSError, TranscriptError) as exc:
            if supplied_row is None:
                raise
            return _supplied_without_boundary(supplied_row, destination, session, requested_session,
                                              session_source, root, root_source, str(exc))
        previous = history[-1] if history else None
        lower = timestamp(previous["row"]["holder"]["window"]["closed_at"]) if previous else None
        captured = now or datetime.now(timezone.utc)
        if captured.utcoffset() is None or (lower is not None and captured < lower):
            raise TranscriptError("close clock moved backward or lacks timezone; no close recorded")
        identity = "holder-close-" + uuid.uuid4().hex
        window = {"previous_close_id": previous["id"] if previous else None,
                  "previous_close_at": lower.isoformat() if lower else None, "closed_at": captured.isoformat(),
                  "lower_exclusive": True, "upper_inclusive": True, "boundary_registered": True}
        recovered = []
        if supplied_row is None:
            source, replies, gaps, sources, failure = None, [], [], [], None
            try:
                source, replies, gaps, sources = snapshot(root, session)
            except (OSError, TranscriptError) as exc:
                failure = str(exc)
            seen = {}
            origins = {}
            seen_gaps = set()
            for entry in entries:
                for reply in entry["row"].get("holder", {}).get("replies", []):
                    old = seen.get(reply["id"])
                    # A later child snapshot can establish the identity of a
                    # reply first observed in the main file. Journal filename
                    # order must not erase that corroborated identity.
                    seen[reply["id"]] = old if old is not None and old["agent_id"] else reply
                    origins[reply["id"]] = entry["id"] if entry["kind"] == "close" else entry["original_close_id"]
                for gap in entry["row"]["holder"].get("gaps", []):
                    seen_gaps.add(_gap_identity(gap))
            selected = []
            late = {}
            for reply in replies:
                when = timestamp(reply["timestamp"])
                if reply["id"] in seen:
                    old = seen[reply["id"]]
                    if (_fingerprint(reply) != _fingerprint(old)
                            or (old["agent_id"] and reply["agent_id"] and old["agent_id"] != reply["agent_id"])):
                        gaps.append({"source": reply["sources"][0], "timestamp": None,
                                     "reply_id": reply["id"],
                                     "reason": f"committed reply {reply['id']} now has conflicting usage or agent identity"})
                    elif timestamp(reply["timestamp"]) != timestamp(old["timestamp"]):
                        gaps.append({"source": reply["sources"][0], "timestamp": None,
                                     "reply_id": reply["id"],
                                     "reason": f"committed reply {reply['id']} now has an earlier attribution timestamp"})
                    elif old["agent_id"] is None and reply["agent_id"] is not None:
                        # Retain the existing charge once, with enough newly
                        # observed identity to reconsider dispatch coverage.
                        original_id = origins[reply["id"]]
                        late.setdefault(original_id, {"replies": [], "gaps": []})["replies"].append(reply)
                    continue
                if _in_window(when, lower, captured):
                    selected.append(reply)
                elif lower is not None and when <= lower:
                    original = next((entry for entry in history if _in_window(
                        when, timestamp(entry["row"]["holder"]["window"].get("previous_close_at")),
                        timestamp(entry["row"]["holder"]["window"]["closed_at"]))), None)
                    if original is not None and original["row"]["holder"]["source_kind"] == "transcript":
                        late.setdefault(original["id"], {"replies": [], "gaps": []})["replies"].append(reply)
            current_gaps = []
            for gap in gaps:
                if _gap_identity(gap) in seen_gaps:
                    continue
                when = timestamp(gap["timestamp"])
                # Contradictory evidence belongs to the close that retained the
                # reply, even when the replay was written in a later interval.
                original = next((entry for entry in history if entry["id"] == origins.get(gap.get("reply_id"))), None)
                if original is None and lower is not None and when is not None and when <= lower:
                    original = next((entry for entry in history if _in_window(
                        when, timestamp(entry["row"]["holder"]["window"].get("previous_close_at")),
                        timestamp(entry["row"]["holder"]["window"]["closed_at"]))), None)
                if original is not None and original["row"]["holder"]["source_kind"] == "transcript":
                    late.setdefault(original["id"], {"replies": [], "gaps": []})["gaps"].append(gap)
                elif when is None or _in_window(when, lower, captured):
                    current_gaps.append(gap)
            for original_id, recovered_evidence in late.items():
                original = next(entry for entry in history if entry["id"] == original_id)
                receipt_id = "late-replies-" + uuid.uuid4().hex
                original_change = original["row"]["change"]
                receipt_row = _row(original_change["repository"], original_change["issue"], model,
                                   receipt_id, session, root, root_source,
                                   Path(original["destination"]), original["row"]["holder"]["window"],
                                   source, recovered_evidence["replies"], recovered_evidence["gaps"], sources, None)
                receipt = {"schema_version": 1, "kind": "late-replies", "id": receipt_id,
                           "session_id": session, "original_close_id": original_id,
                           "observed_at": captured.isoformat(), "destination": original["destination"],
                           "row": receipt_row}
                locator = _publish(directory, receipt)
                recovered.append({"close_id": original_id, "receipt_id": receipt_id,
                                  "journal": str(locator), "destination": original["destination"]})
            gaps = current_gaps
            row = _row(repo, issue, model, identity, session, root, root_source, destination,
                       window, source, selected, gaps, sources, failure)
        else:
            row = supplied_row
            row["dispatch"].update(id=identity, launched_at=captured.isoformat(), completed_at=captured.isoformat())
            row["holder"] = {"schema_version": 1, "source_kind": "supplied", "session_id": session,
                             "projects_root": str(root), "projects_root_source": root_source,
                             "destination": str(destination), "window": window, "replies": [], "gaps": [],
                             "attribution": "supplied counters; declared scope"}
        row["holder"]["recovered_closes"] = recovered
        row["holder"].update(requested_session_id=requested_session, session_id_source=session_source,
                              attempted_source=str(root / "*" / (session + ".jsonl")))
        row["holder"]["journal"] = str(directory / (identity + ".json"))
        entry = {"schema_version": 1, "kind": "close", "id": identity, "session_id": session,
                 "destination": str(destination), "row": row}
        try:
            _publish(directory, entry)
        except _PublicationError as exc:
            # An atomic rename already performed remains an authoritative row;
            # never replace it with a contradictory unregistered materialization.
            if supplied_row is None or exc.published:
                raise
            return _supplied_without_boundary(supplied_row, destination, session, requested_session,
                                              session_source, root, root_source, str(exc))
        try:
            _materialize(destination, row)
        except OSError as exc:
            # Publication already committed the row and boundary. The journal is
            # the recovery route; this diagnostic is deliberately not row content.
            return {**row, "materialization_error": str(exc)}
        return row


def _gap_identity(gap):
    return gap.get("source"), gap.get("timestamp"), gap.get("reason"), gap.get("reply_id")


def holder_rows(destination, *, state_root=None):
    """Reconcile selected materialization with committed rows and late receipts."""
    destination = Path(destination).resolve()
    root = Path(state_root) if state_root is not None else default_state_root()
    rows, problems, skipped, receipts = {}, {}, [], {}
    journal_problems = []
    for directory in sorted(root.glob("*")):
        if not directory.is_dir():
            continue
        try:
            entries = _entries(directory)
            _history(entries)
        except (OSError, TranscriptError) as exc:
            journal_problems.append({"path": str(directory), "reason": str(exc)})
            continue
        for entry in entries:
            if Path(entry["destination"]).resolve() != destination:
                continue
            if entry["kind"] == "late-replies":
                if entry["id"] in receipts and receipts[entry["id"]] != entry:
                    problems.setdefault(entry["original_close_id"], []).append(
                        f"conflicting late-recording receipt {entry['id']}")
                else:
                    receipts[entry["id"]] = entry
            else:
                if entry["id"] in rows and rows[entry["id"]] != entry["row"]:
                    problems.setdefault(entry["id"], []).append(f"conflicting committed holder close {entry['id']}")
                else:
                    rows[entry["id"]] = entry["row"]
    if destination.exists():
        try:
            data = destination.read_bytes()
        except OSError as exc:
            skipped.append({"path": str(destination), "reason": f"cannot read holder materialization: {exc}"})
            data = b""
        for number, line in enumerate(data.splitlines(), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("holder row is not an object")
            except (ValueError, UnicodeError) as exc:
                skipped.append({"path": f"{destination}:{number}", "reason": f"torn or malformed holder materialization: {exc}"})
                continue
            dispatch = row.get("dispatch")
            identity = (dispatch.get("id") if isinstance(dispatch, dict) else None) or f"unidentified-holder:{number}"
            if identity in rows and row != rows[identity]:
                problems.setdefault(identity, []).append(f"conflicting holder usage for dispatch {identity}")
            else:
                rows[identity] = row
    for problem in journal_problems:
        directory = Path(problem["path"])
        # A materialized close can establish the selected destination's session
        # even when its authoritative journal cannot be read. Otherwise the
        # directory is an unattributed warning, not this change's missing spend.
        related = any(isinstance(row.get("holder"), dict)
                      and isinstance(row["holder"].get("session_id"), str)
                      and hashlib.sha256(row["holder"]["session_id"].encode("utf-8")).hexdigest() == directory.name
                      for row in rows.values())
        skipped.append(problem if related else {**problem, "report_warning": True})
    for receipt in receipts.values():
        identity = receipt["original_close_id"]
        if identity not in rows:
            skipped.append({"path": str(destination), "reason": f"receipt original close {identity} is unavailable"})
            continue
        # Copy before composing; never edit the immutable normalized close.
        row = json.loads(json.dumps(rows[identity]))
        holder = row["holder"]
        seen = {reply["id"]: reply for reply in holder["replies"]}
        for reply in receipt["row"]["holder"]["replies"]:
            old = seen.get(reply["id"])
            if old is not None and (_fingerprint(reply) != _fingerprint(old)
                    or (old["agent_id"] and reply["agent_id"] and old["agent_id"] != reply["agent_id"])):
                problems.setdefault(identity, []).append(f"conflicting late reply {reply['id']}")
            else:
                seen[reply["id"]] = old if old is not None and old["agent_id"] else reply
        holder["replies"] = list(seen.values())
        gaps = {_gap_identity(gap): gap for gap in holder["gaps"]}
        gaps.update({_gap_identity(gap): gap for gap in receipt["row"]["holder"]["gaps"]})
        holder["gaps"] = list(gaps.values())
        holder["observed_empty"] = not holder["replies"] and not holder["gaps"] and not row.get("tokens_unknown_reason")
        holder.setdefault("late_recording_receipts", []).append({
            "id": receipt["id"], "observed_at": receipt["observed_at"], "original_close_id": identity})
        # An unknown original interval stays incomplete, even with recovered tokens.
        row["tokens"] = aggregate(holder["replies"])
        row["additional_native_classes"] = additional_counts(holder["replies"])
        row["model"]["reported"] = sorted({reply["model"] for reply in holder["replies"]})
        row["model"]["reported_unknown_reason"] = None if holder["replies"] else row.get("tokens_unknown_reason")
        rows[identity] = row
    return [(identity, row, problems.get(identity, [])) for identity, row in rows.items()], skipped


# --- What a holder did over a window: its launching calls and unprompted replies ---

LAUNCHERS = frozenset({"dispatch_seat.py", "dispatch_implementer.py", "dispatch_record.py"})
AGENT_TOOLS = frozenset({"Agent", "Task"})
SHELL_TOOLS = frozenset({"Bash", "PowerShell"})
_WRITE_METHODS = frozenset({"POST", "PATCH", "PUT", "DELETE"})
_GH_WRITES = {"pr": {"create", "comment", "edit", "ready", "merge", "close", "reopen", "review"},
              "issue": {"create", "comment", "edit", "close", "reopen"}}
_INTERPRETER = re.compile(r"^(?:py|pythonw?(?:3(?:\.\d+)?)?)(?:\.exe)?$", re.I)
_SEGMENT = re.compile(r"\|\||&&|[;|\n]")
# A dispatch id or a session id; a recipient written as either is told apart from the builder's own.
_RECIPIENT_ID = re.compile(r"^(?:[0-9a-f]{32}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})$")
# A coding-agent command line run directly, outside the dispatch launchers, starts a session.
_SESSION_PROGRAMS = frozenset({"claude", "claude.exe", "claude.cmd", "codex", "codex.exe", "codex.cmd"})
# Their first arguments that inspect or configure the program and start no session.
_NOT_A_SESSION = frozenset({"--version", "-v", "-V", "--help", "-h", "help", "mcp", "config", "doctor", "update",
                            "install", "login", "logout", "auth", "plugin", "completion", "setup-token",
                            "migrate-installer"})
# Runtime-generated user records; none is the owner speaking or another session's message.
_SYNTHETIC_TAGS = ("<task-notification", "<system-reminder", "<ci-monitor-event", "<local-command-caveat")
_SYNTHETIC_TURNS = frozenset({"task_notification", "auto_continuation", "host_synthetic", "system"})
# A background task's end notice names the call that started it.
_NOTICE_CALL = re.compile(r"<tool-use-id>\s*([^<\s]+)\s*</tool-use-id>")
# The holder's direct commands on a launched builder: they read it or renew its lease and act on nothing else,
# so a `run` written in one's --reason is never a stage. Design: lib/DESIGN.md#the-builder-route
HOLDER_DIRECT = frozenset({"wait", "check-in", "lease"})
# Keep-warm's rule for a first call that rewrote the cache; a test pins these to keep_warm's own.
WRITE_ALLOWANCE_TOKENS = 20000
WRITE_SHARE = 0.05


def _words(segment):
    try:
        words = shlex.split(segment, posix=False)
    except ValueError:
        words = segment.split()
    # Non-POSIX splitting keeps Windows backslashes, so quotes are stripped here.
    return [word[1:-1] if len(word) > 1 and word[0] == word[-1] and word[0] in "'\"" else word
            for word in words]


def _base(word):
    return re.split(r"[\\/]", word)[-1]


def _program(words):
    """The program one simple command runs, seen through a Python interpreter, and its arguments."""
    words = list(words)
    while words and (words[0].lower() in {"&", "env", "exec", "command", "nohup", "setsid", "start-process"}
                     or re.match(r"^[A-Za-z_]\w*=", words[0])):
        if words.pop(0).lower() == "start-process" and words and words[0].lower() == "-filepath":
            words.pop(0)
    if words and _INTERPRETER.match(_base(words[0])):
        words.pop(0)
        while words and words[0].startswith("-"):
            flag = words.pop(0)
            if flag in {"-X", "-W"} and words:
                words.pop(0)
    return (_base(words[0]).lower(), words[1:]) if words else (None, [])


def _gh_write(arguments):
    if len(arguments) >= 2 and arguments[1] in _GH_WRITES.get(arguments[0], ()):
        return True
    if not arguments or arguments[0] != "api":
        return False
    method, fields = None, []
    for index, word in enumerate(arguments):
        following = arguments[index + 1] if index + 1 < len(arguments) else ""
        if word in {"-X", "--method"}:
            method = following.upper()
        elif word.startswith("--method="):
            method = word.split("=", 1)[1].upper()
        elif word.startswith("-X") and len(word) > 2:
            method = word[2:].upper()
        elif word in {"-f", "-F", "--field", "--raw-field"}:
            fields.append(following)
        elif word.startswith(("--field=", "--raw-field=")) or (word[:2] in {"-f", "-F"} and len(word) > 2):
            fields.append(word.split("=", 1)[1] if word.startswith("--") else word[2:])
    if method is not None:
        return method in _WRITE_METHODS
    if "graphql" in arguments[1:2]:
        # A GraphQL query is POSTed too; only a mutation writes.
        return any("mutation" in field for field in fields)
    # gh sends a call that has fields and names no method as a POST.
    return bool(fields)


def _names_change(words, change):
    if change is None:
        return True
    repository, *numbers = change
    repository = str(repository).lower()
    # An issue and its pull request share the repository's one number sequence, and the issues endpoints also
    # write to a pull request, so either number names this change.
    number = "|".join(str(int(value)) for value in numbers if value is not None)
    exact = re.compile(rf"^#?(?:{number})$")
    path = re.compile(rf"/(?:issues|pulls|pull)/(?:{number})(?:$|[/?#])")
    owners = re.compile(r"(?:repos/|github\.com/)([^/\s]+/[^/\s]+?)(?:/|$)")
    named = False
    for index, word in enumerate(words):
        if word in {"-R", "--repo"} and index + 1 < len(words) and words[index + 1].lower() != repository:
            return False
        if word.startswith("--repo=") and word.split("=", 1)[1].lower() != repository:
            return False
        found = owners.search(word)
        if found and found.group(1).lower() != repository:
            return False
        if exact.match(word) or path.search(word) or any(exact.match(part) for part in word.split("=")[1:]):
            named = True
    return named


def _call_kinds(name, tool_input, builder, change):
    """Each launching or handoff-breaking kind one tool call is, and its description."""
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    if name in AGENT_TOOLS:
        return {"agent"}, f"{name}: {tool_input.get('description') or tool_input.get('subagent_type') or 'agent'}"
    if name == "SendMessage":
        to = tool_input.get("to")
        recipient = to.strip().lower() if isinstance(to, str) else None
        if recipient in builder:
            kinds = {"message"}
        elif builder and recipient is not None and _RECIPIENT_ID.match(recipient):
            kinds = set()
        else:
            kinds = {"unresolved"}  # A name, or no builder identity to compare, might still be the builder.
        return kinds, f"SendMessage to {to}"
    command = tool_input.get("command")
    if name not in SHELL_TOOLS or not isinstance(command, str):
        return set(), name
    kinds = set()
    for segment in _SEGMENT.split(command):
        words = _words(segment)
        program, arguments = _program(words)
        if program == "work.py" and _restarts_builder(arguments, change):
            kinds.add("restart")  # The lease rules direct the holder to restart its own stopped builder.
        elif program == "work.py" and "run" in arguments and _command_word(arguments) not in HOLDER_DIRECT:
            kinds.add("work-run")  # The read-only decision has no `run`.
        elif program in LAUNCHERS:
            kinds.add("launcher")
        elif program in _SESSION_PROGRAMS and not (arguments and arguments[0] in _NOT_A_SESSION):
            kinds.add("session")
        elif program in {"gh", "gh.exe"} and _gh_write(arguments) and _names_change(words, change):
            kinds.add("github-write")
    description = " ".join(command.split())
    return kinds, description if len(description) <= 200 else description[:197] + "..."


def _runs_entrance(name, tool_input, word, change=None):
    """Whether a tool call runs the entrance's direct command WORD, on CHANGE where one is named."""
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if name not in SHELL_TOOLS or not isinstance(command, str):
        return False
    return any(program == "work.py" and _command_word(arguments) == word and _names_entrance_change(arguments, change)
               for program, arguments in (_program(_words(segment)) for segment in _SEGMENT.split(command)))


def _starts_wait(name, tool_input):
    """Whether a tool call runs the entrance's `wait`, the read a holder starts in its background after a launch."""
    return _runs_entrance(name, tool_input, "wait")


def _runs_check_in(name, tool_input, change=None):
    """Whether a tool call runs the entrance's `check-in`, the read a holder makes at each of its builder's check-ins,
    on CHANGE (repository, issue) where one is named."""
    return _runs_entrance(name, tool_input, "check-in", change)


def _option(arguments, name):
    """The value the entrance's option NAME is given, or None."""
    for index, word in enumerate(arguments):
        if word == name and index + 1 < len(arguments):
            return arguments[index + 1]
        if word.startswith(name + "="):
            return word.split("=", 1)[1]
    return None


def _names_entrance_change(arguments, change):
    """Whether an entrance call's --repo and --issue name CHANGE (repository, issue, ...); any call, with none."""
    if change is None:
        return True
    repository, issue = _option(arguments, "--repo"), _option(arguments, "--issue")
    return (isinstance(repository, str) and repository.lower() == str(change[0]).lower()
            and isinstance(issue, str) and issue.lstrip("#") == str(change[1]))


def _restarts_builder(arguments, change):
    """Whether an entrance call is `run handoff --resume-reason` on CHANGE, the holder restarting its stopped builder."""
    return (_command_words(arguments)[:2] == ["run", "handoff"] and _option(arguments, "--resume-reason") is not None
            and _names_entrance_change(arguments, change))


# The entrance's options that take no value, so the word after one can still be its command. Written out, because
# the entrance imports this module and so its parser can't be read here; a test ties the two.
ENTRANCE_FLAGS = frozenset({"--cloud", "--job-from-artifact", "--preview", "--help", "-h"})


def _command_words(arguments):
    """The entrance's words that are neither an option nor an option's value: its command, then its stage."""
    words, found = iter(arguments), []
    for word in words:
        if not word.startswith("-"):
            found.append(word)
        elif "=" not in word and word not in ENTRANCE_FLAGS:
            next(words, None)
    return found


def _command_word(arguments):
    """The entrance's command, its first word that is neither an option nor an option's value."""
    return next(iter(_command_words(arguments)), None)


def _prompt_kind(record, waits=frozenset()):
    """``owner``, ``peer`` or ``wait-end`` for a user record that prompts a reply; None for a tool result or runtime text.

    ``wait-end`` is the end notice of a background task that a call in ``waits`` started: a wait's end is what
    the builder route tells its holder to answer, so the reply after it was asked for. Any other task's end
    notice prompts nothing. Design: lib/DESIGN.md#the-builder-route
    """
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    blocks = [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []
    if "toolUseResult" in record or any(block.get("type") == "tool_result" for block in blocks):
        return None
    if record.get("isCompactSummary") or record.get("isSidechain"):
        return None
    text = content if isinstance(content, str) else " ".join(
        block["text"] for block in blocks if block.get("type") == "text" and isinstance(block.get("text"), str))
    origin = record.get("origin")
    notice = (isinstance(origin, dict) and origin.get("kind") == "task-notification"
              or record.get("turnOrigin") == "task_notification" or text.lstrip().startswith("<task-notification"))
    if notice:
        started_by = _NOTICE_CALL.search(text)
        return "wait-end" if started_by and started_by.group(1) in waits else None
    if isinstance(origin, dict):
        # The native origin names the sender; a plugin's resume is neither.
        return {"human": "owner", "peer": "peer"}.get(origin.get("kind"))
    # Earlier runtimes record no origin; another session's message still carries its tag.
    if "<cross-session-message" in text or record.get("turnOrigin") == "peer":
        return "peer"
    if (record.get("isMeta") or not text.strip() or text.lstrip().startswith(_SYNTHETIC_TAGS)
            or record.get("turnOrigin") in _SYNTHETIC_TURNS):
        return None
    return "owner"


def _records(path):
    data = path.read_bytes().decode("utf-8")
    for number, line in enumerate(data.splitlines(), 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            record = None
        yield f"{path}:{number}", record if isinstance(record, dict) else None


def _bound(value, name):
    """A window bound from a datetime or a record's ISO-8601 text; a record without one cannot be read."""
    if isinstance(value, datetime):
        if value.utcoffset() is None:
            raise ValueError("window bounds need a timezone")
        return value
    parsed = timestamp(value)
    if parsed is None:
        raise TranscriptError(f"the window's {name} is {'not named' if value is None else 'not a timestamp'}")
    return parsed


def _activity(session, start, end, home, builder=None, change=None):
    """Tool calls and unprompted replies timestamped in [start, end), and what could not be read."""
    start, end = _bound(start, "start"), _bound(end, "end")
    identity = session_identity(session) if isinstance(session, str) and session.strip() else None
    if identity is None:
        raise TranscriptError("Claude session identity is unavailable")
    projects, _ = projects_directory(home)
    paths = _transcript_paths(projects, identity)
    main = paths[0]
    builder = {builder} if isinstance(builder, str) else set(builder or ())
    builder = {value.strip().lower() for value in builder if isinstance(value, str) and value.strip()}
    calls, unprompted, gaps, seen, referenced, waits = [], [], [], set(), set(), set()
    previous, turn_open, prompted = None, False, False
    for path in paths:
        try:
            records = list(_records(path))
        except (OSError, UnicodeError) as exc:
            if path == main:
                raise TranscriptError(f"cannot read holder transcript: {path}: {exc}") from exc
            gaps.append(f"cannot read subagent transcript {path}: {exc}")
            continue
        for location, record in records:
            if record is None:
                gaps.append(f"malformed transcript record at {location}")
                continue
            if path == main and record.get("isSidechain") is True:
                continue
            result = record.get("toolUseResult")
            if path == main and isinstance(result, dict) and isinstance(result.get("agentId"), str):
                referenced.add(result["agentId"])
            if record.get("type") == "user" and path == main:
                # Prompts before the window still answer the window's first reply.
                prompted = prompted or _prompt_kind(record, waits) is not None
                continue
            message = record.get("message")
            if record.get("type") != "assistant" or not isinstance(message, dict):
                continue
            if message.get("model") == "<synthetic>":
                continue  # The runtime's own placeholder, never a model reply.
            when = timestamp(record.get("timestamp"))
            if when is None:
                gaps.append(f"assistant record without a usable timestamp at {location}")
                continue
            inside = start <= when < end
            for block in message.get("content") or []:
                if not isinstance(block, dict) or block.get("type") != "tool_use":
                    continue
                key = block.get("id") or (location, len(seen))
                if key in seen:
                    continue
                seen.add(key)
                if path == main and isinstance(block.get("id"), str) and _starts_wait(block.get("name"),
                                                                                     block.get("input")):
                    waits.add(block["id"])
                kinds, description = _call_kinds(block.get("name"), block.get("input"), builder, change)
                if inside and kinds:
                    calls.append({"timestamp": when.isoformat(), "tool": block.get("name"), "kinds": kinds,
                                  "description": description,
                                  "agent_id": None if path == main else path.stem.removeprefix("agent-")})
            if path != main:
                continue
            # One reply's blocks are separate records sharing its message id. A
            # reply after a finished turn begins a new one; mid-turn, a tool's
            # result is the only thing between calls and is not a prompt.
            message_id = message.get("id") or location
            if message_id != previous:
                if not turn_open and not prompted and inside:
                    unprompted.append({"timestamp": when.isoformat(), "message_id": message.get("id"),
                                       "description": "assistant reply with no owner or peer message before it"})
                previous, prompted = message_id, False
            turn_open = message.get("stop_reason") == "tool_use"
    # A subagent the main transcript names but whose own transcript is gone may have made the call looked for.
    for agent in sorted(referenced - {path.stem.removeprefix("agent-") for path in paths[1:]}):
        gaps.append(f"referenced subagent {agent} has no transcript")
    return calls, unprompted, gaps


def _listed(calls, wanted):
    order = ("work-run", "launcher", "agent", "session", "message", "github-write", "unresolved", "restart")
    return [{**call, "kinds": [kind for kind in order if kind in call["kinds"] and kind in wanted]}
            for call in calls if call["kinds"] & wanted]


# What row 1.3 of `route_report.ROW_CHECKS` reads as "sent the builder nothing": every way the holder can act on
# the handed-off change. A subagent or session acts on nothing by itself, so it is read only as a launch.
QUIET_BREAKING = frozenset({"work-run", "launcher", "message", "github-write"})
# What row 1.3's "launched nothing" and row 4.1's launches after ready read: anything the holder starts, so a
# stage or launcher is both an act on the change and a launch.
LAUNCHING = frozenset({"work-run", "launcher", "agent", "session"})


# The window readers the builder route's release report reads. Design: lib/DESIGN.md#the-builder-route
def handoff_quiet(session: str | None, start: datetime | str | None, end: datetime | str | None, *,
                  builder: str | Collection[str] | None = None,
                  change: tuple[str, int] | tuple[str, int, int | None] | None = None, home=None) -> dict:
    """Whether the holder stayed out of a handed-off change over [start, end).

    ``calls`` lists each call that ran a stage or launcher, messaged the
    builder or wrote to the change on GitHub; ``launches`` is ``launch_calls``
    over the same window, whatever message came before each; ``unprompted``
    lists each reply no owner or peer message asked for; ``unresolved`` lists
    each message whose recipient cannot be told apart from the builder;
    ``restarts`` lists each `run handoff --resume-reason` on this change, the
    restart of a stopped builder the lease rules direct, which breaks no quiet.
    A stage or launcher call is in both of the first lists, because it both
    acts on the change and starts something. ``builder`` is the builder's
    identities, its session id and dispatch id; ``change`` is (repository,
    issue, pull request or None). The bounds are datetimes or a record's
    ISO-8601 text, and ``home`` is the Claude projects root, as ``close``
    takes ``projects``.
    """
    try:
        found, unprompted, gaps = _activity(session, start, end, home, builder, change)
    except (OSError, TranscriptError) as exc:
        return {"status": "unknown", "calls": [], "launches": [], "unprompted": [], "unresolved": [],
                "restarts": [], "reason": str(exc)}
    calls, launches = _listed(found, QUIET_BREAKING), _listed(found, LAUNCHING)
    unresolved, restarts = _listed(found, {"unresolved"}), _listed(found, {"restart"})
    # A record that could not be read, or a recipient that might be the builder, might be the act looked for.
    reason = "; ".join([*gaps, *(f"cannot tell whether {call['description']} reached the builder"
                                 for call in unresolved)]) or None
    status = "not-quiet" if calls or launches or unprompted else "unknown" if reason else "quiet"
    return {"status": status, "calls": calls, "launches": launches, "unprompted": unprompted,
            "unresolved": unresolved, "restarts": restarts, "reason": reason}


def launch_calls(session: str | None, start: datetime | str | None, end: datetime | str | None, *,
                 home=None) -> dict:
    """Each call over [start, end) that started a stage, a launcher, a subagent or a coding-agent session."""
    try:
        found, _, gaps = _activity(session, start, end, home)
    except (OSError, TranscriptError) as exc:
        return {"status": "unknown", "calls": [], "reason": str(exc)}
    calls = _listed(found, LAUNCHING)
    reason = "; ".join(gaps) or None
    return {"status": "found" if calls else "unknown" if gaps else "none", "calls": calls, "reason": reason}


def cache_rewrite(tokens):
    """Keep-warm's reason a call's first read rewrote the cache, or None for a call that read it."""
    if not isinstance(tokens, dict):
        return "its first call's usage was not read"
    read, wrote = tokens.get("cache_read", 0), tokens.get("cache_creation", 0)
    if read == 0:
        return f"its first call read nothing and wrote {wrote}"
    if wrote > max(WRITE_ALLOWANCE_TOKENS, WRITE_SHARE * read):
        return f"its first call wrote {wrote} against a read of {read}"
    return None


def check_in_turns(session: str | None, start: datetime | str | None, end: datetime | str | None, *,
                   change: tuple[str, int] | None = None, home=None) -> dict:
    """Each holder turn over [start, end) that ran the entrance's `check-in` on ``change`` (repository, issue), or
    on any change where none is named, with that turn's replies.

    A turn begins at a reply after a finished turn or a prompt, as ``_activity`` reads one, and holds every reply up
    to the next. Each turn carries its replies' ledger entries in order, the reply ids whose usage the transcript
    lacks, its first call's tokens and keep-warm's reading of them, and whether a compaction boundary fell since the
    previous check-in turn (or the window's start), because a check-in exists to land while the conversation is still
    cached. Design: lib/DESIGN.md#the-builder-route
    """
    try:
        start, end = _bound(start, "start"), _bound(end, "end")
        identity = session_identity(session) if isinstance(session, str) and session.strip() else None
        if identity is None:
            raise TranscriptError("Claude session identity is unavailable")
        projects, _ = projects_directory(home)
        main, replies, gaps, _sources = snapshot(projects, identity)
        records = list(_records(main))
    except (OSError, UnicodeError, TranscriptError) as exc:
        return {"status": "unknown", "turns": [], "reason": str(exc)}
    ledger = {reply["id"]: reply for reply in replies if reply["agent_id"] is None}
    faults = {gap["reply_id"]: gap["reason"] for gap in gaps if gap.get("reply_id")}
    turns, current, waits = [], None, set()
    previous, turn_open, prompted, compacted = None, False, False, False
    for location, record in records:
        if record is None or record.get("isSidechain") is True:
            continue
        if record.get("type") == "system" and record.get("subtype") == "compact_boundary":
            when = timestamp(record.get("timestamp"))
            compacted = compacted or when is None or when >= start
            continue
        if record.get("type") == "user":
            prompted = prompted or _prompt_kind(record, waits) is not None
            continue
        message = record.get("message")
        if record.get("type") != "assistant" or not isinstance(message, dict) or message.get("model") == "<synthetic>":
            continue
        message_id = message.get("id") or location
        if message_id != previous:
            if current is None or not turn_open or prompted:
                current = {"replies": [], "check_in": None}
                turns.append(current)
            current["replies"].append(message_id)
            previous, prompted = message_id, False
        for block in message.get("content") or []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            if isinstance(block.get("id"), str) and _starts_wait(block.get("name"), block.get("input")):
                waits.add(block["id"])
            when = timestamp(record.get("timestamp"))
            if (current["check_in"] is None and when is not None and start <= when < end
                    and _runs_check_in(block.get("name"), block.get("input"), change)):
                command = " ".join(str((block.get("input") or {}).get("command")).split())
                current["check_in"] = {"call_at": when.isoformat(), "call_id": block.get("id"),
                                       "description": command if len(command) <= 200 else command[:197] + "...",
                                       "compacted_before": compacted}
                compacted = False
        turn_open = message.get("stop_reason") == "tool_use"
    found = []
    for turn in turns:
        if turn["check_in"] is None:
            continue
        priced = [ledger[identity] for identity in turn["replies"] if identity in ledger]
        missing = [{"reply_id": identity, "reason": faults.get(identity, "the reply has no usage in the transcript")}
                   for identity in turn["replies"] if identity not in ledger]
        first = ledger.get(turn["replies"][0])
        rewrite = cache_rewrite(first["tokens"] if first else None)
        found.append({**turn["check_in"], "reply_ids": list(turn["replies"]), "replies": priced, "unpriced": missing,
                      "first_call": first["tokens"] if first else None,
                      "cache": "unknown" if first is None else "wrote" if rewrite else "read",
                      "cache_reason": rewrite})
    return {"status": "found" if found else "none", "turns": found, "reason": None}
