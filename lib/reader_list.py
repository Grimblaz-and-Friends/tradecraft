"""The ordered list of cold-reader models, and the pick of a reading's readers from it.

Design: lib/DESIGN.md#the-cold-reader
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

VENDORS = ("claude", "codex")
# The efforts each vendor's CLI takes, so a mistyped entry refuses the reading before anything launches.
EFFORTS = {"claude": ("low", "medium", "high", "xhigh", "max"),
           "codex": ("none", "minimal", "low", "medium", "high", "xhigh")}
SHIPPED_SOURCE = "shipped list"
OVERRIDE_SOURCE = "per-issue override"


class ReaderListError(ValueError):
    """The machine's reader list can't be read as a list, so no reading may launch from it."""


@dataclass(frozen=True)
class Entry:
    vendor: str
    model: str
    effort: str

    def text(self) -> str:
        return f"{self.vendor}:{self.model}:{self.effort}"


# The owner's starting list: today's reader first, so a second reader is measured against a known baseline; a
# different vendor second; and a second Claude model third, so a pair is still two models when Codex can't launch.
SHIPPED = (
    Entry("claude", "claude-opus-5-5", "xhigh"),
    Entry("codex", "gpt-6.2-sol", "xhigh"),
    Entry("claude", "claude-fable-5-2", "high"),
)


def default_path() -> Path:
    return Path.home() / ".tradecraft" / "reader-list"


def parse_entry(text: str) -> Entry:
    """One `VENDOR:MODEL:EFFORT` entry, the form a per-issue override already takes."""
    fields = text.strip().split(":")
    if len(fields) != 3 or not all(field.strip() for field in fields):
        raise ReaderListError("an entry is VENDOR:MODEL:EFFORT, three fields none of them empty")
    vendor, model, effort = (field.strip() for field in fields)
    if any(character.isspace() for character in model + effort):
        raise ReaderListError("an entry's model and effort hold no space")
    if vendor not in VENDORS:
        raise ReaderListError(f"vendor {vendor} is not one of {', '.join(VENDORS)}")
    if effort not in EFFORTS[vendor]:
        raise ReaderListError(f"effort {effort} is not one {vendor} takes ({', '.join(EFFORTS[vendor])})")
    return Entry(vendor, model, effort)


def read_list(path: Path | None = None) -> tuple[tuple[Entry, ...], str]:
    """The machine's list and its source; with no file, the shipped list."""
    selected = (path or default_path()).expanduser()
    try:
        raw = selected.read_bytes()
    except FileNotFoundError:
        return SHIPPED, SHIPPED_SOURCE
    except OSError as exc:
        raise ReaderListError(f"cannot read the reader list {selected}: {exc}") from exc
    try:
        text = raw.decode("utf-8")
    except UnicodeError as exc:
        raise ReaderListError(f"the reader list {selected} is not UTF-8 text") from exc
    entries = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            entries.append(parse_entry(line))
        except ReaderListError as exc:
            raise ReaderListError(f"{selected}:{number}: {exc}: {line.strip()!r}") from exc
    if not entries:
        raise ReaderListError(f"the reader list {selected} names no entry")
    return tuple(entries), f"machine file {selected}"


@dataclass
class Pick:
    """A reading's readers: each with its source and place, the entries passed over before them, and those left."""
    readers: list[dict]
    passed_over: list[dict]
    remaining: list[tuple[int, Entry]]
    source: str


def reader(entry: Entry, place: int | None, source: str, passed_over: list[dict]) -> dict:
    return {"vendor": entry.vendor, "model": entry.model, "effort": entry.effort, "source": source,
            "place": place, "passed_over": [dict(item) for item in passed_over]}


def pick(entries: tuple[Entry, ...], source: str, count: int, unavailable: Callable[[Entry], str | None], *,
         override: Entry | None = None) -> Pick:
    """The first `count` entries that can launch, a per-issue override first, and each one passed over with why.

    Where fewer entries can launch than are wanted, the first one reads in every seat left. Where none can and
    there is no override, the pick names every entry's reason and launches nothing.
    """
    passed, passing = [], []
    for place, entry in enumerate(entries, 1):
        reason = unavailable(entry)
        if reason is not None:
            passed.append({"place": place, "entry": entry.text(), "reason": reason})
        else:
            passing.append((place, entry))
    chosen: list[tuple[int | None, Entry, str]] = []
    if override is not None:
        chosen.append((None, override, OVERRIDE_SOURCE))
        if count > 1:
            # The second reader is another model, so an override doesn't leave the pair one model by default.
            for place, entry in passing:
                if (entry.vendor, entry.model) == (override.vendor, override.model):
                    passed.append({"place": place, "entry": entry.text(),
                                   "reason": "the same model as the per-issue override"})
    candidates = [(place, entry) for place, entry in passing
                  if override is None or (entry.vendor, entry.model) != (override.vendor, override.model)]
    while len(chosen) < count and candidates:
        place, entry = candidates.pop(0)
        chosen.append((place, entry, source))
    if not chosen:
        raise ReaderListError("no reader on the list can launch: " + "; ".join(
            f"{item['place']}. {item['entry']}: {item['reason']}" for item in passed))
    passed.sort(key=lambda item: item["place"])
    readers = [reader(entry, place, label, [item for item in passed if place is not None and item["place"] < place])
               for place, entry, label in chosen]
    # A seat the first reader fills again was reached by passing over every other entry, so it names them all.
    while len(readers) < count:
        place, entry, label = chosen[0]
        readers.append(reader(entry, place, label, passed))
    return Pick(readers, passed, candidates, source)
