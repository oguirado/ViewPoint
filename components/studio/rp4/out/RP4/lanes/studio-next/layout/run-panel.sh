#!/usr/bin/env bash
# Layout's detached layout-replay entry point. Only a depth-0 caller can dispatch.
set -euo pipefail
cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY
refuse() {
    jq -cn --arg reason "$1" --arg when "$2" \
        '{reason:$reason,retry_when:$when,next_command:["./run-panel.sh","layout-replay","--retry","initial"]}'
    exit "$3"
}
[[ $# -ge 3 && "$1" == layout-replay && "$2" == --retry && "$3" == initial ]] ||
    refuse invalid_layout_panel_command 'supply layout-replay --retry initial' 2
if [[ "${4-}" == --check-only && $# == 4 ]]; then
    receipt=$(/usr/bin/python3 -IB stop-camera/panel_stage.py verify) || {
        rc=$?
        printf '%s\n' "$receipt"
        exit "$rc"
    }
    exec ./check.sh positive
fi
[[ $# == 3 ]] || refuse invalid_layout_panel_command 'supply layout-replay --retry initial' 2
for name in SWARM_DEPTH NEWTON_DEPTH NEWTON_PROFUNDIDAD; do
    [[ "${!name:-0}" =~ ^0+$ ]] || refuse recursion_obrero_vetada 'from a depth-0 shell' 5
done
technical=$(./check.sh positive) || {
    rc=$?
    printf '%s\n' "$technical"
    exit "$rc"
}
receipt=$(/usr/bin/python3 -IB stop-camera/panel_stage.py verify) || {
    rc=$?
    printf '%s\n' "$receipt"
    exit "$rc"
}
[[ $(jq -er .status <<< "$receipt") == READY_FOR_DEPTH_0 ]] ||
    refuse layout_panel_technical_hold 'the registered movie pair passes the round gate on its sealed bytes' 1
[[ $(TZ=Europe/Madrid date +%H%M) =~ ^[0-9]{4}$ ]] ||
    refuse layout_panel_clock_unreadable 'the Madrid clock is readable' 2
local_hm=$(TZ=Europe/Madrid date +%H%M)
(( 10#$local_hm < 10 || 10#$local_hm >= 845 )) ||
    refuse toro_heavy_window 'after 08:45 Europe/Madrid' 3
root=$(jq -er .review_root <<< "$receipt")
state="$root/run"
[[ "$state" == "$(realpath -m -- "$state")" ]] ||
    refuse review_path_outside_layout_round 'restore the canonical review run directory' 2
mkdir -p -- "$state"
exec 9>"$state/.run.lock"
flock -n 9 || refuse viewing_attempt_in_progress 'the running panel releases the attempt lock' 1
printf '%s\n' "$technical" > "$state/technical.json"
runner=(/usr/bin/python3 -IB "$PWD/../performance/panel_adapter.py")
limits=carbon-high-read=1,hydrogen-read=1,astra-read=4
list() {
    "${runner[@]}" "$1" --root "$root" --out-blind "$state/$2.blind.jsonl" \
        --out-card "$state/$2.card.jsonl" --out-match "$state/$2.match.jsonl"
}
drive() {
    if [[ -s "$state/$1.jsonl" ]]; then
        "${runner[@]}" drive --root "$root" --jobs "$state/$1.jsonl" --log "$state/$1.log" --limits "$limits"
    fi
}
blind() {
    local phase=$1 index
    for index in 0 1; do
        jq -c --argjson position "$index" 'select(.presentation == $position) | del(.presentation)' \
            "$state/$phase.blind.jsonl" > "$state/$phase.$index.blind.jsonl"
        drive "$phase.$index.blind"
    done
    "${runner[@]}" pair-seals "$root"
}
list jobs primaries
blind primaries
list jobs cards
drive cards.card
drive cards.match
"${runner[@]}" pair-seals "$root"
list reserve reserve
blind reserve
list jobs post_reserve
drive post_reserve.card
drive post_reserve.match
"${runner[@]}" pair-score "$root" | tee "$state/score.json"
