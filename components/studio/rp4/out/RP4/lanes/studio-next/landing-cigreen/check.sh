#!/usr/bin/env bash
set -euo pipefail

lane=$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")
worktree=/home/OPERATOR/Documentos/publish/wt-studio-pipeline-r2
studio=$worktree/components/studio
python=/usr/bin/python3
mode=${1:---positive}

export LC_ALL=C.UTF-8 LANG=C.UTF-8 TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
export CUDA_VISIBLE_DEVICES= NVIDIA_VISIBLE_DEVICES=none LIBGL_ALWAYS_SOFTWARE=1
export GALLIUM_DRIVER=llvmpipe EGL_PLATFORM=surfaceless MESA_SHADER_CACHE_DISABLE=true
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 LP_NUM_THREADS=4
export GIT_OPTIONAL_LOCKS=0 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
unset DISPLAY WAYLAND_DISPLAY XAUTHORITY
unset GIT_DIR GIT_WORK_TREE GIT_COMMON_DIR GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES

refusal() {
    "$python" -B -c 'import json, sys; print(json.dumps(dict(zip(
        ("reason", "retry_when", "next_command"), sys.argv[1:]))))' "$1" "$2" "$3"
}

fail() {
    refusal "$1" "the failing prerequisite or command succeeds" "$lane/check.sh $mode" >&2
    exit 2
}

case "$mode" in
    positive) mode=--positive ;;
    negative) mode=--negative ;;
    --positive|--negative|--scoped) ;;
    *)
        refusal "invalid mode" "a valid mode is supplied" "$lane/check.sh --positive" >&2
        exit 2
        ;;
