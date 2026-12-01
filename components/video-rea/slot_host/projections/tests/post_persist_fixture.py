# SPDX-License-Identifier: AGPL-3.0-only
"""Test-owned control owner and durable port for the offline reply-loss case."""

from contextlib import closing
from hashlib import sha256
from types import SimpleNamespace
from uuid import uuid4
import sqlite3

from slot_host.projections import PublicationError, SlotProjector, control_envelope, jcs_bytes
from slot_host.projections.mcp_lane import control_reply
from slot_host.projections.schema import digest
from slot_host.runtime.evidence_projection import record_bytes
from slot_host.runtime.receipts import read_object, verify_inspection
from video_rea.expose import Exposure, wire

ROUTE = 'host.behaviour.record'
SELECTOR = 'rea.ingest'
CONTEXT = {'caller': 'agent', 'agent_instance': 'video-rea-local'}
PARKED = 'LIVE_EXECUTION_PARKED'
CONFLICT = 'REQUEST_ID_CONFLICT'
UNCERTAIN = 'UNCERTAIN_OUTCOME'
LIVE_INPUTS = frozenset({'permit_ref', 'installation_ref'})


class FixtureInspector:
    """Read the attempt and its object using a read-only connection."""

    def __init__(self, db):
        self.db = db

    def inspect(self, attempt):
        row = self.db.execute(
            'SELECT start, start_sha256 FROM retained WHERE attempt_id = ?', (attempt,)
        ).fetchone()
        if row is None:
            raise ValueError('Retained fixture attempt is missing.')
        start_raw, start_sha = row
        start = wire.loads(start_raw)
        return {'tenant': 'fixture', 'attempt_id': attempt, 'admission': start,
                'start': start, 'start_sha256': start_sha}

    def object_page(self, attempt, reference, *, offset):
        if reference != 'obj_' + attempt:
            raise ValueError('Fixture object reference differs from attempt.')
        row = self.db.execute('SELECT body FROM retained WHERE attempt_id = ?', (attempt,)).fetchone()
        if row is None:
            raise ValueError('Retained fixture object is missing.')
        raw, = row
        return SimpleNamespace(reference=reference, total_bytes=len(raw), sha256=sha256(raw).hexdigest(),
                               offset=offset, data=raw[offset:offset + 64])


class FixturePort:
    def __init__(self, path):
        self.path = path

    def persist(self, normalized, body):
        """Commit the immutable claim and synthetic effect in one transaction."""
        request_id, request_sha = normalized['request_id'], digest(normalized)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('PRAGMA synchronous = FULL')
            db.execute('''CREATE TABLE IF NOT EXISTS claims (
                request_id TEXT PRIMARY KEY, request_sha256 TEXT NOT NULL, attempt_id TEXT NOT NULL,
                disposition TEXT NOT NULL, retirement TEXT NOT NULL)''')
            db.execute('''CREATE TABLE IF NOT EXISTS retained (
                attempt_id TEXT PRIMARY KEY, start BLOB NOT NULL, start_sha256 TEXT NOT NULL,
                body BLOB NOT NULL)''')
            with db:
                db.execute('BEGIN IMMEDIATE')
                existing = db.execute(
                    'SELECT request_sha256 FROM claims WHERE request_id = ?', (request_id,)
                ).fetchone()
                if existing is not None:
                    code = UNCERTAIN if existing[0] == request_sha else CONFLICT
                    raise PublicationError(code, 'The original fixture claim remains fenced.')
                attempt = uuid4().hex
                start = record_bytes({'attempt_id': attempt, 'request_id': request_id,
                                      'request_sha256': request_sha})
                db.execute('INSERT INTO claims VALUES (?, ?, ?, ?, ?)',
                           (request_id, request_sha, attempt, 'fenced', 'unknown'))
                db.execute('INSERT INTO retained VALUES (?, ?, ?, ?)',
                           (attempt, start, sha256(start).hexdigest(), body))

    def reopen(self, normalized, expected):
        """Recover via disk readback, with the original claim as the identity anchor."""
        request_id, request_sha = normalized['request_id'], digest(normalized)
        try:
            with closing(sqlite3.connect(self.path.as_uri() + '?mode=ro', uri=True)) as db:
                db.execute('BEGIN')
                held = db.execute(
                    'SELECT request_sha256, attempt_id, disposition, retirement FROM claims '
                    'WHERE request_id = ?', (request_id,)
                ).fetchone()
                if held is None:
                    raise ValueError('Fixture claim is missing.')
                held_sha, attempt, disposition, retirement = held
                if held_sha != request_sha:
                    raise PublicationError(CONFLICT, 'The retry changed the normalized request.')
                if (disposition, retirement) != ('fenced', 'unknown'):
                    raise ValueError('Fixture fence or retirement differs from the original claim.')
                inspector = FixtureInspector(db)
                admission = {'attempt_id': attempt, 'request_id': request_id, 'request_sha256': held_sha}
                verify_inspection(inspector.inspect(attempt), tenant='fixture', attempt_id=attempt,
                                  admission=admission)
                entry = {'object_ref': 'obj_' + attempt, 'bytes': len(expected),
                         'sha256': sha256(expected).hexdigest()}
                raw = read_object(inspector, attempt, entry, collect=True)
                if raw != expected:
                    raise ValueError('Fixture readback differs from the exact expected bytes.')
        except PublicationError:
            raise
        except (KeyError, TypeError, ValueError, sqlite3.Error) as error:
            raise PublicationError(UNCERTAIN, 'The original fixture attempt cannot be reopened.') from error
        return attempt, raw


