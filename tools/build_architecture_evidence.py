#!/usr/bin/env python3
"""Check reviewed line witnesses and emit source-backed route study findings."""

import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import subprocess

import route_docs

ROOT = Path(__file__).resolve().parents[1]
CITATIONS = 'docs/arch/citations.json'
STUDY = 'route/study/architecture.jsonl'
COORDINATE = re.compile(
    r"(?<![\w./-])((?:[\w.-]+/)*[\w.-]+\.[\w.-]+):([1-9]\d*)(?:[–-]([1-9]\d*))?"
)


FENCE = re.compile(r'(?ms)^' + chr(96) * 3 + r'.*?^' + chr(96) * 3 + r'[^\n]*')


def citation_matches(text):
    # Preserve offsets while ignoring executable examples and sample output.
    body = FENCE.sub(lambda m: re.sub(r'[^\n]', ' ', m[0]), text)
    # This coordinate is relative to the checker's RUN_DIR in an expected output.
    return (match for match in COORDINATE.finditer(body)
            if match[1] != 'core.serve/sink-run.jsonl')


def coordinates(text):
    """Recognize repository-relative path:line and path:start-end witnesses."""
    return {(m[1], int(m[2]), int(m[3] or m[2])) for m in citation_matches(text)}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _refuse(code, reason, next_command=None):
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


def _atomic_write_bytes(path, blob):
    path = Path(path)
    parent = path.parent
    if not parent.is_dir():
        parent.mkdir(parents=True, exist_ok=True)
    tmp = parent / f'.{path.name}.tmp-{os.getpid()}'
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        try:
            os.write(fd, blob)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, path)
    except OSError:
        try:
            if tmp.exists() or tmp.is_symlink():
                tmp.unlink()
        except OSError:
            pass
        raise
    parent_fd = os.open(parent, os.O_DIRECTORY)
    try:
        os.fsync(parent_fd)
    finally:
        os.close(parent_fd)


def tracked_paths(root):
    listing = subprocess.check_output(['git', 'ls-files', '-z'], cwd=root)
    return set(listing.decode('utf-8', 'surrogateescape').split('\0'))


def read(root, rel, tracked):
    if rel not in tracked or not (root / rel).resolve().is_relative_to(root):
        raise ValueError(f'UNKNOWN {rel}: expected a tracked in-tree path')
    return route_docs.read(root, rel)


def line_span(data, line, end_line):
    """Translate inclusive line coordinates into the route half-open byte span."""
    rows = data.splitlines(keepends=True)
    if not 1 <= line <= end_line <= len(rows):
        return None
    return sum(map(len, rows[:line - 1])), sum(map(len, rows[:end_line]))


def verify_witness(raw, witness):
    # Published coordinates can name a historical pin while the route uses checkout bytes.
    checkout_line = witness.get('checkout_line', witness['line'])
    span = line_span(raw, checkout_line, witness['span_end_line'])
    length = witness['end'] - witness['start']
    if (span == (witness['start'], witness['end'])
            and digest(raw[span[0]:span[1]]) == witness['sha256']):
        return 'FRESH'
    offset = 0
    for line in raw.splitlines(keepends=True):
        if digest(raw[offset:offset + length]) == witness['sha256']:
            return 'SHIFT'
        offset += len(line)
    return 'STALE'


def route_cite(path, sha, start, end):
    return [path, sha[:16], start, end - start]


def decisions(root, paths, tracked):
    """Derive current ADRs and reverse links from append-only supersedes links."""
    pages = sorted(path for path in paths if path.startswith('docs/adr/'))
    records = {path: {'status': 'current', 'supersedes': [], 'superseded_by': []}
               for path in pages}
    pattern = re.compile(r'^Supersedes[: ]+\[[^\]]+\]\((?:\./)?([\w-]+\.md)\)', re.M)
    for path in pages:
        text = read(root, path, tracked).decode('utf-8')
        for link in {f'docs/adr/{name}' for name in pattern.findall(text)}:
            if link not in records or link >= path:
                raise ValueError(f'{path}: supersedes link must name an earlier tracked ADR ({link})')
            records[path]['supersedes'].append(link)
            records[link]['status'] = 'superseded'
            records[link]['superseded_by'].append(path)
        records[path]['supersedes'].sort()
    return records


