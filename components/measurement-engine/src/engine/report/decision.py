"""Render one registered decision cell from closed, replayable evidence.

The caller supplies owner-approved source registrations and an independently
verified owner binding for live trial attribution. Reporting has no dispatch
authority. Its terminal record links back to the stop witness.
"""

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from fractions import Fraction
import json
import math
import os
from pathlib import Path
import re
import stat
from statistics import median
import sys

from engine.contract.events import EventLedger, KINDS, make_event
from engine.custody.archive import Archive, ArchiveError
from engine.ledger.verify import economics_window, verify_accepted_work_roster
from engine.report.budgets import capture_budget_issues
from engine.safety.witness import SCHEMA as SAFETY_SCHEMA
from engine.trials import pairs
from engine.upstream import adapters


VALUE_SCHEMA = "viewpoint.decision.value.v1"
TERMINAL_SCHEMA = "viewpoint.decision.terminal.v1"
REDUCER = "viewpoint.decision.v5"
V4_REDUCER = "viewpoint.decision.v4"
LEGACY_REDUCER = "viewpoint.decision.v1"
PREVIOUS_REDUCERS = frozenset({LEGACY_REDUCER, "viewpoint.decision.v2", "viewpoint.decision.v3", V4_REDUCER})
LIFECYCLE_SCHEMA = "work.event.v1"
WITNESS_SCHEMA = "viewpoint.decision.witness.v1"
MISSING = "AUSENTE — no inventar"
REGISTRY = Path(__file__).resolve().parents[2] / "docs" / "DECISION_QUESTIONS.json"
IDENTITY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
STOP_REASONS = frozenset({
    "PARADA", "RAM_FLOOR", "FORBIDDEN_EVIDENCE", "DATA_LOSS",
    "DISPATCH_UNCERTAIN", "WITNESS_RECOVERY",
})
TRIAL_GROUPS = ("arrivals", "finishes", "windows", "drains")
SHA256 = re.compile(r"[0-9a-f]{64}")
MAX_PUBLICATION_BYTES = 1 << 20
LIFECYCLE_FIELDS = {
    "accepted": ("accepter", "actor", "acceptance_scope", "scope", "logical_wave_id", "wave_id"),
    "used_downstream": ("consumer_id", "consumption_witness"),
    "turn_observed": ("model", "seat", "seat_model", "role", "session_id", "turn_id", "message_id"),
    "reviewed": ("actor", "reason", "role"),
    "revision_requested": ("actor", "reason"),
}


