# SPDX-License-Identifier: AGPL-3.0-only
"""Static electron-store, Zustand, Pinia, Redux and MobX wiring for caller-pinned ASAR fixtures."""

import re
from bisect import bisect_right

from factory.re_factory.kernel.profiles import MAX_JSON_BYTES, is_sha256

from ..asar import (
    MAX_HEADER_BYTES, PackageRefusal, digest, parse_archive, reopen_package, safe_member_id, strict_json,
)
from ..package import MAX_WORKFLOW_BYTES, MAX_WORKFLOW_MEMBERS, encode_package_receipt
from ..static_js import (
    JS_SUFFIXES, MAX_SOURCE_BYTES, Token, _JS_LINE_END, _JS_UNICODE_LINE_BREAK, _TOKEN,
)
from .identifier_ranges import ID_CONTINUE, ID_START

__all__ = ["PackageRefusal", "inspect", "reopen"]

_SCHEMA = "rea.electron.store_wiring/v1"
_SCOPE = {"origin": "private", "input_origin": "fixture", "profile": "offline_fixture", "promotion": False}
_LIVE_STATUS = "LIVE_EXECUTION_PARKED"
# None marks one quoted literal.
_DECLARATION_TAIL = (b"Store", b"=", b"require", b"(", None, b")", b";")
_CONSTRUCTOR = (b"new", b"Store", b"(", b"{", b"name", b":", None, b"}", b")", b";")
_MODULE = (b"'electron-store'", b'"electron-store"')
_ZUSTAND_MODULE = (b"'zustand'", b'"zustand"')
_PINIA_MODULE = (b"'pinia'", b'"pinia"')
_REDUX_MODULE = (b"'@reduxjs/toolkit'", b'"@reduxjs/toolkit"')
_MOBX_MODULE = (b"'mobx'", b'"mobx"')
# A const binding needs a name that no parse mode reserves, and that differs from Store and
# require, the names the declaration and the constructor read. Every name is compared in its
# decoded form.
_KEYWORDS = frozenset("""
await break case catch class const continue debugger default delete do else enum export extends
false finally for function if import in instanceof let new null return super switch this throw
true try typeof var void while with yield implements interface package private protected public
static eval arguments
""".split())
_RESERVED = _KEYWORDS | {"Store", "require"}
# A slash opens a regular expression literal after a reserved word. The four that name a
# value end an operand as a name does.
_BEFORE_REGEX = _KEYWORDS - {"false", "null", "this", "true"}
# The keyword before the parenthesized head of a statement. A regular expression literal may
# open the statement that follows the head, and the expression of a for head follows of.
_HEADS = (b"for", b"if", b"switch", b"while", b"with", b"catch")
# The tokens after which a brace opens a block. A statement also starts after a block. The
# brace itself is no closer, so it marks a block among the groups of the statement.
_BLOCK = b"{"
_BLOCKS = (b";", b"{", b"}", b"do", b"else", b"finally", b"try")
_OPENERS = {b"(": b")", b"[": b"]", b"{": b"}"}
_CLOSERS = frozenset(_OPENERS.values())
_LIMIT = min(MAX_SOURCE_BYTES, MAX_HEADER_BYTES)
# A template literal substituted this deeply leaves the member unsupported.
_MAX_TEMPLATE_NESTING = 32
# UTF-8 spellings of ECMAScript whitespace and line terminators outside ASCII.
_JS_UNICODE_SPACE = re.compile(
    rb"\xc2\xa0|\xe1\x9a\x80|\xe2\x80[\x80-\x8a\xaf]|\xe2\x81\x9f|\xe3\x80\x80|\xef\xbb\xbf|"
    + _JS_UNICODE_LINE_BREAK.pattern
)
# Every whitespace and line terminator of ECMAScript.
_JS_SPACE = re.compile(rb"[\t\n\x0b\x0c\r ]+|" + _JS_UNICODE_SPACE.pattern)
# UTF-8 spellings of the line separator and the paragraph separator.
_SEPARATORS = (b"\xe2\x80\xa8", b"\xe2\x80\xa9")
# A backslash followed by CRLF consumes both bytes before scanning the next character.
_STRING_TOKEN = re.compile(
    rb"""(?P<string>"(?:[^"\\\r\n]|\\(?:\r\n|[\s\S]))*"|'(?:[^'\\\r\n]|\\(?:\r\n|[\s\S]))*')"""
)
_ESCAPE = re.compile(r"\\(?:u\{[0-9a-fA-F]+\}|u[0-9a-fA-F]{4}|x[0-9a-fA-F]{2}|\r\n|[\s\S])")
_CONTROL = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v", "0": "\0"}
_ASCII_NAME = re.compile(rb"[A-Za-z_$][A-Za-z0-9_$]*")
_ASCII_PART = re.compile(rb"[A-Za-z0-9_$]*")
_IDENTIFIER_ESCAPE = re.compile(rb"\\u(?:\{(?P<code>[0-9a-fA-F]+)\}|(?P<unit>[0-9a-fA-F]{4}))")