def study_rows(root, manifest):
    tracked = tracked_paths(root)
    published = {entry['path'] for entry in manifest['pages']}
    expected = {path for path in tracked if path.endswith('.md') and
                path.startswith(('docs/adr/', 'docs/runbooks/', 'docs/arch/c4-', 'docs/rfc/'))}
    if published != expected:
        raise ValueError('published architecture pages differ from the reviewed manifest')
    if manifest['decisions'] != decisions(root, published, tracked):
        raise ValueError('ADR status and reverse links differ from the reviewed manifest')
    findings = defaultdict(list)
    paths = {}
    seen = set()
    for item in manifest['citations']:
        path = item['source']
        key = (item['page'], item['section'], path, item['line'], item['end_line'])
        if key in seen:
            raise ValueError(f'duplicate witness {key}')
        seen.add(key)
        if path not in paths:
            paths[path] = read(root, path, tracked)
        state = verify_witness(paths[path], item)
        if state != 'FRESH':
            raise ValueError(f"{state} {path}:{item['line']} for {item['page']}#{item['section']}")
        findings[key[:2]].append(route_cite(path, item['sha256'], item['start'], item['end']))
    expected = {(item['page'], item['source'], item['line'], item['end_line'])
                for item in manifest['citations']}
    rows = []
    for page in manifest['pages']:
        path = page['path']
        data = read(root, path, tracked)
        actual = {(path, *coordinate) for coordinate in coordinates(data.decode('utf-8'))}
        if actual != {item for item in expected if item[0] == path}:
            raise ValueError(f'{path}: published coordinates differ from reviewed witnesses')
        nodes = route_docs.file_nodes(path, data)
        doc = next((node for node in nodes if node['anchor'] == page['section']), None)
        if doc is None or doc['line'] != 3 or not doc['answers']:
            raise ValueError(f'{path}: missing indexed Answers section at line 3')
        sources = findings[(path, doc['anchor'])]
        if not sources:
            raise ValueError(f'{path}: primary section has no reviewed witnesses')
        cites = [route_cite(path, doc['sha256'], doc['start'], doc['end']), *sources]
        rows.append({'l': 'dossier', 'f': str(Path(path).parent), 'k': 'purpose',
                     't': page['finding'], 's': cites})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='fail if tracked evidence differs')
    parser.add_argument('--root', default=None, help='repository root (default: checkout of this tool)')
    args = parser.parse_args()
    root = Path(args.root).expanduser().resolve() if args.root else ROOT
    retry = {'argv': [sys.executable, '-B', 'tools/build_architecture_evidence.py',
                      '--check', '--root', str(root)], 'scope': 'diagnostic'}
    try:
        manifest = json.loads((root / CITATIONS).read_bytes())
        rows = study_rows(root, manifest)
        generated = ''.join(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n'
                            for row in rows).encode()
        target = root / STUDY
        if target.is_symlink():
            raise ValueError(f'{STUDY}: symlinked output refused')
        resolved = target.parent.resolve()
        if not resolved.is_relative_to(root.resolve()):
            raise ValueError(f'{STUDY}: output escapes the repository root')
        if args.check:
            if target.read_bytes() != generated:
                raise ValueError(f'{STUDY}: differs from verified generated rows')
        else:
            _atomic_write_bytes(target, generated)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError,
            RecursionError, UnicodeError, subprocess.CalledProcessError) as exc:
        return _refuse('ARCH_EVIDENCE_FAIL', f'ARCH_EVIDENCE_FAIL {exc}', retry)
    try:
        print(f"ARCH_EVIDENCE_OK {len(rows)} findings, {len(manifest['citations'])} witnesses")
    except (BrokenPipeError, OSError):
        try:
            sys.stdout.close()
        except OSError:
            pass
        try:
            sys.stdout = open(os.devnull, 'w')
        except OSError:
            pass
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
