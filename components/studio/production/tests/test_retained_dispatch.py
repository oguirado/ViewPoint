# SPDX-License-Identifier: AGPL-3.0-only
"""Contract tests for the sealed retained-shot command."""

import unittest

from test_production import Fixture, ROOT, write
from viewpoint.episode_local import common, episode


class RetainedDispatchTests(Fixture):
    def test_selects_an_inclusive_window_in_the_bound_excerpt(self):
        shot = {"excerpt_frames": [241, 278], "take_frames": [1, 288], "codec": {"video": "libx264"}}
        self.assertEqual(episode.retained_frames(shot, None), list(range(241, 279)))
        self.assertEqual(episode.retained_frames(shot, (241, 244)), [241, 242, 243, 244])
        self.assertEqual(episode.retained_frames(shot, (278, 278)), [278])
        for window in ((240, 244), (241, 279), (244, 241)):
            with self.subTest(window=window), self.assertRaises(common.Refusal) as refusal:
                episode.retained_frames(shot, window)
            self.assertEqual(refusal.exception.reason, "HOLD_PAIR")

    def test_public_retained_dispatch_refuses_wrong_schema_and_frame_window(self):
        launcher = ROOT / "bin/viewpoint-studio"
        out = self.work / "retained"
        flags = ("--episode", "--source-root", self.work, "--out", out, "--profile", "prod-gpu")
        shot = write(self.work / "shot.json", {"schema": "viewpoint.episode-recipe/v1"})
        result = self.refused(launcher, "HOLD_PAIR", *flags, f"--shot={shot}")
        self.assertEqual(result["detail"], "retained-shot schema")
        write(shot, {"schema": "vp3d.ab-shot/v1", "excerpt_frames": [241, 278],
                     "take_frames": [1, 288], "codec": {"video": "libx264"}})
        result = self.refused(launcher, "HOLD_PAIR", *flags, "--shot", shot, "--frames", 240, 244)
        self.assertEqual(result["detail"], "requested frames must be within the retained excerpt")
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
