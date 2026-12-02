# D-1073 — The builder view follows the launch

**Purpose** Record the decisions behind the lab's builder view. **Audience** Sessions maintaining the pane, installer or record contracts. **Success** A reader can recover why the pane follows a launch and how the two sides verify the contract.

The second instalment of the [affirmed brief](https://github.com/Grimblaz-and-Friends/tradecraft/issues/1042#issuecomment-7331655843) shows the builder beside its holder's chat. The [settled plan](https://github.com/Grimblaz-and-Friends/tradecraft/issues/1042#issuecomment-7331806934) and the owner's [look at the prototype](https://github.com/Grimblaz-and-Friends/tradecraft/issues/1042#issuecomment-7300202667) carry the evidence for the layout and its departures. [Pull request #1073](https://github.com/Grimblaz-and-Friends/tradecraft/pull/1073) records the checks.

- The pane joins the lab marketplace as a second local plugin because Claude Code gives each plugin one hooks module. Adopting repositories use the lab installer to opt in. The checkout's snapshot survives upgrades, and uninstall preserves an opt-in that other local plugins can use.
- Launch requests tie the pane to the holder's session across restarts. A check request identifies its launching builder when that information is available. The pane uses the recorded stage and step interval to place the check. Its cache lives outside the launch store so no read disturbs launch comparison.
- The engine draws Markdown and code. The pane owns step folding, the status strip and the windows. Opened check and helper conversations have independent cursors inside the drawing's character budget, since their logs can be as long as the builder's.
- The launcher-written fixtures hold the pane to what the launch actually stores. Shared drawing fixtures hold the shim to the core's requests and answers. The Python checks run in their own CI invocation to preserve the suite's start ceiling.

The maintained design is in the [builder view manual](../../../tools/holder_pane/README.md#builder-view).
