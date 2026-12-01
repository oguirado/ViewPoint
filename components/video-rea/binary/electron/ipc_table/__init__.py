# SPDX-License-Identifier: AGPL-3.0-only
"""Static literal IPC evidence for caller-admitted, owned Electron fixtures.

Resolve direct calls on root named imports, const require bindings, and const
windows constructed through a named Electron import. The fixture lexer bounds
the syntax. Ambiguous bindings and incomplete lexing stay unresolved.
"""

import re
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from heapq import heappop, heappush

from factory.re_factory.kernel.profiles import MAX_JSON_BYTES, is_sha256

from ..asar import PackageRefusal, digest, parse_archive, reopen_package, safe_member_id, strict_json
from ..package import (
    MAX_FINDINGS, MAX_WORKFLOW_BYTES, MAX_WORKFLOW_MEMBERS, _source_location, encode_package_receipt,
)
from ..static_js import JS_SUFFIXES, MAX_SOURCE_BYTES, _WORD, _brackets, _first_argument, _literal, _scan

__all__ = ["PackageRefusal", "inspect", "reopen"]

_VIEW = "literal_ipc"
_SCHEMA = "rea.electron.literal_ipc/v1"
_OPERATIONS = {
    b"contextBridge": {b"exposeInMainWorld": "bridge_keys"},
    b"ipcRenderer": {b"send": "renderer_channels", b"invoke": "renderer_channels"},
    b"ipcMain": {b"handle": "main_handlers", b"on": "main_handlers"},
}
_PEERS = {"ipcRenderer.send": "ipcMain.on", "ipcRenderer.invoke": "ipcMain.handle"}
_WINDOW = b"BrowserWindow"
_MAIN_SEND = "BrowserWindow.webContents.send"
_CONTROLS = {b"if", b"for", b"while", b"switch", b"with"}
_PROPERTIES = {b".", b"?."}
_CONTEXTUAL_IDENTIFIERS = {b"as", b"assert", b"of"}
_CONTINUATION_WORDS = {b"as", b"assert", b"in", b"instanceof", b"with"}
_ARROW_CONTINUATION_WORDS = _CONTINUATION_WORDS | {b"extends", b"of"}
_EXPRESSION_PREFIXES = _ARROW_CONTINUATION_WORDS | {
    b"await", b"class", b"delete", b"function", b"new", b"typeof", b"void", b"yield",
}
_UPDATE_LINE_BREAK_PREFIXES = _EXPRESSION_PREFIXES - _CONTEXTUAL_IDENTIFIERS
_UPDATE_OPERAND_PREFIXES = _UPDATE_LINE_BREAK_PREFIXES | {b"return", b"throw"}
_NON_BLOCK_BRACE_PREFIXES = _EXPRESSION_PREFIXES | {
    b"case", b"const", b"default", b"export", b"import", b"let", b"var",
}
_EXPRESSION_CONTINUATIONS = {
    b"(", b"[", b".", b"?.", b",", b"=", b"?", b":", b"*", b"+", b"-", b"%",
    b"&", b"|", b"<", b">", b"^", b"in", b"instanceof", b"extends",
}
# A completed postfix update cannot take a call or member access suffix.
_POSTFIX_CONTINUATIONS = _EXPRESSION_CONTINUATIONS - {b"(", b"[", b".", b"?."}


@dataclass(frozen=True)
class _Binding:
    exported: bytes
    start: int
    end: int
    syntax: str


def _groups(words, closes, first, end):
    """Yield immediate comma-separated segments, skipping nested delimiters."""
    while first < end:
        stop = first
        while stop < end and words[stop] != b",":
            stop = closes.get(stop, stop) + 1
        yield first, stop
        first = stop + 1


def _named_entries(words, closes, opening, separator):
    for start, end in _groups(words, closes, opening + 1, closes[opening]):
        if end == start + 1 and _WORD.fullmatch(words[start]):
            yield words[start], start
        elif (end == start + 3 and words[start + 1] == separator
              and _WORD.fullmatch(words[start]) and _WORD.fullmatch(words[start + 2])):
            yield words[start], start + 2
        else:
            yield None, None


def _parents(words, closes):
    stack = []
    for index in range(len(words)):
        if stack and index == closes[stack[-1]]:
            stack.pop()
        yield stack[-1] if stack else None
        if index in closes:
            stack.append(index)


