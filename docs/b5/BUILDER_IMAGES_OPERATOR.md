# B5 builder image recovery

Use the signed B5 checkout to build the GTK program and guest builder. Each image
and the subsequent VM build require a fresh operator-issued per-build approval.
The commands use local base images and the verified Debian cache.

Run the [guest-agent layer procedure](IMAGE_LAYER_OPERATOR.md) first in a
separate Bash session. Record the verified layer image ID as `layer_id` and
its operator-issued approval ID as `layer_approval_id` for this procedure.

## Recipes and input evidence

### Guest builder

Debian 12 Bookworm [CITED: Debian Release] is the LTS series used by the local
Debian base and matches the GTK package versions in the local desktop base.
The latest Debian archive capture on November 30 is pinned at
`20261130T210532Z` [MEASURED], with the security archive pinned at
`20261130T205444Z` [MEASURED].

| Suite | Snapshot archive | Release signing key fingerprints |
|---|---|---|
| `bookworm` | `debian/20261130T210532Z` [MEASURED] | `4CB50190207B4758A3F73A796ED0E7B82643E131`, `B8E5F13176D2A7A75220028078DBA3BC47EF2265`, `4D64FEC119C2029067D6E791F8D2585B8783D481` [MEASURED] |
| `bookworm-updates` | `debian/20261130T210532Z` [MEASURED] | `4CB50190207B4758A3F73A796ED0E7B82643E131`, `B8E5F13176D2A7A75220028078DBA3BC47EF2265` [MEASURED] |
| `bookworm-security` | `debian-security/20261130T205444Z` [MEASURED] | `ED541312A33F1128F10B1C6C54404762BBB6E853`, `B0CAB9266E8C3929798B3EEEBDE6D2B9216EC7A8` [MEASURED] |

The guest recipe records each signing fingerprint and its primary key
fingerprint. The cache keyring is the `debian-archive-keyring.gpg` from the
pinned local Debian image, SHA-256
`506b815cbb32d9b6066b4a2aa524071e071761e7e7f68c3ac74f3061ba852017` [MEASURED].
The verifier checks both signature formats, the identical Release payloads,
the signed index hashes and sizes, and the archive hashes and sizes. The
historical security metadata is authenticated against the pinned Release
digest. The build does not use a live APT repository.

The operator supplies the builder cache through `B5_BUILDER_CACHE`. It holds
`InRelease`, `Release`, and `Release.gpg` under each suite and the package
indexes at `<suite>/main/binary-<arch>/Packages.xz`. The existing ARM64 cache
can also use `<suite>/Packages.xz` when its architecture-specific index is
absent. The lock selects 88 archives [MEASURED], of which 82 are ARM64 and six
are architecture-independent [MEASURED]. The archive payload total is
79,053,512 bytes [MEASURED]. Replaying the locked local archives against the
base package database reproduced the APT transaction of 87 installs, one
upgrade and zero removals [MEASURED]. The durable cache contains 88,672,017
bytes [MEASURED], including the signed metadata, keyring and local ignore file.
For cache recovery, use the paths in the guest recipe. Metadata lives under
`https://snapshot.debian.org/archive/<archive>/<timestamp>/dists/<suite>/`.
The corresponding index path is `main/binary-<arch>/Packages.xz`. Each archive
record supplies its `suite` and the path relative to that suite's archive
root. Restore the keyring from the pinned Debian base. Run the preflight
after restoring any files.

### GTK program image

The GTK recipe binds six archive digests [MEASURED] from the same signed index
and checks the versions already installed in its digest-pinned desktop base.

## Prepare the checkout and approval procedure

Use one Bash session. The live Browser approval is `b2-0030` for
`opensuperficies-identity-browser-arm64:0.2.1` [CITED: previous B5 recovery].
Reserve the shared approval file for each build window. Keep the Browser
backup if restoration fails.

