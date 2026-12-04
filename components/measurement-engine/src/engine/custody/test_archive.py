import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from zlib import crc32

import pytest

from engine.contract.events import make_event
from engine.custody import archive
from engine.custody.archive import Archive, ArchiveError, BoundedText, ExportPolicy, ToroBaseArchive
from engine.safety.witness import RAM_FLOOR_BYTES, Witness


def encode(**row):
    return json.dumps(row, separators=(", ", ": ")).encode() + b"\n"


@pytest.fixture
def work(tmp_path):
    source = tmp_path / "approved.jsonl"
    policy = ExportPolicy(
        source, "newton-py", "newton.call/v1",
        {"row_id": str, "wall_ms": int, "status": str, "grade": str,
         "price": (int, type(None)), "usage": {"input": int}},
        ("row_id",), ("status",), exact_field="grade",
    )
    return Archive(tmp_path / "work", {"calls": policy}, max_cut_bytes=4096, disk_reserve_bytes=1), source


def test_seal_byte_exact_cut_and_replay_through_rebuilt_index(work, monkeypatch):
    store, source = work
    first = encode(row_id="c1", status="ok", grade="EXACT", wall_ms=7, price=None)
    other = encode(row_id="c2", status="refused", grade="EXACT", wall_ms=1).replace(b"\n", b"\r\n")
    source.write_bytes(first + other + first)
    source_bytes = source.read_bytes()
    publish = store._index_cut

    def interrupt(*_):
        assert len(list(store.manifests.glob("*.json"))) == 1
        assert (store.objects / sha256(source_bytes).hexdigest()).read_bytes() == source_bytes
        raise InterruptedError("after durable manifest, before index commit")

    monkeypatch.setattr(store, "_index_cut", interrupt)
    with pytest.raises(InterruptedError):
        store.publish_cut("calls", "generation-a")
    with sqlite3.connect(store.index) as db:
        assert db.execute("SELECT count(*) FROM cuts").fetchone() == (0,)
    monkeypatch.setattr(store, "_index_cut", publish)
    sealed = store.publish_cut("calls", "generation-a")
    assert sealed["publication"] == "existing"
    with sqlite3.connect(store.index) as db:
        assert db.execute("SELECT id FROM cuts").fetchall() == [(sealed["cut_id"],)]
    cut = sealed["manifest"]
    digest = cut["object_digest"]
    assert cut["schema"] == archive.MANIFEST_SCHEMA
    assert cut["status"] == "CLOSED"
    assert cut["end_offset"] == len(source_bytes)
    assert digest == sha256(source_bytes).hexdigest()
    assert cut["crc32"] == f"{crc32(source_bytes):08x}"

    value = store.publish_value([sealed["cut_id"], sealed["cut_id"]], where={"status": "ok"})
    assert value["result"] == value["numerator"] == 1
    assert value["denominator"] == 2
    assert value["coverage"] == {
        "expected_cuts": 1, "read_rows": 3, "exact_identities": 2, "issues": [],
        "excluded_inexact_identities": 0, "excluded_inexact_rows": 0, "exclusions": [],
    }
    assert value["input_digests"] == [{"cut_id": sealed["cut_id"], "digest": digest}]
    assert value["coordinates"][1]["source_byte_range"] == [len(first), len(first + other)]
    assert value["selected_coordinates"] == value["coordinates"][:1]
    assert store.row(digest, 1)["row"]["price"] is None
    assert store.row(digest, 2)["coordinates"] == [value["coordinates"][1]]
    assert "coordinates" not in store.value(value["value_id"])
    assert "selected_coordinates" not in store.value(value["value_id"])
    assert store.value(value["value_id"], rows=True) == value

    source.unlink()
    store.index.write_bytes(b"deliberately corrupt disposable SQLite file")
    assert store.reindex() == {"status": "COMPLETE", "cuts": 1, "issues": []}
    assert store.verify()["status"] == "COMPLETE"
    assert store.replay(value["value_id"]) == value
    assert store.row(digest, 2)["coordinates"] == [value["coordinates"][1]]


