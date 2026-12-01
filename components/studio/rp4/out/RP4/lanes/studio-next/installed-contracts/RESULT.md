<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# PS-A-CONTRACTS · Wave A

**`PASS_INSTALLED_CONTRACTS` for the offline source distribution.** An empty-prefix install exposed **21 declared slots, 21 successful typed dry runs, 19 legacy factory operations and 3 MCP tools [MEASURED]**. All **15 [MEASURED]** `FACTORY-PACK` slots were retained. The studio additions are `layout`, `episode`, `conform`, `sound`, `captions` and `library`. The CLI and MCP returned identical discovery, validation and execution receipts. The legacy `af.publish` operation retains its operator-only flag. [Positive receipt](evidence/positive.json)

The original library fixture reopened a hashed result containing only the destination-eligible asset. Its test profile moved **1 slot [MEASURED]** from dry-run through runnable to fixture-qualified on the separate reader's pinned `ACCEPT` receipt. The default clean install measured **0 runnable and 0 qualified bindings [MEASURED]**. Production provider bindings and independent release qualification are **AUSENTE** for this distribution. Layout, episode, conform, sound and captions ship typed contracts and dry runs. The episode adapter's factory integration remains `PENDING` in the morning packet [CITED]. [Fixture qualification](evidence/library-qualification.json) · [Morning packet](../../../../../w_autopilot/MORNING_1128.md)

| Gate on extracted archive | Observed |
|---|---|
| `./check.sh positive` | `rc 0` [MEASURED] |
| `./check.sh negative` | `rc 1` after **14 intended refusals [MEASURED]**, including a stale registry, stale MCP manifest, altered handler, substituted executable, missing or substituted runtime and an incompatible qualification receipt |
| `./check.sh invalid` | `rc 2` [MEASURED] |

The **67,743-byte, 54-file archive [MEASURED]** rebuilt byte-for-byte and passed the archive content scan. Package SHA-256 is `167abc14ff553490a0c839f732423bea7fe4146a108b56208f76bec827d65ac3`. Registry SHA-256 is `e74ff796e88ffa7df880b369861a4bb6ff56246f18019f03327d0014072ead9b`. [Archive receipt](evidence/archive.json) · [Negative receipt](evidence/negative.json) · [Usage](USAGE.md) · [File and input pins](MANIFEST.json)
