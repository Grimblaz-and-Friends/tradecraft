# tradecraft — repository doctrine

**Purpose:** the few repository-specific rules that must bind before any practice component loads. **Audience:** every session in this repository, every runtime. **Success:** a session reads the shipped charter first, respects the repository boundary, and admits only work that serves the products this practice exists to improve.

@skills/charter/SKILL.md

**Read `skills/charter/SKILL.md` now, before acting.** It is the binding charter this repository ships, and these repository-specific rules govern where they differ.

## Worth doing

When whether work is worth doing outruns the available evidence, argue it against `docs/values.md` by number; only the owner amends that ranking. Do not admit work whose subject is this practice itself unless it names the product harm it answers under `.tradecraft/work.json`, because the practice is a means to better product work rather than its own product.

## The one-way wall

Shipped (`skills/`, `lib/`, `commands/`, `agents/`, `hooks/`, `.claude-plugin/`) never references repo-only (`docs/`, `tools/`, `.github/`), and the wall runs one way: repo-only material may reference shipped material, but shipped material must stand on its own for an adopter.

The Steward is this repository's long-lived session for coordinating the lab and holds no change; before starting work or sending it evidence, read `docs/cells/steward/SKILL.md` so the lab's state and every change remain in distinct hands.

## Tests

These rules say what a test in this repository may start; read them before writing or changing a test.

1. A test starts another program only when that program's answer is the thing being proven.
2. Code that decides is handed what it needs as plain values. The code that asks git for those values is kept separate, so the deciding can be tested without git.
3. An end-to-end scenario proves a change once, when it is built. What stays in the suite is the cheapest test that fails when the rule breaks, plus a short named list of whole-run scenarios, each saying which connection between parts it alone proves.
4. Cases that differ only in their values share one set of repositories, or need none.
5. A test that starts a program says so, and one that does it unannounced fails. The suite counts those starts against a ceiling that can only come down.

They bind every change whose brief the owner affirmed after the start checker merged; a change on the earlier-briefed list finishes as its brief says. How to declare a test, what the checker counts and how the ceiling's record changes are in `docs/cells/tests/SKILL.md`.

## Code Review Rules

Review pull requests only when they are marked ready; skip drafts. Post only P0/P1 findings a consumer would act on wrongly. Name the wrong action, not the wording. Where this repository's own convention contradicts a general rule, the convention wins and the comment says so. A deletion is as good a finding as an addition.
