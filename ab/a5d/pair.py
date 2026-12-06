# SPDX-License-Identifier: AGPL-3.0-only
"""Stage a single neutral pair and bind the accepted offline REA quick receipt."""
import os
from pathlib import Path
import secrets
import site
import stat
import subprocess
from tempfile import TemporaryDirectory
import time

from evidence import M, R, RUN, prior
from reference import HERE
from blind import CROP, LABELS, LAUNCHER, REA_COMMIT, quick_result, rea_source, review_media, stage_media

BLIND = HERE / "blind"
PAIR = BLIND / "pair-1"
PRIVATE = RUN / "private"
KEY = PRIVATE / "pair-key.json"
QUESTIONS = HERE / "questions.json"
QUICK = RUN / "rea" / "pair-1.receipt.json"
BINDING = RUN / "blind-receipt.json"


def audit_labels(entries):
    relative = str(KEY.relative_to(R.REPO))
    prefix = str(PAIR.relative_to(R.REPO))
    eligible = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--",
         str(BLIND.relative_to(R.REPO)), relative], cwd=R.REPO).decode().split("\0")
    allowed = {f"{prefix}/{name}" for name in LABELS}
    ignored = subprocess.run(["git", "check-ignore", "-q", "--", relative], cwd=R.REPO, check=False)
    M.require(set(entries) == set(LABELS) and set(eligible) - {""} <= allowed
              and ignored.returncode == 0 and not BLIND.is_symlink() and not PAIR.is_symlink()
              and not PRIVATE.is_symlink() and {path.name for path in BLIND.iterdir()} == {PAIR.name},
              "HOLD_LABEL_EXPOSED", "neutral paths or private key eligibility")


def winners(winner, arms):
    M.require(winner in arms and winner != "48", "HOLD_SCREEN", "no eligible OIDN arm")
    return [winner, "48"]


def stage(winner, arms, shot, frames):
    selection = winners(winner, arms)
    BLIND.mkdir(exist_ok=True, mode=0o700)
    if not PRIVATE.exists():
        M.require(not PAIR.exists(), "HOLD_LABEL_EXPOSED", "unsealed media")
        with TemporaryDirectory(prefix="stage-", dir=RUN) as temp:
            scratch = Path(temp)
            sealed = scratch / "sealed"
            pending = sealed / PAIR.name
            pending.mkdir(mode=0o700, parents=True)
            sealed.chmod(0o700)
            secrets.SystemRandom().shuffle(selection)
            items = {}
            for name, arm in zip(LABELS, selection, strict=True):
                operand = arms[arm]
                source = operand["folder"] / "take.mp4"
                target = pending / name
                stage_media(source, target, frames[0] - 1, shot["fps"], scratch)
                media_hash = review_media(target, operand["record"], shot, frames, scratch)
                items[name] = {"arm": arm, "input_sha256": M.digest(source), "media_sha256": media_hash}
            prior.atomic_once(sealed / KEY.name, {
                "schema": "vp3d.a5d-blind-key/v1", "nonce": secrets.token_hex(32), "mapping": items,
            }, 0o600)
            sealed.rename(PRIVATE)
    if not PAIR.exists():
        (PRIVATE / PAIR.name).rename(PAIR)


