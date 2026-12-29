#!/usr/bin/env bash
# Positive: the pinned runner and the blinded panel hold on the frozen anchors and on a scripted
#          fixture, every recorded seal, card and judgment still verifies, the Q1 protected pair
#          re-binds to its strategy pins, and valid sealed Q1 comparisons calculate their expected
#          PASS, HOLD and SPLIT outcomes. The roster matches the registry, and all current viewer
#          packs clear the swarm floor with a byte-identical, neutral preamble. Complete native
#          frame viewing scores as seen when optional playback is unavailable. Exit 0.
# Negative: each legacy control and each Q1 control (copied card, changed movie, incomplete stance
#          interval, absent primary, self-reported action match) is refused or held for its stated
#          reason; retired seats and primaries from the writer's lineage are also refused.
#          Under-floor packs, disclosed preambles and mandatory playback are refused before
#          dispatch. Real frame blindness and evidence mismatches give CANNOT_SEE. Exit 1.
# --viewing-only runs the small offline viewing fixtures without the broader replay suite.
# --paired-only runs the Q1R6 scripted paired gate by itself.
# The legacy gate reports the scope, affinity and niceness it reads back from the kernel; with
# RP_REQUIRE_SCOPE=1 (set by panel/REPLAY_STAGES.sh) it refuses to pass outside the lane limits.
# The Q1 stages run when q1/q1_gate.py sits beside this script (the real lane); the stub lanes of
# the legacy exit-contract test keep the legacy-only semantics byte for byte.
# Any other outcome is a harness fault. Exit 2 with a JSON refusal {reason, retry_when, next_command}.
set -uo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY BASH_ENV
root=$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
mode=${1-}
viewing_args=()

refuse() {
    printf '{"reason":"%s","retry_when":"%s","next_command":["./check.sh","%s"]}\n' \
        "$1" "$2" "$3" >&2
    exit 2
}

if [[ $mode != positive && $mode != negative ]] || [[ $# != 1 && ( $# != 2 || ( ${2-} != --viewing-only && ${2-} != --paired-only ) ) ]]; then
    refuse invalid_mode 'select positive or negative' positive
fi
if [[ ${2-} == --viewing-only ]]; then
    viewing_args=(--viewing-only)
fi
work=$(mktemp -d "$root/.check-tmp.XXXXXX") ||
    refuse workdir_creation_failed 'the lane directory is writable' "$mode"
trap 'rm -rf -- "$work"' EXIT
export RP_CHECK_WORK="$work"

paired_gate() {
    local paired_rc marker
    /usr/bin/python3 -I -B "$root/q1r6/gate.py" "$mode" "$work" > "$work/paired.out" 2> "$work/paired.err"
    paired_rc=$?
    cat "$work/paired.out"
    cat "$work/paired.err" >&2
    if [[ $mode == positive ]]; then
        marker='.event == "paired_positive" and .status == "PASS"'
    else
        marker='.event == "paired_negative_observed" and .status == "ALL_REFUSED"'
    fi
    [[ $paired_rc == "$want" ]] || refuse check_harness_fault 'resolve the paired fixture fault' "$mode"
    tail -n 1 "$work/paired.out" | jq -e "$marker" > /dev/null 2>&1 ||
        refuse end_marker_missing 'the paired gate must end with the marker of its mode' "$mode"
}

if [[ ${2-} == --paired-only ]]; then
    want=0
    [[ $mode != negative ]] || want=1
    paired_gate
    exit "$want"
fi

# Exit codes alone are not trusted: 0 and 1 are relayed only when each gate's last line is
# the end marker of that mode. A crash that happens to exit 1 is a harness fault.
/usr/bin/python3 -I -B "$root/gate.py" "$mode" "${viewing_args[@]}" > "$work/gate.out" 2> "$work/gate.err"
legacy_rc=$?
cat "$work/gate.out"
cat "$work/gate.err" >&2
if [[ $mode == positive ]]; then
    legacy_marker='.event == "positive" and .status == "PASS"'
    q1_marker='.event == "q1_positive" and .status == "PASS"'
    want=0
else
    legacy_marker='.event == "negative_observed" and .status == "ALL_REFUSED"'
    q1_marker='.event == "q1_negative_observed" and .status == "ALL_REFUSED"'
    want=1
fi
if (( ${#viewing_args[@]} )); then
    if [[ $mode == positive ]]; then
        legacy_marker='.event == "viewing_positive" and .status == "PASS"'
    else
        legacy_marker='.event == "viewing_negative_observed" and .status == "ALL_REFUSED"'
    fi
fi
[[ $legacy_rc == "$want" ]] || refuse check_harness_fault 'resolve the fault in the preceding output' "$mode"
tail -n 1 "$work/gate.out" | jq -e "$legacy_marker" > /dev/null 2>&1 ||
    refuse end_marker_missing 'the gate must end with the marker of its mode' "$mode"
if (( ! ${#viewing_args[@]} )) && [[ -f "$root/q1/q1_gate.py" ]]; then
    /usr/bin/python3 -I -B "$root/q1/bind_pair.py" --out "$work/protected_pair.json" \
        > "$work/bind.out" 2> "$work/bind.err"
    bind_rc=$?
    cat "$work/bind.out"
    cat "$work/bind.err" >&2
    [[ $bind_rc == 0 ]] || refuse protected_pair_mismatch 'both protected movies match their strategy pins and decode to EOF' "$mode"
    cmp -s "$work/protected_pair.json" "$root/q1/protected_pair.json" ||
        refuse protected_pair_stale 're-run q1/bind_pair.py so the sealed binding matches the measured pair' "$mode"
    /usr/bin/python3 -I -B "$root/q1/q1_gate.py" "$mode" > "$work/q1.out" 2> "$work/q1.err"
    q1_rc=$?
    cat "$work/q1.out"
    cat "$work/q1.err" >&2
    [[ $q1_rc == "$want" ]] || refuse check_harness_fault 'resolve the fault in the preceding output' "$mode"
    tail -n 1 "$work/q1.out" | jq -e "$q1_marker" > /dev/null 2>&1 ||
        refuse end_marker_missing 'each gate must end with the marker of its mode' "$mode"
fi
if (( ! ${#viewing_args[@]} )) && [[ -f "$root/q1r6/gate.py" ]]; then
    paired_gate
fi
exit "$want"
