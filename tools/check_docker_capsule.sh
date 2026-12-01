#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."

blocked() {
  printf 'BLOCKED: %s\n' "$*" >&2
  exit 2
}

in_required_scope() {
  local cgroup limits
  read -r cgroup < /proc/self/cgroup || return 1
  [[ $cgroup == 0::* ]] || return 1
  limits=/sys/fs/cgroup${cgroup#0::}
  [[ -r $limits/memory.high && -r $limits/memory.max && -r $limits/memory.swap.max ]] &&
    [[ $(<"$limits/memory.high") == 6442450944 &&
       $(<"$limits/memory.max") == 8589934592 &&
       $(<"$limits/memory.swap.max") == 0 ]]
}

if [[ $# == 1 && $1 == --ci-offline ]]; then
  [[ ${CI:-} == true && ${GITHUB_ACTIONS:-} == true && $(id -u) != 0 ]] ||
    blocked '--ci-offline requires an unprivileged GitHub Actions runner'
  runtime_dir=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
  [[ -S $runtime_dir/bus ]] || runtime_dir=/run/user/$(id -u)
  if [[ ! -S $runtime_dir/bus ]]; then
    printf '%s\n' 'Running Docker offline fixtures without a user systemd bus'
  elif ! in_required_scope; then
    export XDG_RUNTIME_DIR="$runtime_dir"
    export DBUS_SESSION_BUS_ADDRESS="unix:path=$runtime_dir/bus"
    exec systemd-run --user --scope --expand-environment=no \
      -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 bash tools/check_docker_capsule.sh
  fi
elif [[ $# != 0 ]]; then
  blocked 'usage: check_docker_capsule.sh [--ci-offline]'
else
  in_required_scope || blocked 'required memory scope is missing'
fi

command -v python3 >/dev/null || blocked 'Python is required'
command -v go >/dev/null || blocked 'Go is required'
command -v unshare >/dev/null || blocked 'unshare is required'
test -r tools/l3/w0-docker-witness/cleanup_witness.py || blocked 'W0 witness is missing'
unshare -Urpf --mount-proc sh -ec 'test "$$" = 1' || blocked 'user/PID namespace is unavailable'
python3 -B -c 'from importlib.metadata import version; assert version("jsonschema") == "4.26.0"' ||
  blocked 'pinned jsonschema is required'
export PYTHONDONTWRITEBYTECODE=1

scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
isolated=(unshare -Urpf --mount-proc)

bash .github/workflows/offline.sh python3 -B evidence/docker-capsule-core/check_contract.py
bash .github/workflows/offline.sh go -C daemon-adapter build \
  -o "$scratch/driver" ./cmd/mv-docker-qualification-driver
if ! bash .github/workflows/offline.sh "${isolated[@]}" go -C daemon-adapter test -race -count=1 -json \
  ./internal/dockercapsule ./internal/dockermanaged > "$scratch/go.jsonl"; then
  cat "$scratch/go.jsonl"
  exit 1
fi
python3 -B - "$scratch/go.jsonl" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as go_log:
    rows = [json.loads(line) for line in go_log]
tests = [row for row in rows if "Test" in row]
passed = {row["Test"] for row in tests if row["Action"] == "pass"}
required = {
    "TestIntentWALSurvivesSIGKILL",
    "TestRecoverySIGKILLAtBoundaries",
    "TestCommandCancellationInsideUnsharePIDNamespace",
    "TestW0BridgeSettlesOwnedLinkDuringForeignNetworkChurn",
    "TestW0NetworkSettleReportsTheRemainingEndpoint",
    "TestW0ScopeSelectsDockerSandboxMountByExactPath",
    "TestW0NetworkSettleDoesNotMaskObservationFailure",
    "TestW0HistoricalBridgeWithoutNetworkCustodyHolds",
    "TestW0UnleasedDockerScopeHolds",
}
missing = required - passed
if missing or any(row["Action"] in {"fail", "skip"} for row in tests):
    sys.exit(f"FAIL Docker Go coverage, missing required passes: {sorted(missing)}")
print(f"PASS Docker Go tests ({len(passed)})")
PY
python3 -B evidence/docker-capsule-D5/check-evidence.py "$scratch/go.jsonl"

python_suite() {
  local log="$scratch/unittest.log"
  # Keep the shell as PID 1 so the replay's lease owner is an ordinary PID.
  if ! bash .github/workflows/offline.sh "${isolated[@]}" sh -c '"$@"; status=$?; exit "$status"' sh \
    python3 -B -m unittest "$@" -v > "$log" 2>&1; then
    cat "$log"
    return 1
  fi
  cat "$log"
  if grep -Eq 'skipped=|^Ran 0 tests' "$log" || ! grep -Eq '^Ran [1-9][0-9]* tests?' "$log"; then
    printf 'FAIL Docker Python suite did not pass without skips\n' >&2
    return 1
  fi
}

python_suite tests.test_admission_telemetry tests.test_docker_managed_contract
python_suite discover -s evidence/docker-capsule-integrate
python_suite discover -s tools/l3/w0-docker-witness
receipt=$(bash .github/workflows/offline.sh "${isolated[@]}" python3 -B \
  evidence/docker-capsule-network-u13/qualify_docker_capsule.py \
  --offline --driver "$scratch/driver" --output-dir "$scratch/serial" --pid-budget 128 --serial-batch 1) || {
  printf 'FAIL offline Docker serial qualification\n' >&2
  test ! -f "$receipt" || tail -n 1 "$receipt" >&2
  exit 1
}
python3 -B - "$receipt" <<'PY'
import json
import sys

with open(sys.argv[1], encoding="utf-8") as log:
    rows = [json.loads(line) for line in log]
cases = {row["request"]["case"] for row in rows if "request" in row}
required = {"none-no-egress", "default-bridge"} | {f"B{i}" for i in range(1, 9)}
if not rows or rows[-1].get("status") != "complete" or not required <= cases:
    sys.exit("FAIL offline qualification receipt lacks complete paired network and recovery coverage")
if not any(row.get("phase") == "L5" and row.get("final_audit") for row in rows):
    sys.exit("FAIL offline qualification receipt lacks the final audit")
print(f"PASS offline Docker serial qualification ({len(cases)} cases)")
PY
