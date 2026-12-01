#!/usr/bin/env python3
"""Publish root-owned indexes with the repository's existing builders.

Refusals leave this boundary as one human line plus one typed
ctx.rebuild-refusal.v1 line: a cause-specific reason, the state of that cause
(null when the class declares no states), a nullable numeric retry_after, the run
identity the router reports for this universe when it is available, and a
next_command that reads the cause back instead of repeating the command that just
failed. `--explain <REASON>` is that follow-up: read-only, exit 0, the same
identity, the exact repair this cause needs, and the states map naming each
state's repair, wait and resume command. It carries the resume command in its own
field because no command this module can run settles a blocked tree — the named
repair does, and the publisher then republishes the same run.

The pins the tree republishes are audited before the first builder runs: a path
this tree can no longer resolve or read refuses the run as that pin, and a step
that fails for its own reason is reported as that step, so neither class stands
in for the other.

The publication itself is one recorded transaction: a journal under `catalogue/`
names the staging, retired and staged-checksum names this run owns, is flushed
under the mutex before either rename, and is removed only once the mount and the
checksum file agree. Every ownership-bearing field is re-derived on the way back
in instead of trusted: the tag from the recorded run identity and nonce, both
mount names from that tag, and the staged checksum name from the tag plus the
eight-hexadecimal body this module writes, so a record cannot name a file this
run could not have created. A record without a nonce is the earlier shape, whose
tag is the identity alone; its staged name is judged by the same body rule. Both
mount names carry the nonce. The staged checksum name is reserved exclusively
after the initial journal flush, and the record acquires a filesystem identity
from the opened file before the mount moves. Recovery preserves a staged entry
whose identity the record cannot verify. A parked
generation is put back only when it resolves to a directory inside the repository,
holds no link, the published checksums do not attest the live tree, and they do
attest the parked one; evidence that cannot answer keeps both generations and the
record instead of discarding either. A checksum rename whose directory flush was
never confirmed is the same case: the parked generation and the record stay until
a later locked run confirms the flush, so no generation this tree still needs is
dropped on an entry that a crash could take back.
"""
from contextlib import contextmanager
import ctypes
import errno
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import stat
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.ownership import external_scratch

MOUNT = 'catalogue/router'
NODES = 'catalogue/nodes.jsonl'
SUMS = 'router/index/SHA256SUMS'
LOCK_DIR = 'router/index'
MAX_CHECKSUM_BYTES = 4 * 1024 * 1024
READ_CHUNK = 1 << 20
GIT_TIMEOUT_S = 120
MAX_CHILD_BYTES = 16 * 1024 * 1024
MAX_IDENTITY_BYTES = 4096
SUMS_MODE = 0o644
RETRY_AFTER_PUBLISH_S = 5
EXIT_FAILURE = 1
# The one record that says which parked or staged name belongs to a run. It is
# written and flushed under the mutex before the first rename, so a generation
# that moved is always a generation some record accounts for.
JOURNAL_NAME = '.router.journal'
JOURNAL_SCHEMA = 'ctx.publish-transaction.v1'
MAX_JOURNAL_BYTES = 64 * 1024
PHASES = ('open', 'swapped', 'renamed', 'published')
STAGING_PREFIX = '.router.staging.'
RETIRED_PREFIX = '.router.retired.'
BUILDER = 'router/kit/tools/build_index_v2.py'
THESAURUS = 'router/kit/standards/thesaurus.json'
# The builder requires every one of these, --out included; a repair that names
# the builder without them hands the operator a command that exits on its usage.
BUILDER_ARGS = ('--nodes', NODES, '--thesaurus', THESAURUS, '--corpus', 'metaviewer')
BUILDER_COMMAND = 'python3 -B %s %s' % (BUILDER, ' '.join(BUILDER_ARGS))
# The diagnosis is this boundary's own mode instead of the builder's --check: a
# check answers MISMATCH for an empty --out and writes, compares and removes the
# `<out>.chk`, `<out>.tmp` and `<out>.old` siblings of whatever --out names, so
# pointing it at the published mount would create or delete names beside
# `catalogue/router` that no publication record names and the mutex does not
# cover. --diagnose builds into a unique directory outside the checkout and
# compares that tree with the published mount itself.
DIAGNOSE_MODE = '--diagnose'
DIAGNOSIS_SCHEMA = 'ctx.rebuild-diagnosis.v1'
# The errnos a declared wait can clear on its own: a busy device, an
# interrupted call, a text file a running process still holds. Everything else
# a rename can answer with — a directory at the name, a read-only mount, a
# name that is not empty — answers the same way after any wait.
TRANSIENT_ERRNOS = (errno.EAGAIN, errno.EBUSY, errno.ETXTBSY)
PUBLISH_COMMAND = 'python3 -B tools/rebuild_monorepo_indexes.py'
DIAGNOSE_COMMAND = PUBLISH_COMMAND + ' ' + DIAGNOSE_MODE
ROUTER_COMMAND = 'python3 -B tools/router_index.py'
EXPLAIN_COMMAND = PUBLISH_COMMAND + ' --explain %s'
REFUSAL_SCHEMA = 'ctx.rebuild-refusal.v1'
REASON_SCHEMA = 'ctx.rebuild-reason.v1'
IDENTITY_SCHEMA = 'ctx.router-identity.v1'

# One class per failure family this publisher can report: what it means, which
# path or step repairs it, and the wait a retry needs when the failure is
# transient. A null retry_after is a claim, not a default: the tree answers the
# same way until the named path is repaired.
CAUSES = {
    'E_REBUILD_USAGE': (
        'The command line is not a publisher command.',
        'Run ' + PUBLISH_COMMAND + ', or add --explain <REASON> to read one cause.',
        None),
    'E_REBUILD_DESTINATION': (
        'A published destination resolves outside the repository or loops.',
        'Remove or repoint the link at the named path so it resolves inside the '
        'repository, then resume the publisher.',
        None),
    'E_REBUILD_LOCK': (
        'Publication could not take the mutex on the generated index directory.',
        'If publication is already running, wait for it to leave the mutex, '
        'then rerun ' + DIAGNOSE_COMMAND + '. '
        'A path that holds a name instead of a mutex is repaired by replacing it: '
        'router/index is generated, so remove or rename whatever sits at the named '
        'path and let the publisher create the directory. If it is already a '
        'writable directory and the lock still fails, run the publisher on a '
        'filesystem that honours advisory locks; a filesystem that cannot lock '
        'cannot serialize two publishers at all.',
        None),
    'E_REBUILD_REPOSITORY': (
        'The repository could not say what HEAD records for ' + SUMS + '.',
        'Repair the Git object store (git fsck, or restore the refs) and resume: '
        'the publisher never publishes without knowing which pins HEAD records.',
        None),
    'E_REBUILD_EVIDENCE': (
        'The published checksum file is unusable and no usable copy exists.',
        'Write a set this tool can parse into ' + SUMS + ' and resume; '
        'git log --all -- ' + SUMS + ' names the copies Git still holds. An '
        'unusable working file is cleared by removing it when HEAD records no '
        'copy at all, and by replacing it when HEAD records an unusable one: '
        'there the pins outside the mount are unknowable, so removal cannot '
        'clear the cause.',
        None),
    'E_REBUILD_PIN': (
        'A published pin is not a readable regular file inside the repository.',
        'Restore the named path as a regular file, or stop pinning it, then '
        'resume the publisher.',
        None),
    'E_REBUILD_BUILD': (
        'A builder step failed, or a published index does not pass its own check.',
        'Run ' + ROUTER_COMMAND + ' --check to see whether the router is the '
        'failing step, then compare a fresh build with the published mount by '
        'running ' + DIAGNOSE_COMMAND + ': it runs ' + BUILDER + ' with every '
        'argument that builder requires, in a scratch directory outside the tree '
        'that this tool owns and removes, and answers byte-identical or MISMATCH '
        'with every path that differs. Set TMPDIR to a writable directory '
        'outside the repository for the diagnostic build. If the builder fails '
        'or leaves an incomplete tree, repair the builder or its inputs. If the '
        'comparison cannot read the trees, restore access to the build output '
        'and published mount, then rerun the diagnosis. '
        'Do not hand that builder --out ' + MOUNT + ' yourself: its '
        'comparison, temporary and old generations are siblings of --out, so it '
        'would create and remove names beside the published mount that no '
        'publication record names.',
        None),
    'E_REBUILD_PUBLISH': (
        'The mount swap, the checksum rename or a flush before them failed.',
        'Clear the obstruction at the named destination (an existing directory, a '
        'read-only mount, a busy filesystem, a parked generation that is not a '
        'directory inside the repository) and resume the publisher. Nothing is '
        'renamed until the bytes are durable. A checksum rename whose directory '
        'flush failed is the one state a refusal cannot roll back: the parked '
        'generation and the publication record are kept, and the resume command '
        'above confirms that flush and settles them.',
        None),
    'E_REBUILD_JOURNAL': (
        'The publication record, or the evidence it is judged against, cannot '
        'decide which generation this tree publishes.',
        'Inspect catalogue/' + JOURNAL_NAME + ' and the mount names it records '
        'under catalogue/, and check the recorded staged checksum under '
        'router/index/. Preserve the record and these entries while ownership is '
        'unresolved. If the staged checksum identity is missing or differs, '
        'identify the file and move it aside whole before resuming. '
        'A record this tool refuses '
        'is restored from the fields it writes (schema ' + JOURNAL_SCHEMA + ', one '
        'of the declared phases, the run identity and nonce it was opened with, '
        'and the staging, retired and staged-checksum names those two derive), or '
        'moved aside whole once every name it could own is accounted for. For an '
        'interrupted swap from a record without a nonce, stop concurrent publishers '
        'before moving entries. Verify that the parked generation is inside the '
        'repository, holds no links and matches the published mount checksums. Then '
        'move any unattested live generation aside, move the parked generation back to '
        + MOUNT + ', and move the journal aside whole before resuming. When the '
        'record is sound and the checksum directory flush fails, repair the '
        'filesystem backing router/index/ so it can flush the directory, then '
        'resume and let the publisher confirm the flush under the mutex. When '
        'the published checksum file is the unusable half, '
        'restore a set this tool can parse at ' + SUMS + ' and resume: that '
        'comparison keeps both generations and the record until it can name the '
        'generation the evidence attests.',
        None),
    'E_REBUILD_OUTPUT': (
        'The report sink refused the bytes this boundary wrote.',
        'Run the same command with a writable sink: the consumer closed the pipe '
        'or the filesystem behind it is full.',
        None),
}

