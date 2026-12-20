#!/bin/bash
# One-command start of packaged ViewPoint (MetaViewer rc.5, ARM64) on $VPKIT_DISPLAY, ready for Host-program
# Firefox capsules with fixed profiles. Every workaround here fixes an error seen on 2026-12-20 (docs/05_FAILURES.md).
# Usage: tools/start_viewpoint.sh            (refuses if ViewPoint is already running)
#        tools/start_viewpoint.sh --restart  (stops the running ViewPoint main process first; capsules close)
set -u
source "$(dirname "$0")/_env.sh"
APP_DIR=$VPKIT_APP_DIR
LOG=$VPKIT_LOGS/viewpoint_$(date +%Y%m%d_%H%M%S).log

main_pid() {
  for p in $(pgrep -f "$APP_DIR/metaviewer"); do
    grep -qa -- '--type=' /proc/$p/cmdline 2>/dev/null || { echo $p; return; }
  done
}

P=$(main_pid)
if [ -n "$P" ]; then
  if [ "${1:-}" != "--restart" ]; then
    echo "{\"ok\":false,\"error\":\"ALREADY_RUNNING\",\"pid\":$P,\"hint\":\"use --restart (closes all capsules; fixed Firefox profiles keep their logins)\"}"; exit 2
  fi
  kill -TERM "$P"; for i in $(seq 1 20); do kill -0 "$P" 2>/dev/null || break; sleep 1; done
  kill -0 "$P" 2>/dev/null && { echo "{\"ok\":false,\"error\":\"OLD_INSTANCE_STILL_RUNNING\",\"pid\":$P}"; exit 3; }
fi

# Integrity of the packaged app (manifest shipped next to it).
[ -x "$APP_DIR/metaviewer" ] || { echo "{\"ok\":false,\"error\":\"APP_MISSING\",\"path\":\"$APP_DIR\",\"hint\":\"run tools/install_assets.sh\"}"; exit 2; }
( cd "$APP_DIR" && sha256sum -c --quiet ../MetaViewer-linux-arm64.sha256 ) || { echo '{"ok":false,"error":"APP_SHA_MISMATCH"}'; exit 2; }
for b in srf-identity-surface srf-host-window; do [ -x "$VPKIT_SRF_BIN/$b" ] || { echo "{\"ok\":false,\"error\":\"MISSING_$b\",\"hint\":\"run tools/install_assets.sh\"}"; exit 2; }; done
# xpra puts its socket at $VPKIT_STATE/view/srf-pg-hx-<program>/s/xpra.sock; AF_UNIX paths max 107 bytes
[ ${#VPKIT_STATE} -le 60 ] || { echo "{\"ok\":false,\"error\":\"STATE_PATH_TOO_LONG\",\"len\":${#VPKIT_STATE},\"hint\":\"VPKIT_STATE must be <= 60 chars (xpra socket path limit)\"}"; exit 2; }
mkdir -p -m 700 "$VPKIT_DATA_HOME/applications" "$VPKIT_RAM_ROOT" "$VPKIT_STATE" "$VPKIT_TRACES" "$VPKIT_LOGS"

# Firefox entries for Add capsule > Host program (ViewPoint scans only $XDG_DATA_HOME/applications,
# /usr/local/share/applications and /usr/share/applications; a snap entry is never seen).
for w in "$VPKIT_WRAPPERS"/firefox-*; do
  [ -x "$w" ] || continue
  n=$(basename "$w"); label=$(echo "${n#firefox-}" | sed 's/^\(.\)/\U\1/; s/-/ /g')
  f="$VPKIT_DATA_HOME/applications/$n.desktop"
  [ -f "$f" ] || printf '[Desktop Entry]\nType=Application\nName=Firefox %s\nExec=%s %%u\nIcon=%s/browser/chrome/icons/default/default128.png\nTerminal=false\n' "$label" "$w" "$VPKIT_FIREFOX" > "$f"
done

# The capsule adapter keeps a replay ledger ($VPKIT_STATE/wire-replay.jsonl) that grows across sessions and is
# capped at 100000 records; at the cap it refuses everything ("replay or capacity refused"): capsules die after
# minutes and ViewPoint stops starting. ViewPoint is stopped here, so archive the ledger at 80000 records.
R="$VPKIT_STATE/wire-replay.jsonl"
if [ -f "$R" ] && [ "$(wc -l < "$R")" -ge 80000 ]; then mkdir -p -m 700 "$VPKIT_STATE/replay-archive"; mv "$R" "$VPKIT_STATE/replay-archive/wire-replay.$(date -u +%Y%m%dT%H%M%SZ).jsonl"; fi
XA=${XAUTHORITY:-$HOME/.Xauthority}; [ -f "$XA" ] || XA=/run/user/$(id -u)/gdm/Xauthority
cd "$APP_DIR" || exit 2
# env -i: the packaged app refuses ELECTRON_*, NODE_*, LD_*, PYTHON* variables (RETAIL_ENV); AI shells often carry them.
env -i HOME="$HOME" USER="$USER" LOGNAME="$USER" SHELL=/bin/bash \
  PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:/snap/bin" LANG="$VPKIT_LANG" \
  DISPLAY="$VPKIT_DISPLAY" XAUTHORITY="$XA" XDG_RUNTIME_DIR=/run/user/$(id -u) \
  DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus XDG_SESSION_TYPE=x11 \
  XDG_CURRENT_DESKTOP=ubuntu:GNOME XDG_DATA_DIRS=/usr/share/ubuntu:/usr/share/gnome:/usr/local/share/:/usr/share/:/var/lib/snapd/desktop \
  XDG_DATA_HOME="$VPKIT_DATA_HOME" MV_RECORDING_DESTINATION="$VPKIT_TRACES" \
  MV_SRF_BIN_DIR="$VPKIT_SRF_BIN" MV_SRF_LIVE_PROFILE=mv-live-1 MV_SRF_LIVE_RAM_ROOT="$VPKIT_RAM_ROOT" MV_SRF_STATE_DIR="$VPKIT_STATE" \
  SRF_IDENTITY_STORE_ROOT="$HOME/.local/share/opensuperficies/identities" \
  SRF_PROXY_REGISTRY="$HOME/.local/state/opensuperficies/identity/registry/registry.json" \
  setsid nohup ./metaviewer > "$LOG" 2>&1 < /dev/null &

for i in $(seq 1 60); do grep -q METAVIEWER_MAIN_READY "$LOG" 2>/dev/null && break; sleep 1; done
if grep -q METAVIEWER_MAIN_READY "$LOG"; then
  echo "{\"ok\":true,\"pid\":$(main_pid),\"log\":\"$LOG\",\"next\":\"tools/vp_window.sh add-capsule <profile>  (or by hand: Add capsule > Host program > Firefox <Profile>, role Agent)\"}"
else
  echo "{\"ok\":false,\"error\":\"NOT_READY_60S\",\"log\":\"$LOG\"}"; grep -v dbind "$LOG" | tail -5; exit 3
fi
