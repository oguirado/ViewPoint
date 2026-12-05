# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen the diagnosis and run mutations through the same evidence gates."""
import math
import os
from pathlib import Path
from shutil import copy2
import sys
from tempfile import TemporaryDirectory

from capture import AB, M, PREREG, REPO, RUN, START, prior
from denoise import OIDN, device_readback, valid_device
from filters import A5, COLD, windows
from scene_control import CONTROL_ARMS, FRAMES, SAMPLES

VERDICTS = RUN / "verdicts.json"
METRICS = ("metrics-base/receipt.json", "metrics-ablation/receipt.json", "metrics-all/receipt.json", "metrics-range/receipt.json", "metrics-scene/receipt.json", "metrics-camera/receipt.json")
SUPPORT = ("scene/receipt.json", "high/cold/receipt.json",
           "passes-retained/receipt.json", "passes-high/receipt.json",
           "filter-retained/receipt.json", "filter-high/receipt.json", "filter-range/receipt.json",
           "scene-control/receipt.json", "passes-scene-control/receipt.json", "filter-scene-control/receipt.json",
           "camera-control/receipt.json", "passes-camera-control/receipt.json", "filter-camera-control/receipt.json")
STATES = {"CONFIRMED", "REFUTED", "INCONCLUSIVE"}


def require(condition, gate, detail):
    M.require(condition, gate, detail)


def pin(path):
    require(path.is_file() and not path.is_symlink(), "HOLD_EVIDENCE", str(path))
    return M.digest(path)


def files_at(folder, files):
    for name, digest in files.items():
        path = folder / name
        require(path.resolve().is_relative_to(folder) and pin(path) == digest, "HOLD_EVIDENCE", str(path))


def prereg_gate(clock, prereg, start):
    require(prereg.stat().st_mode & 0o222 == 0 and not prereg.is_symlink()
            and start.stat().st_mode & 0o222 == 0 and not start.is_symlink()
            and clock["prereg_sha256"] == M.digest(prereg)
            and clock["prereg_mtime_ns"] == prereg.stat().st_mtime_ns
            and clock["prereg_mtime_ns"] < clock["started_ns"] <= start.stat().st_mtime_ns,
            "HOLD_PREREG", "preregistration seal and disk clock")


def order_gate(clock, path, record):
    require(record["prereg_sha256"] == clock["prereg_sha256"] and record["start_sha256"] == M.digest(START)
            and START.stat().st_mtime_ns < record["started_ns"] <= path.stat().st_mtime_ns,
            "HOLD_PREREG", f"experiment clock {path}")
    if "finished_ns" in record:
        require(record["started_ns"] <= record["finished_ns"] <= path.stat().st_mtime_ns
                and record["finished_ns"] - clock["started_ns"] < 40 * 60 * 10**9,
                "HOLD_PREREG", f"experiment time budget {path}")


def scope_gate(scope):
    require(scope["cgroup"].endswith(".scope") and scope["cpus"] == list(range(16))
            and scope["mem_available_bytes"] >= 20 * (1 << 30)
            and scope["limits_bytes"] == {"memory.high": 6 << 30, "memory.max": 8 << 30, "memory.swap.max": 0},
            "HOLD_EVIDENCE", "scope readback")
    if "memory_events_before" in scope:
        require(all(scope["memory_events_before"][k] == scope["memory_events_after"][k]
                    for k in ("max", "oom", "oom_kill")) and scope["peak_cgroup_bytes"] < 8 << 30,
                "HOLD_EVIDENCE", "scope memory events")


def native_gate(path, receipt, frames, samples):
    files_at(path, receipt["files"])
    passes = M.read(path / "passes.json")
    require(passes["engine"] == "CYCLES" and passes["samples"] == samples
            and [row["frame"] for row in passes["frames"]] == frames
            and passes["passes"] == {"beauty": "Image", "albedo": "Denoising Albedo", "normal": "Denoising Normal"}
            and passes["exr"]["space"] == "scene_linear", "HOLD_DEVICE", "Cycles pass and sample readback")
    native = M.device_log(path / "blender.log", "prod-gpu", passes["device"], frames, samples)
    require(native["frame_device_handles"] == receipt["native_cuda"], "HOLD_DEVICE", "Cycles native readback")


