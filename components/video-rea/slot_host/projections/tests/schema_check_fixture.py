# SPDX-License-Identifier: AGPL-3.0-only
"""Reuse successful metaschema checks within each offline Q1 test class."""

from contextlib import contextmanager
from functools import lru_cache
import json
import unittest
from unittest.mock import patch

from contracts.ext.verify import Catalog, Draft202012Validator


@contextmanager
def reuse_schema_checks():
    check_schema = Draft202012Validator.check_schema
    build_registry = Catalog._registry

    @lru_cache(maxsize=128)
    def check_bytes(raw):
        check_schema(json.loads(raw))

    def check_document(document):
        check_bytes(json.dumps(document, sort_keys=True, allow_nan=False))

    def checked_registry(documents):
        # Catalog reopens every file and checks pins before calling _registry.
        # Its reference and alias checks still run against each new registry.
        with patch.object(Draft202012Validator, "check_schema", staticmethod(check_document)):
            return build_registry(documents)

    with patch.object(Catalog, "_registry", staticmethod(checked_registry)):
        yield


class Q1Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.enterClassContext(reuse_schema_checks())
