import unittest

from tools.arm64_guest_command_smoke import SmokeRefused, submit


def observation(run_label, digest, output=None):
    frame = {
        "frame_sha256": digest,
        "marks": [
            {"id": 22, "kind": "button", "ocr_text": run_label},
            {"id": 23, "kind": "button", "ocr_text": "[ Cancel command ]"},
        ],
    }
    tsv = "level\tleft\ttop\ttext\n"
    if output:
        tsv += (
            "5\t245\t560\tStandard\n5\t316\t561\toutput\n"
            f"5\t256\t603\t{output}\n"
            "5\t245\t643\t‘Standard\n5\t316\t646\t}rror\n"
            "5\t245\t714\tJob:\n5\t274\t714\texited\n5\t321\t714\tExit\n"
            "5\t351\t698\t0\n5\t436\t714\tOutput\n5\t479\t714\tcomplete\n"
        )
    return frame, tsv


class GuestCommandSmokeTests(unittest.TestCase):
    def test_unreadable_run_never_falls_back_to_the_cancel_click(self):
        clicks = []
        with self.assertRaisesRegex(SmokeRefused, "exactly one visible Run"):
            submit(lambda: observation(None, "ready"), clicks.append, lambda: None, "aarch64")
        self.assertEqual(clicks, [])

    def test_sends_run_and_requires_fresh_guest_output(self):
        clicks = []
        ready = observation("[ Run command ]", "ready")
        unrelated = observation("[ Run command ]", "changed")
        done = observation("[ Run command ]", "completed", "aarch64")
        frames = iter([ready, unrelated, done])
        self.assertEqual(
            submit(lambda: next(frames), clicks.append, lambda: None, "aarch64", polls=2),
            "completed",
        )
        self.assertEqual(clicks, [22])

    def test_generic_pixel_change_and_stale_output_are_refused(self):
        ready = observation("Run command", "ready")
        unrelated = observation("Run command", "changed")
        stale = observation("Run command", "stale", "aarch64")
        for frames, reason in [
            ([ready, unrelated], "no fresh guest output"),
            ([stale], "already present"),
        ]:
            with self.subTest(reason=reason), self.assertRaisesRegex(SmokeRefused, reason):
                samples = iter(frames)
                submit(lambda: next(samples), lambda _: None, lambda: None, "aarch64", polls=1)