def oidn_gate(info, log_path):
    require(info["argv"][:3] == [str(OIDN), "-d", "cuda"] and valid_device(info["device"])
            and info["device"] == device_readback(log_path.read_text(errors="replace")),
            "HOLD_DEVICE", f"OIDN CUDA readback {log_path}")


def verify_filter(path, rec, frames, expected):
    scope_gate(rec["cuda_scope"])
    require(rec["binary_sha256"] == pin(OIDN), "HOLD_DEVICE", "OIDN binary identity")
    help_path = path / "oidn-help.txt"
    require(rec["help_sha256"] == pin(help_path)
            and rec["clean_aux_supported"] == (b"[--clean_aux]" in help_path.read_bytes()),
            "HOLD_EVIDENCE", "installed OIDN help readback")
    require(set(rec["arms"]) == expected, "HOLD_EVIDENCE", "OIDN variant coverage")
    for label, arm in rec["arms"].items():
        expected_frames = frames[label] if isinstance(frames, dict) else frames
        folder = path / label
        files_at(folder, arm["files"])
        scope_gate(arm["display_scope"])
        post = M.read(folder / "post.json")
        require([row["frame"] for row in post["frames"]] == expected_frames
                and [row["frame"] for row in arm["frames"]] == expected_frames, "HOLD_EVIDENCE", label)
        for row, output in zip(arm["frames"], post["frames"], strict=True):
            clean = arm["mode"] == "clean"
            require(len(row["filter_runs"]) == (3 if clean else 1), "HOLD_EVIDENCE", label)
            for info in row["filter_runs"]:
                log = folder / info["log"]
                oidn_gate(info, log)
                require(pin(log) == info["log_sha256"]
                        and pin(folder / info["output"]) == info["output_sha256"], "HOLD_EVIDENCE", label)
            info = row["filter_runs"][-1]
            if arm["mode"] == "clamp":
                correction = row["correction"]
                require(pin(folder / correction["name"]) == correction["sha256"]
                        and pin(Path(correction["source"])) == correction["original_sha256"]
                        and info["argv"][info["argv"].index("--alb") + 1] == str(folder / correction["name"])
                        and correction["changed_values"] >= 0, "HOLD_EVIDENCE", "single-guide clamp")
            args = info["argv"]
            require("--hdr" in args and ("--alb" in args) == (arm["mode"] != "bare")
                    and ("--nrm" in args) == (arm["mode"] != "bare") and ("--clean_aux" in args) == clean
                    and output["input_sha256"] == info["output_sha256"]
                    and output["png_sha256"] == pin(folder / "frames" / f'{row["frame"]:04d}.png'),
                    "HOLD_EVIDENCE", f"correct filter and display operand {label}")


def verify_passes(phase, frames_by_label):
    folder = RUN / f"passes-{phase}"
    data = M.read(folder / "data.json")["frames"]
    job = M.read(folder / "job.json")
    require(set(data) == set(frames_by_label), "HOLD_EVIDENCE", "pass source coverage")
    for label, rows in data.items():
        require(list(map(int, rows)) == frames_by_label[label], "HOLD_EVIDENCE", f"pass roster {label}")
    for entry in job["entries"]:
        row = data[entry["label"]][str(entry["frame"])]
        source = Path(entry["source"])
        require(set(row["orientation"]) == {"beauty", "albedo", "normal"}
                and all(o["direct_max_abs"] == 0 and o["flipped_max_abs"] > 0
                        for o in row["orientation"].values()), "HOLD_EVIDENCE", "EXR/PFM orientation")
        for name, digest in row["files"].items():
            path = Path(entry["folder"]) / name if entry["convert"] and name.endswith(".pfm") else source / name
            require(path.resolve().is_relative_to(AB) and pin(path) == digest, "HOLD_EVIDENCE", str(path))


def verify_metrics(record, roster):
    scope_gate(record["scope"])
    for options in record["operands"].values():
        for info in options.values():
            path = Path(info["path"])
            require(path.resolve().is_relative_to(AB) and pin(path) == info["sha256"],
                    "HOLD_EVIDENCE", str(path))
    for window, comparisons in record["windows"].items():
        for name, entry in comparisons.items():
            rows = entry["rows"]
            require([row["frame"] for row in rows] == roster[window]
                    and all(math.isfinite(row["ssim"]) and 0 <= row["ssim"] <= 1
                            and math.isfinite(row["rgb8_mae"]) and row["rgb8_mae"] >= 0
                            and isinstance(row["regions_rgb8"], list) and isinstance(row["regions_temporal"], list)
                            for row in rows)
                    and rows[0]["temporal_rgb8_mae"] is None
                    and all(math.isfinite(row["temporal_rgb8_mae"]) and row["temporal_rgb8_mae"] >= 0
                            for row in rows[1:])
                    and prior.metrics.metric_summary(rows) == entry["summary"], "HOLD_EVIDENCE", name)
            crop = entry["crop"]
            image = RUN / crop["path"]
            require(image.resolve().is_relative_to(RUN) and pin(image) == crop["sha256"],
                    "HOLD_EVIDENCE", str(image))


