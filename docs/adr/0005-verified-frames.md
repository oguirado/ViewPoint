# Bind observations and actions to the active desk incarnation

## Which thumbnails can I reuse after a desk was replaced?

Answers: verified frame, desk incarnation, thumbnail, capture, input target, DESK_REPLACED, STALE_FRAME, OWNER_BUSY.

Discard the cached thumbnail and input target after `DESK_REPLACED`. Resolve the current `capsule_id` and `incarnation`, then capture and verify a fresh frame before showing the thumbnail or targeting input. On `STALE_FRAME`, discard the old frame and re-observe the same desk if its binding is still active. `docs/AGENT_CONTRACT.md:63` · `docs/AGENT_CONTRACT.md:115` · `docs/AGENT_CONTRACT.md:116` · `docs/b5/G02_RUN.sh:495`

### Decision and rationale

Bind every displayed thumbnail and frame-derived input target to a verified observation of the active incarnation. Correlate the capture reply, match its `capsule_id` and `incarnation`, and verify `frame.sha256`. A `frame_ready` or `frame_ref/v0.2` notification prompts a capture. The private runner checks the active incarnation record against the attempt and boot, verifies the capture from the desk's own directory, and checks that the active record stayed unchanged during capture. It also checks that the restored input evidence belongs to that incarnation. `docs/AGENT_CONTRACT.md:73` · `docs/AGENT_CONTRACT.md:76` · `docs/b5/G02_RUN.sh:345` · `docs/b5/G02_RUN.sh:495` · `docs/b5/G02_RUN.sh:512` · `docs/b5/G02_RUN.sh:541`

### Consequences

Keep at most one desk call in flight per `capsule_id`. When the owner lock returns `OWNER_BUSY`, wait for the in-flight call and preserve the refusal. Reconcile any uncertain delivery before retrying input. After confirmed release from human control, verify a fresh frame before resuming focus or input. Verify the effect of delivered input with a separate capture. `docs/AGENT_CONTRACT.md:63` · `docs/AGENT_CONTRACT.md:75` · `docs/AGENT_CONTRACT.md:76` · `docs/AGENT_CONTRACT.md:78` · `docs/AGENT_CONTRACT.md:110`

### Effective pin and stewardship

Effective at `5a1e9b271265ff207ee3601c6547a4ec20a6af3e` for the bound `qemu-desk` CLI and MCP contract. The private G02 runner witnesses the capture and input checks. Installed G02/T20 qualification remains unverified. MAIN stewards this decision with `vision-engine` and `wender-agent`. The desk agent contract supplies the decision source. `docs/AGENT_CONTRACT.md:63` · `docs/b5/G02_RUN.sh:495` · `docs/b5/G02_LIVE_SCRIPT.md:171` · `OWNERSHIP.json:5` · `OWNERSHIP.json:6`
