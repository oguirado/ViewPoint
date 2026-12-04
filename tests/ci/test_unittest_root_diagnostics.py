"""Exercise the diagnostics CLI against Python's own unittest output and Git blobs."""

import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
import unittest


DIAGNOSTICS = Path(__file__).with_name('unittest_root_diagnostics.py').resolve()
INCOMPLETE = 'unittest-root failure identities incomplete'
SECRET = 'SYNTHETIC_PARAMETER_VALUE'
OPEN = b'=' * 70 + b'\n'
CLOSE = b'-' * 70 + b'\n'
SOURCES = {
    'test_bridge.py': '''
        from pathlib import Path
        from ci.test_public import PublicCase
        from ci.test_module_setup import ModuleSetupCase
        from ci.test_module_teardown import ModuleTeardownCase
        from ci.test_class_fixtures import ClassSetupCase, ClassTeardownCase

        def load_tests(loader, tests, pattern):
            root = Path(__file__).parent
            tests.addTests(loader.discover(str(root / 'ci' / 'nested'),
                                           'test*.py', str(root)))
            return tests
    ''',
    'ci/test_public.py': f'''
        import unittest

        class PublicCase(unittest.TestCase):
            def test_plain(self):
                """An optional description from the test docstring."""
                self.fail('synthetic failure')

            def test_subtests(self):
                with self.subTest(value='{SECRET}'):
                    self.fail()
                with self.subTest('{SECRET}'):
                    self.fail()
                with self.subTest('{SECRET}', value='résumé'):
                    raise RuntimeError('synthetic error')
                with self.subTest():
                    self.fail()
    ''',
    'ci/test_module_setup.py': '''
        import unittest
        def setUpModule():
            raise RuntimeError('synthetic module setup error')

        class ModuleSetupCase(unittest.TestCase):
            def test_pass(self):
                pass
    ''',
    'ci/test_module_teardown.py': '''
        import unittest
        def tearDownModule():
            raise RuntimeError('synthetic module teardown error')

        class ModuleTeardownCase(unittest.TestCase):
            def test_pass(self):
                pass
    ''',
    'ci/test_class_fixtures.py': '''
        import unittest
        class ClassSetupCase(unittest.TestCase):
            @classmethod
            def setUpClass(cls):
                raise RuntimeError('synthetic class setup error')

            def test_pass(self):
                pass

        class ClassTeardownCase(unittest.TestCase):
            @classmethod
            def tearDownClass(cls):
                raise RuntimeError('synthetic class teardown error')

            def test_pass(self):
                pass
    ''',
    'ci/nested/__init__.py': '',
    'ci/nested/test_broken.py': 'raise ImportError("synthetic import error")\n',
    'ci/nested/broken_package/__init__.py': 'raise ImportError("synthetic package error")\n',
    'ci/nested/working_package/__init__.py': '''
        import unittest
        class PackageCase(unittest.TestCase):
            def test_package(self):
                self.fail()
    ''',
    'test_single.py': '''
        import unittest
        class SingleCase(unittest.TestCase):
            def test_once(self):
                self.fail()
    ''',
    'test_long.py': f'''
        import unittest
        class LongCase(unittest.TestCase):
            def test_long(self):
                with self.subTest(value='{SECRET}' * 100):
                    self.fail()
    ''',
    'test_multiline.py': r'''
        import unittest
        class MultilineCase(unittest.TestCase):
            def test_multiline(self):
                with self.subTest('one\ntwo\nthree'):
                    self.fail()
    ''',
    'test_inherited.py': '''
        import ci.support
        class InheritedCase(ci.support.BaseCase):
            pass
    ''',
    'ci/support.py': '''
        import unittest
        class BaseCase(unittest.TestCase):
            def test_inherited(self):
                self.fail()
    ''',
    'test_unexpected.py': '''
        import unittest
        from test_single import SingleCase

        class UnexpectedCase(unittest.TestCase):
            @unittest.expectedFailure
            def test_unexpected(self):
                """An optional description for the unexpected success."""
    ''',
    'shadowed.py': '',
    'shadowed/test_public.py': 'class PublicCase:\n    def test_plain(self): pass\n',
    'test_ambiguous.py': 'class PublicCase:\n    def test_plain(self): pass\n',
    'test_ambiguous/__init__.py': 'class PublicCase:\n    def test_plain(self): pass\n',
}
SINGLE = b'FAIL: test_once (test_single.SingleCase.test_once)'
SINGLE_ID = 'FAIL: test_single.SingleCase.test_once'
SINGLE_TOTAL = 'unittest-root failures=1 errors=0'


class RootDiagnosticsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.env = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        cls.run_command(['git', 'init', '-q', '--template='])
        for name, source in SOURCES.items():
            path = cls.root / 'tests' / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(dedent(source), encoding='utf-8')
        (cls.root / 'tests/test_symlink.py').symlink_to('test_single.py')
        (cls.root / 'tests/linked').mkdir()
        (cls.root / 'tests/linked/__init__.py').symlink_to('../ci/nested/__init__.py')
        (cls.root / 'tests/linked/test_public.py').write_text(
            SOURCES['shadowed/test_public.py'], encoding='utf-8',
        )
        cls.run_command(['git', 'add', '--', 'tests'])
        cls.run_command(['git', '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                         'commit', '-qm', 'Synthetic unittest sources'])
        cls.revision = cls.run_command(['git', 'rev-parse', 'HEAD']).stdout.decode().strip()

    @classmethod
    def run_command(cls, argv, *, check=True):
        return subprocess.run(argv, cwd=cls.root, env=cls.env, capture_output=True,
                              check=check, timeout=20)

    def emit(self, pattern):
        result = self.run_command(
            [sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests', '-p', pattern, '-v'],
            check=False,
        )
        self.assertEqual(result.returncode, 1)
        return result.stderr

    def diagnose(self, data, status='1', revision=None):
        log = self.root / 'unittest-root.log.sane'
        log.write_bytes(data)
        result = self.run_command(
            [sys.executable, '-IB', str(DIAGNOSTICS), str(log), status, revision or self.revision],
        )
        self.assertEqual(result.stderr, b'')
        self.assertNotIn(SECRET, result.stdout.decode())
        return result.stdout.decode().splitlines()

    def test_genuine_namespace_package_import_subtests_and_fixtures(self):
        log = self.emit('test_bridge.py')
        self.assertIn(b'Ran 7 tests', log)
        self.assertIn(b'FAILED (failures=5, errors=7)\n', log)
        self.assertIn(SECRET.encode(), log)
        self.assertEqual(self.diagnose(log), [
            'ERROR: setUpClass (ci.test_class_fixtures.ClassSetupCase)',
            'ERROR: tearDownClass (ci.test_class_fixtures.ClassTeardownCase)',
            'ERROR: setUpModule (ci.test_module_setup)',
            'ERROR: tearDownModule (ci.test_module_teardown)',
            'ERROR: ci.test_public.PublicCase.test_subtests',
            'ERROR: unittest.loader._FailedTest.ci.nested.broken_package',
            'ERROR: unittest.loader._FailedTest.ci.nested.test_broken',
            'FAIL: ci.test_public.PublicCase.test_plain',
            'FAIL: ci.test_public.PublicCase.test_subtests',
            'FAIL: ci.test_public.PublicCase.test_subtests',
            'FAIL: ci.test_public.PublicCase.test_subtests',
            'FAIL: ci.nested.working_package.PackageCase.test_package',
            'unittest-root failures=5 errors=7',
        ])

    def test_forged_and_unverified_headers_emit_no_identity(self):
        log = self.emit('test_single.py')
        self.assertIn(OPEN + SINGLE + b'\n', log)
        for header in (
            b'FAIL: test_absent (test_single.SingleCase.test_absent)',
            b'FAIL: test_once (test_single.MissingCase.test_once)',
            b'FAIL: test_other (test_single.SingleCase.test_once)',
            b'FAIL: test_once (../test_single.SingleCase.test_once)',
            b'FAIL: test_once (test_symlink.SingleCase.test_once)',
            b'FAIL: test_plain (shadowed.test_public.PublicCase.test_plain)',
            b'FAIL: test_plain (linked.test_public.PublicCase.test_plain)',
            b'FAIL: test_plain (test_ambiguous.PublicCase.test_plain)',
            b'FAIL: test_inherited (ci.support.BaseCase.test_inherited)',
            SINGLE + b' (malformed)',
            SINGLE + b' [unterminated',
            SINGLE + b' (' + SECRET.encode() + b'=1) extra',
        ):
            with self.subTest(header=header):
                self.assertEqual(self.diagnose(log.replace(OPEN + SINGLE, OPEN + header)), [INCOMPLETE])

    def test_import_and_fixture_headers_require_matching_committed_source(self):
        log = self.emit('test_single.py').replace(b'failures=1', b'errors=1')
        for header in (
            b'ERROR: ci.nested.test_absent (unittest.loader._FailedTest.ci.nested.test_absent)',
            b'ERROR: ci.nested.test_broken (unittest.loader._FailedTest.ci.nested.broken_package)',
            b'ERROR: setUpModule (ci.test_public)',
            b'ERROR: tearDownClass (ci.test_class_fixtures.ClassSetupCase)',
            b'ERROR: tearDownModule (ci.test_module_teardown) (value=1)',
        ):
            with self.subTest(header=header):
                self.assertEqual(self.diagnose(log.replace(OPEN + SINGLE, OPEN + header)), [INCOMPLETE])

    def test_source_is_committed_not_the_worktree(self):
        log = self.emit('test_single.py')
        source = self.root / 'tests/test_single.py'
        self.addCleanup(source.write_bytes, source.read_bytes())
        source.write_text('class DirtyCase:\n    def test_dirty(self): pass\n', encoding='utf-8')
        self.assertEqual(self.diagnose(log), [SINGLE_ID, SINGLE_TOTAL])
        dirty = b'FAIL: test_dirty (test_single.DirtyCase.test_dirty)'
        self.assertEqual(self.diagnose(log.replace(OPEN + SINGLE, OPEN + dirty)), [INCOMPLETE])

    def test_unknown_genuine_headers_cannot_be_compensated(self):
        forged_section = OPEN + SINGLE + b'\n' + CLOSE + b'Synthetic extra record.\n\n'
        for pattern in ('test_long.py', 'test_multiline.py'):
            with self.subTest(pattern=pattern):
                log = self.emit(pattern)
                first_header = log.split(OPEN, 1)[1].splitlines()[0]
                if pattern == 'test_long.py':
                    self.assertGreater(len(first_header), 512)
                else:
                    self.assertIn(b'[one\ntwo\nthree]', log)
                self.assertEqual(self.diagnose(log), [INCOMPLETE])
                summary = log.rindex(CLOSE + b'Ran ')
                compensated = log[:summary] + forged_section + log[summary:]
                self.assertEqual(self.diagnose(compensated), [SINGLE_ID, INCOMPLETE])

    def test_inherited_method_without_a_direct_definition_is_incomplete(self):
        log = self.emit('test_inherited.py')
        self.assertIn(b'FAIL: test_inherited (test_inherited.InheritedCase.test_inherited)', log)
        self.assertEqual(self.diagnose(log), [INCOMPLETE])

    def test_summary_reconciliation_and_status_guards(self):
        log = self.emit('test_single.py')
        summary = log[log.rindex(CLOSE + b'Ran '):]
        self.assertEqual(self.diagnose(log), [SINGLE_ID, SINGLE_TOTAL])
        for invalid in (log + summary, log + summary[:-1], log[:-1]):
            self.assertEqual(self.diagnose(invalid), [INCOMPLETE])
        for invalid in (
            log.replace(b'failures=1', b'failures=2'),
            log.replace(b'failures=1', b'failures=1, failures=1'),
            log.replace(b'failures=1)', b'failures=1'),
            log + OPEN + SINGLE + b'\n' + CLOSE,
            log[:log.index(OPEN)] + OPEN + SINGLE + b'\n' + summary,
        ):
            with self.subTest(invalid=invalid[-100:]):
                self.assertEqual(self.diagnose(invalid)[-1], INCOMPLETE)
        for status in ('0', '2', '124', '137'):
            self.assertEqual(self.diagnose(log, status=status), [INCOMPLETE])
        self.assertEqual(self.diagnose(log, revision='HEAD'), [INCOMPLETE])

    def test_genuine_unexpected_success_with_a_failure_preserves_failure_count(self):
        log = self.emit('test_unexpected.py')
        self.assertIn(b'FAILED (failures=1, unexpected successes=1)\n', log)
        self.assertEqual(self.diagnose(log), [SINGLE_ID, SINGLE_TOTAL])


if __name__ == '__main__':
    unittest.main()
