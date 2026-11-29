#!/usr/bin/env bash
# Replace the GTK entrypoint in the pinned framebuffer-repaired guest offline.
set -euo pipefail
umask 077
export LC_ALL=C

refuse() {
    printf 'AUSENTE — %s\n' "$1" >&2
    exit 3
}

[[ $# == 1 && -d $1 ]] || refuse 'pinned framebuffer-repaired guest directory required'
parent=$(realpath -e -- "$1")
repo=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd -P)
cd -- "$repo"
[[ ! -e build/vm_guest && ! -L build/vm_guest && ! -L build ]] ||
    refuse 'existing guest output or symlinked build directory'
for name in Image root.raw MANIFEST.sha256 PROVENANCE.json; do
    [[ -f "$parent/$name" && ! -L "$parent/$name" ]] ||
        refuse 'parent guest inputs must be regular files'
done
(
    cd -- "$parent"
    sha256sum --strict -c <<'PINS'
aa0d088fd36b5205d7485b667dbe74c77f0bc8fb74c8647901f3a0efcb208c8f  Image
013bc5c84772f66c6b566785a005d8fbf77e2294045808b135d224dcb8c80fb5  root.raw
250efb67bf878ecb78344d82b4e040cad5fa006fb2be0ce1e7253b29cdd382aa  MANIFEST.sha256
0c05fc2f8f6784dcc5e7c943f1e7615b9503c0d3fb6ddfdaae06d1aeecfbe8d2  PROVENANCE.json
PINS
) || refuse 'parent guest digest mismatch'

python3 -I -B scripts/vm/test_guest.py --artifacts "$parent"
mkdir -p build
scratch=$(mktemp -d "$repo/build/.guest-readiness.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
python3 -I -B scripts/vm/stage_guest_program.py "$repo" "$scratch"

# Preserve the reviewed GPT and the rest of the installed guest.
dd if="$parent/root.raw" of="$scratch/root.ext4" bs=1M skip=1 count=3072 conv=sparse status=none
(
    cd -- "$scratch"
    entry=/usr/local/bin/identity-entrypoint.sh
    debugfs -R "dump $entry previous-entrypoint.sh" root.ext4
    printf '%s  %s\n' fe4fdc0a6259e69ecaa7f0a83e3aa6c6627238c9cce3d84943e728c7f7bac96d previous-entrypoint.sh |
        sha256sum --strict -c
    debugfs -R 'dump /usr/local/bin/identity-xpra-layer.sh installed-xpra.sh' root.ext4
    cmp -- identity-xpra-layer.sh installed-xpra.sh
    export E2FSPROGS_FAKE_TIME=$((0x6b0af328))
    debugfs -w -R "rm $entry" root.ext4
    debugfs -w -R "write identity-entrypoint.sh $entry" root.ext4
    debugfs -w -R "set_inode_field $entry mode 0100555" root.ext4
    installed=$(debugfs -R "stat $entry" root.ext4)
    printf '%s\n' "$installed"
    grep -Eq 'Type: regular[[:space:]]+Mode:[[:space:]]+0555' <<< "$installed"
    grep -Eq 'User:[[:space:]]+0[[:space:]]+Group:[[:space:]]+0' <<< "$installed"
    debugfs -R "dump $entry installed-entrypoint.sh" root.ext4
    cmp -- identity-entrypoint.sh installed-entrypoint.sh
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
record['readiness_repair'] = {
    'parent_root_sha256': record['root_raw_sha256'],
    'parent_provenance_sha256': digest(parent / 'PROVENANCE.json'),
    'repair_sha256': digest(Path('scripts/vm/repair_guest_readiness.sh')),
    'stager_sha256': digest(Path('scripts/vm/stage_guest_program.py')),
    'entrypoint_sha256': digest(bundle.parent / 'identity-entrypoint.sh'),
    'guest_path': '/usr/local/bin/identity-entrypoint.sh',
}
record.update(root_raw_sha256=digest(bundle / 'root.raw'),
              manifest_sha256=digest(bundle / 'MANIFEST.sha256'))
(bundle / 'PROVENANCE.json').write_text(json.dumps(record, indent=2, sort_keys=True) + '\n')
checks['check_artifacts'](bundle)
PY
chmod 0444 "$bundle/MANIFEST.sha256" "$bundle/PROVENANCE.json"
mv -T -n -- "$bundle" build/vm_guest
test ! -e "$bundle"
printf '%s\n' 'VM_GUEST_READINESS_REPAIRED'
