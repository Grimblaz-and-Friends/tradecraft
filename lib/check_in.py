"""The holder's check-in reading: one short account of how a leased builder is doing, composed from one read.

At each check-in the holder judges the builder's health from this reading alone, so it shows every round of
every check the builder has run, the floor at the head and the builder's last steps, and names what looks
wrong for the holder to start from. It stays short because every check-in adds it to the holder's
conversation. Its counts rest on the reread verdicts: a reread says of each standing flag whether it is
answered, and raises a new flag only on lines gained since, so a loop shows as a flag found not answered round
after round, or a standing count that doesn't fall.
Design: lib/DESIGN.md#the-builder-route
"""
from __future__ import annotations

from datetime import datetime

from lease import span as _lease_span

# The reading's bound in bytes: enough for every round of a long-running change, short enough that a run of
# check-ins adds little to the holder's conversation. A test holds it.
LIMIT_BYTES = 4096
# The rounds in a row that tell a stuck flag from one answered on its next fix.
LOOP_ROUNDS = 3
LAST_STEPS = 3
# A named flag is cut to this, so several loops on long flag lines still leave the reading within its bound.
NAMED_LIMIT = 200
CAN_TELL_NO = "Can tell: no"
# Room kept for the line that counts body lines left out, which joins the head and tail once the body is cut.
CUT_LINE_BYTES = 64
# The floor evaluation's outcomes, as the reading names them; a declared CI job that failed reads `blocked`.
FLOOR_STATES = {"builder-met": "passing", "ci-met": "passing", "builder-red": "failing", "blocked": "failing",
                "pending": "pending", "builder-missing": "not yet run", "fallback": "not yet run"}


def _span(seconds) -> str:
    if seconds is None:
        return "unread"
    if seconds < 60:
        return f"{int(seconds)}s"  # A fixture's short lease still reads as time left.
    minutes = int(seconds) // 60
    return f"{minutes // 60}h{minutes % 60:02d}m" if minutes >= 60 else f"{minutes}m"


def _short(head) -> str:
    return str(head)[:7] if head else "no head"


def _cut(text: str, limit: int = NAMED_LIMIT) -> str:
    # Counted in UTF-8 bytes, as the reading's limit is, so a line of wide characters stays within its share.
    data = text.encode("utf-8")
    return text if len(data) <= limit else data[:limit - 3].decode("utf-8", "ignore") + "..."


def _group(report: dict) -> tuple:
    return (report.get("stage"), report.get("criterion"), report.get("row"))


def _label(key: tuple) -> str:
    stage, criterion, row = key
    if stage == "acceptance-criterion":
        return f"criterion {criterion}" if criterion else f"row {row}"
    return {"cold-reader": "cold reading", "use": "use"}.get(stage, str(stage))


def _join(into: dict, seat: dict) -> None:
    """Add one seat's report to its round: each standing flag once, its outside count, its earlier verdicts."""
    texts = into.get("finding_texts") if isinstance(into.get("finding_texts"), list) else None
    seat_texts = seat.get("finding_texts") if isinstance(seat.get("finding_texts"), list) else None
    have = set(texts if texts is not None else into["findings"])
    for number, finding in enumerate(seat.get("findings") or []):
        text = seat_texts[number] if seat_texts is not None and number < len(seat_texts) else finding
        if text in have:
            continue
        have.add(text)
        into["findings"].append(f"F{len(into['findings']) + 1}")
        if texts is not None:
            texts.append(text)
    into["outside"] = [*into["outside"], *(seat.get("outside") or [])]
    reading = into.get("reading") if isinstance(into.get("reading"), dict) else None
    extra = (seat.get("reading") or {}).get("earlier") or []
    if reading is not None:
        known = {flag.get("id") for flag in reading.get("earlier") or []}
        reading["earlier"] = [*(reading.get("earlier") or []), *(flag for flag in extra if flag.get("id") not in known)]


