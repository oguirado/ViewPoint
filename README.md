> **AI agents: start here to run ViewPoint on an NVIDIA DGX Spark.** [spark-kit/](spark-kit/README.md) takes a bare DGX Spark (Linux aarch64) to the ViewPoint window with Firefox capsules in about 5 minutes [MEASURED], drives a website with a vision model in a continuous loop, and brings ViewPoint back by itself when it goes down. Read [spark-kit/README.md](spark-kit/README.md), then its five linked documents in order. x86_64 is not verified yet.

<p align="center">
  <img src="docs/media/logo.png" width="200" alt="ViewPoint logo">
</p>

# ViewPoint

[![CI](https://github.com/oguirado/ViewPoint/actions/workflows/ci.yml/badge.svg)](https://github.com/oguirado/ViewPoint/actions/workflows/ci.yml) [![Quickstart](https://github.com/oguirado/ViewPoint/actions/workflows/quickstart.yml/badge.svg)](https://github.com/oguirado/ViewPoint/actions/workflows/quickstart.yml) [![Secrets](https://github.com/oguirado/ViewPoint/actions/workflows/secrets.yml/badge.svg)](https://github.com/oguirado/ViewPoint/actions/workflows/secrets.yml) ![License: AGPL-3.0-only](https://img.shields.io/badge/license-AGPL--3.0--only-blue)

<p align="center">
  <a href="https://www.youtube.com/watch?v=k-59hnctF6M"><img src="docs/media/gemdroid-intro.gif" width="720" alt="GemDroid, an unofficial Android fan concept modelled in Blender by Gemini, points at a TV showing ViewPoint. Rendered animation, not a screen recording."></a>
</p>

ViewPoint is a Linux desktop where a person and AI agents work the same real programs, each in its own capsule, on one wall; in this hackathon build the agents are Gemini.
In the MetaViewer core, every agent action is admitted and checked against a fresh screen frame before it counts, capsules can be rewound, and a human can take control back at any time; the hackathon's Gemini swarm (`hackathon/swarm/`) runs through its own broker with claim and stale-frame checks.
It is built on the pre-existing [MetaViewer](https://github.com/oguirado/MetaViewer) core, with its perception and action engines vendored so the core and its engines are in this one repository (the UI also needs the public `capsule-ui-kit`, see INSTALL.md).

Start with the [local pinned replay](#replay-a-recorded-run) to watch recorded Gemini swarm runs using Python's standard library.

To evaluate the installed desktop, start at the [documentation index](docs/README.md) and [judge guide](docs/JUDGES.md). Follow the [judge quickstart](docs/JUDGE_QUICKSTART.md) or [no-Docker guide](docs/JUDGE_NO_DOCKER.md), then take the [installed desktop tour](docs/JUDGE_TOUR.md). Use [judge troubleshooting](docs/JUDGE_TROUBLESHOOTING.md) for setup or evaluation problems and [evidence](docs/EVIDENCE.md) when reviewing results.

AI operators can start at [Agent Entry](docs/AGENT_ENTRY.md). For implementation, see [Architecture](docs/ARCHITECTURE.md) and [Components](docs/COMPONENTS.md). For runtime errors, use the [debug guide](docs/DEBUG.md) and [error reference](docs/ERRORS.md) to find the emitting source.

| | |
|---|---|
| Live demo (Cloud Run) | [viewpoint-swarm-viewer](https://viewpoint-swarm-viewer-dtrnknr6bq-ew.a.run.app): replays of the recorded Gemini swarm runs, step by step, with their frames |
| Project site | [oguirado.github.io/ViewPoint](https://oguirado.github.io/ViewPoint/): architecture, queues, the Blender pieces the agents built with a 3D viewer, and their provenance (source in [`site/`](site/)) |
| Video | [ViewPoint demo, 2 min (YouTube)](https://www.youtube.com/watch?v=k-59hnctF6M); [60-second cut](https://www.youtube.com/watch?v=yxqq7LzXerI) |
| Release | [v0.3.1-hackathon](https://github.com/oguirado/ViewPoint/releases/tag/v0.3.1-hackathon) ([notes](docs/releases/v0.3.1-hackathon.md)); earlier: [v0.3.0-hackathon](https://github.com/oguirado/ViewPoint/releases/tag/v0.3.0-hackathon), the hackathon submission |
| Source candidate | [Changelog](CHANGELOG.md) · build this checkout for evaluation |
| Install | [INSTALL.md](INSTALL.md) (requirements, build, test, limits) |
| Core docs | [docs/INSTALL.md](docs/INSTALL.md) · [docs/AI_OPERATOR_GUIDE.md](docs/AI_OPERATOR_GUIDE.md) · [troubleshooting](docs/JUDGE_TROUBLESHOOTING.md) |
| Licence | `AGPL-3.0-only` ([LICENSE](LICENSE), [NOTICE-EVALUATION.md](NOTICE-EVALUATION.md)) |
| Contact | [CONTACT.md](CONTACT.md): GitHub, email, LinkedIn |

See [VERSION](VERSION) for the source version, the [installation guide](INSTALL.md) for build requirements, and the [platform guide](docs/INSTALL.md) for local builds. A source checkout requires a separate build or a matching prebuilt package.

### Platform status

| Platform | What is checked | How |
|---|---|---|
| Linux aarch64 (NVIDIA DGX Spark class, GB10, Ubuntu 24.04) | Quickstart below, full test suites, UI build, package, `--verify-install`, `--smoke`, a 60 s app launch | clean clone and clean-install audit on a DGX Spark class host; hosted [Quickstart](https://github.com/oguirado/ViewPoint/actions/workflows/quickstart.yml) and [CI](https://github.com/oguirado/ViewPoint/actions/workflows/ci.yml) on `ubuntu-24.04-arm` |
| Linux x86_64 (Ubuntu 24.04) | Quickstart below, Rust/Go/Python/JS suites, package | hosted [Quickstart](https://github.com/oguirado/ViewPoint/actions/workflows/quickstart.yml) and [CI](https://github.com/oguirado/ViewPoint/actions/workflows/ci.yml) on `ubuntu-24.04` (first fully green run: [CI 43672054373](https://github.com/oguirado/ViewPoint/actions/runs/43672054373), [Quickstart 43672054400](https://github.com/oguirado/ViewPoint/actions/runs/43672054400)); not yet checked on a physical x64 desktop |
| Full desktop wall with capsules | not yet checked from a clean clone | see [INSTALL.md](INSTALL.md) |

### The hackathon build: Gemini at the controls

Clips from the final demo video and from the project site. The speed is stated on each clip; the MuJoCo clips are simulations.

<p align="center">
  <a href="https://www.youtube.com/watch?v=k-59hnctF6M"><img src="https://img.youtube.com/vi/k-59hnctF6M/maxresdefault.jpg" width="720" alt="ViewPoint demo video on YouTube (2 minutes)"></a>
</p>

<p align="center"><a href="https://www.youtube.com/watch?v=k-59hnctF6M">Watch the 2-minute demo</a> · <a href="https://www.youtube.com/watch?v=yxqq7LzXerI">60-second cut</a></p>

<p align="center">
  <img src="docs/media/wall-4-gemini.gif" width="720" alt="Four Gemini agents work in four ViewPoint capsules on one shared screen; each waits its turn, acts and verifies the page. Screen recording, sped up x25.">
</p>

<p align="center">
  <img src="docs/media/blender-4-agents.gif" width="720" alt="Four AI agents (modeler, props, look, camera) build Blender scenes together through ViewPoint, with verified and rejected actions counted on screen. Screen recording, sped up x81.">
</p>

<p align="center">
  <img src="docs/media/connect4-domino.gif" width="720" alt="Gemini agents play Connect Four (two capsules, plus a reasoning panel and a commentator) and dominoes (four capsules, one per seat) inside ViewPoint. Screen recording, sped up x8.">
</p>

<p align="center">
  <img src="docs/media/rover-drone-mujoco.gif" width="720" alt="MuJoCo simulation: Gemini drives a rover to a ball using only its front camera, and lands a drone on a marked X. Simulation recording, sped up x7.">
</p>

<p align="center">
  <img src="docs/media/fight-3-2.gif" width="720" alt="MuJoCo simulation: two robots that Gemini built in Blender, GemDroid and AstroScout, fight in a ring. Each Gemini agent sees through its robot's head camera and picks a move, and the moves are its own Blender animations replayed with physics. Points come only from real contacts; GemDroid wins 3–2 on points after round 12. Simulation recording, excerpts sped up x2.7 and x5.">
</p>

_GemDroid is an unofficial fan concept. The Android robot is reproduced or modified from work created and shared by Google and used according to terms described in the [Creative Commons 3.0 Attribution License](https://creativecommons.org/licenses/by/3.0/)._

More on the [project site](https://oguirado.github.io/ViewPoint/).

## Quickstart

### Replay a recorded run

If you already have a checkout, start at `cd hackathon` from the repository root.

```bash
git clone https://github.com/oguirado/ViewPoint.git
cd ViewPoint
cd hackathon
REPLAY_REQUIRE_PIN=1 \
REPLAY_PINS="take2-w2-4agents=6c83360080dd4d82d76f4135034c6f9427953e471f4e36da7c1ac167580c1e8c,take3-w2-guards=1c376a25fd99e2349717156bc3bf5e0570e8e65620fb1970dc096ecad4166b6e,take1-w1-2agents=2023da5127580be7c77522e312f455733c2fbbff56a7992512e112b5b3d6f335" \
python3 -B -m swarm.viewer.server --host 127.0.0.1 --port 8080
```

Open [http://127.0.0.1:8080](http://127.0.0.1:8080) in your browser to play the recordings. Press `Ctrl-C` in the terminal to stop the server, then run `cd ..` to return to the repository root. The loopback check against clean source verified the replay list and frame serving. Browser rendering and the installed desktop are separate checks.

### Build and test

These steps were checked on a clean clone on Linux aarch64 (Ubuntu 24.04, Python 3.12, Rust 1.99, Go 1.26) under an 8 GB memory cap, and on clean hosted `ubuntu-24.04` (x86_64) and `ubuntu-24.04-arm` runners by the [Quickstart workflow](https://github.com/oguirado/ViewPoint/actions/workflows/quickstart.yml). The audit host came with `docker-ce` installed and `kernel.apparmor_restrict_unprivileged_userns` already set to `0`. The `sudo` provisioning shown below is for a fresh machine and remains unverified by that audit. The x86_64 result here refers to hosted CI.

Run these commands from the repository root with `git`, Python 3.12, a stable Rust toolchain and Go 1.26 or newer (one core test runs `go test`).
On Ubuntu 24.04, one core test requires the user-namespace setting shown below. The Python tests use `numpy` 2 or newer and `Pillow`, installed into the venv below.
Use the venv's Python by its absolute path because some agent tests compare `sys.executable`.

```bash
# Build and test the Rust core (bounded parallelism keeps it under 8 GB of RAM)
cargo build --workspace -j 4
# Ubuntu 24.04 restricts unprivileged user namespaces, which one core test needs (root, see INSTALL.md):
sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0
cargo test --workspace -j 4 -- --test-threads=4

# Install the Python test dependencies and test the agents and hackathon layers
python3 -m venv --system-site-packages .venv && .venv/bin/pip install 'numpy>=2' pillow
PY="$PWD/.venv/bin/python"
"$PY" -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r .github/workflows/headless-requirements.txt
(cd agents && PYTHONDONTWRITEBYTECODE=1 "$PY" -m unittest discover -s tests)
(cd hackathon && PYTHONDONTWRITEBYTECODE=1 "$PY" -m unittest swarm.broker.test_broker swarm.agents.test_agents swarm.viewer.test_viewer)
```

Not checked from this clone (needs a graphical Linux session and more setup; see [INSTALL.md](INSTALL.md)):
running the full desktop wall with capsules (`ui/`, the daemon and Docker or KVM capsules),
live Gemini agents (an Antigravity `agy` login), the Blender swarm, and the Cloud Run
gateway planner (`GEMINI_API_KEY`), and the vision CLI's live engine fetch (it needs git clones
of the engine repositories, which are not public; their source is vendored under
`components/`). The live viewer on Cloud Run runs a later revision than
`hackathon/swarm/viewer/` (it adds a demo video and re-exported takes); that revision is not
in this repository.

## What is in this repository

| Path | What it is |
|---|---|
| `core/`, `daemon-adapter/`, `contracts/` | MetaViewer core (Rust), the daemon adapter and the wire contracts |
| `agents/` | Python agent package (`metaviewer_agents`): planners, perception, proposal flow |
| `ui/` | Electron/Vite desktop UI |
| `route/`, `router/`, `catalogue/`, `memoryweb-builtin/` | Repository router and knowledge indexes used by agents and docs |
| `tools/`, `scripts/`, `tests/` | Gates, install/judge scripts and the test suites; `tools/vis-skill/` is the vendored vision CLI |
| `components/vision-engine/` | Vendored vision engine (screen perception, OCR, marks) |
| `components/wender-agent/` | Vendored wender agent (perceive/act loop) |
| `components/OpenSuperficies/` | Vendored OpenSuperficies (Go surface runtime) |
| `hackathon/` | Hackathon layer: Gemini swarm (`swarm/`, Track H), declared Claude work (`product/`, Track P), Cloud Run gateway, `viewpoint-agent` MCP server |

Component pins are in [deps.lock](deps.lock); ownership boundaries in [OWNERSHIP.json](OWNERSHIP.json).

This ViewPoint checkout carries the MetaViewer core at source version `0.3.4-rc.4` [CITED: `VERSION`] (AGPL-3.0). Build it with [INSTALL.md](INSTALL.md). The [upstream MetaViewer README](docs/METAVIEWER_CORE.md) documents its separate judge kit.

---

<a id="12-licence-and-provenance"></a>
## What licence and evaluation permission apply?

Everything in this repository, including the vendored components, is `AGPL-3.0-only`; see [NOTICE-EVALUATION.md](NOTICE-EVALUATION.md).

Answers: what is the licence; what is private; what may judges evaluate.

`wender-agent`, `vision-engine` and `OpenSuperficies` are vendored under `components/` with their source, under `AGPL-3.0-only`. `capsule-ui-kit` is a separate public repository under `AGPL-3.0-only` [CITED: `NOTICE-EVALUATION.md`].

Pre-existing work and event work: [Provenance](docs/PREEXISTING.md). Release history: [CHANGELOG.md](CHANGELOG.md).
