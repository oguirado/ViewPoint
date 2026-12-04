# @module {"id":"wa.tests.legacyvision_settle_wake_prod.wake_gate_rc","layer":2,"owner":"LEARN","deps":[],"book":"HB-WA-s4-learn"}
"""Adapt SettleWakeV2's wake_gate.py to compare a candidate against rc2."""

import argparse
import ast
from pathlib import Path


SOURCE = Path("wender/learn/cu_loop.py")
WAKE_NORMALIZATION = ast.dump(ast.parse("wake = post_input_wake or None").body[0])
WAKE_GUARD = ast.dump(ast.parse("wake is not None", mode="eval").body)
DISABLED_WAKE = ast.Constant(False)


class _DisableWake(ast.NodeTransformer):
    def visit_FunctionDef(self, node):
        if node.name == "run_loop":
            args = node.args
            if (not args.kwonlyargs or args.kwonlyargs[-1].arg != "post_input_wake"
                    or not isinstance(args.kw_defaults[-1], ast.Constant)
                    or args.kw_defaults[-1].value is not None):
                raise SystemExit("FAIL: expected keyword-only post_input_wake=None")
            args.kwonlyargs.pop()
            args.kw_defaults.pop()
            if len(node.body) < 2 or ast.dump(node.body[1]) != WAKE_NORMALIZATION:
                raise SystemExit("FAIL: expected wake normalization after the run_loop docstring")
            node.body.pop(1)
        return self.generic_visit(node)

    def visit_Compare(self, node):
        if ast.dump(node) == WAKE_GUARD:
            return DISABLED_WAKE
        return self.generic_visit(node)

    def visit_If(self, node):
        node.test = self.visit(node.test)
        if node.test is DISABLED_WAKE:
            # An elif lives in orelse as a nested If. Visit it before splicing.
            branch = ast.Module(body=node.orelse, type_ignores=[])
            return self.generic_visit(branch).body
        return self.generic_visit(node)

    def visit_BoolOp(self, node):
        node = self.generic_visit(node)
        if isinstance(node.op, ast.And) and node.values[0] is DISABLED_WAKE:
            return DISABLED_WAKE
        if isinstance(node.op, ast.Or) and DISABLED_WAKE in node.values:
            node.values.remove(DISABLED_WAKE)
            if not node.values:
                return DISABLED_WAKE
            if len(node.values) == 1:
                return node.values[0]
        return node


def _disabled(source):
    return ast.dump(_DisableWake().visit(ast.parse(source)))


def _main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_root", type=Path)
    parser.add_argument("candidate_root", type=Path)
    args = parser.parse_args()

    base = ast.dump(ast.parse((args.base_root / SOURCE).read_text(encoding="utf-8")))
    candidate = (args.candidate_root / SOURCE).read_text(encoding="utf-8")
    if _disabled(candidate) != base:
        raise SystemExit("FAIL: off-path structural drift")

    dispatch = "                    dispatch_input()\n"
    if candidate.count(dispatch) != 1:
        raise SystemExit("FAIL: expected one fixed dispatch mutation site")
    mutant = candidate.replace(dispatch, "                    nullcontext()\n" + dispatch, 1)
    if _disabled(mutant) == base:
        raise SystemExit("FAIL: ungated dispatch mutation survived")

    print("PASS: candidate with wake disabled and parameter removed has the rc2 module AST")
    print("PASS: negative contrast rejected an unconditional nullcontext() in fixed dispatch")


if __name__ == "__main__":
    _main()
