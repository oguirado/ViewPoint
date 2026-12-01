#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
set -euo pipefail

scene=components/video-rea/game/scene
track=components/video-rea/game/track
evidence=${RF_V_PUBLIC_EVIDENCE:-}
if [[ -z $evidence || ! -f $evidence/replan/rf-v-fixture-prep/RECEIPT.json ||
      ! -f $evidence/seed/visual/SEAL.json || ! -f $evidence/seed/adverse/FIXTURES.json ]]; then
    echo 'HOLD: RF-V public evidence is missing.' >&2
    exit 3
fi

scene_receipt=$scene/prior_receipts/FIXR_GAME.json
track_receipt=$track/UNIT_RESULT.json
sha256sum --check --status <<EOF
53015bcbea25720d15c1d2df26648a679b9b2bd08961890394a5fbffce057ee1  $scene_receipt
5a6bc251595a80c2158589369ea7e72e392f993850d9a723425d6b48081e202c  $track_receipt
EOF

# Qualification and fit tests request scratch directories adjacent to their source files.
# Run the original commands in a private copy under the scene write surface.
scratch=$(mktemp -d "$scene/.b14-discovery.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
tar --exclude="$scene/.b14-discovery.*" --exclude=__pycache__ -cf - \
    components/video-rea components/vp-direct/schemas/vp.artifact_ref_v1.schema.json |
    tar -xf - -C "$scratch"

(
    cd "$scratch"
    unset G1A_DEV_DECODED G1A_DEV_TRUTH
    scope=(systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0
           env PYTHONPATH=components/video-rea TMPDIR="$PWD/$scene")
    "${scope[@]}" python3 -B -m game.scene.fixture_v1 verify \
        --output "$scene/fixture_candidate" \
        --receipt-sha256 023e986dc87a341e3641d714510a8ab3a0cc7e231207d0780da95766836a4d71 \
        --prep "$evidence/replan/rf-v-fixture-prep" --visual "$evidence/seed/visual"

    for receipt in "$scene_receipt" "$track_receipt"; do
        echo "Running $receipt"
        command=$(jq -er '.tests_cmd | select(type=="string" and length>0)' "$receipt")
        bash -e -o pipefail -c "$command"
    done

    "${scope[@]}" python3 -B -m unittest \
        game.fit.tests.test_v2.MeasurementTests game.fit.tests.test_v2.DistributionTests
)
