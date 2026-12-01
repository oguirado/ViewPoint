# SPDX-License-Identifier: AGPL-3.0-only
"""Controls for reusing identical offline catalog schema checks."""

import unittest
from unittest.mock import patch

from contracts.ext.verify import Catalog, ContractError, Draft202012Validator
from slot_host.projections.tests.schema_check_fixture import reuse_schema_checks


class SchemaCheckFixtureTests(unittest.TestCase):
    def test_reuses_success_for_equal_content_and_builds_fresh_registries(self):
        uri = "urn:rea:fixture:source"
        document = {"$id": uri, "type": "string"}
        check = Draft202012Validator.check_schema
        with patch.object(Draft202012Validator, "check_schema", wraps=check) as metaschema:
            with reuse_schema_checks():
                first = Catalog._registry([document])
                second = Catalog._registry([{"type": "string", "$id": uri}])
                metaschema.assert_called_once_with(document)
                self.assertIsNot(first, second)
                self.assertIsNot(first.contents(uri), second.contents(uri))
                self.assertEqual(first.contents(uri), second.contents(uri))
            with reuse_schema_checks():
                Catalog._registry([document])
            self.assertEqual(metaschema.call_count, 2)

    def test_warm_check_still_rejects_same_id_substitution_and_missing_reference(self):
        target = {"$id": "urn:rea:fixture:target", "type": "string"}
        source = {"$id": "urn:rea:fixture:source", "$ref": target["$id"]}
        invalid = dict(source, type="unknown")
        check = Draft202012Validator.check_schema
        with patch.object(Draft202012Validator, "check_schema", wraps=check) as metaschema:
            with reuse_schema_checks():
                Catalog._registry([source, target])
                with self.assertRaisesRegex(ContractError, "unresolved reference"):
                    Catalog._registry([source])
                self.assertEqual(metaschema.call_count, 2)
                for _ in range(2):
                    with self.assertRaisesRegex(ContractError, "invalid resource"):
                        Catalog._registry([invalid, target])
                self.assertEqual(metaschema.call_count, 4)
