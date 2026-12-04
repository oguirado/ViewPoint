# B5 guest-agent layer approval

The sealed recipe is `components/OpenSuperficies/docker/vm-agent-layer/recipe.json`.
Its SHA-256 is `f8dca9c84a37a49382b222660af9bed5366c7bf93daa9858d5e0a8f52baa62ac`
[MEASURED]. The build uses the held `opensuperficies-vm-arm64:0.1.0` at
`sha256:164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37`
[MEASURED] and publishes `opensuperficies-vm-agent-layer-arm64:0.1.0` [TARGET].
The held image has a local configuration digest [MEASURED]. The classic Docker
builder resolves the full hexadecimal `FROM` locally. Docker's registry
reference parser rejects that spelling if the image is missing.

The patch stage checks the held kernel, manifest and disk before editing the
ext4 partition in `/usr/local/share/srf-vm/root.raw`. It verifies the old and
rebuilt `/usr/local/bin/srf-guest-agent` digests and runs a read-only ext4 check.
The final stage copies the patched disk and its new `MANIFEST.sha256`. The
sealed disk and manifest SHA-256 values are
`22fe914528c84176017bff5fc54ea5fc5f0dc0aeb713bb307e453b783802c612` [MEASURED]
and `9a823d21c8a873612b99e4baf03df958ae66cd3702bc31a1b160df5ee888cee9`
[MEASURED]. The resulting Docker image ID, extracted closure digest and
deployment profile pin are ABSENT — do not invent.

## Stage and check the sealed inputs

Run the blocks in order in Bash from a clean checkout of the signed B5 change. Use the same
Docker context throughout. The Go command rebuilds the binary from tracked
sources and checks its SHA-256 against the existing guest-agent pin.

```bash
set -euo pipefail
umask 077
repo=$(git rev-parse --show-toplevel)
source_commit=$(git -C "$repo" rev-parse HEAD)
git -C "$repo" verify-commit "$source_commit"
test -z "$(git -C "$repo" status --porcelain)"
cd "$repo/components/OpenSuperficies"

scope() {
    env -u DISPLAY -u WAYLAND_DISPLAY systemd-run --user --scope --slice=newton-ia.slice \
        -p MemoryHigh=6G -p MemoryMax=8G -p TasksMax=256 taskset -c 0-15 "$@"
}
layer=docker/vm-agent-layer
printer=scripts/vm-agent-layer/print_build.py
recipe_sha=f8dca9c84a37a49382b222660af9bed5366c7bf93daa9858d5e0a8f52baa62ac
layer_tag=opensuperficies-vm-agent-layer-arm64:0.1.0
test "$(go env GOVERSION)" = 'go1.26.4'
test ! -e "$layer/srf-guest-agent"
test ! -L "$layer/srf-guest-agent"
scope env GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local CGO_ENABLED=0 GOOS=linux GOARCH=arm64 \
    go build -trimpath -buildvcs=false -ldflags=-buildid= \
    -o "$layer/srf-guest-agent" ./cmd/srf-guest-agent
(cd "$layer" && sha256sum --strict -c AGENT.sha256)
printf '%s  %s\n' "$recipe_sha" "$layer/recipe.json" | sha256sum --strict -c
scope python3 -BI "$printer" --check-inputs
```

Proceed after `VM_AGENT_LAYER_INPUTS_OK`. Export `approval_id` with the fresh
operator-issued `b2-NNNN` ID for this build.

## Back up the approval, install the build approval, print, build and restore

The subshell restores the backup when printing or building fails as well as on
success. The privileged operations install the operator's approval and restore
the previous record. Docker runs as the invoking user.

```bash
(
    set -euo pipefail
    : "${approval_id:?Set the fresh operator-issued build approval ID}"
    [[ $approval_id =~ ^b2-[0-9]{4}$ && $approval_id != b2-0030 ]]
    test "$(git -C "$repo" rev-parse HEAD)" = "$source_commit"
    printf '%s  %s\n' "$recipe_sha" "$layer/recipe.json" | sha256sum --strict -c
    scope python3 -BI "$printer" --check-inputs

    approval=/etc/opensuperficies/builder_approval.json
    browser_sha=8759ae4ffa2c958077759cb4a6a5e691f9118d01fc717a90cee435a6d53bc8df
    check_browser() {
        test ! -L "$approval" &&
        test "$(stat -c '%U:%G %a' "$approval")" = 'root:root 644' &&
        printf '%s  %s\n' "$browser_sha" "$approval" | sha256sum --strict -c
    }
    check_browser
    backup=$(mktemp -d /tmp/b5-agent-layer-approval.XXXXXXXX)
    restore_needed=0
    cleanup() {
        rc=$?
        trap - EXIT
        trap '' HUP INT TERM
        if [ "$restore_needed" -eq 1 ]; then
            if ! sudo install -m 644 -o root -g root -- "$backup/browser.json" "$approval" ||
               ! check_browser; then
                printf 'Approval restoration failed. Backup is at %s\n' "$backup/browser.json" >&2
                exit 1
            fi
        fi
        rm -f -- "$backup/browser.json" "$backup/layer.json"
        rmdir -- "$backup"
        exit "$rc"
    }
    trap cleanup EXIT
    trap 'exit 1' HUP INT TERM
    cp -- "$approval" "$backup/browser.json"
    printf '%s  %s\n' "$browser_sha" "$backup/browser.json" | sha256sum --strict -c
    python3 -BI - "$approval_id" "$recipe_sha" "$layer_tag" > "$backup/layer.json" <<'PY'
import json
import sys

approval_id, recipe_sha, image = sys.argv[1:]
print(json.dumps({
    'schema': 'os.cu.builder-approval/v1',
    'mode': 'per_build',
    'image': image,
    'arch': 'aarch64',
    'recipe_sha256': recipe_sha,
    'approval_id': approval_id,
    'operator_note': 'B5 guest agent layer on the reviewed local VM image.',
}))
PY
    sudo -v
    check_browser
    restore_needed=1
    sudo install -m 644 -o root -g root -- "$backup/layer.json" "$approval"
    build_command=$(scope python3 -BI "$printer")
    printf '%s\n' "$build_command"
    scope sh -c "$build_command"
)
```