def _declaration(words, tokens, raw, closes, start):
    """Recognize standalone root named imports and immutable require bindings."""
    syntax = words[start]
    first = start + 1
    if first >= len(words):
        return (), None
    entries = ()
    require = None
    if words[first] == b"{" and syntax == b"import":
        end = closes[first] + 3
        if end > len(words) or words[end - 2] != b"from" or _literal(tokens[end - 1]) != "electron":
            return (), None
        entries = tuple(_named_entries(words, closes, first, b"as"))
    elif syntax == b"const":
        equals = closes.get(first, first) + 1
        require = equals + 1
        if (words[equals:equals + 3] != [b"=", b"require", b"("]
                or closes[require + 1] != require + 3 or _literal(tokens[require + 2]) != "electron"):
            return (), None
        end = require + 4
        if words[first] == b"{":
            entries = tuple(_named_entries(words, closes, first, b":"))
        elif (_WORD.fullmatch(words[first]) and end + 1 < len(words) and words[end] == b"."
              and _WORD.fullmatch(words[end + 1])):
            entries = ((words[end + 1], first),)
            end += 2

    if not entries or any(local is None for _, local in entries):
        return (), None
    if end < len(words) and words[end] != b";":
        if not _WORD.fullmatch(words[end]) or words[end] in _CONTINUATION_WORDS:
            return (), None
        if not any(line in raw[tokens[end - 1].end:tokens[end].start] for line in (b"\r", b"\n")):
            return (), None
    kind = "import" if require is None else "require"
    return [(local, _Binding(exported, start, end - 1, kind)) for exported, local in entries], require


def _candidate(words, closes, start, exported):
    methods = _OPERATIONS[exported]
    following = start + 1
    if following >= len(words) or words[following] not in {b".", b"?.", b"["}:
        return None
    optional = words[following] == b"?."
    selector = following + (words[following] != b"[")
    if selector >= len(words):
        return None
    computed = words[selector] == b"["
    if computed:
        end = closes[selector]
        method = words[selector + 1]
        if end != selector + 2 or method[:1] not in {b"'", b'"'}:
            method = None
        else:
            method = method[1:-1]
        opening = end + 1
    else:
        method = words[selector]
        opening = selector + 1
    optional_call = words[opening:opening + 1] == [b"?."]
    opening += optional_call
    if words[opening:opening + 1] != [b"("] or (method not in methods and not computed):
        return None
    operation = (exported + b"." + method).decode("ascii") if method in methods else "AUSENTE"
    return opening, operation, methods.get(method), computed or optional or optional_call


def _expression_before_line_break(words, tokens, raw, index, *, prefixes=_EXPRESSION_PREFIXES):
    """Check whether the preceding token can end an expression across a line break."""
    previous = words[index - 1]
    if previous in prefixes:
        before = words[index - 2] if index >= 2 else None
        # A contextual word after '=' can be the initializer's identifier.
        initializer_identifier = before == b"=" and previous in _CONTEXTUAL_IDENTIFIERS
        if before not in _PROPERTIES and not initializer_identifier:
            return False
    if (previous not in {b")", b"]", b"}"} and not _WORD.fullmatch(previous)
            and previous[:1] not in {b"'", b'"'} and not previous[:1].isdigit()):
        return False
    return _line_break_before(tokens, raw, index)


def _line_break_before(tokens, raw, index):
    gap = raw[tokens[index - 1].end:tokens[index].start]
    return b"\n" in gap or b"\r" in gap


def _line_starts_statement(words, tokens, raw, index):
    """Recognize a word-led statement after an expression across a line break."""
    return (index > 0 and _WORD.fullmatch(words[index]) and words[index] not in _ARROW_CONTINUATION_WORDS
            and _expression_before_line_break(words, tokens, raw, index))


def _qualified_call(words, opening):
    """Recognize property access or optional invocation before an opening parenthesis."""
    return ((opening >= 1 and words[opening - 1] in _PROPERTIES)
            or (opening >= 2 and words[opening - 2] in _PROPERTIES))


def _catch_parameters(words, closes):
    return {
        end + 2 for opening, end in closes.items()
        if opening and words[opening - 1:opening + 1] == [b"try", b"{"]
        and words[end + 1:end + 3] == [b"catch", b"("]
    }


def _parameter_ranges(words, tokens, raw, closes, parents, scope_ends):
    """Yield scopes for explicit parameter tokens and implicit arguments (None)."""
    catch_parameters = _catch_parameters(words, closes)
    next_separator = {}
    pending_colons = defaultdict(list)
    nullish_start = -1
    ends = [len(words)] * len(words)
    for index in range(len(words) - 1, -1, -1):
        parent = parents[index]
        word = words[index]
        colons = pending_colons.get(parent)
        ends[index] = next_separator.get(parent, closes.get(parent, len(words)))
        if colons:
            ends[index] = min(ends[index], colons[-1])

        # Pair a conditional's own colon with its question mark, so it can't
        # end an arrow that starts before the condition. The lexer splits `??`.
        if word == b":":
            pending_colons[parent].append(index)
        elif word == b"?" and index != nullish_start:
            if index and words[index - 1] == b"?" and tokens[index - 1].end == tokens[index].start:
                nullish_start = index - 1
            elif colons:
                colons.pop()

        if word in {b",", b";"} or (
            index and parent == parents[index - 1] and _line_starts_statement(words, tokens, raw, index)
        ):
            next_separator[parent] = index

    for start, word in enumerate(words):
        before = words[start - 1] if start else b";"
        if word == b"(" and before not in _CONTROLS:
            if words[max(0, start - 2):start] == [b"for", b"await"]:
                continue
            body = closes[start] + 1
            if words[body:body + 1] != [b"=>"] and body not in scope_ends:
                continue
            # A qualified call can be followed by a standalone block.
            if _qualified_call(words, start):
                continue
            patterns = _groups(words, closes, start + 1, body - 1)
        elif _WORD.fullmatch(word) and words[start + 1:start + 2] == [b"=>"]:
            body = start + 1
            patterns = ((start, body),)
        else:
            continue
        arrow = words[body] == b"=>"
        if arrow:
            body += 1
        if body == len(words):
            continue
        end = closes[body] + 1 if words[body] == b"{" else ends[body]
        if not arrow and start not in catch_parameters:
            # Ordinary functions own arguments throughout their parameter and body scopes.
            # Nested arrows inherit it from that range.
            yield None, start, end
        for first, stop in patterns:
            yield from ((local, start, end) for local in _binding_targets(words, closes, first, stop))


