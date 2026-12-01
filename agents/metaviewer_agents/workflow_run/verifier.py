"""The integrating service's qualified-evidence verifier.

Three facts the pack requires cannot be established from the journal's own
records, because the pack states that their production formats are absent and
must not be invented:

* a ``checkpoint`` activation must persist a *qualified* receipt bound to the
  reservation, run, revision, slot and generation before the edit may consume
  it (Q3), and the qualified direct-QEMU receipt format is absent;
* a ``computer-use: verified_edit`` completes only "after verified guest
  effect" (Q14), and the witness payload's format is absent: a digest is what
  the record retains, and whether the bytes it names prove the effect landed is
  a judgement no digest can make. Q13 states exactly that - "whether a payload
  proves the fact it claims is a judgement no fixture can make";
* a determination reopens a fenced effect key only on authoritative evidence
  that the recorded attempt never entered the sender (Q2), and the executor's
  admission format is the integrating service's.

This library therefore does not invent any of the three formats. It takes one
object that decodes them, states exactly what it is asked, and refuses with
``HOLD`` when the object is absent or declines. A journal that records a
consumption, an edit completion or a determination cannot be replayed without
the same verifier: replay would otherwise adopt an unverified claim, so it
refuses instead.

The three callables are the whole contract. Each receives *detached copies* of
the preserved evidence item and of the binding, and each answer is copied out
before the library compares it, so a decoder that modifies what it was handed
changes nothing this journal persists.

``checkpoint_preimage(evidence, binding)``
    Decode one ``checkpoint`` activation's preserved receipt bytes and return
    the closed nine-member approval preimage the receipt establishes, or
    ``None`` when the bytes do not establish it. The library compares the
    returned object with the preimage the approval was granted over and
    recomputes the effect digest from it; the reservation identifier stays
    opaque here.

``effect_witness(evidence, binding)``
    Decode one preserved guest-effect witness and return the closed statement
    it establishes - ``EFFECT_WITNESS_FIELDS``: the approved ``effect_sha256``,
    the ``text_sha256`` it applied, and the dispatch facts it belongs to
    (``attempt_id``, ``checkpoint_ref``, ``slot_id``, ``binding_generation``)
    - or ``None`` when the bytes do not establish it. The library compares
    every member with the token that won the claim and the receipt that
    reports the completion, so a witness of another effect, of another
    attempt, or of the approval's own authorization bytes is not a completion
    and belongs in ``reconciliation_required/withheld`` instead.

``never_entered(evidence, binding)``
    Decode one preserved evidence item and answer ``True`` when it proves the
    recorded attempt never entered the sender, ``False`` when it proves the
    attempt did enter, and ``None`` when it establishes neither.
"""

from __future__ import annotations

__all__ = ["EFFECT_WITNESS_FIELDS", "Verifier", "require"]

CHECKPOINT_BINDING = ("activation", "attempt_id", "checkpoint_node_id", "evidence_sha256",
                      "node_id", "revision_sha256", "run_id", "step_key")
WITNESS_BINDING = ("activation", "attempt_id", "binding_generation", "checkpoint_ref",
                   "evidence_sha256", "node_id", "revision_sha256", "run_id", "slot_id",
                   "step_key")
NONENTRY_BINDING = ("activation", "attempt_id", "evidence_sha256", "node_id",
                    "revision_sha256", "run_id", "step_key")

# The statement a decoded guest-effect witness has to publish: the effect the
# operator approved, the text it applies, and the dispatch facts that make the
# witness this attempt's and this reservation's rather than another one's.
EFFECT_WITNESS_FIELDS = ("attempt_id", "binding_generation", "checkpoint_ref",
                         "effect_sha256", "slot_id", "text_sha256")


class Verifier:
    """The three qualified-evidence reads an integrating service supplies.

    All methods answer ``None`` by default: an unspecified format verifies
    nothing, which keeps a bare ``Verifier()`` from standing in for a decoder
    that was never written.
    """

    def checkpoint_preimage(self, evidence, binding):
        """The nine-member preimage the preserved checkpoint receipt establishes."""
        return None

    def effect_witness(self, evidence, binding):
        """The statement the preserved guest-effect witness establishes."""
        return None

    def never_entered(self, evidence, binding):
        """``True`` non-entry, ``False`` entry, ``None`` inconclusive."""
        return None


def require(verifier, what):
    """Refuse with ``HOLD`` when no verifier was installed.

    Q3 names the outcome for a binding the adapter cannot establish: ``HOLD``
    before the edit is offered, not a guessed receipt and not a silent consent.
    """
    from .errors import Refusal

    if verifier is None:
        raise Refusal("HOLD", "%s requires the service's qualified-evidence verifier, and none is "
                               "installed" % what)
    return verifier
