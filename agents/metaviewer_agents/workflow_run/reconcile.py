"""Effect-key reconciliation and single-use approval consumption.

Two service obligations live here, both stated by the pack and neither of them
observable from a single record:

* **An effect key is applied at most once.** The dispatch claim under
  ``(run_id, node_id, activation)`` is durable before any handoff, a lost reply
  is reconciled under the original ``step_key`` against authoritative evidence,
  and a redispatch is allowed only when that evidence proves the attempt never
  entered the sender. Inconclusive evidence sets ``reconciliation_required`` and
  withholds downstream delivery; it never redispatches. A failed receipt, a
  missing acknowledgement and a lost reply all leave the key fenced: only a
  persisted determination reopens it, and the determination carries the
  authoritative bytes it rests on.
* **An approval is consumed once.** The token moves ``pending -> authorized ->
  consumed`` exactly once, the digest is recomputed from the resolved edit before
  the token is consumed, and the consumed token is persisted *with* the edit
  claim it wins in one record, so recovery cannot find one without the other.
  "Resolved" is the checkpoint's qualified receipt read by the service's
  verifier: the reservation, slot, generation, checkpoint, fixture and text
  digest all have to be the ones the operator approved.

Every read here goes through one detached snapshot of the journal, and every
answer it returns is the caller's own copy: a plan or a preimage a caller changes
cannot reach the state the next decision is made from.

The decisions below are pure reads except where they say otherwise: ``consume``,
``determine`` and ``acknowledge`` append the record they describe, because each
is one atomic act with its own evidence. Nothing is inferred from a path's
presence.
"""

from __future__ import annotations

from .canonical import canonical_digest, detached, effect_sha256, is_digest, is_id
from .errors import Refusal
from .projection import failure_is_settled, project_state, unbound_keys
from .records import ENTERED, EXECUTOR_EVIDENCE, NEVER_ENTERED

__all__ = [
    "DELIVER",
    "IDLE",
    "RECONCILE",
    "REDISPATCH",
    "SETTLED",
    "Reconciler",
]

# The five answers `Reconciler.plan` returns.
DELIVER = "deliver"
RECONCILE = "reconcile"
REDISPATCH = "redispatch"
SETTLED = "settled"
IDLE = "idle"

IN_FLIGHT = ("waiting", "running", "approval")
DEFINITIVE = ("failed", "skipped", "stopped")


