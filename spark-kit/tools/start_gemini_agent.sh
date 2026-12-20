#!/bin/bash
# Start the continuous Gemini Task loop for one profile (detached). Usage:
#   tools/start_gemini_agent.sh gemini-2 [--model M] [--resume-phase sent_a --order Pxxxx --round-start ISO]
# Stop after the current round: touch $VPKIT_RUN/<profile>/STOP
set -eu
source "$(dirname "$0")/_env.sh"
P=${1:?profile, e.g. gemini-2}; shift
[[ "$P" =~ ^[a-z]+-[0-9]+$ ]] || { echo '{"ok":false,"error":"BAD_PROFILE"}'; exit 2; }
D=$VPKIT_RUN/$P; mkdir -p -m 700 "$D"
if [ -f "$D/run.pid" ] && kill -0 "$(cat "$D/run.pid")" 2>/dev/null && grep -qa gemini_task_agent "/proc/$(cat "$D/run.pid")/cmdline"; then
  echo "{\"ok\":false,\"error\":\"ALREADY_RUNNING\",\"pid\":$(cat "$D/run.pid")}"; exit 2   # never touch a live worker's files
fi
rm -f "$D/STOP"
cd "$(dirname "$0")/.."
setsid nohup bash -c 'echo $$ > "$0/run.pid"; exec python3 -I tools/gemini_task_agent.py --profile "$1" --rounds 0 --max-steps 0 "${@:2}"' \
  "$D" "$P" "$@" > "$D/run.out" 2>&1 < /dev/null &
sleep 3; echo "{\"profile\":\"$P\",\"pid\":$(cat "$D/run.pid"),\"log\":\"$D/agent.jsonl\",\"stop\":\"touch $D/STOP\"}"
