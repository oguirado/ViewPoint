<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# LAND-L4 · PASS

Landed 104 product files [MEASURED] in `feat/studio-pipeline`. The release exposes 21 typed slot contracts and 3 MCP tools [MEASURED]. The registry rebuild reproduced the sealed payload byte for byte. Verified 102 source file pins [MEASURED] against the predecessor manifests. [Product usage](/home/OPERATOR/Documentos/publish/wt-studio-pipeline/components/studio/production/USAGE.md)

| Gate | Outcome [MEASURED] | Projected RAM headroom [MEASURED] |
| --- | --- | --- |
| `./check.sh positive` | rc 0, 11 tests passed | 26.08 GiB |
| `./check.sh negative` | rc 1, 8 intended refusals verified | 26.85 GiB |

Both gates ran offline with measured cgroup limits of 6 GiB high, 8 GiB max and 0 GiB swap, CPU affinity 0–15 and niceness 15 [MEASURED]. The positive gate exercised a background Blender episode render, mux, archive, restore and identical-request resume. It also checked editorial conform, short frame order, asset search and offline rclone staging, series ZIP reproducibility, pinned adapter conform, and blind review replay and HOLD. [Positive receipt](positive.json) · [Negative receipt](negative.json)

Product configuration supplies catalogue roots, material names, destination approvals and observer seats. Existing receipt schema identifiers were retained. The registered SET render/reopen route, reuse cold build, live observer scoring and independent production release are AUSENTE in the landing verification. Source production HOLD rulings still apply. `RP4_UNITS.jsonl` entry for `LAND-L4` is AUSENTE. The landing used the assignment in SOURCE 2 [CITED]. No contract stubs.