class Reconciler:
    """Read the durable state of one run and decide what may happen next."""

    def __init__(self, journal):
        self.journal = journal

    # -- effect keys ---------------------------------------------------

    def claim(self, node_id, activation, attempt_id):
        """Claim the effect key of one activation, before any handoff."""
        return self.journal.append_claim(node_id, activation, attempt_id)

    def plan(self, step_key, *, observed=None):
        """Decide what one activation may do next, from durable state only.

        ``observed`` is the authoritative evidence about the recorded attempt:
        ``True`` when the effect is known to have happened, ``False`` when it is
        known never to have entered the sender, ``None`` when the evidence is
        inconclusive.

        The decision is made for the *current* claim and from one snapshot of the
        journal, because a plan that mixed the newest commit of a replaced
        attempt with the claim that replaced it would name an attempt nothing is
        outstanding for. A replayed ``running`` receipt is reconciled as soon as
        later evidence exists: only ``None`` - no evidence yet - leaves it in
        flight, which is what a lost reply looks like from the journal.

        A decision never rests on an absent record: a committed answer is
        delivered only while a destination is still outstanding, an
        inconclusive attempt is reconciled, and a key whose attempt is fenced is
        reopened only by a determination already persisted under that attempt.
        A failed receipt is settled only when the record proves its attempt
        entered the sender - the predicate the fold publishes - so this plan
        cannot stop a key the ``Run`` off the same durable state reports as
        ``reconciliation_required``.
        ``requires`` names the next record or the evidence the service must
        resolve. When retained evidence proves entry, the caller can persist
        that decision with ``qualify_entry``; an inconclusive attempt stays fenced
        until an authoritative determination or another receipt settles it.
        An unbound approval holds its key until the service records the binding.
        """
        if not is_digest(step_key):
            raise Refusal("FORBIDDEN", "an effect key is a Digest")
        # A decoder reading retained evidence must see the same claim the
        # snapshot selected, even when another caller is ready to append.
        with self.journal.mutex:
            return self._plan(step_key, observed)

    def _plan(self, step_key, observed):
        state = self.journal.snapshot()
        fenced = unbound_keys(state.unbound,
                              [entry["commit"]["receipt"] for entry in state.observations])
        if step_key in fenced:
            # The same hold the journal applies when it refuses the claim: this
            # history records no activation the approval was granted for, so the
            # key is neither settled nor dispatchable, and no later attempt may be
            # planned under it until the binding or a verified completion lands.
            claims = state.claims.get(step_key, [])
            return {"decision": RECONCILE, "durable": False, "answer": None,
                    "attempt_id": claims[-1]["attempt_id"] if claims else None,
                    "seq": claims[-1]["seq"] if claims else None,
                    "requires": "binding"}
        claims = state.claims.get(step_key, [])
        if not claims and not state.commits_by_key.get(step_key):
            return {"decision": IDLE, "durable": True, "answer": None, "seq": None}
        claim = claims[-1] if claims else None
        if claim is not None:
            determined = state.determinations.get((step_key, claim["attempt_id"]))
            if determined is not None:
                status = project_state(state)["state"]
                if status in ("failed", "done", "stopped"):
                    return {"decision": SETTLED, "durable": True, "answer": None,
                            "status": status, "seq": determined["seq"], "requires": None}
                # The current attempt is the one determined never to have
                # entered: its key is free and a fresh attempt may be claimed.
                return {"decision": REDISPATCH, "durable": True, "answer": None,
                        "attempt_id": claim["attempt_id"], "seq": determined["seq"]}
            entry = state.by_attempt.get((step_key, claim["attempt_id"]))
        else:
            entry = state.latest.get(step_key)
        if entry is None:
            return self._reconcile(claim, "determination" if observed is False else None)
        receipt = entry["commit"]["receipt"]
        if receipt["status"] == "reconciliation_required":
            return self._reconcile({"attempt_id": claim["attempt_id"] if claim else None,
                                    "seq": entry["seq"]},
                                   self._requires(receipt, state, observed))
        if receipt["status"] == "running":
            if observed is None:
                return {"decision": IDLE, "durable": True, "answer": None, "seq": entry["seq"],
                        "status": receipt["status"]}
            # A running attempt with authoritative evidence about it is not
            # idle: the evidence decides whether it entered, and that decision
            # has to be recorded before anything else happens under this key.
            return self._reconcile({"attempt_id": receipt["attempt_id"],
                                    "seq": entry["seq"]},
                                   self._requires(receipt, state, observed))
        if receipt["status"] in IN_FLIGHT:
            return {"decision": IDLE, "durable": True, "answer": None, "seq": entry["seq"],
                    "status": receipt["status"]}
        if receipt["status"] in DEFINITIVE:
            if receipt["status"] == "failed" and not failure_is_settled(
                    receipt, state.entry_verdicts):
                # The fold's own answer for this receipt: an attempt that may
                # still be shown never to have entered keeps its key owed, so
                # nothing is settled here until the determination is durable. A
                # plan that answered `settled` would stop a caller while the
                # `Run` off the same durable state says reconciliation is due.
                return {"decision": RECONCILE, "durable": False, "answer": None,
                        "attempt_id": receipt["attempt_id"], "seq": entry["seq"],
                        "status": receipt["status"],
                        "requires": self._requires(receipt, state, observed)}
            return {"decision": SETTLED, "durable": True, "answer": None,
                    "status": receipt["status"], "seq": entry["seq"],
                    "requires": None}
        outstanding = [item for item in entry["commit"]["deliveries"]
                       if self._acknowledged(state, step_key, item) is None]
        if receipt["delivery"] == "pending" and outstanding:
            return {"decision": DELIVER, "durable": True, "answer": receipt["answer"],
                    "destinations": outstanding, "seq": entry["seq"]}
        return {"decision": SETTLED, "durable": True, "answer": receipt["answer"],
                "status": receipt["status"], "seq": entry["seq"]}

    def _requires(self, receipt, state, observed):
        key = (receipt["step_key"], receipt["attempt_id"])
        try:
            reading = self.journal.entry_reading(*key)
        except Refusal:
            return "entry_verifier"
        if reading == ENTERED:
            stored = state.entry_verdicts.get(key)
            if stored == ENTERED:
                return "receipt"
            if stored == NEVER_ENTERED:
                return "entry_conflict"
            return "entry_qualification"
        if (key in state.legacy_entries and self.journal.verifier is None
                and any(item["kind"] in EXECUTOR_EVIDENCE for item in receipt["evidence"])):
            return "entry_verifier"
        return "determination" if observed is False else None

    def _reconcile(self, claim, requires):
        return {"decision": RECONCILE, "durable": False, "answer": None,
                "attempt_id": claim["attempt_id"], "seq": claim["seq"],
                "requires": requires}

    def _acknowledged(self, state, producer_step_key, destination):
        key = (producer_step_key, canonical_digest(destination))
        return state.acknowledgements.get(key)

    def unresolved(self):
        """The step keys whose recorded attempt has no committed outcome."""
        return sorted(self.journal.snapshot().unresolved)

    def reconciliation_receipt(self, receipt):
        """The receipt a withheld reconciliation persists for one activation.

        The attempt is kept (a lost reply is reconciled against the attempt that
        produced it), the delivery is withheld, and the status is the one the
        contract names: no downstream work is exposed until evidence resolves it.
        A resolved reconciliation commits ``done`` for the same attempt and
        resumes its delivery; a stop fence's withholding never resumes.
        """
        pending = dict(receipt)
        pending["status"] = "reconciliation_required"
        pending["delivery"] = "withheld"
        if pending.get("attempt_id") is None:
            raise Refusal("FORBIDDEN",
                          "a reconciliation_required receipt names the attempt it reconciles")
        if pending.get("answer") is not None:
            raise Refusal("FORBIDDEN",
                          "an inconclusive attempt has no verified answer to withhold")
        return pending

    # -- evidence ------------------------------------------------------

    def determine(self, step_key, evidence):
        """Persist that the recorded attempt never entered the sender.

        The evidence is the executor's own admission record or the preserved
        native refusal; it is decoded and digested by the journal, and it is the
        only record that reopens a fenced effect key.
        """
        claims = self.journal.snapshot().claims.get(step_key, [])
        if not claims:
            raise Refusal("FORBIDDEN",
                          "no attempt of %s was recorded, so none can be determined" % step_key)
        claim = claims[-1]
        return self.journal.append_determination(step_key, claim["node_id"],
                                                 claim["activation"], claim["attempt_id"],
                                                 evidence)

    def qualify_entry(self, step_key, evidence_sha256):
        """Publish proof of entry for the current attempt's retained evidence."""
        if not is_digest(step_key):
            raise Refusal("FORBIDDEN", "an effect key is a Digest")
        with self.journal.mutex:
            claims = self.journal.claims.get(step_key, [])
            if not claims:
                raise Refusal("FORBIDDEN", "entry qualification requires a current attempt")
            claim = claims[-1]
            return self.journal.append_entry_qualification(
                step_key, claim["node_id"], claim["activation"], claim["attempt_id"],
                evidence_sha256)

    def acknowledge(self, producer_step_key, destination, activation, evidence):
        """Acknowledge one committed destination with its durable insertion."""
        entries = self.journal.snapshot().commits_by_key.get(producer_step_key, [])
        if not entries:
            raise Refusal("FORBIDDEN",
                          "the acknowledged destination belongs to a producer with no commit")
        attempt = entries[-1]["commit"]["receipt"]["attempt_id"]
        return self.journal.append_acknowledgement(producer_step_key, attempt, destination,
                                                   activation, evidence)

    # -- approvals -----------------------------------------------------

    def decide(self, approval_id, action):
        """Move a pending token to ``authorized`` or ``denied``.

        The decision is authenticated by the caller's boundary; what is enforced
        here is that the token exists, is pending, and that its recorded preimage
        still hashes to the digest the operator was shown.
        """
        token = self._token(approval_id)
        if action not in ("approve", "deny"):
            raise Refusal("FORBIDDEN", "%r is not a decision" % (action,))
        expected = {"approve": "authorized", "deny": "denied"}[action]
        if token["state"] != "pending":
            raise Refusal("FORBIDDEN",
                          "approval %s is %s, so a second decision under a fresh request is refused"
                          % (approval_id, token["state"]))
        self._verify_digest(token)
        return self._next(token, expected)

    def withdraw(self, approval_id):
        """Stop withdraws a pending or authorized token, and nothing else."""
        token = self._token(approval_id)
        if token["state"] not in ("pending", "authorized"):
            raise Refusal("FORBIDDEN", "approval %s is %s and cannot be withdrawn"
                          % (approval_id, token["state"]))
        return self._next(token, "withdrawn")

    def consume(self, approval_id, node_id, activation, attempt_id):
        """Consume the authorization and claim the edit, in one durable record.

        The digest is recomputed from the recorded preimage rather than trusted
        from the request, the claim must name the approved edit activation, and
        the token must still be ``authorized``: a consumed token admits no second
        transition at all. The claim and the consumption are one journal record,
        so a crash cannot leave a consumed token without its attempt.
        """
        token = self._token(approval_id)
        if token["state"] != "authorized":
            raise Refusal("FORBIDDEN",
                          "approval %s is %s; only an authorized token is consumed once"
                          % (approval_id, token["state"]))
        if not is_id(attempt_id):
            raise Refusal("FORBIDDEN", "a consumed token carries the claim it won")
        self._verify_digest(token)
        preimage = self.journal.snapshot().preimages[token["effect_sha256"]]
        if node_id != preimage["edit_node_id"]:
            raise Refusal("FORBIDDEN",
                          "the approved edit is %s, the claim belongs to %s"
                          % (preimage["edit_node_id"], node_id))
        body = self.journal.append_consumption(approval_id, node_id, activation,
                                               attempt_id)["record"]["body"]
        return {"authorization": body["authorization"], "claim": body["claim"]}

    def preimage_for(self, approval_id):
        """The closed preimage the token was granted over, or a typed refusal.

        A copy, like every other read here: the returned object is the caller's,
        and changing it cannot reach the digest the token is bound to.
        """
        token = self._token(approval_id)
        return detached(self.journal.snapshot().preimages[token["effect_sha256"]])

    # -- internals -----------------------------------------------------

    def _token(self, approval_id):
        token = self.journal.snapshot().authorizations.get(approval_id)
        if token is None:
            raise Refusal("NOT_FOUND", "approval %s is not recorded in this run" % (approval_id,))
        return token

    def _verify_digest(self, token):
        preimage = self.journal.snapshot().preimages.get(token["effect_sha256"])
        if preimage is None:
            raise Refusal("FORBIDDEN",
                          "the preimage of effect %s is not recorded" % token["effect_sha256"])
        recomputed = effect_sha256(preimage)
        if recomputed != token["effect_sha256"]:
            raise Refusal("FORBIDDEN",
                          "the resolved preimage hashes to %s, the authorized effect is %s"
                          % (recomputed, token["effect_sha256"]))

    def _next(self, token, state, *, step_key=None, attempt_id=None):
        return {
            "run_id": token["run_id"],
            "approval_id": token["approval_id"],
            "effect_sha256": token["effect_sha256"],
            "state": state,
            "step_key": step_key,
            "attempt_id": attempt_id,
        }
