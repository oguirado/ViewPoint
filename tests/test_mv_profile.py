"""Slice 1 profile metadata: public identity metadata only, no payload, no write.

Every fixture here is synthetic and lives in a temporary directory: the store
holds a metadata record, a profile directory, a lease record and the operator
eligibility record, and nothing else. No test reads a real identity store, a
credential, a keyring, a cookie or a profile payload. The store's own reader is
exercised as shipped, so a test caption that says `available` means the reader
accepted the record and the lease record under the store's acceptance rules.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tools.check_contracts import ValidationError, Validator  # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "tools" / (name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mvp = _load("mv_profile")
contract = _load("mv_profile_contract")
reader = mvp.store

RECORD_KEYS = {"profile_id", "display_name", "kind", "availability"}
PAGE_KEYS = {"items", "next_cursor"}
SELECTION_KEYS = {"agent_id", "profile_id", "kind"}
REPLY_KEYS = {"schema", "op", "request_id", "ok", "result", "error", "evidence"}
ERROR_KEYS = {"code", "reason", "retry_after", "next_command"}
FORBIDDEN_WORDS = ("path", "credential", "token", "cookie", "keyring", "holder",
                   "secret", "password", "session-store")
AGENT = "harness-slice1"
ADAPTER = "srf-identity-surface"
LEASE_HOLDER = "srf-id-fixture-holder"

CLI_WRAPPER = (
    "import importlib.util as u, os, sys; "
    "s = u.spec_from_file_location('mv_profile', sys.argv[1]); "
    "m = u.module_from_spec(s); s.loader.exec_module(m); "
    "m.DEFAULT_PROFILE_UID = os.getuid(); "
    "m.authorized_eligibility = lambda root: m.load_eligibility("
    "fixture_document(m.store, root)); "
    "sys.exit(m.main(sys.argv[2:]))"
)


def fixture_document(store, root):
    """Supply synthetic eligibility to unit tests of the store and the CLI."""
    try:
        digest = hashlib.sha256((root.path / "eligibility.json").read_bytes()).hexdigest()
        return store.read_eligibility(root, digest)
    except (OSError, ValueError, store.RecordAbsent, store.RecordCorrupt):
        return None


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="profile-fixture-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home, self.state = self.base / "home", self.base / "state"
        self.store = self.base / "store"
        self.bin = self.base / "bin"
        for directory in (self.home, self.state, self.bin, self.store):
            directory.mkdir(mode=0o700)
        for name in ("metadata", "profiles", "locks"):
            (self.store / name).mkdir(mode=0o700)
        self.registered = []
        self.write_registry()
        self.validator = Validator(REPO / "contracts/v0.2")

    # --- fixtures ----------------------------------------------------------

    def write_registry(self, agents=None, adapters=None, profiles=None):
        """The operator-provisioned record the store carries, closed at each level."""
        if profiles is None:
            profiles = [{"profile_id": profile_id, "kind": "vm", "adapter": ADAPTER}
                        for profile_id in self.registered]
        if agents is None:
            agents = [{"agent_id": AGENT, "uid": os.getuid(), "kinds": ["vm"],
                       "profiles": list(self.registered)}]
        if adapters is None:
            adapters = [{"adapter": ADAPTER, "kind": "vm", "qualified": True}]
        document = {"schema": contract.ELIGIBILITY_SCHEMA, "agents": agents,
                    "adapters": adapters, "profiles": profiles}
        path = self.store / "eligibility.json"
        path.write_text(json.dumps(document))
        path.chmod(0o600)
        return path

    def add(self, profile_id, label="Fixture", browser="firefox", domains=("example.test",),
            created=1, last_login=None, extra=None, profile="ok", admit=True):
        """Synthetic public metadata only: never a real profile or payload."""
        record = {"profile_id": profile_id, "browser": browser, "account_label": label,
                  "allowed_domains": list(domains), "created_unix": created,
                  "last_login_unix": last_login}
        if extra:
            record.update(extra)
        path = self.store / "metadata" / (profile_id + ".json")
        path.write_text(json.dumps(record))
        path.chmod(0o600)
        directory = self.store / "profiles" / profile_id
        if profile == "ok" and not directory.exists():
            directory.mkdir(mode=0o700)
        elif profile == "unsafe" and not directory.exists():
            directory.mkdir(mode=0o755)
        if admit and profile_id not in self.registered:
            self.registered.append(profile_id)
            self.write_registry()
        return path

    def write_lease(self, profile_id, active, holder=LEASE_HOLDER, token=None):
        record = {"holder": holder, "acquire_counter": 1, "acquired_unix": 1700000000,
                  "token_sha256": ("0" * 64 if active else "") if token is None else token,
                  "active": active}
        path = self.store / "locks" / (profile_id + ".json")
        path.write_text(json.dumps(record))
        path.chmod(0o600)
        return path

    def profiles(self, uid=None, eligibility="default", profile_uid=None, path=None, module=mvp):
        root = self.enterContext(module.store.store_root(path or self.store, self.home))
        if eligibility == "default":
            eligibility = module.load_eligibility(fixture_document(module.store, root))
        return module.Profiles(root, os.getuid() if uid is None else uid, eligibility,
                               os.getuid() if profile_uid is None else profile_uid)

    def lease_state(self, profile_id):
        with reader.store_root(self.store, self.home) as root:
            return reader.lease_state(root, profile_id)

    def env(self, **extra):
        values = dict(os.environ,
                      SRF_IDENTITY_STORE_ROOT=str(self.store),
                      MV_MW_HOME=str(self.home),
                      MV_SRF_BIN_DIR=str(self.bin),
                      MV_SRF_STATE_DIR=str(self.state))
        for key in ("MV_SRF_LIVE_PROFILE", "MV_ARM64_CAPSULES", "MV_PROFILE_CALLER",
                    "SRF_PROFILE_ELIGIBILITY"):
            values.pop(key, None)
        values.update(extra)
        return values

    def request(self, value, name="request.json"):
        path = self.base / name
        path.write_text(value if isinstance(value, str) else json.dumps(value))
        return str(path)

    def cli(self, *args, env=None):
        return subprocess.run([sys.executable, str(REPO / "tools/mv_profile.py"), *args],
                              env=self.env() if env is None else env,
                              capture_output=True, text=True, cwd=str(REPO))

    def cli_owning_fixture(self, *args, env=None, timeout=None, stdout=None):
        """Unit fixture for CLI behavior, eligibility shape and native records.

        test_mv_profile_host.py exercises both entry points with the operator
        registry and native owner checks enabled. `stdout` defaults to a pipe;
        a caller may hand the verb a device it cannot write to instead.
        """
        unit_bootstrap = (
            "import sys; sys.path.insert(0, %r); "
            "from test_mv_profile import fixture_document; "
            % str(REPO / "tests")
        )
        return subprocess.run([sys.executable, "-B", "-c", unit_bootstrap + CLI_WRAPPER,
                               str(REPO / "tools/mv_profile.py"), *args],
                              env=self.env() if env is None else env,
                              stdout=subprocess.PIPE if stdout is None else stdout,
                              stderr=subprocess.PIPE, text=True, cwd=str(REPO), timeout=timeout)

    def snapshot(self):
        """Every path with its mode, inode, ctime, mtime and content digest."""
        rows = {}
        for path in sorted(self.base.rglob("*")):
            st = path.lstat()
            digest = (hashlib.sha256(path.read_bytes()).hexdigest()
                      if path.is_file() else None)
            rows[str(path.relative_to(self.base))] = (
                st.st_mode, st.st_ino, st.st_size, st.st_ctime_ns, st.st_mtime_ns, digest)
        return rows

    def validate(self, value):
        self.validator.validate(value, self.validator.load("profile.schema.json"))

    def select(self, profile_id="perfil-fixture", agent=AGENT, kind="vm"):
        return self.profiles().select({"agent_id": agent, "profile_id": profile_id,
                                       "kind": kind})

    def assert_refused(self, code, call, *args, **kwargs):
        with self.assertRaises(mvp.Refused) as raised:
            call(*args, **kwargs)
        self.assertEqual(raised.exception.code, code)
        return raised.exception

    # --- the Profile and ProfilePage records -------------------------------

    def test_profile_page_shape_and_null_cursor(self):
        for name in ("compartido", "nuevo-perfil", "perfil2-qemu"):
            self.add(name)
        first = self.profiles().list({"limit": 2, "cursor": None})
        self.assertEqual(set(first), PAGE_KEYS)
        self.assertEqual([row["profile_id"] for row in first["items"]],
                         ["compartido", "nuevo-perfil"])
        for entry in first["items"]:
            self.assertEqual(set(entry), RECORD_KEYS)
            self.assertEqual(entry["kind"], "vm")
        self.assertTrue(contract.CURSOR_RE.fullmatch(first["next_cursor"]))
        self.validate(first)
        last = self.profiles().list({"limit": 2, "cursor": first["next_cursor"]})
        self.assertEqual([row["profile_id"] for row in last["items"]], ["perfil2-qemu"])
        self.assertIsNone(last["next_cursor"])
        self.validate(last)
        # The ordinary end of a scan is an empty final page with a null cursor.
        for name in ("compartido", "nuevo-perfil", "perfil2-qemu"):
            (self.store / "metadata" / (name + ".json")).unlink()
        self.assertEqual(self.profiles().list({"limit": 4, "cursor": None}),
                         {"items": [], "next_cursor": None})

    def test_profile_has_no_path_or_credential_fields(self):
        self.add("compartido", "Compartido")
        entry = self.profiles().list({"limit": 8, "cursor": None})["items"][0]
        self.assertEqual(set(entry), RECORD_KEYS)
        # The ordinary label survives the projection; only a path is suppressed.
        self.assertEqual(entry["display_name"], "Compartido")
        rendered = json.dumps(entry).lower()
        for word in FORBIDDEN_WORDS:
            self.assertNotIn(word, rendered)
        for secret in (str(self.store), LEASE_HOLDER, "Cookies.binarycookies"):
            self.assertNotIn(secret, json.dumps(entry))
        self.validate(entry)
        # An offered credential field is not filtered out, it makes the record
        # corrupt: the store's own reader rejects unknown fields, so nothing is
        # read at all and no secret can survive into a page.
        self.add("perfil2-qemu", extra={"cookie_jar": "Cookies.binarycookies",
                                        "keyring_token": "FIXTURE-TOKEN",
                                        "raw_profile_path": "/var/lib/profiles/x"})
        self.assert_refused("PROFILE_NOT_ADMITTED", self.profiles().list,
                            {"limit": 8, "cursor": None})
        refused = self.cli_owning_fixture("list", "--limit", "8")
        self.assertEqual(refused.returncode, 3, refused.stderr)
        self.assertNotIn("FIXTURE-TOKEN", refused.stdout + refused.stderr)
        # An identifier that is a raw profile path is not a reference at all.
        with self.assertRaises(ValidationError):
            self.validate({"profile_id": str(self.store / "profiles/compartido"),
                           "display_name": "Compartido", "kind": "vm",
                           "availability": "available"})

    def test_path_shaped_labels_are_not_published(self):
        """A valid native label can be a path; the record never carries one."""
        self.add("perfil-fixture", str(self.store / "profiles" / "perfil-fixture"))
        self.add("otro-perfil", "../profiles/otro-perfil")
        self.add("tercer-perfil", "~/profiles/tercer-perfil")
        # The tilde prefix alone is enough: no separator is needed for it.
        self.add("cuarto-perfil", "~cuarto")
        self.add("quinto-perfil", "C:private-profile")
        page = self.profiles().list({"limit": 8, "cursor": None})
        self.assertEqual([entry["display_name"] for entry in page["items"]], [""] * 5)
        rendered = json.dumps(page)
        for fragment in (str(self.store), "profiles/", "~/", "C:private-profile"):
            self.assertNotIn(fragment, rendered)
        # The seam refuses a path-shaped display_name even from a producer that
        # would emit one, so no boundary can forward it.
        for label in (str(self.store / "profiles" / "perfil-fixture"), "../x", "~/x",
                      "a\\b", "..", "~cuarto", "C:private-profile"):
            with self.subTest(label=label):
                with self.assertRaises(contract.ReplyInvalid):
                    contract.check_profile({"profile_id": "perfil-fixture",
                                            "display_name": label, "kind": "vm",
                                            "availability": "available"})
                with self.assertRaises(contract.ReplyInvalid):
                    contract.checked_reply("profile_list", contract.result_reply(
                        "profile_list",
                        {"items": [{"profile_id": "perfil-fixture", "display_name": label,
                                    "kind": "vm", "availability": "available"}],
                         "next_cursor": None}), 0)
        # The public CLI carries the empty label as well.
        run = self.cli_owning_fixture("list", "--limit", "8")
        self.assertEqual(run.returncode, 0, run.stderr)
        reply = json.loads(run.stdout)
        self.assertEqual([entry["display_name"] for entry in reply["result"]["items"]],
                         [""] * 5)
        self.assertNotIn(str(self.store), run.stdout + run.stderr)
        for entry in reply["result"]["items"]:
            self.validate(entry)

    def test_an_ordinary_label_is_published_unchanged(self):
        """Proposal 1's other half: a plain label must survive the projection.

        Only a separator, a leading tilde, a `<letter>:` drive prefix or
        `.`/`..` is suppressed. One path component is not a path -- a label equal
        to the profile's own identifier discloses nothing the public `profile_id`
        does not -- so it is published as it stands, through the projection and
        through the CLI.
        """
        self.add("perfil-fixture", "Compartido")
        page = self.profiles().list({"limit": 8, "cursor": None})
        self.assertEqual(page["items"][0]["display_name"], "Compartido")
        run = self.cli_owning_fixture("list", "--limit", "8")
        self.assertEqual(run.returncode, 0, run.stderr)
        reply = json.loads(run.stdout)
        self.assertEqual(reply["result"]["items"][0]["display_name"], "Compartido")
        self.assertNotIn(str(self.store), run.stdout + run.stderr)
        self.add("segundo-perfil", "perfil-fixture")
        page = self.profiles().list({"limit": 8, "cursor": None})
        self.assertEqual([entry["display_name"] for entry in page["items"]],
                         ["Compartido", "perfil-fixture"])

    def test_request_input_must_be_a_regular_file(self):
        """A nonregular --json-arg is usage, and only the inspection can say so.

        Every subcase carries a request that is already valid for the verb it
        runs, so a followed symlink or a served FIFO answers with a page: the
        refusal can come only from `os.O_NOFOLLOW` and `stat.S_ISREG`, and
        removing either one changes what the caller receives.
        """
        self.add("perfil-fixture")
        target = self.request({"limit": 2}, "target.json")
        link = self.base / "request.link"
        link.symlink_to(target)
        fifo = self.base / "request.fifo"
        os.mkfifo(fifo)
        # A FIFO that already holds a valid request: this process keeps both
        # ends, so the reader cannot block and the bytes are there to be read.
        holder = os.open(fifo, os.O_RDWR | os.O_NONBLOCK)
        self.addCleanup(os.close, holder)
        os.write(holder, json.dumps({"limit": 2}).encode("ascii"))
        for path in (link, fifo, self.base):
            with self.subTest(path=path.name):
                run = self.cli_owning_fixture("list", "--json-arg", str(path), timeout=20)
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertEqual(run.stdout, "")
                self.assertEqual(run.stderr.strip(), "mv_profile: usage_error")
                self.assertNotIn("Traceback", run.stderr)
        # A regular file at the same path still serves the request.
        served = self.cli_owning_fixture("list", "--json-arg", target)
        self.assertEqual(served.returncode, 0, served.stderr)
        self.assertEqual([entry["profile_id"] for entry in
                          json.loads(served.stdout)["result"]["items"]], ["perfil-fixture"])

    def test_empty_display_name_still_validates(self):
        # QUESTIONS.md Q11 settled this at the schema: no minLength, no refusal.
        self.validate({"items": [{"profile_id": "nuevo-perfil", "display_name": "",
                                  "kind": "vm", "availability": "unavailable"}],
                       "next_cursor": None})
        for example in ("profile.valid.page-first.json", "profile.valid.unavailable.json"):
            self.validate(json.loads((REPO / "contracts/examples/v0.2" / example).read_text()))
        # The store itself never holds an empty label (store.go validateIdentity),
        # so the producer cannot emit one: a blank label is a corrupt record and
        # is refused, while the schema above still accepts the value Q11 names.
        self.add("nuevo-perfil", "")
        self.assert_refused("PROFILE_NOT_ADMITTED", self.profiles().list,
                            {"limit": 1, "cursor": None})

    def test_records_the_store_would_reject_are_refused(self):
        for name, kwargs in (("aceptado", {}),
                             ("mixto", {"browser": "browser"}),
                             ("viejo", {"created": 0}),
                             ("etiqueta", {"label": " padded"}),
                             ("dominio", {"domains": ("Example.test",)}),
                             ("orden", {"domains": ("b.test", "a.test")})):
            with self.subTest(record=name):
                self.add(name, **kwargs)
                if kwargs:
                    self.assert_refused("PROFILE_NOT_ADMITTED", self.profiles().list,
                                        {"limit": 8, "cursor": None})
                    (self.store / "metadata" / (name + ".json")).unlink()
        self.assertEqual([row["profile_id"] for row in
                          self.profiles().list({"limit": 8, "cursor": None})["items"]],
                         ["aceptado"])

    def test_record_rules_match_the_native_validator_at_its_edges(self):
        """The label and integer rules the Go validator applies, at their edges."""
        for label in ("power\u0085label", "power\u007flabel", "tab\tlabel"):
            with self.subTest(label=label):
                self.assertFalse(reader._label_valid(label))
        self.assertTrue(reader._label_valid("\u00e9t\u00e9"))
        self.add("perfil-fixture", admit=True)
        for value, ok in ((reader.INT64_MAX, True), (reader.INT64_MAX + 1, False),
                          (2 ** 63, False), (1.0, False), (True, False)):
            with self.subTest(created=value):
                self.add("perfil-fixture", created=value)
                if ok:
                    self.assertEqual(
                        [row["profile_id"] for row in
                         self.profiles().list({"limit": 4, "cursor": None})["items"]],
                        ["perfil-fixture"])
                else:
                    self.assert_refused("PROFILE_NOT_ADMITTED", self.profiles().list,
                                        {"limit": 4, "cursor": None})
        self.add("perfil-fixture", created=1, last_login=reader.INT64_MAX)
        self.assertEqual(self.profiles().list({"limit": 4, "cursor": None})["items"][0]
                         ["profile_id"], "perfil-fixture")
        self.add("perfil-fixture", created=1, last_login=reader.INT64_MAX + 1)
        self.assert_refused("PROFILE_NOT_ADMITTED", self.profiles().list,
                            {"limit": 4, "cursor": None})

    # --- selection and operator authority ---------------------------------

    def test_select_returns_selection_and_writes_no_default(self):
        self.add("perfil-fixture", "Perfil2 (QEMU desk)")
        request = self.request({"agent_id": AGENT, "profile_id": "perfil-fixture",
                                "kind": "vm"})
        before = self.snapshot()
        selection = self.select()
        self.assertEqual(selection, {"agent_id": AGENT, "profile_id": "perfil-fixture",
                                     "kind": "vm"})
        self.assertEqual(set(selection), SELECTION_KEYS)
        self.validate(selection)
        self.assertEqual(self.snapshot(), before, "select must write no global default")
        # The CLI takes the same path and writes nothing either.
        run = self.cli_owning_fixture("select", "--json-arg", request)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["result"], selection)
        self.assertEqual(self.snapshot(), before)

    def test_selection_requires_operator_provisioned_eligibility(self):
        self.add("perfil-fixture")
        selection = {"agent_id": AGENT, "profile_id": "perfil-fixture", "kind": "vm"}
        request = self.request(selection, "s.json")
        record = self.store / "eligibility.json"
        original = record.read_text()
        open_record = json.loads(original)
        open_record["default_profile"] = "perfil-fixture"
        variants = {
            "absent": None,
            "world-readable": original,
            "open-record": json.dumps(open_record),
            "wrong-schema": json.dumps(dict(json.loads(original), schema="wrong-version")),
        }
        for name, text in variants.items():
            with self.subTest(eligibility=name):
                if text is None:
                    record.unlink()
                else:
                    record.write_text(text)
                    record.chmod(0o644 if name == "world-readable" else 0o600)
                with reader.store_root(self.store, self.home) as root:
                    document = fixture_document(reader, root)
                loaded = mvp.load_eligibility(document)
                self.assertIsNone(loaded, "unproven evidence establishes no authority")
                self.assert_refused("FORBIDDEN", self.profiles(eligibility=loaded).select, selection)
                run = self.cli_owning_fixture("select", "--json-arg", request)
                self.assertEqual(run.returncode, 3, run.stderr)
                self.assertEqual(json.loads(run.stdout)["error"]["code"], "FORBIDDEN")
        # With the record present the same tuple is admitted.
        self.write_registry()
        self.assertEqual(self.select()["profile_id"], "perfil-fixture")

    def test_eligibility_ignores_actor_and_path_environment_overrides(self):
        """No environment variable names the record or the caller it admits."""
        self.add("perfil-fixture", admit=False)
        outside = self.base / "outside.json"
        outside.write_text(json.dumps({"schema": contract.ELIGIBILITY_SCHEMA,
                                       "agents": [{"agent_id": AGENT, "uid": os.getuid(),
                                                   "kinds": ["vm"],
                                                   "profiles": ["perfil-fixture"]}],
                                       "adapters": [{"adapter": ADAPTER, "kind": "vm",
                                                     "qualified": True}],
                                       "profiles": [{"profile_id": "perfil-fixture",
                                                     "kind": "vm", "adapter": ADAPTER}]}))
        outside.chmod(0o600)
        # The module exposes no eligibility or caller environment seam at all.
        for name in ("ELIGIBILITY_ENV", "CALLER_ENV", "SRF_PROFILE_ELIGIBILITY",
                     "MV_PROFILE_CALLER"):
            self.assertFalse(hasattr(mvp, name), name)
        run = self.cli_owning_fixture("select", "--json-arg", self.request(
            {"agent_id": AGENT, "profile_id": "perfil-fixture", "kind": "vm"}), env=self.env(
            SRF_PROFILE_ELIGIBILITY=str(outside), MV_PROFILE_CALLER=AGENT))
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertEqual(json.loads(run.stdout)["error"]["code"], "FORBIDDEN")
        # A valid fixture grant admits the same request despite the ignored overrides.
        self.registered.append("perfil-fixture")
        self.write_registry()
        run = self.cli_owning_fixture("select", "--json-arg", self.request(
            {"agent_id": AGENT, "profile_id": "perfil-fixture", "kind": "vm"},
            "ok.json"), env=self.env(SRF_PROFILE_ELIGIBILITY=str(outside),
                                     MV_PROFILE_CALLER="someone-else"))
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_caller_identity_is_the_kernel_not_the_environment(self):
        self.assertEqual(mvp.caller_identity(), os.getuid())
        with mock.patch.dict(os.environ, {"MV_PROFILE_CALLER": "someone-else"}):
            self.assertEqual(mvp.caller_identity(), os.getuid())
        # A process whose real and effective uid disagree has no caller this host
        # can present, and it refuses instead of choosing one of the two.
        uid = os.getuid()
        with mock.patch.object(mvp.os, "getresuid", return_value=(uid, uid + 1, uid)):
            self.assert_refused("FORBIDDEN", mvp.caller_identity)

    def test_agent_is_bound_to_the_callers_uid(self):
        self.add("perfil-fixture")
        self.assertEqual(self.select()["agent_id"], AGENT)
        # Only the actor's uid varies: the client claims the same agent id, and
        # the record does not bind that agent to the caller's kernel uid.
        self.write_registry(agents=[{"agent_id": AGENT, "uid": os.getuid() + 1,
                                     "kinds": ["vm"], "profiles": ["perfil-fixture"]}])
        self.assert_refused("FORBIDDEN", self.select)
        run = self.cli_owning_fixture("select", "--json-arg", self.request(
            {"agent_id": AGENT, "profile_id": "perfil-fixture", "kind": "vm"}))
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertEqual(json.loads(run.stdout)["error"]["code"], "FORBIDDEN")

    def test_unlisted_actor_is_forbidden_with_everything_else_fixed(self):
        self.add("perfil-fixture")
        self.assertEqual(self.select(agent=AGENT)["agent_id"], AGENT)
        # Only the actor varies; the profile and the kind stay eligible.
        run = self.cli_owning_fixture("select", "--json-arg", self.request(
            {"agent_id": "harness-other", "profile_id": "perfil-fixture", "kind": "vm"}))
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertEqual(json.loads(run.stdout)["error"]["code"], "FORBIDDEN")
        self.assert_refused("FORBIDDEN", self.select, agent="harness-other")

    def test_unqualified_adapter_is_unsupported_capability(self):
        self.add("perfil-fixture")
        # Only the adapter qualification varies; actor, profile and kind stay.
        self.write_registry(adapters=[{"adapter": ADAPTER, "kind": "vm", "qualified": False}])
        self.assertEqual(self.profiles().list({"limit": 8, "cursor": None}),
                         {"items": [], "next_cursor": None},
                         "an unqualified adapter is not offered as a Profile")
        self.assert_refused("UNSUPPORTED_CAPABILITY", self.select)
        run = self.cli_owning_fixture("select", "--json-arg", self.request(
            {"agent_id": AGENT, "profile_id": "perfil-fixture", "kind": "vm"}),)
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertEqual(json.loads(run.stdout)["error"]["code"], "UNSUPPORTED_CAPABILITY")
        # A record that names a kind other than vm is malformed, not a licence:
        # it grants nothing at all.
        self.write_registry(agents=[{"agent_id": AGENT, "uid": os.getuid(),
                                     "kinds": ["docker"], "profiles": ["perfil-fixture"]}])
        self.assertIsNone(self.profiles().eligibility)
        self.assert_refused("FORBIDDEN", self.select)

    def test_profile_must_be_bound_to_a_qualified_adapter(self):
        self.add("perfil-fixture")
        self.assertEqual([row["profile_id"] for row in
                          self.profiles().list({"limit": 8, "cursor": None})["items"]],
                         ["perfil-fixture"])
        # Only the operator binding varies: the profile record stays in the store.
        self.write_registry(profiles=[{"profile_id": "otro-perfil", "kind": "vm",
                                       "adapter": ADAPTER}],
                            agents=[{"agent_id": AGENT, "uid": os.getuid(), "kinds": ["vm"],
                                     "profiles": ["otro-perfil"]}])
        self.assertEqual(self.profiles().list({"limit": 8, "cursor": None}),
                         {"items": [], "next_cursor": None})
        self.assert_refused("PROFILE_NOT_ADMITTED", self.select)
        # Only the actor's profile list varies: the profile is admitted for the
        # store, but not for this actor.
        self.write_registry(agents=[{"agent_id": AGENT, "uid": os.getuid(), "kinds": ["vm"],
                                     "profiles": []}])
        self.assertEqual([row["profile_id"] for row in
                          self.profiles().list({"limit": 8, "cursor": None})["items"]],
                         ["perfil-fixture"])
        self.assert_refused("PROFILE_NOT_ADMITTED", self.select)
        # An adapter is a registered name, never a path: a record that names one
        # as a path is malformed and therefore grants nothing at all.
        self.write_registry(adapters=[{"adapter": "/usr/lib/adapter", "kind": "vm",
                                       "qualified": True}],
                            profiles=[{"profile_id": "perfil-fixture", "kind": "vm",
                                       "adapter": "/usr/lib/adapter"}])
        self.assertIsNone(self.profiles().eligibility)
        self.assert_refused("FORBIDDEN", self.select)

    def test_unknown_profile_is_profile_not_admitted(self):
        self.add("perfil-fixture")
        self.assert_refused("PROFILE_NOT_ADMITTED", self.select, profile_id="ausente")
        # A protocol-valid identifier the store cannot hold is refused, not
        # fabricated: `Perfil_2` is an Id but not a store identifier.
        self.assert_refused("PROFILE_NOT_ADMITTED", self.select, profile_id="Perfil_2")
        run = self.cli_owning_fixture("select", "--json-arg", self.request(
            {"agent_id": AGENT, "profile_id": "ausente", "kind": "vm"}))
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertEqual(json.loads(run.stdout)["error"]["code"], "PROFILE_NOT_ADMITTED")

    def test_incompatible_kind_is_unsupported_capability(self):
        self.add("perfil-fixture")
        for kind in ("docker", "browser", "wasi", "VM"):
            with self.subTest(kind=kind):
                self.assert_refused("UNSUPPORTED_CAPABILITY", self.select, kind=kind)
        # The kind check runs before authority: an unlisted actor cannot turn an
        # unsupported kind into an actor refusal.
        self.assert_refused("UNSUPPORTED_CAPABILITY", self.select,
                            agent="harness-other", kind="docker")
        # At the published boundary the same value is malformed, not a finding:
        # the contract binds Selection.kind to the one admitted constant.
        run = self.cli_owning_fixture("select", "--json-arg", self.request(
            {"agent_id": AGENT, "profile_id": "perfil-fixture", "kind": "docker"}))
        self.assertEqual(run.returncode, 2, run.stderr)
        self.assertEqual(run.stdout, "")

    def test_held_profile_is_metadata_only(self):
        self.add("compartido", "Compartido")
        self.write_lease("compartido", active=True)
        self.add("perfil-fixture")
        rows = {row["profile_id"]: row for row in
                self.profiles().list({"limit": 8, "cursor": None})["items"]}
        self.assertEqual(rows["compartido"]["availability"], "held")
        self.assertEqual(rows["perfil-fixture"]["availability"], "available")
        self.assertEqual(set(rows["compartido"]), RECORD_KEYS)
        self.assertNotIn(LEASE_HOLDER, json.dumps(rows))
        self.assert_refused("BUSY", self.select, profile_id="compartido")
        # A released lease is availability again, and it still reads no payload.
        self.write_lease("compartido", active=False)
        self.assertEqual(self.select(profile_id="compartido")["profile_id"], "compartido")

    def test_unprovable_lease_is_custody_unproved(self):
        self.add("perfil-fixture")
        corrupt = ({"active": False},
                   {"holder": LEASE_HOLDER, "acquire_counter": 0, "acquired_unix": 1700000000,
                    "token_sha256": "", "active": False},
                   {"holder": "bad holder!", "acquire_counter": 1, "acquired_unix": 1700000000,
                    "token_sha256": "", "active": False},
                   {"holder": LEASE_HOLDER, "acquire_counter": 1, "acquired_unix": 1700000000,
                    "token_sha256": "ff", "active": True})
        for record in corrupt:
            with self.subTest(record=record):
                path = self.store / "locks" / "perfil-fixture.json"
                path.write_text(json.dumps(record))
                path.chmod(0o600)
                self.assertEqual(self.lease_state("perfil-fixture"), "invalid")
                rows = {row["profile_id"]: row for row in
                        self.profiles().list({"limit": 2, "cursor": None})["items"]}
                self.assertEqual(rows["perfil-fixture"]["availability"], "unavailable")
                self.assert_refused("CUSTODY_UNPROVED", self.select)
        # An oversized record is not read at all.
        path = self.store / "locks" / "perfil-fixture.json"
        path.write_bytes(b"{" + b" " * (reader.MAX_RECORD_BYTES + 8) + b"}")
        path.chmod(0o600)
        self.assertEqual(self.lease_state("perfil-fixture"), "invalid")
        self.assert_refused("CUSTODY_UNPROVED", self.select)

    def test_lease_without_a_proven_locks_directory_is_not_availability(self):
        """An absent lease is availability only inside a proven control directory."""
        self.add("perfil-fixture")
        self.assertEqual(self.profiles().list({"limit": 2, "cursor": None})["items"][0]
                         ["availability"], "available")
        shutil.rmtree(self.store / "locks")
        with self.assertRaises(reader.StoreUnavailable):
            self.lease_state("perfil-fixture")
        # The whole store is unavailable, so neither verb projects availability.
        run = self.cli_owning_fixture("list", "--limit", "2")
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertEqual(json.loads(run.stdout)["error"]["code"], "PROFILE_NOT_ADMITTED")
        # A locks directory that is not private is unproven custody, not release.
        (self.store / "locks").mkdir(mode=0o700)
        (self.store / "locks").chmod(0o755)
        with self.assertRaises(reader.StoreUnavailable):
            self.lease_state("perfil-fixture")
        (self.store / "locks").chmod(0o700)
        self.assertEqual(self.lease_state("perfil-fixture"), "absent")

    def test_store_requires_every_control_directory(self):
        self.add("perfil-fixture")
        with reader.store_root(self.store, self.home) as root:
            self.assertEqual(root.path, self.store)
        for name in ("profiles", "locks", "metadata"):
            with self.subTest(directory=name):
                target = self.store / name
                moved = self.base / ("moved-" + name)
                target.rename(moved)
                with self.assertRaises(reader.StoreUnavailable), reader.store_root(self.store, self.home):
                    self.fail("missing control directory was opened")
                moved.rename(target)
        # A symlinked control directory is not a control directory.
        real = self.store / "locks"
        elsewhere = self.base / "elsewhere-locks"
        real.rename(elsewhere)
        real.symlink_to(elsewhere, target_is_directory=True)
        with self.assertRaises(reader.StoreUnavailable), reader.store_root(self.store, self.home):
            self.fail("symlinked control directory was opened")
        real.unlink()
        elsewhere.rename(real)

    def test_unsafe_profile_directory_is_not_admitted(self):
        self.add("perfil-fixture", profile="unsafe")
        rows = {row["profile_id"]: row for row in
                self.profiles().list({"limit": 2, "cursor": None})["items"]}
        self.assertEqual(rows["perfil-fixture"]["availability"], "unavailable")
        self.assert_refused("PROFILE_NOT_ADMITTED", self.select)

    # --- read-only proof ---------------------------------------------------

    def test_verbs_leave_an_existing_store_untouched(self):
        self.add("perfil-fixture", "Fixture")
        self.add("compartido", "Compartido")
        self.write_lease("compartido", active=True)
        request = self.request({"agent_id": AGENT, "profile_id": "perfil-fixture",
                                "kind": "vm"})
        before = self.snapshot()
        for argv in (("list", "--limit", "8"), ("select", "--json-arg", request)):
            with self.subTest(argv=argv):
                run = self.cli_owning_fixture(*argv)
                self.assertIn(run.returncode, (0, 3), run.stderr)
        self.assertEqual(self.snapshot(), before,
                         "no verb may create, re-mode or rewrite a store path")
        # The native helper would have created these; the verbs never run it.
        self.assertFalse((self.store / "locks").is_symlink())
        self.assertEqual(sorted(path.name for path in (self.store / "locks").iterdir()),
                         ["compartido.json"])

    def test_absent_store_is_not_created(self):
        shutil.rmtree(self.store)
        request = self.request({"agent_id": AGENT, "profile_id": "perfil-fixture",
                                "kind": "vm"})
        before = self.snapshot()
        for argv in (("list", "--limit", "4"), ("select", "--json-arg", request)):
            with self.subTest(argv=argv):
                run = self.cli_owning_fixture(*argv)
                self.assertEqual(run.returncode, 3, run.stderr)
                self.assertEqual(json.loads(run.stdout)["error"]["code"],
                                 "PROFILE_NOT_ADMITTED")
        self.assertFalse(self.store.exists(), "a read verb must not create the store")
        self.assertEqual(self.snapshot(), before)

    def test_native_helper_is_never_executed(self):
        """A trap helper proves the verb path spawns nothing at all."""
        marker = self.base / "helper-ran"
        trap = self.bin / "srf-identity-admin"
        trap.write_text("#!/bin/sh\n: > %s\nexit 4\n" % marker)
        trap.chmod(0o700)
        self.add("perfil-fixture")
        run = self.cli_owning_fixture("list", "--limit", "4")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertFalse(marker.exists(), "the mutating native helper was executed")

    def test_real_native_helper_would_mutate_but_the_verb_does_not(self):
        """Build the real helper and prove both claims on synthetic stores."""
        go = shutil.which("go")
        component = REPO / "components/OpenSuperficies"
        if not go or not (component / "go.mod").is_file():
            self.skipTest("go toolchain or OpenSuperficies sources unavailable")
        built = self.base / "real-bin"
        built.mkdir(mode=0o700)
        helper = built / "srf-identity-admin"
        cache = self.base / "gocache"
        cache.mkdir(mode=0o700)
        compile_env = dict(os.environ, GOPROXY="off", GOFLAGS="", GOCACHE=str(cache))
        compile_env.pop("GO111MODULE", None)
        result = subprocess.run([go, "build", "-o", str(helper), "./cmd/srf-identity-admin"],
                                cwd=str(component), env=compile_env,
                                capture_output=True, text=True)
        if result.returncode != 0:
            self.skipTest("go build unavailable offline: " + result.stderr.strip()[:200])
        # Control: the helper itself does create and re-mode directories, which is
        # why this surface cannot call it on a read path.
        control = self.base / "control-store"
        control.mkdir(mode=0o700)
        (control / "metadata").mkdir(mode=0o700)
        paths_before = {path.name for path in control.iterdir()}
        subprocess.run([str(helper), "show", "--store-root", str(control), "--id", "ausente"],
                       capture_output=True, text=True)
        self.assertNotEqual({path.name for path in control.iterdir()}, paths_before,
                            "the control helper must mutate, or this probe proves nothing")
        # The verbs, with that same helper installed, change nothing.
        self.add("perfil-fixture")
        request = self.request({"agent_id": AGENT, "profile_id": "perfil-fixture",
                                "kind": "vm"})
        before = self.snapshot()
        env = self.env()
        env["MV_SRF_BIN_DIR"] = str(built)
        for argv in (("list", "--limit", "4"), ("select", "--json-arg", request)):
            with self.subTest(argv=argv):
                run = self.cli_owning_fixture(*argv, env=env)
                self.assertIn(run.returncode, (0, 3), run.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_native_and_profile_readers_agree_on_integer_and_digest_boundaries(self):
        component = REPO / "components/OpenSuperficies"
        source = self.base / "native-record-check.go"
        source.write_text(r"""package main
