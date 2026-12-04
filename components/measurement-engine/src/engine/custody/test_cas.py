from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
import os
import shutil

import pytest

from engine.custody import cas
from engine.custody.cas import CASError, EvidenceCAS
from engine.trials.proportions import reduce_proportions


PRIMARY = "primary-proportion"
BASELINE = "baseline-proportion"


def _encoded(value):
    return json.dumps(value).encode("utf-8")


def _object(store, digest):
    return store.root / "objects" / digest[:2] / digest[2:]


def _reduce_proportion(spec, operands):
    design, fixture, receipt, *rows = [json.loads(data) for data in operands]
    assert spec["statistic"] == "pooled_proportion"
    assert len({row[0] for row in rows}) == receipt["assigned_blocks"]
    assert all(row[1:3] == [fixture["stratum"], spec["arm"]] for row in rows)
    return reduce_proportions(rows, seed=design["seed"])


@pytest.fixture
def restored(tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    design = inputs / "design.json"
    design.write_bytes(_encoded({"seed": 17}))
    source = EvidenceCAS(tmp_path / "source")
    shared = [
        source.put(design),
        source.put(_encoded({"stratum": "synthetic"})),
        source.put(_encoded({"assigned_blocks": 3})),
    ]
    primary_rows = [[i, "synthetic", "B", count, 1, 0] for i, count in enumerate([1, 0, 1])]
    baseline_rows = [[i, "synthetic", "A", count, 1, 0] for i, count in enumerate([0, 0, 1])]
    primary_digests = [source.put(_encoded(row)) for row in primary_rows]
    baseline_digests = [source.put(_encoded(row)) for row in baseline_rows]
    stale_head = source.bind(PRIMARY, shared + primary_digests, {
        "statistic": "pooled_proportion", "arm": "B",
    })
    manifest = source.bind(BASELINE, shared + baseline_digests, {
        "statistic": "pooled_proportion", "arm": "A",
    })
    independent_manifest = tmp_path / "expected-manifest.json"
    independent_manifest.write_bytes(_encoded(manifest))
    expected = {
        PRIMARY: reduce_proportions(primary_rows, seed=17),
        BASELINE: reduce_proportions(baseline_rows, seed=17),
    }

    copy = EvidenceCAS(tmp_path / "restored")
    shutil.copytree(source.root, copy.root)
    shutil.rmtree(source.root)
    shutil.rmtree(inputs)
    return copy, json.loads(independent_manifest.read_bytes()), stale_head, expected


def test_recomputes_all_proportions_from_restored_cas(restored):
    store, manifest, _, expected = restored
    assert store.verify(manifest) is True
    actual = store.recompute(manifest, _reduce_proportion)
    assert actual == expected
    assert actual[PRIMARY]["by_stratum"]["synthetic"]["B"]["numerator"] == 2
    assert actual[BASELINE]["by_stratum"]["synthetic"]["A"]["numerator"] == 1
    assert {verdict["status"] for verdict in actual.values()} == {"PILOT"}


def _assert_refused(store, manifest, reason, verdict_ids):
    def forbidden_reducer(*_):
        pytest.fail("the reducer ran before evidence verification completed")

    for action in (lambda: store.verify(manifest), lambda: store.recompute(manifest, forbidden_reducer)):
        with pytest.raises(CASError, match=reason) as failure:
            action()
        assert failure.value.reason == reason
        assert failure.value.verdict_ids == tuple(sorted(verdict_ids))
        assert all(verdict_id in str(failure.value) for verdict_id in verdict_ids)


def test_missing_object_names_only_its_verdict(restored):
    store, manifest, _, _ = restored
    digest = manifest["verdicts"][PRIMARY]["operand_digests"][-1]
    _object(store, digest).unlink()
    _assert_refused(store, manifest, "missing_object", [PRIMARY])


def test_torn_shared_object_names_every_dependent_verdict(restored):
    store, manifest, _, _ = restored
    digest = manifest["verdicts"][PRIMARY]["operand_digests"][1]
    path = _object(store, digest)
    path.write_bytes(path.read_bytes()[:-1])
    _assert_refused(store, manifest, "object_digest_mismatch", [PRIMARY, BASELINE])


def test_stale_manifest_head_names_missing_verdict(restored):
    store, manifest, stale_head, _ = restored
    store.head.write_bytes(_encoded(stale_head))
    _assert_refused(store, manifest, "stale_manifest_head", [BASELINE])


@pytest.mark.parametrize("field", ["operand_digests", "recompute_spec"])
def test_stale_manifest_head_names_changed_binding(restored, field):
    store, manifest, _, _ = restored
    local = json.loads(store.head.read_bytes())
    local["verdicts"][PRIMARY][field] = manifest["verdicts"][BASELINE][field]
    store.head.write_bytes(_encoded(local))
    _assert_refused(store, manifest, "stale_manifest_head", [PRIMARY])


def test_stale_manifest_head_names_unpinned_verdict(restored):
    store, _, stale_head, _ = restored
    _assert_refused(store, stale_head, "stale_manifest_head", [BASELINE])


def test_truncated_manifest_head_names_all_pinned_verdicts(restored):
    store, manifest, _, _ = restored
    store.head.write_bytes(store.head.read_bytes()[:-1])
    _assert_refused(store, manifest, "invalid_manifest_head", [PRIMARY, BASELINE])


def test_missing_manifest_head_names_all_pinned_verdicts(restored):
    store, manifest, _, _ = restored
    store.head.unlink()
    _assert_refused(store, manifest, "missing_manifest_head", [PRIMARY, BASELINE])


def test_put_preserves_exact_bytes_and_validates_digests(tmp_path):
    store = EvidenceCAS(tmp_path / "store")
    operand = b"\x00raw\xff\n"
    path = tmp_path / "fixture.bin"
    path.write_bytes(operand)
    digest = sha256(operand).hexdigest()
    assert store.put(path) == store.put(operand) == digest
    assert _object(store, digest).read_bytes() == store.get(digest) == operand
    with pytest.raises(CASError, match="invalid_digest"):
        store.get("../fixture.bin")


def test_constructor_rejects_forbidden_root_as_cas_error(tmp_path):
    with pytest.raises(CASError) as failure:
        EvidenceCAS(tmp_path / "operator.token")
    assert failure.value.reason == "forbidden_path"
    assert failure.value.verdict_ids == ()


def test_put_rejects_missing_source_as_cas_error(tmp_path):
    store = EvidenceCAS(tmp_path / "store")
    with pytest.raises(CASError) as failure:
        store.put(tmp_path / "missing.bin")
    assert failure.value.reason == "source_unavailable"
    assert failure.value.verdict_ids == ()


def test_writer_wraps_missing_store_parent(tmp_path):
    store = EvidenceCAS(tmp_path / "missing-parent" / "store")
    with pytest.raises(CASError) as failure:
        store.put(b"fixture")
    assert failure.value.reason == "cas_write_failed"
    assert failure.value.verdict_ids == ()
    assert isinstance(failure.value.__cause__, FileNotFoundError)


def test_put_rejects_existing_torn_object(tmp_path):
    store = EvidenceCAS(tmp_path / "store")
    operand = b"fixture"
    path = _object(store, store.put(operand))
    damaged = operand[:-1]
    path.write_bytes(damaged)
    with pytest.raises(CASError) as failure:
        store.put(operand)
    assert failure.value.reason == "object_digest_mismatch"
    assert path.read_bytes() == damaged


def test_put_retry_syncs_object_directories(tmp_path, monkeypatch):
    store = EvidenceCAS(tmp_path / "store")
    operand = b"fixture"
    digest = store.put(operand)
    synced = []
    sync_dir = cas._sync_dir

    def record_sync(path):
        sync_dir(path)
        synced.append(path)

    monkeypatch.setattr(cas, "_sync_dir", record_sync)
    assert store.put(operand) == digest
    assert {store.root, store.objects, _object(store, digest).parent} <= set(synced)


@pytest.mark.parametrize(("updated", "mtime_delta"), [(b"abc", 0), (b"ABCDEF", 10**9)])
def test_put_refuses_source_modified_after_open(tmp_path, monkeypatch, updated, mtime_delta):
    source = tmp_path / "fixture.bin"
    source.write_bytes(b"abcdef")
    store = EvidenceCAS(tmp_path / "store")
    open_export = cas._open_export

    @contextmanager
    def open_then_modify(path):
        with open_export(path) as (stream, info):
            source.write_bytes(updated)
            os.utime(source, ns=(info.st_atime_ns, info.st_mtime_ns + mtime_delta))
            yield stream, info

    monkeypatch.setattr(cas, "_open_export", open_then_modify)
    with pytest.raises(CASError) as failure:
        store.put(source)
    assert failure.value.reason == "source_changed_during_put"
    assert failure.value.verdict_ids == ()
    assert not store.root.exists()


def test_bind_names_attempted_verdict_when_manifest_is_corrupt(tmp_path):
    store = EvidenceCAS(tmp_path / "store")
    digest = store.put(b"fixture")
    store.bind(PRIMARY, [digest], {})
    damaged = b"{corrupt"
    store.head.write_bytes(damaged)
    with pytest.raises(CASError) as failure:
        store.bind(BASELINE, [digest], {})
    assert failure.value.reason == "invalid_manifest_head"
    assert failure.value.verdict_ids == (BASELINE,)
    assert store.head.read_bytes() == damaged


def test_bind_is_idempotent_and_rejects_conflicting_or_unavailable_operands(tmp_path):
    store = EvidenceCAS(tmp_path / "store")
    digest = store.put(b"fixture")
    spec = {"seed": 4}
    manifest = store.bind(PRIMARY, [digest, digest], spec)
    spec["seed"] = 5
    assert store.bind(PRIMARY, (digest, digest), {"seed": 4}) == manifest
    with pytest.raises(CASError, match="verdict_binding_conflict") as failure:
        store.bind(PRIMARY, [digest, digest], spec)
    assert failure.value.verdict_ids == (PRIMARY,)
    with pytest.raises(CASError, match="missing_object") as failure:
        store.bind(BASELINE, [sha256(b"absent").hexdigest()], spec)
    assert failure.value.verdict_ids == (BASELINE,)
    assert store.verify(manifest)
    assert store.recompute(manifest, lambda spec, operands: (spec, operands)) == {
        PRIMARY: ({"seed": 4}, (b"fixture", b"fixture")),
    }


def test_concurrent_bindings_all_reach_the_manifest(tmp_path):
    root = tmp_path / "store"
    digest = EvidenceCAS(root).put(b"shared")

    def bind(index):
        return EvidenceCAS(root).bind(f"verdict-{index}", [digest], {"index": index})

    with ThreadPoolExecutor(max_workers=4) as executor:
        snapshots = list(executor.map(bind, range(8)))
    head = max(snapshots, key=lambda manifest: len(manifest["verdicts"]))
    assert set(head["verdicts"]) == {f"verdict-{index}" for index in range(8)}
    assert EvidenceCAS(root).verify(head)


def test_interrupted_rename_leaves_no_partial_object_or_manifest(tmp_path, monkeypatch):
    store = EvidenceCAS(tmp_path / "store")
    digest = store.put(b"existing")
    manifest = store.bind(PRIMARY, [digest], {})
    new_digest = sha256(b"new").hexdigest()

    def interrupt(*_):
        raise OSError("interrupted rename")

    with monkeypatch.context() as patched:
        patched.setattr(cas.os, "replace", interrupt)
        with pytest.raises(CASError) as put_failure:
            store.put(b"new")
        with pytest.raises(CASError) as bind_failure:
            store.bind(BASELINE, [digest], {})
    assert put_failure.value.reason == bind_failure.value.reason == "cas_write_failed"
    assert put_failure.value.verdict_ids == ()
    assert bind_failure.value.verdict_ids == (BASELINE,)
    assert str(put_failure.value.__cause__) == "interrupted rename"
    assert str(bind_failure.value.__cause__) == "interrupted rename"
    assert not _object(store, new_digest).exists()
    assert not list(store.root.rglob(".pending-*"))
    assert store.verify(manifest)
    assert store.put(b"new") == new_digest
    assert store.verify(store.bind(BASELINE, [new_digest], {}))


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP F04: The CAS manifest does not bind the verdict output")
def test_gap_f04_expected_verdict_survives_changed_reducer(restored):
    store, manifest, _, expected = restored
    assert manifest["schema"] == "viewpoint.evidence.cas.v1"
    assert store.verify(manifest)
    assert store.recompute(manifest, _reduce_proportion) == expected
    assert {verdict["status"] for verdict in expected.values()} == {"PILOT"}

    def changed_reducer(spec, operands):
        return {**_reduce_proportion(spec, operands), "status": "different"}

    try:
        actual = store.recompute(manifest, changed_reducer)
    except CASError as failure:
        assert failure.verdict_ids
        assert set(failure.verdict_ids) <= expected.keys()
    else:
        assert actual == expected