def _digits(characters):
    """Return digits of a class, with one separator allowed between each pair."""
    return b"[" + characters + b"](?:_?[" + characters + b"])*"


_INTEGER = rb"(?:0|[1-9](?:_?[0-9])*)"
_EXPONENT = rb"(?:[eE][+-]?" + _digits(b"0-9") + rb")?"
# A NumericLiteral of strict code: no legacy octal and no decimal integer with a leading zero.
# The shared byte lexer reads any word that a digit begins.
_NUMBER = re.compile(
    b"0[bB]" + _digits(b"01") + b"n?|0[oO]" + _digits(b"0-7") + b"n?|0[xX]" + _digits(b"0-9a-fA-F") + b"n?"
    + b"|" + _INTEGER + b"n"
    + b"|" + _INTEGER + rb"(?:\.(?:" + _digits(b"0-9") + rb")?)?" + _EXPONENT
    + rb"|\." + _digits(b"0-9") + _EXPONENT
)
_NUMBER_LEAD = re.compile(rb"[0-9]|\.[0-9]")
# The bytes that begin an IdentifierName: the dollar sign, the underscore, a letter, the
# backslash of an escape, or a byte of a code point outside ASCII.
_NAME_LEADS = (
    frozenset(b"_$\\") | set(range(0x41, 0x5B)) | set(range(0x61, 0x7B)) | set(range(0x80, 0x100))
)


class _Unsupported(Exception):
    """The member holds no recognized form."""


def _is_head(char):
    """Tell whether a code point read from an escape or from UTF-8 starts an IdentifierName."""
    return char in "_$" or bisect_right(ID_START, ord(char)) % 2 == 1


def _is_part(char):
    """Tell whether a code point read from an escape or from UTF-8 continues an IdentifierName."""
    return char in "_$\u200c\u200d" or bisect_right(ID_CONTINUE, ord(char)) % 2 == 1


def _utf8(raw, position):
    """Return the end and the code point of the UTF-8 sequence at position."""
    lead = raw[position]
    width = 2 if lead < 0xE0 else 3 if lead < 0xF0 else 4
    return position + width, raw[position:position + width].decode()


def _escaped(raw, position):
    """Return the end and the code point of the identifier escape at position, or None."""
    match = _IDENTIFIER_ESCAPE.match(raw, position)
    if match is None:
        return None
    digits = (match[1] or match[2]).lstrip(b"0")
    if len(digits) > 6:
        return None
    value = int(digits or b"0", 16)
    return (match.end(), chr(value)) if value <= 0x10FFFF else None


def _name_tail(raw, position, parts):
    """Extend the parts of an IdentifierName from position. Return its end, or None."""
    while position < len(raw):
        lead = raw[position]
        if lead == 0x5C:
            # An escape stands for one identifier part.
            found = _escaped(raw, position)
            if found is None or not _is_part(found[1]):
                return None
            position = found[0]
            parts.append(found[1])
        elif lead < 0x80:
            match = _ASCII_PART.match(raw, position)
            if not match[0]:
                return position
            parts.append(match[0].decode())
            position = match.end()
        elif lead < 0xC2:
            return None
        else:
            end, char = _utf8(raw, position)
            # A code point that continues no name ends the name before it.
            if not _is_part(char):
                return position
            position = end
            parts.append(char)
    return position


