"""Check the observed loss counters against fixture inputs and actual artifacts."""

from contextlib import contextmanager
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
from typing import NamedTuple

import numpy as np

from eval.p2_loss.fixtures import HEIGHT, WIDTH, rgb
from visioncore.decode import png

_COORDS = ("x", "y", "w", "h")
_CROP_NAME = re.compile(r"crop_(?:0|[1-9][0-9]*)\.png")
_PNG_END = b"\x00\x00\x00\x00IEND\xaeB\x60\x82"
_DIR_FLAGS = (
    os.O_RDONLY
    | os.O_DIRECTORY
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_CLOEXEC", 0)
)
_FILE_FLAGS = (
    os.O_RDONLY
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_CLOEXEC", 0)
)
_PATH_FLAGS = (
    os.O_PATH
    | getattr(os, "O_NOFOLLOW", 0)
    | getattr(os, "O_CLOEXEC", 0)
)


class FileSnapshot(NamedTuple):
    dev: int
    ino: int
    mode: int
    nlink: int
    size: int
    mtime_ns: int
    ctime_ns: int
    sha256: str
    data: bytes

    def metadata(self):
        return (
            self.dev,
            self.ino,
            self.mode,
            self.nlink,
            self.size,
            self.mtime_ns,
            self.ctime_ns,
            self.sha256,
        )


class TreeSnapshot(NamedTuple):
    root_id: tuple[int, int, int, int, int]
    dirs: dict[str, tuple[int, int, int, int, int]]
    files: dict[str, FileSnapshot]
    other: dict[str, tuple[int, int, int]]

    def signature(self):
        return (
            self.root_id,
            self.dirs,
            {rel: snap.metadata() for rel, snap in self.files.items()},
            self.other,
        )


class PriorCrop(NamedTuple):
    fd: int
    dev: int
    ino: int
    mode: int
    mtime_ns: int
    ctime_ns: int
    sha256: str


def is_canonical_crop(name):
    return "/" not in name and bool(_CROP_NAME.fullmatch(name))


def _boxes(items):
    return [tuple(item[k] for k in _COORDS) for item in items]


def _check_subset(label, actual, expected):
    if (any(type(n) is not int for box in actual for n in box)
            or len(actual) != len(set(actual)) or not set(actual).issubset(expected)):
        raise ValueError(f"{label}: emitted boxes disagree with exact fixture geometry")


