"""Typed refusals of the workflow run library.

The fourteen codes are the published Slice 1 ``Refusal.code`` enum, unchanged.
``retry_after`` and ``next_command`` are frozen at null: the pack qualifies no
repeat and verifies no remedy for any Slice 1 code (QUESTIONS.md Q7), so this
library cannot emit the value a later allowance would have to prove. A caller
that wants to offer a remedy adds it at its own boundary with its own evidence;
it does not get one from here.
"""

from __future__ import annotations

from typing import NoReturn

__all__ = [
    "CODES",
    "Refusal",
    "refuse",
    "refusal_error",
]

# ``$defs.Refusal.code``, verbatim and in the schema's order.
CODES = (
    "HOLD",
    "NO_LEASE",
    "FORBIDDEN",
    "NOT_FOUND",
    "INVALID_GRAPH",
    "PROFILE_NOT_ADMITTED",
    "BUSY",
    "STALE_BINDING",
    "FOCUS_UNAVAILABLE",
    "UNSUPPORTED_CAPABILITY",
    "REQUEST_ID_CONFLICT",
    "UNCERTAIN_OUTCOME",
    "CUSTODY_UNPROVED",
    "EXECUTOR_FAILED",
)


class Refusal(Exception):
    """One typed refusal carrying the four published members.

    ``reason`` is required and must be non-empty: a code without a reason is
    not a refusal, it is a bare token a caller would have to interpret.
    """

    __slots__ = ("code", "reason")

    def __init__(self, code: str, reason: str) -> None:
        if code not in CODES:
            raise ValueError("unknown refusal code %r" % (code,))
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError("a refusal carries a non-empty reason")
        self.code = code
        self.reason = reason.strip()
        super().__init__("%s: %s" % (code, self.reason))

    @property
    def retry_after(self) -> None:
        """Always null: no Slice 1 code has a qualified safe repeat (Q7)."""
        return None

    @property
    def next_command(self) -> None:
        """Always null: no Slice 1 code has a verified remedy (Q7)."""
        return None

    def as_error(self) -> dict:
        """The ``$defs.Refusal`` object, closed and in the published shape."""
        return {
            "code": self.code,
            "reason": self.reason,
            "retry_after": None,
            "next_command": None,
        }


def refuse(code: str, reason: str) -> NoReturn:
    """Raise one typed refusal."""
    raise Refusal(code, reason)


def refusal_error(code: str, reason: str) -> dict:
    """The ``$defs.Refusal`` object a caller returns without raising."""
    return Refusal(code, reason).as_error()
