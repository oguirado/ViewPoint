"""Single-marker mutation controls for workflow journal tests."""

import types
from pathlib import Path


def load_mutant(name, module, old, new, guard):
    """Load a copy of the real module with exactly the named guard changed."""
    path = Path(module.__file__)
    source = path.read_text(encoding="utf-8")
    if source.count(old) != 1:
        raise AssertionError(
            "the guard this control pins (%s) is not in %s: its marker %r occurs %d times"
            % (guard, path.name, old.strip(), source.count(old)))
    mutant = types.ModuleType("metaviewer_agents.workflow_run._" + name)
    mutant.__package__ = "metaviewer_agents.workflow_run"
    mutant.__file__ = str(path)
    exec(compile(source.replace(old, new), str(path), "exec"), mutant.__dict__)
    return mutant