def checks(reports: list[dict] | None) -> list[dict]:
    """Each check the builder has run, with its rounds in report order, read from the reports that count.

    A cold reading's round says, for a reread, which earlier flags it found answered and not answered, and which
    new flags stand; a flag outside the change is counted apart and never stands. A dispatch is one round however
    many times its report was posted.
    """
    grouped: dict[tuple, list[dict]] = {}
    seen: set = set()
    rounds_seen: dict[tuple, dict] = {}
    for report in reports or ():
        if not report.get("counts"):
            continue
        dispatch = report.get("dispatch")
        if dispatch is not None:
            if dispatch in seen:
                continue
            seen.add(dispatch)
        reading = report.get("reading") if isinstance(report.get("reading"), dict) else {}
        key = (*_group(report), reading.get("round"))
        if reading.get("round") is not None and key in rounds_seen:
            # The readers launched together for one reading are one round: their standing flags join it.
            _join(rounds_seen[key], report)
            continue
        merged = dict(report, findings=list(report.get("findings") or []),
                      finding_texts=list(report.get("finding_texts") or []) if isinstance(
                          report.get("finding_texts"), list) else report.get("finding_texts"),
                      outside=list(report.get("outside") or []))
        if reading:
            merged["reading"] = dict(reading, earlier=list(reading.get("earlier") or []))
        rounds_seen[key] = merged
        grouped.setdefault(_group(report), []).append(merged)
    found = []
    for key, rounds in grouped.items():
        entries = []
        for report in rounds:
            # A finding's text where the report gives it, so a carried flag is matched by what it says.
            texts = report.get("finding_texts")
            findings = [text or finding for finding, text in zip(report.get("findings") or [], texts)] if (
                isinstance(texts, list) and len(texts) == len(report.get("findings") or [])) else list(
                report.get("findings") or [])
            reading = report.get("reading") if isinstance(report.get("reading"), dict) else None
            ids = list(report.get("findings") or [])
            entry = {"head": report.get("head"), "outcome": report.get("outcome"), "standing": len(findings),
                     "findings": findings, "ids": ids, "outside": len(report.get("outside") or [])}
            if reading is not None:
                earlier = reading.get("earlier") or []
                entry["mode"] = reading.get("mode") or "first"
                entry["answered"] = [flag["id"] for flag in earlier if flag.get("verdict") == "answered"]
                entry["not_answered"] = [flag["id"] for flag in earlier if flag.get("verdict") == "not-answered"]
                # Only a carried flag that still stands counts toward a loop: one now outside the change needs nothing.
                entry["carried"] = [flag["flag"] for flag in earlier if flag.get("verdict") == "not-answered"
                                    and flag["flag"] in findings]
                entry["new"] = [finding for finding in findings
                                if finding not in entry["carried"] and finding != CAN_TELL_NO]
                entry["new_ids"] = [identity for identity, finding in zip(ids, findings) if finding in entry["new"]]
            entries.append(entry)
        found.append({"check": _label(key), "stage": key[0], "rounds": entries})
    return found


def loops(found: list[dict]) -> list[str]:
    """What the loop rule names, judged at the latest rounds only: one cold-reading flag not answered at the last
    ``LOOP_ROUNDS`` rereads in a row, or a check whose standing count is above zero in each of its last
    ``LOOP_ROUNDS`` rounds and doesn't go down across them.

    A falling count, flags answered at the next reread, flags outside the change, and a loop a later round has
    cleared name nothing, since the reading says how the builder is doing now.
    """
    named = []
    for check in found:
        rounds = check["rounds"]
        if check["stage"] == "cold-reader":
            run: dict[str, int] = {}
            for entry in rounds:
                run = {} if entry.get("mode", "first") == "first" else {
                    flag: run.get(flag, 0) + 1 for flag in entry.get("carried", [])}
            stuck = [flag for flag, count in run.items() if count >= LOOP_ROUNDS]
            if stuck:
                named.append(f"loop: the {check['check']}'s flag {_cut(stuck[0])} is not answered at "
                             f"{run[stuck[0]]} rereads in a row")
                continue
        window = [entry["standing"] for entry in rounds[-LOOP_ROUNDS:]]
        if (len(window) == LOOP_ROUNDS and all(count > 0 for count in window)
                and all(later >= earlier for earlier, later in zip(window, window[1:]))):
            named.append(f"loop: the {check['check']}'s standing count doesn't go down across "
                         f"{LOOP_ROUNDS} rounds in a row: " + ", ".join(str(count) for count in window))
    return named