```bash
set -euo pipefail
umask 022
tree="${B5_SOURCE_TREE:?Set B5_SOURCE_TREE to the qualified checkout}"
cache="${B5_BUILDER_CACHE:?Set B5_BUILDER_CACHE to the verified archive cache}"
test "$(git -C "$tree" branch --show-current)" = 'vp-main-1/scaler-B5'
source_commit=$(git -C "$tree" rev-parse HEAD)
git -C "$tree" verify-commit "$source_commit"
build_tree=$(mktemp -d "${B5_BUILD_PARENT:?Set B5_BUILD_PARENT to a private build directory}/b5-vm-official.XXXXXXXX")
git -C "$tree" worktree add --detach "$build_tree" "$source_commit"
test -z "$(git -C "$build_tree" status --porcelain)"
cd "$build_tree/components/OpenSuperficies"
test "$(stat -c '%a' "$build_tree")" = 700
test "$(stat -c '%a' docker/vm)" = 755
test "$(stat -c '%a' docker/vm/Dockerfile)" = 644

scope() {
    env -u DISPLAY -u WAYLAND_DISPLAY systemd-run --user --scope --slice=newton-ia.slice \
        -p MemoryHigh=6G -p MemoryMax=8G -p TasksMax=256 taskset -c 0-15 "$@"
}

check_sha() {
    local measured
    measured=$(sha256sum < "$2") || return
    if [[ ${measured%% *} != "$1" ]]; then
        printf 'SHA-256 mismatch for %s\n' "$2" >&2
        return 1
    fi
    printf 'SHA-256 %s %s\n' "$1" "$2"
}

check_local_image() {
    test "$(docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$1")" = "$2 linux/arm64"
}

require_unused_tag() {
    local matches
    matches=$(docker image ls --quiet "$1")
    test -z "$matches"
}

check_installed_approval() {
    local path=$1 expected=$2
    test -f "$path" &&
        test ! -L "$path" &&
        test "$(stat -c '%u:%g %a' "$path")" = '0:0 644' &&
        cmp -- "$expected" "$path"
}

with_approval() (
    set -euo pipefail
    umask 077
    local image=$1 recipe_sha=$2 id=$3 note=$4 build_step=$5
    local approval=/etc/opensuperficies/builder_approval.json
    local browser_sha=8759ae4ffa2c958077759cb4a6a5e691f9118d01fc717a90cee435a6d53bc8df
    local approval_dir restore_needed=0 current_id=${6-}

    [[ $id =~ ^b2-[0-9]{4}$ && $id != b2-0030 && $id != b2-0031 ]]
    [[ $recipe_sha =~ ^[0-9a-f]{64}$ ]]
    test "$(git rev-parse HEAD)" = "$source_commit"
    git -C "$build_tree" diff --quiet "$source_commit" -- . \
        ':(exclude)components/OpenSuperficies/docker/vm/recipe.json'
    test -f "$approval"
    test ! -L "$approval"
    test "$(stat -c '%U:%G %a' "$approval")" = 'root:root 644'
    check_sha "$browser_sha" "$approval"
    if [[ -n $current_id ]]; then
        check_local_image "$image" "$current_id"
    else
        require_unused_tag "$image"
    fi
    approval_dir=$(mktemp -d /tmp/b5-builder-approval.XXXXXXXX)

    cleanup() {
        local rc=$?
        trap - EXIT
        trap '' HUP INT TERM
        if (( restore_needed )); then
            if ! sudo install -m 644 -o root -g root -- "$approval_dir/browser.json" "$approval" ||
               ! check_sha "$browser_sha" "$approval" ||
               ! test "$(stat -c '%U:%G %a' "$approval")" = 'root:root 644'; then
                printf 'Browser approval restoration failed. Backup is at %s\n' "$approval_dir/browser.json" >&2
                exit 1
            fi
        fi
        rm -f -- "$approval_dir/browser.json" "$approval_dir/build.json" "$approval_dir/guest.iid"
        rmdir -- "$approval_dir"
        exit "$rc"
    }
    trap cleanup EXIT
    trap 'exit 1' HUP INT TERM
    cp -- "$approval" "$approval_dir/browser.json"
    check_sha "$browser_sha" "$approval_dir/browser.json"
    jq -n --arg image "$image" --arg digest "$recipe_sha" --arg id "$id" --arg note "$note" \
        '{schema:"os.cu.builder-approval/v1",mode:"per_build",image:$image,arch:"aarch64",
          recipe_sha256:$digest,approval_id:$id,operator_note:$note}' > "$approval_dir/build.json"
    test "$(stat -c '%a' "$approval_dir")" = 700
    test "$(stat -c '%a' "$approval_dir/browser.json")" = 600
    test "$(stat -c '%a' "$approval_dir/build.json")" = 600
    sudo -v
    check_sha "$browser_sha" "$approval"
    restore_needed=1
    sudo install -m 644 -o root -g root -- "$approval_dir/build.json" "$approval"
    check_installed_approval "$approval" "$approval_dir/build.json"
    (umask 022; "$build_step" "$approval_dir")
)
```