import (
    "errors"
    "fmt"
    "os"
    "opensuperficies.local/srf/src/browserid/store"
)
func main() {
    st, err := store.New(os.Args[1])
    if err != nil { panic(err) }
    if os.Args[2] == "identity" {
        _, err = st.Get("perfil-fixture")
    } else {
        err = st.Reclaim("perfil-fixture", 1)
    }
    switch {
    case err == nil: fmt.Println("ok")
    case errors.Is(err, store.ErrCorrupt): fmt.Println("invalid")
    case errors.Is(err, store.ErrLeaseMismatch): fmt.Println("active")
    case errors.Is(err, store.ErrNotHeld): fmt.Println("inactive")
    default: panic(err)
    }
}
""")
        helper = self.base / "native-record-check"
        env = dict(os.environ, GOPROXY="off", GOFLAGS="", GOCACHE=str(self.base / "go-cache"))
        built = subprocess.run(["go", "build", "-o", str(helper), str(source)],
                               cwd=component, env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(built.returncode, 0, built.stderr)
        for last in (reader.INT64_MAX, reader.INT64_MAX + 1):
            with self.subTest(last_login=last):
                self.add("perfil-fixture", last_login=last)
                native = subprocess.check_output([helper, self.store, "identity"], text=True).strip()
                expected = "ok" if last == reader.INT64_MAX else "invalid"
                self.assertEqual(native, expected)
                if native == "ok":
                    self.assertEqual(self.select()["profile_id"], "perfil-fixture")
                else:
                    self.assert_refused("PROFILE_NOT_ADMITTED", self.select)
        self.add("perfil-fixture")
        for counter, active, token, expected in (
                (reader.UINT64_MAX, True, "AB" * 32, "active"),
                (reader.UINT64_MAX, False, "", "inactive"),
                (reader.UINT64_MAX + 1, True, "AB" * 32, "invalid"),
                (reader.UINT64_MAX + 1, False, "", "invalid"),
                (reader.UINT64_MAX, False, "AB" * 32, "invalid")):
            with self.subTest(counter=counter, active=active, expected=expected):
                record = self.write_lease("perfil-fixture", active, token=token)
                value = json.loads(record.read_text())
                value["acquire_counter"] = counter
                record.write_text(json.dumps(value))
                native = subprocess.check_output([helper, self.store, "lease"], text=True).strip()
                self.assertEqual(native, expected)
                self.assertEqual(self.lease_state("perfil-fixture"), native)

    # --- refusals ----------------------------------------------------------

    def test_refusal_carries_null_retry_and_executable_next_command(self):
        self.add("perfil-fixture")
        run = self.cli_owning_fixture("select", "--json-arg", self.request(
            {"agent_id": "harness-other", "profile_id": "perfil-fixture", "kind": "vm"}))
        self.assertEqual(run.returncode, 3)
        reply = json.loads(run.stdout)
        self.assertEqual(set(reply), REPLY_KEYS)
        self.assertEqual(reply["schema"], contract.SCHEMA)
        self.assertEqual(reply["op"], "profile_select")
        self.assertIsNone(reply["request_id"])
        self.assertFalse(reply["ok"])
        self.assertIsNone(reply["result"])
        self.assertEqual(reply["evidence"], [])
        self.assertEqual(set(reply["error"]), ERROR_KEYS)
        self.assertEqual(reply["error"]["code"], "FORBIDDEN")
        self.assertEqual(reply["error"]["retry_after"], None, "Q7 freezes the interval")
        self.assertEqual(reply["error"]["next_command"], None, "Q7 freezes the remedy field")
        self.assertEqual(reply["error"]["reason"], contract.REASONS["FORBIDDEN"])
        self.validate(reply["error"])
        # No traceback, no native diagnostic and one bounded stderr line.
        self.assertNotIn("Traceback", run.stderr)
        self.assertNotIn("NATIVE_", run.stderr)
        self.assertEqual(len(run.stderr.splitlines()), 1)
        # Q7 disposition for these read-only verbs: the wire field stays null
        # because these calls carry no run_id to settle, and the printed remedy is
        # a diagnostic. Executing it must still advance the caller's state, which
        # is what this assertion proves through the same public entry point.
        remedy = re.search(r"Run: (python3 tools/mv_profile\.py list)$", run.stderr, re.M)
        self.assertIsNotNone(remedy, run.stderr)
        progressed = self.cli_owning_fixture(*remedy.group(1).split()[2:])
        self.assertEqual(progressed.returncode, 0, progressed.stderr)
        page = json.loads(progressed.stdout)
        self.assertEqual(page["op"], "profile_list")
        self.assertEqual([row["profile_id"] for row in page["result"]["items"]],
                         ["perfil-fixture"])

    def test_the_remedy_names_a_flag_locator_without_echoing_its_value(self):
        """The diagnostic names the flags; the values stay with the caller.

        A locator is a private filesystem coordinate, so the printed remedy
        cannot carry one: it names the flags this invocation used and leaves the
        caller to repeat what it already holds. The command it prints still
        advances the same caller when the locators reach it the other way, so
        naming the flags is not a substitute for an executable remedy.
        """
        self.add("perfil-fixture")
        bare = self.env()
        for key in ("SRF_IDENTITY_STORE_ROOT", "MV_MW_HOME"):
            bare.pop(key)
        run = self.cli_owning_fixture(
            "select", "--json-arg", self.request(
                {"agent_id": "harness-other", "profile_id": "perfil-fixture",
                 "kind": "vm"}),
            "--store-root", str(self.store), "--memoryweb-home", str(self.home),
            env=bare)
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertEqual(len(run.stderr.splitlines()), 1)
        self.assertNotIn(str(self.store), run.stderr)
        self.assertNotIn(str(self.home), run.stderr)
        self.assertNotIn(str(self.base), run.stderr)
        remedy = re.search(r"Run: (python3 tools/mv_profile\.py list.*)$", run.stderr, re.M)
        self.assertIsNotNone(remedy, run.stderr)
        self.assertIn("--store-root", remedy.group(1))
        self.assertIn("--memoryweb-home", remedy.group(1))
        # The same command, given the locators the other way, is executable.
        progressed = self.cli_owning_fixture("list")
        self.assertEqual(progressed.returncode, 0, progressed.stderr)
        self.assertEqual([row["profile_id"]
                          for row in json.loads(progressed.stdout)["result"]["items"]],
                         ["perfil-fixture"])

    def test_a_locator_from_the_environment_is_never_named_or_echoed(self):
        self.add("perfil-fixture")
        run = self.cli_owning_fixture(
            "select", "--json-arg", self.request(
                {"agent_id": AGENT, "profile_id": "fixture-absent", "kind": "vm"}),
            "--store-root", str(self.store))
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertEqual(len(run.stderr.splitlines()), 1)
        self.assertIn("--store-root", run.stderr)
        self.assertNotIn("--memoryweb-home", run.stderr)
        for value in (str(self.store), str(self.home)):
            self.assertNotIn(value, run.stdout + run.stderr)
        self.assertEqual(json.loads(run.stdout),
                         contract.refusal_reply("profile_select", "PROFILE_NOT_ADMITTED"))

    def test_a_locator_with_whitespace_cannot_split_the_remedy_line(self):
        """One refusal is one line, whatever the caller put in a locator.

        A locator whose text contains a newline would otherwise turn one
        diagnostic into two and put the caller's own text where an operator
        expects the tool's. The reply on stdout is one record either way.
        """
        self.add("perfil-fixture")
        awkward = str(self.base / "store with space") + "\nsecond line"
        run = self.cli_owning_fixture(
            "list", "--store-root", awkward, "--memoryweb-home", str(self.home))
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertEqual(len(run.stdout.splitlines()), 1, run.stdout)
        self.assertEqual(len(run.stderr.splitlines()), 1, run.stderr)
        self.assertNotIn("second line", run.stderr)
        reply = json.loads(run.stdout)
        self.assertEqual(reply["error"]["code"], "PROFILE_NOT_ADMITTED")
        self.assertIsNone(reply["error"]["next_command"])
        self.validate(reply["error"])

    def test_a_control_character_in_a_locator_cannot_reach_the_remedy_line(self):
        """A locator's bytes never rewrite the terminal that shows the remedy.

        The value below carries a bell and a carriage return. Copying it into
        the diagnostic would let the caller drive the operator's terminal from a
        refusal, so the printed line names the flag and stops there.
        """
        self.add("perfil-fixture")
        awkward = str(self.base / ("store\x07bel")) + "\rrewritten"
        run = self.cli_owning_fixture(
            "list", "--store-root", awkward, "--memoryweb-home", str(self.home))
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertEqual(len(run.stderr.splitlines()), 1, run.stderr)
        for bad in ("\x07", "\r", "rewritten"):
            self.assertNotIn(bad, run.stderr)
        self.assertLessEqual(len(run.stderr), contract.MAX_REASON + 512, run.stderr)

    def test_missing_protocol_module_is_a_typed_refusal(self):
        """A broken installation answers one typed record, never a traceback."""
        request = self.request({"limit": 4}, "p.json")
        with mock.patch.object(mvp, "contract", None), mock.patch.object(mvp, "store", None):
            for verb in ("list", "select"):
                with self.subTest(verb=verb):
                    out, err = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        rc = mvp.main([verb, "--json-arg", request])
                    self.assertEqual(rc, 3)
                    reply = json.loads(out.getvalue())
                    self.assertEqual(set(reply), REPLY_KEYS)
                    self.assertEqual(reply["op"], "profile_" + verb)
                    self.assertEqual(reply["error"]["code"], "EXECUTOR_FAILED")
                    self.assertEqual(reply["error"]["reason"],
                                     contract.REASONS["EXECUTOR_FAILED"])
                    canonical = contract.refusal_reply("profile_" + verb, "EXECUTOR_FAILED")
                    self.assertEqual(out.getvalue(), contract.dump(canonical) + "\n")
                    self.assertEqual(json.dumps(reply), json.dumps(canonical))
                    self.assertEqual(len(err.getvalue().splitlines()), 1)
                    self.assertNotIn("Traceback", err.getvalue())

    def test_unexpected_evidence_and_a_mismatched_selection_are_refused(self):
        page = {"items": [], "next_cursor": None}
        good = contract.result_reply("profile_list", page)
        for reply in (dict(good, evidence=[{"digest": "0" * 64}]),
                      dict(good, evidence=["anything"])):
            with self.subTest(evidence=reply["evidence"]):
                with self.assertRaises(contract.ReplyInvalid):
                    contract.checked_reply("profile_list", reply, 0)
        selection = {"agent_id": AGENT, "profile_id": "perfil-fixture", "kind": "vm"}
        reply = contract.result_reply("profile_select", dict(selection, profile_id="otro-perfil"))
        with self.assertRaises(contract.ReplyInvalid):
            contract.checked_reply("profile_select", reply, 0, selection)
        self.assertEqual(contract.checked_reply(
            "profile_select", contract.result_reply("profile_select", selection), 0,
            selection)["result"], selection)

    # --- cursors -----------------------------------------------------------

    def test_cursor_is_scoped_to_caller_query_and_store(self):
        for name in ("perfil-a", "perfil-b", "perfil-c"):
            self.add(name)
        page = self.profiles().list({"limit": 1, "cursor": None})
        # A different kernel uid is a different caller and cannot continue it.
        self.assert_refused("STALE_BINDING", self.profiles(uid=os.getuid() + 1).list,
                            {"limit": 1, "cursor": page["next_cursor"]})
        # A caller-supplied label does not move the scope: the kernel uid does.
        with mock.patch.dict(os.environ, {"MV_PROFILE_CALLER": "uid:other"}):
            self.assertEqual([row["profile_id"] for row in self.profiles().list(
                {"limit": 1, "cursor": page["next_cursor"]})["items"]], ["perfil-b"])
        # Neither can a different store that happens to hold the same identifiers.
        copy = self.base / "copy-store"
        shutil.copytree(self.store, copy)
        copy.chmod(0o700)
        for name in ("metadata", "profiles", "locks"):
            (copy / name).chmod(0o700)
        other = self.profiles(path=copy)
        self.assert_refused("STALE_BINDING", other.list,
                            {"limit": 1, "cursor": page["next_cursor"]})
        # Both boundaries are exercised through the public CLI as well.
        first = self.cli_owning_fixture("list", "--limit", "1")
        self.assertEqual(first.returncode, 0, first.stderr)
        cursor = json.loads(first.stdout)["result"]["next_cursor"]
        replayed = self.cli_owning_fixture(
            "list", "--limit", "1", "--cursor", cursor,
            env=self.env(SRF_IDENTITY_STORE_ROOT=str(copy)))
        self.assertEqual(replayed.returncode, 3, replayed.stderr)
        self.assertEqual(json.loads(replayed.stdout)["error"]["code"], "STALE_BINDING")
        # The same caller continues, and the cursor is not the identifier.
        same = self.cli_owning_fixture("list", "--limit", "1", "--cursor", cursor)
        self.assertEqual(same.returncode, 0, same.stderr)
        self.assertEqual([row["profile_id"] for row in
                          json.loads(same.stdout)["result"]["items"]], ["perfil-b"])

    def test_cursor_from_changed_entry_set_is_stale(self):
        for name in ("perfil-a", "perfil-b", "perfil-c"):
            self.add(name)
        page = self.profiles().list({"limit": 2, "cursor": None})
        self.add("perfil-aa")
        self.assert_refused("STALE_BINDING", self.profiles().list,
                            {"limit": 2, "cursor": page["next_cursor"]})
        for cursor in ("", "0", "p1.0.0123456789abcdef.0123456789abcdef",
                       "p1.1.0123456789abcdef.0000000000000000", "zzz", "p1.1.abc.def"):
            with self.subTest(cursor=cursor):
                self.assert_refused("STALE_BINDING", self.profiles().list,
                                    {"limit": 1, "cursor": cursor})

    def test_cursor_scope_follows_the_eligibility_record(self):
        """The store binding includes what the store provisions."""
        for name in ("perfil-a", "perfil-b"):
            self.add(name)
        page = self.profiles().list({"limit": 1, "cursor": None})
        self.write_registry(adapters=[{"adapter": ADAPTER, "kind": "vm", "qualified": True},
                                      {"adapter": "other-adapter", "kind": "vm",
                                       "qualified": True}])
        self.assert_refused("STALE_BINDING", self.profiles().list,
                            {"limit": 1, "cursor": page["next_cursor"]})

    # --- the request contract ---------------------------------------------

    def test_page_request_bounds_and_optional_fields(self):
        self.add("perfil-fixture")
        run = self.cli_owning_fixture("list")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["op"], "profile_list")
        for name, value in (("default", {}), ("limit", {"limit": 256}),
                            ("cursor", {"cursor": "p1.1.0123456789abcdef.0123456789abcdef"})):
            with self.subTest(page=name):
                request = contract.checked_page(value)
                self.assertIn("limit", request)
        for bad in ({"cursor": None}, {"limit": None}, {"limit": 0}, {"limit": 257},
                    {"limit": True}, {"limit": "4"}, {"extra": 1}, [],
                    {"cursor": ""}, {"cursor": "x" * 129}, {"cursor": "bad cursor"},
                    {"cursor": "caf\u00e9"}):
            with self.subTest(bad=bad):
                with self.assertRaises(contract.Usage):
                    contract.checked_page(bad)
                run = self.cli_owning_fixture("list", "--json-arg", self.request(bad, "bad.json"))
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertEqual(run.stdout, "")
                self.assertEqual(run.stderr.strip(), "mv_profile: usage_error")
        # The identifier caps the request accepts match the published bounds.
        for value in ("a" * 128, "harness-slice1"):
            self.assertIsNotNone(contract.ID_RE.fullmatch(value))
        for value in ("a" * 129, "", "-leading", "../escape", "a b"):
            self.assertIsNone(contract.ID_RE.fullmatch(value))

    def test_page_request_shape_is_published(self):
        """Page is its own definition: optional fields, a string cursor, no null."""
        schema = self.validator.load("profile.schema.json")
        page = schema["$defs"]["Page"]
        for value in ({}, {"limit": 1}, {"limit": contract.MAX_LIMIT},
                      {"cursor": "p1.16.0123456789abcdef.0123456789abcdef"}):
            with self.subTest(value=value):
                self.validator.validate(value, page, schema)
                contract.checked_page(value)
        for bad in ({"cursor": None}, {"limit": 0}, {"limit": contract.MAX_LIMIT + 1},
                    {"extra": 1}, {"cursor": ""}, {"limit": True}, {"limit": "4"}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError):
                    self.validator.validate(bad, page, schema)
                with self.assertRaises(contract.Usage):
                    contract.checked_page(bad)

    def test_selection_references_match_the_published_request(self):
        schema = self.validator.load("profile.schema.json")
        for value in ("A", "Fixture_Ref", "Z" * contract.MAX_ID):
            selection = {"agent_id": AGENT, "profile_id": value, "kind": "vm"}
            self.validator.validate(selection, schema["$defs"]["Selection"], schema)
            self.assertEqual(contract.checked_selection(selection), selection)
        for value in ("../escape", "Fixture\n", "Z" * (contract.MAX_ID + 1)):
            selection = {"agent_id": AGENT, "profile_id": value, "kind": "vm"}
            with self.assertRaises(ValidationError):
                self.validator.validate(selection, schema["$defs"]["Selection"], schema)
            with self.assertRaises(contract.Usage):
                contract.checked_selection(selection)

    def test_request_shape_is_decided_before_store_access(self):
        env = self.env()
        env.pop("SRF_IDENTITY_STORE_ROOT")
        malformed = self.request({"limit": 0}, "malformed.json")
        run = self.cli("list", "--json-arg", malformed, env=env)
        self.assertEqual(run.returncode, 2, "malformed input is usage, not a store refusal")
        self.assertEqual(run.stdout, "")
        valid = self.request({"limit": 4}, "valid.json")
        self.assertEqual(self.cli("list", "--json-arg", valid, env=env).returncode, 2)
        # A malformed selection is usage too, never a fabricated refusal code.
        for bad in ({"agent_id": AGENT, "profile_id": "perfil-fixture"},
                    {"agent_id": AGENT, "profile_id": "perfil-fixture", "kind": "vm",
                     "extra": "x"},
                    {"agent_id": "harness-slice1", "profile_id": "perfil-fixture",
                     "kind": "docker"},
                    {"agent_id": "../escape", "profile_id": "perfil-fixture", "kind": "vm"}):
            with self.subTest(bad=bad):
                run = self.cli_owning_fixture("select", "--json-arg", self.request(bad, "bs.json"))
                self.assertEqual(run.returncode, 2, run.stderr)
                self.assertEqual(run.stdout, "")

    def test_cli_exit_codes_0_3_2(self):
        self.add("perfil-fixture", "Perfil2 (QEMU desk)")
        ok = self.cli_owning_fixture("list", "--json-arg", self.request({"limit": 4}, "p.json"))
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(len(ok.stdout.splitlines()), 1)
        reply = json.loads(ok.stdout)
        self.assertEqual(reply["op"], "profile_list")
        self.assertTrue(reply["ok"])
        self.assertIsNone(reply["error"])
        self.validate(reply["result"])
        refused = self.cli_owning_fixture("select", "--json-arg", self.request(
            {"agent_id": AGENT, "profile_id": "ausente", "kind": "vm"}, "s.json"))
        self.assertEqual(refused.returncode, 3)
        self.assertEqual(json.loads(refused.stdout)["op"], "profile_select")
        self.assertEqual(self.cli("list", "--limit", "4", "--json-arg",
                                  self.request({"limit": 4}, "q.json")).returncode, 2)
        self.assertEqual(self.cli("select").returncode, 2)
        for bad in ("{", '{"limit": 2, "limit": 3}', "[]", '{"limit": NaN}', '{"limit": 2.5}'):
            with self.subTest(bad=bad):
                run = self.cli_owning_fixture("list", "--json-arg", self.request(bad, "b.json"))
                self.assertEqual(run.returncode, 2)
                self.assertEqual(run.stdout, "")
                self.assertEqual(run.stderr.strip(), "mv_profile: usage_error")

    def test_undeliverable_stdout_exits_4_without_a_traceback(self):
        """A caller whose stdout cannot take the record is told so, not lied to.

        Closed, full and broken stdout are three transports the three outcome
        codes cannot describe: `print` would answer 0 with no record, or 120
        after an `Exception ignored` line. Each case asserts the documented
        delivery code, one bounded stderr line and no traceback.
        """
        self.add("perfil-fixture")
        runner = [sys.executable, str(REPO / "tools/mv_profile.py"), "list", "--limit", "2"]
        env = self.env()
        closed = subprocess.run(runner, env=env, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE, text=True,
                                preexec_fn=lambda: os.close(1))
        self.assertEqual(closed.returncode, 4, closed.stderr)
        read_fd, write_fd = os.pipe()
        os.close(read_fd)  # No reader ever exists, so the write cannot be buffered away.
        try:
            broken = subprocess.run(runner, env=env, stdout=write_fd,
                                    stderr=subprocess.PIPE, text=True)
        finally:
            os.close(write_fd)
        self.assertEqual(broken.returncode, 4, broken.stderr)
        full = None
        if os.path.exists("/dev/full"):
            with open("/dev/full", "wb") as sink:
                full = subprocess.run(runner, env=env, stdout=sink,
                                      stderr=subprocess.PIPE, text=True)
            self.assertEqual(full.returncode, 4, full.stderr)
        for run in (closed, broken, full):
            if run is None:
                continue
            self.assertEqual(run.stderr.strip(), "mv_profile: stdout_unavailable")
            self.assertNotIn("Traceback", run.stderr)
            self.assertNotIn("Exception ignored", run.stderr)
            self.assertLess(len(run.stderr), 512)

    def test_a_successful_result_that_cannot_be_delivered_exits_4(self):
        """The delivery contract is the same on the branch that found a result.

        A provisioned store answers this call; only the caller's stdout is
        unwritable. Nothing else changes, so the status has to.
        """
        self.add("perfil-fixture", "Fixture")
        request = self.request({"limit": 2}, "ok.json")
        delivered = self.cli_owning_fixture("list", "--json-arg", request)
        self.assertEqual(delivered.returncode, 0, delivered.stderr)
        self.assertEqual(json.loads(delivered.stdout)["result"]["items"][0]["profile_id"],
                         "perfil-fixture")
        if not os.path.exists("/dev/full"):
            self.skipTest("/dev/full is not present")
        with open("/dev/full", "wb") as sink:
            lost = self.cli_owning_fixture("list", "--json-arg", request, stdout=sink)
        self.assertEqual(lost.returncode, 4, lost.stderr)
        self.assertEqual(lost.stderr.strip(), "mv_profile: stdout_unavailable")
        self.assertNotIn("Traceback", lost.stderr)

    def test_undeliverable_stdout_and_stderr_still_exit_4(self):
        """Both streams on the full device: the promise is the status alone.

        The interpreter flushes stdout and stderr once more while it exits, so a
        descriptor left pointing at the refusing device replaces the documented
        delivery code with CPython's exit 120. The diagnostic is unreadable here
        by construction -- its stream is the device that refused it -- so the
        status carries the whole contract.
        """
        if not os.path.exists("/dev/full"):
            self.skipTest("/dev/full is not present")
        runner = [sys.executable, str(REPO / "tools/mv_profile.py"), "list", "--limit", "2"]
        with open("/dev/full", "wb") as sink:
            refused = subprocess.run(runner, env=self.env(), stdout=sink, stderr=sink)
        self.assertEqual(refused.returncode, 4, "a refusal on two full streams")

    def test_closed_stdout_keeps_the_delivery_code(self):
        """A stream whose own number is closed is detached, not re-broken.

        `os.open` hands back the lowest free number, so a closed stdout makes the
        spare *be* the failed descriptor. Closing that spare in the cleanup
        restores the fault, and the exit flush then replaces the documented
        delivery code with CPython's exit 120 and an interpreter diagnostic on
        stderr -- a raw traceback-shaped line on a refusal path.
        """
        probe = (
            "import importlib.util as u, os, sys\n"
            "s = u.spec_from_file_location('mv_profile', sys.argv[1])\n"
            "m = u.module_from_spec(s); s.loader.exec_module(m)\n"
            "os.close(int(sys.argv[2]))\n"
            "sys.exit(0 if m.deliver('{}') else m.UNDELIVERED_RC)\n"
        )
        run = subprocess.run([sys.executable, "-B", "-c", probe,
                              str(REPO / "tools/mv_profile.py"), "1"],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 4, run.stderr)
        self.assertNotIn("Exception ignored", run.stderr)
        self.assertNotIn("Traceback", run.stderr)

    def test_mvctl_profile_registration_preserves_the_verbs(self):
        self.add("perfil-fixture")
        run = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, %r); from metaviewer_agents.mvctl import main; "
             "sys.exit(main(sys.argv[1:]))" % str(REPO / "agents"), "profile", "list"],
            env=self.env(), capture_output=True, text=True, cwd=str(REPO))
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertEqual(json.loads(run.stdout)["op"], "profile_list")
        refused = subprocess.run(
            [sys.executable, "-c",
             "import sys; sys.path.insert(0, %r); from metaviewer_agents.mvctl import main; "
             "sys.exit(main(sys.argv[1:]))" % str(REPO / "agents"), "profile", "select",
             "--json-arg", self.request({"agent_id": AGENT, "profile_id": "ausente",
                                         "kind": "vm"}, "m.json")],
            env=self.env(), capture_output=True, text=True, cwd=str(REPO))
        self.assertEqual(refused.returncode, 3)
        self.assertEqual(json.loads(refused.stdout)["error"]["code"], "FORBIDDEN")
        # The existing core verbs are untouched: a bare command still needs its flags.
        for verb in ("observe", "profile"):
            self.assertEqual(subprocess.run(
                [sys.executable, "-c",
                 "import sys; sys.path.insert(0, %r); from metaviewer_agents.mvctl import main; "
                 "sys.exit(main(sys.argv[1:]))" % str(REPO / "agents"), verb],
                env=self.env(), capture_output=True, text=True, cwd=str(REPO)).returncode, 2)

    def test_mvctl_without_executor_delivers_the_canonical_refusal(self):
        for verb in ("list", "select"):
            with self.subTest(verb=verb):
                run = self.run_mvctl_without_executor(verb)
                expected = contract.refusal_reply("profile_" + verb, "EXECUTOR_FAILED")
                self.assertEqual(run.returncode, 3, run.stderr)
                self.assertEqual(run.stdout, contract.dump(expected) + "\n")
                self.assertEqual(json.dumps(json.loads(run.stdout)), json.dumps(expected))
                self.assertEqual(run.stderr, "")

    def test_mvctl_without_executor_reports_unavailable_stdout(self):
        """One verb, two entry points: one delivery failure is one line.

        The degraded branch is the only delivery path left on a broken install,
        so it answers a closed stdout with the same bounded diagnostic the
        executor prints for its own, instead of two entry points disagreeing
        about one failure.
        """
        run = self.run_mvctl_without_executor("list", close_stdout=True)
        self.assertEqual(run.returncode, 4, run.stderr)
        self.assertEqual(run.stdout, "")
        self.assertEqual(run.stderr.strip(), "mv_profile: stdout_unavailable")
        self.assertNotIn("Traceback", run.stderr)

    def test_a_stale_protocol_module_still_answers_the_canonical_refusal(self):
        """A sibling that loads is not yet a sibling that is this release.

        `executor_failed` is the last-resort record, so a contract module that
        loads but does not publish `refusal_reply` and `dump` must leave the
        inline record in place on both entry points instead of raising out of
        the handler that answers a broken install.
        """
        tree = self.base / "stale-install"
        (tree / "tools").mkdir(parents=True)
        (tree / "agents" / "metaviewer_agents").mkdir(parents=True)
        shutil.copyfile(REPO / "tools/mv_profile.py", tree / "tools/mv_profile.py")
        (tree / "tools/mv_profile_contract.py").write_text(
            (REPO / "tools/mv_profile_contract.py").read_text()
            + "\ndel refusal_reply\ndel dump\n")
        shutil.copyfile(REPO / "agents/metaviewer_agents/mvctl.py",
                        tree / "agents/metaviewer_agents/mvctl.py")
        for verb in ("list", "select"):
            with self.subTest(entry="executor", verb=verb):
                run = subprocess.run(
                    [sys.executable, "-I", "-B", str(tree / "tools/mv_profile.py"), verb],
                    env=self.env(), capture_output=True, text=True, timeout=30)
                self.assert_last_resort_refusal(run, verb)
            with self.subTest(entry="mvctl", verb=verb):
                run = subprocess.run(
                    [sys.executable, "-I", "-B", str(tree / "agents/metaviewer_agents/mvctl.py"),
                     "profile", verb],
                    env=self.env(), capture_output=True, text=True, timeout=30)
                self.assert_last_resort_refusal(run, verb)

    def assert_last_resort_refusal(self, run, verb):
        """rc 3, one canonical record, one bounded shared line, no traceback."""
        expected = contract.refusal_reply("profile_" + verb, "EXECUTOR_FAILED")
        self.assertEqual(run.returncode, 3, run.stderr)
        self.assertEqual(run.stdout, contract.dump(expected) + "\n")
        self.assertNotIn("Traceback", run.stderr)
        self.assertEqual(len(run.stderr.splitlines()), 1, run.stderr)
        self.assertIn("Next: " + contract.REMEDIES["EXECUTOR_FAILED"], run.stderr)

    def run_mvctl_without_executor(self, verb, *, close_stdout=False):
        package = self.base / "degraded-install" / "agents" / "metaviewer_agents"
        package.mkdir(parents=True, exist_ok=True)
        cli = package / "mvctl.py"
        shutil.copyfile(REPO / "agents/metaviewer_agents/mvctl.py", cli)
        probe = (
            "import os, runpy, sys\n"
            "if sys.argv[2] == 'True': os.close(1)\n"
            "sys.exit(runpy.run_path(sys.argv[1])['main'](['profile', sys.argv[3]]))\n"
        )
        return subprocess.run([sys.executable, "-I", "-B", "-c", probe,
                               str(cli), str(close_stdout), verb],
                              capture_output=True, text=True, timeout=30)

    # --- MCP and CLI agreement --------------------------------------------

    def test_cli_and_mcp_produce_the_same_records(self):
        """The MCP boundary validates the CLI's reply with the shared validator."""
        self.add("perfil-fixture")
        self.write_lease("perfil-fixture", active=True)
        request = {"limit": 4}
        run = self.cli_owning_fixture("list", "--json-arg", self.request(request, "r.json"))
        self.assertEqual(run.returncode, 0, run.stderr)
        reply = json.loads(run.stdout)
        self.assertEqual(contract.checked_reply("profile_list", reply, 0), reply)
        # The shared validator rejects drift the old boundary forwarded.
        for broken, rc in ((dict(reply, op="profile_select"), 0),
                           (dict(reply, evidence=[{"digest": "0" * 64}]), 0),
                           (dict(reply, result={"items": [{"profile_id": "x"}],
                                                "next_cursor": None}), 0),
                           (reply, 3)):
            with self.subTest(broken=broken.get("op"), rc=rc):
                with self.assertRaises(contract.ReplyInvalid):
                    contract.checked_reply("profile_list", broken, rc)

    # --- page size ---------------------------------------------------------

    def test_maximum_page_fits_every_transport(self):
        """The largest admitted page is one the MCP boundary can carry."""
        label = "\U0001f600" * 32  # 32 characters, 128 UTF-8 bytes, escaped to 384
        self.assertEqual(len(label.encode("utf-8")), 128)
        for index in range(contract.MAX_LIMIT):
            self.add("perfil-%03d" % index, label)
        page = self.profiles().list({"limit": contract.MAX_LIMIT, "cursor": None})
        seen, pages = [], 0
        while True:
            pages += 1
            self.assertLessEqual(pages, 8)
            self.assertLessEqual(len(page["items"]), contract.MAX_LIMIT)
            self.assertLessEqual(contract.page_bytes(page), contract.MAX_PAGE_BYTES)
            self.assertLess(contract.page_bytes(page), contract.MAX_REPLY_BYTES)
            contract.check_page(page)
            seen.extend(row["profile_id"] for row in page["items"])
            if page["next_cursor"] is None:
                break
            page = self.profiles().list({"limit": contract.MAX_LIMIT,
                                         "cursor": page["next_cursor"]})
        self.assertEqual(sorted(seen), ["perfil-%03d" % index
                                       for index in range(contract.MAX_LIMIT)])
        self.assertEqual(pages, 1, "the largest admitted page is one page")
        # The measured worst case stays inside the reply bound the MCP server
        # applies, so no admitted page can be refused there for size alone.
        self.assertLess(contract.page_bytes(page), contract.MAX_REPLY_BYTES)
        self.assertGreaterEqual(contract.MAX_REPLY_BYTES - contract.MAX_PAGE_BYTES, 4096,
                                "the envelope needs headroom under the reply bound")

    # --- negative controls -------------------------------------------------

    def test_negative_control_blanking_every_label_hides_the_ordinary_one(self):
        """One variable: `public_label` returns "" for every label.

        The projection and the seam both call it, so blanking it is the smallest
        change that removes the positive half of the label policy; the assertion
        in test_an_ordinary_label_is_published_unchanged then fails, because
        every published record loses its ordinary label as well.
        """
        self.add("perfil-fixture", "Compartido")
        self.assertEqual(self.profiles().list({"limit": 1, "cursor": None})["items"][0]
                         ["display_name"], "Compartido")
        with mock.patch.object(mvp.contract, "public_label", lambda label: ""):
            blanked = self.profiles().list({"limit": 1, "cursor": None})["items"][0]
        self.assertEqual(blanked["display_name"], "")

    def test_negative_control_without_the_delivery_guard_the_record_raises(self):
        """One variable: `deliver` becomes the bare write it replaced.

        The transport is the same unwritable stdout in both halves, so the
        difference is the guard's alone: with it the verb answers the documented
        delivery code, without it the write raises out of the refusal path
        instead of answering that code, which is the traceback the guard exists
        to prevent.
        """
        class Unwritable(io.StringIO):
            def write(self, text):
                raise OSError(32, "Broken pipe")

        broken = Unwritable()
        with mock.patch.object(sys, "stdout", broken), \
                mock.patch.object(sys, "stderr", io.StringIO()):
            self.assertEqual(mvp.refuse("profile_list", "FORBIDDEN"), mvp.UNDELIVERED_RC)
            with mock.patch.object(mvp, "deliver",
                                   lambda line: broken.write(line + "\n") or True):
                with self.assertRaises(OSError):
                    mvp.refuse("profile_list", "FORBIDDEN")

    def test_negative_control_without_detaching_stderr_the_status_becomes_120(self):
        """One variable: `_silence` stops detaching the failed stderr.

        Both halves run the same refusal with both streams on the full device;
        only the stderr detach differs. Without it the interpreter's exit flush
        raises again and CPython replaces rc 4 with 120, so the assertion in
        test_undeliverable_stdout_and_stderr_still_exit_4 cannot pass vacuously.
        """
        script = (
            "import importlib.util as u, sys\n"
            "s = u.spec_from_file_location('mv_profile', sys.argv[1])\n"
            "m = u.module_from_spec(s); s.loader.exec_module(m)\n"
            "real = m._silence\n"
            "m._silence = lambda stream: stream is sys.stdout and real(stream)\n"
            "sys.exit(m.refuse('profile_list', 'FORBIDDEN'))\n"
        )
        if not os.path.exists("/dev/full"):
            self.skipTest("/dev/full is not present")
        with open("/dev/full", "wb") as sink:
            undetached = subprocess.run(
                [sys.executable, "-B", "-c", script, str(REPO / "tools/mv_profile.py")],
                stdout=sink, stderr=sink)
        self.assertEqual(undetached.returncode, 120,
                         "the probe did not reproduce the exit-flush failure")

    def test_negative_control_removing_the_public_label_policy_leaks_a_path(self):
        """One variable: `public_label` returns its input instead of suppressing.

        The projection and the seam both call this function, so replacing it
        with the identity is the smallest change that removes the policy; the
        assertion in test_path_shaped_labels_are_not_published then fails,
        because the record carries the fixture's own profile directory verbatim.
        """
        path = self.store / "profiles" / "perfil-fixture"
        self.add("perfil-fixture", str(path))
        entry = self.profiles().list({"limit": 1, "cursor": None})["items"][0]
        self.assertEqual(entry["display_name"], "")
        self.assertNotIn(str(path), json.dumps(entry))
        with mock.patch.object(mvp.contract, "public_label", lambda label: label):
            leaked = self.profiles().list({"limit": 1, "cursor": None})["items"][0]
        self.assertEqual(leaked["display_name"], str(path))

    def test_negative_control_removing_the_profile_state_check_breaks_select(self):
        """The availability control r1 accepted, kept against the new reader."""
        self.add("perfil-fixture", profile="unsafe")
        self.assert_refused("PROFILE_NOT_ADMITTED", self.select)
        source = (REPO / "tools/mv_profile.py").read_text()
        target = ('        if store.profile_state(self.root, selection["profile_id"], '
                  'self.profile_uid) != "ok":\n'
                  '            raise Refused("PROFILE_NOT_ADMITTED")\n')
        self.assertEqual(source.count(target), 1, "the control moved; update this test")
        # One variable changed: the profile-state gate is removed and nothing
        # else. An unsafe directory then selects as if it were provisioned, so
        # the refusal asserted above fails -- that is how the mutation is seen.
        mutated = source.replace(target, "", 1)
        module = importlib.util.module_from_spec(
            importlib.util.spec_from_loader("mv_profile_state_mutant", loader=None))
        module.__file__ = str(REPO / "tools/mv_profile.py")
        exec(compile(mutated, module.__file__, "exec"), module.__dict__)
        mutant = self.profiles(module=module)
        self.assertEqual(mutant.select({"agent_id": AGENT,
                                        "profile_id": "perfil-fixture",
                                        "kind": "vm"})["profile_id"], "perfil-fixture")

    def mutant_executor(self, name, shared_source=None, source=None):
        """Exec one mutant executor, with the shared rule it must be read with.

        The actor/kind/profile decision lives in `tools/mv_profile_contract.py`,
        which the executor resolves from its own globals when a tuple is
        checked. A control that removes one predicate there therefore hands the
        mutant executor the mutant contract, so the mutation reaches exactly the
        rule the assertion exercises and nothing else changes.
        """
        module = importlib.util.module_from_spec(
            importlib.util.spec_from_loader(name, loader=None))
        module.__file__ = str(REPO / "tools/mv_profile.py")
        if source is None:
            source = (REPO / "tools/mv_profile.py").read_text()
        exec(compile(source, module.__file__, "exec"), module.__dict__)
        if shared_source is not None:
            shared = importlib.util.module_from_spec(
                importlib.util.spec_from_loader(name + "_contract", loader=None))
            shared.__file__ = str(REPO / "tools/mv_profile_contract.py")
            exec(compile(shared_source, shared.__file__, "exec"), shared.__dict__)
            module.contract = shared
        return module

    def test_negative_control_removing_the_uid_binding_breaks_select(self):
        """Only the actor-to-uid predicate is removed."""
        self.add("perfil-fixture")
        shared = (REPO / "tools/mv_profile_contract.py").read_text()
        target = ('    if row is None or row["uid"] != uid:\n'
                  '        return "FORBIDDEN"\n')
        self.assertEqual(shared.count(target), 1, "the control moved; update this test")
        self.write_registry(agents=[{"agent_id": AGENT, "uid": os.getuid() + 1,
                                     "kinds": ["vm"], "profiles": ["perfil-fixture"]}])
        self.assert_refused("FORBIDDEN", self.select)
        mutated = shared.replace(target, '    if row is None:\n'
                                         '        return "FORBIDDEN"\n', 1)
        mutant = self.profiles(module=self.mutant_executor("mv_profile_uid_mutant",
                                                           shared_source=mutated))
        self.assertEqual(mutant.select({"agent_id": AGENT, "profile_id": "perfil-fixture",
                                        "kind": "vm"})["profile_id"], "perfil-fixture")

    def test_negative_control_removing_the_adapter_binding_breaks_select(self):
        """Only the profile-to-adapter qualification predicate is removed."""
        self.add("perfil-fixture")
        self.write_registry(adapters=[{"adapter": ADAPTER, "kind": "vm", "qualified": False}])
        self.assert_refused("UNSUPPORTED_CAPABILITY", self.select)
        shared = (REPO / "tools/mv_profile_contract.py").read_text()
        target = ('    adapter = adapters.get(binding["adapter"])\n'
                  '    if (adapter is None or adapter["kind"] != selection["kind"]\n'
                  '            or adapter["qualified"] is not True):\n'
                  '        return "UNSUPPORTED_CAPABILITY"\n')
        self.assertEqual(shared.count(target), 1, "the control moved; update this test")
        mutated = shared.replace(target, "", 1)
        mutant = self.profiles(module=self.mutant_executor("mv_profile_adapter_mutant",
                                                           shared_source=mutated))
        self.assertEqual(mutant.select({"agent_id": AGENT, "profile_id": "perfil-fixture",
                                        "kind": "vm"})["profile_id"], "perfil-fixture")

    def test_negative_control_removing_the_eligibility_check_breaks_select(self):
        """The actor refusal is load-bearing: deleting it makes this test fail."""
        self.add("perfil-fixture")
        shared = (REPO / "tools/mv_profile_contract.py").read_text()
        target = '    row = agents.get(selection["agent_id"])'
        self.assertEqual(shared.count(target), 1)
        mutated = shared.replace(
            target, '    row = agents.get(selection["agent_id"], '
                    'next(iter(agents.values())))', 1)
        mutant = self.profiles(module=self.mutant_executor("mv_profile_mutant",
                                                           shared_source=mutated))
        self.assertEqual(mutant.select({"agent_id": "harness-other",
                                        "profile_id": "perfil-fixture",
                                        "kind": "vm"})["profile_id"], "perfil-fixture")


if __name__ == "__main__":
    unittest.main()
