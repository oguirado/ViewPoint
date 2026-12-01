#!/usr/bin/env bash
# Run both gate modes of this lane inside the declared scope and record each exit with its output.
#
# Each mode is admitted first by the RAM rule of 25 Nov and its figure is logged. The scope is
# systemd-run --user --scope with MemoryHigh=6G, MemoryMax=8G, MemorySwapMax=0 on CPUs 0-15;
# niceness is inherited.
set -uo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY BASH_ENV
here=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
lane=$(cd -P -- "$here/.." && pwd -P)
mkdir -p "$here/check"
: > "$here/own_gate.log"
for mode in positive negative; do
    tries=0
    while :; do
        admission=$(taskset -c 0-15 python3 -I -B "$lane/rpr_host.py" admission)
        arc=$?
        printf '{"event":"own_gate_admission","mode":"%s","admission_rc":%s,"figure":%s}\n' "$mode" "$arc" "$admission" >> "$here/own_gate.log"
        [[ $arc == 0 ]] && break
        if (( arc == 2 )) || (( tries++ >= 30 )); then
            printf '{"reason":"ram_admission_hold","retry_when":"MemAvailable admits another 8 GiB scope","next_command":["bash","%s"]}\n' \
                "$here/run_gate.sh" >&2
            cat "$here/own_gate.log"
            exit 2
        fi
        sleep 120
    done
    start=$SECONDS
    systemd-run --user --scope --quiet --collect --expand-environment=no \
        -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- \
        /usr/bin/taskset -c 0-15 /usr/bin/bash "$lane/check.sh" "$mode" \
        > "$here/check/$mode.log" 2> "$here/check/$mode.err"
    rc=$?
    printf '%s\n' "$rc" > "$here/check/$mode.rc"
    printf '{"event":"own_gate","mode":"%s","rc":%s,"wall_s":%s,"scope":"systemd-run --user --scope MemoryHigh=6G MemoryMax=8G MemorySwapMax=0 taskset 0-15, niceness inherited"}\n' \
        "$mode" "$rc" "$((SECONDS - start))" | tee -a "$here/own_gate.log"
done
