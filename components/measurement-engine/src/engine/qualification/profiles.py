"""Bind the decision register to producer replays and qualify owner-scoped dispatch.

Inputs to this reducer are typed projections of sealed custody replays. The owner
supplies the independent work witness and verifies the current signed baseline.
Trial measurements come from replay of the sealed OFF/ON and A/A inputs.
"""

from collections import defaultdict
from dataclasses import asdict, dataclass
from fractions import Fraction
from functools import cached_property, lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

from engine.report.budgets import capture_budget_issues


MISSING = "AUSENTE — no inventar"
REGISTRY = Path(__file__).resolve().parents[2] / "docs" / "DECISION_QUESTIONS.json"
MIXED = "mixed_load"
TORO_HOLD = "D-TORO-STANDBY-NO-CONNECTION"
TORO_PHYSICAL_QUESTIONS = frozenset({"Q-MAIN-7", "Q-TORO-1"})

QUESTIONS_BY_PROFILE = {
    "protected": ("Q-MAIN-1", "Q-TORO-2"),
    "capsule": ("Q-MAIN-2", "Q-3D-7"),
    "packaged_guest": ("Q-MAIN-3", "Q-MAIN-4"),
    "graphical_microvm": ("Q-MAIN-4", "Q-TOOLS-10"),
    "command_microvm": ("Q-MAIN-4", "Q-TOOLS-10"),
    "checkpoint": ("Q-MAIN-5",),
    "ssh": ("Q-MAIN-6",),
    "movement": ("Q-MAIN-7", "Q-3D-3", "Q-REA-3", "Q-TOOLS-3", "Q-TORO-1",
                 "Q-TORO-6", "Q-TORO-8", "Q-TORO-9"),
    "supervision": ("Q-MAIN-10", "Q-3D-2", "Q-TOOLS-4", "Q-TORO-5", "Q-TOOLS-8"),
    "render": ("Q-3D-1", "Q-3D-4", "Q-3D-5", "Q-3D-8", "Q-TORO-2"),
    "agent": ("Q-REA-1", "Q-REA-4", "Q-REA-6", "Q-REA-7"),
    "custody": ("Q-REA-5", "Q-TORO-4"),
    "pool": ("Q-TOOLS-1", "Q-TOOLS-2", "Q-TOOLS-8", "Q-TORO-2"),
    "swarm": ("Q-TOOLS-5", "Q-TOOLS-6", "Q-TOOLS-7", "Q-3D-9", "Q-TOOLS-9"),
    "newton-py": ("Q-TOOLS-5", "Q-TOOLS-6", "Q-TOOLS-7"),
    "strategy": ("Q-TOOLS-7", "Q-3D-9", "Q-TOOLS-9"),
    "memory": ("Q-TOOLS-7",),
    "trials": ("Q-TORO-3", "Q-TORO-7"),
}


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _identity(value):
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value) is not None


def _tick(value):
    return type(value) is int and value >= 0


