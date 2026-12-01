# SPDX-License-Identifier: AGPL-3.0-only
"""Guard Q1STAMP output bytes while exercising the faster verification path."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from slot_host.adapters.rea import adapter_gate as gate
from slot_host.projections import schema


# Pinned at Q1STAMP 51d51bb397f2f0c82d9b27e31edd82322d7e78bd.
RECEIPTS = 'offline-receipts.json'
PROJECTIONS = 'projections.json'
PINNED_SHA256 = {
    RECEIPTS: 'a8a41a4ef671ce981109e2da903e103cfc2295db66728b012268569a20cfe70f',
    PROJECTIONS: '4693ec068016c28a130d2bcac420c95c54859a0ebf686338a46eeffb3f721b30',
}


class Q1OptimisationTests(unittest.TestCase):
    def capture(self, options):
        output = BytesIO()
        with TemporaryDirectory(dir=Path(__file__).resolve().parent) as directory:
            stamp_path = Path(directory) / 'stages.jsonl'
            with patch.dict(os.environ, {gate.STAGE_PATH_ENV: str(stamp_path)}):
                with redirect_stdout(SimpleNamespace(buffer=output)):
                    rc = gate.main(options)
            stamps = [json.loads(row) for row in stamp_path.read_bytes().splitlines()]
        self.assertEqual(rc, 0)
        return output.getvalue(), stamps

    def assert_pinned_bytes(self, output, fixture):
        pinned = (gate.PACKAGE / fixture).read_bytes()
        self.assertEqual(sha256(pinned).hexdigest(), PINNED_SHA256[fixture])
        self.assertEqual(output, pinned)

    def assert_case_pairs(self, stamps):
        expected = {(test_id, polarity) for test_id in gate.oracle.CASE_IDS
                    for polarity in ('nominal', 'negative')}
        stamps = [row for row in stamps if row['stage'] in ('outer_verify_begin', 'outer_verify_end')]
        observed = set()
        self.assertEqual(len(stamps), 2 * len(expected))
        for begin, end in zip(stamps[::2], stamps[1::2], strict=True):
            self.assertEqual((begin['stage'], end['stage']), ('outer_verify_begin', 'outer_verify_end'))
            self.assertEqual((begin['join_id'], begin['status']), (end['join_id'], 'ok'))
            self.assertEqual(end['status'], 'ok')
            self.assertLess(begin['start_ns'], end['end_ns'])
            _, test_id, polarity = begin['join_id'].split(':')
            observed.add((test_id, polarity))
        self.assertEqual(observed, expected)

    def test_full_bank_bytes_and_stamps_with_the_optimised_encoder(self):
        control_refs = {'urn:vp.control.req:v1', 'urn:vp.control.reply:v1'}
        encoded_controls = set()
        encode = json.JSONEncoder.encode

        def observe_encoding(encoder, value):
            if isinstance(value, dict) and value.get('$id') in control_refs:
                encoded_controls.add(value['$id'])
            return encode(encoder, value)

        with patch.object(json.JSONEncoder, 'encode', observe_encoding):
            for options, fixture in (([], RECEIPTS), (['--projections'], PROJECTIONS)):
                with self.subTest(fixture=fixture):
                    output, stamps = self.capture(options)
                    self.assert_pinned_bytes(output, fixture)
                    self.assert_case_pairs(stamps)

        # A whitespace-only output mutation leaves the JSON and verdict intact.
        def append_space_to_report(value):
            encoded = schema.jcs_bytes(value)
            if type(value) is dict and 'cases' in value and 'live_status' in value:
                return encoded + b' '
            return encoded

        with patch.object(gate, 'jcs_bytes', append_space_to_report):
            changed, stamps = self.capture([])
        pinned = (gate.PACKAGE / RECEIPTS).read_bytes()
        self.assertEqual(changed, pinned[:-1] + b' \n')
        self.assertEqual(json.loads(changed), json.loads(pinned))
        with self.assertRaises(AssertionError):
            self.assert_pinned_bytes(changed, RECEIPTS)
        self.assert_case_pairs(stamps)
        self.assertEqual(encoded_controls, control_refs)

    def test_canonical_encoder_preserves_edge_values_and_refusals(self):
        simple = {'v': [True, False, None, 0, 9007199254740991, 'é\n\0"']}
        wide = {'v': [1.0, -0.0, 1e-7, 1e21, 2**53, 2**54], '\ue000': 1, '😀': 2}
        encoded = []
        encode = json.JSONEncoder.encode

        def observe_encoding(encoder, value):
            if type(value) is dict:
                encoded.append(value)
            return encode(encoder, value)

        with patch.object(json.JSONEncoder, 'encode', observe_encoding):
            self.assertEqual(schema.jcs_bytes(simple),
                             '{"v":[true,false,null,0,9007199254740991,"é\\n\\u0000\\""]}'.encode())
            self.assertEqual(schema.jcs_bytes(wide),
                             '{"v":[1,0,1e-7,1e+21,9007199254740992,18014398509481984],"😀":2,"\ue000":1}'.encode())
        cycle = []
        cycle.append(cycle)
        for value in ((0,), {1: 'x'}, '\ud800', 2**53 + 1, float('inf'), cycle):
            with self.subTest(value=value):
                with self.assertRaisesRegex(schema.PublicationError, 'Invalid canonical JSON value'):
                    schema.jcs_bytes({'v': value})
        self.assertEqual(encoded, [simple])
        self.assertIsNot(encoded[0], simple)
        self.assertIsNot(encoded[0]['v'], simple['v'])


if __name__ == '__main__':
    unittest.main()