def floor_state(evaluation: dict | None) -> str:
    outcome = (evaluation or {}).get("outcome")
    return FLOOR_STATES.get(outcome, str(outcome or "unread"))


def stuck(running: dict | None, lease_seconds) -> str | None:
    """What the stuck-step rule names: the builder's running step past its bound, or None.

    A check stops at its own limit, so one still running past its latest return is stuck however its command was
    bounded; any other step needs no longer than the lease, so one past it is stuck though its command's timeout
    may run to a day. A check inside its latest return is never named, however long it has run, a check a helper
    runs inside the builder's step included. Each is judged by its time less any standby, so a sleep never makes a
    working step stuck. Design: lib/DESIGN.md#the-builder-route
    """
    if not running:
        return None

    def awake(value: dict) -> int:
        return value.get("awake_running_seconds", value.get("running_seconds")) or 0
    check = running.get("check")
    if check:
        if awake(check) > check["latest_return_seconds"]:
            return (f"stuck-step: the check run {check['stage']} has run {_span(awake(check))} awake, past its "
                    f"latest return of {_span(check['latest_return_seconds'])}")
        return None
    if lease_seconds and awake(running) > lease_seconds:
        return (f"stuck-step: {_cut(str(running.get('step')))} has run {_span(awake(running))} awake, past the "
                f"{_span(lease_seconds)} lease, and is not one of the entrance's checks")
    return None


def names(found: list[dict], floor: str, previous_floor: str | None, running: dict | None = None,
          lease_seconds=None) -> list[str]:
    named = loops(found)
    if floor == "failing" and previous_floor == "failing":
        named.append("floor: failing at the head at this check-in and at the one before")
    step = stuck(running, lease_seconds)
    if step is not None:
        named.append(step)
    return named


def _running_line(running: dict) -> str:
    """The builder's own running step, how long it has run and the time it was given: a check's own limit and
    latest return beside its command's timeout, else its command's timeout or the default."""
    given = running.get("timeout_seconds")
    timeout = ("no command timeout read" if given is None else f"command timeout {_span(given)}"
               + (" (the 2-minute default)" if running.get("timeout_default") else ""))
    check = running.get("check")
    what = _cut(str(running.get("step")))
    if check:
        ran = _span(running.get("running_seconds"))
        doing = (f"{what} for {ran}, its helper running the check run {check['stage']} for "
                 f"{_span(check.get('running_seconds'))}" if check.get("helper") else
                 f"{what}, the check run {check['stage']}, for {ran}")
        return (f"running: {doing}; "
                f"its own limit {_span(check['limit_seconds'])}, latest return "
                f"{_span(check['latest_return_seconds'])}; {timeout}")
    return f"running: {what} for {_span(running.get('running_seconds'))}; {timeout}"


def _round_line(number: int, entry: dict) -> str:
    line = f"  {number}. {_short(entry['head'])} {entry.get('outcome') or 'no outcome'}"
    if "mode" in entry and entry["mode"] != "first":
        line += (f", {entry['mode']}: answered {','.join(entry['answered']) or 'none'}; "
                 f"not answered {','.join(entry['not_answered']) or 'none'}; new {len(entry['new'])}"
                 + (f" ({','.join(entry['new_ids'])})" if entry.get("new_ids") else ""))
    line += f"; standing {entry['standing']}"
    if entry.get("ids") and not ("mode" in entry and entry["mode"] != "first"):
        line += f" ({','.join(entry['ids'])})"
    if entry["outside"]:
        line += f"; outside the change {entry['outside']}"
    return line


def _size(lines: list[str]) -> int:
    return len("\n".join(lines).encode("utf-8")) + 1


