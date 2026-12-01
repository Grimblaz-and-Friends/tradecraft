"""Hold each test to the programs it declares it may start, and the suite's declared total to its ceiling.

Loaded by `tools/dev.py` and CI as `-p tools.starts.checker`; a bare pytest run loads none of it.
Design: tools/DESIGN.md#the-start-checker
"""
from __future__ import annotations

from dataclasses import dataclass, field
import itertools
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

import pytest

RECORD = Path(__file__).resolve().parent / "ceiling"
START_FILE = "start.json"
LABEL = "starts"
FILE_DECLARATION = "PROGRAM_STARTS"
# Set by lib/tests/program_starts.py, which ships, so the name must match it by value.
FIXTURE_ATTRIBUTE = "programs_it_may_start"
RECORDING = "TRADECRAFT_RECORD_STARTS"
PROCEDURE = "docs/cells/tests/SKILL.md"
NOT_WHOLE = "part of the suite"


# ---------------------------------------------------------------- where nested git is read

# The line git's performance trace writes once for each git process, as it exits; its arguments may span lines,
# and it is indented when the process exits inside one of git's own timed regions.
PERFORMANCE_LINE = re.compile(r"^\d{2}:\d{2}:\d{2}\.\d+ \S+:\d+ +performance: \d+\.\d+ s: +git command: ", re.M)


def git_processes_in(text):
    """How many git processes a performance trace's text records."""
    return len(PERFORMANCE_LINE.findall(text))


class Trace2:
    """Git's trace2 event output pointed at a folder, where each git process writes a file of its own."""

    variable = "GIT_TRACE2_EVENT"

    def open(self, target):
        os.mkdir(target)

    def read(self, target):
        try:
            return len(os.listdir(target))
        except OSError:
            return 0

    def remove(self, target):
        shutil.rmtree(target, ignore_errors=True)


class Performance:
    """Git's performance trace pointed at one file, where each git process appends its command line at exit."""

    variable = "GIT_TRACE_PERFORMANCE"

    def open(self, target):
        pass  # git creates the file at its first write; an absent file counts nothing

    def read(self, target):
        try:
            text = Path(target).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return 0
        return git_processes_in(text)

    def remove(self, target):
        try:
            os.remove(target)
        except OSError:
            pass  # a git still running may hold it open; the session's folder goes at the end


def source_for(platform):
    # Trace2 roughly doubles a git start on Windows and costs under a millisecond on POSIX, where a line
    # written at exit could come twice or late from a git that forks to detach.
    return Performance() if platform == "win32" else Trace2()


SOURCE = source_for(sys.platform)


# ---------------------------------------------------------------- counting

def window_count(popen, traced, direct_traced, nested):
    # A git this process started writes a trace too; count that start once.
    return popen + max(0, traced - direct_traced) + nested


class Window:
    """The starts made while one test, or one wider fixture, was the innermost thing running."""

    __slots__ = ("owner", "target", "popen", "direct_traced", "nested")

    def __init__(self, owner, target):
        self.owner = owner
        self.target = target
        self.popen = 0
        self.direct_traced = 0
        self.nested = 0

    def count(self, source=SOURCE):
        return window_count(self.popen, source.read(self.target), self.direct_traced, self.nested)


_windows: list[Window] = []
_targets = itertools.count()
_trace_root: str | None = None
# What to put back once no window is open; inside a child pytest this is its parent test's target.
_trace_before = os.environ.get(SOURCE.variable)
_hooked = False
# Sessions alive in this process; a pytester session nests inside an outer one and shares the windows.
_live: set[int] = set()


def _program(executable, argv):
    if executable is None:
        if isinstance(argv, (str, bytes)):
            argv = argv.split()
        argv = list(argv) if argv is not None else []
        executable = argv[0] if argv else ""
    name = os.fsdecode(os.fspath(executable)).replace("\\", "/").rsplit("/", 1)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def _traced_here(env, target):
    variable = SOURCE.variable
    if env is None:
        return os.environ.get(variable) == target
    value = env.get(variable, env.get(variable.encode(), None)) if hasattr(env, "get") else None
    return value is not None and os.fsdecode(value) == target


def _audit(event, args):
    if event == "subprocess.Popen":
        if _windows:
            window = _windows[-1]
            window.popen += 1
            executable, argv, _cwd, env = args
            # An odd Popen argument must never break the test's own launch; a miss only counts that git twice.
            try:
                if _program(executable, argv) == "git" and _traced_here(env, window.target):
                    window.direct_traced += 1
            except (TypeError, ValueError):
                pass
    elif event == "os.system" and _windows:
        _windows[-1].popen += 1


