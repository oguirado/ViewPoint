# ViewPoint v0.3.4-rc.3 pre-release candidate

- B5 includes F1 ATA-B3 and the orphan-settlement fixes. Intake receipt `g02-d0vc2r27` records private G02 CLI 6/6 and MCP 6/6 [CITED] on `36037b5a5993af17f9bb32648414ffe0e057bdcc`. Earlier snapshot attempts did not pass: `g02-1uthcwj0` and `g02-0q683uqx` refused MCP guardian recovery at launch registration with `ISOLATION_UNVERIFIED`, and both runs were later moved to the private quarantine; `g02-q001vhrg`, `g02-jfdh7ckz` and `g02-50hj9wcx` refused admission with `G02_ADMISSION_ACCOUNTING_UNPROVED`. Live private G02 evidence for this exact commit is kept with the release receipts outside the tree; this file makes no live claim.
- AI Computer Use is live in the private Notepad VM in the accepted CU-VM and CU-VM2 intake. The installed G02 and operator T20 gates are pending.
- Firecracker supports headless boot and the F2-3A guest graphics renderer and vsock bridge. Host-side graphical integration is pending.
- LegacyVision updates Vision Engine to v0.2.4-rc1 and Wender Agent to v0.3.9-rc1. The measurement engine adds capture and sink verification.
- LegacyVision's identity-probe suite has three inherited failures [MEASURED] reproduced at intake. The measurement engine's `src/docs/DECISION_QUESTIONS.json` uses portable paths.
- REA is held for rc.4. The candidate carries the public parent's REA tree.
- The known capsule add race can refuse a private lane. Confirm that custody has settled before retrying.
- Guardian recovery refused at launch registration because the desk scope was not exactly the sealed members when it froze. Root cause: the desk's own daemon adapter accepted the VM display target and re-ran a failing `docker exec` into a nonexistent `srf-vm-*` container every 0.1 to 2 seconds, so short-lived children sat in the frozen scope and pinned Tools journaled `ISOLATION_UNVERIFIED`. This is a latent defect in public main since `a730a926` ("deps: Fix private ARM64 VM frame allocation"), not a LegacyVision or Medicion change. Two fixes: the DISPLAY tap no longer starts the container relay on a direct-QEMU desk (`DISPLAY_VM_NO_CONTAINER`), and the private authority's fence thaws and refreezes the scope for at most 1.5 seconds until only the sealed members remain, while a resident outsider is still refused. The recovery command names the lane's durable owner; that rewrite is unit-tested only.
- Private G02 adds a recovery mode, `G02_RUN.sh --private --recover <receipts>`, for an authority that stopped with an unsettled run. Live G02 run `g02-zwko6cci` refused its CLI guardian-recovery open with `PSI_PRESSURE_EXCEEDED` after Tools had stored that refusal, so its authority stopped with one open never-born run and the admission claim blocked every later private run. The emitted stop and replay needed the stopped authority. The recovery restarted the same unit on its retained state, replayed the original grant transaction, closed the run as refused with zero reservations, and released the claim; this was the third such orphan and the first settled without quarantine. The driver now closes a pre-reservation Tools refusal before the authority stops. With pinned Tools `8a00cea`, a custodian that fails after VM birth stays unsettleable, as before.
- Hosted CI for this candidate and a verified HP KEEP are ABSENT — do not invent.

## Source revisions

| Intake | Revision |
|---|---|
| F1 ATA-B3, F2-BOOT, ORPHAN-SETTLE, ORPHAN-FIX, CU-VM and CU-VM2 | `f135d29c5d27e617ad3cf860b536626265e0825a` |
| F2-3A guest bridge tests | `ec0b42d8d73f42cbe831452a8ff2e5df82426ed8` |
| F2-3A guest renderer and bridge | `f421e904b74acb5e83771be75598d95696e9c46a` |
| LegacyVision | `8ecc608c249b4fcb866926092811930f5fb9cdfc` |
| Measurement engine | `ff19b3391892af24c68d073f45e6e48db3b784ba` |
| Registration settle fence (`vp-main-1/cu-vm`) | `5def4b368f06b05dd3c24ee26d606299de57044e`, `acc79abd726f39e2c5ddade12b708d212a27b391` |
