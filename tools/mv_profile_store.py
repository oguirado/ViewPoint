#!/usr/bin/env python3
"""Read-only reader for the native browser-identity store.

[TARGET, unit decision] `profile list` and `profile select` read public metadata
only, and this module is the only place that opens the store. It opens nothing
else: no profile directory, no keyring, no cookie jar, no token file, and no
subprocess. The Go operator helper `srf-identity-admin` cannot serve this read
because `store.New` creates the store root and its `metadata`, `profiles` and
`locks` directories and re-applies their mode on every call, including `show`;
a read-only verb that created or re-moded directories would be a write.

[TARGET, unit decision] The store is a whole: `metadata`, `profiles` and
`locks` are all required private control directories, exactly as the native
initializer creates them. An absent or unsafe control directory makes the store
unavailable rather than making an unproven lease look released, because an
absent lease is only evidence of availability inside a store whose lease
directory has been proven.

[TARGET, unit decision] The reader mirrors the store's own acceptance rules so a
record it projects is a record the store would return:
components/OpenSuperficies/src/browserid/store/store.go
`readRecord` (no-follow open, 64 KiB bound, closed fields, no trailing token),
`readIdentity` (identifier equality plus `validateIdentity`), `validateDomain`,
and `readLock` (counter, acquisition time, holder shape and token digest). A
record that fails those rules is corrupt here too, and the caller refuses rather
than projecting a profile the store would reject.

Store directories stay pinned for the call. Records are opened relative to
their pinned directory and checked against the directory entry before and
after the bounded read.
"""
from contextlib import ExitStack, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import stat

MAX_RECORD_BYTES = 65536
MAX_ENTRIES = 4096
INT64_MAX = 2 ** 63 - 1
UINT64_MAX = 2 ** 64 - 1
IDENTITY_KEYS = frozenset({"profile_id", "browser", "account_label", "allowed_domains",
                           "created_unix", "last_login_unix"})
LOCK_KEYS = frozenset({"holder", "acquire_counter", "acquired_unix", "token_sha256", "active"})
CONTROL_DIRECTORIES = ("metadata", "profiles", "locks")
OPERATOR_REGISTRY = Path("/etc/metaviewer/profile-stores.json")
DIRECTORY_FLAGS = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW

PROFILE_ID_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,47}\Z")
HOLDER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
LABEL_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
TOKEN_RE = re.compile(r"[0-9a-fA-F]{64}\Z")
BROWSERS = ("chromium", "firefox", "program")

# A conservative, documented subset of multi-label public suffixes, copied from
# store.go compoundSuffixes so the reader accepts exactly what the store accepts.
COMPOUND_SUFFIXES = frozenset({
    "ac.uk", "co.uk", "gov.uk", "ltd.uk", "me.uk", "net.uk", "org.uk", "plc.uk",
    "com.au", "net.au", "org.au", "edu.au", "gov.au", "co.jp", "ne.jp", "or.jp",
    "co.nz", "org.nz", "net.nz", "com.br", "com.mx", "co.in", "co.kr", "co.za",
    "com.cn", "com.hk", "com.tw", "com.sg", "com.tr", "com.ar", "com.co", "com.pl",
    "com.ua", "com.my", "com.ph", "com.pk",
})


class StoreUnavailable(Exception):
    """The store root or one of its control directories cannot be read as a private store."""


class CustodyUnproved(StoreUnavailable):
    """A pinned directory or entry changed during the call."""


class RecordAbsent(Exception):
    """No record exists for the requested identifier."""


class RecordCorrupt(Exception):
    """A record exists but the store's own rules would reject it."""


def _strict_json(raw):
    def pairs(entries):
        result = {}
        for key, value in entries:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def constant(name):
        raise ValueError("invalid JSON constant: " + name)

    def float_number(text):
        raise ValueError("invalid JSON number: " + text)

    try:
        text = raw.decode("utf-8")
    except (UnicodeError, ValueError) as exc:
        raise ValueError("record is not UTF-8") from exc
    try:
        return json.loads(text, object_pairs_hook=pairs, parse_constant=constant,
                          parse_float=float_number)
    except (ValueError, RecursionError) as exc:
        raise ValueError("record is not strict JSON") from exc


