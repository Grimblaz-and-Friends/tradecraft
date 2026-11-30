# D-1050 — A first reading has two readers from one ordered list, and each flag kind is defined

**Purpose:** record why the second instalment of #981 reads a change's first reading with two readers, where every reader's model comes from, why each flag kind now carries a line in the reader's instructions, and why the Codex defaults moved. **Audience:** a future session changing the `cold-reader` stage, its reading record, the reader list or the flag kinds. **Success:** that reader can recover what was chosen over what without the issue.

The owner's [affirmed brief](https://github.com/Grimblaz-and-Friends/tradecraft/issues/981#issuecomment-7251149821) governs. This instalment builds its rows 1, 2, 5 and 6; rows 3 and 4 landed in [D-1046](D-1046-2026-11-26-a-reread-checks-the-fixes.md), whose calls all stand. The plan was [settled on the cap route](https://github.com/Grimblaz-and-Friends/tradecraft/issues/981#issuecomment-7251549074). The lane is ordinary / connected, and no panel was bought.

## What was chosen over what

- **Two readers make the first reading at once (row 1), over one reader.** The owner's ruling: "let's go with 2 readers - it's easier to measure and reduce than know if there is value adding later without a 2nd reader." The holder had recommended one. Under D-1046 the first reading is the only time the whole change is read for its reasons, and a past change's second reading found about as much again as its first.
- **The readers come from one ordered list (row 2), over a pairing rule per vendor.** The owner: "The list." One list and one rule reuse what the seat launcher already has: a vendor on hold until its limit resets, and a launch that comes back unavailable. The shipped list is the owner's: Claude Opus 5.5 at `xhigh`, GPT-6.2 Sol at `xhigh`, Claude Fable 5.2 at `high`.
- **No Gemini reader.** The owner: "Ignore gemini - if we choose to add it more fully, we'll cover this at that point."
- **A reread keeps one reader (row 3), over a pair at every reading.** It checks fixes, and a second reader would double its cost to judge a few lines.
- **The kinds' meanings live in the reader's instructions (row 6), not in the standard,** because the brief keeps the standard unchanged and only the instructions name the kinds. The meanings are the brief's own, so which shortfall goes under which kind is the owner's, and no builder stretches a kind to fit a case.
- **Every Codex default runs GPT-6.2 Sol (row 5),** on the owner's word: "sol 6.2 should be used everywhere, not 6.1". This was one update, with no rule that defaults follow each release.

## Calls made inside the rows

- **One `open` per reader, over one comment for both.** Each `open` then carries one reading's head and staffing, so the marker's grammar and its binding by quoted account are unchanged, and the release report's row per reader maps to one comment. An `open` binds the reader no earlier `open` bound, and where both readers returned the same account, the reader line and the staffing tell them apart.
- **The list file takes the override's `VENDOR:MODEL:EFFORT` form, one entry a line,** because the owner sets it by hand as he sets the implementer switch, and the override already teaches that form.
- **"Can launch" is decided before launching where it can be, and by a replacement where only the launch can show it.** A held vendor costs nothing; a runtime limit costs one failed attempt.
- **A list reader runs one attempt (`--no-fallback`), over the seat's fallback to the builder's vendor,** because the list is the reader's fallback, and a second fallback would put a reader on a model nobody listed. Every other seat keeps its fallback.
- **A reader that ends without an account the form check takes is not one of its round's readers.** It owes no `open`, and its replacement takes its seat, so the gate never waits on a reader that can't be posted.
- **`one_model` is derived from the round's sealed readers, not sealed,** because a replacement can make a round one model after its first reader's record was sealed and launched.
- **The record moves to schema version 3, with version 2's prompt kept word for word,** because the kinds' lines change the text, and a reading recorded before must still recompose to what it was launched with.
- **`shared` uses the rule a flag is placed by,** the same path with lines that meet, so the owner's overlap figure means what the gate means.
- **A reading's cost comes from its own run's usage,** because on the builder route its cost would otherwise be folded into the builder's.
- **The Codex probe is the holder's to run, at the final head,** because it needs a real Codex and the network for its control, which a builder's launch should not reach. It reads each command's result from Codex's own event stream, so a command Codex never ran shows nothing.

## Made while building

- **The list file's efforts are those each vendor's CLI takes,** because no seat checked an effort before; an entry naming any other is refused with the rest of a bad file.
- **A first reading left with one account after every replacement failed is no reading,** and the gate orders the first reading again, over gating it as a round of one. A first reading owes two accounts, and a round of one would let a change through on half of what row 1 bought; the one account's cost is spent again.
- **The pick passes over an entry for a vendor on hold, a CLI not found or a Codex read sandbox not configured on Windows,** the three things the seat launcher would itself refuse before spawning.
- **An `open` repeating a return already posted is set aside,** where an earlier `open` of the same reading would have been replaced, because with two readers a repost can't be told from the other reader's `open`. Only a valid `open` binds its reading, so an `open` set aside reserves nothing for its corrected repost, and a `clean` is checked against the reader of its round whose staffing it names.
- **On Linux a containment spares the children another live containment in the same process owns,** because the two readers' seats run from one process at once and each containment's sweep took every new child for an escapee. A child is started and owned, and a sweep scans and kills, under one lock.
