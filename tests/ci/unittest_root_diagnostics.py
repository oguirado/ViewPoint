"""Report public unittest failure identities from the sanitized root-suite log."""

import ast
from collections import Counter
from functools import lru_cache
from itertools import islice
import keyword
import re
import subprocess
import sys


INCOMPLETE = 'unittest-root failure identities incomplete'
MAX_LOG_BYTES = 16 * 1024 * 1024
MAX_RECORDS = 64
NAME = r'[A-Za-z_][A-Za-z0-9_]*'
QUALIFIED = rf'{NAME}(?:\.{NAME})*'
HEADER = re.compile(rf'(FAIL|ERROR): ({QUALIFIED}) \(({QUALIFIED})\)'.encode('ascii'))
SUBTEST_PARAMS = rf'\({NAME}=[^\r\n]*\)'
SUBTEST = re.compile(rf' (?:\(<subtest>\)|{SUBTEST_PARAMS}|\[[^\r\n]*\](?: {SUBTEST_PARAMS})?)'.encode('ascii'))
# Count section openings even when the heading or optional docstring cannot be parsed.
SECTION_START = re.compile(rb'^={70}\n', re.M)
SECTION_HEADER = re.compile(rb'([^\n]{1,512})\n(?:[^\n]{0,2048}\n)?-{70}\n')
UNEXPECTED_SUCCESS = re.compile(rb'UNEXPECTED SUCCESS: [^\n]{1,512}\n(?:[^\n]{0,2048}\n)?')
SUMMARY_START = re.compile(rb'^-{70}\nRan(?:[ \t]|\n|\Z)', re.M)
FOOTER = re.compile(
    rb'-{70}\nRan [0-9]{1,9} tests? in [0-9]{1,9}\.[0-9]{3}s\n\n'
    rb'((?:FAILED|OK|NO TESTS RAN)(?: \([^\n]{1,128}\))?)\n',
)
COUNT = re.compile(rb'(failures|errors|skipped|expected failures|unexpected successes)=([1-9][0-9]{0,8})')
IMPORT_PREFIX = 'unittest.loader._FailedTest.'


def git(*args):
    return subprocess.check_output(
        ['git', '--no-replace-objects', *args], stderr=subprocess.DEVNULL, timeout=5,
    )


class PublicTests:
    def __init__(self, revision):
        # Use regular blobs from the workflow's checkout revision as the source of names.
        self.blobs = {}
        listing = git('ls-tree', '-rz', '--full-tree', revision, '--', 'tests')
        for entry in listing.split(b'\0'):
            if entry:
                meta, path = entry.split(b'\t', 1)
                mode, kind, oid = meta.split()
                if path.endswith(b'.py'):
                    # Preserve non-regular entries as ambiguity checks, never as sources.
                    regular = mode in (b'100644', b'100755') and kind == b'blob'
                    self.blobs[path] = oid.decode('ascii') if regular else None

    def module_blob(self, module):
        if not re.fullmatch(QUALIFIED, module):
            return None
        parts = module.split('.')
        if any(keyword.iskeyword(part) for part in parts):
            return None
        path = b'tests'
        for part in parts[:-1]:
            path += b'/' + part.encode('ascii')
            initializer = path + b'/__init__.py'
            # Imported tests can come through namespace directories. A shadowing
            # module or non-regular initializer makes the path ambiguous.
            if path + b'.py' in self.blobs or (initializer in self.blobs and not self.blobs[initializer]):
                return None
        path += b'/' + parts[-1].encode('ascii')
        initializer, source = path + b'/__init__.py', path + b'.py'
        if initializer in self.blobs:
            return self.blobs[initializer] if source not in self.blobs else None
        return self.blobs.get(source) if parts[-1].startswith('test') else None

    @lru_cache(maxsize=MAX_RECORDS)
    def definitions(self, oid):
        try:
            return ast.parse(git('cat-file', 'blob', oid)).body
        except SyntaxError:
            return []

    def has_method(self, qualified_class, method):
        module, _, name = qualified_class.rpartition('.')
        oid = self.module_blob(module)
        if not oid:
            return False
        classes = [node for node in self.definitions(oid) if isinstance(node, ast.ClassDef) and node.name == name]
        return len(classes) == 1 and has_function(classes[0].body, method)

    def identity(self, header):
        match = HEADER.match(header)
        if not match or match.end() > 256:
            return None
        kind, label, qualified = (part.decode('ascii') for part in match.groups())
        suffix = header[match.end():]
        if kind == 'ERROR' and not suffix:
            if qualified == IMPORT_PREFIX + label:
                return (kind, qualified) if self.module_blob(label) else None
            if label in ('setUpClass', 'tearDownClass') and self.has_method(qualified, label):
                return kind, f'{label} ({qualified})'
            if label in ('setUpModule', 'tearDownModule'):
                oid = self.module_blob(qualified)
                if oid and has_function(self.definitions(oid), label):
                    return kind, f'{label} ({qualified})'
        cls, _, method = qualified.rpartition('.')
        if (method == label and label.startswith('test') and
                (not suffix or SUBTEST.fullmatch(suffix)) and self.has_method(cls, method)):
            return kind, qualified
        return None


def has_function(nodes, name):
    return any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name for node in nodes)


def summary_counts(status):
    if not status.startswith(b'FAILED ('):
        return None
    counts = {}
    for field in status[len(b'FAILED ('):-1].split(b', '):
        match = COUNT.fullmatch(field)
        if not match or match[1] in counts:
            return None
        counts[match[1]] = int(match[2])
    return counts


def report(path, status, revision):
    if status != '1' or not re.fullmatch(r'[0-9a-f]{40}', revision):
        return [INCOMPLETE]
    with open(path, 'rb') as log:
        data = log.read(MAX_LOG_BYTES + 1)
    if len(data) > MAX_LOG_BYTES:
        return [INCOMPLETE]

    summaries = SUMMARY_START.finditer(data)
    summary = next(summaries, None)
    if summary is None or next(summaries, None) is not None:
        return [INCOMPLETE]
    footer = FOOTER.match(data, summary.start())
    if footer is None:
        return [INCOMPLETE]
    openings = list(islice(SECTION_START.finditer(data), MAX_RECORDS + 1))
    if len(openings) > MAX_RECORDS:
        return [INCOMPLETE]

    expected = summary_counts(footer[1])
    source = PublicTests(revision)
    identities = []
    unexpected = unidentified = 0
    ends = [opening.start() for opening in openings[1:]] + [footer.start()]
    for opening, end in zip(openings, ends):
        start, end = opening.end(), min(end, footer.start())
        if start > end:
            unidentified += 1
            continue
        if UNEXPECTED_SUCCESS.fullmatch(data, start, end):
            unexpected += 1
            continue
        header = SECTION_HEADER.match(data, start, end)
        identity = source.identity(header[1]) if header else None
        if identity:
            identities.append(identity)
        else:
            unidentified += 1
    counts = Counter(kind for kind, _ in identities)
    totals = (counts['FAIL'], counts['ERROR'])
    lines = [f'{kind}: {identity}' for kind, identity in identities]
    if (identities and not unidentified and expected is not None and
            (expected.get(b'failures', 0), expected.get(b'errors', 0)) == totals and
            expected.get(b'unexpected successes', 0) == unexpected):
        return lines + [f'unittest-root failures={totals[0]} errors={totals[1]}']
    return lines + [INCOMPLETE]


if __name__ == '__main__':
    print('\n'.join(report(*sys.argv[1:])))
