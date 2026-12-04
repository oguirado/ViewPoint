# VM closure re-pin: B5 direct-QEMU round 4

Scope: the guest image, the extracted VM closure, the desk profile pin and the successor enrollment that branch `vp-main-1/scaler-B5` names. Every image id below is one the host holds.

## Enrolled image (re-pin)

| Item | Value |
|---|---|
| Tag | `opensuperficies-vm-arm64:0.1.0` |
| Image id | `sha256:164081061468f263b216c0a43b5babdf951f41699014d384dada82cd54c0ed37` |
| Platform | `linux/arm64` |
| Created | `2026-11-29T18:50:24.767427593+01:00` |
| Superseded image | `sha256:76ef9a796bbd9a3a2773120d8ecac848553e80a1729abafafcd8796f7b949cf8`, still held as tag `opensuperficies-vm-arm64:0.1.0-pre-fbread`, created `2026-11-29T11:28:11.219183188+01:00` |
| Other held backup | `opensuperficies-vm-arm64:0.1.0-pre-ready` = `sha256:c3e3be89de1e5538a132c5a8bbc06d7683906d2c6ef13d1c18d0a6f146070608` |

Provenance: the operator rebuilt the guest image on 29 Nov 2026. Round 1 already measured the rebuilt id; this record is the re-pin of the closure and of the successor enrollment to that id, with the superseded id and its backup tag named. All rows were read with `docker image inspect` on 2026-11-30.

## Extracted closure (`vp.qemu_desk_vm_closure/v1`)

Directory `$HOME/.cache/viewpoint-b5-vm-closure/164081061468f263/`.

| File | sha256 | Round 3 HEAD | This round |
|---|---|---|---|
| `closure-manifest.json` | `5002b426072c9a91ffd620fca6b642a80728ba67e8c764a765ea9ac20c7c54ed` | `2df27dba39febe048663d9dbe700c6f89c5337cd5b94fee97fffb54e2004135a` | rebuilt |
| `bin/srf-vm-entry` | `592af63c8b7a003dbd4f632dcf4ee9fbc30906fe75a5ab7b3504a95b475c9950` | `41df663cbc18c65c16a90cc1240bc1b779df58561bbfa1d55dfa2d3a592ec89c` | rebuilt from this tree |
| `bin/srf-identity-surface` | `17765ef6ea5e3c79dbc5757403bc63e977dcaac142d0fac01feeec8ea8ac9598` | `86951afebc0f43132fd3d02c69f85c4ae9abaeb541ac6b92a664c8e49b05c90a` | rebuilt from this tree |
| `bin/srf-identity-admin` | `eff3cd9f86419e4e1ba950e1dfb33e3e933dee581bf7306bb612a1b7eaab5e4d` | same | unchanged |
| `guest/Image` | `aa0d088fd36b5205d7485b667dbe74c77f0bc8fb74c8647901f3a0efcb208c8f` | same | unchanged |
| `guest/root.raw` | `01c9e47100d93bd094620815960a9c59c9f4ac0cff9ee6a2df6b2ca4b73f7c8d` | same | unchanged |
| `guest/MANIFEST.sha256` | `21548df6b3049acd155db3829d3a5a13c4b76a4a7903af0616a87d85cf78db24` | same | unchanged |
| `qemu/bin/qemu-system-aarch64` | `e19e11bd054ccf0f3cfcea8e0acdcc4288de6abd2ed6c30f743092c362eb2673` | same | unchanged |

Only the two host Go binaries changed: the delivery boundary and the birth join of `srf-vm-entry`, and through a shared package the identity surface helper. The guest image, kernel, root filesystem and QEMU are the ones the operator shipped.

## Desk profile pin

`DESK_PROFILE_SHA256` in `daemon-adapter/tools/b5_desk_preflight.py` is `7b424ed18ddd7aadd4444f770587f730c0be71662ed81fda20600788a331abc8`. It replaces `2c9adddee76d90859eec0f2d31162971e27be2b42c51f694e2e500dfc9dc8952`. It was measured offline against launcher sha256 `2e9369a22a72d3a40c6ea6b19dee87444541cd50c1921d024a68a2623e22c9c1` and the closure above. Any later edit to the launcher or to the closure binaries moves it again.

## Successor enrollment

| Item | Value |
|---|---|
| Successor driver | `daemon-adapter/tools/b5_desk_driver.py`, sha256 `eec0fcc74b56d7ae214ce16b3a98229fffd538640fdc0d013816ab69ca24e9c5` |
| OpenSuperficies `vendored_tree_sha256` | `2a5738ee4524b070129972900f7661149e0b257244b6c2b97bb8fe3aa98ba877` in `deps.lock` and `COMPONENT_PINS`; it replaces `113cef35e0cdc0424d5c3788e42aecb547ff67452c5d2dd54f10d385589b2fc8` |
| Operation citations | `vp_capsule_call.add` and `vp_capsule_call.stop` in `components/vp-direct/schemas/adapter_ops.json` cite the frozen branch driver, sha256 `b7ef5658cf892753279c813ba377be141f7c156384c70fa3592eaa76cf71a286`, lines 1040 to 1641 (`def open_desk` to `return result`) and 2012 to 2157 (`def stop_desk` to `return finish_stop(...)`). Both stay on `core_route` / `qemu-desk`. The parent bytes `d3c5e3e0bc0c68fa6acc20f16b9ddb9e688958d95550ad09d02233e4550fbf06` at 980 to 1456 and 1826 to 1971 are stale: the router refuses them with `Citation bytes or coordinates differ from their pin` |

R3 re-pinned the citations and measured the result. The catalog digest moves from `a05c7a69e96a7bef4da54ed9e6d8bd57963c702b285cd2c02a63aa078c5fd833` to `d95ccf668f4b1bc8716dccb9261d63015b1f8d76948a83d10389813160c5d77c`. The CLI and MCP registration manifests, `index-rebuild.json` and the registry pins in `mvctl.py`, `vp_mcp.py` and the catalog fuzz test are regenerated from it. The four accepted controls (`HeadlessEntryTests.test_entry_parity`, `test_entry_retry`, `test_entry_scope` and `test_actual_cli_and_mcp_capsule_r34_launch_stop_and_guardian_recovery`) pass together against the Tools fixture `8a00cea74ce8bdd4032d0bc30b86c0c076221208`, which is unchanged. Round 4 attributed their red to that fixture. That attribution was wrong: the pinned archive carries none of the catalog digests. The red came from the two entry-point registry pins. With the catalog moved and `mvctl.py` / `vp_mcp.py` unmoved, all four controls refuse (`HOLD`, an empty `tools/list`, and timeouts on the daemon socket). With those two pins moved, all four pass. `test_catalog_citations.py` keeps the real citations bound to the driver bytes and is red on the parent catalog.

## Not established

- Installed state: the installed `setup.json` still names `vm_image` `sha256:76ef9a796bbd9a3a2773120d8ecac848553e80a1729abafafcd8796f7b949cf8`, an image the host holds, and the installed Tools publication names the earlier profile pin. No service was restarted and no installed record was changed.
- Installed CLI and MCP recovery, graphical release evidence and a signed `vp.slot_release_receipt/v1` for this pin: ABSENT — do not invent. Installed qualification stays on hold.
- The campaign plan that freezes the superseded image id: it lives outside this tree. Changing it: ABSENT — do not invent here.