## Build and verify the GTK program image

Set `program_approval_id` and `guest_approval_id` to the fresh approval IDs
issued for the corresponding images and reviewed seals.

```bash
: "${layer_approval_id:?Set the approval_id used for the verified layer build}"
[[ $layer_approval_id =~ ^b2-[0-9]{4}$ && $layer_approval_id != b2-0030 ]]
: "${program_approval_id:?Set the operator-issued GTK approval ID}"
: "${guest_approval_id:?Set the operator-issued guest builder approval ID}"
test "$program_approval_id" != "$guest_approval_id"
test "$program_approval_id" != "$layer_approval_id"
test "$guest_approval_id" != "$layer_approval_id"

guest_recipe=docker/ng/guest/recipe.arm64.json
guest_sha=f3b072005dab5f47db5bcbc7b278a73f08b2ac96f05db0022b5f0e9e4fb35ff2
program_sha=041e5950722574f7d262f5f3cf8970efcbf6e4d6d12fcb57acf825fb4f054248
check_sha "$guest_sha" "$guest_recipe"
check_sha "$program_sha" docker/program/recipe.json
scope python3 -I scripts/vm/guest_builder.py --arch arm64 --cache "$cache" check
scope python3 -I scripts/vm/guest_builder.py --arch arm64 --cache "$cache" check-program

program_image=opensuperficies-program-gtk-arm64:0.1.0
program_base=opensuperficies-desktop-arm64:1.1.0
program_base_id=$(jq -er .base_image_id docker/program/recipe.json)
check_local_image "$program_base" "$program_base_id"

build_program() {
    local build_command confirm
    build_command=$(scope sh scripts/program/build_program_image.sh)
    printf '%s\n' "$build_command"
    read -r -p 'Type BUILD to run the printed GTK build: ' confirm
    test "$confirm" = BUILD
    check_sha "$program_sha" docker/program/recipe.json
    require_unused_tag "$program_image"
    check_local_image "$program_base" "$program_base_id"
    scope sh -c "$build_command"
    check_local_image "$program_base" "$program_base_id"
}
with_approval "$program_image" "$program_sha" "$program_approval_id" \
    'B5 GTK program build from the pinned local ARM64 desktop image.' build_program
program_id=$(docker image inspect --format '{{.Id}}' "$program_image")
[[ $program_id =~ ^sha256:[0-9a-f]{64}$ ]]
check_local_image "$program_image" "$program_id"
printf 'GTK image ID %s\nGTK recipe SHA-256 %s\n' "$program_id" "$program_sha"
```

## Guest-builder gate and build

This is the replacement for the network-dependent `Dockerfile.builder` and
the operator approval required by `OQ-6` in `docker/ng/guest/construir.sh`.
Use the local Docker builder with BuildKit enabled. The verified packages
are mounted read-only during installation. The context is assembled inside
the durable cache and removed at the end of the approval attempt.

