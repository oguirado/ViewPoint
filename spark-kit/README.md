# ViewPoint spark-kit

> **AI agents: start here.** This folder gets **ViewPoint** (packaged MetaViewer rc.5) running on an **NVIDIA DGX Spark** (Linux aarch64, Ubuntu 24.04, X11 desktop) in minutes. It puts real programs (Firefox with fixed, logged-in profiles) into capsules, drives them with a vision model, and runs a website automation in a continuous loop. If ViewPoint goes down, the same scripts bring it back without a person.
>
> Read the documents in this order. Each one is complete on its own and links to the next:
>
> 1. [docs/01_COLD_START.md](docs/01_COLD_START.md): install and start ViewPoint on a fresh DGX Spark (about 5 minutes)
> 2. [docs/02_FIREFOX_CAPSULES.md](docs/02_FIREFOX_CAPSULES.md): Firefox capsules with fixed profiles: first login, VPN, roles, live view
> 3. [docs/03_AUTOMATE_A_WEBSITE.md](docs/03_AUTOMATE_A_WEBSITE.md): how an automation is built, and how to build and record a new one
> 4. [docs/04_WORKERS_AND_WATCH.md](docs/04_WORKERS_AND_WATCH.md): vision workers (any OpenAI-compatible endpoint), the watch, one-command recovery
> 5. [docs/05_FAILURES.md](docs/05_FAILURES.md): every error we hit, with its cause and fix
>
> Fast path, once the host packages are installed and `gh` is logged in ([01](docs/01_COLD_START.md) §0):
> ```bash
> git clone https://github.com/oguirado/ViewPoint && cd ViewPoint/spark-kit
> cp kit.env.example kit.env                 # edit only to change paths or the model endpoint
> tools/install_assets.sh                    # binaries (sha256-verified) + Firefox tarball
> tools/new_firefox_profile.sh gemini-1      # one fixed profile per capsule; log in once inside it
> tools/start_viewpoint.sh                   # ViewPoint window on the desktop, JSON ok:true
> tools/vp_window.sh add-capsule gemini-1    # Firefox capsule in role Agent, no clicks (moves the desktop pointer)
> ```
>
> **Platform:** verified on a DGX Spark (GB10, aarch64) on 2026-12-20. **x86_64 is not verified**: the prebuilt binaries are aarch64 only; follow path B in [01](docs/01_COLD_START.md) and expect to re-check each step.

## What this is

- **ViewPoint** shows real programs, each in its own capsule (a private X display behind xpra), on one window. An AI drives a capsule while a person watches or takes over.
- **This kit** is the shortest proven path from a bare DGX Spark to a working automation. It was written after a day in which getting there by hand cost many hours. Every workaround from that day is now either inside a script or in [docs/05_FAILURES.md](docs/05_FAILURES.md).
- **The worked example** is a Gemini "Task" loop:
  1. a vision worker opens Gemini in a Firefox capsule and sends a prompt (text A);
  2. it watches Gemini work, then sends a follow-up (text B);
  3. it checks the result as a GitHub commit before starting the next round.

  Replace the site, the prompts and the "done" check to automate something else ([docs/03_AUTOMATE_A_WEBSITE.md](docs/03_AUTOMATE_A_WEBSITE.md)).

## Layout

| Path | What |
|---|---|
| `kit.env.example` | All paths and settings. Copy it to `kit.env` (git-ignored). No secrets go here |
| `tools/_env.sh`, `tools/kitcfg.py` | Load `kit.env` for the shell and Python tools (`source tools/_env.sh` to use `$VPKIT_*` in your own shell) |
| `tools/install_assets.sh` | Package check, release download, sha256 checks, Firefox tarball |
| `tools/start_viewpoint.sh` | Starts the packaged app with the exact environment it needs |
| `tools/new_firefox_profile.sh` | Creates a fixed Firefox profile and its ViewPoint launcher |
| `tools/vp_window.sh` | Drives the ViewPoint window: `snap`, `click`, `add-capsule` |
| `tools/gemini_task.py` | Eyes and hands inside one capsule: frames, guards, clicks, keys, paste, live viewer URL |
| `tools/gemini_task_agent.py` | The worker loop: frame → vision model → one command → hard-rule guard |
| `tools/start_gemini_agent.sh` | Starts one worker per profile, detached |
| `tools/recover_all.sh` | One-command recovery: ViewPoint, capsules, site ready, workers, watch |
| `watch/vigia.sh`, `watch/vigia_loop.sh` | Health check, and its loop every N minutes |
| `watch/session_guard.sh` | Restarts ViewPoint before its session journal fills up (`JOURNAL_FULL` closes every capsule) |
| `watch/capsule_watch.sh` | 1-second recorder of capsule process changes |
| `examples/gemini-task/` | The worker's operating memory (its system prompt) and example prompts |

## Not in this repository

- No keys, tokens, cookies or browser profiles. Profiles and the model key stay on the host; `kit.env.example` shows where.
- No Firefox binary: `install_assets.sh` downloads Mozilla's official tarball and checks it against Mozilla's own SHA256SUMS.
- The ViewPoint and capsule-runtime binaries are assets of the release `spark-kit-v0.1.0`. [docs/01_COLD_START.md](docs/01_COLD_START.md) names the source commits they were built from.
