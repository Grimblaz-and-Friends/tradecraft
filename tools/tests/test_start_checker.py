"""Pins for the start checker: each test held to the programs it declares, and the suite's total to its ceiling.

Design: tools/DESIGN.md#the-start-checker
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))
from tools.starts import checker  # noqa: E402

pytest_plugins = ["pytester"]

RULES = [
    "A test starts another program only when that program's answer is the thing being proven.",
    "Code that decides is handed what it needs as plain values. The code that asks git for those values"
    " is kept separate, so the deciding can be tested without git.",
    "An end-to-end scenario proves a change once, when it is built. What stays in the suite is the"
    " cheapest test that fails when the rule breaks, plus a short named list of whole-run scenarios,"
    " each saying which connection between parts it alone proves.",
    "Cases that differ only in their values share one set of repositories, or need none.",
    "A test that starts a program says so, and one that does it unannounced fails. The suite counts"
    " those starts against a ceiling that can only come down.",
]
FOLDER = Path("tools/starts/ceiling")
TOTAL_LINE = re.compile(r"program starts: declared total (\d+), ceiling (\d+) \((.+)\)")

# Every planted program is this interpreter doing nothing, or running git once.
START = '''
import subprocess, sys
import pytest

def start(code="pass"):
    subprocess.run([sys.executable, "-c", code], stdin=subprocess.DEVNULL, capture_output=True, check=True)

GIT_ONCE = ("import subprocess; subprocess.run(['git', '--version'],"
            " stdin=subprocess.DEVNULL, capture_output=True, check=True)")
'''


def write_record(folder, starting_figure, *changes):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "start.json").write_text(json.dumps(
        {"starting_figure": starting_figure, "earlier_briefed": [981, 1045], "whole_run": ["tests"]}),
        encoding="utf-8")
    for number, change in enumerate(changes):
        (folder / f"change-{number}.json").write_text(json.dumps(change), encoding="utf-8")
    return folder


def run_planted(pytester, *arguments):
    record = write_record(pytester.path / "ceiling", 0)
    return pytester.runpytest_inprocess(
        "-p", "tools.starts.checker", "--start-record", str(record), "-p", "no:cacheprovider", *arguments)


def outcomes(result):
    """Each planted test's failure text by node id, or None where every phase passed."""
    seen = {}
    for report in result.reprec.getreports("pytest_runtest_logreport"):
        if report.failed:
            seen[report.nodeid] = report.longreprtext
        else:
            seen.setdefault(report.nodeid, None)
    return seen


def total_line(result):
    for line in result.outlines:
        match = TOTAL_LINE.search(line)
        if match:
            return int(match[1]), int(match[2]), match[3]
    raise AssertionError("no `program starts` line in:\n" + result.stdout.str())


@pytest.fixture(autouse=True)
def judged(monkeypatch):
    # A recording run of the outer suite must not switch the planted runs to recording too.
    monkeypatch.delenv(checker.RECORDING, raising=False)


# ---------------------------------------------------------------- planted tests, judged in-process

@pytest.mark.starts(10)
def test_each_test_is_held_to_what_it_declares(pytester):
    pytester.makepyfile(test_labels=START + '''
def test_starts_one_undeclared():
    start()

@pytest.mark.starts(1)
def test_starts_one_declares_one():
    start()

@pytest.mark.starts(1)
def test_starts_two_declares_one():
    start()
    start()

def test_starts_nothing():
    pass

@pytest.mark.parametrize("declared", [
    pytest.param(1, marks=pytest.mark.starts(1), id="one"),
    pytest.param(2, marks=pytest.mark.starts(2), id="two"),
])
def test_script_running_git_once(declared):
    start(GIT_ONCE)
''', test_table=START + '''
PROGRAM_STARTS = {"test_named": 1}

def test_named():
    start()

def test_unnamed_starting_nothing():
    pass

def test_unnamed_starting_one():
    start()
''')
    result = run_planted(pytester)
    seen = {nodeid.split("::", 1)[1]: failure for nodeid, failure in outcomes(result).items()}
    assert {name for name, failure in seen.items() if failure is None} == {
        "test_starts_one_declares_one", "test_starts_nothing", "test_script_running_git_once[two]",
        "test_named", "test_unnamed_starting_nothing"}
    assert "started 1 program(s) and declares none" in seen["test_starts_one_undeclared"]
    assert "Rule 5 in AGENTS.md" in seen["test_starts_one_undeclared"]
    assert "started 2 program(s) and declares 1" in seen["test_starts_two_declares_one"]
    assert "started 2 program(s) and declares 1" in seen["test_script_running_git_once[one]"]
    assert "started 1 program(s) and declares none" in seen["test_unnamed_starting_one"]
    # 1 + 1 + 1 + 2 from the labels and 1 from the table: an unnamed test adds nothing.
    assert total_line(result) == (6, 0, checker.NOT_WHOLE)