def _scan_name(raw, position):
    """Return the end and the decoded name of the IdentifierName at position, or None."""
    lead = raw[position]
    parts = []
    if lead == 0x5C:
        found = _escaped(raw, position)
    elif lead >= 0x80:
        found = _utf8(raw, position) if lead >= 0xC2 else None
    else:
        match = _ASCII_NAME.match(raw, position)
        if match is None:
            return None
        parts.append(match[0].decode())
        position = match.end()
        # An ASCII name ends unless an escape or a code point outside ASCII continues it.
        if not (position < len(raw) and (raw[position] >= 0x80 or raw[position] == 0x5C)):
            return position, parts[0]
        found = None
    if found is not None:
        if not _is_head(found[1]):
            return None
        position = found[0]
        parts.append(found[1])
    end = _name_tail(raw, position, parts)
    return None if end is None else (end, "".join(parts))


def _line_break(raw, position):
    """Tell whether a line terminator starts at position."""
    return raw[position:position + 1] in (b"\r", b"\n") or raw.startswith(_SEPARATORS, position)


def _regular_expression(raw, start):
    """Return the end of the regular expression literal at start, with its flags."""
    position, in_class = start + 1, False
    while position < len(raw):
        lead = raw[position]
        if lead == 0x5C:
            # A backslash quotes the next character. No line terminator follows it.
            if _line_break(raw, position + 1):
                break
            position += 2
        elif _line_break(raw, position):
            break
        elif lead == 0x5B:
            in_class, position = True, position + 1
        elif lead == 0x5D:
            in_class, position = False, position + 1
        elif lead == 0x2F and not in_class:
            # The flags are identifier parts.
            parts = []
            end = _name_tail(raw, position + 1, parts)
            if end is not None:
                return end
            break
        else:
            position += 1
    # The literal does not end on its line.
    raise _Unsupported


