"""Verify the shipped source archive against a selected Git tree and release policy."""

import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile
import zlib


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POLICY = Path(__file__).with_name("shipped_inventory_policy.json")
RELEASE_SIGNERS = Path(__file__).with_name("shipped_inventory_signers")
SECRETS_GATE = ROOT / "tests/fixtures/secrets/gate.py"
EXCEPTION_LIST = "docs/PUBLIC_PRIVACY_ALLOWLIST.md"
CHUNK = 1024 * 1024
PRIVACY_ALLOWLIST_MAX_BYTES = 64 * 1024  # [TARGET] Bound retained allowlist bytes.
OBJECT_ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
RELEASE = re.compile(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z]+(?:[.-][0-9A-Za-z]+)*)?")
PROMPT_STORE = re.compile(
    r"(?:^|/)(?:prompts?\.(?:jsonl?|log|txt|sqlite3?|db)$|"
    r"(?:prompt[-_](?:history|log)|chat[-_]history|transcripts?)"
    r"(?:/|\.(?:jsonl?|log|txt|sqlite3?|db)$)|\.(?:codex|claude)(?:/|$))",
    re.IGNORECASE,
)


class Rejected(Exception):
    """A required condition for the shipped inventory failed."""

    def __init__(self, reason, path=""):
        super().__init__(reason)
        self.reason = reason
        self.path_sha256 = sha256(path.encode("utf-8", errors="surrogatepass")) if path else None


class InventoryParser(argparse.ArgumentParser):
    def error(self, message):
        raise Rejected("INVENTORY_ARGUMENTS_INVALID")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, reason, path=""):
    if not condition:
        raise Rejected(reason, path)


def git(*args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(ROOT), *args], stderr=subprocess.PIPE,
    )


def release_identity(receipt_path):
    receipt = json.loads(receipt_path.read_bytes())
    release = receipt["release"]
    head = receipt["head"]
    tree = receipt["tree"]
    tag_object = receipt["tag_object"]
    require(RELEASE.fullmatch(release) and receipt["signed"] is True
            and all(OBJECT_ID.fullmatch(oid) for oid in (head, tree, tag_object)),
            "RELEASE_RECEIPT_INVALID")
    sums = re.fullmatch(r"([0-9a-f]{64})  ViewPoint-" + re.escape(release) + r"\.tar\.gz",
                        receipt["sha256sums"])
    require(sums is not None, "RELEASE_RECEIPT_INVALID")
    try:
        ref = git("rev-parse", "--verify", "refs/tags/" + release).decode().strip()
        require(ref == tag_object, "RELEASE_TAG_OBJECT_MISMATCH")
        tag = git("cat-file", "tag", tag_object)
    except subprocess.CalledProcessError as error:
        raise Rejected("RELEASE_TAG_OBJECT_MISMATCH") from error
    require(tag.split(b"\n", 3)[:3] ==
            [f"object {head}".encode(), b"type commit", f"tag {release}".encode()],
            "RELEASE_TAG_TARGET_MISMATCH")
    try:
        git("-c", "gpg.format=ssh", "-c", "gpg.ssh.program=ssh-keygen",
            "-c", f"gpg.ssh.allowedSignersFile={RELEASE_SIGNERS}", "verify-tag", tag_object)
    except subprocess.CalledProcessError as error:
        raise Rejected("RELEASE_TAG_SIGNATURE_INVALID") from error
    identity = {
        "release": release,
        "tag_object": tag_object,
        "release_signers_sha256": sha256(RELEASE_SIGNERS.read_bytes()),
    }
    return head, tree, sums[1], identity


def selected_tree(commit):
    tree = git("rev-parse", "--verify", commit + "^{tree}").decode().strip()
    listing = git("ls-tree", "-rz", "--full-tree", tree)
    files = {}
    directories = {""}
    for record in listing.split(b"\0")[:-1]:
        header, name = record.split(b"\t", 1)
        mode, kind, oid = header.decode("ascii").split()
        path = name.decode("utf-8")
        require(kind == "blob" and mode in {"100644", "100755", "120000"},
                "UNSUPPORTED_TREE_MEMBER", path)
        files[path] = (mode, oid)
        directories.update(str(p) for p in PurePosixPath(path).parents if str(p) != ".")
    algorithm = git("rev-parse", "--show-object-format").decode().strip()
    return tree, files, directories, sha256(listing), algorithm