def _binding_targets(words, closes, first, stop):
    """Prove simple binding targets, leaving defaults and complex patterns ambiguous."""
    if stop == first + 1 and _WORD.fullmatch(words[first]):
        yield first
    elif (first < stop and words[first] == b"{" and closes[first] == stop - 1):
        entries = tuple(_named_entries(words, closes, first, b":"))
        if all(local is not None for _, local in entries):
            yield from (local for _, local in entries)


def _block_ends(words, tokens, raw, closes, parents):
    """Find lexical statement and function bodies and mark class containers separately."""
    blocks = {}
    class_bodies = set()
    pending_heritage = defaultdict(int)
    for index, word in enumerate(words):
        before = words[index - 1] if index else b";"
        parent = parents[index]
        if word == b"class" and before not in _PROPERTIES:
            head = index + 1
            if head < len(words) and words[head] != b"extends" and _WORD.fullmatch(words[head]):
                head += 1
            if words[head:head + 1] == [b"{"]:
                class_bodies.add(head)
            elif words[head:head + 1] == [b"extends"]:
                pending_heritage[parent] += 1
        elif word == b";":
            pending_heritage.pop(parent, None)

        if word != b"{" or index in class_bodies:
            continue
        # A heritage expression can contain nested delimiters. Its body opens
        # at the same delimiter depth as its class header.
        if pending_heritage.get(parent):
            pending_heritage[parent] -= 1
            class_bodies.add(index)
            continue
        if before in {b")", b"=>", b"else", b"try", b"catch", b"finally"}:
            blocks[index] = closes[index] + 1
        elif parent is None or parent in blocks:
            if before in {b";", b"{", b"}"} or _expression_before_line_break(
                words, tokens, raw, index, prefixes=_NON_BLOCK_BRACE_PREFIXES,
            ):
                blocks[index] = closes[index] + 1
    return blocks, class_bodies


def _try_statement_end(words, closes, start):
    block = start + 1
    if words[block:block + 1] != [b"{"]:
        return None
    end = closes[block] + 1
    if words[end:end + 1] not in ([b"catch"], [b"finally"]):
        return None
    for clause in (b"catch", b"finally"):
        if words[end:end + 1] != [clause]:
            continue
        block = end + 1
        if clause == b"catch" and words[block:block + 1] == [b"("]:
            block = closes[block] + 1
        if words[block:block + 1] != [b"{"]:
            return None
        end = closes[block] + 1
    return end


def _expression_statement_end(words, tokens, raw, closes, start, limit):
    end = start
    pending_body = False
    after_postfix = False
    while end < limit:
        word = words[end]
        if word == b";":
            return end + 1
        next_word = None
        if end + 1 < limit and tokens[end].end == tokens[end + 1].start:
            next_word = words[end + 1]
        # The lexer splits inequality and update operators into single tokens.
        update = word in {b"+", b"-"} and word == next_word
        # In a statement expression, a contextual identifier can end the line before a prefix update.
        prefixes = _UPDATE_LINE_BREAK_PREFIXES if update else _EXPRESSION_PREFIXES
        if end > start and (
            _expression_before_line_break(words, tokens, raw, end, prefixes=prefixes)
            or (after_postfix and _line_break_before(tokens, raw, end))
        ):
            continuations = _POSTFIX_CONTINUATIONS if after_postfix else _EXPRESSION_CONTINUATIONS
            if (update or (word not in continuations
                           and not (word == b"!" and next_word == b"=")
                           and not (word == b"{" and pending_body))):
                break
        after_postfix = False
        if update:
            # Consume the whole pair, even when it is a prefix awaiting its operand.
            after_postfix = (end > start and _ends_update_operand(words, end)
                             and not _line_break_before(tokens, raw, end))
            end += 2
            continue
        pending_body = (pending_body or word in {b"function", b"class"}) and word != b"{"
        end = closes.get(end, end) + 1
    return end


