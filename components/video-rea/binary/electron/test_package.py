# SPDX-License-Identifier: AGPL-3.0-only
"""Owned synthetic ASAR inputs and independent raw-byte fixture expectations."""

import base64
import copy
import json
import os
import struct
import tempfile
import tracemalloc
import unittest
from hashlib import file_digest, sha256
from pathlib import Path
from unittest.mock import patch

from . import (
    PackageRefusal, SourceMapPin, encode_package_receipt, inspect_package, verify_package_receipt, static_js,
)
from .sbom_headers import license_clause

MAIN = b"""const { BrowserWindow, ipcMain } = require('electron');
const path = require('node:path');
require('./glue');
const window = new BrowserWindow({
  webPreferences: {preload: path.join(__dirname, 'preload.js'), contextIsolation: true}
});
window.loadFile('ui/index.html');
ipcMain.handle('workflow:open', handler);
ipcMain.on(computed(), handler);
require('./not-selected.js');
"""
PRELOAD = b"""contextBridge.exposeInMainWorld('ownedAPI', {
  open: () => ipcRenderer.invoke('workflow:open')
});
"""
RENDERER = (
    "/* Fixture UI \U0001f680 */ import { panel } from './panel.mjs';\n"
    "// ipcRenderer.send('comment:decoy');\n"
    "const text = \"ipcMain.handle('string:decoy')\";\n"
    "const fake = \"//# sourceMappingURL=decoy.js.map\";\n"
    "import(variable);\n"
).encode("utf-8")
HTML = '<!doctype html>\n<p>Fixture \u00e9</p><script type="module" src="./renderer.mjs"></script>'.encode()
SCOPE = (
    "package.json", "main.js", "glue.js", "preload.js", "ui/index.html",
    "ui/renderer.mjs", "ui/panel.mjs",
)
SBOM_SCOPE = SCOPE + (
    "ui/package.json", "sdk/bridge.js", "backend/package-lock.json", "package-lock.json",
    "sdk/npm-shrinkwrap.json",
)
UI_BANNER = b"/*! fixture-ui v1.2.4 | MIT */"
SDK_LICENSE = b"/** @license @fixture/sdk | MIT */"
OPAQUE_MEMBER = "opaque/payload.asset"
# Chain d gate: default v1 inspection must reproduce these package and receipt digests at every commit.
LV_ELECTRON_STATIC = (
    "b67c4c740c969ae226ac4450e02639b5362114cadbfcb430a506e141363affc8",
    "c639c85dccd3bb4574949dbb5a41729ba3f7584d73d10c45a34a24d993d6a81a",
)
FIXTURE_EXAMPLE = (
    Path(__file__).resolve().parents[2] / "factory/re_factory/live_observe/fixture_example/code",
    "da3dfa960dfc114a52de439afed0e76c55d0c5b7278148ce68972344bed60b86",
    "f9273b42913f9b87b95c002d13f12f7abe0942f3a134a1a666222c1ac344e06b",
)
SDK_MEMBER, SDK_SOURCE = "sdk/bridge.js", b"export const sdk = true;\n"
SCOPED_LICENSE = b"/** @license @fixture/sdk */"
HELPER_LICENSE = b"/** @license fixture-sdk-helper v2.0.0 | MIT */"
MPL_NOTICE = b"/** @license MPL v2.0.0 | Copyright Example Authors */"
MIT_BANNER = b"/*! MIT | Copyright Example Authors */"
# One pipe clause replaces CLAUSE in the untagged banner and the @license header of fixture-ui 1.2.4.
CLAUSE_HEADERS = (b"/*! fixture-ui v1.2.4 | %s */", b"/** @license fixture-ui v1.2.4 | %s */")


def sha(data):
    return sha256(data).hexdigest()


def pickle_archive(header, body):
    json_header = header if isinstance(header, bytes) else json.dumps(header).encode()
    payload = struct.pack("<I", len(json_header)) + json_header + bytes(-len(json_header) % 4)
    pickle = struct.pack("<I", len(payload)) + payload
    return struct.pack("<II", 4, len(pickle)) + pickle + body


def fixture_files():
    return {
        "package.json": '{"extra":{"main":"decoy.js"},"name":"synth-\u00e9","main":"main.js"}'.encode(),
        "main.js": MAIN,
        "glue.js": b"const fixture = true;\n",
        "preload.js": PRELOAD,
        "ui/index.html": HTML,
        "ui/renderer.mjs": RENDERER,
        "ui/panel.mjs": b"export const panel = true;\n",
        "native.node": b"\x7fELF\nsynthetic native placeholder\n",
        "not-selected.js": b"ipcMain.on('out:scope', handler);\n",
        "empty.asset": b"",
    }


def size_index(sizes):
    header = {}
    offset = 0
    for name, length in sizes.items():
        *directories, leaf = name.split("/")
        directory = header
        for parent in directories:
            directory = directory.setdefault(parent, {"files": {}})["files"]
        directory[leaf] = {"size": length, "offset": str(offset)}
        offset += length
    return {"files": header}


def pack(files, *, trailing=b""):
    return pickle_archive(size_index({name: len(data) for name, data in files.items()}),
                          b"".join(files.values()) + trailing)