def _install():
    global _hooked, _trace_root
    if _trace_root is None:
        parent = os.environ.get("PYTEST_DEBUG_TEMPROOT") or tempfile.gettempdir()
        _trace_root = tempfile.mkdtemp(prefix="tradecraft-starts-", dir=parent)
    if not _hooked:
        # An audit hook can't be removed, so one per process serves every session in it.
        sys.addaudithook(_audit)
        _hooked = True


def _open(owner):
    target = os.path.join(_trace_root, str(next(_targets)))
    SOURCE.open(target)
    window = Window(owner, target)
    _windows.append(window)
    os.environ[SOURCE.variable] = target
    return window


def _close(window):
    if window not in _windows:
        return 0
    _windows.remove(window)
    if _windows:
        os.environ[SOURCE.variable] = _windows[-1].target
    elif _trace_before is None:
        os.environ.pop(SOURCE.variable, None)
    else:
        os.environ[SOURCE.variable] = _trace_before
    count = window.count()
    SOURCE.remove(window.target)
    # A session run inside a test (pytester) starts programs on that test's behalf.
    for lower in reversed(_windows):
        if lower.owner is not window.owner:
            lower.nested += count
            break
    return count


# ---------------------------------------------------------------- the record

@dataclass
class Record:
    starting_figure: int
    earlier_briefed: list[int]
    whole_run: list[str]
    changes: list[tuple[str, dict]] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)

    @property
    def ceiling(self):
        return self.starting_figure + sum(
            change["amount"] for _name, change in self.changes if isinstance(change.get("amount"), int))


def _whole_number(value):
    return isinstance(value, int) and not isinstance(value, bool)


def change_problems(name, change, earlier_briefed):
    """What makes one change file unlawful; empty when it is lawful."""
    problems = []
    if not isinstance(change, dict):
        return [f"{name}: not a JSON object"]
    issue, amount, reason = change.get("issue"), change.get("amount"), change.get("reason")
    if not _whole_number(issue) or issue <= 0:
        problems.append(f"{name}: `issue` must be the issue number")
    if not _whole_number(amount) or amount == 0:
        problems.append(f"{name}: `amount` must be a whole number other than 0")
    if not isinstance(reason, str) or not reason.strip():
        problems.append(f"{name}: `reason` must say why")
    unknown = set(change) - {"issue", "amount", "reason", "owner_word"}
    if unknown:
        problems.append(f"{name}: unknown fields {', '.join(sorted(unknown))}")
    word = change.get("owner_word")
    if word is not None and not (isinstance(word, dict) and all(
            isinstance(word.get(part), str) and word[part].strip() for part in ("quote", "time", "where"))):
        problems.append(f"{name}: `owner_word` needs `quote`, `time` and `where`")
    if _whole_number(amount) and amount > 0 and not problems:
        if issue not in earlier_briefed and word is None:
            problems.append(
                f"{name}: a raise of {amount} for #{issue}, which is not on the earlier-briefed list"
                " and quotes no word of the owner's")
    return problems


class UnreadableRecord(Exception):
    """The record's start file can't give a ceiling, so no judged run may pass on a made-up one."""


def _read_start(folder):
    path = folder / START_FILE
    try:
        start = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        problem = "it is missing"
    except (OSError, ValueError) as exc:
        problem = f"it is not readable JSON ({exc})"
    else:
        if not isinstance(start, dict):
            problem = "it is not a JSON object"
        else:
            lawful = {
                "starting_figure": _whole_number(start.get("starting_figure")),
                "earlier_briefed": isinstance(start.get("earlier_briefed"), list)
                and all(_whole_number(issue) for issue in start["earlier_briefed"]),
                "whole_run": isinstance(start.get("whole_run"), list)
                and all(isinstance(entry, str) for entry in start["whole_run"]),
            }
            problems = [f"`{key}` is absent" if key not in start else f"`{key}` holds the wrong kind of value"
                        for key, ok in lawful.items() if not ok]
            if not problems:
                return start
            problem = "; ".join(problems)
    raise UnreadableRecord(
        f"The ceiling's record can't be read: {_shown(path)}: {problem}.\n"
        f"A run without a ceiling fails, unless it is recording, which fails nothing. {PROCEDURE} says"
        " what the file holds.")


