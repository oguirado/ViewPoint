"""Router coverage gate tests (W0-ROUTER-INDEX).

Every fixture lives under a TemporaryDirectory created by the test. The
script under test is copied into the scratch tree, git is replaced by a
stub on PATH, and the router kit is replaced by pinned fixture bytes, so
fixture compiler tests never mutate the live repository.
[TARGET, unit decision] The bootstrap gate test reads the published kit
and receipt evidence, then verifies and mutates an isolated scratch copy;
this wires bootstrap --check through the existing root gate unit leg.
"""
import ast
import contextlib
import errno
import hashlib
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPT_SRC = Path(__file__).resolve().parent.parent / "tools" / "router_index.py"

# Pinned fixture bytes (verbatim copies of the kit contract files; the
# placeholders are replaced by exact file bytes before the suite runs).
SCHEMA_JSON = '{"$id":"ctx.node.v2","$schema":"https://json-schema.org/draft/2020-12/schema","additionalProperties":false,"properties":{"anchors":{"items":{"additionalProperties":false,"properties":{"a":{"maxLength":64,"minLength":1,"type":"string"},"intent":{"enum":["find_method","find_structure","find_bound","find_prerequisite","check_claim","find_limit"]},"role":{"enum":["section","statement","symbol","asset","scene"]}},"required":["a","role"],"type":"object"},"maxItems":16,"minItems":1,"type":"array"},"corpus":{"pattern":"^[a-z][a-z0-9_]{0,15}$","type":"string"},"domains":{"items":{"additionalProperties":false,"properties":{"domain":{"maxLength":40,"type":"string"},"strength":{"enum":["strong","moderate","weak"]}},"required":["domain","strength"],"type":"object"},"maxItems":11,"type":"array"},"family":{"maxLength":32,"type":"string"},"id":{"pattern":"^[A-Za-z][A-Za-z0-9._:-]{0,31}$","type":"string"},"kind":{"enum":["paper","section","symbol","asset","scene","hyperbook"]},"purpose":{"maxLength":600,"minLength":1,"type":"string"},"schema":{"const":"ctx.node.v2"},"search":{"additionalProperties":false,"properties":{"exclusions":{"items":{"maxLength":200,"type":"string"},"maxItems":12,"type":"array"},"keywords":{"items":{"maxLength":64,"type":"string"},"maxItems":24,"type":"array"},"problem_names":{"items":{"maxLength":64,"type":"string"},"maxItems":5,"type":"array"},"questions":{"items":{"maxLength":200,"type":"string"},"maxItems":12,"type":"array"},"tasks":{"items":{"maxLength":200,"type":"string"},"maxItems":8,"type":"array"},"triggers":{"items":{"maxLength":64,"type":"string"},"maxItems":12,"type":"array"}},"required":["triggers","keywords"],"type":"object"},"source_sha256":{"pattern":"^[0-9a-f]{64}$","type":"string"},"status":{"enum":["active","sealed","deprecated","withdrawn"]},"superseded_by":{"maxLength":32,"type":"string"},"title":{"maxLength":240,"minLength":1,"type":"string"}},"required":["schema","id","corpus","kind","title","purpose","anchors","search","status","source_sha256"],"type":"object"}\n'
VALIDATOR_PY = '#!/usr/bin/env python3\n"""Stdlib JSON-Schema subset validator (draft 2020-12 keywords used by the v2 contracts)."""\nimport json, re\n\n\ndef _type_ok(v, t):\n    if t == "null":\n        return v is None\n    if t == "boolean":\n        return isinstance(v, bool)\n    if t == "integer":\n        return isinstance(v, int) and not isinstance(v, bool)\n    if t == "number":\n        return isinstance(v, (int, float)) and not isinstance(v, bool)\n    if t == "string":\n        return isinstance(v, str)\n    if t == "array":\n        return isinstance(v, list)\n    if t == "object":\n        return isinstance(v, dict)\n    return False\n\n\ndef validate(v, s, path="$"):\n    """Return a list of error strings (empty = valid)."""\n    e = []\n    if "const" in s and not (v == s["const"] and type(v) == type(s["const"])):\n        e.append("%s: const" % path)\n    if "enum" in s and not any(v == x and type(v) == type(x) for x in s["enum"]):\n        e.append("%s: enum" % path)\n    if "type" in s:\n        ts = s["type"] if isinstance(s["type"], list) else [s["type"]]\n        if not any(_type_ok(v, t) for t in ts):\n            return e + ["%s: type %s" % (path, ts)]\n    if isinstance(v, str):\n        if "minLength" in s and len(v) < s["minLength"]:\n            e.append("%s: minLength" % path)\n        if "maxLength" in s and len(v) > s["maxLength"]:\n            e.append("%s: maxLength" % path)\n        if "pattern" in s and not re.search(s["pattern"], v):\n            e.append("%s: pattern" % path)\n    if isinstance(v, (int, float)) and not isinstance(v, bool):\n        if "minimum" in s and v < s["minimum"]:\n            e.append("%s: minimum" % path)\n        if "maximum" in s and v > s["maximum"]:\n            e.append("%s: maximum" % path)\n    if isinstance(v, list):\n        if "minItems" in s and len(v) < s["minItems"]:\n            e.append("%s: minItems" % path)\n        if "maxItems" in s and len(v) > s["maxItems"]:\n            e.append("%s: maxItems" % path)\n        if s.get("uniqueItems") and len({json.dumps(x, sort_keys=True) for x in v}) != len(v):\n            e.append("%s: uniqueItems" % path)\n        pi = s.get("prefixItems", [])\n        for i, x in enumerate(v):\n            if i < len(pi):\n                e += validate(x, pi[i], "%s[%d]" % (path, i))\n            elif s.get("items") is False:\n                e.append("%s[%d]: items false" % (path, i))\n            elif isinstance(s.get("items"), dict):\n                e += validate(x, s["items"], "%s[%d]" % (path, i))\n    if isinstance(v, dict):\n        for r in s.get("required", []):\n            if r not in v:\n                e.append("%s: required %s" % (path, r))\n        props = s.get("properties", {})\n        for k, x in v.items():\n            if k in props:\n                e += validate(x, props[k], "%s.%s" % (path, k))\n            elif s.get("additionalProperties") is False:\n                e.append("%s: additional %s" % (path, k))\n            elif isinstance(s.get("additionalProperties"), dict):\n                e += validate(x, s["additionalProperties"], "%s.%s" % (path, k))\n    return e\n'

THESAURUS_JSON = '{"entries": []}\n'

BUILDER_STUB = r'''#!/usr/bin/env python3
"""Fixture stand-in for the kit index builder CLI contract."""
import argparse
import json
import os
import shutil
import sys
import time

if os.environ.get("MV_BUILDER_MODE") == "sleep":
    time.sleep(5)
if os.environ.get("MV_BUILDER_MODE") == "fail":
    print("fixture builder refused", file=sys.stderr)
    sys.exit(3)

ap = argparse.ArgumentParser()
ap.add_argument("--root")
ap.add_argument("--out", required=True)
ap.add_argument("--thesaurus", default="standards/thesaurus.json")
ap.add_argument("--nodes")
ap.add_argument("--corpus", default="math")
ap.add_argument("--cap", type=int, default=1000000)
ap.add_argument("--check", action="store_true")
try:
    a = ap.parse_args()
except SystemExit:
    sys.exit(2)

mode = os.environ.get("MV_BUILDER_MODE")
if mode in ("no-output", "empty-output"):
    if mode == "empty-output":
        os.mkdir(a.out)
    sys.exit(0)

record = os.environ.get("MV_BUILDER_RECORD")
if record:
    with open(record, "a", encoding="utf-8") as fh:
        fh.write(" ".join(sys.argv[1:]) + "\n")

if not a.nodes and not (a.root and os.path.isfile(os.path.join(a.root, "catalogue", "routes.tsv"))):
    print("input missing", file=sys.stderr)
    sys.exit(3)


class BuildError(ValueError):
    pass


def build(out):
    try:
        with open(a.thesaurus, "r", encoding="utf-8") as fh:
            json.load(fh)
        with open(a.nodes, "r", encoding="utf-8") as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
    except (OSError, ValueError) as exc:
        raise BuildError("bad input: %s" % exc)
    ids = sorted(r["id"] for r in rows)
    if len(ids) != len(set(ids)):
        raise BuildError("duplicate id")
    if len(ids) > a.cap:
        raise BuildError("over cap")
    os.makedirs(out, exist_ok=True)
    payload = json.dumps({"corpus": a.corpus, "ids": ids}, sort_keys=True, separators=(",", ":"))
    with open(os.path.join(out, "index.json"), "w", encoding="utf-8") as fh:
        fh.write(payload + "\n")
    if a.nodes:
        # One docs shard, so the published mount is what the router reads.
        os.makedirs(os.path.join(out, "docs"), exist_ok=True)
        shutil.copyfile(a.nodes, os.path.join(out, "docs", "0.jsonl"))
    if mode == "fifo":
        os.mkfifo(os.path.join(out, "fifo"))
    return out


def tree(root):
    out = {}
    for base, _dirs, files in os.walk(root):
        for name in files:
            full = os.path.join(base, name)
            with open(full, "rb") as fh:
                out[os.path.relpath(full, root)] = fh.read()
    return out


try:
    if a.check:
        chk = a.out.rstrip("/") + ".chk"
        build(chk)
        try:
            ok = os.path.isdir(a.out) and tree(chk) == tree(a.out)
        finally:
            shutil.rmtree(chk, ignore_errors=True)
        print("byte-identical" if ok else "MISMATCH")
        sys.exit(0 if ok else 5)
    print(build(a.out))
except BuildError as exc:
    print(exc, file=sys.stderr)
    sys.exit(3)
'''

FAKE_GIT = r'''#!/usr/bin/env python3
"""Fixture git replacing ls-files with a canned manifest and HEAD with one file."""
import os
import sys

SUMS = "router/index/SHA256SUMS"

if sys.argv[1] != "-C":
    sys.exit(128)
recorded = os.environ.get("MV_FAKEGIT_HEAD_SUMS")
verb = sys.argv[3:4]
trace = os.environ.get("MV_FAKEGIT_TRACE")
if trace:
    with open(trace, "a", encoding="utf-8") as fh:
        fh.write(" ".join(sys.argv[1:]) + "\n")
# A repository that cannot answer is not a repository that records nothing: this
# knob makes every recorded-copy question fail the way a broken clone does.
if verb in (["show"], ["cat-file"], ["ls-tree"]) \
        and os.environ.get("MV_FAKEGIT_BROKEN_LOOKUP") == "1":
    sys.exit(128)
if verb == ["show"]:
    if sys.argv[4:5] != ["HEAD:" + SUMS] or len(sys.argv) != 5:
        sys.exit(128)
    if not recorded or not os.path.exists(recorded):
        sys.exit(128)
    with open(recorded, "rb") as fh:
        sys.stdout.buffer.write(fh.read())
    sys.exit(0)
if verb == ["cat-file"]:
    if sys.argv[4:6] != ["-s", "HEAD:" + SUMS] or len(sys.argv) != 6:
        sys.exit(128)
    if not recorded or not os.path.exists(recorded):
        sys.exit(128)
    sys.stdout.write("%d\n" % os.path.getsize(recorded))
    sys.exit(0)
if verb == ["ls-tree"]:
    if sys.argv[4:7] != ["--name-only", "HEAD", "--"] or len(sys.argv) != 8:
        sys.exit(128)
    if sys.argv[7] != SUMS:
        sys.exit(128)
    if recorded and os.path.exists(recorded):
        sys.stdout.write(SUMS + "\n")
    sys.exit(0)
if sys.argv[3:6] != ["ls-files", "-z", "--cached"]:
    sys.exit(128)
extra = sys.argv[6:]
if extra not in ([], ["-s"]):
    sys.exit(128)
record = os.environ.get("MV_FAKEGIT_RECORD")
if record:
    with open(record, "w", encoding="utf-8") as fh:
        fh.write("\n".join(sys.argv))
mode = os.environ.get("MV_FAKEGIT", "ok")
if mode == "fail":
    print("fixture git stderr", file=sys.stderr)
    sys.exit(128)
if mode == "empty":
    sys.exit(0)
with open(os.environ["MV_FAKEGIT_MANIFEST"], "rb") as fh:
    manifest = fh.read()
if not extra:
    sys.stdout.buffer.write(manifest)
else:
    rows = [row for row in manifest.split(b"\0") if row]
    sys.stdout.buffer.write(b"".join(
        b"100644 " + b"0" * 40 + b" 0\t" + row + b"\0" for row in rows))
'''

# Drives the real boundary from a process whose descriptor table is already
# exhausted, so the sink that would replace a dead stdout cannot be opened.
EXHAUSTED_HARNESS = r'''#!/usr/bin/env python3
"""Call the production entry point with no descriptor left to allocate."""
import importlib.util
import os
import resource
import sys

spec = importlib.util.spec_from_file_location("router_under_test", "tools/router_index.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
# RLIM_INFINITY is -1, so min() would hand setrlimit an infinite soft limit and
# the loop below would exhaust the host's descriptors instead of this process's.
soft = 4096 if soft == resource.RLIM_INFINITY or soft > 4096 else soft
resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))
held = []
while True:
    try:
        held.append(os.open(os.devnull, os.O_RDONLY))
    except OSError:
        break
sys.exit(module.main(sys.argv[1:]))
'''

# Contract-first fixture data: one schema-positive node plus single-fault
# mutants. Written before the producer per the architecture contract rule.
VALID_NODE = {
    "schema": "ctx.node.v2",
    "id": "readme",
    "corpus": "metaviewer",
    "kind": "asset",
    "title": "README.md",
    "purpose": "Routed repository file README.md",
    "anchors": [{"a": "file", "role": "section"}],
    "search": {"triggers": ["README"], "keywords": ["md"]},
    "status": "active",
    "source_sha256": "0" * 64,
}

REQUIRED_KEYS = {
    "schema", "id", "corpus", "kind", "title", "purpose",
    "anchors", "search", "status", "source_sha256",
}

# The publisher's declared refusal classes, one per failure family. The catalog
# control asserts this set equals the module's own, so a class added without a
# control, or a control naming a class the module does not declare, both fail.
PUBLISHER_CAUSES = (
    "E_REBUILD_USAGE", "E_REBUILD_DESTINATION", "E_REBUILD_LOCK",
    "E_REBUILD_REPOSITORY", "E_REBUILD_EVIDENCE", "E_REBUILD_PIN",
    "E_REBUILD_BUILD", "E_REBUILD_PUBLISH", "E_REBUILD_JOURNAL",
    "E_REBUILD_OUTPUT",
)


def _mutant(**overrides):
    node = json.loads(json.dumps(VALID_NODE))
    node.update(overrides)
    return node


