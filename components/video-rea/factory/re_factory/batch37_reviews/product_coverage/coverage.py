# SPDX-License-Identifier: AGPL-3.0-only
"""Assignment coverage of a typed reconstruction product manifest.

Scope is offline and fixture-only: nothing here captures, boots a capsule, installs a provider
or reaches the network. This module answers one question the accepted contract does not.

`verify_products` in `contracts/reconstruction/test_contract.py` asks whether a manifest
stands: no repeated product id, canonical bytes of an admitted request, pinned parents and
product types, no source digest offered as the product's own evidence, and a product root that
covers the entries. It never asks whether the manifest accounts for the products the assignment
froze. This receiver does, in the assignment's order:

    product.reconstruction.model  ->  re.program_model/v1
    product.reconstruction.spec   ->  re.program_spec/v1
    product.reconstruction.bundle ->  re.bundle/v1

`ASSIGNMENT` is frozen here as literals, never derived from `PINS.json` or from
`build_entries`, so a fixture that drifts away from the assignment is refused instead of
redefining it.

`report` admits through `verify_products` first, so an inadmissible manifest is refused by the
contract and never reaches an accounting question — a receiver that caught that refusal and
proceeded would credit a stale product root, `origin=live` or `promotion=true`, and the test
stages exactly that fail-open replacement and requires this gate to catch it — then reports:

  accounted      assigned ids the manifest addresses, by an entry or by an absent row
  unaccounted    assigned ids the manifest does not address at all
  uncovered      assigned ids present with a pinned type that is not the one assigned to them
  refused        product ids outside the assignment, typed `assignment_foreign_product`, in
                 either the entries or the absent rows
  absent         the typed absent rows exactly as the manifest wrote them
  ordered        whether the present ids follow the assignment's order; recorded and gates
                 nothing, so it is not a term of `incomplete`
  incomplete     true when the state is not `complete`, or any absent row is written, or any
                 assigned id is unaccounted or uncovered, or any id is refused
  complete_credit  `not incomplete`, so false unless all three assigned products are present
                 carrying their own types, nothing is absent and no id outside the assignment
                 is offered

The accepted manifests answer the accounting question differently, and the third to fifth are
invisible without this receiver:

1. The complete fixture carries all three entries: every assigned product is accounted and
   complete credit is granted.
2. The partial fixture carries model and spec plus one typed `AUSENTE` row for the bundle. All
   three products are accounted and the manifest is incomplete: the bundle is explicitly
   absent, so complete credit is withheld and nothing is invented for it.
3. A complete manifest whose bundle entry is removed while `missing` stays empty passes
   `verify_products`, which never compares the entries with an assignment. The receiver names
   the bundle unaccounted and withholds complete credit: with no absent row the missing product
   is not addressed at all.
4. The partial fixture's absent row renamed `product.reconstruction.ghost` also passes
   `verify_products`. The ghost is outside the assignment, so it is refused as foreign and the
   bundle, no longer addressed, is unaccounted.
5. A ghost entry in place of the bundle entry, or the same ghost added as a fourth entry, is
   admitted as well: no product id is compared with an assignment. The entry side of `refused`
   names it with `where=entry`. Substituted, the bundle is unaccounted; added beside the three,
   every assigned product stays accounted and credit is still withheld for the foreign id.

A pinned product type is not a pinned product type *for this product*: `verify_products` admits
a spec entry carrying `re.program_model/v1`, and the receiver records the spec uncovered
because `ASSIGNMENT` binds each id to its own type. That is the hole the L10 parked note names
and it stays open at the owning verifier; here it is recorded, not repaired.

`require_credit` raises `assignment_not_covered` unless complete credit is granted, and names
the unaccounted, uncovered, refused and absent products in its detail.

Coverage is a presence-and-type question. Entry order is recorded as `ordered` and gates
nothing: paired case and reference order is another unit's oracle.

Reuse is read-only: `verify_products` and `ContractError` come from the accepted contract, and
nothing in the accepted tree is edited.
"""