def read_policy(policy):
    require(isinstance(policy["notices"], dict)
            and {"LICENSE", "NOTICE-EVALUATION.md"} <= policy["notices"].keys(),
            "INVALID_NOTICE_POLICY")
    sources = policy["corresponding_sources"]
    require(isinstance(sources, list) and sources and all(isinstance(p, str) for p in sources),
            "INVALID_SOURCE_POLICY")
    require(OBJECT_ID.fullmatch(policy["history_base"]),
            "HISTORY_BASE_NOT_PINNED")
    exceptions = {}
    for coordinate, digest in policy["privacy_exceptions"].items():
        match = re.fullmatch(r"(?:PATH|PRIVATE|PERSONAL):([^:]+):[1-9][0-9]*", coordinate)
        require(match is not None, "INVALID_EXCEPTION_COORDINATE", coordinate)
        exceptions.setdefault(match[1], {})[coordinate] = digest
    return exceptions


def verify_wheel(payload, policy):
    require(sha256(payload) == policy["sha256"], "WHEEL_DIGEST_MISMATCH")
    with zipfile.ZipFile(io.BytesIO(payload)) as wheel:
        for name, digest in policy["notices"].items():
            require(wheel.namelist().count(name) == 1, "WHEEL_NOTICE_MISSING_OR_DUPLICATE", name)
            require(sha256(wheel.read(name)) == digest, "WHEEL_NOTICE_DIGEST_MISMATCH", name)


def verify_members(archive, commit, prefix, policy, exceptions, files, directories, algorithm):
    notices = policy["notices"]
    wheel = policy["wheel"]
    required_sources = set(policy["corresponding_sources"])
    required_sources.add(EXCEPTION_LIST)
    seen_files = set()
    seen_dirs = set()
    with (gzip.GzipFile(fileobj=archive) as uncompressed,
          tarfile.open(fileobj=uncompressed, mode="r|") as package):
        for member in package:
            name = member.name.removesuffix("/")
            require(name == prefix or name.startswith(prefix + "/"), "ARCHIVE_ROOT_MISMATCH", name)
            path = name[len(prefix) + 1:]
            require(not path or all(part not in {"", ".", "..", ".git"} for part in path.split("/")),
                    "UNSAFE_ARCHIVE_PATH", name)
            require(not PROMPT_STORE.search(path), "PERSISTED_PROMPT", path)
            require(path not in seen_files and path not in seen_dirs, "DUPLICATE_ARCHIVE_MEMBER", path)
            require(set(member.pax_headers) <= {"comment", "path", "linkpath"}
                    and member.pax_headers.get("comment") == commit
                    and member.uid == member.gid == 0 and member.uname == member.gname == "root",
                    "UNEXPECTED_ARCHIVE_METADATA", path)
            if member.isdir():
                require(path in directories, "UNEXPECTED_ARCHIVE_DIRECTORY", path)
                require(member.size == 0 and member.mode == 0o775, "ARCHIVE_DIRECTORY_MODE", path)
                seen_dirs.add(path)
                continue
            require(path in files, "UNEXPECTED_ARCHIVE_MEMBER", path)
            mode, oid = files[path]
            if member.issym():
                require(mode == "120000" and member.size == 0 and member.mode == 0o777,
                        "ARCHIVE_SYMLINK_TYPE", path)
                target = member.linkname.encode("utf-8")
                contents = io.BytesIO(target)
                size = len(target)
            else:
                modes = {"100644": 0o664, "100755": 0o775}
                require(member.type == tarfile.REGTYPE and member.mode == modes.get(mode),
                        "ARCHIVE_FILE_MODE_OR_TYPE", path)
                size = member.size
                if path == EXCEPTION_LIST:
                    require(size <= PRIVACY_ALLOWLIST_MAX_BYTES, "PRIVACY_ALLOWLIST_TOO_LARGE", path)
                contents = package.extractfile(member)
            require(size > 0 or path not in required_sources, "CORRESPONDING_SOURCE_EMPTY", path)
            if path == wheel["path"]:
                require(size == wheel["bytes"], "WHEEL_SIZE_MISMATCH", path)
            blob = hashlib.new(algorithm, f"blob {size}\0".encode(), usedforsecurity=False)
            content = hashlib.sha256()
            payload = bytearray()
            with contents:
                while chunk := contents.read(CHUNK):
                    blob.update(chunk)
                    if path in exceptions or path in notices:
                        content.update(chunk)
                    if path in {wheel["path"], EXCEPTION_LIST}:
                        payload.extend(chunk)
            for coordinate, digest in exceptions.get(path, {}).items():
                require(content.hexdigest() == digest, "EXCEPTION_DIGEST_MISMATCH", coordinate)
            if path in notices:
                require(content.hexdigest() == notices[path], "NOTICE_DIGEST_MISMATCH", path)
            require(blob.hexdigest() == oid, "ARCHIVE_BLOB_MISMATCH", path)
            if path == wheel["path"]:
                verify_wheel(payload, wheel)
            if path == EXCEPTION_LIST:
                declared = re.findall(r"^\| `((?:PATH|PRIVATE|PERSONAL):[^`]+)`",
                                      payload.decode("utf-8"), re.MULTILINE)
                require(sorted(declared) == sorted(policy["privacy_exceptions"]),
                        "EXCEPTION_COORDINATES_MISMATCH", path)
            seen_files.add(path)
    for paths, reason in (
        (notices.keys(), "NOTICE_MISSING"),
        (exceptions.keys(), "EXCEPTION_TARGET_MISSING"),
        (required_sources | {wheel["path"]}, "CORRESPONDING_SOURCE_OR_WHEEL_MISSING"),
    ):
        missing = paths - seen_files
        require(not missing, reason, min(missing, default=""))
    require(seen_files == files.keys() and seen_dirs == directories, "ARCHIVE_INVENTORY_INCOMPLETE")


