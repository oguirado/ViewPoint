#!/usr/bin/env python3
import json, os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"build_branch1.py")).read()
exec(src.split("REP=")[0].replace("dagstate_branch3","dagstate_night54").replace("packs_branch3","packs_night54"))
SA=L+"/STUDIO-ARCH"; ARCH=SA+"/STUDIO_ARCH.md"; Q="/home/OPERATOR/Documentos/construct-rescate/build/resume1123/quotes/operator_1125_glm_ruling.txt"
g=("W5-TEST-RELEASE (independent test-writing lane on Sol because the GLM writer seat hit quota; you did not write RSI-LEDGER; carbon-api high reviews): implement the row 'TEST-RELEASE' of the WAVE PLAN in "+ARCH+": external test code for leakage across clip/asset families, gate mutation, concurrent promotion/retry, canary refusal and rollback/restart, run against the frozen interfaces of "+L+"/W5-RSI-LEDGER and "+L+"/W4-JOURNAL (consume by digest; do not edit them). Re-run both old and proposed gates under identical roster and budget. Negative control: rebasing a stale receipt onto another candidate or replaying an old go. Deliver tests, RESULT.md, receipt.json, check.sh. Light rules until 08:45 (taskset -c 0-3, nice 19); never DISPLAY=:0.")
writer("W5-TEST-RELEASE",[ARCH,L+"/W5-RSI-LEDGER",L+"/W4-JOURNAL"],g,[],"high",[Q])
rows=[r for r in rows if not r["id"].startswith("REV-")]
pass
open(f"{P}/units_night54.jsonl","w").write("".join(json.dumps(x)+"\n" for x in rows)); print([(r["id"],r["seat"]) for r in rows])
