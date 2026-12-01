#!/usr/bin/env bash
set -uo pipefail
export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONDONTWRITEBYTECODE=1
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY
here=$(cd -P -- "$(dirname -- "$0")" && pwd -P) || exit 2
cd "$here" || exit 2
host="$here/../review-protocol/rpr_host.py"

phase=${1-}
shift || exit 2
prefix="$phase-"
scope_max=8
extended_scope=false
if [[ ( $phase == replay || $phase == check-positive || $phase == check-negative ) && $# == 1 && $1 == --16g ]]; then
  extended_scope=true
  scope_max=16
  shift
fi

replay() {
  ./build.sh --inside "$(nice)" "$scope_max" || return 2
  ./check.sh positive --inside "$(nice)" "$scope_max" > evidence/check-positive.json
  local positive=$?
  ./check.sh negative --inside "$(nice)" "$scope_max" > evidence/check-negative.json
  local negative=$?
  ./check.sh invalid > evidence/check-invalid.json
  local invalid=$?
  printf '{"positive":%s,"negative":%s,"invalid":%s}\n' "$positive" "$negative" "$invalid" > evidence/gate-rcs.json
  if (( positive != 0 )); then cat evidence/check-positive.json; return 2; fi
  if (( negative != 1 )); then cat evidence/check-negative.json; return 2; fi
  if (( invalid != 2 )); then return 2; fi
  bash scope.sh panel-package --inside "$(nice)" "$scope_max" || return 2
  bash panel/RUN_AT_DEPTH0.sh --check-only > evidence/panel-check.json || return 2
}

case $phase in
  build)
    prefix=
    next=(./build.sh)
    run=(/usr/bin/time -f '{"elapsed_seconds": %e, "max_rss_kib": %M, "rc": %x}' -o evidence/render-timing.json
         python3 -B render.py)
    ;;
  check-positive|check-negative)
    next=(./check.sh "${phase#check-}")
    run=(python3 -B check.py "${phase#check-}")
    ;;
  panel-package)
    next=(bash scope.sh panel-package)
    run=(/usr/bin/time -f '{"elapsed_seconds": %e, "max_rss_kib": %M, "rc": %x}' -o evidence/panel-package-timing.json
         python3 -B package_panel.py build)
    ;;
  replay)
    next=(bash scope.sh replay)
    run=(replay)
    ;;
  *) next=(./check.sh positive) ;;
esac
if $extended_scope; then next=(bash scope.sh "$phase" --16g); fi

refuse() {
  python3 -B -c 'import json,sys; print(json.dumps(dict(reason=sys.argv[1], retry_when=sys.argv[2],next_command=sys.argv[3:])))' \
    "$1" "$2" "${next[@]}"
  exit 2
}
[[ ${run+x} ]] || refuse invalid_check_mode 'invoke ./check.sh positive or ./check.sh negative'

local_time=$(TZ=Europe/Madrid date +%H%M) || refuse local_clock 'when the Madrid clock is available'
if (( 10#$local_time >= 10 && 10#$local_time < 845 )); then
  refuse toro_heavy_window 'after 08:45 Europe/Madrid'
fi

if [[ $# == 0 ]]; then
  priority=$(nice) || refuse niceness 'when the inherited niceness is available'
  [[ $priority =~ ^-?[0-9]+$ ]] || refuse niceness 'when the inherited niceness is numeric'
  if ! $extended_scope && python3 -B containment.py "$priority" "${next[@]}" >/dev/null; then
    exec bash "$here/scope.sh" "$phase" --inside "$priority" 8
  fi
  if $extended_scope; then
    checkpoint=$(python3 -B "$host" checkpoint)
    checkpoint_rc=$?
    (( checkpoint_rc < 2 )) || refuse ram_readback 'when MemAvailable is readable'
    need_bytes=$((scope_max << 30))
    admission=$(jq -ce --argjson cap "$need_bytes" '
      select((.available_bytes | type) == "number" and (.minimum_bytes | type) == "number")
      | (.available_bytes - $cap) as $headroom
      | {available_bytes, minimum_bytes, new_scope_bytes: $cap, reserved_bytes: null,
         projected_headroom_bytes: $headroom, admitted: ($headroom >= .minimum_bytes),
         policy: "SN-C-STORY task 16 GiB scope: MemAvailable - 16 GiB >= 20 GiB"}' <<<"$checkpoint") ||
      refuse ram_readback 'when MemAvailable is readable'
    retry_when='when MemAvailable minus 16 GiB is at least 20 GiB'
    jq -e '.admitted == true' <<<"$admission" >/dev/null
    admission_rc=$?
  else
    admission=$(python3 -B "$host" admission)
    admission_rc=$?
    retry_when='when projected headroom for a new 8 GiB scope is at least 20 GiB'
    if (( admission_rc == 1 )) && [[ $phase == check-positive || $phase == check-negative ]]; then
      printf '%s\n' "$admission" > "evidence/${prefix}ram-admission-hold.json"
      exec bash "$here/scope.sh" "$phase" --16g
    fi
  fi
  if (( admission_rc != 0 )); then
    printf '%s\n' "$admission" > "evidence/${prefix}ram-admission-hold.json"
    refuse ram_admission_hold "$retry_when"
  fi
  printf '%s\n' "$admission" > "evidence/${prefix}ram-admission.json"
  output=$(mktemp "$here/.scope-stdout.XXXXXX") || refuse scope_receipt 'when the lane can hold a temporary receipt'
  trap 'rm -f -- "$output"' EXIT
  systemd-run --user --scope --quiet --collect -p MemoryHigh=6G -p "MemoryMax=${scope_max}G" -p MemorySwapMax=0 -- \
    taskset -c 0-15 bash "$here/scope.sh" "$phase" --inside "$priority" "$scope_max" > "$output"
  rc=$?
  if (( rc == 0 )); then cat "$output"; exit 0; fi
  if (( rc == 1 )) && [[ $phase == check-negative ]] &&
      jq -e '.status == "CONTROL_REJECTED"' "$output" >/dev/null 2>&1; then
    cat "$output"
    exit 1
  fi
  if (( rc >= 2 )) && jq -e 'has("reason") and has("retry_when") and has("next_command")' "$output" >/dev/null 2>&1; then
    cat "$output"
    exit 2
  fi
  refuse scoped_executor_failed 'when the user scope and scoped command are available'
fi

[[ ( $# == 2 || $# == 3 ) && $1 == --inside && $2 =~ ^-?[0-9]+$ && ( ${3:-8} == 8 || ${3-} == 16 ) ]] ||
  refuse scope_mode 'invoke the documented entry point'
priority=$2
scope_max=${3:-8}
witness=$(python3 -B containment.py "$priority" --memory-max-gib "$scope_max" "${next[@]}") ||
  { printf '%s\n' "$witness"; exit 2; }
printf '%s\n' "$witness" > "evidence/${prefix}containment.json"
python3 -B "$host" checkpoint > "evidence/${prefix}ram-checkpoint-before.json" ||
  refuse ram_checkpoint_hold 'when MemAvailable is at least 20 GiB'
output=$("${run[@]}")
rc=$?
python3 -B "$host" checkpoint > "evidence/${prefix}ram-checkpoint-after.json" ||
  refuse ram_checkpoint_hold 'when MemAvailable is at least 20 GiB'
printf '%s\n' "$output"
exit "$rc"