ARMS = {
    'E_REBUILD_LOCK': {
        'blocked': (CAUSES['E_REBUILD_LOCK'][1], None, PUBLISH_COMMAND),
        'contended': ('Wait for the publisher to release its mutex, then retry diagnosis.',
                      RETRY_AFTER_PUBLISH_S, DIAGNOSE_COMMAND),
    },
    'E_REBUILD_PUBLISH': {
        'obstructed': (CAUSES['E_REBUILD_PUBLISH'][1], None, PUBLISH_COMMAND),
        'transient': ('Wait for the obstruction to clear, then retry publication.',
                      RETRY_AFTER_PUBLISH_S, PUBLISH_COMMAND),
        'unconfirmed': ('Restore directory flushes on the filesystem backing router/index/, '
                        'then resume publication to confirm which generation is durable.',
                        None, PUBLISH_COMMAND),
    },
    'E_REBUILD_JOURNAL': {
        'ownership': (CAUSES['E_REBUILD_JOURNAL'][1], None, PUBLISH_COMMAND),
        'mismatch': ('Leave the parked generation where it is, move the publication '
                     'record aside whole, and resume: the publisher never restores a '
                     'generation the record does not own or the published checksums do '
                     'not attest.', None, PUBLISH_COMMAND),
        'durability': ('Restore directory flushes on the filesystem backing router/index/, '
                       'then confirm the flush by resuming publication.',
                       None, PUBLISH_COMMAND),
        'attestation': ('Restore usable checksum evidence identifying the live or parked '
                        'generation, then resume publication.', None, PUBLISH_COMMAND),
    },
    'E_REBUILD_BUILD': {
        'publication': (CAUSES['E_REBUILD_BUILD'][1], None, PUBLISH_COMMAND),
        'publish_scratch': ('Set TMPDIR to a writable directory outside the repository.',
                            None, PUBLISH_COMMAND),
        'diagnose_scratch': ('Set TMPDIR to a writable directory outside the repository.',
                             None, DIAGNOSE_COMMAND),
        'diagnosis': ('Repair the builder or restore readable comparison inputs, '
                      'then retry diagnosis.', None, DIAGNOSE_COMMAND),
    },
}

# The run identity the router reports for this universe, asked for once so every
# refusal of this run names the same identity the router's own refusal does.
STATE = {'run_id': None}


class Refusal(SystemExit):
    """The boundary's own exit: the report is written, and the code is the class's.

    It carries an integer code, so the interpreter adds nothing at shutdown, and
    the human line stays readable for a caller that catches the boundary in
    process instead of reading the two lines it already wrote.
    """

    def __init__(self, cause, detail):
        super().__init__(EXIT_FAILURE)
        self.cause = cause
        self.detail = detail

    def __str__(self):
        return 'REBUILD_FAIL ' + self.detail


def fail(cause, detail, retry_after=None, *, state=None):
    """Stop with the human line and one typed refusal; a defect is not a traceback.

    The publisher is the follow-up the router's E_STALE_MOUNT class hands to the
    operator, so its own refusal keeps the same shape: the human line first, then
    one machine-readable line naming the cause, the wait a retry needs when the
    cause is transient, the explanation that reads the cause back, the run
    identity this publication runs under and the clipped detail. The report is
    written here, under the guard, rather than left to the interpreter's shutdown
    write: a consumer that closed the channel would otherwise take the class's
    exit code with it. Nothing here may escape as a raw traceback.
    """
    if cause in ARMS and state is None:
        state = next(iter(ARMS[cause]))
        if cause == 'E_REBUILD_PUBLISH' and retry_after is not None:
            state = 'transient'
    wait = ARMS[cause][state][1] if state is not None else CAUSES[cause][2]
    detail = re.sub(r"""(?<![\w./])/(?:[^\s'"]+)""", '<outside>', scrub(detail))
    detail = ''.join(char if char.isprintable() else ' ' for char in detail)
    _emit_report(('REBUILD_FAIL ' + detail, json.dumps({
        'schema': REFUSAL_SCHEMA,
        'reason': cause,
        'retry_after': wait,
        'next_command': EXPLAIN_COMMAND % cause,
        'run_id': STATE['run_id'],
        'detail': short(detail),
        'state': state,
    }, sort_keys=True)))
    raise Refusal(cause, detail) from None


def _emit_report(lines):
    """Write the two report lines; a dead sink must not take the exit code with it."""
    stream = sys.stderr
    if stream is None:
        _detach_stream('stderr')
        return
    try:
        for line in lines:
            stream.write(line + '\n')
        stream.flush()
    except (OSError, ValueError):
        _detach_stream('stderr')


def _detach_stream(name):
    """Replace one boundary stream with a sink, or drop it when none can be allocated.

    Bytes already buffered on a closed channel are retried by the interpreter's
    shutdown flush, where the failure escapes as exit 120 plus its own traceback
    instead of the refusal's code. Detaching the stream removes that retry. A
    None stream is what is left when the descriptor table is exhausted too; the
    interpreter skips a None stream at shutdown, so the exit code still stands.
    """
    try:
        setattr(sys, name, open(os.devnull, 'w'))
    except OSError:
        setattr(sys, name, None)


def scrub(value):
    """Name a path inside the repository, never the host the tree sits on."""
    text = str(value)
    for base in {str(ROOT), str(ROOT.resolve())}:
        text = text.replace(base + os.sep, '').replace(base, '.')
    return text


def explanation(cause):
    """Return the declared meaning, repair and resume command for one cause.

    The document is the follow-up a refusal emits, so it answers what the refusal
    could not: what the cause means, which path or step repairs it, and the
    command that republishes once it is repaired. It does not name the publisher
    as its own next_command: re-running a command whose cause is still present
    changes nothing, and a handoff that loops is not a handoff.
    """
    if cause not in CAUSES:
        fail('E_REBUILD_USAGE', 'unknown publisher reason %r' % str(cause)[:40])
    meaning, repair, wait = CAUSES[cause]
    return {
        'schema': REASON_SCHEMA,
        'reason': cause,
        'meaning': meaning,
        'repair': repair,
        'retry_after': wait,
        'run_id': STATE['run_id'],
        'next_command': None,
        'resume_command': PUBLISH_COMMAND,
        'states': {state: {'repair': repair, 'retry_after': retry,
                           'resume_command': resume}
                   for state, (repair, retry, resume) in ARMS.get(cause, {}).items()},
    }


def write_stdout(text):
    """Write the one line this boundary owns; a dead sink is a refusal, not a crash.

    A buffered write leaves its bytes to interpreter shutdown, where a closed
    pipe or a full filesystem escapes as exit 120 plus the interpreter's own
    stderr traceback and no refusal line at all. Flushing here turns that into a
    typed refusal; the stream is dropped first so nothing retries it, and a
    process that started without a stdout descriptor has no stream to flush,
    which is the same defect as a closed one.
    """
    stream = sys.stdout
    try:
        if stream is None:
            raise ValueError('stdout is absent')
        stream.write(text + '\n')
        stream.flush()
    except (OSError, ValueError):
        _detach_stream('stdout')
        fail('E_REBUILD_OUTPUT', 'stdout refused the bytes this boundary wrote')