def test_partial_final_row_is_visible_and_resume_uses_verified_cursor(work):
    store, source = work
    first = encode(row_id="before", status="ok", grade="EXACT")
    second = encode(row_id="after", status="ok", grade="EXACT")
    source.write_bytes(first + second[:-1])
    sealed = store.publish_cut("calls", "generation-a")
    cut = sealed["manifest"]
    assert cut["status"] == "PARTIAL"
    assert cut["reason"] == "partial_final_row"
    assert cut["end_offset"] == len(first)
    assert cut["unsealed_tail_bytes"] == len(second) - 1
    assert (store.objects / cut["object_digest"]).read_bytes() == first
    value = store.publish_value([sealed["cut_id"]])
    assert value["result"] is None
    assert value["status"] == "PARTIAL"
    assert value["coverage"]["issues"] == [
        {"cut_id": sealed["cut_id"], "reason": "partial_final_row"},
    ]
    assert store.replay(value["value_id"]) == value
    assert store.reindex()["status"] == "PARTIAL"

    with source.open("ab") as tail:
        tail.write(second[-1:])
    with pytest.raises(ArchiveError, match="source_cursor_mismatch"):
        store.publish_cut("calls", "generation-a")
    next_seal = store.publish_cut("calls", "generation-a", start_offset=cut["end_offset"])
    assert next_seal["manifest"]["status"] == "CLOSED"
    row = store.read_cut(next_seal["cut_id"])["rows"][0]
    assert row["row"]["row_id"] == "after"
    assert row["coordinate"]["source_line"] == 2
    assert row["coordinate"]["source_byte_range"] == [len(first), len(first + second)]
    assert store.replay(value["value_id"])["status"] == "PARTIAL"
    assert store.publish_cut("calls", "generation-a", end_offset=len(first + second) - 1) == {
        **sealed, "publication": "existing", "observed_write_bytes": 0,
    }


@pytest.mark.parametrize("damage", ["expired", "foreign_bytes", "oversized", "missing"])
def test_unavailable_parent_cannot_replay_complete(work, damage):
    store, source = work
    source.write_bytes(encode(row_id="c1", status="ok", grade="EXACT"))
    sealed = store.publish_cut("calls", "generation-a")
    value = store.publish_value([sealed["cut_id"]])
    digest = sealed["manifest"]["object_digest"]
    path = store.objects / digest
    if damage == "expired":
        store.record_expiry(digest)
        assert path.is_file()
        reason = "parent_expired"
    elif damage == "foreign_bytes":
        path.write_bytes(encode(row_id="z9", status="ok", grade="EXACT"))
        reason = "object_digest_mismatch"
    elif damage == "oversized":
        path.write_bytes(b"z" * (store.max_cut_bytes + 1))
        reason = "object_digest_mismatch"
    else:
        path.unlink()
        reason = "parent_missing"
    replay = store.replay(value["value_id"])
    assert replay["status"] == "AUSENTE"
    assert replay["result"] is None
    assert replay["recorded_coordinates"] == value["coordinates"]
    issue = {"cut_id": sealed["cut_id"], "reason": reason}
    assert replay["coverage"]["issues"] == [issue]
    assert store.reindex()["issues"] == [issue]
    assert store.value(value["value_id"])["status"] == "AUSENTE"
    with pytest.raises(ArchiveError, match=reason):
        store.row(digest, 1)


def test_foreign_cut_and_unsealed_object_do_not_enter_replay(work):
    store, source = work
    raw = encode(row_id="c1", status="ok", grade="EXACT")
    source.write_bytes(raw)
    sealed = store.publish_cut("calls", "generation-a")
    foreign = encode(row_id="foreign", status="ok", grade="EXACT")
    digest = sha256(foreign).hexdigest()
    (store.objects / digest).write_bytes(foreign)
    with pytest.raises(ArchiveError, match="object_not_in_sealed_cut"):
        store.row(digest, 1)
    value = store.publish_value([sealed["cut_id"], digest])
    assert value["result"] is None
    assert value["coverage"]["issues"] == [{"cut_id": digest, "reason": "seal_missing"}]
    assert store.replay(value["value_id"])["status"] == "PARTIAL"


def test_native_key_conflict_keeps_both_coordinates_and_withdraws_result(work):
    store, source = work
    first = encode(row_id="c1", status="ok", grade="EXACT", wall_ms=7)
    source.write_bytes(first)
    before = store.publish_cut("calls", "generation-a")
    with source.open("ab") as tail:
        tail.write(encode(row_id="c1", status="ok", grade="EXACT", wall_ms=8))
        tail.write(encode(row_id="c2", status="ok", grade="PARTIAL"))
    after = store.publish_cut("calls", "generation-a", start_offset=len(first))
    value = store.publish_value([before["cut_id"], after["cut_id"]])
    assert value["result"] is None
    assert value["numerator"] == 0 and value["denominator"] == 2
    reasons = {item["reason"]: item for item in value["coverage"]["issues"]}
    assert set(reasons) == {"immutable_key_conflict", "inexact_attribution"}
    assert {row["cut_id"] for row in reasons["immutable_key_conflict"]["coordinates"]} == {
        before["cut_id"], after["cut_id"],
    }
    assert store.replay(value["value_id"]) == value


