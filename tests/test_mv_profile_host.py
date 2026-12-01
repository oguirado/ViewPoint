"""Profile regressions using the public CLI and MCP stdio in a private Linux namespace."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
ROOT = Path("/mnt")
REGISTRY = Path("/etc/metaviewer/profile-stores.json")
TOOL = Path("tools/mv_profile.py")
MCP = Path("hackathon/mcp/vp_mcp/vp_mcp.py")
ADAPTER = MCP.with_name("vp_profile.py")
SDK_UID = 12001
NATIVE_UID = 10001
PROFILE = "fixture-primary"
SELECTION = {"agent_id": "fixture-agent", "profile_id": PROFILE, "kind": "vm"}


def write_json(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def mcp_call(tool, arguments, request_id=1):
    return {"jsonrpc": "2.0", "id": request_id, "method": "tools/call",
            "params": {"name": tool, "arguments": arguments}}


def mcp_reply(reply):
    result = reply["result"]
    payload = json.loads(result["content"][0]["text"])
    if result["isError"] != (not payload["ok"]):
        raise AssertionError("MCP isError disagrees with Reply.ok")
    return payload


class Fixture:
    def __init__(self, source, scratch):
        build = Path(scratch) / "source"
        shutil.copyfile(__file__, Path(scratch) / Path(__file__).name)
        build.mkdir()
        shutil.copytree(source / "agents/metaviewer_agents",
                        build / "agents/metaviewer_agents",
                        ignore=shutil.ignore_patterns("__pycache__"))
        for path in (TOOL, TOOL.with_name("mv_profile_contract.py"),
                     TOOL.with_name("mv_profile_store.py"), MCP, ADAPTER):
            target = build / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / path, target)
        self.enter_fixture_root(scratch)
        self.suite = ROOT / Path(__file__).name
        self.source = ROOT / "source"
        self.store = self.make_store("store-primary")
        self.other = self.make_store("store-alternate")
        self.home = ROOT / "memoryweb"
        self.home.mkdir()
        self.state = ROOT / "state"
        self.state.mkdir(mode=0o700)
        os.chown(self.state, SDK_UID, SDK_UID)
        self.request = ROOT / "request.json"
        write_json(self.request, SELECTION)
        session = ROOT / "session.json"
        launcher = ROOT / "env.sh"
        launcher.write_text('#!/bin/sh\nexec "$@"\n', encoding="utf-8")
        attachment = ROOT / "current.env"
        attachment.touch()
        write_json(session, {
            "env_launcher": str(launcher), "srf_bin": "/bin/true",
            "state_dir": str(self.state), "repo": str(self.source),
            "xdg_state": str(self.state), "attach_env": str(attachment),
            "capsules": [{"identity": "fixture", "container": "fixture", "window": "w1"}],
        })
        self.env = dict(os.environ, SRF_IDENTITY_STORE_ROOT=str(self.store),
                        MV_MW_HOME=str(self.home), VP_MCP_SESSION=str(session),
                        PYTHONPATH=str(self.source / "agents"))
        self.pin(self.store)

    @staticmethod
    def enter_fixture_root(scratch):
        root = Path(scratch) / "rootfs"
        root.mkdir()
        subprocess.run(["mount", "-t", "tmpfs", "-o", "mode=0755", "tmpfs", str(root)],
                       check=True)
        for path, target in (("/usr", "usr"), ("/proc", "proc"), (scratch, "mnt")):
            (root / target).mkdir()
            mount = "--rbind" if target == "proc" else "--bind"
            subprocess.run(["mount", mount, path, str(root / target)], check=True)
        (root / "dev").mkdir()
        (root / "dev/null").touch()
        subprocess.run(["mount", "--bind", "/dev/null", str(root / "dev/null")], check=True)
        for path in ("bin", "lib", "lib64"):
            (root / path).symlink_to("usr/" + path)
        (root / "etc").mkdir(mode=0o755)
        os.chroot(root)
        os.chdir("/")

    def make_store(self, name):
        root = ROOT / name
        root.mkdir(mode=0o700)
        os.chown(root, SDK_UID, SDK_UID)
        for directory in ("metadata", "profiles", "locks"):
            target = root / directory
            target.mkdir(mode=0o700)
            os.chown(target, SDK_UID, SDK_UID)
        profiles = [PROFILE, "fixture-secondary"]
        for profile in profiles:
            self.private_json(root / "metadata" / (profile + ".json"),
                              {"profile_id": profile, "browser": "firefox",
                               "account_label": "Fixture", "allowed_domains": ["example.test"],
                               "created_unix": 1, "last_login_unix": None})
            target = root / "profiles" / profile
            target.mkdir(mode=0o700)
            os.chown(target, NATIVE_UID, NATIVE_UID)
        self.private_json(root / "eligibility.json", {
            "schema": "profile_eligibility/v0.2",
            "agents": [{"agent_id": SELECTION["agent_id"], "uid": SDK_UID, "kinds": ["vm"],
                        "profiles": profiles}],
            "adapters": [{"adapter": "fixture-vm", "kind": "vm", "qualified": True}],
            "profiles": [{"profile_id": profile, "adapter": "fixture-vm", "kind": "vm"}
                         for profile in profiles],
        })
        return root

    @staticmethod
    def private_json(path, value):
        write_json(path, value)
        path.chmod(0o600)
        os.chown(path, SDK_UID, SDK_UID)

    def pin(self, *stores):
        pins = []
        for root in stores:
            info = root.stat()
            pins.append({"path_sha256": hashlib.sha256(os.fsencode(root)).hexdigest(),
                         "device": str(info.st_dev), "inode": str(info.st_ino),
                         "eligibility_sha256": hashlib.sha256(
                             (root / "eligibility.json").read_bytes()).hexdigest()})
        REGISTRY.parent.mkdir(exist_ok=True, mode=0o755)
        write_json(REGISTRY, {"schema": "profile_operator_registry/v0.2", "stores": pins})
        REGISTRY.chmod(0o644)

    def client(self, command, *args, root=None, data=None, foreign_pipes=False):
        env = self.env.copy()
        if root is not None:
            env["SRF_IDENTITY_STORE_ROOT"] = str(root)
        privileges = {"user": SDK_UID, "group": SDK_UID, "extra_groups": ()}
        if foreign_pipes:
            # The process keeps its granted UID. Only the pipe creator changes.
            argv = [sys.executable, "-IB", str(self.source / MCP)]
        else:
            argv = [sys.executable, "-B", str(self.suite), "--client", command, *map(str, args)]
        return subprocess.run(argv, cwd=self.source, env=env, input=data, capture_output=True,
                              text=True, timeout=15, **privileges)

    def select(self, root=None):
        return self.client("cli", "select", "--json-arg", self.request, root=root)

    def tools(self, *, foreign_pipes=False):
        """The tool names `tools/list` returns over the real stdio transport."""
        data = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list",
                           "params": {}}) + "\n"
        run = self.client("mcp", data=data, foreign_pipes=foreign_pipes)
        if run.returncode or run.stderr:
            raise AssertionError("MCP stdio did not return a clean tools/list")
        return [tool["name"] for tool in json.loads(run.stdout)["result"]["tools"]]

    def mcp(self, tool, arguments, *, root=None, foreign_pipes=False):
        data = json.dumps(mcp_call(tool, arguments)) + "\n"
        run = self.client("mcp", root=root, data=data, foreign_pipes=foreign_pipes)
        if run.returncode or run.stderr:
            raise AssertionError("MCP stdio did not return a clean reply")
        return mcp_reply(json.loads(run.stdout))

    def label(self, profile, value):
        """Rewrite only the native label, as the operator's own tool would."""
        record = self.store / "metadata" / (profile + ".json")
        data = json.loads(record.read_text(encoding="utf-8"))
        data["account_label"] = value
        self.private_json(record, data)

    def lease(self):
        value = {"holder": "fixture-holder", "acquire_counter": 1, "acquired_unix": 1,
                 "active": True, "token_sha256": "a" * 64}
        self.private_json(self.store / "locks" / (PROFILE + ".json"), value)
        self.private_json(self.store / "replacement.json", value)

    def snapshot(self):
        rows = {}
        for path in [self.store, *self.store.rglob("*"), REGISTRY]:
            info = path.lstat()
            digest = hashlib.sha256(path.read_bytes()).digest() if stat.S_ISREG(info.st_mode) else None
            rows[path] = (info.st_ino, info.st_uid, info.st_mode, info.st_mtime_ns, digest)
        return rows