class _Tokens:
    """Reader of the value tokens of one member. Whitespace and comments are skipped.

    A template literal, with its substituted expressions, and a regular expression
    literal are each one token, so the brackets and quotes inside them are not read.
    """

    def __init__(self, raw, position):
        self.raw, self.position = raw, position
        self.previous = None  # The last value token read. None also opens a substituted expression.
        self.nesting = 0  # Template literals being read.
        # The closer of each group of the statement, the keyword of a statement head, or
        # the brace that marks a block.
        self.groups = []
        self.after_head = False  # The last token closed a statement head or a block.

    def _skip(self):
        """Leave the position at the next token."""
        raw = self.raw
        while self.position < len(raw):
            space = _JS_SPACE.match(raw, self.position)
            if space is not None:
                self.position = space.end()
            elif not raw.startswith(b"//", self.position):
                if not raw.startswith(b"/*", self.position):
                    return
                # The shared byte lexer reads no comment that does not end.
                end = raw.find(b"*/", self.position + 2)
                if end < 0:
                    raise _Unsupported
                self.position = end + 2
            else:
                # The shared byte lexer stops line comments at CR/LF. JavaScript also
                # ends them at Unicode line and paragraph separators.
                line_break = _JS_LINE_END.search(raw, self.position + 2)
                self.position = len(raw) if line_break is None else line_break.end()

    def _regex_allowed(self):
        """Tell whether a slash opens a regular expression literal, and does not divide.

        It does unless the previous token ends an operand: a name that is not a reserved
        word, a number, a string, a template, a regular expression or a closing bracket.
        It also does where a statement starts: after the keyword of a statement head,
        after the head itself, after a block, and after of in the head of a for statement.
        """
        if self.after_head:
            return True
        previous = self.previous
        if previous is None:
            return True
        text = previous.text
        if text == b"of" and self.groups[-1:] == [b"for"]:
            return True
        lead = text[0]
        if text in (b"++", b"--"):
            # The increment and the decrement of an operand leave room for a division.
            return False
        if lead >= 0x80 or lead in b"\\'`\"0123456789" or text[:1] == b"." and text[1:2].isdigit():
            return False
        if lead == 0x2F:
            return len(text) == 1
        if text in _CLOSERS:
            return False
        if lead in _NAME_LEADS:
            return text.decode() in _BEFORE_REGEX
        return True

    def _read(self):
        """Return the next value token, or None at the end of the member."""
        self._skip()
        raw, start = self.raw, self.position
        if start >= len(raw):
            return None
        lead = raw[start]
        if lead in b"'\"":
            match = _STRING_TOKEN.match(raw, start)
            if match is None:
                raise _Unsupported
            end = match.end()
        elif lead == 0x60:
            end = self._template(start)
        elif lead == 0x2F:
            # The shared byte lexer reads no slash.
            if not self._regex_allowed():
                self.position = start + 1
                return Token(b"/", start, start + 1)
            end = _regular_expression(raw, start)
        elif _NUMBER_LEAD.match(raw, start):
            # A number ends where no name, no digit and no other number begins.
            match = _NUMBER.match(raw, start)
            if (match is None or _ASCII_PART.match(raw, match.end())[0]
                    or _NUMBER_LEAD.match(raw, match.end())):
                raise _Unsupported
            end = match.end()
        elif lead >= 0x80 or lead in _NAME_LEADS:
            name = _scan_name(raw, start)
            if name is None:
                raise _Unsupported
            end = name[0]
        else:
            match = _TOKEN.match(raw, start)
            if match is None:
                raise _Unsupported
            end = match.end()
            # Two adjacent pluses or minuses are one increment or decrement. The shared
            # lexer reads them separately.
            if match[0] in (b"+", b"-") and self.previous is not None and self.previous.end == start:
                if self.previous.text == match[0]:
                    start = self.previous.start
                    end = start + 2
        self.position = end
        return Token(raw[start:end], start, end)

    def _template(self, start):
        """Return the end of the template literal at start, after its substituted expressions."""
        if self.nesting == _MAX_TEMPLATE_NESTING:
            raise _Unsupported
        self.nesting += 1
        raw, position = self.raw, start + 1
        try:
            while position < len(raw):
                lead = raw[position]
                if lead == 0x60:
                    return position + 1
                if lead == 0x5C:
                    # An escape, or a line continuation, which CRLF spells with two bytes.
                    position += 3 if raw.startswith(b"\r\n", position + 1) else 2
                elif raw.startswith(b"${", position):
                    self.position = position + 2
                    position = self._substitution()
                else:
                    position += 1
        finally:
            self.nesting -= 1
        raise _Unsupported

    def _substitution(self):
        """Return the position after the closing brace of the substituted expression."""
        self.previous, self.after_head = None, False
        stack = []  # The expected closer of each group of the expression.
        while True:
            token = self._read()
            if token is None:
                raise _Unsupported
            self.previous = token
            text = token.text
            if text in _OPENERS:
                stack.append(_OPENERS[text])
            elif text in _CLOSERS:
                # A closer of another kind leaves the expression unknown. With no group
                # open, the brace closes the substitution.
                if text != (stack[-1] if stack else b"}"):
                    raise _Unsupported
                if not stack:
                    return self.position
                stack.pop()
            elif text == b";" and not stack:
                raise _Unsupported

    def take(self, *expected):
        """Return the next value token. Expected None also accepts the end of the member."""
        token = self._read()
        if token is None:
            if None not in expected:
                raise _Unsupported
            return None
        self._follow(token)
        self.previous = token
        if expected and None not in expected and token.text not in expected:
            raise _Unsupported
        return token

    def _follow(self, token):
        """Follow the groups of the statement for the reading of the slash after the next token.

        A group holds its closer. The parenthesis after the keyword of a statement head
        holds that keyword, and a block holds the brace, which is no closer: a statement
        starts after the token that closes either of them.
        """
        text, at_statement = token.text, self.after_head
        self.after_head = False
        if text not in _OPENERS:
            if self.groups:
                top = self.groups[-1]
                # The parenthesis of a statement head and the brace of a block close as
                # their kind, and leave a statement start.
                if top == text or text == b")" and top in _HEADS or text == b"}" and top == _BLOCK:
                    self.after_head = self.groups.pop() != text
            return
        before = None if self.previous is None else self.previous.text
        if text == b"(":
            self.groups.append(before if before in _HEADS else b")")
        elif text == b"{":
            # A statement, and not the body of a function, opens a block. The end of a
            # function body is no statement start: a function expression may be divided.
            block = at_statement or before is None or before in _BLOCKS
            self.groups.append(_BLOCK if block else b"}")
        else:
            self.groups.append(b"]")

    def name(self):
        """Return the next value token with its decoded IdentifierName."""
        self._skip()
        found = _scan_name(self.raw, self.position) if self.position < len(self.raw) else None
        if found is None:
            raise _Unsupported
        token = Token(self.raw[self.position:found[0]], self.position, found[0])
        self.position, self.previous = found[0], token
        return token, found[1]

    def finished(self):
        """Tell whether only whitespace and comments remain of the member."""
        self._skip()
        return self.position >= len(self.raw)