def _seal(schema, **fields):
    return pairs.Seal(json.dumps(
        {"schema": schema, **fields}, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode("ascii"))


def _named(value):
    return isinstance(value, str) and IDENTITY.fullmatch(value) is not None


def _ratio(numerator, denominator):
    return numerator / denominator if numerator is not None and denominator else None


def _ms(ns):
    return None if ns is None else float((pairs.exact_ns(ns) if isinstance(ns, dict) else ns) / 1_000_000)


def _uint(value):
    return type(value) is int and value >= 0


def _finite(value):
    return type(value) is int or type(value) is float and math.isfinite(value)


def _report_directory(path, *, create=False):
    if path.parent != path:
        for parent in path.parents:
            if parent.is_symlink():
                raise ValueError("symlink in decision directory path")
    if create:
        _create_private_directory(path)
    mode = path.lstat().st_mode
    if not stat.S_ISDIR(mode) or create and stat.S_IMODE(mode) != 0o700:
        raise ValueError("invalid decision directory or publication permissions")


def _create_private_directory(path):
    if path.exists() or path.is_symlink():
        return
    if not path.parent.exists():
        _create_private_directory(path.parent)
    path.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _trial_paths(question):
    # The overhead decision owns a cell for each path and the integrated run.
    return pairs.PATHS if question["id"] == "Q-TORO-3" else {question["path"]}


class DecisionReports:
    """Publish and replay a versioned report in a store beside the custody archive."""

    def __init__(self, archive, directory, trial_directory, registry=REGISTRY):
        self.archive = archive
        self.directory = Path(directory)
        self.trial_directory = Path(trial_directory)
        register = json.loads(Path(registry).read_bytes())
        self.questions = {item["id"]: item for item in register["questions"]}
        self.aliases = {item["id"]: item["merged_into"] for item in register["dropped"]}

    def select(self, question_id):
        return self.questions[self.aliases.get(question_id, question_id)]

    def publish(
        self, question_id, *, cell, version, owner=None, review_horizon=None,
        campaign=None, upstream_cuts=(), upstream_bindings=None, lifecycle_cuts=(),
        lifecycle_bindings=None, authorized_accepters=(), safety_cuts=(), safety_sources=(),
        trial=(), aa_trial=(), verified_owner_binding_sha256=None, ingested_at_utc=None,
        comparison_cut=None, elapsed_window_cut=None, witness_sources=None, operator_rationale=None,
        overhead_trial=(), overhead_aa_trial=(), economics_inventory_cut=None,
    ):
        """Seal one report. Cut and trial selections are trusted, cell-scoped inputs.

        A trial selection lists the preregistration, assignments and evidence
        digests in that order. Binding dictionaries map source IDs to adapter
        registration fields. Lifecycle bindings map source IDs to producer versions,
        and authorized accepters are (campaign, actor) pairs. Pin the actual
        import time in epoch milliseconds when ingesting economic evidence.
        Comparison and elapsed-window inputs are closed custody cuts using
        WITNESS_SCHEMA. witness_sources maps registered sources to their producers.
        Product trials can supply a separate matched Q-TORO-3 overhead trial.
        """
        question = self.select(question_id)
        if not all(map(_named, (cell, version))) or any(
            value is not None and not _named(value) for value in (owner, campaign)
        ):
            raise ValueError("invalid decision scope")
        for name, value in (("review horizon", review_horizon), ("operator rationale", operator_rationale)):
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"invalid {name}")
        if (upstream_cuts or lifecycle_cuts) and (campaign is None or type(ingested_at_utc) is not int):
            raise ValueError("economic evidence requires a campaign scope and import time")
        for primary, control in ((trial, aa_trial), (overhead_trial, overhead_aa_trial)):
            if (primary and len(primary) != 3) or (control and (not primary or len(control) != 3)):
                raise ValueError("expected trial registration, assignment and evidence digests")
        if overhead_trial and (not trial or question["id"] == "Q-TORO-3"):
            raise ValueError("separate overhead requires a product trial")
        for digest in (comparison_cut, elapsed_window_cut, verified_owner_binding_sha256,
                       economics_inventory_cut):
            if digest is not None and (not isinstance(digest, str) or not SHA256.fullmatch(digest)):
                raise ValueError("invalid evidence digest")
        params = {
            "question_id": question["id"], "cell": cell, "version": version, "owner": owner,
            "review_horizon": review_horizon, "campaign": campaign, "ingested_at_utc": ingested_at_utc,
            "upstream_cuts": sorted(set(upstream_cuts)),
            "upstream_bindings": {key: asdict(adapters.SourceBinding(**binding))
                                  for key, binding in (upstream_bindings or {}).items()},
            "lifecycle_cuts": sorted(set(lifecycle_cuts)),
            "lifecycle_bindings": dict(lifecycle_bindings or {}),
            "authorized_accepters": sorted(set(tuple(item) for item in authorized_accepters)),
            "safety_cuts": sorted(set(safety_cuts)), "safety_sources": sorted(set(safety_sources)),
            "trial": list(trial), "aa_trial": list(aa_trial),
            "overhead_trial": list(overhead_trial), "overhead_aa_trial": list(overhead_aa_trial),
            "comparison_cut": comparison_cut, "elapsed_window_cut": elapsed_window_cut,
            "witness_sources": dict(witness_sources or {}), "operator_rationale": operator_rationale,
        }
        if economics_inventory_cut is not None:
            params["economics_inventory_cut"] = economics_inventory_cut
        inputs = self._trials(params, question)
        cut_ids = _parent_cuts(params, inputs)
        parent = self.archive.publish_value(cut_ids) if cut_ids else None
        return self._publish_reduction(question, params, inputs, parent, verified_owner_binding_sha256)

    def republish_v3(self, value_id, *, verified_owner_binding_sha256=None):
        """Republish an approved v3 receipt with retained custody and current safety evidence."""
        saved = self._read_report(value_id)
        if saved["reducer"] != "viewpoint.decision.v3":
            raise ValueError("republication requires a v3 decision report")
        binding = verified_owner_binding_sha256
        if saved["live_binding"] is not None and saved["live_binding"] != binding:
            raise ValueError("republication requires the verified live owner binding")
        if binding is not None and (not isinstance(binding, str) or not SHA256.fullmatch(binding)):
            raise ValueError("invalid evidence digest")
        params = saved["parameters"]
        question = self.select(params["question_id"])
        if question != saved["question"]:
            raise ValueError("question register entry changed")

        parent_id = saved["custody_value_id"]
        try:
            parent = self.archive.replay(parent_id) if parent_id else None
        except ArchiveError as exc:
            if str(exc) != "seal_missing":
                raise
            return self._withdrawn(value_id, saved, None, "custody_parent_unavailable", True)
        if parent and (parent["status"] != "COMPLETE" or parent["parameters"]["where"] or
                       parent["parameters"].get("exclude_inexact", False)):
            return self._withdrawn(value_id, saved, parent, "custody_parent_unavailable", True)
        try:
            inputs = self._trials(params, question)
        except FileNotFoundError:
            return self._withdrawn(value_id, saved, parent, "trial_seal_missing", True)
        retained_cuts = _parent_cuts(params, inputs)
        if retained_cuts != set(parent["parent_cuts"] if parent else ()):
            return self._withdrawn(value_id, saved, parent, "custody_parent_unavailable", True)
        if (saved["coordinates"] != (parent["coordinates"] if parent else []) or
                saved["input_digests"] != (parent["input_digests"] if parent else [])):
            raise ValueError("republication custody coordinates do not match")

        safety_sources = set(params["safety_sources"])
        if safety_sources:
            safety_cuts = set(params["safety_cuts"])
            with self.archive._locked() as exists:
                if exists:
                    safety_cuts.update(
                        cut_id for cut_id, manifest in self.archive._indexed_manifests()
                        if manifest["source"] in safety_sources and manifest["native_schema"] == SAFETY_SCHEMA
                    )
            current_safety_cuts = sorted(safety_cuts)
            if current_safety_cuts != params["safety_cuts"]:
                params = {**params, "safety_cuts": current_safety_cuts}
                parent = self.archive.publish_value(retained_cuts | safety_cuts)
        return self._publish_reduction(question, params, inputs, parent, binding,
                                       rows=True, reducer=V4_REDUCER)

    def _publish_reduction(self, question, params, inputs, parent, binding, *, rows=False, reducer=None):
        record = self._reduce(question, params, inputs, parent, binding, reducer=reducer)
        terminal = record["terminal"]
        if terminal is not None:
            self._publish("terminals", _seal(**terminal))
        value = self._publish("values", _seal(VALUE_SCHEMA, **record))
        saved = self._read_report(value)
        if parent and parent["status"] == "AUSENTE":
            return self._withdrawn(value, saved, parent, "custody_parent_unavailable", rows)
        return _present(value, saved, rows)

    def _read_report(self, value_id):
        _report_directory(self.directory / "values")
        saved = pairs.read(self.directory / "values", value_id).record(VALUE_SCHEMA)
        receipt = saved["terminal_id"]
        if receipt is not None:
            _report_directory(self.directory / "terminals")
            terminal = pairs.read(self.directory / "terminals", receipt).record(TERMINAL_SCHEMA)
            if terminal != saved["terminal"]:
                raise ValueError("terminal receipt mismatch")
        elif saved["terminal"] is not None:
            raise ValueError("terminal receipt missing")
        return saved

    def replay(self, value_id, *, rows=False, verified_owner_binding_sha256=None):
        """Recompute the value, withdrawing results whose custody can no longer be replayed."""
        saved = self._read_report(value_id)
        return self._replay_saved(value_id, saved, rows, verified_owner_binding_sha256)

    def _replay_saved(self, value_id, saved, rows, binding):
        if saved["reducer"] != REDUCER and saved["reducer"] not in PREVIOUS_REDUCERS:
            raise ValueError("report reducer version unavailable")
        parameters = saved["parameters"]
        question = self.select(parameters["question_id"])
        if question != saved["question"]:
            raise ValueError("question register entry changed")
        parent_id = saved["custody_value_id"]
        parent = self.archive.replay(parent_id) if parent_id else None
        if saved["reducer"] in PREVIOUS_REDUCERS - {V4_REDUCER}:
            return self._withdrawn(value_id, saved, parent, "report_reducer_upgrade_required", rows)
        try:
            inputs = self._trials(parameters, question)
        except FileNotFoundError:
            return self._withdrawn(value_id, saved, parent, "trial_seal_missing", rows)
        if parent and parent["status"] == "AUSENTE":
            return self._withdrawn(value_id, saved, parent, "custody_parent_unavailable", rows)
        # A previously authenticated trial remains an auditable value. Current
        # live use also requires the caller to supply the binding independently.
        if saved["live_binding"] is not None and binding != saved["live_binding"]:
            return self._withdrawn(value_id, saved, parent, "live_owner_binding_unverified", rows)
        current = self._reduce(question, parameters, inputs, parent, saved["live_binding"], reducer=saved["reducer"])
        if _seal(VALUE_SCHEMA, **current).digest != value_id:
            raise ValueError("decision replay mismatch")
        return _present(value_id, saved, rows)

    def _withdrawn(self, value_id, saved, parent, reason, rows):
        arms = _unverified_coverage(saved["coverage"]["arms"], reason)
        current = {**saved, "status": "AUSENTE", "result": None,
                   "numerator": 0 if arms else None,
                   "missing": sorted(set(saved["missing"]) | {reason}),
                   "coverage": {**saved["coverage"], "arms": arms, "economics": None,
                                "custody": parent["coverage"] if parent else None}}
        return _present(value_id, current, rows)

    def _publish(self, group, seal):
        directory = self.directory / group
        _report_directory(self.directory, create=True)
        _report_directory(directory, create=True)
        pairs.publish(directory, seal)
        return seal.digest

    def _safety_heads(self):
        """Map each retained safety cut to the local head of its journal."""
        journals, heads = {}, {}
        with self.archive._locked() as exists:
            if exists:
                for cut_id, manifest in self.archive._indexed_manifests():
                    if manifest["native_schema"] == SAFETY_SCHEMA:
                        journal = (manifest["source"], manifest["generation"], manifest["producer"])
                        position = (
                            manifest["end_offset"], manifest["snapshot_end"], manifest["start_offset"], cut_id,
                        )
                        journals[cut_id] = journal
                        heads[journal] = max(heads.get(journal, position), position)
        return {cut_id: heads[journal][-1] for cut_id, journal in journals.items()}

    def verify(self, *, verified_owner_binding_sha256=None):
        """Check report custody, stop publication, and recorded live safety coverage."""
        archive = self.archive.verify()
        counts, issues = {}, []
        pending_terminals = set()
        safety_heads = None
        if self.directory.exists() or self.directory.is_symlink():
            _report_directory(self.directory)
        for group in ("terminals", "values"):
            directory = self.directory / group
            counts[group] = 0
            if not directory.exists() and not directory.is_symlink():
                continue
            _report_directory(directory)
            for path in sorted(directory.glob("*.json")):
                counts[group] += 1
                try:
                    if group == "terminals":
                        record = pairs.read(directory, path.stem).record(TERMINAL_SCHEMA)
                        if record.get("disposition") != "SAFETY_STOP" or not record.get("witnesses"):
                            raise ValueError("invalid safety terminal")
                        pending_terminals.add(path.stem)
                    else:
                        saved = self._read_report(path.stem)
                        pending_terminals.discard(saved["terminal_id"])
                        # The sealed binding reproduces historical calculations.
                        # Current authority is reported separately for live values.
                        result = self._replay_saved(path.stem, saved, False, saved["live_binding"])
                        if result["status"] == "AUSENTE":
                            issues.append({"group": group, "digest": path.stem, "reason": result["missing"]})
                        elif saved["live_binding"] not in (None, verified_owner_binding_sha256):
                            issues.append({"group": group, "digest": path.stem,
                                           "reason": "live_owner_binding_unverified"})
                        elif (saved["live_binding"] is not None
                              and result["result"]["disposition"] == "INTEGRATE"
                              and saved["parameters"]["safety_cuts"]):
                            selected = set(saved["parameters"]["safety_cuts"])
                            if safety_heads is None:
                                safety_heads = self._safety_heads()
                            if any(safety_heads.get(cut_id) not in selected for cut_id in selected):
                                issues.append({"group": group, "digest": path.stem,
                                               "reason": "safety_selection_stale"})
                except (ValueError, OSError, KeyError, TypeError):
                    issues.append({"group": group, "digest": path.stem, "reason": "invalid_seal_or_replay"})
        issues.extend({"group": "terminals", "digest": digest, "reason": "report_publication_pending"}
                      for digest in sorted(pending_terminals))
        return {**archive, "status": "PARTIAL" if issues else archive["status"],
                "reports": {**counts, "issues": issues}}

    def _trials(self, parameters, question):
        def read(keys, expected):
            selections = []
            for index, key in enumerate(keys):
                if not parameters[key]:
                    continue
                selection = tuple(pairs.read(self.trial_directory, digest) for digest in parameters[key])
                design = selection[0].record(pairs.PREREGISTRATION)["design"]
                if (design["question"] != expected["id"] or design["cell"] != parameters["cell"]
                        or design["path"] not in _trial_paths(expected)):
                    raise ValueError("trial scope differs from the registered decision cell")
                if (design["mode"] == "aa") != bool(index):
                    raise ValueError("A/A selection does not match trial role")
                selections.append(selection)
            return selections

        main = read(("trial", "aa_trial"), question)
        overhead = read(("overhead_trial", "overhead_aa_trial"), self.select("Q-TORO-3"))
        if overhead:
            product, budget = (group[0][0].record(pairs.PREREGISTRATION)["design"]
                               for group in (main, overhead))
            for field in ("path", "workload_sha256", "environment_sha256", "oracle_sha256",
                          "stop_policy_sha256", "owner_binding_sha256", "witness_id", "collector_id"):
                if product[field] != budget[field]:
                    raise ValueError("overhead trial differs from the product scope")
            if any(product.get(field) != budget.get(field) for field in ("native_capture", "main_milestones")):
                raise ValueError("overhead trial differs from the native capture requirement")
            if (product["candidate_profile"], product["candidate_id"]) != (
                budget["candidate_profile"], budget["candidate_id"],
            ):
                raise ValueError("overhead trial differs from the candidate profile or variant")
        return main, overhead

    def _reduce(self, question, params, inputs, parent, binding, *, reducer=None):
        reducer = REDUCER if reducer is None else reducer
        floor_only = reducer == "viewpoint.decision.v5"
        cuts = _Cuts(self.archive)
        trial, missing, stops = _trial_result(cuts, inputs[0], binding, floor_only=floor_only)
        overhead = None
        if inputs[1]:
            overhead, overhead_missing, overhead_stops = _trial_result(cuts, inputs[1], binding, floor_only=floor_only)
            missing.extend(f"overhead_{reason}" for reason in overhead_missing)
            stops.extend(overhead_stops)
        supervisor_stops, safety_issues = _supervisor_stops(cuts, params)
        supervised = {attempt for stop in supervisor_stops for attempt in stop["exposed_attempts"]}
        if any(stop["kind"] == "native_capture_stop" and stop["attempt_id"] not in supervised for stop in stops):
            safety_issues.append("native_stop_supervisor_unverified")
        stops.extend(supervisor_stops)
        missing.extend(safety_issues)
        if any(params[key] is None for key in ("owner", "review_horizon")):
            missing.append("decision_owner_or_review_horizon_unbound")
        if parent and parent["status"] != "COMPLETE":
            missing.append("custody_coverage_incomplete")
        economics, economic_missing = None, []
        if (question["path"] == "swarm" or params.get("economics_inventory_cut") or params["upstream_cuts"]
                or params["lifecycle_cuts"] or params["elapsed_window_cut"]):
            window, issue = _decision_witness(cuts, params, "elapsed_window", binding)
            economics, economic_missing = _economics(cuts, params, window, floor_only=floor_only,
                                                     binding=binding)
            if issue:
                economic_missing.append(issue)
            missing.extend(economic_missing)
        comparison = None
        budget_question = question["id"] == "Q-TORO-3"
        if not budget_question or params["comparison_cut"]:
            registration = inputs[0][0][0].digest if inputs[0] else None
            aa_registration = inputs[0][1][0].digest if len(inputs[0]) > 1 else None
            comparison, issue = _decision_witness(cuts, params, "comparison", binding, registration,
                                                  floor_only=floor_only, aa_registration=aa_registration)
            if comparison is None:
                missing.append(issue or "question_specific_comparison_unavailable")
            elif comparison["origin"] != "live":
                missing.append("question_specific_live_comparison_missing")
            elif not comparison["worthwhile"]:
                missing.append(comparison.get("gain_reason", "question_specific_gain_unproven"))
        budget_trial = overhead or trial
        physical = budget_trial["physical_overhead"] if budget_trial and (
            budget_trial["reference_profile"] == "off" and budget_trial["candidate_profile"] != "off"
        ) else None
        if overhead and overhead["offered_load"] != trial["offered_load"]:
            missing.append("overhead_workload_schedule_unmatched")
            physical = None
        budget = physical["budget_resolution"] if physical else None
        if physical and budget_trial["capture_budget_issues"]:
            missing.extend(budget_trial["capture_budget_issues"])
            if budget == "UNDER_TARGET":
                budget = None
        if not budget_question and budget is None:
            missing.append("applicable_capture_budget_unverified")
        if not budget_question and trial and trial["baseline_id"] == trial["candidate_id"]:
            missing.append("product_variant_comparison_missing")
        if not budget_question and trial and not trial["tail_supports_worthwhile_gain"]:
            missing.append("paired_tail_gain_unproven")
        disposition = "OPTIMISE"
        if stops:
            missing.append("owner_stop")
        elif budget_question and budget == "EXCEEDS_TARGET" and not safety_issues:
            disposition = "DISCARD"
        elif (not budget_question and budget == "UNDER_TARGET" and not safety_issues
              and "custody_coverage_incomplete" not in missing
              and "required_independent_oracle_missing_or_failed" not in missing
              and trial["product_rules_out_candidate"]):
            disposition = "DISCARD"
        elif budget == "UNDER_TARGET" and not missing and (
            budget_question or trial["tail_supports_worthwhile_gain"]
        ):
            disposition = "INTEGRATE"
        terminal = None
        if stops:
            terminal = _seal(
                TERMINAL_SCHEMA, question_id=question["id"], cell=params["cell"],
                version=params["version"], disposition="SAFETY_STOP", witnesses=stops,
                custody_value_id=parent["value_id"] if parent else None,
            )
        return {
            "reducer": reducer, "question": question, "parameters": params,
            "custody_value_id": parent["value_id"] if parent else None,
            "input_digests": parent["input_digests"] if parent else [],
            "coordinates": parent["coordinates"] if parent else [],
            "live_binding": binding if (
                any(item and item["grade"] == "MEASURED" for item in (trial, overhead))
                or comparison and comparison["origin"] == "live"
                or economics and economics["elapsed_window"] and economics["elapsed_window"]["origin"] == "live"
            ) else None,
            "coverage": {"custody": parent["coverage"] if parent else None,
                         "arms": trial["coverage"] if trial else None,
                         "economics": economics["coverage"] if economics else None},
            "numerator": trial["coverage"]["A"]["paired"] if trial else None,
            "denominator": trial["coverage"]["A"]["scheduled"] if trial else None,
            "missing": sorted(set(missing)), "status": "STOPPED" if stops else "REPLAYED",
            "terminal_id": terminal.digest if terminal else None,
            "terminal": terminal.record() if terminal else None,
            "result": {"disposition": disposition, "trial": trial,
                       "comparison": comparison, "overhead_trial": overhead, "economics": economics,
                       "applicable_budget_resolution": budget,
                       "economics_missing": economic_missing},
        }


