"""Report public unittest failure identities from the sanitized root-suite log."""

import ast
from collections import Counter
from functools import lru_cache
import keyword
import re
import subprocess
import sys


INCOMPLETE = 'unittest-root failure identities incomplete'
MAX_LOG_BYTES = 16 * 1024 * 1024
MAX_RECORDS = 64
NAME = r'[A-Za-z_][A-Za-z0-9_]*'
QUALIFIED = rf'{NAME}(?:\.{NAME})*'
HEADER = re.compile(rf'(FAIL|ERROR): ({QUALIFIED}) \(({QUALIFIED})\)', re.ASCII)
# unittest can insert one docstring line between the identity and the separator.
SECTION = re.compile(rb'^={70}\n((?:FAIL|ERROR):[^\n]{0,512})\n(?:[^\n]{0,2048}\n)?-{70}\n', re.M)
FOOTER = re.compile(
    rb'^-{70}\nRan [0-9]{1,9} tests? in [0-9]{1,9}\.[0-9]{3}s\n\n'
    rb'((?:FAILED|OK|NO TESTS RAN)(?: \([^\n]{1,128}\))?)\n', re.M,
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
                if mode in (b'100644', b'100755') and kind == b'blob' and path.endswith(b'.py'):
                    self.blobs[path] = oid.decode('ascii')

    def module_blob(self, module):
        parts = module.split('.')
        if any(keyword.iskeyword(part) for part in parts):
            return None
        path = b'tests'
        for part in parts[:-1]:
            path += b'/' + part.encode('ascii')
            if path + b'/__init__.py' not in self.blobs:
                return None
        path += b'/' + parts[-1].encode('ascii')
        package = self.blobs.get(path + b'/__init__.py')
        source = self.blobs.get(path + b'.py') if parts[-1].startswith('test') else None
        return (package or source) if not (package and source) else None

    @lru_cache(maxsize=MAX_RECORDS)
    def classes(self, oid):
        try:
            tree = ast.parse(git('cat-file', 'blob', oid))
        except SyntaxError:
            return []
        return [node for node in tree.body if isinstance(node, ast.ClassDef)]

    def has_method(self, qualified_class, method):
        module, _, name = qualified_class.rpartition('.')
        oid = self.module_blob(module)
        if not oid:
            return False
        classes = [node for node in self.classes(oid) if node.name == name]
        return len(classes) == 1 and any(
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == method
            for node in classes[0].body
        )

    def identity(self, header):
        if len(header) > 256 or not header.isascii():
            return None
        match = HEADER.fullmatch(header.decode('ascii'))
        if not match:
            return None
        kind, label, qualified = match.groups()
        if kind == 'ERROR' and qualified == IMPORT_PREFIX + label:
            return (kind, qualified) if self.module_blob(label) else None
        if kind == 'ERROR' and label == 'setUpClass' and self.has_method(qualified, label):
            return kind, f'setUpClass ({qualified})'
        cls, _, method = qualified.rpartition('.')
        if method == label and label.startswith('test') and self.has_method(cls, method):
            return kind, qualified
        return None


def summary_counts(status):
    if not status.startswith(b'FAILED ('):
        return None
    counts = {}
    for field in status[len(b'FAILED ('):-1].split(b', '):
        match = COUNT.fullmatch(field)
        if not match or match[1] in counts:
            return None
        counts[match[1]] = int(match[2])
    return counts.get(b'failures', 0), counts.get(b'errors', 0)


def report(path, status, revision):
    if status != '1' or not re.fullmatch(r'[0-9a-f]{40}', revision):
        return [INCOMPLETE]
    with open(path, 'rb') as log:
        data = log.read(MAX_LOG_BYTES + 1)
    if len(data) > MAX_LOG_BYTES:
        return [INCOMPLETE]

    footers = FOOTER.finditer(data)
    footer = next(footers, None)
    if footer is None or next(footers, None) is not None:
        return [INCOMPLETE]
    expected = summary_counts(footer[1])
    source = PublicTests(revision)
    identities = []
    complete = True
    for index, match in enumerate(SECTION.finditer(data), 1):
        if index > MAX_RECORDS:
            return [INCOMPLETE]
        identity = source.identity(match[1]) if match.start() < footer.start() else None
        if identity:
            identities.append(identity)
        else:
            complete = False
    counts = Counter(kind for kind, _ in identities)
    totals = (counts['FAIL'], counts['ERROR'])
    lines = [f'{kind}: {identity}' for kind, identity in identities]
    if complete and identities and expected == totals:
        return lines + [f'unittest-root failures={totals[0]} errors={totals[1]}']
    return lines + [INCOMPLETE]


if __name__ == '__main__':
    print('\n'.join(report(*sys.argv[1:])))
