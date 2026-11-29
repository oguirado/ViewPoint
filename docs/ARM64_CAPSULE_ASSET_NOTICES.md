# ARM64 capsule asset notices

Local setup admits operator-provided artifacts for local use. ViewPoint's own
source, including the previously private component source identified in the
repository notice, is published on GitHub under `AGPL-3.0-only`. Separately
identified third-party material retains its own terms.
See [NOTICE-EVALUATION.md](../NOTICE-EVALUATION.md#earlier-licences-superseded).

## Recorded assets

The setup descriptor records exact local artifact identities and operator-supplied
licence, source and evidence fields. Those fields are assertions to review, not
proof that a binary is redistributable.

Answers: which assets must have provenance before local setup?

| Asset | Public admission requirement | What remains outside that check |
| --- | --- | --- |
| Engine, kernel, broker and BusyBox | Protected artifact paths and matching digests | Complete upstream provenance and rights for the exact binaries |
| Rewind broker (optional) | Protected artifact path and matching digest, both distinct from the guest-command broker. `artifacts.rewind_broker` requires `legal.assets.rewind_broker` with `license`, `source` and `evidence`. | Complete upstream provenance and rights for the exact Rewind binary |
| VM image | Exact locally available image identity | Image contents, component notices and distribution rights |
| Native tools | Pinned protected executables | Provenance, applicable licence and source for the exact supplied executables |
| Browser/Program image recipes | Exact local image identity and declared source/licence/evidence | Permission to redistribute the image and all included components |

[CITED: `tools/arm64_capsules.py:176-190`, `tools/arm64_capsules.py:210-219`].
Configuration requires
`scope: "operator-provided-local-only"`, `operator_local_use_confirmed: true`
and `redistribute: false`. It checks that required evidence strings are present;
it does not authenticate their legal meaning [CITED:
`tools/arm64_capsules.py:215-219`].

Hashes previously reported for local builds are not a public artifact inventory.
Reproducible binaries and their complete source and notice bundles are
**ABSENT — do not invent** in the public evidence cited here.

## Recorded Rewind broker build

The public manifest defines a separate Rewind broker binary behind the
`rewind-profile` feature. The manifest establishes source configuration, not a
verified correspondence with an unpublished local executable.

Answers: what can be checked about the Rewind broker from this source tree?

`daemon-adapter/guest-command-broker/Cargo.toml` declares the package licence as
`AGPL-3.0-only` and the `rewind-command-broker` entry point
[CITED: `daemon-adapter/guest-command-broker/Cargo.toml`]. Review that manifest,
its lockfile and `src/bin/rewind-command-broker.rs` together. A build receipt,
artifact digest and complete source correspondence are separate evidence.

## Broker dependency notices

The lockfile identifies dependency versions; it is not a complete licence
inventory for every byte of a built executable.

Answers: does the broker's package licence cover all linked content?

No such conclusion follows from its package licence. The manifest and
`Cargo.lock` are the public starting points [CITED:
`daemon-adapter/guest-command-broker/Cargo.toml`,
`daemon-adapter/guest-command-broker/Cargo.lock`]. Any assessment of a supplied
binary must use its actual build, dependencies and accompanying notices.
Previously retained private build records are not published evidence here.

## Before any future redistribution

The release owner must verify redistribution rights and applicable source
obligations for each separately supplied executable or image against its exact
bytes. This includes guest artifacts built from public source.

Answers: which permission does this repository actually provide?

The repository notice records the current source grant and preserves the earlier
evaluation terms as history. For any distribution, obtain the applicable licence
texts, notices and corresponding source and verify the package with the release
receipt checks. Unknown provenance or rights remain **ABSENT — do not invent**.
See [NOTICE-EVALUATION.md](../NOTICE-EVALUATION.md) and the
[release licence receipt requirements](RELEASE_LICENCE_RECEIPTS.md).
