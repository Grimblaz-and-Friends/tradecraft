# D-1068 — The merge obligation decides from values, and its tests stop building repositories for each case

**Purpose:** record why the third landing of #1021 rearranges the merge-obligation code so that each decision takes plain values, how the tests of `lib/tests/test_merge_obligation.py` were rewritten, and what showed no protection was lost. **Audience:** a future session changing the merge obligation or the catch-up's version handling, or rewriting another heavy test file under the rules in `AGENTS.md`. **Success:** that reader can recover what was chosen over what without the issue.

The owner's [amended brief](https://github.com/Grimblaz-and-Friends/tradecraft/issues/1021#issuecomment-7266393933) governs; this landing carries row 3, the validation, for the first of its two files, under the plan settled on #1021. The lane is ordinary / connected, and no panel was bought.

## What was decided

- **Deciding apart from asking (V-A).** Each decision the composition and the catch-up make is a function of plain values in `lib/work.py`: whether the pull request can take an obligation, whether the pinned base is sound, what the dry merge said, what a conflict in the declared version file amounts to, what the version owes after the merge, and the obligation itself. The functions other files call or patch keep their names and arguments and only ask, hand the answer on and ask again where a decision needs more. A run asks the same questions in the same order but for two reads that repeated an earlier one: composition hands its read of the base's declared file to the version decision, and the version decision reads the merged declared file once. `lib/DESIGN.md#the-merge-obligation` holds the decisions by name.
- **What each old test became (V-B).** The old file's 25 tests, 113 cases, each built its own holder, implementation and origin and drove the whole entrance. Fifteen tests became values tests in full. Ten were kept as whole runs, some narrowed to the case that alone proves what only real Git or the real persist script answers, with their assertions unchanged; their other cases were removed as duplicates of the values tests that now prove the same rule. The file names each kept test, and the connection it alone proves, in its `WHOLE_RUNS` table, and the pull request's body maps every old case to its end.
- **The composition is run over Git's recorded answers.** `lib/tests/merge_obligation_git.json` holds what real Git and the stand-in GitHub answered the composition in 30 scenarios, recorded from the old tests' own fixtures. A stand-in hands those answers back in the recorded order, so a run that asks other questions, or asks them in another order, fails; each old refusal case is the same answer altered as the old test altered it. The kept whole runs are where real Git still has to print the shapes recorded.
- **The kept whole runs copy one template.** One module-scoped template, built under a Git configuration of its own, holds the holder, its linked implementation, their origin and the registration; each run copies it and rewrites the four files that record absolute paths. The kept runs' stand-in for GitHub reads the two tips it reports from Git's ref files where they are loose.
- **The proof was the planted-bug comparison.** A seat that wrote none of the new tests planted bugs in the functions the old tests ran and compared what the old tests and the tests at the head caught; its return is posted on #1021.

## What was chosen over what

- **Decisions in `lib/work.py`, over a new module.** The decisions raise the entrance's own errors and are patched by name from other test files; a module of their own would have needed its own errors and a second import path for each.
- **Asking the owing count whether it needs the field check, over copying its condition.** Running `version_policy.owing` once with no answer keeps one statement of when the declared file's field matters.
- **Recorded answers in order, over a stand-in that answers any question.** An order-checking stand-in also proves the sequence's questions did not change, which the rearrangement promised.
- **A template copied per run, over sharing one set of repositories across runs.** The kept runs change their repositories, so a shared set would make each depend on the others' order.

The tests are in `lib/tests/test_merge_obligation.py`.
