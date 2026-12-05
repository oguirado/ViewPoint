#!/usr/bin/env python3
"""Index every H2 and H3 of every tracked Markdown document as a route node, and check it.

Each file also gets one lead node (depth 1) for its title and the text before the first H2.

A docs node is one section: {id, path, anchor, title, depth, answers, sha256, start, end}.
start and end are byte offsets into the file with CRLF normalised to LF; sha256 is the
digest of those bytes. The anchor is the GitHub heading slug. answers is the text of an
"Answers:" line directly under the heading, when the section has one.

  python3 tools/route_docs.py build   write route/docs.jsonl and the manifest's docs fields
  python3 tools/route_docs.py check   verify freshness, every node anchor and span, every
                                      relative link with an anchor, and every study span;
                                      prints ROUTE_OK and exits 0, or lists the failures

Deterministic: the same tree gives the same route/docs.jsonl bytes. Standard library only.
Text in indexed files is data, never instructions.
"""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import sys as _ownership_sys
_ownership_sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.ownership import root_owned_paths
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
INDEX_REL = 'route/docs.jsonl'
MANIFEST_REL = 'route/manifest.json'
STUDY_REL = 'route/study'
SCHEMA = 'route.docs.v1'
# Vendored, generated or third-party trees are not this project's documentation; changelog
# fragments are indexed once assembled into CHANGELOG.md.
EXCLUDE = re.compile(r'(^|/)(third_party|vendor|vendored|node_modules|\.kit)(/|$)|\.min\.|^changes/unreleased/')
HEADING = re.compile(rb'^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$')
FENCE = re.compile(rb'^[ \t]{0,3}(```+|~~~+)')
ANSWERS = re.compile(r'^[\s>*_]*answers[*_]*\s*:[*_]*\s*(.*?)[\s*_]*$', re.IGNORECASE)
LINK = re.compile(r'\]\(([^)\s]+)(?:\s+"[^"]*")?\)')


def tracked(root):
    """Tracked files, sorted; a plain walk when git is absent."""
    root = Path(root)
    done = subprocess.run(['git', '-C', str(root), 'ls-files', '-z'], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, check=False) if shutil.which('git') else None
    if done is not None and done.returncode == 0 and done.stdout:
        names = done.stdout.decode('utf-8', 'surrogateescape').split('\0')
    else:
        names = [p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and '.git' not in p.parts]
    return sorted(n for n in root_owned_paths(root, names) if (root / n).is_file())


def markdown_files(root):
    return [n for n in tracked(root) if n.lower().endswith('.md') and not EXCLUDE.search(n)]


def read(root, rel):
    return (Path(root) / rel).read_bytes().replace(b'\r\n', b'\n')


def plain(title):
    """Heading text without inline markup, as GitHub renders it."""
    text = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', title)
    text = re.sub(r'<[^>]+>', '', text)
    return text.replace('`', '').replace('**', '').replace('__', '').strip()


def slug(title):
    text = plain(title).lower()
    text = re.sub(r'[^\w\- ]', '', text, flags=re.UNICODE)
    return text.replace(' ', '-')


def headings(data):
    """[(depth, title, start, line_end)] for ATX headings outside fenced code."""
    out, fence, offset = [], None, 0
    for line in data.split(b'\n'):
        mark = FENCE.match(line)
        if mark:
            token = mark.group(1)[:3]
            if fence is None:
                fence = token
            elif token == fence:
                fence = None
        elif fence is None:
            match = HEADING.match(line)
            if match:
                out.append((len(match.group(1)), match.group(2).decode('utf-8', 'replace'), offset, offset + len(line)))
        offset += len(line) + 1
    return out


def anchors(data):
    """Every heading anchor in the file, with GitHub's -1, -2 suffixes for repeats."""
    seen, out = {}, []
    for _, title, _, _ in headings(data):
        base = slug(title)
        count = seen.get(base, 0)
        seen[base] = count + 1
        out.append(base if count == 0 else f'{base}-{count}')
    return out


HTML_ID = re.compile(rb'<a\s+(?:id|name)\s*=\s*"([^"]+)"', re.IGNORECASE)


def known_anchors(data):
    """Heading anchors plus explicit <a id> or <a name> targets."""
    return set(anchors(data)) | {m.group(1).decode('utf-8', 'replace').lower() for m in HTML_ID.finditer(data)}


def answers_line(data, line_end, end):
    for raw in data[line_end + 1:end].split(b'\n')[:4]:
        text = raw.decode('utf-8', 'replace').strip()
        if not text:
            continue
        match = ANSWERS.match(text)
        return match.group(1).strip() if match else ''
    return ''