def test_filter_distinguishes_null_zero_and_absence(work):
    store, source = work
    source.write_bytes(encode(row_id="c1", status="ok", grade="EXACT", price=None))
    first = store.publish_cut("calls", "generation-a")
    parents = [first["cut_id"]]
    assert store.publish_value(parents, where={"price": 0})["result"] == 0
    assert store.publish_value(parents, where={"price": None})["result"] == 1
    unknown = store.publish_value(parents, where={"wall_ms": 0})
    assert unknown["result"] is None
    assert unknown["coverage"]["issues"][0]["reason"] == "missing_filter_field"
    assert unknown["coverage"]["issues"][0]["fields"] == ["wall_ms"]


def test_unsafe_export_refuses_before_open_and_unsafe_row_never_spools(work, monkeypatch):
    store, source = work
    policy = store._exports["calls"]
    with pytest.raises(ArchiveError, match="forbidden_path"):
        Archive(store.root, {"calls": replace(policy, path=source.with_name("operator.token"))},
                max_cut_bytes=4096, disk_reserve_bytes=1)
    source.write_bytes(encode(row_id="c1", status="ok", grade="EXACT"))
    link = source.with_name("link.jsonl")
    link.symlink_to(source)
    other = Archive(store.root, {"calls": replace(policy, path=link)}, max_cut_bytes=4096, disk_reserve_bytes=1)
    with pytest.raises(ArchiveError, match="source_unavailable"):
        other.publish_cut("calls", "generation-a")
    with monkeypatch.context() as fault:
        def forbidden_open(_):
            pytest.fail("an unregistered source reached the file opener")

        fault.setattr(archive, "_open_export", forbidden_open)
        with pytest.raises(ArchiveError, match="unregistered_export"):
            store.publish_cut("unknown", "generation-a")

    # A configuration mistake cannot allow a forbidden field under a nested object.
    source.write_bytes(encode(row_id="c1", status="ok", usage={"private_argv": "UNSAFE-FIXTURE"}))
    policy = replace(policy, fields={**policy.fields, "usage": {"private_argv": str}})
    with pytest.raises(ArchiveError, match="^forbidden_export_field$"):
        Archive(store.root, {"calls": policy}, max_cut_bytes=4096, disk_reserve_bytes=1)
    with pytest.raises(ArchiveError, match="^unapproved_row$"):
        store.publish_cut("calls", "generation-a")
    assert list(store.objects.iterdir()) == []
    assert list(store.manifests.iterdir()) == []
    assert all(b"UNSAFE-FIXTURE" not in p.read_bytes() for p in store.root.rglob("*") if p.is_file())


