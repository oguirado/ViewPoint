"""Reuse the unchanged U7 render and ID passes from the first lighting iteration."""
from contract import BASE, CALIBRATION_FRAMES, EVIDENCE, ROOT, read, sha

FROZEN_SEAL_SHA256 = "26e7734bf04feeca1910eff25e85df25f1c9f51da075f5186fbc7a3a30ffa205"


def frozen_incumbent():
    archive = EVIDENCE / "iterations" / "initial"
    seal_file = archive / "controls-seal.json"
    if not seal_file.is_file():
        return None
    if sha(seal_file) != FROZEN_SEAL_SHA256:
        raise ValueError("the first iteration's admission and render seal changed")
    seal = read(seal_file)
    if seal["inputs_sha256"] != sha(EVIDENCE / "input-pins.json"):
        raise ValueError("frozen incumbent controls used different inputs")
    if len(seal["scope"]) != 1:
        raise ValueError("frozen controls have no unique accepted scope")
    (scope_path, scope_hash), = seal["scope"].items()
    if sha(ROOT / scope_path) != scope_hash or read(ROOT / scope_path)["rc"] != 0:
        raise ValueError("frozen controls are missing their successful scoped render")
    receipt = archive / "controls.json"
    if sha(receipt) != seal["outputs"]["evidence/controls.json"]:
        raise ValueError("frozen controls receipt changed")
    rows = read(receipt)["rows"]["incumbent"]
    if tuple(map(int, rows)) != CALIBRATION_FRAMES:
        raise ValueError("frozen incumbent frame range changed")
    base_sha = sha(BASE)
    for frame, path in rows.items():
        path = ROOT / path
        if sha(path) != seal["outputs"][str(path.relative_to(ROOT))]:
            raise ValueError(f"frozen incumbent frame {frame} receipt changed")
        row = read(path)
        if row["scene_sha256"] != base_sha or row["code"] != seal["code"]:
            raise ValueError(f"frozen frame {frame} does not bind U7 and the original renderer")
        if any(sha(ROOT / name) != digest for name, digest in row["files"].items()):
            raise ValueError(f"frozen frame {frame} beauty or ID pass changed")
    return rows, seal["code"]