def _seal(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class Question:
    id: str
    path: str
    profiles: tuple[str, ...]
    gap: str
    needs_toro: bool
    needs_cross_front: tuple[str, ...]
    safety_invariant: bool


def load_registry(path=REGISTRY):
    """Retain the register order and validate all profile and alias bindings."""
    questions, aliases = _decode_registry(Path(path).read_bytes())
    return dict(questions), dict(aliases)


@lru_cache(maxsize=4)
def _decode_registry(content):
    register = json.loads(content)
    questions = {}
    for row in register["questions"]:
        key = row["id"]
        profiles = tuple(profile for profile, ids in QUESTIONS_BY_PROFILE.items() if key in ids)
        if key in questions or not profiles:
            raise ValueError(f"ambiguous or unbound question: {key}")
        fronts = row["needs_cross_front"]
        if (type(row["needs_toro"]) is not bool or type(row["safety_invariant"]) is not bool
                or type(fronts) is not list or not all(map(_identity, fronts))):
            raise ValueError(f"invalid question dependencies: {key}")
        questions[key] = Question(key, row["path"], profiles, row["gap"], row["needs_toro"],
                                  tuple(fronts), row["safety_invariant"])
    if set(questions) != {key for ids in QUESTIONS_BY_PROFILE.values() for key in ids}:
        raise ValueError("qualification bindings disagree with the register")
    aliases = {}
    for row in register["dropped"]:
        key, target = row["id"], row["merged_into"]
        if key in questions or key in aliases or target not in questions:
            raise ValueError(f"invalid question alias: {key}")
        aliases[key] = target
    return tuple(questions.items()), tuple(aliases.items())


@dataclass(frozen=True)
class Source:
    digest: str
    line: int
    cut_id: str | None = None

    def __post_init__(self):
        if (not _digest(self.digest) or not _tick(self.line) or self.line == 0
                or (self.cut_id is not None and not _digest(self.cut_id))):
            raise ValueError("sealed source coordinate required")

    @property
    def row_key(self):
        return self.digest, self.line


@dataclass(frozen=True)
class Slot:
    attempt_id: str
    question_id: str
    profile: str
    producer: str
    stratum: str
    selected: bool
    mixed: bool
    prospective: bool = False
    toro: bool = False

    def __post_init__(self):
        if not all(map(_identity, (self.attempt_id, self.question_id, self.producer, self.stratum))):
            raise ValueError("invalid scheduled identity")
        if self.profile not in QUESTIONS_BY_PROFILE or any(
            type(value) is not bool for value in (self.selected, self.mixed, self.prospective, self.toro)
        ):
            raise ValueError("invalid scheduled profile or capture assignment")


@dataclass(frozen=True)
class PathBinding:
    path: str
    workload_sha256: str
    oracle_sha256: str
    witness: str

    def __post_init__(self):
        from engine.trials.pairs import PATHS

        if (self.path not in PATHS or not _digest(self.workload_sha256)
                or not _digest(self.oracle_sha256) or not _identity(self.witness)):
            raise ValueError("invalid trial path binding")


@dataclass(frozen=True)
class Plan:
    cell: str
    owner: str
    revision: str
    tree: str
    workload_sha256: str
    environment_sha256: str
    oracle_sha256: str
    stop_policy_sha256: str
    witness: str
    capture_profile: str
    min_sample_coverage: float
    max_loss_skew: float
    slots: tuple[Slot, ...]
    path_bindings: tuple[PathBinding, ...] = ()

    def __post_init__(self):
        git_object = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
        if not all(map(_identity, (self.cell, self.owner, self.witness))) or not all(
            isinstance(value, str) and git_object.fullmatch(value) for value in (self.revision, self.tree)
        ) or not all(map(_digest, (
            self.workload_sha256, self.environment_sha256, self.oracle_sha256, self.stop_policy_sha256,
        ))):
            raise ValueError("invalid qualification plan binding")
        if self.capture_profile not in {"boundary", "sampled", "diagnostic"} or not (
            type(self.min_sample_coverage) in (float, int) and 0 < self.min_sample_coverage <= 1
            and type(self.max_loss_skew) in (float, int) and 0 <= self.max_loss_skew <= 1
        ):
            raise ValueError("invalid preregistered coverage policy")
        if type(self.slots) is not tuple or not all(isinstance(slot, Slot) for slot in self.slots):
            raise ValueError("immutable scheduled slots required")
        if len({slot.attempt_id for slot in self.slots}) != len(self.slots):
            raise ValueError("duplicate scheduled identity")
        if any(slot.producer == self.witness for slot in self.slots):
            raise ValueError("work witness must be independent of capture producers")
        if type(self.path_bindings) is not tuple or not all(
            isinstance(binding, PathBinding) for binding in self.path_bindings
        ):
            raise ValueError("immutable trial path bindings required")
        if len({binding.path for binding in self.path_bindings}) != len(self.path_bindings):
            raise ValueError("duplicate trial path binding")
        if any(binding.witness == slot.producer for binding in self.path_bindings for slot in self.slots):
            raise ValueError("trial witnesses must be independent of capture producers")

    def binding_for(self, path, *, scalar=False):
        for binding in self.path_bindings:
            if binding.path == path:
                return binding
        if scalar and not self.path_bindings:
            return PathBinding(path, self.workload_sha256, self.oracle_sha256, self.witness)

    @cached_property
    def digest(self):
        return _seal({"schema": "viewpoint.qualification.plan.v1", **asdict(self)})


@dataclass(frozen=True)
class ReplayRow:
    """Question-scoped projection of an exact or explicitly inexact producer replay."""

    attempt_id: str
    profile: str
    producer: str
    origin: str
    capture: str
    sources: tuple[Source, ...]
    issues: tuple[str, ...] = ()
    verified: bool = False

    def __post_init__(self):
        if not all(map(_identity, (self.attempt_id, self.profile, self.producer))):
            raise ValueError("invalid producer replay identity")
        if (self.origin not in {"fixture", "live"} or
                self.capture not in {"exact", "sampled", "lost", "inexact"}):
            raise ValueError("invalid replay origin or capture")
        if (type(self.sources) is not tuple or not all(isinstance(source, Source) for source in self.sources)
                or (self.capture in {"exact", "sampled"} and not self.sources)):
            raise ValueError("captured producer replay needs sealed evidence")
        if type(self.issues) is not tuple or not all(_identity(issue) for issue in self.issues):
            raise ValueError("expected structured replay issue codes")
        if type(self.verified) is not bool:
            raise ValueError("expected explicit producer verification status")


@dataclass(frozen=True)
class Terminal:
    """Independent scheduled arrival and disposition in the witness clock."""

    attempt_id: str
    profile: str
    witness: str
    origin: str
    clock: str
    offered_ns: int
    started_ns: int | None
    finished_ns: int
    outcome: str
    source: Source

    def __post_init__(self):
        if (self.origin not in {"fixture", "live"} or not all(map(_identity, (
                    self.attempt_id, self.profile, self.witness, self.clock,
                )))
                or not isinstance(self.source, Source)
                or self.outcome not in {"completed", "rejected", "failed", "missed", "censored", "stopped"}
                or not _tick(self.offered_ns) or not _tick(self.finished_ns)
                or self.offered_ns > self.finished_ns
                or (self.started_ns is not None and (
                    not _tick(self.started_ns) or not self.offered_ns <= self.started_ns <= self.finished_ns
                ))
                or (self.outcome == "completed" and (
                    self.started_ns is None or self.started_ns == self.finished_ns
                ))):
            raise ValueError("invalid independent terminal")


@dataclass(frozen=True)
class MixedWindow:
    plan_sha256: str
    witness: str
    origin: str
    clock: str
    opened_ns: int
    closed_ns: int
    drained_ns: int | None
    source: Source


@dataclass(frozen=True)
class VerifiedBaseline:
    """Return value of the owner's trusted signature and current-authority verifier."""

    owner: str
    revision: str
    tree: str
    plan_sha256: str
    binding_sha256: str

    def binds(self, plan):
        return (
            (self.owner, self.revision, self.tree, self.plan_sha256)
            == (plan.owner, plan.revision, plan.tree, plan.digest)
            and _digest(self.binding_sha256)
        )


@dataclass(frozen=True)
class VerifiedToroAuthorization:
    """A trusted owner signature verifier's result for a specific Toro scope."""

    question_id: str
    owner: str
    profile: str
    workload_sha256: str
    source: Source

    def matches(self, slot, plan, workload_sha256):
        return (self.question_id, self.owner, self.profile, self.workload_sha256) == (
            slot.question_id, plan.owner, slot.profile, workload_sha256,
        )


@dataclass(frozen=True)
class TrialReplay:
    """Inputs for regenerating the trials unit's sealed summary."""

    summary: object
    registration: object
    assignments: object
    evidence: object
    archive: object
    aa_trial: tuple


@dataclass(frozen=True)
class Overhead:
    path: str
    trial_sha256: str
    status: str
    budget_resolution: str | None
    metrics_json: str | None
    issues: tuple[str, ...]

    @property
    def metrics(self):
        return json.loads(self.metrics_json) if self.metrics_json is not None else None


def _replay_overhead(plan, baseline, trial, *, scalar, cache):
    from engine.trials import pairs

    design = trial.registration.record(pairs.PREREGISTRATION)["design"]
    path = design["path"]
    expected = plan.binding_for(path, scalar=scalar)
    binding = baseline.binding_sha256 if baseline else None
    issues = []
    if expected is None or (
            design["question"], design["cell"], design["candidate_profile"], design["workload_sha256"],
            design["environment_sha256"], design["oracle_sha256"], design["stop_policy_sha256"],
            design["witness_id"],
    ) != (
        "Q-TORO-3", plan.cell, plan.capture_profile, expected.workload_sha256, plan.environment_sha256,
        expected.oracle_sha256, plan.stop_policy_sha256, expected.witness,
    ):
        issues.append("overhead_scope_mismatch")
    if binding is None or design["owner_binding_sha256"] != binding:
        issues.append("overhead_current_baseline_unbound")
    seals = (trial.summary, trial.registration, trial.assignments, trial.evidence, *trial.aa_trial)
    key = (tuple(seal.digest for seal in seals), binding, id(trial.archive))
    if key not in cache:
        try:
            cache[key] = pairs.replay(
                trial.summary, trial.registration, trial.assignments, trial.evidence,
                aa_trial=trial.aa_trial, archive=trial.archive,
                verified_owner_binding_sha256=binding,
            )
        except (ValueError, OSError):
            return Overhead(path, trial.summary.digest, MISSING, None, None,
                            (*issues, "matched_overhead_replay_unverified"))
    summary = cache[key]
    physical = summary["physical_overhead"]
    if physical["status"] != "MEASURED":
        issues.append("matched_live_overhead_missing")
    issues.extend(capture_budget_issues(summary))
    return Overhead(path, trial.summary.digest, physical["status"], physical["budget_resolution"],
                    json.dumps(physical["metrics"], sort_keys=True, allow_nan=False)
                    if physical["metrics"] is not None else None, tuple(issues))


@dataclass(frozen=True)
class Coverage:
    profile: str
    stratum: str
    outcome: str
    scheduled: int
    selected: int
    captured: int
    live_captured: int

    @property
    def loss(self):
        return Fraction(self.selected - self.captured, self.selected) if self.selected else None


@dataclass(frozen=True)
class QuestionReport:
    question: Question
    status: str
    coverage: tuple[Coverage, ...]
    reasons: tuple[str, ...]
    live_blockers: tuple[str, ...]
    sources: tuple[Source, ...]

    @property
    def live_dispatch(self):
        return not self.live_blockers


@dataclass(frozen=True)
class Report:
    plan: Plan
    baseline: VerifiedBaseline | None
    questions: tuple[QuestionReport, ...]
    aliases: tuple[tuple[str, str], ...]
    mixed_status: str
    mixed_issues: tuple[str, ...]
    mixed_sources: tuple[Source, ...]
    overhead: tuple[Overhead, ...]
    issues: tuple[str, ...]
    unbound_sources: tuple[Source, ...]
    pending: tuple[Slot, ...]
    toro_authorizations: tuple[tuple[Slot, VerifiedToroAuthorization], ...]

    def select(self, question):
        canonical = dict(self.aliases).get(question, question)
        for row in self.questions:
            if row.question.id == canonical:
                return row
        raise KeyError(question)


def _index(rows):
    indexed = defaultdict(set)
    for row in rows:
        indexed[row.attempt_id].add(row)
    return indexed


def _source_verified(source, archive, cuts, *, required, producer=None):
    if archive is None:
        return not required and source.cut_id is None
    if source.cut_id is None:
        return False
    if source.cut_id not in cuts:
        try:
            cut = archive.read_cut(source.cut_id)
            cuts[source.cut_id] = (cut["manifest"]["object_digest"], len(cut["rows"]),
                                   cut["manifest"]["producer"]) if (
                cut["manifest"]["status"] == "CLOSED"
            ) else None
        except (ValueError, OSError):
            cuts[source.cut_id] = None
    cut = cuts[source.cut_id]
    return (cut is not None and cut[0] == source.digest and source.line <= cut[1]
            and (producer is None or cut[2] == producer))


def _capture_grade(plan, row):
    return row is not None and (
        row.capture == "exact" or (row.capture == "sampled" and plan.capture_profile == "sampled")
    )


def _mixed(plan, window, slots, terminals, captures, archive, cuts):
    if window is None:
        return MISSING, ("mixed_window_missing",), ()
    issues = []
    if (window.plan_sha256 != plan.digest or window.witness != plan.witness
            or window.origin not in {"fixture", "live"} or not _identity(window.clock)
             or not isinstance(window.source, Source)
             or not _source_verified(window.source, archive, cuts, required=window.origin == "live",
                                     producer=window.witness)):
        issues.append("mixed_window_unbound")
    if not (all(map(_tick, (window.opened_ns, window.closed_ns, window.drained_ns)))
            and window.opened_ns < window.closed_ns <= window.drained_ns):
        issues.append("mixed_window_drain_unverified")
    if issues:
        return "MISMATCH", tuple(issues), ()
    sources = {window.source}
    witness_keys = {window.source.row_key}
    capture_keys = {source.row_key for capture in captures.values() for source in capture.sources}
    intervals = []
    for slot in slots:
        if not slot.mixed:
            continue
        row = terminals.get(slot.attempt_id)
        if (row is None or row.clock != window.clock or row.origin != window.origin
                 or row.source.row_key in witness_keys
                 or row.source.row_key in capture_keys
                 or not window.opened_ns <= row.offered_ns < window.closed_ns
                or row.finished_ns > window.drained_ns):
            issues.append(f"mixed_terminal_unbound:{slot.attempt_id}")
            continue
        sources.add(row.source)
        witness_keys.add(row.source.row_key)
        capture = captures.get(slot.attempt_id)
        if (slot.selected and row.outcome == "completed" and row.finished_ns <= window.closed_ns
                and _capture_grade(plan, capture) and capture.origin == window.origin
                and capture.verified and not capture.issues):
            sources.update(capture.sources)
            intervals.append((row.started_ns, row.finished_ns, slot.profile))
    if window.source.row_key in capture_keys:
        issues.append("mixed_window_not_independent")
    latest_end, latest_profile = -1, None
    for start, end, profile in sorted(intervals):
        if start < latest_end and profile != latest_profile:
            break
        if end > latest_end:
            latest_end, latest_profile = end, profile
    else:
        issues.append("mixed_profiles_did_not_overlap")
    return ("MISMATCH" if issues else window.origin.upper()), tuple(issues), _sorted_sources(sources)


def _sorted_sources(sources):
    return tuple(sorted(sources, key=lambda source: (*source.row_key, source.cut_id or "")))


def _question_report(question, slots, rows, terminals, policies, blockers, overhead_paths, input_issues,
                     *, toro_hold):
    reasons, sources = list(input_issues), set()
    losses_seen = []
    tallies = defaultdict(lambda: [0, 0, 0, 0])
    schedule = defaultdict(int)
    gap_profiles = set(question.profiles)
    live_profiles = set()
    for slot in slots:
        row, terminal = rows.get(slot.attempt_id), terminals.get(slot.attempt_id)
        stratum = (slot.profile, slot.stratum, terminal.outcome if terminal else MISSING)
        tally = tallies[stratum]
        tally[0] += 1
        tally[1] += slot.selected
        schedule[slot.profile, slot.stratum] += slot.selected
        if terminal:
            sources.add(terminal.source)
        else:
            reasons.append(f"independent_terminal_missing:{slot.attempt_id}")
        if row:
            sources.update(row.sources)
            reasons.extend(f"{issue}:{slot.attempt_id}" for issue in row.issues)
        if row and terminal and any(source.row_key == terminal.source.row_key for source in row.sources):
            reasons.append(f"terminal_not_independent:{slot.attempt_id}")
            continue
        if not slot.selected:
            if row:
                reasons.append(f"off_schedule_capture:{slot.attempt_id}")
            continue
        if not _capture_grade(policies, row):
            losses_seen.append(f"selected_capture_{row.capture if row else 'missing'}:{slot.attempt_id}")
            continue
        if terminal is None:
            continue
        if row.origin != terminal.origin:
            reasons.append(f"capture_origin_mismatch:{slot.attempt_id}")
            continue
        if row.issues:
            continue
        tally[2] += 1
        if row.origin == "live":
            tally[3] += 1
        if terminal.outcome == "completed" and row.verified:
            gap_profiles.discard(slot.profile)
            if row.origin == "live":
                live_profiles.add(slot.profile)

    coverage = tuple(Coverage(*key, *counts) for key, counts in sorted(tallies.items()))
    for profile in question.profiles:
        groups = [group for group in coverage if group.profile == profile]
        losses = [group.loss for group in groups if group.loss is not None]
        selected = sum(group.selected for group in groups)
        captured = sum(group.captured for group in groups)
        if selected and Fraction(captured, selected) < Fraction(str(policies.min_sample_coverage)):
            reasons.append(f"sample_coverage_below_floor:{profile}")
        if losses and max(losses) - min(losses) > Fraction(str(policies.max_loss_skew)):
            reasons.append(f"biased_sample_loss:{profile}")
        if any(not selected for (scheduled_profile, _), selected in schedule.items()
               if scheduled_profile == profile):
            reasons.append(f"sample_selection_unobserved:{profile}")
    reasons.extend(f"profile_input_missing:{profile}" for profile in sorted(gap_profiles))
    live_blockers = [*blockers, *reasons]
    if any(group.captured != group.live_captured for group in coverage):
        live_blockers.append("selected_capture_not_live")
    terminals_live = all(slot.attempt_id in terminals and terminals[slot.attempt_id].origin == "live"
                         for slot in slots)
    if not terminals_live:
        live_blockers.append("independent_terminal_not_live")
    live_blockers.extend(f"live_profile_input_missing:{profile}" for profile in sorted(
        set(question.profiles) - live_profiles
    ))
    live_blockers.extend(f"matched_overhead_unqualified:{path}" for path in sorted(overhead_paths))
    if toro_hold:
        live_blockers.append(TORO_HOLD)
    if not slots:
        status = MISSING
    elif reasons:
        status = "MISMATCH"
    else:
        status = "LIVE" if terminals_live else "FIXTURE"
    return QuestionReport(question, status, coverage, (*reasons, *losses_seen), tuple(live_blockers),
                          _sorted_sources(sources))


def _trial_results(plan, current, trials):
    from engine.trials import pairs

    valid, results = [], set()
    for trial in trials:
        try:
            if not isinstance(trial, TrialReplay) or not all(isinstance(seal, pairs.Seal) for seal in (
                trial.summary, trial.registration, trial.assignments, trial.evidence, *trial.aa_trial,
            )):
                raise ValueError("sealed trial required")
            path = trial.registration.record(pairs.PREREGISTRATION)["design"]["path"]
            if path not in pairs.PATHS:
                raise ValueError("unknown path")
        except (KeyError, TypeError, ValueError):
            results.add(Overhead(MISSING, MISSING, MISSING, None, None,
                                 ("matched_overhead_replay_unverified",)))
        else:
            valid.append((path, trial))
    scalar = len({path for path, _ in valid}) == 1
    cache = {}
    for path, trial in valid:
        try:
            results.add(_replay_overhead(plan, current, trial, scalar=scalar, cache=cache))
        except (KeyError, TypeError, ValueError):
            results.add(Overhead(path, trial.summary.digest, MISSING, None, None,
                                 ("matched_overhead_replay_unverified",)))
    return tuple(sorted(results, key=lambda row: (row.path, row.trial_sha256, row.issues)))


def _authorized_toro(slot, plan, question, authorizations, archive, cuts):
    binding = plan.binding_for(question.path, scalar=True)
    if binding is None:
        return None
    matches = {authorization for authorization in authorizations
               if isinstance(authorization, VerifiedToroAuthorization)
               and authorization.matches(slot, plan, binding.workload_sha256)}
    if len(matches) == 1:
        authorization = next(iter(matches))
        if isinstance(authorization.source, Source) and _source_verified(
            authorization.source, archive, cuts, required=True, producer=plan.owner,
        ):
            return authorization


def qualify(plan, *, replay_rows=(), terminals=(), window=None, baseline=None, trials=(),
            archive=None, toro_authorizations=()):
    """Report every question, including explicit missing-input routes."""
    questions, aliases = load_registry()
    slots = {slot.attempt_id: slot for slot in plan.slots}
    indexed = (("capture", _index(replay_rows)), ("terminal", _index(terminals)))
    seen = set().union(*(entries for _, entries in indexed))
    pending = tuple(slot for slot in plan.slots if slot.prospective and slot.attempt_id not in seen)
    pending_ids = {slot.attempt_id for slot in pending}
    authorizations = tuple(toro_authorizations)
    authorized_toro = {}
    toro_blocked = set(TORO_PHYSICAL_QUESTIONS).difference(slot.question_id for slot in plan.slots)
    cuts = {}
    by_question = defaultdict(list)
    for slot in plan.slots:
        if slot.question_id not in questions or slot.profile not in questions[slot.question_id].profiles:
            raise ValueError("scheduled question and producer profile disagree")
        if slot.attempt_id not in pending_ids:
            by_question[slot.question_id].append(slot)
        if slot.toro or slot.question_id in TORO_PHYSICAL_QUESTIONS:
            authorization = _authorized_toro(slot, plan, questions[slot.question_id], authorizations, archive, cuts)
            if authorization is None:
                toro_blocked.add(slot.question_id)
            else:
                authorized_toro[slot] = authorization
    issues = []
    unbound_sources = set()
    by_question_issue = defaultdict(list)
    bound = []
    for kind, inputs in indexed:
        valid = {}
        for attempt, copies in sorted(inputs.items()):
            slot = slots.get(attempt)
            row = next(iter(copies))
            issue = None
            if slot is None:
                issue = f"{kind}_unassigned:{attempt}"
            elif len(copies) != 1:
                issue = f"{kind}_conflict:{attempt}"
            elif row.profile != slot.profile:
                issue = f"{kind}_profile_mismatch:{attempt}:{slot.profile}:{row.profile}"
            elif (kind == "capture" and row.producer != slot.producer
                  or kind == "terminal" and row.witness != plan.witness):
                issue = f"{kind}_producer_mismatch:{attempt}"
            elif kind == "terminal" and not _source_verified(
                row.source, archive, cuts, required=row.origin == "live", producer=row.witness,
            ):
                issue = f"{kind}_source_unverified:{attempt}"
            elif kind == "capture" and (
                not all(_source_verified(source, archive, cuts, required=row.origin == "live")
                        for source in row.sources)
                or (row.origin == "live" and _capture_grade(plan, row)
                    and not any(_source_verified(source, archive, cuts, required=True, producer=row.producer)
                                for source in row.sources))
            ):
                issue = f"{kind}_source_unverified:{attempt}"
            if issue:
                issues.append(issue)
                if slot:
                    by_question_issue[slot.question_id].append(issue)
                for copy in copies:
                    unbound_sources.update(copy.sources if kind == "capture" else (copy.source,))
                continue
            if kind == "terminal" and row.outcome == "stopped":
                issue = f"owner_stop:{attempt}"
                issues.append(issue)
                by_question_issue[slot.question_id].append(issue)
            valid[attempt] = row
        bound.append(valid)
    captures, independent = bound
    by_source = defaultdict(list)
    for attempt, terminal in independent.items():
        by_source[terminal.source.row_key].append(attempt)
    for attempts in by_source.values():
        if len(attempts) > 1:
            issues.append("independent_terminal_coordinate_reused")
            for attempt in attempts:
                unbound_sources.add(independent.pop(attempt).source)
    active = (slot for slot in plan.slots if slot.attempt_id not in pending_ids)
    mixed_status, mixed_issues, mixed_sources = _mixed(plan, window, active, independent, captures, archive, cuts)
    current = baseline if isinstance(baseline, VerifiedBaseline) and baseline.binds(plan) else None
    overhead = _trial_results(plan, current, trials)
    overhead_by_path = defaultdict(set)
    for row in overhead:
        overhead_by_path[row.path].add(row)
    ready_paths = {
        path for path, rows in overhead_by_path.items() if len(rows) == 1 and not next(iter(rows)).issues
    }
    blockers = [*issues, *mixed_issues]
    if any(row.path == MISSING for row in overhead):
        blockers.append("overhead_input_unbound")
    if mixed_status != "LIVE":
        blockers.append("independent_live_mixed_window_missing")
    if current is None:
        blockers.append("signed_baseline_missing_or_mismatched")
    all_paths = {question.path for question in questions.values()} | {MIXED}
    results = tuple(
        _question_report(
            question, by_question[question.id], captures, independent, plan, blockers,
            (all_paths if question.id == "Q-TORO-3" else {question.path, MIXED}) - ready_paths,
            by_question_issue[question.id], toro_hold=question.id in toro_blocked,
        )
        for question in questions.values()
    )
    return Report(plan, current, results, tuple(aliases.items()), mixed_status, mixed_issues,
                  mixed_sources, overhead, tuple(issues), _sorted_sources(unbound_sources),
                  pending, tuple(authorized_toro.items()))


def dispatch_live(report, question_id, profile, attempt_id, start, *, verify_baseline, supervisor_dispatch,
                  authority_guard,
                  verify_toro=None):
    """Release sampling under the owner gate.

    The owner guard serializes baseline and Toro authorization changes with
    dispatch. The supervisor serializes the actual start with its stop gate.
    """
    row = report.select(question_id)
    slot = next((slot for slot in report.pending
                 if (slot.question_id, slot.profile, slot.attempt_id) ==
                 (row.question.id, profile, attempt_id) and slot.selected), None)
    if (not row.live_dispatch or slot is None
            or not callable(start) or not callable(verify_baseline) or not callable(supervisor_dispatch)):
        raise PermissionError("qualified question, profile and owner dispatch required")
    with authority_guard:
        if slot.toro or row.question.id in TORO_PHYSICAL_QUESTIONS:
            authorization = dict(report.toro_authorizations).get(slot)
            if authorization is None or not callable(verify_toro) or verify_toro(slot) != authorization:
                raise PermissionError(TORO_HOLD)
        current = verify_baseline(report.plan)
        if (report.baseline is None or not isinstance(current, VerifiedBaseline)
                or current != report.baseline or not current.binds(report.plan)):
            raise PermissionError("current signed baseline required")
        supervisor_dispatch(report.plan.owner, attempt_id, start)


C1_CELLS = (
    "useful_readiness_and_startup_identity",
    "catalogue_fifo_and_capsule_ram_admission",
    "verified_retirement_and_warm_leak_census",
    "durable_journal_acknowledgement_and_recovery",
    "reconnect_through_retirement",
    "rewind_to_first_verified_command",
)


def reopen_c1_cells(cas, manifest, *, archive=None, run_dirs=None):
    """Independently reopen the owner-pinned registration and fixture evidence."""
    from engine.custody.archive import ArchiveError, _parse
    from engine.custody.capture import CaptureBinding, read_replay
    from engine.lifecycle import stages
    from engine.safety import venue
    from engine.trials.stat_certificate import assigned_rank
    from engine.upstream.adapters import SourceBinding

    reducers = {
        C1_CELLS[1]: venue.replay_c1_queue,
        C1_CELLS[3]: stages.replay_c1_journal,
        C1_CELLS[4]: stages.replay_c1_reconnect,
        C1_CELLS[5]: stages.replay_c1_rewind,
    }

    def reopen(parameters, operands):
        if (parameters.keys() != {"cell", "origin"} or parameters["origin"] not in ("fixture", "replay")
                or parameters["cell"] not in C1_CELLS or len(operands) != 2):
            raise ValueError("invalid_offline_c1_binding")
        cell = parameters["cell"]
        registration, evidence = map(_parse, operands)
        if (not isinstance(registration, dict) or not isinstance(evidence, dict)
                or registration.keys() != {"cell", "registration"}
                or evidence.keys() != {"cell", "observations"}
                or registration["cell"] != cell or evidence["cell"] != cell):
            raise ValueError("c1_operand_order_or_cell_mismatch")
        spec, raw = registration["registration"], evidence["observations"]
        if cell == C1_CELLS[0]:
            fields = dict(spec["assignment"])
            fields["allocation"] = stages.Ownership(**fields["allocation"])
            fields["cohort"] = stages.Cohort(**fields["cohort"])
            assignment = stages.Assignment(**fields)
            receipt = spec["sink"]
            timing = raw["timing"]
            if timing["occurrence"] != spec["offer"]["occurrence"] or timing["clock"] != spec["offer"]["clock"]:
                raise ValueError(f"{timing['occurrence']}:unbound_c1_timing")
            offer = {**spec["offer"], **{key: timing[key] for key in ("dispatch_ns", "receipt_ns", "stop_ns")}}
            collector = spec.get("collector")
            capture_issues, collector_replays = (), None
            if collector is not None:
                occurrence = assignment.attempt_id
                try:
                    capture = CaptureBinding(**raw["capture"], **collector["binding"])
                    if set(capture.attempts) != {occurrence}:
                        raise ArchiveError("capture_occurrence_unbound")
                    replay = read_replay(archive, capture, collector=collector["producer"], witness=collector["witness"])
                except (ArchiveError, KeyError, TypeError) as exc:
                    reason = str(exc) if isinstance(exc, ArchiveError) else "capture_binding_missing_or_invalid"
                    capture_issues = ((occurrence, reason),)
                    replay = {"disposition": "INVALID_REPLAY"}
                collector_replays = {occurrence: replay}
            result = stages.replay_c1_readiness(
                archive, assignment, raw["cut_ids"], offer=offer,
                run_dir=(run_dirs or {})[receipt["run_id"]], sink=receipt,
                binding=SourceBinding(spec["producer_version"]),
                retirement_spec=spec["retirement"], retirement_evidence=raw["retirement"],
                collector_replays=collector_replays,
            )
            if capture_issues:
                result["issues"] += capture_issues
                result["offer_to_effect_ns"] = result["dispatch_to_effect_ns"] = None
            timely = [(result["occurrence"], result["offer_to_effect_ns"])] if not result["issues"] else []
            assigned = 1
        elif cell == C1_CELLS[2]:
            if spec["endpoint"] == "retirement":
                result = venue.replay_c1_retirement(spec, raw)
            elif spec["endpoint"] == "census" and spec["control"] in ("plant", "sham"):
                result = venue.replay_c1_census(spec, raw)
                slope = result["pss_slope"]
                if slope is not None:
                    if spec["control"] == "plant" and slope < venue.C1_SENSITIVITY_BYTES_PER_CYCLE:
                        result["issues"] += ((spec["block"], "retention_plant_below_sensitivity"),)
                    elif spec["control"] == "sham" and (slope != 0 or result["shmem_slope"] != 0):
                        result["issues"] += ((spec["block"], "sham_retained_memory"),)
                result["control"] = spec["control"]
            else:
                raise ValueError("unregistered_c1_census_control")
            result["endpoint"] = spec["endpoint"]
        else:
            if cell == C1_CELLS[4]:
                result = _reopen_c1_burst(spec, raw, reducers[cell])
                timely, assigned = result["latencies"], len(spec["peers"])
            else:
                result = reducers[cell](spec, raw)
                if cell == C1_CELLS[1]:
                    timely, assigned = result["latencies"], result["offered"]
        if cell in (C1_CELLS[0], C1_CELLS[1], C1_CELLS[4]):
            result["assigned_latency"] = {
                name: assigned_rank(timely, assigned, probability, common_censoring=False)
                for name, probability in (("p50", Fraction(1, 2)), ("p95", Fraction(19, 20)))
            }
        return {**result, "cell": cell, "origin": parameters["origin"]}

    return cas.recompute(manifest, reopen)


def qualify_c1_timing(observer_pairs, candidate_pair, *, light, detailed, stage_limits_ns):
    """Run the registered observer checks before evaluating candidate stage harm."""
    from engine.observation.stages import compare_protected_stages, qualify_observer

    limits = tuple(stage_limits_ns)
    observer = qualify_observer(*observer_pairs, light=light, detailed=detailed,
                                protected=tuple(name for name, _ in limits))
    if observer.status != "PASS":
        return observer
    return compare_protected_stages(*candidate_pair, observer=light, limits_ns=limits)


def _reopen_c1_burst(spec, raw, reduce_reconnect):
    from engine.custody.archive import _parse
    from engine.observation.stages import Coordinate, Tick
    from engine.observation.tail_metrics import (
        TailDesign, TailEvent, TailGroup, TailSlot, TailWindow, reduce_tail,
    )

    data = bytes.fromhex(raw["peers_jsonl_hex"])
    if not data.endswith(b"\n") and data:
        raise ValueError("unclosed_reconnect_observation_cut")
    peers = [_parse(row) for row in data.split(b"\n")[:-1]]
    result = reduce_reconnect(spec, {"peers": peers})
    tail = spec["tail"]
    group = TailGroup(tail["block"], tail["arm"], tail["lease"], "verified_current_command", "burst")
    worker = tail["server_generation"]
    slots = tuple(TailSlot(offer["occurrence"], worker, "burst", sequence)
                  for sequence, offer in enumerate(spec["peers"]))
    by_occurrence = {slot.occurrence: slot for slot in slots}
    windows = tuple(TailWindow(item["id"], tuple(item["occurrences"])) for item in tail["windows"])
    design = TailDesign(group, tail["producer"], "fixture.reconnect.observation",
                        Tick(spec["clock"], tail["start_ns"]), Tick(spec["clock"], tail["end_ns"]),
                        (worker,), slots, windows, None)
    if any(not design.start.ns <= offer["offered_ns"] < design.end.ns for offer in spec["peers"]):
        raise ValueError("reconnect_assignment_outside_tail_window")
    digest = sha256(data).hexdigest()
    events, issues = [], list(result["issues"])
    for line, row in enumerate(peers, 1):
        occurrence = row["occurrence"]
        slot = by_occurrence.get(occurrence)
        disposition = result["dispositions"].get(occurrence)
        if slot is not None and disposition not in (None, "outcome_unknown"):
            terminal = row["verified_ns" if disposition == "verified" else "receipt_ns"]
            if terminal > design.end.ns:
                issues.append((occurrence, "reconnect_terminal_outside_tail_window"))
                result["dispositions"][occurrence] = "outcome_unknown"
                continue
            events.append(TailEvent(group, tail["producer"], occurrence, slot.worker, slot.segment,
                                    slot.sequence, Coordinate(digest, line),
                                    missed_visible=disposition != "verified"))
    result["issues"] = tuple(sorted(issues))
    if issues:
        result["latencies"] = ()
    result["tail"] = reduce_tail(design, events, cut_issues=issues)
    result["tail_frequency"] = result["tail"].frequency
    return result


def qualify_c1(cas, manifest, controls, *, archive=None, run_dirs=None):
    """Require clean and discriminating controls before reporting fixture qualification.

    Control obligations are held outside the writer evidence. Each control
    specifies an exact subject/reason set and optional named output metrics.
    """
    from engine.safety import venue

    replays = reopen_c1_cells(cas, manifest, archive=archive, run_dirs=run_dirs)
    if set(controls) != set(replays):
        raise ValueError("c1_control_inventory_mismatch")
    cells = defaultdict(list)
    for verdict_id, result in replays.items():
        cell = result["cell"]
        control = controls[verdict_id]
        if control["cell"] != cell or control["role"] not in ("healthy", "plant", "negative"):
            raise ValueError(f"{verdict_id}:c1_control_cell_mismatch")
        cases = control["issues"]
        if not isinstance(cases, (list, tuple)) or any(
            not isinstance(item, (list, tuple)) or len(item) != 2
            or any(not isinstance(value, str) or not value.strip() for value in item)
            for item in cases
        ):
            raise ValueError(f"{verdict_id}:invalid_c1_control_issues")
        role, metrics = control["role"], control["metrics"]
        matches = {tuple(item) for item in cases} == set(result["issues"]) and all(
            key in result and isinstance(result[key], bool) == isinstance(expected, bool)
            and result[key] == expected for key, expected in metrics.items()
        )
        if role == "healthy":
            matches &= not cases
        elif role == "negative":
            matches &= bool(cases)
        elif cell == C1_CELLS[1]:
            matches &= (not cases and {"offered", "admitted", "refusals"} <= metrics.keys()
                        and (result["offered"], result["admitted"], len(result["refusals"])) == (9, 8, 1))
        elif cell == C1_CELLS[2]:
            slope = result.get("pss_slope")
            matches &= (not cases and result.get("control") == "plant" and "pss_slope" in metrics
                        and slope is not None and slope >= venue.C1_SENSITIVITY_BYTES_PER_CYCLE)
        elif cell == C1_CELLS[4]:
            frequency = result["tail_frequency"]
            matches &= not cases and "tail_frequency" in metrics and frequency is not None and frequency > 0
        else:
            matches &= bool(cases) and (cell != C1_CELLS[3] or result.get("recovered") is True)
        cells[cell].append((verdict_id, matches))
    dispositions = {}
    for cell in C1_CELLS:
        results = cells[cell]
        failures = tuple(identity for identity, matches in results if not matches)
        matched = defaultdict(list)
        for identity, matches in results:
            if matches:
                matched[controls[identity]["role"]].append(replays[identity])
        healthy, plants, negatives = (matched[role] for role in ("healthy", "plant", "negative"))
        has_healthy, has_negative = bool(healthy), bool(negatives)
        if cell == C1_CELLS[2]:
            has_healthy = (any(replay["endpoint"] == "retirement" for replay in healthy)
                           and any(replay.get("control") == "sham" for replay in healthy))
            has_negative = any(replay["endpoint"] == "retirement" for replay in negatives)
        qualified = has_healthy and plants and has_negative and not failures
        dispositions[cell] = {"status": "QUALIFIED_FIXTURE" if qualified else "HOLD",
                              "controls": tuple(identity for identity, _ in results), "mismatches": failures}
    return {"cells": dispositions, "results": replays, "origin": "offline",
            "physical_support": None, "physical_floor": MISSING,
            "sensitivity_target_bytes_per_cycle": venue.C1_SENSITIVITY_BYTES_PER_CYCLE}
