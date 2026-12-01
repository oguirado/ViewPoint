# Author Notes — Held-Out Router Evaluation Set (`queries_all_test.jsonl`)

## 1. Blind Authoring Method
- **Author Model**: Gemini 4 Argon (Medium).
- **Blindness Constraint**: Zero files under `/home/OPERATOR/Documentos/vision-engine/hyperbooks/` were read or inspected during authoring (strictly blind to HyperBook prose, section titles, and search blocks).
- **Allowed Sources**:
  1. Source code under `visioncore/`, `vmem/`, `vadapt/`, `vnative/`, and `eval/`.
  2. Git commit history (`git -C /home/OPERATOR/Documentos/vision-engine log --stat` and `--oneline`).
  3. Schema reference from the first 3 rows of `/home/OPERATOR/Documentos/vision-engine/eval/hb_router/queries_s1.jsonl` (zero query texts reused).
- **Leakage Guard (Zero Symbol / File-Stem Overlap)**:
  - Every AST function, method, class, constant (`>= 4` chars, with and without leading underscores), and Python file stem across all 10 stage modules was extracted (`172` single-word tokens plus all multi-token identifiers).
  - Every query text in `queries_all_test.jsonl` was checked to ensure **0 word-level or identifier-level matches** against any symbol name or file stem, describing each capability purely from an engineer's intent and mathematical/algorithmic behavior.
- **Verification**:
  - Every `FIND` `gold` target (`<path>::<qualname>`) was verified against the AST symbol extractor (`hb_extract2.py` H4 ID convention) and via `grep -n "def <name>("`.
  - Every `ABSENT` capability was verified absent across `visioncore/`, `vmem/`, `vadapt/`, `vnative/`, and `eval/` via `grep -ri` (`0` hits for distinctive algorithmic keywords).

## 2. Per-Stage Counts

| Stage / Scope | QID Prefix | Module(s) Covered | FIND Rows | ABSENT Rows | Total |
| :--- | :--- | :--- | ---: | ---: | ---: |
| **S0 — Grid & Layout** | `G0-F01` .. `G0-F07` | `visioncore/grid.py`, `visioncore/layout.py` | 7 | 5 (`ALL-A01`..`A05`) | 12 |
| **S1 — Descriptors** | `S1-F01` .. `S1-F07` | `visioncore/desc.py` | 7 | 5 (`ALL-A06`..`A10`) | 12 |
| **S2 — Change Classification** | `S2-F01` .. `S2-F07` | `visioncore/change.py` | 7 | 5 (`ALL-A11`..`A15`) | 12 |
| **S3 — Pyramid** | `S3-F01` .. `S3-F07` | `visioncore/pyramid.py` | 7 | 5 (`ALL-A16`..`A20`) | 12 |
| **S4 — Regions** | `S4-F01` .. `S4-F07` | `visioncore/regions.py` | 7 | 5 (`ALL-A21`..`A25`) | 12 |
| **S5 — GOP** | `S5-F01` .. `S5-F07` | `visioncore/gop.py` | 7 | 5 (`ALL-A26`..`A30`) | 12 |
| **S6 — Pack & Cite** | `S6-F01` .. `S6-F07` | `visioncore/pack.py`, `visioncore/cite.py` | 7 | 5 (`ALL-A31`..`A35`) | 12 |
| **S7 — VMEM** | `S7-F01` .. `S7-F07` | `vmem/{blobs,compact,ingest,receipts,router,units}.py` | 7 | 5 (`ALL-A36`..`A40`) | 12 |
| **VADAPT — RAMWS & RTRing** | `VA-F01` .. `VA-F07` | `vadapt/ramws.py`, `vadapt/rtring.py` | 7 | 5 (`ALL-A41`..`A45`) | 12 |
| **VNATIVE — Backend & Dual** | `VN-F01` .. `VN-F07` | `vnative/{backend,dual,run}.py` | 7 | 5 (`ALL-A46`..`A50`) | 12 |
| **Total** | | | **70** | **50** | **120** |

## 3. Notes on Specific Rows / Potential Ambiguities
1. **Class vs. `__init__` Symbol IDs (`G0-F01`, `S3-F04`)**:
   - `G0-F01` targets `visioncore/grid.py::Grid.__init__` and `S3-F04` targets `visioncore/pyramid.py::Pyramid.__init__` (matching `hb_extract2.py` method ID formatting `Class.method`). If an evaluation index collapses constructor logic into the class symbol (`visioncore/grid.py::Grid` or `visioncore/pyramid.py::Pyramid`), those class IDs are direct equivalents.
2. **Duplicate Helper Across Modules (`G0-F05`, `S7-F07`)**:
   - `G0-F05` targets `visioncore/grid.py::field_ids_of_rect`, which delegates to `visioncore/ids.py::field_ids_of_rect`. The query phrasing specifies mapping a pixel-space rectangle at a capture index using the spatial grid wrapper.
   - `S7-F07` targets `vmem/units.py::look_eq`. Note that `vmem/router.py::look_eq` is a thin wrapper around `vmem/units.py::look_eq` that resolves blobs from a `View`; `S7-F07` describes the core tolerance comparison in `vmem/units.py::look_eq`.
3. **Private Helpers in S4 Regions (`S4-F06`, `S4-F07`)**:
   - `visioncore/regions.py` has 5 public functions (`regions_of`, `region_tiles`, `adjacency`, `mv_in_moore`, `match_regions`). To reach 7 distinct `FIND` targets in `visioncore/regions.py`, `S4-F06` (`visioncore/regions.py::_group`) and `S4-F07` (`visioncore/regions.py::_runs`) target module-level internal helpers that are extracted as top-level `function` symbols by `hb_extract2.py`.
