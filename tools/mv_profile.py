#!/usr/bin/env python3
"""Read-only Slice 1 profile metadata: `profile list` and `profile select`.

[TARGET, unit decision] The result records are the Slice 1 `ProfilePage` and
`Selection` written in contracts/v0.2/profile.schema.json (record family
vp.profile/v1). Both verbs read public identity metadata through
tools/mv_profile_store.py and never open a profile directory, a keyring, a
cookie jar, a token file or any other profile payload; `profile_id` is a
reference, never a path. `select` writes no global default: it returns the
validated actor/profile/kind tuple that `slot create` repeats and revalidates at
admission, so intervening contention is decided there and not here.

[TARGET, unit decision] The reader is read-only: it never creates or re-modes a
store directory and never spawns the Go operator helper, whose `store.New`
creates `metadata`, `profiles` and `locks` even for `show`. No side effect
precedes the reply, because there is no side effect at all. The one request file
the verb reads is inspected before it is read, so a FIFO, device, directory or
symlink is a usage error rather than a blocking read.

The host registry pins the selected store and the bytes of its eligibility
record. That record grants a kernel UID the use of an actor and its profiles
and binds each profile to the adapter qualified for it. Each continuation is
scoped to the UID, verified store, eligibility digest and query.

[TARGET, unit decision] One `viewpoint.sdk.slice1.reply/v1` record per call,
with `op` equal to the MCP tool name (`profile_list`, `profile_select`). Exit 0
for a result, 3 for a typed refusal and 2 for usage or malformed input; the
usage path prints one bounded stderr line and no reply, and no path prints a
traceback. `retry_after` and `next_command` stay null: the Slice 1 refusal
contract freezes both until a repeat or a remedy is qualified, so the operator
remedy is a separate stderr line keyed by code, exactly like mw_refusals.py.

[TARGET, unit decision] A caller whose own stdout is closed, full or gone has
not received a result, a refusal or a usage error, so none of those three codes
may describe it: the verb writes one bounded stderr line, silences the
interpreter's exit flush and exits 4. The same holds when stderr fails as well:
its descriptor is silenced too, so the promised status survives instead of
becoming CPython's exit 120. A delivery failure is never 0, never a traceback,
and never a record the caller did not get.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
STORE_ROOT_ENV = "SRF_IDENTITY_STORE_ROOT"
MEMORYWEB_HOME_ENV = "MV_MW_HOME"
DEFAULT_PROFILE_UID = 10001  # store.go surface.go:405, the native capsule uid.

CURSOR_PREFIX = "p1"
QUERY = "profile_list/" + "vm"
SCHEMA = "viewpoint.sdk.slice1.reply/v1"
UNDELIVERED_RC = 4  # The record never reached the caller's stdout.
EXECUTOR_FAILED_REASON = "The profile executor did not produce a validated Slice 1 reply."
EXECUTOR_FAILED_REMEDY = ("reinstall the profile tool and its shared protocol module, "
                          "then repeat the call.")


def _sibling(name):
    """Load one sibling module by path: tools/ is not an installed package."""
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    if spec is None or spec.loader is None:
        raise ImportError(name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


contract = store = None
try:
    contract = _sibling("mv_profile_contract")
    store = _sibling("mv_profile_store")
except (ImportError, OSError, SyntaxError, AttributeError, ValueError):
    # A missing or unreadable sibling is an executor failure, not a crash: the
    # entry point answers it as one typed record further down.
    pass

if contract is not None:
    Refused = contract.Refused
    Usage = contract.Usage
    REASONS = contract.REASONS
    REMEDIES = contract.REMEDIES
    KIND = contract.KIND
else:
    Refused = Usage = RuntimeError
    REASONS = {"EXECUTOR_FAILED": EXECUTOR_FAILED_REASON}
    REMEDIES = {"EXECUTOR_FAILED": EXECUTOR_FAILED_REMEDY}
    KIND = "vm"


def scope_of(uid, binding, query=QUERY):
    """A continuation scope: this caller, this store and this query."""
    material = "\x00".join(("uid:%d" % uid, binding, query))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def entry_digest(profile_ids):
    """Digest of the ordered identifier set, so a moved window cannot hide."""
    return hashlib.sha256("\n".join(profile_ids).encode("utf-8")).hexdigest()[:16]


def cursor_tag(scope, offset, state):
    material = "\x00".join((scope, str(offset), state))
    return hashlib.sha256(material.encode("ascii")).hexdigest()[:16]


def make_cursor(scope, offset, state):
    """Opaque continuation: `p1.<offset>.<entry digest>.<tag>`."""
    return ".".join((CURSOR_PREFIX, str(offset), state, cursor_tag(scope, offset, state)))


def parse_cursor(cursor, scope, state):
    """Return the offset of a continuation bound to this caller, store and query."""
    if not isinstance(cursor, str) or not contract.CURSOR_RE.fullmatch(cursor):
        raise Refused("STALE_BINDING")
    parts = cursor.split(".")
    if len(parts) != 4 or parts[0] != CURSOR_PREFIX:
        raise Refused("STALE_BINDING")
    _, digits, bound, tag = parts
    if (not digits.isdigit() or digits != str(int(digits)) or len(digits) > 9
            or len(bound) != 16 or len(tag) != 16):
        raise Refused("STALE_BINDING")
    # A continuation always starts after the first entry: page one has no precursor.
    if digits == "0" or bound != state or tag != cursor_tag(scope, digits, state):
        raise Refused("STALE_BINDING")
    return int(digits)


class Eligibility:
    """The operator-provisioned actor, adapter and profile record.

    `agents` maps an agent identifier to the uid it acts for and the profiles it
    may select; `adapters` maps an adapter name to its kind and qualification;
    `profiles` maps a profile identifier to the adapter that serves it. None of
    the three is defaulted, and a profile the record does not bind is not
    offered by `list` and cannot be selected.
    """

    def __init__(self, agents, adapters, profiles, digest):
        self.agents = agents
        self.adapters = adapters
        self.profiles = profiles
        self.digest = digest

    def admitted_ids(self):
        """Profiles this record offers: bound, and served by a qualified adapter."""
        return tuple(sorted(profile_id for profile_id, binding in self.profiles.items()
                            if self.adapters[binding["adapter"]]["qualified"] is True))

    def authorizes(self, selection, uid):
        """Validate the whole actor/profile/kind tuple; raise a typed refusal.

        The decision is the shared one (`contract.selection_code`), so the code
        the MCP surface names for the same tuple is this code and not a second
        reading of the record.
        """
        code = contract.selection_code(self.agents, self.adapters, self.profiles,
                                       selection, uid)
        if code is not None:
            raise Refused(code)


def load_eligibility(document, digest=None):
    """Validate the complete eligibility record."""
    if document is None:
        return None
    try:
        agents, adapters, profiles = contract.eligibility_shape(document)
    except Usage:
        return None
    if digest is None:
        digest = hashlib.sha256(contract.dump(document).encode("ascii")).hexdigest()
    return Eligibility(agents, adapters, profiles, digest)


def authorized_eligibility(root):
    """Resolve the selected store against the fixed operator-owned registry."""
    try:
        pin = contract.registry_pins(store.read_operator_registry()).get(root.key())
    except (Usage, store.StoreUnavailable, store.RecordAbsent, store.RecordCorrupt, ValueError):
        return None
    if pin is None:
        return None
    try:
        document = store.read_eligibility(root, pin)
    except (store.RecordAbsent, store.RecordCorrupt, ValueError):
        return None
    return load_eligibility(document, pin)


def caller_identity():
    """The caller the kernel reports: no environment variable can name it."""
    uid, euid, saved = os.getresuid()
    if uid != euid or uid != saved:
        raise Refused("FORBIDDEN")
    return uid


class Profiles:
    """Slice 1 profile metadata over the read-only store reader."""

    def __init__(self, root, uid, eligibility=None, profile_uid=None):
        self.root = root
        self.uid = uid
        self.eligibility = eligibility
        self.profile_uid = DEFAULT_PROFILE_UID if profile_uid is None else profile_uid
        digest = eligibility.digest if eligibility is not None else "none"
        self.scope = scope_of(uid, "|".join((*root.key(), digest)))

    def admitted(self):
        """The identifiers this store holds and the operator record admits."""
        if self.eligibility is None:
            raise Refused("FORBIDDEN")
        present = set(store.list_ids(self.root))
        return [profile_id for profile_id in self.eligibility.admitted_ids()
                if profile_id in present]

    def availability(self, profile_id):
        """available | held | unavailable, from metadata and lstat only."""
        if store.profile_state(self.root, profile_id, self.profile_uid) != "ok":
            return "unavailable"
        lease = store.lease_state(self.root, profile_id)
        if lease == "active":
            return "held"
        return "available" if lease in ("absent", "inactive") else "unavailable"

    def profile(self, profile_id):
        """Allowlist projection: four named fields, never a forwarded record.

        `display_name` is the publishable form of the native label, not the label
        itself: the store accepts a path-shaped label, and this record names no
        raw profile path.
        """
        record = store.read_identity(self.root, profile_id)
        return contract.check_profile({
            "profile_id": record["profile_id"],
            "display_name": contract.public_label(record["account_label"]),
            "kind": KIND,
            "availability": self.availability(record["profile_id"]),
        })

    def list(self, page):
        """One page: never more than the caller asked, never more than fits."""
        self.root.verify()
        identifiers = self.admitted()
        state = entry_digest(identifiers)
        cursor = page.get("cursor")
        offset = 0 if cursor is None else parse_cursor(cursor, self.scope, state)
        try:
            items = self._window(identifiers, offset, page["limit"], state)
        except (store.RecordAbsent, store.RecordCorrupt) as exc:
            raise Refused("PROFILE_NOT_ADMITTED") from exc
        more = offset + len(items) < len(identifiers)
        self.root.verify()
        return contract.check_page({
            "items": items,
            "next_cursor": make_cursor(self.scope, offset + len(items), state) if more else None,
        })

    def _window(self, identifiers, offset, limit, state):
        """Fill a page until the next entry would leave the serialized budget."""
        items = []
        for profile_id in identifiers[offset:offset + limit]:
            candidate = items + [self.profile(profile_id)]
            more = offset + len(candidate) < len(identifiers)
            page = {"items": candidate,
                    "next_cursor": make_cursor(self.scope, offset + len(candidate), state)
                    if more else None}
            if items and contract.page_bytes(page) > contract.MAX_PAGE_BYTES:
                break
            items = candidate
        return items

    def select(self, selection):
        if selection["kind"] != KIND:
            raise Refused("UNSUPPORTED_CAPABILITY")
        if self.eligibility is None:
            raise Refused("FORBIDDEN")
        self.eligibility.authorizes(selection, self.uid)
        self.root.verify()
        try:
            store.read_identity(self.root, selection["profile_id"])
        except (store.RecordAbsent, store.RecordCorrupt) as exc:
            raise Refused("PROFILE_NOT_ADMITTED") from exc
        if store.profile_state(self.root, selection["profile_id"], self.profile_uid) != "ok":
            raise Refused("PROFILE_NOT_ADMITTED")
        lease = store.lease_state(self.root, selection["profile_id"])
        if lease == "invalid":
            raise Refused("CUSTODY_UNPROVED")
        if lease == "active":
            raise Refused("BUSY")
        self.root.verify()
        return contract.check_selection({"agent_id": selection["agent_id"],
                                         "profile_id": selection["profile_id"],
                                         "kind": KIND})


class Parser(argparse.ArgumentParser):
    """Parser whose diagnostics never echo caller input or print a traceback."""

    def error(self, message):
        raise Usage()


def build_parser():
    parser = Parser(prog="mv_profile", description="Read-only Slice 1 profile metadata.")
    subs = parser.add_subparsers(dest="verb", required=True)
    listing = subs.add_parser("list")
    listing.add_argument("--json-arg", default=None)
    listing.add_argument("--limit", default=None, type=int)
    listing.add_argument("--cursor", default=None)
    selection = subs.add_parser("select")
    selection.add_argument("--json-arg", default=None)
    for sub in (listing, selection):
        sub.add_argument("--store-root", default=None)
        sub.add_argument("--memoryweb-home", default=None)
    return parser


def request_for(args):
    """Exactly one request form per verb; the flag form exists for remedies."""
    if args.verb == "list":
        if args.json_arg is not None:
            if args.limit is not None or args.cursor is not None:
                raise Usage()
            return read_request(args.json_arg)
        request = {} if args.limit is None else {"limit": args.limit}
        if args.cursor is not None:
            request["cursor"] = args.cursor
        return request
    if getattr(args, "json_arg", None) is None:
        raise Usage()
    return read_request(args.json_arg)


def read_request(path):
    """Read exactly one strict JSON object from a regular file, bounded.

    The descriptor is inspected before a byte is read, so a FIFO, a device, a
    directory or a symlink is refused as usage instead of blocking the verb or
    reading some other object's bytes. The read itself is bounded one byte past
    the limit, so the size check and the read agree.
    """
    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise Usage() from exc
    try:
        info = os.fstat(handle)
        if not stat.S_ISREG(info.st_mode) or info.st_size > contract.MAX_REQUEST_BYTES:
            raise Usage()
        with os.fdopen(handle, "rb", closefd=False) as stream:
            data = stream.read(contract.MAX_REQUEST_BYTES + 1)
    except OSError as exc:
        raise Usage() from exc
    finally:
        os.close(handle)
    if not 0 < len(data) <= contract.MAX_REQUEST_BYTES:
        raise Usage()
    try:
        value = contract.strict_loads(data.decode("utf-8"), "request")
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise Usage() from exc
    if not isinstance(value, dict):
        raise Usage()
    return value


def _silence(stream):
    """Detach a broken standard stream from its descriptor.

    The interpreter flushes stdout and stderr once more while it exits, so a
    stream that has just failed would raise again there and replace the
    documented status with CPython's exit 120. Pointing the descriptor at
    /dev/null makes that last flush harmless; a stream without a descriptor
    (a redirected StringIO) needs nothing.
    """
    if stream is None:
        return
    try:
        descriptor = stream.fileno()
    except (AttributeError, OSError, ValueError):
        return
    try:
        spare = os.open(os.devnull, os.O_WRONLY)
    except OSError:
        return
    if spare == descriptor:
        # `os.open` hands back the lowest free number, so a closed stdout makes
        # the spare *be* the failed descriptor. Leaving it open is what detaches
        # the stream; closing it again would restore the fault and let the exit
        # flush replace the documented status with CPython's exit 120.
        return
    try:
        os.dup2(spare, descriptor)
    finally:
        os.close(spare)


def deliver(line):
    """Write one reply line to the caller's stdout; False when it cannot be taken."""
    stream = sys.stdout
    if stream is None:  # fd 1 closed before the interpreter started.
        return False
    try:
        stream.write(line + "\n")
        stream.flush()
        return True
    except (OSError, ValueError):
        _silence(stream)
        return False


