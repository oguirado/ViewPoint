# R3 install plan: rebuilt-image enrollment and the `add` / `stop` registry

Status: prepared, not executed. No installed record, service or container was changed. Written on `vp-main-1/scaler-B5` over parent `fc83659094da878ed381bf1c9faa6b6045785c74`. Values marked [MEASURED] were read or recomputed in this round as uid 1000. Facts the repository does not carry are ABSENT — do not invent (AUSENTE).

## 1. Decide before any step runs

| # | Decision | Fact | Evidence |
|---|---|---|---|
| D1 | Which closure is enrolled | The tree's qualification pins and the operator's rebuilt image are two different closure sets (section 3). This plan measures the rebuilt image as the brief asks. That set never ran the real-QEMU suite. | `daemon-adapter/internal/headless/b5_qualification.py:15-29` [CITED]; section 3 [MEASURED] |
| D2 | Where the Tools successor lives | The running `vp-fcbootl-next.service` is a transient unit whose `ExecStart` and `WorkingDirectory` point into a tree that no longer exists. It cannot be restarted or re-created until a Tools checkout is restored. | `systemctl --user cat vp-fcbootl-next.service` [MEASURED] |
| D3 | Who signs the enrollment | The tree signs no enrollment. | section 7 |
| D4 | Which MAIN package is installed | The successor registry must point at an installed controller tree and its binaries. The packaging step that produced the current one is not in this tree. | ABSENT — do not invent |

## 2. Pins this plan installs

Measured with the production measurer `measure_notepad_vm_profile()` against image `sha256:164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37` and host binaries built from the tracked `components/OpenSuperficies` with the production builder. Docker and Go were stubbed to fail during measurement, so nothing inspected an image or built a binary by accident. Two independent rebuild-and-measure runs, each from a fresh copy of the cached closure, gave the same pins.

| Pin | Value | Depends on |
|---|---|---|
| Image id | `sha256:164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37` (`opensuperficies-vm-arm64:0.1.0`, linux/arm64, created 2026-11-29T18:50:24+01:00) | operator rebuild |
| In image `/usr/local/share/srf-vm/Image` | `aa0d088fd36b5205d7485b667dbe74c77f0bc8fb74c8647901f3a0efcb208c8f` (60,626,952 B) | image |
| In image `/usr/local/share/srf-vm/root.raw` | `01c9e47100d93bd094620815960a9c59c9f4ac0cff9ee6a2df6b2ca4b73f7c8d` (3,222,290,944 B) | image |
| In image `/usr/local/share/srf-vm/MANIFEST.sha256` | `21548df6b3049acd155db3829d3a5a13c4b76a4a7903af0616a87d85cf78db24` (147 B) | image |
| In image `/usr/local/bin/srf-vm-entry` | ABSENT — do not invent. `docker cp` reports `Could not find the file`; `/usr/local/bin` holds only `identity-entrypoint.sh`. The relay the desk runs is the closure's `bin/srf-vm-entry`, compiled from the tree at enrollment. | `extract_vm_closure`, `qemu_desk_launch.py:961-1046` |
| Closure `bin/srf-vm-entry` | `8ce88bf75ab82607456741396083564505dd6f8c2a96d2aa85c266e9caa71932` (5,487,357 B) | tracked source |
| Closure `bin/srf-identity-surface` | `17765ef6ea5e3c79dbc5757403bc63e977dcaac142d0fac01feeec8ea8ac9598` | tracked source |
| Closure `bin/srf-identity-admin` | `eff3cd9f86419e4e1ba950e1dfb33e3e933dee581bf7306bb612a1b7eaab5e4d` | tracked source |
| Closure `qemu/bin/qemu-system-aarch64` | `e19e11bd054ccf0f3cfcea8e0acdcc4288de6abd2ed6c30f743092c362eb2673` | image |
| `closure-manifest.json` | `d57f4223ff0ab381df2451a1e1332ede6908af3246dcb41ffb0e2b9a34ea9b13` | image and tracked source |
| Launcher `qemu_desk_launch.py` | `a3d2b27d0a6ff443e65ac25b60088bdd9f7b10985d0c7338e034b490af1ed665` | tree |
| `runtime_sha256` | `597dd612a1111e1e7601551d66c47fcfcd3395e245f876d70cd5d5b66ba807e0` | launcher, Core and adapter binaries, closure |
| `config_sha256` | `eb7a374c7f72ea5310772afb5b5d1c495e1de8f14bee0c2e554f6b4dc9ba7b99` | absolute `MV_CONTRACT_DIR`, the relay digest |
| Guardian JCS (`5fa60fb6c39afb39865e0b2a5cc67ed1874f0103586159c4e09294e1de559754`) and raw (`ea4d4a70de5ceba26b72cc0b6bc100d756df4c74d31233234288c27934af7af7`) | guardian `waves/LIVE/cell/guardian.json`, mode 0600 | guardian bytes |
| Desk profile JCS | `680b8a03d543d4410025d982bef3da0fca4d63b5a13c1d395b973c3c33054b03` | every row above |
| Driver `b5_desk_driver.py` | `b7ef5658cf892753279c813ba377be141f7c156384c70fa3592eaa76cf71a286` | tree |
| `adapter_ops.json` | `8442fba693d85223962c803e114061935b4501036f56e40fc809baff87cf1417` | tree |
| Catalog registry digest | `d95ccf668f4b1bc8716dccb9261d63015b1f8d76948a83d10389813160c5d77c` | tree |
| CLI / MCP manifest | `da1cfed9b1c49eba1379be8eb87058934c462a4535e8128f56666c2b213d8217` / `e14309d9557790effbabda2796f9ed5e4a86e4f1f8d12ce1627f3475f36a9f22` | tree |
| Tools revision | `6b84c9f3f4f11b7234b4c911d5ffa8d6efb349b0` | Tools owner |

