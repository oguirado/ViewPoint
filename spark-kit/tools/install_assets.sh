#!/bin/bash
# Install everything ViewPoint needs on a fresh DGX Spark (Linux aarch64), without sudo:
#   1. checks host packages and prints the one apt line a human must run if something is missing;
#   2. downloads the kit release assets (packaged ViewPoint rc.5 + capsule runtime binaries) with gh, verifies SHA256SUMS;
#   3. downloads the official Mozilla Firefox tarball and verifies it against Mozilla's SHA256SUMS.
# Idempotent: already-installed parts are verified, not re-downloaded. Prints one JSON line per stage.
# Usage: tools/install_assets.sh [--check-only | --from DIR]   (--from: use local copies of the release assets + SHA256SUMS)
set -u
source "$(dirname "$0")/_env.sh"
say() { echo "{\"stage\":\"$1\",\"ok\":$2,\"detail\":\"$3\"}"; }
ARCH=$(uname -m)
[ "$ARCH" = aarch64 ] || { say arch false "the prebuilt binaries are linux-aarch64; on $ARCH follow docs/01_COLD_START.md path B"; exit 2; }

# 1. host packages (no sudo here: a human runs the apt line)
need=(); for c in git xpra Xvfb xdotool ffmpeg xdpyinfo notify-send gh sha256sum curl tar xz pstree; do command -v $c >/dev/null || need+=($c); done
/usr/bin/python3 -I -c 'import gi; gi.require_version("Gtk","3.0"); from gi.repository import Gtk' 2>/dev/null || need+=(python3-gi)
/usr/bin/python3 -I -c 'import PIL' 2>/dev/null || need+=(python3-pil)
if [ ${#need[@]} -gt 0 ]; then
  say packages false "missing: ${need[*]}. Human runs: sudo apt-get install -y git xpra xvfb xdotool ffmpeg x11-utils libnotify-bin gh python3-gi gir1.2-gtk-3.0 python3-pil curl xz-utils psmisc"
  exit 1
else say packages true "all present"; fi
[ "${1:-}" = --check-only ] && exit 0
[ "${1:-}" = --from ] || gh auth status >/dev/null 2>&1 || { say gh false "gh is not logged in: a human runs 'gh auth login' (needed for a private release and for delivery checks)"; exit 2; }

mkdir -p "$VPKIT_OPT"; DL=$(mktemp -d "${TMPDIR:-/tmp}/vpkit-dl.XXXXXX"); trap 'rm -rf "$DL"' EXIT

# 2. kit release assets
if [ -x "$VPKIT_APP_DIR/metaviewer" ] && [ -x "$VPKIT_SRF_BIN/srf-host-window" ] && [ -x "$VPKIT_SRF_BIN/srf-identity-surface" ]; then
  say assets true "already installed: $VPKIT_APP_DIR, $VPKIT_SRF_BIN"
else
  if [ "${1:-}" = --from ]; then cp "${2:?--from DIR}"/{SHA256SUMS,*.tar.gz} "$DL/" || { say assets false "missing files in $2"; exit 3; }
  else gh release download "$VPKIT_RELEASE_TAG" -R "$VPKIT_RELEASE_REPO" -D "$DL" -p '*.tar.gz' -p 'SHA256SUMS' || { say assets false "gh release download failed ($VPKIT_RELEASE_REPO $VPKIT_RELEASE_TAG)"; exit 3; }; fi
  for f in viewpoint-rc5-linux-arm64.tar.gz srf-bin-3cb86d75-linux-arm64.tar.gz; do
    grep -q "  $f\$" "$DL/SHA256SUMS" || { say assets false "SHA256SUMS does not list $f"; exit 3; }
  done
  ( cd "$DL" && sha256sum -c --quiet SHA256SUMS ) || { say assets false "SHA256SUMS mismatch: do not install"; exit 3; }
  mkdir -p "$(dirname "$VPKIT_APP_DIR")" "$VPKIT_SRF_BIN"
  tar -xzf "$DL/viewpoint-rc5-linux-arm64.tar.gz" -C "$(dirname "$VPKIT_APP_DIR")" || { say assets false "unpack failed (app)"; exit 3; }
  tar -xzf "$DL/srf-bin-3cb86d75-linux-arm64.tar.gz" -C "$VPKIT_SRF_BIN" || { say assets false "unpack failed (srf)"; exit 3; }
  say assets true "installed $VPKIT_RELEASE_TAG"
fi
( cd "$VPKIT_APP_DIR" && sha256sum -c --quiet ../MetaViewer-linux-arm64.sha256 ) && say app_sha true "packaged app matches its manifest" || { say app_sha false "APP_SHA_MISMATCH"; exit 3; }

# 3. Firefox (official tarball; the snap Firefox dies inside capsule displays)
if [ -x "$VPKIT_FIREFOX/firefox" ]; then say firefox true "$("$VPKIT_FIREFOX/firefox" --version 2>/dev/null)"
else
  V=$VPKIT_FIREFOX_VERSION; L=$VPKIT_FIREFOX_LOCALE; B=https://download-installer.cdn.mozilla.net/pub/firefox/releases/$V
  curl -fsSL -o "$DL/ff.tar.xz" "$B/linux-aarch64/$L/firefox-$V.tar.xz" && curl -fsSL -o "$DL/SUMS" "$B/SHA256SUMS" || { say firefox false "download failed"; exit 3; }
  want=$(grep " linux-aarch64/$L/firefox-$V.tar.xz\$" "$DL/SUMS" | cut -d' ' -f1); got=$(sha256sum "$DL/ff.tar.xz" | cut -d' ' -f1)
  [ -n "$want" ] && [ "$want" = "$got" ] || { say firefox false "sha256 mismatch vs Mozilla SHA256SUMS"; exit 3; }
  mkdir -p "$VPKIT_FIREFOX" && tar -xJf "$DL/ff.tar.xz" -C "$VPKIT_FIREFOX" --strip-components=1 || { say firefox false "unpack failed"; exit 3; }
  say firefox true "Firefox $V $L installed, sha256 $got"
fi
say done true "next: tools/new_firefox_profile.sh <name>, then tools/start_viewpoint.sh (docs/01_COLD_START.md)"