class _Cuts:
    def __init__(self, archive):
        self.archive = archive
        self.cuts = {}

    def get(self, cut_id):
        if cut_id not in self.cuts:
            try:
                self.cuts[cut_id] = self.archive.read_cut(cut_id)
            except ArchiveError:
                self.cuts[cut_id] = None
        return self.cuts[cut_id]

    def read_cut(self, cut_id):
        cut = self.get(cut_id)
        if cut is None:
            raise ArchiveError("report_cut_unavailable")
        return cut


def _exact(value):
    return Fraction(pairs.exact_ns(value))


def _decision_witness(cuts, params, kind, binding, registration=None, *,
                      floor_only=False, aa_registration=None):
    cut_id = params["comparison_cut" if kind == "comparison" else "elapsed_window_cut"]
    if cut_id is None:
        return None, None
    issue = f"{kind}_witness_unverified"
    cut = cuts.get(cut_id)
    if not cut or len(cut["rows"]) != 1:
        return None, issue
    manifest = cut["manifest"]
    entry, = cut["rows"]
    row = entry["row"]
    if (manifest["status"] != "CLOSED" or manifest["native_schema"] != WITNESS_SCHEMA
            or params["witness_sources"].get(manifest["source"]) != manifest["producer"]
            or manifest["producer"] == params["owner"] or row.get("kind") != kind
            or any(row.get(key) != params[key] for key in ("question_id", "cell", "version", "campaign"))
            or not _row_exact(manifest, row)
            or row.get("origin") not in ("fixture", "live")
            or row["origin"] == "live" and (binding is None or row.get("owner_binding_sha256") != binding)):
        return None, issue
    evidence = {"origin": row["origin"], "coordinate": entry["coordinate"]}
    if kind == "elapsed_window":
        start, end = (row.get(key) for key in ("started_at_utc", "ended_at_utc"))
        if not _uint(start) or not _uint(end) or start >= end or params["campaign"] is None:
            return None, issue
        return {**evidence, "started_at_utc": start, "ended_at_utc": end}, None

    endpoint, unit, direction = (row.get(key) for key in ("endpoint", "unit", "direction"))
    baseline, candidate, low, high, minimum = (
        row.get(key) for key in ("baseline", "candidate", "effect_low", "effect_high", "min_worthwhile")
    )
    if floor_only:
        if (not all(map(_named, (endpoint, unit))) or direction not in ("lower", "higher")
                or registration is None and row["origin"] == "live"
                or row.get("registration_sha256") != registration or row.get("parity") is not True
                or row["origin"] == "live" and aa_registration is None
                or row.get("matched_aa_registration_sha256") != aa_registration
                or "matched_aa_registration_sha256" in row and aa_registration is None):
            return None, issue
        try:
            baseline, candidate, low, high, floor = map(
                _exact, (baseline, candidate, low, high, row.get("matched_aa_floor")),
            )
        except ValueError:
            return None, issue
        effect = candidate - baseline
        if floor < 0 or not low <= effect <= high:
            return None, issue
        bound = -high if direction == "lower" else low
        reason = ("benefit_clears_matched_aa_floor" if bound > floor
                  else "benefit_at_matched_aa_floor" if bound == floor
                  else "benefit_not_resolved_above_matched_aa_floor")
        return pairs._wire_exact({
            **evidence, "endpoint": endpoint, "unit": unit, "direction": direction,
            "baseline": baseline, "candidate": candidate, "effect": effect, "interval": [low, high],
            "matched_aa_floor": floor, "gain_reason": reason, "worthwhile": bound > floor,
        }), None
    if (not all(map(_named, (endpoint, unit))) or direction not in ("lower", "higher")
            or not all(map(_finite, (baseline, candidate, low, high, minimum))) or minimum <= 0
            or registration is None and row["origin"] == "live"
            or row.get("registration_sha256") != registration or row.get("parity") is not True):
        return None, issue
    effect = candidate - baseline
    if not _finite(effect) or not low <= effect <= high:
        return None, issue
    return {
        **evidence, "endpoint": endpoint, "unit": unit, "direction": direction,
        "baseline": baseline, "candidate": candidate, "effect": effect, "interval": [low, high],
        "min_worthwhile": minimum, "worthwhile": high <= -minimum if direction == "lower" else low >= minimum,
    }, None


