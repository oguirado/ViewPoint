<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Owned workflow fixture specification

From `components/video-rea`, use `PYTHONPATH=factory:.` and import from
`re_factory.live_observe.fixture_spec`. The separate CLI is
`python3 -B -m re_factory.live_observe.fixture_spec`.

| Mode | Independently pinned input | Output |
| --- | --- | --- |
| `video-only` | `ReceiptPin(evidence_dir, owned_receipt_sha256)` passed as `video` | Visible states and layout, ordered occurrences, repeats, transitions with unknown actions, observed alternatives and gaps |
| `code-only` | `ReceiptPin(evidence_dir, owned_receipt_sha256)` passed as `code` | The executed package's literal action declarations, member identity, byte spans and unsupported ranges |
| `joined` | Both of the above plus `JournalPin(custody_dir, action_journal_sha256, owned_receipt_sha256)` passed as `journal` | The two projections and the action links proved by the original verifier journal for that run |

The verifier supplies the journal digest and its associated owned fixture receipt
digest out of band. Keep `action-journal.json` in verifier custody and pass the
admitted spec to reconstruction. The fixture receipt binds the capture, archive,
package facts, committed cut manifests and graph. The reader replays the graph
from its cuts, checks the exact saved graph bytes and ties the cuts to the
capture by session, epoch, parent ordinal, absolute PTS and BGRA digest. It
checks the observed fixture layout against the pinned RGB pixel tiles and a
full-frame layout replay using the existing Pillow renderer. Each link cites
both endpoint occurrences, the graph and capture, the same-build receipt, the
archive, the exact member span and the verifier journal input index.

`evaluate(mode, **evidence)` returns `re.live_observe.fixture_spec/v1`.
`publish_spec(destination, mode, **evidence)` publishes `spec.json` and the
receipt under a fresh private destination and returns the receipt SHA-256.
`reopen_spec(destination, receipt_sha256, mode, **evidence)` independently
recomputes the result from the external parent pins. The CLI takes
`--video-root`, `--video-sha256`, `--code-root`, `--code-sha256`,
`--journal-root`, `--journal-sha256` and
`--journal-fixture-receipt-sha256` for the selected mode. Pass `--out` to
publish and read back the bundle, or pass `--out` and `--receipt-sha256`
to reopen it.

Incomplete joins preserve any independently verified projections. The
`live` CLI returns `LIVE_EXECUTION_PARKED` before reading evidence or
creating output. Live admission is `AUSENTE`. Result records carry
`origin=private_fixture`, `profile=offline_fixture`, `visibility=private`
and `promotion=false`.

Run from the repository root.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
  bash components/video-rea/factory/re_factory/live_observe/fixture_spec/run_scoped.sh
```