def _ends_update_operand(words, index):
    """Check the token immediately before a possible postfix operator."""
    previous = words[index - 1]
    if previous in {b")", b"]"}:
        return True
    return _WORD.fullmatch(previous) is not None and (
        previous not in _UPDATE_OPERAND_PREFIXES or (index >= 2 and words[index - 2] in _PROPERTIES)
    )


def _statement_end(words, tokens, raw, closes, start, limit, known_ends):
    """Find the end of a loop body without consuming its following statement."""
    pending = []
    while start < limit:
        head = words[start]
        if start in known_ends:
            end = known_ends[start]
            if end is None:
                return None
        elif head in _CONTROLS:
            opening = start + 1
            if head == b"for" and words[opening:opening + 1] == [b"await"]:
                opening += 1
            if words[opening:opening + 1] != [b"("]:
                return None
            if head == b"if":
                pending.append(head)
            start = closes[opening] + 1
            continue
        elif head == b"do":
            pending.append(head)
            start += 1
            continue
        elif _WORD.fullmatch(head) and words[start + 1:start + 2] == [b":"]:
            start += 2
            continue
        elif head == b"{":
            end = closes[start] + 1
        elif head == b"try":
            end = _try_statement_end(words, closes, start)
            if end is None:
                return None
        elif head == b"return":
            end = start + 1
            # An explicit semicolon may follow a line break, but a return value may not.
            if end < limit:
                if words[end] == b";":
                    end += 1
                elif not _line_break_before(tokens, raw, end):
                    end = _expression_statement_end(words, tokens, raw, closes, end, limit)
        else:
            # Start a var statement at its binding, which may follow a line break.
            expression = start + (head == b"var")
            end = _expression_statement_end(words, tokens, raw, closes, expression, limit)

        while pending:
            control = pending.pop()
            if control == b"if":
                if words[end:end + 1] == [b"else"]:
                    start = end + 1
                    break
            else:
                if words[end:end + 2] != [b"while", b"("]:
                    return None
                end = closes[end + 1] + 1
                if words[end:end + 1] == [b";"]:
                    end += 1
        else:
            return end
    return None


def _iteration_ends(words, tokens, raw, closes, parents):
    ends = {}
    known_ends = {}
    # Visit inner statements first, so a chain of unbraced loops is scanned once.
    for header in sorted(closes, reverse=True):
        if words[header] != b"(" or words[header + 1:header + 2] not in ([b"let"], [b"const"]):
            continue
        asynchronous = header > 0 and words[header - 1] == b"await"
        lead = header - 1 - asynchronous
        if lead < 0 or words[lead] != b"for" or (lead and words[lead - 1] in _PROPERTIES):
            continue
        target = header + 2
        separator = closes.get(target, target) + 1
        separators = {b"of"} if asynchronous else {b"in", b"of"}
        close = closes[header]
        if separator + 1 >= close or words[separator] not in separators:
            continue
        limit = closes.get(parents[header], len(words))
        end = _statement_end(words, tokens, raw, closes, close + 1, limit, known_ends)
        known_ends[lead] = end
        if end is not None:
            ends[header] = end
    return ends


def _local_ranges(words, tokens, raw, closes, parents, scope_ends, iteration_ends):
    for index, word in enumerate(words):
        before = words[index - 1] if index else b";"
        parent = parents[index]
        if word not in {b"const", b"let"} or before in _PROPERTIES:
            continue
        first = index + 1
        stop = closes.get(first, first) + 1
        if parent in iteration_ends and index == parent + 1:
            end = iteration_ends[parent]
        else:
            if parent not in scope_ends:
                continue
            if words[stop:stop + 1] not in ([b"="], [b";"]):
                # A bare let can end even when the next line starts with a bracket.
                if word != b"let" or stop != first + 1 or not _bare_mutable_binding(words, tokens, raw, first):
                    continue
            end = scope_ends[parent]
        yield from ((local, parent, end) for local in _binding_targets(words, closes, first, stop))


def _ambiguous_require(words, closes, index):
    previous = words[index - 1] if index else b";"
    if previous in _PROPERTIES:
        return False
    opening = index + 1
    return (words[opening:opening + 1] != [b"("] or previous in {b"function", b"*"}
            or words[closes[opening] + 1:closes[opening] + 2] == [b"{"])


def _plain_call_argument(words, closes, parents, index):
    """A bare argument in a call is a read of the receiver binding."""
    opening = parents[index]
    if opening is None or opening == 0 or words[opening] != b"(":
        return False
    callee = words[opening - 1]
    following = words[closes[opening] + 1:closes[opening] + 2]
    return (words[index - 1] in {b"(", b","} and words[index + 1] in {b",", b")"}
            and (_WORD.fullmatch(callee) or callee in {b")", b"]", b"?."})
            and following != [b"=>"]
            and (following != [b"{"] or _qualified_call(words, opening)))


