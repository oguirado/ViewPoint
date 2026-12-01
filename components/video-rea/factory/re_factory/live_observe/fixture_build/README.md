<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# Owned workflow fixture build

The compiler consumes `re.live_observe.fixture_spec/v1` at a trusted, externally
supplied SHA-256. Use the spec member digest from the independently reopened
`re.live_observe.fixture_spec_receipt/v1`. Keep the original package, capture
and verifier journal with their respective owners. The compiler receives only
the admitted spec, the source template, the locked host toolchain and the
approved synthetic text masks.

From the repository root, set `unit` to
`components/video-rea/factory/re_factory/live_observe/fixture_build`. Pass the
admitted spec and its external pin as `spec` and `spec_sha256`. Set `bundle` to
a fresh destination with an existing parent inside the assigned output surface.

```bash
receipt_sha256=$(python3 -B "$unit/isolated.py" build --mode joined \
  --spec "$spec" --spec-sha256 "$spec_sha256" --out "$bundle")
python3 -B "$unit/isolated.py" verify --mode joined \
  --spec "$spec" --spec-sha256 "$spec_sha256" --out "$bundle" \
  --receipt-sha256 "$receipt_sha256"
```

The build publishes `source/`, `app.pyz` and then
`re.live_observe.fixture_build_receipt/v1` as `receipt.json`. The receipt binds
the admitted spec, approved text asset, toolchain, source member digests,
source manifest digest and archive digest. Verification recomputes the source,
archive and receipt and checks the exact retained bytes. For each launch, the
launcher stages the interpreter, native libraries and standard library in
private scratch under this unit. The staged standard library omits host
bytecode caches and symbolic links. Before starting the isolated interpreter,
the launcher checks every staged path and file against the runtime tree digest
in the pinned toolchain lock. The namespace mounts the verified runtime
read-only and disables networking. The build worker can write only to fresh
scratch. Verification mounts the retained bundle read-only.

The standalone zipapp runs with Python's standard library. It draws each
panel from the layout and synthetic monochrome text masks. The masks contain
text coverage synthesized from the accepted fixture's Pillow default font.
The zipapp generates one BGRA frame at startup and after each accepted input
byte. The observation control `.` emits the current panel again. In the
original admitted fixture, `1` and `2` take the two branches from Start and
`b` returns to Start. EOF exits cleanly. A fresh process starts from the
initial panel in the spec.

```bash
printf '2b1b' | python3 -B "$unit/isolated.py" run "$bundle/app.pyz" > "$frames"
python3 -B "$unit/isolated.py" run "$bundle/app.pyz" --describe
```

Joined mode requires witnessed action links. Video-only mode renders the
observed initial panel and reports unbound actions. An unsupported input
returns `UNRESOLVED_ACTION` before emitting any further frame. Code-only and
incomplete specs have no executable build admission. The receipt is scoped to
`origin=private_fixture`, `profile=offline_fixture`, `visibility=private` and
`promotion=false`. Live admission is AUSENTE. The live command returns
`LIVE_EXECUTION_PARKED`.

Run the fixture tests from the repository root.

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
  bash components/video-rea/factory/re_factory/live_observe/fixture_build/run_scoped.sh
```