from contracts.reconstruction.test_contract import ContractError, verify_products


ACCOUNTING_SCHEMA = "rea.reconstruction.product_coverage/v1"
ABSENT_STATUS = "AUSENTE \u2014 no inventar"
FOREIGN = "assignment_foreign_product"
NOT_COVERED = "assignment_not_covered"

# The frozen assignment: each product the reconstruction wave owes, with the product type
# `PINS.json` pins for it. Literals, so a manifest cannot redefine what it is measured against.
ASSIGNMENT = (
    ("product.reconstruction.model", "re.program_model/v1"),
    ("product.reconstruction.spec", "re.program_spec/v1"),
    ("product.reconstruction.bundle", "re.bundle/v1"),
)
ASSIGNMENT_IDS = tuple(product_id for product_id, _ in ASSIGNMENT)


def assignment():
    """The frozen assignment as fresh rows, so a caller cannot mutate the module's table."""
    return [{"product_id": product_id, "product_type": product_type}
            for product_id, product_type in ASSIGNMENT]


def _foreign(product_ids, where, expected):
    """Product ids the assignment does not name, as typed refusal rows."""
    return [{"code": FOREIGN, "product_id": product_id, "where": where}
            for product_id in product_ids if product_id not in expected]


def _uncovered(present, types, expected):
    """Assigned products whose entry carries a pinned type other than their own."""
    return [{"product_id": product_id, "expected_type": expected[product_id],
             "observed_type": observed}
            for product_id, observed in zip(present, types)
            if product_id in expected and observed != expected[product_id]]


def report(document, pins, validators, request_bytes, *, records=None):
    """Admit one typed manifest through the contract, then account it against the assignment."""
    verdict = verify_products(document, pins, validators, request_bytes, records=records)
    expected = dict(ASSIGNMENT)
    present = list(verdict["product_ids"])
    types = list(verdict["product_types"])
    missing = list(verdict["missing"])
    addressed = set(present) | set(missing)
    accounted = [product_id for product_id in ASSIGNMENT_IDS if product_id in addressed]
    unaccounted = [product_id for product_id in ASSIGNMENT_IDS if product_id not in addressed]
    uncovered = _uncovered(present, types, expected)
    refused = _foreign(present, "entry", expected) + _foreign(missing, "missing", expected)
    absent = [{"product_id": row["product_id"], "status": row["status"],
               "reason": row["reason"]} for row in document["missing"]]
    incomplete = bool(verdict["state"] != "complete" or missing or unaccounted
                      or uncovered or refused)
    return {
        "schema": ACCOUNTING_SCHEMA,
        "state": verdict["state"],
        "product_ids": present,
        "product_types": types,
        "missing": missing,
        "absent": absent,
        "product_root_sha256": verdict["product_root_sha256"],
        "assignment": assignment(),
        "accounted": accounted,
        "unaccounted": unaccounted,
        "uncovered": uncovered,
        "refused": refused,
        "ordered": present == [product_id for product_id in ASSIGNMENT_IDS
                               if product_id in set(present)],
        "incomplete": incomplete,
        "complete_credit": not incomplete,
    }


def require_credit(document, pins, validators, request_bytes, *, records=None):
    """The report, or an `assignment_not_covered` refusal naming what is not covered."""
    verdict = report(document, pins, validators, request_bytes, records=records)
    if verdict["complete_credit"]:
        return verdict
    detail = "; ".join((
        f"state={verdict['state']}",
        f"unaccounted={','.join(verdict['unaccounted']) or '-'}",
        f"uncovered={','.join(row['product_id'] for row in verdict['uncovered']) or '-'}",
        f"refused={','.join(row['product_id'] for row in verdict['refused']) or '-'}",
        f"missing={','.join(verdict['missing']) or '-'}",
    ))
    raise ContractError(NOT_COVERED, detail)