```bash
guest_image=srf-guest-builder:latest
guest_base=$(jq -er .base.reference "$guest_recipe")
guest_base_id=$(jq -er .base.image_id "$guest_recipe")
guest_base_digest=$(jq -er .base.registry_digest "$guest_recipe")

check_guest_base() {
    check_local_image "$guest_base" "$guest_base_id"
    docker image inspect --format '{{json .RepoDigests}}' "$guest_base" |
        jq -e --arg digest "$guest_base_digest" 'index($digest) != null' >/dev/null
}

build_guest() {
    local approval_dir=$1 confirm candidate
    local -a argv=(env DOCKER_BUILDKIT=1 docker build --pull=false --platform linux/arm64
        --network=none --no-cache --iidfile "$approval_dir/guest.iid"
        --build-arg "BASE_IMAGE=$guest_base" --build-arg DEB_ARCH=arm64 -)
    printf '%q ' "${argv[@]}"
    printf '< %q\n' "$guest_context"
    read -r -p 'Type BUILD to run the printed guest-builder build: ' confirm
    test "$confirm" = BUILD
    check_sha "$guest_sha" "$guest_recipe"
    check_sha "$guest_context_sha" "$guest_context"
    check_guest_base
    require_unused_tag "$guest_image"
    check_installed_approval /etc/opensuperficies/builder_approval.json "$approval_dir/build.json"
    scope "${argv[@]}" < "$guest_context"
    candidate=$(cat -- "$approval_dir/guest.iid")
    [[ $candidate =~ ^sha256:[0-9a-f]{64}$ ]]
    check_local_image "$candidate" "$candidate"
    check_guest_base
    require_unused_tag "$guest_image"
    docker image tag "$candidate" "$guest_image"
}

(
    set -euo pipefail
    umask 077
    check_guest_base
    guest_context=$(mktemp "$cache/context.arm64.XXXXXXXX.tar")
    trap 'rm -f -- "$guest_context"' EXIT
    scope python3 -I scripts/vm/guest_builder.py --arch arm64 --cache "$cache" context > "$guest_context"
    test "$(stat -c '%a' "$guest_context")" = 600
    guest_context_sha=66620efcfadb5292ebd35310f1971c8f164f5e112da9a3a067284452394617be
    check_sha "$guest_context_sha" "$guest_context"
    with_approval "$guest_image" "$guest_sha" "$guest_approval_id" \
        'B5 guest builder from the signed Debian Bookworm offline cache.' build_guest
)
guest_id=$(docker image inspect --format '{{.Id}}' "$guest_image")
[[ $guest_id =~ ^sha256:[0-9a-f]{64}$ ]]
check_local_image "$guest_image" "$guest_id"
printf 'Guest builder image ID %s\nGuest recipe SHA-256 %s\n' "$guest_id" "$guest_sha"
```

## Assemble and build the VM from scratch

Assemble the fresh GPT/ext4 guest from the GTK image and the newly built Debian
builder. Reuse the reviewed kernel and QEMU packages verified by the
[official VM rebuild procedure](IMAGE_REBUILD_OPERATOR.md).
Use the new seal printed below for the fresh VM approval.

```bash
cd "$build_tree/components/OpenSuperficies"
: "${layer_id:?Set the verified layer image ID from its build receipt}"
check_local_image opensuperficies-vm-agent-layer-arm64:0.1.0 "$layer_id"
check_local_image "$program_image" "$program_id"
check_local_image "$guest_image" "$guest_id"
reviewed="${B5_REVIEWED_COMPONENT:?Set B5_REVIEWED_COMPONENT to the verified OpenSuperficies tree}"
cmp "$reviewed/docker/vm/vendor/DIGEST" docker/vm/vendor/DIGEST
cmp "$reviewed/docker/vm/vendor/SHA256SUMS" docker/vm/vendor/SHA256SUMS
(cd "$reviewed/docker/vm/vendor" && sha256sum --strict -c SHA256SUMS)
vendor_entry='^[0-9a-f]{64}  ([A-Za-z0-9][A-Za-z0-9.+_~:%-]*\.deb)$'
while IFS= read -r entry; do
    [[ $entry =~ $vendor_entry ]]
    deb=${BASH_REMATCH[1]}
    install -m 0644 -- "$reviewed/docker/vm/vendor/$deb" "docker/vm/vendor/$deb"
    test "$(stat -c '%a' "docker/vm/vendor/$deb")" = 644
done < docker/vm/vendor/SHA256SUMS
kernel_sha=aa0d088fd36b5205d7485b667dbe74c77f0bc8fb74c8647901f3a0efcb208c8f
check_sha "$kernel_sha" "$reviewed/guest/Image"
install -Dm444 -- "$reviewed/guest/Image" guest/Image
test "$(stat -c '%a' guest/Image)" = 444
test "$(GOTOOLCHAIN=local go env GOVERSION)" = 'go1.26.4'

scope sh scripts/vm/build_guest_rootfs.sh
test "$(stat -c '%a' build/vm_guest)" = 755
(cd build/vm_guest && sha256sum --strict -c MANIFEST.sha256)
agent_sha=$(awk '{print $1}' docker/vm/guest/AGENT.sha256)
jq -e --arg builder "$guest_id" --arg base "$program_id" --arg agent "$agent_sha" \
    '.builder_image_id == $builder and .base_image_id == $base and .agent_sha256 == $agent' \
    build/vm_guest/PROVENANCE.json >/dev/null
mkdir -p build/room_CAPSULE
test "$(stat -c '%a' build/room_CAPSULE)" = 755
scope env GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local CGO_ENABLED=0 GOOS=linux GOARCH=arm64 \
    go build -trimpath -buildvcs=false -ldflags='-s -w -buildid=' \
    -o build/room_CAPSULE/srf-vm-entry ./cmd/srf-vm-entry
chmod 0755 build/room_CAPSULE/srf-vm-entry
test "$(stat -c '%a' build/room_CAPSULE/srf-vm-entry)" = 755
(cd docker/vm/vendor && sha256sum --strict -c SHA256SUMS)
check_sha "$kernel_sha" guest/Image
scope python3 -I scripts/vm/print_build.py --seal
scope python3 -I scripts/vm/print_build.py --check-inputs
vm_sha=$(sha256sum < docker/vm/recipe.json)
vm_sha=${vm_sha%% *}
printf 'VM recipe SHA-256 %s\n' "$vm_sha"
```

