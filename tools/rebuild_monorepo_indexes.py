#!/usr/bin/env python3
"""Publish root-owned indexes with the repository's existing builders."""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MAX_LINE_BYTES = 64 * 1024
MAX_LINES = 10000
MAX_TOTAL_BYTES = 8 * 1024 * 1024


SUBPROCESS_TIMEOUT = 300


def _refuse(code, reason, next_command=None):
    if next_command is None:
        next_command = {'argv': [sys.executable, '-B', 'tools/rebuild_monorepo_indexes.py'],
                        'scope': 'diagnostic'}
    payload = json.dumps({'code': code, 'reason': reason,
                          'retry_after': None, 'next_command': next_command})
    try:
        print(payload, file=sys.stderr)
    except (BrokenPipeError, OSError):
        try:
            sys.stderr.close()
        except OSError:
            pass
        try:
            sys.stderr = open(os.devnull, 'w')
        except OSError:
            pass
    return 1


def _run(*args):
    try:
        env = dict(os.environ)
        if args and args[0] in ('tools/route_docs.py', 'route/route_query.py'):
            env['ROUTE_DOCS_LOCKED'] = '1'
        subprocess.run([sys.executable, *args], cwd=ROOT, check=True, env=env,
                       timeout=SUBPROCESS_TIMEOUT)
    except subprocess.TimeoutExpired:
        return _refuse('INDEX_REBUILD_SUBPROCESS_TIMEOUT',
                       f'subcommand {args[0]} exceeded {SUBPROCESS_TIMEOUT}s; lock released.')
    except subprocess.CalledProcessError as exc:
        return _refuse('INDEX_REBUILD_SUBPROCESS_FAILED',
                       f'subcommand {args[0]} failed with rc={exc.returncode}.')
    except OSError as exc:
        return _refuse('INDEX_REBUILD_EXEC_FAILED', f'cannot exec {args[0]}: {exc}.')
    return 0


@contextlib.contextmanager
def _locked(path):
    try:
        lockfile = open(path, 'a')
    except OSError as exc:
        raise ValueError(f'cannot open lock {path}: {exc}') from exc
    try:
        fcntl.flock(lockfile, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lockfile, fcntl.LOCK_UN)
    finally:
        lockfile.close()


def _read_lines_bounded(path):
    total = 0
    count = 0
    with open(path, 'rb') as handle:
        while True:
            line = handle.readline(MAX_LINE_BYTES + 2)
            if not line:
                break
            if len(line) > MAX_LINE_BYTES + 1:
                raise ValueError(f'{path}: line exceeds {MAX_LINE_BYTES} bytes')
            total += len(line)
            count += 1
            if total > MAX_TOTAL_BYTES:
                raise ValueError(f'{path}: file exceeds {MAX_TOTAL_BYTES} bytes')
            if count > MAX_LINES:
                raise ValueError(f'{path}: file exceeds {MAX_LINES} lines')
            try:
                yield line.rstrip(b'\r\n').decode('utf-8')
            except UnicodeDecodeError as exc:
                raise ValueError(f'{path}: invalid UTF-8: {exc}') from exc