def _shadow_ranges(words, tokens, raw, closes, parents, scope_ends, bindings, own, candidates, requires,
                   *, iteration_ends, local_definitions=(), member_reads=False, extra_local_ranges=()):
    shadows = defaultdict(list)
    local_targets = set()
    for ranges in (_parameter_ranges(words, tokens, raw, closes, parents, scope_ends),
                   _local_ranges(words, tokens, raw, closes, parents, scope_ends, iteration_ends), extra_local_ranges):
        for local, start, end in ranges:
            name = b"arguments" if local is None else words[local]
            if name in bindings and local not in local_definitions:
                shadows[name].append((start, end))
                if local is not None:
                    local_targets.add(local)

    for index, word in enumerate(words):
        if word not in bindings or index in own or index in candidates or index in local_targets:
            continue
        if (index and words[index - 1] in _PROPERTIES) or _plain_call_argument(words, closes, parents, index):
            continue
        if member_reads and words[index + 1:index + 2] in ([b"."], [b"?."], [b"["]):
            continue
        # An unclassified name can be a hoisted binding or an assignment.
        shadows[word].append((0, len(words)))

    require_ambiguous = any(
        word == b"require" and index not in requires and _ambiguous_require(words, closes, index)
        for index, word in enumerate(words)
    )
    dynamic_scope = b"eval" in words or b"with" in words
    if require_ambiguous or dynamic_scope:
        for name, declarations in bindings.items():
            if dynamic_scope or any(row.syntax == "require" for row in declarations):
                shadows[name].append((0, len(words)))
    return shadows


def _shadow_index(ranges):
    starts, ends = [], []
    for start, end in sorted(ranges):
        starts.append(start)
        ends.append(max(end, ends[-1]) if ends else end)
    return starts, ends


def _shadowed(indexes, name, index):
    starts, ends = indexes.get(name, ((), ()))
    shadow = bisect_right(starts, index) - 1
    return shadow >= 0 and index < ends[shadow]


def _window_declaration(words, tokens, raw, closes, start, constructors, *, loop_initializer):
    local, constructor = start + 1, start + 4
    opening = constructor + 1
    if (opening >= len(words) or not _WORD.fullmatch(words[local])
            or words[local + 1:constructor] != [b"=", b"new"]
            or words[constructor] not in constructors or words[opening] != b"("):
        return None
    end = closes[opening] + 1
    if loop_initializer and words[end:end + 1] != [b";"]:
        return None
    if (end < len(words) and words[end] not in {b";", b"}"}
            and not _line_starts_statement(words, tokens, raw, end)):
        return None
    return local, constructor, _Binding(_WINDOW, start, end - 1, words[start].decode("ascii"))


def _const_initializer_read(words, tokens, raw, local):
    """Return the identifier in a complete, plain const initializer."""
    read = local + 2
    if (read >= len(words) or words[local + 1] != b"=" or not _WORD.fullmatch(words[read])):
        return None
    end = read + 1
    if (end == len(words) or words[end] in {b";", b"}", b","}
            or _line_starts_statement(words, tokens, raw, end)):
        return read
    return None


def _bare_mutable_binding(words, tokens, raw, local):
    end = local + 1
    if end == len(words) or words[end] in {b";", b"}", b","}:
        return True
    # A bare binding cannot continue with member access, even when the next
    # statement starts with a bracket. An initializer can start on either line.
    gap = raw[tokens[local].end:tokens[end].start]
    return words[end] != b"=" and (b"\r" in gap or b"\n" in gap)


def _windows_in_scope(windows, parents, name, index):
    scope = parents[index]
    while scope is not None:
        definitions = windows.get((scope, name))
        if definitions:
            return scope, definitions
        scope = parents[scope]
    return None, windows.get((None, name), ())


def _nearest_shadows(ranges, sites):
    """Yield the innermost binding range active at each ordered call site."""
    remaining = iter(sorted(ranges))
    upcoming = next(remaining, None)
    active = []
    for index in sites:
        while upcoming is not None and upcoming[0] <= index:
            start, end = upcoming
            heappush(active, (-start, -end))
            upcoming = next(remaining, None)
        while active and -active[0][1] <= index:
            heappop(active)
        yield (-active[0][0], -active[0][1]) if active else None


def _var_scope(words, tokens, raw, parents, blocks, class_bodies, openings, catch_parameters, scope):
    """Find the enclosing function body for a mutable declaration."""
    while scope is not None:
        before = words[scope - 1] if scope else b";"
        if before == b"=>":
            return scope
        if before == b")" and scope in blocks:
            opening = openings[scope - 1]
            parent = parents[opening]
            if parent in class_bodies:
                return scope
            lead = words[opening - 1] if opening else b";"
            if (opening not in catch_parameters and lead not in _CONTROLS
                    and words[max(0, opening - 2):opening] != [b"for", b"await"]
                    and not _qualified_call(words, opening)):
                gap = raw[tokens[scope - 1].end:tokens[scope].start]
                signature = words[max(0, opening - 3):opening]
                named_method = (parent is not None and parent not in blocks and words[parent] == b"{"
                                and _WORD.fullmatch(lead)
                                and (opening - 2 == parent or words[opening - 2] == b","))
                # A call can end at a line break before an ordinary block.
                if named_method or b"function" in signature or (b"\n" not in gap and b"\r" not in gap):
                    return scope
        scope = parents[scope]
    return None