def _require_scope(origin, input_origin, profile, promotion):
    if promotion is not False:
        raise PackageRefusal("promotion_forbidden")
    for name, value in (("origin", origin), ("input_origin", input_origin), ("profile", profile)):
        if type(value) is not str or value != _SCOPE[name]:
            raise PackageRefusal(_LIVE_STATUS)


def _member_selection(workflow_members):
    if (type(workflow_members) not in (list, tuple)
            or not 1 <= len(workflow_members) <= MAX_WORKFLOW_MEMBERS
            or not all(safe_member_id(name) for name in workflow_members)
            or len(set(workflow_members)) != len(workflow_members)):
        raise PackageRefusal("workflow_allowlist_required")
    if not all(name.endswith(JS_SUFFIXES) for name in workflow_members):
        raise PackageRefusal("unsupported_workflow_member")
    return sorted(workflow_members)


def _escape_code_point(match):
    """Validate an escape and return its code point for numeric forms."""
    escape = match[0][1:]
    if escape.startswith(("u", "x")) and len(escape) > 1:
        digits = escape[2:-1] if escape.startswith("u{") else escape[1:]
        digits = digits.lstrip("0")
        if len(digits) > 6:
            raise ValueError
        code_point = int(digits or "0", 16)
        if code_point > 0x10FFFF:
            raise ValueError
        return code_point
    end = match.end()
    if escape in "ux123456789" or (escape == "0" and end < len(match.string)
                                  and match.string[end] in "0123456789"):
        raise ValueError
    return None


def _unescape(match):
    code_point = _escape_code_point(match)
    if code_point is not None:
        return chr(code_point)
    escape = match[0][1:]
    if escape in ("\r\n", "\r", "\n", "\u2028", "\u2029"):
        return ""
    return _CONTROL.get(escape, escape)


def _has_valid_escapes(token):
    """Check a quoted set value's escapes without assembling its decoded value."""
    try:
        for match in _ESCAPE.finditer(token.text[1:-1].decode("utf-8")):
            _escape_code_point(match)
    except ValueError:
        return False
    return True


def _literal_value(token):
    if token is None or token.text[:1] not in (b"'", b'"'):
        return None
    try:
        value = _ESCAPE.sub(_unescape, token.text[1:-1].decode("utf-8"))
        # Combine UTF-16 surrogate pairs and leave unrepresentable values unresolved.
        return value.encode("utf-16-le", "surrogatepass").decode("utf-16-le")
    except ValueError:
        return None


def _is_quoted(token):
    return token.text[:1] in (b"'", b'"')


def _read(tokens, form):
    """Take the tokens of a form in order and return its quoted literals."""
    literals = []
    for expected in form:
        token = tokens.take() if expected is None else tokens.take(expected)
        if expected is None:
            if not _is_quoted(token):
                raise _Unsupported
            literals.append(token)
    return literals


def _set_call(tokens, binding):
    """Return the quoted key and value tokens of the call after a bound constructor.

    None means no call, or a call of set on the bound name whose key or value is not one
    quoted literal. Any other statement refuses the member: only a call declares nothing
    that could shadow a name. So does a call whose delimiters do not match, because the
    extent of its statement is then unknown.
    """
    if tokens.finished():
        return None
    chain = [tokens.name()[1]]
    links = []
    # The method of the call is the last name before the opening parenthesis. Names before
    # it are the receiver, and a receiver of several names is another receiver.
    while True:
        link = tokens.take(b"(", b".", b"?.")
        if link.text == b"(":
            break
        links.append(link.text)
        chain.append(tokens.name()[1])
    if chain[-1] != "set":
        raise _Unsupported
    stack, interior = [b")"], []  # Expected closers; four tokens separate one key and one value.
    while True:
        token = tokens.take()
        if token.text in _OPENERS:
            stack.append(_OPENERS[token.text])
        elif token.text in _CLOSERS:
            if token.text != stack[-1]:
                raise _Unsupported
            stack.pop()
            if not stack:
                break
        elif token.text == b";" and len(stack) == 1:
            raise _Unsupported
        if len(interior) < 4:
            interior.append(token)
    tokens.take(b";")
    if tokens.take(None) is not None:
        raise _Unsupported
    if (chain != [binding, "set"] or links != [b"."] or len(interior) != 3
            or interior[1].text != b"," or not all(map(_is_quoted, (interior[0], interior[2])))):
        return None
    return interior[0], interior[2]


