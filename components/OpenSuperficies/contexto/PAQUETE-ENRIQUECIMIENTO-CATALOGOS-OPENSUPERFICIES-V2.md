<!-- PACK: pack:enrich · OpenSuperficies Next-Gen · Tier M (<= 12,000 tok o200k) -->
<!-- schema: newton-pack-enrichment/v2 -->
<!-- emitted: 2026-09-16 by opus5-estratega (FASE 0 audit) -->
<!-- supersedes: contexto/PAQUETE_ENRIQUECIMIENTO_CATALOGOS_OPENSUPERFICIES.md (sha256 67a6f19d1504ece879335270a12c43ff7d0da30d378c3fe34faeb81befb03de2), retained unchanged for audit -->
<!-- bound to: PLAN-CAMPANA-OPENSUPERFICIES-V2-NEXTGEN.md v3.2 (§6 amended 2026-09-17, BLQ-NG-01, operator authorization opus-22) -->

# pack:enrich v2 · Catalog, Paper Invariants and Host Facts per Unit

## 0. Why v2 exists

The v1 pack (Spanish, 2,904 tok) was cold-audited on 2026-09-16 and failed on four counts:

| id | v1 defect | effect on a construction window |
|---|---|---|
| E-01 | Section 3 mapped units to gate ids that do not match the plan (U-03→B-08..B-10, U-15→B-26, U-16→B-27, U-22→B-27 …) | a unit would be audited against another unit's gate |
| E-02 | Paths invented: `src/quarantine/auditor.go` vs plan `src/quarantineoracle/` | SSA/G1 drift |
| E-03 | Host CPU described as "20 Neoverse-V2"; the host is 10 × Cortex-X925 (`0xd85`) + 10 × Cortex-A725 (`0xd87`) [MEASURED] | wrong pinning and wrong cache-line rationale |
| E-04 | Several citations do not resolve in `corteza.db` (Fenwick 1994, Merkle 1987, Rabin) or are off-topic (Lamport 1982 Byzantine for barge-in, Robinson 2016 sheaves for admission) | ungrounded doping |

Its filename also used `_` and is therefore invisible to the catalog glob `contexto/PAQUETE-*.md`. This file uses `-` and is indexed.

## 1. Catalog registration (host-verified)

Registry: `/home/OPERATOR/Documentos/newton-shell/corteza/catalog_domain_registry.json`, entry `id=opensuperficies`, `estado=MEASURED`, `prioridad=2`.

Census, `newton scr scr-cat-node-lookup '{"censo":true}'` [MEASURED 2026-09-16]:

| domain | books | nodes | rows | bytes |
|---|---|---|---|---|
| opensuperficies | 25 | **0** | 10 | 827,201 |
| papers | 165 | 739 | 0 | 18,300,447 |
| openswitchboard | 6 | 2 | 17 | 76,475 |

Limitation: `opensuperficies` resolves **rows and books, not nodes** (0 `META|NODE` anchors exist in its books). Retrieval by node id will return nothing; retrieve by book path or row.

## 2. How to retrieve a paper invariant by id

```bash
sqlite3 -separator ' || ' /home/OPERATOR/Documentos/newton-shell/_cas/corteza.db \
  "select node_id, code, stmt, inv, fichero, l_ini, l_fin from papers_ikg_fts where node_id='<ID>';"
```

Free-text retrieval (≤ 250 tok per hit): `newton dopar --db /home/OPERATOR/Documentos/newton-shell/_cas/corteza.db -- <keywords>`.
Index state: 450 `PAPER_IKG` blocks [MEASURED]. Node ids cited in the corpus as `VYUKOV-2010-WAIT-FREE-MPSC-INVARIANT` and `LAMPORT-1998-FENCING-EPOCH-LEASE-INVARIANT` are **AUSENTE** from the index; do not cite them.

## 3. Verified invariants used by this campaign