def _region_boxes(fixture):
    # Dirty-region replies use 16-pixel tiles. The synthetic controls start on tile boundaries.
    return {(x, y, ((w + 15) // 16) * 16, ((h + 15) // 16) * 16)
            for x, y, w, h in fixture.regions}


def _read_fd(fd):
    chunks = []
    while True:
        chunk = os.read(fd, 65536)
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)


def _decode_png_bytes(label, data, width, height):
    if not data.endswith(_PNG_END):
        raise ValueError(f"{label}: incomplete PNG")
    image = png(data)
    if image.shape != (height, width, 3):
        raise ValueError(f"{label}: unexpected PNG dimensions")
    return image


def _png(path, width, height):
    parent_fd = os.open(os.fspath(path.parent), _DIR_FLAGS)
    try:
        try:
            st = os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
        except FileNotFoundError as exc:
            raise ValueError(f"{path.name}: expected regular PNG file") from exc
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
            raise ValueError(f"{path.name}: expected regular PNG file")
        file_fd = os.open(path.name, _FILE_FLAGS, dir_fd=parent_fd)
        try:
            fst = os.fstat(file_fd)
            if (not stat.S_ISREG(fst.st_mode)
                    or (fst.st_dev, fst.st_ino, fst.st_mode, fst.st_nlink)
                    != (st.st_dev, st.st_ino, st.st_mode, 1)):
                raise ValueError(f"{path.name}: expected regular PNG file")
            data = _read_fd(file_fd)
            after = os.fstat(file_fd)
            if ((after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_nlink)
                    != (len(data), fst.st_mtime_ns, fst.st_ctime_ns, 1)):
                raise ValueError(f"{path.name}: PNG mutated during verification")
        finally:
            os.close(file_fd)
        image = _decode_png_bytes(path.name, data, width, height)
        post = os.stat(path.name, dir_fd=parent_fd, follow_symlinks=False)
        if ((post.st_dev, post.st_ino, post.st_mode, post.st_nlink, post.st_mtime_ns, post.st_ctime_ns)
                != (fst.st_dev, fst.st_ino, fst.st_mode, 1, fst.st_mtime_ns, fst.st_ctime_ns)):
            raise ValueError(f"{path.name}: PNG changed during verification")
        return image
    finally:
        os.close(parent_fd)


def snapshot_tree(root):
    root_fd = os.open(os.fspath(root), _DIR_FLAGS)
    root_st = os.fstat(root_fd)
    if not stat.S_ISDIR(root_st.st_mode):
        os.close(root_fd)
        raise ValueError(f"{root}: expected directory")
    root_id = (
        root_st.st_dev,
        root_st.st_ino,
        root_st.st_mode,
        root_st.st_mtime_ns,
        root_st.st_ctime_ns,
    )
    dirs, files, other = {}, {}, {}
    stack = [("", root_fd)]
    try:
        while stack:
            prefix, dir_fd = stack.pop()
            try:
                with os.scandir(dir_fd) as entries:
                    for entry in sorted(entries, key=lambda item: item.name):
                        rel = f"{prefix}/{entry.name}" if prefix else entry.name
                        try:
                            st = os.stat(entry.name, dir_fd=dir_fd, follow_symlinks=False)
                        except FileNotFoundError as exc:
                            raise ValueError(f"{rel}: vanished during directory snapshot") from exc
                        if stat.S_ISDIR(st.st_mode):
                            child_fd = os.open(entry.name, _DIR_FLAGS, dir_fd=dir_fd)
                            try:
                                cst = os.fstat(child_fd)
                                if (not stat.S_ISDIR(cst.st_mode)
                                        or (cst.st_dev, cst.st_ino) != (st.st_dev, st.st_ino)):
                                    raise ValueError(f"{rel}: directory identity changed during snapshot")
                                dirs[rel] = (
                                    cst.st_dev,
                                    cst.st_ino,
                                    cst.st_mode,
                                    cst.st_mtime_ns,
                                    cst.st_ctime_ns,
                                )
                            except BaseException:
                                os.close(child_fd)
                                raise
                            stack.append((rel, child_fd))
                        elif stat.S_ISREG(st.st_mode):
                            file_fd = os.open(entry.name, _FILE_FLAGS, dir_fd=dir_fd)
                            try:
                                fst = os.fstat(file_fd)
                                if (not stat.S_ISREG(fst.st_mode)
                                        or (fst.st_dev, fst.st_ino, fst.st_mode)
                                        != (st.st_dev, st.st_ino, st.st_mode)):
                                    raise ValueError(f"{rel}: file identity changed during snapshot")
                                data = _read_fd(file_fd)
                                fst_after = os.fstat(file_fd)
                                if ((fst_after.st_size, fst_after.st_mtime_ns, fst_after.st_ctime_ns, fst_after.st_nlink)
                                        != (len(data), fst.st_mtime_ns, fst.st_ctime_ns, fst.st_nlink)):
                                    raise ValueError(f"{rel}: file mutated during snapshot read")
                            finally:
                                os.close(file_fd)
                            files[rel] = FileSnapshot(
                                fst.st_dev,
                                fst.st_ino,
                                fst.st_mode,
                                fst.st_nlink,
                                fst.st_size,
                                fst.st_mtime_ns,
                                fst.st_ctime_ns,
                                sha256(data).hexdigest(),
                                data,
                            )
                        else:
                            other[rel] = (st.st_dev, st.st_ino, st.st_mode)
            finally:
                os.close(dir_fd)
    except BaseException:
        for _, pending_fd in stack:
            os.close(pending_fd)
        raise
    return TreeSnapshot(root_id, dirs, files, other)


@contextmanager
def open_prior_crops(root):
    snap = snapshot_tree(root)
    prior_crops, prior_fds = {}, {}
    dir_fd = os.open(os.fspath(root), _DIR_FLAGS)
    try:
        dir_st = os.fstat(dir_fd)
        if (dir_st.st_dev, dir_st.st_ino) != snap.root_id[:2]:
            raise ValueError(f"{root}: crop directory replaced before describe")
        for name, file_snap in sorted(snap.files.items()):
            if not is_canonical_crop(name):
                continue
            fd = os.open(name, _PATH_FLAGS, dir_fd=dir_fd)
            st = os.fstat(fd)
            if (not stat.S_ISREG(st.st_mode)
                    or (st.st_dev, st.st_ino, st.st_mode, st.st_mtime_ns, st.st_ctime_ns)
                    != (file_snap.dev, file_snap.ino, file_snap.mode, file_snap.mtime_ns, file_snap.ctime_ns)
                    or st.st_nlink != 1):
                os.close(fd)
                raise ValueError(f"{name}: prior crop mutated or hard-linked before describe")
            prior_crops[name] = file_snap.sha256
            prior_fds[name] = PriorCrop(
                fd,
                st.st_dev,
                st.st_ino,
                st.st_mode,
                st.st_mtime_ns,
                st.st_ctime_ns,
                file_snap.sha256,
            )
    except BaseException:
        os.close(dir_fd)
        for record in prior_fds.values():
            os.close(record.fd)
        raise
    os.close(dir_fd)
    try:
        yield prior_crops, prior_fds
    finally:
        for record in prior_fds.values():
            os.close(record.fd)


def crop_inventory(root):
    snap = snapshot_tree(root)
    return {
        name: entry.sha256
        for name, entry in snap.files.items()
        if is_canonical_crop(name)
    }


def unexpected_in_snapshot(snap, allowed_files):
    allowed_dirs = {
        parent.as_posix()
        for rel in allowed_files
        for parent in Path(rel).parents
        if parent.as_posix() != "."
    }
    unexpected_dirs = {rel for rel in snap.dirs if rel not in allowed_dirs}
    unexpected = set(unexpected_dirs)
    for rel in (*snap.files, *snap.other):
        if any(parent.as_posix() in unexpected_dirs for parent in Path(rel).parents):
            continue
        if rel not in allowed_files or rel in snap.other:
            unexpected.add(rel)
    return sorted(unexpected)


def _check_prior_fds(label, snap, names, stale, prior_crops, prior_fds):
    if set(prior_fds) != set(prior_crops):
        raise ValueError(f"{label}: prior crop descriptor set disagrees with prior inventory")
    for name, record in sorted(prior_fds.items()):
        post = os.fstat(record.fd)
        if name not in snap.files:
            if post.st_nlink != 0:
                raise ValueError(
                    f"{label}: stale crop {name} still linked (st_nlink={post.st_nlink})"
                )
        elif name in stale:
            current = snap.files[name]
            if ((current.dev, current.ino, current.mode, current.mtime_ns, current.ctime_ns)
                    != (record.dev, record.ino, record.mode, record.mtime_ns, record.ctime_ns)
                    or current.nlink != 1 or post.st_nlink != 1):
                raise ValueError(f"{label}: stale crop {name} metadata or link count changed")
        elif name in names:
            current = snap.files[name]
            expected_nlink = 1 if (current.dev, current.ino) == (record.dev, record.ino) else 0
            if post.st_nlink != expected_nlink or current.nlink != 1:
                raise ValueError(
                    f"{label}: replaced crop {name} still linked (st_nlink={post.st_nlink})"
                )


def check_artifacts(fixture, result, root, marks_out, prior_crops, *,
                    foreign_names=frozenset(), prior_fds=None):
    root = Path(root)
    source = rgb(fixture.frame)
    first = snapshot_tree(root) if fixture.previous is not None else None
    if fixture.measure_marks:
        if result["marks_png"] != str(marks_out):
            raise ValueError(f"{fixture.name}: wrong marks PNG path")
        marks_path = Path(marks_out)
        if first is not None and marks_path.is_relative_to(root):
            marks_rel = marks_path.relative_to(root).as_posix()
            marks_snap = first.files.get(marks_rel)
            if marks_snap is None or marks_snap.nlink != 1:
                raise ValueError(f"{marks_path.name}: expected regular PNG file")
            image = _decode_png_bytes(marks_path.name, marks_snap.data, WIDTH, HEIGHT)
        else:
            image = _png(marks_path, WIDTH, HEIGHT)
        # Each mark has the full lower outline and a badge. Everything outside
        # the emitted boxes must still be the source image.
        outside = np.ones((HEIGHT, WIDTH), dtype=bool)
        for x, y, w, h in _boxes(result["marks"]):
            if not (0 <= x < x + w <= WIDTH and 0 <= y < y + h <= HEIGHT):
                raise ValueError(f"{fixture.name}: out-of-bounds marks PNG box")
            outside[y:y+h, x:x+w] = False
            yellow = np.array([255, 255, 0], dtype=np.uint8)
            white = np.all(image[y:y+7, x:x+w] == 255, axis=2)
            if (not white.any() or not np.all(image[y+h-2, x+1:x+w-1] == yellow)
                    or not np.all(image[y+7:y+h-1, (x+1, x+w-2)] == yellow)):
                raise ValueError(f"{fixture.name}: missing outline or badge in marks PNG")
        if not np.array_equal(image[outside], source[outside]):
            raise ValueError(f"{fixture.name}: marks PNG changed pixels outside emitted boxes")

    if fixture.previous is None:
        return None
    crops = _boxes(result["crops"])
    paths = [root / f"crop_{index}.png" for index in range(len(crops))]
    if result["crop_dir"] != str(root) or result["crop_pngs"] != list(map(str, paths)):
        raise ValueError(f"{fixture.name}: wrong crop PNG paths")
    for path, (x, y, w, h) in zip(paths, crops, strict=True):
        if not (0 <= x < x + w <= WIDTH and 0 <= y < y + h <= HEIGHT):
            raise ValueError(f"{fixture.name}: out-of-bounds crop PNG box")
        crop_snap = first.files.get(path.name)
        if crop_snap is None:
            raise ValueError(f"{path.name}: expected regular PNG file")
        if crop_snap.nlink != 1:
            raise ValueError(f"{fixture.name}: crop {path.name} has unexpected link count {crop_snap.nlink}")
        if not np.array_equal(_decode_png_bytes(path.name, crop_snap.data, w, h), source[y:y+h, x:x+w]):
            raise ValueError(f"{fixture.name}: crop PNG pixels disagree with fixture")
    inventory = {name: entry.sha256 for name, entry in first.files.items() if is_canonical_crop(name)}
    names = {path.name for path in paths}
    stale = inventory.keys() - names
    if not names <= inventory.keys() or any(inventory[name] != prior_crops.get(name) for name in stale):
        raise ValueError(f"{fixture.name}: crop directory contains unexpected artifacts")
    for name in stale:
        if first.files[name].nlink != 1:
            raise ValueError(f"{fixture.name}: stale crop {name} has unexpected link count {first.files[name].nlink}")
    allowed = set(inventory) | set(foreign_names)
    if marks_out is not None:
        marks_path = Path(marks_out)
        if marks_path.is_relative_to(root):
            allowed.add(marks_path.relative_to(root).as_posix())
    litter = unexpected_in_snapshot(first, allowed)
    if litter:
        raise ValueError(f"{fixture.name}: unexpected crop artifacts: {litter}")
    if prior_fds is not None:
        _check_prior_fds(fixture.name, first, names, stale, prior_crops, prior_fds)
    second = snapshot_tree(root)
    if second.signature() != first.signature():
        raise ValueError(f"{fixture.name}: crop directory changed during verification")
    if prior_fds is not None:
        _check_prior_fds(fixture.name, second, names, stale, prior_crops, prior_fds)
    return len(stale), len(inventory)


def _escaped(word):
    # Fixture words are NFC with no internal whitespace or backslashes.
    return word.replace("|", r"\|").encode("utf-8")


def _valid_prefix(raw, emitted):
    for limit in (emitted, emitted + 1):
        # A partial multibyte character or escape at the cap emits fewer bytes.
        # The returned prefix can never end with a space or an escape marker.
        prefix = raw[:limit].decode("utf-8", errors="ignore").rstrip().removesuffix("\\")
        if len(prefix.encode("utf-8")) == emitted:
            return prefix
    raise ValueError("OCR bytes do not end at a valid fixture boundary")


def _verify_ocr(fixture, result, tally):
    ocr = fixture.ocr
    scanned = tally("ocr_tsv_rows", ocr.rows)
    words = [_escaped(word) for row, word in ocr.words if row <= scanned]
    tally("ocr_tsv_words", len(ocr.words), len(words))
    token_bytes = tally("ocr_token_bytes", sum(map(len, words)))
    if len(words) == 1:
        _valid_prefix(words[0], token_bytes)
    joined = b" ".join(words)
    size = tally("ocr_mark_bytes", len(joined))
    mark, = result["marks"]
    n_lines = tally("ocr_fallback_lines", ocr.bands, len(mark["lines"]))
    if (mark["ocr_text"] != (_valid_prefix(joined, size) or None)
            or mark["n_lines"] != n_lines
            or (words and mark.get("missing_reason") is not None)):
        raise ValueError(f"{fixture.name}: wrong OCR evidence in reply")


def verify_fixture(fixture, result, observed, route, artifacts=None):
    """Use observations for the ratios and fixture inputs for independent checks."""
    label = f"{route}/{fixture.name}"
    if (result["schema"] != "ve.cu_describe/v1" or (result["width"], result["height"]) != (WIDTH, HEIGHT)
            or result["frame_sha256"] != sha256(fixture.frame.read_bytes()).hexdigest()):
        raise ValueError(f"{label}: wrong describe schema, dimensions or frame digest")
    counts = observed["counts"]
    losses = {}

    def tally(stage, eligible, emitted=None):
        counter = counts.get(stage, {})
        if set(counter) != {"eligible", "emitted", "dropped"} or any(
                type(n) is not int or n < 0 for n in counter.values()):
            raise ValueError(f"{label}/{stage}: missing or invalid sidecar counts")
        pre, post, lost = (counter[k] for k in ("eligible", "emitted", "dropped"))
        if pre != eligible or lost + post != pre:
            raise ValueError(f"{label}/{stage}: sidecar counts disagree with fixture inputs")
        if emitted is not None and post != emitted:
            raise ValueError(f"{label}/{stage}: expected {post} emitted boxes or words, got {emitted}")
        losses[stage] = (lost, pre)
        return post

    if fixture.measure_marks:
        marks = _boxes(result["marks"])
        tally("marks", len(fixture.marks), len(marks))
        _check_subset(label + "/marks", marks, {(x-1, y-1, w+2, h+2) for x, y, w, h in fixture.marks})
    if fixture.previous is not None:
        regions, crops = _boxes(result["changed_regions"]), _boxes(result["crops"])
        tally("changed_regions", len(fixture.regions), len(regions))
        tally("crops", len(regions), len(crops))
        _check_subset(label + "/changed_regions", regions, _region_boxes(fixture))
        _check_subset(label + "/crops", crops, set(regions))
        if result["changed"] is not bool(regions):
            raise ValueError(f"{label}: inconsistent change flag")
    elif result["changed"] is not None or result["changed_regions"] or result["crops"]:
        raise ValueError(f"{label}: unexpected diff evidence")
    if fixture.ocr:
        _verify_ocr(fixture, result, tally)
    if set(counts) != losses.keys():
        raise ValueError(f"{label}: counters for unmeasured stages")
    capped = observed["capped_describe"]
    if type(capped) is not int or capped != int(any(lost for lost, _ in losses.values())):
        raise ValueError(f"{label}: wrong capped-describe count")
    losses["capped_describe"] = (capped, 1)
    if artifacts is not None:
        stale = observed.get("stale_crop_files")
        if type(stale) is not int or stale != artifacts[0]:
            raise ValueError(f"{label}: stale-crop count disagrees with crop directory")
        losses["stale_crop_files"] = (stale, artifacts[1])
    return losses
