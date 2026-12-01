<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Offline owned-workflow differential

The verifier freezes the assigned action bytes, expected visible sequence,
reset occurrences, independent RGB tile witnesses, exact observation tolerances
and the expected first mutant difference. The plan pins the owned workflow
receipt and the starting BGRA raster. Keep that plan and its SHA-256 in verifier
custody.

`WITHHELD_BRANCH` is **AUSENTE — no inventar** and branch acceptance is **OPEN**.
The public replay omits `(Start, "3")`. Clean `PRIVATE_ADMISSION` and
`MUTANT_ADMISSION` both expose it in `.2b1b3b`. The clean destination is
`Details` and the mutant destination is `Options`. The accepted joined builder
requires an observed link for every declared action. The independently verified
withheld journal is `.3..b3.b`.

From the repository root, set `original` to the retained OWNED_WORKFLOW
directory and `mutant_owned` to the OWNED_WORKFLOW directory that supplied the
mutant spec's code and video parents. Set `clean` and `mutant` to separately
admitted joined fixture spec directories and supply their external receipt pins.
Set `plan` and `out` to fresh paths under this unit. The canonical draft JSON
at `draft` contains a `plan` object with the proposed plan fields and a
`compiler_inputs` object with `clean` and `mutant` entries. Each entry has an
absolute `root` and an external `receipt_sha256` matching the later run
arguments.

```bash
export PYTHONPATH="$PWD/components/video-rea/factory:$PWD/components/video-rea"
module=re_factory.live_observe.fixture_diff
plan_pin=$(python3 -B -m "$module" freeze --input "$draft" --out "$plan")
receipt_pin=$(python3 -B -m "$module" run \
  --plan "$plan" --plan-sha256 "$plan_pin" --original "$original" \
  --clean "$clean" --clean-sha256 "$clean_pin" \
  --mutant "$mutant" --mutant-sha256 "$mutant_pin" \
  --mutant-owned "$mutant_owned" --out "$out")
python3 -B -m "$module" verify --out "$out" \
  --receipt-sha256 "$receipt_pin" --plan-sha256 "$plan_pin"
```

The plan schema is `re.live_observe.fixture_diff_plan/v3`. Its scope fields
are `origin=private_fixture`, `profile=offline_fixture`, `visibility=private`
and `promotion=false`. `original_receipt_sha256` binds the existing
`rea.owned_workflow.fixture_receipt/v1`. `initial_bgra_sha256` binds the first
frame in that receipt's capture. `actions` is the verbatim input string.
`panels` lists the initial panel followed by the expected visible result for
each action. `reset_occurrences` gives each reset's output occurrence.
`visual_witnesses` maps each panel to its RGB background, title tile digest
and controls tile digest, using the independent owned verifier's tile boxes.
`expected_mutant` contains `input_index`, `occurrence`, `source_visible`,
`action`, `original_visible` and `reconstruction_visible`. The initial occurrence has
index zero and no action. The first action has input index zero and output
occurrence one. The `tolerances` object declares `pixels=byte_exact`,
`visible=exact`, `occurrences=exact` and
`terminal=zero_exit_empty_stderr_and_reaped`.

Freeze opens each pinned spec receipt and body. It derives exposed
`(source state, action)` coordinates from the observed links and static
declarations in those bodies. It reconstructs the admission journals from the
links and ordered repeats, verifies their journal pins and refuses a replay whose
action sequence matches either admitted journal. The frozen
`compiler_inputs` entries store the receipt, body and journal pins and the
coordinates. Freeze derives `withheld_branch` from those coordinates.

The runner opens the pinned plan before compiling either reconstruction. Each
compiler invocation sees its authenticated spec and approved build inputs in
a separate filesystem namespace. The runner recomputes the compiler input audit
against the frozen plan before starting a build. A second invocation verifies
each sealed bundle before the runner starts the applications. Each application
runs in its own network-isolated process. The verifier checks the initial raster
before dispatch and sends each action with a fresh nonce. The raster adapter
accepts one raster after the application reads the request and echoes the nonce
and action in the response. The verifier checks that response before advancing.
An early raster creates a gap and cancels the remaining assignments. A repeat
retains its own request and response even when its pixels are identical.

