# Wheel build provenance

`python3 -B tools/build_wheel.py [REV] --out DIR` builds an offline wheel from
the Git archive of `REV` and prints the wheel SHA-256 with its path. `REV`
defaults to `HEAD`. On Linux AArch64 with CPython 3.12 or later, `--native` adds
`build/native/visioncore_native.abi3.so` before stamping the wheel.
Packaging subprocesses use a fixed umask. The builder normalizes staged
file and directory modes before packing the wheel.

The builder includes `eval/identity_probe.py` from the archived revision when
present. When the staged probe defines `compute_tree_sha256`, the builder runs
that probe to compute the tree digest, writes canonical `ve_build_metadata.json`
at the wheel root, and regenerates the wheel's `RECORD`. The
`vqa.build-metadata/v1` fields are `schema`, `tree_sha256`, `ve_commit`, and
`ve_worktree_state`. `ve_commit` is the resolved archived commit.
`ve_worktree_state` is `dirty` if Git reports tracked changes or untracked files
at build start or after wheel staging.

Revisions without a P6-aware probe produce unstamped wheels. Historical
portable revisions that predate `vnative/` and the probe keep their original
wheel format. Native wheels are repacked with normalized modes regardless of
whether the archived probe supports stamping.

## Inspect an installed wheel

Install into a dedicated prefix containing only `vision-engine`. Supply
runtime dependencies such as NumPy from the base interpreter environment.
`vqa.tree-digest/v1` covers other distributions' files in the install root,
so adding another package there invalidates the stamp. Use `--no-compile` to
avoid bytecode files and `--prefix` to place generated console scripts
outside the Python package directory. With `--target`, pip places those
scripts inside the tree covered by the digest.

A stamped wheel ships the empty `*.dist-info/REQUESTED` marker that pip writes
for direct installs, so its bytes stay covered by the digest. The marker
records the distribution as user-requested under PEP 376, including on
transitive installs.

```sh
scratch=$(mktemp -d)
python3 -B tools/build_wheel.py --out "$scratch/wheels"
python3 -B -m pip install --ignore-installed --no-index --no-deps --no-compile \
    --prefix "$scratch/install" "$scratch"/wheels/*.whl
stamp=$(find "$scratch/install" -type f -name ve_build_metadata.json)
install_root=$(dirname "$stamp")
PYTHONPATH="$install_root" PYTHONDONTWRITEBYTECODE=1 \
    python3 -B -P -m eval.identity_probe --out "$scratch/roster.json" \
    --receipt "$scratch/receipt.json"
```

Keep probe output files outside the install root to keep them out of the next
tree digest. The probe reads live OCR configuration from `PATH` and
`TESSDATA_PREFIX`. Set `--ocr-binary` and `--tessdata-dir` to inspect specific
assets. A portable wheel can report `native_lib_sha256` as `absent`. Install
the native wheel and supply the OCR assets to populate the full roster.

The optional receipt is canonical JSON with these fields.

```json
{"probe_sha256":"<probe SHA-256>","roster_sha256":"<roster SHA-256>","schema":"vqa.measurer-identity-receipt/v1"}
```

`probe_sha256` hashes the bytes at `eval/identity_probe.py`, the self-reporter
excluded from `vqa.tree-digest/v1`. Compare it with the probe blob at the
candidate commit. `roster_sha256` hashes the exact `--out` bytes, including
the trailing newline. The receipt leaves the roster and CLI streams byte
identical. The identity describes the on-disk bytes observed by the probe.
Python startup hooks and package initializers can run before verification.

[P6 build metadata specification](spec/p6_build_metadata.md)
