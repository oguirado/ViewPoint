#!/usr/bin/env bash
# SN-C-EPISODE blind review. The orchestrator runs this at depth 0; a worker never launches observers.
set -euo pipefail
cd -- "$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY
if (( $# > 1 )) || [[ -n "${1-}" && "$1" != --check-only ]]; then
    printf '%s\n' '{"reason":"invalid_panel_mode","retry_when":"with no arguments or --check-only","next_command":["./run-panel.sh","--check-only"]}' >&2
    exit 2
fi
check_only=${1-}
for depth_var in SWARM_DEPTH NEWTON_DEPTH NEWTON_PROFUNDIDAD; do
    if [[ -z "$check_only" && ! "${!depth_var:-0}" =~ ^0+$ ]]; then
        printf '%s\n' '{"reason":"recursion_obrero_vetada","retry_when":"from the orchestrator at depth 0","next_command":["./run-panel.sh"]}'
        exit 5
    fi
done
/usr/bin/python3 -B ./episode.py panel-check
root="$PWD/review"
pack="$root/packs/$(jq -er '.pack_id' "$root/receipt.json")"
state="$root/run"
if [[ -n "$check_only" ]]; then
    mkdir -p -- "$PWD/.scratch"
    state=$(mktemp -d "$PWD/.scratch/panel-check.XXXXXX")
    trap 'rm -rf -- "$state"' EXIT
else
    mkdir -p -- "$state"
    exec 9>"$state/.lock"
    if ! /usr/bin/flock -n 9; then
        printf '%s\n' '{"reason":"panel_run_in_progress","retry_when":"when the current panel command exits","next_command":["./run-panel.sh"]}' >&2
        exit 2
    fi
fi
runner=(/usr/bin/python3 -IB "$PWD/../review-protocol/rp_review.py")
limits=astra-read=4,glm-read=1
list() {
    local verb=$1 batch=$2
    shift 2
    "${runner[@]}" "$verb" --root "$root" --out-blind "$state/$batch.blind.jsonl" \
        --out-card "$state/$batch.card.jsonl" --out-match "$state/$batch.match.jsonl" "$@"
}
drive() {
    if [[ -s "$state/$1.jsonl" ]]; then
        "${runner[@]}" drive --root "$root" --jobs "$state/$1.jsonl" --log "$state/$1.log" --limits "$limits"
    fi
}
primaries=viewer-1,viewer-2
if [[ ! -d "$state/panel" ]]; then
    # Keep reserve registration, seals, and other mutable state out of the sealed panel package.
    panel_copy=$(mktemp -d "$state/.panel.XXXXXX")
    cp -a -- "$root/panel" "$panel_copy/panel"
    mv -- "$panel_copy/panel" "$state/panel"
    rmdir -- "$panel_copy"
fi
root="$state"
list jobs primaries --slots "$primaries"
if [[ -n "$check_only" ]]; then
    list reserve reserve
    exit 0
fi
drive primaries.blind
list jobs primary_review --slots "$primaries"
drive primary_review.card
drive primary_review.match
list reserve reserve
if [[ -s "$state/reserve.blind.jsonl" || -s "$state/reserve.card.jsonl" || -s "$state/reserve.match.jsonl" ]]; then
    drive reserve.blind
    list jobs reserve_review --slots reserve
    drive reserve_review.card
    drive reserve_review.match
fi
"${runner[@]}" score --root "$root" --pack "$pack" | tee "$state/score.json"
