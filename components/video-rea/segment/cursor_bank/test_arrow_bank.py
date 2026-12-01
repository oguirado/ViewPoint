# SPDX-License-Identifier: AGPL-3.0-only
"""Reopen the frozen arrow bank and check it against the drawing layers.

The class reopens ARROW_BANK.json once in setUpClass(); each test then works on
its own deep copy of that reopened bank. The pixel, coordinate, support, mask
and confusing-pixel oracles re-derive their expected values from the layer data
frozen in the bank with the small rasteriser in this file. They never call the
bank module's own composite, support or mask helpers, so a bank that drifts from
its layers cannot agree with itself and pass. The receipt, verdict and import
oracles use other evidence: git, with replacement refs disabled, for the named
revision and its payload; a throwaway repository for the replacement-ref
contrast; the prior receipt's own Git blob; and the module source for its
imports.

Every git call this file makes for a fixture runs in an environment stripped of
GIT_DIR, the work tree, the index, the object directory, the alternates, the
injected configuration and the caller's home and configuration directory, with
no system or global configuration and no system attributes, so a fixture
repository is created where the helper was called and nowhere the caller's
environment names. The isolation tests put those variables back, deliberately,
and show first what an unisolated add and readback do with them - including a
write into the repository the caller named that survives a failing add - and
then that the helper and the module refuse to follow them.

The controls that show that are handed an environment this file builds rather
than the one this process carries: a clean baseline with only the names a program
needs to start, a disposable home, and GIT_DIR, GIT_INDEX_FILE and
GIT_OBJECT_DIRECTORY naming a separate disposable sentinel repository, with the
one poison the case is about laid over it. A control therefore writes where the
case says and nowhere else, and the sentinel is the evidence: its index, object
store and configuration are the same bytes before and after every arm that is
supposed to leave it alone.

The negative contrasts mutate a candidate bank, rebuild its frame bytes,
refresh its candidate digest and then require a refusal. Refreshing the digest
first is the point: the refusal has to come from the pixels, coordinates,
masks, fixture rules, frame geometry and receipt bindings, not from a stale hash.

The repository state a read-only arm is measured against is taken through git
rather than from a directory listing: its configuration digest is the file
`rev-parse --git-path config` names, which in a linked work tree is the common
directory's file and not one beside HEAD. A read-only arm that wrote that shared
file could therefore not pass as having written nothing, and a harmless value
written inside a disposable repository has to move the same witness.
"""
import atexit
import base64
import contextlib
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve()
SURFACE = HERE.parent
sys.path.insert(0, str(SURFACE))

import arrow_bank  # noqa: E402  (the module under test)

BANK_PATH = SURFACE / "ARROW_BANK.json"
GEOMETRY_SCHEMA = HERE.parents[2] / "contracts" / "loop9" / "loop9_geometry.schema.json"
BANK_REPO_PATH = "components/video-rea/segment/cursor_bank/ARROW_BANK.json"

# The reviewed revision and the tree it points at. Both resolve the same bank
# blob, which is why the object type has to decide between them.
FROZEN_COMMIT = "ea7896488482ef0e41c7f68a30413d025f75d7c7"
FROZEN_TREE = "b07a6c70b9e51d9ca756d5b27d47415f9904c945"
# A real commit in this checkout that does not carry the bank at all, so a
# receipt naming it must be refused on the readback and not on the object type.
BANKLESS_COMMIT = "dcd988466f2bc56e30c85ca66f22b1d7334196cf"
# B33 at e5927ad793 and the complete B32 receipt nested inside it.
PRIOR_RECEIPT_BLOB = "cca767723b1366f0e1d0dabbead5dfa1f236433a"
PRIOR_RECEIPT_SHA256 = "88908642531e4bcecbd0d0f051529687df58aafffcc1a5cd45da9a324e0867b9"
PRIOR_OF_PRIOR_BLOB = "12a383b3894c2c9902017cabe37c427df37cbf2c"
PRIOR_OF_PRIOR_SHA256 = "92f51069ce14d75f1930028112e66834ab76d96020f4df6c649c68faac033c01"
UNIT_ID = "L9_ARROW_ISOLATION_AND_READBACK_B34"

# The variables that decide which repository, work tree, index and object store
# a git call sees. A fixture helper that inherits any of them writes where the
# caller pointed instead of where it was asked to.
GIT_POISON_KEYS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
)
# Every other name a git call takes its repository, configuration or attributes
# from. The list is pinned here rather than taken from the module, so dropping
# one from either side fails this file instead of quietly shrinking the poison.
GIT_SOURCE_KEYS = GIT_POISON_KEYS + (
    "GIT_COMMON_DIR",
    "GIT_NAMESPACE",
    "GIT_PREFIX",
    "GIT_CEILING_DIRECTORIES",
    "GIT_CONFIG",
    "GIT_CONFIG_GLOBAL",
    "GIT_CONFIG_SYSTEM",
    "GIT_CONFIG_NOSYSTEM",
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_ATTR_NOSYSTEM",
    "XDG_CONFIG_HOME",
)
GIT_SOURCE_PREFIXES = ("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")
# The names the module itself pins after stripping them, so they are present in
# the environment it builds but never with the value the caller exported.
GIT_PINNED_KEYS = (
    "GIT_CONFIG_NOSYSTEM",
    "GIT_CONFIG_GLOBAL",
    "GIT_CONFIG_SYSTEM",
    "GIT_ATTR_NOSYSTEM",
    "GIT_NO_REPLACE_OBJECTS",
)
# The only names a control call keeps from this process's environment. Everything
# else a git call could read is either built by control_environment() or dropped,
# so the repository a control writes never depends on the shell that ran the
# suite.
CONTROL_BASELINE_KEYS = (
    "PATH",
    "LANG",
    "LANGUAGE",
    "LC_ALL",
    "LC_CTYPE",
    "TZ",
    "TMPDIR",
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "COMSPEC",
    "PATHEXT",
)
_ISOLATED_HOME = None


def isolated_home():
    """An empty home directory for fixture git calls, so no user configuration is read."""
    global _ISOLATED_HOME
    if _ISOLATED_HOME is None:
        _ISOLATED_HOME = Path(tempfile.mkdtemp(prefix="arrow-bank-git-home-"))
        atexit.register(shutil.rmtree, str(_ISOLATED_HOME), True)
    return _ISOLATED_HOME

WIDTH, HEIGHT = 64, 48
SPRITE_KEYS = {"anchor_xy", "bbox_xywh", "hotspot_xy"}
ROLE_RGB = {
    "surface": (18, 20, 24),
    "panel": (52, 56, 64),
    "gold": (214, 170, 48),
    "outline": (16, 16, 16),
    "fill": (248, 248, 248),
    "ink": (236, 238, 240),
    "shadow": (10, 10, 10),
}
CHAR_ROLE = {"#": "outline", "o": "fill", "x": "ink", "s": "shadow"}
INDISTINGUISHABLE = 12
_UNSET = object()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("ascii")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def pack(raw):
    return {"zlib_b64": base64.b64encode(zlib.compress(raw, 9)).decode("ascii"),
            "sha256": digest(raw), "length": len(raw)}


def unpack(record):
    return zlib.decompress(base64.b64decode(record["zlib_b64"].encode("ascii")))


def painted(layer, templates):
    """Absolute pixel roles painted by one layer, before clipping."""
    x, y, w, h = layer["rect"]
    cells = []
    if layer["paint"] == "fill":
        for row in range(h):
            for col in range(w):
                cells.append((x + col, y + row, layer["role"]))
        return cells
    for row, text in enumerate(templates[layer["template"]]):
        for col, char in enumerate(text):
            if char in CHAR_ROLE:
                cells.append((x + col, y + row, CHAR_ROLE[char]))
    return cells


def clipped(layer, templates):
    return [(px, py, role) for px, py, role in painted(layer, templates)
            if 0 <= px < WIDTH and 0 <= py < HEIGHT]


def render(layers, templates, hide=()):
    buffer = bytearray(WIDTH * HEIGHT * 3)
    for layer in layers:
        if layer["kind"] in hide:
            continue
        for px, py, role in clipped(layer, templates):
            offset = (py * WIDTH + px) * 3
            buffer[offset:offset + 3] = bytes(ROLE_RGB[role])
    return bytes(buffer)


def pixel_of(buffer, x, y):
    offset = (y * WIDTH + x) * 3
    return tuple(buffer[offset:offset + 3])


def drawn(layers, kind, templates):
    if isinstance(kind, str):
        kind = (kind,)
    return {(px, py) for layer in layers if layer["kind"] in kind
            for px, py, _ in clipped(layer, templates)}


def touches(points, x, y):
    return any((x + dx, y + dy) in points for dx in (-1, 0, 1) for dy in (-1, 0, 1))


def footprint_of(pointer, shadow):
    return {(x, y) for x, y in pointer | shadow if touches(pointer, x, y) and touches(shadow, x, y)}


def as_runs(points):
    """Row runs, [y, start, end) with end exclusive, ordered by row then start."""
    rows = {}
    for x, y in points:
        rows.setdefault(y, set()).add(x)
    runs = []
    for y in sorted(rows):
        span = None
        for x in sorted(rows[y]):
            if span and x == span[1]:
                span[1] = x + 1
                continue
            if span:
                runs.append([y, span[0], span[1]])
            span = [x, x + 1]
        runs.append([y, span[0], span[1]])
    return runs


def from_runs(runs):
    return {(x, y) for y, start, end in runs for x in range(start, end)}


def tight_box(points):
    xs = [x for x, _ in points]
    ys = [y for _, y in points]
    return [min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1]


