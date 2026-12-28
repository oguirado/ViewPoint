"""Check unresolved Python global names and replay the framing regression."""
import builtins
import json
from pathlib import Path
import symtable
import sys
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
FILES = ("cut_rules.py", "scene.py", "gate.py", "media.py")


def unresolved(source, filename):
    module = symtable.symtable(source, filename, "exec")
    known = set(vars(builtins)) | {"__file__", "__name__"}
    known.update(symbol.get_name() for symbol in module.get_symbols()
                 if symbol.is_assigned() or symbol.is_imported())
    pending = [module]
    hits = []
    while pending:
        scope = pending.pop()
        hits.extend(f"{filename}:{scope.get_name()}:{symbol.get_name()}"
                    for symbol in scope.get_symbols()
                    if symbol.is_global() and symbol.is_referenced() and symbol.get_name() not in known)
        pending.extend(scope.get_children())
    return sorted(hits)


def main():
    sources = {name: (ROOT / name).read_text() for name in FILES}
    current = [hit for name, source in sources.items() for hit in unresolved(source, name)]
    removed = "\n".join(line for line in sources["cut_rules.py"].splitlines()
                        if not line.startswith("CAP_MESHES = "))
    contrast = unresolved(removed, "cut_rules.py")

    sys.modules["bpy"] = ModuleType("bpy")
    from cut_rules import CAP_MESHES, framing_failures
    import gate
    import media

    log = (ROOT / "evidence/cap-mesh-verification.log").read_text().splitlines()
    measured = json.loads(next(line.removeprefix("PLAY_CAP_MESHES=") for line in log
                               if line.startswith("PLAY_CAP_MESHES=")))
    names = {row["name"] for row in measured}
    row = {"frame": 203, "play_bbox_px": (200, 200, 300, 300), "wrist_status": "in_frame",
           "hand_in_frame_samples": 3, "hand_visible_samples": 3, "play_visible_samples": 2,
           "play_coc_px": .1, "tip_coc_px": 1., "near_shell": {"clearance_m": .2}}
    positive = {name: framing_failures(dict(row, play_center={"first_hit": name}))
                for name in sorted(names)}
    negative = framing_failures(dict(row, play_center={"first_hit": None}))
    assert not current, current
    assert contrast == ["cut_rules.py:framing_failures:CAP_MESHES"], contrast
    assert gate.framing_failures is framing_failures and gate.ROOT == media.ROOT == ROOT
    assert names == CAP_MESHES and all(not findings for findings in positive.values()), positive
    assert negative == ["control centre at cut"], negative

    print(json.dumps({"command": ["python3", "-B", "evidence/fix-name-audit.py"], "rc": 0,
                      "files": FILES, "undefined_globals": current, "undefined_name_contrast": contrast,
                      "scene_meshes": measured, "framing_pass": positive, "framing_rejection": negative}, indent=2))


if __name__ == "__main__":
    main()