The retained directory contains the pinned plan and parent receipts, both
owned archives, both admitted spec bodies, raw BGRA streams, stderr, arm
ledgers with request and response headers, and comparison receipts. Admission
and readback bind each spec's code and video parents to its owned archive,
check the planned destination in each archive, and compare all source bytes
outside that literal. The independent reader recomputes the compiler input audit
and branch disposition from the retained spec receipts and bodies. It checks
the request and response bindings, recomputes visible outputs from the rasters
and checks exact pixel equality, resets, repeats, assignment denominators,
terminals and the first divergence. The mutant comparison has terminal
`FAIL` when the altered behavior is observed, even when the mutant process
exits normally. The enclosing receipt and its `withheld_journal` field are `OK` when
the clean comparison passes and the mutant fails at the frozen occurrence with
a matching prefix. The `withheld_branch` field records the exposed coordinate,
the compiler arms that exposed it and the open acceptance status. The runner
publishes `re.live_observe.fixture_diff_receipt/v3` in `receipt.json` last.
The fresh reader needs its external pin and the original plan pin. Historical
`re.live_observe.fixture_diff_plan/v2` and `re.live_observe.fixture_diff_receipt/v2`
require a fresh freeze and run to supply the compiler input evidence.

Live admission is `AUSENTE`. The `live` command immediately returns
`LIVE_EXECUTION_PARKED`.

## Unattended fixture tests

Run `UNIT_RESULT.json`'s `tests_cmd` from the repository root. It clears
`B2_BUNDLE` and `B3_BUNDLE` in each scope and requires both default modules to
finish successfully. `run_scoped.sh` selects `test_fixture_diff`, including
the original B3 skip for an absent handoff. The next scope selects
`test_stage_replay`.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
  env -u B2_BUNDLE -u B3_BUNDLE bash components/video-rea/factory/re_factory/live_observe/fixture_diff/run_scoped.sh &&
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
  env -u B2_BUNDLE -u B3_BUNDLE PYTHONPATH=components/video-rea/factory:components/video-rea \
  python3 -B -m unittest -v re_factory.live_observe.fixture_diff.test_stage_replay
```

To keep a scoped test run's private evidence, set `REA_DIFF_RETAIN_DIR` to a
fresh destination beneath the unit's local `.retained/` directory. The run
prints the external pins for readback.

## Stage replay of the owner command

`UNIT_RESULT.json` stores the original `scoped_suite`, `b2_verify` and
`b3_readback` stages verbatim in `operator_tests_cmd`. The command is 899
bytes [CITED] with SHA-256
`1f67dd7a01af89f758ecb2c34690174d465e176447112e3fde98fdbf637d5f0a`.
`replay` checks each stage against the original bytes in order before
launching any stage. An unrecognized scoped
stage, a substituted stage, an extra stage, a missing stage and any construct
other than a simple command joined by ` && ` are `REFUSED` without a launch; the
report names the first departure and returns the bytes that differ from the
original stage. Each admitted stage keeps its declared systemd user scope and
its `${NAME:?…}` handoff guards, and runs in order until the first stage that is
not `OK`. Nothing relaunches a stopped stage or supplies a bundle.

```bash
export PYTHONPATH="$PWD/components/video-rea/factory:$PWD/components/video-rea"
python3 -B -m re_factory.live_observe.fixture_diff replay \
  --unit-result components/video-rea/factory/re_factory/live_observe/fixture_diff/UNIT_RESULT.json \
  --rendered <suite-inventory> --index <N>