Have the operator review the printed `vm_sha`, `program_id`, `guest_id` and
`build/vm_guest/PROVENANCE.json` before issuing `vm_approval_id`. The November
`b2-0031` VM approval belongs to a prior recipe. Preserve the held parent under
a local backup tag before the official VM printer replaces its canonical tag.

```bash
: "${vm_approval_id:?Set the operator-issued VM approval ID for the reviewed seal}"
[[ $vm_approval_id =~ ^b2-[0-9]{4}$ && $vm_approval_id != b2-0030 && $vm_approval_id != b2-0031 ]]
test "$vm_approval_id" != "$program_approval_id"
test "$vm_approval_id" != "$guest_approval_id"
test "$vm_approval_id" != "$layer_approval_id"
vm_image=opensuperficies-vm-arm64:0.1.0
vm_parent=sha256:164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37
vm_backup=opensuperficies-vm-arm64:0.1.0-pre-snapshot
check_local_image "$vm_image" "$vm_parent"
if [[ -z $(docker image ls --quiet "$vm_backup") ]]; then
    docker image tag "$vm_parent" "$vm_backup"
fi
check_local_image "$vm_backup" "$vm_parent"

build_vm() {
    local build_command confirm
    check_sha "$vm_sha" docker/vm/recipe.json
    scope python3 -I scripts/vm/print_build.py --check-inputs
    build_command=$(scope sh scripts/vm/build_vm_image.sh)
    printf '%s\n' "$build_command"
    read -r -p 'Type BUILD to run the printed offline VM build: ' confirm
    test "$confirm" = BUILD
    check_sha "$vm_sha" docker/vm/recipe.json
    check_local_image "$vm_image" "$vm_parent"
    scope sh -c "$build_command"
}
with_approval "$vm_image" "$vm_sha" "$vm_approval_id" \
    'B5 VM assembled from the sealed Bookworm guest builder and GTK image.' build_vm "$vm_parent"
vm_id=$(docker image inspect --format '{{.Id}}' "$vm_image")
[[ $vm_id =~ ^sha256:[0-9a-f]{64}$ ]]
test "$vm_id" != "$vm_parent"
check_local_image "$vm_image" "$vm_id"
check_local_image "$vm_backup" "$vm_parent"
printf 'Rebuilt VM ID %s\nVM recipe SHA-256 %s\n' "$vm_id" "$vm_sha"
check_sha 8759ae4ffa2c958077759cb4a6a5e691f9118d01fc717a90cee435a6d53bc8df \
    /etc/opensuperficies/builder_approval.json
test "$(stat -c '%U:%G %a' /etc/opensuperficies/builder_approval.json)" = 'root:root 644'
```

## Compare both candidates in the private stack

Extract each closure by immutable image ID. Check both guest manifests and
root partitions, and verify the executable in each disk against the tracked
`docker/vm/guest/AGENT.sha256`. Keep both closure digests with the comparison.
The expected agent SHA-256 is
`622d8d70ffa36dfee6826e17b142c6ac71aa73b2fca22cc1d0fa8fbb2acb18bc` [MEASURED].

