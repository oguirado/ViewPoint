# FC-BOOT-L Tier 1 owner

Run `daemon-adapter/tools/fcbootl --config "$MAIN_CONFIG" --socket "$TOOLS_SOCKET" --live-lines "$LIVE_LINES"` from a Python environment with the dependencies in `fc_boot_requirements.txt`. The supplied socket must match the private MAIN configuration. The command runs the single cell (`n1`) followed by the existing paired reservation (`a1`, `a2`). Each attempt must return the expected SUMSQ result and a verified release receipt before the run can succeed. The owner appends `LIVE_START` and `LIVE_END` to the existing operator-owned output file.

Use the existing MAIN owner configuration for the schema root, canonical private journal, Tools and MAIN signer pins, PSI policy, grant TTLs, single job and paired reservation. Add `socket_path` and `tier1_policy`, which contains `path` to a private owner policy file and its JCS `sha256`. The native command resolves the runtime from this policy. A caller-supplied `adapter` or `tier` returns `PROFILE_UNSUPPORTED`.

The policy needs these entries before provisioning the command.

| Entry | Required value |
|---|---|
| `profiles` | A map keyed by canonical `vp.capsule_profile/v1` SHA-256. An approved entry carries integer `tier`, the full profile `image` object, and an `artifacts` map of canonical path strings under `firecracker`, `kernel`, `init` and `config`. |
| `guardian` | `path`, `file_sha256` and the JCS `sha256` pinned by the profile. Supply the qualified guardian's canonical `cgroup` and observed `caps`. |
| `sandbox` | Canonical `path` and SHA-256 of the provisioned unprivileged Bubblewrap executable. |
| `cgroup_root`, `runtime_root`, `evidence_root` | The canonical roots registered with Tools. Main uses direct cgroup and RAM runtime leaves for each attempt. Tools verifies closure evidence against these roots and the host kernel. |
| `leaf_caps` | String values for `memory.high`, `memory.max`, `memory.swap.max`, `cpu.max`, `pids.max` and `cpuset.cpus`. Supply those fields also in the guardian's caps. |

The fixed R7 cell uses explicit network mode `none`. The execution identity must have KVM access and the approved local primary and KVM groups. The owner checks the VMM's credentials, mounts, API/vsock peers and Firecracker seccomp readback before guest work. The VMM sees a private root with read-only held artifacts, the KVM device and the per-attempt RAM directory.

If the CLI exits with `OUTCOME_UNKNOWN`, replay with `daemon-adapter/tools/fcbootl --config "$MAIN_CONFIG" --socket "$TOOLS_SOCKET" --replay-pending`. This reuses the persisted Tools transaction and fences a claim whose launch has uncertain custody. A later attempt requires its own fresh identifiers and authorization.

## Atalaya B4 custody

Answers: How do I validate and run the registered Atalaya B4 lane fixture?

Use the registered `atalaya-lanes-arm64-v1` profile for all attempts. Its artifact map also pins the `initrd`. Add `lane_custody` to the private Tier 1 policy with the canonical `path` of `tools/vp_fc_custody.py` in the approved Tools installation and its raw `sha256`. The same installation supplies the observer's Python dependencies. Recompute the outer Tier 1 policy digest after adding the pin.

MAIN owns the `api.sock` and `vsock.sock` listeners that relay traffic to the authenticated VMM peer. The VMM sees only its private subdirectory. MAIN calls the pinned Tools capture before VMM start and records the bindings in the signed reap evidence. The owner and Tools service need the same user and network namespaces and authority to reopen file handles on the registered tmpfs mount. Failed capture fences guest launch. Tools retains the charge if its independent inventory cannot prove that both captured sockets and the runtime directory retired.

Use `daemon-adapter/tools/fcbootl --check-config "$MAIN_CONFIG"` to validate the local Tier 1 policy without a socket exchange. Run the command above with the registered B4 configuration and a valid, exclusive live ledger. The gate requires guest `mount03` success, refusal of both cross-lane probes, clean independent lanes and the matching Tools-signed release on every attempt.

For the offline integration, set `FC_BOOT_TOOLS_ROOT` to the clean Tools checkout at `9373c8f30c126c7967e01d72702af17a4b5a2bee` and `FC_BOOT_CONTRACT_ROOT` to the accepted FC-BOOT-L contract directory. Run:

```sh
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G \
  env -u DISPLAY taskset -c 0-15 python3 -B daemon-adapter/internal/headless/fc_boot_tools_lanes_tests.py
```