def read_record(folder):
    folder = Path(folder)
    start = _read_start(folder)
    record = Record(start["starting_figure"], list(start["earlier_briefed"]), list(start["whole_run"]))
    for path in sorted(folder.glob("*.json")):
        if path.name == START_FILE:
            continue
        try:
            change = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            record.problems.append(f"{path.name}: {exc}")
            continue
        problems = change_problems(path.name, change, record.earlier_briefed)
        record.problems.extend(problems)
        if isinstance(change, dict):
            record.changes.append((path.name, change))
    return record


# ---------------------------------------------------------------- messages

def _listed(record):
    return ", ".join(f"#{issue}" for issue in record.earlier_briefed) or "none"


def per_test_message(started, declared, record, record_folder, subject="This test", noun="test"):
    said = "declares none" if declared is None else f"declares {declared}"
    return (
        f"{subject} started {started} program(s) and {said}.\n"
        "Rule 5 in AGENTS.md: a test that starts a program says so, and one that does it unannounced fails.\n"
        f"- If your change is on the earlier-briefed list ({_listed(record)}, in "
        f"{_shown(record_folder)}/{START_FILE}): declare the number it starts, and record a raise"
        f" for your issue, as {PROCEDURE} says.\n"
        "- Any other change meets rule 1: prove the rule from values so the test starts nothing, or, where"
        " the program's answer is the thing being proven, declare it and fit it under the ceiling, or carry"
        f" the owner's word for a raise, as {PROCEDURE} says.\n"
        f"- If your change touched neither this {noun} nor the code it runs, its count varied: run it again alone"
        " under the checker. If it then stays within its declaration, re-run the job, change no declaration,"
        f" and say so in the pull request with the {noun} and both figures. If it is over again, its"
        " declaration is too low; correcting it is a raise like any other and takes the owner's word,"
        f" as {PROCEDURE} says.")


def total_message(total, record, record_folder):
    ceiling = record.ceiling
    difference = abs(total - ceiling)
    head = (f"The declared total of program starts is {total} and the ceiling is {ceiling}: "
            f"{difference} {'above' if total > ceiling else 'below'} it.\n"
            "Rule 5 in AGENTS.md: the suite counts the starts tests declare against a ceiling that can"
            " only come down.\n")
    where = _shown(record_folder)
    if total > ceiling:
        return head + (
            f"- If your change is on the earlier-briefed list ({_listed(record)}, in {where}/{START_FILE}):"
            f" record a raise of exactly {difference} for your issue in a new file in {where}, as"
            f" {PROCEDURE} says.\n"
            "- Any other change meets rule 1 and brings the total back to the ceiling, or carries the"
            f" owner's word, quoted with its time and place, in its own file in {where}, as {PROCEDURE} says.")
    return head + (
        f"- Every change: record the lowering, a new file in {where} with an amount of -{difference}"
        f" for your issue, as {PROCEDURE} says.")


def record_message(record, record_folder):
    return ("The ceiling's record is unlawful:\n" + "\n".join(f"- {problem}" for problem in record.problems)
            + f"\nSee {PROCEDURE} for what a change file may say ({_shown(record_folder)}).")


def _shown(record_folder):
    try:
        return Path(record_folder).resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return Path(record_folder).as_posix()


# ---------------------------------------------------------------- declarations

class Unlawful(Exception):
    pass


def _value(mark):
    if len(mark.args) != 1 or mark.kwargs or not _whole_number(mark.args[0]) or mark.args[0] < 1:
        raise Unlawful("a `starts` label takes one positive whole number")
    return mark.args[0]


def declaration_key(item):
    classes = [node.name for node in item.listchain() if isinstance(node, pytest.Class)]
    return "::".join([*classes, getattr(item, "originalname", item.name)])


def declared(item):
    """The number this test declares, or None when nothing names it."""
    for node, mark in item.iter_markers_with_node(LABEL):
        if isinstance(node, (pytest.Module, pytest.Package, pytest.Session)):
            raise Unlawful("a `starts` label on a whole file is not a declaration;"
                           f" name each test in the file's {FILE_DECLARATION}")
        return _value(mark)
    table = getattr(getattr(item, "module", None), FILE_DECLARATION, None)
    if table is None:
        return None
    if not isinstance(table, dict):
        raise Unlawful(f"{FILE_DECLARATION} maps test names to numbers")
    value = table.get(declaration_key(item))
    if value is None:
        return None
    if not _whole_number(value) or value < 1:
        raise Unlawful(f"{FILE_DECLARATION}[{declaration_key(item)!r}] must be a positive whole number")
    return value


