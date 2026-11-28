#!/usr/bin/env bash
# Prepare the reviewed graphical VM root offline from the pinned LegacyVision bundle.
set -euo pipefail
umask 077
export LC_ALL=C

refuse() {
    printf '{"reason":"%s","retry_after":null,"next_command":"%s"}\n' "$1" "$2" >&2
    exit 3
}

if [[ $# != 1 || ! -d $1 ]]; then
    refuse 'pinned LegacyVision bundle directory required' 'ls -l Image root.raw MANIFEST.sha256 PROVENANCE.json'
fi
legacy=$(realpath -e -- "$1")
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
cd -- "$repo"
if [[ -e build/vm_guest || -L build/vm_guest || -L build ]]; then
    refuse 'existing guest output or symlinked build directory' 'ls -ld build build/vm_guest'
fi
for name in Image root.raw MANIFEST.sha256 PROVENANCE.json; do
    if [[ ! -f "$legacy/$name" || -L "$legacy/$name" ]]; then
        refuse 'LegacyVision inputs must be regular files' 'ls -l Image root.raw MANIFEST.sha256 PROVENANCE.json'
    fi
done
if ! (cd -- "$legacy" && sha256sum --strict -c <<'PINS'
aa0d088fd36b5205d7485b667dbe74c77f0bc8fb74c8647901f3a0efcb208c8f  Image
694cc5fb5dbb6741eea6a0c01dd70e8e9078b80918cfa657b0d4887649463531  root.raw
aaedf3195387507d1195ba13ccf442455243e0ba0ae5fa862c6fd470e8ff12b7  MANIFEST.sha256
5731793d527a7f0affd4b5991955de82aec04b369f82a6ce67c0b5ca15caec6b  PROVENANCE.json
PINS
); then
    refuse 'LegacyVision input digest mismatch' 'sha256sum Image root.raw MANIFEST.sha256 PROVENANCE.json'
fi

mkdir -p build
scratch=$(mktemp -d "$repo/build/.guest-profile.XXXXXXXX")
cleanup() {
    rc=$?
    rm -rf -- "$scratch"
    if (( rc != 0 )); then
        refuse 'offline guest repair failed; inspect the preceding check' 'command -v dd debugfs e2fsck python3'
    fi
}
trap cleanup EXIT

# The pinned disk uses a root partition at byte offset 1 MiB with length 3 GiB
# [CITED: vm-guest-provenance/v1 and scripts/vm/test_guest.py].
python3 -I -B - "$legacy" <<'PY'
import runpy
import sys

runpy.run_path('scripts/vm/test_guest.py')['check_artifacts'](sys.argv[1])
PY
dd if="$legacy/root.raw" of="$scratch/root.ext4" bs=1M skip=1 count=3072 conv=sparse status=none
before=$(debugfs -R 'stat /profile' "$scratch/root.ext4" 2>&1)
grep -q '^/profile: File not found by ext2_lookup' <<< "$before"

# Freeze the inode and filesystem write time to the reviewed repair time
# [CITED: vm-guest-preparation.log, /profile inode stat].
export E2FSPROGS_FAKE_TIME=$((0x6b0af328))
debugfs -w -R 'mkdir /profile' "$scratch/root.ext4"
debugfs -w -R 'set_inode_field /profile mode 040700' "$scratch/root.ext4"
after=$(debugfs -R 'stat /profile' "$scratch/root.ext4" 2>&1)
printf '%s\n' "$after"
grep -Eq 'Type: directory[[:space:]]+Mode:[[:space:]]+0700' <<< "$after"
grep -Eq 'User:[[:space:]]+0[[:space:]]+Group:[[:space:]]+0' <<< "$after"
e2fsck -fn "$scratch/root.ext4"

bundle="$scratch/bundle"
mkdir -- "$bundle"
install -m 0444 -- "$legacy/Image" "$bundle/Image"
cp --reflink=auto --sparse=always -- "$legacy/root.raw" "$bundle/root.raw"
chmod 0600 "$bundle/root.raw"
dd if="$scratch/root.ext4" of="$bundle/root.raw" bs=1M seek=1 conv=notrunc status=none
chmod 0444 "$bundle/root.raw"
(cd -- "$bundle" && sha256sum Image root.raw > MANIFEST.sha256)

python3 -I -B - "$legacy" "$bundle" <<'PY'
import json
from pathlib import Path
import runpy
import sys

legacy, bundle = map(Path, sys.argv[1:])
checks = runpy.run_path('scripts/vm/test_guest.py')
digest = checks['digest']
previous = json.loads((legacy / 'PROVENANCE.json').read_text())
parent_keys = ('git_commit', 'root_raw_sha256', 'manifest_sha256', 'relay_sha256')
parent_pins = {key: previous[key] for key in parent_keys}
parent_pins['provenance_sha256'] = digest(legacy / 'PROVENANCE.json')
record = {
    **previous,
    'root_raw_sha256': digest(bundle / 'root.raw'),
    'manifest_sha256': digest(bundle / 'MANIFEST.sha256'),
    'relay_sha256': digest(Path('build/room_CAPSULE/srf-vm-entry')),
    'profile_mount_point_repair': {
        'parent': parent_pins,
        'repair_sha256': digest(Path('scripts/vm/repair_guest_profile.sh')),
        'operations': ['mkdir /profile', 'set_inode_field /profile mode 040700'],
        'verification': 'absent before, root-owned directory mode 0700 after, e2fsck -fn passed',
    },
}
(bundle / 'PROVENANCE.json').write_text(json.dumps(record, indent=2, sort_keys=True) + '\n')
checks['check_artifacts'](bundle)
PY
chmod 0444 "$bundle/MANIFEST.sha256" "$bundle/PROVENANCE.json"
mv -T -n -- "$bundle" build/vm_guest
test ! -e "$bundle"
printf '%s\n' 'VM_GUEST_PROFILE_REPAIRED'