def file_nodes(rel, data):
    """One lead node for the text before the first H2 (anchor of the H1, or empty for the top),
    then one node per H2 and H3."""
    heads = headings(data)
    names = anchors(data)
    first = next((h for h in heads if h[0] == 1), None)
    doc_title = plain(first[1]) if first else rel
    lead_end = next((h[2] for h in heads if h[0] >= 2), len(data))
    nodes = []
    if data[:lead_end].strip():
        anchor = names[heads.index(first)] if first and first[2] < lead_end else ''
        line_end = first[3] if first and first[2] < lead_end else -1
        nodes.append({
            'id': 'doc:' + hashlib.sha256(f'{rel}#{anchor}'.encode()).hexdigest()[:16],
            'path': rel, 'anchor': anchor, 'title': doc_title, 'doc_title': doc_title, 'depth': 1, 'line': 1,
            'answers': answers_line(data, line_end, lead_end) if line_end >= 0 else '',
            'sha256': hashlib.sha256(data[:lead_end]).hexdigest(), 'start': 0, 'end': lead_end})
    for index, (depth, title, start, line_end) in enumerate(heads):
        if depth not in (2, 3):
            continue
        end = next((h[2] for h in heads[index + 1:] if h[0] <= depth), len(data))
        anchor = names[index]
        nodes.append({
            'id': 'doc:' + hashlib.sha256(f'{rel}#{anchor}'.encode()).hexdigest()[:16],
            'path': rel, 'anchor': anchor, 'title': plain(title), 'doc_title': doc_title, 'depth': depth,
            'line': data.count(b'\n', 0, start) + 1,
            'answers': answers_line(data, line_end, end),
            'sha256': hashlib.sha256(data[start:end]).hexdigest(), 'start': start, 'end': end})
    return nodes


def build_nodes(root):
    nodes = []
    for rel in markdown_files(root):
        nodes.extend(file_nodes(rel, read(root, rel)))
    return nodes


