# SPDX-License-Identifier: AGPL-3.0-only
"""Byte-level controls for offline electron-store, Zustand, Pinia, Redux and MobX wiring."""

import copy
import json
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from ..package import encode_package_receipt
from ..static_js import MAX_SOURCE_BYTES
from ..test_package import pack
from . import PackageRefusal, inspect, reopen

HERE = Path(__file__).resolve().parent
MEMBER = "private/workflow.js"
OUTSIDE = "private/unselected.js"
SCOPE = {"origin": "private", "input_origin": "fixture", "profile": "offline_fixture", "promotion": False}
DECLARATION = b"const Store=require('electron-store');"
CONSTRUCTOR = b"new Store({name:'prefs'});"
PAIR = DECLARATION + b"\n" + CONSTRUCTOR
HASHBANG = b"#!/usr/bin/env node\n"
ZUSTAND_IMPORT = b"import {create} from 'zustand';"
ZUSTAND_CALL = b"create(()=>({}))"
ZUSTAND_EXPORT = b"export const useStore=" + ZUSTAND_CALL + b";"
ZUSTAND = ZUSTAND_IMPORT + b"\n" + ZUSTAND_EXPORT
PINIA_MEMBER = "private/counter.mjs"
PINIA_IMPORT = b"import {defineStore} from 'pinia';"
PINIA_ID = b"'counter'"
PINIA_CALL = b"defineStore(" + PINIA_ID + b", {})"
PINIA_EXPORT = b"export const useCounter = " + PINIA_CALL + b";"
PINIA = PINIA_IMPORT + b"\n" + PINIA_EXPORT
REDUX_MEMBER = "private/store.mjs"
REDUX_IMPORT = b"import { configureStore } from '@reduxjs/toolkit';"
REDUX_CALL = b"configureStore({})"
REDUX_DECLARATION = b"const store = " + REDUX_CALL + b";"
REDUX = REDUX_IMPORT + b"\n" + REDUX_DECLARATION
MOBX_MEMBER = "private/prefs.mjs"
MOBX_IMPORT = b"import { observable } from 'mobx';"
MOBX_CALL = b"observable({})"
MOBX = MOBX_IMPORT + b" export const prefs = " + MOBX_CALL + b";"
UNIT = "MOBX_OBSERVABLE_IMPORT_B29"
TESTS_CMD = (
    "systemd-run --user --scope -p MemoryHigh=6G -p MemoryMax=8G -p MemorySwapMax=0 -- timeout 119s env "
    'TMPDIR="$PWD/components/video-rea/binary/electron/store_wiring" PYTHONPATH=components/video-rea '
    "python3 -B -m unittest -v binary.electron.store_wiring.test_constructor"
)
B28_UNIT = "REDUX_CONFIGURE_STORE_IMPORT_B28"
B28_UNIT_RESULT_SHA256 = "31f8e8521da5eb92dc4d53ffdeeb238e47b5d1a106fcb00b1229d7d9fe8cfbc5"
B27_UNIT = "PINIA_LITERAL_STORE_ID_B27"
B27_UNIT_RESULT_SHA256 = "5dbd36fa93c061ccdc7dd8bd1a834510c4f356db8a1ed5342017702ff672a92f"
B26_UNIT = "ELECTRON_ZUSTAND_CREATE_BINDING_B26"
B26_UNIT_RESULT_SHA256 = "8a76075d9d7f1a55d25a4556d65f24b2daeb03315ff05a03cdce4c62bc99d316"
IDENTIFIER_UNIT = "STORE_IDENTIFIER_TABLE_PARITY_B21"
IDENTIFIER_UNIT_RESULT_SHA256 = "c36628c9f4947fd73d26d5d684a1ab65204382b3a96d5337ab15b2e48e6e9f70"
VALUE_UNIT = "STORE_VALUE_ESCAPE_SYNTAX_B21"
# Canonical encoding of UNIT_RESULT.json as committed for the value unit in 11574fa90.
VALUE_UNIT_RESULT_SHA256 = "c5dcd7f82cb464d5b5198b79f29b4fa75b532a9910cf27d7ae32906d6a5fde0c"
IDENTIFIER_TABLE_SHA256 = "f49d91b3bc7f65abcde252f3d87befe953f63e713aa5d04b2a0c8642a099926d"
B20_UNIT = "ELECTRON_STORE_LITERAL_SET_KEY_B20"
# Canonical encoding of UNIT_RESULT.json as committed for B20 in 0ebb97536.
B20_UNIT_RESULT_SHA256 = "7e98bda77de97e576ed0c2cdfeeca5eb4a482cd24bb5b2f53c19ded9bd77b45d"
B19_UNIT = "STORE_HASHBANG_LITERAL_SPAN_B19"
# Canonical encoding of UNIT_RESULT.json as committed for B19 in 09847d282.
B19_UNIT_RESULT_SHA256 = "de059ac7bd950094b2cec6e3486fee1e53b08f6335f05b1ea4a76be1c51dd448"
B18_UNIT = "ELECTRON_STORE_CONSTRUCTOR_SPAN_B18"
# Canonical encoding of UNIT_RESULT.json as committed for B18 in cc7c68325.
B18_UNIT_RESULT_SHA256 = "d9fb75bd8048bcdabbc7ae8fee7c79c4940c442356278e8bdced2871bda05b5f"
# Receipts of constructor-only members, as the B18 and B19 records measured them.
CONSTRUCTOR_ONLY_RECEIPTS = {
    "baseline": "ac304c3ef606789ba5a0ae916f86b0913c34b26a40defed8435509a9d6a91cfe",
    "leading_hashbang": "bba44c4b3b583fe3c077be05e1906db6f60418941a7cb47163310eaeeabbcd2a",
    "leading_bom": "2c461677a718289545105b25ab08dd3097a8e3253b02ac89ea3b2292b4a5b87d",
    "nbsp_between_tokens": "a76e3db9a0d6b10614099f3db7565ddc28bdc358d655d0238c6ea9bb47283a64",
    "crlf_continuation": "445cc43e8b3c038dc9790cc0b9eb233f132b1eb092f8141369db40f491efc582",
}
# V8 rejects each name as a const binding in strict code or in module code.
RESERVED_NAMES = ("""await break case catch class const continue debugger default delete do else enum
export extends false finally for function if import in instanceof let new null return super switch
this throw true try typeof var void while with yield implements interface package private protected
public static eval arguments""").split()
def bound(identifier=b"prefs", store=b"'prefs'"):
    """The constructor bound to a name. store is its quoted store name."""
    return DECLARATION + b" const " + identifier + b"=new Store({name:" + store + b"});"


def set_key(identifier=b"prefs", store=b"'prefs'", key=b"'theme'", value=b"'dark'"):
    """The bound constructor and its call. key and value are quoted literals."""
    return bound(identifier, store) + b" " + identifier + b".set(" + key + b"," + value + b");"


def call_on(binding, receiver):
    """The constructor bound to binding and a call of set on receiver, each in its own spelling."""
    return bound(binding) + b" " + receiver + b".set('theme','dark');"


# The call of the plan row on the default binding.
CALL = b"prefs.set('theme','dark');"


