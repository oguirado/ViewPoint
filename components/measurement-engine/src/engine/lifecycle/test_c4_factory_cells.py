from dataclasses import replace
from hashlib import sha256
import inspect

import pytest

from engine.lifecycle import c4_factory_cells
from engine.lifecycle.c4_factory_cells import FACTORY_STRATA, replay_factory
from engine.lifecycle.stages import Assignment, Boundary, Cohort, Coordinate, Ownership


def factory_fixture(stratum="router-cold-1", *, asset=b"asset"):
    label = asset.decode("ascii")
    assignment = Assignment(f"attempt-{label}", Cohort("capsule", FACTORY_STRATA[stratum]),
                            "owner", "reader", "timer", Ownership("scope", 1), len(asset) * 1024,
                            "blender-image", f"service-{label}")
    boundaries = []
    for line, stage in enumerate((*assignment.cohort.stages, "retired"), start=1):
        producer = {
            "queued": "timer", "verified_operation": "reader", "finished": "timer",
            "retired": "reader",
        }.get(stage, "owner")
        boundaries.append(Boundary(
            stage, assignment.attempt_id, stage, "capsule", producer, assignment.allocation,
            line, "fixture-clock", Coordinate("a" * 64, "b" * 64, line),
            image_id=assignment.image_id, service_id=assignment.service_id,
            oracle_ok=True if stage == "verified_operation" else None,
            outcome="completed" if stage == "finished" else None,
            **dict.fromkeys(("process_gone", "lease_released", "resources_settled"),
                            True if stage == "retired" else None),
        ))
    expected = {
        "source_sha256": "c" * 64, "locator": f"fixture/{label}.glb",
        "published_sha256": sha256(asset).hexdigest(), "orientation": "outward",
        "geometry_sha256": "d" * 64, "materials": ["stone"], "textures": ["albedo"],
        "render_profile": "fixture", "views": ["front", "top"],
    }
    observed = {
        **expected, "attempt_id": assignment.attempt_id, "producer": assignment.oracle,
        "stratum": stratum, "service_id": assignment.service_id,
        "allocation": assignment.allocation, "clean_reimport": True, "reopened_bytes": asset,
        "census_complete": True, "remaining": [],
    }
    return assignment, boundaries, expected, observed


def run(cell, stratum, fixture):
    assignment, boundaries, expected, observed = fixture
    return replay_factory(cell, stratum, assignment, boundaries, expected=expected, observed=observed)


@pytest.mark.parametrize("stratum", tuple(FACTORY_STRATA))
def test_asset_planted_and_healthy(stratum):
    for asset in (b"authored-mesh", b"healthy-reference"):
        assert run("blender_asset_delivery", stratum, factory_fixture(stratum, asset=asset))["verified"] == 1


@pytest.mark.parametrize("field,value,issue", [
    ("orientation", "inward", "inverted_normal_mesh"),
    ("views", ["front"], "omitted_required_view"),
    ("locator", "fixture/previous.glb", "stale_publication_locator"),
    ("reopened_bytes", b"previous generation", "stale_publication_locator"),
])
def test_asset_distinguishes_independent_reimport_fault(field, value, issue):
    fixture = factory_fixture()
    fixture[3][field] = value
    assert run("blender_asset_delivery", "router-cold-1", fixture)["issues"] == (issue,)


def test_lifetime_plant_released_and_healthy():
    for asset in (b"authored-mesh", b"healthy-reference"):
        result = run("blender_worker_lifetime", "router-cold-1", factory_fixture(asset=asset))
        assert result["verified"] == 1
        assert result["attempt"].retained_charge_bytes == 0


@pytest.mark.parametrize("field,value,issue", [
    ("remaining", [("worker", 42)], "held_worker"),
    ("census_complete", False, "missing_worker_census"),
    *(("remaining", value, "missing_worker_census") for value in (False, 0, "", {})),
])
def test_lifetime_census_does_not_follow_valid_asset(field, value, issue):
    fixture = factory_fixture()
    fixture[3][field] = value
    assert run("blender_asset_delivery", "router-cold-1", fixture)["verified"] == 1
    assert run("blender_worker_lifetime", "router-cold-1", fixture)["issues"] == (issue,)


