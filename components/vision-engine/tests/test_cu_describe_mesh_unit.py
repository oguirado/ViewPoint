"""Describe producer and opt-in mesh tests using in-memory frames."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from vadapt import cu_describe


class DescribeMesh(unittest.TestCase):
    def setUp(self):
        self.frame = np.zeros((80, 96, 3), dtype=np.uint8)

    def test_default_off_leaves_selector_unloaded(self):
        with patch.dict(sys.modules, {"vadapt.mesh_select": None}), \
                patch.object(cu_describe, "_DIFF_STAGE_PATH", None), \
                patch.object(cu_describe, "_stamp_diff_result_ready") as stamp:
            for kwargs in ({}, {"mesh": None}):
                result = cu_describe.describe(self.frame, self.frame, **kwargs)
                self.assertEqual(result["schema"], "ve.cu_describe/v1")
                self.assertIs(result["changed"], False)
                self.assertNotIn("mesh", result)
            stamp.assert_not_called()

    def test_mesh_stamps_paired_describe_once_before_refinement(self):
        stage_records = []

        def stage(name, operation):
            if name == "crop_select":
                stage_records.append(bytes(cu_describe._DIFF_STAGE_BUFFER))
            return operation()

        mesh = {"panes": {"form": (0, 0, 96, 80)}, "padding": 0, "stage": stage}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "diff.jsonl"
            with patch.object(cu_describe, "_DIFF_STAGE_PATH", path), \
                    patch.object(cu_describe, "_DIFF_STAGE_BUFFER", bytearray()), \
                    patch.dict("os.environ", {"VE_DIFF_STAGE_JOIN_ID": "mesh-unit"}):
                cu_describe.describe(self.frame, mesh=mesh)
                result = cu_describe.describe(self.frame, self.frame, mesh=mesh)
                cu_describe._flush_diff_stages(path)

            self.assertEqual(stage_records, [b"", path.read_bytes()])
            row, = map(json.loads, path.read_bytes().splitlines())
            self.assertEqual(row["schema"], "toro.external.stage/v1")
            self.assertEqual(row["stage"], "diff_result_ready")
            self.assertEqual(row["join_id"], "mesh-unit")
            self.assertEqual(row["start_ns"], row["end_ns"])
            self.assertEqual(result["mesh"]["coverage"], {"form": {"status": "observed", "count": 0}})

    def test_mesh_rejects_unredacted_mask_input(self):
        mesh = {"panes": {"form": (0, 0, 96, 80)}, "padding": 0}
        with self.assertRaisesRegex(ValueError, "requires pre-redacted frames"):
            cu_describe.describe(self.frame, self.frame, masks=[(0, 0, 1, 1)], mesh=mesh)
