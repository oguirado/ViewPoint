# SPDX-License-Identifier: AGPL-3.0-only

import unittest
from copy import deepcopy
from unittest.mock import patch

from .. import playbox
from ..kernel import KernelError
from .test_playbox import accepted, branch_vector, canonical, packets, vector


def selected_checkpoint(case):
    return case["checkpoints"][-1]["checkpoint_id"]


def split_stream(framed):
    stream = b"".join(framed)
    metadata_size = int.from_bytes(framed[0][:4], "big")
    cuts = (0, 2, 4 + metadata_size // 2, len(framed[0]) - 1,
            len(stream) - len(framed[-1]) + 2, len(stream))
    return tuple(stream[start:end] for start, end in zip(cuts, cuts[1:]))


class UnreadableChunks:
    def __iter__(self):
        raise AssertionError("the fixture was refused only after accessing its input")


class FragmentedStreamTests(unittest.TestCase):
    def replay_chunks(self, case, chunks):
        return playbox.replay_fixture_chunks(case, chunks, expected_checkpoint_id=selected_checkpoint(case))

    def refusal(self, code, case, chunks, *, rc=2, path=None):
        with self.assertRaises(KernelError) as caught:
            self.replay_chunks(case, chunks)
        self.assertEqual((caught.exception.code, caught.exception.rc), (code, rc))
        if path is not None:
            self.assertEqual(caught.exception.path, path)

    def test_complete_receipt_parity_at_exact_limits(self):
        for target in ("web_app", "desktop_program", "small_game"):
            case, records = vector(target)
            framed = packets(case, records)
            size = sum(map(len, framed))
            case["limits"] = {
                "stream_bytes": size, "queue_bytes": size,
                "packet_bytes": max(map(len, framed)), "queue_messages": len(framed),
            }
            framed = packets(case, records)
            stream = b"".join(framed)
            expected = playbox.replay_fixture(case, stream)
            self.assertEqual(expected, playbox.replay_fixture_for_branch(
                case, stream, expected_checkpoint_id=selected_checkpoint(case),
            ))
            partitions = {
                "single chunk": (stream,),
                "packet boundaries": framed,
                "fragmented and coalesced": split_stream(framed),
                "with empty chunks": (b"", *split_stream(framed), b""),
                "single-byte chunks": (stream[i:i + 1] for i in range(len(stream))),
            }
            for name, chunks in partitions.items():
                with self.subTest(target=target, partition=name):
                    actual = self.replay_chunks(case, iter(chunks))
                    self.assertEqual(canonical(actual), canonical(expected))
                    self.assertEqual(actual["queue"], {
                        "eligible_messages": len(framed), "reopened_messages": len(framed),
                        "offered_bytes": size, "reopened_bytes": size,
                        "max_bytes": size, "max_messages": len(framed),
                    })

    def test_refuses_torn_payload_metadata_and_length(self):
        case, records = vector()
        framed = packets(case, records)
        for name, tail in (
            ("final frame payload", framed[-2][:-1]),
            ("final frame metadata", framed[-2][:8]),
            ("final frame length", framed[-2][:2]),
        ):
            with self.subTest(field=name):
                self.refusal("torn_guest_packet", case, (*framed[:-2], tail[:1], tail[1:]))

    def test_refuses_complete_packets_without_stop(self):
        case, records = vector()
        framed = packets(case, records)
        self.refusal("missing_guest_stop", case, (b"".join(framed[:-1]), b""))
        self.refusal("missing_guest_stop", case, ())

    def test_refuses_bytes_after_stop_in_same_or_later_chunk(self):
        case, records = vector()
        framed = packets(case, records)
        for chunks in (
            (*framed[:-1], framed[-1] + b"x"),
            (*split_stream(framed), b"", b"x"),
        ):
            with self.subTest(chunk_lengths=tuple(map(len, chunks))):
                self.refusal("surplus_guest_data", case, chunks, path="$/stop")

    def test_iterator_failure_after_stop_never_yields_receipt(self):
        case, records = vector()

        def chunks():
            yield from packets(case, records)
            raise OSError("fixture input failed before exhaustion")

        with self.assertRaisesRegex(OSError, "before exhaustion"):
            self.replay_chunks(case, chunks())

    def test_refuses_cumulative_stream_and_queue_byte_overflow(self):
        case, records = vector()
        size = sum(map(len, packets(case, records)))
        for limits, code in (
            ({"stream_bytes": size - 1, "queue_bytes": size - 1}, "stream_size_limit"),
            ({"stream_bytes": size, "queue_bytes": size - 1}, "queue_overflow"),
        ):
            with self.subTest(code=code):
                limited = deepcopy(case)
                limited["limits"].update(limits)
                chunks = split_stream(packets(limited, records))
                self.assertLessEqual(max(map(len, chunks)), min(limits.values()))
                self.refusal(code, limited, chunks, rc=6)

    def test_refuses_oversized_chunk_before_buffering_or_reading_more(self):
        case, records = vector()

        class RecordingBuffer(bytearray):
            def extend(self, chunk):
                if len(self) + len(chunk) > case["limits"]["queue_bytes"]:
                    raise AssertionError("an oversized chunk reached the buffer")
                super().extend(chunk)

        for limit, code in (("stream_bytes", "stream_size_limit"), ("queue_bytes", "queue_overflow")):
            with self.subTest(limit=limit):
                def chunks():
                    yield packets(case, records)[0][:2]
                    yield b"x" * (case["limits"][limit] + 1)
                    raise AssertionError("input advanced after refusing an oversized chunk")

                with patch.object(playbox.replay, "bytearray", RecordingBuffer, create=True):
                    self.refusal(code, case, chunks(), rc=6)

    def test_refuses_packet_and_message_overflow_independent_of_chunks(self):
        case, records = vector()
        framed = packets(case, records)
        for field, limit, code in (
            ("packet_bytes", max(map(len, framed)) - 1, "packet_size_limit"),
            ("queue_messages", len(framed) - 1, "queue_overflow"),
        ):
            with self.subTest(field=field):
                limited = deepcopy(case)
                limited["limits"][field] = limit
                stream = b"".join(packets(limited, records))
                chunks = (stream,) if field == "queue_messages" else (bytes((byte,)) for byte in stream)
                self.refusal(code, limited, chunks, rc=6)

    def test_refuses_live_before_accessing_input(self):
        case, _ = vector()
        self.refusal("schema_mismatch", {**case, "origin": "live"},
                     UnreadableChunks(), path="$/origin")

    def test_refuses_missing_and_invalid_checkpoint_selection(self):
        case, _ = vector()
        for kwargs, code in (
            ({}, "missing_restore_branch_selection"),
            ({"expected_checkpoint_id": None}, "missing_restore_branch_selection"),
            ({"expected_checkpoint_id": "no checkpoint"}, "invalid_restore_branch_selection"),
        ):
            with self.subTest(selection=kwargs):
                with self.assertRaises(KernelError) as caught:
                    playbox.replay_fixture_chunks(case, UnreadableChunks(), **kwargs)
                self.assertEqual((caught.exception.code, caught.exception.rc), (code, 2))

    def test_refuses_relinked_sibling_under_original_checkpoint_selection(self):
        original, _, _ = branch_vector("small_game", b"original journal")
        sibling, case, records = branch_vector("small_game", b"sibling journal")
        self.assertNotEqual(original, sibling)
        framed = packets(case, records)
        self.assertEqual(self.replay_chunks(case, split_stream(framed))["checkpoint_id"], sibling)
        with self.assertRaises(KernelError) as caught:
            playbox.replay_fixture_chunks(case, UnreadableChunks(), expected_checkpoint_id=original)
        self.assertEqual((caught.exception.code, caught.exception.rc), ("restore_branch_mismatch", 4))

    def test_replay_binds_case_before_consuming_chunks(self):
        case, records = vector()
        framed = packets(case, records)
        expected = playbox.replay_fixture(case, b"".join(framed))

        def chunks():
            case["limits"]["stream_bytes"] = 1
            case["checkpoints"].clear()
            yield from split_stream(framed)

        self.assertEqual(self.replay_chunks(case, chunks()), expected)

    def test_refuses_stale_restore_missing_frame_and_second_actor(self):
        case, records = vector()
        self.refusal("missing_frame", case, split_stream(packets(case, records[:-2] + records[-1:])))
        records[0][1]["session"]["epoch"] = accepted("stale_epoch", "invalid")["epoch"]
        self.refusal("stale_epoch", case, split_stream(packets(case, records)), path="$/epoch")
        self.refusal("unknown_property", {**case, "second_actor": deepcopy(case["actor"])},
                     UnreadableChunks(), path="$/second_actor")

    def test_refuses_swapped_frames(self):
        case, records = vector()
        framed = packets(case, records)
        framed[2], framed[3] = framed[3], framed[2]
        self.refusal("guest_predecessor_mismatch", case, split_stream(framed))

    def test_refuses_non_bytes_chunk(self):
        case, records = vector()
        framed = packets(case, records)
        self.refusal("invalid_fixture_chunk", case, (framed[0], bytearray(framed[1]), *framed[2:]))