def process_client(command, arguments):
    if command == "cli":
        os.execv(sys.executable, [sys.executable, "-B", "-m", "metaviewer_agents.mvctl",
                                 "profile", *arguments])
    if command == "mcp":
        # Create the private pipes after dropping to the caller, exactly as a stdio client does.
        run = subprocess.run([sys.executable, "-IB", str(MCP)], input=sys.stdin.read(),
                             capture_output=True, text=True, timeout=12)
        sys.stdout.write(run.stdout)
        sys.stderr.write(run.stderr)
        return run.returncode
    if command == "remedy":
        os.execvp(arguments[0], arguments)
    if command not in ("directory-race", "record-race"):
        raise ValueError(command)
    from metaviewer_agents.mvctl import main

    root = Path(os.environ["SRF_IDENTITY_STORE_ROOT"])
    lock_name = PROFILE + ".json"
    matches = 0

    def before_open(event, args):
        nonlocal matches
        if event != "open" or not isinstance(args[0], str) or Path(args[0]).name != lock_name:
            return
        matches += 1
        if matches != 2:
            return
        if command == "directory-race":
            (root / "locks").rename(root / "detached-locks")
            (root / "locks").mkdir(mode=0o700)
        else:
            (root / "replacement.json").replace(root / "locks" / lock_name)

    sys.addaudithook(before_open)
    before = set(os.listdir("/proc/self/fd"))
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        rc = main(["profile", "select", "--json-arg", *arguments])
    print(json.dumps({"rc": rc, "reply": json.loads(stdout.getvalue()),
                      "lease_opened": matches == 2,
                      "leaked_descriptors": len(set(os.listdir("/proc/self/fd")) - before)}))
    return 0


