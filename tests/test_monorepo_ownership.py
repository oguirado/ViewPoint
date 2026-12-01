"""Ownership changes must preserve root refusals and delegate only declared trees."""
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from tools.ownership import root_owned_paths
from tools import router_index, route_docs
from test_kill_guard import _fixture_git_index, _first_party, kill_by_name_hits
from test_net_scope import tracked_network_hits
import test_hygiene as hygiene

ROOT = Path(__file__).resolve().parents[1]


class OwnershipTests(unittest.TestCase):
    def fixture(self, root, sources):
        manifest = (ROOT / 'OWNERSHIP.json').read_text()
        _fixture_git_index(root, {'OWNERSHIP.json': manifest, **sources})

    def test_root_violation_must_fail_and_component_is_delegated(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bad = '# p' + 'kill worker\nargv = ' + repr(['n' + 'et', 'do' + 'wn']) + '\n'
            self.fixture(root, {'owned.py': bad,
                                'components/wender-agent/foreign.py': bad})
            self.assertEqual(kill_by_name_hits(root), ['owned.py:1'])
            self.assertEqual(tracked_network_hits(root), ['owned.py:2'])
            self.assertEqual(list(_first_party(root, '.py')), [root / 'owned.py'])
            self.assertNotIn('components/wender-agent/foreign.py', router_index.tracked_paths(root))
            self.assertNotIn('components/wender-agent/foreign.py', route_docs.tracked(root))
            privacy = hygiene.PrivacySweepTests()
            with patch('test_hygiene.REPO_ROOT', root):
                paths = privacy._tracked_files()
                self.assertEqual(privacy._sweep(paths, b'pk' + b'ill'), [str(root / 'owned.py')])
            # The same violating bytes survive only across the component boundary.
            (root / 'owned.py').write_text('pass\n')
            self.assertEqual(kill_by_name_hits(root), [])
            self.assertEqual(tracked_network_hits(root), [])

    def test_component_document_does_not_enter_root_index(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root, {'owned.md': '# Owned\n',
                                'components/vision-engine/foreign.md': '# Foreign\n'})
            self.assertEqual(route_docs.markdown_files(root), ['owned.md'])

    def test_missing_invalid_and_unknown_ownership_must_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = 'components/wender-agent/source.py'
            with self.assertRaises(ValueError):
                root_owned_paths(root, [path])
            for data in ({}, {'schema': 'viewpoint.ownership.v1', 'root': 'ViewPoint',
                             'components': {'tests/': 'wender-agent'}}):
                (root / 'OWNERSHIP.json').write_text(json.dumps(data))
                with self.assertRaises(ValueError):
                    root_owned_paths(root, [path])
            self.fixture(root, {})
            with self.assertRaisesRegex(ValueError, 'undeclared component'):
                root_owned_paths(root, ['components/new/source.py'])

    def test_root_symlink_refusal_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root, {'owned.py': 'pass\n'})
            (root / 'owned.py').unlink()
            (root / 'owned.py').symlink_to('OWNERSHIP.json')
            with self.assertRaisesRegex(router_index.RouterError, 'symlink refused'):
                router_index._safe_read(root, 'owned.py')

    def test_tracked_relative_symlink_is_recorded_as_its_link(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _fixture_git_index(root, {'owned.py': 'pass\n'}, {'alias.py': 'owned.py'})
            links = router_index.tracked_symlinks(root)
            self.assertEqual(links, frozenset({'alias.py'}))
            # The link text is routed; the target's bytes are never opened.
            self.assertEqual(router_index._safe_read(root, 'alias.py', links=links), b'owned.py')

    def test_absolute_symlink_target_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            # The target resolves inside the repository, so only the absolute
            # target itself can refuse this link.
            _fixture_git_index(root, {'owned.py': 'pass\n'},
                               {'abs.py': str(root / 'owned.py')})
            links = router_index.tracked_symlinks(root)
            self.assertEqual(links, frozenset({'abs.py'}))
            with self.assertRaisesRegex(router_index.RouterError, 'symlink refused'):
                router_index._safe_read(root, 'abs.py', links=links)

    def test_escaping_symlink_target_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root.parent / (root.name + '-outside.py')
            outside.write_text('pass\n')
            try:
                _fixture_git_index(root, {}, {'escape.py': '../' + outside.name})
                links = router_index.tracked_symlinks(root)
                self.assertEqual(links, frozenset({'escape.py'}))
                # The target exists, so containment is what refuses it.
                with self.assertRaisesRegex(router_index.RouterError, 'symlink refused'):
                    router_index._safe_read(root, 'escape.py', links=links)
            finally:
                outside.unlink()

    def test_symlink_the_manifest_records_as_a_regular_file_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _fixture_git_index(root, {'owned.py': 'pass\n', 'alias.py': 'pass\n'})
            (root / 'alias.py').unlink()
            (root / 'alias.py').symlink_to('owned.py')
            links = router_index.tracked_symlinks(root)
            self.assertEqual(links, frozenset())
            with self.assertRaisesRegex(router_index.RouterError, 'symlink refused'):
                router_index._safe_read(root, 'alias.py', links=links)

    def test_symlinked_ancestor_is_refused_for_a_leaf_that_git_records_as_a_link(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _fixture_git_index(root, {'real/leaf.py': 'pass\n', 'link/leaf.py': 'pass\n'})
            (root / 'link' / 'leaf.py').unlink()
            (root / 'link').rmdir()
            (root / 'link').symlink_to('real')
            links = frozenset({'link/leaf.py'})
            with self.assertRaisesRegex(router_index.RouterError, 'symlink refused'):
                router_index._safe_read(root, 'link/leaf.py', links=links)

    def test_link_repointed_during_validation_cannot_publish_escaping_text(self):
        """A link swapped mid-validation may refuse; it may never publish unchecked text.

        The control has three legs. Two are synchronized by construction: the
        link is installed pointing at the in-root file and one read must accept
        the exact link text; the link is then repointed at a relative target
        that escapes and one read must refuse. The third leg repoints the link
        from a thread while a reader validates, and asserts only the invariant:
        every accepted read decodes to a relative target that resolves inside
        the repository, so a schedule that observes one state or the other
        cannot fail correct code. The production filesystem path is the one
        under test throughout; nothing is patched.
        """
        depth = 20
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            outside = root.parent / (root.name + '-outside.py')
            outside.write_bytes(b'pass\n')
            nest = '/'.join('d%d' % index for index in range(depth))
            rel = nest + '/alias.py'
            try:
                _fixture_git_index(root, {nest + '/owned.py': 'pass\n'}, {rel: 'owned.py'})
                links = frozenset({rel})
                link = root / rel
                safe, escape = 'owned.py', '../' * (depth + 1) + outside.name
                root_real = root.resolve()

                def repoint(target):
                    staging = link.parent / '.alias-next'
                    staging.symlink_to(target)
                    os.replace(staging, link)

                repoint(safe)
                self.assertEqual(router_index._safe_read(root, rel, links=links), b'owned.py')
                repoint(escape)
                with self.assertRaisesRegex(router_index.RouterError, 'symlink refused'):
                    router_index._safe_read(root, rel, links=links)

                repoint(safe)
                stop = threading.Event()
                failures = []

                def swap():
                    index = 0
                    try:
                        while not stop.is_set():
                            staging = link.parent / ('.alias-%d' % index)
                            staging.symlink_to(safe if index % 2 else escape)
                            os.replace(staging, link)
                            index += 1
                    except OSError as exc:
                        failures.append(exc)

                worker = threading.Thread(target=swap, daemon=True)
                worker.start()
                accepted = []
                try:
                    for _ in range(200):
                        try:
                            accepted.append(router_index._safe_read(root, rel, links=links))
                        except router_index.RouterError:
                            continue
                finally:
                    stop.set()
                    worker.join(timeout=30)
                self.assertEqual(failures, [])
                self.assertFalse(worker.is_alive())
                for text in accepted:
                    target = os.fsdecode(text)
                    self.assertFalse(os.path.isabs(target), target)
                    self.assertTrue(link.parent.joinpath(target).resolve().is_relative_to(root_real),
                                    target)
            finally:
                outside.unlink()

    def test_repository_vision_entry_point_routes_as_a_link(self):
        links = router_index.tracked_symlinks(ROOT)
        self.assertIn('tools/vis-skill/vision', links)
        self.assertEqual(router_index._safe_read(ROOT, 'tools/vis-skill/vision', links=links),
                         b'vis')