# (identifier, store, store value, key, key value, value, value value). The literals differ pairwise.
VARIATIONS = {
    "underscore_dollar": (b"_cfg$", b"'cfg$'", "cfg$", b"'win.bounds'", "win.bounds", b"'#000'", "#000"),
    "digits_and_case": (b"PREFS2", b'"P-electron"', "P-electron", b'"Zulu"', "Zulu", b'"alpha"', "alpha"),
    "set_and_name_are_plain_names": (b"set", b"'name'", "name", b"'set'", "set", b"'get'", "get"),
    "contextual_keywords": (b"async", b"'of'", "of", b"'from'", "from", b"'target'", "target"),
    "escaped": (
        b"escaped", rb"'\x63\x6f\x6e\x66\x69\x67'", "config", rb'"\u006bey \xe9"', "key é",
        rb"'v\x61l'", "val",
    ),
    "surrogate_pair": (b"s", b"'st'", "st", rb'"\uD83D\uDE00"', "\U0001F600", rb"'\u00a1'", "¡"),
    "one_character": (b"x", b"'a'", "a", b'"b"', "b", b"'c'", "c"),
    "long": (b"window_bounds_state_store", b"'store.v2.local'", "store.v2.local",
             b"'window.bounds'", "window.bounds", b"'960x540'", "960x540"),
    "non_ascii": ("\u03c0".encode(), b"'pi'", "pi", b"'rho'", "rho", b"'mu'", "mu"),
}
# (binding, receiver). Each pair is one ECMAScript IdentifierName in two spellings.
SAME_NAME = {
    "escaped_binding": (rb"pref\u0073", b"prefs"),
    "escaped_receiver": (b"prefs", rb"p\u0072efs"),
    "different_escapes": (rb"\u0070refs", rb"p\u0072efs"),
    "braced_and_unit_escapes": (rb"\u{70}refs", rb"\u{70}\u0072\u0065f\u0073"),
    "leading_zeros_in_braces": (rb"\u{00070}refs", rb"\u0070refs"),
    "non_ascii": ("\u03c0".encode(), rb"\u03c0"),
    "non_ascii_escapes": (rb"\u{3c9}", "\u03c9".encode()),
    "latin_with_accent": ("caf\xe9".encode(), rb"caf\u00e9"),
    "non_bmp": ("\U00010400".encode(), rb"\u{10400}"),
    "join_control": (rb"a\u200Cb", "a\u200cb".encode()),
    "escaped_signs": (rb"\u005Fcfg\u0024", b"_cfg$"),
    "middle_dot": ("a\u00b7b".encode(), rb"a\u00b7b"),
    "combining_mark_and_digit": (rb"cfg\u0301\u0032", "cfg\u03012".encode()),
}
# (binding, receiver). The escapes decode to two different names, so the receiver is another.
OTHER_NAMES = {
    "another_escaped_name": (rb"pref\u0073", b"preft"),
    "one_escape_moved": (rb"p\u0072efs", rb"p\u0072eft"),
    "decomposed_lookalike": ("caf\xe9".encode(), "cafe\u0301".encode()),
    "case_of_a_non_ascii_letter": ("\u03c0".encode(), "\u03a0".encode()),
    "kelvin_sign": (b"kstore", "\u212astore".encode()),
    "join_control_missing": (rb"a\u200Cb", b"ab"),
}
# (binding, receiver). At least one spelling is no IdentifierName, or the binding decodes to a
# name that no parse mode reserves or to Store or require, which the declaration cannot rebind.
INVALID_NAMES = {
    "escaped_if": (rb"\u0069f", rb"\u0069f"),
    "escaped_null": (rb"n\u0075ll", b"nul"),
    "escaped_store": (rb"\u{53}tore", b"prefs"),
    "escaped_require": (rb"requir\u0065", b"prefs"),
    "escaped_yield": (rb"yi\u0065ld", b"prefs"),
    "escaped_digit_first": (rb"\u0031x", b"x"),
    "escaped_space_inside": (rb"pre\u0020fs", b"prefs"),
    "escaped_code_point_too_large": (rb"\u{110000}", b"prefs"),
    "escaped_lone_surrogate": (rb"\u{D800}", b"prefs"),
    "empty_braces": (rb"\u{}x", b"prefs"),
    "short_unit_escape": (rb"pref\u73", b"prefs"),
    "hexadecimal_escape": (rb"pr\x65fs", b"prefs"),
    "combining_mark_first": ("\u0301x".encode(), b"x"),
    "join_control_first": ("\u200cx".encode(), b"x"),
    "pattern_syntax_letter": ("\u2e2f".encode(), b"prefs"),
    "emoji": ("\U0001F600".encode(), b"prefs"),
    "invalid_receiver": (b"prefs", rb"pref\u{110000}"),
    "invalid_receiver_escape": (b"prefs", rb"prefs\u0020"),
}
# Values with invalid escape syntax.
UNDECODABLE_VALUES = {
    "invalid_escape": rb"'\uGGGG'",
    "partly_hexadecimal_unicode_escape": rb"'\u12G4'",
    "invalid_hexadecimal_escape": rb"'\xZZ'",
    "code_point_too_large": rb"'\u{110000}'",
    "legacy_octal": rb"'\1'",
    "non_octal_decimal_escape": rb"'\8'",
    "zero_followed_by_decimal_digit": rb"'\08'",
}
COMMENTED_CALLS = {
    "line_comment": bound() + b"// " + CALL,
    "line_comment_then_newline": bound() + b"// " + CALL + b"\n",
    "block_comment": bound() + b"/* " + CALL + b" */",
    "block_comment_with_marker": bound() + b"/* " + CALL + b" /* nested marker */",
    "line_comment_to_separator": bound() + b"// " + CALL + "\u2028".encode(),
    "block_comment_to_separator": bound() + b"/* " + CALL + " */\u2029".encode(),
    "hashbang_then_comment": HASHBANG + bound() + b"// " + CALL,
    "two_comments": bound() + b"/* " + CALL + b" */ // " + CALL,
}
COMPUTED_KEYS = {
    "identifier": b"prefs.set(key,'dark');",
    "member": b"prefs.set(keys.theme,'dark');",
    "index": b"prefs.set(keys[0],'dark');",
    "call": b"prefs.set(getKey(),'dark');",
    "concatenation": b"prefs.set('the'+'me','dark');",
    "parenthesized_literal": b"prefs.set(('theme'),'dark');",
    "assignment": b"prefs.set(key='theme','dark');",
    "conditional": b"prefs.set(flag?'a':'b','dark');",
    "arrow_function": b"prefs.set((() => 'theme')(),'dark');",
    "number": b"prefs.set(123,'dark');",
    "null": b"prefs.set(null,'dark');",
    "boolean": b"prefs.set(true,'dark');",
    "object": b"prefs.set({k:'a'},'dark');",
    "array": b"prefs.set([foo],'dark');",
    "spread": b"prefs.set(...args,'dark');",
    "nonliteral_value": b"prefs.set('theme',value);",
    "no_arguments": b"prefs.set();",
    "missing_value": b"prefs.set('theme');",
    "extra_argument": b"prefs.set('theme','dark','again');",
    "trailing_comma": b"prefs.set('theme','dark',);",
    "invalid_escape": rb"prefs.set('\uGGGG','dark');",
    "unpaired_surrogate": rb"prefs.set('\uD800','dark');",
    "invalid_value_escape": rb"prefs.set('theme','\uGGGG');",
    "invalid_hexadecimal_value": rb"prefs.set('theme','\xZZ');",
    "code_point_too_large_value": rb"prefs.set('theme','\u{110000}');",
    "legacy_octal_value": rb"prefs.set('theme','\1');",
}
# Calls of set on the bound name whose key holds a template literal or a regular expression
# literal, or a division. Each literal is one argument: the brackets, quotes and statement
# marks inside it are not read.
BOUNDARY_KEYS = {
    "template": b"prefs.set(`theme`,'dark');",
    "template_with_substitution": b"prefs.set(`the${part}`,'dark');",
    "nested_template": b"prefs.set(`${`the${part}`}`,'dark');",
    "template_with_braces_in_substitution": b"prefs.set(`${ {k: [1]} .k }`,'dark');",
    "template_with_escaped_brace": b"prefs.set(`\\${part}`,'dark');",
    "template_holding_a_lookalike_call": b"prefs.set(`); prefs.set('other','light');`,'dark');",
    "regular_expression": b"prefs.set(/t/.source,'dark');",
    "regular_expression_with_class": b"prefs.set(/[/]/.source,'dark');",
    "regular_expression_with_escaped_slash": b"prefs.set(/a\\/b/.test,'dark');",
    "regular_expression_with_quote": b"prefs.set(/'/.source,'dark');",
    "regular_expression_with_flags": b"prefs.set(/t/gi.test,'dark');",
    "regular_expression_holding_a_lookalike_statement": b"prefs.set(/\\); noop();/.source,'dark');",
    "regular_expression_after_statement_head": (
        b"prefs.set(function () { if (x) /[(]/.test(x) },'dark');"
    ),
    "regular_expression_after_block": (
        b"prefs.set(function () { if (x) { f() } /\\(/.test(x) },'dark');"
    ),
    "regular_expression_after_of_in_for_head": (
        b"prefs.set(function () { for (x of /a(b)/g) {} },'dark');"
    ),
    "regular_expression_after_of_with_escape": (
        b"prefs.set(function () { for (x of /\\(/.test(x)) {} },'dark');"
    ),
    "regular_expression_after_catch_block": (
        b"prefs.set(function () { try { f() } catch (e) { g() } /]/.test(x) },'dark');"
    ),
    "division_after_increment": b"prefs.set(x++ / 2,'dark');",
    "division_after_decrement": b"prefs.set(x-- / 2,'dark');",
    "regular_expression_after_return_in_arrow_body": (
        b"prefs.set(() => { return /re/.test(x) },'dark');"
    ),
    "function_expression_divided": b"prefs.set(function () { return 1 } / 2,'dark');",
    "division": b"prefs.set(width / 2,'dark');",
    "parenthesized_division": b"prefs.set((width / 2),'dark');",
    "division_after_call": b"prefs.set(getWidth() / 2,'dark');",
    "repeated_division": b"prefs.set(width / 2 / 3,'dark');",
    "division_by_result": b"prefs.set(width / getKey(),'dark');",
    "division_by_regular_expression": b"prefs.set(width / /t/.source.length,'dark');",
    "template_with_brace_after_substitution": b"prefs.set(`${a}}`,'dark');",
    "comment_holding_brackets": b"prefs.set(width /* } */ / 2,'dark');",
    "line_comment_holding_brackets": b"prefs.set(width // }\n / 2,'dark');",
}
# NumericLiterals of strict code as the key of the call. Each leaves the store row.
NUMBERS = (
    b"0", b"123", b"1_000", b"1n", b"0x1F", b"0xffn", b"0b1010_1010", b"0o777", b"1.5", b"1.", b".5", b"1.5e-3",
    b"1E+3", b".0000001", b"1..toString()", b"0x1F.toString(16)", b"1_000.000_1e1_0",
    b"0.5", b"0.", b"0.0000001", b"0e7", b"0.5e-3", b"0..toString()",
)
# Words that a digit begins and that are no NumericLiteral of strict code. Each leaves no row.
MALFORMED_NUMBERS = (
    b"0x", b"0b", b"1e", b"1e+", b"1__0", b"1_", b"1_.5", b"1._5", b"1.5_", b"1e_1", b"08", b"08.5", b"00", b"0_1",
    b"0b12", b"0o78", b"0x_1", b"0xG", b"1.5n", b"1.n", b"1e3n", b"3in", b"1x", b"123n_", b"1..5", b"0.toString()",
)
OTHER_RECEIVERS = {
    "other_binding": b"other.set('theme','dark');",
    "class": b"Store.set('theme','dark');",
    "module": b"require.set('theme','dark');",
    "property_chain": b"app.store.set('theme','dark');",
    "chain_starting_with_binding": b"prefs.inner.set('theme','dark');",
    "chain_ending_with_binding": b"app.prefs.set('theme','dark');",
    "chain_through_set": b"prefs.set.child.set('theme','dark');",
    "chain_of_two_set_names": b"prefs.set.set('theme','dark');",
    "escaped_method_on_other_receiver": rb"other.s\u0065t('theme','dark');",
    "this": b"this.set('theme','dark');",
    "prefix": b"xprefs.set('theme','dark');",
    "suffix": b"prefs2.set('theme','dark');",
    "case": b"Prefs.set('theme','dark');",
    "underscore": b"_prefs.set('theme','dark');",
    "optional_chain": b"prefs?.set('theme','dark');",
}
# (source, quoted key). Whitespace, comments, a hashbang, a BOM, a line continuation in the
# key and line breaks between tokens leave the key and its member-relative span intact.
TRIVIA = {
    "hashbang": (HASHBANG + set_key(), b"'theme'"),
    "leading_bom": (b"\xef\xbb\xbf" + set_key(), b"'theme'"),
    "nbsp_between_tokens": (
        set_key().replace(b" prefs.set(", b"\xc2\xa0prefs\xc2\xa0.\xc2\xa0set("), b"'theme'"
    ),
    "comments_between_tokens": (
        bound() + b" prefs /* receiver */ . /* method */ set( 'theme' /* key */ , 'dark' ) // tail\n ;",
        b"'theme'",
    ),
    "line_comment_to_separator": (
        bound() + b" prefs.set( 'theme' // key" + "\u2028".encode() + b", 'dark');", b"'theme'"
    ),
    "crlf_continuation": (bound() + b" prefs.set('the\\\r\nme','dark');", b"'the\\\r\nme'"),
    "line_breaks_between_tokens": (
        bound().replace(b" const ", b" const\n") + b"\nprefs\n\t.\nset(\n'theme',\n'dark'\n)\n;",
        b"'theme'",
    ),
}
# Brackets of matching kinds around a computed key. Each leaves the store row.
MATCHING_DELIMITERS = {
    "array": b"prefs.set([foo],'dark');",
    "object": b"prefs.set({foo:1},'dark');",
    "parentheses": b"prefs.set(((foo)),'dark');",
    "nested_array": b"prefs.set([[foo]],'dark');",
    "mixed": b"prefs.set([{}()],'dark');",
    "function_body": b"prefs.set((() => { return [1]; })(),'dark');",
    "substitution": b"prefs.set(`${ {k: [1]} }`,'dark');",
}
# Calls whose delimiters do not match. The extent of the call is then unknown, so the member
# is unsupported. array_closed_as_brace differs from MATCHING_DELIMITERS["array"] by one byte.
MISMATCHED_DELIMITERS = {
    "array_closed_as_brace": b"prefs.set([foo},'dark');",
    "array_closed_as_parenthesis": b"prefs.set([foo),'dark');",
    "object_closed_as_bracket": b"prefs.set({foo],'dark');",
    "parenthesis_closed_as_bracket": b"prefs.set((foo],'dark');",
    "parenthesis_closed_as_brace": b"prefs.set((foo},'dark');",
    "nested_mismatch": b"prefs.set([[foo]},'dark');",
    "mismatch_after_a_matching_pair": b"prefs.set({k:[1},2]},'dark');",
    "stray_closer": b"prefs.set(foo},'dark');",
    "stray_closer_in_function_body": b"prefs.set((() => { return] })(),'dark');",
    "mismatch_in_substitution": b"prefs.set(`${a]}`,'dark');",
    "mismatch_inside_template_in_regex": b"prefs.set(/`/.test(`${a]}`),'dark');",
}
# Calls with a literal that does not end. They leave the member unsupported for the same reason.
UNTERMINATED_LITERALS = {
    "template": b"prefs.set(`theme,'dark');",
    "template_substitution": b"prefs.set(`${theme`,'dark');",
    "regular_expression": b"prefs.set(/t,'dark');",
    "regular_expression_across_lines": b"prefs.set(/t\n/,'dark');",
    "regular_expression_with_unterminated_class": b"prefs.set(/[/,'dark');",
}
# Anything after the constructor that is not one call of set keeps the member unsupported.
OTHER_STATEMENTS = {
    "unbound_constructor_with_call": PAIR + b"\n" + CALL,
    "call_without_semicolon": bound() + b"prefs.set('theme','dark')",
    "statement_before_call": bound() + b"; " + CALL,
    "statement_after_call": set_key() + b" noop();",
    "statement_after_template_key_call": bound() + b"prefs.set(`theme`,'dark'); noop();",
    "statement_after_regular_expression_key_call": bound() + b"prefs.set(/t/.source,'dark'); noop();",
    "statement_after_division_key_call": bound() + b"prefs.set(width / 2,'dark'); noop();",
    "call_after_template_key_call": bound() + b"prefs.set(`theme`,'dark') prefs.set('x','y');",
    "second_call": set_key() + b" prefs.set('other','light');",
    "other_method": bound() + b"prefs.get('theme');",
    "method_after_set_in_chain": bound() + b"prefs.set.child.get('theme');",
    "call_through_set": bound() + b"prefs.set.call('theme','dark');",
    "bare_statement": bound() + b"noop();",
    "block": bound() + b"{ " + CALL + b" }",
    "conditional": bound() + b"if (flag) " + CALL,
    "sequence": bound() + b"prefs.set('theme','dark'), noop();",
    "label": bound() + b"again: " + CALL,
    "computed_member": bound() + b"prefs['set']('theme','dark');",
    "parenthesized_receiver": bound() + b"(prefs).set('theme','dark');",
    "call_receiver": bound() + b"getPrefs().set('theme','dark');",
    "chained_call": bound() + b"prefs.get('theme').set('x','y');",
    "method_without_call": bound() + b"prefs.set;",
    "optional_call": bound() + b"prefs.set?.('theme','dark');",
    "unterminated_call": bound() + b"prefs.set('theme','dark';",
    "unbalanced_arguments": bound() + b"prefs.set('theme',('dark');",
    **MISMATCHED_DELIMITERS,
    **UNTERMINATED_LITERALS,
    "trailing_unreadable_byte": set_key() + b" @",
    "unterminated_comment": set_key() + b" /*",
    "unterminated_comment_in_arguments": bound() + b"prefs.set(width /* } / 2,'dark');",
    "hashbang_then_statement": HASHBANG + set_key() + b" noop();",
}
# The binding is one name that nothing shadows and no parse mode reserves.
INVALID_BINDINGS = {
    "store": set_key(b"Store"),
    "require": set_key(b"require"),
    "number": set_key(b"1x"),
    "let": DECLARATION + b" let prefs=new Store({name:'prefs'}); " + CALL,
    "var": DECLARATION + b" var prefs=new Store({name:'prefs'}); " + CALL,
    "shadowed_before": b"const prefs=other; " + set_key(),
    "redeclared_between": bound() + b" const prefs=other; " + CALL,
    "block_between": bound() + b" { const prefs=other; } " + CALL,
    "extra_declarator": (
        DECLARATION + b" const prefs=new Store({name:'prefs'}), alias=prefs; " + CALL
    ),
    "chained_assignment": DECLARATION + b" const prefs=alias=new Store({name:'prefs'}); " + CALL,
    "destructuring": DECLARATION + b" const [prefs]=new Store({name:'prefs'}); " + CALL,
}