def walk_nodes(node):
    yield node
    if isinstance(node, dict):
        for value in node.values():
            yield from walk_nodes(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk_nodes(value)


def coordinates(points):
    return [[x, y] for x, y in sorted(points, key=lambda point: (point[1], point[0]))]


def fixture_git_environment(replacements=False):
    """The environment a fixture git call runs in: no inherited repository, home or config.

    The machine's own home, its configuration directory and its system and
    global configuration are not read either, so a user-level `include.path`,
    excludes file, attributes file, replacement or filter setting cannot change
    what a fixture call writes or which object it resolves.
    """
    env = {key: value for key, value in os.environ.items()
           if key not in GIT_SOURCE_KEYS and key != "GIT_TEMPLATE_DIR"
           and not key.startswith(GIT_SOURCE_PREFIXES)}
    env["HOME"] = str(isolated_home())
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_SYSTEM"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_ATTR_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    if not replacements:
        env["GIT_NO_REPLACE_OBJECTS"] = "1"
    return env


def git_command(root, replacements):
    """The git prefix for `root`; replacement refs stay off unless asked for."""
    prefix = ["git"] if replacements else ["git", "--no-replace-objects"]
    return [*prefix, "-C", str(root)]


def git_outcome(root, *argv, replacements=False):
    """Run git in `root` with the isolated environment and hand back the finished process."""
    return subprocess.run(git_command(root, replacements) + [*argv],
                          capture_output=True, env=fixture_git_environment(replacements),
                          check=False)


def git_at(root, *argv, replacements=False):
    """Run git in `root` and return its raw stdout.

    The call runs in fixture_git_environment(), so the repository is the one `root`
    names: an inherited GIT_DIR, work tree, index, object directory or alternate
    is dropped rather than allowed to redirect the read or the write. Replacement
    refs are ignored by default, matching the independent reader the receipt
    oracle needs: a local `refs/replace` entry must not decide what a commit name
    denotes. `replacements=True` is the adverse control that proves the entry is
    really there, so it also leaves GIT_NO_REPLACE_OBJECTS unset.
    """
    finished = git_outcome(root, *argv, replacements=replacements)
    if finished.returncode != 0:
        raise AssertionError("git %s failed: %s"
                             % (" ".join(argv), finished.stderr.decode("utf-8", "replace").strip()))
    return finished.stdout


def naive_git(root, *argv, env):
    """Run git exactly as a helper that honours the environment it is handed would.

    This is the control, not a helper: nothing is stripped, so every inherited
    name in `env` decides which repository the call reads or writes. That is what
    the isolation tests need - the case's own poison over a clean baseline,
    against disposable repositories. It never reads os.environ, so a variable
    this process happens to carry cannot send the control anywhere the case did
    not name.
    """
    if env is None:
        raise AssertionError("a control call needs the environment its case built")
    return subprocess.run(["git", "-C", str(root), *[str(item) for item in argv]],
                          capture_output=True, env=env, check=False)


@contextlib.contextmanager
def inherited_environment(values):
    """Let the caller's environment really carry `values` for the duration."""
    saved = {key: os.environ.get(key) for key in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def poisoned_environment(redirect, work_tree, alternate):
    """The caller's repository overrides, with a separate alternate object store."""
    return {
        "GIT_DIR": str(redirect / ".git"),
        "GIT_WORK_TREE": str(work_tree),
        "GIT_INDEX_FILE": str(redirect / ".git" / "index"),
        "GIT_OBJECT_DIRECTORY": str(redirect / ".git" / "objects"),
        "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(alternate / ".git" / "objects"),
    }


def poisoned_request_environment(redirect, work_tree, alternate, home):
    """Every inherited name a git call could take a repository or a setting from.

    The configuration the caller names is a broken file, so a call that honours
    it fails outright instead of quietly drifting, and the counted and quoted
    configuration name an excludes file that would refuse the fixture's own
    paths. `home` holds that file and the configuration directory.
    """
    return {
        **poisoned_environment(redirect, work_tree, alternate),
        "GIT_COMMON_DIR": str(redirect / ".git"),
        "GIT_NAMESPACE": "redirect",
        "GIT_PREFIX": "",
        "GIT_CEILING_DIRECTORIES": str(redirect.parent),
        "GIT_CONFIG": str(home / "broken.config"),
        "GIT_CONFIG_GLOBAL": str(home / "broken.config"),
        "GIT_CONFIG_SYSTEM": str(home / "broken.config"),
        "GIT_CONFIG_NOSYSTEM": "0",
        "GIT_CONFIG_PARAMETERS": "'core.excludesFile'='%s'" % (home / "ignore",),
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "core.excludesFile",
        "GIT_CONFIG_VALUE_0": str(home / "ignore"),
        "GIT_NO_REPLACE_OBJECTS": "0",
        "GIT_ATTR_NOSYSTEM": "0",
        "XDG_CONFIG_HOME": str(home / "xdg"),
    }


def poisoned_home(base):
    """A home and a configuration directory a helper must not read, one effect per directory.

    Each directory carries one of the three things git reads outside the
    repository: a global configuration and a default excludes file under `home`,
    an excludes file beside a configuration directory, an attributes file that
    rewrites the bytes a JSON path carries, and a broken configuration line that
    fails every call that parses it. The last directory carries all three.
    Returns the directories by name.
    """
    paths = {}
    home = paths["home"] = base / "home"
    (home / ".config" / "git").mkdir(parents=True)
    (home / ".gitconfig").write_text(
        "[user]\n\temail = poisoned@example.invalid\n[init]\n\tdefaultBranch = poisoned\n",
        encoding="utf-8")
    (home / ".config" / "git" / "ignore").write_text("README\n", encoding="utf-8")
    excludes = paths["excludes"] = base / "excludes"
    (excludes / "git").mkdir(parents=True)
    (excludes / "git" / "ignore").write_text("README\n", encoding="utf-8")
    attributes = paths["attributes"] = base / "attributes"
    (attributes / "git").mkdir(parents=True)
    (attributes / "git" / "attributes").write_text("*.json working-tree-encoding=UTF-16\n",
                                                   encoding="utf-8")
    broken = paths["broken"] = base / "broken"
    (broken / "git").mkdir(parents=True)
    (broken / "git" / "config").write_text("[broken\n", encoding="utf-8")
    (broken / "git" / "ignore").write_text("README\n", encoding="utf-8")
    (broken / "git" / "attributes").write_text("*.json working-tree-encoding=UTF-16\n",
                                               encoding="utf-8")
    return paths


def naive_fixture_steps(directory, env):
    """fixture_repo()'s steps, run by a helper that honours the environment it is handed.

    This is the control, not the helper: nothing is stripped, so the steps write
    into whatever repository `env` names - the disposable control the case
    designates, or the sentinel when the case names no repository at all. It is
    only ever pointed at disposable directories. Returns the returncode of each
    step.
    """
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    steps = {}
    for label, argv in (("init", ("init", "-q", ".")),
                        ("email", ("config", "user.email", "naive@example.invalid")),
                        ("name", ("config", "user.name", "naive")),
                        ("gpgsign", ("config", "commit.gpgsign", "false"))):
        steps[label] = naive_git(root, *argv, env=env).returncode
    (root / "README").write_text("bankless fixture\n", encoding="utf-8")
    steps["add_readme"] = naive_git(root, "add", "README", env=env).returncode
    path = root / BANK_REPO_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(BANK_PATH.read_bytes())
    steps["add_bank"] = naive_git(root, "add", BANK_REPO_PATH, env=env).returncode
    steps["commit"] = naive_git(root, "commit", "-q", "-m", "with bank", env=env).returncode
    return steps


def disposable_repository(root, payload):
    """A throwaway repository with one commit, built with the isolated environment."""
    root.mkdir(parents=True, exist_ok=True)
    git_at(root, "init", "-q", "--template=", ".")
    git_at(root, "config", "user.email", "fixture@example.invalid")
    git_at(root, "config", "user.name", "fixture")
    git_at(root, "config", "commit.gpgsign", "false")
    (root / "README").write_text(payload, encoding="utf-8")
    git_at(root, "add", "README")
    git_at(root, "commit", "-q", "-m", "base")
    return root


def resolved_config(root):
    """The configuration file git reads for `root`, named by git instead of assumed.

    The file beside HEAD is only the configuration of a repository that owns its
    administrative directory; a linked work tree reads the common directory's
    file instead, so the name is asked of git through the isolated reader. The
    answer is absolute, and an inherited GIT_DIR, index or configuration source
    is stripped by that reader rather than allowed to name another repository's
    file.
    """
    return Path(git_at(root, "rev-parse", "--path-format=absolute",
                       "--git-path", "config").decode("utf-8").strip())


def repository_state(root):
    """Everything a write into `root` changes: HEAD, refs, index, config and the files git keeps.

    The file map carries the index, so a write that only rewrites the index, or
    only adds one loose object, cannot pass unseen. The configuration digest is
    not taken from that map: a linked work tree keeps no `config` in the
    directory `--absolute-git-dir` names, and the file it really reads is the
    one the common directory shares. The name is therefore asked of git, as
    `--path-format=absolute --git-path config`, and the isolated reader resolves
    it; those bytes are hashed, so this witness is not blind to the shared file
    merely because the work tree has an administrative directory of its own. A
    linked work tree also keeps its object store in the common directory, so the
    object names there are listed as well - by name, because that store can be
    large and a readback that only looks must not be measured by re-reading it.
    """
    git_dir = Path(git_at(root, "rev-parse", "--path-format=absolute",
                          "--absolute-git-dir").decode("ascii").strip())
    common = Path(git_at(root, "rev-parse", "--path-format=absolute",
                         "--git-common-dir").decode("ascii").strip())
    config = resolved_config(root)
    files = {}
    for path in sorted(git_dir.rglob("*")):
        if path.is_file():
            files[path.relative_to(git_dir).as_posix()] = digest(path.read_bytes())
    objects = sorted(path.relative_to(common).as_posix()
                     for path in (common / "objects").rglob("*") if path.is_file())
    return {
        "git_dir": str(git_dir),
        "head": (git_dir / "HEAD").read_text(encoding="utf-8").strip(),
        "head_commit": git_at(root, "rev-parse", "HEAD").decode("ascii").strip(),
        "refs": sorted(git_at(root, "for-each-ref",
                              "--format=%(refname) %(objectname)").decode("utf-8").splitlines()),
        "index": files.get("index"),
        "config": digest(config.read_bytes()) if config.is_file() else None,
        "files": files,
        "objects": objects,
    }


def repository_environment(root):
    """The three inherited names that send a git call to `root` instead of where it was asked.

    They are the whole write path a helper inherits: the repository, the index it
    stages into and the object store it writes. A case's poison names the
    disposable control it designates with these, and the baseline names the
    sentinel with them, so no arm can land anywhere a case did not choose.
    """
    root = Path(root)
    return {
        "GIT_DIR": str(root / ".git"),
        "GIT_INDEX_FILE": str(root / ".git" / "index"),
        "GIT_OBJECT_DIRECTORY": str(root / ".git" / "objects"),
    }


_CONTROL_HOME = None
_CONTROL_SENTINEL = None


def control_home():
    """An empty home directory for control calls, apart from the fixture's own."""
    global _CONTROL_HOME
    if _CONTROL_HOME is None:
        _CONTROL_HOME = Path(tempfile.mkdtemp(prefix="arrow-bank-control-home-"))
        atexit.register(shutil.rmtree, str(_CONTROL_HOME), True)
    return _CONTROL_HOME


def control_sentinel():
    """A disposable repository standing in for whatever repository the caller's shell names.

    It is never the repository a control is asked to build in, so a call that
    lands here has written outside its own fixture. Every arm that is supposed to
    leave it alone compares its index, object store and configuration before and
    after, which is why it is a repository with a commit rather than an empty
    directory: there has to be something a stray write would change.
    """
    global _CONTROL_SENTINEL
    if _CONTROL_SENTINEL is None:
        base = Path(tempfile.mkdtemp(prefix="arrow-bank-control-sentinel-"))
        atexit.register(shutil.rmtree, str(base), True)
        _CONTROL_SENTINEL = disposable_repository(base / "sentinel", "sentinel repository\n")
    return _CONTROL_SENTINEL


def control_environment(poison=None, repository=None):
    """The whole environment a control call gets: a clean baseline and one explicit poison.

    Only the names a program needs to start are taken from this process, so the
    shell that ran the suite cannot decide which repository a control writes. The
    baseline then names a disposable home and, through GIT_DIR, GIT_INDEX_FILE and
    GIT_OBJECT_DIRECTORY, a separate disposable sentinel repository - the stand-in
    for a caller's own - and `poison` is laid over that: the one thing the case is
    about, which for a writable control names the disposable repository the
    control is supposed to land in.

    `repository` can bind a different disposable repository. An empty mapping
    leaves discovery to Git for reads or for `git init` in a disposable directory.
    """
    env = {key: os.environ[key] for key in CONTROL_BASELINE_KEYS if key in os.environ}
    env["HOME"] = str(control_home())
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_SYSTEM"] = os.devnull
    env["GIT_ATTR_NOSYSTEM"] = "1"
    env["GIT_TEMPLATE_DIR"] = ""
    env.update(repository_environment(control_sentinel()) if repository is None else repository)
    if poison:
        env.update(poison)
    return env


def repository_fingerprint(root):
    """Every byte of a repository's index, object store and configuration.

    That is what a stray add or commit changes, and it is the claim the controls
    are measured against: a run that was supposed to touch only its own disposable
    repository leaves this fingerprint of the sentinel identical.
    """
    files = repository_state(root)["files"]
    return {name: value for name, value in files.items()
            if name in ("index", "config") or name.startswith("objects/")}


def git(*argv):
    """Run git inside the surface checkout and return its trimmed stdout."""
    return git_at(SURFACE, *argv).decode("utf-8").strip()


def head_commit():
    return git("rev-parse", "HEAD")


def git_bytes(*argv):
    """Run git inside the surface checkout and return its raw stdout."""
    return git_at(SURFACE, *argv)


def git_object_type(reference, root=SURFACE):
    return git_at(root, "cat-file", "-t", reference).decode("ascii").strip()


def committed_bank_bytes(commit, root=SURFACE):
    """The bank blob at `commit`, read here rather than through the module under test."""
    if git_object_type(commit, root) != "commit":
        raise AssertionError("%s is not a commit" % commit)
    return git_at(root, "cat-file", "blob", "%s:%s" % (commit, BANK_REPO_PATH))


def fixture_repo(directory):
    """A throwaway repository with a bankless commit, one holding the bank, and a replacement.

    The replacement points the bankless commit at the commit that carries the
    bank, which is exactly the local state that would otherwise let a missing
    bank answer a readback. Every call runs through git_at, so the repository
    built here is always the one at `directory`, with an empty home and no site
    configuration, whatever repository the caller's environment names. Returns
    (root, bankless, with_bank, bank path).
    """
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    git_at(root, "init", "-q", "--template=", ".")
    git_at(root, "config", "user.email", "fixture@example.invalid")
    git_at(root, "config", "user.name", "fixture")
    git_at(root, "config", "commit.gpgsign", "false")
    (root / "README").write_text("bankless fixture\n", encoding="utf-8")
    git_at(root, "add", "README")
    git_at(root, "commit", "-q", "-m", "bankless")
    bankless = git_at(root, "rev-parse", "HEAD").decode("ascii").strip()
    path = root / BANK_REPO_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(BANK_PATH.read_bytes())
    git_at(root, "add", BANK_REPO_PATH)
    git_at(root, "commit", "-q", "-m", "with bank")
    with_bank = git_at(root, "rev-parse", "HEAD").decode("ascii").strip()
    git_at(root, "replace", bankless, with_bank)
    return root, bankless, with_bank, path


def linked_worktree_repository(directory):
    """A throwaway repository plus a linked work tree at the commit carrying the bank.

    The work tree is added detached at the bank commit, so the bank path is
    checked out in it and a readback can run there. A linked work tree keeps
    HEAD and the index in an administrative directory of its own while `config`
    stays in the common one, which is the layout whose configuration witness this
    file has to check. Every call runs through git_at, so the repository and the
    work tree are built under `directory` whatever names the caller's environment
    carries. Returns (primary work tree, linked work tree, bank commit, bank path
    in the linked work tree).
    """
    base = Path(directory)
    base.mkdir(parents=True, exist_ok=True)
    primary, _bankless, with_bank, _path = fixture_repo(base / "primary")
    linked = base / "linked"
    git_at(primary, "worktree", "add", "--detach", "-q", str(linked), with_bank)
    return primary, linked, with_bank, linked / BANK_REPO_PATH


def bank_payload_digest(payload):
    """Frozen-bank digest recomputed here from a committed payload, not by the module."""
    frozen = {key: value for key, value in payload.items()
              if key not in ("acceptance", "downstream_readback")}
    return digest(json.dumps(frozen, sort_keys=True, indent=1).encode("utf-8") + b"\n")


def payload_candidate_digest(payload):
    return digest(canonical({key: payload[key] for key in
                             ("schema", "capture", "templates", "sprite", "cases")}))


class ArrowBankTest(unittest.TestCase):
    """The frozen bank, its detector hand-off and its refusal of the live path."""

    @classmethod
    def setUpClass(cls):
        cls.text = BANK_PATH.read_text(encoding="utf-8")
        cls.bank = arrow_bank.reopen_bank()
        cls.templates = cls.bank["templates"]
        cls.cases = {record["case_id"]: record for record in cls.bank["cases"]}

    def setUp(self):
        self.bank = copy.deepcopy(self.__class__.bank)
        self.templates = self.__class__.templates

    # ---- helpers -------------------------------------------------------

    def frame(self, case_id, frame_id="a"):
        record = arrow_bank.case(self.bank, case_id)
        return next(item for item in record["frames"] if item["frame_id"] == frame_id)

    def codes(self, bank):
        return sorted({finding["code"] for finding in arrow_bank.audit_bank(bank)})

    def detail_at(self, bank, code):
        return [finding["detail"] for finding in arrow_bank.audit_bank(bank)
                if finding["code"] == code]

    def rebuild_bytes(self, case_id):
        """Rebuild both frames of a mutated candidate from their own layers."""
        record = arrow_bank.case(self.bank, case_id)
        for frame in record["frames"]:
            layers = frame["layers"]
            frame["layers_sha256"] = digest(canonical(layers))
            frame["bytes"] = pack(render(layers, self.templates))
            frame["pointer_free_reference"] = pack(render(layers, self.templates, hide=("pointer",)))

    def refresh(self):
        """Re-derive a mutated candidate's digests, including the readback block.

        Mutations here isolate a pixel, geometry or fixture defect, so the derived
        readback is recorded again from the receipt rather than left stale; the
        audit then has to report the defect itself, not a digest that trailed it.
        """
        arrow_bank.refresh_candidate_digest(self.bank)
        self.assertEqual(self.bank["candidate_sha256"], arrow_bank.candidate_digest(self.bank))
        arrow_bank.record_readback(self.bank)

    def receipt_for(self, bank=None, commit=_UNSET, **overrides):
        """A receipt that binds one bank to one commit, before any override."""
        bank = self.bank if bank is None else bank
        receipt = {
            "worker": "worker-02",
            "command": "python3 -B segment/cursor_bank/test_arrow_bank.py -v",
            "tests_passed": True,
            "candidate_sha256": arrow_bank.candidate_digest(bank),
            "bank_sha256": arrow_bank.bank_sha(bank),
            "commit": head_commit() if commit is _UNSET else commit,
        }
        receipt.update(overrides)
        return receipt

    def reopened_copy(self):
        """Reopen the mutated candidate from its frozen text, as a reader would."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ARROW_BANK.json"
            path.write_text(arrow_bank.freeze_text(self.bank), encoding="utf-8")
            return arrow_bank.reopen_bank(path)

    # ---- positive oracles ---------------------------------------------

    def test_frozen_bank_reopens_and_reproduces_byte_for_byte(self):
        self.assertEqual(arrow_bank.freeze_text(arrow_bank.build_bank()), self.text)
        self.assertEqual(self.bank["schema"], "rea.segment.arrow_bank/v1")
        self.assertEqual(self.bank["unit"], "L9_ARROW_REFERENCE_PIXELS_B32")

    def test_case_ids_and_situations_are_frozen(self):
        self.assertEqual(tuple(record["case_id"] for record in self.bank["cases"]),
                         arrow_bank.CASE_IDS)
        situations = [record["situation"] for record in self.bank["cases"]]
        for required in ("stationary_arrow", "moving_arrow", "arrow_like_text_glyph",
                         "ambiguous_silhouette", "pointer_free_frame"):
            self.assertIn(required, situations)

    def test_frames_match_the_drawing_layers(self):
        for case_id in arrow_bank.CASE_IDS:
            record = self.cases[case_id]
            for frame in record["frames"]:
                layers = frame["layers"]
                self.assertEqual(frame["layers_sha256"], digest(canonical(layers)))
                self.assertEqual(unpack(frame["bytes"]), render(layers, self.templates),
                                 "%s/%s frame bytes" % (case_id, frame["frame_id"]))
                self.assertEqual(frame["bytes"]["length"], WIDTH * HEIGHT * 3)
                self.assertEqual(record["frame"]["stride"], WIDTH * 3)
                self.assertEqual(record["frame"]["source_origin_xy"], [0, 0])
                self.assertEqual(record["frame"]["pixel_format"], "rgb24")

    def test_base_layer_covers_the_frame_so_absent_bytes_are_defined(self):
        for case_id in arrow_bank.CASE_IDS:
            for frame in self.cases[case_id]["frames"]:
                covered = {(px, py) for layer in frame["layers"]
                           for px, py, _ in clipped(layer, self.templates)}
                self.assertEqual(len(covered), WIDTH * HEIGHT, case_id)

    def test_pointer_free_reference_bytes_match_the_layers(self):
        for case_id in arrow_bank.CASE_IDS:
            for frame in self.cases[case_id]["frames"]:
                layers = frame["layers"]
                reference = render(layers, self.templates, hide=("pointer",))
                self.assertEqual(unpack(frame["pointer_free_reference"]), reference,
                                 "%s/%s reference" % (case_id, frame["frame_id"]))
                frame_bytes = unpack(frame["bytes"])
                support = drawn(layers, "pointer", self.templates)
                for y in range(HEIGHT):
                    for x in range(WIDTH):
                        if (x, y) in support:
                            continue
                        self.assertEqual(pixel_of(frame_bytes, x, y), pixel_of(reference, x, y),
                                         "%s/%s differs outside the pointer at (%d,%d)"
                                         % (case_id, frame["frame_id"], x, y))
                if not support:
                    self.assertEqual(frame_bytes, reference)

    def test_source_coordinates_are_exact(self):
        for case_id in arrow_bank.CASE_IDS:
            record = self.cases[case_id]
            for frame in record["frames"]:
                support = drawn(frame["layers"], "pointer", self.templates)
                pointer = frame["pointer"]
                self.assertEqual(set(pointer), SPRITE_KEYS | {"classifiable", "support",
                                                             "support_count"})
                if not support:
                    self.assertIsNone(pointer["anchor_xy"])
                    self.assertIsNone(pointer["bbox_xywh"])
                    self.assertIsNone(pointer["hotspot_xy"])
                    self.assertEqual(pointer["support"], [])
                    continue
                box = tight_box(support)
                self.assertEqual(pointer["bbox_xywh"], box)
                self.assertEqual(pointer["anchor_xy"], box[:2])
                self.assertEqual(pointer["hotspot_xy"], box[:2])
                self.assertIn(tuple(pointer["hotspot_xy"]), support)
                self.assertGreaterEqual(box[0], 0)
                self.assertGreaterEqual(box[1], 0)
                self.assertLessEqual(box[0] + box[2], WIDTH)
                self.assertLessEqual(box[1] + box[3], HEIGHT)

    def test_sprite_support_matches_the_placed_template(self):
        for case_id in arrow_bank.CASE_IDS:
            for frame in self.cases[case_id]["frames"]:
                support = drawn(frame["layers"], "pointer", self.templates)
                self.assertEqual(set(map(tuple, frame["pointer"]["support"])), support, case_id)
                self.assertEqual(frame["pointer"]["support_count"], len(support), case_id)
                self.assertEqual(len(frame["pointer"]["support"]), len(support))
        sprite = self.bank["sprite"]
        rows = self.templates["arrow"]
        self.assertEqual((sprite["width"], sprite["height"]), (len(rows[0]), len(rows)))
        self.assertEqual(sprite["painted_cells"],
                         sum(1 for row in rows for char in row if char in CHAR_ROLE))
        self.assertEqual(sprite["hotspot_offset_xy"], [0, 0])

    def test_confusing_pixels_match_the_drawn_shapes(self):
        for case_id in arrow_bank.CASE_IDS:
            for frame in self.cases[case_id]["frames"]:
                layers = frame["layers"]
                pointer = drawn(layers, "pointer", self.templates)
                shadow = drawn(layers, "silhouette", self.templates)
                glyph = drawn(layers, "glyph", self.templates)
                footprint = footprint_of(pointer, shadow)
                frame_bytes = unpack(frame["bytes"])
                faint = {(x, y) for x, y in footprint
                         if max(abs(a - b) for a, b in
                                zip(pixel_of(frame_bytes, x, y), ROLE_RGB["shadow"]))
                         <= INDISTINGUISHABLE}
                confusing = frame["confusing"]
                self.assertEqual(set(map(tuple, confusing["glyph_ink"])), glyph, case_id)
                self.assertEqual(set(map(tuple, confusing["ambiguous_footprint"])), footprint, case_id)
                self.assertEqual(set(map(tuple, confusing["indistinguishable"])), faint, case_id)

        glyph_case = self.cases["arrow_like_text_glyph"]
        ambiguous_case = self.cases["ambiguous_silhouette"]
        for frame in glyph_case["frames"]:
            usable = from_runs(frame["usable_mask"]["runs"])
            self.assertTrue(set(map(tuple, frame["confusing"]["glyph_ink"])) <= usable)
        for frame in ambiguous_case["frames"]:
            usable = from_runs(frame["usable_mask"]["runs"])
            footprint = set(map(tuple, frame["confusing"]["ambiguous_footprint"]))
            self.assertTrue(footprint)
            self.assertFalse(footprint & usable)
            self.assertTrue(frame["confusing"]["indistinguishable"])

    def test_cursor_class_follows_the_drawn_shapes(self):
        for case_id in arrow_bank.CASE_IDS:
            record = self.cases[case_id]
            pointer = drawn(record["frames"][0]["layers"], "pointer", self.templates)
            shadow = drawn(record["frames"][0]["layers"], "silhouette", self.templates)
            merging = footprint_of(pointer, shadow)
            if not pointer:
                expected = "absent"
            elif merging:
                expected = "ambiguous"
            else:
                expected = "arrow"
            self.assertEqual(record["cursor_class"], expected, case_id)
            self.assertEqual(record["frames"][0]["pointer"]["classifiable"], not merging, case_id)
            self.assertEqual(record["frames"][1]["pointer"]["classifiable"], not merging, case_id)

    def test_usable_masks_match_the_layers(self):
        everything = {(x, y) for y in range(HEIGHT) for x in range(WIDTH)}
        for case_id in arrow_bank.CASE_IDS:
            for frame in self.cases[case_id]["frames"]:
                layers = frame["layers"]
                pointer = drawn(layers, "pointer", self.templates)
                footprint = footprint_of(pointer, drawn(layers, "silhouette", self.templates))
                usable = everything - pointer - footprint
                mask = frame["usable_mask"]
                self.assertEqual(from_runs(mask["runs"]), usable,
                                 "%s/%s usable mask" % (case_id, frame["frame_id"]))
                self.assertEqual(mask["runs"], as_runs(usable))
                self.assertEqual(mask["count"], len(usable))
                self.assertEqual(mask["sha256"], digest(canonical(mask["runs"])))
                self.assertFalse(pointer & usable)
                self.assertEqual(mask["runs"], sorted(mask["runs"], key=lambda run: (run[0], run[1])))
                for y, start, end in mask["runs"]:
                    self.assertLess(start, end)
                    self.assertGreaterEqual(start, 0)
                    self.assertLessEqual(end, WIDTH)

    def test_pair_motion_is_only_the_pointer(self):
        for case_id in arrow_bank.CASE_IDS:
            record = self.cases[case_id]
            first, second = record["frames"][0], record["frames"][1]
            a, b = unpack(first["bytes"]), unpack(second["bytes"])
            support = (drawn(first["layers"], "pointer", self.templates)
                       | drawn(second["layers"], "pointer", self.templates))
            moved = {(x, y) for y in range(HEIGHT) for x in range(WIDTH)
                     if pixel_of(a, x, y) != pixel_of(b, x, y)}
            self.assertFalse(moved - support, "%s moves content" % case_id)
            if record["motion"]["stationary"]:
                self.assertEqual(a, b)
                self.assertEqual(record["motion"]["delta_xy"], [0, 0])
            else:
                self.assertTrue(moved)
                self.assertEqual(record["motion"]["delta_xy"],
                                 [second["pointer"]["hotspot_xy"][0] - first["pointer"]["hotspot_xy"][0],
                                  second["pointer"]["hotspot_xy"][1] - first["pointer"]["hotspot_xy"][1]])

    def test_detector_receives_only_permitted_bytes_and_capture_mode(self):
        for case_id in arrow_bank.CASE_IDS:
            payload = arrow_bank.detector_payload(self.bank, case_id)
            self.assertEqual(set(payload), set(arrow_bank.DETECTOR_KEYS))
            self.assertEqual(sorted(payload), list(arrow_bank.DETECTOR_KEYS))
            self.assertEqual(payload["capture_mode"], "ram_frame_readback")
            self.assertEqual((payload["width"], payload["height"], payload["stride"]),
                             (WIDTH, HEIGHT, WIDTH * 3))
            self.assertEqual(payload["pixel_format"], "rgb24")
            self.assertEqual(len(payload["frame_rgb"]), payload["stride"] * payload["height"])
            frame = self.frame(case_id)
            reference = unpack(frame["pointer_free_reference"])
            self.assertEqual(payload["frame_rgb"], unpack(frame["bytes"]))
            if drawn(frame["layers"], "pointer", self.templates):
                self.assertNotIn(reference, payload["frame_rgb"])
            else:
                self.assertEqual(reference, payload["frame_rgb"])
            for name in payload:
                for banned in ("support", "mask", "confusing", "hotspot",
                               "reference", "class", "bbox"):
                    self.assertNotIn(banned, name)

    def test_cases_are_independently_drawn_fixtures_only(self):
        for record in self.bank["cases"]:
            self.assertEqual(record["origin"], "fixture")
            self.assertEqual(record["provenance"], "independently_drawn")
            self.assertIs(record["promotion"], False)
            self.assertEqual(record["capture_mode"], "ram_frame_readback")
            for frame in record["frames"]:
                for layer in frame["layers"]:
                    self.assertIn(layer["paint"], ("fill", "sprite"))
                    if layer["paint"] == "fill":
                        self.assertIn(layer["role"], ROLE_RGB)
                    else:
                        self.assertIn(layer["template"], self.templates)
        capture = self.bank["capture"]
        self.assertEqual(capture["live_gate"], "AUSENTE")
        self.assertEqual(capture["origin"], "fixture")
        self.assertIs(capture["promotion"], False)
        self.assertEqual(capture["permitted_modes"], ["ram_frame_readback"])
        self.assertIn("live_ram_frame", capture["refused_modes"])
        self.assertNotIn("http", arrow_bank.canonical(
            {key: self.bank[key] for key in arrow_bank.DIGEST_KEYS}).decode("ascii"))

    def test_live_capture_modes_are_refused(self):
        for mode in ("live_ram_frame", "capsule_boot", "desktop_capture", "provider_stream"):
            with self.assertRaises(arrow_bank.LivePathRefused) as caught:
                arrow_bank.verify_capture(mode)
            self.assertEqual(caught.exception.mode, mode)
            self.assertIn("live_path_refused", str(caught.exception))
        self.assertEqual(arrow_bank.verify_capture("ram_frame_readback"), "ram_frame_readback")
        self.assertEqual(arrow_bank.build_bank()["capture"]["live_gate"], "AUSENTE")
        candidate = copy.deepcopy(self.bank)
        arrow_bank.case(candidate, "pointer_free_frame")["capture_mode"] = "live_ram_frame"
        self.bank = candidate
        self.refresh()
        self.assertEqual(self.codes(candidate), ["capture_mode_not_permitted"])
        with self.assertRaises(arrow_bank.LivePathRefused):
            arrow_bank.detector_payload(candidate, "pointer_free_frame")

    def test_bank_stays_open_without_a_worker_receipt(self):
        self.assertEqual(arrow_bank.bank_state(self.bank), "OPEN")
        self.assertEqual(self.bank["acceptance"]["state"], "OPEN")
        self.assertEqual(self.bank["acceptance"]["reason"], "worker_receipt_absent")
        self.assertIsNone(self.bank["acceptance"]["receipt"])
        self.assertEqual(self.bank["downstream_readback"]["state"], "OPEN")
        self.assertIsNone(self.bank["downstream_readback"]["commit"])

    def test_receipt_must_bind_the_worker_command_and_verdict(self):
        self.assertEqual(arrow_bank.receipt_problem(self.bank), "worker_receipt_absent")
        for field, reason in (("worker", "worker_unidentified"),
                              ("command", "command_unrecorded")):
            for blank in (None, "", "   "):
                bank = copy.deepcopy(self.__class__.bank)
                state = arrow_bank.accept(bank, self.receipt_for(bank, **{field: blank}))
                self.assertEqual(state, "OPEN", "%s=%r accepted" % (field, blank))
                self.assertEqual(bank["acceptance"]["state"], "OPEN")
                self.assertEqual(bank["acceptance"]["reason"], reason)
                self.assertEqual(bank["downstream_readback"]["state"], "OPEN")
                self.assertIsNone(bank["downstream_readback"]["commit"])
        for failed in (False, "true", 1, 0, None):
            bank = copy.deepcopy(self.__class__.bank)
            state = arrow_bank.accept(bank, self.receipt_for(bank, tests_passed=failed))
            self.assertEqual(state, "OPEN", "tests_passed=%r accepted" % (failed,))
            self.assertEqual(bank["acceptance"]["reason"], "tests_not_passed")
            self.assertEqual(bank["downstream_readback"]["state"], "OPEN")
        for digest, reason in (("candidate_sha256", "candidate_digest_mismatch"),
                               ("bank_sha256", "bank_digest_mismatch")):
            bank = copy.deepcopy(self.__class__.bank)
            state = arrow_bank.accept(bank, self.receipt_for(bank, **{digest: "0" * 64}))
            self.assertEqual(state, "OPEN")
            self.assertEqual(bank["acceptance"]["reason"], reason)
            self.assertEqual(bank["downstream_readback"]["state"], "OPEN")

    def test_acceptance_requires_a_commit_that_holds_the_bank(self):
        for commit, reason in ((None, "commit_unidentified"),
                               ("", "commit_unidentified"),
                               ("d1906a611a", "commit_unidentified"),
                               ("D" * 40, "commit_unidentified"),
                               ("0" * 40, "commit_unreadable")):
            bank = copy.deepcopy(self.__class__.bank)
            state = arrow_bank.accept(bank, self.receipt_for(bank, commit=commit))
            self.assertEqual(state, "OPEN", "commit %r accepted" % (commit,))
            self.assertEqual(bank["acceptance"]["state"], "OPEN")
            self.assertEqual(bank["acceptance"]["reason"], reason)
            self.assertEqual(bank["downstream_readback"]["state"], "OPEN")
            self.assertIsNone(bank["downstream_readback"]["commit"])
            self.assertEqual(bank["downstream_readback"]["checkout"],
                             arrow_bank.SURFACE_CHECKOUT)

        bank = copy.deepcopy(self.__class__.bank)
        self.assertEqual(bank["candidate_sha256"], arrow_bank.candidate_digest(bank))
        state = arrow_bank.accept(bank, self.receipt_for(bank),
                                  read_commit_sha=lambda commit: "f" * 64)
        self.assertEqual(state, "OPEN")
        self.assertEqual(bank["acceptance"]["reason"], "commit_bank_digest_mismatch")
        self.assertEqual(bank["downstream_readback"]["state"], "OPEN")

        carried = copy.deepcopy(self.__class__.bank)
        headless = self.receipt_for(carried)
        del headless["commit"]
        state = arrow_bank.accept(carried, headless,
                                  read_commit_sha=lambda commit: arrow_bank.bank_sha(carried))
        self.assertEqual(state, "OPEN", "a receipt without a revision cannot accept")
        self.assertEqual(carried["acceptance"]["reason"], "commit_unidentified")

    def test_a_commit_without_the_bank_leaves_the_bank_open(self):
        """A complete receipt naming a commit that lacks the bank stays OPEN.

        The named commit is real, so the object type passes; only the readback of
        its payload can tell that these bytes are not committed there. An
        injected reader answering with the candidate's own digest is an
        additional check, never a substitute, so it cannot accept either.
        """
        self.assertEqual(git_object_type(BANKLESS_COMMIT), "commit")
        with self.assertRaises(AssertionError):
            committed_bank_bytes(BANKLESS_COMMIT)
        with self.assertRaises(arrow_bank.BankError) as caught:
            arrow_bank.commit_bank_sha(BANKLESS_COMMIT)
        self.assertEqual(caught.exception.code, "commit_unreadable")

        receipt = self.receipt_for(self.bank, commit=BANKLESS_COMMIT)
        self.assertEqual(receipt["candidate_sha256"], arrow_bank.candidate_digest(self.bank))
        self.assertEqual(receipt["bank_sha256"], arrow_bank.bank_sha(self.bank))
        asked = []

        def vouching_reader(commit):
            asked.append(commit)
            return arrow_bank.bank_sha(self.bank)

        self.assertEqual(arrow_bank.accept(self.bank, receipt, read_commit_sha=vouching_reader),
                         "OPEN")
        self.assertEqual(self.bank["acceptance"]["state"], "OPEN")
        self.assertEqual(self.bank["acceptance"]["reason"], "commit_unreadable")
        readback = self.bank["downstream_readback"]
        self.assertEqual(readback["state"], "OPEN")
        self.assertIsNone(readback["commit"])
        self.assertEqual(readback["checkout"], arrow_bank.SURFACE_CHECKOUT)
        self.assertEqual(readback["candidate_sha256"], receipt["candidate_sha256"])
        self.assertEqual(readback["bank_sha256"], receipt["bank_sha256"])
        self.assertEqual(asked, [], "a reader must not stand in for the readback")
        self.assertIsNone(arrow_bank.verdict_problem(self.bank))
        self.assertEqual(self.reopened_copy(), self.bank)

    def test_a_git_replacement_cannot_supply_a_missing_bank(self):
        """A local refs/replace entry cannot answer a readback for the bankless commit.

        The fixture repository commits the frozen bank once, so the replacement
        really does make plain git serve it under the bankless name; the module
        and the independent reader both disable replacements and must refuse.
        """
        with tempfile.TemporaryDirectory() as directory:
            root, bankless, with_bank, path = fixture_repo(directory)
            self.assertEqual(git_object_type(bankless, root), "commit")
            self.assertEqual(git_object_type(with_bank, root), "commit")
            self.assertEqual(git_at(root, "rev-parse", "refs/replace/%s" % bankless)
                             .decode("ascii").strip(), with_bank)
            # Adverse control: honouring the replacement resolves the missing bank,
            # so the refusal below is about the reader, not about an empty fixture.
            honoured = git_at(root, "cat-file", "blob", "%s:%s" % (bankless, BANK_REPO_PATH),
                              replacements=True)
            self.assertEqual(honoured, BANK_PATH.read_bytes())
            with self.assertRaises(AssertionError):
                git_at(root, "cat-file", "blob", "%s:%s" % (bankless, BANK_REPO_PATH))

            # The type read succeeds either way, so the payload read has to refuse.
            self.assertEqual(arrow_bank.object_type(bankless, path), "commit")
            with self.assertRaises(arrow_bank.BankError) as caught:
                arrow_bank.commit_bank_sha(bankless, path)
            self.assertEqual(caught.exception.code, "commit_unreadable")
            frozen = json.loads(BANK_PATH.read_text(encoding="utf-8"))
            self.assertEqual(arrow_bank.commit_bank_sha(with_bank, path),
                             bank_payload_digest(frozen))

    def test_readback_ignores_an_inherited_repository_environment(self):
        """A commit in another repository cannot answer for this bank, whatever the env says.

        The disposable repository commits the identical bank blob at the same
        repository path, so an unisolated readback would resolve that foreign
        name and recompute this bank's own digest from it. The control shows the
        environment it is handed really does resolve the name and serve the
        payload, so the refusal below is about isolation rather than an empty
        fixture; the module then refuses the foreign commit, still reads the
        reviewed revision, and runs git in an environment with none of those
        variables.

        The second part poisons every name the module strips at once - the common
        directory and namespace of the foreign repository, a broken inherited
        configuration and the caller's configuration directory - and an
        unisolated read can then answer nothing at all while the module still
        reads the reviewed revision. The last part measures the other half of the
        claim: the repository a readback names keeps every file, ref, index and
        object name it had, across the type probe, the payload read and an
        acceptance.
        """
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            redirect = disposable_repository(base / "redirect", "redirect\n")
            path = redirect / BANK_REPO_PATH
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(BANK_PATH.read_bytes())
            git_at(redirect, "add", BANK_REPO_PATH)
            git_at(redirect, "commit", "-q", "-m", "with the bank")
            foreign = git_at(redirect, "rev-parse", "HEAD").decode("ascii").strip()
            self.assertNotEqual(foreign, FROZEN_COMMIT)
            self.assertNotEqual(git_outcome(SURFACE, "cat-file", "-t", foreign).returncode, 0,
                                "the foreign commit must not resolve in this checkout")

            alternate = disposable_repository(base / "alternate", "alternate repository\n")
            repository_poison = poisoned_environment(redirect, redirect, alternate)
            with inherited_environment(repository_poison):
                control = control_environment(repository_poison)
                resolved = naive_git(SURFACE, "cat-file", "-t", foreign, env=control)
                self.assertEqual(resolved.returncode, 0)
                self.assertEqual(resolved.stdout.decode("ascii").strip(), "commit")
                self.assertEqual(naive_git(SURFACE, "cat-file", "blob",
                                           "%s:%s" % (foreign, BANK_REPO_PATH),
                                           env=control).stdout,
                                 BANK_PATH.read_bytes())

                with self.assertRaises(arrow_bank.BankError) as caught:
                    arrow_bank.object_type(foreign)
                self.assertEqual(caught.exception.code, "commit_unreadable")
                with self.assertRaises(arrow_bank.BankError) as caught:
                    arrow_bank.commit_bank_sha(foreign)
                self.assertEqual(caught.exception.code, "commit_unreadable")

                bank = copy.deepcopy(self.__class__.bank)
                self.assertEqual(arrow_bank.accept(bank, self.receipt_for(bank, commit=foreign),
                                                   read_commit_sha=lambda name: "f" * 64), "OPEN")
                self.assertEqual(bank["acceptance"]["reason"], "commit_unreadable")
                self.assertEqual(bank["downstream_readback"]["state"], "OPEN")
                self.assertIsNone(bank["downstream_readback"]["commit"])

                # The legitimate read still names the reviewed revision and its payload.
                self.assertEqual(arrow_bank.object_type(FROZEN_COMMIT), "commit")
                self.assertEqual(arrow_bank.commit_bank_sha(FROZEN_COMMIT),
                                 arrow_bank.bank_sha(self.bank))

                env = arrow_bank.git_environment()
                self.assertFalse(set(env) & set(GIT_POISON_KEYS))
                self.assertEqual(env["GIT_CONFIG_NOSYSTEM"], "1")
                self.assertEqual(env["GIT_CONFIG_GLOBAL"], os.devnull)
                self.assertEqual(env["GIT_CONFIG_SYSTEM"], os.devnull)
                self.assertEqual(env["GIT_NO_REPLACE_OBJECTS"], "1")
                self.assertEqual(env["GIT_OPTIONAL_LOCKS"], "0")

            # Every name the module strips, poisoned at once: the common directory,
            # the namespace and the ceiling of the foreign repository, the caller's
            # configuration directory, a broken inherited configuration and the
            # excludes file both counted and quoted configuration name.
            helper = base / "helper"
            (helper / "xdg" / "git").mkdir(parents=True)
            (helper / "broken.config").write_text("[broken\n", encoding="utf-8")
            (helper / "ignore").write_text("README\n", encoding="utf-8")
            (helper / "xdg" / "git" / "config").write_text("[broken\n", encoding="utf-8")
            home_config = helper / ".config" / "git"
            home_config.mkdir(parents=True)
            (home_config / "attributes").write_text("*.json text\n", encoding="utf-8")
            poison = {**poisoned_request_environment(redirect, redirect, alternate, helper),
                      "HOME": str(helper)}
            redirect_repository = repository_environment(redirect)
            with inherited_environment(poison):
                env = arrow_bank.git_environment()
                self.assertEqual(env["HOME"], str(helper))
                self.assertEqual(tuple(arrow_bank.GIT_SOURCE_VARIABLES), GIT_SOURCE_KEYS)
                self.assertEqual(tuple(arrow_bank.GIT_SOURCE_PREFIXES), GIT_SOURCE_PREFIXES)
                self.assertFalse(set(env) & (set(GIT_SOURCE_KEYS) - set(GIT_PINNED_KEYS)),
                                 "no stripped name may survive in the readback environment")
                for key in GIT_PINNED_KEYS:
                    self.assertNotEqual(env[key], poison[key], key)
                self.assertFalse([key for key in env if key.startswith(GIT_SOURCE_PREFIXES)],
                                 "no counted configuration key may survive")
                for key, expected in (("GIT_CONFIG_NOSYSTEM", "1"),
                                      ("GIT_CONFIG_GLOBAL", os.devnull),
                                      ("GIT_CONFIG_SYSTEM", os.devnull),
                                      ("GIT_ATTR_NOSYSTEM", "1"),
                                      ("GIT_NO_REPLACE_OBJECTS", "1"),
                                      ("GIT_OPTIONAL_LOCKS", "0"),
                                      ("GIT_TERMINAL_PROMPT", "0")):
                    self.assertEqual(env[key], expected, key)

                # Unisolated, that environment answers nothing; the module still reads.
                # The repository is held constant - the one the foreign commit came
                # from - so the broken inherited configuration is what fails this read.
                self.assertEqual(
                    naive_git(SURFACE, "cat-file", "-t", foreign,
                              env=control_environment(repository=redirect_repository))
                    .stdout.decode("ascii").strip(), "commit")
                self.assertNotEqual(
                    naive_git(SURFACE, "cat-file", "-t", foreign,
                              env=control_environment(poison,
                                                      repository=redirect_repository)).returncode,
                    0, "the inherited configuration must fail the unisolated read")
                self.assertEqual(arrow_bank.object_type(FROZEN_COMMIT), "commit")
                self.assertEqual(arrow_bank.commit_bank_sha(FROZEN_COMMIT),
                                 arrow_bank.bank_sha(self.bank))

            # The common directory alone is enough to misdirect an unisolated read:
            # with the repository left to git's own discovery this checkout answers,
            # and one inherited common directory pointing into another repository
            # stops it answering. The module strips that name and still reads.
            discovered = control_environment(repository={})
            self.assertEqual(naive_git(SURFACE, "cat-file", "-t", FROZEN_COMMIT,
                                       env=discovered).stdout.decode("ascii").strip(), "commit")
            misdirected = control_environment({"GIT_COMMON_DIR": str(redirect / ".git")},
                                              repository={})
            self.assertNotEqual(naive_git(SURFACE, "cat-file", "-t", FROZEN_COMMIT,
                                          env=misdirected).returncode, 0,
                                "a foreign common directory must fail the unisolated read")
            with inherited_environment({"GIT_COMMON_DIR": str(redirect / ".git")}):
                self.assertEqual(arrow_bank.object_type(FROZEN_COMMIT), "commit")

            # A readback writes nothing: the repository it reads keeps its state.
            root, _bankless, with_bank, bank_path = fixture_repo(base / "readback")
            before = repository_state(root)
            self.assertEqual(arrow_bank.object_type(with_bank, bank_path), "commit")
            self.assertEqual(arrow_bank.commit_bank_sha(with_bank, bank_path),
                             arrow_bank.bank_sha(self.bank))
            self.assertEqual(repository_state(root), before,
                             "a readback must not write the repository it reads")

            surface = repository_state(SURFACE)
            accepted = copy.deepcopy(self.__class__.bank)
            receipt = self.receipt_for(accepted, commit=FROZEN_COMMIT)
            self.assertEqual(arrow_bank.accept(accepted, receipt), "ACCEPTED")
            self.assertEqual(repository_state(SURFACE), surface,
                             "an acceptance must not write the repository it reads")

    def test_fixture_repo_ignores_outer_git_environment(self):
        """The fixture repository is built where the helper was called, not where the env points.

        The repository, index and primary object directory point to a disposable
        redirect repository. A separate disposable alternate holds a commit the
        fixture and the redirect lack. Three work-tree variants are exercised -
        the outer repository's own work tree, the fixture named as the work tree
        while the repository stays outside it, and the fixture nested inside a
        disposable work tree whose .git is its closest ancestor. In the first two
        an unisolated helper leaves the fixture with no .git of its own and no
        ancestor repository, so a bank read there refuses with repository_absent;
        in the third its closest ancestor is the outer repository. The isolated
        helper commits the fixture's blob and completes the replacement while
        each designated repository keeps its HEAD, refs, index, config and every
        .git file digest. An unisolated read finds the foreign commit through
        the alternate alone. The fixture and readback helpers refuse it. The
        unisolated fixture steps and a failing add write to the redirect.
        """
        for variant in ("outer", "inner", "enclosing"):
            with self.subTest(work_tree=variant), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                witnesses = {}
                if variant == "enclosing":
                    outer = disposable_repository(base / "outer", "enclosing repository\n")
                    fixture = outer / "fixture"
                    redirect = base / "redirect"
                    work_tree = outer
                    witnesses["outer"] = outer
                else:
                    fixture = base / "fixture"
                    fixture.mkdir()
                    redirect = (fixture / "nested") if variant == "inner" else (base / "redirect")
                    work_tree = fixture if variant == "inner" else redirect
                disposable_repository(redirect, "%s repository\n" % variant)
                witnesses["redirect"] = redirect
                alternate = disposable_repository(base / "alternate", "alternate-only commit\n")
                foreign = git_at(alternate, "rev-parse", "HEAD").decode("ascii").strip()
                poison = poisoned_environment(redirect, work_tree, alternate)

                self.assertFalse((fixture / ".git").exists())
                before = {role: repository_state(repo) for role, repo in witnesses.items()}
                with inherited_environment(poison):
                    root, bankless, with_bank, path = fixture_repo(fixture)
                    self.assertEqual(root, fixture)
                    self.assertEqual(path, fixture / BANK_REPO_PATH)
                    self.assertTrue((fixture / ".git").is_dir())
                    self.assertEqual(git_at(root, "rev-parse", "HEAD").decode("ascii").strip(),
                                     with_bank)
                    self.assertEqual(git_at(root, "rev-parse", "refs/replace/%s" % bankless)
                                     .decode("ascii").strip(), with_bank)
                    self.assertEqual(git_at(root, "cat-file", "blob",
                                            "%s:%s" % (with_bank, BANK_REPO_PATH)),
                                     BANK_PATH.read_bytes())
                    self.assertNotEqual(git_outcome(root, "cat-file", "blob",
                                                    "%s:%s" % (bankless, BANK_REPO_PATH)).returncode,
                                        0, "the bankless commit must not carry the bank")
                    # The module names the fixture too, not the repository the env names.
                    self.assertEqual(arrow_bank.object_type(bankless, path), "commit")
                    self.assertEqual(arrow_bank.object_type(with_bank, path), "commit")
                    self.assertEqual(arrow_bank.commit_bank_sha(with_bank, path),
                                     arrow_bank.bank_sha(self.bank))
                    with self.assertRaises(arrow_bank.BankError) as caught:
                        arrow_bank.commit_bank_sha(bankless, path)
                    self.assertEqual(caught.exception.code, "commit_unreadable")

                alternate_key = "GIT_ALTERNATE_OBJECT_DIRECTORIES"
                clean_control = control_environment(repository={})
                probe = ("cat-file", "-t", foreign)
                for repo in (root, *witnesses.values()):
                    self.assertNotEqual(naive_git(repo, *probe, env=clean_control).returncode, 0,
                                        "the foreign commit must be absent without the alternate")
                alternate_control = {**clean_control, alternate_key: poison[alternate_key]}
                resolved = naive_git(root, *probe, env=alternate_control)
                self.assertEqual(resolved.returncode, 0, resolved.stderr)
                self.assertEqual(resolved.stdout, b"commit\n")
                with mock.patch.dict(os.environ, alternate_control, clear=True):
                    self.assertNotEqual(git_outcome(root, *probe).returncode, 0,
                                        "the fixture Git helper must refuse the alternate-only commit")
                    with self.assertRaises(arrow_bank.BankError) as caught:
                        arrow_bank.object_type(foreign, path)
                    self.assertEqual(caught.exception.code, "commit_unreadable")

                for role, repo in witnesses.items():
                    self.assertEqual(repository_state(repo), before[role],
                                     f"the isolated helper must leave the {role} repository unchanged")

                # The control: the same steps, handed the case's poison over a clean
                # baseline. Its own directory takes the fixture's place, so the work-tree
                # variant is the same one: its own directory, the outer work tree, or the
                # enclosing tree.
                naive = base / "naive"
                naive_work_tree = work_tree
                if variant == "inner":
                    naive_work_tree = naive
                sentinel_before = repository_fingerprint(control_sentinel())
                steps = naive_fixture_steps(
                    naive, control_environment(
                        poisoned_environment(redirect, naive_work_tree, alternate)))
                self.assertEqual(repository_fingerprint(control_sentinel()), sentinel_before,
                                 "the steps land in the repository the poison names, not the sentinel")
                self.assertFalse((naive / ".git").exists(),
                                 "the unisolated helper creates no repository where it was called")
                written = repository_state(redirect)
                self.assertNotEqual(written, before["redirect"],
                                    "the unisolated helper writes the repository the env names")
                self.assertNotEqual(written["config"], before["redirect"]["config"],
                                    "the unisolated configuration write landed in the redirect")
                staged = git_at(redirect, "ls-files", "--stage").decode("ascii")
                if variant == "inner":
                    self.assertEqual(steps["add_bank"], 0)
                    self.assertIn(BANK_REPO_PATH, staged,
                                  "the unisolated add staged the bank into the redirect")
                else:
                    self.assertNotEqual(steps["add_bank"], 0,
                                        "the caller's work tree holds no such path")
                    self.assertNotIn(BANK_REPO_PATH, staged)

                # Where a bank path the helper never built would land, which is where
                # the fixture's own path stood until the helper built a repository there.
                self.assertEqual(arrow_bank.repo_root(fixture / BANK_REPO_PATH), fixture,
                                 "the helper built the repository where it was called")
                if variant == "enclosing":
                    self.assertEqual(arrow_bank.repo_root(outer / "sibling" / BANK_REPO_PATH),
                                     outer, "a bank path inside that work tree is answered by it")
                    missing = (naive / BANK_REPO_PATH,)
                else:
                    self.assertEqual([parent for parent in base.parents
                                      if (parent / ".git").exists()], [],
                                     "the control needs no enclosing repository")
                    missing = (base / "unbuilt" / BANK_REPO_PATH, naive / BANK_REPO_PATH)
                for unbuilt in missing:
                    with self.assertRaises(arrow_bank.BankError) as caught:
                        arrow_bank.repo_root(unbuilt)
                    self.assertEqual(caught.exception.code, "repository_absent", str(unbuilt))

                # The second control: the same environment, given to a failing add.
                control = base / "control"
                control.mkdir()
                (control / "a_good.txt").write_text("brand-new-blob\n", encoding="utf-8")
                (control / "z_bad.txt").write_text("filtered\n", encoding="utf-8")
                (control / ".gitattributes").write_text("z_bad.txt filter=broken\n",
                                                        encoding="utf-8")
                git_at(redirect, "config", "filter.broken.clean", "exit 3")
                git_at(redirect, "config", "filter.broken.required", "true")
                poisoned = repository_state(redirect)

                failed = naive_git(control, "add", "a_good.txt", "z_bad.txt",
                                   env=control_environment(
                                       poisoned_environment(redirect, control, alternate)))
                self.assertNotEqual(failed.returncode, 0,
                                    "the unisolated add has to fail for this control")
                written = repository_state(redirect)
                self.assertNotEqual(written, poisoned,
                                    "an unisolated add writes the repository the env names")
                added = sorted(set(written["files"]) - set(poisoned["files"]))
                objects = [name for name in added if name.startswith("objects/")]
                self.assertTrue(objects, "the failed add left no object behind")
                git_dir = Path(written["git_dir"])
                payloads = [zlib.decompress((git_dir / name).read_bytes()) for name in objects]
                self.assertTrue(any(payload.startswith(b"blob ") and
                                    payload.endswith(b"brand-new-blob\n") for payload in payloads),
                                "the failed add did not carry the fixture's bytes")
                self.assertEqual(written["head"], poisoned["head"])
                self.assertEqual(written["head_commit"], poisoned["head_commit"])
                self.assertEqual(written["refs"], poisoned["refs"])
                self.assertEqual(written["index"], poisoned["index"])
                self.assertEqual(written["config"], poisoned["config"])

    def test_fixture_repo_ignores_the_home_and_config_environment(self):
        """A poisoned home, configuration directory or injected config stays outside both.

        Git reads three things outside the repository a caller names: the global
        configuration under $HOME or $XDG_CONFIG_HOME, the default excludes file
        beside it and the default attributes file. An excludes entry naming
        README stops `git add README` outright, a `working-tree-encoding`
        attribute refuses the bank's own JSON path, a broken configuration line
        fails every call that parses it, and the counted and quoted configuration
        carry a setting of their own. Each poison is run against a disposable
        repository first, so the drift is measured rather than assumed; the fixed
        helper then builds the fixture repository and the module reads the frozen
        commit back under the same poison.
        """
        for poison_name in ("home", "xdg", "attributes", "config_count",
                            "config_parameters", "combined"):
            with self.subTest(poison=poison_name), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                paths = poisoned_home(base)
                ignore = paths["home"] / ".config" / "git" / "ignore"
                poison = {}
                if poison_name == "home":
                    poison["HOME"] = str(paths["home"])
                elif poison_name == "xdg":
                    poison["XDG_CONFIG_HOME"] = str(paths["excludes"])
                elif poison_name == "attributes":
                    poison["XDG_CONFIG_HOME"] = str(paths["attributes"])
                elif poison_name == "config_count":
                    poison["GIT_CONFIG_COUNT"] = "1"
                    poison["GIT_CONFIG_KEY_0"] = "core.excludesFile"
                    poison["GIT_CONFIG_VALUE_0"] = str(ignore)
                elif poison_name == "config_parameters":
                    poison["GIT_CONFIG_PARAMETERS"] = "'core.excludesFile'='%s'" % (ignore,)
                else:
                    poison["HOME"] = str(paths["home"])
                    poison["XDG_CONFIG_HOME"] = str(paths["broken"])
                    poison["GIT_CONFIG_COUNT"] = "1"
                    poison["GIT_CONFIG_KEY_0"] = "core.excludesFile"
                    poison["GIT_CONFIG_VALUE_0"] = str(ignore)
                    poison["GIT_CONFIG_PARAMETERS"] = "'core.excludesFile'='%s'" % (ignore,)

                # The control: a disposable repository, added to by a call that is handed
                # the poison over a clean baseline. Its own repository is named explicitly,
                # so the only thing the poison can still change is what the add does.
                control = base / "control"
                control.mkdir()
                git_at(control, "init", "-q", "--template=", ".")
                (control / "README").write_text("control\n", encoding="utf-8")
                (control / "bank.json").write_text("{}\n", encoding="utf-8")
                drift_poison = dict(poison)
                drift_poison.update(repository_environment(control))
                sentinel_before = repository_fingerprint(control_sentinel())
                drifted = naive_git(control, "add", "README", "bank.json",
                                    env=control_environment(drift_poison))
                self.assertNotEqual(drifted.returncode, 0,
                                    "the poison has to change what an unisolated add does")
                self.assertEqual(repository_fingerprint(control_sentinel()), sentinel_before,
                                 "the designated control takes the write, not the sentinel")

                fixture = base / "fixture"
                fixture.mkdir()
                with inherited_environment(poison):
                    root, _bankless, with_bank, _path = fixture_repo(fixture)
                    self.assertEqual(git_at(root, "cat-file", "blob",
                                            "%s:%s" % (with_bank, BANK_REPO_PATH)),
                                     BANK_PATH.read_bytes())
                    self.assertNotEqual(git_at(root, "rev-parse", "--abbrev-ref", "HEAD")
                                        .decode("ascii").strip(), "poisoned",
                                        "the helper must not take the caller's default branch")
                    env = fixture_git_environment()
                    self.assertEqual(env["HOME"], str(isolated_home()))
                    self.assertNotEqual(env["HOME"], poison.get("HOME"))
                    self.assertEqual(env["GIT_CONFIG_GLOBAL"], os.devnull)
                    self.assertEqual(env["GIT_CONFIG_SYSTEM"], os.devnull)
                    self.assertEqual(env["GIT_CONFIG_NOSYSTEM"], "1")
                    self.assertEqual(env["GIT_ATTR_NOSYSTEM"], "1")
                    self.assertFalse(set(env) & (set(poison) - {"HOME"}))
                    self.assertFalse([key for key in env if key.startswith(GIT_SOURCE_PREFIXES)])

                    # The module reads the frozen commit under the same poison.
                    self.assertEqual(arrow_bank.object_type(FROZEN_COMMIT), "commit")
                    self.assertEqual(arrow_bank.commit_bank_sha(FROZEN_COMMIT),
                                     arrow_bank.bank_sha(self.bank))
                    if poison_name == "combined":
                        # Discovery from this checkout answers on its own, so the broken
                        # inherited configuration is what fails this read.
                        self.assertEqual(
                            naive_git(SURFACE, "cat-file", "-t", FROZEN_COMMIT,
                                      env=control_environment(repository={}))
                            .stdout.decode("ascii").strip(), "commit")
                        self.assertNotEqual(
                            naive_git(SURFACE, "cat-file", "-t", FROZEN_COMMIT,
                                      env=control_environment(poison, repository={})).returncode,
                            0, "the inherited configuration must fail that read")

    def test_fixture_repo_ignores_the_caller_template(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            template = base / "template"
            template.mkdir()
            marker = "fixture-template-marker"
            (template / marker).write_bytes(b"caller template\n")
            poison = {"GIT_TEMPLATE_DIR": str(template)}

            control = base / "control"
            control.mkdir()
            initialized = naive_git(control, "init", "-q", ".",
                                    env=control_environment(poison, repository={}))
            self.assertEqual(initialized.returncode, 0, initialized.stderr)
            self.assertEqual((control / ".git" / marker).read_bytes(), b"caller template\n")

            with inherited_environment(poison), mock.patch(
                    __name__ + ".git_at", wraps=git_at) as fixture_git:
                root, _bankless, _with_bank, _path = fixture_repo(base / "fixture")
                self.assertNotIn("GIT_TEMPLATE_DIR", fixture_git_environment())
            self.assertEqual(fixture_git.call_args_list[0],
                             mock.call(root, "init", "-q", "--template=", "."))
            self.assertFalse((root / ".git" / marker).exists())

    def test_control_ignores_ambient_git_common_dir(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            target = disposable_repository(base / "target", "control target\n")
            sentinel = disposable_repository(base / "sentinel", "ambient sentinel\n")
            sentinel_before = repository_state(sentinel)
            common_dir = {"GIT_COMMON_DIR": str(sentinel / ".git")}
            broken = base / "broken.config"
            broken.write_text("[broken\n", encoding="utf-8")
            ambient = {**common_dir, "GIT_CONFIG_SYSTEM": str(broken),
                       "GIT_CONFIG_NOSYSTEM": "0", "GIT_ATTR_NOSYSTEM": "0"}
            repository = repository_environment(target)

            with inherited_environment(ambient):
                env = control_environment(repository=repository)
                self.assertEqual(env["HOME"], str(control_home()))
                self.assertEqual(env["GIT_CONFIG_SYSTEM"], os.devnull)
                self.assertEqual(env["GIT_CONFIG_NOSYSTEM"], "1")
                self.assertEqual(env["GIT_ATTR_NOSYSTEM"], "1")
                wrote = naive_git(target, "config", "--local", "arrow.bank.control", "target",
                                  env=env)
                self.assertEqual(wrote.returncode, 0, wrote.stderr)
            self.assertEqual(repository_state(sentinel), sentinel_before)
            self.assertNotIn("GIT_COMMON_DIR", env)
            self.assertEqual(git_at(target, "config", "--local", "--get", "arrow.bank.control"),
                             b"target\n")

            # An explicitly supplied common directory redirects the same write.
            wrote = naive_git(target, "config", "--local", "arrow.bank.control", "sentinel",
                              env=control_environment(common_dir, repository=repository))
            self.assertEqual(wrote.returncode, 0, wrote.stderr)
            self.assertNotEqual(repository_state(sentinel)["config"], sentinel_before["config"])
            self.assertEqual(git_at(sentinel, "config", "--local", "--get", "arrow.bank.control"),
                             b"sentinel\n")

    def test_control_environment_cannot_write_outside_the_disposable_fixture(self):
        """The three writable controls reach the repository their case names, and no other.

        A disposable working directory does not confine a call that inherits
        repository names, so each control is handed an environment this file
        builds: a clean baseline, a disposable home and a separate disposable
        sentinel, with the case's poison laid over it. Every control still shows
        what it is there to show - the fixture steps land in the repository the
        poison names and leave their own directory without a repository, the
        failing add still fails and still leaves its blob in the designated
        repository, and the drifted add still refuses. Around all of them, and
        around the isolated fixture and its readback, the sentinel keeps its
        index, object store and configuration byte for byte. The last part points
        the same unisolated runner at one more disposable repository on purpose,
        so the fingerprint above is known to report a write when one happens.
        """
        base = Path(tempfile.mkdtemp(prefix="arrow-bank-controls-"))
        self.addCleanup(shutil.rmtree, str(base), True)
        sentinel = control_sentinel()
        sentinel_before = repository_fingerprint(sentinel)

        # The shell that ran the suite names one repository, and the baseline is
        # built here rather than read from it.
        with inherited_environment(repository_environment(sentinel)):
            with inherited_environment({"GIT_DIR": str(base / "nowhere" / ".git")}):
                self.assertEqual(control_environment()["GIT_DIR"], str(sentinel / ".git"),
                                 "the baseline names the sentinel, not what this process exports")

            # 1. The fixture steps, poisoned into one designated disposable repository.
            redirect = disposable_repository(base / "redirect", "redirect repository\n")
            alternate = disposable_repository(base / "alternate", "alternate repository\n")
            before = repository_state(redirect)
            naive = base / "naive"
            steps = naive_fixture_steps(
                naive, control_environment(poisoned_environment(redirect, naive, alternate)))
            self.assertEqual(steps["commit"], 0,
                             "the repository the poison names takes the fixture's commit")
            self.assertFalse((naive / ".git").exists(),
                             "the control creates no repository where it was called")
            written = repository_state(redirect)
            self.assertNotEqual(written["head_commit"], before["head_commit"],
                                "the steps commit into the repository the poison names")
            self.assertIn(BANK_REPO_PATH, git_at(redirect, "ls-files").decode("utf-8"),
                          "the designated repository holds the bank the steps added")
            self.assertEqual(repository_fingerprint(sentinel), sentinel_before,
                             "the fixture steps never reach the sentinel")

            # 2. The failing add, against the same designated repository.
            add_control = base / "add_control"
            add_control.mkdir()
            (add_control / "a_good.txt").write_text("brand-new-blob\n", encoding="utf-8")
            (add_control / "z_bad.txt").write_text("filtered\n", encoding="utf-8")
            (add_control / ".gitattributes").write_text("z_bad.txt filter=broken\n",
                                                        encoding="utf-8")
            git_at(redirect, "config", "filter.broken.clean", "exit 3")
            git_at(redirect, "config", "filter.broken.required", "true")
            staged = repository_state(redirect)
            failed = naive_git(add_control, "add", "a_good.txt", "z_bad.txt",
                               env=control_environment(
                                   poisoned_environment(redirect, add_control, alternate)))
            self.assertNotEqual(failed.returncode, 0,
                                "the unisolated add has to fail for this control")
            written = repository_state(redirect)
            added = sorted(set(written["files"]) - set(staged["files"]))
            objects = [name for name in added if name.startswith("objects/")]
            self.assertTrue(objects,
                            "the failed add left no object in the designated repository")
            payloads = [zlib.decompress((Path(written["git_dir"]) / name).read_bytes())
                        for name in objects]
            self.assertTrue(any(payload.startswith(b"blob ") and
                                payload.endswith(b"brand-new-blob\n") for payload in payloads),
                            "the failed add did not carry the fixture's bytes")
            self.assertEqual(written["head_commit"], staged["head_commit"])
            self.assertEqual(repository_fingerprint(sentinel), sentinel_before,
                             "the failing add never reaches the sentinel")

            # 3. The drifted add: the poison is a home whose excludes file refuses the
            # fixture's own path, and the repository is still the designated one.
            drift_control = base / "drift_control"
            drift_control.mkdir()
            git_at(drift_control, "init", "-q", "--template=", ".")
            (drift_control / "README").write_text("control\n", encoding="utf-8")
            (drift_control / "bank.json").write_text("{}\n", encoding="utf-8")
            drift_poison = {"HOME": str(poisoned_home(base / "homes")["home"])}
            drift_poison.update(repository_environment(drift_control))
            drifted = naive_git(drift_control, "add", "README", "bank.json",
                                env=control_environment(drift_poison))
            self.assertNotEqual(drifted.returncode, 0,
                                "the poison has to change what an unisolated add does")
            staged_paths = git_at(drift_control, "ls-files").decode("utf-8").split()
            self.assertNotIn("README", staged_paths,
                             "the poisoned excludes file refused that path in the designated control")
            self.assertIn("bank.json", staged_paths,
                          "the designated control, not the sentinel, took the rest of the add")
            self.assertEqual(repository_fingerprint(sentinel), sentinel_before,
                             "the drifted add never reaches the sentinel")

            # 4. The isolated fixture and its readback under the same caller names.
            fixture = base / "fixture"
            fixture.mkdir()
            root, bankless, with_bank, path = fixture_repo(fixture)
            self.assertEqual(root, fixture)
            self.assertEqual(arrow_bank.object_type(with_bank, path), "commit")
            self.assertEqual(arrow_bank.commit_bank_sha(with_bank, path),
                             arrow_bank.bank_sha(self.bank))
            with self.assertRaises(arrow_bank.BankError) as caught:
                arrow_bank.commit_bank_sha(bankless, path)
            self.assertEqual(caught.exception.code, "commit_unreadable")
            self.assertEqual(repository_fingerprint(sentinel), sentinel_before,
                             "the isolated fixture and its readback never reach the sentinel")

        # What the fingerprint would have reported had any of those calls followed
        # the caller's repository names: one more disposable repository, reached on
        # purpose by the same unisolated runner, and the fingerprint moves with the
        # index and the object store it took.
        legacy = disposable_repository(base / "legacy", "legacy repository\n")
        legacy_before = repository_fingerprint(legacy)
        copy_at = base / "legacy_control"
        copy_at.mkdir()
        (copy_at / "a_good.txt").write_text("legacy-blob\n", encoding="utf-8")
        followed = naive_git(copy_at, "add", "a_good.txt",
                             env=control_environment(
                                 repository=repository_environment(legacy)))
        self.assertEqual(followed.returncode, 0,
                         "the inherited names have to reach the repository they name")
        written = repository_fingerprint(legacy)
        self.assertNotEqual(written["index"], legacy_before["index"],
                            "the inherited names stage into the repository they name")
        self.assertNotEqual(sorted(name for name in written if name.startswith("objects/")),
                            sorted(name for name in legacy_before if name.startswith("objects/")),
                            "the inherited names write an object into the repository they name")
        self.assertEqual(written["config"], legacy_before["config"],
                         "the fingerprint moves with the index and the object store alone")
        self.assertEqual(repository_fingerprint(sentinel), sentinel_before,
                         "the contrast is pointed at its own repository, never the sentinel")

    def test_config_witness_resolves_the_file_a_linked_worktree_shares(self):
        """The config witness is the shared file git names, not a file beside HEAD.

        The disposable repository has a linked work tree checked out at the bank
        commit, so the bank path exists there and a readback has somewhere to
        run. The work tree's own administrative directory holds no configuration:
        git answers `--git-path config` with the common directory's file, which
        this file resolves through the isolated reader and hashes on its own. The
        witness has to report that digest, the primary work tree has to name the
        same file, and a listing of the work tree's own directory has to carry no
        configuration at all - the state a witness built from that listing would
        report, as nothing, before and after any write.
        """
        base = Path(tempfile.mkdtemp(prefix="arrow-bank-linked-"))
        self.addCleanup(shutil.rmtree, str(base), True)
        primary, linked, with_bank, path = linked_worktree_repository(base)
        self.assertEqual(bank_payload_digest(json.loads(path.read_text(encoding="utf-8"))),
                         arrow_bank.bank_sha(self.bank),
                         "the linked work tree holds the bank the receipt names")

        own = Path(git_at(linked, "rev-parse", "--path-format=absolute",
                          "--absolute-git-dir").decode("utf-8").strip())
        common = Path(git_at(linked, "rev-parse", "--path-format=absolute",
                             "--git-common-dir").decode("utf-8").strip())
        shared = resolved_config(linked)

        self.assertTrue((linked / ".git").is_file(),
                        "a linked work tree keeps its repository in a file")
        self.assertEqual(own.parent.resolve(), (common / "worktrees").resolve(),
                         "it has an administrative directory of its own")
        self.assertEqual(Path(own / (own / "commondir").read_text(encoding="utf-8").strip())
                         .resolve(), common.resolve(),
                         "which names the common directory as the shared one")
        self.assertEqual(shared.resolve(), (common / "config").resolve(),
                         "so the configuration it reads is the shared file")
        self.assertFalse((own / "config").exists(),
                         "the work tree's own directory holds no configuration")
        self.assertNotIn("config", repository_state(linked)["files"],
                         "a listing of that directory cannot carry its digest")

        self.assertEqual(resolved_config(primary).resolve(), shared.resolve(),
                         "both work trees read the same configuration file")
        self.assertEqual(repository_state(linked)["config"], digest(shared.read_bytes()))
        self.assertEqual(repository_state(primary)["config"], digest(shared.read_bytes()))
        self.assertEqual(repository_state(linked)["git_dir"], str(own))
        self.assertEqual(arrow_bank.commit_bank_sha(with_bank, path),
                         arrow_bank.bank_sha(self.bank))

    def test_config_witness_moves_only_when_the_shared_file_changes(self):
        """A readback and an accept here keep the shared file; one write moves the witness.

        Both read-only arms are measured against the repository they could write:
        the bank is read back in the linked work tree, and the acceptance runs with
        the module's own bank path bound to that work tree, so the module reads the
        receipt's commit out of this disposable repository instead of the checkout
        the suite runs in. The witness of that repository keeps the digest those
        bytes were resolved to by hand. A harmless value is then written from the
        linked work tree - git puts it in the common file both work trees read -
        and the same witness has to move to the new bytes while HEAD, refs and the
        index stay put. The per-work-tree listing is the contrast: it carries no
        configuration before or after the write, which is how a read-only check
        compared nothing with nothing.
        """
        base = Path(tempfile.mkdtemp(prefix="arrow-bank-linked-config-"))
        self.addCleanup(shutil.rmtree, str(base), True)
        primary, linked, with_bank, path = linked_worktree_repository(base)
        shared = Path(git_at(linked, "rev-parse", "--path-format=absolute",
                             "--git-common-dir").decode("utf-8").strip()) / "config"
        before = repository_state(linked)

        self.assertEqual(arrow_bank.object_type(with_bank, path), "commit")
        self.assertEqual(arrow_bank.commit_bank_sha(with_bank, path),
                         arrow_bank.bank_sha(self.bank))
        with mock.patch.object(arrow_bank, "DEFAULT_BANK", path):
            bank = arrow_bank.reopen_bank(path)
            state = arrow_bank.accept(bank, self.receipt_for(bank, commit=with_bank))
        self.assertEqual(state, "ACCEPTED",
                         "the bank is accepted in the repository its receipt names")
        self.assertEqual(bank["downstream_readback"]["state"], "ACCEPTED")
        self.assertEqual(bank["downstream_readback"]["commit"], with_bank,
                         "the readback names the commit this repository holds")
        self.assertEqual(bank["downstream_readback"]["bank_sha256"],
                         arrow_bank.bank_sha(self.bank))
        self.assertEqual(repository_state(linked), before,
                         "a readback and an acceptance write nothing into this repository")
        self.assertEqual(repository_state(linked)["config"], digest(shared.read_bytes()))

        blind = repository_state(linked)["files"].get("config")
        git_at(linked, "config", "arrow.bank.witness", "harmless")
        self.assertEqual(git_at(primary, "config", "--get", "arrow.bank.witness")
                         .decode("utf-8").strip(), "harmless",
                         "the value landed in the file both work trees read")
        self.assertIn(b"witness = harmless", shared.read_bytes())
        written = repository_state(linked)
        shared_digest = digest(shared.read_bytes())
        self.assertNotEqual(shared_digest, before["config"])
        self.assertEqual(written, {**before, "config": shared_digest},
                         "the shared config write moves only its digest in the snapshot")
        self.assertIsNone(blind)
        self.assertEqual(written["files"].get("config"), blind,
                         "a witness built from the work tree's own directory cannot see it")

    def test_surface_config_witness_covers_the_worktree_it_runs_in(self):
        """The witness of this checkout answers with the file its own work tree reads.

        The expectation is built here instead of through the helper under test:
        git names the common directory, and the configuration is the file under
        it, hashed from the bytes this test reads itself. Whether that is the
        administrative directory's own file or the linked work tree's shared one
        is decided by the layout, and the file map has to carry a configuration in
        exactly the case where the administrative directory keeps one - so in a
        linked work tree the map cannot report the digest of the file that is
        read. Either way the digest has to survive an acceptance: that read-only
        claim is what this witness is there to check, and a missing value compared
        with a missing value would let a write into the shared file pass as no
        write.
        """
        state = repository_state(SURFACE)
        own = Path(git_at(SURFACE, "rev-parse", "--path-format=absolute",
                          "--absolute-git-dir").decode("utf-8").strip())
        common = Path(git_at(SURFACE, "rev-parse", "--path-format=absolute",
                             "--git-common-dir").decode("utf-8").strip())
        shared = common / "config"
        self.assertTrue(shared.is_file(), "the configuration git names has to be a real file")
        self.assertEqual(state["git_dir"], str(own))
        self.assertEqual(state["config"], digest(shared.read_bytes()),
                         "the witness hashes the file the common directory keeps")
        self.assertEqual("config" in state["files"], (own / "config").is_file(),
                         "the file map carries a configuration exactly when the "
                         "administrative directory keeps one")

        accepted = copy.deepcopy(self.__class__.bank)
        self.assertEqual(arrow_bank.accept(accepted,
                                           self.receipt_for(accepted, commit=FROZEN_COMMIT)),
                         "ACCEPTED")
        self.assertEqual(repository_state(SURFACE)["config"], state["config"],
                         "an acceptance is read-only, so the shared file keeps its bytes")

    def test_linked_worktree_fixture_keeps_inherited_repository_names_out(self):
        """The work tree is built where it was called, and answers with its own config.

        The caller's environment names a disposable redirect repository through
        GIT_DIR, GIT_INDEX_FILE and GIT_OBJECT_DIRECTORY, so a helper that
        honoured them would build the work tree inside it and read the
        configuration out of it. The isolated fixture writes nothing there,
        resolves the file under the directory it was called in and reads the bank
        through it; the unisolated runner, handed the same names, answers with
        the redirect's configuration instead.
        """
        base = Path(tempfile.mkdtemp(prefix="arrow-bank-linked-poison-"))
        self.addCleanup(shutil.rmtree, str(base), True)
        redirect = disposable_repository(base / "redirect", "redirect repository\n")
        before = repository_state(redirect)
        poison = repository_environment(redirect)
        with inherited_environment(poison):
            _primary, linked, with_bank, path = linked_worktree_repository(base)
            shared = resolved_config(linked)
            self.assertIn(base.resolve(), shared.resolve().parents,
                          "the fixture's configuration is under the directory it was built in")
            self.assertNotEqual(shared.resolve(), resolved_config(redirect).resolve())
            self.assertEqual(repository_state(linked)["config"], digest(shared.read_bytes()))
            self.assertEqual(arrow_bank.commit_bank_sha(with_bank, path),
                             arrow_bank.bank_sha(self.bank))
            naive = naive_git(linked, "rev-parse", "--path-format=absolute",
                              "--git-path", "config", env=control_environment(poison))
            self.assertEqual(naive.returncode, 0, naive.stderr.decode("utf-8", "replace"))
            self.assertEqual(Path(naive.stdout.decode("utf-8").strip()).resolve(),
                             resolved_config(redirect).resolve(),
                             "the same names, honoured, answer out of the redirect repository")
        self.assertEqual(repository_state(redirect), before,
                         "the isolated fixture wrote nothing into the repository the env names")

    def test_committed_payload_matches_the_reopened_fixture(self):
        """The frozen bank is the payload the reviewed revision commits, read from git here."""
        self.assertEqual(git_object_type(FROZEN_COMMIT), "commit")
        self.assertEqual(git("rev-parse", "%s^{tree}" % FROZEN_COMMIT), FROZEN_TREE)
        self.assertEqual(git_object_type(FROZEN_TREE), "tree")
        committed = committed_bank_bytes(FROZEN_COMMIT)
        self.assertEqual(committed, BANK_PATH.read_bytes())
        self.assertEqual(committed, self.text.encode("utf-8"))
        payload = json.loads(committed.decode("utf-8"))
        self.assertEqual(payload, self.bank)
        self.assertEqual(payload_candidate_digest(payload), self.bank["candidate_sha256"])
        self.assertEqual(bank_payload_digest(payload), arrow_bank.bank_sha(self.bank))
        self.assertEqual(arrow_bank.commit_bank_sha(FROZEN_COMMIT), bank_payload_digest(payload))

        # The same path resolves through the root tree, so the payload alone never
        # distinguishes the revision from the tree that carries it.
        self.assertEqual(git_bytes("cat-file", "blob", "%s:%s" % (FROZEN_TREE, BANK_REPO_PATH)),
                         committed)
        with self.assertRaises(arrow_bank.BankError) as caught:
            arrow_bank.commit_bank_sha(FROZEN_TREE)
        self.assertEqual(caught.exception.code, "commit_object_not_a_commit")
        with self.assertRaises(arrow_bank.BankError) as caught:
            arrow_bank.commit_bank_sha("f" * 40)
        self.assertEqual(caught.exception.code, "commit_unreadable")
        # Only a full object name identifies one revision; an abbreviation or a
        # symbolic name resolves against whatever the reader's repository holds.
        for inexact in ("d1906a611a", "HEAD", FROZEN_COMMIT[:12], ""):
            with self.assertRaises(arrow_bank.BankError) as caught:
                arrow_bank.commit_bank_sha(inexact)
            self.assertEqual(caught.exception.code, "commit_unidentified")
        for unreadable in ("f" * 40, "0" * 40):
            with self.assertRaises(AssertionError):
                committed_bank_bytes(unreadable)

    def test_accepted_readback_names_the_commit_and_its_digests(self):
        """A complete receipt naming a commit object reaches ACCEPTED and reopens as such.

        The committed fixture is read here rather than through the module, so an
        unreadable or OPEN candidate fails this test instead of selecting the OPEN
        branch, and the readback is checked against digests recomputed from that
        payload rather than from the bank under test.
        """
        payload = json.loads(committed_bank_bytes(FROZEN_COMMIT).decode("utf-8"))
        self.assertEqual(git_object_type(FROZEN_COMMIT), "commit")
        self.assertEqual(payload_candidate_digest(payload), self.bank["candidate_sha256"])
        self.assertEqual(bank_payload_digest(payload), arrow_bank.bank_sha(self.bank))

        receipt = self.receipt_for(self.bank, commit=FROZEN_COMMIT)
        self.assertEqual(set(receipt), {"worker", "command", "tests_passed",
                                        "candidate_sha256", "bank_sha256", "commit"})
        self.assertEqual(arrow_bank.accept(self.bank, receipt), "ACCEPTED")
        self.assertEqual(self.bank["acceptance"],
                         {"state": "ACCEPTED", "reason": "worker_receipt_accepted",
                          "receipt": receipt})
        self.assertEqual(arrow_bank.bank_state(self.bank), "ACCEPTED")
        self.assertIsNone(arrow_bank.verdict_problem(self.bank))

        reopened = self.reopened_copy()
        self.assertEqual(reopened["acceptance"]["receipt"], receipt)
        self.assertEqual(reopened["acceptance"]["state"], "ACCEPTED")
        readback = reopened["downstream_readback"]
        self.assertEqual(readback["state"], "ACCEPTED")
        self.assertEqual(readback["commit"], FROZEN_COMMIT)
        self.assertEqual(arrow_bank.object_type(readback["commit"]), "commit")
        self.assertEqual(readback["checkout"], FROZEN_COMMIT[:12])
        self.assertEqual(readback["bank_path"], BANK_REPO_PATH)
        self.assertEqual(readback["candidate_sha256"], payload_candidate_digest(payload))
        self.assertEqual(readback["bank_sha256"], bank_payload_digest(payload))
        self.assertEqual(BANK_PATH.read_bytes(), committed_bank_bytes(FROZEN_COMMIT))

    def test_accept_reads_the_named_commit_once_and_a_reopen_reads_it_again(self):
        """One read decides the verdict and the readback; a reopen makes a new decision.

        The reader is the independent witness, so how often it is asked is the
        contract: asking twice and recording the second answer would leave a
        receipt saying ACCEPTED beside a readback saying OPEN. A reopen is a
        fresh decision on the stored receipt, so a reader that now disagrees
        refuses the stored ACCEPTED. A first read that disagrees stops at OPEN
        with a null commit, and that verdict is stable under the disagreement.
        """
        commit = FROZEN_COMMIT
        committed = arrow_bank.bank_sha(self.bank)
        asked = []

        def match_then_disagree(name):
            asked.append(name)
            return committed if len(asked) == 1 else "f" * 64

        receipt = self.receipt_for(self.bank, commit=commit)
        self.assertEqual(arrow_bank.accept(self.bank, receipt,
                                           read_commit_sha=match_then_disagree), "ACCEPTED")
        self.assertEqual(asked, [commit], "accept must read the named commit once")
        self.assertEqual(self.bank["acceptance"],
                         {"state": "ACCEPTED", "reason": "worker_receipt_accepted",
                          "receipt": receipt})
        readback = self.bank["downstream_readback"]
        self.assertEqual(readback["state"], "ACCEPTED")
        self.assertEqual(readback["commit"], commit)
        self.assertEqual(readback["checkout"], commit[:12])
        self.assertEqual(readback["bank_sha256"], committed)
        self.assertEqual(readback["candidate_sha256"], arrow_bank.candidate_digest(self.bank))
        self.assertIsNone(arrow_bank.verdict_problem(self.bank))

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ARROW_BANK.json"
            path.write_text(arrow_bank.freeze_text(self.bank), encoding="utf-8")
            with self.assertRaises(arrow_bank.BankError) as caught:
                arrow_bank.reopen_bank(path, read_commit_sha=match_then_disagree)
        self.assertEqual(asked, [commit, commit], "the reopen reads the commit again")
        self.assertEqual(caught.exception.code, "stored_verdict_inconsistent")
        self.assertIn("acceptance_state_not_derived", caught.exception.detail)

        # A first read that disagrees: OPEN, no commit, no checkout of an accepted revision.
        first = copy.deepcopy(self.__class__.bank)
        disagreed = []

        def disagree(name):
            disagreed.append(name)
            return "e" * 64

        self.assertEqual(arrow_bank.accept(first, self.receipt_for(first, commit=commit),
                                           read_commit_sha=disagree), "OPEN")
        self.assertEqual(disagreed, [commit])
        self.assertEqual(first["acceptance"]["state"], "OPEN")
        self.assertEqual(first["acceptance"]["reason"], "commit_bank_digest_mismatch")
        self.assertEqual(first["downstream_readback"]["state"], "OPEN")
        self.assertIsNone(first["downstream_readback"]["commit"])
        self.assertEqual(first["downstream_readback"]["checkout"], arrow_bank.SURFACE_CHECKOUT)
        self.assertIsNone(arrow_bank.verdict_problem(first, disagree))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ARROW_BANK.json"
            path.write_text(arrow_bank.freeze_text(first), encoding="utf-8")
            reopened = arrow_bank.reopen_bank(path, read_commit_sha=disagree)
        self.assertEqual(reopened["acceptance"]["state"], "OPEN")
        self.assertIsNone(reopened["downstream_readback"]["commit"])

    def test_one_decision_asks_git_once(self):
        """Observe each Git command while it resolves the type and reads the frozen blob."""
        prefix = ["git", "--no-replace-objects", "-C", git("rev-parse", "--show-toplevel"),
                  "cat-file"]
        expected = [prefix + ["-t", FROZEN_COMMIT],
                    prefix + ["blob", f"{FROZEN_COMMIT}:{BANK_REPO_PATH}"]]
        accepted = copy.deepcopy(self.__class__.bank)
        receipt = self.receipt_for(accepted, commit=FROZEN_COMMIT)
        with mock.patch.object(arrow_bank.subprocess, "run", wraps=subprocess.run) as run:
            self.assertEqual(arrow_bank.accept(accepted, receipt), "ACCEPTED")
        self.assertEqual([call.args[0] for call in run.call_args_list], expected, "accept")

        asked = []
        committed = arrow_bank.bank_sha(self.bank)

        def matched(name):
            asked.append(name)
            return committed

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "ARROW_BANK.json"
            path.write_text(arrow_bank.freeze_text(accepted), encoding="utf-8")
            with mock.patch.object(arrow_bank.subprocess, "run", wraps=subprocess.run) as run:
                reopened = arrow_bank.reopen_bank(path, read_commit_sha=matched)
            self.assertEqual([call.args[0] for call in run.call_args_list], expected, "reopen")
            self.assertEqual(reopened["acceptance"]["state"], "ACCEPTED")
            self.assertEqual(asked, [FROZEN_COMMIT], "a reopen reads the named commit once")

        asked.clear()
        with mock.patch.object(arrow_bank.subprocess, "run", wraps=subprocess.run) as run:
            self.assertEqual(arrow_bank.audit_bank(copy.deepcopy(accepted),
                                                   read_commit_sha=matched), [])
        self.assertEqual([call.args[0] for call in run.call_args_list], expected, "audit")
        self.assertEqual(asked, [FROZEN_COMMIT], "an audit reads the named commit once")

    def test_a_tree_object_named_as_the_commit_leaves_the_bank_open(self):
        """The root tree of that revision holds the identical blob and must still be refused."""
        self.assertEqual(git("rev-parse", "%s^{tree}" % FROZEN_COMMIT), FROZEN_TREE)
        self.assertEqual(git_object_type(FROZEN_TREE), "tree")
        payload = json.loads(committed_bank_bytes(FROZEN_COMMIT).decode("utf-8"))
        receipt = self.receipt_for(self.bank, commit=FROZEN_TREE)
        self.assertEqual(receipt["candidate_sha256"], payload_candidate_digest(payload))
        self.assertEqual(receipt["bank_sha256"], bank_payload_digest(payload))

        self.assertEqual(arrow_bank.accept(self.bank, receipt), "OPEN")
        self.assertEqual(self.bank["acceptance"]["state"], "OPEN")
        self.assertEqual(self.bank["acceptance"]["reason"], "commit_object_not_a_commit")
        readback = self.bank["downstream_readback"]
        self.assertEqual(readback["state"], "OPEN")
        self.assertIsNone(readback["commit"])
        self.assertEqual(readback["checkout"], arrow_bank.SURFACE_CHECKOUT)
        self.assertEqual(readback["candidate_sha256"], payload_candidate_digest(payload))
        self.assertEqual(readback["bank_sha256"], bank_payload_digest(payload))
        self.assertIsNone(arrow_bank.verdict_problem(self.bank))
        self.assertEqual(self.reopened_copy(), self.bank)

        # A reader injected for the payload digest cannot bind the tree either:
        # the object type is asked of git before any reader runs.
        injected = copy.deepcopy(self.__class__.bank)
        state = arrow_bank.accept(injected, self.receipt_for(injected, commit=FROZEN_TREE),
                                  read_commit_sha=lambda commit: arrow_bank.bank_sha(injected))
        self.assertEqual(state, "OPEN")
        self.assertEqual(injected["acceptance"]["reason"], "commit_object_not_a_commit")
        self.assertIsNone(injected["downstream_readback"]["commit"])

    def test_reopen_refuses_a_stored_verdict_it_did_not_derive(self):
        self.assertIsNone(arrow_bank.verdict_problem(self.bank))
        edited = copy.deepcopy(self.bank)
        edited["acceptance"]["state"] = "ACCEPTED"
        edited["downstream_readback"]["state"] = "ACCEPTED"
        self.assertEqual(edited["candidate_sha256"], arrow_bank.candidate_digest(edited))
        self.assertEqual(arrow_bank.bank_state(edited), "OPEN")
        self.assertIn("acceptance_state_not_derived", arrow_bank.verdict_problem(edited))
        self.assertEqual(set(finding["code"] for finding in arrow_bank.audit_bank(edited)),
                         {"stored_verdict_inconsistent"})
        self.bank = edited
        with self.assertRaises(arrow_bank.BankError) as caught:
            self.reopened_copy()
        self.assertEqual(caught.exception.code, "stored_verdict_inconsistent")
        self.assertIn("acceptance_state_not_derived", caught.exception.detail)

        digest = copy.deepcopy(self.__class__.bank)
        digest["downstream_readback"]["bank_sha256"] = "0" * 64
        self.assertEqual(digest["candidate_sha256"], arrow_bank.candidate_digest(digest))
        self.bank = digest
        with self.assertRaises(arrow_bank.BankError) as caught:
            self.reopened_copy()
        self.assertIn("readback_bank_sha256_not_derived", caught.exception.detail)

        reason = copy.deepcopy(self.__class__.bank)
        reason["acceptance"]["reason"] = "worker_receipt_accepted"
        self.bank = reason
        with self.assertRaises(arrow_bank.BankError) as caught:
            self.reopened_copy()
        self.assertIn("acceptance_reason_not_derived", caught.exception.detail)

    def test_downstream_readback_digest_matches_the_reopened_bytes(self):
        readback = self.bank["downstream_readback"]
        self.assertEqual(readback["bank_path"],
                         "components/video-rea/segment/cursor_bank/ARROW_BANK.json")
        self.assertEqual(readback["checkout"], arrow_bank.SURFACE_CHECKOUT)
        self.assertIsNone(readback["commit"])
        self.assertEqual(readback["candidate_sha256"], arrow_bank.candidate_digest(self.bank))
        self.assertEqual(readback["bank_sha256"], arrow_bank.bank_sha(self.bank))
        self.assertEqual(readback["state"], "OPEN")
        self.assertEqual(self.bank["acceptance"]["reason"], "worker_receipt_absent")
        receipt = json.loads((SURFACE / "UNIT_RESULT.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt["oracles"]["bank_file_sha256"], digest(BANK_PATH.read_bytes()))
        self.assertEqual(receipt["oracles"]["candidate_sha256"],
                         arrow_bank.candidate_digest(self.bank))
        self.assertEqual(receipt["oracles"]["bank_state"], "OPEN")
        self.assertEqual(receipt["oracles"]["bank_state_reason"], "worker_receipt_absent")
        self.assertIsNone(receipt["oracles"]["accepted_commit"])

    def test_unit_result_preserves_the_complete_prior_receipt(self):
        """Reproduce the original Git blob bytes of both embedded receipts."""
        delivered = json.loads((SURFACE / "UNIT_RESULT.json").read_text(encoding="utf-8"))
        self.assertEqual(delivered["unit"], UNIT_ID)
        self.assertEqual(delivered["prior_unit_result_blob"], PRIOR_RECEIPT_BLOB)
        self.assertEqual(delivered["prior_unit_result_sha256"], PRIOR_RECEIPT_SHA256)
        self.assertEqual(git("rev-parse", "e5927ad793:components/video-rea/segment/"
                             "cursor_bank/UNIT_RESULT.json"), PRIOR_RECEIPT_BLOB)
        blob = git_bytes("cat-file", "blob", PRIOR_RECEIPT_BLOB)
        self.assertEqual(digest(blob), PRIOR_RECEIPT_SHA256)
        prior = json.loads(blob.decode("utf-8"))
        self.assertEqual(prior["unit"], "L9_ARROW_COMMIT_READBACK_B33")
        self.assertEqual(sorted(prior),
                         ["files", "negatives", "notes", "oracles", "prior_unit_result",
                          "prior_unit_result_blob", "prior_unit_result_sha256", "tests_cmd",
                          "unit"])
        self.assertEqual(delivered["prior_unit_result"], prior)
        self.assertEqual((json.dumps(delivered["prior_unit_result"], indent=1) + "\n").encode(
            "utf-8"), blob, "the B33 receipt must survive byte for byte")
        self.assertTrue(prior["oracles"]["status"].startswith("PASS"))

        self.assertEqual(prior["prior_unit_result_blob"], PRIOR_OF_PRIOR_BLOB)
        self.assertEqual(prior["prior_unit_result_sha256"], PRIOR_OF_PRIOR_SHA256)
        older = git_bytes("cat-file", "blob", PRIOR_OF_PRIOR_BLOB)
        self.assertEqual(digest(older), PRIOR_OF_PRIOR_SHA256)
        embedded_b32 = delivered["prior_unit_result"]["prior_unit_result"]
        self.assertEqual(embedded_b32["unit"], "L9_ARROW_REFERENCE_PIXELS_B32")
        self.assertEqual((json.dumps(embedded_b32, indent=2) + "\n").encode("utf-8"),
                         older, "the B32 receipt must survive byte for byte")

        self.assertEqual(delivered["files"],
                         ["components/video-rea/segment/cursor_bank/arrow_bank.py",
                          "components/video-rea/segment/cursor_bank/test_arrow_bank.py",
                          "components/video-rea/segment/cursor_bank/UNIT_RESULT.json"])

    def test_cursor_class_vocabulary_is_the_pinned_contract(self):
        schema = json.loads(GEOMETRY_SCHEMA.read_text(encoding="utf-8"))
        enums = [node["properties"]["cursor_class"]["enum"] for node in walk_nodes(schema)
                 if isinstance(node, dict) and "cursor_class" in node.get("properties", {})]
        self.assertTrue(enums, "cursor_class enum not found in the pinned schema")
        self.assertEqual(tuple(enums[0]), arrow_bank.CURSOR_CLASSES)
        for record in self.bank["cases"]:
            self.assertIn(record["cursor_class"], enums[0])

    def test_bank_module_does_not_import_a_detector(self):
        imports = arrow_bank.module_imports(SURFACE / "arrow_bank.py")
        self.assertFalse(imports & {"cv2", "numpy", "segment", "temporal", "geometry"})
        self.assertEqual(imports - {"argparse", "ast", "base64", "hashlib", "json", "os", "re",
                                    "subprocess", "sys", "zlib", "pathlib"}, set())
        source = (SURFACE / "arrow_bank.py").read_text(encoding="utf-8")
        self.assertNotIn("import cv2", source)
        self.assertNotIn("import numpy", source)
        self.assertNotIn("temporal", source)

    # ---- negative contrasts -------------------------------------------

    def test_moving_only_a_gold_box_fails_after_refreshing_the_candidate_digest(self):
        before = self.bank["candidate_sha256"]
        record = arrow_bank.case(self.bank, "arrow_stationary_pair")
        for layer in record["frames"][1]["layers"]:
            if layer["kind"] == "gold_box":
                layer["rect"][0] += 3
        self.rebuild_bytes("arrow_stationary_pair")
        self.refresh()
        self.assertNotEqual(self.bank["candidate_sha256"], before)
        self.assertEqual(self.codes(self.bank),
                         ["foreign_motion_outside_pointer", "stationary_pair_content_drift"])
        drift = self.detail_at(self.bank, "stationary_pair_content_drift")[0]
        self.assertIn("(24, 16)", drift)

        moving = copy.deepcopy(self.__class__.bank)
        self.bank = moving
        record = arrow_bank.case(self.bank, "arrow_moving_pair")
        for layer in record["frames"][1]["layers"]:
            if layer["kind"] == "gold_box":
                layer["rect"][1] += 2
        self.rebuild_bytes("arrow_moving_pair")
        self.refresh()
        self.assertEqual(self.codes(self.bank), ["foreign_motion_outside_pointer"])

    def test_changing_only_a_clean_reference_pixel_fails_after_refreshing_the_digest(self):
        frame = self.frame("pointer_free_frame")
        reference = bytearray(unpack(frame["pointer_free_reference"]))
        offset = (20 * WIDTH + 30) * 3
        self.assertEqual(tuple(reference[offset:offset + 3]), ROLE_RGB["gold"])
        reference[offset:offset + 3] = bytes((1, 2, 3))
        frame["pointer_free_reference"] = pack(bytes(reference))
        self.refresh()
        self.assertEqual(self.codes(self.bank),
                         ["frame_reference_disagreement", "reference_not_reproducible"])
        self.assertIn("(30,20)", self.detail_at(self.bank, "reference_not_reproducible")[0])
        self.assertIn("(30, 20)", self.detail_at(self.bank, "frame_reference_disagreement")[0])

    def test_omitting_the_confusing_glyph_fails_after_refreshing_the_candidate_digest(self):
        record = arrow_bank.case(self.bank, "arrow_like_text_glyph")
        glyph = drawn(record["frames"][0]["layers"], "glyph", self.templates)
        first = sorted(glyph, key=lambda point: (point[1], point[0]))[0]
        for frame in record["frames"]:
            frame["layers"] = [layer for layer in frame["layers"] if layer["kind"] != "glyph"]
        self.rebuild_bytes("arrow_like_text_glyph")
        self.refresh()
        self.assertEqual(self.codes(self.bank),
                         ["confusing_glyph_absent", "confusing_pixels_invented"])
        self.assertIn("(%d, %d)" % first,
                      self.detail_at(self.bank, "confusing_pixels_invented")[0])

        consistent = copy.deepcopy(self.__class__.bank)
        self.bank = consistent
        record = arrow_bank.case(self.bank, "arrow_like_text_glyph")
        for frame in record["frames"]:
            frame["layers"] = [layer for layer in frame["layers"] if layer["kind"] != "glyph"]
            frame["confusing"]["glyph_ink"] = []
        self.rebuild_bytes("arrow_like_text_glyph")
        self.refresh()
        self.assertEqual(self.codes(self.bank), ["confusing_glyph_absent"])

    def test_unrefreshed_mutation_fails_on_the_digest_alone(self):
        record = arrow_bank.case(self.bank, "arrow_like_text_glyph")
        for frame in record["frames"]:
            frame["layers"] = [layer for layer in frame["layers"] if layer["kind"] != "glyph"]
        self.assertEqual(self.codes(self.bank), ["stale_candidate_digest"])
        self.assertNotEqual(self.bank["candidate_sha256"],
                            arrow_bank.candidate_digest(self.bank))
        self.assertEqual(len(arrow_bank.audit_bank(self.bank)), 1)

    def test_detector_payload_ignores_oracle_fields_and_unknown_cases(self):
        frame = self.frame("arrow_moving_pair")
        frame["sprite_support"] = [1, 2, 3]
        frame["usable_mask"] = {"runs": [[0, 0, 1]]}
        frame["confusing"] = {"glyph_ink": [[1, 1]]}
        payload = arrow_bank.detector_payload(self.bank, "arrow_moving_pair")
        self.assertEqual(set(payload), set(arrow_bank.DETECTOR_KEYS))
        with self.assertRaises(arrow_bank.BankError) as caught:
            arrow_bank.detector_payload(self.bank, "arrow_not_in_the_bank")
        self.assertEqual(caught.exception.code, "case_missing")
        with self.assertRaises(arrow_bank.BankError) as caught:
            arrow_bank.detector_payload(self.bank, "arrow_moving_pair", "c")
        self.assertEqual(caught.exception.code, "frame_missing")

    def test_detector_handoff_refuses_a_case_that_is_not_a_fixture(self):
        for field, value, code in (("origin", "live", "case_not_independently_drawn"),
                                   ("provenance", "captured", "case_not_independently_drawn"),
                                   ("promotion", True, "promotion_claimed")):
            candidate = copy.deepcopy(self.__class__.bank)
            record = arrow_bank.case(candidate, "arrow_stationary_pair")
            record[field] = value
            self.assertEqual(record["capture_mode"], "ram_frame_readback")
            self.bank = candidate
            self.refresh()
            self.assertEqual(self.codes(candidate), [code], field)
            with self.assertRaises(arrow_bank.BankError) as caught:
                arrow_bank.detector_payload(candidate, "arrow_stationary_pair")
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(arrow_bank.fixture_breach(record), code)

    def test_detector_payload_refuses_oracle_data_in_frame_metadata(self):
        candidate = copy.deepcopy(self.__class__.bank)
        record = arrow_bank.case(candidate, "arrow_stationary_pair")
        support = record["frames"][0]["pointer"]["support"]
        self.assertTrue(support)
        record["frame"]["width"] = support
        self.bank = candidate
        self.refresh()
        self.assertEqual(self.codes(candidate), ["frame_geometry_not_fixture"])
        with self.assertRaises(arrow_bank.BankError) as caught:
            arrow_bank.detector_payload(candidate, "arrow_stationary_pair")
        self.assertEqual(caught.exception.code, "frame_geometry_not_fixture")

        for mutate in (lambda block: block.update(pixel_format=["rgb24"]),
                       lambda block: block.update(stride=191),
                       lambda block: block.update(height="48"),
                       lambda block: block.update(width=WIDTH + 1),
                       lambda block: block.update(source_origin_xy=[0, 1]),
                       lambda block: block.update(support=[[14, 12]]),
                       lambda block: block.pop("width")):
            candidate = copy.deepcopy(self.__class__.bank)
            mutate(arrow_bank.case(candidate, "pointer_free_frame")["frame"])
            self.bank = candidate
            self.refresh()
            self.assertEqual(self.codes(candidate), ["frame_geometry_not_fixture"])
            with self.assertRaises(arrow_bank.BankError) as caught:
                arrow_bank.detector_payload(candidate, "pointer_free_frame")
            self.assertEqual(caught.exception.code, "frame_geometry_not_fixture")

    def test_detector_payload_refuses_bytes_that_disagree_with_the_geometry(self):
        for shortfall in (3, -3):
            candidate = copy.deepcopy(self.__class__.bank)
            frame = arrow_bank.case(candidate, "pointer_free_frame")["frames"][0]
            raw = unpack(frame["bytes"])
            frame["bytes"] = pack(raw[:shortfall] if shortfall > 0 else raw + b"\x00")
            self.assertEqual(unpack(frame["bytes"]), raw[:shortfall] if shortfall > 0
                             else raw + b"\x00")
            self.bank = candidate
            self.refresh()
            self.assertIn("frame_not_reproducible", self.codes(candidate))
            with self.assertRaises(arrow_bank.BankError) as caught:
                arrow_bank.detector_payload(candidate, "pointer_free_frame")
            self.assertEqual(caught.exception.code, "frame_length_not_fixture")

    def test_detector_refuses_the_clean_reference_served_as_a_frame(self):
        frame = self.frame("arrow_stationary_pair")
        self.assertTrue(drawn(frame["layers"], "pointer", self.templates))
        frame["bytes"] = dict(frame["pointer_free_reference"])
        self.assertEqual(len(unpack(frame["bytes"])), WIDTH * HEIGHT * 3)
        self.refresh()
        self.assertEqual(self.codes(self.bank), ["frame_not_reproducible"])
        with self.assertRaises(arrow_bank.BankError) as caught:
            arrow_bank.detector_payload(self.bank, "arrow_stationary_pair")
        self.assertEqual(caught.exception.code, "frame_not_reproducible")
        self.assertIn("not the drawn frame", caught.exception.detail)

    def test_detector_refuses_layers_it_cannot_replay(self):
        frame = self.frame("arrow_stationary_pair")
        frame["layers"][-1]["rect"] = [14, 12, 7]
        self.refresh()
        with self.assertRaises(arrow_bank.BankError) as caught:
            arrow_bank.detector_payload(self.bank, "arrow_stationary_pair")
        self.assertEqual(caught.exception.code, "frame_not_reproducible")
        self.assertIn("cannot be replayed", caught.exception.detail)

        for broken in ([["#"]], {"arrow": None}, {}):
            candidate = copy.deepcopy(self.__class__.bank)
            candidate["templates"] = broken
            self.bank = candidate
            self.refresh()
            with self.assertRaises(arrow_bank.BankError) as caught:
                arrow_bank.detector_payload(candidate, "arrow_stationary_pair")
            self.assertEqual(caught.exception.code, "frame_not_reproducible")

    def test_detector_refuses_a_bank_whose_capture_is_not_a_fixture(self):
        self.bank["capture"]["origin"] = "live"
        self.refresh()
        self.assertEqual(self.codes(self.bank), ["capture_not_fixture_only"])
        with self.assertRaises(arrow_bank.BankError) as caught:
            arrow_bank.detector_payload(self.bank, "arrow_stationary_pair")
        self.assertEqual(caught.exception.code, "capture_not_fixture_only")

    def test_audit_reports_a_readback_digest_that_was_not_derived(self):
        self.bank["downstream_readback"]["bank_sha256"] = "0" * 64
        self.assertEqual(self.bank["candidate_sha256"], arrow_bank.candidate_digest(self.bank))
        self.assertEqual(self.codes(self.bank), ["stored_verdict_inconsistent"])
        self.assertIn("readback_bank_sha256_not_derived",
                      self.detail_at(self.bank, "stored_verdict_inconsistent")[0])


if __name__ == "__main__":
    unittest.main()