The printer emits `DOCKER_BUILDKIT=0`, `--pull=false`, `--network=none` and
`--platform linux/arm64`. Keep the approval restoration output with the build
receipt.

## Verify the resulting image, closure and profile

Use owner-private baseline files through `baseline_setup`,
`baseline_profile` and `baseline_guardian`. Use the host's approved Python
dependencies, with `VP_PYDEPS` set if needed. The closure extractor reads
the new image by ID with `docker image save` and builds the host closure
binaries from the signed checkout. All setup and profile writes are in a new
private directory.

```bash
: "${baseline_setup:?Set the private baseline setup JSON}"
: "${baseline_profile:?Set the baseline notepad-vm profile JSON}"
: "${baseline_guardian:?Set the private baseline guardian JSON}"
proof=$(mktemp -d /tmp/b5-agent-layer-proof.XXXXXXXX)
export PYTHONPATH="$repo/daemon-adapter/internal/headless"
layer_id=$(docker image inspect --format '{{.Id}}' "$layer_tag")
scope env GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local python3 -B - \
    "$layer_id" "$repo" "$source_commit" "$proof" "$baseline_setup" "$baseline_profile" "$baseline_guardian" <<'PY'
import json
from pathlib import Path
import subprocess
import sys

import qemu_desk_launch as q

image_id, tree, source_commit, proof, baseline_setup, profile, guardian = sys.argv[1:]
base = 'sha256:164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37'
base_tag = 'opensuperficies-vm-arm64:0.1.0'
with subprocess.Popen(
    ['docker', 'image', 'inspect', base_tag, image_id], stdout=subprocess.PIPE,
) as docker:
    held, layered = json.load(docker.stdout)
    if docker.wait():
        raise SystemExit('Docker image inspect failed')
parent_layers = held['RootFS']['Layers']
image_layers = layered['RootFS']['Layers']
if (held['Id'] != base or layered['Id'] != image_id or image_id == base
        or (layered['Os'], layered['Architecture']) != ('linux', 'arm64')
        or layered['Config'] != held['Config'] or image_layers[:-1] != parent_layers):
    raise SystemExit('Layered image identity, parent layers or runtime configuration differ')

proof = Path(proof)
closure = proof / 'closure'
info = q.extract_vm_closure(closure, image_ref=image_id,
                            opensuperficies_root=Path(tree) / 'components/OpenSuperficies')
setup = q.decode(Path(baseline_setup).read_bytes())
setup.update(vm_image=image_id, source_commit=source_commit, source_root=tree,
             vm_closure={'path': str(closure), 'manifest_sha256': info['manifest_sha256']})
for helper in ('srf-identity-admin', 'srf-identity-surface'):
    leaf = f'bin/{helper}'
    setup['native'][helper].update(path=str(closure / leaf), sha256=info['files'][leaf])
setup_path = proof / 'setup.json'
setup_path.write_bytes(q.canonical(setup))
measured = q.measure_notepad_vm_profile(profile_path=Path(profile), guardian_path=Path(guardian),
                                        setup_path=setup_path)
(proof / 'profile.json').write_bytes(q.canonical(measured['candidate_profile']))
print(json.dumps({key: measured[key] for key in (
    'image_id', 'closure_manifest_sha256', 'runtime_sha256', 'config_sha256',
    'candidate_profile_jcs_sha256',
)}, sort_keys=True))
PY
```

Review the candidate profile and set `profile_sha256` to its approved JCS
digest. The final gate verifies the closure, both GPT tables, ext4, the guest
agent and init digests, and the profile pin. Retain the output with the build
receipt.

```bash
: "${profile_sha256:?Set the approved candidate profile JCS SHA-256}"
scope python3 -B "$repo/tests/test_b5_vm_agent_layer.py" \
    --closure "$proof/closure" --image-id "$layer_id" --setup "$proof/setup.json" \
    --profile "$proof/profile.json" --guardian "$baseline_guardian" --profile-sha256 "$profile_sha256"
```

### Refresh the private host Core

Build the private Core from the qualified source commit referenced in
`daemon-adapter/internal/headless/b5_qualification.py`. Verify that `Cargo.toml`,
`Cargo.lock`, `core`, and `contracts` match the qualified revision before building.
From that source root, use a private build directory and remap the source and
toolchain paths.

```bash
umask 077
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -- \
  env CARGO_TARGET_DIR="$build_dir" \
  RUSTFLAGS="--remap-path-prefix=$PWD=/source --remap-path-prefix=${CARGO_HOME:-$HOME/.cargo}=/cargo --remap-path-prefix=${RUSTUP_HOME:-$HOME/.rustup}=/rustup" \
  cargo build --locked --offline --release -p metaviewer-core --bin metaviewer-core
```

Measure the result and stage it with the pinned adapter in the private stack's
`qualified-packages/<Core SHA-256>-<adapter SHA-256>/resources/bin` directory. Put the existing
private package's `metaviewer` executable at that package root so the setup
record can locate the binaries. The guest closure stays in its accepted private
layer. Re-measure the profile from the accepted seed and the setup at the
qualified package path, verify the recorded build artifacts, and run the
image-layer gate before attempting a live cycle.