def sha(raw):
    return sha256(raw).hexdigest()


class StoreConstructorTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(scratch.cleanup)
        self.path = Path(scratch.name) / "owned.asar"
        self.source = (
            "/* ñ: new Store({name:'decoy'}); */\n".encode()
            + b"const /* binding */ Store = require('electron-store');\n"
            + b"// # A fake statement: const require = shadow;\n"
            + b"new Store({name: /* literal */ 'prefs'});\n"
            + b"//# sourceMappingURL=\n"
        )
        self.write_archive({OUTSIDE: PAIR, MEMBER: self.source}, [MEMBER])

    def write_archive(self, sources, selected):
        self.raw = pack(sources)
        self.path.write_bytes(self.raw)
        self.arguments = {**SCOPE, "package_sha256": sha(self.raw), "workflow_members": selected}

    def inspect(self, **changes):
        return inspect(self.path, **(self.arguments | changes))

    def reopen(self, receipt, **changes):
        raw = encode_package_receipt(receipt)
        arguments = self.arguments | {"receipt_bytes": raw, "receipt_sha256": sha(raw)}
        return reopen(self.path, **(arguments | changes))

    def assert_refuses(self, code, call, *args, **kwargs):
        with self.assertRaises(PackageRefusal) as error:
            call(*args, **kwargs)
        self.assertEqual(error.exception.code, code)

    def assert_set_key(self, source, store, key, values):
        """Return the receipt after checking its rows, spans and omission refusals.

        store and key are the quoted bytes in source. values holds their decoded values.
        """
        sources = {OUTSIDE: set_key(b"other", b"'other'", b"'outside'", b"'decoy'"), MEMBER: source}
        self.write_archive(sources, [MEMBER])
        archive = self.path.read_bytes()
        names = list(sources)
        offset = 8 + int.from_bytes(archive[4:8], "little") + sum(
            len(sources[name]) for name in names[:names.index(MEMBER)])
        spans = []
        for literal, start in ((store, source.index(store)), (key, source.rindex(key))):
            self.assertEqual(archive[offset + start:offset + start + len(literal)], literal)
            spans.append({"start": start, "end": start + len(literal), "sha256": sha(literal)})
        member = {"member_id": MEMBER, "member_sha256": sha(source)}
        rows = [
            member | {"literal_value": values[0], "span": spans[0]},
            member | {"kind": "set_key", "store_name": values[0], "literal_value": values[1],
                      "span": spans[1]},
        ]
        receipt = self.inspect()
        self.assertEqual(receipt["rows"], rows)
        self.assertEqual(self.reopen(receipt), receipt)
        # Receipts resealed without the key, or without both rows, do not read back.
        self.assert_refuses("receipt_readback_mismatch", self.reopen, dict(receipt, rows=rows[:1]))
        self.assert_refuses("receipt_readback_mismatch", self.reopen, dict(receipt, rows=[]))
        return receipt

    def assert_store_only(self, source):
        """Require the constructor row alone: the member holds no reportable call."""
        self.write_archive({MEMBER: source}, [MEMBER])
        store = b"'prefs'"
        start = source.index(store)
        receipt = self.inspect()
        self.assertEqual(receipt["rows"], [{
            "member_id": MEMBER, "member_sha256": sha(source), "literal_value": "prefs",
            "span": {"start": start, "end": start + len(store), "sha256": sha(store)},
        }])
        self.assertEqual(self.reopen(receipt), receipt)

    def assert_unsupported(self, source, member=MEMBER):
        """Require empty rows: the member is outside the recognized forms."""
        self.write_archive({member: source}, [member])
        receipt = self.inspect()
        self.assertEqual(receipt["rows"], [])
        self.assertEqual(self.reopen(receipt), receipt)

    def assert_zustand(self, member, source, store, import_bytes, call_bytes):
        self.write_archive({OUTSIDE: ZUSTAND, member: source}, [member])
        archive = self.path.read_bytes()
        offset = 8 + int.from_bytes(archive[4:8], "little") + len(ZUSTAND)
        self.assertEqual(archive[offset:offset + len(source)], source)
        receipt = self.inspect()
        self.assertEqual(receipt["schema"], "rea.electron.store_wiring/v1")
        self.assertEqual(receipt["rows"], [{
            "member_id": member,
            "member_sha256": sha(archive[offset:offset + len(source)]),
            "kind": "zustand_create",
            "store_name": store,
            "import_span": {"start": source.index(import_bytes),
                            "end": source.index(import_bytes) + len(import_bytes),
                            "sha256": sha(import_bytes)},
            "call_span": {"start": source.index(call_bytes),
                          "end": source.index(call_bytes) + len(call_bytes),
                          "sha256": sha(call_bytes)},
        }])
        readback = self.reopen(receipt)
        self.assertEqual(readback, receipt)
        for field, expected in (("import_span", import_bytes), ("call_span", call_bytes)):
            span = readback["rows"][0][field]
            cited = archive[offset + span["start"]:offset + span["end"]]
            self.assertEqual(cited, expected)
            self.assertEqual(sha(cited), span["sha256"])
        return receipt

    def test_zustand_default_binding(self):
        for suffix in (".js", ".mjs"):
            with self.subTest(suffix=suffix):
                self.assert_zustand("private/workflow" + suffix, ZUSTAND, "useStore",
                                    ZUSTAND_IMPORT, ZUSTAND_CALL)

    def test_zustand_aliased_binding_and_byte_offsets(self):
        imported = 'import /* café */ {cr\\u0065ate as \\u{1C89}$} from "zustand" /* end */;'.encode()
        called = '\u1c89$ /* callee */ ( ( ) /* parameter list */ => ( { /* empty */ } ) )'.encode()
        source = (HASHBANG + b"/* \xc3\xb1 */\n" + imported
                  + b"\nexport const Store\\u200C = " + called + b" /* outside call */; // end\n")
        for suffix in (".js", ".mjs"):
            with self.subTest(suffix=suffix):
                self.assert_zustand("private/store" + suffix, source, "Store\u200c", imported, called)

    def test_zustand_unsupported_module_forms(self):
        declarations = {
            "foreign package": b"import {create} from 'zustand/vanilla';",
            "foreign export": b"import {build as create} from 'zustand';",
            "default": b"import create from 'zustand';",
            "default and named": b"import z, {create} from 'zustand';",
            "namespace": b"import * as create from 'zustand';",
            "type": b"import type {create} from 'zustand';",
            "type specifier": b"import {type create} from 'zustand';",
            "extra specifier": b"import {create, other} from 'zustand';",
            "trailing comma": b"import {create,} from 'zustand';",
            "extra attribute": b"import {create} from 'zustand' with {type:'json'};",
            "missing semicolon": ZUSTAND_IMPORT[:-1],
            "escaped contextual keyword": rb"import {create} fr\u006fm 'zustand';",
        }
        exports = {
            "foreign callee": b"export const useStore=build(()=>({}));",
            "member callee": b"export const useStore=z.create(()=>({}));",
            "block body": b"export const useStore=create(()=>{});",
            "parameters": b"export const useStore=create((state)=>({}));",
            "nonempty object": b"export const useStore=create(()=>({a:1}));",
            "async": b"export const useStore=create(async()=>({}));",
            "generator": b"export const useStore=create(function*(){ return {}; });",
            "extra argument": b"export const useStore=create(()=>({}), 0);",
            "line terminator before arrow": b"export const useStore=create(()/*\r\n*/=>({}));",
            "Unicode terminator before arrow": b"export const useStore=create(()\xe2\x80\xa8=>({}));",
            "split arrow": b"export const useStore=create(()= >({}));",
            "missing semicolon": ZUSTAND_EXPORT[:-1],
            "unterminated comment": ZUSTAND_EXPORT + b" /*",
        }
        for label, declaration in declarations.items():
            with self.subTest(declaration=label):
                self.assert_unsupported(declaration + b"\n" + ZUSTAND_EXPORT)
        for label, export in exports.items():
            with self.subTest(export=label):
                self.assert_unsupported(ZUSTAND_IMPORT + b"\n" + export)
        for source in (b"'use strict'; " + ZUSTAND, ZUSTAND + b"\nextra();",
                       ZUSTAND_IMPORT + b"\n;" + ZUSTAND_EXPORT, ZUSTAND + b";",
                       b"/*\xff*/" + ZUSTAND):
            with self.subTest(source=source):
                self.assert_unsupported(source)
        self.assert_zustand(MEMBER, ZUSTAND, "useStore", ZUSTAND_IMPORT, ZUSTAND_CALL)

    def test_zustand_binding_refusals(self):
        invalid = [
            rb"1store", rb"\u0031store", rb"\x61", rb"\u{110000}", rb"\uD800", rb"\u0897store",
            *(name.encode() for name in RESERVED_NAMES),
            rb"\u0061wait", rb"\u0065val", rb"argum\u0065nts",
        ]
        for binding in invalid:
            with self.subTest(binding=binding):
                self.assert_unsupported(b"import {create as " + binding + b"} from 'zustand';\n"
                                        b"export const useStore=" + binding + b"(()=>({}));")
                self.assert_unsupported(ZUSTAND_IMPORT + b"\nexport const " + binding
                                        + b"=" + ZUSTAND_CALL + b";")
        for declaration, exported, receiver in (
            (b"create", b"create", b"create"),
            (rb"cr\u0065ate", b"create", b"create"),
            (rb"create as \u{1C89}", "\u1c89".encode(), rb"\u1c89"),
            (b"create as build", rb"b\u0075ild", b"build"),
        ):
            with self.subTest(declaration=declaration, exported=exported):
                self.assert_unsupported(b"import {" + declaration + b"} from 'zustand';\n"
                                        b"export const " + exported + b"=" + receiver + b"(()=>({}));")
        imported = b"import {create as Store} from 'zustand';"
        called = rb"St\u006fre(()=>({}))"
        self.assert_zustand(MEMBER, imported + b"export const require=" + called + b";",
                            "require", imported, called)

    def test_zustand_extension_selection_and_legacy_rows(self):
        commonjs, legacy, module = "private/a.cjs", "private/b.cjs", "private/z.mjs"
        self.write_archive({module: ZUSTAND, legacy: set_key(), commonjs: ZUSTAND}, [commonjs])
        receipt = self.inspect()
        self.assertEqual(receipt["rows"], [])
        self.assertEqual(self.reopen(receipt), receipt)
        legacy_receipt = self.inspect(workflow_members=[legacy])
        self.assertEqual(len(legacy_receipt["rows"]), 2)
        receipt = self.inspect(workflow_members=[module, commonjs, legacy])
        self.assertEqual(receipt["workflow_members"], [commonjs, legacy, module])
        self.assertEqual(receipt["rows"][:-1], legacy_receipt["rows"])
        self.assertEqual((receipt["rows"][-1]["member_id"], receipt["rows"][-1]["kind"]),
                         (module, "zustand_create"))
        self.assertEqual(self.reopen(receipt, workflow_members=[module, legacy, commonjs]), receipt)

    def test_zustand_resealed_omission_and_shifted_spans(self):
        receipt = self.assert_zustand(MEMBER, ZUSTAND, "useStore", ZUSTAND_IMPORT, ZUSTAND_CALL)
        self.assert_refuses("receipt_readback_mismatch", self.reopen, dict(receipt, rows=[]))
        for field in ("import_span", "call_span"):
            with self.subTest(field=field):
                forged = copy.deepcopy(receipt)
                span = forged["rows"][0][field]
                span["start"] += 1
                span["end"] += 1
                span["sha256"] = sha(ZUSTAND[span["start"]:span["end"]])
                self.assert_refuses("receipt_readback_mismatch", self.reopen, forged)

    def test_zustand_source_budget_and_live_refusal(self):
        padded = ZUSTAND + b" " * (MAX_SOURCE_BYTES - len(ZUSTAND))
        self.write_archive({MEMBER: padded, OUTSIDE: padded + b" "}, [MEMBER])
        receipt = self.inspect()
        self.assertEqual([row["kind"] for row in receipt["rows"]], ["zustand_create"])
        self.assertEqual(self.reopen(receipt), receipt)
        self.assert_refuses("workflow_byte_budget", self.inspect, workflow_members=[OUTSIDE])
        self.assert_refuses("workflow_byte_budget", self.reopen, receipt, workflow_members=[OUTSIDE])
        with patch("binary.electron.store_wiring.reopen_package") as archive:
            for selectors, code in (
                ({"origin": "live"}, "LIVE_EXECUTION_PARKED"),
                ({"input_origin": "live"}, "LIVE_EXECUTION_PARKED"),
                ({"profile": "live"}, "LIVE_EXECUTION_PARKED"),
                ({"promotion": True}, "promotion_forbidden"),
            ):
                with self.subTest(selectors=selectors):
                    self.assert_refuses(code, self.inspect, **selectors)
                    self.assert_refuses(code, self.reopen, receipt, **selectors)
                    self.assert_refuses(code, self.reopen, receipt | selectors)
            archive.assert_not_called()

    def assert_pinia(
        self, source=PINIA, *, store="useCounter", value="counter",
        import_bytes=PINIA_IMPORT, call_bytes=PINIA_CALL, literal_bytes=PINIA_ID,
    ):
        self.write_archive({"private/unselected.mjs": PINIA, PINIA_MEMBER: source}, [PINIA_MEMBER])
        archive = self.path.read_bytes()
        offset = 8 + int.from_bytes(archive[4:8], "little") + len(PINIA)
        member = archive[offset:offset + len(source)]
        self.assertEqual(member, source)
        receipt = self.inspect()
        self.assertEqual(receipt["schema"], "rea.electron.store_wiring/v1")
        self.assertEqual(len(receipt["rows"]), 1)
        row = receipt["rows"][0]
        self.assertEqual(list(row), [
            "member_id", "member_sha256", "kind", "store_name", "literal_value",
            "import_span", "call_span", "span",
        ])
        self.assertEqual(
            (row["member_id"], row["member_sha256"], row["kind"], row["store_name"], row["literal_value"]),
            (PINIA_MEMBER, sha(member), "pinia_define_store", store, value),
        )
        for field, expected in (
            ("import_span", import_bytes), ("call_span", call_bytes), ("span", literal_bytes),
        ):
            with self.subTest(field=field):
                span = row[field]
                start = source.index(expected)
                end = start + len(expected)
                cited = archive[offset + span["start"]:offset + span["end"]]
                self.assertEqual(cited, expected)
                self.assertEqual(span, {"start": start, "end": end, "sha256": sha(cited)})
        self.assertEqual(self.reopen(receipt), receipt)
        return receipt

    def test_pinia_default_and_trivia_with_decoded_scalar_text(self):
        self.assert_pinia()
        imported = 'import /* café */ { defineStore }\u00a0from "pinia" /* through */;'.encode()
        literal = ('"café' + r'\u{1F389}\uD83D\uDE03' + "\\\r\n" + r'\""').encode()
        called = b"defineStore /* callee */ ( " + literal + b", { /* empty */ } )"
        source = (HASHBANG + b"// leading\xe2\x80\xa8" + imported
                  + rb" export const use\u{1C89}\u200c = " + called + b" /* outside */;\n// trailing")
        self.assert_pinia(source, store="use\u1c89\u200c", value='café🎉😃"',
                          import_bytes=imported, call_bytes=called, literal_bytes=literal)
        called = PINIA_CALL.replace(PINIA_ID, b"''")
        self.assert_pinia(PINIA.replace(PINIA_CALL, called), value="", call_bytes=called, literal_bytes=b"''")

    def test_pinia_requires_one_unaliased_pinia_import(self):
        for imported, export in (
            (b"import {defineStore as build} from 'pinia';",
             PINIA_EXPORT.replace(b"defineStore", b"build")),
            (b"import {defineStore as defineStore} from 'pinia';", PINIA_EXPORT),
            (b"import {defineStore} from 'foreign';", PINIA_EXPORT),
            (b"import {defineStore} from 'pinia/dist';", PINIA_EXPORT),
            (b"import {defineStore, other} from 'pinia';", PINIA_EXPORT),
            (b"import defineStore from 'pinia';", PINIA_EXPORT),
            (rb"import {defineSt\u006fre} from 'pinia';", PINIA_EXPORT),
            (PINIA_IMPORT[:-1], PINIA_EXPORT),
        ):
            with self.subTest(imported=imported):
                self.assert_unsupported(imported + b"\n" + export, PINIA_MEMBER)
        self.assert_pinia()

    def test_pinia_requires_one_valid_noncolliding_module_binding(self):
        for binding in (
            *(name.encode() for name in RESERVED_NAMES),
            rb"\u0061wait", rb"ev\u0061l", b"1store", rb"\u0031store", rb"\uD800",
            b"defineStore", rb"defineSt\u006fre",
        ):
            with self.subTest(binding=binding):
                self.assert_unsupported(PINIA.replace(b"useCounter", binding), PINIA_MEMBER)
        self.assert_pinia(PINIA.replace(b"useCounter", b"require"), store="require")

    def test_pinia_requires_one_quoted_scalar_id_and_empty_options(self):
        for identifier in (
            b"counter", b"`counter`", b"42", rb"'\x1'", rb"'\u12X4'", rb"'\u{110000}'", rb"'\09'",
            rb"'\uD800'", rb"'\uDC00'", rb"'\u{D800}'", b"'invalid\nstring'",
        ):
            with self.subTest(identifier=identifier):
                self.assert_unsupported(PINIA.replace(PINIA_ID, identifier), PINIA_MEMBER)
        for call in (
            b"pinia.defineStore('counter', {})", b"other('counter', {})",
            rb"defineSt\u006fre('counter', {})", b"defineStore('counter', {a: 1})",
            b"defineStore('counter', {}, true)", b"defineStore('counter')",
        ):
            with self.subTest(call=call):
                self.assert_unsupported(PINIA.replace(PINIA_CALL, call), PINIA_MEMBER)
        for source in (
            b"'use strict';\n" + PINIA, PINIA + b"\nextra();", PINIA[:-1], PINIA + b" /*",
            PINIA.replace(PINIA_ID, b"'counter' + 'other'"),
        ):
            with self.subTest(source=source):
                self.assert_unsupported(source, PINIA_MEMBER)
        self.assert_pinia()

    def test_pinia_extension_selection_preserves_legacy_rows_and_order(self):
        commonjs, script, legacy, zustand = "private/a.cjs", "private/b.js", "private/c.cjs", "private/z.js"
        self.write_archive({
            commonjs: PINIA, script: PINIA, legacy: set_key(), zustand: ZUSTAND,
            PINIA_MEMBER: PINIA, "private/unselected.mjs": PINIA,
        }, [script, commonjs])
        excluded = self.inspect()
        self.assertEqual(excluded["rows"], [])
        self.assertEqual(self.reopen(excluded), excluded)
        existing = self.inspect(workflow_members=[zustand, legacy])
        members = [zustand, script, PINIA_MEMBER, legacy, commonjs]
        receipt = self.inspect(workflow_members=members)
        self.assertEqual(receipt["workflow_members"], sorted(members))
        self.assertEqual(receipt["rows"][:2] + receipt["rows"][3:], existing["rows"])
        self.assertEqual((receipt["rows"][2]["member_id"], receipt["rows"][2]["kind"]),
                         (PINIA_MEMBER, "pinia_define_store"))
        self.assertEqual(self.reopen(receipt, workflow_members=members), receipt)

    def test_pinia_resealed_omission_and_independently_shifted_spans(self):
        receipt = self.assert_pinia()
        self.assert_refuses("receipt_readback_mismatch", self.reopen, dict(receipt, rows=[]))
        for field in ("import_span", "call_span", "span"):
            with self.subTest(field=field):
                forged = copy.deepcopy(receipt)
                span = forged["rows"][0][field]
                span["start"] += 1
                span["end"] += 1
                span["sha256"] = sha(PINIA[span["start"]:span["end"]])
                self.assert_refuses("receipt_readback_mismatch", self.reopen, forged)

    def test_pinia_source_budget_and_live_refusal(self):
        padded = PINIA + b" " * (MAX_SOURCE_BYTES - len(PINIA))
        oversized = "private/oversized.mjs"
        self.write_archive({PINIA_MEMBER: padded, oversized: padded + b" "}, [PINIA_MEMBER])
        receipt = self.inspect()
        self.assertEqual([row["kind"] for row in receipt["rows"]], ["pinia_define_store"])
        self.assertEqual(self.reopen(receipt), receipt)
        self.assert_refuses("workflow_byte_budget", self.inspect, workflow_members=[oversized])
        self.assert_refuses("workflow_byte_budget", self.reopen, receipt, workflow_members=[oversized])
        self.assertEqual(receipt["live_status"], "LIVE_EXECUTION_PARKED")
        self.assertEqual({key: receipt[key] for key in SCOPE}, SCOPE)
        with patch("binary.electron.store_wiring.reopen_package") as archive:
            for selectors, code in (
                ({"origin": "live"}, "LIVE_EXECUTION_PARKED"),
                ({"input_origin": "live"}, "LIVE_EXECUTION_PARKED"),
                ({"profile": "live"}, "LIVE_EXECUTION_PARKED"),
                ({"promotion": True}, "promotion_forbidden"),
            ):
                with self.subTest(selectors=selectors):
                    self.assert_refuses(code, self.inspect, **selectors)
                    self.assert_refuses(code, self.reopen, receipt, **selectors)
                    self.assert_refuses(code, self.reopen, receipt | selectors)
            archive.assert_not_called()

    def assert_redux(self, source=REDUX, *, store="store", import_bytes=REDUX_IMPORT, call_bytes=REDUX_CALL):
        self.write_archive({"private/unselected.mjs": REDUX, REDUX_MEMBER: source}, [REDUX_MEMBER])
        archive = self.path.read_bytes()
        offset = 8 + int.from_bytes(archive[4:8], "little") + len(REDUX)
        member = archive[offset:offset + len(source)]
        self.assertEqual(member, source)
        receipt = self.inspect()
        self.assertEqual(receipt["schema"], "rea.electron.store_wiring/v1")
        readback = self.reopen(receipt)
        self.assertEqual(readback, receipt)
        self.assertEqual(len(readback["rows"]), 1)
        row = readback["rows"][0]
        self.assertEqual(list(row), [
            "member_id", "member_sha256", "kind", "store_name", "import_span", "call_span",
        ])
        self.assertEqual(
            (row["member_id"], row["member_sha256"], row["kind"], row["store_name"]),
            (REDUX_MEMBER, sha(member), "redux_configure_store", store),
        )
        for field, expected in (("import_span", import_bytes), ("call_span", call_bytes)):
            with self.subTest(field=field):
                start = member.index(expected)
                span = row[field]
                cited = member[span["start"]:span["end"]]
                self.assertEqual(cited, expected)
                self.assertEqual(list(span), ["start", "end", "sha256"])
                self.assertEqual(span, {"start": start, "end": start + len(expected), "sha256": sha(cited)})
        return receipt

    def test_redux_exact_spans_with_both_quotes_and_decoded_bindings(self):
        self.assert_redux()
        imported = 'import /* café */ { configureStore }\u00a0from "@reduxjs/toolkit" /* module */;'.encode()
        called = b"configureStore /* callee */ ( { /* empty */ } )"
        source = (HASHBANG + b"// leading\xe2\x80\xa8" + imported
                  + rb" const \u{1C89}\u200c = " + called + b" /* after the call */;\n// trailing")
        self.assert_redux(source, store="\u1c89\u200c", import_bytes=imported, call_bytes=called)
        self.assert_redux(REDUX.replace(b"const store", b"const require"), store="require")

    def test_redux_requires_one_unaliased_literal_import_and_callee(self):
        aliased = REDUX.replace(b"{ configureStore }", b"{ configureStore as setup }")
        cases = {
            "wrong_package": REDUX.replace(b"@reduxjs/toolkit", b"@reduxjs/otherxx"),
            "package_subpath": REDUX.replace(b"@reduxjs/toolkit", b"@reduxjs/toolkit/query"),
            "escaped_package": REDUX.replace(b"toolkit", rb"t\u006folkit"),
            "alias": aliased.replace(REDUX_CALL, b"setup({})"),
            "self_alias": REDUX.replace(b"{ configureStore }", b"{ configureStore as configureStore }"),
            "escaped_import": REDUX.replace(REDUX_IMPORT, REDUX_IMPORT.replace(b"Store", rb"St\u006fre")),
            "escaped_callee": REDUX.replace(REDUX_CALL, rb"configureSt\u006fre({})"),
            "wrong_callee": REDUX.replace(REDUX_CALL, b"createStore({})"),
            "extra_specifier": REDUX.replace(b"{ configureStore }", b"{ configureStore, other }"),
        }
        for label, source in cases.items():
            with self.subTest(label=label):
                self.assert_unsupported(source, REDUX_MEMBER)
        self.assert_redux()

    def test_redux_requires_one_const_with_only_empty_options(self):
        cases = {
            "export": REDUX.replace(b"const", b"export const"),
            "let": REDUX.replace(b"const", b"let"),
            "var": REDUX.replace(b"const", b"var"),
            "nonempty_options": REDUX.replace(b"{}", b"{ reducer: reducer }"),
            "no_options": REDUX.replace(b"{}", b""),
            "extra_arg": REDUX.replace(b"{}", b"{}, {}"),
            "trailing_comma": REDUX.replace(b"{}", b"{},"),
            "trailing_statement": REDUX + b" other();",
            "trailing_empty_statement": REDUX + b";",
            "missing_import_semicolon": REDUX.replace(REDUX_IMPORT, REDUX_IMPORT[:-1]),
            "missing_const_semicolon": REDUX[:-1],
        }
        for label, source in cases.items():
            with self.subTest(label=label):
                self.assert_unsupported(source, REDUX_MEMBER)
        self.assert_redux()

    def test_redux_rejects_invalid_and_decoded_conflicting_bindings(self):
        for binding in (
            b"1store", b"{ store }", rb"\u0031store", rb"store\u{110000}", b"await", rb"y\u0069eld",
            rb"l\u0065t", b"eval", rb"ev\u0061l", b"arguments", rb"argum\u0065nts",
            b"configureStore", rb"configureSt\u006fre",
        ):
            with self.subTest(binding=binding):
                self.assert_unsupported(REDUX.replace(b"const store", b"const " + binding), REDUX_MEMBER)
        self.assert_redux()

    def test_redux_extension_selection_and_existing_row_order(self):
        script, commonjs = "private/store.js", "private/store.cjs"
        legacy, zustand = "private/legacy.cjs", "private/zustand.js"
        self.write_archive({
            script: REDUX, commonjs: REDUX, "private/unselected.mjs": REDUX, REDUX_MEMBER: REDUX,
            legacy: set_key(), PINIA_MEMBER: PINIA, zustand: ZUSTAND,
        }, [script, commonjs])
        excluded = self.inspect()
        self.assertEqual(excluded["rows"], [])
        self.assertEqual(self.reopen(excluded), excluded)
        existing = self.inspect(workflow_members=[zustand, PINIA_MEMBER, legacy])
        selected = [zustand, script, REDUX_MEMBER, PINIA_MEMBER, legacy, commonjs]
        receipt = self.inspect(workflow_members=selected)
        self.assertEqual(receipt["workflow_members"], sorted(selected))
        self.assertEqual(receipt["rows"][:3] + receipt["rows"][4:], existing["rows"])
        row = receipt["rows"][3]
        self.assertEqual((row["member_id"], row["kind"]), (REDUX_MEMBER, "redux_configure_store"))
        self.assertEqual(self.reopen(receipt, workflow_members=selected), receipt)

    def test_redux_refuses_resealed_row_on_a_wrong_package_receipt(self):
        row = self.assert_redux()["rows"][0]
        wrong_source = REDUX.replace(b"@reduxjs/toolkit", b"@reduxjs/otherxx")
        self.write_archive({REDUX_MEMBER: wrong_source}, [REDUX_MEMBER])
        receipt = self.inspect()
        self.assertEqual(receipt["rows"], [])
        self.assertEqual(receipt["package_sha256"], sha(self.raw))
        self.assertEqual(self.reopen(receipt), receipt)
        row["member_sha256"] = sha(wrong_source)
        for field in ("import_span", "call_span"):
            span = row[field]
            span["sha256"] = sha(wrong_source[span["start"]:span["end"]])
        self.assert_refuses("receipt_readback_mismatch", self.reopen, dict(receipt, rows=[row]))

    def test_redux_live_and_promotion_refusals_precede_archive_access(self):
        receipt = self.assert_redux()
        self.assertEqual(receipt["live_status"], "LIVE_EXECUTION_PARKED")
        self.assertEqual({key: receipt[key] for key in SCOPE}, SCOPE)
        with patch("binary.electron.store_wiring.reopen_package") as archive:
            for selectors, code in (
                ({"origin": "live"}, "LIVE_EXECUTION_PARKED"),
                ({"input_origin": "live"}, "LIVE_EXECUTION_PARKED"),
                ({"profile": "live"}, "LIVE_EXECUTION_PARKED"),
                ({"promotion": True}, "promotion_forbidden"),
            ):
                with self.subTest(selectors=selectors):
                    self.assert_refuses(code, self.inspect, **selectors)
                    self.assert_refuses(code, self.reopen, receipt, **selectors)
                    self.assert_refuses(code, self.reopen, receipt | selectors)
            archive.assert_not_called()

    def assert_mobx(self, source=MOBX, *, import_bytes=MOBX_IMPORT, call_bytes=MOBX_CALL):
        self.write_archive({OUTSIDE: ZUSTAND, MOBX_MEMBER: source}, [MOBX_MEMBER])
        archive = self.path.read_bytes()
        offset = 8 + int.from_bytes(archive[4:8], "little") + len(ZUSTAND)
        member = archive[offset:offset + len(source)]
        self.assertEqual(member, source)
        expected_row = {
            "member_id": MOBX_MEMBER,
            "member_sha256": sha(member),
            "kind": "mobx_observable",
            "store_name": "prefs",
        }
        for field, cited in (("import_span", import_bytes), ("call_span", call_bytes)):
            start = member.index(cited)
            expected_row[field] = {"start": start, "end": start + len(cited), "sha256": sha(cited)}
        expected = {
            "schema": "rea.electron.store_wiring/v1", **SCOPE, "status": "OK", "rc": 0,
            "live_status": "LIVE_EXECUTION_PARKED", "package_sha256": sha(archive),
            "workflow_members": [MOBX_MEMBER], "rows": [expected_row],
        }
        self.assertEqual(self.inspect(), expected)
        self.assertEqual(self.reopen(expected), expected)
        return expected

    def test_mobx_exact_import_and_call_spans_with_trivia(self):
        self.assert_mobx()
        imported = 'import /* café */ { observable }\u00a0from "mobx" /* package */ ;'.encode()
        called = b"observable /* callee */ ( { /* empty */ } )"
        source = (HASHBANG + b"// leading\r\n" + imported
                  + b"\nexport /* binding */ const prefs = " + called + b" /* after call */ ;\n// trailing")
        self.assert_mobx(source, import_bytes=imported, call_bytes=called)

    def test_mobx_requires_the_complete_allowlisted_module_and_preserves_other_rows(self):
        for source in (
            MOBX.replace(b"{ observable }", b"{ observable as observe }").replace(MOBX_CALL, b"observe({})"),
            MOBX.replace(b"'mobx'", rb"'m\u006fbx'"),
            MOBX.replace(b"export const", b"const"),
            MOBX.replace(b"const prefs", b"const other"),
            MOBX.replace(b"{}", b"{ theme: 'dark' }"),
            MOBX.replace(b"{}", b"{}, {}"),
            MOBX[:-1],
            MOBX + b" other();",
        ):
            with self.subTest(source=source):
                self.assert_unsupported(source, MOBX_MEMBER)

        scripts = ["private/prefs.js", "private/prefs.cjs"]
        existing_members = [MEMBER, OUTSIDE, PINIA_MEMBER, REDUX_MEMBER]
        self.write_archive({
            MEMBER: PAIR, OUTSIDE: ZUSTAND, PINIA_MEMBER: PINIA, REDUX_MEMBER: REDUX,
            MOBX_MEMBER: MOBX, **dict.fromkeys(scripts, MOBX),
        }, scripts)
        excluded = self.inspect()
        self.assertEqual(excluded["rows"], [])
        self.assertEqual(self.reopen(excluded), excluded)
        existing = self.inspect(workflow_members=existing_members)
        selected = scripts + [MOBX_MEMBER] + existing_members
        receipt = self.inspect(workflow_members=selected)
        self.assertEqual(receipt["rows"], existing["rows"][:1] + [{
            "member_id": MOBX_MEMBER,
            "member_sha256": sha(MOBX),
            "kind": "mobx_observable",
            "store_name": "prefs",
            "import_span": {"start": 0, "end": len(MOBX_IMPORT), "sha256": sha(MOBX_IMPORT)},
            "call_span": {"start": MOBX.index(MOBX_CALL), "end": len(MOBX) - 1, "sha256": sha(MOBX_CALL)},
        }] + existing["rows"][1:])
        self.assertEqual(self.reopen(receipt, workflow_members=selected), receipt)

    def test_mobx_refuses_resealed_row_on_a_wrong_package_receipt(self):
        genuine = self.assert_mobx()
        archive = self.raw
        foreign_source = MOBX.replace(b"'mobx'", b"'fake'")
        self.write_archive({OUTSIDE: ZUSTAND, MOBX_MEMBER: foreign_source}, [MOBX_MEMBER])
        self.assertEqual(len(self.raw), len(archive))
        self.assertEqual(self.raw, archive.replace(b"'mobx'", b"'fake'"))
        receipt = self.inspect()
        self.assertEqual(receipt["package_sha256"], sha(self.raw))
        self.assertEqual(receipt["rows"], [])
        self.assertEqual(self.reopen(receipt), receipt)

        row = genuine["rows"][0]
        row["member_sha256"] = sha(foreign_source)
        for field in ("import_span", "call_span"):
            span = row[field]
            span["sha256"] = sha(foreign_source[span["start"]:span["end"]])
        self.assert_refuses("receipt_readback_mismatch", self.reopen, dict(receipt, rows=[row]))

    def test_mobx_live_and_promotion_refusals_precede_archive_access(self):
        receipt = self.assert_mobx()
        with patch("binary.electron.store_wiring.reopen_package") as archive:
            for selectors, code in (
                ({"origin": "live"}, "LIVE_EXECUTION_PARKED"),
                ({"input_origin": "live"}, "LIVE_EXECUTION_PARKED"),
                ({"profile": "live"}, "LIVE_EXECUTION_PARKED"),
                ({"promotion": True}, "promotion_forbidden"),
            ):
                with self.subTest(selectors=selectors):
                    self.assert_refuses(code, self.inspect, **selectors)
                    self.assert_refuses(code, self.reopen, receipt, **selectors)
                    self.assert_refuses(code, self.reopen, receipt | selectors)
            archive.assert_not_called()

    def test_exact_literal_bytes_and_receipt(self):
        literal = b"'prefs'"
        self.assert_prefs_span(literal, {OUTSIDE: PAIR, MEMBER: self.source})
        start = self.source.index(literal)
        end = start + len(literal)
        expected = {
            "schema": "rea.electron.store_wiring/v1", **SCOPE, "status": "OK", "rc": 0,
            "live_status": "LIVE_EXECUTION_PARKED", "package_sha256": sha(self.path.read_bytes()),
            "workflow_members": [MEMBER],
            "rows": [{"member_id": MEMBER, "member_sha256": sha(self.source), "literal_value": "prefs",
                      "span": {"start": start, "end": end, "sha256": sha(literal)}}],
        }
        self.assertEqual(self.inspect(), expected)
        self.assertEqual(self.reopen(expected), expected)

    def test_quoted_literal_value_and_spelling(self):
        literal = rb'"prefs\x20\u00e9\uD83D\uDE00"'
        source = b'const Store=require("electron-store"); new Store({name:' + literal + b"});"
        self.write_archive({MEMBER: source}, [MEMBER])
        receipt = self.inspect()
        start = source.index(literal)
        self.assertEqual(receipt["rows"], [{
            "member_id": MEMBER, "member_sha256": sha(source), "literal_value": "prefs é😀",
            "span": {"start": start, "end": start + len(literal), "sha256": sha(literal)},
        }])
        self.assertEqual(self.reopen(receipt), receipt)

    def assert_prefs_span(self, literal, sources):
        self.write_archive(sources, [MEMBER])
        source = sources[MEMBER]
        start = source.index(literal)
        end = start + len(literal)
        archive = self.path.read_bytes()
        names = list(sources)
        member_offset = 8 + int.from_bytes(archive[4:8], "little") + sum(
            len(sources[name]) for name in names[:names.index(MEMBER)])
        cited = archive[member_offset + start:member_offset + end]
        self.assertEqual(cited, literal)
        receipt = self.inspect()
        self.assertEqual(receipt["rows"], [{
            "member_id": MEMBER, "member_sha256": sha(source), "literal_value": "prefs",
            "span": {"start": start, "end": end, "sha256": sha(cited)},
        }])
        self.assertEqual(self.reopen(receipt), receipt)
        # A receipt resealed without the row must not read back.
        self.assert_refuses("receipt_readback_mismatch", self.reopen, dict(receipt, rows=[]))

    def test_leading_hashbang_comment_preserves_span(self):
        cases = {
            "lf": HASHBANG + PAIR,
            "crlf": b"#!/usr/bin/env node\r\n" + PAIR,
            "cr": b"#!/usr/bin/env node\r" + PAIR,
            "line_separator": b"#!/usr/bin/env node" + "\u2028".encode() + PAIR,
            "paragraph_separator": b"#!/usr/bin/env node" + "\u2029".encode() + PAIR,
            "trailing_backslash": b"#!/usr/bin/env node\\\n" + PAIR,
            "empty_hashbang": b"#!\n" + PAIR,
            "opaque_contents": b"#!/usr/bin/env node /* '\xc3\xb1\n" + PAIR,
            "commented_pair": HASHBANG + self.source,
        }
        for label, source in cases.items():
            with self.subTest(label=label):
                self.assert_prefs_span(b"'prefs'", {MEMBER: source})

    def test_hashbang_after_byte_zero_is_not_a_comment(self):
        # Control: the same hashbang in the first two bytes is a comment.
        self.assert_prefs_span(b"'prefs'", {MEMBER: HASHBANG + PAIR})
        cases = {
            "after_constructor": PAIR + HASHBANG,
            "after_declaration": DECLARATION + b"\n" + HASHBANG + CONSTRUCTOR,
            "after_first_token": b"const " + HASHBANG + PAIR[len(b"const "):],
            "leading_space": b" " + HASHBANG + PAIR,
            "leading_newline": b"\n" + HASHBANG + PAIR,
            "leading_nbsp": b"\xc2\xa0" + HASHBANG + PAIR,
            "leading_line_comment": b"// note\n" + HASHBANG + PAIR,
            "leading_block_comment": b"/* note */" + HASHBANG + PAIR,
            "leading_bom": b"\xef\xbb\xbf" + HASHBANG + PAIR,
            "hash_without_bang": b"#\n" + PAIR,
            "unterminated_comment": b"#!/usr/bin/env node " + PAIR.replace(b"\n", b" "),
        }
        for label, source in cases.items():
            with self.subTest(label=label):
                self.write_archive({MEMBER: source}, [MEMBER])
                receipt = self.inspect()
                self.assertEqual(receipt["rows"], [])
                self.assertEqual(self.reopen(receipt), receipt)

    def test_hashbang_keeps_the_constructor_form(self):
        # Control: the unmodified pair after the hashbang still yields its row.
        self.assert_prefs_span(b"'prefs'", {MEMBER: HASHBANG + PAIR})
        cases = {
            "nested": b"{ " + PAIR + b" }",
            "extra_statement": PAIR + b" noop();",
            "wrong_module": PAIR.replace(b"electron-store", b"other-store"),
            "wrong_constructor": PAIR.replace(b"new Store", b"new Other"),
        }
        for label, source in cases.items():
            with self.subTest(label=label):
                self.write_archive({MEMBER: HASHBANG + source}, [MEMBER])
                self.assertEqual(self.inspect()["rows"], [])

    def test_unit_result_preserves_the_nested_records_and_command(self):
        result = json.loads((HERE / "UNIT_RESULT.json").read_bytes())
        self.assertEqual((result["unit"], result["tests_cmd"]), (UNIT, TESTS_CMD))
        b28, = result["prior_results"]
        self.assertEqual(b28["tests_cmd"], TESTS_CMD)
        b27, = b28["prior_results"]
        b26, = b27["prior_results"]
        identifiers, = b26["prior_results"]
        value, = identifiers["prior_results"]
        b20, = value["prior_results"]
        b19, = b20["prior_results"]
        b18, = b19["prior_results"]
        # UTF-8, indent 2, escaped non-ASCII and one closing LF, in the original key order.
        for record, unit, digest in (
            (b28, B28_UNIT, B28_UNIT_RESULT_SHA256),
            (b27, B27_UNIT, B27_UNIT_RESULT_SHA256),
            (b26, B26_UNIT, B26_UNIT_RESULT_SHA256),
            (identifiers, IDENTIFIER_UNIT, IDENTIFIER_UNIT_RESULT_SHA256),
            (value, VALUE_UNIT, VALUE_UNIT_RESULT_SHA256),
            (b20, B20_UNIT, B20_UNIT_RESULT_SHA256),
            (b19, B19_UNIT, B19_UNIT_RESULT_SHA256),
            (b18, B18_UNIT, B18_UNIT_RESULT_SHA256),
        ):
            with self.subTest(unit=unit):
                self.assertEqual(record["unit"], unit)
                self.assertEqual(sha((json.dumps(record, indent=2, ensure_ascii=True) + "\n").encode()), digest)
        self.assertEqual((HERE / "UNIT_RESULT.json").read_bytes(),
                         (json.dumps(result, indent=2, ensure_ascii=True) + "\n").encode())

    def test_unicode17_identifier_table_matches_verified_digest(self):
        table = HERE / "identifier_ranges.py"
        self.assertEqual(sha(table.read_bytes()), IDENTIFIER_TABLE_SHA256)
        result = json.loads((HERE / "UNIT_RESULT.json").read_bytes())
        b28, = result["prior_results"]
        b27, = b28["prior_results"]
        b26, = b27["prior_results"]
        identifiers, = b26["prior_results"]
        self.assertEqual(identifiers["unit"], IDENTIFIER_UNIT)
        self.assertIn("components/video-rea/binary/electron/store_wiring/identifier_ranges.py",
                      identifiers["files"])
        self.assertEqual(identifiers["oracles"]["identifier_parity"]["table_module_sha256"],
                         IDENTIFIER_TABLE_SHA256)

    def test_set_key_row_follows_the_constructor_row(self):
        source = set_key()
        receipt = self.assert_set_key(source, b"'prefs'", b"'theme'", ("prefs", "theme"))
        self.assertEqual(sha(encode_package_receipt(receipt)),
                         "c79803092f613602625e3ac25835b7000624c3c8305086474e2770aa8ea9cd73")
        # The receipt adds no key of its own, and each row holds the listed fields only.
        self.assertEqual(list(receipt), [
            "schema", "origin", "input_origin", "profile", "promotion", "status", "rc",
            "live_status", "package_sha256", "workflow_members", "rows",
        ])
        self.assertEqual(list(receipt["rows"][0]), ["member_id", "member_sha256", "literal_value", "span"])
        self.assertEqual(list(receipt["rows"][1]), [
            "member_id", "member_sha256", "kind", "store_name", "literal_value", "span",
        ])
        # The key differs from the value, and the span is not the one of the value.
        start = source.rindex(b"'dark'")
        self.assertLess(receipt["rows"][1]["span"]["start"], start)
        self.assertNotEqual(receipt["rows"][1]["span"]["sha256"], sha(b"'dark'"))

    def test_set_key_varies_binding_id_and_literals(self):
        for label, variation in VARIATIONS.items():
            identifier, store, store_value, key, key_value, value, value_value = variation
            with self.subTest(label=label):
                self.assertNotEqual(key, value)
                self.assertNotEqual(key_value, value_value)
                source = set_key(identifier, store, key, value)
                self.assert_set_key(source, store, key, (store_value, key_value))

    def test_set_key_span_survives_trivia_hashbang_and_line_continuation(self):
        for label, (source, literal) in TRIVIA.items():
            with self.subTest(label=label):
                self.assert_set_key(source, b"'prefs'", literal, ("prefs", "theme"))

    def test_constructor_only_receipts_are_unchanged(self):
        # Controls: the unbound constructor and one bound to a name each report the same
        # store-name row, without a key row.
        self.assert_prefs_span(b"'prefs'", {MEMBER: PAIR})
        self.assert_store_only(bound())
        # The receipts of the B18 and B19 constructor-only members keep their bytes.
        sources = {
            "baseline": {OUTSIDE: PAIR, MEMBER: self.source},
            "leading_hashbang": {MEMBER: HASHBANG + PAIR},
            "leading_bom": {MEMBER: b"\xef\xbb\xbf" + PAIR},
            "nbsp_between_tokens": {MEMBER: PAIR.replace(b"const ", b"const\xc2\xa0", 1)},
            "crlf_continuation": {MEMBER: PAIR.replace(b"'prefs'", b"'pre\\\r\nfs'")},
        }
        self.assertEqual(sources.keys(), CONSTRUCTOR_ONLY_RECEIPTS.keys())
        for label, members in sources.items():
            with self.subTest(label=label):
                self.write_archive(members, [MEMBER])
                receipt = self.inspect()
                self.assertEqual(len(receipt["rows"]), 1)
                self.assertNotIn("kind", receipt["rows"][0])
                self.assertEqual(sha(encode_package_receipt(receipt)), CONSTRUCTOR_ONLY_RECEIPTS[label])
                self.assertEqual(self.reopen(receipt), receipt)

    def test_commented_set_calls_yield_only_the_store_name(self):
        # Control: the same call outside a comment reports its key.
        self.assert_set_key(set_key(), b"'prefs'", b"'theme'", ("prefs", "theme"))
        for label, source in COMMENTED_CALLS.items():
            with self.subTest(label=label):
                self.assert_store_only(source)
        # A comment beside a live call leaves the key of the live call.
        live = bound() + b"// other.set('x','y');\n" + CALL
        self.assert_set_key(live, b"'prefs'", b"'theme'", ("prefs", "theme"))

    def test_computed_key_calls_yield_only_the_store_name(self):
        # Control: one quoted key reports its key.
        self.assert_set_key(set_key(), b"'prefs'", b"'theme'", ("prefs", "theme"))
        for label, call in (COMPUTED_KEYS | BOUNDARY_KEYS).items():
            with self.subTest(label=label):
                self.assert_store_only(bound() + call)

    def test_different_receiver_calls_yield_only_the_store_name(self):
        # Control: the call on the bound name reports its key.
        self.assert_set_key(set_key(), b"'prefs'", b"'theme'", ("prefs", "theme"))
        for label, call in OTHER_RECEIVERS.items():
            with self.subTest(label=label):
                self.assert_store_only(bound() + call)

    def test_bound_constructor_keeps_extra_statement_refusals(self):
        # Control: the one call of set is supported and reports its key.
        self.assert_set_key(set_key(), b"'prefs'", b"'theme'", ("prefs", "theme"))
        for label, source in OTHER_STATEMENTS.items():
            with self.subTest(label=label):
                self.assert_unsupported(source)

    def test_binding_id_is_one_valid_unshadowed_name(self):
        # Control: an ordinary name binds the constructor to the call.
        self.assert_set_key(set_key(b"prefs"), b"'prefs'", b"'theme'", ("prefs", "theme"))
        for label, source in INVALID_BINDINGS.items():
            with self.subTest(label=label):
                self.assert_unsupported(source)
        for name in RESERVED_NAMES:
            with self.subTest(name=name):
                self.assert_unsupported(set_key(name.encode()) + b" " + name.encode() + b".set('theme','dark');")

    def test_binding_and_receiver_are_ecmascript_identifiers(self):
        # A name outside ASCII binds the constructor and receives the call.
        self.assert_set_key(set_key("\u03c0".encode()), b"'prefs'", b"'theme'", ("prefs", "theme"))
        # Two spellings of one name are one name once their escapes decode.
        for label, (binding, receiver) in SAME_NAME.items():
            with self.subTest(label=label):
                self.assert_set_key(call_on(binding, receiver), b"'prefs'", b"'theme'", ("prefs", "theme"))
        # Two spellings of two names leave the call on another receiver.
        for label, (binding, receiver) in OTHER_NAMES.items():
            with self.subTest(label=label):
                self.assert_store_only(call_on(binding, receiver))

    def test_invalid_identifier_spellings_yield_no_rows(self):
        # Control: an escaped binding still reports both rows.
        self.assert_set_key(call_on(rb"\u0070refs", b"prefs"), b"'prefs'", b"'theme'", ("prefs", "theme"))
        for label, (binding, receiver) in INVALID_NAMES.items():
            with self.subTest(label=label):
                self.assert_unsupported(call_on(binding, receiver))

    def test_unicode17_binding_preserves_original_spans(self):
        binding = rb"\u1C89"
        source = call_on(binding, "\u1C89".encode())
        receipt = self.assert_set_key(source, b"'prefs'", b"'theme'", ("prefs", "theme"))
        for index, row in enumerate(receipt["rows"]):
            with self.subTest(kind=row.get("kind", "constructor")):
                shifted = copy.deepcopy(receipt)
                start = row["span"]["start"] + 1
                end = row["span"]["end"] + 1
                shifted["rows"][index]["span"] = {
                    "start": start, "end": end, "sha256": sha(source[start:end]),
                }
                self.assert_refuses("receipt_readback_mismatch", self.reopen, shifted)
        self.assert_store_only(call_on(binding, "\u1C8A".encode()))

    def test_unicode17_continue_only_character(self):
        for spelling in (rb"\u0897", "\u0897".encode()):
            with self.subTest(spelling=spelling):
                self.assert_set_key(set_key(b"a" + spelling), b"'prefs'", b"'theme'", ("prefs", "theme"))
                self.assert_unsupported(set_key(spelling + b"a"))

    def test_unicode17_rejects_nonidentifier_code_points(self):
        for prefix, suffix in ((b"", b"a"), (b"a", b"")):
            with self.subTest(prefix=prefix, suffix=suffix):
                control = set_key(prefix + "\u1C89".encode() + suffix)
                self.assert_set_key(control, b"'prefs'", b"'theme'", ("prefs", "theme"))
                for char in ("\u1C8B", "\u0378", "\u2E2F"):
                    for spelling in (rf"\u{ord(char):04X}".encode(), char.encode()):
                        with self.subTest(spelling=spelling):
                            self.assert_unsupported(set_key(prefix + spelling + suffix))

    def test_undecodable_value_leaves_the_store_row(self):
        # Control: the value 'dark' reports the key.
        self.assert_set_key(set_key(), b"'prefs'", b"'theme'", ("prefs", "theme"))
        for label, value in UNDECODABLE_VALUES.items():
            with self.subTest(label=label):
                source = set_key(value=value)
                # Only the value differs from the source of the control.
                self.assertEqual(source.replace(value, b"'dark'"), set_key())
                self.assert_store_only(source)

    def test_lone_surrogate_escape_is_allowed_only_in_the_value(self):
        for literal in (rb"'\uD800'", rb"'\u{D800}'"):
            with self.subTest(literal=literal):
                source = set_key(value=literal)
                receipt = self.assert_set_key(source, b"'prefs'", b"'theme'", ("prefs", "theme"))
                encoded = encode_package_receipt(receipt).lower()
                self.assertNotIn(literal[1:-1].lower(), encoded)
                self.assertNotIn(rb"\ud800", encoded)
                self.assert_store_only(set_key(key=literal))
                self.assert_unsupported(set_key(store=literal))

    def test_the_call_method_is_the_final_name(self):
        # Control: the call on the bound name reports its key.
        self.assert_set_key(set_key(), b"'prefs'", b"'theme'", ("prefs", "theme"))
        # The first property named set is not the method. The receiver is prefs.set.child,
        # so exactly the store row survives readback.
        self.assert_store_only(bound() + b"prefs.set.child.set('theme','dark');")
        # An escaped method name is the method once its escape decodes.
        self.assert_set_key(
            bound() + rb"prefs.s\u0065t('theme','dark');", b"'prefs'", b"'theme'", ("prefs", "theme")
        )
        # A chain through set that ends in another name is no call of set.
        for call in (b"prefs.set.child.get('theme');", b"prefs.set.call('theme','dark');",
                     rb"prefs.s\u0065u('theme','dark');"):
            with self.subTest(call=call):
                self.assert_unsupported(bound() + call)

    def test_argument_delimiters_match_their_openers(self):
        # Control: one quoted key reports its key.
        self.assert_set_key(set_key(), b"'prefs'", b"'theme'", ("prefs", "theme"))
        # Brackets of matching kinds around a computed key leave the store row.
        for label, call in MATCHING_DELIMITERS.items():
            with self.subTest(label=label):
                self.assert_store_only(bound() + call)
        # A closer of another kind leaves the extent of the call unknown.
        for label, call in MISMATCHED_DELIMITERS.items():
            with self.subTest(label=label):
                self.assert_unsupported(bound() + call)
        # Side by side: one byte turns the array into a malformed tail.
        self.assert_store_only(bound() + b"prefs.set([foo],'dark');")
        self.assert_unsupported(bound() + b"prefs.set([foo},'dark');")

    def test_numbers_are_numeric_literals(self):
        # Control: an ordinary number is one computed key.
        self.assert_store_only(bound() + b"prefs.set(123,'dark');")
        for number in NUMBERS:
            with self.subTest(number=number):
                self.assert_store_only(bound() + b"prefs.set(" + number + b",'dark');")
        # The shared byte lexer reads any word that a digit begins. One that is no number
        # leaves the member unsupported.
        for number in MALFORMED_NUMBERS:
            with self.subTest(number=number):
                self.assert_unsupported(bound() + b"prefs.set(" + number + b",'dark');")

    def test_literal_that_does_not_end_leaves_no_rows(self):
        # Control: a template literal and a regular expression literal are each one argument.
        for call in (b"prefs.set(`theme`,'dark');", b"prefs.set(/t/.source,'dark');"):
            with self.subTest(call=call):
                self.assert_store_only(bound() + call)
        for label, call in UNTERMINATED_LITERALS.items():
            with self.subTest(label=label):
                self.assert_unsupported(bound() + call)

    def test_resealed_key_row_on_the_value_is_refused(self):
        source = set_key()
        self.assert_set_key(source, b"'prefs'", b"'theme'", ("prefs", "theme"))
        receipt = self.inspect()
        key_row = receipt["rows"][1]
        value = b"'dark'"
        start = source.rindex(value)
        on_value = {"start": start, "end": start + len(value), "sha256": sha(value)}
        # The key differs from the value in value, in bytes and in span.
        self.assertNotEqual(key_row["literal_value"], "dark")
        self.assertNotEqual(key_row["span"], on_value)
        # The unmodified receipt reads back, so each refusal below is a content mismatch.
        self.assertEqual(self.reopen(copy.deepcopy(receipt)), receipt)
        # Span moved to V.
        moved = copy.deepcopy(receipt)
        moved["rows"][1]["span"] = dict(on_value)
        self.assert_refuses("receipt_readback_mismatch", self.reopen, moved)
        # Then span and literal_value both taken from V.
        renamed = copy.deepcopy(moved)
        renamed["rows"][1]["literal_value"] = "dark"
        self.assert_refuses("receipt_readback_mismatch", self.reopen, renamed)

        start, end = key_row["span"]["start"], key_row["span"]["end"]
        changes = {
            "value_without_span": {"literal_value": "dark"},
            "store_name_is_key": {"store_name": "theme"},
            "other_kind": {"kind": "get_key"},
            "other_member_digest": {"member_sha256": "0" * 64},
            "shifted_span": {"span": {"start": start + 1, "end": end + 1,
                                      "sha256": sha(source[start + 1:end + 1])}},
        }
        for label, change in changes.items():
            with self.subTest(label=label):
                changed = copy.deepcopy(receipt)
                changed["rows"][1].update(change)
                self.assert_refuses("receipt_readback_mismatch", self.reopen, changed)
        rows = receipt["rows"]
        for label, changed_rows in {
            "key_row_omitted": rows[:1], "constructor_row_omitted": rows[1:],
            "key_row_duplicated": rows + [rows[1]], "rows_reversed": rows[::-1],
        }.items():
            with self.subTest(label=label):
                self.assert_refuses("receipt_readback_mismatch", self.reopen,
                                    dict(receipt, rows=changed_rows))

    def test_key_rows_follow_their_member_and_selection(self):
        first, middle, last = "private/a.cjs", "private/m.js", "private/z.js"
        self.write_archive({
            last: set_key(b"z", b"'last'", b"'zkey'", b"'zvalue'"), middle: PAIR,
            first: set_key(b"a", b"'first'", b"'akey'", b"'avalue'"), OUTSIDE: set_key(),
        }, [last, middle, first])
        receipt = self.inspect()
        self.assertEqual(receipt["workflow_members"], [first, middle, last])
        # Each key row follows the constructor row of its own member.
        self.assertEqual([(row["member_id"], row.get("kind"), row["literal_value"]) for row in receipt["rows"]],
                         [(first, None, "first"), (first, "set_key", "akey"), (middle, None, "prefs"),
                          (last, None, "last"), (last, "set_key", "zkey")])
        self.assertEqual(self.reopen(receipt), receipt)
        self.assertEqual(self.reopen(receipt, workflow_members=(first, middle, last)), receipt)
        swapped = copy.deepcopy(receipt)
        swapped["rows"][1], swapped["rows"][4] = swapped["rows"][4], swapped["rows"][1]
        self.assert_refuses("receipt_readback_mismatch", self.reopen, swapped)
        self.assert_refuses("receipt_readback_mismatch", self.reopen, receipt, workflow_members=[first])

    def test_key_receipt_keeps_the_scope_refusals(self):
        self.assert_set_key(set_key(), b"'prefs'", b"'theme'", ("prefs", "theme"))
        receipt = self.inspect()
        cases = [
            ({"promotion": True}, "promotion_forbidden"),
            ({"origin": "live"}, "LIVE_EXECUTION_PARKED"),
            ({"input_origin": "live"}, "LIVE_EXECUTION_PARKED"),
            ({"profile": "live"}, "LIVE_EXECUTION_PARKED"),
        ]
        with patch("binary.electron.store_wiring.reopen_package") as archive:
            for selectors, code in cases:
                with self.subTest(selectors=selectors):
                    self.assert_refuses(code, self.inspect, **selectors)
                    self.assert_refuses(code, self.reopen, receipt, **selectors)
                    # A receipt that claims the live scope is refused before archive access.
                    self.assert_refuses(code, self.reopen, receipt | selectors)
            archive.assert_not_called()

    def test_ecmascript_unicode_whitespace_preserves_span(self):
        other_spaces = "\u1680" + "".join(map(chr, range(0x2000, 0x200B))) + "\u2028\u2029\u202f\u205f\u3000"
        cases = {
            "leading_bom": b"\xef\xbb\xbf" + PAIR,
            "nbsp_between_tokens": PAIR.replace(b"const ", b"const\xc2\xa0", 1),
            "other_unicode_whitespace": PAIR.replace(b"const ", b"const" + other_spaces.encode(), 1),
        }
        for label, source in cases.items():
            with self.subTest(label=label):
                self.assert_prefs_span(b"'prefs'", {MEMBER: source})

    def test_crlf_line_continuation_preserves_span(self):
        literal = b"'pre\\\r\nfs'"
        self.assert_prefs_span(literal, {MEMBER: PAIR.replace(b"'prefs'", literal)})

    def test_nested_shadowed_and_extra_statements_yield_no_rows(self):
        cases = {
            "block": b"{ " + PAIR + b" }",
            "function": b"function f() { " + PAIR + b" }",
            "shadowed_require": b"const require = shadow; " + PAIR,
            "shadowed_store": DECLARATION + b" { const Store = shadow; " + CONSTRUCTOR + b" }",
            "extra_binding": DECLARATION.replace(b");", b"), alias = Store;") + CONSTRUCTOR,
            "extra_statement": PAIR + b" noop();",
            "extra_constructor": PAIR + CONSTRUCTOR,
            "wrong_module": PAIR.replace(b"electron-store", b"other-store"),
            "wrong_constructor": PAIR.replace(b"new Store", b"new Other"),
            "comment_only": b"/* " + PAIR + b" */",
            "string_only": b'"' + PAIR.replace(b"\n", b" ") + b'";',
            "unicode_comment_terminator": PAIR + "// decoy\u2028noop();".encode(),
            "unclosed_comment": PAIR + b"/*",
        }
        for label, source in cases.items():
            with self.subTest(label=label):
                self.write_archive({MEMBER: source}, [MEMBER])
                receipt = self.inspect()
                self.assertEqual(receipt["rows"], [])
                self.assertEqual(self.reopen(receipt), receipt)

    def test_unsupported_options_yield_no_rows(self):
        cases = {
            "extra": b"{name:'prefs',cwd:'fixture'}",
            "duplicate": b"{name:'prefs',name:'other'}",
            "shorthand": b"{name}",
            "computed": b"{['name']:'prefs'}",
            "spread": b"{...options,name:'prefs'}",
            "dynamic_value": b"{name:process.env.NAME}",
            "concatenation": b"{name:'pre'+'fs'}",
            "template": b"{name:`prefs`}",
            "null": b"{name:null}",
            "extra_argument": b"{name:'prefs'}, options",
            "invalid_escape": rb"{name:'\uGGGG'}",
            "unpaired_surrogate": rb"{name:'\uD800'}",
        }
        for label, options in cases.items():
            with self.subTest(label=label):
                source = DECLARATION + b" new Store(" + options + b");"
                self.write_archive({MEMBER: source}, [MEMBER])
                self.assertEqual(self.inspect()["rows"], [])

    def test_resealed_shifted_span_and_omission(self):
        receipt = self.inspect()
        shifted = copy.deepcopy(receipt)
        span = shifted["rows"][0]["span"]
        span["start"] += 1
        span["end"] += 1
        span["sha256"] = sha(self.source[span["start"]:span["end"]])
        self.assert_refuses("receipt_readback_mismatch", self.reopen, shifted)
        self.assert_refuses("receipt_readback_mismatch", self.reopen, dict(receipt, rows=[]))

    def test_rows_are_complete_and_ordered_by_member_id(self):
        first, second = "private/a.cjs", "private/z.js"
        self.write_archive({second: PAIR, first: PAIR}, [second, first])
        receipt = self.inspect()
        self.assertEqual(receipt["workflow_members"], [first, second])
        self.assertEqual([row["member_id"] for row in receipt["rows"]], [first, second])
        self.assertEqual(self.reopen(receipt, workflow_members=(first, second)), receipt)
        self.assert_refuses("receipt_readback_mismatch", self.reopen,
                            dict(receipt, rows=receipt["rows"][::-1]))
        self.assert_refuses("receipt_readback_mismatch", self.reopen, receipt, workflow_members=[first])

    def test_selector_refusals_precede_archive_access(self):
        receipt = self.inspect()
        cases = [
            ({"promotion": True}, "promotion_forbidden"),
            ({"promotion": 0}, "promotion_forbidden"),
            ({"origin": "live"}, "LIVE_EXECUTION_PARKED"),
            ({"input_origin": "live"}, "LIVE_EXECUTION_PARKED"),
            ({"profile": "live"}, "LIVE_EXECUTION_PARKED"),
        ]
        with patch("binary.electron.store_wiring.reopen_package") as archive:
            for selectors, code in cases:
                with self.subTest(selectors=selectors):
                    self.assert_refuses(code, self.inspect, **selectors)
                    self.assert_refuses(code, self.reopen, receipt, **selectors)
                    self.assert_refuses(code, self.reopen, receipt | selectors)
            archive.assert_not_called()

    def test_allowlist_and_source_budget(self):
        for selected in ([], [MEMBER, MEMBER], ["../outside.js"], ["private/../outside.js"]):
            with self.subTest(selected=selected):
                self.assert_refuses("workflow_allowlist_required", self.inspect, workflow_members=selected)
        self.assert_refuses("workflow_member_missing", self.inspect, workflow_members=["missing.js"])
        self.assert_refuses("unsupported_workflow_member", self.inspect, workflow_members=["prefs.json"])
        padded = PAIR + b" " * (MAX_SOURCE_BYTES - len(PAIR))
        self.write_archive({MEMBER: padded, OUTSIDE: padded + b" "}, [MEMBER])
        self.assertEqual(len(self.inspect()["rows"]), 1)
        self.assert_refuses("workflow_byte_budget", self.inspect, workflow_members=[OUTSIDE])

    def test_reopen_requires_current_pins(self):
        receipt = self.inspect()
        self.assert_refuses("receipt_pin_mismatch", self.reopen, receipt, receipt_sha256="0" * 64)
        self.path.write_bytes(pack({OUTSIDE: PAIR, MEMBER: self.source + b" "}))
        self.assert_refuses("package_pin_mismatch", self.reopen, receipt)


if __name__ == "__main__":
    unittest.main()
