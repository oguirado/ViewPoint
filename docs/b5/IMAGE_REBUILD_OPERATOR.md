# B5 official VM image rebuild

The guest assembly pins `srf-guest-agent` at SHA-256
`622d8d70ffa36dfee6826e17b142c6ac71aa73b2fca22cc1d0fa8fbb2acb18bc`
[MEASURED]. The pin file `components/OpenSuperficies/docker/vm/guest/AGENT.sha256`
has SHA-256 `e1aae035afdaf0c1e34447e99920d3e2e3c3f881648e2925db8aee14d62de7cd`
[MEASURED]. The builder checks the executable before assembly. The VM recipe
sealer checks the guest provenance against that pin and the assembly sources.
Guest assembly creates the root-owned `/profile` mount point before making the
read-only guest filesystem, as required by the November build.

The new official recipe SHA-256 is ABSENT — do not invent. The local guest
assembly requires the operator-approved ARM64 images
`opensuperficies-program-gtk-arm64:0.1.0` and `srf-guest-builder`.
Both were absent when checked. The inherited recipe SHA-256 is
`2c61b5c458751bc84c183b350d2b3028ee2ecd1f6ec9fb9c57c523921e6cf85c`
[MEASURED]. Use the digest printed by the seal below for the per-build approval.
The private guest-agent test closure
is excluded from the build inputs and enrollment.

## Prepare and verify the build inputs

Run the blocks in order. Start from the signed B5 revision containing this
guide. Provision both local guest-builder images through the operator's approved
process before running these commands. Their reviewed image IDs and the
provisioning command for `srf-guest-builder` are ABSENT — do not invent.

```bash
set -euo pipefail
umask 077
tree="${B5_SOURCE_TREE:?Set B5_SOURCE_TREE to the qualified checkout}"
reviewed="${B5_REVIEWED_COMPONENT:?Set B5_REVIEWED_COMPONENT to the verified OpenSuperficies tree}"
source_commit=$(git -C "$tree" rev-parse HEAD)
git -C "$tree" verify-commit "$source_commit"
test -z "$(git -C "$tree" status --porcelain --untracked-files=no)"
build_tree=$(mktemp -d "${B5_BUILD_PARENT:?Set B5_BUILD_PARENT to a private build directory}/b5-vm-official.XXXXXXXX")
git -C "$tree" worktree add --detach "$build_tree" "$source_commit"
cd "$build_tree/components/OpenSuperficies"

scope() {
    env -u DISPLAY -u WAYLAND_DISPLAY systemd-run --user --scope --slice=newton-ia.slice \
        -p MemoryHigh=6G -p MemoryMax=8G -p TasksMax=256 taskset -c 0-15 "$@"
}
for image in opensuperficies-program-gtk-arm64:0.1.0 srf-guest-builder; do
    test "$(docker image inspect --format '{{.Architecture}} {{.Os}}' "$image")" = 'arm64 linux'
    docker image inspect --format '{{.Id}}' "$image"
done
printf '%s  %s\n' \
    e1aae035afdaf0c1e34447e99920d3e2e3c3f881648e2925db8aee14d62de7cd \
    docker/vm/guest/AGENT.sha256 | sha256sum -c
cmp "$reviewed/docker/vm/vendor/DIGEST" docker/vm/vendor/DIGEST
cmp "$reviewed/docker/vm/vendor/SHA256SUMS" docker/vm/vendor/SHA256SUMS
(cd "$reviewed/docker/vm/vendor" && sha256sum --strict -c SHA256SUMS)
cp -- "$reviewed"/docker/vm/vendor/*.deb docker/vm/vendor/
printf '%s  %s\n' aa0d088fd36b5205d7485b667dbe74c77f0bc8fb74c8647901f3a0efcb208c8f \
    "$reviewed/guest/Image" | sha256sum -c
install -Dm444 -- "$reviewed/guest/Image" guest/Image
test "$(go env GOVERSION)" = 'go1.26.4'

scope sh scripts/vm/build_guest_rootfs.sh
(cd build/vm_guest && sha256sum --strict -c MANIFEST.sha256)
mkdir -p build/room_CAPSULE
scope env GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local CGO_ENABLED=0 GOOS=linux GOARCH=arm64 \
    go build -trimpath -buildvcs=false -ldflags='-s -w -buildid=' \
    -o build/room_CAPSULE/srf-vm-entry ./cmd/srf-vm-entry
scope python3 -I scripts/vm/print_build.py --seal
scope python3 -I scripts/vm/print_build.py --check-inputs
recipe_sha=$(sha256sum docker/vm/recipe.json | cut -d ' ' -f1)
printf 'Official VM recipe SHA-256 %s\n' "$recipe_sha"
```

