"""Compile sources and flag undefined global references before Blender starts."""
import builtins
import hashlib
import json
from pathlib import Path
import py_compile
import symtable
import sys

ROOT = Path(__file__).resolve().parent
SPECIAL = {"__file__", "__name__", "__package__", "__loader__", "__spec__", "__builtins__", "__cached__"}

def undefined(path):
    table = symtable.symtable(path.read_text(), str(path), "exec")
    defined = {s.get_name() for s in table.get_symbols()
               if s.is_assigned() or s.is_imported() or s.is_namespace()}
    allowed = defined | set(dir(builtins)) | SPECIAL
    errors = []

    def scan(scope):
        errors.extend([scope.get_lineno(), s.get_name()] for s in scope.get_symbols()
                      if s.is_referenced() and s.is_global() and s.get_name() not in allowed)
        for child in scope.get_children():
            scan(child)

    scan(table)
    return errors

def main():
    cache = ROOT / ".runtime" / "bytecode"
    cache.mkdir(parents=True, exist_ok=True)
    (ROOT / "evidence").mkdir(exist_ok=True)
    modules = {
        "view-u1": ("scene_adapter.py", "rig_contract.py"),
        "view-u1b": ("scene_adapter.py", "rig_contract.py", "face_axis.py", "render_take.py"),
        "view-u2": ("view.py",),
        "view-u10": ("camera.py",),
        "view-u12r": ("scene.py", "contract.py", "scope.py"),
        "view-u9": ("acting.py", "contract.py"),
        "view-u11": ("build_scene.py", "contract.py", "witness.py", "eyes.py", "metrics.py"),
        "sound": ("generate.py", "media.py", "scope.py"),
        "view-u3": ("shot_geometry.py", "measure.py"),
        "view-u4": ("cut_rules.py", "scene.py"),
        "view-u5": ("contact.py", "geometry_gate.py", "overlap.py", "scope.py"),
    }
    sources = {path.name: path for path in sorted(ROOT.glob("*.py"))}
    for lane, names in modules.items():
        sources.update({f"{lane}/{name}": ROOT.parent / lane / name for name in names})
    results, digests = {}, {}
    for label, path in sources.items():
        pyc = cache / (label.replace("/", "--") + "c")
        py_compile.compile(str(path), str(pyc), doraise=True)
        results[label] = undefined(path)
        digests[label] = hashlib.sha256(path.read_bytes()).hexdigest()
    control = cache / "undefined_control.py"
    control.write_text("def f():\n    return MISSING_GLOBAL\n")
    detected = undefined(control) == [[1, "MISSING_GLOBAL"]]
    rc = 0 if detected and not any(results.values()) else 2
    result = {"rc": rc, "py_compile_rc": 0, "undefined_globals": results, "undefined_name_control": detected,
              "script_sha256": digests}
    (ROOT / "evidence" / "static.json").write_text(json.dumps(result, indent=2) + "\n")
    return rc

if __name__ == "__main__":
    sys.exit(main())