def retry_after_for(exc):
    """Return the declared wait only for an errno a wait can clear.

    A rename refused because the destination is a directory, a mount is
    read-only or a name is not empty answers the same way after any wait, so
    those refusals carry a null retry. A busy device or an interrupted call is
    the one family a retry settles on its own.
    """
    return RETRY_AFTER_PUBLISH_S if getattr(exc, 'errno', None) in TRANSIENT_ERRNOS else None


def short(value):
    """Clip one untrusted name the way the router boundary reports it."""
    return ''.join(char if char.isprintable() else ' ' for char in str(value)[:160])


def safe_detail(exc):
    """Describe a failure without formatting its message or filename."""
    if isinstance(exc, OSError):
        return errno.errorcode.get(exc.errno, 'EIO')
    return type(exc).__name__


def canonical(rel):
    """Mirror router_index._check_canonical: the check refuses what this rejects."""
    return not (
        not rel or rel.startswith('/') or '\\' in rel or rel in ('.', '..')
        or rel.startswith('./') or rel.endswith('/')
        or any(ord(char) < 0x20 or ord(char) == 0x7f for char in rel)
        or any(part in ('', '.', '..') for part in rel.split('/'))
    )


def parse(text):
    """Return the entries a checksum text covers, or None when it does not parse.

    An entry name the router refuses makes the whole file untrusted, so the
    publisher never reads or republishes a path the published check rejects. A
    repeated name is refused for the same reason: the published check refuses a
    duplicate entry, so a file that carries one has already lost a line, and
    collapsing it into a set would publish the loss as a complete set.
    """
    entries = set()
    for line in text.split('\n'):
        if not line.strip():
            continue
        digest, separator, rel = line.partition('  ')
        if (not separator or not rel or len(digest) != 64
                or any(char not in '0123456789abcdef' for char in digest)
                or not canonical(rel)):
            return None
        if rel in entries:
            return None
        entries.add(rel)
    return entries or None


