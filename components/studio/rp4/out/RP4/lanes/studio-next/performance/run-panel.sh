#!/usr/bin/env bash
# The orchestrator invokes this after the sealed candidate package is prepared.
set -euo pipefail
cd -- "$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")"
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY
stage="${1:-layout-replay}"
if [[ "$stage" != "baseline" && "$stage" != "layout-replay" && "$stage" != "qualified-replay" && "$stage" != "q1" && "$stage" != "paired-q1r6" && "$stage" != "paired-settle" && "$stage" != "paired" ]]; then
    printf '%s\n' '{"reason":"unknown_review_stage","retry_when":"select a registered review stage","next_command":["./run-panel.sh","layout-replay"]}'
    exit 2
fi
if [[ "$stage" != paired* && $# -gt 1 && ( $# -ne 3 || ( "$2" != "--retry" && "$2" != "--attempt" ) ) ]]; then
    printf '{"reason":"invalid_viewing_attempt","retry_when":"supply the attempt from the panel receipt","next_command":["./run-panel.sh","%s"]}\n' "$stage"
    exit 2
fi
for depth_var in SWARM_DEPTH NEWTON_DEPTH NEWTON_PROFUNDIDAD; do
    if [[ ! "${!depth_var:-0}" =~ ^0+$ ]]; then
        jq -cn --args '$ARGS.positional | {reason:"recursion_obrero_vetada", retry_when:"from the orchestrator at depth 0", next_command:.}' \
            -- ./run-panel.sh "$stage" "${@:2}"
        exit 5
    fi
done
if [[ "$stage" == paired* ]]; then
    exec /usr/bin/python3 -IB "$PWD/../review-protocol/q1r6/panel.py" "$@"
fi
root="$PWD/$stage/review"
if [[ "$root" != "$(realpath -m -- "$root")" ]]; then
    printf '{"reason":"review_path_outside_lane","retry_when":"restore the canonical review directory","next_command":["./run-panel.sh","%s"]}\n' "$stage"
    exit 2
fi
handoff=(/usr/bin/python3 -IB "$PWD/panel_handoff.py")
if [[ "$stage" == "q1" ]]; then
    if ! verification=$(/usr/bin/python3 -IB "$PWD/q1/handoff.py" verify); then
        printf '%s\n' "$verification"
        exit 2
    fi
fi
if [[ "$stage" == "baseline" ]]; then
    receipt=$("${handoff[@]}" verify-baseline) || {
        rc=$?
        printf '%s\n' "$receipt"
        exit "$rc"
    }
fi
if [[ "$stage" == "q1" && $# -eq 3 && "$2" == "--retry" && "$3" != "initial" ]]; then
    printf '%s\n' '{"reason":"q1_retry_limit","retry_when":"review the recorded failed retry on the same bytes","next_command":["./run-panel.sh","q1"]}'
    exit 1
fi
case "${2:-}" in
    --retry) select_root=(retry "$stage" "$3") ;;
    --attempt) select_root=(resume "$stage" "$3") ;;
    *) select_root=(launch "$stage") ;;
esac
receipt=$("${handoff[@]}" "${select_root[@]}") || {
    rc=$?
    printf '%s\n' "$receipt"
    exit "$rc"
}
root=$(jq -er '.review_root' <<< "$receipt")
state="$root/run"
if [[ "$state/.run.lock" != "$(realpath -m -- "$state/.run.lock")" ]]; then
    printf '{"reason":"review_path_outside_lane","retry_when":"restore the canonical review run directory","next_command":["./run-panel.sh","%s"]}\n' "$stage"
    exit 2
fi
mkdir -p -- "$state"
exec 9> "$state/.run.lock"
if ! flock -n 9; then
    jq -cn --args '$ARGS.positional | {reason:"viewing_attempt_in_progress", retry_when:"the running panel releases the attempt lock", next_command:.}' \
        -- ./run-panel.sh "$stage" "${@:2}"
    exit 1
fi
runner=(/usr/bin/python3 -IB "$PWD/panel_adapter.py")
# Validate the sealed movie before handing it to the depth-zero runner.
if [[ "$stage" != "baseline" ]]; then
    rc=0
    if [[ "$stage" == "q1" ]]; then
        printf '%s\n' "$verification" > "$state/technical.json" || rc=$?
    elif [[ "$root" == "$PWD/look/panel-stage" || "$root" == "$PWD/look/panel-stage/attempts/"* ]]; then
        ./look/check.sh archived-positive > "$state/technical.json" || rc=$?
    elif [[ "$root" == "$PWD/gather/panel-stage" || "$root" == "$PWD/gather/panel-stage/attempts/"* ]]; then
        ./gather/check.sh archived-positive > "$state/technical.json" || rc=$?
    elif [[ "$root" == "$PWD/footfall/panel-stage" || "$root" == "$PWD/footfall/panel-stage/attempts/"* ]]; then
        ./footfall/check.sh archived-positive > "$state/technical.json" || rc=$?
    elif [[ "$root" == "$PWD/res720/panel-stage" || "$root" == "$PWD/res720/panel-stage/attempts/"* ]]; then
        ./res720/check.sh archived-positive > "$state/technical.json" || rc=$?
    elif [[ "$root" == "$PWD/recoil/panel-stage" || "$root" == "$PWD/recoil/panel-stage/attempts/"* ]]; then
        ./recoil/check.sh archived-positive > "$state/technical.json" || rc=$?
    elif [[ "$root" == "$PWD/turn/panel-stage" || "$root" == "$PWD/turn/panel-stage/attempts/"* ]]; then
        ./recoil/check.sh archived-turn > "$state/technical.json" || rc=$?
    elif [[ "$root" == "$PWD/stop/panel-stage" || "$root" == "$PWD/stop/panel-stage/attempts/"* ]]; then
        ./stop/check.sh archived-positive > "$state/technical.json" || rc=$?
    elif [[ "$root" == "$PWD/reach/panel-stage" || "$root" == "$PWD/reach/panel-stage/attempts/"* ]]; then
        ./stop/check.sh reach-positive > "$state/technical.json" || rc=$?
    else
        PERF_STAGE="$stage" /usr/bin/python3 -IB ./delivery.py positive > "$state/technical.json" || rc=$?
    fi
    if [[ "$rc" != 0 ]]; then
        cat "$state/technical.json"
        exit "$rc"
    fi
fi
limits=carbon-high-read=1,hydrogen-read=1,astra-read=4
list() {
    "${runner[@]}" "$1" --root "$root" --out-blind "$state/$2.blind.jsonl" --out-card "$state/$2.card.jsonl" --out-match "$state/$2.match.jsonl"
}
drive() {
    if [[ -s "$state/$1.jsonl" ]]; then
        "${runner[@]}" drive --root "$root" --jobs "$state/$1.jsonl" --log "$state/$1.log" --limits "$limits"
    fi
}
blind() {
    local phase="$1"
    local index
    for index in 0 1; do
        jq -c --argjson position "$index" 'select(.presentation == $position) | del(.presentation)' \
            "$state/$phase.blind.jsonl" > "$state/$phase.$index.blind.jsonl"
        drive "$phase.$index.blind"
    done
    "${runner[@]}" pair-seals "$root"
}
list jobs primaries
if [[ "$stage" == "baseline" ]]; then
    drive primaries.blind
    "${runner[@]}" baseline-seals "$root" | tee "$state/viewing.json"
    exit
fi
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
