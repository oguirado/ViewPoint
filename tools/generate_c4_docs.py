#!/usr/bin/env python3
"""Regenerate the ViewPoint C4 Markdown views from the reviewed local projection."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile


VIEWS = ("context", "containers")
ARCH = Path("docs/arch")
SCOPE = {
    "product": "Product",
    "external": "External",
    "private": "Private G02",
    "proposed": "Proposed",
    "candidate": "Candidate overlay",
}


def cite(refs):
    return " · ".join(f"`{ref}`" for ref in refs)


def table(headers, rows):
    def row(cells):
        return "| " + " | ".join(cell.replace("|", r"\|") for cell in cells) + " |"

    return [row(headers), row(["---"] * len(headers)), *(row(cells) for cells in rows)]


def validate(inventory):
    if inventory["schema"] != "viewpoint.c4.inventory.v1" or set(inventory["views"]) != set(VIEWS):
        raise ValueError("unexpected C4 inventory schema or views")

    for label in ("candidate", "public_inventory"):
        if not re.fullmatch(r"[a-f0-9]{40}", inventory["revisions"][label]):
            raise ValueError(f"invalid revision for {label}")

    sources = inventory["sources"]
    for records in (
        inventory["views"].values(), inventory["elements"], inventory["relationships"],
        inventory["fronts"], inventory["annotations"], (inventory["maintenance"],),
    ):
        for record in records:
            if not record["evidence"]:
                raise ValueError(f"missing evidence for {record}")
            for ref in record["evidence"]:
                if not isinstance(ref, str):
                    raise ValueError(f"evidence reference must be a string path:line, got {ref!r}")
                path, line = ref.rsplit(":", 1)
                if line not in sources.get(path, {}).get("lines", {}):
                    raise ValueError(f"unknown source coordinate {ref}")

    for group in ("elements", "relationships", "annotations"):
        ids = set()
        for record in inventory[group]:
            ident = record["id"]
            if ident in ids or not re.fullmatch(r"[a-z][a-z0-9_]*", ident):
                raise ValueError(f"duplicate or invalid {group} ID {ident}")
            ids.add(ident)
            if not record["views"] or set(record["views"]) - set(VIEWS):
                raise ValueError(f"unknown view for {ident}")

    nodes = {node["id"]: node for node in inventory["elements"]}
    for edge in inventory["relationships"]:
        if edge["direction"] not in {"both", "forward"}:
            raise ValueError(f"invalid direction for {edge['id']}")
        for endpoint in (edge["from"], edge["to"]):
            if endpoint not in nodes or set(edge["views"]) - set(nodes[endpoint]["views"]):
                raise ValueError(f"missing endpoint {endpoint} in a view for {edge['id']}")


def select(inventory, group, view):
    return sorted(
        (record for record in inventory[group] if view in record["views"]),
        key=lambda record: record["id"],
    )


def mermaid_label(text):
    return (
        text.replace("&", "#amp;").replace('"', "#quot;")
        .replace("|", "#124;").replace("<", "#lt;").replace(">", "#gt;")
    )


def mermaid(view, elements, edges):
    def node_line(node):
        suffix = "" if node["scope"] == "product" else f" ({SCOPE[node['scope']]})"
        return f'    n_{node["id"]}["{mermaid_label(node["name"] + suffix)}"]'

    lines = ["```mermaid", "flowchart LR"]
    if view == "containers":
        lines.append('    subgraph product["ViewPoint"]')
        lines.extend("    " + node_line(node) for node in elements if node["scope"] == "product")
        lines.append("    end")
        lines.extend(node_line(node) for node in elements if node["scope"] != "product")
    else:
        lines.extend(node_line(node) for node in elements)

    for edge in edges:
        arrow = "<-->" if edge["direction"] == "both" else "-->"
        lines.append(
            f'    n_{edge["from"]} {arrow}|"{mermaid_label(edge["label"])}"| n_{edge["to"]}'
        )
    lines.append("```")
    return lines


def render(inventory, view):
    page = inventory["views"][view]
    elements = select(inventory, "elements", view)
    edges = select(inventory, "relationships", view)
    annotations = select(inventory, "annotations", view)
    names = {node["id"]: node["name"] for node in elements}
    revisions = inventory["revisions"]
    lines = [
        f"# {page['title']}", "", f"## {page['question']}", "",
        f"Answers: {page['answer']}", "",
        page["scope"],
        f"Candidate source revision `{revisions['candidate']}` [CITED].",
        f"Public inventory revision `{revisions['public_inventory']}` [CITED].",
        "", cite(page["evidence"]), "",
        *mermaid(view, elements, edges), "",
        "## Elements", "",
        *table(
            ("Element", "Type and scope", "Entry and responsibility", "Evidence class and source"),
            (
                (n["name"], f"{n['kind']} · {SCOPE[n['scope']]}",
                 f"{n['entry_point']}. {n['detail']}",
                 f"{n['evidence_class']} · {cite(n['evidence'])}")
                for n in elements
            ),
        ),
        "", "## Relationships", "",
        *table(
            ("From", "To", "Direction and relationship", "Scope, evidence class and source"),
            (
                (names[e["from"]], names[e["to"]],
                 f"{'↔' if e['direction'] == 'both' else '→'} {e['label']}",
                 f"{SCOPE[e['scope']]} · {e['evidence_class']} · {cite(e['evidence'])}")
                for e in edges
            ),
        ),
    ]

    if view == "containers":
        lines.extend(["", "## Component ownership", ""])
        for scope, label in (("public", "Public fronts"), ("candidate", "Candidate overlay")):
            lines.extend([
                f"### {label}", "",
                *table(
                    ("Owner front", "Path", "Evidenced boundary or role", "Source"),
                    (
                        (f"`{f['name']}`", f"`{f['prefix']}`", f["detail"], cite(f["evidence"]))
                        for f in sorted(inventory["fronts"], key=lambda f: f["name"].casefold())
                        if f["scope"] == scope
                    ),
                ),
                "",
            ])
        lines.extend([
            "Ownership follows the component path map. Root containers and stores whose paths",
            "lack a mapped component front carry `owner_front: ABSENT` in the projection.",
            "", cite(inventory["maintenance"]["evidence"]),
        ])

    lines.extend(["", "## Evidence and scope notes", ""])
    lines.extend(
        f"- **{note['title']}** ({note['evidence_class']}). {note['detail']} {cite(note['evidence'])}"
        for note in annotations
    )
    lines.extend([
        "", "## Generator and maintenance", "",
        "The reviewed input is [inventory.json](inventory.json). It records both pins, tracked",
        "paths and blob IDs, projected public shard rows, ownership, entry points, evidence spans",
        "and relationships. Run `python3 -B tools/generate_c4_docs.py` at the repository root",
        "to regenerate both Markdown views offline. Add `--check` to verify their bytes.",
        "",
        "MAIN maintains the generator and root projection. Each component front reviews its",
        "nodes and relationships. Update the reviewed input and regenerate when an entry point,",
        "process boundary, relationship, ownership map or inventory delta changes.",
        "", cite(inventory["maintenance"]["evidence"]), "",
    ])
    return "\n".join(lines).encode("utf-8")


def _refuse(code, reason, next_command=None):
    payload = json.dumps({'code': code, 'reason': reason,
                          'retry_after': None, 'next_command': next_command})
    try:
        print(payload, file=sys.stderr)
    except (BrokenPipeError, OSError):
        try:
            sys.stderr.close()
        except OSError:
            pass
        try:
            sys.stderr = open(os.devnull, 'w')
        except OSError:
            pass
    return 1


def replace(output, content):
    with NamedTemporaryFile(dir=output.parent, delete=False) as handle:
        temporary = Path(handle.name)
        try:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            os.chmod(temporary, 0o644)
            temporary.replace(output)
            parent_fd = os.open(output.parent, os.O_DIRECTORY)
            try:
                os.fsync(parent_fd)
            finally:
                os.close(parent_fd)
        finally:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail if generated Markdown differs")
    parser.add_argument("--root", default=None, help="repository root (default: checkout of this tool)")
    args = parser.parse_args()
    root = Path(args.root).expanduser().resolve() if args.root else Path(__file__).resolve().parents[1]
    arch = (root / ARCH).resolve()
    if not arch.is_relative_to(root):
        parser.error("documentation directory escapes the repository")

    retry = {'argv': [sys.executable, '-B', 'tools/generate_c4_docs.py',
                      '--check', '--root', str(root)], 'scope': 'diagnostic'}
    try:
        projection = arch / "inventory.json"
        if projection.is_symlink():
            raise ValueError(f"symlinked inventory {projection}")
        inventory = json.loads(projection.read_text(encoding="utf-8"))
        validate(inventory)
        results = [(arch / f"c4-{view}.md", render(inventory, view)) for view in VIEWS]
        for output, _ in results:
            if output.is_symlink():
                raise ValueError(f"symlinked output {output}")

        if args.check:
            stale = [
                str(path.relative_to(root)) for path, content in results
                if not path.is_file() or path.read_bytes() != content
            ]
            if stale:
                return _refuse('C4_GENERATOR_STALE',
                               f"C4 previews differ: {', '.join(stale)}", retry)
        else:
            for path, content in results:
                replace(path, content)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError,
            RecursionError, UnicodeError) as exc:
        return _refuse('C4_GENERATOR_FAIL', f"C4 generator: {exc}", retry)
    return 0


if __name__ == "__main__":
    sys.exit(main())