Three rows change with the install location and must be measured again there, never copied from this table: `config_sha256`, `runtime_sha256` and the desk profile JCS. `MV_CONTRACT_DIR` is the registered tree's `contracts/v0.2`, and `runtime_sha256` covers the installed `metaviewer-core` and `mv-daemon-adapter`.

## 3. The two closure sets

| | A. Rebuilt image, tracked-source build (this plan) | B. Real-QEMU qualified set (tree pins) |
|---|---|---|
| Image id | `sha256:164081061468f263…`, held by Docker | `sha256:4e95e0e219a1195959028c97e8cccaa7039c2769c30e2a372637460657f10d83`, not held by Docker |
| What the image is | The operator's rebuild of 29 Nov | A hand-written OCI config over one layer, printed as "test-only OCI image config" by `/tmp/b5r2.U1P4JW/build-test-closure.sh` (scratch, not in the tree) |
| Guest `root.raw` / `MANIFEST.sha256` | `01c9e471…` / `21548df6…`, equal to the image bytes | `86d578f4…` / `25a3e518…`: the image root filesystem patched with `debugfs` |
| `bin/srf-vm-entry` | `8ce88bf7…`, reproducible from the tracked commit | `99561c36…`: same toolchain and flags, different bytes; not reproducible from any committed tree |
| Closure manifest | `d57f4223…` | `cd10e2c5…`, under `/tmp/b5r2.U1P4JW/closure` |
| Desk profile JCS | `680b8a03…` | `f9d644749fc40d5c90a5ef2e3d7b0894fa94fcdea4b1ce0618850db7f0d0fcb4`, the tree's `DESK_PROFILE_SHA256` |
| Real-QEMU suite | never run | 8/8 in two of three R2g runs |

Set B is what `b5_qualification.py` pins and what the standby record qualified. It exists only in a scratch directory. Enrolling set A therefore reopens the real-QEMU gate (`B5_REPLAN_F4_ASTRA.md`: any closure change reopens its dependent gates). MAIN and the operator choose: qualify set A before the install, or turn set B into a real image and load it.

## 4. Files to align

| File | Mode | Today [MEASURED] | Target |
|---|---|---|---|
| `~/.local/state/viewpoint-tools/fcbootl-next/service.json` | 0600 | `profiles` keys `5acc992f…`, `858d3dae…`, `eddbcd50…`, all `guardian_digest_mode: raw-sha256`, `guardian_sha256: ea4d4a70…`; `cutover_sha256: 2c6c4b5e…` | add one entry keyed by the new profile JCS with `guardian_digest_mode: jcs-sha256` and `guardian_sha256` = the guardian JCS; keep `socket_path`, `runtime_root`, `cgroup_root`; recompute `cutover_sha256` if `cutover.json` changes |
| `~/.local/state/viewpoint-main/livedrv-B5/owner.json` | 0600 | `profile.sha256: eddbcd50…`; no `guardian`, `adapter` or `live_lines`; `contract_root` under the vanished tree | `profile.sha256` = new profile JCS; `guardian.sha256` = guardian JCS; `adapter.sha256` = launcher digest; `contract_root` = a `vp_tools_schemas` directory that exists; signers unchanged |
| `~/.local/state/viewpoint-main/livedrv-B5/desk-notepad-vm.json` | 0600 | `image_sha256: 301971047b…` (`0.1.0-pre-v034`); `config_sha256: 5555…`; `runtime_sha256: 1111…`; `guardian_policy_sha256: ea4d4a70…` (raw) | the measured candidate profile, canonical bytes without a newline |
| `~/.local/share/metaviewer/capsules/arm64/setup.json` | 0600 | `vm_image: sha256:76ef9a79…` (`0.1.0-pre-fbread`); `source_commit: 05fa54989083…`; package `viewpoint-scaler-05fa54989083-qualified` | `vm_image` = rebuilt image; `source_commit` and `source_root` = the installed successor; every path pin re-measured |