def _identity(st):
    return st.st_dev, st.st_ino


def _record_stamp(st):
    return (*_identity(st), st.st_mode, st.st_uid, st.st_size, st.st_ctime_ns, st.st_mtime_ns)


def _stat(name, parent_fd):
    return os.stat(name, dir_fd=parent_fd, follow_symlinks=False)


def _read_bytes(directory, name, *, owner, forbidden_mode, absent_ok=False):
    """Read one bounded regular file from the pinned directory."""
    directory.verify()
    try:
        before = _stat(name, directory.fd)
    except FileNotFoundError:
        directory.verify()
        if absent_ok:
            return None
        raise RecordAbsent() from None
    except OSError as exc:
        raise RecordCorrupt() from exc
    if (not stat.S_ISREG(before.st_mode) or before.st_uid != owner
            or before.st_mode & forbidden_mode or before.st_size > MAX_RECORD_BYTES):
        raise RecordCorrupt()
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory.fd)
        try:
            stamp = _record_stamp(before)
            if _record_stamp(os.fstat(fd)) != stamp:
                raise RecordCorrupt()
            with os.fdopen(fd, "rb", closefd=False) as handle:
                raw = handle.read(MAX_RECORD_BYTES + 1)
            if (len(raw) != before.st_size or _record_stamp(os.fstat(fd)) != stamp
                    or _record_stamp(_stat(name, directory.fd)) != stamp):
                raise RecordCorrupt()
        finally:
            os.close(fd)
    except OSError as exc:
        raise RecordCorrupt() from exc
    directory.verify()
    return raw


class Directory:
    def __init__(self, fd, parent_fd, name, before, owner, forbidden_mode, stable):
        self.fd = fd
        self.parent_fd = parent_fd
        self.name = name
        self.identity = _identity(before)
        self.owner = owner
        self.forbidden_mode = forbidden_mode
        self.ctime = before.st_ctime_ns if stable else None

    def verify(self):
        try:
            current = _stat(self.name, self.parent_fd)
        except OSError as exc:
            raise CustodyUnproved() from exc
        if (not stat.S_ISDIR(current.st_mode) or _identity(current) != self.identity
                or (self.owner is not None and current.st_uid != self.owner)
                or current.st_mode & self.forbidden_mode
                or (self.ctime is not None and current.st_ctime_ns != self.ctime)):
            raise CustodyUnproved()


@contextmanager
def _open_directory(name, parent_fd=None, *, owner=None, forbidden_mode=0, stable=False):
    try:
        before = _stat(name, parent_fd)
        fd = os.open(name, DIRECTORY_FLAGS, dir_fd=parent_fd)
    except OSError as exc:
        raise StoreUnavailable() from exc
    try:
        directory = Directory(fd, parent_fd, name, before, owner, forbidden_mode, stable)
        if _identity(os.fstat(fd)) != directory.identity:
            raise CustodyUnproved()
        directory.verify()
        yield directory
    finally:
        os.close(fd)


def _directory_chain(stack, path, *, trusted=False, private=False):
    directories = []
    for index, name in enumerate(path.parts):
        final = private and index == len(path.parts) - 1
        owner = 0 if trusted else (os.getuid() if final else None)
        mode = 0o022 if trusted else (0o077 if final else 0)
        parent_fd = directories[-1].fd if directories else None
        directories.append(stack.enter_context(_open_directory(
            name, parent_fd, owner=owner, forbidden_mode=mode, stable=final)))
    return directories


class Store:
    def __init__(self, path, directories, controls):
        self.path = path
        self.directories = directories
        self.root = directories[-1]
        self.controls = controls

    def verify(self):
        for directory in (*self.directories, *self.controls.values()):
            directory.verify()

    def key(self):
        device, inode = self.root.identity
        return hashlib.sha256(os.fsencode(self.path)).hexdigest(), str(device), str(inode)


