set -euo pipefail
unset DISPLAY WAYLAND_DISPLAY
(cd motion_scene && /usr/bin/python3 -B -m unittest discover -s tests)
# These cases require host RAM admission or an effective systemd scope.
for component in look rig production; do
  (
    cd "$component"
    /usr/bin/python3 -B - "$component" <<'PYTHON'
import sys
import unittest

host_only = {
    "look": {
        "test_look.BlenderTests.test_build_resume_and_vision_disposition",
    },
    "rig": {
        "test_rig.RigTest.test_oracle_compares_explicit_native_scene_inputs",
        "test_rig.RigTest.test_oracle_synth_reopens_fixture_and_measures_neutral_bind",
    },
    "production": {
        "test_production.ProductionTests.test_episode_background_render_archive_restore_and_resume",
    },
}[sys.argv[1]]

def iter_cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from iter_cases(item)
        else:
            yield item

loaded = unittest.defaultTestLoader.discover("tests")
cases = {case.id(): case for case in iter_cases(loaded)}
if loaded.countTestCases() != len(cases) or not host_only < cases.keys():
    raise SystemExit("studio test selection is incomplete")
for test_id in sorted(host_only):
    print(f"Host prerequisites required: {test_id}", flush=True)
result = unittest.TextTestRunner().run(unittest.TestSuite(
    case for test_id, case in cases.items() if test_id not in host_only))
raise SystemExit(not result.wasSuccessful() or bool(result.skipped))
PYTHON
  )
done