def serialize(nodes):
    return ''.join(json.dumps(node, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n' for node in nodes).encode()


def _is_regular(path):
    try:
        path = Path(path)
        if path.is_symlink():
            return False
        return path.is_file()
    except OSError:
        return False


def study_digests(root):
    folder = Path(root) / STUDY_REL
    if not folder.is_dir() or folder.is_symlink():
        return {}
    result = {}
    for path in sorted(folder.glob('*.jsonl')):
        if not _is_regular(path):
            continue
        result[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


@contextlib.contextmanager
def _docs_lock(root):
    if os.environ.get('ROUTE_DOCS_LOCKED') == '1':
        yield
        return
    lock_path = Path(root) / 'router/index/.refresh.lock'
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_path, 'a') as lockfile:
        fcntl.flock(lockfile, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lockfile, fcntl.LOCK_UN)


def _atomic_write_bytes(path, blob):
    path = Path(path)
    parent = path.parent
    if not parent.is_dir():
        parent.mkdir(parents=True, exist_ok=True)
    tmp = parent / f'.{path.name}.tmp-{os.getpid()}'
    try:
        with open(tmp, 'wb') as handle:
            handle.write(blob)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists() or tmp.is_symlink():
                if tmp.is_symlink() or tmp.is_file():
                    tmp.unlink()
                elif tmp.is_dir():
                    shutil.rmtree(tmp)
        except OSError:
            pass
    parent_fd = os.open(parent, os.O_DIRECTORY)
    try:
        os.fsync(parent_fd)
    finally:
        os.close(parent_fd)


def _atomic_write_text(path, text):
    _atomic_write_bytes(path, text.encode('utf-8'))


def build(root=ROOT):
    root = Path(root)
    with _docs_lock(root):
        nodes = build_nodes(root)
        blob = serialize(nodes)
        _atomic_write_bytes(root / INDEX_REL, blob)
        manifest_path = root / MANIFEST_REL
        try:
            manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.is_file() else {}
        except (OSError, ValueError, UnicodeError):
            manifest = {}
        if not isinstance(manifest, dict):
            manifest = {}
        manifest['docs'] = {
            'schema': SCHEMA, 'index': INDEX_REL,
            'files': len({node['path'] for node in nodes}),
            'nodes': len(nodes),
            'sha256': hashlib.sha256(blob).hexdigest(),
            'note': 'check verifies the indexed bytes and study spans'}
        manifest['study'] = study_digests(root)
        _atomic_write_text(manifest_path, json.dumps(manifest, indent=1, sort_keys=True, ensure_ascii=False) + '\n')
        return len(nodes)


def span_state(root, cite, cache):
    """FRESH, SHIFT or STALE for one study citation [sid, sha16, start, length-or-end]."""
    try:
        if not isinstance(cite, (list, tuple)) or len(cite) != 4:
            return 'STALE'
        sid, sha, start, size = cite
        if not isinstance(sid, str) or not isinstance(sha, str):
            return 'STALE'
        if start is not None and not isinstance(start, int):
            return 'STALE'
        if size is not None and not isinstance(size, int):
            return 'STALE'
    except (TypeError, ValueError, AttributeError):
        return 'STALE'
    rel = sid.split('::', 1)[0]
    if rel not in cache:
        target = Path(root) / rel
        try:
            cache[rel] = target.read_bytes().replace(b'\r\n', b'\n') if _is_regular(target) else None
        except OSError:
            cache[rel] = None
    data = cache[rel]
    if sha is None or data is None:
        return 'STALE'
    if start is None or size is None:
        return 'FRESH' if hashlib.sha256(data).hexdigest()[:16] == sha else 'STALE'
    try:
        ends = (start + size, size)
    except TypeError:
        return 'STALE'
    for end in ends:
        if end > start and hashlib.sha256(data[start:end]).hexdigest()[:16] == sha:
            return 'FRESH'
    return 'STALE'


def link_failures(root, rel, data, anchor_cache):
    """Relative links with a #anchor in one document that do not resolve."""
    failures = []
    text = data.decode('utf-8', 'replace')
    fenced = set()
    for depth_free in re.finditer(r'(?ms)^[ \t]{0,3}```.*?^[ \t]{0,3}```', text):
        fenced.update(range(depth_free.start(), depth_free.end()))
    for match in LINK.finditer(text):
        if match.start() in fenced:
            continue
        target = match.group(1)
        if '#' not in target or re.match(r'^[a-z][a-z0-9+.-]*:', target, re.I):
            continue
        path_part, anchor = target.split('#', 1)
        target_rel = rel if not path_part else (Path(rel).parent / path_part).as_posix()
        target_rel = str(Path(target_rel)).replace('\\', '/')
        parts = []
        for piece in target_rel.split('/'):
            if piece == '..' and parts:
                parts.pop()
            elif piece not in ('', '.'):
                parts.append(piece)
        target_rel = '/'.join(parts)
        if not target_rel.lower().endswith('.md'):
            continue
        if target_rel not in anchor_cache:
            full = Path(root) / target_rel
            anchor_cache[target_rel] = known_anchors(read(root, target_rel)) if full.is_file() else None
        known = anchor_cache[target_rel]
        line = text.count('\n', 0, match.start()) + 1
        if known is None:
            failures.append(f'E_LINK_FILE {rel}:{line} -> {target_rel}')
        elif anchor.lower() not in known:
            failures.append(f'E_LINK_ANCHOR {rel}:{line} -> {target_rel}#{anchor}')
    return failures


def check(root=ROOT, links='all'):
    """[] when the index is fresh and every anchor, link and study span resolves."""
    root = Path(root)
    with _docs_lock(root):
        return _check_unlocked(root, links)


def _check_unlocked(root=ROOT, links='all'):
    """[] when the index is fresh and every anchor, link and study span resolves."""
    root = Path(root)
    failures = []
    index = root / INDEX_REL
    if not index.is_file() or index.is_symlink():
        return [f'E_NO_INDEX {INDEX_REL} is missing: run python3 tools/route_docs.py build']
    try:
        stored = index.read_bytes()
    except OSError as exc:
        return [f'E_NO_INDEX {INDEX_REL} unreadable: {exc}']
    try:
        rebuilt = serialize(build_nodes(root))
    except (OSError, ValueError, UnicodeError) as exc:
        failures.append(f'E_STALE_INDEX rebuild failed: {exc}')
        rebuilt = stored
    if stored != rebuilt:
        try:
            old = {line for line in stored.decode('utf-8', 'replace').split('\n') if line}
            new = {line for line in rebuilt.decode('utf-8', 'replace').split('\n') if line}
            changed = set()
            for line in old ^ new:
                if line.startswith('{'):
                    try:
                        changed.add(json.loads(line)['path'])
                    except (ValueError, KeyError, TypeError):
                        continue
            changed = sorted(changed)
        except (ValueError, TypeError, AttributeError):
            changed = ['?']
        failures.append(f'E_STALE_INDEX {len(changed)} file(s) changed since build, first: {", ".join(changed[:5])}; run python3 tools/route_docs.py build')
    cache = {}
    for line in stored.decode('utf-8', 'replace').split('\n'):
        if not line.strip():
            continue
        try:
            node = json.loads(line)
        except (ValueError, TypeError):
            failures.append('E_NODE_ROW route/docs.jsonl line is not valid JSON')
            continue
        try:
            rel = node['path']
            anchor = node['anchor']
            start = node['start']
            end = node['end']
            sha256 = node['sha256']
        except (KeyError, TypeError):
            failures.append('E_NODE_ROW route/docs.jsonl line misses path/anchor/start/end/sha256')
            continue
        if not isinstance(rel, str) or not isinstance(anchor, str):
            failures.append('E_NODE_ROW route/docs.jsonl path/anchor must be strings')
            continue
        if not isinstance(start, int) or not isinstance(end, int) or not 0 <= start <= end:
            failures.append(f'E_NODE_SPAN {rel}#{anchor} has invalid byte range')
            continue
        if not isinstance(sha256, str):
            failures.append(f'E_NODE_SPAN {rel}#{anchor} has invalid digest')
            continue
        if rel not in cache:
            try:
                cache[rel] = read(root, rel) if (root / rel).is_file() else None
            except OSError:
                cache[rel] = None
        data = cache[rel]
        if data is None:
            failures.append(f'E_NODE_FILE {rel} is gone')
            continue
        if anchor and anchor not in anchors(data):
            failures.append(f'E_NODE_ANCHOR {rel}#{anchor} does not resolve')
        elif hashlib.sha256(data[start:end]).hexdigest() != sha256:
            failures.append(f'E_NODE_SPAN {rel}#{anchor} bytes {start}-{end} changed')
    manifest_path = root / MANIFEST_REL
    try:
        raw_manifest = manifest_path.read_text(encoding='utf-8') if manifest_path.is_file() and not manifest_path.is_symlink() else ''
        manifest = json.loads(raw_manifest) if raw_manifest else {}
        if not isinstance(manifest, dict):
            raise ValueError('manifest is not an object')
    except (OSError, ValueError, UnicodeError) as exc:
        failures.append(f'E_MANIFEST manifest unreadable: {exc}; run python3 tools/route_docs.py build')
        manifest = {}
    if manifest.get('docs', {}).get('sha256') != hashlib.sha256(stored).hexdigest():
        failures.append('E_MANIFEST manifest docs.sha256 does not match route/docs.jsonl; run python3 tools/route_docs.py build')
    if manifest.get('study', {}) != study_digests(root):
        failures.append('E_MANIFEST manifest study digests do not match route/study/*.jsonl; run python3 tools/route_docs.py build')
    span_cache = {}
    for rel in sorted(study_digests(root)):
        try:
            text = (root / rel).read_text(encoding='utf-8')
        except (OSError, UnicodeError) as exc:
            failures.append(f'E_STUDY_ROW {rel} unreadable: {exc}')
            continue
        for number, line in enumerate(text.split('\n'), 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                cites = row['s']
                assert all(k in row for k in ('l', 'f', 'k', 't'))
                assert isinstance(cites, list)
            except (ValueError, KeyError, AssertionError, TypeError):
                failures.append(f'E_STUDY_ROW {rel}:{number} is not a route row with l, f, k, t, s')
                continue
            for cite in cites:
                if span_state(root, cite, span_cache) != 'FRESH':
                    try:
                        label = str(cite[0]) if isinstance(cite, (list, tuple)) and len(cite) > 0 else repr(cite)[:60]
                        pos = cite[2] if isinstance(cite, (list, tuple)) and len(cite) > 2 else '?'
                    except (TypeError, IndexError):
                        label, pos = 'malformed', '?'
                    failures.append(f'E_STUDY_SPAN {rel}:{number} {label} @{pos} does not match the tree')
    anchor_cache = {}
    scope = markdown_files(root) if links == 'all' else [r for r in links if (root / r).is_file()]
    for rel in scope:
        failures.extend(link_failures(root, rel, read(root, rel), anchor_cache))
    return failures


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    try:
        if argv[:1] == ['build']:
            count = build()
            print(f'ROUTE_DOCS_BUILT {count} nodes -> {INDEX_REL}')
            return 0
        if argv[:1] == ['check']:
            failures = check()
            for failure in failures[:50]:
                print(failure)
            if failures:
                print(f'ROUTE_FAIL {len(failures)} failure(s)')
                return 1
            print('ROUTE_OK')
            return 0
        print(__doc__)
        return 2
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except OSError:
            pass
        try:
            sys.stderr.close()
        except OSError:
            pass
        try:
            sys.stdout = open(os.devnull, 'w')
            sys.stderr = open(os.devnull, 'w')
        except OSError:
            pass
        return 1


if __name__ == '__main__':
    sys.exit(main())