def _row_exact(manifest, row):
    field = manifest["exact_field"]
    return (row.get("attribution_grade", "exact") == "exact"
            and row.get("attribution_reason") is None
            and row.get("coverage_status", "EXACT") == "EXACT"
            and (field is None or row.get(field) == "EXACT"))


def _supervisor_stops(cuts, params):
    journals, issues = defaultdict(list), []
    for cut_id in params["safety_cuts"]:
        cut = cuts.get(cut_id)
        if not cut or cut["manifest"]["native_schema"] != SAFETY_SCHEMA or (
            cut["manifest"]["source"] not in params["safety_sources"]
        ):
            issues.append("supervisor_source_unbound")
            continue
        manifest = cut["manifest"]
        if manifest["status"] != "CLOSED":
            issues.append("supervisor_cut_incomplete")
        journals[manifest["source"], manifest["generation"], manifest["producer"]].extend(cut["rows"])

    witnesses = []
    for entries in journals.values():
        by_seq, conflicts, stops = {}, set(), []
        for entry in entries:
            row = entry["row"]
            seq = row.get("seq")
            if not _uint(seq):
                issues.append("supervisor_sequence_invalid")
                continue
            if by_seq.setdefault(seq, entry)["row"] != row:
                conflicts.add(seq)
            if row.get("kind") not in ("stop", "stop_observed"):
                continue
            ticks = [row.get(key) for key in ("trigger_ns", "observed_ns", "admission_closed_ns")]
            if (not _named(row.get("reason")) or row["reason"] not in STOP_REASONS or "attempt_id" not in row
                    or row["attempt_id"] is not None or not all(map(_uint, ticks)) or ticks != sorted(ticks)):
                issues.append("supervisor_stop_record_invalid")
            else:
                stops.append(entry)
        if conflicts:
            issues.append("supervisor_sequence_conflict")
        by_kind = defaultdict(list)
        for seq, entry in sorted(by_seq.items()):
            row = entry["row"]
            if _named(row.get("kind")) and (seq not in conflicts or row.get("kind") == "reserved"):
                by_kind[row.get("kind")].append(row)
        seen = set()
        for entry in sorted(stops, key=lambda item: item["row"]["seq"]):
            row = entry["row"]
            domain = row.get("clock_domain")
            key = row["seq"], row["reason"], domain if _named(domain) else None
            if key not in seen:
                seen.add(key)
                witnesses.append(_supervisor_witness(entry, by_kind, not conflicts))
    return witnesses, issues


