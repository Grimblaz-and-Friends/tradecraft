# D-1058 — A Codex machine's builder is launched, not started by hand

**Purpose:** record why the first landing of #1042 has a machine whose builder vendor is Codex launch its builder as a Claude machine does, what bounds and records such a builder, and what was chosen over what. **Audience:** a future session changing how a builder is launched, bounded or reported, or wondering why a Codex builder carries no command check and no file-tool guard. **Success:** that reader can recover the choices without the issue.

The owner's [affirmed brief](https://github.com/Grimblaz-and-Friends/tradecraft/issues/1042#issuecomment-7300431821) governs, and this is the first of its three landings: row 5, the Codex launch, and row 8 as far as this landing's tests go. The pane (rows 2, 3 and 7) and the note (rows 1, 4 and 6) come in later landings. The lane is ordinary / connected, and no panel was bought. It replaces the builder route's Codex builder started by hand, which the design carried since the builder route became the default ([D-1017](D-1017-2026-11-24-the-builder-route-is-the-default.md)), and extends [D-1013](D-1013-2026-11-22-the-builder-route.md), [D-1012](D-1012-2026-11-21-a-builders-own-checks-and-writes.md) and [D-1049](D-1049-2026-11-29-the-builders-lease.md) to Codex without superseding them.

## What was decided

- **The launch.** `run handoff` on a Codex machine starts the builder detached through the launcher, as it does for Claude, on all four launches: the handoff, a `--resume-reason` resume, the send-back and a catch-up. `--by-hand VENDOR:MODEL` stays, for any vendor.
- **What a stretch adds is one path for both vendors.** That covers the stretch variables, the named job, a pointer naming the launch's vendor, the lease, and the before-and-after comparison. Only a Claude session's own runtime controls stay Claude's: the file-tool guard, launch controls, instruction shim, launch settings and keep-warm.
- **Sandbox, writable root, approver.** The builder runs in Codex's workspace sandbox. The dispatch store, where its checks write their records, is the one other folder named writable, and Codex's automatic review approves or declines any step outside it. The owner is asked nothing. The request record's `sandbox` block names all three.
- **One reader of Codex's launch log.** `lib/codex_log.py` serves the wait, the check-in, the comparison's crediting and the readiness reading. The run record lists each decision of Codex's reviewer. The check-in counts approvals and declines, and the release report lists each decline.
- **GitHub and identity.** A Codex builder's own commands go unchecked, and its record and notice say so. The checks it launches are checked. Its own checks run in builder mode on its tree and pointer without a session comparison, and the holder's `CLAUDE_CODE_SESSION_ID` is dropped from its environment.
- **Stopping.** It stops by its lease, as a Claude builder does. A request Codex sends the launcher fails the turn and reads `stretch-stopped` (`launcher-reached-request`), a stop of the builder's own.

## What was chosen over what

- **The builder as a detached launch, over its own session in the app.** The owner chose this on 2026-11-29. The app session had no write bound, comparison or limit.
- **Codex's own reviewer, over putting steps to the owner.** The owner chose this on 2026-11-30 ("Yes, its reviewer"). A builder runs while the owner is away, and a hand-pasted Codex builder already ran with his session's access.
- **Only the dispatch store writable, over naming more or none.** Naming none sends every check's record write to the reviewer. Naming more widens what is written unreviewed. The store also holds the builder's own lease file. A Claude builder's unfenced shell can already write that file, so closing it for both vendors is left to a lease change.
- **The comparison for a Codex stretch, over none.** The sandbox bounds file writes, but a step the reviewer approves outside it is bounded by nothing else; the comparison reports it whoever approved it. It also re-snapshots the pointer after the launcher names the thread, because that write is the launcher's own. No other Codex stage gains a comparison.
- **One log reader, over a parser for each reader.** The stream's kinds change between Codex releases, so an unknown record is skipped in one place.
- **No session comparison for Codex, over borrowing one.** Codex gives its commands no session variable, and the only one they could carry is the holder's, inherited.
- **Proving the launch with three tests that start a program, over more.** These are the rewritten Codex handoff scenario and two launcher tests over the stand-in Codex. Everything else is proven from records. The raise of 90 starts carries the owner's affirmation, and the pull request gives the reason it exceeds the brief's estimate of about 50.

The tests are in `lib/tests/test_dispatch_implementer.py`, `lib/tests/test_handoff_stage.py`, `lib/tests/test_codex_builder_entrance.py`, `lib/tests/test_codex_log.py`, `lib/tests/test_builder_wait.py` and `lib/tests/test_check_in.py`.