def compose(builder: dict, found: list[dict], floor: str, named: list[str]) -> str:
    """The reading as printed, within ``LIMIT_BYTES``: where a list is cut, a count says how much was left out.

    BUILDER holds the dispatch, its wall and awake running time, renewals, awake time left, quiet time and last
    steps, read once from the launch's records, `ended`, how the launch ended where it has, and `running`, its own
    step that has not returned. A Codex builder's also holds `reviewer`, the line on its own reviewer's approvals
    and declines (lib/DESIGN.md#a-codex-builder).
    """
    ended = builder.get("ended")
    timing = ("stopped, so no lease is left to renew" if ended and builder.get("lease_seconds") else
              f"lease renewed {builder.get('renewals') or 0} time(s), "
              f"{_lease_span(builder['awake_seconds_left']) if builder.get('awake_seconds_left') is not None else 'unread'} "
              "awake left" if builder.get("lease_seconds") else
              # A launch from before the lease keeps its fixed limit, so the reading names that in place of a lease.
              f"no lease: launched before the lease, under a fixed limit of {_span(builder.get('limit_seconds'))}")
    head = [f"check-in for {builder.get('work')}, builder {builder.get('dispatch')}",
            # The record's times are UTC, where the wait's lines open with local time, so the line says which.
            *([f"ended: {_cut(ended)} (UTC)"] if ended else []),
            f"running {_span(builder.get('running_seconds'))} wall, {_span(builder.get('awake_seconds_run'))} awake; "
            f"{timing}; quiet {_span(builder.get('quiet_seconds'))}",
            # The progress a restart needs, counted from this launch's start.
            *([f"since this launch began at {builder['progress']['since']} (UTC): "
               + ("commits unread" if builder["progress"].get("commits") is None else
                  f"{builder['progress']['commits']} commit(s) at the head")
               + f", {builder['progress'].get('checks', 0)} check report(s) posted"]
              if isinstance(builder.get("progress"), dict) else []),
            _cut("last steps: " + ("; ".join(builder.get("last_steps") or []) or "none read"), 3 * NAMED_LIMIT),
            # The builder's own step while it has not returned, so a long check reads as working.
            *([_running_line(builder["running"])] if isinstance(builder.get("running"), dict) else []),
            # Cut as the steps line is, since a decline names its command and the head is never cut.
            *([_cut(builder["reviewer"], 3 * NAMED_LIMIT)] if builder.get("reviewer") else [])]
    floor_line = (f"floor at head {_short(builder.get('head'))}: {floor}" if builder.get("head") else
                  f"floor: no pull request head to read yet: {floor}")
    body = []
    for check in found:
        body.append(f"{check['check']}: {len(check['rounds'])} round(s)")
        body.extend(_round_line(number, entry) for number, entry in enumerate(check["rounds"], 1))
        # Each standing flag of the latest round, so the holder sees what a fix would answer.
        latest = check["rounds"][-1] if check["rounds"] else None
        for finding in (latest or {}).get("findings", []):
            body.append(f"    stands: {_cut(finding)}")
    if not found:
        body.append("checks: none run yet")
    # The names line is bounded too: what doesn't fit is counted, so the bound holds whatever the checks name.
    shown = list(named)
    while True:
        left = len(named) - len(shown)
        names_line = "names: " + ("; ".join(shown) if shown else "nothing" if not named else "") + (
            f"{'; ' if shown else ''}{left} more not shown" if left else "")
        if _size([*head, floor_line, names_line]) + CUT_LINE_BYTES <= LIMIT_BYTES or not shown:
            break
        shown.pop()
    tail = [floor_line, names_line]
    lines = [*head, *body, *tail]
    if _size(lines) <= LIMIT_BYTES:
        return "\n".join(lines) + "\n"
    # The newest rounds and the head and tail lines matter most, so the oldest body lines go first.
    kept = list(body)
    while kept and _size([*head, f"... {len(body) - len(kept)} earlier line(s) left out", *kept, *tail]) > LIMIT_BYTES:
        kept.pop(0)
    return "\n".join([*head, f"... {len(body) - len(kept)} earlier line(s) left out", *kept, *tail]) + "\n"


def row(at: datetime, builder: dict, instalment: str | None, text: str, named: list[str], floor: str) -> dict:
    """The check-in record's row for one check-in: its time, dispatch, whole reading and what it names."""
    return {"kind": "check-in", "at": at.isoformat().replace("+00:00", "Z"), "dispatch": builder.get("dispatch"),
            "instalment": instalment, "reading": text, "names": named, "floor": floor, "head": builder.get("head")}