def _supervisor_witness(entry, rows, trusted_sequence):
    stop = entry["row"]
    seq, close, domain = stop["seq"], stop["admission_closed_ns"], stop.get("clock_domain")
    reservations = defaultdict(list)
    for row in rows["reserved"]:
        if _named(row.get("attempt_id")):
            reservations[row["attempt_id"]].append(row)
    drains = defaultdict(list)
    for row in rows["drained"]:
        if _named(row.get("attempt_id")):
            drains[row["attempt_id"]].append(row)
    terminal = defaultdict(list)
    for row in rows["terminal"]:
        if _named(row.get("attempt_id")):
            terminal[row["attempt_id"]].append(row)
    verified_drains, settled = {}, {}
    for attempt, matches in reservations.items():
        if not trusted_sequence or len(matches) != 1 or len(drains[attempt]) != 1:
            continue
        reservation = matches[0]
        drain = drains[attempt][0]
        if (drain["seq"] <= reservation["seq"] or not _uint(drain.get("observed_ns"))
                or not _uint(reservation.get("observed_ns")) or not _named(drain.get("clock_domain"))
                or (drain["clock_domain"] == reservation.get("clock_domain")
                    and drain["observed_ns"] < reservation["observed_ns"])
                or not _named(reservation.get("process_identity")) or not _uint(reservation.get("generation"))
                or any(drain.get(key) != reservation[key] for key in ("process_identity", "generation"))
                or not all(drain.get(key) is True for key in (
                    "process_retired", "leases_released", "resources_settled",
                ))):
            continue
        verified_drains[attempt] = drain
        if len(terminal[attempt]) != 1:
            continue
        end = terminal[attempt][0]
        if (end["seq"] > drain["seq"] and end.get("generation") == reservation["generation"]
                and _uint(reservation.get("reserved_bytes")) and end.get("released_bytes") == reservation["reserved_bytes"]
                and end.get("drain_ns") == drain["observed_ns"]
                and end.get("drain_clock_domain", end.get("clock_domain")) == drain["clock_domain"]
                and _uint(end.get("observed_ns")) and _named(end.get("clock_domain")) and (
                    end.get("clock_domain") != drain["clock_domain"] or end["observed_ns"] >= drain["observed_ns"]
                )):
            settled[attempt] = end
    exposed = {attempt for attempt in reservations if (
        attempt not in settled or settled[attempt]["seq"] > seq
        or settled[attempt].get("clock_domain") == domain and settled[attempt]["observed_ns"] > close
    )}
    drain_times = [
        max(0, drain["observed_ns"] - close) for attempt, drain in verified_drains.items()
        if attempt in exposed and domain is not None and drain["clock_domain"] == domain
    ]
    settlement_times = [
        max(0, end["observed_ns"] - close) for attempt, end in settled.items()
        if attempt in exposed and domain is not None and end.get("clock_domain") == domain
    ]
    missing = sorted(reservations.keys() - settled.keys())
    return {
        "kind": "supervisor_stop", "reason": stop["reason"], "coordinate": entry["coordinate"],
        "clock_domain": domain, "trigger_to_close_ns": close - stop["trigger_ns"],
        "stop_to_drain_ns": max(drain_times, default=None) if len(drain_times) == len(exposed) else None,
        "stop_to_settlement_ns": (
            max(settlement_times, default=None) if len(settlement_times) == len(exposed) else None
        ),
        "starts_after_stop": sum(
            row["seq"] > seq or (domain is not None and row.get("clock_domain") == domain
            and _uint(row.get("observed_ns")) and row["observed_ns"] > close)
            for row in rows["attempt_started"]
        ),
        "refusals": dict(Counter(
            row["reason"] if _named(row.get("reason")) else "unclassified" for row in rows["refused"]
        )),
        "forbidden_rejections": len(rows["evidence_rejected"]),
        "exposed_attempts": sorted(exposed), "unsettled_attempts": missing,
        "settlement": {
            attempt: {
                "drain_seq": verified_drains[attempt]["seq"] if attempt in verified_drains else None,
                "terminal_seq": settled[attempt]["seq"] if attempt in settled else None,
            } for attempt in sorted(exposed)
        },
        "terminal_coverage": {"reserved": len(reservations), "verified_terminal": len(settled),
                              "missing_attempts": missing},
    }


def _trial_rows(inputs):
    evidence = inputs[2].record(pairs.EVIDENCE)
    return ((kind, row) for kind in TRIAL_GROUPS for row in evidence[kind])


def _parent_cuts(params, inputs):
    cut_ids = set(params["upstream_cuts"] + params["lifecycle_cuts"] + params["safety_cuts"])
    cut_ids.update(params[key] for key in ("comparison_cut", "elapsed_window_cut", "economics_inventory_cut")
                   if params.get(key) is not None)
    for selection in (*inputs[0], *inputs[1]):
        cut_ids.update(pairs.capture_cut_ids(selection[2]))
        cut_ids.update(pairs.stat_cut_ids(selection[2]))
        cut_ids.update(row["source"]["cut_id"] for _, row in _trial_rows(selection))
    return cut_ids


def _unverified_coverage(arms, reason):
    if not arms:
        return arms
    return {
        arm: {**counts, "verified": 0, "paired": 0,
              "verified_share": 0.0 if counts["scheduled"] else None,
              "paired_share": 0.0 if counts["scheduled"] else None,
              "reasons": {**counts["reasons"], reason: counts["verified"]}}
        for arm, counts in arms.items()
    }


def _product_rules_out_candidate(summary, *, floor_only=False):
    noise = summary["noise_floor"]
    design = summary["design"]
    if (not summary["live_workflow_verified"] or noise is None
            or design["baseline_id"] == design["candidate_id"]):
        return False
    resolution = summary["resolution"]
    if floor_only:
        if resolution not in {"UNDER_TARGET", "EXCEEDS_TARGET", "TARGET_UNRESOLVED", "INSUFFICIENT_PRECISION"}:
            return False
        if resolution == "EXCEEDS_TARGET" and any(
            bounds is not None and bounds[0] >= design["max_overhead_pct"]
            for metric in pairs.BUDGET_METRICS
            for bounds in (summary["intervals"][metric]["interval"],)
        ):
            return True
        resolutions = (design.get("aa_resolution_ns"), noise["resolution_ns"])
        for stratum, control in noise["by_stratum"].items():
            local = summary["by_stratum"][stratum]["intervals"]["tail_delta_ns"]["interval"]
            noise_bound = pairs.matched_tail_floor(control, *resolutions)
            if local is not None and noise_bound is not None and pairs.exact_ns(local[0]) > noise_bound:
                return True
        return False
    if resolution == "EXCEEDS_TARGET":
        return True
    if resolution != "UNDER_TARGET":
        return False
    optimistic = summary["attrition_sensitivity"].get("optimistic", summary["intervals"])
    interval = optimistic["tail_delta_ns"]["interval"]
    bounds = noise["bounds"]["tail_delta_ns"]["interval"]
    noise_bound = max(map(abs, bounds))
    return interval is not None and interval[0] - noise_bound > -design["min_worthwhile_ns"]


def _trial_result(cuts, inputs, binding, *, floor_only=False):
    if not inputs:
        return None, ["paired_trial_missing"], []
    summary = pairs.summarize(
        *inputs[0], aa_trial=inputs[1] if len(inputs) > 1 else None,
        archive=cuts, verified_owner_binding_sha256=binding, floor_only=floor_only,
    ).record(pairs.SUMMARY)
    issues = summary["custody_issues"]
    stops = list(summary.get("custody_stops", ()))
    valid = not issues
    missing = list(summary["missing"])
    if not valid:
        missing.append("trial_source_coordinate_unverified")
        if floor_only and summary["design"]["mode"] == "decision":
            missing.append("comparable_independent_aa")
    if summary["resolution"] not in {"UNDER_TARGET", "EXCEEDS_TARGET"}:
        missing.append(summary["resolution"].lower())
    if any(arm["reasons"].get("missing_or_failed_oracle") for arm in summary["arms"].values()):
        missing.append("required_independent_oracle_missing_or_failed")
    point = summary["point"]
    interval = summary["intervals"]["tail_delta_ns"]["interval"]
    coverage = {
        arm: {field: stats[field] for field in (
            "scheduled", "offered", "started", "completed", "verified", "paired",
            "dispositions", "reasons", "completion_share", "verified_share", "paired_share",
        )}
        for arm, stats in summary["arms"].items()
    }
    if not valid:
        coverage = _unverified_coverage(coverage, "unverified_source_coordinate")
    design = summary["design"]
    grade = "TARGET" if summary["origin"] == "fixture" else (
        "MEASURED" if valid and binding is not None and design["owner_binding_sha256"] == binding else "CITED"
    )
    physical = summary["physical_overhead"] if valid else {
        "status": MISSING, "budget_resolution": None, "metrics": None,
    }
    return {
        "path": design["path"], "origin": summary["origin"], "grade": grade,
        "offered_load": summary["offered_load"],
        "reference_profile": design["reference_profile"], "candidate_profile": design["candidate_profile"],
        "baseline_id": design["baseline_id"], "candidate_id": design["candidate_id"],
        "endpoint": ("scheduled-offer to verified-effect block p95 latency" if floor_only
                     else "outer-witness paired p95 latency"), "unit": "ms", "direction": "lower",
        "baseline": _ms(point["baseline_p95_ns"]) if valid else None,
        "candidate": _ms(point["candidate_p95_ns"]) if valid else None,
        "paired_effect": _ms(point["tail_delta_ns"]) if valid else None,
        "interval": [_ms(bound) for bound in interval] if valid and interval else None,
        **({"gain_reason": summary["gain_reason"], "stat_authority": summary["stat_authority"],
            "assigned_ranks": [{"block_id": block["block_id"], "order": block["order"],
                                **block["assigned_ranks"]} for block in summary["blocks"]] if valid else None}
           if floor_only else {"minimum_worthwhile_ms": _ms(design["min_worthwhile_ns"])}),
        "budget_pct": design["max_overhead_pct"],
        "physical_overhead": physical,
        "capture_budget_issues": capture_budget_issues(summary) if physical["status"] == "MEASURED" else (),
        "point": point if valid else None,
        "intervals": summary["intervals"] if valid else None,
        "order_sensitivity": summary["order_sensitivity"] if valid else None,
        "by_stratum": summary["by_stratum"] if valid else None,
        "attrition_sensitivity": summary["attrition_sensitivity"] if valid else None,
        "tail_supports_worthwhile_gain": valid and not stops and summary["tail_supports_worthwhile_gain"],
        "product_rules_out_candidate": valid and not stops and _product_rules_out_candidate(summary, floor_only=floor_only),
        "witness_grade": "verified" if valid else "unverified",
        "live_workflow_verified": valid and not stops and summary["live_workflow_verified"],
        "custody_issues": sorted(issues),
        "noise_floor": summary["noise_floor"] if valid else None,
        "diagnostics": {arm: {key: stats[key] for key in ("capture", "diagnostics")}
                        for arm, stats in summary["arms"].items()} if valid else None,
        "resolution": "SAFETY_STOP" if stops else summary["resolution"] if valid else "UNVERIFIED_SOURCES",
        "coverage": coverage,
        "discordant_pairs": summary["discordant_pairs"],
        "time_to_failure_ns": {arm: stats["time_to_failure"] for arm, stats in summary["arms"].items()},
        "parity": valid and all(
            arm["scheduled"] > 0 and arm["paired"] == arm["scheduled"]
            for arm in coverage.values()
        ),
    }, missing, stops