@pytest.mark.starts(4)
def test_a_wider_fixture_is_held_to_its_own_declaration_once(pytester):
    pytester.syspathinsert(REPOSITORY_ROOT / "lib" / "tests")
    fixture = START + '''
from program_starts import may_start

@pytest.fixture(scope="module")
@may_start({declared})
def two_programs():
    start()
    start()

def test_first(two_programs):
    pass

def test_second(two_programs):
    pass
'''
    pytester.makepyfile(
        test_declares_two=fixture.format(declared=2) + "\ndef test_third(two_programs):\n    pass\n",
        test_declares_one=fixture.format(declared=1))
    result = run_planted(pytester)
    seen = outcomes(result)
    failed = {nodeid for nodeid, failure in seen.items() if failure is not None}
    assert len(seen) == 5 and failed == {"test_declares_one.py::test_first"}
    assert ("The fixture test_declares_one.py::two_programs started 2 program(s) and declares 1"
            in seen["test_declares_one.py::test_first"])
    # Each fixture counts once however many tests use it: 2 + 1.
    assert total_line(result) == (3, 0, checker.NOT_WHOLE)


# ---------------------------------------------------------------- where nested git is read, from values

def performance_line(command, seconds="0.007549100", at="18:31:22.458892", indent=""):
    """One `git command:` line as git 2.50 writes it when a git process exits."""
    return f"{at} trace.c:416             performance: {seconds} s: {indent}git command: {command}\n"


REGIONS = ("18:31:22.453025 read-cache.c:2373       performance: 0.000149000 s:  read cache .git/index\n"
           "18:31:22.456545 read-cache.c:1612       performance: 0.002268400 s:  refresh index\n"
           "18:31:22.456545 unpack-trees.c:2014     performance: 0.000011700 s:    traverse_trees\n")


@pytest.mark.parametrize("text, processes", [
    (performance_line("'C:\\Program Files\\Git\\mingw64\\bin\\git.exe' status"), 1),
    (performance_line("git --version") + performance_line("git fetch origin")
     + performance_line("git index-pack --stdin"), 3),
    (performance_line("git log -1 '--format=first\nsecond\nthird'"), 1),
    (performance_line("git commit -m 'git command: one\n git command: two'"), 1),
    # A git that exits inside one of git's own timed regions, as a checkout whose lazy fetch fails does.
    (REGIONS + performance_line("git checkout --detach HEAD", indent="  "), 1),
    (REGIONS + performance_line("git status"), 1),
    (REGIONS, 0),
    ("", 0),
], ids=["one", "three", "arguments-span-lines", "arguments-repeat-the-words", "exited-inside-a-region",
        "other-lines-count-nothing", "only-other-lines", "empty"])
def test_the_performance_trace_counts_each_git_process_once(text, processes):
    assert checker.git_processes_in(text) == processes


@pytest.mark.parametrize("source", [checker.Trace2(), checker.Performance()], ids=["trace2", "performance"])
def test_an_absent_trace_counts_nothing(tmp_path, source):
    assert source.read(str(tmp_path / "never-written")) == 0


def plant_trace(source, target, processes):
    """What `processes` git processes leave behind in the source's target."""
    if isinstance(source, checker.Trace2):
        os.mkdir(target)
        for number in range(processes):
            Path(target, f"git-{number}").write_text('{"event":"atexit"}\n', encoding="utf-8")
    elif processes:
        Path(target).write_text("".join(performance_line(f"git rev-parse {n}") for n in range(processes)),
                                encoding="utf-8")


@pytest.mark.parametrize("source", [checker.Trace2(), checker.Performance()], ids=["trace2", "performance"])
@pytest.mark.parametrize("popen, traced, direct, nested, count", [
    (0, 0, 0, 0, 0),
    (2, 3, 0, 0, 5),
    # One of the hook's two was a git started with this window's trace, so its trace is not counted again.
    (2, 3, 1, 0, 4),
    # A git the test started and killed left no trace, so it takes off the one a launched program's git left.
    (2, 1, 2, 0, 2),
    (1, 0, 0, 4, 5),
], ids=["nothing", "hook-and-traces", "own-git-once", "own-git-killed", "inner-session"])
def test_a_window_adds_the_hook_the_traces_and_an_inner_session(tmp_path, source, popen, traced, direct,
                                                                 nested, count):
    target = str(tmp_path / "window")
    plant_trace(source, target, traced)
    window = checker.Window(owner=None, target=target)
    window.popen, window.direct_traced, window.nested = popen, direct, nested
    assert window.count(source) == count