def read_bounded(path, limit):
    """Return at most `limit` bytes of one regular file, or None when unusable.

    The descriptor is checked after it is opened, so the bytes returned are the
    bytes that were verified: the name is resolved once, a symlink at it is
    refused instead of followed, and a file that keeps growing cannot be read
    past the cap its caller declared.
    """
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    try:
        handle = os.open(str(path), flags)
    except OSError:
        return None
    try:
        info = os.fstat(handle)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            return None
        chunks, total = [], 0
        while total <= limit:
            chunk = os.read(handle, min(65536, limit + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
        if total > limit:
            return None
        return b''.join(chunks)
    except OSError:
        return None
    finally:
        os.close(handle)


def read_checksums(path):
    """Return the text of one bounded regular file, or None when it is unusable."""
    data = read_bounded(path, MAX_CHECKSUM_BYTES)
    if data is None:
        return None
    try:
        return data.decode('utf-8')
    except ValueError:
        return None


def file_sha256(path):
    """Return the digest of one regular file, read through the descriptor checked.

    Published evidence is hashed in one pass and never held in memory, a symlink
    at the published name is refused instead of followed, and the open does not
    wait: a FIFO where a pin belongs is not evidence to block on, it is a defect
    to report.
    """
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    handle = os.open(str(path), flags)
    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            raise OSError(errno.EINVAL, 'not a regular file', str(path))
        digest = hashlib.sha256()
        for chunk in iter(lambda: os.read(handle, READ_CHUNK), b''):
            digest.update(chunk)
        return digest.hexdigest()
    finally:
        os.close(handle)


def bounded_child(argv, root, limit):
    """Run a child with fixed time and stdout budgets and no inherited stderr."""
    deadline = time.monotonic() + GIT_TIMEOUT_S
    with subprocess.Popen(argv, cwd=root, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                output = bytearray()
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise subprocess.TimeoutExpired(argv, GIT_TIMEOUT_S)
                    block = os.read(child.stdout.fileno(), min(READ_CHUNK, limit + 1 - len(output)))
                    if not block:
                        break
                    output.extend(block)
                    if len(output) > limit:
                        raise OSError(errno.EFBIG, 'child stdout exceeded its bound')
            status = child.wait(timeout=max(0, deadline - time.monotonic()))
            return status, output
        finally:
            if child.poll() is None:
                child.kill()


def git(root, *args):
    """Return one git answer as bytes, or None when git cannot give it."""
    try:
        limit = MAX_CHECKSUM_BYTES if args[0] == 'show' else MAX_CHILD_BYTES
        status, output = bounded_child(['git', '-C', str(root), *args], root, limit)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return output if status == 0 else None


def tracked(root):
    """Return the paths the git index records, or None when git cannot answer."""
    raw = git(root, 'ls-files', '-z', '--cached')
    if raw is None:
        return None
    return {chunk.decode('utf-8', 'surrogateescape') for chunk in raw.split(b'\0') if chunk}


def committed_checksums(root):
    """Return ('ok', text), ('absent', None) or ('error', None) for HEAD's copy.

    `git show` answers "HEAD carries no such path" and "this repository cannot
    answer" with the same status, so absence is proven by a second question the
    tree listing answers: it prints nothing and succeeds only when HEAD exists
    and does not carry the path. The size is asked for first, so an oversized
    recorded blob is refused before its bytes are captured.
    """
    size = git(root, 'cat-file', '-s', 'HEAD:' + SUMS)
    if size is not None:
        try:
            length = int(size.strip())
        except ValueError:
            return 'error', None
        if length > MAX_CHECKSUM_BYTES:
            return 'error', None
        raw = git(root, 'show', 'HEAD:' + SUMS)
        if raw is None or len(raw) > MAX_CHECKSUM_BYTES:
            return 'error', None
        try:
            return 'ok', raw.decode('utf-8')
        except ValueError:
            return 'error', None
    listing = git(root, 'ls-tree', '--name-only', 'HEAD', '--', SUMS)
    if listing is not None and not listing.strip():
        return 'absent', None
    return 'error', None


def carried(root, sums):
    """Entries the published file covers outside the mount this run replaces.

    The set this run must cover is rebuilt from the tree, never inherited: the
    file the caller is repairing may be absent, empty, unreadable or malformed,
    and a repair that trusts its contents cannot settle any of those states.
    Every pin either copy covers is carried, so a repair cannot drop evidence one
    of them still records; only a path the tree no longer tracks is dropped, and
    the caller reports each of those. A file that does not parse carries nothing
    rather than half of itself.
    """
    working = read_checksums(sums)
    entries = parse(working) if working is not None else None
    state, recorded_text = committed_checksums(root)
    if state == 'error':
        fail('E_REBUILD_REPOSITORY',
             'cannot tell whether HEAD records %s, so its pins cannot be carried; '
             'check the repository before rebuilding' % SUMS)
    recorded = parse(recorded_text) if recorded_text is not None else None
    if entries is None and recorded is None:
        if state == 'ok':
            fail('E_REBUILD_EVIDENCE',
                 '%s is not a usable checksum file and HEAD records no usable copy; '
                 'restore it before rebuilding' % SUMS)
        if sums.exists():
            fail('E_REBUILD_EVIDENCE',
                 '%s is not a usable checksum file and HEAD carries no copy; restore it '
                 'before rebuilding' % SUMS)
        return set()
    return (entries or set()) | (recorded or set())


def carried_digests(root, sums, *, report=True):
    """Rehash each surviving, non-generated pin through its validated path.

    The audit answers one question about the inputs: can this tree still resolve
    and read every path the published evidence records? A pin it cannot read is
    reported as that pin, whoever asks. `plan` calls it for the digests it
    publishes; `main` calls it before the first builder, so a broken pin refuses
    the run as that pin instead of surfacing behind a step that failed for
    another reason.
    """
    base = root.resolve()
    digests = {}
    manifest = None
    dropped = []
    for rel in sorted(carried(root, sums)):
        if rel == NODES or rel.startswith(MOUNT + '/'):
            continue
        path = root / rel
        try:
            inside = path.resolve().is_relative_to(base)
        except (OSError, RuntimeError):
            inside = False
        if not inside:
            fail('E_REBUILD_PIN',
                 'published evidence %s leaves the repository; restore it before rebuilding'
                 % short(rel))
        try:
            digest = file_sha256(path)
        except OSError:
            if manifest is None:
                manifest = tracked(root)
            if manifest is not None and rel not in manifest:
                dropped.append(rel)
                continue
            fail('E_REBUILD_PIN',
                 'published evidence %s is not a readable regular file; restore it before '
                 'rebuilding' % short(rel))
        digests[rel] = digest
    if dropped and report:
        print('REBUILD_NOTE dropped %d pin(s) the tree no longer tracks: %s'
              % (len(dropped), ', '.join(short(rel) for rel in sorted(dropped)[:3])),
              file=sys.stderr)
    return digests


def plan(root, built, sums):
    """Build the complete checksum set while the old mount is still published."""
    digests = {NODES: file_sha256(root / NODES)}
    shards = 0
    for path in sorted(built.rglob('*')):
        if not path.is_file():
            continue
        rel = (Path(MOUNT) / path.relative_to(built)).as_posix()
        if rel.startswith(MOUNT + '/docs/') and rel.endswith('.jsonl'):
            shards += 1
        digests[rel] = file_sha256(path)
    if not shards:
        fail('E_REBUILD_BUILD', 'the staged mount has no docs shard to publish')
    digests.update(carried_digests(root, sums))
    text = ''.join(digests[rel] + '  ' + rel + '\n' for rel in sorted(digests))
    size = len(text.encode('utf-8'))
    if size > MAX_CHECKSUM_BYTES:
        fail('E_REBUILD_PUBLISH',
             'the rebuilt checksum set is %d bytes, over the %d-byte bound this '
             'publisher reads back; raise that bound before rebuilding'
             % (size, MAX_CHECKSUM_BYTES))
    if parse(text) != set(digests):
        fail('E_REBUILD_PUBLISH', 'the rebuilt checksum set does not parse back to itself')
    return text


def published_path(root, rel):
    """Return one destination inside the repository, or refuse to publish it.

    The whole destination is resolved, not only its parent: a symlink at the
    published name that points out of the tree is refused before anything is
    staged. A link loop is the same refusal (Path.resolve reports it as a
    RuntimeError), so no loop reaches the interpreter as a traceback.
    """
    path = root / rel
    try:
        inside = path.resolve().is_relative_to(root.resolve())
    except (OSError, RuntimeError):
        inside = False
    if not inside:
        fail('E_REBUILD_DESTINATION', '%s resolves outside the repository; refusing to '
             'publish' % rel)
    return path


@contextmanager
def publication_lock(root, blocking=True):
    """Hold the mutex one publisher takes on the index directory.

    The directory is the lock because a publisher never renames it away: a lock
    file would outlive the generation it guarded, and a lock on the published
    mount would move with the tree it protects. The kernel releases it with the
    descriptor, so an interrupted run leaves no stale lock behind. A filesystem
    without advisory locks cannot serialize two publishers at all, so it is
    refused instead of raced. The mutex covers this publisher's own builders and
    publication; a second operator who runs route_docs.py or router_index.py by
    hand does not take it, and that remains outside this guard.
    """
    holder = root / LOCK_DIR
    try:
        holder.mkdir(parents=True, exist_ok=True)
        handle = os.open(str(holder), os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    except OSError as exc:
        fail('E_REBUILD_LOCK', 'cannot take the mutex on %s: %s'
             % (LOCK_DIR, safe_detail(exc)))
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except OSError as exc:
            if not blocking and exc.errno in (errno.EACCES, errno.EAGAIN):
                raise BlockingIOError(exc.errno, 'publication is already running') from None
            fail('E_REBUILD_LOCK', 'cannot serialize publication on %s: %s'
                 % (LOCK_DIR, safe_detail(exc)))
        yield
    finally:
        os.close(handle)


def published_mode(path):
    """Return the mode the staged checksum file takes before it is renamed in.

    A readable regular file keeps its mode, so publishing does not narrow an
    artifact every user could read before. Anything else — absent, a link, a
    directory, a file this process cannot read — is staged with an ordinary
    readable mode instead: a mode the check cannot read is not a mode to publish,
    because the publisher runs that check last, and a repair that hands on an
    unreadable replacement ends exactly where it started.
    """
    try:
        info = os.lstat(path)
    except OSError:
        return SUMS_MODE
    if not stat.S_ISREG(info.st_mode):
        return SUMS_MODE
    # The permission bits only: a setuid or sticky bit on a published artifact
    # is not a mode to hand on to the inode that replaces it.
    mode = stat.S_IMODE(info.st_mode) & 0o777
    if not mode & 0o444 or read_checksums(path) is None:
        return SUMS_MODE
    return mode


def staged_identity(info):
    """Identify a staged inode and its last metadata change."""
    return [info.st_dev, info.st_ino, info.st_ctime_ns]


def mount_identity(path):
    """Identify a mount entry without following it across a rename."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return [info.st_dev, info.st_ino, stat.S_IFMT(info.st_mode)]


def rename_noreplace(source, target):
    """Move a mount within its parent without overwriting an existing entry."""
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, 'renameat2', None)
    if rename is None:
        raise OSError(errno.ENOSYS, 'atomic no-replace rename unavailable')
    rename.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                       ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    parent = os.open(source.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if rename(parent, os.fsencode(source.name), parent, os.fsencode(target.name), 1):
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error))
    finally:
        os.close(parent)


def stage_checksums(path, text, record):
    """Write the new set at the recorded name beside the published one, and flush it.

    Record the identity from the exclusively opened descriptor after the final
    write and mode change. The caller flushes that evidence into the journal
    before swapping the mount. A collision leaves the checksum entry and the
    initial record available for inspection.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.parent / record['staged_checksums']
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    try:
        handle = os.open(str(staged), flags, 0o600)
    except FileExistsError:
        fail('E_REBUILD_JOURNAL', 'the staged checksum entry appeared after the '
             'transaction was opened; its ownership is unresolved')
    except OSError as exc:
        fail('E_REBUILD_PUBLISH', 'cannot stage the checksum set beside %s: %s'
             % (SUMS, safe_detail(exc)), retry_after=retry_after_for(exc))
    try:
        os.fchmod(handle, published_mode(path))
        with os.fdopen(handle, 'wb', closefd=False) as stream:
            stream.write(text.encode('utf-8'))
            stream.flush()
            os.fsync(handle)
        sync_directory(path.parent, required=True)
        return dict(record, staged_identity=staged_identity(os.fstat(handle)))
    except BaseException:
        cleanup_staged(path, dict(record, staged_identity=staged_identity(os.fstat(handle))))
        raise
    finally:
        os.close(handle)


def verify_staged(staged, text):
    """Prove the staged checksum file reads back as the set it carries.

    The publication renames this inode over the published evidence, so it is
    checked while the mount is still the one the run started with: a staged file
    this process cannot read would publish evidence the check this run ends on
    cannot read either, leaving the tree contradicted by its own gate. The mode is
    judged beside the bytes because a privileged writer reads a file no other
    reader can, and the replacement is published for them, not for this process.
    """
    if not stat.S_IMODE(os.stat(staged).st_mode) & 0o444:
        fail('E_REBUILD_PUBLISH',
             'the staged checksum file is not readable, so publishing it would '
             'publish evidence the check cannot read back')
    if read_checksums(staged) != text:
        fail('E_REBUILD_PUBLISH',
             'the staged checksum file does not read back as the set it carries')


def router_identity(root):
    """Return the run identity the router reports for this universe, or None.

    The identity is the router's own answer, asked for once instead of re-derived
    here: a second derivation would be a second policy that could disagree with
    the identity the router's refusals carry. A router that cannot answer leaves
    the identity absent rather than guessed.
    """
    try:
        status, output = bounded_child(
            [sys.executable, '-B', 'tools/router_index.py', '--identity'],
            root, MAX_IDENTITY_BYTES)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if status != 0:
        return None
    try:
        payload = json.loads(output.decode('utf-8'))
    except (ValueError, RecursionError):
        return None
    if not isinstance(payload, dict) or payload.get('schema') != IDENTITY_SCHEMA:
        return None
    run = payload.get('run_id')
    if not isinstance(run, str) or len(run) != 16:
        return None
    return run if all(char in '0123456789abcdef' for char in run) else None


def sync_directory(path, required=False):
    """Flush one directory entry change, refusing when the caller publishes it.

    A directory whose entries this run attests must report the flush, so the
    failure reaches the caller that can refuse the publication. The calls that
    only tidy a name no checksum covers pass required=False: their bytes are not
    claimed by published evidence, so a filesystem that will not flush the entry
    has nothing to contradict.
    """
    try:
        handle = os.open(str(path), os.O_RDONLY)
    except OSError:
        if required:
            raise
        return
    try:
        os.fsync(handle)
    except OSError:
        if required:
            raise
    finally:
        os.close(handle)


def _raise_walk_error(error):
    """Propagate a directory the flush could not list instead of skipping it."""
    raise error


def sync_tree(root):
    """Flush a copied tree before the names that publish it are swapped.

    The checksum file this run publishes attests these bytes, so the bytes have
    to be durable first: a power loss after the rename would otherwise leave
    evidence claiming content the mount does not carry. A file or directory the
    flush cannot reach is therefore a publication refusal, never a skipped
    entry — skipping one would attest bytes this process never proved reached
    the disk. A link in the staged tree is refused for the same reason: its
    bytes belong to a target outside the tree this run attests.
    """
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    for base, dirs, files in os.walk(root, onerror=_raise_walk_error):
        for name in dirs:
            entry = os.path.join(base, name)
            if os.path.islink(entry):
                raise OSError(errno.ELOOP, 'the staged mount holds a link', entry)
        for name in files:
            handle = os.open(os.path.join(base, name), flags)
            try:
                os.fsync(handle)
            finally:
                os.close(handle)
    for base, _dirs, _files in os.walk(root, topdown=False,
                                       onerror=_raise_walk_error):
        sync_directory(base, required=True)


def discard(path):
    """Remove one name a publication record owns, whatever shape was left there."""
    try:
        if path.is_symlink() or not path.is_dir():
            path.unlink(missing_ok=True)
        else:
            shutil.rmtree(path)
    except FileNotFoundError:
        pass


def retire(path):
    """Drop a superseded generation, leaving it parked when the tree refuses.

    The replacement is published by the time this runs, so a generation that
    cannot be removed is a leftover to report, not a reason to refuse a
    publication whose evidence and mount already agree.
    """
    try:
        discard(path)
    except OSError as exc:
        print('REBUILD_WARN retired mount left at %s: %s'
              % (short(path.name), safe_detail(exc)), file=sys.stderr)


def transaction_names(identity, nonce=None):
    """Return the two mount names one run owns, tagged with identity and run.

    The identity alone is the routed universe, which is stable across runs: a
    tag made of it belongs to every run of this tree rather than to one, so the
    next run would claim the very names a previous run left parked and rename or
    delete a tree it just reported as preserved. The nonce `open_transaction`
    adds makes the tag a run's own while both names stay derivable from the
    record, which is what recovery reads.
    """
    base = identity or 'noid'
    tag = base if not nonce else base + '.' + nonce
    return {'tag': tag, 'staging': STAGING_PREFIX + tag,
            'retired': RETIRED_PREFIX + tag}


def claim_names(target, names):
    """Check that the planned names are vacant before writing the first record.

    The mount names live beside the mount, and the staged checksum name lives
    beside the published checksum file. This check is preliminary for the
    checksum entry, which still has to be created exclusively.
    """
    dirs = {'staging': target.parent, 'retired': target.parent,
            'staged_checksums': target.parent.parent / Path(SUMS).parent}
    for key in ('staging', 'retired', 'staged_checksums'):
        if key in names and os.path.lexists(str(dirs[key] / names[key])):
            fail('E_REBUILD_PUBLISH', 'the transaction name %s already exists and this '
                 'run did not create it; move it aside before rebuilding'
                 % short(names[key]))


def journal_path(target):
    """Return the ownership record that belongs to one mount."""
    return target.parent / JOURNAL_NAME


def write_journal(target, record):
    """Replace the ownership record with one fsynced rename, under the mutex.

    The record is the only proof that a parked or staged name is this module's
    work, so it is flushed before the run names anything: a kill can then leave
    a moved generation, never an unaccounted one.
    """
    path = journal_path(target)
    text = (json.dumps(record, sort_keys=True) + '\n').encode('utf-8')
    if len(text) > MAX_JOURNAL_BYTES:
        fail('E_REBUILD_PUBLISH', 'the transaction record exceeds its %d-byte bound'
             % MAX_JOURNAL_BYTES)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(prefix='.' + path.name + '.', suffix='.tmp',
                                    dir=str(path.parent))
    staged = Path(name)
    try:
        with os.fdopen(handle, 'wb') as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(staged, path)
    except OSError:
        # The errno is the class here, not a boundary verdict: a caller that has
        # already moved a generation settles it first, so the report it puts last
        # is still the refusal this run ends on.
        staged.unlink(missing_ok=True)
        raise
    sync_directory(path.parent, required=True)


def load_journal(target):
    """Return the record that owns this mount's parked names, or None.

    An absent record means no run of this module owns anything here, so the names
    beside the mount belong to somebody else and stay where they are. A record
    this module cannot read or verify is not an absent one: the names it may own
    cannot be treated as free, so the run stops instead of deleting a generation
    whose ownership it cannot read.

    Every ownership-bearing field is judged against the way this module writes
    it, rather than accepted because it looks like a name. The tag is the run
    identity with the recorded nonce appended, both mount names follow from that
    tag, and the staged checksum name is that tag between a leading dot and a
    trailing `.tmp`, with the eight hexadecimal characters `open_transaction`
    draws in the middle. A record with no `nonce` is the earlier shape this
    module wrote before the per-run tag: its tag is the identity alone, and its
    staged name is judged by the same eight-hexadecimal rule. A record whose
    fields no run of this module could have written is refused, because cleanup
    acts on exactly the names it reads here.
    """
    path = journal_path(target)
    if not os.path.lexists(str(path)):
        return None
    data = read_bounded(path, MAX_JOURNAL_BYTES)
    record = None
    if data is not None:
        try:
            record = json.loads(data.decode('utf-8'))
        except (ValueError, RecursionError):
            # A bounded record can still exhaust the decoder's nesting, and that
            # is the same answer as a record that does not parse: unverifiable.
            record = None
    if not isinstance(record, dict) or record.get('schema') != JOURNAL_SCHEMA:
        fail('E_REBUILD_JOURNAL', 'the publication record %s is unreadable; inspect it '
             'before rebuilding' % JOURNAL_NAME)
    if record.get('phase') not in PHASES or record.get('mount') != MOUNT:
        fail('E_REBUILD_JOURNAL', 'the publication record %s names no state this '
             'publisher owns; inspect it before rebuilding' % JOURNAL_NAME)
    run = record.get('run_id')
    if 'run_id' not in record or (run is not None and not (
            isinstance(run, str) and len(run) == 16
            and all(char in '0123456789abcdef' for char in run))):
        fail('E_REBUILD_JOURNAL', 'the publication record %s names no run identity '
             'this publisher writes; inspect it before rebuilding' % JOURNAL_NAME)
    nonce = record.get('nonce')
    if 'nonce' in record and not (
            isinstance(nonce, str) and len(nonce) == 8
            and all(char in '0123456789abcdef' for char in nonce)):
        fail('E_REBUILD_JOURNAL', 'the publication record %s names no run tag this '
             'publisher writes; inspect it before rebuilding' % JOURNAL_NAME)
    names = transaction_names(run, nonce)
    for key in ('tag', 'staging', 'retired'):
        if record.get(key) != names[key]:
            fail('E_REBUILD_JOURNAL', 'the publication record %s does not name this '
                 "run's %s; inspect it before rebuilding" % (JOURNAL_NAME, key))
    staged = record.get('staged_checksums')
    prefix = '.' + Path(SUMS).name + '.' + names['tag'] + '.'
    body = staged[len(prefix):-len('.tmp')] if (
        isinstance(staged, str) and staged.startswith(prefix)
        and staged.endswith('.tmp')) else None
    if body is None or '/' in staged or len(body) != 8 \
            or any(char not in '0123456789abcdef' for char in body):
        fail('E_REBUILD_JOURNAL', 'the publication record %s does not name a staged '
             'checksum file this run could have written; inspect it before rebuilding'
             % JOURNAL_NAME)
    for key in ('staged_identity', 'staging_identity', 'retired_identity'):
        if key not in record:
            continue
        witness = record[key]
        if (nonce is None or not isinstance(witness, list) or len(witness) != 3
                or any(type(value) is not int or value < 0 for value in witness)
                or (key == 'staging_identity' and witness[2] != stat.S_IFDIR)
                or (key == 'retired_identity' and witness[2] not in
                    (stat.S_IFDIR, stat.S_IFLNK))):
            fail('E_REBUILD_JOURNAL', 'the publication record %s has an invalid '
                 '%s; inspect it before rebuilding' % (JOURNAL_NAME, key))
    return record


def open_transaction(target, identity):
    """Flush the planned transaction before creating its staged checksum file.

    The per-run nonce distinguishes the planned names from prior runs. This
    initial record carries a checksum name but no proof that the run acquired
    its entry.
    """
    nonce = os.urandom(4).hex()
    names = transaction_names(identity, nonce)
    names['staged_checksums'] = '.%s.%s.%s.tmp' % (
        Path(SUMS).name, names['tag'], os.urandom(4).hex())
    claim_names(target, names)
    record = {'schema': JOURNAL_SCHEMA, 'phase': 'open', 'mount': MOUNT,
              'run_id': identity, 'nonce': nonce,
              'staged_checksums': names['staged_checksums'],
              'tag': names['tag'], 'staging': names['staging'],
              'retired': names['retired']}
    write_journal(target, record)
    return record


def advance_transaction(target, record, phase):
    """Record the phase this run reached, flushed, before the next move."""
    record = dict(record, phase=phase)
    write_journal(target, record)
    return record


def close_transaction(target):
    """Drop the record once its names are settled and nothing is parked."""
    path = journal_path(target)
    try:
        path.unlink()
    except FileNotFoundError:
        return
    sync_directory(path.parent, required=True)


def note_unowned(target):
    """Report a parked or staged name no record owns instead of removing it.

    A name beside the mount is this module's only when a record says so. Anything
    else may be a generation an operator parked by hand or a tree an older
    publisher left behind, so it is named and kept.
    """
    for prefix in (STAGING_PREFIX, RETIRED_PREFIX):
        for leftover in sorted(target.parent.glob(prefix + '*')):
            print('REBUILD_NOTE preserved %s, which no publication record names'
                  % short(leftover.name), file=sys.stderr)


def owned_staged_checksums(path, record, *, required=False):
    """Return the staged entry only when its journaled identity matches.

    A legacy or initial record can be resumed with a vacant checksum name.
    If it names an existing entry without a matching identity, keep the entry
    and refuse the recovery before touching either generation.
    """
    staged = path.parent / record['staged_checksums']
    try:
        info = staged.lstat()
    except FileNotFoundError:
        if required:
            fail('E_REBUILD_JOURNAL', 'the owned staged checksum entry is missing '
                 'before publication')
        return None
    except OSError:
        fail('E_REBUILD_JOURNAL', 'the staged checksum entry cannot be inspected; '
             'its ownership is unresolved')
    if not stat.S_ISREG(info.st_mode) or staged_identity(info) != record.get('staged_identity'):
        fail('E_REBUILD_JOURNAL', 'the staged checksum entry has no matching ownership '
             'proof; the entry and the publication record are preserved')
    return staged


def cleanup_staged(path, record):
    """Remove and flush the verified staged checksum entry under the mutex."""
    staged = owned_staged_checksums(path, record)
    if staged is not None:
        try:
            staged.unlink(missing_ok=True)
            sync_directory(path.parent, required=True)
        except OSError:
            fail('E_REBUILD_JOURNAL', 'the staged checksum entry could not be removed '
                 'durably from router/index/; the publication record is preserved')


def recorded_digests(text):
    """Return {rel: digest} for one checksum text, or None when it does not parse."""
    if parse(text) is None:
        return None
    return {line.partition('  ')[2]: line.partition('  ')[0]
            for line in text.split('\n') if line.strip()}


def confined(root, path):
    """Return whether one parked name is a directory inside the repository.

    The name is judged by what it resolves to, the way `published_path` judges a
    destination, because the publisher parks the live mount with one rename: a
    live mount that is a link inside this tree is therefore parked as a link
    inside this tree, and refusing that shape would make a kill inside the swap
    window unrecoverable for a destination `published_path` accepts. A link that
    leaves the repository, a dangling one and a name that resolves to the
    repository itself are still refused.
    """
    base = root.resolve()
    try:
        if not stat.S_ISDIR(os.stat(path).st_mode):
            return False
        target = path.resolve()
        return target != base and target.is_relative_to(base)
    except (OSError, RuntimeError):
        return False


def held_link(path):
    """Return the first link one parked tree holds, or None when it holds none.

    Recovery renames the parked generation into the published position, so a
    link inside it would serve bytes from outside the tree the replacement
    evidence attests: the shape `sync_tree` already refuses on the publish arm.
    The walk does not follow a link it meets, so what it reports is a name a
    reader of the restored mount would follow.
    """
    for base, dirs, files in os.walk(path, onerror=_raise_walk_error):
        for name in sorted(dirs) + sorted(files):
            entry = os.path.join(base, name)
            if os.path.islink(entry):
                return entry
    return None


def attested(root, path, sums_rel=SUMS):
    """Return whether the published evidence covers one generation exactly.

    The question is byte-level rather than temporal: a generation is the one the
    tree publishes only when every mount entry the checksum file records hashes
    to the bytes under the judged name and no file of that generation is missing
    from it. The comparison is relative to the judged directory, so the same
    question is asked of the live mount and of a parked generation.

    Three answers, not two. True and False are verdicts the evidence itself
    reached, and False is the only state a caller may act on by discarding a
    generation. Evidence that cannot answer at all — absent, unreadable,
    malformed, oversized, or a set naming no mount entry — returns None, because
    a caller that read that as a mismatch would discard the very generation a
    later run still needs. An entry that is gone disproves the tree, and that is
    the only failure read as a verdict; a read refused for any other reason
    raises, so the caller refuses and leaves both generations alone.
    """
    text = read_checksums(root / sums_rel)
    digests = recorded_digests(text) if text is not None else None
    if not digests:
        return None
    cover = {rel[len(MOUNT) + 1:]: digest for rel, digest in digests.items()
             if rel.startswith(MOUNT + '/')}
    if not cover:
        return None
    actual = set()
    for base, _dirs, files in os.walk(path, onerror=_raise_walk_error):
        for name in files:
            entry = Path(base) / name
            if entry.is_symlink():
                continue
            actual.add(entry.relative_to(path).as_posix())
    if not actual or set(cover) != actual:
        return False
    for rel in sorted(cover):
        try:
            digest = file_sha256(path / rel)
        except OSError as exc:
            if exc.errno in (errno.ENOENT, errno.ENOTDIR):
                return False
            raise
        if digest != cover[rel]:
            return False
    return True


def live_verdict(root, target):
    """Return the live mount's verdict, refusing when the evidence cannot answer.

    `attested` answers three ways and only a verdict may be acted on, so the two
    non-verdicts are refused here, once, wherever the live mount is judged: a
    mount this process cannot read is an obstruction rather than a disproved
    generation, and evidence that cannot say which tree is published keeps both
    generations and the record. One physical condition therefore carries one
    class, whether the caller reached it before or after judging ownership.
    """
    try:
        verdict = attested(root, target)
    except OSError as exc:
        fail('E_REBUILD_PUBLISH', 'the live mount cannot be read to attest it: %s; the '
             'live and parked generations are left as they are' % safe_detail(exc))
    if verdict is None:
        fail('E_REBUILD_JOURNAL', 'the published checksum file cannot say which '
             'generation this tree publishes; both generations and the publication '
             'record are left where they are', state='attestation')
    return verdict


def settle_mount(target, record):
    """Bring the mount back to the generation the published evidence attests.

    Recovery and rollback ask the same question of the same names: does the live
    name carry the bytes `router/index/SHA256SUMS` attests? If it does, the parked
    generation is superseded and only it is removed. If it does not, the parked
    generation has to be the one the evidence still names before the live tree is
    dropped: restoring a generation the evidence does not attest would replace
    one unattested tree with another, so both are kept and the run refuses
    instead. The record must prove ownership of each entry, and a parked name
    that does not resolve to a directory inside the repository, or a parked tree
    that holds a link, is neither followed nor renamed into the published
    position. Evidence that cannot answer keeps both names and the record; a live
    mount that cannot be read is the same refusal. A parked name the record does
    not own — no witness, or a witness naming a different entry — is preserved
    only when the live mount already carries the published bytes, and its refusal
    names the repair for the shape it saw instead of the restore recipe of a
    nonce-free interrupted swap.

    A recorded `renamed` phase means the checksum rename may be visible and its
    directory flush was never confirmed, so the entry that decides all of this
    could still be taken back by a crash. The flush is repeated here, under the
    mutex, before any generation is discarded: once it succeeds the attestation
    below is a durable fact rather than one a crash can contradict.
    """
    root = target.parent.parent
    staging = target.parent / record['staging']
    found = mount_identity(staging)
    if found is not None:
        if found == record.get('staging_identity'):
            discard(staging)
        else:
            print('REBUILD_NOTE preserved %s without matching ownership evidence'
                  % short(staging.name), file=sys.stderr)
    if record.get('phase') == 'renamed':
        try:
            sync_directory(root / Path(SUMS).parent, required=True)
        except OSError as exc:
            fail('E_REBUILD_JOURNAL', 'the published checksum file cannot be flushed, so '
                 'this tree cannot say which generation it publishes: %s; both generations '
                 'and the publication record are left where they are'
                 % safe_detail(exc), state='durability')
    retired = target.parent / record['retired']
    found = mount_identity(retired)
    if found is None:
        return None
    if not confined(root, retired):
        fail('E_REBUILD_PUBLISH', 'the parked generation %s does not resolve to a '
             'directory inside the repository; repair it before rebuilding'
             % short(retired.name))
    witness = record.get('retired_identity')
    live_exists = os.path.lexists(target)
    # The live mount is judged before any ownership decision: no parked name is
    # preserved on evidence that cannot say which tree is published, and a mount
    # this process cannot read is the same obstruction here as below.
    live = live_verdict(root, target) if live_exists else None
    # The record may not own the parked name: it can carry no witness, or name an
    # entry this one is not. Neither shape is renamed into the published position,
    # and a name this run cannot account for is left alone only when the published
    # bytes are already in place.
    if witness is None and live:
        return 'preserved %s without matching ownership evidence' % short(retired.name)
    if found != witness:
        held = 'both generations' if live_exists else 'the parked generation'
        if witness is not None:
            fail('E_REBUILD_JOURNAL', 'the parked generation does not match the identity '
                 'the publication record owns; %s and the record are preserved' % held,
                 state='mismatch')
        try:
            parked_verdict = attested(root, retired)
        except OSError as exc:
            fail('E_REBUILD_PUBLISH', 'the parked generation %s cannot be read to attest '
                 'it: %s; it is left in place' % (short(retired.name), safe_detail(exc)))
        if parked_verdict is None:
            fail('E_REBUILD_JOURNAL', 'the published checksum file cannot say which '
                 'generation this tree publishes; %s and the publication record are left '
                 'where they are' % held, state='attestation')
        if not parked_verdict:
            fail('E_REBUILD_JOURNAL', 'the parked generation does not match the published '
                 'checksums, so restoring it would publish bytes the evidence does not '
                 'attest; it stays where it is with the publication record',
                 state='mismatch')
        fail('E_REBUILD_JOURNAL', 'the parked generation has no matching ownership '
             'evidence; %s and the publication record are preserved' % held,
             state='ownership')
    try:
        link = held_link(retired)
    except OSError as exc:
        fail('E_REBUILD_PUBLISH', 'the parked generation %s cannot be read: %s; it is left '
             'in place' % (short(retired.name), safe_detail(exc)))
    if link is not None:
        fail('E_REBUILD_PUBLISH', 'the parked generation %s holds a link at %s, so restoring '
             'it would publish bytes this run cannot attest; clear it before rebuilding'
             % (short(retired.name), short(os.path.relpath(link, root))))
    if live:
        if mount_identity(retired) != found:
            fail('E_REBUILD_JOURNAL', 'the parked entry changed during attestation')
        retire(retired)
        sync_directory(target.parent, required=True)
        return 'dropped the parked generation the published evidence no longer needs'
    try:
        parked = attested(root, retired)
    except OSError as exc:
        fail('E_REBUILD_PUBLISH', 'the parked generation %s cannot be read to attest it: '
             '%s; it is left in place' % (short(retired.name), safe_detail(exc)))
    if not parked:
        fail('E_REBUILD_JOURNAL', 'neither the live mount nor the parked generation %s is '
             'the one the published checksum file attests, so restoring it would replace '
             'one unattested generation with another; both are kept and the publication '
             'record with them' % short(retired.name), state='attestation')
    if mount_identity(retired) != found:
        fail('E_REBUILD_JOURNAL', 'the parked entry changed during attestation')
    if live_exists:
        if mount_identity(target) != record.get('staging_identity'):
            fail('E_REBUILD_JOURNAL', 'the live entry has no matching ownership evidence; '
                 'both generations and the record are preserved')
        discard(target)
    rename_noreplace(retired, target)
    sync_directory(target.parent, required=True)
    return 'restored the previous mount after an interrupted swap'


class Unconfirmed(OSError):
    """A rename that became visible while its directory flush failed.

    The entry exists, but nothing proves it survives a crash, so the generation
    it names is not yet the one this tree publishes. The caller keeps the parked
    generation and the record instead of settling them on an unconfirmed entry.
    """


def publish_checksums(staged, path):
    """Replace the published set with one atomic rename, then flush the entry.

    The rename and the flush are one step because the caller has to distinguish
    them: a rename that failed moved nothing, while a rename whose directory
    flush failed is visible and reversible by a crash. The first is the caller's
    to roll back; the second is the state `Unconfirmed` names, which the caller
    retains until a later locked run confirms the flush.
    """
    os.replace(staged, path)
    try:
        sync_directory(path.parent, required=True)
    except OSError as exc:
        raise Unconfirmed(exc.errno or errno.EIO, safe_detail(exc),
                          str(path)) from None


def publish_mount(built, target, record=None):
    """Swap the staged mount in without ever deleting the live tree first.

    The live mount moves aside in one rename and the replacement moves in with
    the next, so a reader never sees a half-copied tree and a failed publish
    restores the previous mount. The names come from the record, so a run touches
    only a name it owns, and the caller holds the mutex across the window. The
    copied bytes are flushed before either rename: the checksum file this run
    publishes attests them, and an attestation may not precede the bytes it
    attests, so a file or directory the flush cannot reach refuses the run while
    the published evidence and the live mount still agree. The parked generation
    stays until the replacement evidence is published.
    """
    journaled = record is not None
    if not journaled:
        record = transaction_names(STATE['run_id'])
    staging = target.parent / record['staging']
    retired = target.parent / record['retired']
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        staging.mkdir()
    except FileExistsError:
        fail('E_REBUILD_PUBLISH', 'the staging name already exists and this run '
             'did not create it; move it aside before rebuilding')
    handle = os.open(staging, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    staging_id = None
    try:
        info = os.fstat(handle)
        staging_id = [info.st_dev, info.st_ino, stat.S_IFDIR]
        record['staging_identity'] = staging_id
        if journaled:
            write_journal(target, record)
        opened = Path('/proc/self/fd') / str(handle)
        shutil.copytree(built, opened, symlinks=True, dirs_exist_ok=True)
        try:
            sync_tree(opened)
        except OSError as exc:
            fail('E_REBUILD_PUBLISH', 'the staged mount could not be flushed: %s'
                 % (safe_detail(exc)), retry_after=retry_after_for(exc))
        if mount_identity(staging) != staging_id:
            fail('E_REBUILD_PUBLISH', 'the staging name changed before the swap')
        previous = mount_identity(target)
        if previous is not None:
            if previous[2] not in (stat.S_IFDIR, stat.S_IFLNK):
                fail('E_REBUILD_PUBLISH', 'the live mount is not a directory or link')
            record['retired_identity'] = previous
            if journaled:
                write_journal(target, record)
            rename_noreplace(target, retired)
        try:
            rename_noreplace(staging, target)
            staging = None
        except OSError:
            if previous is not None and mount_identity(retired) == previous:
                rename_noreplace(retired, target)
            raise
        sync_directory(target.parent, required=True)
        return retired if previous is not None else None
    finally:
        try:
            if staging is not None and staging_id is not None and mount_identity(staging) == staging_id:
                discard(staging)
        finally:
            os.close(handle)


class ComparisonUnavailable(ValueError):
    """The available evidence cannot establish a comparison verdict."""


def comparison(built, published):
    """Compare a completed build with the published tree by content and link text."""
    def state(path, info):
        if stat.S_ISLNK(info.st_mode):
            return ('link', os.readlink(path))
        if stat.S_ISREG(info.st_mode):
            return ('file', file_sha256(path))
        return ('special', stat.S_IFMT(info.st_mode))

    def tree(base):
        try:
            info = base.lstat()
        except FileNotFoundError:
            return False, {}
        if not stat.S_ISDIR(info.st_mode):
            return False, {'.': state(base, info)}
        found = {}
        for root, dirs, files in os.walk(base, onerror=_raise_walk_error):
            for name in list(dirs):
                path = Path(root) / name
                info = path.lstat()
                if not stat.S_ISDIR(info.st_mode):
                    found[path.relative_to(base).as_posix()] = state(path, info)
                    dirs.remove(name)
            for name in files:
                path = Path(root) / name
                found[path.relative_to(base).as_posix()] = state(path, path.lstat())
        return True, found

    built_dir, left = tree(built)
    if not built_dir or not any(entry[0] == 'file' for entry in left.values()):
        raise ComparisonUnavailable('the builder did not produce a populated build tree')
    _, right = tree(published)
    differences = []
    for rel in sorted(set(left) | set(right)):
        if left.get(rel) != right.get(rel):
            differences.append(rel)
        elif left[rel][0] == 'special':
            raise ComparisonUnavailable('matching special entries have no comparable bytes')
    return differences


def build_scratch(root, prefix, state):
    """Create builder scratch under a resolved parent outside the checkout."""
    try:
        return external_scratch(root, prefix=prefix)
    except (OSError, ValueError, RuntimeError):
        fail('E_REBUILD_BUILD', 'set TMPDIR to a writable directory outside the repository',
             state=state)


def diagnose(root):
    """Compare one fresh build in external scratch with the published mount."""
    mount = published_path(root, MOUNT)
    try:
        with build_scratch(root, 'vp-diagnose-', 'diagnose_scratch') as directory:
            built = Path(directory) / 'index'
            try:
                proc = subprocess.run([sys.executable, '-B', BUILDER, *BUILDER_ARGS,
                                       '--out', str(built)], cwd=str(root),
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      timeout=GIT_TIMEOUT_S, check=False)
            except subprocess.TimeoutExpired:
                fail('E_REBUILD_BUILD', 'the diagnosis builder timed out', state='diagnosis')
            except OSError:
                fail('E_REBUILD_BUILD', 'the diagnosis builder could not be started',
                     state='diagnosis')
            if proc.returncode:
                fail('E_REBUILD_BUILD', 'the diagnosis builder exited with status %d'
                     % proc.returncode, state='diagnosis')
            try:
                differences = comparison(built, mount)
            except ComparisonUnavailable as exc:
                fail('E_REBUILD_BUILD', 'the comparison is unavailable: %s' % exc,
                     state='diagnosis')
            except OSError:
                fail('E_REBUILD_BUILD', 'the comparison could not read the build or '
                     'published mount', state='diagnosis')
    except OSError:
        fail('E_REBUILD_BUILD', 'the diagnostic scratch directory could not be cleaned',
             state='diagnosis')
    return {'verdict': 'byte-identical' if not differences else 'MISMATCH',
            'differences': differences,
            'detail': 'fresh build against %s' % MOUNT}


def main(argv=None):
    """Publish one generation, or answer one declared cause without writing."""
    # The identity is asked for before the arguments are read, so every refusal
    # of this run — the usage class included — names the run the router does.
    STATE['run_id'] = router_identity(ROOT)
    args = list(sys.argv[1:] if argv is None else argv)
    explain = None
    diagnostic = False
    while args:
        arg = args.pop(0)
        if arg == '--explain' and args:
            explain = args.pop(0)
        elif arg == DIAGNOSE_MODE:
            diagnostic = True
        else:
            fail('E_REBUILD_USAGE', 'unknown publisher option %r' % arg[:64])
    if explain is not None and diagnostic:
        fail('E_REBUILD_USAGE', '%s and --explain cannot be combined' % DIAGNOSE_MODE)
    if explain is not None:
        write_stdout(json.dumps(explanation(explain), sort_keys=True,
                                separators=(',', ':')))
        return 0
    if diagnostic:
        # The diagnosis is a repair, so it answers with its verdict and exits 0
        # whether or not the trees agree: MISMATCH is an answer, not a failure of
        # the command that produced it. A builder that never ran or refused is
        # not an answer, so diagnose emits a typed build refusal.
        # It takes the mutex because it reads a mount a concurrent publisher may
        # be swapping, and it judges that mutex path first: resolving it here
        # keeps a linked index directory from redirecting the lock's mkdir.
        published_path(ROOT, LOCK_DIR)
        try:
            with publication_lock(ROOT, blocking=False):
                answer = diagnose(ROOT)
        except BlockingIOError:
            fail('E_REBUILD_LOCK', 'publication is running; the diagnosis reads the '
                 'published mount it is swapping', state='contended')
        write_stdout(json.dumps(dict(answer, schema=DIAGNOSIS_SCHEMA,
                                     run_id=STATE['run_id'], mount=MOUNT),
                                sort_keys=True, separators=(',', ':')))
        return 0

    def run(cause, *step):
        """Run one child step; its failure is that step's cause, never a traceback."""
        try:
            status, output = bounded_child([sys.executable, '-B', *step],
                                           ROOT, MAX_CHILD_BYTES)
        except subprocess.TimeoutExpired:
            fail(cause, '%s timed out' % step[0])
        except OSError as exc:
            fail(cause, '%s could not complete: %s' % (step[0], safe_detail(exc)))
        if status != 0:
            fail(cause, '%s failed rc=%d' % (step[0], status))
        for line in output.decode('utf-8', errors='replace').splitlines():
            if (line in ('byte-identical', 'ROUTE_OK')
                    or re.fullmatch(r'ROUTE_DOCS_BUILT \d+ nodes -> route/docs\.jsonl', line)
                    or re.fullmatch(r'METAVIEWER_ROUTER_COVERAGE 100% \d+ files', line)):
                write_stdout(line)

    # Both destinations are checked before the lock creates the index directory
    # and before a builder writes a byte: a destination that leaves the tree is
    # refused as the first act of the run, not after its first mkdir.
    sums = published_path(ROOT, SUMS)
    mount = published_path(ROOT, MOUNT)
    # One publisher at a time: the builders rewrite tracked artifacts that the
    # next step reads, and the mount swap is two renames, so a second run inside
    # either window can publish half of one generation and half of another. The
    # mutex is this command's; the builders it invokes do not take it.
    with build_scratch(ROOT, 'vp-index-', 'publish_scratch') as directory, publication_lock(ROOT):
        # Verify ownership of an interrupted run's staged checksum before
        # settling its mount names.
        adopted = load_journal(mount)
        if adopted is not None:
            cleanup_staged(sums, adopted)
            note = settle_mount(mount, adopted)
            if note:
                print('REBUILD_NOTE ' + note, file=sys.stderr)
            close_transaction(mount)
        note_unowned(mount)
        # The pins this run republishes are audited before the first builder and
        # before the transaction record exists: a pinned path the tree can no
        # longer resolve or read is a defect of the inputs, so it is refused as
        # that pin even when a step would also have failed, and the class of a
        # failing step never depends on what the published evidence names.
        carried_digests(ROOT, sums, report=False)
        record = open_transaction(mount, STATE['run_id'])
        settled = False
        try:
            run('E_REBUILD_BUILD', 'tools/route_docs.py', 'build')
            run('E_REBUILD_BUILD', 'tools/router_index.py')
            built = Path(directory) / 'index'
            args = (BUILDER, *BUILDER_ARGS, '--out', str(built))
            run('E_REBUILD_BUILD', *args)
            run('E_REBUILD_BUILD', *args, '--check')
            text = plan(ROOT, built, sums)
            record = stage_checksums(sums, text, record)
            write_journal(mount, record)
            staged = owned_staged_checksums(sums, record, required=True)
            verify_staged(staged, text)
            retired = publish_mount(built, mount, record)
            record = advance_transaction(mount, record, 'swapped')
            record = advance_transaction(mount, record, 'renamed')
            publish_checksums(owned_staged_checksums(sums, record, required=True), sums)
            record = advance_transaction(mount, record, 'published')
            # The previous generation is dropped only once the replacement
            # evidence is published: until then it is the only tree the checksum
            # file still attests, and a kill in this window has to leave it
            # recoverable rather than orphaned.
            if retired is not None and mount_identity(retired) == record['retired_identity']:
                retire(retired)
            sync_directory(mount.parent, required=True)
            settled = True
        except BaseException as exc:
            # A checksum rename that is visible but was never flushed is the one
            # state this run may not settle: the entry that decides which
            # generation is published could still be taken back by a crash, so
            # settling here would read it, drop the parked generation and close
            # the record, leaving the next run with no generation the surviving
            # evidence attests. Both names and the record stay, and the resume
            # confirms the flush before it decides.
            unresolved = isinstance(exc, Refusal) and exc.cause == 'E_REBUILD_JOURNAL'
            if not isinstance(exc, Unconfirmed) and not unresolved:
                cleanup_staged(sums, record)
                note = settle_mount(mount, record)
                if note:
                    print('REBUILD_NOTE ' + note, file=sys.stderr)
                settled = True
            raise
        finally:
            if settled:
                close_transaction(mount)
        run('E_REBUILD_BUILD', 'route/route_query.py', 'check')
        run('E_REBUILD_BUILD', 'tools/router_index.py', '--check')
    return 0


def boundary(argv=None):
    """Run one publisher command, turning an unexpected step failure into a refusal.

    `main` raises the class of the step it could not finish, and this is the one
    place that names the boundary's own class for it: a step that reached the end
    of the run named no class of its own, so it is a publish failure, and only an
    errno a wait can clear earns the wait. The entry point and any caller that
    drives this boundary in process run the same clause.
    """
    try:
        return main(argv)
    except Unconfirmed as exc:
        fail('E_REBUILD_PUBLISH', 'the checksum rename is visible but its directory flush '
             'could not be confirmed: %s' % safe_detail(exc), state='unconfirmed')
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        fail('E_REBUILD_PUBLISH', safe_detail(exc), retry_after=retry_after_for(exc))


if __name__ == '__main__':
    sys.exit(boundary())
