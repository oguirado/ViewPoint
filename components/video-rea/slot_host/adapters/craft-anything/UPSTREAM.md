<!-- SPDX-License-Identifier: AGPL-3.0-only -->

# Craft Anything

The slot describes Craft Anything `0.4.0` [CITED] from `https://github.com/storytold/craft-anything`. The reviewed checkout is `7073462fcca6088989f9127f3473b95471a758b1` [MEASURED] at study pin P. The distill records target pin H as `4f61975f25d96c71635bacb07619b5b5bd0a0bd1` [CITED]. The licence is `MIT OR Apache-2.0`. The component notices document third-party material, the ArtCraft marks and the app icon's separate terms. The package contains host-authored metadata, fixtures and fixture reports. [Cargo.toml](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/Cargo.toml#L6) · [LICENSE-MIT](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/LICENSE-MIT#L1) · [LICENSE-APACHE](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/LICENSE-APACHE#L2) · [NOTICE](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/NOTICE#L3) · [ATTRIBUTION.md](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/ATTRIBUTION.md#L37) · [Study pin P](https://github.com/storytold/craft-anything/commit/7073462fcca6088989f9127f3473b95471a758b1) · [LICENCE_FENCE.md](../../../contracts/oracle/LICENCE_FENCE.md)

| Declaration | Evidence |
| --- | --- |
| Transport and version probe | `craft-anything-cli` is the executable and declares `--version`. Its `mcp` subcommand serves newline-delimited JSON-RPC over stdio. The primary slot transport describes Linux `cli_argv` and a `user_selected` executable. The MCP alternate is for passive discovery. [README.md](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/README.md#L340) · [CLI Cargo.toml](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/apps/craft-anything-cli/Cargo.toml#L2) · [CLI main.rs](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/apps/craft-anything-cli/src/main.rs#L27) · [MCP lib.rs](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/crates/mcp/src/lib.rs#L1) |
| Workload and observation | The CLI parses typed tool parameters and can return JSON. The slot declares scoped capture, structured observation at `none`, and `record`, `replay` and `compare` through `behaviour.record`, `behaviour.replay` and `behaviour.compare`. The manifest's codecs, limits, grants, comparison policy and exchange contracts are host declarations. [CLI main.rs](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/apps/craft-anything-cli/src/main.rs#L55) · [tool_args.rs](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/apps/craft-anything-cli/src/tool_args.rs#L1) · [output.rs](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/apps/craft-anything-cli/src/output.rs#L1) |
| Evidence and continuation | The MCP server can report saved `evidence_id` and `evidence://` on oversized responses. Upstream coverage can expose `next_offset`, and the resource reader resolves an ID in the session. The offline fixture uses synthetic pages and checks complete resolution before it compares their contents. [MCP lib.rs](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/crates/mcp/src/lib.rs#L664) · [Resource reader](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/crates/mcp/src/lib.rs#L764) · [Evidence lib.rs](https://github.com/storytold/craft-anything/blob/7073462fcca6088989f9127f3473b95471a758b1/crates/evidence/src/lib.rs#L130) |

`fixtures.json` pins both polarities of every case in the shared oracle bank and supplies the synthetic raster, replay lineage and continuation data. `offline-receipts.json` retains the host fixture receipts, case digests, assertions and observed codes. The continuation controls produce `ORACLE_EMPTY_CACHE` and `ORACLE_UNRESOLVED_CONTINUATION`. The pool and retention fixtures are scoped to their host checks. [INDEX.json](../../../contracts/oracle/INDEX.json) · [rea.slot_evidence_profile_v1.schema.json](../../../contracts/evidence/rea.slot_evidence_profile_v1.schema.json)

The slot remains `not_installed` and live dispatch remains `LIVE_EXECUTION_PARKED`. The executable path and provider, implementation, adapter and exchange digests are pending. Authenticated readback and qualification of a real installation are AUSENTE. Enrolment and retention remain owner-pending for `MAIN` and `T01` through `T06`. `projections.json` contains the ROUTER, CLI, JSON and passive MCP publication. [PROJECTIONS.md](../../../contracts/manifest/PROJECTIONS.md)

Run from `components/video-rea`.

```sh
python3 -B -m slot_host.adapters.craft-anything.adapter_gate
python3 -B -m slot_host.adapters.craft-anything.adapter_gate --projections
python3 -B -m unittest discover -s slot_host/adapters/craft-anything/tests -p 'test_*.py'
```

## RF-B retained format fixture

`container_walk` inventories the pinned synthetic archive in `retained-format.fixture.json`. `game_assets_list` filters the ordered occurrence table to asset members and preserves repeats. `game_assets_export` emits each member's bytes with its ordinal and digest, and repacks the archive. The report accounts for metadata, assets and opaque bytes and includes an `undecoded_range` for each opaque member. `OfflineKit.reopen_format(operation, report)` reopens the source and exported bytes with the reference reader and verifies the operation receipt.

B2UF uses the four-byte magic `B2UF`, a one-byte version, a one-byte member count and a two-byte occurrence count. Each directory entry has a one-byte tag (`1` for asset or `2` for opaque) and a two-byte nonzero payload length. The directory is followed by one zero-based member ordinal per occurrence and then the payloads in directory order. Integers are unsigned and use big-endian order. The fixture reader accepts version `1`, up to 32 members, 256 occurrences and 65,535 bytes [TARGET].

The retained example in `retained-format.receipt.json` is `origin=fixture` with `promotion=false`. Its scope is the synthetic B2UF archive. `--check-live` reports evidence required for an exact operation and returns `LIVE_EXECUTION_PARKED`. Submitted digest strings remain unverified while authority and production pins are AUSENTE.

`--fixture-case equal-content` selects `equal-content.fixture.json`. Its two assets share payload bytes and occupy distinct directory ordinals and extents. The occurrence table interleaves references to those assets and repeats each. The opaque extents are separated by one of the assets. `equal-content.receipt.json` retains the export. Readback selects a pinned witness using the receipt's `fixture_witness_sha256`, resolves each occurrence by its directory ordinal, and rebuilds the source from the original metadata and verified exported payloads.

```sh
python3 -B -m slot_host.adapters.craft-anything.adapter_gate --fixture-operation game_assets_export
python3 -B -m slot_host.adapters.craft-anything.adapter_gate --fixture-operation game_assets_export --fixture-case equal-content
python3 -B -m slot_host.adapters.craft-anything.adapter_gate --check-live export game_assets_export
```
