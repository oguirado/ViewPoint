"""Kit configuration for the Python tools: kit.env (or kit.env.example), then the environment wins."""
import os

KIT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load():
    cfg = {}
    path = os.path.join(KIT_ROOT, 'kit.env')
    if not os.path.exists(path):
        path = os.path.join(KIT_ROOT, 'kit.env.example')
    for line in open(path, encoding='utf-8'):
        line = line.split('#', 1)[0].strip()
        if '=' in line:
            k, v = line.split('=', 1)
            cfg[k.strip()] = os.path.expandvars(v.strip())
    for k in list(cfg):
        if os.environ.get(k):
            cfg[k] = os.environ[k]
    return cfg


CFG = _load()


def get(key, default=''):
    return CFG.get(key, default)
