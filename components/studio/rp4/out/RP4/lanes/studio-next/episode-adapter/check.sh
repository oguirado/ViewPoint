#!/usr/bin/env bash
# SN-C-EPISODE gate.  positive [ --rebuild ] -> 0 · negative -> 1 after every intended refusal · otherwise 2
set -uo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")" || exit 2
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY
mode="${1-}" flag="${2-}"
if (( $# > 2 )) || [[ -n "$flag" && "$flag" != --rebuild ]]; then
    printf '%s\n' '{"reason":"invalid_gate_mode","retry_when":"when positive, positive --rebuild or negative is selected","next_command":["./check.sh","positive"]}' >&2
    exit 2
fi
case "$mode:$flag" in
    positive:)
        exec /usr/bin/python3 -B ./episode.py gate positive ;;
    positive:--rebuild)
        # The full cold path: every Blender run goes through scope.py after Toro and RAM admission.
        /usr/bin/python3 -B ./episode.py pipeline || exit 2
        /usr/bin/python3 -B ./episode.py manifest || exit 2
        exec /usr/bin/python3 -B ./episode.py gate positive ;;
    negative:)
        exec /usr/bin/python3 -B ./episode.py controls --bound fixture/episode-bound.json --out out ;;
    *)
        printf '%s\n' '{"reason":"invalid_gate_mode","retry_when":"when positive, positive --rebuild or negative is selected","next_command":["./check.sh","positive"]}' >&2
        exit 2 ;;
esac