def _lifecycle_events(cuts, params):
    events, issues = [], []
    for cut_id in params["lifecycle_cuts"]:
        cut = cuts.get(cut_id)
        if not cut:
            issues.append("lifecycle_cut_unavailable")
            continue
        manifest = cut["manifest"]
        version = params["lifecycle_bindings"].get(manifest["source"])
        if (manifest["status"] != "CLOSED" or manifest["native_schema"] != LIFECYCLE_SCHEMA
                or not _named(version)):
            issues.append("lifecycle_source_unbound_or_incomplete")
            continue
        for entry in cut["rows"]:
            row, coordinate = entry["row"], entry["coordinate"]
            kind = row.get("kind")
            valid_kind = isinstance(kind, str) and kind in KINDS
            if not valid_kind:
                issues.append({"reason": "malformed_lifecycle_kind", "coordinate": coordinate})
                kind = "tool_observed"
            fields = {key: row[key] for key in (
                "campaign_id", "work_id", "revision_id", *LIFECYCLE_FIELDS.get(kind, ()),
            ) if key in row}
            observed = row.get("effective_at_utc", row.get("observed_at_utc"))
            exact = valid_kind and _row_exact(manifest, row)
            if observed is not None and type(observed) is not int:
                issues.append({"reason": "malformed_lifecycle_timestamp", "coordinate": coordinate})
                observed, exact = None, False
            if not exact:
                issues.append({"reason": "lifecycle_attribution_inexact", "coordinate": coordinate})
            try:
                native_key = tuple(row[key] for key in manifest["key_fields"])
                events.append(make_event(
                    kind=kind, producer=manifest["producer"], producer_version=version,
                    native_schema=LIFECYCLE_SCHEMA, native_key=native_key[0] if len(native_key) == 1 else native_key,
                    native_row=row, attribution_grade="exact" if exact else "partial",
                    attribution_reason=None if exact else "producer_attribution_inexact",
                    closed=True, ingested_at_utc=params["ingested_at_utc"], observed_at_utc=observed,
                    source_digest=coordinate["digest"], source_line=coordinate["line"],
                    source_byte_range=coordinate["source_byte_range"],
                    fields=fields, field_origins={
                        key: ({"grade": "missing", "reason": "producer_value_missing"} if value is None
                              else {"grade": "observed"}) for key, value in fields.items()
                    },
                ))
            except (KeyError, TypeError, ValueError):
                issues.append({"reason": "malformed_lifecycle_row", "coordinate": coordinate})
    return events, issues


def _economics_inventory(cuts, params, window, binding):
    digest = params.get("economics_inventory_cut")
    if digest is None:
        return None, None
    issue = "economics_inventory_witness_unverified"
    cut = cuts.get(digest)
    if window is None or not cut or len(cut["rows"]) != 1:
        return None, issue
    manifest = cut["manifest"]
    row = cut["rows"][0]["row"]
    if (manifest["status"] != "CLOSED" or manifest["native_schema"] != WITNESS_SCHEMA
            or params["witness_sources"].get(manifest["source"]) != manifest["producer"]
            or manifest["producer"] == params["owner"] or row.get("kind") != "economics_inventory"
            or not _row_exact(manifest, row)
            or any(row.get(key) != params[key] for key in ("question_id", "cell", "version", "campaign"))
            or any(row.get(key) != window[key] for key in ("origin", "started_at_utc", "ended_at_utc"))
            or window["origin"] == "live" and (binding is None or row.get("owner_binding_sha256") != binding)):
        return None, issue
    return row, None