| node id | invariant (verbatim `inv`, index text) |
|---|---|
| `HERLIHY-1991-WAIT-FREE-IMPLEMENTATION` | Wait-free excludes busy-waiting and conditional waiting, independent of process speeds. |
| `MICHAEL-SCOTT-1996-DUMMY-HEAD-INVARIANT` | Head.ptr is never NULL; dummy sentinel guarantees enqueue and dequeue operate on distinct nodes when empty. |
| `MICHAEL-SCOTT-1996-LINEARIZABILITY-POINTS` | Every queue operation takes effect instantaneously at a single atomic step between invocation and response. |
| `SALTZER-1974-COMPLETE-MEDIATION` | Interpose access validation on every resource dereference; invalidation must purge cached credentials synchronously. |
| `SALTZER-1974-FAIL-SAFE-DEFAULTS` | Default state is access denied; authority must be established by affirmative permission rather than exception lists. |
| `SALTZER-1974-LEAST-PRIVILEGE` | Allocate only the minimum permissions necessary for the current task; drop all ambient privileges immediately. |
| `SALTZER-1974-LEAST-COMMON-MECHANISM` | Minimize shared state between protection domains; duplicate or isolate mechanisms per user where feasible. |
| `SALTZER-1974-SEPARATION-OF-PRIVILEGE` | Critical operations require dual independent authorizations; no single compromised component grants total authority. |
| `SALTZER-1974-ECONOMY-OF-MECHANISM` | Protection logic must remain small and auditable; complexity creates uninspected execution paths that silently bypass authorization. |
| `SALTZER-1974-OPEN-DESIGN` | Architecture security rests entirely on key unforgeability; mechanism logic must remain open to public scrutiny. |
| `SALTZER-1974-CONFINEMENT-TROJAN-HORSE` | Confining borrowed code requires mandatory compartment write-matching; covert channels prevent absolute isolation. |
| `SALTZER-1974-ADDRESSING-PROTECTION-SEPARATION` | Separate memory segment addressing from permission descriptors so protection domains vary independently of address space. |
| `SALTZER-1974-PROTECTED-SUBSYSTEMS` | Encapsulate extensible objects within protected subsystems entered only via validated gate procedures. |
| `SALTZER-1974-CAPABILITY-REVOCATION-INDIRECTION` | Capability sharing requires intermediate indirection objects to allow selective revocation without destroying target data. |
| `SALTZER-1984-END-TO-END-PRINCIPLE` | Place core integrity and coordination logic at the endpoints. |
| `SALTZER-1984-FILE-TRANSFER-VERIFICATION` | File transfer integrity requires an end-to-end cryptographic checksum across source and destination persistent stores. |
| `MOHAN-1992-ARIES-WAL-INVARIANT` | Never flush dirty page P to disk without first forcing the log up to P.page_LSN. |
| `MOHAN-1992-ARIES-THREE-PASS-RECOVERY` | Analysis reconstructs state; Redo restores pre-crash state; Undo eliminates incomplete transactions. |
| `MOHAN-1992-ARIES-CLR-UNDONEXTLSN` | CLRs bypass already undone updates via UndoNextLSN; rollbacks make strictly monotonic backward progress. |
| `GRAY-1981-WRITE-AHEAD-LOG-RECOVERY` | Log records must reach durable storage before corresponding dirty pages are written. |
| `LAMPORT-1998-BALLOT-PROGRESS-THEOREM` | Liveness requires a single stable leader proposing ballot numbers higher than all prior attempts. |
| `LAMPORT-1978-CLOCK-CONDITION` | Timestamps are monotone along causality; C(a)<C(b) never proves a→b. |
| `LAMPORT-1978-TOTAL-ORDER` | Total order is (timestamp, process rank) lexicographic. |
| `CHANDY-LAMPORT-1985-CONSISTENT-CUT-INVARIANTS` | Receiver cannot record messages sent after the sender's checkpoint. |

Raw paper on disk without an indexed node: `/home/OPERATOR/Documentos/Papers/EN-006-000-0013-3-1974-PP-T2-HI-EX-M1-A-AR-H-0071_Popek_Goldberg_Virtualizable_Third_Generation_Architectures.md` [CITED, file only].

## 4. Unit grounding matrix (plan v3.1)

