# SPDX-License-Identifier: AGPL-3.0-only
"""Read literal declarations from one digest-pinned fixture archive."""

import ast
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from source.records import digest
from workflow_graph.evidence import pinned, require


MEMBER = "__main__.py"
MAX_SOURCE = 64 * 1024


def reopen_package(path, expected_sha256):
    archive = pinned(path, expected_sha256)
    require(len(archive) <= MAX_SOURCE, "owned archive exceeds fixture bound")
    try:
        with ZipFile(BytesIO(archive)) as build:
            require(build.namelist() == [MEMBER], "owned archive member allowlist mismatch")
            require(build.getinfo(MEMBER).file_size <= MAX_SOURCE, "owned member exceeds fixture bound")
            source = build.read(MEMBER)
        require(b"\r" not in source, "owned member must use UTF-8 and LF")
        tree = ast.parse(source.decode("utf-8"), filename=MEMBER)
    except (BadZipFile, NotImplementedError, RuntimeError, SyntaxError, UnicodeError) as error:
        raise ValueError("cannot read owned Python member") from error

    labels, declarations = {}, {}
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target = statement.targets[0]
            if isinstance(target, ast.Name) and target.id in {"LABEL", "ACTIONS"}:
                table = labels if target.id == "LABEL" else declarations
                require(target.id not in table, f"duplicate {target.id} declaration")
                table[target.id] = statement.value
    label = literal_string(labels.get("LABEL"))
    declaration = declarations.get("ACTIONS")
    require(isinstance(declaration, ast.Dict) and declaration.keys, "missing literal ACTIONS declaration")

    starts = [0]
    for line in source.split(b"\n")[:-1]:
        starts.append(starts[-1] + len(line) + 1)

    def extent(start, end):
        return {"offset": start, "length": end - start, "sha256": digest(source[start:end])}

    facts, unsupported, seen = [], [], set()
    end = 0
    for key, value in zip(declaration.keys, declaration.values, strict=True):
        require(isinstance(key, ast.Tuple) and len(key.elts) == 2, "unsupported ACTIONS key")
        before, action = map(literal_string, key.elts)
        after = literal_string(value)
        require(len(action) == 1 and action.isascii() and action != ".", "invalid literal action")
        require((before, action) not in seen, "duplicate literal action")
        seen.add((before, action))
        start = starts[key.lineno - 1] + key.col_offset
        if end < start:
            unsupported.append(extent(end, start))
        end = starts[value.end_lineno - 1] + value.end_col_offset
        facts.append({"from": before, "action": action, "to": after, "span": extent(start, end)})
    if end < len(source):
        unsupported.append(extent(end, len(source)))
    return {
        "schema": "rea.owned_workflow.package_facts/v1",
        "origin": "fixture", "visibility": "private", "promotion": False,
        "archive_sha256": expected_sha256, "label": label,
        "member": {"path": MEMBER, "bytes": len(source), "sha256": digest(source)},
        "actions": facts, "unsupported_ranges": unsupported,
    }


def literal_string(node):
    require(isinstance(node, ast.Constant) and type(node.value) is str and node.value,
            "expected a nonempty Python string literal")
    return node.value
