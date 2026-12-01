#!/usr/bin/env python3
import json, os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"build_branch1.py")).read()
exec(src.split("REP=")[0].replace("dagstate_branch3","dagstate_night52").replace("packs_branch3","packs_night52"))
SA=L+"/STUDIO-ARCH"; ARCH=SA+"/STUDIO_ARCH.md"
NIGHT=" NIGHT LIGHT RULES until 08:45: taskset -c 0-3, nice 19, no GPU; never DISPLAY=:0."
g=("W5-RSI-LEDGER: implement the row 'RSI-LEDGER' of the WAVE PLAN in "+ARCH+" exactly (paired shadow scores, preregistered policy and vetoes, atomic version/head swap, outbox and compensating rollback, independent authority verifying the external head), building on Astra's "+SA+"/rsi.py and the accepted "+L+"/W4-JOURNAL (consume by digest) and "+L+"/W4-ORACLES (consume by digest; its review is pending - record the digest you used). Negative control: tie, wrong split, missing value, improved mean hiding a failed rig, stale/racing writer, crash at commit/outbox boundary. Deliver code, tests, RESULT.md, receipt.json, check.sh."+NIGHT)
writer("W5-RSI-LEDGER",[ARCH,SA+"/rsi.py",L+"/W4-JOURNAL",L+"/REV-W4-JOURNAL",L+"/W4-ORACLES"],g,[],"xhigh",[ARCH])
rows=[r for r in rows if not r["id"].startswith("REV-")]
open(f"{P}/units_night52.jsonl","w").write("".join(json.dumps(x)+"\n" for x in rows)); print([r["id"] for r in rows])
