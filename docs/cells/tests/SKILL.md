---
name: tests
description: How a test in this repository declares the programs it may start, what the start checker counts, how to read its failures, and how the ceiling's record changes. Use when writing or changing a test or a fixture that starts a program, when the checker fails a test or the declared total, when recording what tests start, or when a change raises or lowers the ceiling; not for the rules a test must meet, which AGENTS.md carries, and not for the landing procedure.
---

# tests

**Purpose:** carry the procedure behind the rules on tests in `AGENTS.md`, so a session about to declare what a test starts, or answering the checker, does it the way the checker reads it. **Audience:** any session here writing a test or a fixture that starts a program, reading a start failure, or changing the ceiling's record. **Success:** a session that has read this declares a test the checker accepts, can say from a failure what it must change, and records a change to the total that the checker finds lawful.

The rules themselves are the five under "Tests" in `AGENTS.md`; this cell does not restate them.

## Declaring a test

- **A label.** `@pytest.mark.starts(n)` says "this test may start up to n programs", n a positive whole number. It goes on a test function, on a class, or on one case through `pytest.param(..., marks=pytest.mark.starts(n))`.
- **A file's table.** One module-level `PROGRAM_STARTS = {"test_name": n, "TestClass::test_name": n}` names each test it covers, by its name and its class's joined by `::`. Every parametrised case of a test counts at the test's figure. A label on the test wins over its file's entry.
- **Nothing covers a whole file without naming its tests.** A module-level `pytestmark = pytest.mark.starts(...)` is refused, so a new test in a declared file starts at none.
- **A test nothing names declares none**, so a test that starts nothing needs nothing.
- **A fixture wider than one test** (class, module, package or session scope) declares with `may_start(n)` from `lib/tests/program_starts.py`, placed beneath `@pytest.fixture`. Its starts during setup and teardown are charged to it, not to whichever test asked for it first, and it counts once in the total. A function-scoped fixture's starts are the test's.
- **Declare the larger of what the test starts on CI's Windows job, CI's Ubuntu job and locally**, because git launched through `lib/seat_process.py`'s `run_process` is two processes on Windows, where a Python worker starts it, and one on POSIX.

## What counts as a start

From the start of a test's setup to the end of its teardown, the checker counts every program the test's own process starts (the `subprocess.Popen` and `os.system` audit events), plus every git process a launched program ran, read from git's own trace output in a target of the test's own. Where that is read depends on the platform:

- **On Windows**, CI's Windows job and the owner's machine included, the checker points `GIT_TRACE_PERFORMANCE` at a file of the test's own, and counts one git process for each `git command:` line, which git's performance trace writes once for each process, as it exits.
- **On every other platform**, CI's Ubuntu job included, it points `GIT_TRACE2_EVENT` at a folder of the test's own, and counts one git process for each file there, which git's trace2 output writes once for each process, as it starts.

A git the test's process started itself counts once, on either.

The count does not see a program other than git started by a launched program; git run under an environment that drops `GIT_*` names, as `lib/connected_review.py`'s `generated_paths` and that module's allowlisted environments do, or that carries an older test's target; git run by the tests of a child pytest that loads the checker itself, which counts them to its own tests; or a process still starting after the test ended. Counting every process in a test's process tree takes a different instrument, and this checker does not stand in for one.

On Windows it also does not see a git process that is killed before it exits, or one still running when the test's window closes, because neither has written its line; nor one of git's separate helper programs, such as the one that serves an https remote, because each is a process of its own that writes a trace2 file and no `git command:` line. A git the test's own process started that is then killed, or is still running when the window closes, is counted by the audit hook but takes one line off the trace's count without having written one, so it can hide one git a launched program ran in the same window. CI's Ubuntu job counts all of these from trace2, and a test declares the larger of what the places show, so a test that runs on CI's Ubuntu job and outgrows its declaration this way still fails there. For a test that runs on Windows alone, the audit hook still counts what its own process starts, but the gits its launched programs run are counted only by the performance trace, so nothing catches the ones that trace misses.

