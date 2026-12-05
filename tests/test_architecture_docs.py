"""Execute architecture runbook blocks with disposable inputs and host boundaries."""

import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import build_architecture_evidence as evidence
from check_laws import EMAIL, NAME

RUNBOOKS = ROOT / 'docs/runbooks'
FENCE = chr(96) * 3
BLOCK = re.compile(r'^' + FENCE + r'bash[ \t]*\n(.*?)^' + FENCE + r'[ \t]*$',
                   re.MULTILINE | re.DOTALL)
GIT_IDENTITY = {'GIT_AUTHOR_NAME': NAME, 'GIT_AUTHOR_EMAIL': EMAIL,
                'GIT_COMMITTER_NAME': NAME, 'GIT_COMMITTER_EMAIL': EMAIL}



def blocks(name):
    result = BLOCK.findall((RUNBOOKS / (name + '.md')).read_text(encoding='utf-8'))
    if not result:
        raise ValueError(f'{name}: no executable Bash blocks')
    return result


def _refusal(code, reason, retry_after=None, next_command=None):
    return {'code': code, 'reason': reason, 'retry_after': retry_after, 'retry_on': None,
            'outcome': 'refused', 'next_command': next_command, 'run': None}


def _emit_refusal(refusal):
    print(json.dumps(refusal, separators=(',', ':')), file=sys.stderr)
    return 1


def json_lines(text):
    rows = []
    for line in text.split('\n'):
        if len(line.encode('utf-8')) > 64 * 1024:
            raise ValueError('JSON line exceeds 64KiB')
        if line.startswith('{'):
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f'JSON line decode failed: {exc}') from exc
    return rows


def recovery_fixture(scratch):
    from test_b5_g02_private_runtime import StoppedAuthorityRecoveryTests, SPEC
    fixture = StoppedAuthorityRecoveryTests()
    fixture.bootstrap = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(fixture.bootstrap)
    fixture.stack = scratch / 'stack'
    fixture.receipts = fixture.stack / 'receipts'
    fixture.receipt = fixture.receipts / 'g02-abcdefgh'
    fixture.unit = 'b5-g02-abcdef12.service'
    fixture.host = fixture.unit.removesuffix('.service')
    fixture.run_idtime = scratch / fixture.host
    fixture.claim = fixture.receipts / '.g02-admission/active.json'
    fixture.ledger = fixture.receipt / 'cli/LIVE_LINES.jsonl'
    return fixture


def private_entry(scratch, args):
    fixture = recovery_fixture(scratch)
    runtime = fixture.bootstrap

    # Only the recovery and RAM runbooks use the Python command shim.
    if args[:1] not in (['--status'], ['--recover']):
        return _emit_refusal(_refusal(
            'ARCH_FIXTURE_UNSUPPORTED_ARGS',
            'The recovery fixture cannot launch a desk.',
            next_command={'argv': ['bash', 'docs/b5/G02_RUN.sh', '--private', '--status', '<receipt>'],
                          'scope': 'diagnostic'}))

    raw = os.environ.get('ARCH_SHM_PERCENT')
    try:
        used = int(raw) if raw is not None else -1
    except ValueError:
        used = -1
    if not 0 <= used <= 100:
        return _emit_refusal(_refusal(
            'ARCH_FIXTURE_BAD_SHM_SAMPLE',
            'The recovery fixture requires a numeric shared-memory sample in 0..100.'))

    open_path = Path.open
    statvfs = os.statvfs

    def open_host_sample(path, *args, **kwargs):
        try:
            if Path(path) == Path('/proc/meminfo'):
                path = scratch / 'meminfo'
        except (TypeError, ValueError):
            pass
        return open_path(path, *args, **kwargs)

    def shared_memory_sample(path):
        try:
            if Path(path) != Path('/dev/shm'):
                return statvfs(path)
        except (TypeError, ValueError):
            return statvfs(path)
        return os.statvfs_result((4096, 4096, 100, 100 - used, 100 - used, 0, 0, 0, 0, 255))

    def host_service(unit, stack, receipt, run_dir, action, parts, *, log):
        if action != 'recover':
            _emit_refusal(_refusal(
                'ARCH_FIXTURE_UNSUPPORTED_ACTION',
                f'Unexpected host service action: {action}.',
                next_command={'argv': ['bash', 'docs/b5/G02_RUN.sh', '--private', '--recover', '<receipt>'],
                              'scope': 'diagnostic'}))
            raise SystemExit(1)
        with (scratch / 'service.jsonl').open('a') as book:
            book.write(json.dumps({'action': action, 'parts': parts}) + '\n')
        return fixture.adopted_authority(unit, stack, receipt, run_dir, action, parts, log=log)

    with (patch.object(runtime, 'stack_root', return_value=fixture.stack),
          patch.object(runtime, 'runtime_path', side_effect=lambda unit: scratch / unit.removesuffix('.service')),
          patch.object(runtime, 'transient', side_effect=host_service),
          patch.object(runtime, 'quiescent_unit', return_value='not-found/inactive'),
          patch.object(runtime, 'wait_for_quiescent_unit', return_value=True),
          patch.object(Path, 'open', open_host_sample),
          patch.object(os, 'statvfs', shared_memory_sample),
          patch.object(sys, 'argv', [str(runtime.__file__), *args])):
        return runtime.main()