Two more installed items are stale and belong to the same release: the frozen `livedrv-B5/b5-desk-preflight` (28 Nov, `TOOLS_REVISION = a5221d89…`, `MAIN_REVISION = d8108ccc…` hard-coded) and `b5-desk-gate`, which runs `b5_desk_gate.py` from the worktree path through `runpy`. Replace both with copies of the successor tree's files. `b5-desk-provision` (28 Nov) has no counterpart in the tree: the procedure that derives `owner.json` is ABSENT — do not invent. The fields the driver requires are listed by `base_cfg` in `agents/tests/test_mvctl_v02.py:2323-2345`.

## 5. Commands, in order

Run everything as uid 1000 from a shell with `DISPLAY` and `WAYLAND_DISPLAY` unset. Each step refuses if the previous one did not hold.

```sh
# 0. Freeze and name the inputs.
export R3_TREE=/home/OPERATOR/Documentos/publish/vp-main-1-wt/NIGHT/scaler-B5
export R3_MAIN=$(git -C "$R3_TREE" rev-parse HEAD)
export R3_IMAGE=sha256:164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37
export R3_CLOSURE=/home/OPERATOR/.cache/viewpoint-b5-vm-closure/164081061468f263
export R3_STATE=/home/OPERATOR/.local/state/viewpoint-main/livedrv-B5
export R3_TOOLS_STATE=/home/OPERATOR/.local/state/viewpoint-tools/fcbootl-next
export R3_REGISTRY=/home/OPERATOR/.local/share/metaviewer/capsules/arm64/setup.json
export R3_PYDEPS=<qualified pure-Python dependencies, owner-private>     # ABSENT — do not invent the path
export R3_ROOT=<installed controller source root of $R3_MAIN>            # ABSENT — do not invent (D4)
test -z "$(git -C "$R3_TREE" status --porcelain)" && test "$(git -C "$R3_TREE" log -1 --format=%G?)" = G
# Expected: rc 0.
```

```sh
# 1. Refuse on what is stale today. Read-only. Every later step runs only after this returns "ready".
export PYTHONPATH="$R3_PYDEPS"
python3 -B "$R3_ROOT/daemon-adapter/tools/b5_r3_install_preflight.py" --pins "$R3_STATE/r3-pins.json" \
    --live-lines <the owning front's LIVE_LINES.jsonl> --socket /run/user/1000/viewpoint-tools/fcbootl-next.sock
# Expected now: rc 1, "outcome":"refused". Measured today against the installed records: 23 blockers
# (section 6). The same command must print "outcome":"ready" and exit 0 at step 8, before the live proof.
```

```sh
# 2. Refresh the closure for the rebuilt image from the installed tree. Rebuilds the three host
#    binaries, updates the manifest and re-verifies every leaf. Refuses a foreign image id.
python3 -B -c 'import sys, qemu_desk_launch as q; from pathlib import Path
info = q.extract_vm_closure(sys.argv[1], opensuperficies_root=Path(sys.argv[2]))
print(info["image_id"], info["manifest_sha256"], info["files"]["bin/srf-vm-entry"])' \
    "$R3_CLOSURE" "$R3_ROOT/components/OpenSuperficies"
# Expected: 164081061468… d57f4223ff0ab381df2451a1e1332ede6908af3246dcb41ffb0e2b9a34ea9b13 8ce88bf75ab82607456741396083564505dd6f8c2a96d2aa85c266e9caa71932
# A different relay digest means the installed tree differs from the qualified source: stop.
```