def test_missing_release_holds_original_charge():
    fixture = factory_fixture()
    fixture[1][-1] = replace(fixture[1][-1], lease_released=False)
    result = run("blender_worker_lifetime", "router-cold-1", fixture)
    assert result["verified"] == 0
    assert result["attempt"].retained_charge_bytes == fixture[0].reserved_bytes


@pytest.mark.parametrize("field,value,issue,same,helper,old,new", [
    ("clean_reimport", False, "missing_clean_reimport", False, "_same_assets",
     'if observed.get("clean_reimport") is not True:', 'if False:'),
    ("geometry_sha256", "z" * 64, "wrong_geometry_sha256", True, "_same_assets",
     '("source_sha256", "geometry_sha256")', '("source_sha256",)'),
    ("source_sha256", "e" * 64, "wrong_source_sha256", False, "_same_assets",
     '("source_sha256", "geometry_sha256")', '("geometry_sha256",)'),
    ("render_profile", "other-profile", "wrong_render_profile", False, "_same_assets",
     'if observed.get("render_profile") != expected["render_profile"]:', 'if False:'),
    ("materials", ["wrong-material"], "wrong_materials", False, "_same_assets",
     '("materials", "textures", "views")', '("textures", "views")'),
    ("textures", [""], "wrong_textures", True, "_same_assets",
     '("materials", "textures", "views")', '("materials", "views")'),
    ("producer", "unregistered-reader", "unbound_factory_reader", False, "replay_factory",
     'if not bound:', 'if False:'),
    *((field, value, "unbound_factory_reader", False, "replay_factory",
       'if not bound:', 'if observed.get("producer") != assignment.oracle:')
      for field, value in (("attempt_id", "foreign"), ("stratum", "mcp-cold-1"),
                           ("service_id", "foreign"), ("allocation", Ownership("scope", 2)))),
    ("views", [], "omitted_required_view", True, "_same_assets",
     '(field == "views" and not names)', 'False'),
    *((field, " ", issue, True, "_same_assets",
       'type(expected.get(key)) is not str or not expected[key].strip()', 'False')
      for field, issue in (("render_profile", "wrong_render_profile"), ("locator", "stale_publication_locator"),
                           ("orientation", "inverted_normal_mesh"))),
    ("unassigned_boundary", None, "unassigned_factory_boundary", False, "replay_factory",
     'if replay.unassigned:', 'if False:'),
    ("remaining", False, "missing_worker_census", False, "replay_factory",
     'type(observed.get("remaining")) is not list', 'observed.get("remaining") is None'),
])
def test_factory_faults_kill_removed_checks(field, value, issue, same, helper, old, new, monkeypatch):
    fixture = factory_fixture()
    if field == "unassigned_boundary":
        fixture[1].append(replace(fixture[1][0], row_id="foreign", attempt_id="foreign",
                                  coordinate=Coordinate("a" * 64, "b" * 64, len(fixture[1]) + 1)))
    else:
        fixture[3][field] = value
        if same:
            fixture[2][field] = value
    cell = "blender_worker_lifetime" if field == "remaining" else "blender_asset_delivery"

    def assert_rejection():
        assert run(cell, "router-cold-1", fixture)["issues"] == (issue,)

    assert_rejection()
    source = inspect.getsource(getattr(c4_factory_cells, helper))
    assert source.count(old) == 1
    namespace = globals() if helper == "replay_factory" else vars(c4_factory_cells)
    # Execute with the real helpers, then replace the one referenced by run().
    mutant_namespace = vars(c4_factory_cells).copy()
    exec(compile(source.replace(old, new), "<factory-mutant>", "exec"), mutant_namespace)
    monkeypatch.setitem(namespace, helper, mutant_namespace[helper])
    with pytest.raises(AssertionError):
        assert_rejection()
