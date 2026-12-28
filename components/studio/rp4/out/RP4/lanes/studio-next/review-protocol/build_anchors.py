#!/usr/bin/env python3
"""Build, verify and replay every anchor pack listed in anchors/ANCHORS.json under the rule in force.

An anchor is frozen before anything looks at it: the movie bytes, its declared contact plan and
its technical receipt are all pinned by digest in the registry. This tool never deletes a pack:
a pack built under a retired rule stays beside the current one.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rpr_common as C  # noqa: E402
import rpr_runner as R  # noqa: E402

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence" / "v2"


def main(registry, only=None):
    anchors = [anchor for anchor in C.read_json(registry)["anchors"] if not only or anchor["run_id"] in only]
    if only and {anchor["run_id"] for anchor in anchors} != set(only):
        raise C.Harness(f"unknown anchor in --only: {sorted(set(only) - {a['run_id'] for a in anchors})}")
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    results = []
    for anchor in anchors:
        movie, declared = ROOT / anchor["movie"], ROOT / anchor["declared"]
        started = time.monotonic()
        if C.sha_file(movie) != anchor["movie_sha256"] or C.sha_file(declared) != anchor["declared_sha256"]:
            raise C.Harness(f"{anchor['run_id']}: frozen movie or declared plan changed")
        if C.sha_file(ROOT / anchor["render_receipt"]) != anchor["render_receipt_sha256"]:
            raise C.Harness(f"{anchor['run_id']}: frozen render receipt changed")
        pack = ROOT / "packs" / R.pack_id_for(anchor["movie_sha256"])
        record = {"run_id": anchor["run_id"], "pack": str(pack.relative_to(ROOT)), "movie_sha256": anchor["movie_sha256"],
                  "sampling_rule": R.SAMPLING_CURRENT}
        if pack.exists():
            manifest, manifest_sha = R.load_manifest(pack)
            built = {"manifest_sha256": manifest_sha, "sample_count": manifest["sample_count"],
                     "catalog_sha256": manifest["catalog_sha256"], "consecutive_ranges": manifest["consecutive_ranges"]}
        else:
            built = R.build(movie, anchor["movie_sha256"], C.read_json(declared), pack)
            built = {key: built[key] for key in ("manifest_sha256", "sample_count", "catalog_sha256", "consecutive_ranges")}
        verified = R.verify(pack, movie, anchor["movie_sha256"])
        record.update(built, verified=verified["status"] == "VERIFIED", contact_window=verified["contact_window"])
        record.update(R.replay(pack, EVIDENCE / f"anchor_build_{anchor['run_id']}.json"))
        record["wall_s"] = round(time.monotonic() - started, 1)
        results.append(record)
        print(json.dumps(record, sort_keys=True), flush=True)
    if not only:
        C.write_json(EVIDENCE / "anchor_builds.json", {"protocol": C.VERSION, "rule": R.SAMPLING_CURRENT, "anchors": results})
    return 0


if __name__ == "__main__":
    argv = sys.argv[1:]
    only = argv[argv.index("--only") + 1].split(",") if "--only" in argv else None
    try:
        sys.exit(main(ROOT / "anchors" / "ANCHORS.json", only))
    except C.Refused as exc:
        print(json.dumps({"status": "REFUSED", "reason": exc.reason, "retry_when": exc.retry_when,
                          "next_command": exc.next_command}))
        sys.exit(1)
    except C.Harness as exc:
        print(json.dumps({"status": "HARNESS_ERROR", "error": str(exc)}))
        sys.exit(2)