```bash
proof=$(mktemp -d "$B5_BUILD_PARENT/b5-vm-compare.XXXXXXXX")
scope env PYTHONPATH="$build_tree/daemon-adapter/internal/headless" python3 -Bs - \
    "$proof" "$PWD" "$layer_id" "$vm_id" <<'PY'
from pathlib import Path
import sys
import qemu_desk_launch as q

proof, source = map(Path, sys.argv[1:3])
for name, image_id in zip(('layer', 'scratch'), sys.argv[3:], strict=True):
    info = q.extract_vm_closure(proof / name, image_ref=image_id, opensuperficies_root=source)
    print(name, info['image_id'], info['manifest_sha256'])
PY

for variant in layer scratch; do
    guest_dir="$proof/$variant/guest"
    (cd "$guest_dir" && sha256sum --strict -c MANIFEST.sha256)
    scope sfdisk --verify "$guest_dir/root.raw"
    partition=$(sfdisk --json "$guest_dir/root.raw" |
        jq -re '.partitiontable | select(.label == "gpt" and .sectorsize == 512)
            | .partitions | select(length == 1) | .[0]
            | select(.start == 2048 and .size == 6291456) | .size')
    scope dd if="$guest_dir/root.raw" of="$proof/root.ext4" iflag=skip_bytes,count_bytes \
        skip=1048576 count="$((partition * 512))" conv=sparse status=none
    scope e2fsck -fn "$proof/root.ext4"
    (cd "$proof"
     scope debugfs -R 'dump /usr/local/bin/srf-guest-agent srf-guest-agent' root.ext4
     sha256sum --strict -c "$build_tree/components/OpenSuperficies/docker/vm/guest/AGENT.sha256"
     mv srf-guest-agent "$variant.agent"
     rm root.ext4)
done
cmp "$proof/layer.agent" "$proof/scratch.agent"
```

Use the owner-private B5 stack.
For each candidate, use the layer procedure's private setup and profile
measurement with the corresponding image ID and closure. Apply the enrollment
and preflight from [R3 install plan](R3_INSTALL_PLAN.md) inside the private
stack, using its owner, Tools socket, registry and ledger. Keep the controller,
Tools, desk profile inputs and operator action sequence the same across runs.
Set `private_setup` to the active private registry and `candidate_id` to the
immutable image ID for that run. Use the attach values from the operator's
running desk and the qualified per-candidate `G02_INSTALL_PINS` described in
[G02 / T20 live script](G02_LIVE_SCRIPT.md). Those live values are
ABSENT — do not invent.

```bash
: "${private_setup:?Set the active private stack registry}"
: "${candidate_id:?Set the measured layer or scratch image ID for this cycle}"
: "${G02_ROOT:?Set the installed private controller source}"
: "${G02_INSTALL_PINS:?Set the qualified pins for this candidate}"
: "${G02_LIVE_LINES:?Set the private stack LIVE_LINES.jsonl}"
case "$candidate_id" in
    "$layer_id"|"$vm_id") ;;
    *) exit 3 ;;
esac
jq -e --arg id "$candidate_id" '.vm_image == $id' "$private_setup" >/dev/null
scope bash "$G02_ROOT/docs/b5/G02_RUN.sh" cli
scope bash "$G02_ROOT/docs/b5/G02_RUN.sh" mcp
```

Use separate desk cycles for CLI and MCP under each image. Save the verified
frame and document markers, correlated operator takeover and release events,
`CONTROL_REVOKED` refusals, resumed input, and release receipts joining
`START` and `END` to the same run with no remaining charge. Compare those outcomes
as specified in the G02 script. A failed preflight, missing receipt or failed
row stops parity certification.

## KEEP and amd64

KEEP stores the tracked Dockerfiles, recipe stamps and seals, snapshot
timestamps, signing and primary key fingerprints, and metadata, image and
package digests. Downloaded packages stay in the local gitignored cache.

To add amd64, supply an independently verified local Debian amd64 base and
its image ID, repository digest and dpkg status digest. Fetch and verify the
amd64 `Packages.xz` for the pinned suites under
`<suite>/main/binary-amd64/Packages.xz`, resolve the amd64 transaction against
that base and cache the architecture-specific and architecture-independent
archives selected by the resolver. Seal `docker/ng/guest/recipe.amd64.json`.
Provision a verified amd64 desktop base with the required GTK packages and
seal `docker/program/recipe.amd64.json` with its base ID, installed versions and
archive digests from the signed amd64 index. Use
`guest_builder.py --arch amd64` and `scripts/program/print_build.py --arch amd64`
with `linux/amd64`, `DEB_ARCH=amd64` and an `x86_64` approval. Use an amd64
runner or an operator-qualified emulator. An amd64 VM further needs an amd64
kernel, QEMU vendor package lock, guest assembly and VM recipe qualification.
The amd64 locks, bases, approvals and qualification receipts are
ABSENT — do not invent.

These instructions are scoped to the signed B5 sources, the pinned Debian
archives, the reviewed offline VM inputs and the private G02 stack.
