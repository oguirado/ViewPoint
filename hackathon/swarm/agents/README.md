# ViewPoint Swarm Agents SDK & Runner (`swarm/agents/`)

Implements the **H2** multi-agent layer strictly adhering to `swarm/CONTRACT.md`:
- Read-only inspection of `/dev/shm/vqa-cu/swarm/frames/` (`latest.json` + `frame_<N>.png`)
- Atomic intent enqueueing (`.tmp` + `os.replace()`) strictly to `/dev/shm/vqa-cu/swarm/intents/<agent_id>/<event_id>.json`
- Never calls `vision`; never writes to `SWARM_INBOX` (`/dev/shm/vqa-cu/swarm/inbox`)

## Modules

- `swarm/agents/__init__.py`: Canonical role definitions, write prefixes, allowed GUI keys (`KP_1`, `KP_3`, `KP_7`, `KP_4`, `KP_Add`, `Home`), and default paths.
- `swarm/agents/intent_cli.py`: Deterministic CLI (`observe`, `enqueue-script`, `enqueue-gui`, `wait-event`) enforcing `CONTRACT.md` §5.1 schemas, claim prefixes, GUI key/agent constraints, inbox write refusal, run-scoped `.offsets/<event_id>.json` log offsets, `--timeout-s 540`, and `wait-event` exit codes (`0` verified, `2` `NO_VISIBLE_CHANGE`, `3` `STALE_FRAME` parked at `drops == 3`, `4` `DUPLICATE_EVENT`/`QUEUE_FULL`, `124` CLI timeout, `1` hard error without auto-repeating `INPUT_UNCERTAIN`/`OUTCOME_UNCERTAIN`).
- `swarm/agents/prompts.py`: Byte-identical `SHARED_BRIEF_PREFIX` (`>= 1200` bytes at offset `0`) + run-scoped `ROLE_SUFFIXES` for `modeler-agent`, `props-agent`, `look-agent`, and `camera-agent` collaborating on **StarForge Sentinel**, with H4 (`swarm/projection/projector.py`) as the sole TaskLight (`context-wall`) owner.
- `swarm/agents/scripted_smoke.py`: Non-LLM deterministic scripted producer (`--agents 2|4`, `--demo-stale-rebase`, `--dry-run`) using Blender 4.0.2 `bmesh` + `bpy.data` pure-datablock scripts and `intent_cli.py`; any relative `--output-dir` is resolved against `REPO_ROOT` (`~/Documentos/viewpoint-hackathon`).
- `swarm/agents/runner.py`: Parallel headless launcher inside `systemd-run --user --scope --unit=vpswarm-agent-<run_tag>-<role> -q -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0` (with `GOMEMLIMIT` and `SWARM_AGENT_ID`). Supports `--dry-run` and `--kill-all`, which verifies `/proc/<pid>/stat` `starttime_ticks` against `.proc.json`.
- `swarm/agents/harnesses.py`: Executable discovery and adapter argv for Antigravity, Codex, Claude Code, and custom commands.
- `swarm/agents/test_agents.py`: Unit tests and negative controls.

## Choose a harness

Run from `hackathon/`. Install and sign in to the selected CLI on the machine.
For ViewPoint browser tools, configure the selected harness to launch
`mcp/vp_mcp/vp_mcp.py` as the [`viewpoint-agent` MCP server](../../mcp/vp_mcp/README.md)
with `VP_MCP_SESSION`. The Blender swarm briefs use the broker intent CLI
described above. Configure the harness's permissions for the tools and paths the
task needs.

| `--harness` | Command | If `--model` is omitted |
|---|---|---|
| `agy` | Antigravity at `~/.local/bin/agy` with the existing headless flags and `--print-timeout`. | `gemini-4-hydrogen-high` |
| `codex` | `codex exec --json`, with the brief on stdin | Codex's configured model |
| `claude` | `claude -p --output-format stream-json --verbose`, with the brief on stdin | Claude Code's configured model |
| `generic` | An executable and arguments from `--command-template` | The command's default, unless the template uses `{model}` |

`--harness auto` is the default. It selects the first executable in the order
`agy`, `codex`, `claude`. Codex and Claude Code are discovered on `PATH`.
Executable discovery leaves login to the harness. If no supported executable is
found, the runner exits with a JSON refusal with `reason` set to
`no_harness_installed`. An unrecognized `--harness` returns `unknown_harness`.
Both refusals include `retry_after` set to `null` and a `next_command`.

For a custom harness, supply a JSON argv array. The runner passes arguments
directly and disables environment expansion with `systemd-run --expand-environment=no`.
If `systemd-run` cannot accept that option, the runner returns
`scope_literal_argv_unavailable` before writing briefs or proofs. `{prompt_file}`
expands to the absolute path to the role's Markdown brief. Omit `{prompt_file}`
to receive the brief on stdin. `{model}` expands to the required `--model` value
when used, and `{workdir}` expands to the absolute launch directory (`hackathon/`
by default, or `VP_HACKATHON_ROOT`). Double braces for literals. The example
assumes `my-agent-wrapper` takes the prompt file, model, and working directory
in that order.

```bash
python3 -m swarm.agents.runner --harness generic --model my-model \
  --command-template '["my-agent-wrapper","{prompt_file}","{model}","{workdir}"]'
```

The summary identifies the selected harness and model and includes SHA-256
hashes for the brief and available logs. The generic command's stdout is
captured as emitted in the same proof file used for built-in harness events.

## Quick Commands

```bash
# Run unit tests inside systemd-run memory scope
systemd-run --user --scope -q -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 \
  python3 -m unittest discover -s swarm/agents -p 'test_*.py' -v

# Dry-run briefs and command lines for the first installed harness
python3 -m swarm.agents.runner --dry-run

# Dry-run 4-agent scripted smoke
python3 -m swarm.agents.scripted_smoke --agents 4 --dry-run

# Live 4-agent scripted smoke with STALE_FRAME rebase demo (requires running H1 broker; relative --output-dir resolves against REPO_ROOT)
python3 -m swarm.agents.scripted_smoke --agents 4 --demo-stale-rebase --output-dir ~/Documentos/viewpoint-hackathon/swarm/run/output
```