class RouterIndexTests(unittest.TestCase):
    maxDiff = 4000

    def setUp(self):
        self.harness = tempfile.mkdtemp(prefix="mv-router-harness-")
        self.addCleanup(shutil.rmtree, self.harness, True)

    # -- scratch-tree builders -------------------------------------------
    def _write_file(self, root, rel, content):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            content = content.encode("utf-8")
        path.write_bytes(content)
        return path

    def _write_kit(self, root, *, schema=SCHEMA_JSON, validator=VALIDATOR_PY,
                   builder=BUILDER_STUB, thesaurus=THESAURUS_JSON,
                   drop=()):
        if "schema" not in drop:
            self._write_file(root, "router/kit/standards/schemas/ctx.node.v2.schema.json", schema)
        if "validator" not in drop:
            self._write_file(root, "router/kit/tools/jsonschema_lite.py", validator)
        if "builder" not in drop:
            self._write_file(root, "router/kit/tools/build_index_v2.py", builder)
        if "thesaurus" not in drop:
            self._write_file(root, "router/kit/standards/thesaurus.json", thesaurus)

    def _set_manifest(self, root, entries):
        data = b"".join(e.encode("utf-8") + b"\0" for e in entries)
        (root / "bin" / "manifest.bin").write_bytes(data)

    def _set_manifest_bytes(self, root, data):
        (root / "bin" / "manifest.bin").write_bytes(data)

    def _tree(self, files, *, manifest=None, kit=True, drop=()):
        root = Path(tempfile.mkdtemp(prefix="mv-router-"))
        self.addCleanup(shutil.rmtree, root, True)
        (root / "tools").mkdir(parents=True)
        (root / "bin").mkdir()
        shutil.copy(SCRIPT_SRC, root / "tools" / "router_index.py")
        shutil.copy(SCRIPT_SRC.parent / "ownership.py", root / "tools" / "ownership.py")
        git = self._write_file(root, "bin/git", FAKE_GIT)
        git.chmod(0o755)
        for rel, content in files.items():
            self._write_file(root, rel, content)
        if kit:
            self._write_kit(root, drop=drop)
        if manifest is None:
            manifest = sorted(
                p.relative_to(root).as_posix()
                for p in root.rglob("*")
                if p.is_file() and not p.is_symlink() and p.parts[len(root.parts)] != "bin"
            )
        self._set_manifest(root, manifest)
        env = {
            "MV_FAKEGIT": "ok",
            "MV_FAKEGIT_MANIFEST": str(root / "bin" / "manifest.bin"),
            "MV_FAKEGIT_HEAD_SUMS": str(root / "bin" / "head-sums"),
        }
        return root, env

    def _run_cli(self, root, *args, extra_env=None):
        env = dict(os.environ)
        env["PATH"] = str(root / "bin") + os.pathsep + env.get("PATH", "")
        env.update(extra_env or {})
        return subprocess.run(
            [sys.executable, "-B", "tools/router_index.py", *args],
            cwd=root, capture_output=True, text=True, timeout=120, env=env,
        )

    def _fixture_env(self, root, extra_env):
        env = dict(os.environ)
        env["PATH"] = str(root / "bin") + os.pathsep + env.get("PATH", "")
        env.update(extra_env or {})
        return env

    def _load_mod(self, root):
        spec = importlib.util.spec_from_file_location(
            "mv_router_under_test", root / "tools" / "router_index.py")
        mod = importlib.util.module_from_spec(spec)
        old, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.dont_write_bytecode = old
        return mod

    def _load_publisher(self, root):
        spec = importlib.util.spec_from_file_location(
            "mv_publisher_under_test", root / "tools" / "rebuild_monorepo_indexes.py")
        mod = importlib.util.module_from_spec(spec)
        old, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.dont_write_bytecode = old
        return mod

    def _mount_bytes(self, root):
        """Return the published mount as bytes: its whole content, not its names."""
        return {p.relative_to(root).as_posix(): p.read_bytes()
                for p in (root / "catalogue/router").rglob("*") if p.is_file()}

    def _publish(self, root, env, mod, *, extra_env=None):
        """Execute the publisher the refusal names, as the operator would."""
        return subprocess.run(shlex.split(mod.PUBLISH_COMMAND), cwd=root, text=True,
                              capture_output=True, timeout=300,
                              env=self._fixture_env(root, dict(env, **(extra_env or {}))))

    def _last_report(self, result):
        """Return the result with only the two typed report lines on stderr.

        A step of the run may write its own note or refusal before the
        publisher's report; the contract is that the publisher's class is the
        last two lines, so a control that injected such a step trims to them.
        The raw stream is judged first: a traceback anywhere in it is a defect
        the trim must not hide.
        """
        self.assertNotIn("Traceback", result.stderr)
        return subprocess.CompletedProcess(
            result.args, result.returncode, result.stdout,
            "\n".join(result.stderr.splitlines()[-2:]) + "\n")

    def _publisher_refusal(self, result, reason=None):
        """Parse the human line and the typed line the publisher writes."""
        self.assertNotIn("Traceback", result.stderr)
        lines = result.stderr.splitlines()
        self.assertEqual(len(lines), 2, result.stderr)
        self.assertIn("REBUILD_FAIL", lines[0])
        payload = json.loads(lines[1])
        self.assertEqual(payload["schema"], "ctx.rebuild-refusal.v1")
        for key in ("reason", "retry_after", "next_command", "run_id", "detail"):
            self.assertIn(key, payload)
        # One declared class per failure family, never a blanket reason: a caller
        # that names the cause it planted pins the mapping, and one that does not
        # still cannot pass on a class the publisher never declares.
        self.assertIn(payload["reason"], PUBLISHER_CAUSES)
        if reason is not None:
            self.assertEqual(payload["reason"], reason)
        self.assertEqual(payload["next_command"],
                         "python3 -B tools/rebuild_monorepo_indexes.py --explain "
                         + payload["reason"])
        return payload

    def _load_validate(self, root):
        spec = importlib.util.spec_from_file_location(
            "mv_fixture_validate", root / "router" / "kit" / "tools" / "jsonschema_lite.py")
        mod = importlib.util.module_from_spec(spec)
        old, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.dont_write_bytecode = old
        return mod.validate

    def _snapshot(self, root):
        snap = {}
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root).as_posix()
            if rel == "bin" or rel.startswith("bin/"):
                continue
            if path.is_symlink() or path.is_file():
                snap[rel] = path.read_bytes() if path.is_file() and not path.is_symlink() else None
            elif path.is_dir():
                snap[rel + "/"] = None
        return snap

    def _base_files(self):
        return {
            "a.md": "# A\n\nSee [B](b.md).\n",
            "b.md": "# B\n",
            "sub/c.txt": "hello\n",
        }

    def _coverage_line(self, root):
        manifest = (root / "bin" / "manifest.bin").read_bytes().decode("utf-8").split("\0")
        generated = {"catalogue/nodes.jsonl", "catalogue/routes.tsv"}
        prefixes = ("router/index/", "catalogue/router/")
        count = sum(1 for e in manifest if e and e not in generated
                    and not e.startswith(prefixes))
        return "METAVIEWER_ROUTER_COVERAGE 100%% %d files\n" % count

    # -- contract fixtures (positive plus single-fault mutants) ----------
    def test_contract_fixtures(self):
        root, _env = self._tree({"a.md": "x\n"})
        schema = json.loads((root / "router/kit/standards/schemas/ctx.node.v2.schema.json").read_text())
        self.assertEqual(set(schema["required"]), REQUIRED_KEYS)
        self.assertEqual(schema["properties"]["schema"], {"const": "ctx.node.v2"})
        self.assertFalse(schema["additionalProperties"])
        validate = self._load_validate(root)
        self.assertEqual(validate(VALID_NODE, schema), [])
        bad_cases = {
            "extra property": _mutant(path="a.md"),
            "short digest": _mutant(source_sha256="abc"),
            "17 anchors": _mutant(anchors=[{"a": "s%d" % i, "role": "section"} for i in range(17)]),
            "bad id": _mutant(id="0bad"),
            "bad kind": _mutant(kind="router"),
            "missing title": {k: v for k, v in VALID_NODE.items() if k != "title"},
            "empty purpose": _mutant(purpose=""),
        }
        for name, node in bad_cases.items():
            with self.subTest(name=name):
                self.assertTrue(validate(node, schema), name)

    def test_module_contract(self):
        root, _env = self._tree({"a.md": "x\n"})
        before = self._snapshot(root)
        mod = self._load_mod(root)
        self.assertTrue(issubclass(mod.RouterError, ValueError))
        self.assertEqual(mod.Material.__dataclass_fields__["nodes_jsonl"].type, bytes)
        self.assertEqual(mod.CORPUS, "metaviewer")
        for name in ("tracked_paths", "compile_material", "check_doc_links",
                     "check_nodes", "verify_kit", "main"):
            self.assertTrue(callable(getattr(mod, name)), name)
        self.assertEqual(self._snapshot(root), before)

    # -- build then check ------------------------------------------------
    def test_build_then_check(self):
        root, env = self._tree(self._base_files())
        built = self._run_cli(root, extra_env=env)
        self.assertEqual(built.returncode, 0, built.stderr)
        self.assertEqual(built.stdout, self._coverage_line(root))
        nodes = root / "catalogue" / "nodes.jsonl"
        self.assertTrue(nodes.is_file())
        checked = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(checked.stdout, self._coverage_line(root))
        nodes.unlink()
        missing = self._run_cli(root, "--check", extra_env=env)
        self.assertNotEqual(missing.returncode, 0)
        self.assertIn("Stale or incomplete router", missing.stderr)
        self.assertEqual(missing.stdout, "")

    def test_tracked_unrouted_file(self):
        files = self._base_files()
        root, env = self._tree(files)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        self._write_file(root, "planted.md", "# P\n")
        manifest = (root / "bin" / "manifest.bin").read_bytes().decode("utf-8")
        entries = sorted(e for e in manifest.split("\0") if e) + ["planted.md"]
        self._set_manifest(root, sorted(entries))
        checked = self._run_cli(root, "--check", extra_env=env)
        self.assertNotEqual(checked.returncode, 0)
        self.assertIn("Stale or incomplete router", checked.stderr)
        self.assertIn("coverage mismatch", checked.stderr)

    def test_removed_source(self):
        root, env = self._tree(self._base_files())
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        (root / "b.md").unlink()
        checked = self._run_cli(root, "--check", extra_env=env)
        self.assertNotEqual(checked.returncode, 0)
        self.assertIn("missing source", checked.stderr)
        manifest = (root / "bin" / "manifest.bin").read_bytes().decode("utf-8")
        entries = sorted(e for e in manifest.split("\0") if e and e != "b.md")
        self._set_manifest(root, entries)
        dropped = self._run_cli(root, "--check", extra_env=env)
        self.assertNotEqual(dropped.returncode, 0)
        self.assertIn("coverage mismatch", dropped.stderr)

    def test_modified_source_bytes(self):
        root, env = self._tree(self._base_files())
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        path = root / "sub" / "c.txt"
        path.write_bytes(b"HELLO\n")
        checked = self._run_cli(root, "--check", extra_env=env)
        self.assertNotEqual(checked.returncode, 0)
        self.assertIn("Stale or incomplete router", checked.stderr)

    def test_canonical_and_deterministic(self):
        files = self._base_files()
        root_a, env_a = self._tree(files)
        root_b, env_b = self._tree(files)
        manifest = (root_a / "bin" / "manifest.bin").read_bytes().decode("utf-8")
        entries = sorted(e for e in manifest.split("\0") if e)
        self._set_manifest(root_b, list(reversed(entries)))
        self.assertEqual(self._run_cli(root_a, extra_env=env_a).returncode, 0)
        self.assertEqual(self._run_cli(root_b, extra_env=env_b).returncode, 0)
        text_a = (root_a / "catalogue" / "nodes.jsonl").read_bytes()
        text_b = (root_b / "catalogue" / "nodes.jsonl").read_bytes()
        self.assertEqual(text_a, text_b)
        self.assertTrue(text_a.endswith(b"\n") and not text_a.endswith(b"\n\n"))
        rows = text_a.split(b"\n")
        mutants = {
            "reordered rows": b"\n".join([rows[1], rows[0]] + rows[2:]),
            "padded byte": text_a + b" ",
            "stripped newline": text_a[:-1],
        }
        for name, payload in mutants.items():
            with self.subTest(name=name):
                (root_a / "catalogue" / "nodes.jsonl").write_bytes(payload)
                checked = self._run_cli(root_a, "--check", extra_env=env_a)
                self.assertNotEqual(checked.returncode, 0, name)
                self.assertIn("Stale or incomplete router", checked.stderr)

    def test_paths_and_symlinks(self):
        faults = {
            "absolute": (["/etc/hostname"], None),
            "traversal": (["sub/../../escape.md"], None),
            "backslash": (["a\\b.md"], None),
            "empty segment": (["sub//x.md"], None),
            "duplicate": (["a.md", "a.md"], None),
            "non-utf8": (None, b"\xff.md\0a.md\0"),
        }
        for name, (entries, raw) in faults.items():
            with self.subTest(name=name):
                root, env = self._tree({"a.md": "x\n", "sub/y.md": "y\n"})
                if raw is None:
                    base = (root / "bin" / "manifest.bin").read_bytes().decode("utf-8")
                    entries = sorted(e for e in base.split("\0") if e) + entries
                    self._set_manifest(root, entries)
                else:
                    self._set_manifest_bytes(root, raw)
                built = self._run_cli(root, extra_env=env)
                self.assertNotEqual(built.returncode, 0, name)
                self.assertFalse((root / "catalogue" / "nodes.jsonl").exists(), name)
        link_cases = {
            "symlink file": ("link.md", "a.md", False),
            "broken symlink": ("dead.md", "nowhere.md", False),
            "directory entry": ("sub", None, True),
        }
        for name, (entry, target, is_dir) in link_cases.items():
            with self.subTest(name=name):
                root, env = self._tree({"a.md": "x\n", "sub/y.md": "y\n"})
                if not is_dir:
                    (root / entry).symlink_to(target)
                base = (root / "bin" / "manifest.bin").read_bytes().decode("utf-8")
                entries = sorted(e for e in base.split("\0") if e) + [entry]
                self._set_manifest(root, sorted(entries))
                built = self._run_cli(root, extra_env=env)
                self.assertNotEqual(built.returncode, 0, name)
                self.assertFalse((root / "catalogue" / "nodes.jsonl").exists(), name)
        with self.subTest(name="symlink ancestor"):
            root, env = self._tree({"a.md": "x\n", "sub/y.md": "y\n"})
            (root / "alias").symlink_to("sub", target_is_directory=True)
            base = (root / "bin" / "manifest.bin").read_bytes().decode("utf-8")
            entries = sorted(e for e in base.split("\0") if e) + ["alias/y.md"]
            self._set_manifest(root, sorted(entries))
            built = self._run_cli(root, extra_env=env)
            self.assertNotEqual(built.returncode, 0)
            self.assertFalse((root / "catalogue" / "nodes.jsonl").exists())

    def test_identity_inverse(self):
        files = {
            "README.md": "root\n",
            "agents/README.md": "a\n",
            "core/README.md": "c\n",
            "contracts/examples/" + "y" * 26 + ".json": "{}\n",
            "dir/nested/deep/file.txt": "t\n",
            ".gitignore": "*\n",
            "sp ace.md": "s\n",
        }
        root, _env = self._tree(files)
        mod = self._load_mod(root)
        schema = json.loads((root / "router/kit/standards/schemas/ctx.node.v2.schema.json").read_text())
        validate = self._load_validate(root)
        paths = sorted(files)
        ids = mod._derive_ids(paths, "metaviewer")
        self.assertEqual(set(ids), set(paths))
        self.assertEqual(len(set(ids.values())), len(paths))
        pattern = re.compile(r"^[A-Za-z][A-Za-z0-9._:-]{0,31}$")
        for rel, ident in ids.items():
            self.assertTrue(pattern.match(ident), (rel, ident))
            self.assertLessEqual(len(b"metaviewer") + 1 + len(ident.encode("utf-8")), 32, rel)
        material = mod.compile_material(root, paths, corpus="metaviewer",
                                        ids=ids, schema=schema, validate=validate)
        rows = material.routes_tsv.decode("utf-8").splitlines()
        self.assertEqual(rows[0], "id\tpath")
        pairs = [line.split("\t") for line in rows[1:]]
        self.assertEqual({p: i for i, p in pairs}, ids)
        self.assertEqual(len(material.nodes_jsonl.decode("utf-8").splitlines()), len(paths))
        with self.assertRaises(mod.RouterError):
            short = dict(ids)
            short.pop(paths[0])
            mod.compile_material(root, paths, corpus="metaviewer", ids=short,
                                 schema=schema, validate=validate)
        with self.assertRaises(mod.RouterError):
            long_ids = dict(ids)
            long_ids["extra.md"] = "extra"
            mod.compile_material(root, paths, corpus="metaviewer", ids=long_ids,
                                 schema=schema, validate=validate)
        with self.assertRaises(mod.RouterError):
            dup = dict(ids)
            dup[paths[1]] = dup[paths[0]]
            mod.compile_material(root, paths, corpus="metaviewer", ids=dup,
                                 schema=schema, validate=validate)

    def test_schema_and_width(self):
        root, _env = self._tree({"a.md": "x\n"})
        mod = self._load_mod(root)
        schema = json.loads((root / "router/kit/standards/schemas/ctx.node.v2.schema.json").read_text())
        validate = self._load_validate(root)
        with self.assertRaises(mod.RouterError):
            mod.compile_material(root, ["a.md"], corpus="metaviewer", ids={"a.md": "0bad"},
                                 schema=schema, validate=validate)
        with self.assertRaises(mod.RouterError):
            mod.compile_material(root, ["a.md"], corpus="metaviewer", ids={"a.md": "i" * 22},
                                 schema=schema, validate=validate)
        ok = mod.compile_material(root, ["a.md"], corpus="metaviewer", ids={"a.md": "i" * 21},
                                  schema=schema, validate=validate)
        self.assertEqual(ok.source_paths, ("a.md",))
        with self.assertRaises(mod.RouterError):
            mod.compile_material(root, ["a.md"], corpus="Bad!", ids={"a.md": "amd"},
                                 schema=schema, validate=validate)
        with self.assertRaises(mod.RouterError):
            mod.compile_material(root, ["a.md"], corpus="metaviewer", ids={"a.md": "amd"},
                                 schema=schema, validate=lambda _n, _s: ["boom"])

    def _doc_files(self, index_body):
        return {
            "index.md": index_body,
            "other.md": "# Other\n",
            "sub/page.md": "# Page\n",
        }

    def _passing_index(self):
        return (
            "# I\n\n"
            "[page](sub/page.md)\n"
            "[page frag](sub/page.md#sec)\n"
            "[page query](sub/page.md?x=1)\n"
            "![img](sub/page.md)\n"
            "[ref][other-ref]\n"
            "[collapsed][]\n"
            "[shortcut-alone]\n"
            "[TARGET] [CITED] literal brackets\n"
            "<https://example.com/x> <mail@example.com> <PLACEHOLDER>\n"
            '<a href="other.md">t</a> <img src=\'sub/page.md\'>\n'
            "[frag](#sec)\n"
            "[ext](https://example.com) [mail](mailto:a@b.c)\n"
            "[dir](sub) [rooted](/other.md)\n"
            "[encoded](sub%2Fpage.md)\n"
            "[dot](./other.md)\n"
            "```\n[broken](nope.md)\n```\n"
            "`[inline](nope.md)`\n"
            "<!-- [comment](nope.md) -->\n"
            "\n[other-ref]: other.md\n"
            "[collapsed]: sub/page.md \"a title\"\n"
            "[shortcut-alone]: other.md\n"
        )

    def test_doc_link_targets(self):
        root, env = self._tree(self._doc_files(self._passing_index()))
        built = self._run_cli(root, extra_env=env)
        self.assertEqual(built.returncode, 0, built.stderr)
        checked = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        mutants = {
            "inline missing": "[page](sub/missing.md)",
            "image missing": "![img](sub/missing.md)",
            "reference missing": "[ref][gone-ref]\n\n[gone-ref]: sub/missing.md\n",
            "collapsed missing": "[collapsed2][]\n\n[collapsed2]: sub/missing.md\n",
            "undefined reference": "[ref][nosuchref]",
            "html href missing": '<a href="sub/missing.md">t</a>',
            "html src missing": "<img src='sub/missing.md'>",
            "escaping": "[e](../../etc/hostname)",
            "empty destination": "[e]()",
            "ambiguous scheme": "[w](file.md:12)",
        }
        for name, snippet in mutants.items():
            with self.subTest(name=name):
                mutant_root, mutant_env = self._tree(
                    self._doc_files(self._passing_index() + "\n" + snippet + "\n"))
                built = self._run_cli(mutant_root, extra_env=mutant_env)
                self.assertEqual(built.returncode, 0, built.stderr)
                checked = self._run_cli(mutant_root, "--check", extra_env=mutant_env)
                self.assertNotEqual(checked.returncode, 0, name)
                self.assertIn("broken doc link", checked.stderr, name)
        with self.subTest(name="deleted target still fails after rebuild"):
            mutant_root, mutant_env = self._tree(self._doc_files(self._passing_index()))
            self.assertEqual(self._run_cli(mutant_root, extra_env=mutant_env).returncode, 0)
            (mutant_root / "other.md").unlink()
            manifest = (mutant_root / "bin" / "manifest.bin").read_bytes().decode("utf-8")
            entries = sorted(e for e in manifest.split("\0") if e and e != "other.md")
            self._set_manifest(mutant_root, entries)
            rebuilt = self._run_cli(mutant_root, extra_env=mutant_env)
            self.assertEqual(rebuilt.returncode, 0, rebuilt.stderr)
            checked = self._run_cli(mutant_root, "--check", extra_env=mutant_env)
            self.assertNotEqual(checked.returncode, 0)
            self.assertIn("broken doc link", checked.stderr)

    def test_kit_dependency_and_exit(self):
        for missing in ("schema", "validator", "builder", "thesaurus"):
            with self.subTest(missing=missing):
                root, env = self._tree(self._base_files(), drop=(missing,))
                built = self._run_cli(root, extra_env=env)
                self.assertNotEqual(built.returncode, 0, missing)
                self.assertTrue(built.stderr.startswith("Router error:"), built.stderr)
                self.assertFalse((root / "catalogue" / "nodes.jsonl").exists(), missing)
        root, env = self._tree(self._base_files())
        env_fail = dict(env, MV_BUILDER_MODE="fail")
        failed = self._run_cli(root, extra_env=env_fail)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("kit builder failed", failed.stderr)
        self.assertNotIn("fixture builder refused", failed.stderr)
        mod = self._load_mod(root)
        schema = json.loads((root / "router/kit/standards/schemas/ctx.node.v2.schema.json").read_text())
        validate = self._load_validate(root)
        material = mod.compile_material(
            root, ["a.md"], corpus="metaviewer", ids={"a.md": "amd"},
            schema=schema, validate=validate)
        with mock.patch.dict(os.environ, {"MV_BUILDER_MODE": "sleep"}):
            with self.assertRaises(mod.RouterError):
                mod.verify_kit(root, material, corpus="metaviewer", timeout_s=0.1)

    def test_builder_argv_and_check_scope(self):
        root, env = self._tree(self._base_files())
        record = os.path.join(self.harness, "builder_argv.txt")
        env_rec = dict(env, MV_BUILDER_RECORD=record)
        self.assertEqual(self._run_cli(root, extra_env=env_rec).returncode, 0)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env_rec).returncode, 0)
        with open(record, encoding="utf-8") as fh:
            lines = [line for line in fh.read().splitlines() if line]
        self.assertEqual(len(lines), 4)
        for index, line in enumerate(lines):
            want_check = index % 2 == 1
            with self.subTest(line=line):
                parts = line.split(" ")
                self.assertIn("--nodes", parts)
                self.assertIn("--out", parts)
                self.assertIn("--thesaurus", parts)
                self.assertIn("--corpus", parts)
                self.assertEqual(parts[parts.index("--corpus") + 1], "metaviewer")
                self.assertNotIn("--gate", parts)
                out = parts[parts.index("--out") + 1]
                nodes = parts[parts.index("--nodes") + 1]
                self.assertFalse(out.startswith(str(root)), out)
                self.assertFalse(nodes.startswith(str(root)), nodes)
                if want_check:
                    self.assertIn("--check", parts)
                else:
                    self.assertNotIn("--check", parts)
        self.assertFalse((root / "router" / "index").exists())
        leftovers = [p for p in root.rglob("*.chk")]
        self.assertEqual(leftovers, [])

    def test_check_is_read_only(self):
        root, env = self._tree(self._base_files())
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        before = self._snapshot(root)
        checked = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertEqual(self._snapshot(root), before)
        (root / "sub" / "c.txt").write_bytes(b"dirty\n")
        failing = self._run_cli(root, "--check", extra_env=env)
        self.assertNotEqual(failing.returncode, 0)
        (root / "sub" / "c.txt").write_bytes(b"hello\n")
        self.assertEqual(self._snapshot(root), before)
        shutil.rmtree(root / "catalogue")
        absent = self._run_cli(root, "--check", extra_env=env)
        self.assertNotEqual(absent.returncode, 0)
        self.assertFalse((root / "catalogue").exists())

    def test_self_artifact_policy(self):
        files = dict(self._base_files())
        files["catalogue/nodes.jsonl"] = "placeholder\n"
        files["catalogue/routes.tsv"] = "placeholder\n"
        files["router/index/i.json"] = "{}\n"
        files["catalogue/router/r.json"] = "{}\n"
        root, env = self._tree(files)
        built = self._run_cli(root, extra_env=env)
        self.assertEqual(built.returncode, 0, built.stderr)
        self.assertEqual(built.stdout, self._coverage_line(root))
        rows = (root / "catalogue" / "nodes.jsonl").read_bytes().decode("utf-8").splitlines()
        generated_digests = {
            hashlib.sha256((root / rel).read_bytes()).hexdigest()
            for rel in ("router/index/i.json", "catalogue/router/r.json")
        }
        # The copied ownership reader is also an owned, routed source file.
        self.assertEqual(len(rows), len(self._base_files()) + 6)
        for row in rows:
            self.assertNotIn(json.loads(row)["source_sha256"], generated_digests)
        self._publish_mount(root)
        # Cover the additional generated fixture too.
        sha = root / "router/index/SHA256SUMS"
        rel = "catalogue/router/r.json"
        sha.write_text(sha.read_text() + hashlib.sha256((root / rel).read_bytes()).hexdigest() + "  " + rel + "\n")
        checked = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        (root / "b.md").unlink()
        dropped = self._run_cli(root, "--check", extra_env=env)
        self.assertNotEqual(dropped.returncode, 0)

    def test_git_argv_and_manifest_rules(self):
        root, env = self._tree(self._base_files())
        record = os.path.join(self.harness, "git_argv.txt")
        env_rec = dict(env, MV_FAKEGIT_RECORD=record)
        self.assertEqual(self._run_cli(root, extra_env=env_rec).returncode, 0)
        with open(record, encoding="utf-8") as fh:
            argv = fh.read().split("\n")
        self.assertEqual(argv[0], str(root / "bin" / "git"))
        self.assertEqual(argv[1:], ["-C", str(root), "ls-files", "-z", "--cached"])
        failing = self._run_cli(root, extra_env=dict(env, MV_FAKEGIT="fail"))
        self.assertNotEqual(failing.returncode, 0)
        self.assertNotIn("fixture git stderr", failing.stderr)
        empty = self._run_cli(root, extra_env=dict(env, MV_FAKEGIT="empty"))
        self.assertNotEqual(empty.returncode, 0)
        mod = self._load_mod(root)
        with mock.patch.object(mod.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired("git", 60)):
            with self.assertRaises(mod.RouterError):
                mod.tracked_paths(root)

    def _publish_mount(self, root, *, docs=None):
        if docs is None:
            docs = (root / "catalogue/nodes.jsonl").read_bytes()
        self._write_file(root, "catalogue/router/docs/0.jsonl", docs)
        paths = ["catalogue/nodes.jsonl", "catalogue/router/docs/0.jsonl"]
        self._write_file(root, "router/index/SHA256SUMS", "".join(
            hashlib.sha256((root / rel).read_bytes()).hexdigest() + "  " + rel + "\n"
            for rel in paths))

    def test_mount_freshness_controls(self):
        root, env = self._tree(self._base_files())
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        self._publish_mount(root)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        docs = root / "catalogue/router/docs/0.jsonl"
        original = docs.read_bytes()
        docs.write_bytes(b"".join(original.splitlines(keepends=True)[1:]))
        rejected = self._run_cli(root, "--check", extra_env=env)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("SHA256SUMS mismatch", rejected.stderr)
        # Even fresh hashes cannot bless a mount with a missing id.
        sha = root / "router/index/SHA256SUMS"
        sha.write_text("".join(hashlib.sha256((root / rel).read_bytes()).hexdigest() + "  " + rel + "\n"
                               for rel in ("catalogue/nodes.jsonl", "catalogue/router/docs/0.jsonl")))
        rejected = self._run_cli(root, "--check", extra_env=env)
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn("mount ids != nodes ids", rejected.stderr)
        self._publish_mount(root)
        sha.write_text("")
        empty_sums = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(empty_sums.returncode, 1)
        empty_payload = self._refusal(empty_sums)
        self.assertEqual(empty_payload["reason"], "E_STALE_MOUNT")
        self.assertEqual(empty_payload["next_command"],
                         "python3 -B tools/rebuild_monorepo_indexes.py")
        self._publish_mount(root)
        sha.unlink()
        missing_sums = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(missing_sums.returncode, 1)
        missing_payload = self._refusal(missing_sums)
        self.assertEqual(missing_payload["reason"], "E_STALE_MOUNT")
        self.assertEqual(missing_payload["run_id"], empty_payload["run_id"])
        self.assertIn("missing mount or SHA256SUMS", missing_payload["detail"])
        # The emitted follow-up is the publisher that republishes the mount;
        # --explain still carries the owner-level repair text beside it.
        explained = self._explain(root, env, "E_STALE_MOUNT")
        self.assertEqual(explained.returncode, 0, explained.stderr)
        self.assertEqual(json.loads(explained.stdout)["reason"], "E_STALE_MOUNT")
        # A published mount whose docs directory is gone is a mount defect, not a
        # compiler artifact: the emitted build cannot republish the mount.
        self._publish_mount(root)
        shutil.rmtree(root / "catalogue/router/docs")
        missing_docs = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(missing_docs.returncode, 1)
        missing_docs_payload = self._refusal(missing_docs)
        self.assertEqual(missing_docs_payload["reason"], "E_STALE_MOUNT")
        self.assertEqual(missing_docs_payload["run_id"], empty_payload["run_id"])
        self.assertIn("missing or inaccessible mount docs or SHA256SUMS",
                      missing_docs_payload["detail"])
        self._publish_mount(root)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_corpus_agreement(self):
        root, env = self._tree(self._base_files())
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 1)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        self._write_file(root, "catalogue/protocol.json", '{"mounts": [{"corpus": "metaviewer", "path": "catalogue/router"}]}\n')
        manifest = (root / "bin" / "manifest.bin").read_bytes().decode("utf-8")
        entries = sorted(e for e in manifest.split("\0") if e) + ["catalogue/protocol.json"]
        self._set_manifest(root, sorted(entries))
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        self._publish_mount(root)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        self._write_file(root, "catalogue/protocol.json", '{"mounts": [{"corpus": "other", "path": "catalogue/router"}]}\n')
        mismatch_build = self._run_cli(root, extra_env=env)
        self.assertNotEqual(mismatch_build.returncode, 0)
        self.assertIn("corpus mismatch", mismatch_build.stderr)
        mismatch = self._run_cli(root, "--check", extra_env=env)
        self.assertNotEqual(mismatch.returncode, 0)
        self.assertIn("corpus mismatch", mismatch.stderr)
        self._write_file(root, "catalogue/protocol.json", "{broken\n")
        broken_build = self._run_cli(root, extra_env=env)
        self.assertNotEqual(broken_build.returncode, 0)
        broken = self._run_cli(root, "--check", extra_env=env)
        self.assertNotEqual(broken.returncode, 0)

    def test_routes_lookup_roundtrip_and_negatives(self):
        root, env = self._tree(self._base_files())
        built = self._run_cli(root, extra_env=env)
        self.assertEqual(built.returncode, 0, built.stderr)
        routes = root / "catalogue" / "routes.tsv"
        self.assertTrue(routes.is_file())
        raw_routes = routes.read_bytes()
        lines = raw_routes.decode("utf-8").splitlines()
        self.assertEqual(lines[0], "id\tpath")
        lookup = dict(line.split("\t") for line in lines[1:])
        self._publish_mount(root)
        for line in (root / "catalogue/router/docs/0.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                ident = json.loads(line)["id"]
                self.assertIn(ident, lookup)
                self.assertTrue((root / lookup[ident]).is_file())
        checked = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        # Negative 1: deleting routes.tsv fails --check rc=1 naming routes.tsv.
        routes.unlink()
        missing = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(missing.returncode, 1)
        self.assertIn("routes.tsv", missing.stderr)
        # Negative 2: corrupting one row in routes.tsv fails --check rc=1 naming routes.tsv.
        corrupted = "\n".join([lines[0], "corrupted-id\ta.md"] + lines[2:]) + "\n"
        routes.write_text(corrupted, encoding="utf-8")
        corrupt_res = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(corrupt_res.returncode, 1)
        self.assertIn("routes.tsv", corrupt_res.stderr)
        # Negative 3: mount id unresolved in lookup fails check_mount_freshness.
        mod = self._load_mod(root)
        schema = json.loads((root / "router/kit/standards/schemas/ctx.node.v2.schema.json").read_text())
        validate = self._load_validate(root)
        manifest = (root / "bin" / "manifest.bin").read_bytes().decode("utf-8").split("\0")
        sources = tuple(p for p in manifest if p and not mod._is_generated(p))
        material = mod.compile_material(
            root, sources, corpus="metaviewer", ids=mod._derive_ids(sources, "metaviewer"),
            schema=schema, validate=validate)
        routes.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")
        with self.assertRaises(mod.RouterError) as ctx:
            mod.check_mount_freshness(root, material)
        self.assertIn("routes.tsv", str(ctx.exception))
        # Restore valid routes.tsv and verify positive pass again.
        routes.write_bytes(raw_routes)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_protocol_targets_and_negatives(self):
        root, env = self._tree(self._base_files())
        # Bare fixture without protocol.json is allowed.
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        proto_obj = {
            "schema": "ctx.protocol.v2",
            "mounts": [{"corpus": "metaviewer", "path": "catalogue/router", "priority": 0}],
            "router": {
                "answer_schema": "ctx.shortlist.v2",
                "path_rule": "lookup:catalogue/routes.tsv",
                "params": "catalogue/router/params.json",
            },
        }
        self._write_file(root, "catalogue/protocol.json", json.dumps(proto_obj) + "\n")
        self._write_file(root, "catalogue/router/params.json", "{}\n")
        manifest = (root / "bin" / "manifest.bin").read_bytes().decode("utf-8")
        entries = sorted(e for e in manifest.split("\0") if e) + ["catalogue/protocol.json"]
        self._set_manifest(root, sorted(entries))
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        self._publish_mount(root)
        sha = root / "router/index/SHA256SUMS"
        rel_params = "catalogue/router/params.json"
        sha.write_text(
            sha.read_text()
            + hashlib.sha256((root / rel_params).read_bytes()).hexdigest()
            + "  " + rel_params + "\n"
        )
        # Valid protocol control: both targets exist -> rc=0.
        valid = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(valid.returncode, 0, valid.stderr)
        # Dangling path_rule target -> rc=1 with distinct dangling path_rule message.
        bad_rule = json.loads(json.dumps(proto_obj))
        bad_rule["router"]["path_rule"] = "lookup:catalogue/missing_routes.tsv"
        self._write_file(root, "catalogue/protocol.json", json.dumps(bad_rule) + "\n")
        dangling_rule = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(dangling_rule.returncode, 1)
        self.assertIn("dangling path_rule", dangling_rule.stderr)
        # Dangling params target -> rc=1 with distinct dangling params message.
        bad_params = json.loads(json.dumps(proto_obj))
        bad_params["router"]["params"] = "catalogue/router/missing_params.json"
        self._write_file(root, "catalogue/protocol.json", json.dumps(bad_params) + "\n")
        dangling_params = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(dangling_params.returncode, 1)
        self.assertIn("dangling params", dangling_params.stderr)
        # Restore protocol.json and delete params.json on disk -> rc=1 dangling params.
        self._write_file(root, "catalogue/protocol.json", json.dumps(proto_obj) + "\n")
        (root / rel_params).unlink()
        deleted_params = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(deleted_params.returncode, 1)
        self.assertIn("dangling params", deleted_params.stderr)

    def test_live_bootstrap_check_and_mutant(self):
        # [TARGET, unit decision] tools/gate.sh's unit discovery runs this
        # inventory/receipt check. Privacy here is fixture-scoped only.
        repo = SCRIPT_SRC.parent.parent
        kit = Path(self.harness) / "kit"
        shutil.copytree(repo / "router/kit", kit,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "tmp"))
        # Restore published receipt evidence; *.log is intentionally git-ignored.
        evidence = json.loads((repo / "router/index/bootstrap_logs.json").read_text())
        for name, content in evidence.items():
            self.assertEqual(Path(name).name, name)
            log = kit / "logs" / name
            log.parent.mkdir(exist_ok=True)
            log.write_text(content)
        deny = Path(self.harness) / "deny.txt"
        deny.write_text("FIXTURE-ONLY-" + "9f807521bca641d38d7e" + "\n")
        argv = [sys.executable, "-B", str(kit / "tools/bootstrap_kit.py"),
                "--check", "--root", str(kit), "--deny-list", str(deny)]
        clean = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        self.assertEqual(clean.returncode, 0, clean.stdout + clean.stderr)
        victim = kit / "tools/gates_v2.py"
        raw = victim.read_bytes()
        victim.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        mutant = subprocess.run(argv, capture_output=True, text=True, timeout=60)
        self.assertNotEqual(mutant.returncode, 0)
        self.assertIn("tools/gates_v2.py", mutant.stdout + mutant.stderr)

    def test_usage_errors(self):
        root, env = self._tree(self._base_files())
        for args in (("--bogus",), ("--help",), ("a.md",)):
            with self.subTest(args=args):
                result = self._run_cli(root, *args, extra_env=env)
                self.assertEqual(result.returncode, 2, args)
                self.assertTrue(result.stderr.startswith("Router error:"), result.stderr)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        twice = self._run_cli(root, "--check", "--check", extra_env=env)
        self.assertEqual(twice.returncode, 0, twice.stderr)

    # -- typed refusal boundary ------------------------------------------
    def _refusal(self, result):
        """Parse the single typed refusal line the boundary writes to stderr."""
        self.assertNotIn("Traceback", result.stderr)
        lines = result.stderr.splitlines()
        self.assertEqual(len(lines), 2, result.stderr)
        payload = json.loads(lines[1])
        self.assertEqual(payload["schema"], "ctx.router-refusal.v1")
        for key in ("reason", "retry_after", "next_command", "run_id", "detail"):
            self.assertIn(key, payload)
        self.assertIsNone(payload["retry_after"])
        self.assertTrue(payload["next_command"].startswith("python3 -B tools/"),
                        payload["next_command"])
        self.assertEqual(lines[0], payload["detail"])
        self.assertLessEqual(len(lines[0]), 160)
        return payload

    def _follow_refusal(self, root, env, payload):
        return subprocess.run(shlex.split(payload["next_command"]), cwd=root,
                              text=True, capture_output=True, timeout=120,
                              env=self._fixture_env(root, env))

    def _explain(self, root, env, reason):
        """Ask for one reason document without going through next_command."""
        return subprocess.run(
            [sys.executable, "-B", "tools/router_index.py", "--explain", reason],
            cwd=root, text=True, capture_output=True, timeout=120,
            env=self._fixture_env(root, env))

    def test_kit_child_traceback_is_not_emitted_by_the_cli(self):
        root, env = self._tree(self._base_files())
        kit = SCRIPT_SRC.parent.parent / "router/kit/tools"
        for name in ("build_index_v2.py", "blocks.py"):
            shutil.copyfile(kit / name, root / "router/kit/tools" / name)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

        thesaurus = "router/kit/standards/thesaurus.json"
        self._write_file(root, thesaurus, "{\n")
        child = subprocess.run(
            [sys.executable, "-B", "router/kit/tools/build_index_v2.py",
             "--nodes", "catalogue/nodes.jsonl", "--thesaurus", thesaurus,
             "--out", "child-output", "--corpus", "metaviewer"],
            cwd=root, text=True, capture_output=True, timeout=30,
        )
        self.assertEqual(child.returncode, 1)
        self.assertIn("Traceback (most recent call last):", child.stderr)
        self.assertIn("JSONDecodeError", child.stderr)

        result = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("JSONDecodeError", result.stderr)
        refusal = self._refusal(result)
        self.assertEqual(refusal["reason"], "E_KIT_INPUT")
        self.assertEqual(refusal["detail"], "Router error: kit builder failed rc=1")
        explained = self._follow_refusal(root, env, refusal)
        self.assertEqual(explained.returncode, 0, explained.stderr)
        self.assertEqual(json.loads(explained.stdout)["reason"], "E_KIT_INPUT")
        self.assertEqual(self._refusal(self._run_cli(root, "--check", extra_env=env)), refusal)
        self._write_file(root, thesaurus, THESAURUS_JSON)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_published_mount_refusals_handoff_for_the_same_run_id(self):
        root, env = self._tree(self._base_files())
        publisher = self._load_mod(root).PUBLISH_COMMAND
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        self._publish_mount(root)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

        # A stale compiler artifact can be rebuilt even with a published mount.
        self._write_file(root, "catalogue/nodes.jsonl", b"{}\n")
        stale = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(stale.returncode, 1)
        index_refusal = self._refusal(stale)
        self.assertEqual(index_refusal["reason"], "E_STALE_INDEX")
        self.assertRegex(index_refusal["run_id"], r"^[0-9a-f]{16}$")
        rebuilt = self._follow_refusal(root, env, index_refusal)
        self.assertEqual(rebuilt.returncode, 0, rebuilt.stderr)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

        sums = root / "router/index/SHA256SUMS"
        nodes = (root / "catalogue/nodes.jsonl").read_bytes()
        first_row = nodes.split(b"\n", 1)[0] + b"\n"
        cases = (
            ("unreadable sums", b"\xff", None, "unreadable router/index/SHA256SUMS"),
            ("noncanonical sums path", b"0" * 64 + b"  ./nodes.jsonl\n", None,
             "non-canonical router/index/SHA256SUMS line"),
            ("unreadable shard", None, b"\xff", "unreadable catalogue/router/docs/0.jsonl"),
            ("malformed shard", None, b"{\n", "unparsable catalogue/router/docs/0.jsonl"),
            ("duplicate shard id", None, nodes + first_row, "duplicate id in catalogue/router/docs/0.jsonl"),
        )
        for case, sums_bytes, docs, diagnostic in cases:
            with self.subTest(case=case):
                try:
                    if sums_bytes is None:
                        # Rehash the shard so the check reaches the one bad input.
                        self._publish_mount(root, docs=docs)
                    else:
                        sums.write_bytes(sums_bytes)
                    result = self._run_cli(root, "--check", extra_env=env)
                    self.assertEqual(result.returncode, 1)
                    refusal = self._refusal(result)
                    self.assertEqual(refusal["reason"], "E_STALE_MOUNT")
                    self.assertEqual(refusal["run_id"], index_refusal["run_id"])
                    self.assertIn(diagnostic, refusal["detail"])
                    self.assertEqual(refusal["next_command"], publisher)
                    explained = self._explain(root, env, "E_STALE_MOUNT")
                    self.assertEqual(explained.returncode, 0, explained.stderr)
                    explanation = json.loads(explained.stdout)
                    self.assertEqual(explanation["schema"], "ctx.router-reason.v1")
                    self.assertEqual(explanation["reason"], "E_STALE_MOUNT")
                    self.assertEqual(explanation["next_command"], publisher)
                    self.assertIn("The index owner runs " + publisher, explanation["repair"])
                    self.assertEqual(self._refusal(self._run_cli(root, "--check", extra_env=env)),
                                     refusal)
                finally:
                    self._publish_mount(root)
                self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_changed_source_repair_chain_hands_off_to_the_publisher(self):
        # A real content change is not repaired by the build alone: the build
        # restales the published mount, so that class has to hand off to the
        # publisher instead of to an --explain that changes nothing.
        root, env = self._tree(self._base_files())
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        self._publish_mount(root)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        self._write_file(root, "b.md", "# B\n\nlonger now\n")

        stale = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(stale.returncode, 1)
        index_refusal = self._refusal(stale)
        self.assertEqual(index_refusal["reason"], "E_STALE_INDEX")
        self.assertEqual(index_refusal["next_command"], mod.BUILD_COMMAND)

        built = self._follow_refusal(root, env, index_refusal)
        self.assertEqual(built.returncode, 0, built.stderr)
        mount_refusal = self._refusal(self._run_cli(root, "--check", extra_env=env))
        self.assertEqual(mount_refusal["reason"], "E_STALE_MOUNT")
        self.assertEqual(mount_refusal["run_id"], index_refusal["run_id"])
        self.assertEqual(mount_refusal["next_command"], mod.PUBLISH_COMMAND)
        self.assertNotIn("--explain", mount_refusal["next_command"])

    def _run_with_broken_sink(self, root, env, device, args):
        """Run the CLI against a sink that refuses bytes, and return its refusal."""
        if device is None:
            read_end, sink = os.pipe()
            os.close(read_end)
        else:
            sink = os.open(device, os.O_WRONLY)
        try:
            result = subprocess.run(
                [sys.executable, "-B", "tools/router_index.py", *args],
                cwd=root, stdin=subprocess.DEVNULL, stdout=sink,
                stderr=subprocess.PIPE, text=True, timeout=120,
                env=self._fixture_env(root, env))
        finally:
            os.close(sink)
        self.assertEqual(result.returncode, 1, result.stderr)
        for marker in ("Traceback", "Exception ignored"):
            self.assertNotIn(marker, result.stderr)
        return self._refusal(result)

    def _install_publisher(self, root):
        """Install the real publisher and the legs it runs; nothing is stubbed."""
        repo = SCRIPT_SRC.parent.parent
        for rel in ("tools/rebuild_monorepo_indexes.py", "tools/route_docs.py",
                    "route/route_query.py"):
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(repo / rel, target)

    def test_unwritable_stdout_is_refused_without_a_shutdown_traceback(self):
        root, env = self._tree(self._base_files())
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        carriers = [("closed pipe", None), ("full device", "/dev/full")]
        for name, device in carriers:
            if device is not None and not os.path.exists(device):
                continue
            # --check is the mode the emitted follow-up names, so it is the mode
            # tested here; a writable sink recovers the same check.
            with self.subTest(carrier=name, args="--check"):
                refusal = self._run_with_broken_sink(root, env, device, ("--check",))
                self.assertEqual(refusal["reason"], "E_OUTPUT_UNWRITABLE")
                self.assertEqual(refusal["next_command"], mod.CHECK_COMMAND)
                settled = subprocess.run(
                    shlex.split(refusal["next_command"]), cwd=root, text=True,
                    capture_output=True, timeout=120,
                    env=self._fixture_env(root, env))
                self.assertEqual(settled.returncode, 0, settled.stderr)
                self.assertIn("METAVIEWER_ROUTER_COVERAGE 100%", settled.stdout)
        # Build mode is covered separately: it writes the compiler artifacts and
        # only then fails on the report, so re-running the same command against a
        # writable sink recovers the build. The emitted check proves the sink and
        # rebuilds nothing, so the retry has to be the original mode.
        refusal = self._run_with_broken_sink(root, env, None, ())
        self.assertEqual(refusal["reason"], "E_OUTPUT_UNWRITABLE")
        self.assertEqual(refusal["next_command"], mod.CHECK_COMMAND)
        rebuilt = self._run_cli(root, extra_env=env)
        self.assertEqual(rebuilt.returncode, 0, rebuilt.stderr)
        self.assertIn("METAVIEWER_ROUTER_COVERAGE 100%", rebuilt.stdout)
        # --explain is answered before the manifest is read, so its refusal has
        # no run_id and the emitted check cannot return the explanation either.
        # Recovery is a retry of the same command against a writable sink.
        refusal = self._run_with_broken_sink(root, env, None, ("--explain", "E_STALE_INDEX"))
        self.assertIsNone(refusal["run_id"])
        self.assertEqual(refusal["next_command"], mod.CHECK_COMMAND)
        explained = self._explain(root, env, "E_STALE_INDEX")
        self.assertEqual(explained.returncode, 0, explained.stderr)
        self.assertEqual(json.loads(explained.stdout)["reason"], "E_STALE_INDEX")

    def test_identity_keeps_the_run_it_computed_when_the_sink_refuses(self):
        # --identity answers the run the publisher repairs, and the manifest is
        # already read when the answer is written. A sink that refuses those bytes
        # must therefore name that same run instead of reporting a null identity
        # the process had already computed.
        root, env = self._tree(self._base_files())
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        identity = self._router_identity(root, env)
        refusal = self._run_with_broken_sink(root, env, None, ("--identity",))
        self.assertEqual(refusal["reason"], "E_OUTPUT_UNWRITABLE")
        self.assertEqual(refusal["run_id"], identity)
        recovered = self._run_cli(root, "--identity", extra_env=env)
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertEqual(json.loads(recovered.stdout)["run_id"], refusal["run_id"])

    def test_missing_stderr_descriptor_keeps_the_refusal_code(self):
        # A process that starts without a stderr descriptor carries None in
        # sys.stderr, and print(file=None) writes to stdout. The report must not
        # leak there, and flushing an absent stream must not replace the class's
        # exit code with a traceback's.
        root, env = self._tree(self._base_files())
        result = subprocess.run(
            [sys.executable, "-B", "tools/router_index.py", "--bogus"],
            cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, timeout=120,
            env=self._fixture_env(root, env),
            preexec_fn=lambda: os.close(2))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "")

    def test_missing_stdout_descriptor_keeps_the_refusal_code(self):
        # The mirror image: a process that starts without a stdout descriptor
        # carries None in sys.stdout, and the guarded report must neither fall
        # back to it nor let a flush on the absent stream replace the exit code.
        root, env = self._tree(self._base_files())
        result = subprocess.run(
            [sys.executable, "-B", "tools/router_index.py", "--explain", "E_STALE_INDEX"],
            cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, timeout=120,
            env=self._fixture_env(root, env),
            preexec_fn=lambda: os.close(1))
        self.assertEqual(result.returncode, 1, result.stderr[-500:])
        self.assertEqual(result.stdout, "")
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("Exception ignored", result.stderr)
        refusal = self._refusal(result)
        self.assertEqual(refusal["reason"], "E_OUTPUT_UNWRITABLE")
        self.assertEqual(refusal["next_command"], self._load_mod(root).CHECK_COMMAND)

    def test_exhausted_descriptor_table_keeps_the_refusal_code(self):
        # Every descriptor is taken, so neither the report sink nor the stdout
        # sink can be reallocated. The refusal still owns the exit code and the
        # interpreter's shutdown must not retry the closed pipe.
        root, env = self._tree(self._base_files())
        harness = self._write_file(Path(self.harness), "exhausted.py", EXHAUSTED_HARNESS)
        read_end, sink = os.pipe()
        os.close(read_end)
        try:
            result = subprocess.run(
                [sys.executable, "-B", str(harness), "--explain", "E_STALE_INDEX"],
                cwd=root, stdin=subprocess.DEVNULL, stdout=sink,
                stderr=subprocess.PIPE, text=True, timeout=180,
                env=self._fixture_env(root, env))
        finally:
            os.close(sink)
        self.assertEqual(result.returncode, 1, result.stderr[-500:])
        for marker in ("Traceback", "Exception ignored"):
            self.assertNotIn(marker, result.stderr)
        refusal = self._refusal(result)
        self.assertEqual(refusal["reason"], "E_OUTPUT_UNWRITABLE")
        self.assertIsNone(refusal["run_id"])

    def test_mount_refusal_follow_up_repairs_every_checksum_state(self):
        # The publisher is the emitted follow-up for E_STALE_MOUNT, so each state
        # that class names has to settle when the command is really executed:
        # stale, missing, empty, unreadable, malformed and non-canonical evidence.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        published = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(published.returncode, 0, published.stderr)
        self.assertNotIn("REBUILD_FAIL", published.stderr)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        manifest = sorted(entry for entry in
                          (root / "bin" / "manifest.bin").read_bytes()
                          .decode("utf-8").split("\0") if entry)
        run_id = mod.run_id(manifest)
        sums = root / "router/index/SHA256SUMS"
        # A pin outside the mount and the compiler artifact is the evidence a
        # repair must not drop. HEAD records it, so a damaged working copy is
        # rebuilt from the recorded set instead of published without it.
        pin = "a.md"
        pinned = hashlib.sha256((root / pin).read_bytes()).hexdigest() + "  " + pin
        lines = sums.read_bytes().splitlines(keepends=True) + [pinned.encode() + b"\n"]
        good = b"".join(sorted(lines, key=lambda line: line.split(b"  ")[1]))
        (root / "bin" / "head-sums").write_bytes(good)
        sums.write_bytes(good)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        digest = good.split(b"\n")[0].split(b"  ")[0]
        b_digest = hashlib.sha256((root / "b.md").read_bytes()).hexdigest().encode()
        cases = {
            "stale": good.replace(digest, b"0" * 64, 1),
            "missing": None,
            "empty": b"",
            "unreadable": b"\xff\xfe not utf-8\n",
            "malformed": b"no-double-space-here\n",
            # A malformed file with one salvageable line still carries nothing:
            # the recorded set has no b.md, so a lenient carry would show up here.
            "mixed malformed": b_digest + b"  b.md\nbroken line\n",
            "noncanonical": b"0" * 64 + b"  ../outside.md\n",
        }
        for state, content in cases.items():
            with self.subTest(state=state):
                if content is None:
                    sums.unlink()
                else:
                    sums.write_bytes(content)
                refusal = self._refusal(self._run_cli(root, "--check", extra_env=env))
                self.assertEqual(refusal["reason"], "E_STALE_MOUNT")
                self.assertEqual(refusal["next_command"], mod.PUBLISH_COMMAND)
                self.assertEqual(refusal["run_id"], run_id)
                repaired = self._follow_refusal(root, env, refusal)
                self.assertEqual(repaired.returncode, 0, repaired.stderr)
                self.assertNotIn("REBUILD_FAIL", repaired.stderr)
                settled = self._run_cli(root, "--check", extra_env=env)
                self.assertEqual(settled.returncode, 0, settled.stderr)
                self.assertIn("METAVIEWER_ROUTER_COVERAGE 100%", settled.stdout)
                # The repair is deterministic and keeps the recorded pin, so the
                # published bytes come back exactly.
                self.assertEqual(sums.read_bytes(), good)
                sums.write_bytes(good)

    def test_publisher_never_reads_evidence_outside_the_repository(self):
        # The reader refuses an absolute or traversing entry, so the writer must
        # never read one or publish it back: that loop cannot settle.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        published = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(published.returncode, 0, published.stderr)
        sums = root / "router/index/SHA256SUMS"
        head = root / "bin" / "head-sums"
        good = sums.read_bytes()
        head.write_bytes(good)
        outside = root.parent / ("mv-router-outside-" + root.name)
        self.addCleanup(shutil.rmtree, outside, True)
        outside.mkdir()
        secret = outside / "secret.txt"
        secret.write_bytes(b"outside the manifest\n")
        secret_digest = hashlib.sha256(secret.read_bytes()).hexdigest()
        escaping = (secret_digest.encode() + b"  ../" + outside.name.encode()
                    + b"/secret.txt\n")
        # A working copy that names an escaping path is replaced by the recorded
        # set: the entry is dropped, never read and never republished.
        sums.write_bytes(good + escaping)
        repaired = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(repaired.returncode, 0, repaired.stderr)
        self.assertNotIn(b"secret.txt", sums.read_bytes())
        self.assertNotIn(secret_digest.encode(), sums.read_bytes())
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        # When HEAD carries the escaping entry too, no trusted set is left to
        # rebuild from: the publisher refuses and leaves the mount untouched.
        head.write_bytes(good + escaping)
        sums.write_bytes(b"broken evidence\n")
        mount = {p.relative_to(root).as_posix(): p.read_bytes()
                 for p in (root / "catalogue/router").rglob("*") if p.is_file()}
        refused = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(refused.returncode, 1)
        self.assertIn("REBUILD_FAIL", refused.stderr)
        self.assertIn("router/index/SHA256SUMS", refused.stderr)
        self.assertNotIn("Traceback", refused.stderr)
        after = {p.relative_to(root).as_posix(): p.read_bytes()
                 for p in (root / "catalogue/router").rglob("*") if p.is_file()}
        self.assertEqual(after, mount)
        # A pin for a path the tree no longer tracks is dropped with a note, so a
        # deletion does not make the emitted repair fail forever.
        head.write_bytes(good)
        ghost = hashlib.sha256(b"gone\n").hexdigest().encode() + b"  ghost/removed.md\n"
        sums.write_bytes(good + ghost)
        settled = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(settled.returncode, 0, settled.stderr)
        self.assertIn("REBUILD_NOTE", settled.stderr)
        self.assertNotIn(b"ghost/removed.md", sums.read_bytes())
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publish_never_deletes_the_live_mount_first(self):
        # An old mount that cannot be removed used to be deleted halfway and left
        # partial; the swap publishes the staged tree and retires the old one
        # afterwards, so a failed cleanup cannot damage the published mount.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        published = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(published.returncode, 0, published.stderr)
        mount = root / "catalogue/router"
        before = sorted(p.relative_to(mount).as_posix()
                        for p in mount.rglob("*") if p.is_file())
        self.assertTrue(before)
        (mount / "docs").chmod(0o500)
        try:
            republished = self._follow_refusal(root, env,
                                               {"next_command": mod.PUBLISH_COMMAND})
        finally:
            # Restore whatever the run left behind, including a mount that a
            # failed publish never swapped, so the fixture stays removable.
            for retired in (root / "catalogue").glob(".router.*"):
                for path in [retired, *retired.rglob("*")]:
                    if path.is_dir():
                        path.chmod(0o700)
            if (mount / "docs").is_dir():
                (mount / "docs").chmod(0o700)
        self.assertEqual(republished.returncode, 0, republished.stderr)
        self.assertIn("REBUILD_WARN", republished.stderr)
        after = sorted(p.relative_to(mount).as_posix()
                       for p in mount.rglob("*") if p.is_file())
        self.assertEqual(after, before)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publisher_settles_a_fifo_and_an_oversized_checksum_file(self):
        # The publisher repairs the checksum file, so an odd file must not block
        # it: a FIFO is not read and an oversized file is not read whole.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        published = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(published.returncode, 0, published.stderr)
        sums = root / "router/index/SHA256SUMS"
        good = sums.read_bytes()
        (root / "bin" / "head-sums").write_bytes(good)
        sums.unlink()
        os.mkfifo(sums)
        fifo = subprocess.run(shlex.split(mod.PUBLISH_COMMAND), cwd=root, text=True,
                              capture_output=True, timeout=60,
                              env=self._fixture_env(root, env))
        self.assertEqual(fifo.returncode, 0, fifo.stderr[-400:])
        self.assertTrue(sums.is_file())
        self.assertEqual(sums.read_bytes(), good)
        sums.write_bytes(b"x" * (4 * 1024 * 1024 + 1))
        oversized = subprocess.run(shlex.split(mod.PUBLISH_COMMAND), cwd=root, text=True,
                                   capture_output=True, timeout=120,
                                   env=self._fixture_env(root, env))
        self.assertEqual(oversized.returncode, 0, oversized.stderr[-400:])
        self.assertEqual(sums.read_bytes(), good)
        self.assertEqual(list(sums.parent.glob(".SHA256SUMS.*")), [])
        # The recorded copy asks its size first, so an oversized HEAD blob is
        # refused before its bytes are captured: `show` is never called.
        head = root / "bin" / "head-sums"
        head.write_bytes(b"x" * (4 * 1024 * 1024 + 1))
        trace = root / "bin" / "git-trace"
        trace.unlink(missing_ok=True)
        captured = self._publish(root, env, mod, extra_env={"MV_FAKEGIT_TRACE": str(trace)})
        self.assertEqual(captured.returncode, 1, captured.stderr[-400:])
        self.assertIn("REBUILD_FAIL", captured.stderr)
        self.assertIn("cannot tell whether HEAD records", captured.stderr)
        self._publisher_refusal(captured, reason="E_REBUILD_REPOSITORY")
        self.assertNotIn("Traceback", captured.stderr)
        self.assertNotIn(" show ", trace.read_text(encoding="utf-8"))
        self.assertEqual(sums.read_bytes(), good)

    def test_publisher_carries_recorded_pins_over_duplicate_and_truncated_evidence(self):
        # A repair decides the published set, so it is the one place a pin can
        # vanish: a file the reader rejects as a duplicate, and a cleanly
        # truncated file the reader still accepts, both used to publish fewer
        # pins than HEAD records. Neither may lose one, and both settle on the
        # same bytes the recorded copy holds.
        files = self._base_files()
        pins = []
        for index in range(10):
            rel = "pins/p%d.md" % index
            files[rel] = "# P%d\n" % index
            pins.append(rel)
        root, env = self._tree(files)
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        # One generation that pins the ten files, recorded by HEAD as well, so a
        # later repair has something to lose and something to recover from.
        pinned = {line.split("  ", 1)[1]: line.split("  ", 1)[0]
                  for line in sums.read_text(encoding="utf-8").splitlines()}
        pinned.update({rel: hashlib.sha256((root / rel).read_bytes()).hexdigest()
                       for rel in pins})
        good = "".join(pinned[rel] + "  " + rel + "\n" for rel in sorted(pinned))
        sums.write_text(good, encoding="utf-8")
        (root / "bin" / "head-sums").write_text(good, encoding="utf-8")
        established = self._publish(root, env, mod)
        self.assertEqual(established.returncode, 0, established.stderr[-400:])
        recorded = sums.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len([line for line in recorded if line.endswith(tuple(pins))]), len(pins))
        self.assertEqual("\n".join(recorded) + "\n", good)
        kept = [line for line in recorded if not line.endswith(tuple(pins))]
        cases = {
            # One repeated line with the ten pins gone: the reader refuses the
            # file, so every entry has to come from the recorded copy.
            "duplicate": "\n".join(kept + [kept[0]]) + "\n",
            # A clean cut the reader accepts, so only the union with the recorded
            # copy restores the pins the working file no longer covers.
            "truncated": "\n".join(kept) + "\n",
        }
        for name, text in cases.items():
            with self.subTest(evidence=name):
                sums.write_text(text, encoding="utf-8")
                if name == "duplicate":
                    refused = self._run_cli(root, "--check", extra_env=env)
                    self.assertEqual(self._refusal(refused)["reason"], "E_STALE_MOUNT")
                repaired = self._publish(root, env, mod)
                self.assertEqual(repaired.returncode, 0, repaired.stderr[-400:])
                self.assertNotIn("REBUILD_FAIL", repaired.stderr)
                self.assertNotIn("REBUILD_NOTE", repaired.stderr)
                after = sums.read_text(encoding="utf-8")
                for rel in pins:
                    self.assertIn(rel, after)
                self.assertEqual(after, good)
                self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        # HEAD that records the duplicate as well leaves no usable copy: the
        # repair refuses instead of publishing the deduplicated set.
        (root / "bin" / "head-sums").write_text(
            "\n".join(kept + [kept[0]]) + "\n", encoding="utf-8")
        sums.write_text("broken evidence\n", encoding="utf-8")
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        self.assertIn("REBUILD_FAIL", refused.stderr)
        self.assertNotIn("Traceback", refused.stderr)
        self.assertEqual(sums.read_text(encoding="utf-8"), "broken evidence\n")

    def test_publisher_refuses_when_the_recorded_copy_cannot_be_read(self):
        # A repository that cannot answer is not one that records nothing: without
        # the recorded copy the pins cannot be carried, so the publisher refuses
        # instead of publishing a set that silently lost them, and it publishes
        # nothing before the refusal.
        files = self._base_files()
        files["pins/p0.md"] = "# P0\n"
        root, env = self._tree(files)
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        published = self._mount_bytes(root)
        (root / "bin" / "head-sums").write_bytes(sums.read_bytes())
        sums.unlink()
        refused = self._publish(root, env, mod, extra_env={"MV_FAKEGIT_BROKEN_LOOKUP": "1"})
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        self.assertIn("REBUILD_FAIL", refused.stderr)
        self.assertIn("router/index/SHA256SUMS", refused.stderr)
        self._publisher_refusal(refused, reason="E_REBUILD_REPOSITORY")
        self.assertNotIn("Traceback", refused.stderr)
        self.assertFalse(sums.exists())
        self.assertEqual(self._mount_bytes(root), published)

    def test_publication_is_serialized_and_leaves_one_generation(self):
        # Two publishers share one mount and one checksum file, and the mount swap
        # is two renames rather than one: the mutex is what keeps a second run out
        # of that window. The control proves the mutex is real, then overlaps three
        # real publishers and requires one complete generation afterwards.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        with publisher.publication_lock(root):
            with self.assertRaises(BlockingIOError):
                with publisher.publication_lock(root, blocking=False):
                    pass
        # A destination that resolves out of the repository is refused before
        # anything is staged, so publication cannot be aimed at another tree.
        self.assertEqual(publisher.published_path(root, "router/index/SHA256SUMS"),
                         root / "router/index/SHA256SUMS")
        with self.assertRaises(SystemExit) as escaped:
            publisher.published_path(root, "../outside/SHA256SUMS")
        self.assertIn("REBUILD_FAIL", str(escaped.exception))
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        good = sums.read_bytes()
        published = self._mount_bytes(root)
        (root / "bin" / "head-sums").write_bytes(good)
        # The mutex is taken by the production call site, not only by the helper
        # above: while this process holds it the publisher cannot enter, and
        # releasing it lets the same command finish. Deleting the `with
        # publication_lock(ROOT)` in main lets the run complete inside the hold
        # and fails here.
        with publisher.publication_lock(root):
            blocked = subprocess.Popen(shlex.split(mod.PUBLISH_COMMAND), cwd=root, text=True,
                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                       env=self._fixture_env(root, env))
            self.addCleanup(lambda: blocked.poll() is None
                            and (blocked.kill(), blocked.wait()))
            with self.assertRaises(subprocess.TimeoutExpired):
                blocked.communicate(timeout=5)
            self.assertIsNone(blocked.poll())
        _out, err = blocked.communicate(timeout=300)
        self.assertEqual(blocked.returncode, 0, err[-400:])
        self.assertEqual(sums.read_bytes(), good)
        # One stale digest makes every publisher do the whole repair.
        sums.write_bytes(good.replace(good.split(b"\n")[0].split(b"  ")[0], b"0" * 64, 1))
        overlapping = [
            subprocess.Popen(shlex.split(mod.PUBLISH_COMMAND), cwd=root, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             env=self._fixture_env(root, env))
            for _ in range(3)
        ]
        for proc in overlapping:
            _out, err = proc.communicate(timeout=300)
            self.assertEqual(proc.returncode, 0, err[-400:])
            self.assertNotIn("Traceback", err)
        self.assertEqual(sums.read_bytes(), good)
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(list(sums.parent.glob("." + sums.name + ".*")), [])
        self.assertEqual(list((root / "catalogue").glob(".router.*")), [])
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_checksum_rename_error_keeps_the_published_mount_whole(self):
        # A checksum rename error the publisher can catch, raised after the mount
        # already moved. Nothing the run can read says which generation the tree
        # publishes — the published name is a directory — so neither generation is
        # discarded: the previous one stays parked, the record with it, and the
        # same command settles both once the obstruction is cleared.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        good = sums.read_bytes()
        published = self._mount_bytes(root)
        (root / "bin" / "head-sums").write_bytes(good)
        publisher = self._load_publisher(root)
        journal = root / "catalogue" / publisher.JOURNAL_NAME
        # A directory where the published file has to go refuses the rename even
        # though the mount already moved, which is the interruption under test.
        sums.unlink()
        sums.mkdir()
        (sums / "keep").write_bytes(b"x")
        interrupted = self._publish(root, env, mod)
        self.assertEqual(interrupted.returncode, 1, interrupted.stderr[-400:])
        payload = self._publisher_refusal(self._last_report(interrupted),
                                          reason="E_REBUILD_JOURNAL")
        self.assertIn("cannot say which generation", payload["detail"])
        # The obstruction here is a directory, so no elapsed time clears it: the
        # wait is null, and the numeric wait belongs to the errnos a retry can
        # settle (a busy device, an interrupted call), not to every rename.
        self.assertIsNone(payload["retry_after"])
        self.assertEqual(publisher.retry_after_for(OSError(errno.EBUSY, "busy")),
                         publisher.RETRY_AFTER_PUBLISH_S)
        for errno_value in (errno.EISDIR, errno.ENOTEMPTY, errno.EROFS, errno.EACCES):
            self.assertIsNone(publisher.retry_after_for(OSError(errno_value, "permanent")))
        parked = sorted((root / "catalogue").glob(publisher.RETIRED_PREFIX + "*"))
        self.assertEqual(len(parked), 1, parked)
        self.assertEqual(sorted(p.name for p in parked[0].rglob("*") if p.is_file()),
                         sorted(Path(rel).name for rel in published))
        self.assertEqual(self._mount_bytes(root), published)
        self.assertTrue(journal.is_file())
        self.assertEqual(list(sums.parent.glob("." + sums.name + ".*")), [])
        # Clearing the obstruction settles the same transaction and republishes.
        (sums / "keep").unlink()
        sums.rmdir()
        sums.write_bytes(good)
        settled = self._publish(root, env, mod)
        self.assertEqual(settled.returncode, 0, settled.stderr[-400:])
        self.assertIn("dropped the parked generation", settled.stderr)
        self.assertEqual(sums.read_bytes(), good)
        self.assertEqual(self._mount_bytes(root), published)
        self.assertFalse(journal.exists())
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_failed_mount_swap_restores_the_previous_mount(self):
        # The second rename is the window the docstring promises to roll back
        # from: one injected failure has to put the old mount back, not leave a
        # retired name or a missing destination behind.
        root, _env = self._tree({"a.md": "x\n"})
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        built = root / "built"
        built.mkdir()
        (built / "new.txt").write_bytes(b"new\n")
        target = root / "catalogue/router"
        target.mkdir(parents=True)
        (target / "old.txt").write_bytes(b"old\n")
        real_rename = publisher.rename_noreplace
        calls = []

        def fail_second(source, destination):
            calls.append((source, destination))
            if len(calls) == 2:
                raise OSError(errno.ENOTEMPTY, "injected failure", str(destination))
            return real_rename(source, destination)

        with mock.patch.object(publisher, "rename_noreplace", side_effect=fail_second):
            with self.assertRaises(OSError):
                publisher.publish_mount(built, target)
        self.assertEqual(len(calls), 3)
        self.assertEqual((target / "old.txt").read_bytes(), b"old\n")
        self.assertFalse((target / "new.txt").exists())
        self.assertEqual(list(target.parent.glob(".router.*")), [])

    def test_publisher_does_not_follow_a_symlink_at_the_published_name(self):
        # The published name is read through O_NOFOLLOW, so a link there is not
        # evidence: a sibling copy that names another pin must not be carried
        # into the published set, and its own bytes stay untouched.
        files = self._base_files()
        files["alien.md"] = "# Alien\n"
        root, env = self._tree(files)
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        good = sums.read_bytes()
        other = root / "router/index/other-sums"
        alien = hashlib.sha256((root / "alien.md").read_bytes()).hexdigest().encode()
        other.write_bytes(alien + b"  alien.md\n")
        sums.unlink()
        sums.symlink_to(other)
        (root / "bin" / "head-sums").write_bytes(good)
        repaired = self._publish(root, env, mod)
        self.assertEqual(repaired.returncode, 0, repaired.stderr[-400:])
        self.assertNotIn(b"alien.md", sums.read_bytes())
        self.assertEqual(other.read_bytes(), alien + b"  alien.md\n")

    def test_publisher_refuses_a_destination_that_escapes_the_repository(self):
        # The guard covers the published name, not just its parent: a leaf link
        # aimed at another tree is refused before anything is staged, and the
        # outside tree keeps every byte.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        good = sums.read_bytes()
        published = self._mount_bytes(root)
        outside = Path(tempfile.mkdtemp(prefix="mv-router-outside-"))
        self.addCleanup(shutil.rmtree, outside, True)
        outside_sums = outside / "SHA256SUMS"
        outside_sums.write_bytes(b"OUTSIDE\n")
        sums.unlink()
        sums.symlink_to(outside_sums)
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(refused, reason="E_REBUILD_DESTINATION")
        self.assertEqual(outside_sums.read_bytes(), b"OUTSIDE\n")
        self.assertTrue(sums.is_symlink())
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(list(sums.parent.glob(".SHA256SUMS.*")), [])
        follow = subprocess.run(shlex.split(payload["next_command"]), cwd=root, text=True,
                                capture_output=True, timeout=120,
                                env=self._fixture_env(root, env))
        self.assertEqual(follow.returncode, 0, follow.stderr)
        explanation = json.loads(follow.stdout)
        self.assertEqual(explanation["schema"], "ctx.rebuild-reason.v1")
        self.assertEqual(explanation["reason"], "E_REBUILD_DESTINATION")
        self.assertEqual(explanation["run_id"], payload["run_id"])
        # The mount destination is guarded the same way.
        sums.unlink()
        sums.write_bytes(good)
        mount = root / "catalogue/router"
        outside_mount = outside / "mount"
        outside_mount.mkdir()
        (outside_mount / "keep.txt").write_bytes(b"outside\n")
        saved = root / "catalogue/router.saved"
        mount.rename(saved)
        mount.symlink_to(outside_mount)
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        self._publisher_refusal(refused, reason="E_REBUILD_DESTINATION")
        self.assertEqual((outside_mount / "keep.txt").read_bytes(), b"outside\n")
        self.assertTrue(mount.is_symlink())
        self.assertEqual(list((root / "catalogue").glob(".router.*")), [])

    def test_publisher_replaces_an_in_repository_mount_link(self):
        # An in-tree link is an allowed destination; the swap still has to retire
        # it without rmtree, which refuses a symlink and would leave the name.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        mount = root / "catalogue/router"
        real = root / "catalogue/published"
        mount.rename(real)
        mount.symlink_to(real)
        republished = self._publish(root, env, mod)
        self.assertEqual(republished.returncode, 0, republished.stderr[-400:])
        self.assertNotIn("REBUILD_WARN", republished.stderr)
        self.assertFalse(mount.is_symlink())
        self.assertEqual(list((root / "catalogue").glob(".router.*")), [])
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publisher_refuses_a_link_loop_without_a_traceback(self):
        # Path.resolve reports a loop as RuntimeError, not OSError; both guards
        # have to turn it into the same refusal instead of a traceback.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        good = sums.read_bytes()
        published = self._mount_bytes(root)
        sums.unlink()
        sums.symlink_to(sums.name)
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(refused, reason="E_REBUILD_DESTINATION")
        self.assertIn("router/index/SHA256SUMS resolves outside the repository",
                      payload["detail"])
        self.assertEqual(self._mount_bytes(root), published)
        sums.unlink()
        sums.write_bytes(good)
        loop = root / "loop"
        loop.symlink_to("loop")
        self.addCleanup(lambda: loop.is_symlink() and loop.unlink())
        pin = b"0" * 64 + b"  loop/x.md\n"
        sums.write_bytes(good + pin)
        (root / "bin" / "head-sums").write_bytes(good + pin)
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(refused, reason="E_REBUILD_PIN")
        self.assertIn("published evidence loop/x.md leaves the repository", payload["detail"])
        self.assertEqual(self._mount_bytes(root), published)

    def test_publisher_refuses_a_symlinked_index_directory_before_creating_it(self):
        # The destination check runs before the lock: a router directory that is
        # a link to another tree must not get an index directory created in it
        # on the way to the refusal.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        mod = self._load_mod(root)
        outside = Path(tempfile.mkdtemp(prefix="mv-router-lock-"))
        self.addCleanup(shutil.rmtree, outside, True)
        shutil.rmtree(root / "router")
        (root / "router").symlink_to(outside)
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        self._publisher_refusal(refused)
        self.assertFalse((outside / "index").exists())
        # The diagnosis takes the same path, and it judges the mutex directory
        # before taking it: the mode that reads a mount must not create the lock
        # or a scratch in the tree the link names.
        diagnosed = self._publisher_command(root, env, publisher.DIAGNOSE_MODE)
        self.assertEqual(diagnosed.returncode, 1, diagnosed.stderr[-400:])
        payload = self._publisher_refusal(diagnosed, reason="E_REBUILD_DESTINATION")
        self.assertIn(publisher.LOCK_DIR, payload["detail"])
        self.assertEqual(list(outside.iterdir()), [])

    def test_publisher_preserves_the_published_file_mode(self):
        # mkstemp creates 0600; the staged inode has to take the mode of the
        # file it replaces, or publishing narrows an artifact others could read.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        sums.chmod(0o640)
        (root / "bin" / "head-sums").write_bytes(sums.read_bytes())
        republished = self._publish(root, env, mod)
        self.assertEqual(republished.returncode, 0, republished.stderr[-400:])
        self.assertEqual(stat.S_IMODE(sums.stat().st_mode), 0o640)

    def _publisher_command(self, root, env, *args):
        """Run the publisher the refusals name, with its own arguments."""
        return subprocess.run(
            [sys.executable, "-B", "tools/rebuild_monorepo_indexes.py", *args],
            cwd=root, text=True, capture_output=True, timeout=300,
            env=self._fixture_env(root, env))

    def _router_identity(self, root, env):
        """Ask the router for the run identity, the way the publisher does."""
        result = self._run_cli(root, "--identity", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)["run_id"]

    def _run_as_unprivileged(self, root, env, argv):
        """Run one command as a user the kernel does not exempt from a file mode.

        A mode-000 file is unreadable to its owner, so this process as it stands is
        already that user. Root bypasses the mode, so on a root host the control
        drops to nobody for this one run instead of asserting a path it cannot
        exercise.
        """
        if os.geteuid() != 0:
            return subprocess.run(argv, cwd=root, text=True, capture_output=True,
                                  timeout=300, env=self._fixture_env(root, env))
        import pwd
        try:
            nobody = pwd.getpwnam("nobody")
        except KeyError:
            self.skipTest("no nobody account to drop to")
        # Traverse the tree without rewriting the file modes the caller set:
        # chmod 0777 on every path would make the mode-000 checksum file readable
        # again, and the recovery this test exists for would never be entered.
        for path in [root, *(p for p in root.rglob("*") if p.is_dir())]:
            try:
                os.chmod(path, 0o777)
            except OSError:
                pass

        def drop():
            os.setgroups([])
            os.setgid(nobody.pw_gid)
            os.setuid(nobody.pw_uid)

        return subprocess.run(argv, cwd=root, text=True, capture_output=True,
                              timeout=300, env=self._fixture_env(root, env),
                              preexec_fn=drop)

    def test_identity_mode_answers_the_run_without_writing(self):
        # The publisher has to name the run it is repairing, and the identity is
        # the router's own answer: one read-only line, the same value its own
        # refusal reports, and not one byte written to the tree.
        root, env = self._tree(self._base_files())
        before = self._snapshot(root)
        result = self._run_cli(root, "--identity", extra_env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["schema"], "ctx.router-identity.v1")
        manifest = sorted(e for e in (root / "bin" / "manifest.bin").read_bytes()
                          .decode("utf-8").split("\0") if e)
        mod = self._load_mod(root)
        self.assertEqual(payload["run_id"], mod.run_id(manifest))
        self.assertEqual(payload["files"], len(manifest))
        self.assertEqual(self._snapshot(root), before)
        # The refusal a stale artifact raises carries the same identity.
        stale = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(stale.returncode, 1)
        self.assertEqual(self._refusal(stale)["run_id"], payload["run_id"])
        # A combined mode is a usage refusal with the typed body, not code 0.
        for args in (("--identity", "--check"),
                     ("--identity", "--explain", "E_STALE_INDEX")):
            with self.subTest(args=args):
                refused = self._run_cli(root, *args, extra_env=env)
                self.assertEqual(refused.returncode, 2)
                self.assertEqual(refused.stdout, "")
                self.assertEqual(self._refusal(refused)["reason"], "E_ROUTER_USAGE")

    def test_publisher_declares_one_cause_per_failure_family_and_explains_each(self):
        # A handoff is only a handoff if it names the cause: every declared class
        # answers --explain with its own meaning, its own repair and the identity
        # of the run it blocks, on a read-only path that writes nothing.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        identity = self._router_identity(root, env)
        self.assertEqual(sorted(publisher.CAUSES), sorted(PUBLISHER_CAUSES))
        snapshot = self._snapshot(root)
        repairs = set()
        for cause in sorted(publisher.CAUSES):
            with self.subTest(cause=cause):
                explained = self._publisher_command(root, env, "--explain", cause)
                self.assertEqual(explained.returncode, 0, explained.stderr)
                self.assertEqual(explained.stderr, "")
                document = json.loads(explained.stdout)
                self.assertEqual(document["schema"], "ctx.rebuild-reason.v1")
                self.assertEqual(document["reason"], cause)
                self.assertTrue(document["meaning"])
                self.assertTrue(document["repair"])
                repairs.add(document["repair"])
                self.assertEqual(document["run_id"], identity)
                self.assertEqual(document["resume_command"], publisher.PUBLISH_COMMAND)
                # No command this tool can run settles a blocked tree, so the
                # document names the resume command separately instead of handing
                # back the command whose cause is still present.
                self.assertIsNone(document["next_command"])
                wait = document["retry_after"]
                self.assertTrue(wait is None or isinstance(wait, int), wait)
                self.assertEqual(wait, publisher.CAUSES[cause][2])
                self.assertEqual(document["states"], {
                    state: {"repair": repair, "retry_after": retry, "resume_command": resume}
                    for state, (repair, retry, resume) in publisher.ARMS.get(cause, {}).items()
                })
        # One repair per cause: a document that repeats one sentence for every
        # class hands the operator nothing to act on.
        self.assertEqual(len(repairs), len(publisher.CAUSES))
        self.assertEqual(self._snapshot(root), snapshot)
        # An unknown class or an unknown option is the usage cause, not a crash.
        for args in (("--explain", "E_REBUILD_UNKNOWN"), ("--bogus",),
                     ("--diagnose", "--explain", "E_REBUILD_PUBLISH")):
            with self.subTest(args=args):
                refused = self._publisher_command(root, env, *args)
                self.assertEqual(refused.returncode, 1, refused.stderr)
                self.assertNotIn("Traceback", refused.stderr)
                self._publisher_refusal(refused, reason="E_REBUILD_USAGE")

    def test_publisher_refusal_settles_the_same_run_id_through_its_own_cause(self):
        # The publisher is the E_STALE_MOUNT follow-up, so its refusal answers the
        # same question the router's does: which cause, on which run, and what
        # settles it. The chain is refusal -> cause document -> the named repair ->
        # the publisher, and both ends name the same identity.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        head = root / "bin" / "head-sums"
        good = sums.read_bytes()
        published = self._mount_bytes(root)
        # Both copies unusable, so no pin set is left to carry: the refusal names
        # that cause instead of a blanket E_REBUILD, on the run it blocks.
        sums.write_bytes(b"broken evidence\n")
        head.write_bytes(b"also broken\n")
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(refused, reason="E_REBUILD_EVIDENCE")
        self.assertRegex(payload["run_id"] or "", r"^[0-9a-f]{16}$")
        run_id = self._router_identity(root, env)
        self.assertEqual(payload["run_id"], run_id)
        self.assertIsNone(payload["retry_after"])
        self.assertEqual(self._mount_bytes(root), published)
        self.assertNotEqual(payload["next_command"], mod.PUBLISH_COMMAND)
        explained = self._follow_refusal(root, env, payload)
        self.assertEqual(explained.returncode, 0, explained.stderr)
        document = json.loads(explained.stdout)
        self.assertEqual(document["run_id"], run_id)
        self.assertEqual(document["reason"], payload["reason"])
        self.assertIn("router/index/SHA256SUMS", document["repair"])
        # Removing the working file cannot clear this state: HEAD records no usable
        # copy either, so the pins outside the mount would be unknowable. The
        # document says so instead of handing back a removal that loops.
        self.assertIn("removal cannot clear the cause", document["repair"])
        self.assertIn("HEAD records no copy at all", document["repair"])
        # The repair the document names is the one that settles this identity,
        # exercised on its own: only the working file is replaced here, so the
        # recorded copy is still unusable and the run has to settle without it.
        sums.write_bytes(good)
        settled = self._follow_refusal(root, env,
                                       {"next_command": document["resume_command"]})
        self.assertEqual(settled.returncode, 0, settled.stderr[-400:])
        self.assertNotIn("REBUILD_FAIL", settled.stderr)
        self.assertEqual(head.read_bytes(), b"also broken\n")
        self.assertEqual(sums.read_bytes(), good)
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        self.assertEqual(self._router_identity(root, env), run_id)
        # The other documented arm, in isolation too: HEAD records no copy at all,
        # so removing the unusable working file is what clears this cause.
        sums.write_bytes(b"broken again\n")
        head.unlink()
        refused_again = self._publish(root, env, mod)
        self.assertEqual(refused_again.returncode, 1, refused_again.stderr[-400:])
        self._publisher_refusal(self._last_report(refused_again),
                                reason="E_REBUILD_EVIDENCE")
        sums.unlink()
        removed = self._follow_refusal(root, env,
                                       {"next_command": document["resume_command"]})
        self.assertEqual(removed.returncode, 0, removed.stderr[-400:])
        self.assertEqual(sums.read_bytes(), good)
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        self.assertEqual(self._router_identity(root, env), run_id)

    def test_publisher_recovers_an_unreadable_checksum_file_with_a_readable_successor(self):
        # A mode-000 checksum file cannot be read, so the recovery comes from HEAD.
        # The replacement must not inherit the mode that made it unreadable: the
        # check this publisher runs last reads the file back, so a repair that
        # hands on an unreadable copy ends exactly where it started. The run is
        # executed by an unprivileged user, which is the writer that mode refuses.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        good = sums.read_bytes()
        (root / "bin" / "head-sums").write_bytes(good)
        sums.chmod(0o000)
        recovered = self._run_as_unprivileged(
            root, env, [sys.executable, "-B", "tools/rebuild_monorepo_indexes.py"])
        self.assertEqual(recovered.returncode, 0, recovered.stderr[-400:])
        self.assertNotIn("REBUILD_FAIL", recovered.stderr)
        self.assertEqual(sums.read_bytes(), good)
        self.assertNotEqual(stat.S_IMODE(sums.stat().st_mode) & 0o444, 0)
        checked = self._run_as_unprivileged(
            root, env, [sys.executable, "-B", "tools/router_index.py", "--check"])
        self.assertEqual(checked.returncode, 0, checked.stderr[-400:])

    def test_publisher_broken_sink_keeps_its_class_and_exit_code(self):
        # The publisher writes the report itself, under the guard: a consumer
        # that closed the channel must not turn the class's exit code into the
        # interpreter's 120 or add its own shutdown traceback to the two lines.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        carriers = [("closed pipe", None), ("full device", "/dev/full")]
        for name, device in carriers:
            if device is not None and not os.path.exists(device):
                continue
            with self.subTest(carrier=name):
                if device is None:
                    read_end, sink = os.pipe()
                    os.close(read_end)
                else:
                    sink = os.open(device, os.O_WRONLY)
                try:
                    result = subprocess.run(
                        [sys.executable, "-B", "tools/rebuild_monorepo_indexes.py",
                         "--explain", "E_REBUILD_PIN"],
                        cwd=root, stdin=subprocess.DEVNULL, stdout=sink,
                        stderr=subprocess.PIPE, text=True, timeout=120,
                        env=self._fixture_env(root, env))
                finally:
                    os.close(sink)
                self.assertEqual(result.returncode, 1, result.stderr[-400:])
                for marker in ("Traceback", "Exception ignored"):
                    self.assertNotIn(marker, result.stderr)
                payload = self._publisher_refusal(result, reason="E_REBUILD_OUTPUT")
                self.assertIsNone(payload["retry_after"])
                followed = self._follow_refusal(root, env, payload)
                self.assertEqual(followed.returncode, 0, followed.stderr)
                self.assertEqual(json.loads(followed.stdout)["reason"], "E_REBUILD_OUTPUT")
        # A process that started without a stdout descriptor carries None, and an
        # absent stream is the same defect as a closed one.
        absent = subprocess.run(
            [sys.executable, "-B", "tools/rebuild_monorepo_indexes.py",
             "--explain", "E_REBUILD_PIN"],
            cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, timeout=120,
            env=self._fixture_env(root, env), preexec_fn=lambda: os.close(1))
        self.assertEqual(absent.returncode, 1, absent.stderr[-400:])
        self.assertEqual(absent.stdout, "")
        for marker in ("Traceback", "Exception ignored"):
            self.assertNotIn(marker, absent.stderr)
        self._publisher_refusal(absent, reason="E_REBUILD_OUTPUT")

    def test_publisher_names_the_usage_run_identity_like_its_explanation(self):
        # The changelog and the architecture page say a refusal names the run it
        # blocks. The usage class was raised before the identity was asked for,
        # so it left the field null while its own follow-up carried the value.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        identity = self._router_identity(root, env)
        for args in (("--bogus",), ("--explain", "E_REBUILD_UNKNOWN")):
            with self.subTest(args=args):
                refused = self._publisher_command(root, env, *args)
                self.assertEqual(refused.returncode, 1, refused.stderr)
                payload = self._publisher_refusal(refused, reason="E_REBUILD_USAGE")
                self.assertRegex(payload["run_id"] or "", r"^[0-9a-f]{16}$")
                self.assertEqual(payload["run_id"], identity)
                document = json.loads(self._follow_refusal(root, env, payload).stdout)
                self.assertEqual(document["run_id"], identity)

    def test_the_checksum_size_contract_is_one_number_on_both_sides(self):
        # The publisher reads its own output back under one bound and the router
        # reads the published file under the same number. A set over the bound is
        # refused by the producer with the declared cause and leaves the tree
        # untouched, instead of failing later as a set that "does not parse".
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(publisher.MAX_CHECKSUM_BYTES, mod.MAX_SHA_BYTES)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        published = self._publish(root, env, mod)
        self.assertEqual(published.returncode, 0, published.stderr[-400:])
        sums = root / "router/index/SHA256SUMS"
        good = sums.read_bytes()
        before = self._mount_bytes(root)
        # The set this run produces is exactly the file it published, so the bound
        # below is the real size of the output, not an estimate of it.
        with mock.patch.dict(os.environ, self._fixture_env(root, env)):
            self.assertEqual(len(good),
                             len(publisher.plan(root, root / "catalogue/router", sums)))
        # A set exactly at the bound publishes: the bound is inclusive.
        buffer = io.StringIO()
        with mock.patch.dict(os.environ, self._fixture_env(root, env)):
            with mock.patch.object(publisher, "MAX_CHECKSUM_BYTES", len(good)):
                with contextlib.redirect_stderr(buffer):
                    self.assertEqual(publisher.main([]), 0, buffer.getvalue()[-400:])
        self.assertEqual(sums.read_bytes(), good)
        self.assertEqual(self._mount_bytes(root), before)
        # One staged file more than the bound covers is refused by the producer,
        # before the mount moves, naming the size and the bound it exceeds.
        built = root / "built-extra"
        shutil.copytree(root / "catalogue/router", built)
        (built / "extra.json").write_bytes(b"{}\n")
        buffer = io.StringIO()
        with mock.patch.dict(os.environ, self._fixture_env(root, env)):
            with mock.patch.object(publisher, "MAX_CHECKSUM_BYTES", len(good)):
                with contextlib.redirect_stderr(buffer):
                    with self.assertRaises(SystemExit) as refused:
                        publisher.plan(root, built, sums)
        self.assertEqual(refused.exception.code, 1)
        payload = json.loads(buffer.getvalue().splitlines()[-1])
        self.assertEqual(payload["reason"], "E_REBUILD_PUBLISH")
        self.assertIn("over the %d-byte bound" % len(good), payload["detail"])
        # One byte under the same number, the published file itself is over the
        # contract, so the run refuses before reading it: the shared bound is the
        # reason the two sides cannot disagree, and the tree stays as it was.
        buffer = io.StringIO()
        with mock.patch.dict(os.environ, self._fixture_env(root, env)):
            with mock.patch.object(publisher, "MAX_CHECKSUM_BYTES", len(good) - 1):
                with contextlib.redirect_stderr(buffer):
                    with self.assertRaises(SystemExit) as narrowed:
                        publisher.main([])
        self.assertEqual(narrowed.exception.code, 1)
        self.assertEqual(json.loads(buffer.getvalue().splitlines()[-1])["reason"],
                         "E_REBUILD_EVIDENCE")
        self.assertEqual(sums.read_bytes(), good)
        self.assertEqual(self._mount_bytes(root), before)
        self.assertEqual(list((root / "catalogue").glob(".router.*")), [])
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_the_check_reads_the_checksum_set_under_one_bound(self):
        # The producer and the check share one number, and the check reads the
        # published file under it: the descriptor is opened first and judged
        # after, so a replaced, linked or growing file cannot put bytes past the
        # bound into memory after a separate stat refused them.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        published = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(published.returncode, 0, published.stderr[-400:])
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        sums = root / "router/index/SHA256SUMS"
        good = sums.read_bytes()
        # At the bound the read answers; one byte over it refuses.
        self.assertEqual(len(mod._read_bounded(sums, len(good))), len(good))
        with self.assertRaises(OSError) as over:
            mod._read_bounded(sums, len(good) - 1)
        self.assertEqual(over.exception.errno, errno.EFBIG)
        # The checker itself answers the narrowed bound, before it reads a byte.
        with mock.patch.object(mod, "MAX_SHA_BYTES", len(good) - 1):
            with self.assertRaises(mod.RouterError) as refused:
                mod.check_mount_freshness(root, None)
        self.assertIn("missing mount or SHA256SUMS", str(refused.exception))
        # A link at the published name is not read through, and neither is a name
        # that is not a regular file.
        moved = root / "router/index/SHA256SUMS.away"
        sums.rename(moved)
        sums.symlink_to(moved.name)
        with self.assertRaises(OSError):
            mod._read_bounded(sums, len(good))
        sums.unlink()
        os.mkfifo(sums)
        self.addCleanup(lambda: sums.exists() and not sums.is_file() and sums.unlink())
        with self.assertRaises(OSError):
            mod._read_bounded(sums, len(good))
        sums.unlink()
        moved.rename(sums)
        self.assertEqual(sums.read_bytes(), good)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publisher_names_a_builder_failure_as_the_build_cause(self):
        # A builder that refuses is the class the build family exists for: the
        # run stops before the mount moves, and the follow-up names that repair.
        # Collapsing every builder site into the publish class fails here.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        identity = self._router_identity(root, env)
        first = self._publish(root, env, self._load_mod(root))
        self.assertEqual(first.returncode, 0, first.stderr[-400:])
        published = self._mount_bytes(root)
        failed = self._publisher_command(root, dict(env, MV_BUILDER_MODE="fail"))
        self.assertEqual(failed.returncode, 1, failed.stderr[-400:])
        # The publisher owns the boundary and names the failed step without
        # forwarding the router or the builder's stderr.
        self.assertNotIn("fixture builder refused", failed.stderr)
        payload = self._publisher_refusal(failed, reason="E_REBUILD_BUILD")
        self.assertIn("tools/router_index.py failed", payload["detail"])
        self.assertEqual(payload["run_id"], identity)
        self.assertIsNone(payload["retry_after"])
        self.assertEqual(self._mount_bytes(root), published)
        followed = self._follow_refusal(root, env, payload)
        self.assertEqual(followed.returncode, 0, followed.stderr)
        document = json.loads(followed.stdout)
        self.assertEqual(document["reason"], "E_REBUILD_BUILD")
        self.assertEqual(document["run_id"], identity)
        self.assertIn("build_index_v2.py", document["repair"])
        # The repair is a comparison this tool performs itself, and it runs: the
        # kit builder's own --check would write, compare and remove the `.chk`,
        # `.tmp` and `.old` siblings of --out, so a diagnosis pointed at the
        # published mount would create or delete `catalogue/router.chk` — a name
        # no publication record names. The emitted mode compares a fresh build
        # with the published mount and leaves that sibling exactly as it was.
        publisher = self._load_publisher(root)
        self.assertIn(publisher.DIAGNOSE_COMMAND, document["repair"])
        self.assertNotIn("--out", publisher.DIAGNOSE_COMMAND)
        self.assertIn("Do not hand that builder --out", document["repair"])
        sibling = root / (publisher.MOUNT + ".chk")
        sibling.mkdir()
        (sibling / "keep.txt").write_bytes(b"keep\n")
        compared = subprocess.run(shlex.split(publisher.DIAGNOSE_COMMAND), cwd=root,
                                  text=True, capture_output=True, timeout=120,
                                  env=self._fixture_env(root, env))
        self.assertEqual(compared.returncode, 0, compared.stderr[-400:])
        verdict = json.loads(compared.stdout)
        self.assertEqual(verdict["schema"], "ctx.rebuild-diagnosis.v1")
        self.assertEqual(verdict["verdict"], "byte-identical")
        self.assertEqual(verdict["differences"], [])
        self.assertEqual(verdict["run_id"], identity)
        self.assertEqual((sibling / "keep.txt").read_bytes(), b"keep\n")
        self.assertEqual(sorted(p.name for p in sibling.iterdir()), ["keep.txt"])
        self.assertFalse(os.path.lexists(str(root / (publisher.MOUNT + ".tmp"))))
        self.assertFalse(os.path.lexists(str(root / (publisher.MOUNT + ".old"))))
        # The scratch the mode builds in is outside the tracked index directory,
        # so a run that cannot clean up leaves no name this tree would adopt.
        self.assertEqual(list(root.rglob("vp-diagnose-*")), [])
        # A tree the published mount does not describe answers MISMATCH with the
        # paths that differ, on the same read-only-with-respect-to-the-tree path.
        (sibling / "keep.txt").unlink()
        sibling.rmdir()
        extras = ["extra%d.json" % index for index in range(1, 5)]
        for name in extras:
            (root / "catalogue/router" / name).write_bytes(b"{}\n")
        mismatched = subprocess.run(shlex.split(publisher.DIAGNOSE_COMMAND), cwd=root,
                                    text=True, capture_output=True, timeout=120,
                                    env=self._fixture_env(root, env))
        self.assertEqual(mismatched.returncode, 0, mismatched.stderr[-400:])
        # Every differing path, not a silent sample: four differences are four
        # names, so an operator cannot read a capped list as the whole answer.
        self.assertEqual(json.loads(mismatched.stdout)["differences"], extras)
        for name in extras:
            (root / "catalogue/router" / name).unlink()
        self.assertEqual(self._mount_bytes(root), published)

    def test_publisher_audits_a_pin_before_the_first_step_runs(self):
        # A published pin the tree cannot resolve is a fact about the inputs, so
        # it is refused as that pin before a builder runs. Re-auditing it only
        # after the router step failed made one step carry two classes, sent the
        # operator to restore evidence the failing step never read, and hid which
        # step failed. Both halves are measured here with one failing step.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        published = self._mount_bytes(root)
        # Published evidence that names a path the tree cannot resolve, in both
        # copies, so the pin is carried rather than dropped as untracked.
        sums = root / "router/index/SHA256SUMS"
        (root / "loop").symlink_to("loop")
        sums.write_text(sums.read_text(encoding="utf-8") + "0" * 64 + "  loop/x.md\n",
                        encoding="utf-8")
        (root / "bin" / "head-sums").write_text(sums.read_text(encoding="utf-8"),
                                                encoding="utf-8")
        # The first step fails on its own account. The pin is judged first, so
        # the class is the pin, the detail names it and no step failure is
        # claimed; the mount the run started with is left alone.
        self._write_file(root, "tools/route_docs.py", "import sys\nsys.exit(1)\n")
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(self._last_report(refused),
                                          reason="E_REBUILD_PIN")
        self.assertIn("loop/x.md", payload["detail"])
        self.assertNotIn("failed rc=", payload["detail"])
        self.assertIn("--explain E_REBUILD_PIN", payload["next_command"])
        self.assertEqual(self._mount_bytes(root), published)
        # Resolving the pin hands the same failing step back its own class, so the
        # audit cannot have reclassified a step that failed for another reason.
        (root / "loop").unlink()
        (root / "loop").mkdir()
        (root / "loop" / "x.md").write_bytes(b"# X\n")
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(self._last_report(refused),
                                          reason="E_REBUILD_BUILD")
        self.assertEqual(payload["detail"], "tools/route_docs.py failed rc=1")
        self.assertEqual(payload["state"], "publication")
        self.assertEqual(self._mount_bytes(root), published)

    def test_publisher_reports_every_shape_a_copied_tree_cannot_share(self):
        # The comparison decides the verdict --diagnose hands the operator, so a
        # link is judged by its target text and never by the value a missing path
        # carries: a link only one side has, two links to different targets, a
        # symlinked directory and an entry that is not a regular file are all
        # differences, and an absent side makes every entry of the other side one
        # instead of raising out of the mode.
        root, _env = self._tree({"a.md": "x\n"})
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        built = root / "built"
        live = root / "live"
        for base in (built, live):
            base.mkdir()
            (base / "a.json").write_bytes(b"{}\n")
        self.assertEqual(publisher.comparison(built, live), [])
        (built / "link.json").symlink_to("a.json")
        self.assertEqual(publisher.comparison(built, live), ["link.json"])
        (live / "link.json").symlink_to("a.json")
        self.assertEqual(publisher.comparison(built, live), [])
        (live / "link.json").unlink()
        (live / "link.json").symlink_to("a.md")
        self.assertEqual(publisher.comparison(built, live), ["link.json"])
        (live / "link.json").unlink()
        (built / "link.json").unlink()
        # A symlinked directory is a path of its own and is never descended into.
        (built / "docs").mkdir()
        (built / "docs/0.jsonl").write_bytes(b"x\n")
        (live / "docs").symlink_to("..", target_is_directory=True)
        self.assertEqual(publisher.comparison(built, live), ["docs", "docs/0.jsonl"])
        (live / "docs").unlink()
        (live / "docs").mkdir()
        (live / "docs/0.jsonl").write_bytes(b"x\n")
        self.assertEqual(publisher.comparison(built, live), [])
        os.mkfifo(live / "fifo")
        self.assertEqual(publisher.comparison(built, live), ["fifo"])
        (live / "fifo").unlink()
        self.assertEqual(publisher.comparison(built, root / "absent"),
                         ["a.json", "docs/0.jsonl"])

    def test_publisher_refuses_matching_diagnosis_read_errors(self):
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        first = self._publisher_command(root, env)
        self.assertEqual(first.returncode, 0, first.stderr)
        identity = self._router_identity(root, env)
        published = self._mount_bytes(root)
        real_read = os.read

        def fail_shard_read(handle, count):
            if os.readlink("/proc/self/fd/%d" % handle).endswith("/docs/0.jsonl"):
                raise OSError(errno.EIO, "shard read failed")
            return real_read(handle, count)

        # Fail the same read on either tree. Leave the walk, hashing, child
        # build, and the CLI boundary that judges them in production code.
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, self._fixture_env(root, env)):
            with mock.patch.object(publisher.os, "read", side_effect=fail_shard_read):
                with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                    with self.assertRaises(SystemExit) as stopped:
                        publisher.boundary([publisher.DIAGNOSE_MODE])
        refused = subprocess.CompletedProcess(
            publisher.DIAGNOSE_COMMAND, stopped.exception.code,
            stdout.getvalue(), stderr.getvalue())
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(refused.stdout, "")
        payload = self._publisher_refusal(refused, reason="E_REBUILD_BUILD")
        self.assertEqual(payload["run_id"], identity)
        self.assertIn("comparison", payload["detail"])
        self.assertEqual(self._mount_bytes(root), published)
        explained = self._follow_refusal(root, env, payload)
        self.assertEqual(explained.returncode, 0, explained.stderr)
        self.assertEqual(json.loads(explained.stdout)["run_id"], identity)
        settled = self._publisher_command(root, env, publisher.DIAGNOSE_MODE)
        self.assertEqual(settled.returncode, 0, settled.stderr)
        self.assertEqual(json.loads(settled.stdout)["run_id"], identity)
        self.assertEqual(json.loads(settled.stdout)["verdict"], "byte-identical")

    def test_publisher_refuses_an_incomplete_diagnostic_build(self):
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        first = self._publisher_command(root, env)
        self.assertEqual(first.returncode, 0, first.stderr)
        identity = self._router_identity(root, env)
        published = self._mount_bytes(root)

        for mode in ("no-output", "empty-output"):
            with self.subTest(mode=mode):
                refused = self._publisher_command(root, dict(env, MV_BUILDER_MODE=mode),
                                                  publisher.DIAGNOSE_MODE)
                self.assertEqual(refused.returncode, 1, refused.stdout)
                self.assertEqual(refused.stdout, "")
                payload = self._publisher_refusal(refused, reason="E_REBUILD_BUILD")
                self.assertEqual(payload["run_id"], identity)
                self.assertIn("build tree", payload["detail"])
                explained = self._follow_refusal(root, env, payload)
                self.assertEqual(explained.returncode, 0, explained.stderr)
                self.assertEqual(json.loads(explained.stdout)["run_id"], identity)
        settled = self._publisher_command(root, env, publisher.DIAGNOSE_MODE)
        self.assertEqual(settled.returncode, 0, settled.stderr)
        self.assertEqual(json.loads(settled.stdout)["run_id"], identity)
        self.assertEqual(json.loads(settled.stdout)["verdict"], "byte-identical")
        self.assertEqual(self._mount_bytes(root), published)

    def test_publisher_diagnosis_validates_the_scratch_parent_before_building(self):
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        first = self._publisher_command(root, env)
        self.assertEqual(first.returncode, 0, first.stderr)
        inside = root / "inside"
        inside.mkdir()
        builder_record = root / "bin/builder-argv"
        recorded_env = dict(env, MV_BUILDER_RECORD=str(builder_record))
        refused = self._publisher_command(root, dict(recorded_env, TMPDIR=str(inside)),
                                          publisher.DIAGNOSE_MODE)
        self.assertEqual(refused.returncode, 1, refused.stdout)
        payload = self._publisher_refusal(refused, reason="E_REBUILD_BUILD")
        self.assertIn("TMPDIR", payload["detail"])
        self.assertFalse(builder_record.exists())
        self.assertEqual(list(inside.iterdir()), [])
        decision = json.loads(self._follow_refusal(root, env, payload).stdout)
        self.assertEqual(decision["run_id"], payload["run_id"])
        self.assertIn(publisher.DIAGNOSE_COMMAND, decision["repair"])

        outside = Path(self.harness)
        settled = self._follow_refusal(
            root, dict(recorded_env, TMPDIR=str(outside)),
            {"next_command": publisher.DIAGNOSE_COMMAND})
        self.assertEqual(settled.returncode, 0, settled.stderr)
        verdict = json.loads(settled.stdout)
        self.assertEqual(verdict["run_id"], payload["run_id"])
        self.assertEqual(verdict["verdict"], "byte-identical")
        args = shlex.split(builder_record.read_text(encoding="utf-8"))
        build_out = Path(args[args.index("--out") + 1])
        self.assertEqual(build_out.parent.parent, outside.resolve())
        self.assertTrue(build_out.parent.name.startswith("vp-diagnose-"))
        self.assertFalse(build_out.parent.exists())

    def test_publisher_refuses_a_builder_that_did_not_answer(self):
        # A diagnosis whose builder never ran or refused is not a comparison: it
        # must not exit 0 with an empty difference list, which is exactly the
        # answer a byte-identical tree gives. Both states leave as the typed
        # build refusal, with the run identity and the follow-up the class names,
        # and the child's one line never carries the host path.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        identity = self._router_identity(root, env)
        first = self._publish(root, env, self._load_mod(root))
        self.assertEqual(first.returncode, 0, first.stderr[-400:])
        published = self._mount_bytes(root)
        refused = self._publisher_command(root, dict(env, MV_BUILDER_MODE="fail"),
                                          publisher.DIAGNOSE_MODE)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(refused, reason="E_REBUILD_BUILD")
        self.assertEqual(payload["run_id"], identity)
        self.assertIn("builder exited with status 3", payload["detail"])
        self.assertNotIn("fixture builder refused", refused.stderr)
        self.assertNotIn(str(root), refused.stderr)
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(list(root.rglob("vp-diagnose-*")), [])
        # Executing the emitted follow-up names the same run and the same cause.
        document = json.loads(self._follow_refusal(root, env, payload).stdout)
        self.assertEqual(document["reason"], "E_REBUILD_BUILD")
        self.assertEqual(document["run_id"], identity)
        # Fail only the builder launch or shorten only its deadline. The
        # router identity, refusal, and follow-up still use the real boundary.
        real_run = subprocess.run
        external_path = str(Path(self.harness) / "private-builder")
        for fault, expected in (("launch", "could not be started"),
                                ("deadline", "timed out")):
            with self.subTest(fault=fault):
                def stop_builder(argv, *args, **kwargs):
                    if publisher.BUILDER in argv:
                        self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
                        self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
                        if fault == "launch":
                            raise FileNotFoundError(errno.ENOENT, external_path, external_path)
                        kwargs["timeout"] = 0.1
                    return real_run(argv, *args, **kwargs)

                stderr = io.StringIO()
                env_with_fault = self._fixture_env(root, dict(env, MV_BUILDER_MODE="sleep"))
                with mock.patch.dict(os.environ, env_with_fault):
                    with mock.patch.object(publisher.subprocess, "run", side_effect=stop_builder):
                        with contextlib.redirect_stderr(stderr):
                            with self.assertRaises(SystemExit) as stopped:
                                publisher.boundary([publisher.DIAGNOSE_MODE])
                refusal = subprocess.CompletedProcess(
                    publisher.DIAGNOSE_COMMAND, stopped.exception.code, "", stderr.getvalue())
                self.assertEqual(refusal.returncode, 1)
                self.assertNotIn(external_path, refusal.stderr)
                self.assertNotIn(sys.executable, refusal.stderr)
                build_failure = self._publisher_refusal(refusal, reason="E_REBUILD_BUILD")
                self.assertIn(expected, build_failure["detail"])
                self.assertEqual(build_failure["run_id"], identity)
                followed = self._follow_refusal(root, env, build_failure)
                self.assertEqual(followed.returncode, 0, followed.stderr)
                self.assertEqual(json.loads(followed.stdout)["run_id"], identity)
                settled = self._follow_refusal(root, env,
                                               {"next_command": publisher.DIAGNOSE_COMMAND})
                self.assertEqual(settled.returncode, 0, settled.stderr)
                self.assertEqual(json.loads(settled.stdout)["run_id"], identity)

    def test_publisher_names_the_lock_cause_when_the_mutex_is_unreachable(self):
        # The mutex directory itself is the lock, so a name it cannot take is the
        # lock family's refusal, not a mount swap that never started.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        (root / "router/index").write_bytes(b"not a directory\n")
        refused = self._publisher_command(root, env)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(refused, reason="E_REBUILD_LOCK")
        self.assertIsNone(payload["retry_after"])
        self.assertIn("router/index", payload["detail"])
        # Executing the emitted follow-up names the same run and the same cause.
        followed = self._follow_refusal(root, env, payload)
        self.assertEqual(followed.returncode, 0, followed.stderr)
        document = json.loads(followed.stdout)
        self.assertEqual(document["reason"], "E_REBUILD_LOCK")
        self.assertEqual(document["run_id"], payload["run_id"])
        # Both states of this family carry their own repair: a name that blocks the
        # mutex is replaced, and only a lock-capable filesystem is the second arm.
        self.assertIn("replacing it", document["repair"])
        self.assertIn("advisory locks", document["repair"])
        # The repair the document names is what settles this identity.
        (root / "router/index").unlink()
        settled = self._publish(root, env, self._load_mod(root))
        self.assertEqual(settled.returncode, 0, settled.stderr[-400:])
        self.assertEqual(payload["run_id"], self._router_identity(root, env))
        # A held publication is the other state of this family: the diagnosis
        # takes the same mutex, so it refuses with the wait a retry needs instead
        # of reading a mount that a publisher may be swapping.
        busy_root, busy_env = self._tree(self._base_files())
        self._install_publisher(busy_root)
        busy_publisher = self._load_publisher(busy_root)
        self.assertEqual(self._run_cli(busy_root, extra_env=busy_env).returncode, 0)
        with busy_publisher.publication_lock(busy_root):
            busy = self._publisher_command(busy_root, busy_env,
                                           busy_publisher.DIAGNOSE_MODE)
            self.assertEqual(busy.returncode, 1, busy.stderr[-400:])
            busy_payload = self._publisher_refusal(busy, reason="E_REBUILD_LOCK")
            self.assertEqual(busy_payload["retry_after"],
                             busy_publisher.RETRY_AFTER_PUBLISH_S)
            self.assertIn("publication is running", busy_payload["detail"])
            explained = self._follow_refusal(busy_root, busy_env, busy_payload)
            self.assertEqual(explained.returncode, 0, explained.stderr)
            decision = json.loads(explained.stdout)
            self.assertEqual(decision["run_id"], busy_payload["run_id"])
            self.assertIn("wait", decision["repair"])
            self.assertIn(busy_publisher.DIAGNOSE_COMMAND, decision["repair"])
            self.assertEqual(busy_payload["state"], "contended")
            arm = decision["states"][busy_payload["state"]]
            self.assertEqual(arm["retry_after"], busy_payload["retry_after"])
            self.assertEqual(arm["resume_command"], busy_publisher.DIAGNOSE_COMMAND)
        diagnosed = self._follow_refusal(busy_root, busy_env,
                                          {"next_command": arm["resume_command"]})
        self.assertEqual(diagnosed.returncode, 0, diagnosed.stderr)
        self.assertEqual(json.loads(diagnosed.stdout)["run_id"], busy_payload["run_id"])

    def test_publisher_preserves_a_staging_name_it_never_acquired(self):
        for legacy in (False, True):
            with self.subTest(legacy=legacy):
                root, env = self._tree(self._base_files())
                self._install_publisher(root)
                publisher = self._load_publisher(root)
                self.assertEqual(self._publisher_command(root, env).returncode, 0)
                mount = root / publisher.MOUNT
                identity = self._router_identity(root, env)
                with publisher.publication_lock(root):
                    record = publisher.open_transaction(mount, identity)
                    if legacy:
                        record.pop("nonce")
                        record.update(publisher.transaction_names(identity))
                        record["staged_checksums"] = ".SHA256SUMS.%s.00000000.tmp" % identity
                        publisher.write_journal(mount, record)
                    staging = mount.parent / record["staging"]
                    staging.mkdir()
                    (staging / "notes.txt").write_bytes(b"keep\n")
                result = self._publisher_command(root, env)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertTrue((staging / "notes.txt").is_file())
                self.assertEqual((staging / "notes.txt").read_bytes(), b"keep\n")
                self.assertFalse(publisher.journal_path(mount).exists())

    def test_publish_mount_refuses_a_name_it_did_not_reserve(self):
        for collision in ("staging", "retired"):
            with self.subTest(collision=collision):
                root, _ = self._tree(self._base_files())
                self._install_publisher(root)
                publisher = self._load_publisher(root)
                mount = root / publisher.MOUNT
                mount.mkdir(parents=True)
                (mount / "old.txt").write_bytes(b"old\n")
                built = root / "built"
                built.mkdir()
                (built / "new.txt").write_bytes(b"new\n")
                with publisher.publication_lock(root):
                    record = publisher.open_transaction(mount, None)
                    occupied = mount.parent / record[collision]
                    occupied.mkdir()
                    original_inode = occupied.stat().st_ino
                    error = publisher.Refusal if collision == "staging" else FileExistsError
                    with contextlib.redirect_stderr(io.StringIO()):
                        with self.assertRaises(error):
                            publisher.publish_mount(built, mount, record)
                self.assertEqual(occupied.stat().st_ino, original_inode)
                self.assertEqual((mount / "old.txt").read_bytes(), b"old\n")

    def test_publisher_keeps_a_parked_name_the_published_record_does_not_own(self):
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        mount = root / publisher.MOUNT
        first = self._publisher_command(root, env)
        self.assertEqual(first.returncode, 0, first.stderr)
        identity = self._router_identity(root, env)
        original = self._mount_bytes(root)
        with publisher.publication_lock(root):
            record = publisher.open_transaction(mount, identity)
            parked = mount.parent / record["retired"]
            parked.mkdir()
            (parked / "notes.txt").write_bytes(b"keep\n")

        recovered = self._publisher_command(root, env)
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertIn("REBUILD_NOTE preserved " + parked.name
                      + " without matching ownership evidence", recovered.stderr)
        self.assertEqual((parked / "notes.txt").read_bytes(), b"keep\n")
        self.assertFalse(publisher.journal_path(mount).exists())
        self.assertEqual(self._mount_bytes(root), original)

    def test_publisher_refuses_a_mismatched_parked_identity(self):
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        mount = root / publisher.MOUNT
        first = self._publisher_command(root, env)
        self.assertEqual(first.returncode, 0, first.stderr)
        identity = self._router_identity(root, env)
        original = self._mount_bytes(root)
        journal = publisher.journal_path(mount)
        with publisher.publication_lock(root):
            record = publisher.open_transaction(mount, identity)
            parked = mount.parent / record["retired"]
            parked.mkdir()
            (parked / "notes.txt").write_bytes(b"keep\n")
            record["retired_identity"] = publisher.mount_identity(mount)
            publisher.advance_transaction(mount, record, "published")
        journal_bytes = journal.read_bytes()

        refused = self._publisher_command(root, env)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        payload = self._publisher_refusal(refused, reason="E_REBUILD_JOURNAL")
        self.assertEqual(payload["state"], "mismatch")
        self.assertEqual(payload["run_id"], identity)
        self.assertIsNone(payload["retry_after"])
        self.assertEqual((parked / "notes.txt").read_bytes(), b"keep\n")
        self.assertEqual(self._mount_bytes(root), original)
        self.assertEqual(journal.read_bytes(), journal_bytes)

        explained = self._follow_refusal(root, env, payload)
        self.assertEqual(explained.returncode, 0, explained.stderr)
        decision = json.loads(explained.stdout)
        self.assertEqual(decision["run_id"], identity)
        # The record names an entry this one is not, so the repair that puts a
        # parked generation back describes a name the record does not own: this
        # shape gets the record-aside step, and the restore recipe stays with the
        # nonce-free state that reaches it.
        self.assertNotIn("move the parked generation back to " + publisher.MOUNT,
                         decision["states"]["mismatch"]["repair"])
        self.assertIn("move the publication record aside whole",
                      decision["states"]["mismatch"]["repair"])
        self.assertIn("move the parked generation back to " + publisher.MOUNT,
                      decision["states"]["ownership"]["repair"])
        with publisher.publication_lock(root):
            journal.rename(journal.with_suffix(".preserved"))
        resumed = self._follow_refusal(root, env, {"next_command": decision["resume_command"]})
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertFalse(journal.exists())
        self.assertEqual((parked / "notes.txt").read_bytes(), b"keep\n")
        self.assertEqual(self._mount_bytes(root), original)
        self.assertEqual(self._router_identity(root, env), identity)

    def test_publisher_reports_unusable_evidence_before_a_contradicted_witness(self):
        # Two questions can be unanswerable at once: the record names an entry this
        # one is not, and the checksum file cannot say which tree is published. The
        # evidence is judged first, because a record may only be set aside on a
        # verdict the evidence actually reached; otherwise the operator is sent to
        # move a record on the strength of a comparison that never ran.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        mount = root / publisher.MOUNT
        first = self._publisher_command(root, env)
        self.assertEqual(first.returncode, 0, first.stderr)
        identity = self._router_identity(root, env)
        original = self._mount_bytes(root)
        sums = root / publisher.SUMS
        journal = publisher.journal_path(mount)
        with publisher.publication_lock(root):
            record = publisher.open_transaction(mount, identity)
            parked = mount.parent / record["retired"]
            parked.mkdir()
            (parked / "notes.txt").write_bytes(b"keep\n")
            witness = publisher.mount_identity(parked)
            record["retired_identity"] = [witness[0], witness[1] + 1, witness[2]]
            publisher.advance_transaction(mount, record, "published")
            sums.write_bytes(b"truncated evidence\n")
        journal_bytes = journal.read_bytes()

        refused = self._publisher_command(root, env)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        payload = self._publisher_refusal(refused, reason="E_REBUILD_JOURNAL")
        self.assertEqual(payload["state"], "attestation")
        self.assertIn("cannot say which generation", payload["detail"])
        self.assertEqual(payload["run_id"], identity)
        self.assertEqual(journal.read_bytes(), journal_bytes)
        self.assertEqual((parked / "notes.txt").read_bytes(), b"keep\n")
        self.assertEqual(self._mount_bytes(root), original)

    def test_publisher_explains_how_to_repair_an_interrupted_legacy_swap(self):
        for live_exists in (False, True):
            with self.subTest(live_exists=live_exists):
                root, env = self._tree(self._base_files())
                self._install_publisher(root)
                publisher = self._load_publisher(root)
                mount = root / publisher.MOUNT
                first = self._publisher_command(root, env)
                self.assertEqual(first.returncode, 0, first.stderr)
                original = self._mount_bytes(root)
                identity = self._router_identity(root, env)
                journal = publisher.journal_path(mount)
                names = publisher.transaction_names(identity)
                record = dict(names, schema=publisher.JOURNAL_SCHEMA, phase="swapped",
                              mount=publisher.MOUNT, run_id=identity,
                              staged_checksums=".SHA256SUMS.%s.00000000.tmp" % names["tag"])
                parked = mount.parent / record["retired"]
                with publisher.publication_lock(root):
                    publisher.write_journal(mount, record)
                    mount.rename(parked)
                    if live_exists:
                        mount.mkdir()
                        (mount / "notes.txt").write_bytes(b"keep the unattested live tree\n")
                interrupted = self._mount_bytes(root)
                journal_bytes = journal.read_bytes()

                refused = self._publisher_command(root, env)
                self.assertEqual(refused.returncode, 1, refused.stderr)
                payload = self._publisher_refusal(refused, reason="E_REBUILD_JOURNAL")
                self.assertEqual(payload["state"], "ownership")
                self.assertEqual(payload["run_id"], identity)
                self.assertIsNone(payload["retry_after"])
                self.assertEqual(journal.read_bytes(), journal_bytes)
                self.assertEqual(mount.exists(), live_exists)
                self.assertEqual(self._mount_bytes(root), interrupted)
                self.assertTrue(publisher.attested(root, parked))

                explained = self._follow_refusal(root, env, payload)
                self.assertEqual(explained.returncode, 0, explained.stderr)
                decision = json.loads(explained.stdout)
                self.assertEqual(decision["run_id"], identity)
                self.assertIn("move the parked generation back to " + publisher.MOUNT,
                              decision["repair"])
                saved_live = mount.with_name("preserved-live")
                saved_journal = journal.with_suffix(".preserved")
                with publisher.publication_lock(root):
                    if live_exists:
                        mount.rename(saved_live)
                    parked.rename(mount)
                    journal.rename(saved_journal)

                resumed = self._follow_refusal(
                    root, env, {"next_command": decision["resume_command"]})
                self.assertEqual(resumed.returncode, 0, resumed.stderr)
                self.assertEqual(self._mount_bytes(root), original)
                self.assertEqual(saved_journal.read_bytes(), journal_bytes)
                if live_exists:
                    self.assertEqual((saved_live / "notes.txt").read_bytes(),
                                     interrupted["catalogue/router/notes.txt"])
                self.assertFalse(journal.exists())
                self.assertFalse(parked.exists())
                self.assertEqual(self._router_identity(root, env), identity)
                self.assertEqual(
                    self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publisher_refuses_to_preserve_a_parked_name_on_unusable_evidence(self):
        # Preserving a parked name rests on "the live mount is attested", and that
        # is a verdict. A truncated checksum file is not that verdict: read as one,
        # it closed the record on evidence that named no generation. The refusal
        # keeps both names and the record, and the same command settles the tree
        # once the evidence is readable again, after the renamed phase is confirmed.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        mount = root / publisher.MOUNT
        first = self._publisher_command(root, env)
        self.assertEqual(first.returncode, 0, first.stderr)
        identity = self._router_identity(root, env)
        original = self._mount_bytes(root)
        sums = root / publisher.SUMS
        sums_bytes = sums.read_bytes()
        journal = publisher.journal_path(mount)
        names = publisher.transaction_names(identity)
        record = dict(names, schema=publisher.JOURNAL_SCHEMA, phase="renamed",
                      mount=publisher.MOUNT, run_id=identity,
                      staged_checksums=".SHA256SUMS.%s.00000000.tmp" % names["tag"])
        parked = mount.parent / record["retired"]
        with publisher.publication_lock(root):
            parked.mkdir()
            (parked / "notes.txt").write_bytes(b"keep\n")
            publisher.write_journal(mount, record)
            sums.write_bytes(b"truncated evidence\n")
        journal_bytes = journal.read_bytes()

        refused = self._publisher_command(root, env)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        payload = self._publisher_refusal(refused, reason="E_REBUILD_JOURNAL")
        self.assertEqual(payload["state"], "attestation")
        self.assertIn("cannot say which generation", payload["detail"])
        self.assertEqual(payload["run_id"], identity)
        self.assertIsNone(payload["retry_after"])
        self.assertEqual(journal.read_bytes(), journal_bytes)
        self.assertEqual((parked / "notes.txt").read_bytes(), b"keep\n")
        self.assertEqual(self._mount_bytes(root), original)
        self.assertEqual(sums.read_bytes(), b"truncated evidence\n")

        explained = self._follow_refusal(root, env, payload)
        self.assertEqual(explained.returncode, 0, explained.stderr)
        decision = json.loads(explained.stdout)
        self.assertEqual(decision["run_id"], identity)
        self.assertIn("Restore usable checksum evidence",
                      decision["states"]["attestation"]["repair"])
        with publisher.publication_lock(root):
            sums.write_bytes(sums_bytes)
        resumed = self._follow_refusal(
            root, env, {"next_command": decision["states"]["attestation"]["resume_command"]})
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertIn("REBUILD_NOTE preserved " + parked.name
                      + " without matching ownership evidence", resumed.stderr)
        self.assertFalse(journal.exists())
        self.assertEqual((parked / "notes.txt").read_bytes(), b"keep\n")
        self.assertEqual(self._mount_bytes(root), original)

    def test_publisher_keeps_the_only_generation_on_unusable_evidence(self):
        # The ownership repair asks the operator to verify the parked generation
        # against the published checksums, so that refusal may only name it when
        # those checksums can answer. Unusable evidence is the attestation state,
        # and the generation and record stay where the interrupted swap left them.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        mount = root / publisher.MOUNT
        first = self._publisher_command(root, env)
        self.assertEqual(first.returncode, 0, first.stderr)
        identity = self._router_identity(root, env)
        original = self._mount_bytes(root)
        sums = root / publisher.SUMS
        sums_bytes = sums.read_bytes()
        journal = publisher.journal_path(mount)
        names = publisher.transaction_names(identity)
        record = dict(names, schema=publisher.JOURNAL_SCHEMA, phase="swapped",
                      mount=publisher.MOUNT, run_id=identity,
                      staged_checksums=".SHA256SUMS.%s.00000000.tmp" % names["tag"])
        parked = mount.parent / record["retired"]
        with publisher.publication_lock(root):
            publisher.write_journal(mount, record)
            mount.rename(parked)
            sums.write_bytes(b"truncated evidence\n")
        journal_bytes = journal.read_bytes()

        refused = self._publisher_command(root, env)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        payload = self._publisher_refusal(refused, reason="E_REBUILD_JOURNAL")
        self.assertEqual(payload["state"], "attestation")
        self.assertIn("the parked generation and the publication record are left",
                      payload["detail"])
        self.assertEqual(journal.read_bytes(), journal_bytes)
        self.assertTrue(parked.is_dir())
        self.assertFalse(mount.exists())

        with publisher.publication_lock(root):
            sums.write_bytes(sums_bytes)
        # Readable evidence puts the same names in the state whose repair restores
        # the parked generation, and following that repair settles the run.
        owned = self._publisher_command(root, env)
        self.assertEqual(owned.returncode, 1, owned.stderr)
        payload = self._publisher_refusal(owned, reason="E_REBUILD_JOURNAL")
        self.assertEqual(payload["state"], "ownership")
        explained = self._follow_refusal(root, env, payload)
        self.assertEqual(explained.returncode, 0, explained.stderr)
        decision = json.loads(explained.stdout)
        self.assertIn("move the parked generation back to " + publisher.MOUNT,
                      decision["states"]["ownership"]["repair"])
        saved = journal.with_suffix(".preserved")
        with publisher.publication_lock(root):
            parked.rename(mount)
            journal.rename(saved)
        resumed = self._follow_refusal(
            root, env, {"next_command": decision["states"]["ownership"]["resume_command"]})
        self.assertEqual(resumed.returncode, 0, resumed.stderr)
        self.assertEqual(self._mount_bytes(root), original)
        self.assertFalse(journal.exists())
        self.assertEqual(saved.read_bytes(), journal_bytes)
        self.assertEqual(self._router_identity(root, env), identity)

    def test_publisher_refuses_checkout_scratch_before_building(self):
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        inside = root / "scratch"
        inside.mkdir()
        refused = self._publisher_command(root, dict(env, TMPDIR=str(inside)))
        self.assertEqual(refused.returncode, 1, refused.stderr)
        payload = self._publisher_refusal(refused, reason="E_REBUILD_BUILD")
        self.assertFalse((root / publisher.MOUNT).exists())
        self.assertFalse(publisher.journal_path(root / publisher.MOUNT).exists())
        self.assertEqual(list(inside.iterdir()), [])
        explained = self._follow_refusal(root, env, payload)
        self.assertEqual(explained.returncode, 0, explained.stderr)
        decision = json.loads(explained.stdout)
        self.assertEqual(decision["run_id"], payload["run_id"])
        resume = decision["states"][payload["state"]]["resume_command"]
        recovered = self._follow_refusal(root, env, {"next_command": resume})
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertEqual(self._router_identity(root, env), payload["run_id"])

    def test_kit_verification_refuses_checkout_scratch(self):
        root, env = self._tree(self._base_files())
        inside = root / "scratch"
        inside.mkdir()
        refused = self._run_cli(root, extra_env=dict(env, TMPDIR=str(inside)))
        self.assertEqual(refused.returncode, 1, refused.stderr)
        payload = self._refusal(refused)
        self.assertIn("TMPDIR", payload["detail"])
        self.assertEqual(list(inside.iterdir()), [])
        self.assertFalse((root / "catalogue/nodes.jsonl").exists())
        recovered = self._run_cli(root, extra_env=env)
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertEqual(self._router_identity(root, env), payload["run_id"])

    def test_builders_use_the_resolved_scratch_parent(self):
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        outside = Path(self.harness) / "scratch"
        outside.mkdir()
        alias = root / "scratch-alias"
        alias.symlink_to(outside, target_is_directory=True)
        record = root / "bin/builder-argv"
        result = self._publisher_command(
            root, dict(env, TMPDIR=str(alias), MV_BUILDER_RECORD=str(record)))
        self.assertEqual(result.returncode, 0, result.stderr)
        prefixes = set()
        for line in record.read_text(encoding="utf-8").splitlines():
            args = shlex.split(line)
            parent = Path(args[args.index("--out") + 1]).parent
            self.assertEqual(parent.parent, outside.resolve())
            self.assertFalse(parent.exists())
            prefixes.add(parent.name.rsplit("-", 1)[0])
        self.assertEqual(prefixes, {"mv-router-kit", "vp-index"})

    def test_publisher_child_output_bound(self):
        root, _ = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        command = [sys.executable, "-c", "import sys; sys.stdout.write('x' * 64)"]
        status, output = publisher.bounded_child(command, root, 64)
        self.assertEqual((status, output), (0, b"x" * 64))
        with self.assertRaises(OSError) as exc:
            publisher.bounded_child(command, root, 63)
        self.assertEqual(exc.exception.errno, errno.EFBIG)

    def test_publisher_boundary_does_not_format_exceptions(self):
        root, _ = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        failure = OSError(errno.EIO, None, "/outside/private-name")
        report = io.StringIO()
        with mock.patch.object(publisher, "main", side_effect=failure):
            with contextlib.redirect_stderr(report):
                with self.assertRaises(publisher.Refusal):
                    publisher.boundary([])
        self.assertIn("EIO", report.getvalue())
        self.assertNotIn("/outside", report.getvalue())
        self.assertNotIn("private-name", report.getvalue())

    def test_publisher_cannot_compare_matching_special_entries(self):
        root, _ = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        left, right = root / "left", root / "right"
        for path in (left, right):
            path.mkdir()
            (path / "file").write_bytes(b"regular\n")
            os.mkfifo(path / "fifo")
        with self.assertRaisesRegex(publisher.ComparisonUnavailable, "matching special"):
            publisher.comparison(left, right)

    def test_publisher_diagnosis_refuses_matching_special_entries(self):
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        self.assertEqual(self._publisher_command(root, env).returncode, 0)
        published = self._mount_bytes(root)
        fifo = root / publisher.MOUNT / "fifo"
        os.mkfifo(fifo)
        result = self._publisher_command(
            root, dict(env, MV_BUILDER_MODE="fifo"), publisher.DIAGNOSE_MODE)
        self.assertEqual(result.returncode, 1, result.stdout)
        payload = self._publisher_refusal(result, reason="E_REBUILD_BUILD")
        self.assertIn("matching special", payload["detail"])
        self.assertTrue(fifo.is_fifo())
        self.assertEqual(self._mount_bytes(root), published)
        decision = json.loads(self._follow_refusal(root, env, payload).stdout)
        self.assertEqual(decision["run_id"], payload["run_id"])
        fifo.unlink()
        resume = decision["states"][payload["state"]]["resume_command"]
        recovered = self._follow_refusal(root, env, {"next_command": resume})
        self.assertEqual(recovered.returncode, 0, recovered.stderr)
        self.assertEqual(json.loads(recovered.stdout)["run_id"], payload["run_id"])

    def test_publisher_identity_is_absent_rather_than_guessed(self):
        # The identity is the router's answer, so a router that refuses or
        # answers something else leaves it absent: a guessed run_id would name a
        # run no refusal of this tree belongs to.
        cases = {
            "refuses": "import sys\nsys.exit(1)\n",
            "not json": "print('not json')\n",
            "wrong schema": ("import json\nprint(json.dumps({'schema': 'ctx.other.v1',"
                             " 'run_id': '0' * 16}))\n"),
            "short identity": ("import json\nprint(json.dumps({'schema': "
                               "'ctx.router-identity.v1', 'run_id': '0' * 8}))\n"),
            "not hexadecimal": ("import json\nprint(json.dumps({'schema': "
                                "'ctx.router-identity.v1', 'run_id': 'g' * 16}))\n"),
        }
        for name, body in cases.items():
            with self.subTest(case=name):
                root, _env = self._tree({"a.md": "x\n"})
                self._install_publisher(root)
                publisher = self._load_publisher(root)
                self._write_file(root, "tools/router_index.py", body)
                self.assertIsNone(publisher.router_identity(root))
        root, _env = self._tree({"a.md": "x\n"})
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        self._write_file(root, "tools/router_index.py",
                         "import json\nprint(json.dumps({'schema': "
                         "'ctx.router-identity.v1', 'run_id': '0' * 15 + 'a'}))\n")
        self.assertEqual(publisher.router_identity(root), "0" * 15 + "a")

    def test_publisher_heals_the_swap_its_own_record_describes(self):
        # A kill after the swap and before the checksum rename leaves the previous
        # generation parked, the replacement live and the published evidence still
        # attesting the parked one. The state is built with the production steps
        # the run itself uses, so the names are the ones it writes, and the next
        # run has to put the attested generation back instead of orphaning it.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        publisher = self._load_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        mount = root / "catalogue/router"
        published = self._mount_bytes(root)
        identity = self._router_identity(root, env)
        record = publisher.open_transaction(mount, identity)
        self.assertTrue((root / "catalogue" / publisher.JOURNAL_NAME).is_file())
        built = root / "built"
        built.mkdir()
        (built / "half.txt").write_bytes(b"half\n")
        publisher.publish_mount(built, mount, record)
        publisher.advance_transaction(mount, record, "swapped")
        parked = root / "catalogue" / record["retired"]
        # Two distinguishable generations: the live one is the staged tree the
        # evidence does not describe, the parked one is what it still attests.
        self.assertEqual((mount / "half.txt").read_bytes(), b"half\n")
        self.assertTrue((parked / "docs").is_dir())
        healed = self._publish(root, env, mod)
        self.assertEqual(healed.returncode, 0, healed.stderr[-400:])
        self.assertIn("REBUILD_NOTE restored the previous mount", healed.stderr)
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(list((root / "catalogue").glob(".router.*")), [])
        self.assertEqual(list((root / "router/index").glob(".*.tmp")), [])
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publisher_preserves_a_parked_name_no_record_owns(self):
        # A name beside the mount is this module's only when its record names it.
        # A tree an older publisher left behind, or one an operator parked by
        # hand, is named and kept instead of being deleted by the next run.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        published = self._mount_bytes(root)
        parked = root / "catalogue/.router.retired.aabbccddeeff0011"
        parked.mkdir()
        (parked / "old.txt").write_bytes(b"old\n")
        staging = root / "catalogue/.router.staging.aabbccddeeff0011"
        staging.mkdir()
        (staging / "half.txt").write_bytes(b"half\n")
        again = self._publish(root, env, mod)
        self.assertEqual(again.returncode, 0, again.stderr[-400:])
        self.assertIn("REBUILD_NOTE preserved .router.retired.aabbccddeeff0011", again.stderr)
        self.assertIn("REBUILD_NOTE preserved .router.staging.aabbccddeeff0011", again.stderr)
        self.assertEqual((parked / "old.txt").read_bytes(), b"old\n")
        self.assertEqual((staging / "half.txt").read_bytes(), b"half\n")
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publisher_refuses_to_restore_a_parked_generation_that_escapes(self):
        # Recovery renames a parked name into the published position, so the name
        # is judged first: a link there must never become the live mount, and
        # neither the link nor the record may be touched by the refusal.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        publisher = self._load_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        published = self._mount_bytes(root)
        mount = root / "catalogue/router"
        identity = self._router_identity(root, env)
        record = publisher.open_transaction(mount, identity)
        parked = root / "catalogue" / record["retired"]
        outside = Path(self.harness) / "outside"
        outside.mkdir()
        (outside / "escaped.txt").write_bytes(b"escaped\n")
        os.rename(mount, parked)
        shutil.rmtree(parked)
        parked.symlink_to(outside)
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(self._last_report(refused),
                                          reason="E_REBUILD_PUBLISH")
        self.assertIn("parked generation", payload["detail"])
        self.assertEqual(payload["run_id"], identity)
        self.assertTrue(parked.is_symlink())
        self.assertEqual(os.readlink(parked), str(outside))
        self.assertFalse(mount.exists())
        # The record stays while the name it owns is unsettled, so no later run
        # can mistake that link for free ground.
        self.assertTrue((root / "catalogue" / publisher.JOURNAL_NAME).is_file())
        # Clearing the name settles the same run identity and publishes again.
        parked.unlink()
        settled = self._publish(root, env, mod)
        self.assertEqual(settled.returncode, 0, settled.stderr[-400:])
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(list((root / "catalogue").glob(".router.*")), [])
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publisher_refuses_a_parked_name_it_cannot_own_before_preserving_it(self):
        # A record without a witness cannot prove it owns the parked name, and an
        # attested live mount is not a reason to keep a name that resolves outside
        # the tree. Containment is judged before anything is preserved, so the link,
        # its target and the record are exactly as the interrupted run left them.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        mount = root / publisher.MOUNT
        first = self._publisher_command(root, env)
        self.assertEqual(first.returncode, 0, first.stderr)
        identity = self._router_identity(root, env)
        original = self._mount_bytes(root)
        journal = publisher.journal_path(mount)
        outside = Path(self.harness) / "outside-tree"
        outside.mkdir()
        (outside / "escaped.txt").write_bytes(b"escaped\n")
        names = publisher.transaction_names(identity)
        record = dict(names, schema=publisher.JOURNAL_SCHEMA, phase="swapped",
                      mount=publisher.MOUNT, run_id=identity,
                      staged_checksums=".SHA256SUMS.%s.00000000.tmp" % names["tag"])
        parked = mount.parent / record["retired"]
        with publisher.publication_lock(root):
            publisher.write_journal(mount, record)
            parked.symlink_to(outside)
        journal_bytes = journal.read_bytes()

        refused = self._publisher_command(root, env)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        payload = self._publisher_refusal(refused, reason="E_REBUILD_PUBLISH")
        self.assertEqual(payload["state"], "obstructed")
        self.assertIn("does not resolve to a directory inside the repository",
                      payload["detail"])
        self.assertIn(record["retired"], payload["detail"])
        self.assertEqual(payload["run_id"], identity)
        self.assertTrue(parked.is_symlink())
        self.assertEqual(os.readlink(parked), str(outside))
        self.assertEqual((outside / "escaped.txt").read_bytes(), b"escaped\n")
        self.assertEqual(journal.read_bytes(), journal_bytes)
        self.assertEqual(self._mount_bytes(root), original)

        explained = self._follow_refusal(root, env, payload)
        self.assertEqual(explained.returncode, 0, explained.stderr)
        self.assertEqual(json.loads(explained.stdout)["run_id"], identity)
        # Clearing the escaping name settles the same run identity.
        parked.unlink()
        settled = self._publisher_command(root, env)
        self.assertEqual(settled.returncode, 0, settled.stderr)
        self.assertFalse(journal.exists())
        self.assertEqual(self._mount_bytes(root), original)
        self.assertEqual(self._router_identity(root, env), identity)

    def test_publisher_refuses_a_parked_name_the_record_owns_that_leaves_the_tree(self):
        # Ownership and containment are two questions: a record can prove the
        # parked entry is the one it moved and still have that entry resolve
        # outside the tree. Recovery renames the name into the published
        # position, so containment is judged on its own, by target, before
        # anything moves, and neither the link nor the record is touched.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        publisher = self._load_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        published = self._mount_bytes(root)
        mount = root / "catalogue/router"
        identity = self._router_identity(root, env)
        record = publisher.open_transaction(mount, identity)
        outside = Path(self.harness) / "outside"
        outside.mkdir()
        (outside / "escaped.txt").write_bytes(b"escaped\n")
        # The witness the record carries is the entry's own, so the refusal that
        # fires is the shape of the target and not a missing ownership proof.
        parked = root / "catalogue" / record["retired"]
        parked.symlink_to(outside)
        record["retired_identity"] = publisher.mount_identity(parked)
        publisher.write_journal(mount, record)
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(self._last_report(refused),
                                          reason="E_REBUILD_PUBLISH")
        self.assertIn("does not resolve to a directory inside the repository",
                      payload["detail"])
        self.assertIn(record["retired"], payload["detail"])
        self.assertEqual(payload["run_id"], identity)
        self.assertTrue(parked.is_symlink())
        self.assertEqual(os.readlink(parked), str(outside))
        self.assertEqual(self._mount_bytes(root), published)
        # The record stays while the name it owns is unsettled.
        self.assertTrue((root / "catalogue" / publisher.JOURNAL_NAME).is_file())
        parked.unlink()
        settled = self._publish(root, env, mod)
        self.assertEqual(settled.returncode, 0, settled.stderr[-400:])
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(list((root / "catalogue").glob(".router.*")), [])
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_the_transaction_names_are_tagged_per_run_and_never_claimed(self):
        # The identity is the routed universe, and every run of one tree carries
        # it, so a tag made of it alone names a tree the next run did not create.
        # The nonce makes the names a run's own, and a name that already exists is
        # refused before a record claims it instead of being renamed over.
        root, _env = self._tree({"a.md": "x\n"})
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        mount = root / "catalogue/router"
        mount.mkdir(parents=True)
        identity = "0359182d608a40ae"
        first = publisher.transaction_names(identity, "deadbeef")
        second = publisher.transaction_names(identity, "feedface")
        self.assertEqual(first["staging"],
                         publisher.STAGING_PREFIX + identity + ".deadbeef")
        self.assertEqual(first["retired"],
                         publisher.RETIRED_PREFIX + identity + ".deadbeef")
        self.assertNotEqual(first["retired"], second["retired"])
        self.assertNotEqual(first["retired"],
                            publisher.transaction_names(identity)["retired"])
        parked = mount.parent / first["retired"]
        parked.mkdir()
        with self.assertRaises(SystemExit) as claimed:
            publisher.claim_names(mount, first)
        self.assertIn("already exists", str(claimed.exception))
        self.assertTrue(parked.is_dir())
        parked.rmdir()
        self.assertIsNone(publisher.claim_names(mount, first))
        # The staged checksum name is claimed in the directory it is created in,
        # beside the published checksum file, before the record names it: a name
        # this run did not create refuses before the mount swap instead of being
        # truncated or removed by recovery. Both sides are pinned by driving
        # os.urandom, so the name that already exists is the exact one this run
        # would draw.
        staged = ".%s.%s.%s.%s.tmp" % (Path(publisher.SUMS).name, identity,
                                       "deadbeef", "00000000")
        preexisting = (root / publisher.SUMS).parent / staged
        preexisting.parent.mkdir(parents=True, exist_ok=True)
        preexisting.write_bytes(b"not this run's\n")
        with mock.patch.object(publisher.os, "urandom",
                               side_effect=[b"\xde\xad\xbe\xef", b"\x00\x00\x00\x00"]):
            with self.assertRaises(SystemExit) as claimed_staged:
                publisher.open_transaction(mount, identity)
        self.assertIn(staged, str(claimed_staged.exception))
        self.assertIn("already exists", str(claimed_staged.exception))
        self.assertEqual(preexisting.read_bytes(), b"not this run's\n")
        self.assertFalse((mount.parent / publisher.JOURNAL_NAME).exists())
        # The same name beside the mount is not the name this run claims, so a
        # file there cannot stand in for the collision the guard exists to catch.
        preexisting.unlink()
        elsewhere = mount.parent / staged
        elsewhere.write_bytes(b"elsewhere\n")
        with mock.patch.object(publisher.os, "urandom",
                               side_effect=[b"\xde\xad\xbe\xef", b"\x00\x00\x00\x00"]):
            record = publisher.open_transaction(mount, identity)
        self.assertEqual(record["staged_checksums"], staged)
        self.assertEqual(record["tag"], identity + ".deadbeef")
        self.assertEqual(publisher.load_journal(mount)["staged_checksums"], staged)
        elsewhere.unlink()
        (mount.parent / publisher.JOURNAL_NAME).unlink()

    def test_publisher_preserves_a_leftover_at_the_identity_tag(self):
        # The two mount names used to be tagged with the run identity alone, which
        # every run of this tree carries: a run reported a parked tree as
        # preserved and then claimed, renamed over or deleted that very tree. A
        # leftover in that shape is a name no record names now, so it is reported
        # and kept while the run publishes under its own nonce.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        published = self._mount_bytes(root)
        identity = self._router_identity(root, env)
        parked = root / ("catalogue/.router.retired." + identity)
        parked.mkdir()
        (parked / "old.txt").write_bytes(b"old\n")
        staging = root / ("catalogue/.router.staging." + identity)
        staging.mkdir()
        (staging / "half.txt").write_bytes(b"half\n")
        again = self._publish(root, env, mod)
        self.assertEqual(again.returncode, 0, again.stderr[-400:])
        self.assertIn("REBUILD_NOTE preserved .router.retired." + identity, again.stderr)
        self.assertIn("REBUILD_NOTE preserved .router.staging." + identity, again.stderr)
        self.assertEqual((parked / "old.txt").read_bytes(), b"old\n")
        self.assertEqual((staging / "half.txt").read_bytes(), b"half\n")
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publisher_drops_a_parked_generation_the_evidence_attests(self):
        # The other arm of the recovery question: when the published checksums do
        # attest the live mount, the parked generation is the superseded one and
        # only it is removed. The state is built with the production steps the run
        # itself uses, so the drop decision is measured instead of assumed.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        publisher = self._load_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        mount = root / "catalogue/router"
        sums = root / "router/index/SHA256SUMS"
        published = self._mount_bytes(root)
        identity = self._router_identity(root, env)
        record = publisher.open_transaction(mount, identity)
        built = root / "built"
        (built / "docs").mkdir(parents=True)
        (built / "docs/0.jsonl").write_bytes(b'{"id":"x"}\n')
        with mock.patch.dict(os.environ, self._fixture_env(root, env)):
            text = publisher.plan(root, built, sums)
        record = publisher.stage_checksums(sums, text, record)
        publisher.write_journal(mount, record)
        staged = publisher.owned_staged_checksums(sums, record, required=True)
        publisher.verify_staged(staged, text)
        publisher.publish_mount(built, mount, record)
        record = publisher.advance_transaction(mount, record, "swapped")
        publisher.publish_checksums(staged, sums)
        publisher.advance_transaction(mount, record, "published")
        parked = root / "catalogue" / record["retired"]
        self.assertTrue(parked.is_dir())
        self.assertTrue(publisher.attested(root, mount))
        healed = self._publish(root, env, mod)
        self.assertEqual(healed.returncode, 0, healed.stderr[-400:])
        self.assertIn("REBUILD_NOTE dropped the parked generation the published evidence "
                      "no longer needs", healed.stderr)
        self.assertFalse(parked.exists())
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(list((root / "catalogue").glob(".router.*")), [])
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publisher_keeps_both_generations_when_neither_is_attested(self):
        # The guard between the parked generation and the live tree: when the
        # published evidence attests neither one, restoring the parked tree would
        # replace an unattested generation with another. Both stay where they
        # are, the record stays with them, and the live mount is not deleted.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        publisher = self._load_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        published = self._mount_bytes(root)
        identity = self._router_identity(root, env)
        mount = root / "catalogue/router"
        record = publisher.open_transaction(mount, identity)
        built = root / "built"
        shutil.copytree(mount, built)
        (built / "index.json").write_bytes(b'{"other": 1}\n')
        publisher.publish_mount(built, mount, record)
        publisher.advance_transaction(mount, record, "swapped")
        parked = root / "catalogue" / record["retired"]
        # One added file is enough to put each generation outside the published
        # set, so neither answer is the one the evidence reaches.
        (parked / "stray.json").write_bytes(b"{}\n")
        self.assertFalse(publisher.attested(root, mount))
        self.assertFalse(publisher.attested(root, parked))
        journal = root / "catalogue" / publisher.JOURNAL_NAME
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(self._last_report(refused),
                                          reason="E_REBUILD_JOURNAL")
        self.assertIn("neither the live mount nor the parked generation", payload["detail"])
        self.assertTrue(journal.is_file())
        self.assertEqual((parked / "stray.json").read_bytes(), b"{}\n")
        self.assertTrue((mount / "index.json").is_file())
        self.assertEqual(publisher.attested(root, mount), False)
        # The named repair: once the parked tree is the one the evidence attests
        # again, the same command restores it and republishes over it.
        (parked / "stray.json").unlink()
        healed = self._publish(root, env, mod)
        self.assertEqual(healed.returncode, 0, healed.stderr[-400:])
        self.assertIn("restored the previous mount", healed.stderr)
        self.assertFalse(journal.exists())
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        # Evidence that parses but names no mount entry cannot answer either: it
        # is None, not a verdict a caller could discard a generation on.
        sums = root / "router/index/SHA256SUMS"
        good = sums.read_bytes()
        sums.write_bytes(b"0" * 64 + b"  route/docs.jsonl\n")
        self.assertIsNone(publisher.attested(root, mount))
        sums.write_bytes(good)

    def test_publisher_restores_a_parked_mount_link_and_refuses_one_that_holds_a_link(self):
        # The swap parks the live mount with one rename, and an in-repository link
        # is a destination `published_path` accepts, so a kill in that window parks
        # a link: that shape has to be restorable or the tree is unrecoverable for
        # a mount it published itself. A parked tree that holds a link of its own is
        # still refused, because restoring it would publish bytes the replacement
        # evidence never attested.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        publisher = self._load_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        published = self._mount_bytes(root)
        mount = root / "catalogue/router"
        real = root / "catalogue/published"
        mount.rename(real)
        mount.symlink_to(real)
        identity = self._router_identity(root, env)
        record = publisher.open_transaction(mount, identity)
        parked = root / "catalogue" / record["retired"]
        record["retired_identity"] = publisher.mount_identity(mount)
        publisher.write_journal(mount, record)
        os.rename(mount, parked)
        self.assertFalse(os.path.lexists(str(mount)))
        outside = Path(self.harness) / "outside"
        outside.mkdir()
        (outside / "escaped.txt").write_bytes(b"escaped\n")
        (real / "escaped.txt").symlink_to(outside / "escaped.txt")
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(self._last_report(refused),
                                          reason="E_REBUILD_PUBLISH")
        self.assertIn("holds a link", payload["detail"])
        self.assertTrue(parked.is_symlink())
        self.assertFalse(os.path.lexists(str(mount)))
        self.assertTrue((root / "catalogue" / publisher.JOURNAL_NAME).is_file())
        # The containment half of the same predicate: a real directory whose
        # resolved path leaves the repository is refused wherever it sits.
        away = Path(self.harness) / "away" / ".router.retired.x"
        away.mkdir(parents=True)
        bridge = Path(self.harness) / "bridge"
        bridge.symlink_to(away.parent)
        self.assertFalse(publisher.confined(root, away))
        self.assertFalse(publisher.confined(root, bridge / ".router.retired.x"))
        (real / "escaped.txt").unlink()
        healed = self._publish(root, env, mod)
        self.assertEqual(healed.returncode, 0, healed.stderr[-400:])
        self.assertIn("restored the previous mount after an interrupted swap", healed.stderr)
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(list((root / "catalogue").glob(".router.*")), [])
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publisher_refuses_instead_of_discarding_an_unreadable_live_mount(self):
        # A live mount the process cannot read is not a live mount the evidence
        # disproves. It used to answer "not attested", which discarded the live
        # generation and promoted the parked one; the refusal keeps both names and
        # the record, and the same command settles the tree once it can read it.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        publisher = self._load_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        mount = root / "catalogue/router"
        published = self._mount_bytes(root)
        identity = self._router_identity(root, env)
        record = publisher.open_transaction(mount, identity)
        parked = root / "catalogue" / record["retired"]
        shutil.copytree(mount, parked)
        record["retired_identity"] = publisher.mount_identity(parked)
        publisher.write_journal(mount, record)
        victim = sorted(path for path in mount.rglob("*") if path.is_file())[0]
        victim.chmod(0o000)
        refused = self._publish(root, env, mod)
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        payload = self._publisher_refusal(self._last_report(refused),
                                          reason="E_REBUILD_PUBLISH")
        self.assertIn("cannot be read to attest", payload["detail"])
        self.assertIsNone(payload["retry_after"])
        self.assertTrue(parked.is_dir())
        self.assertTrue(victim.exists())
        self.assertEqual(sorted(path.relative_to(root).as_posix()
                                for path in mount.rglob("*") if path.is_file()),
                         sorted(published))
        self.assertTrue((root / "catalogue" / publisher.JOURNAL_NAME).is_file())
        victim.chmod(0o644)
        self.assertEqual(self._mount_bytes(root), published)
        healed = self._publish(root, env, mod)
        self.assertEqual(healed.returncode, 0, healed.stderr[-400:])
        self.assertIn("REBUILD_NOTE dropped the parked generation", healed.stderr)
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(list((root / "catalogue").glob(".router.*")), [])
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publisher_refuses_to_preserve_an_unreadable_live_mount(self):
        # The witness-less arm judges the live mount before it preserves anything,
        # so a mode this process cannot read is the same obstruction there as in
        # the witness-carrying arm: it used to answer "no matching ownership
        # evidence" and keep the parked name on a tree it had not read. Both
        # generations and the record stay, and the same command settles them once
        # the mount is readable.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        mount = root / publisher.MOUNT
        first = self._publisher_command(root, env)
        self.assertEqual(first.returncode, 0, first.stderr)
        identity = self._router_identity(root, env)
        original = self._mount_bytes(root)
        journal = publisher.journal_path(mount)
        names = publisher.transaction_names(identity)
        record = dict(names, schema=publisher.JOURNAL_SCHEMA, phase="swapped",
                      mount=publisher.MOUNT, run_id=identity,
                      staged_checksums=".SHA256SUMS.%s.00000000.tmp" % names["tag"])
        parked = mount.parent / record["retired"]
        with publisher.publication_lock(root):
            publisher.write_journal(mount, record)
            mount.rename(parked)
            mount.mkdir()
            for rel, data in original.items():
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        victim = sorted(original)[0]
        (root / victim).chmod(0o000)
        journal_bytes = journal.read_bytes()

        refused = self._publisher_command(root, env)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        payload = self._publisher_refusal(refused, reason="E_REBUILD_PUBLISH")
        self.assertEqual(payload["state"], "obstructed")
        self.assertIn("cannot be read to attest", payload["detail"])
        self.assertEqual(payload["run_id"], identity)
        self.assertEqual(journal.read_bytes(), journal_bytes)
        self.assertTrue((root / victim).exists())
        self.assertTrue(parked.is_dir())
        self.assertEqual(sorted(path.relative_to(root).as_posix()
                                for path in mount.rglob("*") if path.is_file()),
                         sorted(original))

        (root / victim).chmod(0o644)
        healed = self._publisher_command(root, env)
        self.assertEqual(healed.returncode, 0, healed.stderr)
        self.assertIn("REBUILD_NOTE preserved " + parked.name
                      + " without matching ownership evidence", healed.stderr)
        self.assertFalse(journal.exists())
        self.assertTrue(parked.is_dir())
        self.assertEqual(self._mount_bytes(root), original)
        self.assertEqual(self._router_identity(root, env), identity)

    def test_publisher_refuses_a_publication_record_it_cannot_verify(self):
        # The record decides which names a run may discard or rename, so a record
        # this module cannot read or verify is not an absent one: each malformed
        # shape refuses with the same class, keeps the record, and leaves the
        # parked generation untouched instead of treating it as free ground.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        publisher = self._load_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        published = self._mount_bytes(root)
        journal = root / "catalogue" / publisher.JOURNAL_NAME
        identity = self._router_identity(root, env)
        names = publisher.transaction_names(identity, "deadbeef")
        parked = root / "catalogue" / names["retired"]
        parked.mkdir()
        (parked / "old.txt").write_bytes(b"old\n")
        valid = {"schema": publisher.JOURNAL_SCHEMA, "phase": "open",
                 "mount": publisher.MOUNT, "run_id": identity, "nonce": "deadbeef",
                 "staged_checksums": ".%s.%s.00000000.tmp"
                                     % (Path(publisher.SUMS).name, names["tag"]),
                 "tag": names["tag"], "staging": names["staging"],
                 "retired": names["retired"]}
        cases = {
            "unreadable": b"{",
            "schema": dict(valid, schema="ctx.publish-transaction.v0"),
            "phase": dict(valid, phase="bogus"),
            "nonce": dict(valid, nonce="nothex"),
            "tag": dict(valid, tag="elsewhere"),
            "retired": dict(valid, retired=publisher.RETIRED_PREFIX + "elsewhere"),
            "staged": dict(valid, staged_checksums=".SHA256SUMS.other.00000000.tmp"),
            # The body the writer draws is eight hexadecimal characters, so a
            # record naming any other body names a file this module could not
            # have created, and cleanup would unlink a name it does not own.
            "staged body": dict(valid, staged_checksums=".%s.%s.nothex.tmp"
                                % (Path(publisher.SUMS).name, names["tag"])),
            "staged body width": dict(valid, staged_checksums=".%s.%s.0000000.tmp"
                                      % (Path(publisher.SUMS).name, names["tag"])),
            "staged traversal": dict(valid, staged_checksums=".%s.%s.00000000.tmp/x"
                                     % (Path(publisher.SUMS).name, names["tag"])),
        }
        for label, record in cases.items():
            with self.subTest(label=label):
                journal.write_bytes(record if isinstance(record, bytes)
                                    else (json.dumps(record) + "\n").encode("utf-8"))
                refused = self._publish(root, env, mod)
                self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
                payload = self._publisher_refusal(self._last_report(refused),
                                                  reason="E_REBUILD_JOURNAL")
                self.assertIn("publication record", payload["detail"])
                self.assertEqual(payload["run_id"], identity)
                self.assertTrue(journal.is_file())
                self.assertEqual((parked / "old.txt").read_bytes(), b"old\n")
                # The declaration names how to repair this state, not the class
                # alone: the record is the only proof of ownership, so the repair
                # says to keep it and both generations while it is unresolved.
                document = json.loads(self._follow_refusal(root, env, payload).stdout)
                self.assertIn(publisher.JOURNAL_NAME, document["repair"])
                self.assertIn("ownership is unresolved", document["repair"])
        journal.unlink()
        healed = self._publish(root, env, mod)
        self.assertEqual(healed.returncode, 0, healed.stderr[-400:])
        self.assertEqual(self._mount_bytes(root), published)
        # No record names the parked tree any more, so the run keeps it.
        self.assertEqual((parked / "old.txt").read_bytes(), b"old\n")
        # The earlier, nonce-free shape is still readable rather than refused: its
        # tag is the identity alone. It cannot prove who owns an existing
        # directory, so recovery preserves that entry when the live mount attests.
        legacy = {key: value for key, value in valid.items() if key != "nonce"}
        legacy.update(tag=identity, staging=publisher.STAGING_PREFIX + identity,
                      retired=publisher.RETIRED_PREFIX + identity,
                      staged_checksums=".%s.%s.00000000.tmp"
                      % (Path(publisher.SUMS).name, identity))
        legacy_parked = root / "catalogue" / legacy["retired"]
        legacy_parked.mkdir()
        (legacy_parked / "old.txt").write_bytes(b"old\n")
        journal.write_bytes((json.dumps(legacy) + "\n").encode("utf-8"))
        adopted = self._publish(root, env, mod)
        self.assertEqual(adopted.returncode, 0, adopted.stderr[-400:])
        self.assertNotIn("REBUILD_FAIL", adopted.stderr)
        self.assertIn("without matching ownership evidence", adopted.stderr)
        self.assertEqual((legacy_parked / "old.txt").read_bytes(), b"old\n")
        self.assertFalse(journal.exists())
        self.assertEqual(self._mount_bytes(root), published)

    def test_publisher_refuses_missing_run_id_and_null_nonce(self):
        for field in ("run_id", "nonce"):
            with self.subTest(field=field):
                root, env = self._tree(self._base_files())
                self._install_publisher(root)
                publisher = self._load_publisher(root)
                first = self._publisher_command(root, env)
                self.assertEqual(first.returncode, 0, first.stderr)
                identity = self._router_identity(root, env)
                mount = root / publisher.MOUNT
                sums = root / publisher.SUMS
                journal = mount.parent / publisher.JOURNAL_NAME
                names = publisher.transaction_names(None)
                record = dict(names, schema=publisher.JOURNAL_SCHEMA, phase="open",
                              mount=publisher.MOUNT, run_id=None,
                              staged_checksums=".SHA256SUMS.noid.00000000.tmp")
                publisher.write_journal(mount, record)
                self.assertEqual(publisher.load_journal(mount), record)
                if field == "run_id":
                    del record[field]
                    expected = "run identity"
                else:
                    record[field] = None
                    expected = "run tag"
                publisher.write_journal(mount, record)
                original_record = journal.read_bytes()
                parked = mount.parent / record["retired"]
                shutil.copytree(mount, parked)
                parked_file = parked / "docs/0.jsonl"
                original_parked = parked_file.read_bytes()
                staged = sums.parent / record["staged_checksums"]
                staged.write_bytes(b"belongs to another writer\n")

                refused = self._publisher_command(root, env)
                self.assertEqual(refused.returncode, 1, refused.stderr)
                payload = self._publisher_refusal(refused, reason="E_REBUILD_JOURNAL")
                self.assertEqual(payload["run_id"], identity)
                self.assertIn(expected, payload["detail"])
                self.assertEqual(journal.read_bytes(), original_record)
                self.assertEqual(parked_file.read_bytes(), original_parked)
                self.assertEqual(staged.read_bytes(), b"belongs to another writer\n")
                explained = self._follow_refusal(root, env, payload)
                self.assertEqual(explained.returncode, 0, explained.stderr)
                decision = json.loads(explained.stdout)
                self.assertEqual(decision["run_id"], identity)
                if field == "run_id":
                    record[field] = None
                else:
                    del record[field]
                publisher.write_journal(mount, record)
                preserved = staged.with_suffix(".preserved")
                staged.rename(preserved)
                healed = self._follow_refusal(root, env,
                                             {"next_command": decision["resume_command"]})
                self.assertEqual(healed.returncode, 0, healed.stderr)
                self.assertFalse(journal.exists())
                self.assertEqual(parked_file.read_bytes(), original_parked)
                self.assertEqual(preserved.read_bytes(), b"belongs to another writer\n")
                self.assertEqual(self._router_identity(root, env), identity)

    def test_publisher_preserves_a_checksum_it_never_acquired(self):
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        first = self._publisher_command(root, env)
        self.assertEqual(first.returncode, 0, first.stderr)
        identity = self._router_identity(root, env)
        mount = root / publisher.MOUNT
        sums = root / publisher.SUMS
        journal = mount.parent / publisher.JOURNAL_NAME
        with publisher.publication_lock(root):
            record = publisher.open_transaction(mount, identity)
        original_record = journal.read_bytes()
        staged = sums.parent / record["staged_checksums"]
        staged.write_bytes(b"arrived after the journal\n")
        published = self._mount_bytes(root)

        refused = self._publisher_command(root, env)
        self.assertEqual(refused.returncode, 1, refused.stderr)
        payload = self._publisher_refusal(refused, reason="E_REBUILD_JOURNAL")
        self.assertEqual(payload["run_id"], identity)
        self.assertIn("ownership", payload["detail"])
        self.assertEqual(journal.read_bytes(), original_record)
        self.assertEqual(staged.read_bytes(), b"arrived after the journal\n")
        self.assertEqual(self._mount_bytes(root), published)
        explained = self._follow_refusal(root, env, payload)
        self.assertEqual(explained.returncode, 0, explained.stderr)
        decision = json.loads(explained.stdout)
        self.assertEqual(decision["run_id"], identity)
        preserved = staged.with_suffix(".preserved")
        staged.rename(preserved)
        settled = self._follow_refusal(root, env,
                                      {"next_command": decision["resume_command"]})
        self.assertEqual(settled.returncode, 0, settled.stderr)
        self.assertFalse(journal.exists())
        self.assertEqual(preserved.read_bytes(), b"arrived after the journal\n")
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(self._router_identity(root, env), identity)

    def test_publisher_recovers_only_the_checksum_entry_it_acquired(self):
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        first = self._publisher_command(root, env)
        self.assertEqual(first.returncode, 0, first.stderr)
        identity = self._router_identity(root, env)
        mount = root / publisher.MOUNT
        sums = root / publisher.SUMS
        journal = mount.parent / publisher.JOURNAL_NAME
        text = sums.read_text(encoding="utf-8")
        published = self._mount_bytes(root)
        for replaced in (False, True):
            with self.subTest(replaced=replaced):
                with publisher.publication_lock(root):
                    record = publisher.open_transaction(mount, identity)
                    record = publisher.stage_checksums(sums, text, record)
                    publisher.write_journal(mount, record)
                    staged = publisher.owned_staged_checksums(sums, record, required=True)
                original_record = journal.read_bytes()
                if replaced:
                    replacement = sums.parent / "replacement"
                    replacement.write_text(text, encoding="utf-8")
                    replacement.replace(staged)
                    refused = self._publisher_command(root, env)
                    self.assertEqual(refused.returncode, 1, refused.stderr)
                    payload = self._publisher_refusal(refused, reason="E_REBUILD_JOURNAL")
                    self.assertEqual(payload["run_id"], identity)
                    self.assertEqual(journal.read_bytes(), original_record)
                    self.assertEqual(staged.read_text(encoding="utf-8"), text)
                    self.assertEqual(self._mount_bytes(root), published)
                    explained = self._follow_refusal(root, env, payload)
                    self.assertEqual(explained.returncode, 0, explained.stderr)
                    decision = json.loads(explained.stdout)
                    self.assertEqual(decision["run_id"], identity)
                    self.assertIn("catalogue/", decision["repair"])
                    self.assertIn("router/index/", decision["repair"])
                    preserved = staged.with_suffix(".preserved")
                    staged.rename(preserved)
                    self.assertEqual(preserved.read_text(encoding="utf-8"), text)
                    settled = self._follow_refusal(root, env,
                                                  {"next_command": decision["resume_command"]})
                else:
                    settled = self._publisher_command(root, env)
                self.assertEqual(settled.returncode, 0, settled.stderr)
                self.assertFalse(journal.exists())
                self.assertFalse(staged.exists())
                self.assertEqual(self._mount_bytes(root), published)
                self.assertEqual(self._router_identity(root, env), identity)

    def test_a_failed_flush_refuses_instead_of_attesting_unflushed_bytes(self):
        # A file the flush cannot reach used to be skipped, which attests bytes
        # nobody proved reached the disk. A link in the staged tree is the one
        # case the walk cannot follow, and it must reach the caller that refuses.
        root, _env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        built = root / "built"
        built.mkdir()
        (built / "ok.txt").write_bytes(b"ok\n")
        (built / "link.txt").symlink_to("ok.txt")
        with self.assertRaises(OSError):
            publisher.sync_tree(built)
        (built / "link.txt").unlink()
        self.assertIsNone(publisher.sync_tree(built))
        self.assertIsNone(publisher.sync_directory(built, required=True))

    def test_a_refused_flush_leaves_the_published_attestation_in_place(self):
        # The end-to-end arm: the flush of the staged mount fails, so no rename
        # may happen. The published checksums and the live mount both stay on the
        # generation they described, the staged names are dropped, and the same
        # command settles the tree once the device accepts bytes again.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        attested = sums.read_bytes()
        published = self._mount_bytes(root)
        real_fsync = os.fsync

        def refuse_the_staged_mount(descriptor):
            target = os.readlink("/proc/self/fd/%d" % descriptor)
            if "/catalogue/.router.staging." in target:
                raise OSError(errno.EIO, "injected flush failure")
            return real_fsync(descriptor)

        buffer = io.StringIO()
        with mock.patch.dict(os.environ, self._fixture_env(root, env)):
            with mock.patch.object(publisher.os, "fsync",
                                   side_effect=refuse_the_staged_mount):
                with contextlib.redirect_stderr(buffer):
                    with self.assertRaises(SystemExit) as refused:
                        publisher.main([])
        self.assertEqual(refused.exception.code, 1)
        lines = buffer.getvalue().splitlines()
        self.assertTrue(lines[-2].startswith("REBUILD_FAIL "), buffer.getvalue())
        self.assertIn("could not be flushed", lines[-2])
        payload = json.loads(lines[-1])
        self.assertEqual(payload["reason"], "E_REBUILD_PUBLISH")
        self.assertIsNone(payload["retry_after"])
        self.assertEqual(sums.read_bytes(), attested)
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(list((root / "catalogue").glob(".router.*")), [])
        self.assertEqual(list(sums.parent.glob("." + sums.name + ".*")), [])
        healed = self._publish(root, env, mod)
        self.assertEqual(healed.returncode, 0, healed.stderr[-400:])
        self.assertEqual(sums.read_bytes(), attested)
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_an_unconfirmed_checksum_flush_keeps_both_generations_and_the_record(self):
        # The rename is visible and the directory flush fails, so the entry naming
        # which generation the tree publishes could still be taken back by a
        # crash. Neither generation may be discarded on it: the parked one and the
        # record stay, and the next locked run confirms the flush itself before it
        # drops anything.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        attested = sums.read_bytes()
        published = self._mount_bytes(root)
        journal = root / "catalogue" / publisher.JOURNAL_NAME
        real_fsync = os.fsync
        refused = []

        def refuse_the_checksum_directory(descriptor):
            target = os.readlink("/proc/self/fd/%d" % descriptor)
            if (target.endswith("/" + publisher.LOCK_DIR) and not refused
                    and json.loads(journal.read_bytes())["phase"] == "renamed"):
                refused.append(target)
                raise OSError(errno.EIO, "injected flush failure")
            return real_fsync(descriptor)

        buffer = io.StringIO()
        with mock.patch.dict(os.environ, self._fixture_env(root, env)):
            with mock.patch.object(publisher.os, "fsync",
                                   side_effect=refuse_the_checksum_directory):
                with contextlib.redirect_stderr(buffer):
                    # The boundary the entry point runs, not a copy of its clause:
                    # an unexpected step failure becomes this tool's own refusal.
                    with self.assertRaises(SystemExit) as stopped:
                        publisher.boundary([])
        self.assertEqual(stopped.exception.code, 1)
        lines = buffer.getvalue().splitlines()
        self.assertTrue(lines[-2].startswith("REBUILD_FAIL "), buffer.getvalue())
        self.assertIn("directory flush could not be confirmed: EIO", lines[-2])
        self.assertNotIn("injected flush failure", buffer.getvalue())
        payload = json.loads(lines[-1])
        self.assertEqual(payload["reason"], "E_REBUILD_PUBLISH")
        self.assertEqual(payload["state"], "unconfirmed")
        self.assertEqual(payload["next_command"], publisher.EXPLAIN_COMMAND
                         % "E_REBUILD_PUBLISH")
        self.assertEqual(len(refused), 1)
        # Nothing was settled on the unconfirmed entry: the parked generation is
        # still there and so is the record that owns it.
        parked = sorted((root / "catalogue").glob(publisher.RETIRED_PREFIX + "*"))
        self.assertEqual(len(parked), 1, parked)
        self.assertTrue(journal.is_file())
        self.assertEqual(sorted(p.name for p in parked[0].rglob("*") if p.is_file()),
                         sorted(Path(rel).name for rel in published))
        self.assertEqual(self._mount_bytes(root), published)
        # The distinction the recovery rests on: evidence that cannot answer is
        # not a verdict, and a tree the evidence does not describe is.
        mount = root / "catalogue/router"
        self.assertTrue(publisher.attested(root, mount))
        self.assertIsNone(publisher.attested(root, mount, "router/index/absent"))
        # The record still says `renamed`, so a second locked run has to confirm
        # that flush itself before it settles anything. The obstruction is still
        # there, and the run refuses on it while keeping the record and both
        # generations: dropping the parked tree on an unconfirmed entry is the
        # state this phase exists to prevent.
        refused.clear()

        def always_refuse_the_checksum_directory(descriptor):
            target = os.readlink("/proc/self/fd/%d" % descriptor)
            if target.endswith("/" + publisher.LOCK_DIR):
                refused.append(target)
                raise OSError(errno.EIO, "injected flush failure")
            return real_fsync(descriptor)

        buffer = io.StringIO()
        with mock.patch.dict(os.environ, self._fixture_env(root, env)):
            with mock.patch.object(publisher.os, "fsync",
                                   side_effect=always_refuse_the_checksum_directory):
                with contextlib.redirect_stderr(buffer):
                    with self.assertRaises(SystemExit) as stopped:
                        publisher.boundary([])
        self.assertEqual(stopped.exception.code, 1)
        lines = buffer.getvalue().splitlines()
        self.assertTrue(lines[-2].startswith("REBUILD_FAIL "), buffer.getvalue())
        self.assertIn("cannot be flushed", lines[-2])
        resumed = json.loads(lines[-1])
        self.assertEqual(resumed["reason"], "E_REBUILD_JOURNAL")
        self.assertEqual(resumed["state"], "durability")
        self.assertEqual(resumed["next_command"],
                         publisher.EXPLAIN_COMMAND % "E_REBUILD_JOURNAL")
        self.assertEqual(len(refused), 1)
        self.assertTrue(journal.is_file())
        self.assertEqual(len(sorted((root / "catalogue").glob(
            publisher.RETIRED_PREFIX + "*"))), 1)
        self.assertEqual(self._mount_bytes(root), published)
        # The resume confirms the flush, drops the superseded generation and
        # closes the record, then republishes the same bytes.
        explained = self._follow_refusal(root, env, resumed)
        self.assertEqual(explained.returncode, 0, explained.stderr)
        decision = json.loads(explained.stdout)
        self.assertEqual(decision["run_id"], resumed["run_id"])
        self.assertIn("backing router/index/", decision["repair"])
        self.assertIn("confirm the flush", decision["repair"])
        repair = decision["states"][resumed["state"]]
        self.assertEqual(repair["retry_after"], resumed["retry_after"])
        healed = self._follow_refusal(root, env, {"next_command": repair["resume_command"]})
        self.assertEqual(healed.returncode, 0, healed.stderr[-400:])
        self.assertIn("dropped the parked generation", healed.stderr)
        self.assertFalse(journal.exists())
        self.assertEqual(sums.read_bytes(), attested)
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(list((root / "catalogue").glob(".router.*")), [])
        self.assertEqual(self._router_identity(root, env), resumed["run_id"])
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)

    def test_publisher_judges_the_staged_file_and_the_published_mode(self):
        # Both branches of each guard: a staged file the check cannot read or
        # cannot parse back is refused before the swap, and the mode is carried
        # only when it is readable, parseable and carries no privilege bit.
        root, _env = self._tree({"a.md": "x\n"})
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        sums = root / "router/index/SHA256SUMS"
        text = hashlib.sha256(b"x").hexdigest() + "  a.md\n"
        sums.parent.mkdir(parents=True, exist_ok=True)
        staged = sums.parent / ".staged"
        staged.write_text(text, encoding="utf-8")
        staged.chmod(0o000)
        with self.assertRaises(SystemExit) as unreadable:
            publisher.verify_staged(staged, text)
        self.assertIn("not readable", str(unreadable.exception))
        staged.chmod(0o644)
        staged.write_text(text.replace("a.md", "b.md"), encoding="utf-8")
        with self.assertRaises(SystemExit) as unparseable:
            publisher.verify_staged(staged, text)
        self.assertIn("does not read back", str(unparseable.exception))
        staged.write_text(text, encoding="utf-8")
        self.assertIsNone(publisher.verify_staged(staged, text))
        self.assertEqual(publisher.published_mode(sums), 0o644)
        sums.write_text(text, encoding="utf-8")
        sums.chmod(0o640)
        self.assertEqual(publisher.published_mode(sums), 0o640)
        sums.chmod(0o4640)
        self.assertEqual(publisher.published_mode(sums), 0o640)
        # Readable mode, unreadable bytes: the second arm of the guard, which
        # keeps a mode no reader of the bytes could use.
        sums.write_bytes(b"\xff\xfe not utf-8\n")
        sums.chmod(0o640)
        self.assertEqual(publisher.published_mode(sums), 0o644)
        sums.chmod(0o000)
        self.assertEqual(publisher.published_mode(sums), 0o644)

    def test_publisher_refuses_a_staged_file_it_could_not_read_back(self):
        # The staging write is forced to a write-only mode, the one state a
        # privileged writer can reach and every other reader cannot: the guard
        # has to refuse before the mount moves, and the staged name is cleaned.
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        published = self._mount_bytes(root)
        sums = root / "router/index/SHA256SUMS"
        real_fchmod = os.fchmod

        def write_only(handle, mode):
            return real_fchmod(handle, 0o200)

        buffer = io.StringIO()
        with mock.patch.dict(os.environ, self._fixture_env(root, env)):
            with mock.patch.object(publisher.os, "fchmod", side_effect=write_only):
                with contextlib.redirect_stderr(buffer):
                    with self.assertRaises(SystemExit) as refused:
                        publisher.main([])
        self.assertEqual(refused.exception.code, 1)
        self.assertIn("not readable", str(refused.exception))
        self.assertNotIn("Traceback", buffer.getvalue())
        payload = json.loads(buffer.getvalue().splitlines()[-1])
        self.assertEqual(payload["reason"], "E_REBUILD_PUBLISH")
        self.assertIsNone(payload["retry_after"])
        self.assertEqual(self._mount_bytes(root), published)
        self.assertEqual(list(sums.parent.glob("." + sums.name + ".*.tmp")), [])

    def test_read_bounded_stops_at_its_limit_on_a_file_that_reports_no_size(self):
        # A procfs file reports st_size 0 while yielding bytes, which is the one
        # case the fstat guard cannot refuse: the read loop's own cap must.
        source = Path("/proc/self/cmdline")
        if not source.exists():
            self.skipTest("no procfs file that reports zero size")
        root, _env = self._tree({"a.md": "x\n"})
        self._install_publisher(root)
        publisher = self._load_publisher(root)
        self.assertIsNone(publisher.read_bounded(source, 1))

    def test_publisher_refuses_a_fifo_pin_instead_of_blocking(self):
        # A published pin names a file the publisher has to hash, and a plain read
        # waits for a writer that may never come. The reader refuses it through the
        # descriptor it opened, and the publisher refuses the same path end to end.
        files = self._base_files()
        files["pins/fifo.md"] = "# F\n"
        root, env = self._tree(files)
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        first = self._follow_refusal(root, env, {"next_command": mod.PUBLISH_COMMAND})
        self.assertEqual(first.returncode, 0, first.stderr)
        sums = root / "router/index/SHA256SUMS"
        pinned = root / "pins/fifo.md"
        digest = hashlib.sha256(pinned.read_bytes()).hexdigest()
        recorded = sums.read_text(encoding="utf-8") + digest + "  pins/fifo.md\n"
        pinned.unlink()
        os.mkfifo(pinned)
        self.addCleanup(lambda: pinned.is_fifo() and pinned.unlink())
        sums.write_text(recorded, encoding="utf-8")
        (root / "bin" / "head-sums").write_text(recorded, encoding="utf-8")
        # The reader is where a blocking open would happen, so it is read here in
        # its own process: a regression hangs a subprocess instead of the suite.
        probe = ("import importlib.util\n"
                 "spec = importlib.util.spec_from_file_location('p', 'tools/rebuild_monorepo_indexes.py')\n"
                 "module = importlib.util.module_from_spec(spec)\n"
                 "spec.loader.exec_module(module)\n"
                 "module.file_sha256('pins/fifo.md')\n")
        hashed = subprocess.run([sys.executable, "-c", probe], cwd=root, text=True,
                                capture_output=True, timeout=30,
                                env=self._fixture_env(root, env))
        self.assertNotEqual(hashed.returncode, 0)
        self.assertIn("not a regular file", hashed.stderr)
        refused = subprocess.run(shlex.split(mod.PUBLISH_COMMAND), cwd=root, text=True,
                                 capture_output=True, timeout=30,
                                 env=self._fixture_env(root, env))
        self.assertEqual(refused.returncode, 1, refused.stderr[-400:])
        self.assertIn("REBUILD_FAIL", refused.stderr)
        self.assertIn("pins/fifo.md", refused.stderr)
        self.assertNotIn("Traceback", refused.stderr)

    def test_check_and_explain_are_mutually_exclusive(self):
        root, env = self._tree(self._base_files())
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        explain = ("--explain", "E_STALE_INDEX")
        self.assertEqual(self._run_cli(root, *explain, extra_env=env).returncode, 0)
        for args in (("--check", *explain), (*explain, "--check")):
            with self.subTest(args=args):
                result = self._run_cli(root, *args, extra_env=env)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                refusal = self._refusal(result)
                self.assertEqual(refusal["reason"], "E_ROUTER_USAGE")
                explained = self._follow_refusal(root, env, refusal)
                self.assertEqual(explained.returncode, 0, explained.stderr)
                self.assertEqual(json.loads(explained.stdout)["reason"], "E_ROUTER_USAGE")

    def test_refusal_boundary_is_typed_for_every_family(self):
        # Stale compiler output: the follow-up is the build that rewrites it.
        root, env = self._tree(self._base_files())
        stale = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(stale.returncode, 1)
        self.assertEqual(self._refusal(stale)["reason"], "E_STALE_INDEX")
        # Broken document link: build first so the node bytes agree, then check.
        doc_root, doc_env = self._tree(self._doc_files(self._passing_index() + "\n[gone](nope.md)\n"))
        self.assertEqual(self._run_cli(doc_root, extra_env=doc_env).returncode, 0)
        broken = self._run_cli(doc_root, "--check", extra_env=doc_env)
        self.assertEqual(broken.returncode, 1)
        self.assertEqual(self._refusal(broken)["reason"], "E_BROKEN_DOC_LINK")
        # Missing pinned kit input: never substituted by a fallback.
        kit_root, kit_env = self._tree(self._base_files(), drop=("schema",))
        missing = self._run_cli(kit_root, extra_env=kit_env)
        self.assertEqual(missing.returncode, 1)
        self.assertEqual(self._refusal(missing)["reason"], "E_KIT_INPUT")
        # Usage refusal stays rc=2 and still carries the typed body.
        usage = self._run_cli(root, "--bogus", extra_env=env)
        self.assertEqual(usage.returncode, 2)
        self.assertEqual(self._refusal(usage)["reason"], "E_ROUTER_USAGE")

    def test_refusal_next_command_settles_the_same_run_id(self):
        root, env = self._tree(self._base_files())
        refused = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(refused.returncode, 1)
        payload = self._refusal(refused)
        self.assertEqual(payload["reason"], "E_STALE_INDEX")
        mod = self._load_mod(root)
        manifest = sorted(e for e in (root / "bin" / "manifest.bin").read_bytes()
                          .decode("utf-8").split("\0") if e)
        self.assertEqual(payload["run_id"], mod.run_id(manifest))
        # Executing the emitted command repairs the same run and does not loop.
        follow = shlex.split(payload["next_command"])
        self.assertEqual(len(follow), 3)
        repaired = subprocess.run(follow, cwd=root, text=True, capture_output=True,
                                  timeout=120, env=self._fixture_env(root, env))
        self.assertEqual(repaired.returncode, 0, repaired.stderr)
        settled = self._run_cli(root, "--check", extra_env=env)
        self.assertEqual(settled.returncode, 0, settled.stderr)
        self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
        # The run identity is the routed universe, so the repair leaves it unchanged.
        self.assertEqual(mod.run_id(manifest), payload["run_id"])
        (root / "c.md").write_text("# C\n")
        self._set_manifest(root, manifest + ["c.md"])
        grown = sorted(e for e in (root / "bin" / "manifest.bin").read_bytes()
                       .decode("utf-8").split("\0") if e)
        self.assertNotEqual(mod.run_id(grown), payload["run_id"])

    def test_every_refusal_message_has_one_declared_reason(self):
        mod = self._load_mod(self._tree({"a.md": "x\n"})[0])
        tree = ast.parse(SCRIPT_SRC.read_text(encoding="utf-8"))
        checked = 0
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
                continue
            text = node.value
            if not text.startswith(("Router error:", "Stale or incomplete router:")):
                continue
            checked += 1
            reason = mod.refusal_reason(text)
            own = next(group for name, group, _m, _r in mod.REFUSALS if name == reason)
            # A message must hit a marker of the class it returns, not merely fall
            # through to a default; a dynamic template may only be a strict prefix.
            strict_prefix = text != text.strip() and any(m.startswith(text) for m in own)
            self.assertTrue(strict_prefix or any(text.startswith(m) for m in own), (reason, text))
        self.assertGreater(checked, 90)
        declared = [reason for reason, _g, _m, _r in mod.REFUSALS]
        self.assertEqual(len(declared), len(set(declared)))
        for reason in declared:
            document = mod.reason_document(reason)
            self.assertEqual(document["schema"], "ctx.router-reason.v1")
            self.assertEqual(document["reason"], reason)
            self.assertTrue(document["repair"])
            self.assertEqual(document["next_command"], mod.next_command(reason))

    def test_every_emitted_next_command_terminates(self):
        root, env = self._tree(self._base_files())
        self._install_publisher(root)
        mod = self._load_mod(root)
        self.assertEqual(self._run_cli(root, extra_env=env).returncode, 0)
        # The declared repairable set, so dropping a class's repair fails here.
        self.assertEqual(sorted(mod.REPAIR_COMMANDS),
                         ["E_OUTPUT_UNWRITABLE", "E_STALE_INDEX", "E_STALE_MOUNT"])
        for reason, _markers, _meaning, _repair in mod.REFUSALS:
            with self.subTest(reason=reason):
                command = mod.next_command(reason)
                argv = shlex.split(command)
                if argv[-2] == "--explain":
                    result = self._run_cli(root, argv[-2], argv[-1], extra_env=env)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout)["reason"], reason)
                else:
                    # The repair command settles and does not recur. The publisher
                    # is executed like any other, so a handoff that cannot repair
                    # the tree it is handed fails here instead of looping.
                    self.assertIn(reason, ("E_STALE_INDEX", "E_STALE_MOUNT",
                                           "E_OUTPUT_UNWRITABLE"))
                    repaired = subprocess.run(argv, cwd=root, text=True, timeout=180,
                                              capture_output=True,
                                              env=self._fixture_env(root, env))
                    self.assertEqual(repaired.returncode, 0, repaired.stderr)
                    self.assertIn("METAVIEWER_ROUTER_COVERAGE 100%", repaired.stdout)
                    self.assertNotIn("ctx.router-refusal.v1", repaired.stderr)
                    self.assertEqual(self._run_cli(root, "--check", extra_env=env).returncode, 0)
                    # The same class still documents the command it hands off to.
                    explained = self._explain(root, env, reason)
                    self.assertEqual(explained.returncode, 0, explained.stderr)
                    self.assertEqual(json.loads(explained.stdout)["next_command"], command)

    def test_unexpected_failure_is_refused_without_a_traceback(self):
        root, _env = self._tree(self._base_files())
        mod = self._load_mod(root)
        buffer = io.StringIO()
        with mock.patch.object(mod, "tracked_paths", side_effect=RuntimeError("fixture fault")):
            with contextlib.redirect_stderr(buffer):
                code = mod.main([])
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", buffer.getvalue())
        payload = json.loads(buffer.getvalue().splitlines()[-1])
        self.assertEqual(payload["reason"], "E_ROUTER_INTERNAL")
        self.assertIn("RuntimeError", payload["detail"])
        self.assertIsNone(payload["run_id"])
        self.assertEqual(payload["next_command"],
                         "python3 -B tools/router_index.py --explain E_ROUTER_INTERNAL")

    def test_product_source_ranked_above_tests_and_symbol_extraction(self):
        files = {
            "core/src/admission/mod.rs": (
                "//! Capsule admission control and lifecycle state machine.\n"
                "pub struct AdmissionGate {}\n"
                "pub fn evaluate_admission_control() {}\n"
                "#[cfg(test)]\n"
                "mod tests {\n"
                "    fn helper_only_in_cfg_test() {}\n"
                "}\n"
            ),
            "daemon-adapter/internal/capsule/liveness_test.go": (
                "package capsule\nfunc TestAdmissionControlGo() {}\n"
            ),
            "ui/test/admission_control.test.js": (
                "export function testAdmissionControlUi() {}\n"
            ),
            "tests/e2e/ac04_control.test.js": (
                "// e2e control test\n"
            ),
        }
        for idx in range(10):
            files["tests/test_admission_control_%02d.py" % idx] = (
                '"""Admission control test %02d."""\n'
                "def test_admission_control_%02d():\n"
                "    pass\n" % (idx, idx)
            )
        root, _env = self._tree(files)
        mod = self._load_mod(root)
        schema = json.loads(
            (root / "router/kit/standards/schemas/ctx.node.v2.schema.json").read_text()
        )
        validate = self._load_validate(root)
        sources = sorted(
            p for p in (root / "bin" / "manifest.bin").read_bytes().decode("utf-8").split("\0")
            if p and not mod._is_generated(p)
        )
        ids = mod._derive_ids(sources, "metaviewer")
        material = mod.compile_material(
            root, sources, corpus="metaviewer", ids=ids, schema=schema, validate=validate
        )
        rows_by_path = {}
        for line in material.nodes_jsonl.decode("utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                rel = row["purpose"][len("Routed repository file "):]
                rows_by_path[rel] = row

        # Symbol extraction: tools/router_index.py symbols are indexed; cfg(test) symbols are not.
        router_search = rows_by_path["tools/router_index.py"]["search"]
        router_terms = " ".join(
            router_search.get("triggers", [])
            + router_search.get("keywords", [])
            + router_search.get("tasks", [])
            + router_search.get("questions", [])
        )
        self.assertIn("check_mount_freshness", router_terms)
        self.assertIn("compile_material", router_terms)

        adm_search = rows_by_path["core/src/admission/mod.rs"]["search"]
        adm_terms = " ".join(
            adm_search.get("triggers", [])
            + adm_search.get("keywords", [])
            + adm_search.get("tasks", [])
            + adm_search.get("questions", [])
        )
        self.assertIn("admission", adm_terms)
        self.assertIn("control", adm_terms)
        self.assertIn("evaluate_admission_control", adm_terms)
        self.assertNotIn("helper_only_in_cfg_test", adm_terms)

        # Test paths are demoted and carry exclusions for non-test path concepts.
        for test_rel in (
            "tests/test_admission_control_00.py",
            "daemon-adapter/internal/capsule/liveness_test.go",
            "ui/test/admission_control.test.js",
        ):
            self.assertTrue(mod._is_test_path(test_rel), test_rel)
            t_search = rows_by_path[test_rel]["search"]
            self.assertNotIn("admission", t_search["triggers"])
            exclusions = t_search.get("exclusions")
            self.assertTrue(exclusions, test_rel)
            self.assertEqual(len(set(exclusions)), len(exclusions), test_rel)
            self.assertLessEqual(len(exclusions), 12, test_rel)

    def test_test_path_exclusions_deduplicated_and_bounded(self):
        root, _env = self._tree(self._base_files())
        mod = self._load_mod(root)

        # EVCI-03: test-path exclusions are deduplicated and capped at 12.
        gate_search = mod._build_search(
            "tests/ci/test_gate.py", "test_gate.py", "test_gate", "test_gate", "py",
            b"def test_gate():\n    pass\n",
        )
        exclusions = gate_search.get("exclusions", [])
        self.assertTrue(exclusions)
        self.assertEqual(len(set(exclusions)), len(exclusions))
        self.assertIn("ci", exclusions)
        self.assertIn("gate", exclusions)
        self.assertNotIn("test", exclusions)

        long_rel = "tests/alpha_beta_gamma_delta_epsilon_zeta_eta_theta_iota_kappa_lambda_mu_nu_xi_test.py"
        long_search = mod._build_search(
            long_rel,
            long_rel.rsplit("/", 1)[-1],
            long_rel.rsplit("/", 1)[-1][:-3],
            "long_test",
            "py",
            b"def test_long():\n    pass\n",
        )
        long_excl = long_search.get("exclusions", [])
        self.assertEqual(len(long_excl), 12)
        self.assertEqual(len(set(long_excl)), 12)
        # Negative control: non-test paths do not emit test exclusions.
        repo_root = SCRIPT_SRC.parent.parent
        prod_search = mod._build_search(
            "tools/router_index.py", "router_index.py", "router_index", "router_index", "py",
            (repo_root / "tools/router_index.py").read_bytes(),
        )
        self.assertNotIn("exclusions", prod_search)

    def test_rust_cfg_test_stripping_preserves_production_symbols(self):
        root, _env = self._tree(self._base_files())
        mod = self._load_mod(root)
        repo_root = SCRIPT_SRC.parent.parent

        # EVCI-05: comments/strings mentioning #[cfg(test)] and inline #[cfg(test)]
        # items do not truncate symbol extraction for subsequent production items.
        comment_and_str_rs = (
            b"//! Note: #[cfg(test)] is used for unit tests\n"
            b"/* Block comment mentioning #[cfg(test)] mod tests {} */\n"
            b"const DOC_HINT: &str = \"#[cfg(test)]\";\n"
            b"const RAW_HINT: &str = r#\"#[cfg(test)] mod fake {}\"#;\n"
            b"#[cfg(test)]\n"
            b"use std::sync::atomic::{AtomicU64, Ordering};\n"
            b"#[cfg(test)]\n"
            b"fn test_only_inline_helper() {}\n"
            b"pub struct AuthorityCore {}\n"
            b"pub fn production_entry() {}\n"
            b"#[cfg(test)]\n"
            b"mod tests {\n"
            b"    fn helper_only_in_cfg_test() {}\n"
            b"}\n"
        )
        syms, doc_tokens = mod._extract_symbols_and_docs("src/lib.rs", "rs", comment_and_str_rs)
        self.assertIn("AuthorityCore", syms)
        self.assertIn("production_entry", syms)
        self.assertIn("DOC_HINT", syms)
        self.assertIn("RAW_HINT", syms)
        self.assertIn("unit", doc_tokens)
        # Negative control: symbols inside #[cfg(test)] items/blocks are excluded.
        self.assertNotIn("test_only_inline_helper", syms)
        self.assertNotIn("helper_only_in_cfg_test", syms)

        # Real repository production files with early #[cfg(test)] items yield their symbols.
        export_syms, _ = mod._extract_symbols_and_docs(
            "core/src/record/capture/export.rs",
            "rs",
            (repo_root / "core/src/record/capture/export.rs").read_bytes(),
        )
        self.assertIn("ExportPlan", export_syms)
        self.assertIn("Publication", export_syms)
        self.assertIn("export_plan", export_syms)
        self.assertNotIn("publish", export_syms)

        verify_syms, _ = mod._extract_symbols_and_docs(
            "core/src/verify/mod.rs",
            "rs",
            (repo_root / "core/src/verify/mod.rs").read_bytes(),
        )
        self.assertIn("MAX_RGB_BYTES", verify_syms)
        self.assertIn("ElementWitness", verify_syms)
        self.assertIn("verify_receipt", verify_syms)

        control_syms, _ = mod._extract_symbols_and_docs(
            "core/src/control/mod.rs",
            "rs",
            (repo_root / "core/src/control/mod.rs").read_bytes(),
        )
        self.assertIn("publish_frame", control_syms)

    def test_strip_cfg_test_where_brace_does_not_leak(self):
        root, _env = self._tree(self._base_files())
        mod = self._load_mod(root)
        where_and_const_rs = (
            b"#[cfg(test)]\n"
            b"const TEST_CONST_GENERIC: MyType<{ 1 }> = MyType::new();\n"
            b"#[cfg(test)]\n"
            b"fn helper() where MyType<{ 1 }>: Sized {\n"
            b"    fn leaked_test_symbol() {}\n"
            b"}\n"
            b"#[cfg(test)]\n"
            b"const fn const_test_helper() -> u32 {\n"
            b"    let _x = 1;\n"
            b"    fn leaked_const_fn_symbol() {}\n"
            b"    0\n"
            b"}\n"
            b"pub fn real_prod_symbol() {}\n"
        )
        stripped = mod._strip_rust_cfg_test(where_and_const_rs.decode("utf-8"))
        self.assertNotIn("leaked_test_symbol", stripped)
        self.assertNotIn("leaked_const_fn_symbol", stripped)
        self.assertNotIn(">: Sized", stripped)
        syms, _ = mod._extract_symbols_and_docs("src/lib.rs", "rs", where_and_const_rs)
        self.assertNotIn("leaked_test_symbol", syms)
        self.assertNotIn("leaked_const_fn_symbol", syms)
        self.assertNotIn("TEST_CONST_GENERIC", syms)
        self.assertIn("real_prod_symbol", syms)


if __name__ == "__main__":
    unittest.main()
