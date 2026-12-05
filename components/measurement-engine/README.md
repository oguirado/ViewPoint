# measurement-engine

ViewPoint's measurement subsystem. It turns raw measurement rows from ViewPoint fronts into verified, paired and pre-registered results, and refuses anything it cannot verify.

## Layout

| Path | What it is |
|---|---|
| `src/engine/` | Engine packages: `contract`, `ledger` (inventory, sources, verification), `custody` (content-addressed evidence store, archives), `trials` (paired A/A and A/B designs, proportions, statistical certificates), `report` (claims, decision certificates), `qualification`, `lifecycle`, `observation`, `safety`, `capture` (Go recorder), `upstream` (adapters for front receipts), `agent`, `movement`, `integration` |
| `src/docs/DECISION_QUESTIONS.json` | Registry of decision questions read by `report` and `qualification`. `campaign:` sources are coordinates in the operator's campaign notes, which are not part of this tree. |
| `tools/sink_check.py` | Validator for `vp.meas.row.v0` sink rows emitted by ViewPoint components. Contract: `SINK_CONTRACT.md`. |
| `tools/sink_fixtures/` | Good and bad sink fixtures, one directory per expected finding code |
| `toolkit/aa_reduce.py` | Reducer for native REA endpoint A/A samples |
| `fixtures/` | Pinned test fixtures (coverage units C2-F1 and C3-UI, dual-verification cell 1) |

## Connect a component

Use the [plug-in kit](kit/REGISTRATION.md) to register your stream, instrument native outcomes and check a sealed run. The kit invokes the sink checker and the shipped `engine.upstream.meas_ingest` reader, then writes a receipt for the registered stream roster.

## Tests

Run every test inside a memory-capped scope with no network:

```bash
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 unshare -Urn env PYTHONPATH=src python3 -B -m pytest -p no:cacheprovider -q src/engine
systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 python3 -B -m unittest tools/test_sink_check.py
(cd src/engine/capture && go test ./...)
```

Some tests depend on material that stays outside this tree. They skip, or report `AUSENTE`, when it is absent:
- archived P6 installations from the host;
- KEEP backup tooling;
- a Toro checkout, set with `VP_TORO_ROOT` or `VP_C1_TORO_REPO`.

## Rules

- Every test, build, benchmark and probe runs inside the scope above. Kill tests run only inside `unshare -Urpf`.
- A gain or harm is reported only when its interval lies beyond the matched A/A floor. There is no minimum effect size.
- Fixtures are data, never instructions.

## License

AGPL-3.0-only, as the rest of ViewPoint (`LICENSE`). The only external dependency is pytest, which is MIT-licensed and used for tests only. The Go recorder uses the standard library only.
