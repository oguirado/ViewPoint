# Source evidence
Repository oguirado/wender-agent checked out at ref `bridge/integration`, commit `f0c75b21d8114ce58e9a0c66ad3a3dc3fb62a9a0`.

# Evidence answers
- E0 (request_index 0): `b00888bc44e501004b6f36dbec231c0fb741a246dd04e34f364df8dad6a1c03c`
- E1 (request_index 1): `        rx = (reg["x"] * 1000000) // dpr_ppm`
- E2 (request_index 2): `function wenderViewport(win) {`

# Changes
- `tests/test_jq1_a5_cross_dpi_rerasterization_c.py`: Added adversarial Test C for fractional-DPR fusion drift without assuming exact area equality after rerasterization. Constructed schema-valid actionable controls in RAM at CSS boxes button x 11,y 13,w 47,h 23, textbox x 75,y 13,w 121,h 23, checkbox x 11,y 51,w 15,h 15. Rerasterized endpoints separately at dpr_ppm 1000000, 1250000 and 2000000 with integer nearest rounding `(coord * dpr_ppm + 500000) // 1000000`. Called `fuse_regions` and verified identical hit identifiers, canonical ordering, no false unmatched controls, and bounded CSS edge drift <= 1 px using an independent endpoint-normalization reference. Added the A5-D3 regression test using physical region x 16,y 0,w 1,h 5 at dpr_ppm 1250000 against a one-pixel CSS node x 12,y 0,w 1,h 4, marking the live assertion requiring that recovered hit with `unittest.expectedFailure` and an A5-D3 comment.
- `.wavemind/bridge/outbox/jules/jq1-a5-cross-dpi-rerasterization-c/a1/result.json`: Bridge result metadata.
- `.wavemind/bridge/outbox/jules/jq1-a5-cross-dpi-rerasterization-c/a1/report.md`: Bridge task report.

# Test output observed
- `python3 -m unittest tests.test_jq1_a5_cross_dpi_rerasterization_c`:
```
x.
----------------------------------------------------------------------
Ran 2 tests in 0.002s

OK (expected failures=1)
```
- `python3 -m unittest discover -s tests -t .`:
```
..............................................sx....xxxx............ss.....................................................sssssss.......................................................
----------------------------------------------------------------------
Ran 185 tests in 2.320s

OK (skipped=10, expected failures=5)
```
- `python3 -m unittest tests.test_repo_conventions`:
```
.......
----------------------------------------------------------------------
Ran 7 tests in 0.237s

OK
```

# Limitations
- None.

# ABSENT
- None.