def _remove_path(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def _hash_bounded(path, limit=MAX_TOTAL_BYTES):
    if path.stat().st_size > limit:
        raise ValueError(f'{path}: file exceeds {limit} bytes')
    digest = hashlib.sha256()
    total = 0
    with open(path, 'rb') as handle:
        while True:
            chunk = handle.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise ValueError(f'{path}: file exceeds {limit} bytes')
            digest.update(chunk)
    return digest.hexdigest()


def _publish_atomic(target, built):
    target = Path(target)
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        return _refuse('INDEX_REBUILD_TARGET_UNSAFE', f'{target}: expected a directory.')
    backup = target.with_name(f'.{target.name}.old-unknown')
    staging = target.parent / f'.{target.name}.new-{os.getpid()}'
    try:
        if staging.exists() or staging.is_symlink():
            _remove_path(staging)
        if not target.exists() and (backup.exists() or backup.is_symlink()):
            os.rename(backup, target)
        elif backup.exists() or backup.is_symlink():
            _remove_path(backup)
        shutil.copytree(built, staging)
        for node in staging.rglob('*'):
            if node.is_file():
                with open(node, 'rb') as handle:
                    os.fsync(handle.fileno())
        for node in sorted(staging.rglob('*'), reverse=True):
            if node.is_dir():
                fd = os.open(node, os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        staging_fd = os.open(staging, os.O_DIRECTORY)
        try:
            os.fsync(staging_fd)
        finally:
            os.close(staging_fd)
        had_target = target.exists() and not target.is_symlink() and target.is_dir()
        if had_target:
            os.rename(target, backup)
        try:
            os.rename(staging, target)
        except OSError:
            if had_target and backup.exists() and not target.exists():
                try:
                    os.rename(backup, target)
                except OSError:
                    pass
            if staging.exists() or staging.is_symlink():
                try:
                    _remove_path(staging)
                except OSError:
                    pass
            raise
        parent_fd = os.open(target.parent, os.O_DIRECTORY)
        try:
            os.fsync(parent_fd)
        finally:
            os.close(parent_fd)
        if backup.exists() or backup.is_symlink():
            _remove_path(backup)
        return 0
    except OSError as exc:
        return _refuse('INDEX_REBUILD_PUBLISH_FAILED', f'publish {target} failed: {exc}.')


def main():
    lock_path = ROOT / 'router/index/.refresh.lock'
    try:
        return _main_locked(lock_path)
    except ValueError as exc:
        return _refuse('INDEX_REBUILD_LOCK_FAILED', str(exc))
    except OSError as exc:
        return _refuse('INDEX_REBUILD_LOCK_FAILED', str(exc))
    except BrokenPipeError:
        try:
            sys.stderr.close()
        except OSError:
            pass
        try:
            sys.stderr = open(os.devnull, 'w')
        except OSError:
            pass
        return 1


def _main_locked(lock_path):
    with _locked(lock_path):
        for args in (('tools/route_docs.py', 'build'), ('tools/router_index.py',)):
            rc = _run(*args)
            if rc:
                return rc
        with tempfile.TemporaryDirectory(prefix='vp-index-') as directory:
            built = Path(directory) / 'index'
            args = ('router/kit/tools/build_index_v2.py', '--nodes', 'catalogue/nodes.jsonl',
                    '--thesaurus', 'router/kit/standards/thesaurus.json',
                    '--corpus', 'metaviewer', '--out', str(built))
            for command in (args, (*args, '--check')):
                rc = _run(*command)
                if rc:
                    return rc
            rc = _publish_atomic(ROOT / 'catalogue/router', built)
            if rc:
                return rc
        target = ROOT / 'catalogue/router'
        sums = ROOT / 'router/index/SHA256SUMS'
        try:
            prior = set()
            for line in _read_lines_bounded(sums):
                if not line.strip():
                    continue
                parts = line.split('  ', 1)
                if len(parts) != 2 or not parts[0] or not parts[1]:
                    raise ValueError(f'{sums}: malformed SHA256SUMS line: {line[:120]!r}')
                prior.add(parts[1])
        except (OSError, ValueError, UnicodeError) as exc:
            return _refuse('INDEX_REBUILD_SUMS_READ_FAILED', str(exc))
        paths = {rel for rel in prior if not rel.startswith('catalogue/router/')}
        paths.update(p.relative_to(ROOT).as_posix() for p in target.rglob('*') if p.is_file())
        staging = sums.with_name(f'.{sums.name}.new-{os.getpid()}')
        try:
            for rel in sorted(paths):
                if not rel or '\x00' in rel:
                    raise ValueError(f'malformed SHA256SUMS path: {rel!r}')
            payload = ''.join(_hash_bounded(ROOT / rel) +
                              '  ' + rel + '\n' for rel in sorted(paths))
            with open(staging, 'w', encoding='utf-8') as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(staging, sums)
        except (OSError, ValueError) as exc:
            try:
                if staging.exists():
                    staging.unlink()
            except OSError:
                pass
            return _refuse('INDEX_REBUILD_SUMS_WRITE_FAILED', str(exc))
        try:
            parent_fd = os.open(sums.parent, os.O_DIRECTORY)
            try:
                os.fsync(parent_fd)
            finally:
                os.close(parent_fd)
        except OSError as exc:
            return _refuse('INDEX_REBUILD_SUMS_WRITE_FAILED', str(exc))
        for args in (('route/route_query.py', 'check'), ('tools/router_index.py', '--check')):
            rc = _run(*args)
            if rc:
                return rc
    return 0


if __name__ == '__main__':
    sys.exit(main())