def _member_tokens(raw):
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        raise _Unsupported from None
    # JavaScript reads "#!" as a comment only in the first two bytes of the member. It ends at
    # the first line terminator, including the Unicode separators; a backslash continues nothing.
    position = 0
    if raw.startswith(b"#!"):
        line_break = _JS_LINE_END.search(raw, 2)
        position = len(raw) if line_break is None else line_break.end()
    return _Tokens(raw, position)


def _sequence(tokens):
    """Return the store-name token, its value and the key token and its value, or None.

    A member is one of two top-level forms, each with whitespace and comments anywhere:
        const Store=require('electron-store'); new Store({name:S});
        const Store=require('electron-store'); const ID=new Store({name:S}); ID.set(K,V);
    ID is one IdentifierName that no parse mode reserves and that differs from Store and
    require. A binding and a receiver are one name when their escapes decode alike.
    The second form may end after its constructor. Its last statement may also be any
    other call of set, which reports the store name and leaves the key unresolved.
    """
    key = key_value = None
    try:
        if _read(tokens, _DECLARATION_TAIL)[0].text not in _MODULE:
            raise _Unsupported
        head = tokens.take()
        if head.text == b"new":
            name = _read(tokens, _CONSTRUCTOR[1:])[0]
            if tokens.take(None) is not None:
                raise _Unsupported
        elif head.text == b"const":
            binding = tokens.name()
            if binding[1] in _RESERVED:
                raise _Unsupported
            tokens.take(b"=")
            name = _read(tokens, _CONSTRUCTOR)[0]
            call = _set_call(tokens, binding[1])
            # Only the key must decode to scalar text, since the receipt does not store the value.
            if call is not None and _has_valid_escapes(call[1]):
                key, _ = call
                key_value = _literal_value(key)
        else:
            raise _Unsupported
    except _Unsupported:
        return None
    value = _literal_value(name)
    if value is None:
        return None
    return name, value, key if key_value is not None else None, key_value


def _store_import_sequence(tokens, import_head, *, is_mjs):
    """Read the rest of a single named import followed by one store declaration."""
    raw = tokens.raw
    literal, value = None, None
    try:
        tokens.take(b"{")
        specifier, local = tokens.name()
        if is_mjs and specifier.text == b"defineStore":
            tokens.take(b"}")
            kind = "pinia_define_store"
            module = _PINIA_MODULE
        elif is_mjs and specifier.text == b"configureStore":
            tokens.take(b"}")
            kind = "redux_configure_store"
            module = _REDUX_MODULE
        elif is_mjs and specifier.text == b"observable":
            tokens.take(b"}")
            kind = "mobx_observable"
            module = _MOBX_MODULE
        elif local == "create":
            if tokens.take(b"}", b"as").text == b"as":
                _, local = tokens.name()
                tokens.take(b"}")
            kind = "zustand_create"
            module = _ZUSTAND_MODULE
        else:
            raise _Unsupported
        tokens.take(b"from")
        tokens.take(*module)
        import_end = tokens.take(b";").end

        if kind != "redux_configure_store":
            tokens.take(b"export")
        tokens.take(b"const")
        binding, store = tokens.name()
        if kind == "mobx_observable" and binding.text != b"prefs":
            raise _Unsupported
        if local in _KEYWORDS or store in _KEYWORDS or store == local:
            raise _Unsupported
        tokens.take(b"=")
        callee, called_name = tokens.name()
        if called_name != local or (kind != "zustand_create" and callee.text != specifier.text):
            raise _Unsupported
        tokens.take(b"(")
        if kind == "pinia_define_store":
            literal, = _read(tokens, (None, b",", b"{", b"}"))
            value = _literal_value(literal)
            if value is None:
                raise _Unsupported
        elif kind == "zustand_create":
            tokens.take(b"(")
            params_end = tokens.take(b")").end
            arrow = tokens.take(b"=>")
            if _JS_LINE_END.search(raw, params_end, arrow.start):
                raise _Unsupported
            _read(tokens, (b"(", b"{", b"}", b")"))
        else:
            _read(tokens, (b"{", b"}"))
        call_end = tokens.take(b")").end
        tokens.take(b";")
        if not tokens.finished():
            raise _Unsupported
    except _Unsupported:
        return None
    return (
        kind,
        store,
        Token(raw[import_head.start:import_end], import_head.start, import_end),
        Token(raw[callee.start:call_end], callee.start, call_end),
        literal,
        value,
    )


