#!/usr/bin/env python3
"""Trusted gate for fast-tier lanes (answer-only workers).
positive: extract the unit's final answer from its dag batch, write OUTPUT.md, validate.
negative: validate a mutant (first citation replaced by a nonexistent path) -> must be rejected.
Valid = >= MIN distinct /abs/path:line citations that exist on disk with line within file,
no credential-like paths, and one fenced ```json block that parses."""
import glob, json, os, re, sys
U, DAG, MODE = sys.argv[1], sys.argv[2], sys.argv[3]
MIN = int(sys.argv[4]) if len(sys.argv) > 4 else 5
OUT = os.environ.get("U", ".")
CITE = re.compile(r"(/home/OPERATOR/[^\s:()\[\]`'\"<>|,]+):(\d+)")
BAD = re.compile(r"auth\.json|\.env\b|token|credential|secret|\.gemini|id_rsa|\.ssh/", re.I)

def answer():
    best = None
    for t in glob.glob(f"{DAG}/batches/*/tasks/*.md"):
        if f"UNIT_ID: {U}\n" not in open(t, errors="replace").read():
            continue
        s = os.path.join(os.path.dirname(os.path.dirname(t)), "slots", os.path.basename(t)[:-3] + ".json")
        if os.path.exists(s) and (best is None or os.path.getmtime(s) > os.path.getmtime(best)):
            best = s
    if not best:
        raise SystemExit(f"HARNESS: no slot result for {U}")
    d = json.load(open(best))
    r = d[-1].get("result") if isinstance(d, list) else d.get("result")
    if not r:
        raise SystemExit(f"HARNESS: empty result in {best}")
    return r

def valid(text):
    cites = set(CITE.findall(text))
    errs = []
    if len(cites) < MIN:
        errs.append(f"only {len(cites)} citations < {MIN}")
    for p, n in cites:
        p = p.rstrip(".")
        if BAD.search(p):
            errs.append(f"credential-like path {p}")
        elif not os.path.isfile(p):
            errs.append(f"missing file {p}")
        else:
            with open(p, errors="replace") as f:
                lines = sum(1 for _ in f)
            if not (1 <= int(n) <= lines):
                errs.append(f"line out of range {p}:{n} (>{lines})")
    blocks = re.findall(r"```json\s*\n(.*?)```", text, re.S)
    if not blocks:
        errs.append("no ```json block")
    else:
        try:
            json.loads(blocks[0])
        except Exception as e:
            errs.append(f"json block does not parse: {e}")
    return errs

if MODE == "positive":
    t = answer()
    open(f"{OUT}/OUTPUT.md", "w").write(t)
    e = valid(t)
    open(f"{OUT}/GATE.txt", "w").write("PASS\n" if not e else "FAIL\n" + "\n".join(e[:40]) + "\n")
    print("PASS" if not e else "FAIL: " + "; ".join(e[:10]))
    sys.exit(0 if not e else 1)
t = open(f"{OUT}/OUTPUT.md").read() if os.path.exists(f"{OUT}/OUTPUT.md") else answer()
m = CITE.search(t)
if not m:
    print("HARNESS: no citation to mutate"); sys.exit(2)
mut = t.replace(m.group(0), "/home/OPERATOR/Documentos/construct-rescate/NONEXISTENT_SOURCE.md:1", 1)
e = valid(mut)
print("mutant rejected" if e else "mutant ACCEPTED")
sys.exit(1 if e else 0)