def _window_rows(words, tokens, raw, closes, parents, blocks, class_bodies, constructors, constructor_targets,
                 iteration_ends):
    windows = defaultdict(list)
    window_starts = defaultdict(list)
    tracked = dict(constructors)
    definitions = set(constructor_targets)
    local_definitions, constructor_uses, declaration_reads = set(), set(), set()
    mutable_ranges = []
    openings = {end: start for start, end in closes.items()}
    catch_parameters = _catch_parameters(words, closes)
    loops = {
        header: close + 1 for header, close in closes.items()
        if header and words[header - 1:header + 1] == [b"for", b"("]
        and (header < 2 or words[header - 2] not in _PROPERTIES)
        and close + 1 in blocks
    }
    loop_ends = {header: blocks[body] for header, body in loops.items()} | iteration_ends
    scope_ends = blocks | loop_ends
    parents = parents.copy()
    # The header's lexical bindings extend through its sibling body.
    for header, body in loops.items():
        parents[body] = header
    for start, word in enumerate(words):
        if word not in {b"const", b"let", b"var"}:
            continue
        scope = parents[start]
        declaration_scope = scope is None or scope in scope_ends
        # A bare var can be hoisted from a brace after an implicit statement boundary.
        if not declaration_scope and (word != b"var" or words[scope] != b"{"):
            continue
        loop_initializer = scope in loop_ends and start == scope + 1
        if loop_initializer and scope in iteration_ends:
            continue
        previous = words[start - 1] if start else b";"
        if (not loop_initializer and previous not in {b";", b"{", b"}"}
                and not _line_starts_statement(words, tokens, raw, start)):
            continue
        entry = None
        if declaration_scope:
            entry = _window_declaration(words, tokens, raw, closes, start, constructors,
                                        loop_initializer=loop_initializer)
        if entry is None:
            local = start + 1
            if local == len(words) or not _WORD.fullmatch(words[local]):
                continue
            if word == b"const":
                read = _const_initializer_read(words, tokens, raw, local)
                if read is not None:
                    declaration_reads.add(read)
                continue
            if not _bare_mutable_binding(words, tokens, raw, local):
                continue
        if word == b"var":
            scope = _var_scope(words, tokens, raw, parents, blocks, class_bodies, openings, catch_parameters, scope)
        if entry is None:
            bounds = (0, len(words)) if scope is None else (scope, scope_ends[scope])
            mutable_ranges.append((local, *bounds))
            continue
        local, constructor, declaration = entry
        name = words[local]
        windows[scope, name].append((declaration, constructor))
        window_starts[name].append(start)
        tracked.setdefault(name, ())
        constructor_uses.add(constructor)
        definitions.add(local)
        if name not in constructors:
            local_definitions.add(local)

    candidates = defaultdict(list)
    for index, name in enumerate(words):
        if (name not in window_starts
                or words[index + 1:index + 6] != [b".", b"webContents", b".", b"send", b"("]):
            continue
        if index and words[index - 1] in _PROPERTIES | {b"new"}:
            continue
        candidates[name].append(index)
    if not candidates:
        return []

    shadows = _shadow_ranges(words, tokens, raw, closes, parents, scope_ends, tracked,
                             definitions | declaration_reads,
                             constructor_uses, (), iteration_ends=iteration_ends, local_definitions=local_definitions,
                             member_reads=True, extra_local_ranges=mutable_ranges)
    indexes = {name: _shadow_index(shadows[name]) for name in constructors}
    rows = []
    module_range = (0, len(words))
    for receiver, sites in candidates.items():
        ranges = set(shadows[receiver])
        module_ambiguous = module_range in ranges
        ranges.discard(module_range)
        for index, shadow in zip(sites, _nearest_shadows(ranges, sites)):
            scope, possible = _windows_in_scope(windows, parents, receiver, index)
            if not possible:
                # Keep a shadowed call in a scope that also declares a window
                # with this name, including after that window's block ends.
                if shadow is None:
                    continue
                starts = window_starts[receiver]
                nested = bisect_right(starts, shadow[0])
                if nested == len(starts) or starts[nested] >= shadow[1]:
                    continue
            opening = index + 5
            stop = closes[opening]
            label = _first_argument(tokens, stop, opening)
            declaration = imported = None
            reason = "unresolved_binding"
            # A function parameter can share the declaration's body scope.
            # A loop header is an enclosing scope even when it shares the end.
            shadowed = shadow is not None and (
                scope is None or shadow[0] >= scope
                or (shadow[1] == scope_ends[scope] and shadow[0] not in loop_ends)
            )
            if len(possible) == 1 and not (module_ambiguous or shadowed):
                candidate, constructor = possible[0]
                name = words[constructor]
                imports = constructors[name]
                if (candidate.syntax == "const" and index > candidate.end and len(imports) == 1
                        and not _shadowed(indexes, name, constructor)
                        and not _windows_in_scope(windows, parents, name, constructor)[1]):
                    declaration, imported = candidate, imports[0]
                    reason = "nonliteral_name" if label is None else None
            rows.append((tokens[index].start, tokens[stop].end, _MAIN_SEND, "main_senders",
                         label, declaration, imported, reason))
    return rows