| unit | title | invariant nodes | acceptance gates |
|---|---|---|---|
| U-00 | KernelBook L0 | `HERLIHY-1991-WAIT-FREE-IMPLEMENTATION`, `MICHAEL-SCOTT-1996-DUMMY-HEAD-INVARIANT`, `MICHAEL-SCOTT-1996-LINEARIZABILITY-POINTS` | B-02, B-03, B-10 |
| U-01 | SrfPlanPuertos | `SALTZER-1974-COMPLETE-MEDIATION`, `SALTZER-1974-LEAST-COMMON-MECHANISM` | B-04, B-05 |
| U-02 | Quarantine oracle + :1 normalizer | `SALTZER-1974-FAIL-SAFE-DEFAULTS`, `SALTZER-1974-CONFINEMENT-TROJAN-HORSE` | B-06, B-07, B-08, B-09 |
| U-03 | Pure-Go Engine API | `SALTZER-1974-ECONOMY-OF-MECHANISM` | B-10, B-11 |
| U-04 | SrfLibroConsumo WAL | `MOHAN-1992-ARIES-WAL-INVARIANT`, `MOHAN-1992-ARIES-THREE-PASS-RECOVERY`, `MOHAN-1992-ARIES-CLR-UNDONEXTLSN`, `GRAY-1981-WRITE-AHEAD-LOG-RECOVERY` | B-12, B-13, B-14 |
| U-05 | SrfGobernador | none indexed — grounded on sealed architecture §6.3 non-overflow theorem [CITED] | B-15, B-16 |
| U-06 | Scoped anti-evasion census | `SALTZER-1974-OPEN-DESIGN` | B-17, B-18 |
| U-07 | SrfArrendador | `LAMPORT-1998-BALLOT-PROGRESS-THEOREM`, `SALTZER-1974-CAPABILITY-REVOCATION-INDIRECTION` | B-19 |
| U-08 | BrowserCapsule v2 + relay | `SALTZER-1974-LEAST-PRIVILEGE`, `SALTZER-1974-COMPLETE-MEDIATION` | B-20, B-21 |
| U-09 | Xpra layer recycler | `SALTZER-1974-SEPARATION-OF-PRIVILEGE` | B-22, B-23 |
| U-10 | TerminalCapsule | none indexed — Linux cgroup v2 `cgroup.kill` / `cgroup.events` semantics [CITED docs.kernel.org via INVESTIGACION §5] | B-24 |
| U-11 | CDP engine + gate ladder | `SALTZER-1974-FAIL-SAFE-DEFAULTS` | B-25, B-26, B-27 |
| U-12 | Harvest post-processor + CAS | `SALTZER-1984-END-TO-END-PRINCIPLE`, `SALTZER-1984-FILE-TRANSFER-VERIFICATION` | B-28 |
| U-13 | DesktopCapsule | `SALTZER-1974-LEAST-COMMON-MECHANISM` | B-29 |
| U-14 | MicroVMCapsule (unprivileged QEMU/KVM) | `SALTZER-1974-ADDRESSING-PROTECTION-SEPARATION`, Popek & Goldberg 1974 (file only) | B-30 |
| U-15 | SurfaceManager + srfd UDS | `SALTZER-1974-COMPLETE-MEDIATION`, `SALTZER-1974-PROTECTED-SUBSYSTEMS` | B-01, B-34 |
| U-16 | Recording bridge | `CHANDY-LAMPORT-1985-CONSISTENT-CUT-INVARIANTS`, `LAMPORT-1978-CLOCK-CONDITION` | B-35 |
| U-17 | OpenSwitchboard PBX bridge | `LAMPORT-1978-TOTAL-ORDER`, `LAMPORT-1998-BALLOT-PROGRESS-THEOREM` | B-36 |
| U-18 | Cockpit shell | none indexed (Fenwick 1994 AUSENTE) | B-31 |
| U-19 | Virtualized multislot stack | none indexed | B-31 |
| U-20 | Capsule cards + hot switch | none indexed | B-31 |
| U-21 | Terminal drawer | none indexed | B-31 |
| U-22 | Catalog, guides, exit-code table | none indexed | B-37 |
| U-23 | Certification and seal | `SALTZER-1984-FILE-TRANSFER-VERIFICATION` (Merkle 1987 AUSENTE) | B-01, B-32 |
| U-24 | MicroVM guest image pipeline | `SALTZER-1974-ECONOMY-OF-MECHANISM` | B-33 |

"none indexed" is a declared gap, not a defect: those units are grounded by the sealed briefing shards and host measurements, and must not invent a citation.

## 5. Host facts every construction window must use [MEASURED 2026-09-16]

