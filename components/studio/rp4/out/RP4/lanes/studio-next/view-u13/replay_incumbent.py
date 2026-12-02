"""Replay the U11 factory gates against its accepted, read-only artifacts."""
import contextlib
import io
from pathlib import Path
import sys

from gate import BASE, REPLAY, U11_RECEIPT, read, require, sha, write

sys.path.insert(0, str(BASE))


def prevent_write(path, data):
    raise PermissionError(f"U11 validation would change its sealed report: {path}")


def ready():
    try:
        witness = read(REPLAY)
        receipt = read(U11_RECEIPT)
        return (witness["rc"] == 0 and witness["receipt_sha256"] == sha(U11_RECEIPT)
                and witness["replay_sha256"] == sha(Path(__file__))
                and all(sha(BASE / name) == digest
                        for name, digest in witness["incumbent_files"].items())
                and all(witness["gates"][mode]["rc"] == item["rc"]
                        and sha(BASE / item["path"]) == item["sha256"]
                        for mode, item in receipt["gates"].items()))
    except (OSError, KeyError, TypeError, ValueError):
        return False


def main():
    import factory

    receipt = read(U11_RECEIPT)
    for item in receipt["gates"].values():
        require(sha(BASE / item["path"]) == item["sha256"], "U11 gate hash mismatch")
    factory.write = prevent_write
    logs = {}
    for mode in ("positive", "negative", "invalid"):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            rc = factory.check(mode)
        require(rc == receipt["gates"][mode]["rc"], f"incumbent {mode} predicate replay failed")
        logs[mode] = {"rc": rc, "result": output.getvalue().strip()}
    paths = {name: sha(BASE / name) for name in (
        "factory.py", "evidence/pose-gate.json", "evidence/media.json")}
    write(REPLAY, {"schema": "rp4.sn-view-u13.incumbent-replay/v1", "rc": 0,
                   "receipt_sha256": sha(U11_RECEIPT), "replay_sha256": sha(Path(__file__)),
                   "incumbent_files": paths, "gates": logs})
    print("Replayed inherited U11 factory gates read-only")


if __name__ == "__main__":
    if sys.argv[1:] == ["--ready"]:
        sys.exit(0 if ready() else 1)
    main()
