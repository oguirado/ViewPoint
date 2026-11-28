"""Resolve an installed harness and build its subprocess argv."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from string import Formatter

BUILTIN_HARNESSES = ("agy", "codex", "claude")
AGY_LEGACY_BIN = "~/.local/bin/agy"
AGY_DEFAULT_MODEL = "gemini-4-hydrogen-high"
TEMPLATE_FIELDS = {"prompt_file", "model", "workdir"}


class HarnessRefusal(ValueError):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True)
class HarnessAdapter:
    name: str
    executable: str
    model: str | None
    template_args: tuple[str, ...] = ()
    prompt_on_stdin: bool = False

    def build_argv(
        self, *, brief: str, brief_path: Path, cli_log_path: Path, print_timeout: str, workdir: Path
    ) -> list[str]:
        model_args = ["--model", self.model] if self.model is not None else []
        if self.name == "agy":
            return [
                self.executable,
                *model_args,
                "--dangerously-skip-permissions",
                "--output-format", "stream-json",
                "--log-file", str(cli_log_path.absolute()),
                "--print-timeout", print_timeout,
                "-p", brief,
            ]
        if self.name == "codex":
            return [self.executable, "exec", "--json", *model_args, "-"]
        if self.name == "claude":
            return [self.executable, "-p", "--output-format", "stream-json", "--verbose", *model_args]
        values = {
            "prompt_file": str(brief_path.absolute()),
            "model": self.model,
            "workdir": str(workdir.absolute()),
        }
        return [self.executable, *(arg.format_map(values) for arg in self.template_args)]


def _find_executable(candidate: str) -> str | None:
    found = shutil.which(candidate)
    return os.path.abspath(found) if found else None


def _generic_adapter(
    command_template: list[str] | None, model: str | None, workdir: Path
) -> HarnessAdapter:
    if (
        not isinstance(command_template, list)
        or not command_template
        or any(not isinstance(arg, str) or "\0" in arg for arg in command_template)
        or not command_template[0]
    ):
        raise HarnessRefusal(
            "invalid_command_template", "--command-template must be a JSON argv array with an executable."
        )

    formatter = Formatter()
    uses_prompt_file = False
    try:
        for index, arg in enumerate(command_template):
            for _, field, format_spec, conversion in formatter.parse(arg):
                if field is None:
                    continue
                if field not in TEMPLATE_FIELDS or format_spec or conversion:
                    raise ValueError(f"Unsupported placeholder {{{field}}}.")
                if field == "model" and model is None:
                    raise ValueError("A template containing {model} requires --model.")
                if field == "prompt_file":
                    if index == 0:
                        raise ValueError("{prompt_file} cannot be the executable.")
                    uses_prompt_file = True
    except ValueError as exc:
        raise HarnessRefusal("invalid_command_template", str(exc)) from exc

    candidate = command_template[0].format_map({"model": model, "workdir": str(workdir.absolute())})
    if "/" in candidate:
        candidate = str(workdir / candidate)
    executable = _find_executable(candidate)
    if executable is None:
        raise HarnessRefusal(
            "harness_not_installed", f"Generic executable {candidate!r} could not be found or executed."
        )
    return HarnessAdapter(
        "generic", executable, model, tuple(command_template[1:]), prompt_on_stdin=not uses_prompt_file
    )


def resolve_harness(
    name: str, model: str | None, command_template: list[str] | None, workdir: Path
) -> HarnessAdapter:
    if name == "generic":
        return _generic_adapter(command_template, model, workdir)
    if name != "auto" and name not in BUILTIN_HARNESSES:
        raise HarnessRefusal("unknown_harness", f"Unknown harness {name!r}.")
    if command_template is not None:
        raise HarnessRefusal("invalid_command_template", "--command-template requires --harness generic.")

    for harness in BUILTIN_HARNESSES if name == "auto" else (name,):
        candidate = os.path.expanduser(AGY_LEGACY_BIN) if harness == "agy" else harness
        executable = _find_executable(candidate)
        if executable:
            selected_model = AGY_DEFAULT_MODEL if harness == "agy" and model is None else model
            return HarnessAdapter(harness, executable, selected_model, prompt_on_stdin=harness != "agy")

    if name == "auto":
        raise HarnessRefusal(
            "no_harness_installed",
            "Install and sign in to agy, Codex, or Claude Code, or configure --harness generic with an installed command.",
        )
    raise HarnessRefusal(
        "harness_not_installed", f"Install and sign in to {name}, or select an installed harness."
    )