Keep the detached build worktree and record its sealed `docker/vm/recipe.json`.
Proceed after `VM_BUILD_INPUTS_OK` and after reviewing the printed SHA-256.

## Back up the browser approval, build, and restore it

Continue in the same shell. Set `approval_id` to the operator-issued `b2-NNNN`
record for this build. The subshell restores the exact browser approval after
the build or any refusal. A failed restore leaves the backup directory in place.

```bash
(
    set -euo pipefail
    umask 077
    : "${approval_id:?Set the operator-issued per-build approval ID}"
    test "$(git rev-parse HEAD)" = "$source_commit"
    printf '%s  %s\n' "$recipe_sha" docker/vm/recipe.json | sha256sum -c
    scope python3 -I scripts/vm/print_build.py --check-inputs

    approval=/etc/opensuperficies/builder_approval.json
    browser_sha=8759ae4ffa2c958077759cb4a6a5e691f9118d01fc717a90cee435a6d53bc8df
    test ! -L "$approval"
    test "$(stat -c '%U:%G %a' "$approval")" = 'root:root 644'
    vm_approval_dir=$(mktemp -d /tmp/b5-vm-approval.XXXXXXXX)
    restore_needed=0
    cleanup() {
        rc=$?
        trap - EXIT
        trap '' HUP INT TERM
        if [ "$restore_needed" -eq 1 ]; then
            if ! sudo install -m 644 -o root -g root -- "$vm_approval_dir/browser.json" "$approval" ||
               ! printf '%s  %s\n' "$browser_sha" "$approval" | sha256sum -c ||
               ! test "$(stat -c '%U:%G %a' "$approval")" = 'root:root 644'; then
                printf 'Browser approval restoration failed. Backup is at %s\n' "$vm_approval_dir/browser.json" >&2
                exit 1
            fi
        fi
        rm -f -- "$vm_approval_dir/browser.json" "$vm_approval_dir/vm.json"
        rmdir -- "$vm_approval_dir"
        exit "$rc"
    }
    trap cleanup EXIT
    trap 'exit 1' HUP INT TERM
    cp -- "$approval" "$vm_approval_dir/browser.json"
    printf '%s  %s\n' "$browser_sha" "$vm_approval_dir/browser.json" | sha256sum -c
    python3 -I - "$approval_id" "$recipe_sha" > "$vm_approval_dir/vm.json" <<'PY'
import json
import re
import sys

approval_id, recipe_sha = sys.argv[1:]
if not re.fullmatch(r'b2-[0-9]{4}', approval_id) or not re.fullmatch(r'[0-9a-f]{64}', recipe_sha):
    raise SystemExit('Invalid approval ID or recipe digest')
print(json.dumps({
    'schema': 'os.cu.builder-approval/v1',
    'mode': 'per_build',
    'image': 'opensuperficies-vm-arm64:0.1.0',
    'arch': 'aarch64',
    'recipe_sha256': recipe_sha,
    'approval_id': approval_id,
    'operator_note': 'B5 graphical VM with the reviewed staged input guest agent.',
}))
PY
    sudo -v
    printf '%s  %s\n' "$browser_sha" "$approval" | sha256sum -c
    restore_needed=1
    sudo install -m 644 -o root -g root -- "$vm_approval_dir/vm.json" "$approval"
    build_command=$(scope sh scripts/vm/build_vm_image.sh)
    printf '%s\n' "$build_command"
    read -r -p 'Type BUILD to run the printed offline Docker command: ' confirm
    test "$confirm" = BUILD
    scope sh -c "$build_command"
)
docker image inspect --format '{{.Id}} {{.Architecture}} {{.Os}}' opensuperficies-vm-arm64:0.1.0
printf '%s  %s\n' 8759ae4ffa2c958077759cb4a6a5e691f9118d01fc717a90cee435a6d53bc8df \
    /etc/opensuperficies/builder_approval.json | sha256sum -c
stat -c '%U:%G %a %n' /etc/opensuperficies/builder_approval.json
```

Record the image ID alongside the official recipe SHA-256. Retain the sealed
recipe and completed guest inputs for review. The build remains offline with
`--pull=false`, `--network=none` and `linux/arm64`.