```sh
# 3. Build the successor descriptor in a private file and measure the pins from the INSTALLED root.
#    Take the installed registry, change vm_image, source_commit, source_root and every path pin
#    that moved with the package, then write r3-pins.json from the measurer's output.
python3 -B "$R3_TREE/tools/arm64_capsules.py" doctor --descriptor "$R3_STATE/setup-input.json"
# Expected: rc 0. It refuses an image the host does not hold, a non-arm64 image, or a broken interpreter pin.
python3 -B -c 'import json, sys, qemu_desk_launch as q
from pathlib import Path
setup = Path(sys.argv[1])
m = q.measure_notepad_vm_profile(setup_path=setup, closure_dir=Path(sys.argv[2]),
    env=q.LaunchEnv(setup_path=setup, closure_dir=Path(sys.argv[2])))
print(json.dumps(m, sort_keys=True))' "$R3_STATE/setup-input.json" "$R3_CLOSURE" > "$R3_STATE/r3-measured.json"
# Expected: image_id = R3_IMAGE; guardian_jcs_sha256 = 5fa60fb6…; runtime_sha256, config_sha256 and
# candidate_profile_jcs_sha256 measured here, not copied from section 2.
```

```sh
# 4. Enroll the registry. configure-local never replaces an existing file, so move the old one aside
#    under its own digest first and keep it for rollback.
mv "$R3_REGISTRY" "$R3_REGISTRY.bak.$(sha256sum "$R3_REGISTRY" | cut -c1-64)"
python3 -B "$R3_TREE/tools/arm64_capsules.py" configure-local --descriptor "$R3_STATE/setup-input.json"
python3 -B "$R3_TREE/tools/arm64_capsules.py" status
# Expected: rc 0 three times. `status` loads the new registry and repeats the host checks.
```

```sh
# 5. Desk profile: the measured candidate profile, canonical, owner-private.
python3 -B -c 'import json, os, sys
from pathlib import Path
doc = json.load(open(sys.argv[1]))["candidate_profile"]
raw = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
target = Path(sys.argv[2]); old = target.with_name(target.name + ".bak." + __import__("hashlib").sha256(target.read_bytes()).hexdigest())
os.replace(target, old)
fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600); os.write(fd, raw); os.fsync(fd); os.close(fd)
print(__import__("hashlib").sha256(raw).hexdigest())' "$R3_STATE/r3-measured.json" "$R3_STATE/desk-notepad-vm.json"
# Expected: the candidate_profile_jcs_sha256 printed by step 3.
```

```sh
# 6. Owner record: same replace-and-keep pattern, then align the four pins and the roots.
#    owner.json <- profile {path, sha256}, guardian {path, sha256 = guardian JCS},
#    adapter {path, sha256 = launcher digest}, contract_root, live_lines; signers stay as provisioned.
#    The signer key paths are named in the record; the key material is never read by any step here.
```

```sh
# 7. Tools publication: add the new profile entry to service.json (jcs-sha256, guardian JCS) with the
#    same backup pattern, then re-create the service from a restored Tools checkout. The transient unit
#    cannot be restarted in place. The Tools provisioner that created it is ABSENT — do not invent.
systemctl --user cat vp-fcbootl-next.service      # read the transient unit; do not edit it
```

```sh
# 8. Prove Tools publishes desk:true READY for the new profile, then repeat step 1.
python3 -B "$R3_ROOT/daemon-adapter/tools/b5_desk_preflight.py" --check \
    --live-lines <the owning front's LIVE_LINES.jsonl> --socket /run/user/1000/viewpoint-tools/fcbootl-next.sock
# Expected: rc 0, "outcome":"ready". TOOLS_NEXT_PIN_MISMATCH means the publication names another revision.
# TOOLS_NEXT_READY_RECORD_ABSENT means no desk:true READY row binds this socket, invocation and profile.
python3 -B "$R3_ROOT/daemon-adapter/tools/b5_r3_install_preflight.py" --pins "$R3_STATE/r3-pins.json" \
    --live-lines <the owning front's LIVE_LINES.jsonl> --socket /run/user/1000/viewpoint-tools/fcbootl-next.sock
# Expected: rc 0, "outcome":"ready". TOOLS_SOURCE_ABSENT means the unit's program path is not on disk.
```

Step 9 is the live proof: `docs/b5/G02_LIVE_SCRIPT.md`.

Steps 6 and 7 are given as field lists, not copy-paste edits: their exact bytes depend on the restored Tools checkout (D2) and the installed package (D4), and writing them now would be inventing paths. `b5_r3_install_preflight.py` names every field that is still wrong after they are done.

## 6. What the preflight refuses today [MEASURED]

Run read-only against the installed records with the section 2 pins: rc 1, 23 blockers.

