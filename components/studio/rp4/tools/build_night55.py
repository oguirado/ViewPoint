#!/usr/bin/env python3
import json, os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"build_branch1.py")).read()
exec(src.split("REP=")[0].replace("dagstate_branch3","dagstate_night55").replace("packs_branch3","packs_night55"))
u="W5-RSI-LEDGER"
writer(u+"-2",[L+"/"+u,L+"/REV-"+u,L+"/W5-TEST-RELEASE",f"{P}/specs/{u}.brief.md"],FIXG(u)+" The independent external tests "+L+"/W5-TEST-RELEASE (read RESULT.md, test_gates.py, evidence/) found two real defects in the accepted ledger: (1) CROSS-SPLIT LINEAGE LEAK: the native store and ledger reader admit records that share a SOURCE clip or asset digest across train/validation/held-out splits when the declared family labels differ - enforce split disjointness by source content digest (and declared lineage parents), not by label; (2) CANARY FRESHNESS: a freshly signed promotion envelope can reuse a prior canary's evidence and obligations by digest - require canary evidence bound to the exact release candidate digest and a fresh run id/time window, refuse reuse. Fix both in the ledger with tests; rerun W5-TEST-RELEASE's suite unchanged against the fixed ledger and show both checks now refuse. Light rules until 08:45 (taskset -c 0-3, nice 19); never DISPLAY=:0.",[],"xhigh",[f"{W}/RETURN_REPORT.md"])
rows=[r for r in rows if not r["id"].startswith("REV-")]
open(f"{P}/units_night55.jsonl","w").write("".join(json.dumps(x)+"\n" for x in rows)); print([r["id"] for r in rows])
