<!-- SPDX-License-Identifier: AGPL-3.0-only -->
# ViewPoint Studio installed contracts

The distribution targets Linux with Python 3.10 or newer and standard shell utilities. The offline installer creates a new prefix. It needs no checkout, Python package installation, provider weights, credentials, or network.

```sh
./install.sh ./studio-prefix
./studio-prefix/bin/viewpoint-studio --list-capabilities
./studio-prefix/bin/viewpoint-studio --mcp-manifest
./check.sh positive
./check.sh negative
```

The last command returns `1` after it verifies the intended refusals. A harness failure returns `2` or higher.

## Discover and select

`--list-capabilities` returns `vp.studio.capabilities/v1` with `registry_sha256`, `profile_id`, typed `slots`, and the legacy `factory_operations`. Each slot carries a schema filename and digest, accepted role sets, provider identity, qualification and its scope, and the following flags.

| Flag | Requirement |
|---|---|
| `declared` | The slot, role alternatives and versioned schema belong to the installed release. |
| `dry_run` | The installed validator can check a typed request for this slot. Dry runs check structure and roles. |
| `runnable` | The approved profile binds the slot to pinned executable and runtime bytes, and the command reports its expected identity and slot set on a probe. |
| `qualified` | The approved profile pins a matching independent `ACCEPT` receipt for the exact registry, provider, runtime, slot and profile scope. |

The default profile is `unconfigured`. All typed contracts and dry runs are available. Providers and qualification receipts are `AUSENTE` until the studio supplies them. Record `registry_sha256` from an approved distribution and pass `--expect-registry SHA256` in the harness. The entry point verifies the packaged registry, schemas, handler code and MCP manifest against its release seal. The archive hash pins the bootstrap entry point itself and can be distributed through the adopter's trusted channel.

## Validate and run

Send a typed JSON request on stdin. The discovered schema is in `lib/viewpoint-studio/` within the prefix. Requests use the existing Asset Factory record shape with the discovered `schema` and `slot`, `kind: "request"`, a request ID, provider ID and revision, input roles, parameters and a context with policy hash, toolchain hash and timeout. `./check.sh positive` exercises an original library fixture and every slot schema. `--factory-dry-run` accepts the existing ViewPoint legacy JSON request and exposes its original operation code under the same refusal envelope. `af.publish` retains its operator-only flag.

```sh
VIEWPOINT=./studio-prefix/bin/viewpoint-studio
"$VIEWPOINT" --dry-run --expect-registry "$REGISTRY_SHA256" < request.json
"$VIEWPOINT" --run --expect-registry "$REGISTRY_SHA256" \
  --profile "$PROFILE" --profile-sha256 "$PROFILE_SHA256" \
  --artifact-root "$ARTIFACT_ROOT" --require-qualified < request.json
```

Omit `--require-qualified` to run a pinned, runnable provider before independent review. Use an isolated artifact directory for each job. The entry point checks that the request names the configured provider and that input and output artifacts and provider receipts stay within the artifact root and match their content hashes. Provider commands are local and must be authorized by the studio profile owner. Keep installed payload, profiles, providers and input files stable while any command uses them.

A refusal returns JSON with `reason`, `retry_when` and `next_command` as an argv array. The CLI returns `1` for a refusal and `2` for invalid CLI usage.

## Bind a provider

Copy `examples/provider-profile.example.json` into a studio-controlled configuration directory. Resolve placeholders using the exact file digests, then pin the SHA-256 of the completed profile out of band. Pass the profile path and its pin together. File references can be absolute or relative to the profile. A provider supplies an immutable revision and an exact slot set. A script binds a native interpreter explicitly. A native provider may set `runtime` to `null`. The environment sets `LC_ALL=C.UTF-8`, `LANG=C.UTF-8` and `TZ=UTC` for provider subprocesses.

Discovery calls `--probe` on configured providers. That command must be read-only and return JSON with schema `vp.studio.provider-probe/v1`, `provider_id`, `provider_revision` and the lexically sorted `slots` array. Execution calls the same pinned provider with `--run --artifact-root DIRECTORY` and sends the typed slot request on stdin. A successful command prints one matching slot result record, with hashed outputs and a receipt. `examples/library_provider.py` shows both modes.

To expose qualification, the profile owner pins the bytes of an independent review under `qualifications[SLOT]` using a `{path, sha256}` record. The review must use `vp.studio.qualification/v1` with verdict `ACCEPT` and include `slot`, `profile_id`, `registry_sha256`, `provider_id`, `provider_revision`, `executable_sha256`, `runtime_sha256`, `reviewer_id`, `request_sha256` and `result_sha256`. The reviewer must differ from the provider. The profile SHA-256 is the owner's trust assertion about the named reviewer and the evidence. The included conformance reader approves only the original library fixture.

## Connect over MCP

Discover the stdio server command, tools and registry digest using `--mcp-manifest`. For a host configuration, set the command to the installed absolute `bin/viewpoint-studio` and use `["--mcp", "--expect-registry", "SHA256"]` as arguments. Append the approved profile and artifact-root flags to enable provider calls. Set `--require-qualified` to require a review on every MCP run. The tools are `vp_studio_capabilities`, `vp_studio_dry_run` and `vp_studio_run`. The latter two accept `{"request": {…}}`. MCP returns the same receipt JSON as a text content item and sets `isError` on a refusal.

## Rebuild and license

Run `python3 -I -B build_registry.py` from the extracted source distribution after changing a contract or handler, then rerun both gate modes. The build produces the registry, MCP manifest, extension schemas and release seal. Reapprove the distribution and provider receipts when the registry pin changes.

Program code and contract schemas are AGPL-3.0-only. The invented catalog and destination fixture in `examples/` are CC0-1.0. The archive includes the program's corresponding source, build script, conformance runner, license and notice. [License](LICENSE) · [Notice](NOTICE) · [CC0](https://creativecommons.org/publicdomain/zero/1.0/)