@pytest.mark.parametrize("platform, source, variable", [
    ("win32", checker.Performance, "GIT_TRACE_PERFORMANCE"),
    ("linux", checker.Trace2, "GIT_TRACE2_EVENT"),
    ("darwin", checker.Trace2, "GIT_TRACE2_EVENT"),
])
def test_windows_reads_the_performance_trace_and_every_other_platform_trace2(platform, source, variable):
    chosen = checker.source_for(platform)
    assert type(chosen) is source and chosen.variable == variable


# ---------------------------------------------------------------- the whole run

def plant_suite(root):
    """A whole run of `tests` whose labels declare 3 and whose tests start nothing."""
    (root / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    tests = root / "tests"
    tests.mkdir()
    (tests / "test_a.py").write_text(
        "import pytest\n\n@pytest.mark.starts(1)\ndef test_a():\n    pass\n", encoding="utf-8")
    (tests / "test_b.py").write_text(
        'PROGRAM_STARTS = {"test_b": 2}\n\ndef test_b():\n    pass\n', encoding="utf-8")


@pytest.mark.starts(1)
@pytest.mark.parametrize("ceiling, exit_code, said", [
    (4, 1, "is 3 and the ceiling is 4: 1 below it"),
    (2, 1, "is 3 and the ceiling is 2: 1 above it"),
    (3, 0, None),
], ids=["total-below", "total-above", "equal"])
def test_a_whole_run_across_workers_meets_its_ceiling_exactly(tmp_path, ceiling, exit_code, said):
    plant_suite(tmp_path)
    record = write_record(tmp_path / "ceiling", ceiling)
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "tools.starts.checker", "--start-record", str(record),
         "-n", "2", "--dist", "loadfile", "-p", "no:cacheprovider", "tests"],
        cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(REPOSITORY_ROOT)},
        stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert run.returncode == exit_code, run.stdout + run.stderr
    assert f"program starts: declared total 3, ceiling {ceiling} (the whole suite)" in run.stdout
    if said is None:
        assert "2 passed" in run.stdout
    else:
        assert "the declared total does not meet the ceiling" in run.stdout
        assert said in run.stdout


def test_a_run_whose_module_failed_to_collect_is_not_whole(pytester):
    plant_suite(pytester.path)
    (pytester.path / "tests" / "test_c.py").write_text("import a_module_nobody_wrote\n", encoding="utf-8")
    result = run_planted(pytester, "tests")
    assert result.ret == pytest.ExitCode.INTERRUPTED
    assert total_line(result) == (3, 0, checker.NOT_WHOLE)
    assert "does not meet the ceiling" not in result.stdout.str()


def test_part_of_the_suite_is_not_held_to_the_ceiling(pytester):
    plant_suite(pytester.path)
    result = run_planted(pytester, "tests/test_a.py")
    assert result.ret == 0
    assert total_line(result) == (1, 0, checker.NOT_WHOLE)
    assert "does not meet the ceiling" not in result.stdout.str()


# ---------------------------------------------------------------- the record, from values

# From a starting figure of 5: a change that adds two starts brings the total to 7, one that removes one to 4.
@pytest.mark.parametrize("change, total, problem, meets", [
    ({"issue": 981, "amount": 2, "reason": "two git reads"}, 7, None, True),
    ({"issue": 981, "amount": 3, "reason": "two git reads"}, 7, None, False),
    ({"issue": 1021, "amount": 2, "reason": "two git reads"}, 7, "not on the earlier-briefed list", True),
    ({"issue": 1021, "amount": 2, "reason": "two git reads",
      "owner_word": {"quote": "Raise it by two.", "time": "2026-11-29T10:00", "where": "#1021"}}, 7, None, True),
    ({"issue": 1021, "amount": -1, "reason": "proved from values"}, 4, None, True),
], ids=["listed-raise-exact", "listed-raise-too-large", "unlisted-raise", "unlisted-raise-owner-word",
        "lowering"])
def test_a_change_moves_the_ceiling_only_lawfully(tmp_path, change, total, problem, meets):
    record = checker.read_record(write_record(tmp_path, 5, change))
    assert (record.ceiling == total) is meets
    if problem is None:
        assert record.problems == []
    else:
        assert len(record.problems) == 1 and problem in record.problems[0]