| fact | value | consequence |
|---|---|---|
| Newton binary | `/home/OPERATOR/.local/bin/newton` → `newton-shell`, v3.9.1, sha256 `78d3c0926942c0dbf95ba59624ff22151bfa060b0203c3aa4cea76248d7bed48`, reinstalled 09:49 | the earlier pin `061c335a…` is stale |
| Cage | `dentro:true`, perfil `obrero`, `nivel_jaula 2`, crystal `cerrado`, stable slot `7fba44e2…` | commands already run caged; never nest `newton jaula` |
| Namespaces | PID ns private (`/proc/1/comm = newton-shell`); **net ns = host** (`net:[4026531833]`); user ns private | Docker-published `127.0.0.1` ports are reachable from the cage (probe HTTP 200); host-wide `ps`/`pgrep` cannot see non-cage processes |
| Seccomp baseline | every cage process: `Seccomp: 2`, `Seccomp_filters: 1` | a QEMU `-sandbox on` process shows `Seccomp_filters: 2`; gate V-C must compare filters, not the mode |
| cgroup | cage leaf `ia.slice/newton-jaula-cli-*` (controllers `memory pids`, `memory.max` 103,079,215,104 B, `pids.max` 16,384); enabling `subtree_control` there fails `EBUSY`; **sibling** dirs under `ia.slice` can be created with `memory pids`, processes can be moved in, `cgroup.kill` → `populated 0`, `rmdir` succeeds; `cpu` is **not** delegated | per-capsule cgroups are `ia.slice/srf-<id>`; CPU confinement uses affinity, never `cpu.max` |
| CPU map | X925 (`0xd85`): CPUs **5-9, 15-19** (capacity 997–1024); A725 (`0xd87`): CPUs **0-4, 10-14** (capacity 718–731); cage affinity `0-19` | pin KVM vCPUs to X925; builds and control plane to A725 |
| KVM | `/dev/kvm` O_RDWR OK; `/dev/vhost-vsock` EACCES; `vhost_vsock` unloaded | vsock is out; virtio-serial + user-mode net is in |
| QEMU | 8.2.2; `virt` = `virt-8.2`; `-accel kvm -cpu host,pmu=off` starts paused, `query-kvm` → `enabled:true`; `-netdev user,restrict=on,hostfwd=tcp:127.0.0.1:P-:14500` listens; `virtio-serial-device`, `virtconsole`, `virtio-net-device`, `virtio-blk-device`, `virtio-rng-device` available; QMP `quit` → rc 0, 0 residues | unprivileged blueprint is executable on this host |
| Display | X screen `:1` 3840×2160, current refresh 119.88 Hz on HDMI-0; EDID physical 1200×340 mm; dpi 81×161 | layout arithmetic uses 3840×2160 logical px; frame interval 8.34 ms |
| RAM | 124,609 MiB total; available 76,484–80,400 MiB within one day | governor reads `/proc/meminfo` live |
| Go | go1.26.4 linux/arm64, `CGO_ENABLED=0`, proxy.golang.org reachable (`golang.org/x/sys` v0.48.0 listed) | U-00 may pin `x/sys` |
| Repository | not a git repository | every oracle is manifest- or instrument-based; no `git diff` |
| Frozen v1 set | `contexto/LINEA-BASE-V1.sha256`, 21 files + `scripts/srf → docker-xpra-surface.sh` | INV-4 / B-27 oracle: `scripts/ng/campana.sh linea-base` |

## 6. Approved dependency set (license firewall)

Only these third-party Go modules may enter `go.mod`, and only by the unit that holds `fs:go.mod` in its wave:

| module | latest seen via proxy [MEASURED] | license, read from the module's own file [MEASURED] | first unit |
|---|---|---|---|
| `golang.org/x/sys` | v0.48.0 | BSD-style (`LICENSE`) | U-00 |
| `github.com/coder/websocket` | v1.8.15 | **ISC** (`LICENSE.txt`) — the corpus's "MIT" label is wrong; ISC is inside the whitelist | U-09 |
| `github.com/chromedp/cdproto` | v0.0.0-20260912003405-686a5c723acc | MIT (`LICENSE`) | U-11 |
| `github.com/jezek/xgb` | v1.3.1 | BSD-style (`LICENSE`) | U-13 |

The unit pins the exact version it builds with; the "latest seen" column is informative.

### 6.1 Admitted indirect requirements (plan v3.2 · A-19 · BLQ-NG-01 · operator authorization `opus-22`)

An indirect requirement of an approved module is admitted only when its license is in the whitelist and it is listed here with its exact version. It enters `go.mod` only as `// indirect`, written by the unit that holds `fs:go.mod`.

| module | pinned version | license, read from the module's own file [MEASURED 2026-09-17, module cache] | required by | unit |
|---|---|---|---|---|
| `github.com/chromedp/sysutil` | v1.1.0 | MIT (`LICENSE`) | `github.com/chromedp/cdproto` | U-00 |
| `github.com/go-json-experiment/json` | v0.0.0-20260820222146-c27c302e5fc3 | BSD-3-Clause (`LICENSE`, The Go Authors) | `github.com/chromedp/cdproto` | U-00 |

Every other need is met with the standard library (mountinfo and `/proc/<pid>/status` parsing, Engine API over `net/http` on a unix socket, QMP over `net`, JSON-RPC). Adding a module outside these tables (§6 and §6.1) is `DISCONFORME` until the plan is amended.