esac
[[ $# -le 1 && -d "$studio/motion_scene" ]] || fail "invalid arguments or studio worktree missing"
scratch=$(mktemp -d "$lane/.check.XXXXXXXX") || fail "cannot create scratch directory"
cleanup() {
    "$python" -I -c 'import shutil, sys; shutil.rmtree(sys.argv[1])' "$scratch"
}
trap cleanup EXIT
export TMPDIR=$scratch/tmp XDG_CACHE_HOME=$scratch/cache BLENDER_USER_CONFIG=$scratch/blender
mkdir -p -- "$TMPDIR" || fail "cannot create test temporary directory"

admit_scope() {
    if ! (cd "$studio/motion_scene" && "$python" -B -c '
import json
import scope
print(json.dumps(scope.admission(("00:10", "08:45", "Europe/Madrid")), sort_keys=True))
'); then
        refusal "scope admission failed" "outside the quiet window with at least 20 GiB projected headroom" \
            "$lane/check.sh $mode" >&2
        exit 2
    fi
}

run_in_scope() {
    systemd-run --user --scope --quiet --collect --expand-environment=no \
        -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- taskset -c 0-15 "$@"
}

if [[ "$mode" == --scoped ]]; then
    admit_scope
    parent_nice=$("$python" -B -c 'import os; print(os.nice(0))') || fail "cannot read parent niceness"
    run_in_scope bash -euo pipefail -c '
        studio=$1
        python=$2
        parent_nice=$3
        (cd "$studio/motion_scene" && "$python" -B -c "
import json, sys
import scope
print(json.dumps(scope.effective(int(sys.argv[1])), sort_keys=True))
" "$parent_nice")
        for component in look rig motion_scene production; do
            printf "Scoped suite %s\n" "$component"
            (cd "$studio/motion_scene" && "$python" -B -c "
import scope
scope.checkpoint((\"00:10\", \"08:45\", \"Europe/Madrid\"))
")
            (cd "$studio/$component" && "$python" -B -m unittest discover -s tests)
        done
    ' _ "$studio" "$python" "$parent_nice" || fail "scoped studio verification failed"
    exit 0
fi

snapshot=$scratch/repo
mkdir -- "$snapshot" || fail "cannot create scratch checkout"
if ! (
    cd "$worktree" || exit 2
    git ls-files --cached -z > "$scratch/paths" &&
        git ls-files --others --exclude-standard -z -- components/studio/ \
            changes/unreleased/studio-pipeline.md >> "$scratch/paths" &&
        xargs -0 -r cp -a --reflink=auto --parents --target-directory="$snapshot" -- < "$scratch/paths" &&
        git init --quiet --template= "$snapshot" &&
        git ls-files --stage -z | git -C "$snapshot" update-index -z --index-info
); then
    fail "cannot copy tracked worktree into scratch"
fi
git -C "$snapshot" add -N -f -- components/studio/ changes/unreleased/studio-pipeline.md \
    || fail "cannot add landing files to scratch index"
git -C "$snapshot" ls-files --error-unmatch components/studio/look/USAGE.md >/dev/null \
    || fail "scratch index does not contain the studio ownership witness"

if [[ "$mode" == --negative ]]; then
    "$python" -B - "$snapshot/OWNERSHIP.json" <<'PY' || fail "cannot remove scratch studio ownership"
import json
from pathlib import Path
import sys

path = Path(sys.argv[1])
ownership = json.loads(path.read_text(encoding="utf-8"))
if ownership["components"].pop("components/studio/") != "studio":
    raise SystemExit("unknown studio owner")
path.write_text(json.dumps(ownership, indent=2) + "\n", encoding="utf-8")
PY
    router_rc=0
    (cd "$snapshot" && "$python" -B tools/router_index.py) \
        > "$scratch/router.log" 2>&1 || router_rc=$?
    cat "$scratch/router.log"
    if [[ "$router_rc" == 1 ]] && grep -Fxq \
        'Router error: undeclared component path: components/studio/look/USAGE.md' "$scratch/router.log"; then
        refusal "undeclared component path" "components/studio/ is declared" "$lane/check.sh --positive"
        exit 1
    fi
    fail "router did not reject the undeclared studio path"
fi

(cd "$snapshot" && "$python" -B - <<'PY'
import json
from pathlib import Path
from tools.check_laws import validate_fragment_bytes

ownership = json.loads(Path("OWNERSHIP.json").read_text(encoding="utf-8"))
if ownership["components"].get("components/studio/") != "studio":
    raise SystemExit("studio ownership is missing")
path = Path("changes/unreleased/studio-pipeline.md")
data = path.read_bytes()
errors = validate_fragment_bytes(path.name, data)
if errors or any(not line.strip() for line in data.splitlines()):
    raise SystemExit(errors or "blank changelog line")
print(f"Studio ownership and {len(data.splitlines())} changelog bullets verified")
PY
) || fail "ownership or changelog validation failed"
admit_scope
(cd "$snapshot" && run_in_scope "$python" -B tools/router_index.py) \
    > "$scratch/router.log" 2>&1 || {
        cat "$scratch/router.log"
        fail "scratch router build failed"
    }
cat "$scratch/router.log"
grep -q '^METAVIEWER_ROUTER_COVERAGE 100% ' "$scratch/router.log" \
    || fail "scratch router coverage receipt is missing"

# Exercise the hosted selection directly so its exclusions cannot drift from this gate.
"$python" -B - "$worktree/.github/workflows/ci.yml" > "$scratch/hosted.sh" <<'PY' \
    || fail "cannot locate hosted studio test script"
from pathlib import Path
import sys

lines = Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
step = lines.index("      - name: Run hosted studio suites")
if lines[step + 1:step + 3] != [
    "        working-directory: components/studio",
    "        run: |",
]:
    raise SystemExit("unexpected hosted studio step structure")
for line in lines[step + 3:]:
    if line and not line.startswith("          "):
        break
    print(line[10:])
PY
grep -Fq 'unittest' "$scratch/hosted.sh" || fail "hosted studio script is empty"
(cd "$studio/motion_scene" && "$python" -B -c '
import scope
scope.checkpoint(("00:10", "08:45", "Europe/Madrid"))
') || fail "hosted suite timing or memory checkpoint failed"
(cd "$studio" && taskset -c 0-15 bash "$scratch/hosted.sh") || fail "hosted studio verification failed"