class ProfileHostTests(unittest.TestCase):
    def run_fixture(self, probe):
        scratch_parent = REPO / "build"
        scratch_parent.mkdir(exist_ok=True)
        source = os.environ.get("VP_PROFILE_TEST_SOURCE", str(REPO))
        with tempfile.TemporaryDirectory(prefix="profile-host-", dir=scratch_parent) as scratch:
            Path(scratch).chmod(0o755)
            run = subprocess.run([
                "unshare", "--user", "--map-root-user", "--map-auto", "--mount",
                "--propagation", "private", sys.executable, "-B", str(Path(__file__).resolve()),
                "--fixture", source, scratch, probe,
            ], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr or run.stdout)

    def test_operator_registry_refuses_caller_selected_store(self):
        self.run_fixture("store")

    def test_operator_registry_refuses_untrusted_owner_and_changed_digest(self):
        self.run_fixture("registry")

    def test_replaced_locks_directory_cannot_become_absent_lease(self):
        self.run_fixture("directory-race")

    def test_replaced_lease_record_is_refused_without_leaking_descriptor(self):
        self.run_fixture("record-race")

    def test_public_mvctl_refuses_incomplete_installation(self):
        self.run_fixture("bootstrap")

    def test_real_cli_through_real_dispatch_agrees_with_the_cli(self):
        self.run_fixture("dispatch")

    def test_profile_transport_recovers_from_oversize_or_nested_input(self):
        self.run_fixture("framing")

    def test_profile_transport_recovers_from_bounded_child_capture(self):
        self.run_fixture("capture")

    def test_discovery_follows_the_verified_operator_snapshot(self):
        self.run_fixture("discovery")

    def test_hidden_select_names_the_same_tuple_code_in_both_transports(self):
        self.run_fixture("hidden-parity")


