#!/usr/bin/env python3
"""Gate units whose lanes finished in dagstate5, then submit the rest as dagstate6."""
import json, os, subprocess, concurrent.futures as cf
W='/home/OPERATOR/Documentos/construct-rescate/build/rp4'
ENV=dict(os.environ, LC_ALL='C.UTF-8', LANG='C.UTF-8', TZ='UTC')
st=json.load(open(f'{W}/dagstate5/dag.state.json'))['units']
units=[json.loads(l) for l in open(f'{W}/dagplan/units5.jsonl')]
byid={u['id']:u for u in units}
tried=[k for k,v in st.items() if v.get('attempts')]
def gate(uid):
    s=byid[uid]['write_surface']
    if not os.path.exists(f'{s}/check.sh'): return uid,['-','-']
    rc=[]
    for m in ('positive','negative'):
        try: rc.append(subprocess.run(['bash','check.sh',m],cwd=s,env=dict(ENV,U=s),capture_output=True,timeout=1800).returncode)
        except Exception: rc.append('T')
    return uid,rc
with cf.ThreadPoolExecutor(6) as ex: res=dict(ex.map(gate,tried))
passed={u for u,rc in res.items() if rc==[0,1]}
json.dump(res,open(f'{W}/dagplan/gates5.json','w'),indent=1)
keep=[u for u in units if u['id'] not in passed]
ids={u['id'] for u in keep}
out=[]
for u in keep:
    u=dict(u); u['deps']=[d for d in u['deps'] if d in ids]; out.append(u)
open(f'{W}/dagplan/units6.jsonl','w').write(''.join(json.dumps(u)+'\n' for u in out))
print('gated',len(res),'passed',len(passed),'remaining',len(out))
print('fails',{u:rc for u,rc in res.items() if rc!=[0,1]})