def _span(archive, member, token):
    """Read the cited bytes again from the archive and return their member-relative span."""
    cited = archive.read(member.offset + token.start, token.end - token.start)
    if cited != token.text:
        raise PackageRefusal("package_changed_during_read")
    return {"start": token.start, "end": token.end, "sha256": digest(cited)}


def _read_fixture(path, package_sha256, selected):
    rows = []
    with reopen_package(path, package_sha256) as archive:
        _, inventory, _, integrity = parse_archive(archive)
        by_name = {member.name: member for member in inventory}
        if not set(selected) <= by_name.keys():
            raise PackageRefusal("workflow_member_missing")
        members = [by_name[name] for name in selected]
        if (any(member.length > _LIMIT for member in members)
                or sum(member.length for member in members) > MAX_WORKFLOW_BYTES):
            raise PackageRefusal("workflow_byte_budget")

        for member in members:
            extent = member.extent(archive, integrity.get(member.name))
            raw = archive.read(member.offset, member.length)
            if digest(raw) != extent["sha256"]:
                raise PackageRefusal("package_changed_during_read")
            try:
                tokens = _member_tokens(raw)
                head = tokens.take(b"const", b"import")
            except _Unsupported:
                continue
            if head.text == b"import":
                if not member.name.endswith((".js", ".mjs")):
                    continue
                wiring = _store_import_sequence(tokens, head, is_mjs=member.name.endswith(".mjs"))
                if wiring is None:
                    continue
                kind, store, import_span, call_span, literal, value = wiring
                row = {
                    "member_id": member.name,
                    "member_sha256": extent["sha256"],
                    "kind": kind,
                    "store_name": store,
                }
                if literal is not None:
                    row["literal_value"] = value
                row.update({
                    "import_span": _span(archive, member, import_span),
                    "call_span": _span(archive, member, call_span),
                })
                if literal is not None:
                    row["span"] = _span(archive, member, literal)
                rows.append(row)
                continue
            result = _sequence(tokens)
            if result is None:
                continue
            token, value, key, key_value = result
            rows.append({
                "member_id": member.name,
                "member_sha256": extent["sha256"],
                "literal_value": value,
                "span": _span(archive, member, token),
            })
            if key is not None:
                rows.append({
                    "member_id": member.name,
                    "member_sha256": extent["sha256"],
                    "kind": "set_key",
                    "store_name": value,
                    "literal_value": key_value,
                    "span": _span(archive, member, key),
                })

    return {
        "schema": _SCHEMA, **_SCOPE, "status": "OK", "rc": 0, "live_status": _LIVE_STATUS,
        "package_sha256": package_sha256, "workflow_members": selected, "rows": rows,
    }


def inspect(path, *, package_sha256, workflow_members, origin, input_origin, profile, promotion):
    """Read a pinned fixture and return half-open wiring spans relative to each member."""
    _require_scope(origin, input_origin, profile, promotion)
    receipt = _read_fixture(path, package_sha256, _member_selection(workflow_members))
    if len(encode_package_receipt(receipt)) > MAX_JSON_BYTES:
        raise PackageRefusal("receipt_byte_budget")
    return receipt


def reopen(
    path, *, package_sha256, workflow_members, origin, input_origin, profile, promotion,
    receipt_bytes, receipt_sha256,
):
    """Verify a canonical receipt against independently reopened archive bytes and scope."""
    _require_scope(origin, input_origin, profile, promotion)
    if type(receipt_bytes) is not bytes or not is_sha256(receipt_sha256):
        raise PackageRefusal("receipt_pin_required")
    if not 0 < len(receipt_bytes) <= MAX_JSON_BYTES or digest(receipt_bytes) != receipt_sha256:
        raise PackageRefusal("receipt_pin_mismatch")
    offered = strict_json(receipt_bytes, "malformed_receipt")
    if type(offered) is not dict:
        raise PackageRefusal("malformed_receipt")
    _require_scope(offered.get("origin"), offered.get("input_origin"), offered.get("profile"),
                   offered.get("promotion"))

    reference = _read_fixture(path, package_sha256, _member_selection(workflow_members))
    if encode_package_receipt(reference) != receipt_bytes:
        raise PackageRefusal("receipt_readback_mismatch")
    return reference