def _economics(cuts, params, window, *, floor_only=False, binding=None):
    bindings = {source: adapters.SourceBinding(**body)
                for source, body in params["upstream_bindings"].items()}
    ingestion = adapters.read_upstream(
        cuts, params["upstream_cuts"], bindings=bindings, ingested_at_utc=params["ingested_at_utc"],
    )
    events, issues = _lifecycle_events(cuts, params)
    ledger, scoped_ids = EventLedger(), set()
    for event in (*ingestion.events, *events):
        ledger.add(event)
        if event.as_dict().get("campaign_id") == params["campaign"]:
            scoped_ids.add(event.event_id)
    selected = tuple(event for event in ledger.exact_events() if event.event_id in scoped_ids)
    partial = scoped_ids.intersection(event.event_id for event in ledger.partial_events())
    conflicts = scoped_ids.intersection(ledger.conflicts())
    attempt_ids = scoped_ids.intersection(ingestion.attempt_event_ids)
    authorized = frozenset(tuple(pair) for pair in params["authorized_accepters"])
    reduced = adapters.summarize(
        adapters.Ingestion(selected, ingestion.issues, frozenset(attempt_ids)),
        authorized_accepters=authorized,
    )
    coverage = {key: reduced[key] for key in (
        "attempts", "observed_attempt_identities", "priced_attempts", "missing_price_attempts",
        "cache_covered_attempts", "inexact_identities",
    )}
    coverage["cut_issues"] = reduced["cut_issues"]
    coverage["conflicting_identities"] = sorted(conflicts)
    coverage["inexact_identities"] = len(partial - conflicts)
    coverage["lifecycle_issues"] = issues
    if not attempt_ids:
        for key in ("attempts", "observed_attempt_identities", "priced_attempts",
                    "missing_price_attempts", "cache_covered_attempts"):
            coverage[key] = None
    # A priced attempt can be known while the cell's total remains incomplete.
    cost = reduced["total_cost_micro_usd"]
    accepted = reduced["accepted_work"] if params["lifecycle_cuts"] and not issues else None
    used = reduced["used_work"] if accepted is not None else None
    if conflicts or ingestion.issues:
        accepted = used = None
    wave_acceptances = reduced["accepted_waves"] if accepted is not None else None
    rows = [(event, event.as_dict()) for event in selected]
    attempt_rows = [row for event, row in rows if event.event_id in attempt_ids
                    and row["kind"] == "attempt_finished"]
    latencies = [row["host_elapsed_ms"] for row in attempt_rows
                 if _finite(row.get("host_elapsed_ms")) and row["host_elapsed_ms"] >= 0
                 and not row.get("censored")]
    turns = [row for _, row in rows if row["kind"] == "turn_observed"]
    opus_turns = sum(
        bool(re.search(r"(?:^|[-_.:/])opus(?:$|[-_.:/])", row["model"], re.IGNORECASE))
        for row in turns if _named(row.get("model"))
    ) if turns and all(_named(row.get("model")) for row in turns) else None
    reviews = Counter(row["reason"] for _, row in rows if row["kind"] == "reviewed" and _named(row.get("reason")))
    revisions = sum(row["kind"] == "revision_requested" for _, row in rows)
    missing = []
    rate = window_accepted = window_used = None
    if window is None:
        missing.append("independent_accepted_work_window_missing")
    elif accepted is not None:
        accepts = [
            (event, row) for event, row in rows if row["kind"] == "accepted"
            and (row.get("campaign_id"), row.get("accepter") or row.get("actor")) in authorized
            and (row.get("acceptance_scope") or row.get("scope")) in {"work", "revision"}
        ]
        if any(not _uint(row["observed_at_utc"]) for _, row in accepts):
            missing.append("accepted_work_window_membership_unverified")
        else:
            start, end = window["started_at_utc"], window["ended_at_utc"]
            within = tuple(event for event, row in accepts if start <= row["observed_at_utc"] < end)
            downstream = tuple(event for event, row in rows if row["kind"] == "used_downstream")
            window_work = adapters.summarize(
                adapters.Ingestion(within, ()), lifecycle_events=downstream, authorized_accepters=authorized,
            )
            window_accepted, window_used = window_work["accepted_work"], window_work["used_work"]
            rate = _ratio(window_accepted * 3_600_000, end - start)
    if ingestion.issues or issues:
        missing.append("economic_evidence_incomplete")
    if conflicts:
        missing.append("economic_identity_conflict")
    if cost is None and not floor_only:
        missing.append("complete_comparable_cost_missing")
    comparable_cost, cost_accepted, cost_used = cost, accepted, used
    ratio_cost = comparable_cost
    window_record = {}
    if floor_only:
        comparable_cost, ratio_cost = None, None
        cost_accepted, cost_used = window_accepted, window_used
        pack_review = None
        inventory, inventory_issue = _economics_inventory(cuts, params, window, binding)
        if inventory_issue:
            missing.append(inventory_issue)
        if window is not None:
            billed_conflicts = conflicts & attempt_ids
            conflicted_attempts = [(event, event.as_dict()) for identity in sorted(billed_conflicts)
                                   for event in ledger.evidence(identity)]
            billed, pack_review, inventory_issues = economics_window(
                [*rows, *conflicted_attempts], attempt_ids, window, inventory,
            )
            if billed_conflicts:
                billed.difference_update(billed_conflicts)
                missing.append("billed_attempt_identity_conflict")
            missing.extend(issue for issue in inventory_issues
                           if not (inventory_issue and issue == "sealed_billing_inventory_missing"))
            if window_accepted is not None:
                try:
                    verify_accepted_work_roster(
                        (event.as_dict()["work_id"] for event in within),
                        inventory.get("offered_work_ids") if inventory else None,
                    )
                except (KeyError, ValueError) as exc:
                    missing.append("accepted_work_identity_unverified" if isinstance(exc, KeyError) else str(exc))
                    cost_accepted = cost_used = window_accepted = window_used = rate = None
            partial_only = partial - {event.event_id for event in selected}
            if (not any(issue.startswith(("billed_", "sealed_billing_", "invalid_billed_"))
                        for issue in inventory_issues)
                    and not ((conflicts | partial_only) & attempt_ids or ingestion.issues or issues)):
                window_cost = adapters.summarize(adapters.Ingestion(
                    tuple(event for event, _ in rows if event.event_id in billed), (), frozenset(billed),
                ))
                comparable_cost = window_cost["total_cost_micro_usd"]
                if comparable_cost is not None:
                    ratio_cost = comparable_cost + Fraction(window_cost["total_cost_rem_pico"], 1_000_000)
            coverage["billed_attempts_in_window"] = len(billed)
            start, end = window["started_at_utc"], window["ended_at_utc"]
            coverage["observed_billed_attempts_outside_window"] = sum(
                row.get("coverage_status") in (None, "EXACT")
                and _uint(row.get("observed_at_utc")) and not start <= row["observed_at_utc"] < end
                for row in attempt_rows
            )
        if comparable_cost is None:
            missing.append("complete_comparable_window_cost_missing")
        if window_accepted == 0:
            missing.append("zero_independently_accepted_work_in_window")
        window_record["pack_claim_review"] = pack_review
        if ratio_cost is not None:
            comparable_cost = pairs._wire_exact(ratio_cost)
    if cost_accepted is None:
        missing.append("accepted_work_coverage_missing")
    if cost_accepted is None or cost_used is None or cost_used < cost_accepted:
        missing.append("downstream_consumption_coverage_missing")
    cost_ratio = _ratio(ratio_cost, cost_accepted)
    used_ratio = _ratio(ratio_cost, cost_used)
    if floor_only:
        cost_ratio, used_ratio = pairs._wire_exact(cost_ratio), pairs._wire_exact(used_ratio)
    versions = {binding.producer_version for binding in bindings.values()} | set(params["lifecycle_bindings"].values())
    grade = "TARGET" if versions == {"fixture"} or window and window["origin"] == "fixture" else (
        "MEASURED" if window and window["origin"] == "live" and not ingestion.issues and not issues else "CITED"
    )
    return {
        "grade": grade, "elapsed_window": window,
        "accepted_work": accepted, "used_work": used, "accepted_work_per_hour": rate,
        "accepted_work_in_window": window_accepted, "used_work_in_window": window_used,
        "accepted_waves": wave_acceptances, "lead_turns": reduced["lead_turns"] if turns else None,
        "opus_turns": opus_turns, "opus_turns_per_accepted_wave": _ratio(opus_turns, wave_acceptances),
        "opus_turns_per_accepted_work": _ratio(opus_turns, accepted),
        "review_fidelity_dispositions": dict(reviews) if reviews else None,
        "revision_requests": revisions if params["lifecycle_cuts"] and not issues else None,
        "relaunches": (
            sum(row.get("relaunch_of") is not None for row in attempt_rows)
            if attempt_rows and any("relaunch_of" in row for row in attempt_rows) else None
        ),
        "attempt_latency_ms": {"median": median(latencies), "covered": len(latencies)} if latencies else None,
        "known_cost_micro_usd_by_meaning": reduced["known_cost_micro_usd_by_meaning"],
        "known_cost_rem_pico_by_meaning": reduced["known_cost_rem_pico_by_meaning"],
        "total_comparable_cost_micro_usd": comparable_cost,
        "cost_per_accepted_micro_usd": cost_ratio,
        "cost_per_used_micro_usd": used_ratio, "cache_share": reduced["cache_share"],
        "coverage": coverage, **window_record,
    }, missing


def _present(value_id, record, rows):
    report = {"value_id": value_id, **record}
    if not rows:
        report.pop("coordinates")
    return report