def note(line):
    """One bounded diagnostic line on stderr; a closed stderr is not an error."""
    stream = sys.stderr
    if stream is None:
        return
    try:
        stream.write(line + "\n")
        stream.flush()
    except (OSError, ValueError):
        _silence(stream)


def remedy_command(args):
    """The remedy command, plus the flags to repeat locally; never their values.

    A locator is a private filesystem coordinate and the caller chooses its
    text, so a value copied into a diagnostic could disclose a path, carry
    whitespace that splits the one bounded line, or carry a control character
    that rewrites what a terminal shows. The line therefore names the flags
    this invocation used as flags and leaves the caller to repeat the values it
    already has. A locator read from the environment needs no mention: the
    printed command runs in the same shell and inherits it.
    """
    command = contract.REMEDY_COMMAND
    flags = [flag for flag, value in (("--store-root", args.store_root),
                                      ("--memoryweb-home", args.memoryweb_home))
             if value]
    if flags:
        command += " (repeat " + " and ".join(flags) + " with the values this call was given)"
    return command


def refuse(op, code, remedy=None):
    """One typed refusal record plus one operator diagnostic line."""
    if not deliver(contract.dump(contract.refusal_reply(op, code))):
        note("mv_profile: stdout_unavailable")
        return UNDELIVERED_RC
    note("mv_profile refusal " + code + ": " + REASONS[code]
         + " Next: " + REMEDIES[code] + " Run: " + (remedy or contract.REMEDY_COMMAND))
    return 3