def _scan_occurrences(raw):
    try:
        raw.decode("utf-8")
    except UnicodeError:
        return None, "non_utf8_source"
    tokens, _, complete = _scan(raw)
    closes = _brackets(tokens) if complete else None
    if closes is None:
        return None, "unsupported_js_syntax"

    words = [token.text for token in tokens]
    parents = list(_parents(words, closes))
    blocks, class_bodies = _block_ends(words, tokens, raw, closes, parents)
    iteration_ends = _iteration_ends(words, tokens, raw, closes, parents)
    bindings, own, requires = defaultdict(list), set(), set()
    constructors, constructor_targets = defaultdict(list), set()
    for index, word in enumerate(words):
        if word in {b"const", b"import"} and parents[index] is None:
            entries, require = _declaration(words, tokens, raw, closes, index)
            for local, binding in entries:
                if binding.exported in _OPERATIONS:
                    bindings[words[local]].append(binding)
                    own.add(local)
                elif binding.exported == _WINDOW and binding.syntax == "import":
                    constructors[words[local]].append(binding)
                    constructor_targets.add(local)
            if require is not None:
                requires.add(require)

    receivers = {name: name for name in _OPERATIONS}
    for name, definitions in bindings.items():
        exported = {row.exported for row in definitions}
        if len(exported) == 1:
            receivers[name] = exported.pop()
    candidates = {}
    for index, word in enumerate(words):
        if word in receivers:
            candidate = _candidate(words, closes, index, receivers[word])
            if candidate is not None:
                candidates[index] = candidate

    shadows = _shadow_ranges(
        words, tokens, raw, closes, parents, blocks, bindings, own, candidates, requires,
        iteration_ends=iteration_ends,
    )
    indexes = {name: _shadow_index(ranges) for name, ranges in shadows.items()}
    rows = []
    for index, (opening, operation, group, computed) in candidates.items():
        name = words[index]
        previous = words[index - 1] if index else b";"
        definitions = bindings.get(name, ())
        binding = definitions[0] if len(definitions) == 1 else None
        if (previous in _PROPERTIES or _shadowed(indexes, name, index)
                or (binding and binding.syntax == "require" and index <= binding.end)):
            binding = None
        stop = closes[opening]
        label = _first_argument(tokens, stop, opening)
        if binding is None:
            reason = "unresolved_binding"
        elif computed or previous == b"new":
            reason = "unsupported_operation"
        elif label is None:
            reason = "nonliteral_name"
        else:
            reason = None
        rows.append((tokens[index].start, tokens[stop].end, operation, group, label, binding, None, reason))
    if constructors:
        rows.extend(_window_rows(
            words, tokens, raw, closes, parents, blocks, class_bodies, constructors, constructor_targets, iteration_ends,
        ))
        rows.sort(key=lambda row: row[0])
    return (tokens, rows), None


def _require_view(view):
    if type(view) is not str or view != _VIEW:
        raise PackageRefusal("LIVE_EXECUTION_PARKED")


def _member_selection(members):
    if (type(members) not in (list, tuple) or not 1 <= len(members) <= MAX_WORKFLOW_MEMBERS
            or not all(safe_member_id(name) for name in members) or len(set(members)) != len(members)):
        raise PackageRefusal("workflow_allowlist_required")
    if not all(name.endswith(JS_SUFFIXES) for name in members):
        raise PackageRefusal("unsupported_workflow_member")
    return sorted(members)


def _correspondence(table):
    main = defaultdict(list)
    renderer = defaultdict(list)
    for index, row in enumerate(table["main_handlers"]):
        main[row["operation"], row["label"]].append(index)
    for index, row in enumerate(table["renderer_channels"]):
        renderer[row["operation"], row["label"]].append(index)
    return [
        {"channel": label, "renderer_operation": operation, "renderer_rows": indices,
         "main_operation": _PEERS[operation], "main_rows": main[_PEERS[operation], label]}
        for (operation, label), indices in renderer.items() if (_PEERS[operation], label) in main
    ]