| Code | Count | Meaning |
|---|---|---|
| `SETUP_STALE_IMAGE`, `SETUP_REVISION_MISMATCH` | 2 | registry names `sha256:76ef9a79…` and `05fa54989083…` |
| `SOURCE_STALE` | 2 | installed driver and launcher differ from the pins |
| `CITATION_STALE` | 2 | installed `adapter_ops.json` cites the parent driver |
| `REGISTRY_PIN_MISMATCH` | 2 | installed entry points do not pin the new registry digest |
| `SOURCE_BUILD_FAILED` | 1 | installed tree has no `components/OpenSuperficies` to build |
| `PROFILE_PLACEHOLDER`, `PROFILE_STALE_IMAGE` | 2 | desk profile carries `5555…` / `1111…` and the `0.1.0-pre-v034` image |
| `PROFILE_PIN_MISMATCH`, `PROFILE_DIGEST_MISMATCH` | 4 | runtime, config and guardian pins differ |
| `OWNER_PIN_MISMATCH`, `OWNER_ROOT_ABSENT` | 4 | owner record pins the legacy profile and a `contract_root` that is gone |
| `GUARDIAN_MODE_RAW` | 3 | every registered profile is `raw-sha256` |
| `SERVICE_PROFILE_UNREGISTERED` | 1 | the successor profile is registered nowhere |

The image, the closure and the signers produced no blocker. The tree's own `b5_desk_preflight.py --check`, run against the only ledger on the host (a past run), refuses with `TOOLS_NEXT_READY_RECORD_ABSENT` and `MAIN_REGISTRATION_UNVERIFIED`.

## 7. Signing the enrollment

| Question | Answer | Evidence |
|---|---|---|
| Is `setup.json` signed? | No. | `tools/arm64_capsules.py` has no signing code; `docs/ARM64_CAPSULE_SETUP.md:30`: "A supplied commit is a provenance assertion, not a signature." |
| Is `owner.json`, `desk-notepad-vm.json` or `service.json` signed? | No procedure is in the tree. | ABSENT — do not invent |
| What is signed at run time | Launch intents, launch, release and reap receipts, Ed25519. | `fc_boot_owner.py:615-625, 868-871`; `b5_desk_gate.py:467-483` |
| Which keys sign receipts | Tools: `fcbootl-next/signer.pub.pem`, kid `89c1c5bd63614bcd56506dcdd2dffba1cc31ffe97975f8c782da76d5330bc48e`. MAIN: `fcbootl-next/ledger/fcbootl-witness.pem`, kid `b3db8151a0c8cc2a43e6688ce49bf110b0b979f1e0536e5d7136e35440c11556`. | installed `owner.json` [MEASURED]; key files were not opened |
| How those keys were created | ABSENT — do not invent. The installed provisioner reads them; the generator lived with Tools. | `livedrv-B5/b5-desk-provision:115-128` |
| What is signed in this release | The git commit that carries the catalog, the manifests and this plan. | `git log -1 --format=%G?` |

AUSENTE — do not invent: an enrollment signature procedure and its key. The operator must provide (1) whether the enrollment is signed at all, (2) if so, the signer identity and the key *path* or agent, never the material, and (3) the command that signs, which this tree does not have. Until then the enrollment's integrity rests on the digests in `setup.json` and on the signed commit.

## 8. Privilege

No step in section 5 needs sudo.

| Step | Privilege used | Evidence |
|---|---|---|
| 1, 8 preflights | none; reads `$HOME`, one `systemctl --user show` | both ran as uid 1000 in this round |
| 2 closure refresh | `docker image inspect` through the `docker` group; Go build in the user cache; writes `~/.cache` | docker inspect, `docker cp` and `go build` ran as uid 1000 in this round |
| 3 measurement | `/dev/kvm` opened read-write | `measure_notepad_vm_profile` ran as uid 1000 |
| 4 registry | writes `~/.local/share/metaviewer` | `arm64_capsules.py:128-134` |
| 5, 6 records | writes `~/.local/state` | section 4 modes |
| 7 Tools service | `systemctl --user`; cgroup root is under `user@1000.service` | `service.json.cgroup_root` [MEASURED] |

The root prerequisites in `docs/INSTALL.md:95-104` (packages, the `docker` group, the AppArmor user-namespace sysctl) are already provisioned on this host. A step that turns out to need root is ABSENT — do not invent; authorize it only after step 8 names it.

## 9. Rollback

Every replaced record keeps a sibling copy named with the digest of the bytes it had (the pattern `service.json.bak.056fdb33…` already uses). Restore by moving each copy back and re-running step 8. Do not stop the running desk container `srf-vm-af8df9715046` (image `301971047b…`, up since 29 Nov): it is an incumbent desk, and this plan neither restarts nor stops anything it did not start.
