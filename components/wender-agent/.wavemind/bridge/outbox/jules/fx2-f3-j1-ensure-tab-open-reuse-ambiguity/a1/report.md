# Report for Task fx2-f3-j1-ensure-tab-open-reuse-ambiguity (Attempt a1)

## Source evidence
- Requested ref: `bridge/integration`
- Observed source commit: `97a66e90c7b7886fefb9a969189363274b8f1213`
- PROMPT-ID: `PROMPT-ID fx2-f3-j1-ensure-tab-open-reuse-ambiguity a1 ab5e21db38e7ba72`
- Bound source files read:
  - `wender/perceive/cdp_port.py`
  - `wender/perceive/cdp_pipe.py`
  - `docs/spec/jq1_a6_multiwindow_harvest.md`
  - `tests/test_jq1_a6_multiwindow_harvest.py`
  - `docs/spec/KNOWN_ISSUES_P1_WEB.md`

## Evidence answers
- E0 (request_index 0): `8039995a9a91a8f0d91226b05408473059cfbdd0e7c4a65f0e23dd72a9077b46`
- E1 (request_index 1): `    def attach_url(self, url_prefix):`
- E2 (request_index 2): `job supplies its lease and, optionally, an explicit selected target. Proposed`
- E3 (request_index 3): `    def test_wp1_06_production_ensure_tab_open_or_reuse_is_absent(self):`

## Changes
- `tests/test_fx2_f3_j1_ensure_tab_open_reuse_ambiguity.py`:
  - Created test suite testing `CdpPort.ensure_tab` behavior using independent fake CDP protocol effects (`_FakeCDP`).
  - Healthy controls cover `CdpPort` loopback host checks, `attach_url` reuse, `close` detaching sessions without `Browser.close`, and command `send`.
  - Missing production behavior tests decorated with `@unittest.expectedFailure` cover:
    - Unique same-origin page reuse (no `Target.createTarget`).
    - True-miss creation (exactly one `Target.createTarget`).
    - Ambiguity under target permutations (raises error without explicit selection, rejecting first-match mutant).
    - Explicit target selection resolving ambiguity.
    - Invalid hints / explicit selection errors raising without creating or attaching.
    - Deceptive hosts, default ports, credentials in URLs, and cross-origin route rejection.
    - Sequence verification: flattened attachment, `Page.enable` before session-specific `Page.navigate` (rejecting sessionless-navigation mutant), and load event delivery.
    - Closing helper attachments preserving sibling sessions and caller-owned pages without `Browser.close` or caller-target closure.

## Test output observed
Ran command in VM:
```
python3 -m unittest tests.test_fx2_f3_j1_ensure_tab_open_reuse_ambiguity
```
Observed output (VM time):
```
....xxxxxxxx
----------------------------------------------------------------------
Ran 12 tests in 0.015s

OK (expected failures=8)
```

## Limitations
- Offline tests use fake CDP transport mocks (`_FakeCDP`); no live Chrome browser instance, frame files, network, or live web services were used.
- Production `ensure_tab` implementation in `cdp_port.py` belongs to companion task `fx2-f3-tab-manager-harvest-and-cdp-isolation` in this batch.

## ABSENT
- Production implementation of `ensure_tab` in `wender/perceive/cdp_port.py` on commit `97a66e90c7b7886fefb9a969189363274b8f1213`.
- Live browser integration or external service credentials.