def verify_pair(winner, arms, shot, frames):
    M.require(PAIR.is_dir() and not PAIR.is_symlink() and not BLIND.is_symlink(),
              "HOLD_LABEL_EXPOSED", "invalid neutral pair directory")
    audit_labels(path.name for path in PAIR.iterdir())
    M.require(KEY.is_file() and not KEY.is_symlink()
              and stat.S_IMODE(KEY.stat().st_mode) == 0o600, "HOLD_LABEL_EXPOSED", "key permissions")
    key = M.read(KEY)
    roster = key["mapping"]
    M.require(key["schema"] == "vp3d.a5d-blind-key/v1" and len(key["nonce"]) == 64
              and set(roster) == set(LABELS) and sorted(row["arm"] for row in roster.values()) ==
              sorted(winners(winner, arms)), "HOLD_PAIR", "sealed source mapping")
    hashes = []
    with TemporaryDirectory(prefix="pair-audit-", dir=RUN) as temp:
        for name in LABELS:
            item = roster[name]
            operand = arms[item["arm"]]
            digest = review_media(PAIR / name, operand["record"], shot, frames, Path(temp))
            M.require(digest == item["media_sha256"] and item["input_sha256"] ==
                      operand["record"]["files"]["take.mp4"], "HOLD_PAIR", "staged media identity")
            hashes.append(digest)
    M.require(len(set(hashes)) == 2, "HOLD_PAIR", "two distinct clip identities")
    return hashes


def question(frames):
    M.require(M.read(QUESTIONS) == {"schema": "rea.review.pair.questions.v1", "questions": [{
        "id": "readability", "kind": "visible_difference", "excerpt": [frames[0], frames[-1]],
        "crop": CROP, "speed": [1, 1], "text": "Which clip makes the movement easier to read?",
    }]}, "HOLD_LABEL_EXPOSED", "neutral question and matching acquisition")
    return M.digest(QUESTIONS)


def binding(hashes, frames):
    result = quick_result(QUICK, hashes, frames)
    row, = result["results"]
    M.require(row["id"] == "readability" and row["kind"] == "visible_difference",
              "HOLD_REA", "REA evaluated the neutral question")
    return {
        "commit": REA_COMMIT, "launcher_sha256": rea_source(), "question_sha256": question(frames),
        "receipt_sha256": M.digest(QUICK), "input_sha256": hashes, "key_sha256": M.digest(KEY),
        "request_sha256": result["receipt"]["request"]["sha256"], "quick_rc": result["rc"],
        "quick_verdict": result["verdict"], "quick_result": row["verdict"], "quick_reason": row["reason"],
        "release": ["PENDING_REA_FULL", "PENDING_OPERATOR_BLIND"],
    }


def run_quick(hashes, frames):
    rea_source()
    question(frames)
    if not QUICK.exists():
        QUICK.parent.mkdir(mode=0o700, exist_ok=True)
        M.require(R.host.available() >= 20 << 30 and os.sched_getaffinity(0) == set(range(16)),
                  "HOLD_ADMISSION", "REA offline memory admission and CPU affinity")
        R.launch.studio_media_scope()
        shim = ('exec unshare --user --map-root-user --net --pid --fork --mount-proc --kill-child -- '
                'env AF_PROC_BACKEND=pidns AF_PROC_PIDNS_PROC=/proc/1/fd/9 "$@" 9</proc')
        argv = ["/bin/bash", "-c", shim, "rea-quick", str(LAUNCHER), "review",
                "--media", str(PAIR / LABELS[0]), "--compare-to", str(PAIR / LABELS[1]),
                "--frames", f"{frames[0]}-{frames[-1]}", "--crop", ",".join(map(str, CROP)),
                "--speed", "1/1", "--audio", "on", "--questions", str(QUESTIONS),
                "--level", "quick", "--out", str(QUICK)]
        with TemporaryDirectory(prefix="rea-", dir=RUN) as temp:
            env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "TMPDIR": temp, "REA_VISDIFF_LIVE": "0",
                   "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1",
                   "PYTHONPATH": site.getusersitepackages()}
            log = QUICK.parent / f"quick-{time.time_ns()}.log"
            with log.open("xb") as stream:
                proc = subprocess.run(argv, cwd=temp, env=env, stdin=subprocess.DEVNULL, stdout=stream,
                                      stderr=subprocess.STDOUT, timeout=300, check=False)
            M.require(proc.returncode == 3 and QUICK.is_file(), "HOLD_REA_UNAVAILABLE",
                      f"offline REA exit {proc.returncode}, see {log.name}")
    return binding(hashes, frames)