def refusal(test, reply, code):
    test.assertFalse(reply["ok"])
    test.assertIsNone(reply["result"])
    test.assertEqual(set(reply["error"]), {"code", "reason", "retry_after", "next_command"})
    test.assertEqual(reply["error"]["code"], code)
    test.assertTrue(reply["error"]["reason"])
    test.assertIsNone(reply["error"]["retry_after"])
    test.assertIsNone(reply["error"]["next_command"])


def check_fixture(test, f, probe):
    if probe in ("store", "registry", "directory-race", "record-race", "bootstrap", "dispatch"):
        nominal = f.select()
        test.assertEqual(nominal.returncode, 0, nominal.stderr)
        test.assertEqual(json.loads(nominal.stdout)["result"], SELECTION)
    if probe == "store":
        nominal = f.mcp("profile_select", SELECTION)
        test.assertEqual(nominal["result"], SELECTION)
        changed = f.select(root=f.other)
        test.assertEqual(changed.returncode, 3, "changing only the store locator authorized the tuple")
        refusal(test, json.loads(changed.stdout), "FORBIDDEN")
        refusal(test, f.mcp("profile_select", SELECTION, root=f.other), "FORBIDDEN")
    elif probe == "registry":
        os.chown(REGISTRY, SDK_UID, SDK_UID)
        changed = f.select()
        test.assertEqual(changed.returncode, 3, "a caller-owned registry authorized the tuple")
        refusal(test, json.loads(changed.stdout), "FORBIDDEN")
        os.chown(REGISTRY, 0, 0)
        record = f.store / "eligibility.json"
        record.write_bytes(record.read_bytes() + b"\n")
        changed = f.select()
        test.assertEqual(changed.returncode, 3, "unapproved eligibility bytes authorized the tuple")
        refusal(test, json.loads(changed.stdout), "FORBIDDEN")
    elif probe in ("directory-race", "record-race"):
        f.lease()
        held = f.select()
        test.assertEqual(held.returncode, 3, held.stderr)
        refusal(test, json.loads(held.stdout), "BUSY")
        run = f.client(probe, f.request)
        test.assertEqual(run.returncode, 0, run.stderr)
        reply = json.loads(run.stdout)
        test.assertTrue(reply["lease_opened"], "the lease open was not reached")
        test.assertEqual(reply["rc"], 3, "an altered lease became availability")
        refusal(test, reply["reply"], "CUSTODY_UNPROVED")
        test.assertEqual(reply["leaked_descriptors"], 0, "the failed record check leaked its fd")
    elif probe == "bootstrap":
        tool = f.source / TOOL
        tool.unlink()
        for broken in ("missing", "syntax"):
            with test.subTest(broken=broken):
                if broken == "syntax":
                    tool.write_text("invalid +=\n", encoding="utf-8")
                run = f.select()
                test.assertEqual(run.returncode, 3, "mvctl bootstrap lost its typed exit")
                test.assertNotIn("Traceback", run.stderr)
                test.assertLess(len(run.stderr), 512)
                reply = json.loads(run.stdout)
                test.assertEqual(reply["op"], "profile_select")
                refusal(test, reply, "EXECUTOR_FAILED")
    elif probe == "dispatch":
        f.pin(f.store, f.other)
        before = f.snapshot()
        test.assertEqual(f.mcp("profile_select", SELECTION), json.loads(f.select().stdout))
        listing = f.client("cli", "list", "--limit", 1)
        test.assertEqual(listing.returncode, 0, listing.stderr)
        page = json.loads(listing.stdout)
        test.assertEqual(page, f.mcp("profile_list", {"limit": 1}))
        test.assertEqual(set(page["result"]["items"][0]),
                         {"profile_id", "display_name", "kind", "availability"})
        test.assertEqual(page["result"]["items"][0]["availability"], "available")
        # The ordinary native label is published unchanged by both entry points.
        test.assertEqual(page["result"]["items"][0]["display_name"], "Fixture")
        cursor = page["result"]["next_cursor"]
        test.assertTrue(cursor)
        stale = f.client("cli", "list", "--cursor", cursor, "--limit", 1, root=f.other)
        test.assertEqual(stale.returncode, 3, stale.stderr)
        refusal(test, json.loads(stale.stdout), "STALE_BINDING")
        refusal(test, f.mcp("profile_list", {"limit": 1, "cursor": cursor}, root=f.other),
                "STALE_BINDING")
        refusal(test, f.mcp("profile_select", SELECTION, foreign_pipes=True), "FORBIDDEN")
        test.assertEqual(f.snapshot(), before)
        native = f.store / "profiles" / PROFILE
        os.chown(native, SDK_UID, SDK_UID)
        denied = f.select()
        test.assertEqual(denied.returncode, 3, denied.stderr)
        refusal(test, json.loads(denied.stdout), "PROFILE_NOT_ADMITTED")
        refusal(test, f.mcp("profile_select", SELECTION), "PROFILE_NOT_ADMITTED")
        os.chown(native, NATIVE_UID, NATIVE_UID)
        for identifier in ("A", "Fixture_Ref", "Z" * 128):
            request = dict(SELECTION, profile_id=identifier)
            write_json(f.request, request)
            denied = f.select()
            test.assertEqual(denied.returncode, 3, denied.stderr)
            refusal(test, json.loads(denied.stdout), "PROFILE_NOT_ADMITTED")
            refusal(test, f.mcp("profile_select", request), "PROFILE_NOT_ADMITTED")
        write_json(f.request, dict(SELECTION, agent_id="fixture-unbound"))
        rejected = f.select()
        match = re.search(r"Run: (python3 tools/mv_profile\.py list)$", rejected.stderr)
        test.assertIsNotNone(match)
        remedy = f.client("remedy", *match.group(1).split())
        test.assertEqual(remedy.returncode, 0, remedy.stderr)
        test.assertEqual(json.loads(remedy.stdout)["result"]["items"][0]["profile_id"], PROFILE)
    elif probe == "hidden-parity":
        # A snapshot whose only adapter is unqualified hides `profile_select`
        # for every tuple this caller holds. Discovery is caller-wide; a direct
        # call names one tuple, and neither transport may rename it: the CLI
        # evaluates the tuple, so the MCP boundary must return that same code
        # instead of the capability answer that hid the declaration.
        record = f.store / "eligibility.json"
        original = record.read_bytes()
        document = json.loads(original)
        document["adapters"][0]["qualified"] = False
        f.private_json(record, document)
        f.pin(f.store)
        test.assertNotIn("profile_select", f.tools())
        test.assertIn("profile_list", f.tools())

        missing = dict(SELECTION, profile_id="fixture-absent")
        write_json(f.request, missing)
        cli = f.select()
        test.assertEqual(cli.returncode, 3, cli.stderr)
        refusal(test, json.loads(cli.stdout), "PROFILE_NOT_ADMITTED")
        refusal(test, f.mcp("profile_select", missing), "PROFILE_NOT_ADMITTED")

        write_json(f.request, SELECTION)
        cli = f.select()
        test.assertEqual(cli.returncode, 3, cli.stderr)
        refusal(test, json.loads(cli.stdout), "UNSUPPORTED_CAPABILITY")
        refusal(test, f.mcp("profile_select", SELECTION), "UNSUPPORTED_CAPABILITY")

        record.write_bytes(original)
        f.pin(f.store)
        test.assertEqual(f.mcp("profile_select", SELECTION)["result"], SELECTION)
    elif probe == "discovery":
        # A qualified binding advertises exactly the two profile tools.
        test.assertEqual(f.tools().count("profile_list"), 1)
        test.assertIn("profile_select", f.tools())
        test.assertIn("vp_identity_list", f.tools())
        # Pipes the caller did not create serve no profile call, so they
        # advertise none, and an attempted call is a typed refusal.
        foreign = f.tools(foreign_pipes=True)
        test.assertNotIn("profile_list", foreign)
        test.assertNotIn("profile_select", foreign)
        refusal(test, f.mcp("profile_list", {"limit": 1}, foreign_pipes=True), "FORBIDDEN")
        # The ordinary label survives the real stdio boundary unchanged.
        listing = f.client("cli", "list", "--limit", 1)
        test.assertEqual(listing.returncode, 0, listing.stderr)
        test.assertEqual(json.loads(listing.stdout)["result"]["items"][0]["display_name"],
                         "Fixture")
        test.assertEqual(f.mcp("profile_list", {"limit": 1}), json.loads(listing.stdout))
        # A path-shaped native label is not published by either entry point.
        native = f.store / "profiles" / PROFILE
        f.label(PROFILE, str(native))
        listing = f.client("cli", "list", "--limit", 1)
        test.assertEqual(listing.returncode, 0, listing.stderr)
        page = json.loads(listing.stdout)
        test.assertEqual(page["result"]["items"][0]["display_name"], "")
        test.assertNotIn(str(native), listing.stdout + listing.stderr)
        test.assertEqual(f.mcp("profile_list", {"limit": 1}), page)
        # Without a verified pin the surface is not advertised, and the call the
        # caller still attempts refuses with a typed code.
        f.pin()
        test.assertNotIn("profile_list", f.tools())
        refusal(test, f.mcp("profile_list", {"limit": 1}), "FORBIDDEN")
        refusal(test, f.mcp("profile_select", SELECTION), "FORBIDDEN")
        # Restoring the pin restores discovery; an absent executor does not
        # advertise a surface it cannot run.
        f.pin(f.store)
        test.assertIn("profile_list", f.tools())
        executor = f.source / TOOL
        saved = executor.read_bytes()
        executor.unlink()
        test.assertNotIn("profile_list", f.tools())
        executor.write_bytes(saved)
        test.assertIn("profile_list", f.tools())
        # A pinned store whose eligibility bytes match the pin but whose record
        # is shape-invalid is not advertised: the executor would refuse every
        # call, so advertising it would promise an operation it cannot serve.
        record = f.store / "eligibility.json"
        original = record.read_bytes()
        f.private_json(record, {
            "schema": "profile_eligibility/v0.2",
            "agents": [{"agent_id": SELECTION["agent_id"], "uid": SDK_UID, "kinds": ["vm"],
                        "profiles": [PROFILE]}],
            "adapters": [{"adapter": "fixture-vm", "kind": "vm", "qualified": True}],
            "profiles": [{"profile_id": PROFILE, "adapter": "fixture-vm-absent", "kind": "vm"}],
        })
        f.pin(f.store)
        test.assertNotIn("profile_list", f.tools())
        refusal(test, f.mcp("profile_list", {"limit": 1}), "FORBIDDEN")
        record.write_bytes(original)
        f.pin(f.store)
        test.assertIn("profile_list", f.tools())

        def rewrite(change):
            """Repin the store after changing only the eligibility record."""
            document = json.loads(original.decode("utf-8"))
            change(document)
            f.private_json(record, document)
            f.pin(f.store)

        # The advertisement is per operation. A snapshot whose sole adapter is
        # unqualified still admits the profiles, so listing stays and selection
        # -- the one thing the operator withheld -- is what disappears.
        rewrite(lambda document: document["adapters"][0].update(qualified=False))
        test.assertIn("profile_list", f.tools())
        test.assertNotIn("profile_select", f.tools())
        refusal(test, f.mcp("profile_select", SELECTION), "UNSUPPORTED_CAPABILITY")
        unqualified = f.mcp("profile_list", {"limit": 1})
        test.assertTrue(unqualified["ok"])
        # Listing still answers; the record admits nothing a withheld adapter serves.
        test.assertEqual(unqualified["result"], {"items": [], "next_cursor": None})
        # An agent row for another Unix account grants this caller no tuple, and
        # the executor answers selection with the same code discovery withheld.
        rewrite(lambda document: document["agents"][0].update(uid=NATIVE_UID))
        test.assertIn("profile_list", f.tools())
        test.assertNotIn("profile_select", f.tools())
        refusal(test, f.mcp("profile_select", SELECTION), "FORBIDDEN")
        # A regular executor file this account cannot read starts no call, so
        # neither operation is advertised and each attempted one is typed.
        rewrite(lambda document: document["agents"][0].update(uid=SDK_UID))
        test.assertIn("profile_select", f.tools())
        os.chmod(executor, 0o600)
        test.assertNotIn("profile_list", f.tools())
        test.assertNotIn("profile_select", f.tools())
        refusal(test, f.mcp("profile_list", {"limit": 1}), "EXECUTOR_FAILED")
        refusal(test, f.mcp("profile_select", SELECTION), "EXECUTOR_FAILED")
        os.chmod(executor, 0o644)
        test.assertIn("profile_select", f.tools())
        # Reading the surface leaves the store and the registry untouched.
        before = f.snapshot()
        test.assertEqual(f.mcp("profile_list", {"limit": 1})["result"]["items"][0]["profile_id"],
                         PROFILE)
        test.assertEqual(f.mcp("profile_select", SELECTION)["result"], SELECTION)
        test.assertEqual(f.snapshot(), before)
    elif probe == "framing":
        ping = '{"jsonrpc":"2.0","id":9,"method":"ping"}\n'
        data = " " * 262145 + "\n" + "[" * 1500 + "]" * 1500 + "\n" + ping
        run = f.client("mcp", data=data)
        test.assertEqual(run.returncode, 0, run.stderr)
        test.assertEqual(run.stderr, "")
        replies = [json.loads(line) for line in run.stdout.splitlines()]
        test.assertEqual([reply["error"]["code"] for reply in replies[:-1]], [-32600, -32700])
        test.assertEqual(replies[-1], {"jsonrpc": "2.0", "id": 9, "result": {}})
    elif probe == "capture":
        data = json.dumps(mcp_call("profile_list", {})) + '\n{"jsonrpc":"2.0","id":9,"method":"ping"}\n'
        valid = {"schema": "viewpoint.sdk.slice1.reply/v1", "op": "profile_list",
                 "request_id": None, "ok": True, "result": {"items": [], "next_cursor": None},
                 "error": None, "evidence": []}
        for stream in (1, 2):
            (f.source / TOOL).write_text(
                "import os\nprint(%r, flush=True)\nos.write(%d, b'x' * 400000)\n"
                % (json.dumps(valid), stream), encoding="utf-8")
            run = f.client("mcp", data=data)
            test.assertEqual(run.returncode, 0, run.stderr)
            test.assertEqual(run.stderr, "")
            first, second = map(json.loads, run.stdout.splitlines())
            refusal(test, mcp_reply(first), "EXECUTOR_FAILED")
            test.assertEqual(second, {"jsonrpc": "2.0", "id": 9, "result": {}})
    else:
        test.fail("unknown fixture probe")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--client"]:
        sys.exit(process_client(sys.argv[2], sys.argv[3:]))
    if sys.argv[1:2] == ["--fixture"]:
        source, scratch, probe = sys.argv[2:]
        try:
            check_fixture(unittest.TestCase(), Fixture(Path(source), scratch), probe)
        finally:
            fixture = ROOT if not Path(scratch).exists() else Path(scratch)
            for entry in fixture.iterdir():
                if entry.name == "rootfs":
                    continue
                if entry.is_dir():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()
    else:
        unittest.main()
