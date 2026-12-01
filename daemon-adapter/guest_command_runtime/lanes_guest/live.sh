#!/bin/sh
# Trusted PID 1 invokes only the fixed stages of this guest fixture.
set -efu
export PATH=/bin LANG=C HOME=/root
unset CDPATH ENV BASH_ENV
umask 077

group=/sys/fs/cgroup
[ "$(id -u)" = 0 ] || exit 126

prepare() {
    /bin/busybox mount -t sysfs -o nosuid,nodev,noexec sysfs /sys
    /bin/busybox mount -t cgroup2 -o nosuid,nodev,noexec cgroup2 "$group"
    /bin/busybox mount -t tmpfs -o nosuid,nodev,noexec,size=24M tmpfs /work
    grep -q '^some ' /proc/pressure/memory
    grep -q '^some ' /proc/pressure/cpu
    printf '+memory +pids\n' > "$group/cgroup.subtree_control"
    for lane in 0 1; do
        leaf=$group/$lane
        work=/work/lane$lane
        mkdir -m 700 "$leaf" "$work"
        printf '67108864\n' > "$leaf/memory.max"
        printf '0\n' > "$leaf/memory.swap.max"
        printf '24\n' > "$leaf/pids.max"
        GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null git init -q --template=/etc/git-template "$work"
        printf 'lane-%s\n' "$lane" > "$work/marker"
        ln -s "/work/lane$((1 - lane))/marker" "$work/escape-link"
        /bin/busybox chown -R "1000$lane:1000$lane" "$work"
        alternate=$work/.git/objects/info/alternates
        printf '/objects\n' > "$alternate"
        /bin/busybox chown 0:0 "$alternate"
        chmod 444 "$alternate"
    done
}

run_lane() {
    case "$1" in 0|1) ;; *) exit 126 ;; esac
    exec /sbin/lane-run "$1" / "/work/lane$1" "$group/$1" /bin/sh -ec '
        lane=$1
        foreign=/work/lane$((1 - lane))/marker
        [ "$(id -u):$(id -g):$(id -G)" = "1000$lane:1000$lane:1000$lane" ]
        [ "$(cat /work/marker)" = "lane-$lane" ]
        if cat "$foreign" 2>/dev/null || cat /work/escape-link 2>/dev/null ||
           cat "/proc/1/root$foreign" 2>/dev/null ||
           (printf corrupted > /work/escape-link) 2>/dev/null; then
            exit 1
        fi
        /bin/lane-probe "$lane"
        printf "entered-%s\n" "$lane" >> /work/marker
        touch /work/ready
        for attempt in $(seq 1 160); do
            [ ! -e /work/go ] || exit 0
            sleep 0.05
        done
        exit 1
    ' lane "$1"
}

check_markers() {
    for lane in 0 1; do
        [ "$(cat "/work/lane$lane/marker")" = "$(printf 'lane-%s\nentered-%s' "$lane" "$lane")" ] || return 1
    done
}

release_lanes() {
    for attempt in $(seq 1 100); do
        if [ -f /work/lane0/ready ] && [ -f /work/lane1/ready ]; then
            check_markers
            grep -qx 'populated 1' "$group/0/cgroup.events"
            grep -qx 'populated 1' "$group/1/cgroup.events"
            grep -qx "$1" "$group/0/cgroup.procs"
            grep -qx "$2" "$group/1/cgroup.procs"
            [ "$(stat -c %i "$group/0")" != "$(stat -c %i "$group/1")" ]
            touch /work/lane0/go /work/lane1/go
            return
        fi
        sleep 0.05
    done
    return 1
}

mount03() {
    [ -r /sys/class/block/loop0/dev ] || return 21
    grep -qw ext4 /proc/filesystems || return 22
    [ "$(cat /sys/class/block/loop0/dev)" = 7:0 ]
    [ ! -e /sys/class/block/loop0/loop/backing_file ]
    dir=$(/bin/busybox mktemp -d /tmp/mount03.XXXXXX)
    # The LTP NOSUID child must be able to traverse the temporary parent.
    chmod 711 "$dir"
    dev=/dev/loop0
    [ ! -e "$dev" ]
    /bin/busybox mknod -m 0600 "$dev" b 7 0
    /bin/busybox truncate -s 300M "$dir/disk"
    /bin/busybox losetup "$dev" "$dir/disk"
    [ "$(cat /sys/class/block/loop0/loop/backing_file)" = "$dir/disk" ]
    [ "$(cat /sys/class/block/loop0/size)" = 614400 ]
    [ "$(cat /sys/class/block/loop0/ro)" = 0 ]
    if grep -q ' 7:0 ' /proc/self/mountinfo; then
        return 1
    fi
    rc=0
    PATH=/sbin/ltp:/bin TMPDIR="$dir" LTP_DEV="$dev" LTP_SINGLE_FS_TYPE=ext4 \
        /bin/busybox timeout 16 /sbin/ltp/mount03 > "$dir/result" 2>&1 || rc=$?
    cat "$dir/result"
    /bin/busybox losetup -d "$dev"
    [ ! -e /sys/class/block/loop0/loop/backing_file ]
    rm "$dev"
    [ "$rc" = 0 ]
    grep -Fq "Using test device LTP_DEV='$dev'" "$dir/result"
    grep -Eq '^passed[[:space:]]+[1-9][0-9]*$' "$dir/result"
    rm -rf -- "$dir"
}

finish() {
    check_markers
    for lane in 0 1; do
        grep -qx 'populated 0' "$group/$lane/cgroup.events"
        rmdir "$group/$lane"
        rm -rf -- "/work/lane$lane"
    done
    /bin/busybox umount /work
    /bin/busybox umount "$group"
    mount03
}

case "$1:$#" in
    prepare:1) prepare ;;
    run:2) run_lane "$2" ;;
    release:3) release_lanes "$2" "$3" ;;
    finish:1) finish ;;
    *) exit 126 ;;
esac
