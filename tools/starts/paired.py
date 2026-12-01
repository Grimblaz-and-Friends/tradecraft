"""TEMPORARY (#1021 E3, removed before ready): count every window by trace2 files and by performance lines.

Loaded beside the checker as `-p tools.starts.paired` in a recording run; it leaves the checker's own count
untouched and adds to each recorded line a `pair` holding both figures from the same processes.
"""
import json
import os
from pathlib import Path

from tools.starts import checker

PRIMARY = checker.SOURCE
OTHER = checker.Trace2() if isinstance(PRIMARY, checker.Performance) else checker.Performance()
_before = os.environ.get(OTHER.variable)
_pairs = {}
_stack = []
_last = None
_open, _close, _write = checker._open, checker._close, checker.StartChecker._write


def _trace2_files(folder):
    """Each trace2 file's command, and whether its process reached its atexit event."""
    found = []
    try:
        names = os.listdir(folder)
    except OSError:
        return found
    for name in names:
        try:
            text = Path(folder, name).read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        argv, exited, events = None, False, []
        for line in text.splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            events.append(event.get("event"))
            if event.get("event") == "start":
                argv = event.get("argv")
            elif event.get("event") == "atexit":
                exited = True
        found.append({"argv": argv, "exited": exited, "events": events[-3:]})
    return found


def paired_open(owner):
    window = _open(owner)
    target = window.target + ".pair"
    OTHER.open(target)
    _pairs[id(window)] = target
    _stack.append(target)
    os.environ[OTHER.variable] = target
    return window


def paired_close(window):
    global _last
    target = _pairs.pop(id(window), None)
    if target is None:
        return _close(window)
    _stack.remove(target)
    if _stack:
        os.environ[OTHER.variable] = _stack[-1]
    elif _before is None:
        os.environ.pop(OTHER.variable, None)
    else:
        os.environ[OTHER.variable] = _before
    trace2, performance = (target, window.target) if isinstance(OTHER, checker.Trace2) else (window.target, target)
    files = _trace2_files(trace2)
    try:
        text = Path(performance).read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    lines = checker.git_processes_in(text)
    popen, direct, nested = window.popen, window.direct_traced, window.nested
    count = _close(window)
    OTHER.remove(target)
    unexited = [{"argv": f["argv"], "events": f["events"]} for f in files if not f["exited"]]
    pair = {"trace2": checker.window_count(popen, len(files), direct, nested),
            "performance": checker.window_count(popen, lines, direct, nested),
            "files": len(files), "lines": lines, "direct": direct, "unexited": unexited}
    if lines != len(files) - len(unexited):
        pair["commands"] = [f["argv"] for f in files]
        pair["performance_text"] = text[-4000:]
    _last = pair
    return count


def paired_write(self, entry):
    global _last
    if _last is not None:
        entry, _last = {**entry, "pair": _last}, None
    _write(self, entry)


if os.environ.get(checker.RECORDING):
    checker._open, checker._close, checker.StartChecker._write = paired_open, paired_close, paired_write
