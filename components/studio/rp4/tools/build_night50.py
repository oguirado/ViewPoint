#!/usr/bin/env python3
import json, os
src=open(os.path.join(os.path.dirname(os.path.abspath(__file__)),"build_branch1.py")).read()
exec(src.split("REP=")[0].replace("dagstate_branch3","dagstate_night50").replace("packs_branch3","packs_night50"))
SA=L+"/STUDIO-ARCH"; ARCH=SA+"/STUDIO_ARCH.md"; Q="/home/OPERATOR/Documentos/construct-rescate/build/resume1123/quotes/operator_1125_studio_dream_rsi.txt"
NIGHT=" NIGHT LIGHT RULES until 08:45 (Toro leases): taskset -c 0-3, nice 19, no GPU, no full suites, Blender -b previews <= 480x270; never DISPLAY=:0. After 08:45 normal 8G scope rules."
def u(uid,seat,extra,inputs):
    g=(uid+": implement the row '"+uid.replace('W4-','')+"' of the WAVE PLAN in "+ARCH+" exactly (its concrete code/output, promotion gate and negative control), writing ONLY in your lane (this lane is the proposed studio-next/<unit> staging leaf). Read the architecture sections it depends on and Astra's reference skeletons "+SA+"/dream.py and "+SA+"/rsi.py. "+extra+" Deliver code, tests, RESULT.md, receipt.json, check.sh (positive 0 = the row's gate; negative 1 = the row's negative control)."+NIGHT)
    writer(uid,[ARCH,SA+"/dream.py",SA+"/rsi.py",Q]+inputs,g,[],"xhigh",([Q] if seat=="glm" else [ARCH]))
    rows[-2]["seat"]=seat
u("W4-ORACLES","sol-read","Independent oracle lane (GLM seat hit quota): you did NOT write any W+4 implementation; freeze good/damaged/held-out fixtures BEFORE reading any candidate output; independent check code only; carbon-api high will review.",[L+"/E2E-CLIPS-MAP",L+"/E2E-SET",L+"/W4-POSE"])
rows=[r for r in rows if not r["id"].startswith("REV-")]
open(f"{P}/units_night50.jsonl","w").write("".join(json.dumps(x)+"\n" for x in rows)); print([(r["id"],r["seat"]) for r in rows])