def fixture_declared(fixturedef):
    value = getattr(fixturedef.func, FIXTURE_ATTRIBUTE, None)
    if value is not None and (not _whole_number(value) or value < 1):
        raise Unlawful(f"fixture {fixturedef.argname!r} must declare a positive whole number")
    return value


def _fixture_name(fixturedef):
    base = fixturedef.baseid or "<conftest>"
    return f"{base}::{fixturedef.argname}"


def _used_fixtures(item):
    info = getattr(item, "_fixtureinfo", None)
    if info is None:
        return []
    used = []
    for name in item.fixturenames:
        definitions = info.name2fixturedefs.get(name)
        if definitions and definitions[-1].scope != "function":
            used.append(definitions[-1])
    return used


# ---------------------------------------------------------------- the plugin

def pytest_addoption(parser):
    parser.getgroup("starts").addoption(
        "--start-record", default=None,
        help="the ceiling's record folder (default: the one beside the checker)")


def pytest_configure(config):
    config.addinivalue_line("markers", "starts(n): this test may start up to n programs")
    config.pluginmanager.register(StartChecker(config), "start-checker")


class StartChecker:
    def __init__(self, config):
        self.config = config
        self.record_folder = Path(config.getoption("start_record") or RECORD)
        self.recording = os.environ.get(RECORDING)
        self.worker = getattr(config, "workerinput", None) is not None
        self.declared = {}
        self.unlawful = {}
        self.windows = {}
        self.pending = {}
        self.fixtures = {}
        self.current = None
        self.others_deselected = 0
        self.summary = None
        self.from_workers = []
        self.log = None
        _live.add(id(self))
        _install()

    # -- collection: the declared total and the whole-run check

    def pytest_deselected(self, items):
        self.others_deselected += len(items)

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, session, config, items):
        total, seen = 0, set()
        for item in items:
            try:
                value = declared(item)
            except Unlawful as exc:
                self.unlawful[item.nodeid] = str(exc)
                value = None
            self.declared[item.nodeid] = value
            total += value or 0
            for fixturedef in _used_fixtures(item):
                if id(fixturedef) in seen:
                    continue
                seen.add(id(fixturedef))
                try:
                    total += fixture_declared(fixturedef) or 0
                except Unlawful as exc:
                    self.unlawful[item.nodeid] = str(exc)
        try:
            record = read_record(self.record_folder)
        except UnreadableRecord as exc:
            self._fail_collection(config, items, str(exc), total, None, False)
            return
        whole = self._whole_run(session, config, record)
        failure = None
        if whole and record.problems:
            failure = record_message(record, self.record_folder)
        elif whole and total != record.ceiling:
            failure = total_message(total, record, self.record_folder)
        self._fail_collection(config, items, failure, total, record.ceiling, whole)

    def _fail_collection(self, config, items, failure, total, ceiling, whole):
        if failure and not self.recording:
            # A wrong ceiling is cheapest to see before any test runs.
            config.hook.pytest_deselected(items=list(items))
            items[:] = []
        self.summary = {"total": total, "ceiling": ceiling, "whole": whole, "failure": failure}

    def _whole_run(self, session, config, record):
        # --lf and --sw narrow the run in hooks that may run after this one, so they are never whole;
        # nor is a run where a module failed to collect, whose own error is the failure to show.
        if (self.others_deselected or session.testsfailed or config.getoption("ignore")
                or config.getoption("ignore_glob") or config.getoption("lf", False)
                or config.getoption("stepwise", False)):
            return False
        here = Path(config.invocation_params.dir)
        try:
            asked = {(here / argument).resolve() for argument in config.args}
        except (OSError, ValueError):
            return False
        return asked == {(config.rootpath / folder).resolve() for folder in record.whole_run}

    # -- the per-test window, from setup to teardown

    @pytest.hookimpl(wrapper=True, tryfirst=True)
    def pytest_runtest_protocol(self, item, nextitem):
        self.current = item
        self.windows[item.nodeid] = _open(self)
        try:
            return (yield)
        finally:
            leftover = self.windows.pop(item.nodeid, None)
            if leftover is not None:
                _close(leftover)
            self.current = None

    @pytest.hookimpl(wrapper=True)
    def pytest_fixture_setup(self, fixturedef, request):
        if fixturedef.scope == "function":
            return (yield)
        window = _open(self)
        try:
            result = yield
        finally:
            self._charge(fixturedef, _close(window), fresh=True)
        fixturedef.addfinalizer(lambda: self._resume(fixturedef))
        return result

    def _resume(self, fixturedef):
        # Runs first among the fixture's finalizers; post_finalizer runs last.
        self.fixtures[id(fixturedef)]["window"] = _open(self)

    def pytest_fixture_post_finalizer(self, fixturedef, request):
        state = self.fixtures.get(id(fixturedef))
        if state is None or state.get("window") is None:
            return
        window, state["window"] = state["window"], None
        self._charge(fixturedef, _close(window), fresh=False)

    def _charge(self, fixturedef, count, fresh):
        state = self.fixtures.setdefault(id(fixturedef), {"count": 0, "window": None, "reported": False})
        if fresh:
            state["count"], state["reported"] = 0, False
        state["count"] += count
        name = _fixture_name(fixturedef)
        if self.recording:
            self._write({"kind": "fixture", "id": name, "starts": state["count"]})
            return
        try:
            limit = fixture_declared(fixturedef)
        except Unlawful as exc:
            self._pend(str(exc))
            return
        if state["count"] > (limit or 0) and not state["reported"]:
            # A setup overrun must not fail a second test again at the fixture's teardown.
            state["reported"] = True
            self._pend(per_test_message(state["count"], limit, read_record(self.record_folder),
                                    self.record_folder, subject=f"The fixture {name}", noun="fixture"))

    def _pend(self, message):
        if self.current is not None:
            self.pending.setdefault(self.current.nodeid, []).append(message)

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_makereport(self, item, call):
        report = yield
        if call.when != "teardown":
            return report
        window = self.windows.pop(item.nodeid, None)
        started = _close(window) if window is not None else 0
        limit = self.declared.get(item.nodeid)
        problems = self.pending.pop(item.nodeid, [])
        if self.recording:
            self._write({"kind": "test", "id": item.nodeid, "key": declaration_key(item),
                         "file": item.location[0], "starts": started})
            return report
        if item.nodeid in self.unlawful:
            problems.insert(0, self.unlawful[item.nodeid])
        elif started > (limit or 0):
            problems.insert(0, per_test_message(started, limit, read_record(self.record_folder),
                                            self.record_folder))
        if problems:
            report.outcome = "failed"
            report.longrepr = "\n\n".join(problems)
        return report

    def _write(self, entry):
        if self.log is None:
            folder = Path(self.recording)
            folder.mkdir(parents=True, exist_ok=True)
            worker = (getattr(self.config, "workerinput", None) or {}).get("workerid", "main")
            self.log = open(folder / f"starts-{os.getpid()}-{worker}.jsonl", "a", encoding="utf-8")
        self.log.write(json.dumps(entry) + "\n")

    # -- the end of the run

    @pytest.hookimpl(optionalhook=True)
    def pytest_testnodedown(self, node, error):
        summary = getattr(node, "workeroutput", {}).get("start_summary")
        if summary is not None:
            self.from_workers.append(summary)

    def pytest_sessionfinish(self, session, exitstatus):
        if self.worker:
            self.config.workeroutput["start_summary"] = self.summary
            return
        if self.summary is None and self.from_workers:
            # Every worker collects the whole run, so any one worker's figures are the run's.
            self.summary = self.from_workers[0]
        if self.summary and self.summary["failure"] and not self.recording:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    def pytest_terminal_summary(self, terminalreporter):
        if self.worker or self.summary is None:
            return
        summary = self.summary
        scope = "the whole suite" if summary["whole"] else NOT_WHOLE
        ceiling = "unreadable" if summary["ceiling"] is None else summary["ceiling"]
        terminalreporter.write_line(
            f"program starts: declared total {summary['total']}, ceiling {ceiling} ({scope})")
        if summary["failure"]:
            if self.recording:
                terminalreporter.write_line("recording: the whole-run check fails nothing")
            heading = ("the ceiling's record can't be read" if summary["ceiling"] is None
                       else "the declared total does not meet the ceiling")
            terminalreporter.write_sep("=", heading, red=True)
            terminalreporter.write_line(summary["failure"])

    def pytest_unconfigure(self, config):
        global _trace_root
        if self.log is not None:
            self.log.close()
        _live.discard(id(self))
        if not _live and not _windows and _trace_root is not None:
            shutil.rmtree(_trace_root, ignore_errors=True)
            _trace_root = None
