#!/bin/bash
# Create a fixed-profile Firefox launcher for ViewPoint Host-program capsules.
# Usage: tools/new_firefox_profile.sh gemini-3
# Creates: $VPKIT_WRAPPERS/firefox-<name> (wrapper) and $VPKIT_PROFILES/<name> (profile).
# The desktop entry is added by tools/start_viewpoint.sh at the next start (or immediately below if ViewPoint uses DATA_HOME).
set -eu
source "$(dirname "$0")/_env.sh"
N=${1:?profile name, e.g. gemini-3}
[[ "$N" =~ ^[a-z]+-[0-9]+$ ]] || { echo '{"ok":false,"error":"BAD_NAME"}'; exit 2; }
B=$VPKIT_WRAPPERS; PR=$VPKIT_PROFILES; DATA_HOME=$VPKIT_DATA_HOME
[ -x "$VPKIT_FIREFOX/firefox" ] || { echo "{\"ok\":false,\"error\":\"FIREFOX_MISSING\",\"hint\":\"run tools/install_assets.sh\"}"; exit 2; }
[ -e "$B/firefox-$N" ] && { echo "{\"ok\":false,\"error\":\"EXISTS\",\"wrapper\":\"$B/firefox-$N\"}"; exit 2; }
mkdir -p "$B"; mkdir -p -m 700 "$PR/$N" "$DATA_HOME/applications"
cat > "$B/firefox-$N" <<EOF
#!/bin/sh
# ViewPoint Host program wrapper: Firefox 162 with a FIXED profile ($N).
# ViewPoint passes --no-remote --profile <temporary>; the temporary profile is dropped.
P="$PR/$N"
out=""
skip=0
for a in "\$@"; do
  if [ \$skip = 1 ]; then skip=0; continue; fi
  case "\$a" in --profile) skip=1; continue;; --profile=*|--no-remote) continue;; esac
  out="\$out \$(printf '%s' "\$a" | sed "s/'/'\\\\\\\\''/g; s/^/'/; s/\$/'/")"
done
eval "exec \"$VPKIT_FIREFOX/firefox\" --no-remote --profile \"\$P\" \$out"
EOF
chmod 755 "$B/firefox-$N"
label=$(echo "$N" | sed 's/^\([a-z]\)/\U\1/; s/-/ /')
printf '[Desktop Entry]\nType=Application\nName=Firefox %s\nExec=%s %%u\nIcon=%s/browser/chrome/icons/default/default128.png\nTerminal=false\n' "$label" "$B/firefox-$N" "$VPKIT_FIREFOX" > "$DATA_HOME/applications/firefox-$N.desktop"
echo "{\"ok\":true,\"wrapper\":\"$B/firefox-$N\",\"profile\":\"$PR/$N\",\"next\":\"ViewPoint > Add capsule > Host program > Firefox $label (role Agent); log in once (human); see docs/02_FIREFOX_CAPSULES.md\"}"