def ram_entry(args):
    import mv_ram_admission as ram
    original = ram.reclaim
    mode = os.environ.get('ARCH_SCENARIO')
    if mode not in ('dead', 'alive', 'unknown'):
        return _emit_refusal(_refusal(
            'ARCH_SCENARIO_INVALID',
            'ARCH_SCENARIO must be dead, alive or unknown.',
            next_command={'argv': ['python3', '-B', 'tools/mv_ram_admission.py', 'reclaim', '--dry-run'],
                          'scope': 'diagnostic'}))

    class Inventory:
        def absent(self):
            return None if mode == 'unknown' else True

    def reclaim(path, apply=False):
        if apply:
            _emit_refusal(_refusal(
                'ARCH_FIXTURE_NOT_DRY_RUN',
                'runbook did not request dry run.',
                next_command={'argv': ['python3', '-B', 'tools/mv_ram_admission.py', 'reclaim', '--dry-run'],
                              'scope': 'diagnostic'}))
            raise SystemExit(1)
        return original(path, apply, Inventory(), lambda _pid: mode != 'alive')

    with (patch.object(ram, 'HOST_PROC', Path(os.environ['ARCH_FIXTURE']) / 'proc'),
          patch.object(ram, 'reclaim', side_effect=reclaim)):
        return ram.main(args)