@contextmanager
def store_root(value, memoryweb_home):
    """Pin the separate store and its required private control directories."""
    if not Path(value).is_absolute() or not Path(memoryweb_home).is_absolute():
        raise StoreUnavailable()
    root = Path(os.path.normpath(value))
    home = Path(memoryweb_home).resolve()
    repo = Path(__file__).resolve().parent.parent
    if root == repo or root in repo.parents or repo in root.parents:
        raise StoreUnavailable()
    if root == home or root in home.parents or home in root.parents:
        raise StoreUnavailable()
    with ExitStack() as stack:
        try:
            directories = _directory_chain(stack, root, private=True)
            controls = {name: stack.enter_context(_open_directory(
                name, directories[-1].fd, owner=os.getuid(), forbidden_mode=0o077, stable=True))
                for name in CONTROL_DIRECTORIES}
            store = Store(root, directories, controls)
            store.verify()
        except CustodyUnproved as exc:
            raise StoreUnavailable() from exc
        yield store


def list_ids(root):
    """The identifiers the metadata directory holds, sorted; names only."""
    directory = root.controls["metadata"]
    identifiers = []
    try:
        fd = os.open(".", os.O_RDONLY | os.O_DIRECTORY, dir_fd=directory.fd)
        try:
            with os.scandir(fd) as entries:
                for count, entry in enumerate(entries, 1):
                    if count > MAX_ENTRIES:
                        raise StoreUnavailable()
                    name = entry.name
                    if name.startswith("."):
                        continue  # The store's own atomic-write temporaries.
                    if not name.endswith(".json"):
                        raise StoreUnavailable()
                    identifier = name[:-5]
                    if not PROFILE_ID_RE.fullmatch(identifier):
                        raise StoreUnavailable()
                    identifiers.append(identifier)
        finally:
            os.close(fd)
    except OSError as exc:
        raise StoreUnavailable() from exc
    return sorted(identifiers)


def _domain_valid(domain):
    if not isinstance(domain, str) or len(domain) > 253 or domain != domain.lower():
        return False
    labels = domain.split(".")
    if not 2 <= len(labels) <= 3 or not all(LABEL_RE.fullmatch(label) for label in labels):
        return False
    tld = labels[-1]
    if not 2 <= len(tld) <= 24 or not tld.isalpha() or not tld.isascii():
        return False
    if len(labels) == 2:
        return domain not in COMPOUND_SUFFIXES
    return ".".join(labels[1:]) in COMPOUND_SUFFIXES


def _label_valid(label):
    """store.go label rule: bounded UTF-8, trimmed, no C0 or C1 control character.

    `unicode.IsControl` covers both control blocks, so U+007F..U+009F are
    rejected here as well; a longer or wider integer than the native fields hold
    is rejected by the caller of this rule, not silently truncated.
    """
    if not isinstance(label, str) or not 1 <= len(label.encode("utf-8")) <= 128:
        return False
    if label != label.strip():
        return False
    return not any(ord(character) < 32 or 0x7F <= ord(character) <= 0x9F
                   for character in label)


def _identity_valid(record, profile_id):
    """store.go validateIdentity, field for field."""
    if set(record) != IDENTITY_KEYS:
        raise RecordCorrupt()
    if record["profile_id"] != profile_id or not PROFILE_ID_RE.fullmatch(profile_id):
        raise RecordCorrupt()
    if record["browser"] not in BROWSERS:
        raise RecordCorrupt()
    if not _label_valid(record["account_label"]):
        raise RecordCorrupt()
    domains = record["allowed_domains"]
    if not isinstance(domains, list) or not 1 <= len(domains) <= 16:
        raise RecordCorrupt()
    if domains != sorted(domains) or len(set(domains)) != len(domains):
        raise RecordCorrupt()
    if not all(_domain_valid(domain) for domain in domains):
        raise RecordCorrupt()
    created, last = record["created_unix"], record["last_login_unix"]
    if type(created) is not int or not 1 <= created <= INT64_MAX:
        raise RecordCorrupt()
    if last is not None and (type(last) is not int or not created <= last <= INT64_MAX):
        raise RecordCorrupt()
    return record


