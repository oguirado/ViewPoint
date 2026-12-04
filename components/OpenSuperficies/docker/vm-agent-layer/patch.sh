#!/bin/sh
set -eu
export LC_ALL=C TZ=UTC E2FSPROGS_FAKE_TIME=1796140800
inputs=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
guest=$(CDPATH='' cd -- "$1" && pwd)
output=$(CDPATH='' cd -- "$2" && pwd)
test "$guest" != "$output"
test ! -e "$output/root.raw"
test ! -e "$output/MANIFEST.sha256"

(cd "$inputs" && sha256sum --strict -c AGENT.sha256)
(cd "$guest" && sha256sum --strict -c "$inputs/BASE.sha256")
# The sealed disk has a single 3 GiB ext4 partition at LBA 2048.
fs_offset=1048576
fs_size=3221225472
agent=/usr/local/bin/srf-guest-agent
work=$(mktemp -d)
trap 'rm -f -- "$work/root.ext4" "$work/baked-agent" "$work/srf-guest-agent"; rmdir -- "$work"' EXIT
trap 'exit 1' HUP INT TERM
cd "$work"
dd if="$guest/root.raw" of=root.ext4 iflag=skip_bytes,count_bytes \
    skip="$fs_offset" count="$fs_size" conv=sparse status=none
test "$(stat -c %s root.ext4)" -eq "$fs_size"
debugfs -R "dump $agent baked-agent" root.ext4
printf '%s  %s\n' 9e01c98440c4378ee748ec16c763ff8e34a4d9d9d57167de0452c3f3a2ed7d4c baked-agent |
    sha256sum --strict -c

cp -- "$inputs/srf-guest-agent" srf-guest-agent
debugfs -w -f - root.ext4 <<EOF
rm $agent
write srf-guest-agent $agent
set_inode_field $agent mode 0100755
set_inode_field $agent uid 0
set_inode_field $agent gid 0
EOF
e2fsck -fn root.ext4
rm -- srf-guest-agent
debugfs -R "dump $agent srf-guest-agent" root.ext4
sha256sum --strict -c "$inputs/AGENT.sha256"

cp --sparse=always -- "$guest/root.raw" "$output/root.raw"
chmod 0644 "$output/root.raw"
dd if=root.ext4 of="$output/root.raw" oflag=seek_bytes seek="$fs_offset" conv=notrunc status=none
{
    cd "$guest"
    sha256sum Image
    cd "$output"
    sha256sum root.raw
} > "$output/MANIFEST.sha256"
cmp -- "$inputs/MANIFEST.sha256" "$output/MANIFEST.sha256"
chmod 0444 "$output/root.raw" "$output/MANIFEST.sha256"
touch -d "@$E2FSPROGS_FAKE_TIME" "$output/root.raw" "$output/MANIFEST.sha256"
