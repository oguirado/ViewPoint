#!/usr/bin/env bash
set -euo pipefail

# The activation tests require trusted ancestors for their state files.
# Give the suite a private /tmp backed by the assigned worktree surface.
umask 077
scratch=$(mktemp -d "$PWD/components/video-rea/slot_host/projections/.q1-tests.XXXXXXXX")
trap 'rmdir "$scratch/repo" 2>/dev/null || true; rmdir "$scratch"' EXIT
bwrap --ro-bind / / --dev /dev --bind "$scratch" /tmp --ro-bind "$PWD" /tmp/repo \
    --unshare-net --chdir /tmp/repo --clearenv \
    --setenv PATH /usr/bin:/bin --setenv LC_ALL C.UTF-8 --setenv TMPDIR /tmp \
    --setenv PYTHONPATH /tmp/repo/components/video-rea -- \
    bash -eu -c '
        for suite in compare projections runtime; do
            python3 -B -m unittest discover -s "components/video-rea/slot_host/$suite/tests" -t components/video-rea -q
        done
        python3 -B -m unittest discover -s components/video-rea/slot_host/adapters/rea/tests -p test_adapter_gate.py -q
    '