def verify_canonical_tar(archive, commit, prefix):
    # The member inventory does not expose padding or headers hidden by tar parsing.
    archive.seek(0)
    with gzip.GzipFile(fileobj=archive) as uncompressed:
        actual = hashlib.file_digest(uncompressed, "sha256").hexdigest()
    command = ["git", "--no-replace-objects", "-C", str(ROOT), "-c", "tar.umask=0002",
               "archive", "--format=tar", "--prefix=" + prefix + "/", commit]
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as git_archive:
        expected = hashlib.file_digest(git_archive.stdout, "sha256").hexdigest()
    require(git_archive.returncode == 0, "CANONICAL_TAR_GENERATION_FAILED")
    require(actual == expected, "CANONICAL_TAR_MISMATCH")


def canonical_json(data):
    return (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()


def file_identity(handle):
    info = os.fstat(handle.fileno())
    require(stat.S_ISREG(info.st_mode), "ARCHIVE_NOT_REGULAR")
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns


def cache_location(directory, inventory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = directory.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid()
            and info.st_mode & 0o077 == 0, "CACHE_DIRECTORY_NOT_PRIVATE")
    return directory / (sha256(inventory) + ".json")


def cache_matches(path, inventory):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return (stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
            and info.st_mode & 0o077 == 0 and info.st_size == len(inventory)
            and path.read_bytes() == inventory)


def publish_cache(path, inventory):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        staged = Path(temp.name)
        try:
            temp.write(inventory)
            temp.close()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def scan_secrets(scanner, base, candidate):
    result = subprocess.run(
        [sys.executable, "-I", str(SECRETS_GATE), "gate", "--gitleaks", str(scanner),
         "--repo", str(ROOT), "--base", base, "--candidate", candidate],
        capture_output=True, timeout=480, check=False,
    )
    require(result.returncode == 0, "SECRET_SCAN_REJECTED")


def verify(args):
    if args.release_receipt is not None:
        require(args.candidate is None and args.sha256 is None, "INVENTORY_ARGUMENTS_INVALID")
        candidate, receipt_tree, archive_digest, provenance = release_identity(args.release_receipt)
    else:
        require(args.candidate is not None and OBJECT_ID.fullmatch(args.candidate),
                "CANDIDATE_NOT_PINNED")
        require(args.sha256 is not None and re.fullmatch(r"[0-9a-f]{64}", args.sha256),
                "INVALID_ARCHIVE_DIGEST")
        candidate, receipt_tree, archive_digest, provenance = args.candidate, None, args.sha256, {}
    policy_bytes = args.policy.read_bytes()
    policy = json.loads(policy_bytes)
    exceptions = read_policy(policy)
    scanner = args.gitleaks.resolve(strict=True)
    require(scanner.is_file() and os.access(scanner, os.X_OK), "SECRET_SCANNER_NOT_EXECUTABLE")
    with scanner.open("rb") as binary:
        scanner_digest = hashlib.file_digest(binary, "sha256").hexdigest()
    with args.archive.open("rb") as archive:
        identity = file_identity(archive)
        require(hashlib.file_digest(archive, "sha256").hexdigest() == archive_digest,
                "ARCHIVE_DIGEST_MISMATCH")
        require(git("rev-parse", "--verify", candidate + "^{commit}").decode().strip()
                == candidate, "CANDIDATE_NOT_PINNED")
        tree, files, directories, digest, algorithm = selected_tree(candidate)
        require(receipt_tree is None or tree == receipt_tree, "RELEASE_TREE_MISMATCH")
        release = "v" + git("show", candidate + ":VERSION").decode("ascii").strip()
        require(RELEASE.fullmatch(release), "CANDIDATE_VERSION_INVALID")
        require(not provenance or release == provenance["release"], "RELEASE_VERSION_MISMATCH")
        prefix = "ViewPoint-" + release
        receipt = {
            "schema": "vp.shipped_inventory/v1",
            "gate": "G09",
            "verdict": "pass",
            "candidate": candidate,
            "tree": tree,
            "archive_sha256": archive_digest,
            **provenance,
            "policy_sha256": sha256(policy_bytes),
            "verifier_sha256": sha256(Path(__file__).read_bytes()),
            "history_base": policy["history_base"],
            "secrets_gate_sha256": sha256(SECRETS_GATE.read_bytes()),
            "secret_scanner_sha256": scanner_digest,
            "inventory_sha256": digest,
            "files": len(files),
            "directories": len(directories),
            "excluded_tracked_paths": [],
            "wheel": policy["wheel"],
            "notices": policy["notices"],
            "corresponding_sources": policy["corresponding_sources"],
            "privacy_exceptions": policy["privacy_exceptions"],
        }
        inventory = canonical_json(receipt)
        cache = cache_location(args.cache_dir, inventory) if args.cache_dir else None
        hit = cache is not None and cache_matches(cache, inventory)
        if not hit:
            archive.seek(0)
            verify_members(archive, candidate, prefix, policy, exceptions, files, directories, algorithm)
            verify_canonical_tar(archive, candidate, prefix)
            scan_secrets(scanner, policy["history_base"], candidate)
        require(file_identity(archive) == identity, "ARCHIVE_CHANGED_DURING_CHECK")
        if cache is not None and not hit:
            publish_cache(cache, inventory)
        return dict(receipt, cache="hit" if hit else "miss")


def refusal(error, args):
    reason = error.reason
    if reason.startswith("RELEASE_"):
        command = ["git", "--no-replace-objects", "show-ref", "--tags"]
    elif reason.startswith(("ARCHIVE_", "CANONICAL_TAR_", "EXCEPTION_", "CORRESPONDING_SOURCE_",
                            "NOTICE_", "PERSISTED_PROMPT", "PRIVACY_ALLOWLIST_", "WHEEL_")):
        commit = args.candidate if args and args.candidate and OBJECT_ID.fullmatch(args.candidate) else "HEAD"
        command = ["git", "--no-replace-objects", "ls-tree", "-r", commit]
    else:
        command = ["python3", "-I", "tools/shipped_inventory.py", "--help"]
    result = {
        "gate": "G09",
        "verdict": "refused",
        "reason": reason,
        "retry_after": None,
        "next_command": command,
    }
    if error.path_sha256:
        result["path_sha256"] = error.path_sha256
    print(canonical_json(result).decode(), end="", file=sys.stderr)
    return 1


def main():
    parser = InventoryParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--release-receipt", type=Path, help="trusted receipt for a published release")
    parser.add_argument("--candidate", help="full selected Git commit ID for a prospective release")
    parser.add_argument("--sha256", help="expected compressed archive digest for a prospective release")
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY,
                        help="trusted, out-of-archive review policy")
    parser.add_argument("--gitleaks", type=Path, required=True, help="pinned secrets scanner executable")
    parser.add_argument("--cache-dir", type=Path, help="private, trusted local cache directory")
    args = None
    try:
        args = parser.parse_args()
        print(canonical_json(verify(args)).decode(), end="")
    except Rejected as error:
        return refusal(error, args)
    except (OSError, EOFError, ValueError, TypeError, KeyError, AttributeError, tarfile.TarError,
            zipfile.BadZipFile, zlib.error, subprocess.SubprocessError):
        return refusal(Rejected("INVENTORY_INPUT_INVALID"), args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