class RunbookTests(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='architecture-docs-')))
        self.env = dict(os.environ, **GIT_IDENTITY)
        self.env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_PAGER='cat', PYTHONDONTWRITEBYTECODE='1')

    def command(self, argv, cwd=ROOT, rc=0, **env):
        result = subprocess.run(argv, cwd=cwd, env={**self.env, **env},
                                capture_output=True, text=True, timeout=180)
        note = f'{shlex.join(argv)} -> {result.returncode}'
        self.assertEqual(result.returncode, rc, f'{note}\n{result.stdout[-3000:]}\n{result.stderr[-3000:]}')
        print(note)
        return result

    def shell(self, block, cwd=ROOT, rc=0, prefix='', **env):
        return self.command(['bash', '-eu', '-o', 'pipefail', '-c', prefix + block], cwd, rc, **env)

    def shims(self, scratch):
        bindir = self.temp / 'bin'
        bindir.mkdir(exist_ok=True)
        helper = shlex.quote(str(Path(__file__).resolve()))
        python = shlex.quote(sys.executable)
        private_runtime = shlex.quote(str(ROOT / 'docs/b5/g02_private_runtime.py'))
        (bindir / 'python3').write_text(
            '#!/bin/bash\nset -eu\n'
            'test "$1" = -B\ncase "$2" in\n'
            f'  docs/b5/g02_private_runtime.py|{private_runtime}) shift 2; exec {python} -B {helper} private "$@" ;;\n'
            f'  tools/mv_ram_admission.py) shift 2; exec {python} -B {helper} ram "$@" ;;\n'
            '  *) exit 98 ;;\nesac\n')
        for path in bindir.iterdir():
            path.chmod(0o700)
        return dict(PATH=str(bindir) + os.pathsep + os.environ['PATH'], ARCH_FIXTURE=str(scratch))

    def test_recover_private_run(self):
        status, recover, verify = blocks('recover-private-run')
        fixture = recovery_fixture(self.temp)
        fixture.receipt.mkdir(mode=0o700, parents=True)
        fixture.stopped_authority()
        (self.temp / 'meminfo').write_text('MemAvailable: 67108864 kB\n', encoding='ascii')
        env = self.shims(self.temp) | {'R': str(fixture.receipt), 'ARCH_SHM_PERCENT': '60'}
        initial = json_lines(self.shell(status, rc=1, **env).stderr)[-1]
        self.assertEqual((initial['code'], initial['retry_after'], initial['custody']),
                         ('G02_AUTHORITY_UNSETTLED', None, 'retained'))
        self.assertIn('reason', initial)
        self.assertEqual(initial['next_command']['argv'][-2:], ['--recover', env['R']])
        attempt = fixture.receipt / 'cli/journal' / f'desk-{fixture.run_id}/attempt.json'
        original = attempt.read_bytes()
        mismatched = json.loads(original)
        mismatched['ledger']['inode'] = str(int(mismatched['ledger']['inode']) + 1)
        fixture.record(attempt, mismatched)
        mismatched_bytes = attempt.read_bytes()
        refused = json_lines(self.shell(recover, rc=1, **env).stderr)[-1]
        self.assertEqual((refused['code'], refused['retry_after']),
                         ('G02_RECOVERY_EVIDENCE_INCONSISTENT', None))
        self.assertIn('reason', refused)
        self.assertEqual(attempt.read_bytes(), mismatched_bytes)
        diagnostic = refused['next_command']['argv']
        self.assertEqual(diagnostic[-2:], ['--status', env['R']])
        retained = json_lines(self.command(diagnostic, rc=1, **env).stderr)[-1]
        self.assertEqual((retained['receipts'], retained['custody']), (env['R'], 'retained'))
        self.assertIn('code', retained)
        self.assertIn('next_command', retained)
        service = self.temp / 'service.jsonl'
        self.assertFalse(service.exists())
        attempt.write_bytes(original)
        over_limit = self.shell(recover, rc=1, **(env | {'ARCH_SHM_PERCENT': '61'}))
        denied = json_lines(over_limit.stderr)[-1]
        self.assertEqual(denied['code'], 'G02_HOST_LIMIT')
        self.assertFalse(service.exists())
        self.assertTrue(fixture.claim.is_file())
        self.assertEqual(attempt.read_bytes(), original)
        retry = self.command(initial['next_command']['argv'], **env)
        rows = json_lines(retry.stdout)
        self.assertEqual(rows[0]['adopts_invocation_id'], fixture.adopted)
        self.assertTrue(next(row for row in rows if row['stage'] == 'admission_claim')['released'])
        self.assertFalse(fixture.claim.exists())
        self.assertEqual(fixture.bootstrap.ledger_open_runs(fixture.ledger), set())
        final = json_lines(self.shell(verify, **env).stdout)[-1]
        self.assertEqual((final['settled'], final['open_runs'], final['reservations'], final['evidence']),
                         (True, 0, 0, True))
        before = {path.name: path.read_bytes() for path in fixture.receipt.iterdir() if path.is_file()}
        self.shell(recover, **env)
        self.assertEqual(len(json_lines(service.read_text())), 1)
        self.assertEqual({path.name: path.read_bytes() for path in fixture.receipt.iterdir() if path.is_file()}, before)
        self.assertEqual(fixture.bootstrap.ledger_open_runs(fixture.ledger), set())
        repeated = json_lines(self.shell(verify, **env).stdout)[-1]
        self.assertEqual((repeated['settled'], repeated['open_runs'], repeated['reservations']),
                         (True, 0, 0))
        self.assertFalse(fixture.claim.exists())

    def test_recovery_fixture_guards(self):
        status, recover, _ = blocks('recover-private-run')
        fixture = recovery_fixture(self.temp)
        fixture.receipt.mkdir(mode=0o700, parents=True)
        fixture.stopped_authority()
        (self.temp / 'meminfo').write_text('MemAvailable: 67108864 kB\n', encoding='ascii')
        env = self.shims(self.temp) | {'R': str(fixture.receipt), 'ARCH_SHM_PERCENT': '60'}
        for label, kwargs, code in (
                ('bad-args', {'args': 'cli'}, 'ARCH_FIXTURE_UNSUPPORTED_ARGS'),
                ('bad-shm', {'ARCH_SHM_PERCENT': 'oops'}, 'ARCH_FIXTURE_BAD_SHM_SAMPLE'),
                ('neg-shm', {'ARCH_SHM_PERCENT': '-1'}, 'ARCH_FIXTURE_BAD_SHM_SAMPLE'),
                ('over-shm', {'ARCH_SHM_PERCENT': '101'}, 'ARCH_FIXTURE_BAD_SHM_SAMPLE'),
                ('empty-shm', {'ARCH_SHM_PERCENT': ''}, 'ARCH_FIXTURE_BAD_SHM_SAMPLE')):
            if label == 'bad-args':
                result = self.command([sys.executable, '-B', str(Path(__file__).resolve()), 'private', 'cli'],
                                      rc=1, **env)
                refusal = json.loads(result.stderr)
                self.assertEqual(refusal['code'], code)
                continue
            result = self.shell(status, rc=1, **(env | kwargs))
            self.assertEqual(result.stdout, '')
            refusal = json.loads(result.stderr)
            self.assertEqual(refusal['code'], code)
            self.assertTrue(refusal['reason'])
            self.assertIsNone(refusal['retry_after'])
            self.assertIn('next_command', refusal)
        for command in (status, recover):
            missing = self.shell(command, rc=1, prefix='unset ARCH_SHM_PERCENT\n', **env)
            self.assertEqual(missing.stdout, '')
            self.assertEqual(json.loads(missing.stderr)['code'], 'ARCH_FIXTURE_BAD_SHM_SAMPLE')
        self.assertFalse((self.temp / 'service.jsonl').exists())
        for scenario in ('bogus', ''):
            result = self.shell(blocks('diagnose-ram-admission')[0], rc=1, **env, ARCH_SCENARIO=scenario)
            refusal = json_lines(result.stderr)[-1]
            self.assertEqual(refusal['code'], 'ARCH_SCENARIO_INVALID')
        admissions = self.temp / 'guards-admissions'
        admissions.mkdir(mode=0o700)
        (self.temp / 'proc').mkdir(mode=0o700, exist_ok=True)
        ram_env = env | {'ARCH_SCENARIO': 'dead', 'MV_RAM_ADMISSION_DIR': str(admissions)}
        not_dry = self.command(['python3', '-B', 'tools/mv_ram_admission.py', 'reclaim', '--apply'],
                               rc=1, **ram_env)
        self.assertEqual(not_dry.stdout, '')
        refusal = json.loads(not_dry.stderr)
        self.assertEqual(refusal['code'], 'ARCH_FIXTURE_NOT_DRY_RUN')
        self.assertEqual(refusal['next_command']['argv'][-2:], ['reclaim', '--dry-run'])
        self.assertEqual(self.command(refusal['next_command']['argv'], **ram_env).stdout, '')

    def test_qualify_private_desk(self):
        launch, cu, status = blocks('qualify-private-desk')
        repo = self.temp / 'checkout'
        runner = repo / 'docs/b5'
        runner.mkdir(parents=True)
        for name in ('G02_RUN.sh', 'g02_private_runtime.py'):
            shutil.copyfile(ROOT / 'docs/b5' / name, runner / name)

        # The only shim implements the outer user's systemd scope. It refuses
        # service launches, then execs the actual documented command.
        bindir = self.temp / 'bin'
        bindir.mkdir()
        scope = bindir / 'systemd-run'
        scope.write_text(
            '#!/bin/bash\nset -eu\n'
            'test "$1 $2 $3 $4 $5 $6" = "--user --scope -p MemoryHigh=6G -p MemoryMax=8G"\n'
            'shift 6\nif [[ "$1" == -- ]]; then shift; fi\nexec "$@"\n')
        scope.chmod(0o700)
        env = {'PATH': str(bindir) + os.pathsep + os.environ['PATH'],
               'G02_CU_VM_EVIDENCE': str(self.temp)}

        # The actual launcher requires a qualified private stack before it
        # can import service dependencies or prepare admission. Outside the
        # product checkout, no enrolled stack or private service is in scope.
        self.assertFalse(any((parent / 'b5-private-stack/layer-proof-1202-head/setup.json').is_file()
                             for parent in repo.parents))
        for command in (launch, cu):
            result = self.shell(command, repo, rc=1, **env)
            self.assertEqual(result.stdout, '')
            refusal = json.loads(result.stderr)
            self.assertEqual(refusal['code'], 'G02_PRIVATE_PACKAGE_UNAVAILABLE')
            self.assertEqual(refusal['reason'], 'A unique qualified private package is required.')
            self.assertIsNone(refusal['retry_after'])
            self.assertEqual(refusal['next_command']['argv'],
                             ['bash', str(runner / 'G02_RUN.sh'), '--private', 'cli', 'mcp'])

        unknown = self.shell(status, repo, rc=1, **env, R=str(self.temp / 'g02-missing0'))
        refusal = json.loads(unknown.stderr)
        self.assertEqual(refusal['code'], 'G02_RECOVERY_UNBOUND')
        self.assertEqual(refusal['reason'], 'The path does not identify a private cycle receipt.')
        self.assertIsNone(refusal['retry_after'])
        self.assertEqual(refusal['next_command']['argv'], ['bash', str(runner / 'G02_RUN.sh'), '--private', 'cli'])
        # Execute every refusal's next_command in the same env: qualification
        # refuses again with the same code (no progress without a stack).
        for payload in (json.loads(self.shell(launch, repo, rc=1, **env).stderr),
                        json.loads(self.shell(cu, repo, rc=1, **env).stderr)):
            retry = self.command(payload['next_command']['argv'], repo, rc=1, **env)
            self.assertEqual(json.loads(retry.stderr)['code'], 'G02_PRIVATE_PACKAGE_UNAVAILABLE')

    def test_qualify_refusal_precedes_authority_import(self):
        # CONT3: the package check precedes the rfc8785 import. A trap module
        # that raises on import proves the refusal needs no import.
        launch, cu, _ = blocks('qualify-private-desk')
        repo = self.temp / 'trap-checkout'
        runner = repo / 'docs/b5'
        runner.mkdir(parents=True)
        for name in ('G02_RUN.sh', 'g02_private_runtime.py'):
            shutil.copyfile(ROOT / 'docs/b5' / name, runner / name)
        trapdir = self.temp / 'trap'
        trapdir.mkdir()
        (trapdir / 'rfc8785.py').write_text('raise AssertionError("rfc8785 import attempted")\n')
        bindir = self.temp / 'bin'
        bindir.mkdir(exist_ok=True)
        scope = bindir / 'systemd-run'
        scope.write_text(
            '#!/bin/bash\nset -eu\n'
            'test "$1 $2 $3 $4 $5 $6" = "--user --scope -p MemoryHigh=6G -p MemoryMax=8G"\n'
            'shift 6\nif [[ "$1" == -- ]]; then shift; fi\nexec "$@"\n')
        scope.chmod(0o700)
        env = {'PATH': str(bindir) + os.pathsep + os.environ['PATH'],
               'PYTHONPATH': str(trapdir), 'G02_CU_VM_EVIDENCE': str(self.temp)}
        for command in (launch, cu):
            trapped = self.shell(command, repo, rc=1, **env)
            self.assertEqual(trapped.stdout, '')
            refusal = json.loads(trapped.stderr)
            self.assertEqual((refusal['code'], refusal['retry_after']),
                             ('G02_PRIVATE_PACKAGE_UNAVAILABLE', None))
            self.assertEqual(refusal['reason'], 'A unique qualified private package is required.')
            self.assertIn('next_command', refusal)
        # G3: live-only coverage names its dedicated runner explicitly.
        runbook = (RUNBOOKS / 'qualify-private-desk.md').read_text(encoding='utf-8')
        for token in ('tests/test_b5_g02_frame_checks.py', 'tests/test_b5_g02_capacity_settlement.py',
                      'dedicated runner', 'live qualification'):
            self.assertIn(token, runbook)

    def test_diagnose_ram_admission(self):
        reclaim, status = blocks('diagnose-ram-admission')
        admissions = self.temp / 'admissions'
        admissions.mkdir(mode=0o700)
        (self.temp / 'proc').mkdir(mode=0o700)
        from test_mv_ram_admission import NAME
        entry = admissions / NAME
        entry.touch(mode=0o600)
        before = entry.read_bytes(), entry.stat().st_ino
        env = self.shims(self.temp) | {'MV_RAM_ADMISSION_DIR': str(admissions)}
        for scenario, expected in (('dead', 'would_remove'), ('unknown', 'keep'), ('alive', 'keep')):
            rows = json_lines(self.shell(reclaim, **env, ARCH_SCENARIO=scenario).stdout)
            self.assertEqual([row['action'] for row in rows], [expected])
            self.assertEqual((entry.read_bytes(), entry.stat().st_ino), before)
        fixture = recovery_fixture(self.temp)
        fixture.receipt.mkdir(mode=0o700, parents=True)
        fixture.stopped_authority()
        refused = json_lines(self.shell(status, rc=1, **env, R=str(fixture.receipt),
                                        ARCH_SHM_PERCENT='60').stderr)[-1]
        self.assertEqual(refused['custody'], 'retained')
        self.assertTrue(fixture.claim.is_file())

    def test_validate_measurement(self):
        (check,) = blocks('validate-measurement')
        inputs = ROOT / 'components/measurement-engine/tools/sink_fixtures'
        good = json.loads(self.shell(check, RUN_DIR=str(inputs / 'good')).stdout)
        self.assertEqual(good, {'ok': True, 'findings': []})
        bad = json.loads(self.shell(check, rc=1, RUN_DIR=str(inputs / 'bad/CORR_LANE')).stdout)
        self.assertIs(bad['ok'], False)
        self.assertEqual({(row['code'], row['file'], row['line']) for row in bad['findings']},
                         {('CORR_LANE', 'core.serve/sink-run.jsonl', 2)})

    def test_json_lines_byte_bound(self):
        euro = '{"t":"' + '€' * 30008 + '"}'
        self.assertTrue(len(euro) <= 64 * 1024 < len(euro.encode('utf-8')))
        with self.assertRaises(ValueError):
            json_lines(euro)
        prefix, suffix = '{"t":"', '"}'
        wrapper_size = len((prefix + suffix).encode('utf-8'))
        boundary = prefix + 'a' * (64 * 1024 - wrapper_size) + suffix
        self.assertEqual(len(boundary.encode('utf-8')), 64 * 1024)
        self.assertEqual(len(json_lines(boundary)), 1)
        with self.assertRaises(ValueError):
            json_lines(boundary + 'x')

    def index_fixture(self, directory):
        directory.mkdir()
        shutil.copyfile(ROOT / '.gitignore', directory / '.gitignore')
        (directory / 'catalogue/router').mkdir(parents=True)
        for rel in ('tools/rebuild_monorepo_indexes.py', 'tools/route_docs.py', 'tools/router_index.py',
                    'tools/ownership.py', 'route/route_query.py'):
            target = directory / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, target)
        shutil.copytree(ROOT / 'router/kit', directory / 'router/kit',
                        ignore=shutil.ignore_patterns('tests', '*.md', '__pycache__'))
        (directory / 'router/index').mkdir()
        (directory / 'router/index/SHA256SUMS').write_text('0' * 64 + '  catalogue/nodes.jsonl\n')
        (directory / 'route/docs.jsonl').touch()
        (directory / 'route/manifest.json').write_text('{"skip":"^route/"}\n')
        (directory / 'route/study').mkdir()
        (directory / 'docs/runbooks').mkdir(parents=True)
        page = directory / 'docs/runbooks/recover-private-run.md'
        page.write_bytes((RUNBOOKS / 'recover-private-run.md').read_bytes())
        witness = directory / 'claim.py'
        witness.write_text('def recover():\n    return "settled"\n')
        doc = evidence.route_docs.file_nodes(page.relative_to(directory).as_posix(), page.read_bytes())[1]
        doc_cite = evidence.route_cite(doc['path'], doc['sha256'], doc['start'], doc['end'])
        source = witness.read_bytes()
        row = dict(l='dossier', f='docs/runbooks', k='purpose',
                   t='Recover an unsettled private run by checking status and recovering the original receipt.',
                   s=[doc_cite, evidence.route_cite(witness.name, evidence.digest(source), 0, len(source))])
        (directory / 'route/study/architecture.jsonl').write_text(json.dumps(row) + '\n')
        return page, witness

    def test_refresh_architecture_indexes(self):
        stage, rebuild, query, show = blocks('refresh-architecture-indexes')
        repo = self.temp / 'repo'
        page, source = self.index_fixture(repo)
        self.command(['git', 'init', '-q'], repo)
        ignored = repo / 'docs/untracked.md'
        self.command(['git', 'add', '.'], repo)
        self.command(['git', 'commit', '-qm', 'docs: Create index fixture'], repo)
        ignored.write_text('# Excluded fixture\n')
        self.shell(stage, repo, prefix='REVIEWED_INPUTS=(docs/runbooks/recover-private-run.md route/study/architecture.jsonl)\n')
        built = self.shell(rebuild, repo)
        self.assertIn('ROUTE_OK', built.stdout)
        self.assertIn('METAVIEWER_ROUTER_COVERAGE 100%', built.stdout)
        manifest = json.loads((repo / 'route/manifest.json').read_text())
        self.assertNotIn('built_on', manifest['docs'])
        lock = 'router/index/.refresh.lock'
        self.assertTrue((repo / lock).is_file())
        self.command(['git', 'check-ignore', '--quiet', lock], repo)
        self.assertNotIn(lock, self.command(['git', 'status', '--porcelain', '--untracked-files=all'], repo).stdout)
        rows = [json.loads(line) for line in (repo / 'route/docs.jsonl').read_text().splitlines()]
        self.assertNotIn('docs/untracked.md', {row['path'] for row in rows})
        self.command(['git', 'add', '-A'], repo)
        self.shell(stage, repo, prefix='REVIEWED_INPUTS=(docs/untracked.md)\n')
        self.shell(rebuild, repo)
        rows = [json.loads(line) for line in (repo / 'route/docs.jsonl').read_text().splitlines()]
        self.assertIn('docs/untracked.md', {row['path'] for row in rows})
        shortlisted = json.loads(self.shell(query, repo).stdout)
        if isinstance(shortlisted, dict):
            shortlisted = shortlisted['rows']
        hit = next(row for row in shortlisted
                   if row.get('ref', '').startswith(page.relative_to(repo).as_posix() + '#'))
        self.assertEqual(hit['state'], 'FRESH')
        section = json.loads(self.shell(show, repo, REF=hit['ref']).stdout)['code']
        self.assertIn('--status', section)
        self.assertIn('--recover', section)
        pack = ['python3', '-B', 'route/route_query.py', 'pack']
        question = 'Recover the original receipt for a private run with unsettled custody'
        fresh = json.loads(self.command([*pack, question, '--k', '3'], repo).stdout)
        self.assertEqual(fresh['rows'][0]['state'], 'FRESH')
        self.assertEqual(fresh['rows'][0]['sources'][0]['line'], 1)
        source.write_text('def recover():\n    return "refused"\n')
        result = self.shell(rebuild, repo, rc=1)
        self.assertIn('E_STUDY_SPAN', result.stdout)
        for ask in (question, 'How do I launch interplanetary hyperdrive capsules?'):
            abstention = json.loads(self.command([*pack, ask, '--k', '3'], repo).stdout)
            self.assertEqual(abstention['rows'], [])
            self.assertIn('abstain', abstention)

    def test_rc3_release_preflight(self):
        resolve, intake, laws, baseline, privacy, scanner, indexes, live_evidence = blocks('rc3-release-preflight')
        repo = self.temp / 'repo'
        self.index_fixture(repo)
        fixture = ROOT / 'tests/fixtures/secrets'
        sys.path.insert(0, str(fixture))
        try:
            import gate
            from test_gate import _finding, _token_prefix, _token_suffix, _write_stub
        finally:
            sys.path.remove(str(fixture))
        for rel in ('tools/check_laws.py', 'tools/check_public.sh', '.github/workflows/secrets.yml',
                    'tests/fixtures/secrets/gate.py'):
            target = repo / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, target)
        self.command(['git', 'init', '-q'], repo)
        # Borrow the immutable fixture ancestor without populating its working tree.
        objects = self.command(['git', 'rev-parse', '--git-path', 'objects']).stdout.strip()
        alternates = repo / '.git/objects/info/alternates'
        alternates.write_text(str((ROOT / objects).resolve()) + '\n')
        self.command(['git', 'update-ref', 'HEAD', gate.DEFAULT_BASE], repo)
        self.command(['git', 'add', '.'], repo)
        self.command(['python3', '-B', 'tools/rebuild_monorepo_indexes.py'], repo)
        self.command(['git', 'add', '.'], repo)
        self.command(['git', 'commit', '-qm', 'docs: Create release fixture'], repo)
        base = self.command(['git', 'rev-parse', 'HEAD'], repo).stdout.strip()
        self.command(['git', 'update-ref', 'refs/remotes/origin/main', base], repo)
        self.command(['git', 'commit', '--allow-empty', '-qm', 'docs: Validate release fixture'], repo)
        candidate = self.command(['git', 'rev-parse', 'HEAD'], repo).stdout.strip()
        env = {'REVIEWED_BASE_SHA': base, 'REVIEWED_MERGED_SHA': candidate}
        missing = self.shell(resolve, repo, rc=1, **env, GITLEAKS_BIN='')
        self.assertIn('GITLEAKS_BIN: supply the verified scanner path', missing.stderr)

        scanner_path = os.environ.get('GITLEAKS_BIN')
        if scanner_path:
            path = Path(scanner_path)
            self.assertTrue(path.is_absolute() and path.is_file() and os.access(path, os.X_OK),
                            'GITLEAKS_BIN must name an absolute executable')
            self.assertEqual(self.command([scanner_path, 'version']).stdout.strip(),
                             gate.GITLEAKS_VERSION.removeprefix('v'))
        else:
            # Exercise the real gate's command and redaction paths offline with
            # its existing scanner subprocess fixture. CI supplies the pinned tool.
            scanner_path = str(_write_stub(self.temp))
            env.update(STUB_NOGIT_STATUS='7', STUB_NOGIT_REPORT=_finding())
            print('Scanner subprocess fixture: GITLEAKS_BIN is unset', file=sys.stderr)
        env['GITLEAKS_BIN'] = scanner_path
        resolved = self.shell(resolve, repo, **env).stdout
        self.assertIn(f'CANDIDATE={candidate}', resolved)
        self.assertIn(f'BASE={base}', resolved)
        env |= dict(BASE=base, CANDIDATE=candidate, REPO=str(repo))
        self.assertIn('Validate release fixture', self.shell(intake, repo, **env).stdout)
        self.assertIn('Laws check: OK', self.shell(laws, repo, **env).stdout)
        baseline_result = self.shell(baseline, repo, rc=1, **env)
        privacy_result = self.shell(privacy, repo, rc=1, **env)
        old_findings = set(baseline_result.stdout.splitlines())
        self.assertTrue(old_findings)
        self.assertEqual(set(privacy_result.stdout.splitlines()), old_findings)
        self.assertIn('gate: clean', self.shell(scanner, repo, **env).stdout)
        output = self.shell(indexes, repo, **env).stdout
        self.assertIn('ROUTE_OK', output)
        self.assertIn('METAVIEWER_ROUTER_COVERAGE 100%', output)
        live = dict(HOSTED_CI_SHA=candidate, HOSTED_CI_VERDICT='PASS',
                    HP_KEEP_SHA=candidate, HP_KEEP_VERDICT='KEEP')
        self.assertIn('HOSTED_CI_AND_HP_KEEP_VERIFIED',
                      self.shell(live_evidence, repo, **env, **live).stdout)
        for missing in ({'HOSTED_CI_SHA': ''}, {'HP_KEEP_VERDICT': ''}, {'HOSTED_CI_SHA': base}):
            self.assertEqual(self.shell(live_evidence, repo, rc=1, **env, **(live | missing)).stdout.strip(),
                             'NO-GO')
        # Construct only the same synthetic marker used by the pinned scanner tests.
        (repo / 'fixture.txt').write_text('token = "' + _token_prefix() + _token_suffix(36) + '"\n')
        self.command(['git', 'add', 'fixture.txt'], repo)
        self.command(['git', 'commit', '-qm', 'docs: Add release fixture finding'], repo)
        env['CANDIDATE'] = self.command(['git', 'rev-parse', 'HEAD'], repo).stdout.strip()
        findings = self.shell(privacy, repo, rc=1, **env)
        self.assertTrue(any('fixture.txt:' in row for row in set(findings.stdout.splitlines()) - old_findings))
        if 'STUB_NOGIT_STATUS' in env:
            env.update(STUB_TREE_STATUS='7', STUB_TREE_REPORT=_finding())
        self.assertIn('gate: rejected', self.shell(scanner, repo, rc=1, **env).stdout)

    def test_stale_witness_guard(self):
        repo = self.temp / 'evidence-repo'
        repo.mkdir()
        self.command(['git', 'init', '-q'], repo)
        witness = b'witness line\n'
        (repo / 'witness.py').write_bytes(witness)
        page_rel = 'docs/runbooks/recover-private-run.md'
        page = repo / page_rel
        page.parent.mkdir(parents=True)
        page.write_text('# Test fixture\n\n## Recover private run\n\n'
                        'Answers: recover fixture witness.\n\nSee `witness.py:1` for the witness span.\n')
        manifest = {'schema': 'fixture',
                    'pages': [{'path': page_rel, 'section': 'recover-private-run',
                               'finding': 'Recover fixture witness.'}],
                    'citations': [{'page': page_rel, 'section': 'recover-private-run',
                                   'source': 'witness.py', 'line': 1, 'end_line': 1,
                                   'span_end_line': 1, 'start': 0, 'end': len(witness),
                                   'sha256': evidence.digest(witness)}],
                    'decisions': {}}
        citations = repo / 'docs/arch/citations.json'
        citations.parent.mkdir(parents=True, exist_ok=True)
        citations.write_text(json.dumps(manifest))
        self.command(['git', 'add', '.'], repo)
        self.command(['git', 'commit', '-qm', 'docs: Create witness fixture'], repo)
        builder = [sys.executable, '-B', str(ROOT / 'tools/build_architecture_evidence.py')]
        self.command([*builder, '--root', str(repo)])
        self.command([*builder, '--check', '--root', str(repo)])
        prefix = b'# shifted\n'
        (repo / 'witness.py').write_bytes(prefix + witness)
        shifted = self.command([*builder, '--check', '--root', str(repo)], rc=1)
        self.assertIn('SHIFT', json.loads(shifted.stderr)['reason'])
        manifest['citations'][0].update(checkout_line=2, span_end_line=2,
                                        start=len(prefix), end=len(prefix) + len(witness))
        citations.write_text(json.dumps(manifest))
        self.command([*builder, '--root', str(repo)])
        self.command([*builder, '--check', '--root', str(repo)])
        output = json.loads((repo / 'route/study/architecture.jsonl').read_text())
        self.assertEqual(output['s'][-1][2:], [len(prefix), len(witness)])
        # Study-bytes control: witnesses stay FRESH, only the generated study is
        # corrupted. --check must fail on the byte comparison.
        study = repo / 'route/study/architecture.jsonl'
        study.write_bytes(study.read_bytes() + b'\n')
        study_tampered = self.command([*builder, '--check', '--root', str(repo)], rc=1)
        tampered = json.loads(study_tampered.stderr.strip().splitlines()[-1])
        self.assertEqual(tampered['code'], 'ARCH_EVIDENCE_FAIL')
        self.assertIn('differs', tampered['reason'])
        self.command([*builder, '--root', str(repo)])
        (repo / 'witness.py').write_bytes(prefix + b'witnesx line\n')
        stale = self.command([*builder, '--check', '--root', str(repo)], rc=1)
        refusal = json.loads(stale.stderr.strip().splitlines()[-1])
        self.assertEqual(refusal['code'], 'ARCH_EVIDENCE_FAIL')
        self.assertIn('reason', refusal)
        self.assertIn('retry_after', refusal)
        self.assertIn('STALE', refusal['reason'])
        argv = refusal['next_command']['argv']
        self.assertIn('--check', argv)
        retried = subprocess.run(argv, cwd=ROOT, env={**self.env}, capture_output=True,
                                 text=True, timeout=180)
        self.assertEqual(retried.returncode, 1)
        self.assertIn('ARCH_EVIDENCE_FAIL', retried.stderr)
        # Duplicate-witness control: restore the FRESH bytes, then duplicate the
        # citation. --check must refuse the duplicate key.
        (repo / 'witness.py').write_bytes(prefix + witness)
        duplicate = dict(manifest)
        duplicate['citations'] = [dict(manifest['citations'][0]),
                                  dict(manifest['citations'][0])]
        citations.write_text(json.dumps(duplicate))
        duplicated = self.command([*builder, '--check', '--root', str(repo)], rc=1)
        refusal = json.loads(duplicated.stderr.strip().splitlines()[-1])
        self.assertEqual(refusal['code'], 'ARCH_EVIDENCE_FAIL')
        self.assertIn('duplicate', refusal['reason'])

    def test_citation_freshness(self):
        self.command([sys.executable, '-B', 'tools/build_architecture_evidence.py', '--check'])
        self.command([sys.executable, '-B', 'tools/generate_c4_docs.py', '--check'])
        raw = b'evidence line\nfollow-up line\n'
        witness = {'line': 1, 'span_end_line': 2, 'start': 0, 'end': len(raw),
                   'sha256': evidence.digest(raw)}
        self.assertEqual(evidence.verify_witness(raw, witness), 'FRESH')
        self.assertEqual(evidence.verify_witness(b'inserted\n' + raw, witness), 'SHIFT')
        self.assertEqual(evidence.verify_witness(raw.replace(b'evidence', b'rejected'), witness), 'STALE')
        # Inconsistent coordinates with a correct digest slice: the line is unpinned.
        inconsistent = dict(witness, line=2)
        self.assertEqual(evidence.verify_witness(raw, inconsistent), 'SHIFT')
        # Out-of-range coordinates never verify as FRESH.
        self.assertNotEqual(evidence.verify_witness(raw, dict(witness, line=0)), 'FRESH')
        self.assertNotEqual(evidence.verify_witness(raw, dict(witness, line=99)), 'FRESH')
        self.assertNotEqual(evidence.verify_witness(raw, dict(witness, span_end_line=0)), 'FRESH')
        # A wrong or malformed checkout_line is never FRESH.
        self.assertNotEqual(evidence.verify_witness(raw, dict(witness, checkout_line=99)), 'FRESH')
        self.assertNotEqual(evidence.verify_witness(raw, dict(witness, checkout_line=0)), 'FRESH')
        # A pinned shift verifies FRESH only through the checkout coordinates.
        shifted_raw = b'inserted\n' + raw
        pinned = dict(witness, checkout_line=2, span_end_line=3,
                      start=len(b'inserted\n'), end=len(b'inserted\n') + len(raw))
        self.assertEqual(evidence.verify_witness(shifted_raw, pinned), 'FRESH')


if __name__ == '__main__':
    scratch = Path(os.environ['ARCH_FIXTURE'])
    operation, *argv = sys.argv[1:]
    raise SystemExit(private_entry(scratch, argv) if operation == 'private' else ram_entry(argv))