def inspect(path, *, package_sha256, members, view):
    """Inspect only the selected, caller-pinned JS members of a synthetic ASAR."""
    _require_view(view)
    selected = _member_selection(members)
    table = {"bridge_keys": [], "renderer_channels": [], "main_handlers": []}
    unresolved, opaque = [], []
    count = 0
    with reopen_package(path, package_sha256) as archive:
        _, inventory, _, integrity = parse_archive(archive)
        by_name = {member.name: member for member in inventory}
        if not set(selected) <= by_name.keys():
            raise PackageRefusal("workflow_member_missing")
        if (sum(by_name[name].length for name in selected) > MAX_WORKFLOW_BYTES
                or any(by_name[name].length > MAX_SOURCE_BYTES for name in selected)):
            raise PackageRefusal("workflow_byte_budget")
        for name in selected:
            member = by_name[name]
            extent = member.extent(archive, integrity.get(name))
            raw = archive.read(member.offset, member.length)
            if digest(raw) != extent["sha256"]:
                raise PackageRefusal("package_changed_during_read")
            result, reason = _scan_occurrences(raw)
            if reason:
                opaque.append({"member_id": name, "member_sha256": extent["sha256"], "reason": reason})
                continue
            tokens, rows = result
            count += len(rows)
            if count > MAX_FINDINGS:
                raise PackageRefusal("finding_budget")
            for start, end, operation, group, label, binding, constructor, reason in rows:
                row = {
                    "operation": operation,
                    "package_sha256": package_sha256,
                    "source": _source_location(raw, member, extent, start, end),
                }
                if binding is not None:
                    row["declaration"] = {
                        "syntax": binding.syntax,
                        "source": _source_location(
                            raw, member, extent, tokens[binding.start].start, tokens[binding.end].end,
                        ),
                    }
                if constructor is not None:
                    row["constructor_import"] = _source_location(
                        raw, member, extent, tokens[constructor.start].start, tokens[constructor.end].end,
                    )
                if reason is None:
                    if group == "main_senders":
                        row["direction"] = "main_to_renderer"
                    table.setdefault(group, []).append(dict(row, label=label))
                else:
                    unresolved.append(dict(row, reason=reason))

    table["correspondence"] = _correspondence(table)
    return {
        "schema": _SCHEMA, "view": view, "origin": "private", "input_origin": "fixture",
        "profile": "offline_fixture", "promotion": False, "status": "OK", "rc": 0,
        "live_status": "LIVE_EXECUTION_PARKED", "fact_semantics": "static_correspondence",
        "package_sha256": package_sha256, "members": selected, "ipc_table": table,
        "unresolved": unresolved, "opaque": opaque, "absent": ["runtime_execution"],
    }


_DYNAMIC = {
    "dynamic_execution", "dynamic_execution_claim", "execution_claim", "execution_observed",
    "executed_message", "executed_message_claim", "executed_message_claims", "executed_messages",
    "executed_ipc", "executed", "message_executed", "message_execution", "messages_executed",
    "observed_message", "observed_messages", "runtime_execution", "runtime_messages", "runtime_ipc",
}
_CLAIM_FIELDS = {
    "claim", "claims", "claim_type", "kind", "type", "fact_semantics", "semantics", "evidence_kind",
    "execution", "status",
}


def _claim_name(name):
    return re.sub(r"(?<=[a-z])(?=[A-Z])", "_", name).lower().replace("-", "_").replace(" ", "_")


def _guard_claims(receipt):
    pending = [(receipt, False)]
    while pending:
        value, claim_field = pending.pop()
        if type(value) is list:
            pending.extend((item, claim_field) for item in value)
        elif type(value) is str:
            if claim_field and _claim_name(value) in _DYNAMIC:
                raise PackageRefusal("dynamic_execution_claim")
        elif type(value) is dict:
            for key, claim in value.items():
                name = _claim_name(key)
                if name == "promotion" and claim is True:
                    raise PackageRefusal("promotion_forbidden")
                if name in _DYNAMIC and claim is not False and claim is not None and claim != "AUSENTE":
                    raise PackageRefusal("dynamic_execution_claim")
                if (name in {"origin", "input_origin", "profile", "view"} and type(claim) is str
                        and claim in {"live", "live_execution"}):
                    raise PackageRefusal("LIVE_EXECUTION_PARKED")
                if type(claim) in (dict, list) or name in _CLAIM_FIELDS:
                    pending.append((claim, name in _CLAIM_FIELDS))


def reopen(path, *, package_sha256, members, view, receipt_bytes, receipt_sha256):
    """Regenerate the requested view from disk and compare its canonical receipt bytes."""
    _require_view(view)
    if not is_sha256(receipt_sha256) or type(receipt_bytes) is not bytes:
        raise PackageRefusal("receipt_pin_required")
    if not 0 < len(receipt_bytes) <= MAX_JSON_BYTES or digest(receipt_bytes) != receipt_sha256:
        raise PackageRefusal("receipt_pin_mismatch")
    offered = strict_json(receipt_bytes, "malformed_receipt")
    _guard_claims(offered)
    reference = inspect(path, package_sha256=package_sha256, members=members, view=view)
    if encode_package_receipt(reference) != receipt_bytes:
        raise PackageRefusal("receipt_readback_mismatch")
    return reference
