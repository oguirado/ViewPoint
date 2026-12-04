"""Hosted computer use for the qualified Notepad desk."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import stat
import sys
import tempfile
import time

from .deps_lock import resolve_locked_component


class DeskComputerUseRefused(ValueError):
    def __init__(self, code, reason):
        super().__init__(reason)
        self.code = code


def _private_directory(path):
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("Noncanonical directory.")
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError("Nonprivate directory.")
    return path


def _persistent_directory(fd):
    info = os.fstat(fd)
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError("Nonprivate directory descriptor.")
    with open(f"/proc/self/fdinfo/{fd}", "rb") as descriptor:
        match = re.search(rb"^mnt_id:\s*([0-9]+)$", descriptor.read(4096), re.MULTILINE)
    if match is None:
        raise ValueError("Unknown evidence mount.")
    prefix = match[1] + b" "
    with open("/proc/self/mountinfo", "rb") as mounts:
        for line in iter(lambda: mounts.readline(65537), b""):
            if not line.endswith(b"\n"):
                break
            if line.startswith(prefix):
                _, separator, details = line.partition(b" - ")
                filesystem = details.partition(b" ")[0]
                if separator and filesystem not in {b"tmpfs", b"ramfs", b"devtmpfs", b"hugetlbfs"}:
                    return
                break
    raise ValueError("Unverified persistent evidence mount.")


def evidence_directory(path):
    try:
        if any(path.is_relative_to(root) for root in ("/tmp", "/var/tmp", "/dev/shm", "/run")):
            raise ValueError("Volatile evidence directory.")
        _private_directory(path)
        directory = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            _persistent_directory(directory)
        finally:
            os.close(directory)
        return path
    except (OSError, ValueError, RuntimeError):
        raise DeskComputerUseRefused("CU_VM_PREFLIGHT_UNVERIFIED",
                                     "Use a canonical owner-only evidence directory outside temporary storage.") from None


def launcher_directory(path):
    try:
        _private_directory(path)
        if os.statvfs(path).f_flag & os.ST_NOEXEC:
            raise ValueError("Launcher mount is noexec.")
        return path
    except (OSError, ValueError, RuntimeError):
        raise DeskComputerUseRefused("CU_VM_PREFLIGHT_UNVERIFIED",
                                     "Use an executable, canonical owner-only XDG runtime directory.") from None


def planner_identity(path, *, expected=None):
    try:
        if not path.is_absolute() or path.resolve(strict=True) != path:
            raise ValueError("Noncanonical planner path.")
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid not in (0, os.getuid())
                or info.st_mode & 0o022 or not os.access(path, os.X_OK)
                or os.statvfs(path).f_flag & os.ST_NOEXEC):
            raise ValueError("Untrusted planner executable.")
        chain = [[info.st_dev, info.st_ino, info.st_mode]]
        for parent in path.parents:
            info = parent.lstat()
            if (not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o022
                    or (expected is None and info.st_uid not in (0, os.getuid()))):
                raise ValueError("Untrusted planner directory.")
            chain.append([info.st_dev, info.st_ino, info.st_mode])
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as executable:
            info = os.fstat(executable.fileno())
            if [info.st_dev, info.st_ino, info.st_mode] != chain[0] or info.st_uid not in (0, os.getuid()):
                raise ValueError("Planner executable changed during verification.")
            identity = {"paths": chain, "sha256": hashlib.file_digest(executable, "sha256").hexdigest()}
        # A private systemd mount namespace can map root ownership to nobody.
        # Compare the exact protected chain that the host preflight approved.
        if expected is not None and identity != expected:
            raise ValueError("Planner identity changed after preflight.")
        return identity
    except (OSError, ValueError, RuntimeError):
        raise DeskComputerUseRefused("CU_VM_PREFLIGHT_UNVERIFIED",
                                     "Muse must be an absolute executable in an owner-controlled path.") from None


def goal_word(goal):
    match = re.fullmatch(r"(?i:write (?:the word )?)([A-Za-z]{1,32})"
                         r"(?i: in (?:the )?editor and save)[.!]?", goal) if isinstance(goal, str) else None
    if not match:
        raise DeskComputerUseRefused("CU_VM_GOAL_UNSUPPORTED", "Use a single-word Notepad save goal.")
    return match[1]


@dataclass(frozen=True)
class Notepad:
    frame_sha256: str
    toolbar_visible: bool
    filename: str
    body: str
    saved: bool
    document_sha256: str | None = None


def vision_frame(frame, pixels, word, document, ocr_binary):
    import numpy as np
    from PIL import Image, ImageOps
    from vadapt.cu_describe import describe
    from vadapt.cu_ocr import run_full_frame_tsv

    if (frame.get("format") != "rgb24" or (frame.get("width"), frame.get("height")) != (1280, 900)
            or len(pixels) != 1280 * 900 * 3):
        raise DeskComputerUseRefused("CU_VM_FRAME_UNVERIFIED", "The frame layout differs from the qualified desk.")
    rgb = np.frombuffer(pixels, dtype=np.uint8).reshape((900, 1280, 3))
    description = describe(rgb)
    digest = description["frame_sha256"]
    if (description.get("schema") != "ve.cu_describe/v1" or digest != frame.get("sha256")
            or (description["width"], description["height"]) != (1280, 900)):
        raise DeskComputerUseRefused("CU_VM_FRAME_UNVERIFIED", "Vision did not describe the verified desk pixels.")

    def words(region):
        evidence = run_full_frame_tsv(region, binary=ocr_binary)
        if evidence.get("ocr_ok") is not True:
            raise DeskComputerUseRefused("CU_VM_OCR_UNAVAILABLE", "Vision OCR could not read the desk pixels.")
        return " ".join(item["text"] for item in evidence["words"]).upper()

    def enlarge(region):
        return np.repeat(np.repeat(region, 3, axis=0), 3, axis=1)

    # Crop the qualified toolbar around its button labels to exclude most of
    # the keyboard focus outline. Both renderings require all three labels.
    toolbar_pixels = enlarge(rgb[4:29, 1000:])
    labels = {"OPEN", "SAVE", "NEW"}
    toolbar_visible = labels <= set(re.findall(r"[A-Z]+", words(toolbar_pixels)))
    if not toolbar_visible:
        gray = ImageOps.autocontrast(Image.fromarray(toolbar_pixels).convert("L"))
        contrast = np.asarray(gray.point(lambda level: 255 if level > 150 else 0).convert("RGB"))
        toolbar_visible = labels <= set(re.findall(r"[A-Z]+", words(contrast)))
    # The focused entry's caret can appear as a separate pipe or backslash.
    filename = re.sub(r"[\s|\\]+", "", words(enlarge(rgb[4:29, :180])))
    body = words(enlarge(rgb[35:65, :512])).strip(" |\\{}[]")
    filename_state = {"NOTE.TXT": "note", "FILENAME": "empty", "": "empty"}.get(filename, "other")
    body_state = {word.upper(): "goal", "": "empty"}.get(body, "other")
    saved = isinstance(document, str) and document == word
    return Notepad(digest, toolbar_visible, filename_state, body_state, saved,
                   hashlib.sha256(document.encode("utf-8")).hexdigest() if saved else None)


def choices(view, last, tabs):
    """Only expose effects with a supported transition on the observed desk."""
    if not view.toolbar_visible:
        return ()
    if view.body == "empty":
        if last == "focus":
            return ("select_filename",)
        if last == "select_filename":
            return ("filename",)
    if view.filename != "note":
        return ()
    if view.body == "empty" and last in {"filename", "tab"}:
        return ("tab",) if tabs < 4 else ("type",)
    if view.body == "goal":
        if view.saved and last == "save":
            return ("done",)
        if last == "type" and not view.saved:
            return ("save",)
    return ()


def drive(word, observe, act, decide, record):
    """Return the fresh final frame after the planner selects a verified terminal."""
    labels = {
        "select_filename": "Press Control+A in the initial filename entry. The desk is fresh and the recognized editor is empty.",
        "filename": "Set the selected filename field to note.txt.",
        "tab": "Advance keyboard focus one widget toward the editor.",
        "type": "Type the requested word into the empty Document editor reached by the four acknowledged Tab deliveries.",
        "save": "Save the visually confirmed document with Control+S.",
        "done": "Finish because the visible text and saved file match the goal.",
        "wait": "Inspect one more frame if a specific repaint is still pending.",
    }
    actions = {"focus": {"op": "focus"}, "select_filename": {"op": "input", "keys": ["ctrl", "a"]},
               "filename": {"op": "input", "text": "note.txt"},
               "tab": {"op": "input", "keys": ["Tab"]}, "type": {"op": "input", "text": word},
               "save": {"op": "input", "keys": ["ctrl", "s"]}}
    last, tabs, waited = None, 0, False
    for step in range(24):
        view, pixels = observe(step)
        record("perception", step=step, **vars(view))
        allowed = choices(view, last, tabs)
        if not view.toolbar_visible or (last is not None and not allowed):
            time.sleep(0.25)
            continue
        if last is None:
            # The public focus call checks the desk surface before keyboard planning.
            selected = "focus"
            record("bootstrap", step=step, action=selected, frame_sha256=view.frame_sha256)
        else:
            available = allowed if waited or allowed[0] in {"type", "save", "done"} else (*allowed, "wait")
            options = [{"id": option, "label": labels[option]} for option in available]
            intent = {"goal": f"Write the word {word} in the editor and save",
                      "filename": view.filename, "editor": view.body, "saved": view.saved,
                      "last_delivered": last, "tabs_since_filename": tabs,
                      "keyboard_position_from_delivery": ("filename", "Open", "Save", "New", "Document")[tabs],
                      "desk": "A fresh isolated Notepad desk opened for this goal. The qualified tab order is filename, "
                              "Open, Save, New, Document. Focus verified the Notepad surface. A placeholder need not "
                              "be legible before selecting the initial filename entry.",
                      "decision_rule": "Choose the safe progress option when its described preconditions match "
                                       "the observed state and acknowledged keyboard position. The runner only offers "
                                       "progress options whose preconditions passed. "
                                       "A wait requests one additional observation before the next delivery."}
            selected = decide(json.dumps(intent), options)
            if selected not in available:
                record("decision_refused", step=step, frame_sha256=view.frame_sha256,
                       abstained=selected == "abstain")
                raise DeskComputerUseRefused("CU_VM_PLAN_REFUSED", "Wender abstained or chose an unavailable action.")
            record("decision", step=step, action=selected, frame_sha256=view.frame_sha256)
        if selected == "done":
            return view, pixels
        if selected == "wait":
            waited = True
            time.sleep(0.25)
            continue
        record("intent", step=step, action=selected, frame_sha256=view.frame_sha256)
        proposal = act(step, actions[selected])
        record("delivery", step=step, action=selected, proposal_id=proposal, frame_sha256=view.frame_sha256)
        last = selected
        waited = False
        if selected == "tab":
            tabs += 1
    raise DeskComputerUseRefused("CU_VM_CHECK_UNPROVED", "The bounded loop did not verify a saved document.")


def run_notepad(config, evidence_log, png, observe, act):
    """Load pinned engines, run one hosted cycle, and publish its evidence."""
    word = goal_word(config["goal"])
    planner_path = Path(config["planner"])
    planner_identity(planner_path, expected=config["planner_identity"])
    evidence_directory(png.parent)
    runtime = launcher_directory(Path(config["launcher"]))
    roots = [str(resolve_locked_component(name)) for name in ("vision-engine", "wender-agent")]
    sys.path[:0] = roots
    os.environ["MV_HOSTED"] = "1"
    from visioncore.decode import encode_png
    from wender.learn.model_client import BackendError, MuseBackend
    import numpy as np

    def fsync_row(stream, event, **fields):
        stream.write(json.dumps({"event": event, **fields}, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())

    with (tempfile.TemporaryDirectory(prefix="cu-vm-", dir="/dev/shm") as workspace,
          tempfile.TemporaryDirectory(prefix="cu-vm-launcher-", dir=runtime) as launcher_dir,
          evidence_log.open("x", encoding="utf-8") as evidence):
        # Wender's text-only choice transport keeps screenshots and raw OCR on the owner host.
        launcher = Path(launcher_dir) / "muse"
        launcher.write_text('#!/bin/sh\nexport MUSE_NO_AUTO_UPDATE=1\n'
                            f'exec {shlex.quote(str(planner_path))} "$@" --disable-shell\n', encoding="utf-8")
        launcher.chmod(0o700)
        planner = MuseBackend(workspace, effort="low", timeout=25, executable=launcher)

        def capture(step):
            frame, pixels, document = observe(step)
            return vision_frame(frame, pixels, word, document, os.environ["G02_OCR"]), pixels

        try:
            view, pixels = drive(word, capture, act, planner.choose,
                                 lambda event, **fields: fsync_row(evidence, event, **fields))
        except BackendError:
            raise DeskComputerUseRefused("CU_VM_PLANNER_UNAVAILABLE", "The Wender planner did not return a usable decision.") from None
        if view.document_sha256 is None:
            raise DeskComputerUseRefused("CU_VM_CHECK_UNPROVED", "The saved guest export did not match the goal.")
        encoded = encode_png(np.frombuffer(pixels, dtype=np.uint8).reshape((900, 1280, 3)))
        try:
            directory = os.open(png.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                _persistent_directory(directory)
                fd = os.open(png.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                             0o600, dir_fd=directory)
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(encoded)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.fsync(directory)
                except OSError:
                    os.unlink(png.name, dir_fd=directory)
                    raise
            finally:
                os.close(directory)
        except (OSError, ValueError):
            raise DeskComputerUseRefused("CU_VM_EVIDENCE_REFUSED",
                                         "The verified frame could not be published exclusively.") from None
        final = {"frame_sha256": view.frame_sha256, "png_sha256": hashlib.sha256(encoded).hexdigest(),
                 "document_sha256": view.document_sha256, "png": str(png)}
        fsync_row(evidence, "checked", **final)
        return final