def verify_verdicts(doc, verdicts, records, roster):
    require(set(verdicts) == set(doc["hypotheses"]), "HOLD_EVIDENCE", "hypothesis roster")
    for hypothesis, verdict in verdicts.items():
        require(verdict["status"] in STATES and verdict["reason"].strip() and verdict["metrics"],
                "HOLD_EVIDENCE", hypothesis)
        require(set(verdict["metrics"]) == set(roster), "HOLD_EVIDENCE", f"both windows for {hypothesis}")
        for window, bindings in verdict["metrics"].items():
            require(bindings, "HOLD_EVIDENCE", f"metric pins {hypothesis}/{window}")
            for item in bindings:
                path, sha, name = item["path"], item["sha256"], item["comparison"]
                require(path in METRICS and pin(RUN / path) == sha
                        and name in records[path]["windows"][window], "HOLD_EVIDENCE", f"{hypothesis}/{window}/{name}")
        require(verdict["support"] and all(path in SUPPORT and pin(RUN / path) == sha
                                          for path, sha in verdict["support"].items()),
                "HOLD_EVIDENCE", f"{hypothesis} supporting receipts")


def check():
    clock = M.read(START)
    prereg_gate(clock, PREREG, START)
    doc = M.read(PREREG)
    for path, sha in doc["retained"].items():
        require(pin(REPO / path) == sha, "HOLD_EVIDENCE", path)
    envelope = M.read(AB / "a5b" / "runs" / "envelope.json")
    require(envelope["n"] >= 3 and envelope["n"] == len(envelope["replays"])
            == len({row["scope"] for row in envelope["replays"]})
            == len({row["receipt_sha256"] for row in envelope["replays"]})
            and len(envelope["pairs"]) == math.comb(envelope["n"], 2), "HOLD_EVIDENCE", "independent A/A floor")
    roster = windows()
    frames = roster["clean"] + roster["event"]
    records = {path: M.read(RUN / path) for path in (*SUPPORT, *METRICS)}
    for path, record in records.items():
        order_gate(clock, RUN / path, record)
        if path in METRICS:
            verify_metrics(record, {label: [f for f in fs if f in FRAMES] for label, fs in roster.items()}
                           if path in ("metrics-scene/receipt.json", "metrics-camera/receipt.json") else roster)
        elif "files" in record:
            files_at((RUN / path).parent, record["files"])
            scope_gate(record["scope"])
    verify_passes("retained", {"s16": frames, "s48": frames})
    verify_passes("high", {"s256": roster["event"]})
    high = records["high/cold/receipt.json"]
    require(high["frames"] == roster["event"] and high["samples"] == doc["cold_reference_samples"]
            and high["worker_sha256"] == pin(Path(prior.__file__))
            and M.read(COLD / "job.json")["oidn"] is False
            and START.stat().st_mtime_ns < (COLD / "job.json").stat().st_mtime_ns
            <= (COLD / "blender.log").stat().st_mtime_ns,
            "HOLD_PREREG", "first render preimage")
    native_gate(COLD, high, roster["event"], doc["cold_reference_samples"])
    _, full_frames, _ = prior.binding()
    for samples in (4, 8, 16, 48):
        path = A5 / ("control48-cold/cold" if samples == 48 else f"cuda-{samples}/warm")
        receipt = M.read(path / "receipt.json")
        native_gate(path, receipt, full_frames, samples)
        if samples == 48:
            continue
        rows = [row for row in receipt["post"]["frames"] if row["frame"] in frames]
        require([row["frame"] for row in rows] == frames, "HOLD_DEVICE", "retained OIDN roster")
        for row in rows:
            log = path / "frames" / f'{row["frame"]:04d}' / "oidn.log"
            oidn_gate({"argv": row["oidn_argv"], "device": row["oidn_device"]}, log)
            require(pin(log) == row["files"]["oidn.log"], "HOLD_EVIDENCE", str(log))
    for stage, fs, expected in (("retained", frames, {"s16-bare", "s16-clean", "s48-bare", "s48-guided"}),
                                ("high", roster["event"], {"s256-bare", "s256-guided", "s256-clean"})):
        folder = RUN / f"filter-{stage}"
        verify_filter(folder, records[f"filter-{stage}/receipt.json"], fs, expected)
    range_frames = {"s16-clamp": frames, "s48-clamp": frames, "s256-clamp": roster["event"]}
    range_folder = RUN / "filter-range"
    verify_filter(range_folder, records["filter-range/receipt.json"], range_frames, set(range_frames))
    for stage, arms in (("scene-control", CONTROL_ARMS), ("camera-control", ("camera-held",))):
        control = records[f"{stage}/receipt.json"]
        require(control["frames"] == FRAMES and control["samples"] == SAMPLES
                and set(control["arms"]) == set(arms), "HOLD_EVIDENCE", "scene control roster")
        for variant, receipt in control["arms"].items():
            scope_gate(receipt["scope"])
            native_gate(RUN / stage / variant, receipt, FRAMES, SAMPLES)
        verify_passes(stage, dict.fromkeys(arms, FRAMES))
        verify_filter(RUN / f"filter-{stage}", records[f"filter-{stage}/receipt.json"],
                      FRAMES, set(arms))
    data = M.read(VERDICTS)
    require(data["prereg_sha256"] == M.digest(PREREG) and data["start_sha256"] == M.digest(START),
            "HOLD_EVIDENCE", "verdict study identity")
    verify_verdicts(doc, data["hypotheses"], records, roster)


