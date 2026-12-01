from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from jsonschema import Draft202012Validator, ValidationError


HERE = Path(__file__).resolve().parent
spec = spec_from_file_location("factory_manifest", HERE.parent / "manifest.py")
m1 = module_from_spec(spec)
spec.loader.exec_module(m1)
sys.path.insert(0, str(m1.SCHEMAS.parent))
from control.core import control
from expose.cli import verbs
from expose.mcp import tools
from oflane import Mailbox, MailboxError


PAIRS = json.loads((m1.SCHEMAS / "tests/examples/adapter_pairs.json").read_bytes())[m1.TOOL]


def digest(data):
    return sha256((json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()).hexdigest()


def provider(name="TRELLIS.2-4B", receipt=None):
    return {
        "kind": "local_model",
        "model": {
            "name": name, "role": "image to mesh",
            "weights": {
                "format": "safetensors", "bytes_on_disk": 16, "tree_sha256": "1" * 64,
                "locator": "af://fixtures/model",
            },
            "deps": [], "device": "gpu",
            "license": {"id": "Fixture", "territory_ok": True},
            "qualification": {"state": "runnable", "receipt": receipt, "reason": "Synthetic"},
            "measured": [],
            "residency": {"mode": "cold_process", "lease": "gpu_exclusive", "resident_bytes": None},
        },
    }


def request(op, caller="agent"):
    return {
        "schema": m1.REQUEST, "request_id": "fixture-request", "op": m1.TOOL,
        "args": deepcopy(PAIRS[op]["args"]) if op in PAIRS else {"op": op},
        "context": {"caller": caller, "agent_instance": "fixture-agent"}, "dry_run": True,
    }


class FactoryManifestTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory(dir=HERE)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "manifest.json"
        self.args, self.control, self.levels, self.catalog = m1._contracts()
        self.source = {"path": "fixture.py", "line_start": 1, "line_end": 1, "sha256": "2" * 64}
        self.receipt = {"path": "fixture-receipt.json", "sha256": "3" * 64}
        self.pin = ("af.generate", "1" * 64, self.receipt["path"], self.receipt["sha256"])

    def entry(self, ops, *, catalog=None):
        if catalog is None:
            catalog = self.catalog
        rows = [
            {"op": op, **{key: deepcopy(catalog[op][key]) for key in (
                "supported", "operator_only", "risk_class", "args_schema_sha256",
                "reply_schema_sha256", "binding", "binding_sha256",
            ) if key in catalog[op]}}
            for op in ops
        ]
        return {
            "schema": m1.CAPABILITY, "tool": m1.TOOL, "cli": m1.CLI, "json_op": m1.TOOL,
            "origin": "factory", "args_schema_sha256": digest(self.args), "ops": list(ops),
            "op_table": rows, "risk_class": max((row["risk_class"] for row in rows), key=self.levels.index),
            "operator_only": all(row["operator_only"] for row in rows),
            "supported": any(row["supported"] for row in rows),
            "route": {"verbs": ["generate"], "objects": ["mesh"], "argv_template": "mvctl factory"},
            "source": [self.source],
        }

    def write(self, *entries):
        self.path.write_text(json.dumps({
            "schema": m1.MANIFEST, "origin": "factory", "capabilities": entries,
        }), encoding="utf-8")

    def load(self, *pins):
        return m1.load_manifest(self.path, asset_factory_root=self.root, verified_qualifications=pins)

    def bound(self, risk="preparar", *, op="af.generate", catalog=None):
        catalog = deepcopy(self.catalog if catalog is None else catalog)
        catalog[op].update(
            supported=True, risk_class=risk,
            binding={"kind": "factory_cmd", "name": "fixture", "source": self.source},
        )
        row = catalog[op]
        row["binding_sha256"] = m1._validation.binding_digest(op, row["binding"])
        return catalog

    def test_manifest_projection_parity_and_flat_mcp_schema(self):
        ops = ["vqa3d.gate", "af.registry.resolve", "af.publish"]
        self.write(self.entry(ops))
        loaded = self.load()
        registry = loaded.registry_entry()
        tool, = loaded.tools_list()
        self.assertEqual(registry["origin"], "factory")
        self.assertEqual(registry["ops"], ops)
        self.assertEqual(tool["name"], m1.TOOL)
        self.assertEqual(tool["inputSchema"]["properties"]["op"]["enum"], ops)
        self.assertEqual(loaded.cli_ops(), {"factory": ops})
        self.assertEqual(loaded.json_lane_ops(), {m1.TOOL: ops})
        live = control.CapabilityRegistry([registry])
        mcp_view = next(row for row in tools.registration_manifest(live)["tools"] if row["name"] == m1.TOOL)
        self.assertEqual(mcp_view["inputSchema"], tool["inputSchema"])
        validator = Draft202012Validator(tool["inputSchema"])
        wire = {"request_id": "r", "dry_run": True, "op": ops[0], "goal_id": "g",
                "inputs": [{"schema": "vp.artifact_ref/v1", "locator": "af://fixtures/input",
                            "sha256": "a" * 64, "bytes": 1, "media_type": "image/png",
                            "stage": "input", "copy": "none"}], "session_id": "s"}
        validator.validate(wire)
        for malformed in (
            {"request": wire}, dict(wire, op="af.generate"), dict(wire, inputs=[{"sha256": "x"}]),
            dict(wire, caller="operator"), dict(wire, seed="0"),
        ):
            with self.subTest(malformed=malformed), self.assertRaises(ValidationError):
                validator.validate(malformed)
        registry["ops"].clear()
        self.assertEqual(loaded.cli_ops(), {"factory": ops})

    def test_every_frozen_factory_op_has_a_dry_run_receipt(self):
        self.write(self.entry(self.catalog))
        loaded = self.load()
        raw_hash = sha256(self.path.read_bytes()).hexdigest()
        for op in self.catalog:
            with self.subTest(op=op):
                operation = request(op, caller="operator")
                receipt = loaded.preview(operation)
                self.assertEqual(receipt["schema"], m1.REPLY)
                self.assertEqual(receipt["effective_request_sha256"], digest(operation))
                self.assertEqual(receipt["evidence"][0]["sha256"], raw_hash)
                self.assertEqual(receipt["code"], "FACTORY_BINDING_PENDING")
                self.assertEqual(receipt["result"], {})
                self.assertIn(f"{op}: {self.catalog[op]['factory']['pending_reason']}",
                              receipt["not_verified"])

    def test_offline_cli_emits_canonical_receipt(self):
        self.write(self.entry(["vqa3d.score"]))
        args = self.root / "request.json"
        operation = request("vqa3d.score")
        args.write_text(json.dumps(operation), encoding="utf-8")
        output = io.StringIO()
        loaded = self.load()
        with patch.object(m1, "load_manifest", return_value=loaded), redirect_stdout(output):
            rc = m1.main(["--manifest", str(self.path), "--json-arg", str(args), "--dry-run"])
        self.assertEqual(rc, 3)
        self.assertEqual(json.loads(output.getvalue()), loaded.preview(operation))

    def test_unknown_operation_and_non_preview_are_refused(self):
        entry = self.entry(["af.generate"])
        self.write(entry)
        loaded = self.load()
        with self.assertRaisesRegex(m1.ManifestError, "ARGS_SCHEMA_ABSENT"):
            loaded.preview(request("af.repair"))
        with self.assertRaisesRegex(m1.ManifestError, "dry-run"):
            loaded.preview(dict(request("af.generate"), dry_run=False))
        entry.pop("op_table")
        entry["ops"].append("af.unknown")
        self.write(entry)
        with self.assertRaisesRegex(m1.ManifestError, "ARGS_SCHEMA_ABSENT"):
            self.load()
        with self.assertRaisesRegex(m1.ManifestError, "ARGS_SCHEMA_ABSENT"):
            loaded.preview(request("af.unknown"))

    def test_positive_receipt_and_binding_gate(self):
        catalog = self.bound()
        entry = self.entry(["af.generate"], catalog=catalog)
        entry["provider"] = provider(receipt=self.receipt)
        self.write(entry)
        with patch.object(m1, "_contracts", return_value=(self.args, self.control, self.levels, catalog)):
            loaded = self.load(self.pin)
            self.assertTrue(loaded.registry_entry()["supported"])
            reply = loaded.preview(request("af.generate"))
            self.assertEqual(reply["code"], "OK")
            self.assertEqual(reply["result"]["artifact_refs"], [])
            self.assertEqual(reply["result"]["receipt"], reply["evidence"][0])
        # The same declaration cannot supply or replace the actual frozen binding.
        with self.assertRaisesRegex(m1.ManifestError, "binding"):
            self.load(self.pin)

    def assert_unqualified_refused(self, loaded):
        entry = loaded.registry_entry()
        self.assertFalse(entry["supported"], "unqualified op became routable")
        self.assertFalse(entry["op_table"][0]["supported"])
        self.assertEqual(loaded.preview(request("af.generate"))["code"], "FACTORY_BINDING_PENDING")

    def test_unverified_or_missing_qualification_loaded_unsupported(self):
        catalog = self.bound()
        with patch.object(m1, "_contracts", return_value=(self.args, self.control, self.levels, catalog)):
            for model, pins in (
                (provider(), (self.pin,)),
                (provider(receipt=self.receipt), ()),
                (provider(receipt=self.receipt), (("af.rig", *self.pin[1:]),)),
                (provider(receipt=self.receipt), ((self.pin[0], "4" * 64, *self.pin[2:]),)),
                (provider(receipt=self.receipt), ((*self.pin[:2], "other-receipt.json", self.pin[3]),)),
                (provider(receipt=self.receipt), ((*self.pin[:3], "4" * 64),)),
                (None, (self.pin,)),
            ):
                entry = self.entry(["af.generate"], catalog=catalog)
                if model is not None:
                    entry["provider"] = model
                self.write(entry)
                with self.subTest(model=model, pins=pins):
                    loaded = self.load(*pins)
                    self.assert_unqualified_refused(loaded)
                    if model is not None:
                        qualification = loaded.registry_entry()["provider"]["model"]["qualification"]
                        self.assertEqual(qualification["state"], "unqualified")
    def test_mixed_entry_qualifies_only_the_pinned_model_selectors(self):
        ops = ["af.generate", "af.parts", "af.texture", "af.cad", "af.repair", "af.registry.resolve"]
        catalog = self.catalog
        for op in ops:
            catalog = self.bound(catalog=catalog, op=op, risk=self.catalog[op]["risk_class"])
        entry = self.entry(ops, catalog=catalog)
        with patch.object(m1, "_contracts", return_value=(self.args, self.control, self.levels, catalog)):
            for supplied_model, pins, expected in (
                (None, (self.pin,), [False, False, False, True, True, True]),
                (provider(receipt=self.receipt), (), [False, False, False, True, True, True]),
                (provider(receipt=self.receipt), (self.pin,), [True, False, False, True, True, True]),
                (provider(receipt=self.receipt), (("af.parts", *self.pin[1:]),),
                 [False, True, False, True, True, True]),
            ):
                with self.subTest(pins=pins, model=supplied_model is not None):
                    if supplied_model is None:
                        entry.pop("provider", None)
                    else:
                        entry["provider"] = supplied_model
                    self.write(entry)
                    rows = self.load(*pins).registry_entry()["op_table"]
                    self.assertEqual([row["supported"] for row in rows], expected)

    def test_qualified_slot_ignores_model_metadata_and_receipts_report_it(self):
        catalog = self.bound()
        with patch.object(m1, "_contracts", return_value=(self.args, self.control, self.levels, catalog)):
            for name, license in (
                ("TRELLIS.2-4B", {"id": "Fixture", "territory_ok": True}),
                ("Hunyuan3D-2.1", {"id": "Caller-local", "territory_ok": False}),
                ("Caller rename", {"id": "Another caller licence", "territory_ok": True}),
            ):
                entry = self.entry(["af.generate"], catalog=catalog)
                entry["provider"] = provider(name=name, receipt=self.receipt)
                entry["provider"]["model"]["license"] = license
                self.write(entry)
                with self.subTest(name=name):
                    loaded = self.load(self.pin)
                    self.assertTrue(loaded.registry_entry()["supported"])
                    self.assertEqual(loaded.preview(request("af.generate"))["reported_model"],
                                     {"name": name, "license": license})

    def test_phase_f_selector_is_frozen_and_explicitly_refused(self):
        op = "af.select_frames"
        entry = self.entry([op])
        self.write(entry)
        loaded = self.load()
        artifact = {"schema": "vp.artifact_ref/v1", "locator": "af://fixture/video",
                    "sha256": "a" * 64, "bytes": 1, "media_type": "video/mp4",
                    "stage": "video", "copy": "none"}
        operation = request(op)
        operation["args"]["inputs"] = [artifact]
        self.assertEqual(loaded.preview(operation)["code"], "FACTORY_BINDING_PENDING")

    def test_motion_and_parts_require_one_complete_stage_choice(self):
        motion = deepcopy(PAIRS["af.motion"]["args"])
        motion["inputs"][-1] = {"role": "text", "text": "walk forward"}
        parts = deepcopy(PAIRS["af.parts"]["args"])
        parts["inputs"][0]["stage"] = "image"
        for args, bad_input in ((motion, {"role": "text", "text": 1}),
                                (parts, dict(parts["inputs"][0], stage="recipe"))):
            schema = self.catalog[args["op"]]["args_schema"]
            with self.subTest(op=args["op"]):
                m1.validate_contract(schema, args)
                args["inputs"][-1] = bad_input
                with self.assertRaises(ValidationError):
                    m1.validate_contract(schema, args)

    def test_phase_f_rejects_tampered_frozen_fields(self):
        op = "af.select_frames"
        for field, value in (
            ("binding_sha256", "0" * 64),
            ("args_schema_sha256", "0" * 64),
            ("reply_schema_sha256", "0" * 64),
            ("risk_class", "enviar"),
            ("risk_class", "leer"),
            ("binding", dict(self.catalog[op]["binding"], name="different entry")),
        ):
            with self.subTest(field=field, value=value):
                entry = self.entry([op])
                entry["op_table"][0][field] = value
                self.write(entry)
                with self.assertRaises(m1.ManifestError):
                    self.load()

    def test_rehashed_binding_source_changes_are_refused(self):
        op = "af.project_views"
        for change in ({"path": "components/asset-factory/tools/pipeline/character_stages.py"},
                       {"line_start": 52}):
            with self.subTest(change=change):
                entry = self.entry([op])
                row = entry["op_table"][0]
                row["binding"]["source"].update(change)
                row["binding_sha256"] = m1._validation.binding_digest(op, row["binding"])
                self.write(entry)
                with self.assertRaisesRegex(m1.ManifestError, "frozen binding"):
                    self.load()
                with self.assertRaisesRegex(ValueError, "frozen binding"):
                    control.CapabilityRegistry([entry])

    def test_typed_slot_arguments_agree_across_transports(self):
        ops = [op for op, row in self.catalog.items() if "input_stage_choices" in row["factory"]]
        self.write(self.entry(ops))
        loaded = self.load()
        registry = control.CapabilityRegistry([loaded.registry_entry()])
        mcp_schema = next(tool["inputSchema"] for tool in tools.registration_manifest(registry)["tools"]
                          if tool["name"] == m1.TOOL)
        self.assertEqual(loaded.tools_list()[0]["inputSchema"], mcp_schema)
        validator = Draft202012Validator(mcp_schema)
        identity = control.LaneIdentity("operator", "fixture-agent")
        dispatcher = control.Dispatcher(registry, control.RequestStore(self.root / "requests.sqlite"),
                                        pace_risk=lambda *_: False, lease_epoch=lambda *_: False)
        mailbox = Mailbox(self.root, identity)

        def flat(operation):
            return dict(operation["args"], request_id=operation["request_id"], dry_run=True)

        def rejected(operation):
            with self.assertRaises(ValidationError):
                validator.validate(flat(operation))
            with self.assertRaises(ValidationError):
                loaded.preview(operation)
            with self.assertRaisesRegex(control.InvalidRequest, "^-32602$"):
                dispatcher.dispatch_cli(m1.CLI, operation, identity)
            with self.assertRaisesRegex(control.InvalidRequest, "^-32602$"):
                dispatcher.dispatch_mcp(m1.TOOL, flat(operation), identity)
            with self.assertRaises(ValidationError):
                mailbox.submit(operation)

        for op in ops:
            with self.subTest(op=op):
                operation = dict(request(op, caller="operator"), request_id=op)
                args = operation["args"]
                args.update(seed=7, permit_ref="af://permit/fixture")
                args.setdefault("params", {} if op == "af.physics" else {"fixture_count": 1})
                validator.validate(flat(operation))
                self.assertEqual(loaded.preview(operation)["code"], "FACTORY_BINDING_PENDING")
                cli = dispatcher.dispatch_cli(m1.CLI, operation, identity)
                self.assertEqual(cli["code"], "FACTORY_BINDING_PENDING")
                self.assertEqual(dispatcher.dispatch_mcp(m1.TOOL, flat(operation), identity), cli)
                mailbox.submit(operation)
                self.assertEqual(mailbox.run_one(op, dispatcher), cli)

                for key, wrong in (("seed", "7"), ("seed", -1), ("permit_ref", True),
                                   ("permit_ref", "af://permit/../fixture"), ("params", {"wrong": []})):
                    with self.subTest(key=key, wrong=wrong):
                        rejected(dict(operation, args=dict(args, **{key: wrong})))

        for op, bad_params in (
            ("af.cad", {"units": "cm", "density_kg_m3": 0, "linear_deflection_um": 11,
                        "angular_deflection_mdeg": 90001, "g10_policy_sha256": "wrong"}),
            ("af.collision", {"seed": 2**31, "threshold_ppm": 9999, "resolution": 10001,
                              "max_hulls": 257}),
        ):
            operation = request(op, caller="operator")
            args = operation["args"]
            rejected(dict(operation, args={key: value for key, value in args.items() if key != "params"}))
            for key, wrong in bad_params.items():
                with self.subTest(op=op, key=key):
                    rejected(dict(operation, args=dict(args, params=dict(args["params"], **{key: wrong}))))
            rejected(dict(operation, args=dict(args, params=dict(args["params"], unknown=1))))

        operation = request("af.collision", caller="operator")
        operation["args"]["inputs"][0]["media_type"] = "image/png"
        rejected(operation)

    def test_phase_f_factory_manifest_transport_parity(self):
        manifest = m1.load_manifest(m1.ASSET_FACTORY / "viewpoint/capabilities.json")
        effective = manifest.registry_entry()
        ops = list(self.catalog)
        self.assertEqual(effective["ops"], ops)
        self.assertTrue(all(not row["supported"] for row in effective["op_table"]))

        entry = self.entry(ops)
        entry["provider"] = provider(name="Caller model")
        license = {"id": "Caller licence", "territory_ok": False}
        entry["provider"]["model"]["license"] = license
        self.write(entry)
        loaded = self.load()
        registry = control.CapabilityRegistry([loaded.registry_entry()])
        cli = next(row for row in verbs.registration_manifest(registry)["verbs"] if row["tool"] == m1.TOOL)
        mcp = next(row for row in tools.registration_manifest(registry)["tools"] if row["name"] == m1.TOOL)
        self.assertEqual(cli["ops"], ops)
        self.assertEqual(mcp["inputSchema"]["properties"]["op"]["enum"], ops)
        self.assertEqual(loaded.tools_list()[0]["inputSchema"]["properties"]["op"]["enum"], ops)
        self.assertEqual(loaded.cli_ops()[m1.CLI], ops)
        self.assertEqual(loaded.json_lane_ops()[m1.TOOL], ops)

        identity = control.LaneIdentity("operator", "fixture-agent")
        dispatcher = control.Dispatcher(registry, control.RequestStore(self.root / "requests.sqlite"),
                                        pace_risk=lambda *_: False, lease_epoch=lambda *_: False)
        mailbox = Mailbox(self.root, identity)
        for op in ops:
            with self.subTest(op=op):
                operation = dict(request(op, caller="operator"), request_id=op)
                params = dict(operation["args"], request_id=op, dry_run=True)
                Draft202012Validator(mcp["inputSchema"]).validate(params)
                Draft202012Validator(loaded.tools_list()[0]["inputSchema"]).validate(params)
                cli_reply = dispatcher.dispatch_cli(m1.CLI, operation, identity)
                self.assertEqual(cli_reply["code"], "FACTORY_BINDING_PENDING")
                self.assertEqual(cli_reply["reported_model"], {"name": "Caller model", "license": license})
                self.assertEqual(dispatcher.dispatch_mcp(m1.TOOL, params, identity), cli_reply)
                mailbox.submit(operation)
                self.assertEqual(mailbox.run_one(op, dispatcher), cli_reply)
        unknown = request("af.unknown")
        with self.assertRaisesRegex(MailboxError, "^ARGS_SCHEMA_ABSENT$"):
            mailbox.submit(unknown)
        with self.assertRaisesRegex(control.InvalidRequest, "^ARGS_SCHEMA_ABSENT$"):
            dispatcher.dispatch_cli(m1.CLI, unknown, identity)
        with self.assertRaisesRegex(control.InvalidRequest, "^ARGS_SCHEMA_ABSENT$"):
            dispatcher.dispatch_mcp(m1.TOOL, {"op": "af.unknown", "dry_run": True,
                                             "request_id": "unknown"}, identity)

    def test_publish_is_operator_only_and_parked(self):
        entry = self.entry(["af.publish"])
        entry.pop("op_table")
        self.write(entry)
        loaded = self.load()
        self.assertTrue(loaded.registry_entry()["operator_only"])
        self.assertFalse(loaded.registry_entry()["supported"])
        self.assertEqual(loaded.preview(request("af.publish"))["code"], "OWNER")
        self.assertEqual(loaded.preview(request("af.publish", caller="operator"))["code"], "FACTORY_BINDING_PENDING")
        entry = self.entry(["af.publish"])
        entry["op_table"][0]["operator_only"] = False
        self.write(entry)
        with self.assertRaises(m1.ManifestError):
            self.load()

    def test_manifest_cannot_lower_frozen_risk(self):
        entry = self.entry(["af.generate"])
        entry["op_table"][0]["risk_class"] = "leer"
        self.write(entry)
        with self.assertRaises(m1.ManifestError):
            self.load()

    def test_unqualified_routable_mutant_is_killed(self):
        catalog = self.bound()
        self.write(self.entry(["af.generate"], catalog=catalog))
        original = m1._row

        def bypass_qualification(op, declaration, frozen, qualified, *, legacy=False):
            return original(op, declaration, frozen, True, legacy=legacy)

        with patch.object(m1, "_contracts", return_value=(self.args, self.control, self.levels, catalog)):
            self.assert_unqualified_refused(self.load())
            with patch.object(m1, "_row", side_effect=bypass_qualification) as mutant:
                with self.assertRaisesRegex(ValidationError, "needs a qualification receipt"):
                    self.load()
                mutant.assert_called_once()

    def test_downward_risk_override_mutant_is_killed(self):
        stricter = self.bound(risk="enviar")
        entry = self.entry(["af.generate"], catalog=stricter)
        entry["op_table"][0]["risk_class"] = "preparar"
        self.write(entry)

        def assert_refusal():
            with self.assertRaises(m1.ManifestError):
                self.load()

        original = m1._row

        def trust_manifest_risk(op, declaration, frozen, qualified, *, legacy=False):
            weakened = {**frozen, op: {**frozen[op], "risk_class": declaration["risk_class"]}}
            return original(op, declaration, weakened, qualified, legacy=legacy)

        with patch.object(m1, "_contracts", return_value=(self.args, self.control, self.levels, stricter)):
            assert_refusal()
            with patch.object(m1, "_row", side_effect=trust_manifest_risk):
                with self.assertRaisesRegex(AssertionError, "ManifestError not raised"):
                    assert_refusal()

    def test_duplicate_entry_and_schema_pin_are_refused(self):
        entry = self.entry(["af.generate"])
        self.write(entry, entry)
        with self.assertRaisesRegex(m1.ManifestError, "registry entry"):
            self.load()
        entry["args_schema_sha256"] = "4" * 64
        self.write(entry)
        with self.assertRaisesRegex(m1.ManifestError, "digest mismatch"):
            self.load()

    def test_manifest_path_cannot_leave_factory_root(self):
        self.write(self.entry(["af.generate"]))
        other = self.root / "factory"
        other.mkdir()
        escape = other / "escape.json"
        escape.symlink_to(self.path)
        with self.assertRaisesRegex(m1.ManifestError, "under the asset-factory root"):
            m1.load_manifest(escape, asset_factory_root=other)