## Running with the checker

`python tools/dev.py test` (by default the three folders `tools/tests`, `skills` and `lib/tests`, in parallel), `python tools/dev.py test <paths and arguments>` and `python tools/dev.py check` (lint first) load the checker, and CI loads it the same way, with `-p tools.starts.checker`. A bare `python -m pytest ...` loads none of it, and the labels are then inert, which is what an adopter's run from an installed copy does.

Every run with the checker prints `program starts: declared total N, ceiling M` and whether that was the whole suite or part of it.

## What a failure means

- **A test or a wider fixture started more than it declares.** The test fails at teardown, saying how many it started and how many it declares.
- **The declared total does not equal the ceiling.** When a run collects the three folders with nothing deselected or ignored, and without `--lf` or `--sw`, the declared total, every collected test's number plus each used wider fixture's once, must equal the ceiling. Above it is growth; below it, a change lowered the total without lowering the ceiling. On either, no test runs, and the message gives the total, the ceiling and the difference. A run of part of the suite never fails for the total.
- **An unlawful record.** On a whole run, a change file the checker cannot accept is named with what is wrong with it, and no test runs.

For a test over its declaration, or a total above the ceiling, the message gives two branches. A change on the earlier-briefed list declares what its tests start and records a raise for its issue. Any other change meets rule 1: it proves the rule from values so the test starts nothing, or shows the program's answer is what is being proven, declares it and stays within the ceiling; or it carries the owner's word. For a total below the ceiling, every change records the lowering.

A test the change did not touch can fail too, because some tests start a different number of programs from run to run. When the change touched neither the test nor the code it runs, the count varied: run the test again alone under the checker. If it then stays within its declaration, re-run the job, change no declaration, and say so in the pull request, naming the test and both figures. If it is over again, its declaration is too low; correcting it is a raise like any other, and takes the owner's word.

## The ceiling's record

The record lives in `tools/starts/ceiling/`. `start.json` holds the starting figure, the earlier-briefed list (`earlier_briefed`) and the three whole-run folders. Each later change to the total is its own small JSON file, one for each pull request, named for its issue and what it does, such as `1234-merge-the-git-fixtures.json`:

```json
{"issue": 1234, "amount": -12, "reason": "the merge cases read values, not repositories"}
```

The ceiling is the starting figure plus every amount. Separate files keep two pull requests from colliding over one number.

- **A lowering** (a negative amount) needs only its reason.
- **A raise** is lawful only when its issue is on the earlier-briefed list, or when the file carries `"owner_word": {"quote": "...", "time": "...", "where": "..."}`, quoting the owner's word with when and where he gave it.
- **A pull request that lowers the total lowers the ceiling by the same amount in the same pull request**, because the whole-run check fails a total below the ceiling as it fails one above.
- **A pull request adds its own file and changes no other file in the folder.** An edit to `start.json`'s figure or list, or to an earlier change's file, is a raise made outside the record, which the checker can't see because it compares against no other commit; it takes the owner's word quoted in the pull request.

**The earlier-briefed list.** A tradecraft change whose brief the owner affirmed before the checker merged adds its tests the present way, declaring what they start and raising the ceiling by exactly what each of its pull requests adds, recording its issue. The list is `earlier_briefed` in `tools/starts/ceiling/start.json`.

## Recording what tests start

Set `TRADECRAFT_RECORD_STARTS` to a folder. The run then fails nothing for starts, the total or the record, and each worker writes into that folder one JSON line per test (`kind: test`, `id`, `key`, `file`, `starts`) and one per wider fixture's setup and teardown (`kind: fixture`, `id`, `starts`); a fixture's teardown line carries its setup's starts too. Record each place a test runs, CI's Windows job, CI's Ubuntu job and the owner's machine, and declare the largest figure. Raw recordings are never committed; the pull request gives their summary.