class PackageTests(unittest.TestCase):

    def setUp(self):
        # An explicit writable TMPDIR holds the scratch, as under a protected mount. Otherwise the
        # scratch stays beside this module.
        here = Path(__file__).resolve().parent
        try:
            scratch = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR") or here)
        except OSError:
            scratch = tempfile.TemporaryDirectory(dir=here)
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.archive = self.root / "owned.asar"
        self.files = fixture_files()
        self.raw = pack(self.files, trailing=b"owned opaque unindexed bytes")
        self.archive.write_bytes(self.raw)
        self.pin = sha(self.raw)

    def replace(self, raw):
        self.archive.write_bytes(raw)
        self.pin = sha(raw)

    def disk_pin(self):
        with self.archive.open("rb") as stream:
            return file_digest(stream, "sha256").hexdigest()

    def streamed_fixture(self, package_size):
        self.files.update({
            "package.json": b'{"name":"fixture-host","role":"backend","main":"main.js"}',
            "ui/package.json": '{"description":"métadonnée","name":"fixture-ui","version":"1.2.3"}'.encode(),
            "ui/renderer.mjs": UI_BANNER + b'\nconst decoy = "/*! @package decoy */";\n' + RENDERER,
            "sdk/bridge.js": SDK_LICENSE + b"\nexport const sdk = true;\n",
            "backend/package-lock.json": (
                '{"note":"métadonnée","lockfileVersion":3,"packages":{'
                '"node_modules/fixture-backend":{"version":"2.0.0-rc.1+build"},'
                '"node_modules/fixture-local":{"version":"file:../local"},'
                '"node_modules/linked":{"link":true,"name":"decoy","version":"1.0.0"}}}'
            ).encode(),
            "package-lock.json": (
                b'{"lockfileVersion":2,"packages":{"sdk/node_modules/@fixture/sdk":{"version":"3.0.0"},'
                b'"unscoped/node_modules/decoy":{"version":"1.0.0"},'
                b'"ui/../node_modules/decoy":{"version":"1.0.0"}}}'
            ),
            "sdk/npm-shrinkwrap.json": (
                b'{"lockfileVersion":1,"dependencies":{"fixture-sdk-addon":{"version":"4.0.0"}}}'
            ),
            "final.asset": b"final extent",
        })
        # The sparse payload is first so every selected member tests positional reads beyond it.
        sizes = {OPAQUE_MEMBER: package_size, **{name: len(data) for name, data in self.files.items()}}
        pin = {"algorithm": "SHA256", "hash": "0" * 64, "blockSize": package_size, "blocks": ["0" * 64]}

        def header_bytes():
            header = size_index(sizes)
            header["files"]["opaque"]["files"]["payload.asset"]["integrity"] = pin
            return pickle_archive(header, b"")

        header_size = len(header_bytes())
        payload_size = package_size - header_size - sum(map(len, self.files.values()))
        sizes[OPAQUE_MEMBER] = payload_size
        hasher = sha256()
        block = bytes(256 * 1024)
        count, remainder = divmod(payload_size, len(block))
        for _ in range(count):
            hasher.update(block)
        hasher.update(block[:remainder])
        pin["hash"] = pin["blocks"][0] = hasher.hexdigest()
        header = header_bytes()
        self.assertEqual(len(header), header_size)
        positions = {}
        with self.archive.open("wb") as stream:
            stream.write(header)
            stream.seek(payload_size, os.SEEK_CUR)
            for name, data in self.files.items():
                positions[name] = stream.tell()
                stream.write(data)
        self.assertEqual(self.archive.stat().st_size, package_size)
        self.pin = self.disk_pin()
        return positions, {"offset": header_size, "length": payload_size, "sha256": pin["hash"]}

    def inspect(self, *, source_maps=None, workflow_members=SCOPE):
        return inspect_package(
            self.archive, package_sha256=self.pin,
            workflow_members=workflow_members, mode="offline_fixture", source_maps=source_maps,
        )

    def readback(self, receipt, *, source_maps=None, receipt_sha256=None, workflow_members=SCOPE):
        encoded = encode_package_receipt(receipt)
        return verify_package_receipt(
            self.archive, package_sha256=self.pin, workflow_members=workflow_members, source_maps=source_maps,
            mode="offline_fixture", receipt_bytes=encoded, receipt_sha256=receipt_sha256 or sha(encoded),
        )

    def assert_location(self, fact, expected_member, expected_span):
        source = fact["source"]
        self.assertEqual(source["member_id"], expected_member)
        self.assertEqual(source["member_sha256"], sha(self.files[expected_member]))
        member_start = self.files[expected_member].index(expected_span)
        self.assertEqual(source["member_offset"], member_start)
        self.assertEqual(fact["package_sha256"], self.pin)
        span = source["range"]
        self.assertEqual(span["length"], len(expected_span))
        self.assertEqual(span["sha256"], sha(expected_span))
        self.assertEqual(self.raw[span["offset"]:span["offset"] + span["length"]], expected_span)

    def cited(self, fact, member, span):
        """Return a copy of a retained fact that cites another span of the same member."""
        start = fact["source"]["range"]["offset"] - fact["source"]["member_offset"]
        within = self.files[member].index(span)
        return {**fact, "source": {
            **fact["source"], "member_offset": within,
            "range": {"offset": start + within, "length": len(span), "sha256": sha(span)},
        }}

    def test_reopened_inventory_has_exact_ranges_and_residuals(self):
        receipt = self.inspect()
        # Retained receipt pin from LV_ELECTRON_STATIC.
        self.assertEqual(
            sha(encode_package_receipt(receipt)),
            "c639c85dccd3bb4574949dbb5a41729ba3f7584d73d10c45a34a24d993d6a81a",
        )
        self.assertEqual(receipt, self.readback(receipt))
        self.assertEqual(receipt, self.inspect(workflow_members=tuple(reversed(SCOPE))))
        self.assertEqual((receipt["origin"], receipt["input_origin"], receipt["profile"]),
                         ("private", "fixture", "offline_fixture"))
        self.assertIs(receipt["promotion"], False)
        inventory = receipt["inventory"]
        disk = self.archive.read_bytes()
        body = 8 + struct.unpack_from("<I", disk, 4)[0]
        expected_offsets = {}
        offset = body
        for name, data in self.files.items():
            expected_offsets[name] = offset
            offset += len(data)
        self.assertCountEqual([row["member_id"] for row in inventory["members"]], self.files.keys())
        for row in inventory["members"]:
            name = row["member_id"]
            data = self.files[name]
            span = row["range"]
            offset = span["offset"]
            with self.subTest(member=name):
                self.assertEqual(span, {"offset": expected_offsets[name], "length": len(data), "sha256": sha(data)})
                self.assertEqual(disk[offset:offset + span["length"]], data)
        cursor = 0
        for row in inventory["ranges"]:
            span = row["range"]
            self.assertEqual(span["offset"], cursor)
            cursor += span["length"]
            self.assertEqual(span["sha256"], sha(disk[span["offset"]:cursor]))
        self.assertEqual(cursor, len(disk))
        self.assertEqual(inventory["ranges"][0]["range"]["length"], body)
        residuals = {row.get("member_id"): row["reason"] for row in inventory["residuals"]}
        self.assertEqual(residuals, {
            None: "unindexed_bytes", "native.node": "native_addon",
            "not-selected.js": "outside_workflow", "empty.asset": "outside_workflow",
        })
        self.assertEqual(inventory["coverage"]["opaque_bytes"],
                         len(b"owned opaque unindexed bytes") + len(self.files["native.node"])
                         + len(self.files["not-selected.js"]))
        self.assertEqual(inventory["coverage"]["indexed_bytes"] + inventory["coverage"]["opaque_bytes"], len(disk))

    def test_static_workflow_edges_have_exact_byte_spans(self):
        receipt = self.inspect()
        facts = receipt["static_facts"]
        local = {(row["kind"], row.get("target_member")): row for row in facts}
        for kind, target, member, span in (
            ("package_main", "main.js", "package.json", b'"main":"main.js"'),
            ("module", "glue.js", "main.js", b"require('./glue')"),
            ("preload", "preload.js", "main.js", b"path.join(__dirname, 'preload.js')"),
            ("renderer_load", "ui/index.html", "main.js", b"window.loadFile('ui/index.html')"),
            ("renderer_script", "ui/renderer.mjs", "ui/index.html", b'<script type="module" src="./renderer.mjs">'),
            ("module", "ui/panel.mjs", "ui/renderer.mjs", b"import { panel } from './panel.mjs'"),
        ):
            with self.subTest(kind=kind, target=target):
                self.assert_location(local[kind, target], member, span)
        ipc = {row["operation"]: row for row in facts if row["kind"] == "ipc"}
        self.assertEqual(set(ipc), {"ipcMain.handle", "ipcRenderer.invoke"})
        self.assert_location(ipc["ipcMain.handle"], "main.js", b"ipcMain.handle('workflow:open', handler)")
        self.assert_location(ipc["ipcRenderer.invoke"], "preload.js", b"ipcRenderer.invoke('workflow:open')")
        self.assertEqual(ipc["ipcRenderer.invoke"]["value"], ipc["ipcMain.handle"]["value"])
        self.assertEqual(local["window_flag", None]["value"], True)
        self.assertIn(("browser_window", None), local)
        self.assertIn(("bridge", None), local)
        self.assertTrue(all(row["original_location"] == "AUSENTE" for row in facts))
        unresolved = {row["kind"] for row in receipt["unresolved"]}
        self.assertTrue({"unresolved_ipc", "unresolved_module", "module"} <= unresolved)
        self.assertIn("runtime_execution", receipt["absent"])

    def test_renderer_load_uses_application_root_for_nested_main(self):
        call = b"win.loadFile('ui.html')"
        self.files = {
            "package.json": b'{"main":"main/index.js"}',
            "main/index.js": call + b";\n",
            "main/ui.html": b"<p>Nested decoy</p>",
            "ui.html": b"<p>Root renderer</p>",
        }
        self.raw = pack(self.files)
        self.replace(self.raw)
        scope = tuple(self.files)
        receipt = self.inspect(workflow_members=scope)
        reopened = self.readback(receipt, workflow_members=scope)
        for result in (receipt, reopened):
            edges = [row for row in result["static_facts"] if row["kind"] == "renderer_load"]
            self.assertEqual([row["target_member"] for row in edges], ["ui.html"])
            self.assert_location(edges[0], "main/index.js", call)

        changed = copy.deepcopy(receipt)
        edge = next(row for row in changed["static_facts"] if row["kind"] == "renderer_load")
        edge["target_member"] = "main/ui.html"
        with self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
            self.readback(changed, workflow_members=scope)

    def test_optional_dynamic_ipc_is_retained_with_source_span(self):
        call = b"ipcRenderer?.invoke(channel)"
        valid_call = b"ipcRenderer.invoke('workflow:open')"
        self.files["preload.js"] = valid_call + b";\n" + call + b";\n"
        self.raw = pack(self.files)
        self.replace(self.raw)
        receipt = self.inspect()
        self.assertEqual(receipt["status"], "OK")
        ipc = [row for row in receipt["static_facts"] if row.get("operation") == "ipcRenderer.invoke"]
        self.assertEqual(len(ipc), 1)
        self.assert_location(ipc[0], "preload.js", valid_call)
        unresolved = [row for row in receipt["unresolved"] if row["kind"] == "unresolved_ipc"
                      and row.get("operation") == "ipcRenderer.invoke"]
        self.assertEqual(len(unresolved), 1)
        self.assert_location(unresolved[0], "preload.js", call)
        self.assertEqual(receipt, self.readback(receipt))

    def test_unsupported_javascript_remains_opaque(self):
        self.files["ui/renderer.mjs"] = b"const rendered = " + bytes([96]) + b"fake ipcMain.handle('workflow:fake')" + bytes([96])
        self.replace(pack(self.files))
        receipt = self.inspect()
        self.assertTrue(any(row.get("member_id") == "ui/renderer.mjs" and
                            row["reason"] == "unsupported_js_syntax" for row in receipt["inventory"]["residuals"]))
        self.assertFalse(any(row["source"]["member_id"] == "ui/renderer.mjs" for row in receipt["static_facts"]))

    def test_inert_markup_and_legacy_comments_do_not_create_facts(self):
        self.files["ui/renderer.mjs"] = b"<!-- ipcMain.handle('fixture:decoy', handler);\n"
        self.files["ui/index.html"] = (
            b'<textarea><script src="./panel.mjs"></script></textarea>'
            b'<template><script src="./panel.mjs"></script></template>'
            b'<script type="text/javascript" src="./renderer.mjs"></script>'
        )
        self.replace(pack(self.files))
        facts = self.inspect()["static_facts"]
        self.assertEqual([row["target_member"] for row in facts if row["kind"] == "renderer_script"],
                         ["ui/renderer.mjs"])
        self.assertFalse(any(row.get("value") == "fixture:decoy" for row in facts))

    def test_header_member_integrity_is_checked(self):
        header_size = struct.unpack_from("<I", self.raw, 4)[0]
        json_size = struct.unpack_from("<I", self.raw, 12)[0]
        header = json.loads(self.raw[16:16 + json_size])
        body = self.raw[8 + header_size:]
        content = self.files["main.js"]
        info = {
            "algorithm": "SHA256", "hash": sha(content), "blockSize": 64,
            "blocks": [sha(content[offset:offset + 64]) for offset in range(0, len(content), 64)],
        }
        header["files"]["main.js"]["integrity"] = info
        self.replace(pickle_archive(header, body))
        receipt = self.inspect()
        self.assertEqual(receipt, self.readback(receipt))
        info["blocks"][-1] = "0" * 64
        self.replace(pickle_archive(header, body))
        with self.assertRaisesRegex(PackageRefusal, "^member_integrity$"):
            self.inspect()

    def test_escaping_ambiguous_and_unpacked_members_refuse(self):
        controls = (
            ({"..": {"files": {"loot.js": {"size": 0, "offset": "0"}}}}, "unsafe_member_path"),
            ({"a/b.js": {"size": 0, "offset": "0"}}, "unsafe_member_path"),
            ({"/escape.js": {"size": 0, "offset": "0"}}, "unsafe_member_path"),
            ({"a\\b.js": {"size": 0, "offset": "0"}}, "unsafe_member_path"),
            ({"local": {"link": "../outside"}}, "linked_member"),
            ({"external.js": {"size": 0, "unpacked": True}}, "unpacked_member"),
            ({"main.js": {"size": 0, "offset": "0"}, "MAIN.JS": {"size": 0, "offset": "0"}},
             "unsafe_member_path"),
            ({"Cookies": {"size": 0, "offset": "0"}}, "unsafe_member_path"),
        )
        for tree, error in controls:
            with self.subTest(error=error, tree=tree):
                self.replace(pickle_archive({"files": tree}, b""))
                with self.assertRaisesRegex(PackageRefusal, f"^{error}$"):
                    self.inspect()

    def test_malformed_extents_and_duplicate_keys_refuse(self):
        valid = self.raw
        controls = [
            (valid[:12], "package_extent"),
            (valid[:4] + struct.pack("<I", 0xFFFFFFFF) + valid[8:], "header_extent"),
            (valid[:8] + struct.pack("<I", 4) + valid[12:], "header_extent"),
            (pickle_archive(b'{"files":{"m":{"size":0,"size":0,"offset":"0"}}}', b""), "malformed_header"),
            (pickle_archive({"files": {"a": {"size": 1, "offset": "0"}}}, b""), "member_extent"),
            (pickle_archive({"files": {"a": {"size": 0, "offset": "9999999999999999"}}}, b""), "member_extent"),
            (pickle_archive({"files": {"a": {"size": True, "offset": "0"}}}, b"1"), "member_extent"),
            (pickle_archive({"files": {"a": {"size": 1, "offset": "-1"}}}, b"1"), "member_extent"),
            (pickle_archive({"files": {"a": {"size": 1, "offset": "0"}, "b": {"size": 1, "offset": "0"}}},
                            b"1"), "overlapping_members"),
        ]
        for malformed, error in controls:
            with self.subTest(error=error, length=len(malformed)):
                self.replace(malformed)
                with self.assertRaisesRegex(PackageRefusal, f"^{error}$"):
                    self.inspect()

    def test_package_substitution_after_issuance_refuses(self):
        receipt = self.inspect()
        modified = self.raw.replace(b"workflow:open", b"workflow:fake")
        self.assertNotEqual(modified, self.raw)
        self.archive.write_bytes(modified)
        with self.assertRaisesRegex(PackageRefusal, "^package_pin_mismatch$"):
            self.readback(receipt)
        self.pin = sha(modified)
        with self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
            self.readback(receipt)

    def test_retained_call_without_source_or_with_false_span_refuses(self):
        receipt = self.inspect()
        for mode in ("missing", "wrong", "fabricated"):
            changed = copy.deepcopy(receipt)
            fact = next(row for row in changed["static_facts"] if row["kind"] == "ipc")
            if mode == "missing":
                del fact["source"]
            elif mode == "wrong":
                fact["source"]["range"]["offset"] += 1
            else:
                fact["value"] = "workflow:invented"
            with self.subTest(mode=mode), self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
                self.readback(changed)

    def test_missing_inventory_member_or_residual_refuses(self):
        receipt = self.inspect()
        for field in ("members", "residuals"):
            changed = copy.deepcopy(receipt)
            changed["inventory"][field].pop()
            with self.subTest(field=field), self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
                self.readback(changed)
        with self.assertRaisesRegex(PackageRefusal, "^receipt_pin_mismatch$"):
            self.readback(receipt, receipt_sha256="0" * 64)

    def test_browser_blob_storage_outside_workflow_refuses(self):
        for name in ("blob_storage/owned", "nested/BLOB_STORAGE/owned"):
            with self.subTest(member=name):
                self.replace(pack({**self.files, name: b"owned browser storage decoy"}))
                with self.assertRaisesRegex(PackageRefusal, "^unsafe_member_path$"):
                    self.inspect()

    def test_unpinned_map_refuses_even_when_local_and_in_archive(self):
        self.files["main.js"] += b"//# sourceMappingURL=main.js.map\n"
        self.files["main.js.map"] = b'{"version":3,"sources":["main.ts"],"mappings":"AAAA"}'
        (self.root / "main.js.map").write_bytes(self.files["main.js.map"])
        self.replace(pack(self.files))
        with self.assertRaisesRegex(PackageRefusal, "^unpinned_external_source_map$"):
            self.inspect()

    def test_inline_html_script_map_refuses(self):
        member = "ui/index.html"
        self.files[member] = HTML + b"<script>const decoy = '//# sourceMappingURL=renderer.js.map';</script>"
        self.replace(pack(self.files))
        self.assertEqual(self.inspect()["source_maps"], [])

        for script, error in (
            (b"const fixture = true;\n//# sourceMappingURL=renderer.js.map\n", "inline_source_map_unsupported"),
            (b"/*# sourceMappingURL=renderer.js.map */", "inline_source_map_unsupported"),
            (b"const fixture = /x/;\n//# sourceMappingURL=renderer.js.map\n", "source_map_ambiguous"),
        ):
            with self.subTest(script=script):
                self.files[member] = HTML + b"<script>" + script + b"</script>"
                self.replace(pack(self.files))
                with self.assertRaisesRegex(PackageRefusal, f"^{error}$"):
                    self.inspect()

    def test_external_map_binds_both_coordinates_and_package_member(self):
        self.files["main.js"] = b"require('./glue');\n//# sourceMappingURL=./main.js.map\n" + MAIN
        self.replace(pack(self.files))
        map_bytes = b'{"version":3,"sources":["https://private.invalid/owned.ts"],"mappings":"AAEG"}'
        pin = SourceMapPin("main.js.map", sha(self.files["main.js"]), sha(map_bytes), map_bytes)
        receipt = self.inspect(source_maps={"main.js": pin})
        self.assertEqual(receipt, self.readback(receipt, source_maps={"main.js": pin}))
        mapped = next(row for row in receipt["static_facts"] if row["original_location"] != "AUSENTE")
        self.assertEqual(mapped["generated_coordinate"], {"line": 0, "utf16_column": 0})
        self.assertEqual(mapped["original_location"],
                         {"source_index": 0, "line": 2, "utf16_column": 3, "map_sha256": sha(map_bytes)})
        self.assertEqual(mapped["source"]["member_offset"], 0)
        self.assertNotIn(b"private.invalid", encode_package_receipt(receipt))
        for bad, error in (
            (SourceMapPin(pin.reference, "0" * 64, pin.sha256, pin.data), "source_map_binding_mismatch"),
            (SourceMapPin(pin.reference, pin.generated_sha256, pin.sha256, pin.data + b" "), "source_map_pin_mismatch"),
            (SourceMapPin(pin.reference, pin.generated_sha256, sha(b"{}"), b"{}"), "malformed_source_map"),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(PackageRefusal, f"^{error}$"):
                self.inspect(source_maps={"main.js": bad})

    def test_bounded_embedded_map_preserves_utf16_column(self):
        # "U" is a VLQ delta of ten generated UTF-16 code units.
        source_map = b'{"version":3,"sources":["owned.ts"],"mappings":"UAAA"}'
        self.files["main.js"] = (
            "/*\U0001f680*/    require('./glue');\n".encode()
            + b"//# sourceMappingURL=data:application/json;base64," + base64.b64encode(source_map)
        )
        self.replace(pack(self.files))
        receipt = self.inspect()
        self.assertEqual(receipt, self.readback(receipt))
        mapped = next(row for row in receipt["static_facts"] if row["kind"] == "module" and
                      row["source"]["member_id"] == "main.js")
        self.assertEqual(mapped["generated_coordinate"], {"line": 0, "utf16_column": 10})
        self.assertEqual(mapped["original_location"]["map_sha256"], sha(source_map))
        self.assertEqual(receipt["source_maps"][0]["location"], "embedded")

    def test_remote_traversing_and_ambiguous_maps_refuse(self):
        for directive, error in (
            (b"//# sourceMappingURL=https://example.invalid/app.map", "source_map_reference"),
            (b"//# sourceMappingURL=../app.map", "source_map_reference"),
            (b"//# sourceMappingURL=main.js.map\n//# sourceMappingURL=other.map", "source_map_reference"),
            (b"const r = /x/;\n//# sourceMappingURL=main.js.map", "source_map_ambiguous"),
        ):
            self.files["main.js"] = MAIN + directive
            self.replace(pack(self.files))
            with self.subTest(error=error), self.assertRaisesRegex(PackageRefusal, f"^{error}$"):
                self.inspect()

    def test_scope_and_workflow_edge_are_required(self):
        for scope, error in (
            ((), "workflow_allowlist_required"),
            (("main.js", "main.js", "package.json"), "workflow_allowlist_required"),
            (("package.json", "native.node"), "unsupported_workflow_member"),
            (("package.json", "nope.js"), "workflow_member_missing"),
            (("package.json", "not-selected.js"), "no_workflow_edge"),
        ):
            if error == "no_workflow_edge":
                self.files["not-selected.js"] = b"require(computed);\n"
                self.replace(pack(self.files))
            with self.subTest(scope=scope), self.assertRaisesRegex(PackageRefusal, f"^{error}$"):
                self.inspect(workflow_members=scope)

    def test_symlink_cannot_select_an_archive_or_parent(self):
        alias = self.root / "alias.asar"
        alias.symlink_to(self.archive)
        directory = self.root / "alias-dir"
        directory.symlink_to(self.root, target_is_directory=True)
        for path in (alias, directory / self.archive.name):
            with self.assertRaisesRegex(PackageRefusal, "^package_unavailable$"):
                inspect_package(path, package_sha256=self.pin, workflow_members=SCOPE, mode="offline_fixture")

    def test_live_mode_is_parked_before_input_access(self):
        class Unreadable:
            def __fspath__(self):
                raise AssertionError("live request touched the filesystem")

        with self.assertRaisesRegex(PackageRefusal, "^LIVE_EXECUTION_PARKED$"):
            inspect_package(Unreadable(), package_sha256=None, workflow_members=None, mode="live")
        with self.assertRaisesRegex(PackageRefusal, "^LIVE_EXECUTION_PARKED$"):
            verify_package_receipt(
                Unreadable(), package_sha256=None, workflow_members=None,
                receipt_bytes=None, receipt_sha256=None, mode="live",
            )

    def test_streamed_packages_have_bounded_reads_and_reopen_exact_package_facts(self):
        expected = (
            ("package.json", "backend", "fixture-host", "AUSENTE", "package_json",
             b'"name":"fixture-host","role":"backend"', False),
            ("ui/package.json", "ui", "fixture-ui", "1.2.3", "package_json",
             b'"name":"fixture-ui","version":"1.2.3"', True),
            ("ui/renderer.mjs", "ui", "fixture-ui", "1.2.4", "banner", UI_BANNER, True),
            ("sdk/bridge.js", "sdk", "@fixture/sdk", "AUSENTE", "license_header", SDK_LICENSE, False),
            ("backend/package-lock.json", "backend", "fixture-backend", "2.0.0-rc.1+build", "npm_lockfile",
             b'"node_modules/fixture-backend":{"version":"2.0.0-rc.1+build"}', False),
            ("backend/package-lock.json", "backend", "fixture-local", "AUSENTE", "npm_lockfile",
             b'"node_modules/fixture-local":{"version":"file:../local"}', False),
            ("package-lock.json", "sdk", "@fixture/sdk", "3.0.0", "npm_lockfile",
             b'"sdk/node_modules/@fixture/sdk":{"version":"3.0.0"}', False),
            ("sdk/npm-shrinkwrap.json", "sdk", "fixture-sdk-addon", "4.0.0", "npm_lockfile",
             b'"fixture-sdk-addon":{"version":"4.0.0"}', False),
        )
        pread, open_descriptor = os.pread, os.open
        for package_size in (4_500_000, 401_000_000):
            with self.subTest(package_size=package_size):
                positions, opaque = self.streamed_fixture(package_size)
                descriptors = set()
                opens = []

                def track_open(path, *args, **kwargs):
                    fd = open_descriptor(path, *args, **kwargs)
                    if path == self.archive.name:
                        opens.append(fd)
                    return fd

                def bounded_read(fd, count, offset):
                    self.assertLessEqual(count, 2**20)
                    self.assertLessEqual(offset + count, package_size)
                    descriptors.add(fd)
                    return pread(fd, count, offset)

                tracemalloc.start()
                try:
                    with (patch.object(os, "pread", side_effect=bounded_read),
                          patch.object(os, "open", side_effect=track_open)):
                        receipt = self.inspect(workflow_members=SBOM_SCOPE)
                        self.assertEqual(opens, list(descriptors))
                        self.assertEqual(len(opens), 1)
                        opens.clear()
                        descriptors.clear()
                        self.assertEqual(receipt, self.readback(receipt, workflow_members=SBOM_SCOPE))
                        self.assertEqual(opens, list(descriptors))
                        self.assertEqual(len(opens), 1)
                    _, peak = tracemalloc.get_traced_memory()
                finally:
                    tracemalloc.stop()
                self.assertLess(peak, 4 * 2**20)
                members = {row["member_id"]: row for row in receipt["inventory"]["members"]}
                self.assertEqual(members[OPAQUE_MEMBER], {
                    "member_id": OPAQUE_MEMBER, "range": opaque, "status": "opaque",
                })
                self.assertEqual(receipt["inventory"]["coverage"]["package_bytes"], package_size)
                self.assertEqual(receipt["inventory"]["ranges"][-1]["member_id"], "final.asset")
                wanted = []
                with self.archive.open("rb") as disk:
                    for member, role, name, version, kind, evidence, conflict in expected:
                        within = self.files[member].index(evidence)
                        absolute = positions[member] + within
                        disk.seek(absolute)
                        self.assertEqual(disk.read(len(evidence)), evidence)
                        wanted.append({
                            "role": role, "name": name, "version": version, "kind": kind,
                            "version_conflict": conflict, "package_sha256": self.pin,
                            "source": {
                                "member_id": member, "member_sha256": sha(self.files[member]),
                                "member_offset": within,
                                "range": {"offset": absolute, "length": len(evidence), "sha256": sha(evidence)},
                            },
                        })
                self.assertCountEqual(receipt["package_facts"], wanted)

    def assert_reopened_package_facts(self, members, expected):
        self.raw = pack(self.files)
        self.replace(self.raw)
        scope = SCOPE + members
        receipt = self.inspect(workflow_members=scope)
        reopened = self.readback(receipt, workflow_members=scope)
        for operation, result in (("inspect_package", receipt), ("verify_package_receipt", reopened)):
            with self.subTest(operation=operation):
                facts = result.get("package_facts", [])
                identities = [
                    (row["source"]["member_id"], row["role"], row["name"], row["version"],
                     row["kind"], row["version_conflict"])
                    for row in facts
                ]
                self.assertCountEqual(identities, list(expected))
                for fact, identity in zip(facts, identities):
                    self.assert_location(fact, identity[0], expected[identity])

    def test_license_notice_requires_package_identity(self):
        member = "sdk/bridge.js"
        versioned_license = b"/** @license fixture-sdk-helper v2.0.0 | MIT */"
        self.files[member] = b"\n".join((
            b"/** @license MIT | Copyright Example Authors */",
            b"/*! @license Apache-2.0 | Copyright Example Authors */",
            b"/** @license MPL v2.0.0 */",
            SDK_LICENSE,
            versioned_license,
            b"export const sdk = true;\n",
        ))
        self.assert_reopened_package_facts((member,), {
            (member, "sdk", "@fixture/sdk", "AUSENTE", "license_header", False): SDK_LICENSE,
            (member, "sdk", "fixture-sdk-helper", "2.0.0", "license_header", False): versioned_license,
        })

    def test_ui_banner_survives_javascript_line_separators(self):
        manifest = "ui/package.json"
        renderer = "ui/renderer.mjs"
        manifest_citation = b'"name":"fixture-ui","version":"1.2.3"'
        self.files[manifest] = '{"description":"métadonnée",'.encode() + manifest_citation + b"}"
        for separator in ("\u2028", "\u2029"):
            terminator = separator.encode()
            for prefix in (b"", b"// Leading note" + terminator):
                with self.subTest(separator=repr(separator), after_line_comment=bool(prefix)):
                    self.files[renderer] = (
                        prefix + UI_BANNER + b"\nconst panel = true;" + terminator
                        + b"/*! @package late-decoy */"
                    )
                    self.assert_reopened_package_facts((manifest,), {
                        (manifest, "ui", "fixture-ui", "1.2.3", "package_json", True): manifest_citation,
                        (renderer, "ui", "fixture-ui", "1.2.4", "banner", True): UI_BANNER,
                    })

    def test_legacy_shrinkwrap_reopens_nested_dependency_conflicts(self):
        member = "sdk/npm-shrinkwrap.json"
        outer = b'"repeat-addon":{"version":"1.0.0"}'
        nested = rb'"repeat-\u0061ddon":{"version":"2.0.0"}'
        leaf = b'"deep-addon":{"version":"file:../local"}'
        middle = (
            b'"middle-addon":{"version":"3.1.0","dependencies":{'
            + nested + b"," + leaf + b"}}"
        )
        parent = (
            b'"parent-addon":{"note":"embedded \\"}: {\\" text",'
            b'"decoys":[{"dependencies":{"decoy":{"version":"9.0.0"}}}],'
            rb'"dependencie\u0073":{' + middle + b'},"version":"3.0.0"}'
        )
        sibling = b'"sibling-addon":{"version":"4.0.0"}'
        prefix = '{"note":"métadonnée","lockfileVersion":1,"dependencies":{'.encode()
        self.files[member] = prefix + b",".join((outer, parent, sibling)) + b"}}"
        self.assert_reopened_package_facts((member,), {
            (member, "sdk", "repeat-addon", "1.0.0", "npm_lockfile", True): outer,
            (member, "sdk", "parent-addon", "3.0.0", "npm_lockfile", False): parent,
            (member, "sdk", "middle-addon", "3.1.0", "npm_lockfile", False): middle,
            (member, "sdk", "repeat-addon", "2.0.0", "npm_lockfile", True): nested,
            (member, "sdk", "deep-addon", "AUSENTE", "npm_lockfile", False): leaf,
            (member, "sdk", "sibling-addon", "4.0.0", "npm_lockfile", False): sibling,
        })

    def test_streamed_readback_refuses_changed_citation_and_truncated_final_extent(self):
        positions, _ = self.streamed_fixture(4_500_000)
        receipt = self.inspect(workflow_members=SBOM_SCOPE)
        manifest = self.files["ui/package.json"]
        with self.archive.open("r+b") as stream:
            stream.seek(positions["ui/package.json"] + manifest.index(b"1.2.3"))
            stream.write(b"1.2.5")
        with self.assertRaisesRegex(PackageRefusal, "^package_pin_mismatch$"):
            self.readback(receipt, workflow_members=SBOM_SCOPE)
        self.pin = self.disk_pin()
        with self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
            self.readback(receipt, workflow_members=SBOM_SCOPE)

        positions, _ = self.streamed_fixture(4_500_000)
        with self.archive.open("r+b") as stream:
            stream.truncate(positions["final.asset"] + len(self.files["final.asset"]) - 1)
        with self.assertRaisesRegex(PackageRefusal, "^package_pin_mismatch$"):
            self.readback(receipt, workflow_members=SBOM_SCOPE)
        self.pin = self.disk_pin()
        with self.assertRaisesRegex(PackageRefusal, "^member_extent$"):
            self.readback(receipt, workflow_members=SBOM_SCOPE)

    def test_streamed_readback_refuses_forged_or_missing_package_facts(self):
        self.streamed_fixture(4_500_000)
        receipt = self.inspect(workflow_members=SBOM_SCOPE)
        shifted = copy.deepcopy(receipt)
        shifted["package_facts"][0]["source"]["range"]["offset"] += 1
        wrong_digest = copy.deepcopy(receipt)
        wrong_digest["package_facts"][0]["source"]["member_sha256"] = "0" * 64
        rewritten = copy.deepcopy(receipt)
        unknown = next(row for row in rewritten["package_facts"] if row["version"] == "AUSENTE")
        unknown["version"] = "9.9.9"
        omitted = {key: value for key, value in receipt.items() if key != "package_facts"}
        for forged in (shifted, wrong_digest, rewritten, omitted):
            with self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
                self.readback(forged, workflow_members=SBOM_SCOPE)

    def test_streamed_integrity_covers_large_unselected_member(self):
        _, opaque = self.streamed_fixture(4_500_000)
        with self.archive.open("r+b") as stream:
            stream.seek(opaque["offset"] + opaque["length"] - 1)
            stream.write(b"X")
        self.pin = self.disk_pin()
        with self.assertRaisesRegex(PackageRefusal, "^member_integrity$"):
            self.inspect(workflow_members=SBOM_SCOPE)

    def test_streamed_reader_refuses_write_after_full_digest(self):
        positions, _ = self.streamed_fixture(4_500_000)
        pread = os.pread

        def change_before_header(fd, count, offset):
            if (offset, count) == (0, 16):
                with self.archive.open("r+b") as stream:
                    stream.seek(positions["final.asset"])
                    stream.write(b"X")
            return pread(fd, count, offset)

        with patch.object(os, "pread", side_effect=change_before_header):
            with self.assertRaisesRegex(PackageRefusal, "^package_changed_during_read$"):
                self.inspect(workflow_members=SBOM_SCOPE)

    def test_chain_d_pin_lv_electron_static_default_v1_is_byte_exact(self):
        package_sha256, receipt_sha256 = LV_ELECTRON_STATIC
        self.assertEqual(self.pin, package_sha256)
        receipt = self.inspect()
        encoded = encode_package_receipt(receipt)
        self.assertEqual(sha(encoded), receipt_sha256)
        self.assertEqual((receipt["schema"], receipt["reader"]), ("rea.electron.package_receipt/v1", "binary.electron/v1"))
        self.assertNotIn("package_facts", receipt)
        reopened = verify_package_receipt(
            self.archive, package_sha256=package_sha256, workflow_members=SCOPE,
            mode="offline_fixture", receipt_bytes=encoded, receipt_sha256=receipt_sha256,
        )
        self.assertEqual(encode_package_receipt(reopened), encoded)

    def test_chain_d_pin_fixture_example_default_v1_is_byte_exact(self):
        code, package_sha256, receipt_sha256 = FIXTURE_EXAMPLE
        archive, committed = code / "app.asar", code / "package.receipt.json"
        self.assertEqual(sha(archive.read_bytes()), package_sha256)
        receipt_bytes = committed.read_bytes()
        self.assertEqual(sha(receipt_bytes), receipt_sha256)
        receipt = inspect_package(
            archive, package_sha256=package_sha256, workflow_members=json.loads(receipt_bytes)["workflow_members"],
            mode="offline_fixture",
        )
        # The committed bytes equal the encoded default inspection and the verified readback.
        self.assertEqual(encode_package_receipt(receipt), receipt_bytes)
        reopened = verify_package_receipt(
            archive, package_sha256=package_sha256, workflow_members=receipt["workflow_members"],
            mode="offline_fixture", receipt_bytes=receipt_bytes, receipt_sha256=receipt_sha256,
        )
        self.assertEqual(encode_package_receipt(reopened), receipt_bytes)
        self.assertNotIn("package_facts", receipt)

    def test_license_only_notices_create_no_package_identity(self):
        self.files[SDK_MEMBER] = b"\n".join((
            # The reviewed MPL notice with a pipe clause that names only a copyright holder.
            MPL_NOTICE,
            MIT_BANNER,
            b"/** @license Apache-2.0 | Copyright Example Authors */",
            b"/*! BSD-3-Clause | Copyright Example Authors */",
            b"/** @license ISC v1.0.0 | Copyright Example Authors */",
            b"/*! GPL-3.0-only v3.0.0 | Copyright Example Authors */",
            b"/** @license LGPL-2.1 | Copyright Example Authors */",
            b"/*! AGPL-3.0-or-later v3.0.0 | Copyright (c) Example Authors */",
            b"/** @license Unlicense | Copyright Example Authors */",
            b"/*! CC0-1.0 | Copyright Example Authors. All rights reserved. */",
            b"/*! Zlib v1.0.0 | Copyright Example Authors */",
            b"/** @license bzip2-1.0.6 v1.0.6 | Copyright Example Authors */",
            SCOPED_LICENSE,
            HELPER_LICENSE,
            SDK_SOURCE,
        ))
        self.assert_reopened_package_facts((SDK_MEMBER,), {
            (SDK_MEMBER, "sdk", "@fixture/sdk", "AUSENTE", "license_header", False): SCOPED_LICENSE,
            (SDK_MEMBER, "sdk", "fixture-sdk-helper", "2.0.0", "license_header", False): HELPER_LICENSE,
        })

    def test_case_folded_spdx_identifiers_are_not_package_names(self):
        # These lowercase spellings pass the npm name rule and carry a version and a license
        # clause. Only the SPDX table keeps each of them a license statement.
        self.files[SDK_MEMBER] = b"\n".join((
            b"/*! mit v2.0.0 | MIT */",
            b"/** @license mpl-2.0 v2.0.0 | MPL-2.0 */",
            b"/*! apache-2.0 v1.0.0 | Apache-2.0 */",
            b"/** @license bsd-3-clause v1.0.0 | BSD-3-Clause */",
            b"/*! isc v1.0.0 | ISC */",
            b"/** @license gpl-3.0-only v3.0.0 | GPL-3.0-only */",
            b"/*! curl v8.5.0 | MIT */",
            b"/** @package mit */",
            b"/*! @package mpl-2.0 */",
            HELPER_LICENSE,
            SDK_SOURCE,
        ))
        self.assert_reopened_package_facts((SDK_MEMBER,), {
            (SDK_MEMBER, "sdk", "fixture-sdk-helper", "2.0.0", "license_header", False): HELPER_LICENSE,
        })

    def test_every_spdx_identifier_is_excluded_as_a_package_name(self):
        table = static_js._SPDX_LICENSES
        # Case-folded spdx-license-ids 3.0.23, index.json and deprecated.json, sorted and line-joined.
        self.assertEqual(len(table), 721)
        self.assertEqual(sha("\n".join(sorted(table)).encode()),
                         "d6bf2a80ba655e89bc10d677da03563d5313067ec86dce912a22da6f61483261")
        self.assertEqual(len(list(static_js.package_evidence(SDK_MEMBER, UI_BANNER + b"\n" + SDK_SOURCE))), 1)
        for word in sorted(table):
            for form in (b"/*! %s v1.2.3 | MIT */", b"/** @license %s v1.2.3 | MIT */", b"/** @package %s */"):
                header = form % word.encode("ascii")
                with self.subTest(header=header):
                    self.assertEqual(list(static_js.package_evidence(SDK_MEMBER, header + b"\n" + SDK_SOURCE)), [])

    def test_scoped_license_identity_needs_no_version_or_clause(self):
        for header, version, kind in (
            (b"/** @license @fixture/sdk */", "AUSENTE", "license_header"),
            (b"/** @license @fixture/sdk v3.0.0 */", "3.0.0", "license_header"),
            (b"/** @license @fixture/sdk v2 */", "AUSENTE", "license_header"),
            (b"/** @license @fixture/sdk (c) Example Authors */", "AUSENTE", "license_header"),
            (b"/*! @license @fixture/sdk | MIT */", "AUSENTE", "license_header"),
            (b"/*! @fixture/sdk */", "AUSENTE", "banner"),
            # Uppercase spellings are not npm names.
            (b"/** @license @Fixture/SDK */", None, None),
            (b"/** @license @fixture/SDK */", None, None),
        ):
            with self.subTest(header=header):
                self.files[SDK_MEMBER] = header + b"\n" + SDK_SOURCE
                expected = {} if version is None else {
                    (SDK_MEMBER, "sdk", "@fixture/sdk", version, kind, False): header,
                }
                self.assert_reopened_package_facts((SDK_MEMBER,), expected)

    def test_scoped_header_version_reports_lockfile_conflicts(self):
        lockfile, entry = "package-lock.json", b'"sdk/node_modules/@fixture/sdk":{"version":"3.0.0"}'
        self.files[lockfile] = b'{"lockfileVersion":2,"packages":{' + entry + b"}}"
        for header, version, conflict in ((SCOPED_LICENSE, "AUSENTE", False),
                                          (b"/** @license @fixture/sdk v2.0.0 */", "2.0.0", True)):
            with self.subTest(header=header):
                self.files[SDK_MEMBER] = header + b"\n" + SDK_SOURCE
                self.assert_reopened_package_facts((SDK_MEMBER, lockfile), {
                    (SDK_MEMBER, "sdk", "@fixture/sdk", version, "license_header", conflict): header,
                    (lockfile, "sdk", "@fixture/sdk", "3.0.0", "npm_lockfile", conflict): entry,
                })

    def test_unscoped_header_needs_lowercase_name_version_and_license_clause(self):
        member = "ui/notice.js"
        holder = b"Copyright Example Authors"
        for header, version, kind in (
            # No license clause, no valid version, or an uppercase name.
            (b"/*! fixture-ui v1.2.4 */", None, None),
            (b"/** @license fixture-ui v1.2.4 */", None, None),
            (b"/*! fixture-ui | MIT */", None, None),
            (b"/*! fixture-ui v1.2 | MIT */", None, None),
            (b"/*! fixture-ui v1.2.3-01 | MIT */", None, None),
            (b"/*! Fixture-UI v1.2.4 | MIT */", None, None),
            # A copyright-only pipe clause, or one that names no license, is not a license clause.
            (b"/*! fixture-ui v1.2.4 | " + holder + b" */", None, None),
            (b"/** @license fixture-ui v1.2.4 | Copyright (c) 2026 Example Authors */", None, None),
            (b"/*! fixture-ui v1.2.4 | (c) Example Authors */", None, None),
            (b"/*! fixture-ui v1.2.4 | \xc2\xa9 Example Authors */", None, None),
            (b"/*! fixture-ui v1.2.4 | " + holder + b" | Copyright Other Authors */", None, None),
            (b"/*! fixture-ui v1.2.4 | " + holder + b". All rights reserved. */", None, None),
            # A license named only inside the copyright notice does not count.
            (b"/*! fixture-ui v1.2.4 | Copyright MIT Corporation */", None, None),
            (b"/*! fixture-ui v1.2.4 | Example Authors */", None, None),
            (b"/*! fixture-ui v1.2.4 | Custom terms of use */", None, None),
            (b"/* fixture-ui v1.2.4 | MIT */", None, None),
            # A license clause separated from the name and version by a pipe.
            (b"/*! fixture-ui v1.2.4 | MIT */", "1.2.4", "banner"),
            (b"/*! fixture-ui 1.2.4 | MIT */", "1.2.4", "banner"),
            (b"/** @license fixture-ui v1.2.4 | MIT */", "1.2.4", "license_header"),
            (b"/*! fixture-ui v1.2.4 | " + holder + b" | MIT */", "1.2.4", "banner"),
            (b"/*! fixture-ui v1.2.4 | MIT | " + holder + b" */", "1.2.4", "banner"),
            (b"/** @license fixture-ui v1.2.4 | " + holder + b". Licensed under MIT. */", "1.2.4", "license_header"),
            (b"/*! fixture-ui v1.2.4 | Apache License 2.0 */", "1.2.4", "banner"),
            (b"/*! fixture-ui v1.2.4 | SPDX-License-Identifier: Apache-2.0 */", "1.2.4", "banner"),
            (b"/*! fixture-ui v1.2.4 | GPL */", "1.2.4", "banner"),
            (b"/*! fixture-ui v1.2.4 | BSD */", "1.2.4", "banner"),
            # An explicit @package tag identifies the package without a version or clause.
            (b"/** @package fixture-ui */", "AUSENTE", "banner"),
            (b"/*! @package fixture-ui */", "AUSENTE", "banner"),
        ):
            with self.subTest(header=header):
                self.files[member] = header + b"\nconst notice = true;\n"
                expected = {} if version is None else {
                    (member, "ui", "fixture-ui", version, kind, False): header,
                }
                self.assert_reopened_package_facts((member,), expected)

    def test_header_identity_is_never_invented_from_member_or_notice(self):
        manifest, helper = "ui/package.json", "sdk/fixture-sdk-helper.js"
        citation = b'"name":"fixture-ui","version":"1.2.3"'
        banner = b"/*! fixture-ui v1.2.4 | Copyright Example Authors */"
        # The member path supplies a role only. Neither it nor a notice supplies a name.
        self.files[manifest] = b'{"description":"m\xc3\xa9tadonn\xc3\xa9e",' + citation + b"}"
        self.files["ui/renderer.mjs"] = banner + b"\n" + RENDERER
        self.files[helper] = MPL_NOTICE + b"\nmodule.exports = 1;\n"
        self.assert_reopened_package_facts((manifest, helper), {
            (manifest, "ui", "fixture-ui", "1.2.3", "package_json", False): citation,
        })

    def test_readback_refuses_resealed_false_or_omitted_header_facts(self):
        member = SDK_MEMBER
        self.files[member] = b"\n".join((SCOPED_LICENSE, HELPER_LICENSE, MIT_BANNER, MPL_NOTICE, SDK_SOURCE))
        self.raw = pack(self.files)
        self.replace(self.raw)
        scope = SCOPE + (member,)
        receipt = self.inspect(workflow_members=scope)
        self.assertEqual(receipt, self.readback(receipt, workflow_members=scope))
        self.assertCountEqual([(row["name"], row["version"], row["kind"]) for row in receipt["package_facts"]],
                              [("@fixture/sdk", "AUSENTE", "license_header"),
                               ("fixture-sdk-helper", "2.0.0", "license_header")])

        def row(rows, name):
            return next(item for item in rows if item["name"] == name)

        def forged(change):
            resealed = copy.deepcopy(receipt)
            change(resealed["package_facts"])
            return resealed

        false = {**receipt["package_facts"][1], "name": "MPL", "version": "2.0.0"}

        def shifted(rows):
            row(rows, "@fixture/sdk")["source"]["range"]["offset"] += 1

        def wrong_digest(rows):
            row(rows, "@fixture/sdk")["source"]["member_sha256"] = "0" * 64

        for label, change in (
            ("false_license_fact", lambda rows: rows.append(dict(false))),
            ("false_case_folded_fact", lambda rows: rows.append({**false, "name": "mit", "version": "1.0.0"})),
            ("false_scoped_version", lambda rows: row(rows, "@fixture/sdk").update(version="9.9.9")),
            ("false_scoped_name", lambda rows: row(rows, "@fixture/sdk").update(name="@fixture/other")),
            ("false_scoped_kind", lambda rows: row(rows, "@fixture/sdk").update(kind="banner")),
            ("false_scoped_span", shifted),
            ("false_scoped_digest", wrong_digest),
            ("omitted_scoped_fact", lambda rows: rows.remove(row(rows, "@fixture/sdk"))),
            ("omitted_helper_fact", lambda rows: rows.remove(row(rows, "fixture-sdk-helper"))),
        ):
            with self.subTest(change=label), self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
                self.readback(forged(change), workflow_members=scope)
        omitted = {key: value for key, value in receipt.items() if key != "package_facts"}
        with self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
            self.readback(omitted, workflow_members=scope)

    def test_scoped_header_name_and_version_tokens_must_be_complete(self):
        member = SDK_MEMBER
        for header, name, version, kind in (
            # A token that only starts like a scoped name names no package.
            (b"/** @license @fixture/sdk/extra */", None, None, None),
            (b"/** @package @fixture/sdk/extra */", None, None, None),
            (b"/** @license @fixture/sdk,v1.2.3 */", None, None, None),
            (b"/** @license @fixture/sdk@1.2.3 */", None, None, None),
            # A token that only starts like a version states no version.
            (b"/** @license @fixture/sdk v1.2.3oops */", "@fixture/sdk", "AUSENTE", "license_header"),
            (b"/** @license @fixture/sdk v1.2.3oops | MIT */", "@fixture/sdk", "AUSENTE", "license_header"),
            (b"/** @license @fixture/sdk v1.2.3.4 */", "@fixture/sdk", "AUSENTE", "license_header"),
            (b"/** @package @fixture/sdk v1.2.3oops */", "@fixture/sdk", "AUSENTE", "banner"),
            (b"/** @license @fixture/sdk-2 v1.2.3oops */", "@fixture/sdk-2", "AUSENTE", "license_header"),
            # Complete tokens keep their meaning.
            (b"/** @license @fixture/sdk v1.2.3 */", "@fixture/sdk", "1.2.3", "license_header"),
            (b"/** @license @fixture/sdk v1.2.3|MIT */", "@fixture/sdk", "1.2.3", "license_header"),
            (b"/*! @fixture/sdk v1.2.3 Released today */", "@fixture/sdk", "1.2.3", "banner"),
            (b"/** @license @fixture/sdk-2 */", "@fixture/sdk-2", "AUSENTE", "license_header"),
        ):
            with self.subTest(header=header):
                self.files[member] = header + b"\n" + SDK_SOURCE
                expected = {} if name is None else {
                    (member, "sdk", name, version, kind, False): header,
                }
                self.assert_reopened_package_facts((member,), expected)

    def test_readback_refuses_resealed_scoped_prefix_facts(self):
        member = SDK_MEMBER
        path_suffix = b"/** @license @fixture/sdk/extra */"
        bad_version = b"/** @license @fixture/sdk v1.2.3oops */"
        self.files[member] = b"\n".join((path_suffix, bad_version, SDK_SOURCE))
        self.raw = pack(self.files)
        self.replace(self.raw)
        scope = SCOPE + (member,)
        receipt = self.inspect(workflow_members=scope)
        self.assertEqual(receipt, self.readback(receipt, workflow_members=scope))
        kept, = receipt["package_facts"]
        self.assertEqual((kept["name"], kept["version"], kept["kind"]),
                         ("@fixture/sdk", "AUSENTE", "license_header"))
        self.assert_location(kept, member, bad_version)
        # A valid prefix of either comment is no fact of its own.
        for label, change in (
            ("path_suffix", lambda rows: rows.append(self.cited(kept, member, path_suffix))),
            ("version_prefix", lambda rows: rows[0].update(version="1.2.3")),
        ):
            resealed = copy.deepcopy(receipt)
            change(resealed["package_facts"])
            with self.subTest(change=label), self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
                self.readback(resealed, workflow_members=scope)

    def test_scoped_header_captures_the_whole_name_token_in_each_header_path(self):
        member = SDK_MEMBER
        for header, name, version, kind in (
            # A complete scoped name keeps its exact comment bytes: with no version, with a
            # supported one, and with a malformed one that states no version.
            (b"/** @license @fixture/sdk */", "@fixture/sdk", "AUSENTE", "license_header"),
            (b"/** @license @fixture/sdk v1.2.3 */", "@fixture/sdk", "1.2.3", "license_header"),
            (b"/** @license @fixture/sdk v1.2.3oops */", "@fixture/sdk", "AUSENTE", "license_header"),
            (b"/** @package @fixture/sdk (internal) */", "@fixture/sdk", "AUSENTE", "banner"),
            (b"/*! @fixture/sdk (internal) */", "@fixture/sdk", "AUSENTE", "banner"),
            # The @package tag, the @license tag and the untagged banner all read the whole name
            # token. A token that continues past the name names no prefix package.
            (b"/** @package @fixture/sdk/extra (internal) */", None, None, None),
            (b"/** @license @fixture/sdk/extra v1.2.3oops */", None, None, None),
            (b"/*! @fixture/sdk/extra (internal) */", None, None, None),
            # A supported version, a pipe clause or deeper text after the longer token changes
            # nothing, and nor do the other marker and tag spellings or a bare trailing slash.
            (b"/** @license @fixture/sdk/extra v1.2.3 */", None, None, None),
            (b"/** @license @fixture/sdk/extra (internal) */", None, None, None),
            (b"/** @license @fixture/sdk/extra/deep (internal) */", None, None, None),
            (b"/** @package @fixture/sdk/extra v1.2.3oops */", None, None, None),
            (b"/*! @package @fixture/sdk/extra (internal) */", None, None, None),
            (b"/*! @fixture/sdk/extra v1.2.3oops */", None, None, None),
            (b"/*! @fixture/sdk/extra v1.2.3 | MIT */", None, None, None),
            (b"/** @license @fixture/sdk/ v1.2.3 */", None, None, None),
        ):
            with self.subTest(header=header):
                self.files[member] = header + b"\n" + SDK_SOURCE
                expected = {} if name is None else {
                    (member, "sdk", name, version, kind, False): header,
                }
                self.assert_reopened_package_facts((member,), expected)

    def test_path_suffix_header_adds_no_fact_to_manifest_or_lockfile_evidence(self):
        member, lockfile = SDK_MEMBER, "package-lock.json"
        entry = b'"sdk/node_modules/@fixture/sdk":{"version":"3.0.0"}'
        self.files[lockfile] = b'{"lockfileVersion":2,"packages":{' + entry + b"}}"
        for header, version, kind in (
            # Trailing text keeps the longer token outside the plain header form. The version
            # after it belongs to no package: the lockfile fact stands alone, without a conflict.
            (b"/** @license @fixture/sdk/extra v2.0.0 (internal) */", None, None),
            (b"/** @package @fixture/sdk/extra v2.0.0 Released today */", None, None),
            (b"/*! @fixture/sdk/extra v2.0.0 Released today */", None, None),
            (b"/** @license @fixture/sdk/extra v2.0.0oops */", None, None),
            # A complete scoped name with a supported version still reports the conflict.
            (b"/** @license @fixture/sdk v2.0.0 */", "2.0.0", "license_header"),
        ):
            with self.subTest(header=header):
                self.files[member] = header + b"\n" + SDK_SOURCE
                conflict = version is not None
                expected = {(lockfile, "sdk", "@fixture/sdk", "3.0.0", "npm_lockfile", conflict): entry}
                if conflict:
                    expected[member, "sdk", "@fixture/sdk", version, kind, True] = header
                self.assert_reopened_package_facts((member, lockfile), expected)
        del self.files[lockfile]
        manifest, citation = "sdk/package.json", b'"name":"@fixture/sdk","version":"1.0.0"'
        self.files[manifest] = b'{"description":"scoped",' + citation + b"}"
        self.files[member] = b"/** @license @fixture/sdk/extra v1.0.0 (internal) */\n" + SDK_SOURCE
        # The manifest version stated after the longer token adds no header fact beside it.
        self.assert_reopened_package_facts((member, manifest), {
            (manifest, "sdk", "@fixture/sdk", "1.0.0", "package_json", False): citation,
        })

    def test_readback_refuses_resealed_prefix_fact_in_each_header_path(self):
        member = SDK_MEMBER
        # In each header path the second comment states the fact the first only seems to prefix.
        for path, longer, complete in (
            ("package_tag", b"/** @package @fixture/sdk/extra (internal) */",
             b"/** @package @fixture/sdk (internal) */"),
            ("license_tag", b"/** @license @fixture/sdk/extra v1.2.3oops */",
             b"/** @license @fixture/sdk v1.2.3oops */"),
            ("banner", b"/*! @fixture/sdk/extra (internal) */", b"/*! @fixture/sdk (internal) */"),
        ):
            with self.subTest(path=path):
                self.files[member] = b"\n".join((longer, complete, SDK_SOURCE))
                self.raw = pack(self.files)
                self.replace(self.raw)
                scope = SCOPE + (member,)
                receipt = self.inspect(workflow_members=scope)
                self.assertEqual(receipt, self.readback(receipt, workflow_members=scope))
                self.assertEqual(len(receipt["package_facts"]), 1, "the longer token named a prefix")
                kept, = receipt["package_facts"]
                self.assert_location(kept, member, complete)
                # The prefix fact cites the exact bytes of the longer token under the same
                # package. A resealed receipt that adds it does not reopen.
                resealed = copy.deepcopy(receipt)
                resealed["package_facts"].insert(0, self.cited(kept, member, longer))
                with self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
                    self.readback(resealed, workflow_members=scope)

    def test_single_character_scoped_names_cite_manifest_and_lockfile_facts(self):
        manifest, citation = "sdk/package.json", b'"name":"@fixture/x","version":"1.0.0"'
        lockfile, entry = "package-lock.json", b'"sdk/node_modules/@fixture/x":{"version":"1.0.0"}'
        shrinkwrap, legacy = "sdk/npm-shrinkwrap.json", b'"@fixture/x":{"version":"1.0.0"}'
        self.files.update({
            manifest: b'{"description":"scoped",' + citation + b"}",
            lockfile: b'{"lockfileVersion":3,"packages":{' + entry + b"}}",
            shrinkwrap: b'{"lockfileVersion":1,"dependencies":{' + legacy + b"}}",
        })
        self.assert_reopened_package_facts((manifest, lockfile, shrinkwrap), {
            (manifest, "sdk", "@fixture/x", "1.0.0", "package_json", False): citation,
            (lockfile, "sdk", "@fixture/x", "1.0.0", "npm_lockfile", False): entry,
            (shrinkwrap, "sdk", "@fixture/x", "1.0.0", "npm_lockfile", False): legacy,
        })

    def test_copyright_sign_holder_is_not_a_license_clause(self):
        member = "ui/notice.js"
        holder = "© MIT Corporation".encode()
        notice = "© Example Authors".encode()
        for header, version, kind in (
            # The copyright sign opens a notice. A license named inside it stays inside it.
            (b"/*! fixture-ui v1.2.4 | " + holder + b" */", None, None),
            (b"/** @license fixture-ui v1.2.4 | " + holder + b" */", None, None),
            (b"/*! fixture-ui v1.2.4 | " + holder + b". All rights reserved. */", None, None),
            (b"/*! fixture-ui v1.2.4 | " + notice + b" */", None, None),
            # A separate pipe clause, or a later sentence, still names the license.
            (b"/*! fixture-ui v1.2.4 | " + holder + b" | MIT */", "1.2.4", "banner"),
            (b"/** @license fixture-ui v1.2.4 | MIT | " + holder + b" */", "1.2.4", "license_header"),
            (b"/*! fixture-ui v1.2.4 | " + notice + b" | MIT */", "1.2.4", "banner"),
            (b"/** @license fixture-ui v1.2.4 | " + holder + b". Licensed under MIT. */", "1.2.4", "license_header"),
        ):
            with self.subTest(header=header):
                self.files[member] = header + b"\nconst notice = true;\n"
                expected = {} if version is None else {
                    (member, "ui", "fixture-ui", version, kind, False): header,
                }
                self.assert_reopened_package_facts((member,), expected)

    def test_clause_words_that_name_no_license_create_no_identity(self):
        member = "ui/notice.js"
        for header, version, kind in (
            # A license word alone, a word joined to an identifier by a hyphen, and the
            # letters before another word of an identifier name no license.
            (b"/*! fixture-ui v1.2.4 | License unavailable */", None, None),
            (b"/** @license fixture-ui v1.2.4 | Licensed for evaluation only */", None, None),
            (b"/*! fixture-ui v1.2.4 | MIT-support team */", None, None),
            (b"/*! fixture-ui v1.2.4 | Apache-support team */", None, None),
            (b"/*! fixture-ui v1.2.4 | GPL-compatible build */", None, None),
            (b"/*! fixture-ui v1.2.4 | See license info */", None, None),
            (b"/*! fixture-ui v1.2.4 | Public domain */", None, None),
            (b"/*! fixture-ui v1.2.4 | LicenseRef-Proprietary */", None, None),
            # A complete SPDX identifier or an explicit family name names a license.
            (b"/*! fixture-ui v1.2.4 | MIT */", "1.2.4", "banner"),
            (b"/** @license fixture-ui v1.2.4 | MIT. */", "1.2.4", "license_header"),
            (b"/*! fixture-ui v1.2.4 | GPL */", "1.2.4", "banner"),
            (b"/*! fixture-ui v1.2.4 | Apache License 2.0 */", "1.2.4", "banner"),
            (b"/*! fixture-ui v1.2.4 | Licensed under the Apache-2.0 license */", "1.2.4", "banner"),
            (b"/*! fixture-ui v1.2.4 | 0BSD */", "1.2.4", "banner"),
        ):
            with self.subTest(header=header):
                self.files[member] = header + b"\nconst notice = true;\n"
                expected = {} if version is None else {
                    (member, "ui", "fixture-ui", version, kind, False): header,
                }
                self.assert_reopened_package_facts((member,), expected)

    def test_unicode_license_identifier_is_not_a_package_name(self):
        # Unicode-3.0 is absent from spdx-license-ids 3.0.12 and present in 3.0.23.
        member = SDK_MEMBER
        package_tag = b"/** @package unicode-3.0 */"
        headers = (package_tag, b"/*! unicode-3.0 v3.0.0 | MIT */",
                   b"/** @license unicode-3.0 v3.0.0 | Unicode-3.0 */")
        self.files[member] = b"\n".join((*headers, HELPER_LICENSE, SDK_SOURCE))
        self.raw = pack(self.files)
        self.replace(self.raw)
        scope = SCOPE + (member,)
        receipt = self.inspect(workflow_members=scope)
        helper, = receipt["package_facts"]
        resealed = copy.deepcopy(receipt)
        # A resealed receipt that invents the package name does not reopen.
        resealed["package_facts"].append({
            **self.cited(helper, member, package_tag),
            "name": "unicode-3.0", "version": "AUSENTE", "kind": "banner",
        })
        with self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
            self.readback(resealed, workflow_members=scope)
        self.assert_reopened_package_facts((member,), {
            (member, "sdk", "fixture-sdk-helper", "2.0.0", "license_header", False): HELPER_LICENSE,
        })
        self.assertIn("unicode-3.0", static_js._SPDX_LICENSES)

    def assert_clause_names_license(self, clause, named):
        """Reopen one pipe clause in the untagged banner and the @license header."""
        member = "ui/notice.js"
        for form, kind in zip(CLAUSE_HEADERS, ("banner", "license_header")):
            header = form % clause
            with self.subTest(header=header):
                self.files[member] = header + b"\nconst notice = true;\n"
                # Either the header names no package, or it names fixture-ui 1.2.4 at its bytes.
                expected = {} if not named else {
                    (member, "ui", "fixture-ui", "1.2.4", kind, False): header,
                }
                self.assert_reopened_package_facts((member,), expected)

    def test_nonlicense_clause_names_no_license(self):
        for clause, named in (
            # A build tool and a team are not licenses. A family stem, as Python from
            # python-2.0, and an ordinary word of the SPDX table, as curl, make none.
            (b"Built with Python", False),
            (b"Built with Ruby", False),
            (b"Built with Perl", False),
            (b"Built with PHP", False),
            (b"Built with curl", False),
            (b"MIT support team", False),
            # The same words are no license inside a longer phrase or alone as a stem.
            (b"Built with JSON", False),
            (b"Built with Ruby on Rails", False),
            (b"MIT support", False),
            (b"GPL support plan", False),
            (b"Python", False),
            (b"Python 2.0", False),
            # A whole clause names the license. One terminal period is trimmed.
            (b"MIT", True),
            (b"MIT.", True),
            (b"GPL", True),
            (b"BSD", True),
            (b"0BSD", True),
            (b"Apache License 2.0", True),
            (b"SPDX-License-Identifier: Apache-2.0", True),
            (b"Licensed under the Apache-2.0 license", True),
        ):
            with self.subTest(clause=clause):
                self.assert_clause_names_license(clause, named)

    def test_copyright_holder_is_not_a_license_clause(self):
        for clause, named in (
            # The period after an initial does not end the notice. A license named inside the
            # holder's name, or anywhere else in the notice, stays inside it.
            (b"Copyright A. MIT Corporation", False),
            (b"Copyright Dr. A. B. MIT Corporation", False),
            (b"(c) A. MIT Corporation", False),
            ("\u00a9 A. MIT Corporation".encode(), False),
            (b"Copyright A. MIT Corporation. All rights reserved.", False),
            (b"Copyright A. Example. MIT", False),
            (b"Copyright A. Example. Not Licensed under MIT.", False),
            (b"Copyright A. Example; MIT Corporation", False),
            # An explicit sentence resumes, and so does a clause after a pipe or a semicolon.
            (b"Copyright A. Example. Licensed under MIT.", True),
            (b"Copyright A. Example. SPDX-License-Identifier: MIT", True),
            (b"Copyright A. Example. Licensed under the Apache-2.0 license", True),
            (b"Copyright A. Example; MIT", True),
            (b"Copyright A. Example | MIT", True),
            ("\u00a9 MIT Corporation. Licensed under MIT.".encode(), True),
        ):
            with self.subTest(clause=clause):
                self.assert_clause_names_license(clause, named)

    def test_license_clause_grammar_is_closed(self):
        for clause, named in (
            # An atom is a canonical identifier in its own letter case, or a bare family that
            # may be followed by License and a version. The operators are AND, OR and WITH.
            (b"Apache-2.0", True),
            (b"GPL-3.0-only", True),
            (b"Apache License v2.0", True),
            (b"MIT OR Apache-2.0", True),
            (b"GPL-3.0-only WITH GCC-exception-3.1", True),
            (b"Licensed under the MIT license", True),
            (b"SPDX-License-Identifier: MIT OR Apache-2.0", True),
            # Another letter case, a version without License and a joined word name nothing.
            (b"mit", False),
            (b"GPL v2", False),
            (b"MIT License", False),
            (b"MIT-support", False),
            # Parentheses, another operator and an unknown exception are outside the grammar.
            (b"(MIT OR Apache-2.0)", False),
            (b"mit or apache-2.0", False),
            (b"Apache-2.0 WITH Made-up-exception", False),
            (b"Apache-2.0 WITH", False),
        ):
            with self.subTest(clause=clause):
                self.assert_clause_names_license(clause, named)

    def test_license_clause_tables_hold_the_canonical_spdx_identifiers(self):
        identifiers = license_clause.SPDX_LICENSE_IDS
        # Canonical spellings of spdx-license-ids 3.0.23, index.json then deprecated.json,
        # sorted and line-joined.
        self.assertEqual(len(identifiers), 721)
        self.assertEqual(sha("\n".join(sorted(identifiers)).encode()),
                         "431e32b42f0147d23d910780a246c34de7fbf3c04a1f032d742267018b2ca251")
        self.assertEqual({word.casefold() for word in identifiers}, static_js._SPDX_LICENSES)
        # Identifiers of spdx-exceptions 2.5.0, index.json then deprecated.json, sorted likewise.
        self.assertEqual(len(license_clause.SPDX_EXCEPTIONS), 67)
        self.assertEqual(sha("\n".join(sorted(license_clause.SPDX_EXCEPTIONS)).encode()),
                         "64fde04ecc03b04a08fdabf5a0b8ea46212b9ac8f967df1f9efa45c83394756a")
        # The reader decides a clause through this module alone. It keeps no family stem,
        # token matcher or notice end of its own.
        self.assertIs(getattr(static_js, "names_license", None), license_clause.names_license)
        for name in ("_SPDX_FAMILY", "_SPDX_FAMILIES", "_LICENSE_NAMES", "_NOTICE_END",
                     "_LICENSE_TOKEN", "_COPYRIGHT"):
            self.assertFalse(hasattr(static_js, name), name)
        for word in sorted(identifiers):
            # Every identifier is an atom alone. No other letter case of it is one.
            for clause, named in ((word, True), (word.casefold(), word == word.casefold())):
                header = b"/*! fixture-ui v1.2.4 | " + clause.encode("ascii") + b" */"
                with self.subTest(clause=clause):
                    facts = list(static_js.package_evidence(SDK_MEMBER, header + b"\n" + SDK_SOURCE))
                    self.assertEqual(bool(facts), named)

    def test_readback_refuses_resealed_nonlicense_clause_facts(self):
        member, page = SDK_MEMBER, "ui/notice.js"
        built_with = b"/*! fixture-ui v1.2.4 | Built with Python */"
        team = b"/** @license fixture-ui v1.2.4 | MIT support team */"
        holder = b"/*! fixture-ui v1.2.4 | Copyright A. MIT Corporation */"
        package_tag = b"/** @package fixture-ui */"
        # The explicit @package tag and the helper's own header stay the only facts.
        self.files[page] = b"\n".join((built_with, team, holder, package_tag, b"\nconst notice = true;\n"))
        self.files[member] = HELPER_LICENSE + b"\n" + SDK_SOURCE
        self.raw = pack(self.files)
        self.replace(self.raw)
        scope = SCOPE + (page, member)
        receipt = self.inspect(workflow_members=scope)
        self.assertEqual(receipt, self.readback(receipt, workflow_members=scope))
        self.assertCountEqual(
            [(row["source"]["member_id"], row["name"], row["version"], row["kind"])
             for row in receipt["package_facts"]],
            [(page, "fixture-ui", "AUSENTE", "banner"),
             (member, "fixture-sdk-helper", "2.0.0", "license_header")],
        )
        tagged = next(row for row in receipt["package_facts"] if row["kind"] == "banner")
        self.assert_location(tagged, page, package_tag)
        helper = next(row for row in receipt["package_facts"] if row["name"] == "fixture-sdk-helper")
        self.assert_location(helper, member, HELPER_LICENSE)
        # Each invented fact cites its own comment bytes, as the reviewed reader issued it.
        invented = [
            {**self.cited(tagged, page, comment), "version": "1.2.4", "kind": kind}
            for comment, kind in ((built_with, "banner"), (team, "license_header"),
                                  (holder, "banner"))
        ]
        first = receipt["package_facts"].index(tagged)
        for label, rows in (
            [(f"alone_{index}", [fact]) for index, fact in enumerate(invented)]
            + [("together_in_source_order", invented)]
        ):
            resealed = copy.deepcopy(receipt)
            resealed["package_facts"][first:first] = rows
            with self.subTest(invented=label), self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
                self.readback(resealed, workflow_members=scope)

    def test_copyright_inside_a_longer_word_opens_no_notice(self):
        for clause, named in (
            # The notice marker is the word copyright alone. Inside a longer word it opens no
            # notice, so the whole clause is one text under the whole-match rule.
            (b"MIT copyrighted material", False),
            (b"MIT Copyrighted material", False),
            (b"MIT copyrights reserved", False),
            (b"MIT Copyrighted A. Example", False),
            (b"copyrighted MIT", False),
            # Only a genuine notice bounds a resumed declaration.
            (b"Copyright A. Example. Licensed under MIT. Copyrighted B.", False),
            # The word alone, (c) and the sign still open a notice. The text before it stays
            # a clause, and a license named inside it stays inside it.
            (b"MIT Copyright A. Example", True),
            (b"MIT (c) A. Example", True),
            ("\u00a9 MIT Corporation. Licensed under MIT.".encode(), True),
            (b"Copyright A. MIT Corporation", False),
        ):
            with self.subTest(clause=clause):
                self.assert_clause_names_license(clause, named)

    def test_explicit_sentence_follows_a_run_of_whitespace(self):
        for clause, named in (
            # The declaration follows sentence punctuation and a run of spaces or tabs.
            (b"Copyright A. Example.  Licensed under MIT.", True),
            (b"Copyright A. Example.  SPDX-License-Identifier: MIT", True),
            (b"Copyright A. Example.   Licensed under the Apache-2.0 license.", True),
            (b"Copyright A. Example. \t SPDX-License-Identifier: Apache-2.0", True),
            (b"Copyright A. Example.\t\tLicensed under MIT.", True),
            (b"Copyright A. Example.\t \tSPDX-License-Identifier: MIT", True),
            # One space or one tab, as before.
            (b"Copyright A. Example. Licensed under MIT.", True),
            (b"Copyright A. Example. SPDX-License-Identifier: MIT", True),
            (b"Copyright A. Example.\tLicensed under MIT.", True),
            # Without sentence punctuation, without whitespace after it, or after other
            # punctuation, nothing resumes.
            (b"Copyright A. Example\t \tSPDX-License-Identifier: MIT", False),
            (b"Copyright A. Example.Licensed under MIT.", False),
            (b"Copyright A. Example.SPDX-License-Identifier: MIT", False),
            (b"Copyright A. Example, Licensed under MIT", False),
            (b"Copyright A. Example - Licensed under MIT", False),
            # A capitalized phrase inside the sentence resumes nothing.
            (b"Copyright A. Example.  Not Licensed under MIT.", False),
            # The resumed declaration is still a whole match.
            (b"Copyright A. Example.  Licensed under MIT support team", False),
            (b"Copyright A. Example.  SPDX-License-Identifier: MIT Corporation", False),
        ):
            with self.subTest(clause=clause):
                self.assert_clause_names_license(clause, named)

    def test_next_notice_bounds_the_resumed_declaration(self):
        for clause, named in (
            # A notice that follows the explicit sentence bounds its declaration, so the
            # fact stays. The second notice is read as a notice in its turn.
            (b"Copyright A. Example. Licensed under MIT. Copyright B.", True),
            (b"Copyright A. Example.  Licensed under MIT. Copyright B.", True),
            (b"Copyright A. Example. SPDX-License-Identifier: MIT. Copyright B.", True),
            (b"Copyright A. Example. Licensed under MIT. (c) B.", True),
            ("\u00a9 A. Example. Licensed under MIT. \u00a9 B.".encode(), True),
            (b"Copyright A. Example. Licensed under MIT. Copyright B. Licensed under Apache-2.0.", True),
            (b"Copyright A. Example. Licensed under MIT. Copyright B; All rights reserved", True),
            (b"Copyright A. Example. Licensed under MIT. Copyright B. All rights reserved.", True),
            # The first explicit sentence ends the notice. Its declaration is the whole remainder
            # up to the next notice or to the end of the segment. A later sentence restarts
            # nothing, and a semicolon after it bounds nothing.
            (b"Copyright A. Example. Licensed under the foo. Licensed under MIT.", False),
            (b"Copyright A. Example. Licensed under MIT; support team. Licensed under MIT.", False),
            (b"Copyright A. Example. Licensed under MIT; support team", False),
            (b"Copyright A. Example. Licensed under the foo; MIT", False),
            # The next notice bounds the declaration and is a notice in its turn. Its own explicit
            # sentence can name the license when the first names none.
            (b"Copyright A. Example. Licensed under the foo. Copyright B. Licensed under MIT.", True),
            (b"Copyright A. Example. Licensed under MIT; support team. Copyright B. Licensed under MIT.", True),
            # A semicolon ends a notice while no explicit sentence has resumed. The text after it
            # stays a clause.
            (b"Copyright A. Example. Licensed under the foo. Copyright B; MIT", True),
            # A license named only inside the following notice stays inside it.
            (b"Copyright A. Example. Licensed under the foo. Copyright B. MIT", False),
            # The bounded declaration is still a whole match.
            (b"Copyright A. Example. Licensed under MIT Corporation. Copyright B.", False),
        ):
            with self.subTest(clause=clause):
                self.assert_clause_names_license(clause, named)

    def test_readback_refuses_resealed_fact_of_copyright_inside_a_longer_word(self):
        member, page = SDK_MEMBER, "ui/notice.js"
        banner = b"/*! fixture-ui v1.2.4 | MIT copyrighted material */"
        header = b"/** @license fixture-ui v1.2.4 | MIT copyrighted material */"
        package_tag = b"/** @package fixture-ui */"
        # The explicit @package tag and the helper's own header stay the only facts.
        self.files[page] = b"\n".join((banner, header, package_tag, b"\nconst notice = true;\n"))
        self.files[member] = HELPER_LICENSE + b"\n" + SDK_SOURCE
        self.raw = pack(self.files)
        self.replace(self.raw)
        scope = SCOPE + (page, member)
        receipt = self.inspect(workflow_members=scope)
        self.assertEqual(receipt, self.readback(receipt, workflow_members=scope))
        self.assertCountEqual(
            [(row["source"]["member_id"], row["name"], row["version"], row["kind"])
             for row in receipt["package_facts"]],
            [(page, "fixture-ui", "AUSENTE", "banner"),
             (member, "fixture-sdk-helper", "2.0.0", "license_header")],
        )
        tagged = next(row for row in receipt["package_facts"] if row["kind"] == "banner")
        self.assert_location(tagged, page, package_tag)
        helper = next(row for row in receipt["package_facts"] if row["name"] == "fixture-sdk-helper")
        self.assert_location(helper, member, HELPER_LICENSE)
        # Either comment would cite its own bytes as fixture-ui 1.2.4. Neither fact reopens,
        # alone or together.
        invented = [
            {**self.cited(tagged, page, comment), "version": "1.2.4", "kind": kind}
            for comment, kind in ((banner, "banner"), (header, "license_header"))
        ]
        first = receipt["package_facts"].index(tagged)
        for label, rows in (
            [(f"alone_{index}", [fact]) for index, fact in enumerate(invented)]
            + [("together_in_source_order", invented)]
        ):
            resealed = copy.deepcopy(receipt)
            resealed["package_facts"][first:first] = rows
            with self.subTest(invented=label), self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
                self.readback(resealed, workflow_members=scope)

    def test_readback_refuses_omitted_resumed_declaration_facts(self):
        member, page = SDK_MEMBER, "ui/notice.js"
        spaced = b"/*! fixture-ui v1.2.4 | Copyright A. Example.  Licensed under MIT. */"
        identifier = b"/** @license fixture-ui v1.2.4 | Copyright A. Example.  SPDX-License-Identifier: MIT */"
        consecutive = b"/*! fixture-ui v1.2.4 | Copyright A. Example. Licensed under MIT. Copyright B. */"
        package_tag = b"/** @package fixture-ui */"
        retained = (spaced, identifier, consecutive)
        self.files[page] = b"\n".join((*retained, package_tag, b"\nconst notice = true;\n"))
        self.files[member] = HELPER_LICENSE + b"\n" + SDK_SOURCE
        self.raw = pack(self.files)
        self.replace(self.raw)
        scope = SCOPE + (page, member)
        receipt = self.inspect(workflow_members=scope)
        self.assertEqual(receipt, self.readback(receipt, workflow_members=scope))
        self.assertCountEqual(
            [(row["source"]["member_id"], row["name"], row["version"], row["kind"])
             for row in receipt["package_facts"]],
            [(page, "fixture-ui", "1.2.4", "banner"), (page, "fixture-ui", "1.2.4", "license_header"),
             (page, "fixture-ui", "1.2.4", "banner"), (page, "fixture-ui", "AUSENTE", "banner"),
             (member, "fixture-sdk-helper", "2.0.0", "license_header")],
        )
        # Each retained comment cites its own bytes with fixture-ui 1.2.4.
        for comment in retained:
            fact = next(row for row in receipt["package_facts"] if row["name"] == "fixture-ui"
                        and row["source"]["member_offset"] == self.files[page].index(comment))
            self.assert_location(fact, page, comment)
        # The readback rebuilds each fact. A receipt that omits one does not reopen.
        for label, comment in zip(("spaced_run", "spdx_identifier", "consecutive_notice"), retained):
            resealed = copy.deepcopy(receipt)
            resealed["package_facts"].remove(next(
                row for row in resealed["package_facts"] if row["name"] == "fixture-ui"
                and row["source"]["member_offset"] == self.files[page].index(comment)))
            with self.subTest(omitted=label), self.assertRaisesRegex(PackageRefusal, "^receipt_readback_mismatch$"):
                self.readback(resealed, workflow_members=scope)