def executor_failed(op):
    """The last-resort refusal: it never depends on what a sibling exposes.

    This is the answer a broken installation still owes the caller, so the
    record is built here first. A protocol module that loads but belongs to
    another release -- one that does not publish `refusal_reply` and `dump` --
    must not turn this path into a traceback, so the shared record is adopted
    only when it came back readable.
    """
    reply = line = None
    reason = EXECUTOR_FAILED_REASON
    if contract is not None:
        try:
            candidate = contract.refusal_reply(op, "EXECUTOR_FAILED")
            line = contract.dump(candidate)
            reason = candidate["error"]["reason"]
            reply = candidate
        except (AttributeError, KeyError, TypeError, ValueError):
            reply = line = None
    if reply is None:
        reason = EXECUTOR_FAILED_REASON
        reply = {"schema": SCHEMA, "op": op, "request_id": None, "ok": False,
                 "result": None,
                 "error": {"code": "EXECUTOR_FAILED", "reason": reason,
                           "retry_after": None, "next_command": None},
                 "evidence": []}
        line = json.dumps(reply, separators=(",", ":"), ensure_ascii=True)
    if not deliver(line):
        note("mv_profile: stdout_unavailable")
        return UNDELIVERED_RC
    note("mv_profile refusal EXECUTOR_FAILED: " + reason
         + " Next: " + REMEDIES.get("EXECUTOR_FAILED", EXECUTOR_FAILED_REMEDY))
    return 3


