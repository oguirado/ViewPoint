# Documentation index

Start with [Judges](JUDGES.md) for installation, requirements and a paste block
for your own AI. After installation, use the [Judge tour](JUDGE_TOUR.md).

## Judge reading order

Answers: where to start, judge guide, installation, evidence

Read the judge hub, choose your installation tier, then run the tour.

| Question | Document |
| --- | --- |
| What is MetaViewer and why use capsules? | [Project overview](../README.md) |
| Can my AI install it? | [Judge hub and authorized paste block](JUDGES.md#what-do-i-paste-into-my-own-ai) |
| Which commands and outputs should I expect? | [Judge Quickstart](JUDGE_QUICKSTART.md) |
| Can I try it without Docker? | [App-only route](JUDGE_NO_DOCKER.md) |
| What can I demonstrate after install? | [Judge tour](JUDGE_TOUR.md) |
| What does a refusal mean? | [Troubleshooting](JUDGE_TROUBLESHOOTING.md) |
| What was actually verified? | [Evidence and limits](EVIDENCE.md) |
| What may I use or redistribute? | [Evaluation notice](../NOTICE-EVALUATION.md) and [pre-existing work](PREEXISTING.md) |
| Where is the MetaViewer core README? | [MetaViewer core (v0.2.6)](METAVIEWER_CORE.md) |

The source targets ViewPoint `0.3.4-rc.4` [CITED: `../VERSION`]. Build this
checkout with [the source guide](../INSTALL.md) and see the
[changelog](../CHANGELOG.md). The packaged judge guides below
target the separate upstream MetaViewer kit. The [earlier public release](https://github.com/oguirado/MetaViewer/releases/tag/v0.2.5)
has its own instructions and x64 assets; it does not prove availability or behavior
of a later package. A source clone supplies neither the packaged app nor private
runtimes. ARM64 compiled assets are `ABSENT — do not invent` here.

## Build and operate

Answers: source build, operator commands, AI operation, architecture

Use the build guide for source prerequisites and the operator guides for runtime work.

| Need | Document |
| --- | --- |
| Build and package | [Install](INSTALL.md) |
| Operate the wall | [User guide](USER_GUIDE.md) |
| Give an AI the runtime contract | [AI operator guide](AI_OPERATOR_GUIDE.md) and [agent entry](AGENT_ENTRY.md) |
| Wire a frontend or harness to the desk verbs | [Agent contract](AGENT_CONTRACT.md) |
| Run checks and a demonstration | [Testing](TESTING.md) and [demo runbook](DEMO_RUNBOOK.md) |
| Understand input limits | [Adapter input limits](ADAPTER_INPUT_LIMITS.md) |
| Read the public design | [Architecture](ARCHITECTURE.md), [UI architecture](UI_ARCHITECTURE.md), [direct QEMU desk closure](DIRECT_QEMU_DESK_CLOSURE.md), [contracts](../contracts/v0.2/README.md) |
| Visual QA for 3D environments (Blender component, router, adapter plan) | [Visual QA 3D](VISUAL_QA_3D.md) |
| Prepare a contribution | [Commit laws](COMMIT_LAWS.md), [release history](../CHANGELOG.md), [change fragments](../changes/README.md) |

## Historical design and research

Answers: roadmap, research, old plans, source lookup

Historical plans explain earlier decisions; current code and tests establish behavior.

[Roadmap](ROADMAP.md), [research](research/), [research log](RESEARCH_LOG.md) and
[router bootstrap](ROUTER_BOOTSTRAP.md) preserve planning context. They are not
completion receipts. The [generated code map](../route/README.md) returns source
coordinates; read the current cited bytes before relying on a finding.

## Architecture decisions and operations

Answers: architecture decisions, desk runbooks, C4 views, proposed RFCs.

Start with the [architecture overview](ARCHITECTURE.md), [agent contract](AGENT_CONTRACT.md),
[agent entry](AGENT_ENTRY.md), and [private G02 qualification](b5/G02_LIVE_SCRIPT.md).

### Decisions

- [Ordinary attachment requires no operator-managed keys or sudo](adr/0001-agent-attachment.md)
- [Use same-user custody for the trusted agent team](adr/0002-same-user-custody.md)
- [Core admits actions across the presentation and execution boundary](adr/0003-core-authority.md)
- [Reserve human takeover and release for the authenticated app](adr/0004-human-takeover.md)
- [Bind observations and actions to the active desk incarnation](adr/0005-verified-frames.md)
- [Reserve measured capacity before starting a desk](adr/0006-admission-floor.md)
- [Recover an unsettled desk against its original authority and ledger](adr/0007-same-run-settlement.md)
- [Publish versioned contracts and advertise only bound capabilities](adr/0008-versioned-capabilities.md)
- [Emit opt-in native measurement rows and derive results in the engine](adr/0009-native-measurement.md)
- [Qualify a prerelease on the merged commit and named surface](adr/0010-release-evidence.md)

### Runbooks

- [Diagnose RAM admission](runbooks/diagnose-ram-admission.md)
- [Qualify a private desk](runbooks/qualify-private-desk.md)
- [Run the v0.3.4-rc.3 release preflight](runbooks/rc3-release-preflight.md)
- [Recover an unsettled private run](runbooks/recover-private-run.md)
- [Refresh architecture indexes](runbooks/refresh-architecture-indexes.md)
- [Validate a measurement run](runbooks/validate-measurement.md)

### Generated C4 views

- [ViewPoint C4 containers](arch/c4-containers.md)
- [ViewPoint C4 system context](arch/c4-context.md)

### Open cross-front drafts

- [How should a slot bind its backend and advertised capabilities?](rfc/backend-capability-binding.md)
- [How should admission scale from the DGX to an ordinary desktop?](rfc/host-floor-and-queue.md)

Keep accepted ADR text append-only. A changed ruling gets a new ADR with a
supersedes link. Update runbooks with changes to flags, outputs, authority,
or recovery. Regenerate C4 when its reviewed inputs change. Record approved
cross-front RFC outcomes in an ADR. The [route guide](../route/README.md)
describes document lookup and source freshness.