@pytest.mark.parametrize("text, problem", [
    (None, "it is missing"),
    ("{not json", "it is not readable JSON"),
    ('{"starting_figure": 5, "earlier_briefed": [981]}', "`whole_run` is absent"),
    ('{"starting_figure": "5", "earlier_briefed": [981], "whole_run": ["tests"]}',
     "`starting_figure` holds the wrong kind of value"),
], ids=["missing", "not-json", "key-absent", "wrong-kind"])
def test_an_unreadable_start_file_names_its_problem(tmp_path, monkeypatch, text, problem):
    monkeypatch.chdir(tmp_path)
    if text is not None:
        (tmp_path / "start.json").write_text(text, encoding="utf-8")
    with pytest.raises(checker.UnreadableRecord) as raised:
        checker.read_record(tmp_path)
    message = str(raised.value)
    assert message.startswith("The ceiling's record can't be read: start.json: " + problem)
    assert message.endswith("A run without a ceiling fails, unless it is recording, which fails nothing."
                            " docs/cells/tests/SKILL.md says what the file holds.")


# ---------------------------------------------------------------- messages, as text

RECORD = checker.Record(starting_figure=5, earlier_briefed=[981, 1045], whole_run=["tests"])
RULE_5_TOTAL = ("Rule 5 in AGENTS.md: the suite counts the starts tests declare against a ceiling that can"
                " only come down.\n")


def test_the_per_test_message_gives_its_three_branches():
    assert checker.per_test_message(2, None, RECORD, FOLDER).startswith(
        "This test started 2 program(s) and declares none.\n")
    assert checker.per_test_message(2, 1, RECORD, FOLDER) == (
        "This test started 2 program(s) and declares 1.\n"
        "Rule 5 in AGENTS.md: a test that starts a program says so, and one that does it unannounced fails.\n"
        "- If your change is on the earlier-briefed list (#981, #1045, in tools/starts/ceiling/start.json):"
        " declare the number it starts, and record a raise for your issue, as"
        " docs/cells/tests/SKILL.md says.\n"
        "- Any other change meets rule 1: prove the rule from values so the test starts nothing, or, where"
        " the program's answer is the thing being proven, declare it and fit it under the ceiling, or carry"
        " the owner's word for a raise, as docs/cells/tests/SKILL.md says.\n"
        "- If your change touched neither this test nor the code it runs, its count varied: run it again alone"
        " under the checker. If it then stays within its declaration, re-run the job, change no declaration,"
        " and say so in the pull request with the test and both figures. If it is over again, its declaration"
        " is too low; correcting it is a raise like any other and takes the owner's word, as"
        " docs/cells/tests/SKILL.md says.")


def test_the_whole_run_message_above_the_ceiling_gives_both_branches_and_the_difference():
    assert checker.total_message(7, RECORD, FOLDER) == (
        "The declared total of program starts is 7 and the ceiling is 5: 2 above it.\n" + RULE_5_TOTAL +
        "- If your change is on the earlier-briefed list (#981, #1045, in tools/starts/ceiling/start.json):"
        " record a raise of exactly 2 for your issue in a new file in tools/starts/ceiling, as"
        " docs/cells/tests/SKILL.md says.\n"
        "- Any other change meets rule 1 and brings the total back to the ceiling, or carries the"
        " owner's word, quoted with its time and place, in its own file in tools/starts/ceiling, as"
        " docs/cells/tests/SKILL.md says.")


def test_the_whole_run_message_below_the_ceiling_asks_for_the_lowering():
    assert checker.total_message(3, RECORD, FOLDER) == (
        "The declared total of program starts is 3 and the ceiling is 5: 2 below it.\n" + RULE_5_TOTAL +
        "- Every change: record the lowering, a new file in tools/starts/ceiling with an amount of -2"
        " for your issue, as docs/cells/tests/SKILL.md says.")


# ---------------------------------------------------------------- without the checker, and the doctrine

@pytest.mark.parametrize("paths", [
    pytest.param(["tools/tests", "skills", "lib/tests"], marks=pytest.mark.starts(1), id="the-repository"),
    pytest.param(["lib/tests/test_brief.py"], marks=pytest.mark.starts(1), id="one-shipped-file"),
    pytest.param(["skills/persist-changes/tests/test_persist.py"], marks=pytest.mark.starts(1),
                 id="one-shipped-skill-file"),
])
def test_the_label_is_known_without_the_checker(paths):
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider",
         "-W", "error::pytest.PytestUnknownMarkWarning", *paths],
        cwd=REPOSITORY_ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True,
        encoding="utf-8", errors="replace")
    assert run.returncode == 0, run.stdout[-4000:] + run.stderr[-4000:]


def test_the_doctrine_states_the_five_rules():
    text = (REPOSITORY_ROOT / "AGENTS.md").read_text(encoding="utf-8")
    section = re.search(r"^## Tests\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    assert section, "AGENTS.md has no `## Tests` section"
    items = re.findall(r"^(\d+)\. (.+?)(?=\n\d+\. |\n\n|\Z)", section[1], re.M | re.S)
    assert [(int(number), " ".join(rule.split())) for number, rule in items] == list(enumerate(RULES, 1))