def main(argv=None):
    raw = list(sys.argv[1:] if argv is None else argv)
    try:
        args = build_parser().parse_args(raw)
    except SystemExit as done:
        return done.code
    except Usage:
        note("mv_profile: usage_error")
        return 2
    op = "profile_" + args.verb
    if contract is None or store is None:
        return executor_failed(op)
    remedy = remedy_command(args)
    # The request shape is decided before any store access, so a store error can
    # never disguise malformed input as a refusal.
    try:
        request = contract.checked_call(op, request_for(args))
    except Usage:
        note("mv_profile: usage_error")
        return 2
    try:
        root_value = args.store_root or os.environ.get(STORE_ROOT_ENV)
        home = args.memoryweb_home or os.environ.get(MEMORYWEB_HOME_ENV)
        if (not root_value or not home or not os.path.isabs(root_value)
                or not os.path.isabs(home)):
            raise Usage()
        uid = caller_identity()
        with store.store_root(root_value, home) as root:
            profiles = Profiles(root, uid, authorized_eligibility(root))
            result = profiles.list(request) if args.verb == "list" else profiles.select(request)
    except Usage:
        note("mv_profile: usage_error")
        return 2
    except Refused as refused:
        return refuse(op, refused.code, remedy)
    except store.CustodyUnproved:
        return refuse(op, "CUSTODY_UNPROVED", remedy)
    except (store.StoreUnavailable, store.RecordAbsent, store.RecordCorrupt,
            contract.ReplyInvalid, OSError, ValueError, KeyError, TypeError, RecursionError):
        # The store cannot present admissible metadata; the reply stays closed.
        return refuse(op, "PROFILE_NOT_ADMITTED", remedy)
    except Exception:
        return executor_failed(op)
    if not deliver(contract.dump(contract.result_reply(op, result))):
        note("mv_profile: stdout_unavailable")
        return UNDELIVERED_RC
    return 0


if __name__ == "__main__":
    sys.exit(main())
