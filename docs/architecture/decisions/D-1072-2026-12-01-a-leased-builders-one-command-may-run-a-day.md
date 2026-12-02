# D-1072 — A leased builder's one command may run a day

**Purpose:** record why #1059 sets a leased builder's one-command limit apart from its lease, refuses a check too long for that limit, and names the builder's running step at a check-in, and what was chosen over what. **Audience:** a future session changing `lib/lease.py`, the launch helpers in `lib/dispatch_lifecycle.py`, builder mode's window in `lib/work.py`, or the running step in `lib/builder_wait.py` and `lib/check_in.py`. **Success:** that reader can recover each choice without the issue.

The owner's [affirmed brief](https://github.com/Grimblaz-and-Friends/tradecraft/issues/1059#issuecomment-7326502976) governs. The holder wrote the plan, a cold seat [settled it](https://github.com/Grimblaz-and-Friends/tradecraft/issues/1059#issuecomment-7329454609), and its decisions are L-A to L-F. The lane is ordinary / connected, and no panel was bought.

This record amends [D-1049](D-1049-2026-11-29-the-builders-lease.md) where its launch notice and command ceiling took the lease's length: the allocation still does, and the ceiling now takes the lease block's command figure. Every other call of D-1049 stands.

## The fault

The launcher set a builder's one-command limit from the time it gave the launch. Since the lease, that time was the lease's first two hours, and renewals never moved it. So a check a settled plan needed longer than two hours could not be given its time. On 2026-12-01, #1021's builder lost two runs of one such check. One was cut by a bound the builder put on the command to fit that limit, and the other by a check limit it shortened to fit. Each lost its seat's work and brought an ask to the owner ([the evidence](https://github.com/Grimblaz-and-Friends/tradecraft/issues/1059#issuecomment-7326254196)).

## Calls

- **C1. A leased builder's one command may run a day, set apart from the lease** (row 1, L-A; the owner chose this shape, "A", over running long checks detached from the builder).
  - Three bounds already stop a stuck builder: the lease stops one nobody renews, each check stops at its own limit, and every other command keeps the shell's two-minute default unless the builder asks for more.
  - So the ceiling no longer needs to be the lease. A day is far past any check planned so far and still ends a stuck command within the day.
  - The holder's probe showed the Claude CLI the builders launch enforces the limit a launch sets and runs one command past two hours under a builder's flags with a day's limit ([L0](https://github.com/Grimblaz-and-Friends/tradecraft/issues/1059#issuecomment-7329432981)).
- **C2. The figure travels in the lease block** (L-A). `COMMAND_SECONDS` sits beside `LEASE_SECONDS`, and the entrance writes it as `command_seconds`. A fixture writes a short figure as it writes a short lease, and an adopter has no setting to turn. A block from before it reads as the lease's own seconds, so an older launch's record reads as it did.
- **C3. Only the command ceiling moves** (L-A).
  - The helpers take a separate command figure. A leased builder's allocation, its recorded `recipient_allocation_seconds` and its process timeout stay the lease's, because the lease, not the command limit, governs those.
  - Only a leased launch passes a figure, so every other launch's environment, notice and controls are byte for byte what they were.
  - The leased notice names the day and says that only the entrance's checks get a timeout longer than the lease. It gives the timeout a check's command needs, its limit plus its cap plus the most its reserve can be, because the entrance cannot see the timeout a builder gives that command. For `run cold-reader` that timeout is the whole limit, since a replacement reader can return after the window time, inside the limit (the second use session on #1072, F1).
- **C4. A check too long for the ceiling is refused at its window** (row 2, L-B).
  - Without the refusal, the shell would cut such a check only at the end of its whole run, with nothing posted. A refusal at the start costs seconds and names the longest limit that fits.
  - The deciding is a function of plain values, and the code that reads the launch's request record is apart from it.
  - It compares against the ceiling the launcher recorded, not the environment and not the builder's command timeout. A hand-started builder's record names no ceiling and is not compared.
  - A record that cannot be read refuses nothing, because the guard saves a wasted run and builder mode has already proved the builder's identity.
  - A later cold-reader launch takes the stage's whole limit from its own start, so the window bounds only the first. Such a launch is refused the same way when the run's time so far plus its own latest return would pass the ceiling (CodeRabbit on #1072).
  - The refusal says that a check which fits only below its plan's figure is a `cannot-launch` stop, not a shorter check, because a shorter limit runs a different check from the one the plan settled (the use session on #1072, F1).
- **C5. A check-in names the builder's running step and the time it was given** (row 3, L-C).
  - A builder waiting hours on one check pushes nothing and posts nothing. Once a command may run a day, a quiet builder renewed at every check-in could be a stuck command.
  - A check is recognised from its command, `work.py run STAGE`, and its limit and cap are read from that command's own flags. So the check-in makes no new read of a stage's records.
  - Only the builder's own step counts, not a helper's, except that a check a helper runs inside that step is the check the builder waits on (the connected reviewer on #1072).
  - A stopped launch's step is not running, so a crashed builder's reading names no stuck step that would send its restart to the owner.
  - Each running time is judged less the standby since the builder started: its wall time less the run record's awake time. The lease counts only awake time, and a sleep would otherwise make a working step stuck (Greptile and the connected reviewer on #1072). That figure can only understate a step's awake time, so the rule errs toward renewing a step that the lease and its own timeout still bound.
- **C6. A stuck step is held and asked about, as a loop is** (row 3).
  - A stuck step is a check past its latest return, which the entrance would have stopped, or any other step past the lease, which nothing else should need.
  - A check inside its latest return is never named, however long it has run.
  - The holder holds rather than ends, because a hold costs at most the rest of a lease, while a wrong end costs the hours of a builder that was working.
- **C7. The use session meets builder mode in process** (L-F). A consumer's session may not start a launcher. So the fixture holds a builder as the entrance holds one, and runs the entrance's own window and refusal before stopping where a stand-in has nothing to answer.

The tests are:
- `lib/tests/test_check_length.py`: the fit, the longest limit and the refusal through `_run_entry`;
- `lib/tests/test_running_step.py`: the step's command, recognition, the running line, the stuck step and the fixture's readings;
- `lib/tests/test_launch_controls.py`: the helpers and the notice;
- `lib/tests/test_lease.py`: the block, and a leased launch's captured ceiling.

None starts a program beyond what the file already declared.

## Rejected

- Running long checks detached from the builder, over a longer command limit (C1).
- Raising the lease itself, which would also slow the stop of a builder nobody renews (C1).
- A ceiling read from the environment, or from the builder's own command timeout (C4).
- A new read of each stage's records at a check-in, over recognising a check from its command (C5).
- Ending a stuck step's builder at once (C6).

## Not this

- What a check cut at its own limit leaves behind.
- A builder started by hand, and a Codex builder's command limit.
- The one-command limits of seats, authors and every other launch without a lease.
- The entrance reading the timeout a builder gave a check's command.
- Amending a settled plan after its handoff.
- Background work in launched sessions, which stays off.