def test_cursor_guards_rotation_rewritten_prefix_and_disk_headroom(work, monkeypatch):
    store, source = work
    first = encode(row_id="c1", status="ok", grade="EXACT")
    source.write_bytes(first)
    sealed = store.publish_cut("calls", "generation-a")
    second = encode(row_id="c2", status="ok", grade="EXACT")
    source.write_bytes(first.replace(b"c1", b"z9") + second)
    with pytest.raises(ArchiveError, match="source_prefix_changed"):
        store.publish_cut("calls", "generation-a", start_offset=len(first))

    replacement = source.with_name("replacement")
    replacement.write_bytes(first + second)
    replacement.replace(source)
    with pytest.raises(ArchiveError, match="source_generation_changed"):
        store.publish_cut("calls", "generation-a", start_offset=len(first))
    assert store.publish_cut("calls", "generation-b")["manifest"]["start_offset"] == 0

    monkeypatch.setattr(archive.shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
    with pytest.raises(ArchiveError, match="insufficient_disk_headroom"):
        store.publish_cut("calls", "generation-c")
    assert store.read_cut(sealed["cut_id"])["manifest"]["status"] == "CLOSED"


def test_cut_bound_requires_caller_to_narrow_snapshot(work):
    store, source = work
    row = encode(row_id="c1", status="ok", grade="EXACT")
    source.write_bytes(row * store.max_cut_bytes)
    with pytest.raises(ArchiveError, match="cut_byte_limit"):
        store.publish_cut("calls", "generation-a")
    assert list(store.objects.iterdir()) == []
    bounded = store.publish_cut("calls", "generation-a", end_offset=len(row))
    assert bounded["manifest"]["rows"] == 1


def test_genuine_toro_base_uses_native_archive_in_separate_store(tmp_path):
    root = Path(os.environ.get("VP_TORO_ROOT", "/nonexistent-toro"))
    cli = root / "ensayos/bench0-archivo/archivo.py"
    base = root / "tests/s23-tel-contrato/corpus/base.jsonl"
    if not cli.is_file() or not base.is_file():
        pytest.skip("AUSENTE — no inventar: upstream archive or approved base fixture")
    digest = "f4e99e80797c184db7f636998eebc8a3545a0fc14949c9bd3fc993c118f53ca7"
    toro = ToroBaseArchive(cli, tmp_path / "toro", base, digest, 4096)
    first = toro.ingest_base()
    assert first["publication"] == "created"
    assert first["extension_state"] == "AUSENTE"
    assert first["objects"]["base"]["sha256"] == digest
    second = toro.ingest_base()
    assert second["publication"] == "existing"
    assert second["manifest_sha256"] == first["manifest_sha256"]
    row = toro.row(digest, 1)
    assert row["row"]["schema"] == "toro.telemetria/v1"
    assert row["row"]["sequence"] == 1
    assert row["coordinates"]
    assert toro.verify()["status"] == "PASS"
    assert not (tmp_path / "objects").exists()

    refused = replace(toro, store=tmp_path / "refused", approved_digest="0" * 64)
    with pytest.raises(ArchiveError, match="base_digest_mismatch"):
        refused.ingest_base()
    assert not refused.store.exists()


@pytest.mark.parametrize("variant", ["whitespace", "boolean", "float"])
@pytest.mark.parametrize("operation", ["replay", "verify"])
def test_archive_rejects_readdressed_value_with_changed_encoding_or_type(work, variant, operation):
    store, source = work
    raw = encode(row_id="c1", status="ok", grade="EXACT")
    source.write_bytes(raw)
    cut = store.publish_cut("calls", "generation-a")
    value = store.publish_value([cut["cut_id"]])
    value_id = value["value_id"]
    assert value["result"] == 1
    assert store.verify()["status"] == "COMPLETE"
    assert store.replay(value_id) == value
    assert (store.objects / sha256(raw).hexdigest()).read_bytes() == raw

    data = (store.values / f"{value_id}.json").read_bytes()
    if variant == "whitespace":
        data += b"\n"
    else:
        replacement = b"true" if variant == "boolean" else b"1.0"
        data = data.replace(b'"result":1', b'"result":' + replacement)
    altered_id = sha256(data).hexdigest()
    assert altered_id != value_id
    (store.values / f"{altered_id}.json").write_bytes(data)

    if operation == "replay":
        reason = "noncanonical_seal" if variant == "whitespace" else "replay_mismatch"
        with pytest.raises(ArchiveError, match=reason):
            store.replay(altered_id)
    elif variant == "whitespace":
        with pytest.raises(ArchiveError, match="noncanonical_seal"):
            store.verify()
    else:
        report = store.verify()
        assert report["status"] == "PARTIAL"
        assert report["issues"] == [{"value_id": altered_id, "reason": "value_replay_mismatch"}]


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP F09: Verification rehashes a shared custody operand")
def test_gap_f09_verify_hashes_shared_operand_once(work, monkeypatch):
    store, source = work
    raw = encode(row_id="c1", status="ok", grade="EXACT")
    source.write_bytes(raw)
    cut = store.publish_cut("calls", "generation-a")
    parents = [cut["cut_id"]]
    all_rows = store.publish_value(parents)
    selected = store.publish_value(parents, where={"status": "ok"})
    assert all_rows["value_id"] != selected["value_id"]
    assert all_rows["result"] == selected["result"] == 1

    digest = archive._digest
    hashes = []

    def count_operand(data):
        if data == raw:
            hashes.append(len(data))
        return digest(data)

    with monkeypatch.context() as patch:
        patch.setattr(archive, "_digest", count_operand)
        assert store.verify()["status"] == "COMPLETE"

    object_id = cut["manifest"]["object_digest"]
    (store.objects / object_id).write_bytes(raw.replace(b"c1", b"z9"))
    damaged = store.verify()
    assert damaged["status"] == "PARTIAL"
    assert {"digest": object_id, "reason": "object_digest_mismatch"} in damaged["issues"]
    assert hashes == [len(raw)]


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP F10: Append checks only the most recent sealed span")
def test_gap_f10_append_rejects_rewrite_of_earliest_sealed_span(work):
    store, source = work
    first, second, third = (
        encode(row_id=row_id, status="ok", grade="EXACT") for row_id in ("c1", "c2", "c3")
    )
    source.write_bytes(first)
    sealed = store.publish_cut("calls", "generation-a")
    with source.open("ab") as stream:
        stream.write(second)
    latest = store.publish_cut("calls", "generation-a", start_offset=len(first))
    offset = latest["manifest"]["end_offset"]
    assert offset == len(first + second)

    with source.open("r+b") as stream:
        stream.write(first.replace(b"c1", b"z9"))
        stream.seek(offset)
        stream.write(third)
    assert source.stat().st_ino == sealed["manifest"]["source_identity"][1]
    assert source.read_bytes()[len(first):offset] == second
    assert (store.objects / sealed["manifest"]["object_digest"]).read_bytes() == first

    with pytest.raises(ArchiveError, match="source_prefix_changed"):
        store.publish_cut("calls", "generation-a", start_offset=offset)
