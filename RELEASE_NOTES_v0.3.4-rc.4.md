# ViewPoint v0.3.4-rc.4 pre-release candidate

- Architecture documentation: verified architecture evidence, runbooks, recovery and integration checks, and an improved index rebuild.
- Capsule add race: the add path no longer races a concurrent capsule registration (CAPSULE-ADD-RACE).
- Measurement: the measurement daemon, core emitters (EMIT-CORE-G) and the measurement-engine intake (PLUMB-IN) are integrated; the CLI reports measurement refusals; Python row build identity is carried where its integration is complete, and the incomplete part is reverted.
- ProDesk F3-1: the SOL policy and transition contracts are integrated offline. Live ProDesk steps are not claimed here.
- Every unit above was accepted after an independent cross-family review before integration; the integration was reviewed again as a whole.
- Hosted CI for this exact commit and a verified HP KEEP are recorded with the release receipts outside the tree; this file makes no live claim.
