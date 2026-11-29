"""The holder's check-in reading: one short account of how a leased builder is doing, composed from one read.

At each check-in the holder judges the builder's health from this reading alone, so it shows every round of
every check the builder has run, the floor at the head and the builder's last steps, and names what looks
wrong for the holder to start from. It stays short because every check-in adds it to the holder's
conversation. Its counts rest on #981's reread record: a reread says of each standing flag whether it is
answered, and raises a new flag only on lines gained since, so a loop shows as a flag found not answered round
after round, or a standing count that doesn't fall.
Design: lib/DESIGN.md#the-builder-route
"""
from __future__ import annotations

from datetime import datetime

# The reading's bound in bytes: enough for every round of a long-running change, short enough that twenty
# check-ins add little to the holder's conversation. A test holds it.
LIMIT_BYTES = 4096
# The rounds in a row that tell a stuck flag from one answered on its next fix.
LOOP_ROUNDS = 3
LAST_STEPS = 3
# A named flag is cut to this, so several loops on long flag lines still leave the reading within its bound.
NAMED_LIMIT = 200
CAN_TELL_NO = "Can tell: no"
# The floor evaluation's outcomes, as the reading names them.
FLOOR_STATES = {"builder-met": "passing", "ci-met": "passing", "builder-red": "failing", "pending": "pending",
                "builder-missing": "not yet run", "fallback": "not yet run"}


def _span(seconds) -> str:
    if seconds is None:
        return "unread"
    if seconds < 60:
        return f"{int(seconds)}s"  # A fixture's short lease still reads as time left.
    minutes = int(seconds) // 60
    return f"{minutes // 60}h{minutes % 60:02d}m" if minutes >= 60 else f"{minutes}m"


def _short(head) -> str:
    return str(head)[:7] if head else "no head"


def _group(report: dict) -> tuple:
    return (report.get("stage"), report.get("criterion"), report.get("row"))


def _label(key: tuple) -> str:
    stage, criterion, row = key
    if stage == "acceptance-criterion":
        return f"criterion {criterion}" if criterion else f"row {row}"
    return {"cold-reader": "cold reading", "use": "use"}.get(stage, str(stage))


def checks(reports: list[dict] | None) -> list[dict]:
    """Each check the builder has run, with its rounds in report order, read from the reports that count.

    A cold reading's round says, for a reread, which earlier flags it found answered and not answered, and which
    new flags stand; a flag outside the change is counted apart and never stands.
    """
    grouped: dict[tuple, list[dict]] = {}
    for report in reports or ():
        if not report.get("counts"):
            continue
        grouped.setdefault(_group(report), []).append(report)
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
    """What the loop rule names: one cold-reading flag not answered at three rereads in a row, or a check whose
    standing count is above zero and doesn't go down across three rounds in a row.

    A falling count, flags answered at the next reread, and flags outside the change name nothing.
    """
    named = []
    for check in found:
        rounds = check["rounds"]
        if check["stage"] == "cold-reader":
            run: dict[str, int] = {}
            for entry in rounds:
                if entry.get("mode", "first") == "first":
                    run = {}
                    continue
                run = {flag: run.get(flag, 0) + 1 for flag in entry.get("carried", [])}
                stuck = [flag for flag, count in run.items() if count >= LOOP_ROUNDS]
                if stuck:
                    flag = stuck[0] if len(stuck[0]) <= NAMED_LIMIT else stuck[0][:NAMED_LIMIT - 3] + "..."
                    named.append(f"loop: the {check['check']}'s flag {flag} is not answered at "
                                 f"{run[stuck[0]]} rereads in a row")
                    break
            else:
                stuck = None
            if stuck:
                continue
        counts = [entry["standing"] for entry in rounds]
        for index in range(LOOP_ROUNDS - 1, len(counts)):
            window = counts[index - LOOP_ROUNDS + 1:index + 1]
            if window[-1] > 0 and all(later >= earlier for earlier, later in zip(window, window[1:])):
                named.append(f"loop: the {check['check']}'s standing count doesn't go down across "
                             f"{LOOP_ROUNDS} rounds in a row: " + ", ".join(str(count) for count in window))
                break
    return named


def floor_state(evaluation: dict | None) -> str:
    outcome = (evaluation or {}).get("outcome")
    return FLOOR_STATES.get(outcome, str(outcome or "unread"))


def names(found: list[dict], floor: str, previous_floor: str | None) -> list[str]:
    named = loops(found)
    if floor == "failing" and previous_floor == "failing":
        named.append("floor: failing at the head at this check-in and at the one before")
    return named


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


def compose(builder: dict, found: list[dict], floor: str, named: list[str]) -> str:
    """The reading as printed, within ``LIMIT_BYTES``: where a list is cut, a count says how much was left out.

    BUILDER holds the dispatch, its wall and awake running time, renewals, awake time left, quiet time and last
    steps, read once from the launch's records.
    """
    timing = (f"lease renewed {builder.get('renewals') or 0} time(s), {_span(builder.get('awake_seconds_left'))} "
              "awake left" if builder.get("lease_seconds") else
              # A launch from before the lease keeps its fixed limit, so the reading names that in place of a lease.
              f"no lease: launched before the lease, under a fixed limit of {_span(builder.get('limit_seconds'))}")
    head = [f"check-in for {builder.get('work')}, builder {builder.get('dispatch')}",
            f"running {_span(builder.get('running_seconds'))} wall, {_span(builder.get('awake_seconds_run'))} awake; "
            f"{timing}; quiet {_span(builder.get('quiet_seconds'))}",
            "last steps: " + ("; ".join(builder.get("last_steps") or []) or "none read")]
    tail = [f"floor at head {_short(builder.get('head'))}: {floor}",
            "names: " + ("; ".join(named) if named else "nothing")]
    body = []
    for check in found:
        body.append(f"{check['check']}: {len(check['rounds'])} round(s)")
        body.extend(_round_line(number, entry) for number, entry in enumerate(check["rounds"], 1))
        # Each standing flag of the latest round, so the holder sees what a fix would answer.
        latest = check["rounds"][-1] if check["rounds"] else None
        for finding in (latest or {}).get("findings", []):
            body.append(f"    stands: {finding}")
    if not found:
        body.append("checks: none run yet")

    def size(lines):
        return len("\n".join(lines).encode("utf-8")) + 1

    lines = [*head, *body, *tail]
    if size(lines) <= LIMIT_BYTES:
        return "\n".join(lines) + "\n"
    # The newest rounds and the head and tail lines matter most, so the oldest body lines go first.
    kept = list(body)
    while kept and size([*head, f"... {len(body) - len(kept)} earlier line(s) left out", *kept, *tail]) > LIMIT_BYTES:
        kept.pop(0)
    return "\n".join([*head, f"... {len(body) - len(kept)} earlier line(s) left out", *kept, *tail]) + "\n"


def row(at: datetime, builder: dict, instalment: str | None, text: str, named: list[str], floor: str) -> dict:
    """The check-in record's row for one check-in: its time, dispatch, whole reading and what it names."""
    return {"kind": "check-in", "at": at.isoformat().replace("+00:00", "Z"), "dispatch": builder.get("dispatch"),
            "instalment": instalment, "reading": text, "names": named, "floor": floor, "head": builder.get("head")}
