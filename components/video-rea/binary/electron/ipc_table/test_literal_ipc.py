# SPDX-License-Identifier: AGPL-3.0-only
"""Independent source-byte and receipt controls for the fixture-only IPC view."""

import copy
import json
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from .. import encode_package_receipt, inspect_package, verify_package_receipt
from ..static_js import JS_SUFFIXES, MAX_SOURCE_BYTES, _brackets, _scan
from ..test_package import FIXTURE_EXAMPLE, LV_ELECTRON_STATIC, SCOPE, fixture_files, pack
from . import PackageRefusal, _block_ends, _parents, _statement_end, inspect, reopen

HERE = Path(__file__).resolve().parent
VIEW = "literal_ipc"
PRELOAD = "private/preload.js"
RENDERER = "private/renderer.mjs"
MAIN = "private/main.cjs"
WINDOW = "private/window.mjs"
WINDOW_IMPORT = b"import { BrowserWindow } from 'electron'"
WINDOW_DECL = b"const win = new BrowserWindow()"
WINDOW_SEND = b"win.webContents.send('status', value)"
WINDOW_OPERATION = "BrowserWindow.webContents.send"
PRELOAD_DECL = b"const { contextBridge, ipcRenderer } = require('electron')"
RENDERER_DECL = b"import { ipcRenderer as renderer } from 'electron'"
MAIN_DECL = b"const ipcMain = require('electron').ipcMain"
INVOKE = b"ipcRenderer.invoke('fixture:shared')"
SEND = b"renderer.send('fixture:shared', value)"
BRIDGE = b"contextBridge.exposeInMainWorld('fixtureApi', {})"
HANDLE = b"ipcMain.handle('fixture:shared', handler)"
ON = b"ipcMain.on('fixture:shared', handler)"

SOURCES = {
    PRELOAD: (b"/* fixture \xc3\xa9 */\n" + PRELOAD_DECL + b";\n"
              + BRIDGE + b";\n" + INVOKE + b";\n" + INVOKE + b";\n"
              + b"ipcRenderer.invoke('only-for-invoke');\n"),
    RENDERER: (RENDERER_DECL + b";\n" + SEND + b";\n" + SEND + b";\n"
               + b"renderer.invoke('fixture:shared');\n"),
    MAIN: (MAIN_DECL + b";\nconst path = require('node:path');\n"
           + HANDLE + b";\n" + ON + b";\n" + ON + b";\n"
           + b"ipcMain.on('only-for-invoke', handler);\n"),
    "outside.js": b"const { ipcMain } = require('electron'); ipcMain.on('outside', handler);\n",
}


def digest(raw):
    return sha256(raw).hexdigest()


class LiteralIPCTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.path = self.root / "owned.asar"
        self.write_archive(SOURCES)

    def write_archive(self, sources):
        self.sources = sources
        self.members = [name for name in sources if name != "outside.js"]
        self.raw = pack(sources)
        self.path.write_bytes(self.raw)
        self.arguments = {"package_sha256": digest(self.raw), "members": self.members, "view": VIEW}

    def inspect(self, **changes):
        return inspect(self.path, **(self.arguments | changes))

    def reopen(self, receipt, **changes):
        encoded = encode_package_receipt(receipt)
        arguments = self.arguments | {"receipt_bytes": encoded, "receipt_sha256": digest(encoded)}
        return reopen(self.path, **(arguments | changes))

    def assert_refuses(self, code, call, *args, **kwargs):
        with self.assertRaises(PackageRefusal) as error:
            call(*args, **kwargs)
        self.assertEqual(error.exception.code, code)

    def assert_source(self, location, member, expected, start):
        self.assertEqual(location["member_id"], member)
        self.assertEqual(location["member_offset"], start)
        span = location["range"]
        self.assertEqual(span["length"], len(expected))
        self.assertEqual(span["sha256"], digest(expected))
        package = self.path.read_bytes()
        header_size = 8 + int.from_bytes(package[4:8], "little")
        names = list(self.sources)
        member_offset = header_size + sum(len(self.sources[name]) for name in names[:names.index(member)])
        member_bytes = package[member_offset:member_offset + len(self.sources[member])]
        self.assertEqual(member_bytes, self.sources[member])
        self.assertEqual(location["member_sha256"], digest(member_bytes))
        self.assertEqual(span["offset"], member_offset + start)
        self.assertEqual(package[span["offset"]:span["offset"] + span["length"]], expected)

    def assert_occurrence(self, row, operation, label, member, occurrence, declaration, after=0):
        self.assertEqual(row["operation"], operation)
        self.assertEqual(row["label"], label)
        self.assertEqual(row["package_sha256"], self.arguments["package_sha256"])
        self.assert_source(row["source"], member, occurrence, self.sources[member].index(occurrence, after))
        syntax = "import" if declaration.startswith(b"import ") else "require"
        self.assertEqual(row["declaration"]["syntax"], syntax)
        self.assert_source(
            row["declaration"]["source"], member, declaration, self.sources[member].index(declaration),
        )

    def assert_window_source(self, location, snippet):
        self.assert_source(location, WINDOW, snippet, self.sources[WINDOW].index(snippet))

    def expected_fixture_location(self, member, snippet):
        raw = self.sources[member]
        start = raw.index(snippet)
        package = self.path.read_bytes()
        # These regressions pack a single member at the payload start.
        offset = 8 + int.from_bytes(package[4:8], "little") + start
        self.assertEqual(package[offset:offset + len(snippet)], snippet)
        return {
            "member_id": member, "member_sha256": digest(raw), "member_offset": start,
            "range": {"offset": offset, "length": len(snippet), "sha256": digest(snippet)},
        }

    def expected_window_send(self, call, *, label=None, reason=None, declaration=None):
        row = {
            "operation": WINDOW_OPERATION, "package_sha256": digest(self.raw),
            "source": self.expected_fixture_location(WINDOW, call),
        }
        if reason is None:
            row.update(label=label, direction="main_to_renderer")
        else:
            row["reason"] = reason
        if declaration is not None:
            row["declaration"] = {
                "syntax": "const", "source": self.expected_fixture_location(WINDOW, declaration),
            }
            row["constructor_import"] = self.expected_fixture_location(WINDOW, WINDOW_IMPORT)
        return row

    def test_main_sender_spans_and_fixture_readback(self):
        raw = b"/* \xc3\xa9 */\n" + WINDOW_IMPORT + b";\n" + WINDOW_DECL + b";\n" + WINDOW_SEND + b";"
        # Give the same channel a legacy correspondence to check that the sender adds no edge.
        self.write_archive({
            WINDOW: raw,
            MAIN: MAIN_DECL + b"; ipcMain.on('status', handler);",
            PRELOAD: PRELOAD_DECL + b"; ipcRenderer.send('status', value);",
        })
        receipt = self.inspect()
        self.assertEqual(receipt["schema"], "rea.electron.literal_ipc/v1")
        self.assertEqual((receipt["origin"], receipt["input_origin"], receipt["profile"]),
                         ("private", "fixture", "offline_fixture"))
        self.assertIs(receipt["promotion"], False)
        self.assertEqual(receipt["live_status"], "LIVE_EXECUTION_PARKED")
        table = receipt["ipc_table"]
        sender, = table["main_senders"]
        self.assertEqual(set(sender), {"operation", "direction", "label", "package_sha256",
                                       "source", "declaration", "constructor_import"})
        self.assertEqual(sender["operation"], WINDOW_OPERATION)
        self.assertEqual(sender["direction"], "main_to_renderer")
        self.assertEqual(sender["label"], "status")
        self.assertEqual(sender["package_sha256"], digest(self.raw))
        self.assert_window_source(sender["source"], WINDOW_SEND)
        self.assertEqual(set(sender["declaration"]), {"syntax", "source"})
        self.assertEqual(sender["declaration"]["syntax"], "const")
        self.assert_window_source(sender["declaration"]["source"], WINDOW_DECL)
        self.assert_window_source(sender["constructor_import"], WINDOW_IMPORT)
        self.assertEqual(receipt["unresolved"], [])
        self.assertEqual(table["correspondence"], [
            {"channel": "status", "renderer_operation": "ipcRenderer.send", "renderer_rows": [0],
             "main_operation": "ipcMain.on", "main_rows": [0]},
        ])
        self.assertEqual(self.reopen(receipt), receipt)
        self.assert_refuses("LIVE_EXECUTION_PARKED", self.inspect, view="live")
        self.assert_refuses("LIVE_EXECUTION_PARKED", self.reopen, receipt, view="live")
        self.assert_refuses("LIVE_EXECUTION_PARKED", self.reopen, receipt | {"origin": "live"})

    def test_main_sender_unresolved_bindings_and_nonliteral_channel(self):
        computed = b"win.webContents.send(channels.status, value)"
        shadow_window = b"win.webContents.send('shadow-window', value)"
        shadow_constructor = b"inner.webContents.send('shadow-constructor', value)"
        mutable_let = b"floating.webContents.send('let', value)"
        mutable_var = b"legacy.webContents.send('var', value)"
        scoped_var = b"scoped.webContents.send('scoped-var', value)"
        raw = (
            WINDOW_IMPORT + b";\n" + WINDOW_DECL + b";\n" + computed + b";\n"
            b"function shadowWindow(win) { " + shadow_window + b"; }\n"
            b"function shadowConstructor(BrowserWindow) { const inner = new BrowserWindow(); "
            + shadow_constructor + b"; }\n"
            b"let floating = new BrowserWindow(); " + mutable_let + b";\n"
            b"var legacy = new BrowserWindow(); " + mutable_var + b";\n"
            b"function mutableScope() { boot()\n{ if (choice) { var scoped = new BrowserWindow(); } } "
            + scoped_var + b"; }\n"
            b"function otherScope() { const scoped = fake; scoped.webContents.send('unrelated-scope', value); }\n"
            b"const other = new OtherWindow(); other.webContents.send('lookalike', value);\n"
            b"owner.win.webContents.send('property-lookalike', value);\n"
        )
        self.write_archive({WINDOW: raw})
        receipt = self.inspect()
        self.assertNotIn("main_senders", receipt["ipc_table"])
        self.assertEqual(receipt["ipc_table"]["correspondence"], [])
        self.assertEqual(receipt["opaque"], [])
        cases = (
            (computed, "nonliteral_name"),
            (shadow_window, "unresolved_binding"),
            (shadow_constructor, "unresolved_binding"),
            (mutable_let, "unresolved_binding"),
            (mutable_var, "unresolved_binding"),
            (scoped_var, "unresolved_binding"),
        )
        self.assertEqual(len(receipt["unresolved"]), len(cases))
        for row, (snippet, reason) in zip(receipt["unresolved"], cases):
            with self.subTest(snippet=snippet):
                expected_keys = {"operation", "package_sha256", "source", "reason"}
                if reason == "nonliteral_name":
                    expected_keys.update(("declaration", "constructor_import"))
                    self.assertEqual(row["declaration"]["syntax"], "const")
                    self.assert_window_source(row["declaration"]["source"], WINDOW_DECL)
                    self.assert_window_source(row["constructor_import"], WINDOW_IMPORT)
                self.assertEqual(set(row), expected_keys)
                self.assertEqual(row["operation"], WINDOW_OPERATION)
                self.assertEqual(row["package_sha256"], digest(self.raw))
                self.assertEqual(row["reason"], reason)
                self.assert_window_source(row["source"], snippet)
        self.assertEqual(self.reopen(receipt), receipt)

    def test_main_sender_computed_channel_reads_its_receiver(self):
        call = b"win.webContents.send(win.id, value)"
        self.write_archive({WINDOW: WINDOW_IMPORT + b";\n" + WINDOW_DECL + b";\n" + call + b";\n"})
        receipt = self.inspect()
        self.assertEqual(receipt["unresolved"], [
            self.expected_window_send(call, reason="nonliteral_name", declaration=WINDOW_DECL),
        ])
        self.assertNotIn("main_senders", receipt["ipc_table"])
        self.assertEqual(self.reopen(receipt), receipt)

    def test_main_sender_after_ordinary_receiver_method_call(self):
        raw = WINDOW_IMPORT + b";\n" + WINDOW_DECL + b";\nwin.show();\n" + WINDOW_SEND + b";\n"
        self.write_archive({WINDOW: raw})
        receipt = self.inspect()
        self.assertEqual(receipt["ipc_table"].get("main_senders"), [
            self.expected_window_send(WINDOW_SEND, label="status", declaration=WINDOW_DECL),
        ])
        self.assertEqual(receipt["unresolved"], [])
        self.assertEqual(self.reopen(receipt), receipt)

    def test_main_sender_bare_declarations_shadow_only_their_scope(self):
        outer = b"win.webContents.send('outer')"
        inner = b"win.webContents.send('shadow')"
        prefix = WINDOW_IMPORT + b";\n" + WINDOW_DECL + b";\n" + outer + b";\n"
        for declaration in (
            b"let win\n[].forEach(noop);\n",
            b"{ var win\n[].forEach(noop); }\n",
            b"let ready=true\n{ var win\n[].forEach(noop); }\n",
        ):
            with self.subTest(declaration=declaration):
                self.write_archive({WINDOW: prefix + b"function example() {\n" + declaration + inner + b";\n}"})
                receipt = self.inspect()
                self.assertEqual(receipt["ipc_table"].get("main_senders"), [
                    self.expected_window_send(outer, label="outer", declaration=WINDOW_DECL),
                ])
                self.assertEqual(receipt["unresolved"], [
                    self.expected_window_send(inner, reason="unresolved_binding"),
                ])
                self.assertEqual(self.reopen(receipt), receipt)

                promoted = copy.deepcopy(receipt)
                promoted["unresolved"].clear()
                promoted["ipc_table"]["main_senders"].append(
                    self.expected_window_send(inner, label="shadow", declaration=WINDOW_DECL),
                )
                omitted = copy.deepcopy(receipt)
                del omitted["ipc_table"]["main_senders"]
                for mutation in (promoted, omitted):
                    self.assert_refuses("receipt_readback_mismatch", self.reopen, mutation)

    def test_main_sender_let_after_semicolon_free_statement(self):
        self.assert_main_sender_let_after_semicolon_free_statement(b"true")

    def test_main_sender_let_after_keyword_property_access(self):
        for initializer in (b"settings.default", b"settings?.default", b"settings.new"):
            with self.subTest(initializer=initializer):
                self.assert_main_sender_let_after_semicolon_free_statement(initializer)

    def assert_main_sender_let_after_semicolon_free_statement(self, initializer):
        outer = b"win.webContents.send('outer')"
        inner = b"win.webContents.send('shadow')"
        prefix = WINDOW_IMPORT + b";\n" + WINDOW_DECL + b";\n" + outer + b";\n"
        block = b"function example(){let ready=" + initializer + b"\n{let win\n[].forEach(noop);"
        for close_block in (b"", b"}"):
            with self.subTest(outside=bool(close_block)):
                suffix = b";}" if close_block else b";}}"
                self.write_archive({WINDOW: prefix + block + close_block + inner + suffix})
                receipt = self.inspect()
                resolved = [self.expected_window_send(outer, label="outer", declaration=WINDOW_DECL)]
                if close_block:
                    resolved.append(self.expected_window_send(inner, label="shadow", declaration=WINDOW_DECL))
                    unresolved = []
                else:
                    unresolved = [self.expected_window_send(inner, reason="unresolved_binding")]
                self.assertEqual(receipt["ipc_table"].get("main_senders"), resolved)
                self.assertEqual(receipt["unresolved"], unresolved)
                self.assertEqual(self.reopen(receipt), receipt)

                if not close_block:
                    promoted = copy.deepcopy(receipt)
                    promoted["unresolved"].clear()
                    promoted["ipc_table"]["main_senders"].append(
                        self.expected_window_send(inner, label="shadow", declaration=WINDOW_DECL),
                    )
                    self.assert_refuses("receipt_readback_mismatch", self.reopen, promoted)

    def test_renderer_let_after_semicolon_free_statement(self):
        declaration = b"import { ipcRenderer } from 'electron'"
        outer = b"ipcRenderer.send('outer')"
        inner = b"ipcRenderer.send('shadow')"
        prefix = declaration + b";\n" + outer + b";\n"
        for binding in (b"let ipcRenderer=fake;\n", b"let ipcRenderer\n[].forEach(noop);"):
            for close_block in (b"", b"}"):
                with self.subTest(binding=binding, outside=bool(close_block)):
                    suffix = b";}" if close_block else b";}}"
                    raw = prefix + b"function example(){let ready=true\n{" + binding + close_block + inner + suffix
                    self.write_archive({RENDERER: raw})
                    receipt = self.inspect()
                    channels = receipt["ipc_table"]["renderer_channels"]
                    expected_labels = ["outer", "shadow"] if close_block else ["outer"]
                    self.assertEqual([row["label"] for row in channels], expected_labels)
                    self.assert_occurrence(channels[0], "ipcRenderer.send", "outer", RENDERER, outer, declaration)
                    if close_block:
                        self.assert_occurrence(channels[1], "ipcRenderer.send", "shadow", RENDERER, inner, declaration)
                        self.assertEqual(receipt["unresolved"], [])
                    else:
                        unresolved, = receipt["unresolved"]
                        self.assertEqual(unresolved["reason"], "unresolved_binding")
                        self.assertEqual(unresolved["operation"], "ipcRenderer.send")
                        self.assert_source(unresolved["source"], RENDERER, inner, raw.index(inner))
                        promoted = copy.deepcopy(receipt)
                        promoted["unresolved"].clear()
                        promoted["ipc_table"]["renderer_channels"].append(
                            channels[0] | {"label": "shadow", "source": unresolved["source"]},
                        )
                        self.assert_refuses("receipt_readback_mismatch", self.reopen, promoted)
                    self.assertEqual(self.reopen(receipt), receipt)

    def test_contextual_initializer_shadowing(self):
        for braced in (True, False):
            with self.subTest(braced=braced):
                self.assert_contextual_initializer_shadowing(braced=braced)

    def assert_contextual_initializer_shadowing(self, *, braced):
        renderer_import = b"import { ipcRenderer } from 'electron'"
        receivers = (
            (WINDOW, b"win", b"win.webContents.send", WINDOW_OPERATION,
             "main_senders", WINDOW_IMPORT + b";\n" + WINDOW_DECL, WINDOW_DECL),
            (RENDERER, b"ipcRenderer", b"ipcRenderer.send", "ipcRenderer.send",
             "renderer_channels", renderer_import, renderer_import),
        )
        for member, receiver, sender, operation, group, declarations, declaration in receivers:
            outer = sender + b"('outer')"
            inner = sender + b"('shadow')"
            for parameter in (b"of", b"as", b"assert"):
                start = (declarations + b";\n" + outer + b";\nfunction example(" + parameter
                         + b") {\nlet ready=" + parameter + b"\n")
                if braced:
                    start += b"{\n"
                start += b"let " + receiver + b"\n[].forEach(noop);\n"
                end = b"}\n" if braced else b""
                for outside in (False, True):
                    with self.subTest(receiver=receiver, parameter=parameter, outside=outside):
                        call = inner + b";\n"
                        placement = b"}\n" + call if outside else call + b"}\n"
                        raw = start + placement + end
                        self.write_archive({member: raw})
                        receipt = self.inspect()
                        resolved = receipt["ipc_table"][group]
                        expected = [(outer, "outer"), (inner, "shadow")] if outside else [(outer, "outer")]
                        self.assertEqual(len(resolved), len(expected))
                        for row, (snippet, label) in zip(resolved, expected):
                            if member == WINDOW:
                                self.assertEqual(row, self.expected_window_send(
                                    snippet, label=label, declaration=declaration,
                                ))
                            else:
                                self.assert_occurrence(row, operation, label, member, snippet, declaration)
                        self.assertEqual(self.reopen(receipt), receipt)
                        if outside:
                            self.assertEqual(receipt["unresolved"], [])
                            continue

                        unresolved, = receipt["unresolved"]
                        self.assertEqual(unresolved, {
                            "operation": operation, "package_sha256": self.arguments["package_sha256"],
                            "reason": "unresolved_binding", "source": unresolved["source"],
                        })
                        self.assert_source(unresolved["source"], member, inner, raw.index(inner))
                        promoted = copy.deepcopy(receipt)
                        promoted["unresolved"].clear()
                        promoted["ipc_table"][group].append(
                            resolved[0] | {"label": "shadow", "source": unresolved["source"]},
                        )
                        self.assert_refuses("receipt_readback_mismatch", self.reopen, promoted)

    def test_loop_header_bindings_shadow_only_the_loop(self):
        renderer_import = b"import { ipcRenderer } from 'electron'"
        receivers = (
            (WINDOW, b"win", b"win.webContents.send", WINDOW_OPERATION,
             "main_senders", WINDOW_IMPORT + b";\n" + WINDOW_DECL, WINDOW_DECL),
            (RENDERER, b"ipcRenderer", b"ipcRenderer.send", "ipcRenderer.send",
             "renderer_channels", renderer_import, renderer_import),
        )
        loops = (
            (b"for", b"of", "for-of"),
            (b"for", b"in", "for-in"),
            (b"for await", b"of", "for-await-of"),
        )
        for member, receiver, sender, operation, group, declarations, declaration in receivers:
            before = sender + b"('before')"
            after = sender + b"('after')"
            following = after + b";"
            for keyword, separator, label in loops:
                inner = sender + b"('" + label.encode("ascii") + b"')"
                alternate = sender + b"('alternate')"
                bodies = (
                    ("braced", b"{ " + inner + b"; }", (inner,), following),
                    ("single line", inner + b";", (inner,), following),
                    ("implicit semicolon", b"\n" + inner, (inner,), following),
                    ("standalone block follows", inner, (inner,), b"{ " + following + b" }"),
                    ("conditional", b"if (ready) " + inner + b"; else " + alternate + b";",
                     (inner, alternate), following),
                    ("do while", b"do " + inner + b"; while (ready);", (inner,), following),
                    ("try finally", b"try { " + inner + b"; } finally { " + alternate + b"; }",
                     (inner, alternate), following),
                    ("nested loop", b"for (const item of more) " + inner + b";", (inner,), following),
                    ("var binding on next line", b"var\nseen = " + inner + b";", (inner,), following),
                    ("unary statement follows", inner, (inner,), b"!" + following),
                    ("inequality continues before unary statement", inner + b"\n!== " + alternate,
                     (inner, alternate), b"!" + following),
                )
                function = b"async function example() {\n" if keyword == b"for await" else b"function example() {\n"
                for binding in (b"const", b"let"):
                    header = keyword + b" (" + binding + b" " + receiver + b" " + separator + b" items) "
                    for layout, body, inner_calls, next_statement in bodies:
                        with self.subTest(receiver=receiver, loop=label, binding=binding, body=layout):
                            raw = (declarations + b";\n" + function + before + b";\n" + header + body
                                   + b"\n" + next_statement + b"\n}\n")
                            self.write_archive({member: raw})
                            receipt = self.inspect()
                            resolved = receipt["ipc_table"].get(group, [])
                            self.assertEqual([row["label"] for row in resolved], ["before", "after"])
                            for row, snippet, outer_label in zip(resolved, (before, after), ("before", "after")):
                                if member == WINDOW:
                                    self.assertEqual(row, self.expected_window_send(
                                        snippet, label=outer_label, declaration=declaration,
                                    ))
                                else:
                                    self.assert_occurrence(row, operation, outer_label, member, snippet, declaration)
                            self.assertEqual(len(receipt["unresolved"]), len(inner_calls))
                            for row, call in zip(receipt["unresolved"], inner_calls):
                                self.assertEqual(row, {
                                    "operation": operation, "package_sha256": self.arguments["package_sha256"],
                                    "reason": "unresolved_binding", "source": row["source"],
                                })
                                self.assert_source(row["source"], member, call, raw.index(call))
                            self.assertEqual(self.reopen(receipt), receipt)

                            promoted = copy.deepcopy(receipt)
                            false_row = promoted["unresolved"].pop(0)
                            promoted["ipc_table"][group].insert(1, resolved[0] | {
                                "label": label, "source": false_row["source"],
                            })
                            self.assert_refuses("receipt_readback_mismatch", self.reopen, promoted)

    def test_postfix_updates_end_unbraced_for_of_bodies(self):
        renderer_import = b"import { ipcRenderer } from 'electron'"
        receivers = (
            (WINDOW, b"win", b"win.webContents.send", WINDOW_OPERATION,
             "main_senders", WINDOW_IMPORT + b";\n" + WINDOW_DECL),
            (RENDERER, b"ipcRenderer", b"ipcRenderer.send", "ipcRenderer.send",
             "renderer_channels", renderer_import),
        )
        for member, receiver, sender, operation, group, declarations in receivers:
            inner = sender + b"('inner')"
            after = sender + b"('after')"
            updates = (b"++", b"--")
            statements = [
                (inner + b", " + operand + update, after)
                for operand in (b"counter", b"(counter)", b"counters[0]", b"obj.return", b"of")
                for update in updates
            ]
            statements.extend(
                (inner + b", counter" + update, opening + after + closing)
                for update in updates
                for opening, closing in ((b"(", b")"), (b"[", b"]"))
            )
            continuations = (
                b"++\ncounter, " + inner + b";",
                b"--\ncounter, " + inner + b";",
                b"counter +\n" + inner + b";",
                b"counter +\n++\nother, " + inner + b";",
                b"counter + +\n" + inner + b";",
                b"return ++\ncounter, " + inner + b";",
                b"throw --\ncounter, " + inner + b";",
                b"void ++\ncounter, " + inner + b";",
                b"counter++\n+ " + inner + b";",
            )
            statements.extend((body, after) for body in continuations)
            for body, following in statements:
                with self.subTest(receiver=receiver, body=body, following=following):
                    raw = (declarations + b";\nfunction example(of) {\nfor (const " + receiver
                           + b" of items) " + body + b"\n" + following + b";\n}\n")
                    self.write_archive({member: raw})
                    receipt = self.inspect()
                    resolved = receipt["ipc_table"].get(group, [])
                    self.assertEqual([row["label"] for row in resolved], ["after"])
                    resolved, = resolved
                    if member == WINDOW:
                        self.assertEqual(resolved, self.expected_window_send(
                            after, label="after", declaration=WINDOW_DECL,
                        ))
                    else:
                        self.assert_occurrence(resolved, operation, "after", member, after, renderer_import)
                    self.assertEqual(len(receipt["unresolved"]), 1)
                    unresolved, = receipt["unresolved"]
                    self.assertEqual(unresolved, {
                        "operation": operation, "package_sha256": self.arguments["package_sha256"],
                        "reason": "unresolved_binding", "source": unresolved["source"],
                    })
                    self.assert_source(unresolved["source"], member, inner, raw.index(inner))
                    self.assertEqual(self.reopen(receipt), receipt)

                    promoted = copy.deepcopy(receipt)
                    promoted["unresolved"].clear()
                    promoted["ipc_table"][group].insert(0, resolved | {
                        "label": "inner", "source": unresolved["source"],
                    })
                    self.assert_refuses("receipt_readback_mismatch", self.reopen, promoted)

    def test_contextual_identifier_before_prefix_update(self):
        renderer_import = b"import { ipcRenderer } from 'electron'"
        receivers = (
            (RENDERER, b"ipcRenderer", b"ipcRenderer.send", "ipcRenderer.send",
             "renderer_channels", renderer_import),
            (WINDOW, b"win", b"win.webContents.send", WINDOW_OPERATION,
             "main_senders", WINDOW_IMPORT + b";\n" + WINDOW_DECL),
        )
        for member, receiver, sender, operation, group, declarations in receivers:
            inner = sender + b"('inner')"
            after = sender + b"('after')"
            for update in (b"++", b"--"):
                following = b"\n" + update + b"counter, " + after
                cases = (
                    ("contextual", b"of", inner + b", of" + following, (inner,), True),
                    ("ordinary", b"ordinary", inner + b", ordinary" + following, (inner,), True),
                    ("void", b"of", inner + b", void" + following, (inner, after), False),
                    ("return", b"of", b"return " + update + b"\ncounter, " + inner + b";\n" + after,
                     (inner,), True),
                    ("throw", b"of", b"throw " + update + b"\ncounter, " + inner + b";\n" + after,
                     (inner,), True),
                    ("return_line_break", b"of", b"return" + following, (), True),
                )
                for case, parameter, body, unresolved_calls, resolves_after in cases:
                    with self.subTest(receiver=receiver, update=update, case=case):
                        raw = (declarations + b";\nfunction example(" + parameter + b", counter, items) {\n"
                               b"for (const " + receiver + b" of items) " + body + b";\n}\n")
                        self.write_archive({member: raw})
                        receipt = self.inspect()
                        self.assertEqual(receipt["opaque"], [])
                        resolved = receipt["ipc_table"].get(group, [])
                        self.assertEqual([row["label"] for row in resolved], ["after"] if resolves_after else [])
                        if resolves_after and member == WINDOW:
                            self.assertEqual(resolved, [
                                self.expected_window_send(after, label="after", declaration=WINDOW_DECL),
                            ])
                        elif resolves_after:
                            self.assert_occurrence(resolved[0], operation, "after", member, after, renderer_import)
                            self.assertNotIn("constructor_import", resolved[0])
                        self.assertEqual(len(receipt["unresolved"]), len(unresolved_calls))
                        for row, call in zip(receipt["unresolved"], unresolved_calls):
                            self.assertEqual(row, {
                                "operation": operation, "package_sha256": self.arguments["package_sha256"],
                                "reason": "unresolved_binding", "source": row["source"],
                            })
                            self.assert_source(row["source"], member, call, raw.index(call))
                        self.assertEqual(self.reopen(receipt), receipt)

                        if case == "contextual":
                            promoted = copy.deepcopy(receipt)
                            unresolved, = promoted["unresolved"]
                            promoted["unresolved"].clear()
                            promoted["ipc_table"][group].insert(0, resolved[0] | {
                                "label": "inner", "source": unresolved["source"],
                            })
                            self.assert_refuses("receipt_readback_mismatch", self.reopen, promoted)

    def test_restricted_return_ends_unbraced_for_of_body(self):
        renderer_import = b"import { ipcRenderer } from 'electron'"
        receivers = (
            (RENDERER, b"ipcRenderer", b"ipcRenderer.send", "ipcRenderer.send",
             "renderer_channels", renderer_import),
            (WINDOW, b"win", b"win.webContents.send", WINDOW_OPERATION,
             "main_senders", WINDOW_IMPORT + b";\n" + WINDOW_DECL),
        )
        for member, receiver, sender, operation, group, declarations in receivers:
            inner = sender + b"('inner')"
            after = sender + b"('after')"
            otherwise = sender + b"('else')"
            expression = b"+" + after + b";"
            else_arm = b"\nelse " + otherwise + b";\n" + after + b";"
            cases = (
                ("joined_comment", b"/*gap*/" + expression, (inner, after), False),
                ("split_comment", b"/*g\nap*/" + expression, (inner,), True),
                ("joined_plain", b" " + expression, (inner, after), False),
                ("split_plain", b"\n" + expression, (inner,), True),
                ("bare_else", else_arm, (inner, otherwise), True),
                ("semicolon_else", b";" + else_arm, (inner, otherwise), True),
                ("split_semicolon_else", b"\n;" + else_arm, (inner, otherwise), True),
                ("terminal", b"", (inner,), False),
            )
            for case, following, unresolved_calls, resolves_after in cases:
                with self.subTest(receiver=receiver, case=case):
                    raw = (declarations + b";\nfunction example(items) {\n"
                           b"for (const " + receiver + b" of items) if (" + inner + b") return"
                           + following + b"\n}\n")
                    self.write_archive({member: raw})
                    receipt = self.inspect()
                    self.assertEqual(receipt["opaque"], [])
                    binding = {"operation": operation, "package_sha256": digest(self.raw)}
                    unresolved = [
                        binding | {"reason": "unresolved_binding",
                                   "source": self.expected_fixture_location(member, call)}
                        for call in unresolved_calls
                    ]
                    self.assertEqual(receipt["unresolved"], unresolved)
                    self.assertEqual(self.reopen(receipt), receipt)

                    resolved = receipt["ipc_table"].get(group, [])
                    if case == "terminal":
                        self.assertEqual(resolved, [])
                        continue
                    if member == WINDOW:
                        expected_after = self.expected_window_send(after, label="after", declaration=WINDOW_DECL)
                    else:
                        expected_after = binding | {
                            "label": "after", "source": self.expected_fixture_location(member, after),
                            "declaration": {
                                "syntax": "import", "source": self.expected_fixture_location(member, renderer_import),
                            },
                        }
                    self.assertEqual(resolved, [expected_after] if resolves_after else [])

                    if case in {"joined_comment", "joined_plain"}:
                        promoted = copy.deepcopy(receipt)
                        promoted["unresolved"].pop()
                        promoted["ipc_table"][group] = [expected_after]
                        self.assert_refuses("receipt_readback_mismatch", self.reopen, promoted)
                    elif case in {"split_comment", "split_plain"}:
                        omitted = copy.deepcopy(receipt)
                        omitted["ipc_table"][group].clear()
                        self.assert_refuses("receipt_readback_mismatch", self.reopen, omitted)
                        demoted = copy.deepcopy(omitted)
                        demoted["unresolved"].append(binding | {
                            "reason": "unresolved_binding", "source": expected_after["source"],
                        })
                        self.assert_refuses("receipt_readback_mismatch", self.reopen, demoted)

        with self.subTest(case="return_at_token_limit"):
            raw = b"return"
            tokens, _, complete = _scan(raw)
            self.assertTrue(complete)
            words = [token.text for token in tokens]
            self.assertEqual(_statement_end(words, tokens, raw, {}, 0, len(words), {}), len(words))

    def test_only_statement_braces_host_lexical_blocks(self):
        constructor = b"import\n{ BrowserWindow } from 'electron'"
        renderer = b"const\n{ ipcRenderer }=require('electron')"
        declaration = b"const panel=new BrowserWindow()"
        send = b"panel.webContents.send('block')"
        channel = b"ipcRenderer.send('outer')"
        raw = (constructor + b";\n" + renderer + b";\n"
               b"function example() {\nlet\n{ win }=fake;\nlet ready=\n{ done: true };\n"
               b"let started=true\n{ " + declaration + b"; " + send + b"; }\n}\n"
               b"class Example\n{ m()\n{ work(); } }\n"
               b"class Derived extends Base\n{ n()\n{ noop(); } }\n" + channel + b";")
        self.write_archive({WINDOW: raw})
        receipt = self.inspect()
        senders = receipt["ipc_table"].get("main_senders", [])
        self.assertEqual([row["label"] for row in senders], ["block"])
        sender, = senders
        self.assert_window_source(sender["source"], send)
        self.assert_window_source(sender["declaration"]["source"], declaration)
        self.assert_window_source(sender["constructor_import"], constructor)
        row, = receipt["ipc_table"]["renderer_channels"]
        self.assert_occurrence(row, "ipcRenderer.send", "outer", WINDOW, channel, renderer)
        self.assertEqual(receipt["unresolved"], [])
        self.assertEqual(self.reopen(receipt), receipt)

        tokens, _, complete = _scan(raw)
        self.assertTrue(complete)
        closes = _brackets(tokens)
        self.assertIsNotNone(closes)
        words = [token.text for token in tokens]
        blocks, class_bodies = _block_ends(words, tokens, raw, closes, list(_parents(words, closes)))
        self.assertEqual(
            {tokens[index].start for index in blocks},
            {raw.index(snippet) for snippet in (b"{\nlet", b"{ const panel", b"{ work();", b"{ noop();")},
        )
        self.assertEqual(
            {tokens[index].start for index in class_bodies},
            {raw.index(b"{ m()"), raw.index(b"{ n()")},
        )

    def test_main_sender_const_initializer_read_and_assignment(self):
        prefix = WINDOW_IMPORT + b";\n" + WINDOW_DECL + b";\n"
        reassigned = b"win.webContents.send('reassigned', value)"
        for initializer, call in ((b"win", WINDOW_SEND), (b"win=other", reassigned)):
            with self.subTest(initializer=initializer):
                self.write_archive({WINDOW: prefix + b"const saved=" + initializer + b";\n" + call + b";"})
                receipt = self.inspect()
                if call == WINDOW_SEND:
                    self.assertEqual(receipt["ipc_table"].get("main_senders"), [
                        self.expected_window_send(call, label="status", declaration=WINDOW_DECL),
                    ])
                    self.assertEqual(receipt["unresolved"], [])
                else:
                    self.assertNotIn("main_senders", receipt["ipc_table"])
                    self.assertEqual(receipt["unresolved"], [
                        self.expected_window_send(call, reason="unresolved_binding"),
                    ])
                self.assertEqual(self.reopen(receipt), receipt)

    def test_main_sender_self_initializer_keeps_inner_binding_unresolved(self):
        inner = b"win.webContents.send('tdz', value)"
        raw = (WINDOW_IMPORT + b";\n" + WINDOW_DECL + b";\n"
               b"{ const win=win; " + inner + b"; }\n" + WINDOW_SEND + b";")
        self.write_archive({WINDOW: raw})
        receipt = self.inspect()
        self.assertEqual(receipt["ipc_table"].get("main_senders"), [
            self.expected_window_send(WINDOW_SEND, label="status", declaration=WINDOW_DECL),
        ])
        self.assertEqual(receipt["unresolved"], [
            self.expected_window_send(inner, reason="unresolved_binding"),
        ])
        self.assertEqual(self.reopen(receipt), receipt)

    def test_main_sender_uses_nearest_window_binding(self):
        parameter_call = b"win.webContents.send('parameter', value)"
        raw = (WINDOW_IMPORT + b";\nfunction f(win) { {\n"
               + WINDOW_DECL + b";\n" + WINDOW_SEND + b";\n} " + parameter_call + b"; }\n")
        self.write_archive({WINDOW: raw})
        receipt = self.inspect()
        self.assertEqual(receipt["ipc_table"].get("main_senders"), [
            self.expected_window_send(WINDOW_SEND, label="status", declaration=WINDOW_DECL),
        ])
        self.assertEqual(receipt["unresolved"], [
            self.expected_window_send(parameter_call, reason="unresolved_binding"),
        ])
        self.assertEqual(self.reopen(receipt), receipt)

    def test_main_sender_var_stays_inside_multiline_object_method(self):
        call = b"panel.webContents.send('mutable-method')"
        raw = (WINDOW_IMPORT + b";\nconst obj = { m()\n"
               b"{ var panel = new BrowserWindow(); " + call + b"; } };\n"
               b"function other(panel) { panel.webContents.send('other', value); }\n")
        self.write_archive({WINDOW: raw})
        receipt = self.inspect()
        self.assertEqual(receipt["unresolved"], [self.expected_window_send(call, reason="unresolved_binding")])
        self.assertNotIn("main_senders", receipt["ipc_table"])
        self.assertEqual(self.reopen(receipt), receipt)

    def test_main_sender_var_stays_inside_multiline_class_method(self):
        for header, preceding_member in (
            (b"class Example\n", b""),
            (b"class Example extends Base\n", b"other() {}\n"),
            (b"class Example extends decorate(Base)\n", b""),
        ):
            with self.subTest(header=header):
                self.assert_class_method_var_scope(header, preceding_member + b"m()")

    def test_main_sender_var_stays_inside_keyword_and_computed_class_methods(self):
        for signature in (b"if()", b"['method']()"):
            with self.subTest(signature=signature):
                self.assert_class_method_var_scope(b"class Example extends Base\n", signature)

    def assert_class_method_var_scope(self, header, signature):
        inner = b"panel.webContents.send('inside')"
        outer = b"panel.webContents.send('outside')"
        raw = (WINDOW_IMPORT + b";\n" + header + b"{ " + signature + b"\n"
               b"{ var panel=new BrowserWindow(); " + inner + b"; } }\n" + outer + b";")
        self.write_archive({WINDOW: raw})
        receipt = self.inspect()
        self.assertNotIn("main_senders", receipt["ipc_table"])
        self.assertEqual(receipt["unresolved"], [
            self.expected_window_send(inner, reason="unresolved_binding"),
        ])
        self.assertEqual(self.reopen(receipt), receipt)

    def test_main_sender_let_stays_inside_for_loop(self):
        header_call = b"panel.webContents.send('update')"
        call = b"panel.webContents.send('mutable')"
        for update in (b"", header_call):
            with self.subTest(update=update):
                raw = (WINDOW_IMPORT + b";\nfor (let panel = new BrowserWindow(); ok; "
                       + update + b") { " + call + b"; }\n"
                       b"function other(panel) { panel.webContents.send('outside', value); }\n")
                self.write_archive({WINDOW: raw})
                receipt = self.inspect()
                calls = (update, call) if update else (call,)
                self.assertEqual(receipt["unresolved"], [
                    self.expected_window_send(snippet, reason="unresolved_binding") for snippet in calls
                ])
                self.assertNotIn("main_senders", receipt["ipc_table"])
                self.assertEqual(self.reopen(receipt), receipt)

    def test_main_sender_in_catch_without_binding(self):
        call = b"panel.webContents.send('status')"
        declaration = b"const panel = new BrowserWindow()"
        raw = WINDOW_IMPORT + b";\ntry {} catch { " + declaration + b"; " + call + b"; }\n"
        self.write_archive({WINDOW: raw})
        receipt = self.inspect()
        self.assertEqual(receipt["ipc_table"].get("main_senders"), [
            self.expected_window_send(call, label="status", declaration=declaration),
        ])
        self.assertEqual(receipt["unresolved"], [])
        self.assertEqual(self.reopen(receipt), receipt)

    def test_main_sender_resealed_omission_and_shifted_span_refuse(self):
        declaration = b"const panel = new Window()"
        import_source = b"import { BrowserWindow as Window } from 'electron'"
        send = b"panel.webContents.send('status', value)"
        raw = import_source + b"\nfunction open() {\n" + declaration + b"\n" + send + b";\n" + send + b";\n}"
        self.write_archive({WINDOW: raw})
        honest = self.inspect()
        first, second = honest["ipc_table"]["main_senders"]
        self.assert_window_source(first["source"], send)
        self.assert_window_source(first["declaration"]["source"], declaration)
        self.assert_window_source(first["constructor_import"], import_source)
        self.assert_source(second["source"], WINDOW, send, raw.rindex(send))
        self.assertEqual(self.reopen(honest), honest)

        missing = copy.deepcopy(honest)
        del missing["ipc_table"]["main_senders"]
        shifted = copy.deepcopy(honest)
        shifted["ipc_table"]["main_senders"][0]["source"] = second["source"]
        for mutation in (missing, shifted):
            self.assert_refuses("receipt_readback_mismatch", self.reopen, mutation)

    def test_ipc_history_pins_and_b17_fixture_readback(self):
        result = json.loads((HERE / "UNIT_RESULT.json").read_bytes())
        unit_id = "IPC_RESTRICTED_RETURN_BODY_B25"
        parent_id = "IPC_COMMA_OF_BEFORE_UPDATE_B25"
        pinned_digests = {
            parent_id: "a10b3af07950f772e3352f51a8ba37eed898853032e490d7f79238dcf0462df5",
            "IPC_POSTFIX_LOOP_BOUNDARY_B24": "ca1b59df14ba3e8303f446a93e358dfa5442e4ea4e89f544d42203a9a578248b",
            "IPC_LOOP_HEADER_BINDINGS_B23": "0943d8463f9dad8231242ab35f21b82ff7dc302afb8fdd1b7277eaa67c19e44c",
            "IPC_CONTEXTUAL_OF_BINDING_B23": "1572d6b7088a0cb431f1215997f6d1feb529f5512e60ef0d837ece7bdecb91ed",
            "IPC_LET_STATEMENT_BLOCK_B22": "35116be1be4fe56823bb0fd74c9a1abdc48bd142698535742735416b63faff12",
            "IPC_WINDOW_DECLARATION_READ_B21": "83b9bac9040ff62f268f9dfa9970f262f1721ceec3180fa4a7bac799898ed06e",
            "ELECTRON_WEBCONTENTS_SEND_B20": "947b8c96ebaa7933f32d169178b7570eab77b4158a5dd00e2e0a74b81a4fab3f",
            "IPC_MEMBER_CALL_BLOCK_B19": "81322c495b147366d0c954a26ac89ad7b0b18e408d78a147f056d44a44c7e9f7",
            "ELECTRON_LITERAL_IPC_RECEIPT_B17": "0543454db41a455847213fabfc49ef96b0b0213ee6de0c3fe9a4c64e0b55b3ea",
            "IPC_LITERAL_RECEIVER_SCOPE_B18": "beabaf0366e31550084b1b25255b96218da2a5219619c63561ff73969e8d97d1",
        }
        expected_units = pinned_digests.keys() | {unit_id}
        receipts = {}
        pending = [result]
        while pending:
            entry = pending.pop()
            unit = entry["unit"]
            if unit in expected_units:
                self.assertNotIn(unit, receipts)
                receipts[unit] = entry
            pending.extend(entry.get("history", []))
        self.assertEqual(receipts.keys(), expected_units)

        current = receipts[unit_id]
        pinned_root = receipts[parent_id]
        self.assertEqual(current["history"], [pinned_root])
        self.assertEqual(current["tests_cmd"], pinned_root["tests_cmd"])
        for unit, pin in pinned_digests.items():
            ancestor = receipts[unit]
            canonical = (json.dumps(ancestor, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            self.assertEqual(digest(canonical), pin, unit)
            if "history" in ancestor:
                self.assertEqual(pinned_root["tests_cmd"], ancestor["tests_cmd"], unit)

        b17 = receipts["ELECTRON_LITERAL_IPC_RECEIPT_B17"]
        pins = b17["oracles"]["synthetic_receipt"]
        self.assertEqual(digest(self.path.read_bytes()), pins["package_sha256"])
        receipt = self.inspect(package_sha256=pins["package_sha256"])
        self.assertNotIn("main_senders", receipt["ipc_table"])
        self.assertEqual(digest(encode_package_receipt(receipt)), pins["receipt_sha256"])
        self.assertEqual(
            self.reopen(receipt, package_sha256=pins["package_sha256"], receipt_sha256=pins["receipt_sha256"]),
            receipt,
        )

    def test_exact_locations_and_distinct_operation_kinds_with_repeats(self):
        receipt = self.inspect()
        self.assertEqual(receipt["schema"], "rea.electron.literal_ipc/v1")
        self.assertEqual(receipt["view"], VIEW)
        self.assertEqual((receipt["origin"], receipt["input_origin"], receipt["profile"]),
                         ("private", "fixture", "offline_fixture"))
        self.assertIs(receipt["promotion"], False)
        self.assertEqual(receipt["live_status"], "LIVE_EXECUTION_PARKED")
        self.assertEqual(receipt["fact_semantics"], "static_correspondence")
        self.assertIn("runtime_execution", receipt["absent"])
        self.assertEqual(receipt["members"], sorted(self.members))
        self.assertEqual(receipt["unresolved"], [])
        self.assertEqual(receipt["opaque"], [])
        table = receipt["ipc_table"]
        self.assertEqual(len(table["bridge_keys"]), 1)
        self.assertEqual(len(table["renderer_channels"]), 6)
        self.assertEqual(len(table["main_handlers"]), 4)
        self.assert_occurrence(table["bridge_keys"][0], "contextBridge.exposeInMainWorld", "fixtureApi",
                               PRELOAD, BRIDGE, PRELOAD_DECL)
        repeated = (
            ("renderer_channels", "ipcRenderer.invoke", PRELOAD, INVOKE, PRELOAD_DECL),
            ("renderer_channels", "ipcRenderer.send", RENDERER, SEND, RENDERER_DECL),
            ("main_handlers", "ipcMain.on", MAIN, ON, MAIN_DECL),
        )
        for group, operation, member, snippet, declaration in repeated:
            with self.subTest(operation=operation):
                rows = [row for row in table[group] if row["operation"] == operation
                        and row["source"]["member_id"] == member and row["label"] == "fixture:shared"]
                self.assertEqual(len(rows), 2)
                start = 0
                for row in rows:
                    self.assert_occurrence(row, operation, "fixture:shared", member, snippet, declaration, start)
                    start = row["source"]["member_offset"] + len(snippet)
        self.assert_occurrence(table["main_handlers"][0], "ipcMain.handle", "fixture:shared", MAIN, HANDLE, MAIN_DECL)
        self.assertEqual(table["correspondence"], [
            {"channel": "fixture:shared", "renderer_operation": "ipcRenderer.invoke", "renderer_rows": [0, 1, 5],
             "main_operation": "ipcMain.handle", "main_rows": [0]},
            {"channel": "fixture:shared", "renderer_operation": "ipcRenderer.send", "renderer_rows": [3, 4],
             "main_operation": "ipcMain.on", "main_rows": [1, 2]},
        ])
        self.assertEqual(self.inspect(members=list(reversed(self.members))), receipt)
        self.assertEqual(self.reopen(receipt), receipt)

    def test_comments_strings_shadowed_bindings_and_computed_names(self):
        declaration = b"const { ipcRenderer, contextBridge } = require('electron');\n"
        rows = {
            b"ipcRenderer.send('shadow-param')": "unresolved_binding",
            b"ipcRenderer.send('shadow-block')": "unresolved_binding",
            b"ipcRenderer.send('shadow-arrow')": "unresolved_binding",
            b"api.ipcRenderer.send('property')": "unresolved_binding",
            b"ipcRenderer.send(variable)": "nonliteral_name",
            b"ipcRenderer.invoke('fixture:' + suffix)": "nonliteral_name",
            b"contextBridge.exposeInMainWorld(key, {})": "nonliteral_name",
            b"ipcRenderer['send']('computed-method')": "unsupported_operation",
            b"ipcRenderer[method]('unknown-method')": "unsupported_operation",
            b"ipcRenderer?.invoke('optional')": "unsupported_operation",
            b"ipcMain.on('unbound', handler)": "unresolved_binding",
        }
        raw = declaration + b"""// ipcRenderer.send('comment');
const decoy = "ipcRenderer.send('quoted')";
function shadow(ipcRenderer) { ipcRenderer.send('shadow-param'); }
{ const { ipcRenderer } = fake; ipcRenderer.send('shadow-block'); }
const callback = (ipcRenderer) => ipcRenderer.send('shadow-arrow');
ipcRenderer.send('outer');
"""
        raw += b"".join(line + b";\n" for line in tuple(rows)[3:])
        self.write_archive({RENDERER: raw})
        receipt = self.inspect()
        self.assertEqual([row["label"] for row in receipt["ipc_table"]["renderer_channels"]], ["outer"])
        self.assertEqual(receipt["ipc_table"]["main_handlers"], [])
        self.assertEqual(receipt["ipc_table"]["bridge_keys"], [])
        self.assertEqual([row["reason"] for row in receipt["unresolved"]], list(rows.values()))
        for row, snippet in zip(receipt["unresolved"], rows):
            # A member receiver starts at its Electron-name token, inside the property chain.
            snippet = snippet.removeprefix(b"api.")
            self.assert_source(row["source"], RENDERER, snippet, raw.index(snippet))
            self.assertNotIn("label", row)
        self.assertEqual(self.reopen(receipt), receipt)

    def test_ambiguous_require_and_unsupported_member_stay_unresolved(self):
        self.write_archive({
            MAIN: b"function require(name) { return local; }\n" + MAIN_DECL + b";\n" + ON + b";",
            PRELOAD: b"const invalid = \x80;",
            RENDERER: b"ipcRenderer.send(`template-${name}`);",
        })
        receipt = self.inspect()
        self.assertEqual(receipt["ipc_table"]["main_handlers"], [])
        self.assertEqual([row["reason"] for row in receipt["unresolved"]], ["unresolved_binding"])
        self.assertEqual([row["reason"] for row in receipt["opaque"]],
                         ["non_utf8_source", "unsupported_js_syntax"])
        self.assertEqual(self.reopen(receipt), receipt)

    def test_alias_scope_and_hoisting_fail_closed(self):
        raw = b"""wire.send('before-binding');
const { ipcRenderer: wire } = require('electron')
standalone();
function nested({ wire }) { wire.send('shadow-destructured'); }
try {} catch (wire) { wire.send('shadow-catch'); }
wire.send('static');
"""
        self.write_archive({RENDERER: raw})
        receipt = self.inspect()
        self.assertEqual([row["label"] for row in receipt["ipc_table"]["renderer_channels"]], ["static"])
        self.assertEqual(len(receipt["unresolved"]), 3)
        self.assertTrue(all(row["reason"] == "unresolved_binding" for row in receipt["unresolved"]))
        self.assertEqual(self.reopen(receipt), receipt)
        self.write_archive({RENDERER: raw + b"function mutates() { wire = local; }"})
        receipt = self.inspect()
        self.assertEqual(receipt["ipc_table"]["renderer_channels"], [])
        self.assertEqual(len(receipt["unresolved"]), 4)
        self.assertEqual(self.reopen(receipt), receipt)

    def test_implicit_arguments_shadow_and_arrow_inheritance(self):
        declaration = b"const { ipcRenderer: arguments } = require('electron')"
        raw = declaration + b""";
function nested() {
    arguments.send('inner');
    const inherited = () => arguments.send('inner-arrow');
}
const inherited = () => arguments.send('outer-arrow');
arguments.send('outer');
"""
        self.write_archive({MAIN: raw})
        receipt = self.inspect()
        channels = receipt["ipc_table"]["renderer_channels"]
        self.assertEqual([row["label"] for row in channels], ["outer-arrow", "outer"])
        for row in channels:
            call = f"arguments.send('{row['label']}')".encode("ascii")
            self.assert_occurrence(row, "ipcRenderer.send", row["label"], MAIN, call, declaration)
        unresolved = receipt["unresolved"]
        self.assertEqual([row["reason"] for row in unresolved], ["unresolved_binding"] * 2)
        for row, call in zip(unresolved, (b"arguments.send('inner')", b"arguments.send('inner-arrow')")):
            self.assert_source(row["source"], MAIN, call, raw.index(call))
        self.assertEqual(self.reopen(receipt), receipt)

    def test_argument_read_preserves_repeated_direct_calls(self):
        declaration = b"import {ipcRenderer} from 'electron'"
        call = b"ipcRenderer.send('real')"
        raw = declaration + b";\n" + call + b";\nobserve(ipcRenderer);\n" + call + b";\n"
        self.write_archive({RENDERER: raw})
        receipt = self.inspect()
        channels = receipt["ipc_table"]["renderer_channels"]
        self.assertEqual([row["label"] for row in channels], ["real", "real"])
        self.assertEqual(receipt["unresolved"], [])
        after = 0
        for row in channels:
            self.assert_occurrence(row, "ipcRenderer.send", "real", RENDERER, call, declaration, after)
            after = row["source"]["member_offset"] + len(call)
        self.assertEqual(self.reopen(receipt), receipt)

    def test_catch_method_shadows_arguments_and_catch_clause_inherits_it(self):
        declaration = b"const {ipcRenderer: arguments} = require('electron')"
        raw = b"/* fixture \xc3\xa9 */\n" + declaration + b""";
const methods = {
    catch() {
        arguments.send('method');
        const inherited = () => arguments.send('method-arrow');
    },
};
try {} catch (error) {
    arguments.send('clause');
    const inherited = () => arguments.send('clause-arrow');
}
arguments.send('outer');
"""
        self.write_archive({MAIN: raw})
        receipt = self.reopen(self.inspect())
        channels = receipt["ipc_table"]["renderer_channels"]
        self.assertEqual([row["label"] for row in channels], ["clause", "clause-arrow", "outer"])
        for row in channels:
            call = f"arguments.send('{row['label']}')".encode("ascii")
            self.assert_occurrence(row, "ipcRenderer.send", row["label"], MAIN, call, declaration)

        unresolved = receipt["unresolved"]
        self.assertEqual([row["reason"] for row in unresolved], ["unresolved_binding"] * 2)
        for row, call in zip(unresolved, (b"arguments.send('method')", b"arguments.send('method-arrow')")):
            self.assert_source(row["source"], MAIN, call, raw.index(call))

    def test_member_call_before_standalone_block_keeps_arguments_binding(self):
        declaration = b"const {ipcRenderer: arguments} = require('electron')"
        outer = b"arguments.send('outer')"
        inner = b"arguments.send('inner')"
        member_calls = (b"promise.catch(handler)", b"promise?.catch(handler)", b"promise.catch?.(handler)")
        for member_call in member_calls:
            with self.subTest(member_call=member_call):
                raw = (b"/* fixture \xc3\xa9 */\n" + declaration + b";\n"
                       + member_call + b"\n{ " + outer + b"; }\n"
                       + b"const methods = { catch() { " + inner + b"; } };\n")
                self.write_archive({MAIN: raw})
                receipt = self.reopen(self.inspect())
                channels = receipt["ipc_table"]["renderer_channels"]
                self.assertEqual([row["label"] for row in channels], ["outer"])
                self.assert_occurrence(channels[0], "ipcRenderer.send", "outer", MAIN, outer, declaration)

                unresolved = receipt["unresolved"]
                self.assertEqual([row["reason"] for row in unresolved], ["unresolved_binding"])
                self.assert_source(unresolved[0]["source"], MAIN, inner, raw.index(inner))

                wrong_span = copy.deepcopy(receipt)
                wrong_span["ipc_table"]["renderer_channels"][0]["source"] = unresolved[0]["source"]
                self.assert_refuses("receipt_readback_mismatch", self.reopen, wrong_span)

                omitted = copy.deepcopy(receipt)
                omitted["ipc_table"]["renderer_channels"].clear()
                self.assert_refuses("receipt_readback_mismatch", self.reopen, omitted)

    def test_member_call_argument_before_standalone_block_is_a_read(self):
        declaration = b"const {ipcRenderer} = require('electron')"
        before = b"ipcRenderer.send('before')"
        after = b"ipcRenderer.send('after')"
        raw = (declaration + b";\n" + before + b";\n"
               + b"bus.observe(ipcRenderer)\n{ work(); }\n" + after + b";\n")
        self.write_archive({MAIN: raw})
        receipt = self.reopen(self.inspect())
        channels = receipt["ipc_table"]["renderer_channels"]
        self.assertEqual([row["label"] for row in channels], ["before", "after"])
        self.assert_occurrence(channels[0], "ipcRenderer.send", "before", MAIN, before, declaration)
        self.assert_occurrence(channels[1], "ipcRenderer.send", "after", MAIN, after, declaration)
        self.assertEqual(channels[0]["declaration"], channels[1]["declaration"])
        self.assertEqual(receipt["unresolved"], [])

    def test_concise_arrow_body_ends_at_semicolon_free_statement(self):
        declaration = b"import {ipcRenderer} from 'electron'"
        raw = declaration + b""";
const cb = ipcRenderer => ipcRenderer.send('inner')
ipcRenderer.send('outer');
const continued = (ipcRenderer) => ipcRenderer
    .send('inner-multiline') ||
    ipcRenderer.send('inner-operand')
ipcRenderer.send('outer-after-multiline');
"""
        self.write_archive({RENDERER: raw})
        receipt = self.inspect()
        channels = receipt["ipc_table"]["renderer_channels"]
        self.assertEqual([row["label"] for row in channels], ["outer", "outer-after-multiline"])
        for row in channels:
            call = f"ipcRenderer.send('{row['label']}')".encode("ascii")
            self.assert_occurrence(row, "ipcRenderer.send", row["label"], RENDERER, call, declaration)
        unresolved = receipt["unresolved"]
        self.assertEqual([row["reason"] for row in unresolved], ["unresolved_binding"] * 3)
        calls = (b"ipcRenderer.send('inner')", b"ipcRenderer\n    .send('inner-multiline')",
                 b"ipcRenderer.send('inner-operand')")
        for row, call in zip(unresolved, calls):
            self.assert_source(row["source"], RENDERER, call, raw.index(call))
        self.assertEqual(self.reopen(receipt), receipt)

    def test_concise_arrow_scope_ends_at_enclosing_conditional_colon(self):
        declaration = b"import {ipcRenderer} from 'electron'"
        inner = b"ipcRenderer.send('inner')"
        alternate = b"ipcRenderer.send('inner-alternate')"
        outer = b"ipcRenderer.send('outer')"
        cases = (
            ("simple", inner, (inner,)),
            ("nested conditional", b"other ? " + inner + b" : " + alternate, (inner, alternate)),
            ("nullish coalescing", b"other ?? " + inner, (inner,)),
        )
        for name, body, shadowed in cases:
            with self.subTest(expression=name):
                raw = (b"/* fixture \xc3\xa9 */\n" + declaration + b";\n"
                       + b"flag ? ipcRenderer => " + body + b" : " + outer + b";\n")
                self.write_archive({RENDERER: raw})
                receipt = self.reopen(self.inspect())
                channels = receipt["ipc_table"]["renderer_channels"]
                self.assertEqual([row["label"] for row in channels], ["outer"])
                self.assert_occurrence(channels[0], "ipcRenderer.send", "outer", RENDERER, outer, declaration)
                unresolved = receipt["unresolved"]
                self.assertEqual([row["reason"] for row in unresolved], ["unresolved_binding"] * len(shadowed))
                for row, call in zip(unresolved, shadowed):
                    self.assert_source(row["source"], RENDERER, call, raw.index(call))

                promoted = copy.deepcopy(receipt)
                inner_source = promoted["unresolved"].pop(0)["source"]
                inner_claim = dict(channels[0], label="inner", source=inner_source)
                promoted["ipc_table"]["renderer_channels"].insert(0, inner_claim)
                omitted = copy.deepcopy(receipt)
                omitted["ipc_table"]["renderer_channels"].clear()
                self.assert_refuses("receipt_readback_mismatch", self.reopen, promoted)
                self.assert_refuses("receipt_readback_mismatch", self.reopen, omitted)

    def test_resealed_omitted_table_rows_and_cross_member_locations_are_refused(self):
        receipt = self.inspect()
        mutations = {}
        missing_table = copy.deepcopy(receipt)
        del missing_table["ipc_table"]
        mutations["table"] = missing_table
        missing_row = copy.deepcopy(receipt)
        missing_row["ipc_table"]["renderer_channels"].pop(1)
        mutations["repeat"] = missing_row
        missing_relation = copy.deepcopy(receipt)
        missing_relation["ipc_table"]["correspondence"].pop()
        mutations["correspondence"] = missing_relation
        for key in ("source", "declaration"):
            swapped = copy.deepcopy(receipt)
            left, right = (swapped["ipc_table"]["renderer_channels"][index] for index in (0, 5))
            self.assertEqual((left["label"], left["operation"]), (right["label"], right["operation"]))
            left[key], right[key] = right[key], left[key]
            mutations[key] = swapped
        for name, modified in mutations.items():
            with self.subTest(name=name), patch(__package__ + ".inspect", wraps=inspect) as regenerates:
                self.assert_refuses("receipt_readback_mismatch", self.reopen, modified)
                regenerates.assert_called_once_with(self.path, **self.arguments)

    def test_resealed_semantic_claims_refuse_before_comparison(self):
        honest = self.inspect()
        for evidence in ({"executed_messages": [{"channel": "fixture:shared"}]}, {"executed_messages": []},
                         {"fact_semantics": "executed-message"}, {"runtime_execution": True},
                         {"claims": [{"type": "executedMessage"}]}):
            with self.subTest(evidence=evidence), patch(__package__ + ".inspect", wraps=inspect) as regenerates:
                self.assert_refuses("dynamic_execution_claim", self.reopen, honest | evidence)
                regenerates.assert_not_called()
        edited = copy.deepcopy(honest)
        edited["ipc_table"]["renderer_channels"][0]["promotion"] = True
        self.assert_refuses("promotion_forbidden", self.reopen, edited)
        self.assert_refuses("promotion_forbidden", self.reopen, honest | {"promotion": True})
        self.assert_refuses("LIVE_EXECUTION_PARKED", self.reopen, honest | {"origin": "live"})

    def test_resealed_string_claims_in_lists_refuse_before_inspection(self):
        honest = self.inspect()
        self.assertEqual(honest["absent"], ["runtime_execution"])
        self.assertEqual(self.reopen(honest), honest)
        for claims in (["executed_message"], [["executedMessage"]]):
            with self.subTest(claims=claims), patch(__package__ + ".inspect", wraps=inspect) as regenerates:
                self.assert_refuses("dynamic_execution_claim", self.reopen, honest | {"claims": claims})
                regenerates.assert_not_called()

    def test_pins_scope_budget_and_live_selector_fail_closed(self):
        honest = self.inspect()
        self.assert_refuses("LIVE_EXECUTION_PARKED", self.inspect, view="live")
        self.assert_refuses("LIVE_EXECUTION_PARKED", self.reopen, honest, view="live")
        self.assert_refuses("package_pin_mismatch", self.inspect, package_sha256="0" * 64)
        self.assert_refuses("receipt_pin_mismatch", self.reopen, honest, receipt_sha256="0" * 64)
        self.assert_refuses("receipt_pin_required", self.reopen, honest, receipt_sha256=None)
        self.assert_refuses("workflow_allowlist_required", self.inspect, members=[MAIN, MAIN])
        self.assert_refuses("workflow_allowlist_required", self.inspect, members=["../secret.js"])
        self.assert_refuses("workflow_member_missing", self.inspect, members=["missing.js"])
        self.assert_refuses("receipt_readback_mismatch", self.reopen, honest, members=[MAIN])
        self.write_archive({PRELOAD: b" " * (MAX_SOURCE_BYTES + 1)})
        self.assert_refuses("workflow_byte_budget", self.inspect)


class DefaultPackageCompatibilityTests(unittest.TestCase):
    def test_both_default_package_receipt_pin_pairs(self):
        fixture_dir, retained_package, retained_receipt = FIXTURE_EXAMPLE
        static_package, static_receipt = LV_ELECTRON_STATIC
        committed = (fixture_dir / "package.receipt.json").read_bytes()
        cases = (
            ("LV_ELECTRON_STATIC", static_package, static_receipt, SCOPE,
             pack(fixture_files(), trailing=b"owned opaque unindexed bytes"), None),
            ("FIXTURE_EXAMPLE", retained_package, retained_receipt,
             json.loads(committed)["workflow_members"], (fixture_dir / "app.asar").read_bytes(), committed),
        )
        with tempfile.TemporaryDirectory(dir=HERE) as scratch:
            for key, package_pin, receipt_pin, scope, raw, retained in cases:
                with self.subTest(fixture=key):
                    archive = Path(scratch) / (key + ".asar")
                    archive.write_bytes(raw)
                    self.assertEqual(digest(raw), package_pin)
                    args = {"package_sha256": package_pin, "workflow_members": scope, "mode": "offline_fixture"}
                    result = inspect_package(archive, **args)
                    receipt = encode_package_receipt(result)
                    self.assertEqual(digest(receipt), receipt_pin)
                    if retained is not None:
                        self.assertEqual(receipt, retained)
                    verified = verify_package_receipt(
                        archive, **args, receipt_bytes=receipt, receipt_sha256=receipt_pin,
                    )
                    self.assertEqual(encode_package_receipt(verified), receipt)
                    self.assertNotIn("ipc_table", verified)
                    ipc_args = {
                        "package_sha256": package_pin, "view": VIEW,
                        "members": [member for member in scope if member.endswith(JS_SUFFIXES)],
                    }
                    ipc = inspect(archive, **ipc_args)
                    self.assertEqual(ipc["package_sha256"], package_pin)
                    self.assertEqual(ipc["schema"], "rea.electron.literal_ipc/v1")
                    self.assertNotIn("main_senders", ipc["ipc_table"])
                    ipc_bytes = encode_package_receipt(ipc)
                    self.assertEqual(reopen(archive, **ipc_args, receipt_bytes=ipc_bytes,
                                            receipt_sha256=digest(ipc_bytes)), ipc)