def render(report):
    """Render a compact Markdown decision row. JSON output carries full provenance."""
    def cell(value):
        if value is None:
            return MISSING
        return str(value).replace("|", r"\|").replace("\n", " ")

    def metric(value, grade):
        if value is None:
            return MISSING
        if isinstance(value, dict):
            value = float(pairs.exact_ns(value))
        return f"{value if type(value) is int else format(value, '.6g')} [{grade}]"

    question, scope = report["question"], report["parameters"]
    result = report["result"]
    trial = result["trial"] if result else None
    economics = result["economics"] if result else None
    grade = trial["grade"] if trial else "CITED"
    estimates = f"{question['metric']} ({MISSING})"
    parity = budget = MISSING
    if trial:
        interval = trial["interval"]
        estimates = (
            f"{trial['reference_profile']} → {trial['candidate_profile']}, "
            f"{trial['endpoint']} ({trial['unit']}, {trial['direction']}, {trial['origin']}), "
            f"{metric(trial['baseline'], grade)} → {metric(trial['candidate'], grade)}, "
            f"Δ {metric(trial['paired_effect'], grade)}, CI "
            f"{', '.join(metric(bound, grade) for bound in interval) if interval else MISSING}"
        )
        parity = "verified across all scheduled pairs" if trial["parity"] else "incomplete"
        budget_trial = result["overhead_trial"] or trial
        budget = f"<{budget_trial['budget_pct']:g}% [TARGET], {result['applicable_budget_resolution'] or MISSING}"
        if trial["point"]:
            estimates += (
                f", paired median ns {metric(trial['point']['paired_median_ns'], grade)}"
                f", full wall Δ% {metric(trial['point']['full_wall_pct'], grade)}"
                f", full goodput loss % {metric(trial['point']['full_goodput_loss_pct'], grade)}"
                f", AB/BA tail Δ ns "
                f"{' / '.join(metric(trial['order_sensitivity'][order]['tail_delta_ns'], grade) for order in ('AB', 'BA'))}"
            )
    comparison = result.get("comparison") if result else None
    if comparison:
        comparison_grade = "MEASURED" if comparison["origin"] == "live" else "TARGET"
        estimates += (
            f"; {comparison['endpoint']} ({comparison['unit']}, {comparison['direction']}), "
            f"{metric(comparison['baseline'], comparison_grade)} → {metric(comparison['candidate'], comparison_grade)}, "
            f"Δ {metric(comparison['effect'], comparison_grade)}, CI "
            f"{' / '.join(metric(bound, comparison_grade) for bound in comparison['interval'])}"
        )
    arms = report["coverage"]["arms"] or {}
    coverage = []
    for arm, counts in arms.items():
        reasons = ", ".join(f"{key} {metric(count, grade)}" for key, count in counts["reasons"].items())
        coverage.append(
            f"{arm} verified {metric(counts['verified'], grade)}/{metric(counts['scheduled'], grade)}, "
            f"paired {metric(counts['paired'], grade)}" + (f" ({reasons})" if reasons else "")
        )
    policy = result["disposition"] if result else "OPTIMISE"
    if report["status"] == "AUSENTE":
        policy += f" / {MISSING}"
    if report["terminal_id"]:
        policy += f" / SAFETY_STOP {report['terminal_id']}"
    cost = MISSING
    if economics:
        econ = economics["coverage"]
        economic_grade = economics["grade"]

        def ratio(key):
            return metric(economics[key], economic_grade) if economics[key] is not None else f"undefined ({MISSING})"

        cost_labels = {"metered_spend_usd": "actual ", "list_price_value_usd": "estimated "}
        prices = ", ".join(
            f"{cost_labels.get(meaning, '')}{meaning} {metric(amount, economic_grade)} µUSD"
            f" + {metric(economics['known_cost_rem_pico_by_meaning'][meaning], economic_grade)} pico-USD"
            for meaning, amount in sorted(economics["known_cost_micro_usd_by_meaning"].items())
        )
        reviews = ", ".join(f"{key} {metric(count, economic_grade)}"
                            for key, count in economics["review_fidelity_dispositions"].items()) \
            if economics["review_fidelity_dispositions"] else MISSING
        latency = economics["attempt_latency_ms"]
        cost = (
            f"accepted {metric(economics['accepted_work'], economic_grade)}, "
            f"accepted waves {metric(economics['accepted_waves'], economic_grade)}, "
            f"used {metric(economics['used_work'], economic_grade)}, "
            f"accepted/hour {ratio('accepted_work_per_hour')}, "
            f"priced {metric(econ['priced_attempts'], economic_grade)}/"
            f"{metric(econ['observed_attempt_identities'], economic_grade)}, {prices or MISSING}, "
            f"µUSD/accepted {ratio('cost_per_accepted_micro_usd')}, "
            f"µUSD/used {ratio('cost_per_used_micro_usd')}, cache share {ratio('cache_share')}, "
            f"Opus turns/wave {ratio('opus_turns_per_accepted_wave')}, "
            f"Opus turns/work {ratio('opus_turns_per_accepted_work')}, "
            f"review fidelity {reviews}, "
            f"revisions {metric(economics['revision_requests'], economic_grade)}, "
            f"relaunches {metric(economics['relaunches'], economic_grade)}, "
            f"median host latency ms {metric(latency['median'] if latency else None, economic_grade)}"
        )
    missing = sorted(set(report["missing"]) | set(result["economics_missing"] if result else ()))
    headings = ("Question / cell / version", "Decision and alternatives", "Endpoint and effect",
                "Coverage", "Parity / budget", "Economics", "Missing / next evidence",
                "Disposition / owner / review", "Value ID")
    values = (
        f"{question['id']} / {scope['cell']} / {scope['version']}",
        f"{question['decision']} {' / '.join(question['options'])}",
        estimates, " / ".join(coverage) or MISSING, f"{parity} / {budget}", cost,
        f"{', '.join(missing)}. {question['gap']}" if missing else "complete",
        f"{policy} / {scope['owner'] or MISSING} / {scope['review_horizon'] or MISSING}"
        + (f" / {scope['operator_rationale']}" if scope.get("operator_rationale") else ""),
        report["value_id"],
    )
    return "\n".join((f"| {' | '.join(headings)} |", f"| {' | '.join(['---'] * len(headings))} |",
                      f"| {' | '.join(map(cell, values))} |"))


def _read_publication(stream, binding):
    data = stream.read(MAX_PUBLICATION_BYTES + 1)
    if isinstance(data, str):
        data = data.encode("utf-8")
    if len(data) > MAX_PUBLICATION_BYTES:
        raise ValueError("publication input exceeds byte limit")

    def unique_object(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate publication key")
            result[key] = value
        return result

    def invalid_number(_value):
        raise ValueError("non-finite publication number")

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            invalid_number(value)
        return number

    parameters = json.loads(data, object_pairs_hook=unique_object,
                            parse_constant=invalid_number, parse_float=finite_float)
    if not isinstance(parameters, dict):
        raise ValueError("publication must be a JSON object")
    declared = parameters.get("verified_owner_binding_sha256")
    if binding is not None:
        if declared is not None and declared != binding:
            raise ValueError("publication owner binding conflicts with CLI binding")
        parameters["verified_owner_binding_sha256"] = binding
    return parameters


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True)
    parser.add_argument("--reports", required=True)
    parser.add_argument("--trials", required=True)
    parser.add_argument("--max-cut-bytes", type=int, required=True)
    parser.add_argument("--disk-reserve-bytes", type=int, required=True)
    parser.add_argument("--verified-owner-binding")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("publish", help="read trusted publication parameters as JSON on stdin")
    republish = commands.add_parser("republish-v3", help="recompute an approved v3 receipt from retained custody")
    republish.add_argument("value_id")
    for name in ("value", "replay"):
        command = commands.add_parser(name)
        command.add_argument("value_id")
        command.add_argument("--rows", action="store_true")
        command.add_argument("--json", action="store_true")
    row = commands.add_parser("row")
    row.add_argument("--digest", required=True)
    row.add_argument("--line", required=True, type=int)
    commands.add_parser("verify")
    commands.add_parser("reindex")
    args = parser.parse_args(argv)
    archive = Archive(args.archive, {}, max_cut_bytes=args.max_cut_bytes, disk_reserve_bytes=args.disk_reserve_bytes)
    reports = DecisionReports(archive, args.reports, args.trials)
    try:
        if args.command == "publish":
            stream = getattr(sys.stdin, "buffer", sys.stdin)
            output = reports.publish(**_read_publication(stream, args.verified_owner_binding))
        elif args.command == "republish-v3":
            output = reports.republish_v3(args.value_id, verified_owner_binding_sha256=args.verified_owner_binding)
        elif args.command in {"value", "replay"}:
            output = reports.replay(
                args.value_id, rows=args.rows, verified_owner_binding_sha256=args.verified_owner_binding,
            )
            if not (args.json or args.rows):
                print(render(output))
                return 0
        elif args.command == "row":
            output = archive.row(args.digest, args.line)
        elif args.command == "verify":
            output = reports.verify(verified_owner_binding_sha256=args.verified_owner_binding)
        else:
            output = archive.reindex()
    except (ValueError, OSError, KeyError, TypeError, RecursionError):
        parser.exit(2, "decision evidence unavailable or invalid\n")
    print(json.dumps(output, sort_keys=True, ensure_ascii=False, allow_nan=False))
    if (args.command == "verify" and output["status"] != "COMPLETE" or
            args.command == "republish-v3" and output["status"] == "AUSENTE"):
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
