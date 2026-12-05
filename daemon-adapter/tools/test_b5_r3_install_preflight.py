"""Exercise the read-only R3 install preflight with private fixture records."""

from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

_TOOLS_DIR = str(Path(__file__).resolve().parent)
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

import b5_r3_install_preflight as r3


IMAGE = "sha256:" + sha256(b"image").hexdigest()
OTHER_IMAGE = "sha256:" + sha256(b"other image").hexdigest()
LEAVES = {"bin/srf-vm-entry": b"relay", "bin/srf-identity-surface": b"surface",
          "bin/srf-identity-admin": b"helper", "guest/Image": b"kernel", "guest/root.raw": b"root"}
BUILT = {leaf: sha256(data).hexdigest() for leaf, data in LEAVES.items() if leaf.startswith("bin/")}
DRIVER_LINES = ["    pass"] * 2157 + [""] * (2810 - 2157)
DRIVER_LINES[1039] = "def open_desk(attempt):"
DRIVER_LINES[2011] = "def stop_desk(attempt):"


def digest(raw):
    return sha256(raw).hexdigest()


def write(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(r3.canonical(doc))
    return digest(path.read_bytes())


class InstallPreflightTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="b5-r3-preflight-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state, self.data = self.root / "state", self.root / "data"
        source = self.root / "source"
        pin = lambda label: sha256(label.encode()).hexdigest()  # noqa: E731 - distinct, never a placeholder
        self.pins = {
            "schema": r3.SCHEMA, "main_revision": "1" * 40, "tools_revision": "2" * 40,
            "image_id": IMAGE, "closure_dir": str(self.root / "closure"),
            "driver_sha256": "", "launcher_sha256": "", "srf_vm_entry_sha256": BUILT["bin/srf-vm-entry"],
            "closure_manifest_sha256": "", "runtime_sha256": pin("runtime"), "config_sha256": pin("config"),
            "guardian_jcs_sha256": pin("guardian"), "profile_sha256": "", "registry_sha256": pin("registry"),
        }
        self.driver = source / r3.RELATIVE["driver"]
        self.driver.parent.mkdir(parents=True)
        self.driver.write_text("\n".join(DRIVER_LINES) + "\n")
        self.pins["driver_sha256"] = digest(self.driver.read_bytes())
        (source / r3.RELATIVE["launcher"]).parent.mkdir(parents=True)
        (source / r3.RELATIVE["launcher"]).write_text("# launcher\n")
        self.pins["launcher_sha256"] = digest((source / r3.RELATIVE["launcher"]).read_bytes())
        (source / r3.RELATIVE["opensuperficies"]).mkdir(parents=True)
        self.adapter_map = source / r3.ADAPTER_MAP
        self.citations = {op: {"supported": True, "binding": {"kind": "core_route", "name": "qemu-desk", "source": {
            "path": r3.RELATIVE["driver"], "line_start": first, "line_end": last, "sha256": self.pins["driver_sha256"]}}}
            for op, (first, last, _) in r3.SPANS.items()}
        self.write_adapter()
        for key, name, prefix in (("cli", r3.RELATIVE["cli"], "_"), ("mcp", r3.RELATIVE["mcp"], "")):
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f'{prefix}HEADLESS_REGISTRY = "{self.pins["registry_sha256"]}"\n')
        self.source = source

        closure = Path(self.pins["closure_dir"])
        for leaf, data in LEAVES.items():
            (closure / leaf).parent.mkdir(parents=True, exist_ok=True)
            (closure / leaf).write_bytes(data)
        self.closure_files = {leaf: BUILT.get(leaf) or digest(data) for leaf, data in LEAVES.items()}
        self.write_closure()
        self.write_setup()
        self.write_profile()
        self.write_owner()
        self.write_service()
        self.inspect = lambda image_id: [{"Id": image_id, "Os": "linux", "Architecture": "arm64", "Config": {
            "Entrypoint": [r3.ENTRYPOINT], "User": "10001:10001"}}]

    def write_adapter(self):
        self.adapter_map.parent.mkdir(parents=True, exist_ok=True)
        self.adapter_map.write_bytes(r3.canonical({"vp_capsule_call": {"ops": self.citations}}))

    def write_closure(self):
        path = Path(self.pins["closure_dir"]) / "closure-manifest.json"
        path.write_bytes(r3.canonical({"schema": "vp.qemu_desk_vm_closure/v1", "image_id": IMAGE, "files": self.closure_files}))
        self.pins["closure_manifest_sha256"] = digest(path.read_bytes())

    def write_setup(self):
        self.registry = self.data / r3.REGISTRY
        write(self.registry, {"schema": "metaviewer-arm64-setup/v1", "vm_image": IMAGE,
                              "source_commit": self.pins["main_revision"], "source_root": str(self.source)})

    def write_profile(self, **image):
        guardian = self.root / "guardian.json"
        guardian.write_bytes(b"{}")
        self.profile_doc = {"schema": "vp.capsule_profile/v1", "profile_id": "notepad-vm",
                            "guardian_policy_sha256": self.pins["guardian_jcs_sha256"],
                            "image": {"name": "opensuperficies-vm-arm64:0.1.0", "image_sha256": IMAGE[7:],
                                      "runtime_sha256": self.pins["runtime_sha256"],
                                      "config_sha256": self.pins["config_sha256"], **image}}
        self.pins["profile_sha256"] = write(self.state / r3.STATE["profile"], self.profile_doc)
        self.guardian = guardian

    def write_owner(self):
        write(self.state / r3.STATE["owner"], {
            "contract_root": str(self.source), "journal_root": str(self.source), "evidence_root": str(self.source),
            "profile": {"path": str(self.state / r3.STATE["profile"]), "sha256": self.pins["profile_sha256"]},
            "guardian": {"path": str(self.guardian), "sha256": self.pins["guardian_jcs_sha256"]},
            "adapter": {"path": str(self.source / r3.RELATIVE["launcher"]), "sha256": self.pins["launcher_sha256"]},
            "tools_signer": {"key_path": str(self.guardian)}, "main_signer": {"key_path": str(self.guardian)}})

    def write_service(self):
        path = self.state / r3.STATE["service"]
        cutover = self.root / "cutover.json"
        cutover.write_bytes(b"{}")
        write(path, {"cutover_path": str(cutover), "cutover_sha256": digest(cutover.read_bytes()),
                     "profiles": {self.pins["profile_sha256"]: {"guardian_digest_mode": r3.JCS_MODE,
                                                                "guardian_path": str(self.guardian),
                                                                "guardian_sha256": self.pins["guardian_jcs_sha256"]}}})
        self.service_path = path

    def problems(self):
        return [code for code, _, _ in r3.blockers(
            self.pins, state_dir=self.state, data_home=self.data, inspect=self.inspect,
            live_lines=None, endpoint=self.root / "absent.sock", build=lambda: dict(BUILT), unit_path=None)]

    def rewrite(self, path, change):
        doc = json.loads(path.read_bytes())
        change(doc)
        path.write_bytes(r3.canonical(doc))

    def test_aligned_records_are_ready_and_nothing_is_written(self):
        before = {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}
        self.assertEqual(self.problems(), [])
        self.assertEqual(before, {path: path.read_bytes() for path in before})

    def test_stale_image_or_closure_refuses(self):
        self.rewrite(self.registry, lambda doc: doc.update(vm_image=OTHER_IMAGE))
        self.assertIn("SETUP_STALE_IMAGE", self.problems())
        self.write_setup()
        relay = Path(self.pins["closure_dir"]) / "bin/srf-vm-entry"
        relay.write_bytes(b"stale relay")
        self.assertIn("CLOSURE_LEAF_MISMATCH", self.problems())
        relay.write_bytes(LEAVES["bin/srf-vm-entry"])
        self.rewrite(Path(self.pins["closure_dir"]) / "closure-manifest.json", lambda doc: doc.update(image_id=OTHER_IMAGE))
        self.assertEqual(self.problems(), ["CLOSURE_STALE", "CLOSURE_STALE"])
        self.write_closure()
        self.assertEqual([item[:2] for item in r3.check_image(IMAGE, lambda image_id: [])], [("IMAGE_ABSENT", IMAGE)])

    def test_placeholder_profile_refuses_before_any_other_profile_finding(self):
        path = self.state / r3.STATE["profile"]
        doc = dict(self.profile_doc, image=dict(self.profile_doc["image"], runtime_sha256="1" * 64, config_sha256="5" * 64))
        path.write_bytes(r3.canonical(doc))
        self.assertIn("PROFILE_PLACEHOLDER", self.problems())
        self.pins["profile_sha256"] = "f" * 64
        self.assertEqual(self.problems(), ["PINS_PLACEHOLDER"])

    def test_stale_driver_citation_and_unregistered_profile_refuse(self):
        self.citations["stop"]["binding"]["source"]["sha256"] = "d" * 64
        self.write_adapter()
        self.assertEqual(self.problems(), ["CITATION_STALE"])
        self.citations["stop"]["binding"]["source"]["sha256"] = self.pins["driver_sha256"]
        self.write_adapter()
        self.rewrite(self.service_path, lambda doc: doc["profiles"].pop(self.pins["profile_sha256"]))
        self.assertEqual(self.problems(), ["SERVICE_PROFILE_UNREGISTERED"])
        self.write_service()
        self.rewrite(self.service_path, lambda doc: doc["profiles"][self.pins["profile_sha256"]].update(guardian_digest_mode="raw-sha256"))
        self.assertEqual(self.problems(), ["GUARDIAN_MODE_RAW"])
        self.write_service()
        self.assertEqual(self.problems(), [])
        self.assertEqual(r3.check_source(str(self.source), self.pins, lambda: {"bin/srf-vm-entry": "0" * 64}),
                         [("CLOSURE_RELAY_STALE", "bin/srf-vm-entry",
                           "The registered tree builds a different relay than the pins.")])
        self.assertEqual(r3.check_source(str(self.source), self.pins, lambda: None)[0][:2],
                         ("SOURCE_BUILD_FAILED", r3.RELATIVE["opensuperficies"]))


if __name__ == "__main__":
    unittest.main()