class FixtureClient(Exposure):
    """Bind the actual CLI and vp_rea_call carriers to the test-owned fixture port."""

    def __init__(self, manifest, bundle, sources, database):
        super().__init__()
        self.port = FixturePort(database)
        self.projector = SlotProjector(manifest, bundle, **sources, dispatch=self.record,
                                       context=CONTEXT, authenticated_context=CONTEXT)

    def valid_args(self, args):
        return (type(args) is dict and args.get('op') == SELECTOR
                and self.catalog.validator.is_valid(args))

    def record(self, envelope):
        normalized = self.projector.prepare(envelope, authenticated_context=CONTEXT)
        if normalized['route_id'] != ROUTE or normalized['dry_run'] is not True:
            raise PublicationError(PARKED, 'The fixture requires the offline record route.')
        raw = normalized['arguments']['payload']['tape'].encode('utf-8')
        try:
            args = wire.loads(raw)
        except (ValueError, RecursionError) as error:
            raise PublicationError('SCHEMA_INVALID', 'Invalid fixture tape.') from error
        if type(args) is dict and LIVE_INPUTS.intersection(args):
            raise PublicationError(PARKED, 'The fixture cannot open an installation or live permit.')
        if not self.valid_args(args) or jcs_bytes(args) != raw:
            raise PublicationError('SCHEMA_INVALID', 'The tape must match the pinned fixture schema.')
        self.port.persist(normalized, raw)
        return control_reply(normalized['request_id'], 'OK', ok=True, effective=digest(normalized),
                             result={'kind': 'dry_run', 'dry_run': True, 'normalized_request': normalized,
                                     'outside_capsule': True})

    def handle(self, request):
        """Serve a lookup-only fixture retry with the vp_rea_call carrier digest."""
        request_id = request['request_id']
        reply = {**control_reply(request_id, '-32602', ok=False, effective=wire.digest(request)),
                 'op': self.catalog.tool}
        if not self.catalog.request_validator.is_valid(request):
            return reply
        args = request['args']
        if request['dry_run'] is not True or LIVE_INPUTS.intersection(args):
            return {**reply, 'code': 'HOLD', 'not_verified': [PARKED]}
        if request['context'] != CONTEXT or not self.valid_args(args):
            return reply

        raw = jcs_bytes(args)
        arguments = {'request_id': request_id, 'dry_run': True, 'payload': {'tape': raw.decode('utf-8')}}
        envelope = control_envelope(self.projector.manifest, ROUTE, arguments, context=CONTEXT)
        # The normalized host request identifies the retained claim.
        normalized = self.projector.prepare(envelope, authenticated_context=CONTEXT)
        try:
            attempt, raw = self.port.reopen(normalized, raw)
        except PublicationError as error:
            # The pinned vp_rea_call reply has ROUTE_ABSTAIN, with the underlying
            # projection outcome carried in not_verified.
            return {**reply, 'code': 'ROUTE_ABSTAIN', 'not_verified': [error.code]}
        body_sha = sha256(raw).hexdigest()
        result = {
            'artifact_refs': [{'schema': 'vp.artifact_ref/v1', 'locator': 'af://sha256/' + body_sha,
                               'bytes': len(raw), 'sha256': body_sha, 'media_type': 'application/json',
                               'stage': 'fixture', 'copy': 'none'}],
            'receipt': {'path': 'fixture/records/' + attempt + '.json', 'sha256': body_sha},
        }
        schema = self.catalog.resources[self.catalog.rows[SELECTOR]['reply_schema']]
        if not self.catalog.validator.evolve(schema=schema).is_valid(result):
            return {**reply, 'code': 'ROUTE_ABSTAIN', 'not_verified': ['SCHEMA_INVALID']}
        return {**reply, 'ok': True, 'code': 'OK', 'result': result}
