#!/bin/bash
# Drive the ViewPoint (MetaViewer) main window on $VPKIT_DISPLAY, window-relative coordinates.
# The pointer moves on the real desktop: get the human's OK and tell them first.
#   vp_window.sh snap NAME            -> $VPKIT_RUN/vp-ui/NAME.png (only the ViewPoint window region)
#   vp_window.sh click X Y | type TEXT | key KEYS
#   vp_window.sh add-capsule <profile> -> Add capsule > "Firefox <Profile>" > Create > Role Agent > Start
set -u
source "$(dirname "$0")/_env.sh"
export DISPLAY=$VPKIT_DISPLAY
UI=$VPKIT_RUN/vp-ui; mkdir -p -m 700 "$UI"
W=$(for w in $(xdotool search --onlyvisible --name '^MetaViewer$' 2>/dev/null); do
      g=$(xdotool getwindowgeometry $w | awk '/Geometry/{print $2}'); echo "${g%x*} $w"; done | sort -n | tail -1 | awk '{print $2}')
[ -n "$W" ] || { echo '{"ok":false,"error":"VIEWPOINT_WINDOW_NOT_FOUND"}'; exit 2; }
read X Y < <(xdotool getwindowgeometry $W | awk '/Position/{split($2,a,","); print a[1], a[2]}')
snap() { xdotool windowactivate $W 2>/dev/null; xdotool windowraise $W 2>/dev/null; sleep 0.4   # x11grab reads the screen: other windows on top would be captured
         G=$(xdotool getwindowgeometry $W | awk '/Geometry/{print $2}')
         read SW SH < <(xdpyinfo | awk '/dimensions/{split($2,a,"x"); print a[1], a[2]}')
         GW=${G%x*}; GH=${G#*x}; [ $((X+GW)) -gt $SW ] && GW=$((SW-X)); [ $((Y+GH)) -gt $SH ] && GH=$((SH-Y)); G=${GW}x${GH}  # window may hang off the screen edge
         ffmpeg -loglevel error -y -f x11grab -video_size $G -i $DISPLAY+$X,$Y -frames:v 1 "$UI/$1.png" && echo "$UI/$1.png"; }
click() { xdotool windowactivate $W 2>/dev/null; sleep 0.2; xdotool mousemove $((X+$1)) $((Y+$2)) click 1; }
case "${1:-}" in
  snap) snap "${2:-vp}";;
  click) click "$2" "$3";;
  type) xdotool windowactivate $W 2>/dev/null; sleep 0.2; xdotool type --delay 30 -- "$2";;
  key) xdotool windowactivate $W 2>/dev/null; sleep 0.2; xdotool key "$2";;
  add-capsule)
    # Window-size tolerant: "+ Add capsule" sits at a fixed spot top-left; the dialog search box is found in the frame;
    # Enter (= Create), then keyboard: Tab -> Role select, Down -> Agent, Tab Tab -> Start, Enter.
    N=${2:?profile, e.g. gemini-1}; LABEL=$(echo "$N" | sed 's/^\(.\)/\U\1/; s/-/ /g')   # gemini-1 -> Gemini 1
    click 125 150; sleep 1.2
    F=$(snap add_dialog)
    [ -n "$F" ] || { echo '{"ok":false,"error":"SNAP_FAILED"}'; exit 3; }
    SY=$(/usr/bin/python3 -I - "$F" <<'PY'
import sys
from PIL import Image
im = Image.open(sys.argv[1]).convert('L'); W, H = im.size; cx = W // 2
xs = (cx + 60, cx + 150, cx + 250)          # right of the placeholder text
run = 0
for y in range(120, H - 100):
    if all(im.getpixel((x, y)) == 17 for x in xs):
        run += 1
    else:
        if 20 <= run <= 60 and im.getpixel((cx + 150, y)) >= 100 and im.getpixel((cx + 150, y - run - 1)) >= 100:
            print(y - run // 2); break
        run = 0
PY
)
    [ -n "$SY" ] || { echo '{"ok":false,"error":"SEARCH_BOX_NOT_FOUND","frame":"'"$F"'"}'; exit 3; }
    G=$(xdotool getwindowgeometry $W | awk '/Geometry/{print $2}'); CXW=$(( ${G%x*} / 2 ))
    click $CXW $SY; sleep 0.4
    xdotool type --delay 30 -- "Firefox $LABEL"; sleep 1.2
    snap add_search >/dev/null
    xdotool key Return; sleep 1.5                                # Create -> Host program dialog
    xdotool key Tab; sleep 0.3; xdotool key Down; sleep 0.3      # Role: Human -> Agent
    xdotool key Tab; sleep 0.2; xdotool key Tab; sleep 0.4       # focus Start
    snap add_role >/dev/null
    xdotool key Return
    for i in $(seq 1 60); do python3 -I "$(dirname "$0")/gemini_task.py" --profile "$N" view 2>/dev/null | grep -q '"ok": true' && break; sleep 0.5; done
    snap add_done >/dev/null; python3 -I "$(dirname "$0")/gemini_task.py" --profile "$N" view;;
  *) sed -n '2,8p' "$0"; exit 2;;
esac
