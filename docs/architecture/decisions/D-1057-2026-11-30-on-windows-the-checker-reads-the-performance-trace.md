# D-1057 — On Windows the start checker reads nested git from git's performance trace

**Purpose:** record why the second landing of #1021 makes the start checker read, on Windows, the git processes a launched program ran from git's performance trace instead of trace2, what that count stops seeing, and how the change was shown to count the same processes. **Audience:** a future session changing how the start checker counts, or wondering why the two platforms read different traces. **Success:** that reader can recover what was chosen over what without the issue.

The owner's [amended brief](https://github.com/Grimblaz-and-Friends/tradecraft/issues/1021#issuecomment-7266393933) governs, and this is the second of #1021's landings; it builds part of row 2 and rewords one sentence of row 5's message. The checker it changes landed in [D-1055](D-1055-2026-11-29-tests-declare-the-programs-they-start.md), which it amends without superseding: only where Windows reads nested git, and two sentences of the messages, change. The lane is ordinary / connected, and no panel was bought.

## What was decided

- **Windows reads the performance trace (E1).** For each window the checker points `GIT_TRACE_PERFORMANCE` at a file of the window's own and sets no trace2 variable. A git process is the `git command:` line the performance trace writes once for each process as it exits, recognised by the time stamp, source place and `performance:` that open it, so a command whose arguments span lines or repeat those words counts once, and the trace's other lines count nothing. Which trace a platform reads is decided in one place, `source_for`, from the platform. POSIX keeps `GIT_TRACE2_EVENT` pointed at a folder, unchanged.
- **What Windows stops seeing, said in the cell (E2).** A git killed before it exits, and one still running when its window closes, write no line; a git the test's own process started and then killed takes a line off without having written one, so it can hide one git a launched program ran. CI's Ubuntu job still counts all of these from trace2, and a test declares the larger of what the places show.
- **Proved on the real suite by one paired recording (E3).** One recording of the whole suite on CI's Windows job counted every test and wider fixture both ways from the same processes; the pull request's body carries its summary.
- **Two message sentences corrected (E5).** "the declaration recorded when the checker landed was too low" became "its declaration is too low", because a later change may have written the declaration; "No run passes without a ceiling." became a sentence true of a recording run, which fails nothing.

## What was chosen over what

- **The performance trace on Windows, over trace2 everywhere.** Measured on CI's Windows runner (git 2.56.1, 200 starts a round, seven rounds), trace2 added 18.9 ms to a 41.5 ms `git status` and the performance trace 0.7 ms; with the change CI's Windows job took 48:52 against 59:33 and 61:51 with trace2. The two agreed on 34 command forms on both platforms in the holder's throwaway count, and on the whole suite in the paired recording.
- **Trace2 kept on POSIX, over one source everywhere.** On CI's Ubuntu runner trace2 added 0.33 ms to a 1.6 ms start, so there is little to save; and a line written at exit could come twice or late from a git that forks to detach its maintenance, which no run here ruled out.
- **The performance trace, over git's older `GIT_TRACE`.** The older trace wrote no line for five of the 34 command forms (`--exec-path`, git with no arguments, an unknown command, and each alias's outer process), and one existing test sets that variable itself.
- **One paired recording, over new planted tests.** A new planted test that starts a program would raise the declared total, which takes the owner's word, and one run of the whole suite counted both ways covers more than any planted case; the planted checks already in the suite now run through each platform's trace.
- **Losing a killed or outliving git on Windows, over keeping trace2 there for it.** Every planted check still holds on both CI jobs, and the Ubuntu job still counts those processes.

The tests are in `tools/tests/test_start_checker.py`.
