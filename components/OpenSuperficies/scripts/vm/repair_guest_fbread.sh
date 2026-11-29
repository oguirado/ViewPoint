#!/usr/bin/env bash
# Add the framebuffer binary to the pinned profile-repaired LegacyVision guest.
set -euo pipefail
umask 077
export LC_ALL=C

refuse() {
    printf 'AUSENTE — %s\n' "$1" >&2
    exit 3
}

if [[ $# != 1 || ! -d $1 ]]; then
    refuse 'pinned profile-repaired guest directory required'
fi
parent=$(realpath -e -- "$1")
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
cd -- "$repo"
if [[ -e build/vm_guest || -L build/vm_guest || -L build ]]; then
    refuse 'existing guest output or symlinked build directory'
fi
for name in Image root.raw MANIFEST.sha256 PROVENANCE.json; do
    if [[ ! -f "$parent/$name" || -L "$parent/$name" ]]; then
        refuse 'parent guest inputs must be regular files'
    fi
done
if ! (cd -- "$parent" && sha256sum --strict -c <<'PINS'
aa0d088fd36b5205d7485b667dbe74c77f0bc8fb74c8647901f3a0efcb208c8f  Image
a70097fd84c2f25febcc207d4844067cf94063c2cfb89e98e855ac1559932317  root.raw
9d661f227b8bb65114d164524fa17f6ba3e28624b465b67f08c49abb1c6b46ed  MANIFEST.sha256
6faa1c546b57eb2dcfc70396d50fc6673e5ba67c4038404cbed974cc8d93f81d  PROVENANCE.json
PINS
); then
    refuse 'parent guest digest mismatch'
fi

mkdir -p build
scratch=$(mktemp -d "$repo/build/.guest-fbread.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
python3 -I -B scripts/vm/test_guest.py --artifacts "$parent"

export GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local CGO_ENABLED=0 GOOS=linux GOARCH=arm64
go build -trimpath -buildvcs=false -ldflags='-s -w -buildid=' \
    -o "$scratch/srf-fbread" ./cmd/srf-fbread
chmod 0555 "$scratch/srf-fbread"

# Use the partition coordinates checked by test_guest.py.
dd if="$parent/root.raw" of="$scratch/root.ext4" bs=1M skip=1 count=3072 conv=sparse status=none
(
    cd -- "$scratch"
    path=/usr/local/libexec/srf-fbread
    before=$(debugfs -R "stat $path" root.ext4 2>&1)
    if ! grep -Fq "$path: File not found by ext2_lookup" <<< "$before"; then
        refuse 'expected missing framebuffer helper in parent guest'
    fi
    # Keep ext4 timestamps deterministic using the profile repair time.
    export E2FSPROGS_FAKE_TIME=$((0x6b0af328))
    debugfs -w -R "write srf-fbread $path" root.ext4
    after=$(debugfs -R "stat $path" root.ext4 2>&1)
    printf '%s\n' "$after"
    grep -Eq 'Type: regular[[:space:]]+Mode:[[:space:]]+0555' <<< "$after"
    grep -Eq 'User:[[:space:]]+0[[:space:]]+Group:[[:space:]]+0' <<< "$after"
    debugfs -R "dump $path installed-fbread" root.ext4
    cmp -- srf-fbread installed-fbread
    e2fsck -fn root.ext4
)

bundle="$scratch/bundle"
mkdir -- "$bundle"
install -m 0444 -- "$parent/Image" "$bundle/Image"
cp --reflink=auto --sparse=always -- "$parent/root.raw" "$bundle/root.raw"
chmod 0600 "$bundle/root.raw"
dd if="$scratch/root.ext4" of="$bundle/root.raw" bs=1M seek=1 conv=notrunc status=none
chmod 0444 "$bundle/root.raw"
(cd -- "$bundle" && sha256sum Image root.raw > MANIFEST.sha256)

python3 -I -B - "$parent" "$bundle" <<'PY'
import json
from pathlib import Path
import runpy
import sys

parent, bundle = map(Path, sys.argv[1:])
checks = runpy.run_path('scripts/vm/test_guest.py')
digest = checks['digest']
record = json.loads((parent / 'PROVENANCE.json').read_text())
parent_pins = {
    'root_raw_sha256': record['root_raw_sha256'],
    'manifest_sha256': record['manifest_sha256'],
    'provenance_sha256': digest(parent / 'PROVENANCE.json'),
}
record.update(
    root_raw_sha256=digest(bundle / 'root.raw'),
    manifest_sha256=digest(bundle / 'MANIFEST.sha256'),
    relay_sha256=digest(Path('build/room_CAPSULE/srf-vm-entry')),
    fbread_sha256=digest(bundle.parent / 'srf-fbread'),
    fbread_repair={
        'parent': parent_pins,
        'repair_sha256': digest(Path('scripts/vm/repair_guest_fbread.sh')),
        'guest_path': '/usr/local/libexec/srf-fbread',
        'verification': 'absent before, root-owned regular file mode 0555 after, exact binary match, e2fsck -fn passed',
    },
)
(bundle / 'PROVENANCE.json').write_text(json.dumps(record, indent=2, sort_keys=True) + '\n')
checks['check_artifacts'](bundle)
PY
chmod 0444 "$bundle/MANIFEST.sha256" "$bundle/PROVENANCE.json"
mv -T -n -- "$bundle" build/vm_guest
test ! -e "$bundle"
printf '%s\n' 'VM_GUEST_FBREAD_REPAIRED'