def read_identity(root, profile_id):
    """The validated public metadata of one profile; never a payload."""
    if not isinstance(profile_id, str) or not PROFILE_ID_RE.fullmatch(profile_id):
        raise RecordAbsent()
    raw = _read_bytes(root.controls["metadata"], profile_id + ".json",
                      owner=os.getuid(), forbidden_mode=0o077)
    try:
        record = _strict_json(raw)
    except ValueError as exc:
        raise RecordCorrupt() from exc
    if not isinstance(record, dict):
        raise RecordCorrupt()
    return _identity_valid(record, profile_id)


def read_operator_registry():
    """Read the fixed root-owned registry through root-owned directories."""
    with ExitStack() as stack:
        directories = _directory_chain(stack, OPERATOR_REGISTRY.parent, trusted=True)
        raw = _read_bytes(directories[-1], OPERATOR_REGISTRY.name, owner=0, forbidden_mode=0o022)
        for directory in directories:
            directory.verify()
    return _strict_json(raw)


def read_eligibility(root, expected_digest):
    """Parse only the store's exact operator-approved eligibility bytes."""
    raw = _read_bytes(root.root, "eligibility.json", owner=os.getuid(), forbidden_mode=0o077)
    if hashlib.sha256(raw).hexdigest() != expected_digest:
        raise RecordCorrupt()
    return _strict_json(raw)


def profile_state(root, profile_id, profile_uid):
    """ok | missing | unsafe, from lstat metadata only (never opens the profile)."""
    if not isinstance(profile_id, str) or not PROFILE_ID_RE.fullmatch(profile_id):
        return "missing"
    directory = root.controls["profiles"]
    directory.verify()
    try:
        st = _stat(profile_id, directory.fd)
    except FileNotFoundError:
        directory.verify()
        return "missing"
    except OSError:
        return "unsafe"
    if (stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode)
            or st.st_mode & 0o777 != 0o700 or st.st_uid != profile_uid):
        return "unsafe"
    return "ok"


def lease_state(root, profile_id):
    """absent | inactive | active | invalid, from the store's own lease record.

    `invalid` covers every record the store's `readLock` would reject, every
    record this reader cannot prove, and every lease read the locks directory
    does not authorize: the caller treats it as unproven custody, never as
    availability. The record's holder and token digest never leave this
    function.
    """
    if not isinstance(profile_id, str) or not PROFILE_ID_RE.fullmatch(profile_id):
        return "invalid"
    try:
        raw = _read_bytes(root.controls["locks"], profile_id + ".json",
                          owner=os.getuid(), forbidden_mode=0o077, absent_ok=True)
    except RecordCorrupt:
        return "invalid"
    if raw is None:
        return "absent"
    try:
        record = _strict_json(raw)
    except ValueError:
        return "invalid"
    if not isinstance(record, dict) or set(record) != LOCK_KEYS:
        return "invalid"
    holder = record["holder"]
    if not isinstance(holder, str) or not HOLDER_RE.fullmatch(holder):
        return "invalid"
    if type(record["acquire_counter"]) is not int or not 1 <= record["acquire_counter"] <= UINT64_MAX:
        return "invalid"
    if type(record["acquired_unix"]) is not int or not 1 <= record["acquired_unix"] <= INT64_MAX:
        return "invalid"
    active, token = record["active"], record["token_sha256"]
    if not isinstance(active, bool) or not isinstance(token, str):
        return "invalid"
    if active:
        if not TOKEN_RE.fullmatch(token):
            return "invalid"
        return "active"
    return "inactive" if token == "" else "invalid"