def check_negative(case):
    with TemporaryDirectory(prefix=".check-", dir=RUN) as directory:
        fixture = Path(directory)
        if case == "prereg-after":
            clock = M.read(START)
            prereg_gate(clock, PREREG, START)
            prereg = Path(copy2(PREREG, fixture / PREREG.name))
            start = fixture / START.name
            late_ns = clock["started_ns"] + 1
            os.utime(prereg, ns=(late_ns, late_ns))
            M.write(start, clock | {"prereg_mtime_ns": late_ns})
            start.chmod(0o444)
            os.utime(start, ns=(late_ns, START.stat().st_mtime_ns))
            gate, args = prereg_gate, (M.read(start), prereg, start)
        elif case == "cpu-denoise":
            folder = RUN / "filter-retained"
            arm = M.read(folder / "receipt.json")["arms"]["s16-bare"]
            info = arm["frames"][0]["filter_runs"][0]
            oidn_gate(info, folder / "s16-bare" / info["log"])
            log = fixture / "oidn.log"
            log.write_text("  Device : CPU\n    Type : CPU\n"
                           f'  device=CPU, version={info["device"]["version"]}, msec=0\n')
            receipt = fixture / "oidn.json"
            M.write(receipt, info | {"device": device_readback(log.read_text())})
            gate, args = oidn_gate, (M.read(receipt), log)
        elif case == "verdict-unpinned":
            doc = M.read(PREREG)
            records = {path: M.read(RUN / path) for path in METRICS}
            roster = windows()
            verdicts = M.read(VERDICTS)["hypotheses"]
            verify_verdicts(doc, verdicts, records, roster)
            verdicts["H1"]["metrics"]["event"][0]["sha256"] = None
            receipt = fixture / VERDICTS.name
            M.write(receipt, verdicts)
            gate, args = verify_verdicts, (doc, M.read(receipt), records, roster)
        else:
            raise ValueError(f"unknown control {case}")

        try:
            gate(*args)
        except M.Hold as exc:
            print(exc.code)
            return 1
    print(f"HOLD_CONTROL {case} was accepted", file=sys.stderr)
    return 3


if __name__ == "__main__":
    case = sys.argv[1]
    try:
        if case != "positive":
            raise SystemExit(check_negative(case))
        check()
    except (M.Hold, OSError, ValueError, TypeError, KeyError) as exc:
        if case != "positive":
            print(f"HOLD_CONTROL {case}: {exc}", file=sys.stderr)
            raise SystemExit(3)
        print(exc.code if isinstance(exc, M.Hold) else "HOLD_EVIDENCE")
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
    print("PASS_A5C_DIAGNOSIS")