```

A suite inventory is read as the suite wrote it. When it contains a `NUL` byte,
each `NUL` ends a record, at most one terminal `NUL` ends the last record, and
empty records and newlines keep their bytes and positions; the record at
`--index` is returned whole. A text inventory is read as `[index] rc=… :: … ::`
lines or as one command per line. The reader preserves an appended LF in a
NUL record. In the historical operator record it first differs at byte offset
899 [CITED].

The report is `re.live_observe.fixture_diff_stage_replay/v2`. `stages` holds
one row per attempted or refused stage with its position, role, executable, exit
code and handoff state, `stages_not_run` lists the original stages the replay
never reached, and `first_failing_stage` names the stage that stopped the
command. The replay reaches a stage before it launches it. A handoff guard can
stop a reached stage before launch; `first_failing_stage` records that stop and
`stages_not_run` lists only the original stages after it. With `--rendered`, the
report's `suite_rendered_command` is the selected active `cmds.bin` entry.
`command_parity` compares that entry with `tests_cmd` and returns the first
differing offset and bytes. Dropping either default stage makes `equal`
false. A mismatch returns exit 5 [MEASURED] when the operator replay passes.
An operator replay that already failed keeps its exit code. The report's
`command`, `whole_command` and `historical_readback` describe
`operator_tests_cmd`. Handoff values are never written to the report.

`historical_pins` are the B2 receipt and plan digests the replay requires. They
come from that record, never from the command under review. The B2 stage is
`OK` only when it names both digests and prints the receipt whose digest is the
receipt pin under the plan pin; `rc == 0` with any other bytes is `REFUSED`. The
B3 stage is `OK` only when the verbose transcript reports the original adverse
test, by its full id, as `ok`, every other result is `ok` and the summary
accounts for each one with a bare `OK`. A skipped or absent adverse test decides
nothing.

`whole_command` is `PASS` only when the scoped suite, the B2 readback and the B3
adverse test all ran and passed. A missing handoff stops the command and leaves
`historical_readback` `INCOMPLETE` (exit 3). A substituted or truncated command,
a substitute bundle, a skipped adverse test, `rc == 0` without the historical
receipt or a green first stage alone is `REFUSED` (exit 5).

Historical readback acceptance is `OPEN`. It waits for the authentic
`B2_BUNDLE` readback and the authentic `B3_BUNDLE` refusal. Both handoffs are
**AUSENTE — no inventar**. With both absent, `scoped_suite` completes and
`b2_verify` stops at its handoff guard before the verifier launches.
`historical_readback` is `INCOMPLETE` and `b3_readback` is listed in
`stages_not_run`.

The complete `DIFF_COMMAND_STAGE_REPLAY_B14` result from `b901443ce`
[MEASURED] is embedded under `historical_parent_result` in `UNIT_RESULT.json`.
The parent result cites historical suite entry `[19]` [CITED]. The current
archived `branch-check/cmds.bin` and `SUITE.txt` hold the same operator command
at `[23]` [MEASURED]. [cmds.bin](/home/OPERATOR/Documentos/construct-rescate/build/rea/out/refactory-1124/replan-1126/branch-check/cmds.bin) · [SUITE.txt](/home/OPERATOR/Documentos/construct-rescate/build/rea/out/refactory-1124/replan-1126/branch-check/SUITE.txt)

## Rebuild the clean arm after producer exit

```bash
export PYTHONPATH="$PWD/components/video-rea/factory:$PWD/components/video-rea"
python3 -B -m re_factory.live_observe.fixture_diff clean-build \
  --bundle "$RECEIVED_BUNDLE" --receipt-sha256 "$DIFF_RECEIPT_PIN" \
  --plan-sha256 "$DIFF_PLAN_PIN" --out "$FRESH_DEST"
```

Use the receiver's transferred differential and both external pins. The
command reopens the complete evidence and requires an accepted differential.
It reads `clean.spec-body.json` and `clean.build.json` against the reopened
member pins, then rebuilds the clean arm with the pinned fixture compiler.
The regenerated receipt must match the retained bytes and the regenerated
`app.pyz` must match the reopened clean artifact digest.

The destination must be fresh and under this fixture directory. The command
stages `source/{__main__.py,font.py,model.py}`, `app.pyz` and `receipt.json`
in directories with mode `0700` and files with mode `0600` [TARGET]. It
publishes them together in one atomic rename that refuses an occupied path.
A successful command returns `0` [TARGET] and writes only the build receipt
SHA-256 and a line feed to stdout. A refusal returns `3` [TARGET], writes
`INCOMPLETE: <reason>` to stderr and removes its staging.

The receiver test runs the isolated `build.py verify` against the delivered
directory after the producer scratch has been removed. This is an offline
fixture rebuild. Live admission is `AUSENTE`.

## Replay the clean journal from the received bundle

```bash
export PYTHONPATH="$PWD/components/video-rea/factory:$PWD/components/video-rea"
python3 -B -m re_factory.live_observe.fixture_diff replay-clean \
  --bundle "$RECEIVED_BUNDLE" --receipt-sha256 "$DIFF_RECEIPT_PIN" \
  --plan-sha256 "$DIFF_PLAN_PIN"
```

After reopening the bundle with both external pins, the command rebuilds the
clean arm in a temporary directory beneath this fixture directory. It runs the
rebuilt application in the fixture namespace, sends the pinned journal in
order and compares the fresh observation against the pinned original. The
received bundle stays byte-identical and the command removes its scratch
before returning.

The command writes a canonical JSON report to stdout with `comparison`,
`first_difference`, `terminal`, `assigned`, `observed`, `cancelled`, `gap`,
`initial` and `occurrences_observed`. A matching journal returns `OK` with
exit `0` [TARGET] and a null `first_difference`. `withheld_journal` is `OK`
only when both conditions hold and is `FAIL` otherwise. An unexpected visible
output returns a JSON comparison marked `INCOMPLETE` with exit `3` [TARGET].
These reports leave stderr empty.

A valid SHA-256 for a different plan returns exit `3` [TARGET] with empty
stdout and `INCOMPLETE: fixture_plan_pin_mismatch` on stderr before scratch,
build or capture. The `live` command reports `LIVE_EXECUTION_PARKED` because
admission is `AUSENTE`.
