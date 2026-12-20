# This module is a Python port of fast-diff 1.3.0
# (https://github.com/jhchen/fast-diff), which is a cut-down copy of Neil
# Fraser's diff-match-patch. Both are under the Apache License 2.0:
#
#   Copyright 2006 Google Inc.
#   Licensed under the Apache License, Version 2.0 (the "License");
#   you may not use this file except in compliance with the License.
#   You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
#   Unless required by applicable law or agreed to in writing, software
#   distributed under the License is distributed on an "AS IS" BASIS,
#   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#   See the License for the specific language governing permissions and
#   limitations under the License.
#
# Strings here are in UTF-16 code units (see _js.to_units), as in JavaScript,
# so every index and length is the same as fast-diff's.
"""Text diff with the same results as the npm package fast-diff 1.3.0."""

from __future__ import annotations

import re
from typing import Any

from ._js import from_units, to_units

__all__ = ["DELETE", "EQUAL", "INSERT", "diff", "diff_units"]

DELETE = -1
INSERT = 1
EQUAL = 0

Diff = list[Any]  # [operation, text]


def _sub(s: str, start: int, end: int | None = None) -> str:
    """JavaScript's ``substring``: negative indexes count as 0, swapped when reversed."""
    n = len(s)
    start = min(max(start, 0), n)
    end = n if end is None else min(max(end, 0), n)
    if start > end:
        start, end = end, start
    return s[start:end]


def _is_pair_start(s: str, i: int) -> bool:
    return 0 <= i < len(s) and "\ud800" <= s[i] <= "\udbff"


def _is_pair_end(s: str, i: int) -> bool:
    return 0 <= i < len(s) and "\udc00" <= s[i] <= "\udfff"


def _starts_with_pair_end(s: str) -> bool:
    return _is_pair_end(s, 0)


def _ends_with_pair_start(s: str) -> bool:
    return _is_pair_start(s, len(s) - 1)


def diff_main(
    text1: str, text2: str, cursor_pos: Any = None, cleanup: bool = False, fix_unicode: bool = False
) -> list[Diff]:
    if text1 == text2:
        if text1:
            return [[EQUAL, text1]]
        return []

    if cursor_pos is not None:
        editdiff = _find_cursor_edit_diff(text1, text2, cursor_pos)
        if editdiff:
            return editdiff

    commonlength = _common_prefix(text1, text2)
    commonprefix = text1[:commonlength]
    text1 = text1[commonlength:]
    text2 = text2[commonlength:]

    commonlength = _common_suffix(text1, text2)
    commonsuffix = text1[len(text1) - commonlength :]
    text1 = text1[: len(text1) - commonlength]
    text2 = text2[: len(text2) - commonlength]

    diffs = _compute(text1, text2)

    if commonprefix:
        diffs.insert(0, [EQUAL, commonprefix])
    if commonsuffix:
        diffs.append([EQUAL, commonsuffix])
    _cleanup_merge(diffs, fix_unicode)
    if cleanup:
        _cleanup_semantic(diffs)
    return diffs


def _compute(text1: str, text2: str) -> list[Diff]:
    if not text1:
        return [[INSERT, text2]]
    if not text2:
        return [[DELETE, text1]]

    if len(text1) > len(text2):
        longtext, shorttext = text1, text2
    else:
        longtext, shorttext = text2, text1
    i = longtext.find(shorttext)
    if i != -1:
        diffs = [
            [INSERT, longtext[:i]],
            [EQUAL, shorttext],
            [INSERT, longtext[i + len(shorttext) :]],
        ]
        if len(text1) > len(text2):
            diffs[0][0] = diffs[2][0] = DELETE
        return diffs

    if len(shorttext) == 1:
        return [[DELETE, text1], [INSERT, text2]]

    hm = _half_match(text1, text2)
    if hm:
        text1_a, text1_b, text2_a, text2_b, mid_common = hm
        diffs_a = diff_main(text1_a, text2_a)
        diffs_b = diff_main(text1_b, text2_b)
        return [*diffs_a, [EQUAL, mid_common], *diffs_b]

    return _bisect(text1, text2)


def _bisect(text1: str, text2: str) -> list[Diff]:
    text1_length = len(text1)
    text2_length = len(text2)
    max_d = (text1_length + text2_length + 1) // 2
    v_offset = max_d
    v_length = 2 * max_d
    v1 = [-1] * v_length
    v2 = [-1] * v_length
    v1[v_offset + 1] = 0
    v2[v_offset + 1] = 0
    delta = text1_length - text2_length
    front = delta % 2 != 0
    k1start = k1end = k2start = k2end = 0
    for d in range(max_d):
        k1 = -d + k1start
        while k1 <= d - k1end:
            k1_offset = v_offset + k1
            if k1 == -d or (k1 != d and v1[k1_offset - 1] < v1[k1_offset + 1]):
                x1 = v1[k1_offset + 1]
            else:
                x1 = v1[k1_offset - 1] + 1
            y1 = x1 - k1
            while x1 < text1_length and y1 < text2_length and text1[x1] == text2[y1]:
                x1 += 1
                y1 += 1
            v1[k1_offset] = x1
            if x1 > text1_length:
                k1end += 2
            elif y1 > text2_length:
                k1start += 2
            elif front:
                k2_offset = v_offset + delta - k1
                if 0 <= k2_offset < v_length and v2[k2_offset] != -1:
                    x2 = text1_length - v2[k2_offset]
                    if x1 >= x2:
                        return _bisect_split(text1, text2, x1, y1)
            k1 += 2

        k2 = -d + k2start
        while k2 <= d - k2end:
            k2_offset = v_offset + k2
            if k2 == -d or (k2 != d and v2[k2_offset - 1] < v2[k2_offset + 1]):
                x2 = v2[k2_offset + 1]
            else:
                x2 = v2[k2_offset - 1] + 1
            y2 = x2 - k2
            while (
                x2 < text1_length and y2 < text2_length and text1[text1_length - x2 - 1] == text2[text2_length - y2 - 1]
            ):
                x2 += 1
                y2 += 1
            v2[k2_offset] = x2
            if x2 > text1_length:
                k2end += 2
            elif y2 > text2_length:
                k2start += 2
            elif not front:
                k1_offset = v_offset + delta - k2
                if 0 <= k1_offset < v_length and v1[k1_offset] != -1:
                    x1 = v1[k1_offset]
                    y1 = v_offset + x1 - k1_offset
                    x2 = text1_length - x2
                    if x1 >= x2:
                        return _bisect_split(text1, text2, x1, y1)
            k2 += 2
    return [[DELETE, text1], [INSERT, text2]]


def _bisect_split(text1: str, text2: str, x: int, y: int) -> list[Diff]:
    diffs = diff_main(text1[:x], text2[:y])
    diffsb = diff_main(text1[x:], text2[y:])
    return diffs + diffsb


def _common_prefix(text1: str, text2: str) -> int:
    if not text1 or not text2 or text1[0] != text2[0]:
        return 0
    pointermin = 0
    pointermax = min(len(text1), len(text2))
    pointermid = pointermax
    pointerstart = 0
    while pointermin < pointermid:
        if text1[pointerstart:pointermid] == text2[pointerstart:pointermid]:
            pointermin = pointermid
            pointerstart = pointermin
        else:
            pointermax = pointermid
        pointermid = (pointermax - pointermin) // 2 + pointermin
    if _is_pair_start(text1, pointermid - 1):
        pointermid -= 1
    return pointermid


def _common_overlap(text1: str, text2: str) -> int:
    text1_length = len(text1)
    text2_length = len(text2)
    if text1_length == 0 or text2_length == 0:
        return 0
    if text1_length > text2_length:
        text1 = text1[text1_length - text2_length :]
    elif text1_length < text2_length:
        text2 = text2[:text1_length]
    text_length = min(text1_length, text2_length)
    if text1 == text2:
        return text_length

    best = 0
    length = 1
    while True:
        pattern = _sub(text1, text_length - length)
        found = text2.find(pattern)
        if found == -1:
            return best
        length += found
        if found == 0 or _sub(text1, text_length - length) == _sub(text2, 0, length):
            best = length
            length += 1


def _common_suffix(text1: str, text2: str) -> int:
    if not text1 or not text2 or text1[-1] != text2[-1]:
        return 0
    pointermin = 0
    pointermax = min(len(text1), len(text2))
    pointermid = pointermax
    pointerend = 0
    while pointermin < pointermid:
        if (
            text1[len(text1) - pointermid : len(text1) - pointerend]
            == text2[len(text2) - pointermid : len(text2) - pointerend]
        ):
            pointermin = pointermid
            pointerend = pointermin
        else:
            pointermax = pointermid
        pointermid = (pointermax - pointermin) // 2 + pointermin
    if _is_pair_end(text1, len(text1) - pointermid):
        pointermid -= 1
    return pointermid


def _half_match_i(longtext: str, shorttext: str, i: int) -> list[str] | None:
    seed = longtext[i : i + len(longtext) // 4]
    j = -1
    best_common = ""
    best_longtext_a = best_longtext_b = best_shorttext_a = best_shorttext_b = ""
    while True:
        j = shorttext.find(seed, j + 1)
        if j == -1:
            break
        prefix_length = _common_prefix(longtext[i:], shorttext[j:])
        suffix_length = _common_suffix(longtext[:i], shorttext[:j])
        if len(best_common) < suffix_length + prefix_length:
            best_common = _sub(shorttext, j - suffix_length, j) + shorttext[j : j + prefix_length]
            best_longtext_a = _sub(longtext, 0, i - suffix_length)
            best_longtext_b = longtext[i + prefix_length :]
            best_shorttext_a = _sub(shorttext, 0, j - suffix_length)
            best_shorttext_b = shorttext[j + prefix_length :]
    if len(best_common) * 2 >= len(longtext):
        return [best_longtext_a, best_longtext_b, best_shorttext_a, best_shorttext_b, best_common]
    return None


def _half_match(text1: str, text2: str) -> list[str] | None:
    if len(text1) > len(text2):
        longtext, shorttext = text1, text2
    else:
        longtext, shorttext = text2, text1
    if len(longtext) < 4 or len(shorttext) * 2 < len(longtext):
        return None

    hm1 = _half_match_i(longtext, shorttext, -(-len(longtext) // 4))
    hm2 = _half_match_i(longtext, shorttext, -(-len(longtext) // 2))
    if not hm1 and not hm2:
        return None
    if not hm2:
        hm = hm1
    elif not hm1:
        hm = hm2
    else:
        hm = hm1 if len(hm1[4]) > len(hm2[4]) else hm2
    assert hm is not None

    if len(text1) > len(text2):
        text1_a, text1_b, text2_a, text2_b = hm[0], hm[1], hm[2], hm[3]
    else:
        text2_a, text2_b, text1_a, text1_b = hm[0], hm[1], hm[2], hm[3]
    return [text1_a, text1_b, text2_a, text2_b, hm[4]]


def _cleanup_semantic(diffs: list[Diff]) -> None:
    changes = False
    # A stack of equality indexes kept the way fast-diff keeps it: its length
    # counter can go below zero, and the next pushes then land at negative
    # indexes. A dict copies that exactly.
    equalities: dict[int, int] = {}
    equalities_length = 0
    lastequality: str | None = None
    pointer = 0
    length_insertions1 = length_deletions1 = 0
    length_insertions2 = length_deletions2 = 0
    while pointer < len(diffs):
        if diffs[pointer][0] == EQUAL:
            equalities[equalities_length] = pointer
            equalities_length += 1
            length_insertions1 = length_insertions2
            length_deletions1 = length_deletions2
            length_insertions2 = 0
            length_deletions2 = 0
            lastequality = diffs[pointer][1]
        else:
            if diffs[pointer][0] == INSERT:
                length_insertions2 += len(diffs[pointer][1])
            else:
                length_deletions2 += len(diffs[pointer][1])
            if (
                lastequality
                and len(lastequality) <= max(length_insertions1, length_deletions1)
                and len(lastequality) <= max(length_insertions2, length_deletions2)
            ):
                top = equalities[equalities_length - 1]
                diffs.insert(top, [DELETE, lastequality])
                diffs[top + 1][0] = INSERT
                equalities_length -= 2
                pointer = equalities[equalities_length - 1] if equalities_length > 0 else -1
                length_insertions1 = length_deletions1 = 0
                length_insertions2 = length_deletions2 = 0
                lastequality = None
                changes = True
        pointer += 1

    if changes:
        _cleanup_merge(diffs)
    _cleanup_semantic_lossless(diffs)

    pointer = 1
    while pointer < len(diffs):
        if diffs[pointer - 1][0] == DELETE and diffs[pointer][0] == INSERT:
            deletion = diffs[pointer - 1][1]
            insertion = diffs[pointer][1]
            overlap_length1 = _common_overlap(deletion, insertion)
            overlap_length2 = _common_overlap(insertion, deletion)
            if overlap_length1 >= overlap_length2:
                if overlap_length1 >= len(deletion) / 2 or overlap_length1 >= len(insertion) / 2:
                    diffs.insert(pointer, [EQUAL, insertion[:overlap_length1]])
                    diffs[pointer - 1][1] = deletion[: len(deletion) - overlap_length1]
                    diffs[pointer + 1][1] = insertion[overlap_length1:]
                    pointer += 1
            elif overlap_length2 >= len(deletion) / 2 or overlap_length2 >= len(insertion) / 2:
                diffs.insert(pointer, [EQUAL, deletion[:overlap_length2]])
                diffs[pointer - 1][0] = INSERT
                diffs[pointer - 1][1] = insertion[: len(insertion) - overlap_length2]
                diffs[pointer + 1][0] = DELETE
                diffs[pointer + 1][1] = deletion[overlap_length2:]
                pointer += 1
            pointer += 1
        pointer += 1


# JavaScript's \s, which differs from Python's.
_WHITESPACE = (
    "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000\ufeff"
)
_NON_ALNUM = re.compile(r"[^a-zA-Z0-9]")
_BLANKLINE_END = re.compile(r"\n\r?\n\Z")
_BLANKLINE_START = re.compile(r"\A\r?\n\r?\n")


def _semantic_score(one: str, two: str) -> int:
    if not one or not two:
        return 6
    char1 = one[-1]
    char2 = two[0]
    non_alnum1 = _NON_ALNUM.match(char1) is not None
    non_alnum2 = _NON_ALNUM.match(char2) is not None
    whitespace1 = non_alnum1 and char1 in _WHITESPACE
    whitespace2 = non_alnum2 and char2 in _WHITESPACE
    line_break1 = whitespace1 and char1 in "\r\n"
    line_break2 = whitespace2 and char2 in "\r\n"
    blank_line1 = line_break1 and _BLANKLINE_END.search(one) is not None
    blank_line2 = line_break2 and _BLANKLINE_START.search(two) is not None
    if blank_line1 or blank_line2:
        return 5
    if line_break1 or line_break2:
        return 4
    if non_alnum1 and not whitespace1 and whitespace2:
        return 3
    if whitespace1 or whitespace2:
        return 2
    if non_alnum1 or non_alnum2:
        return 1
    return 0


def _cleanup_semantic_lossless(diffs: list[Diff]) -> None:
    pointer = 1
    while pointer < len(diffs) - 1:
        if diffs[pointer - 1][0] == EQUAL and diffs[pointer + 1][0] == EQUAL:
            equality1 = diffs[pointer - 1][1]
            edit = diffs[pointer][1]
            equality2 = diffs[pointer + 1][1]

            common_offset = _common_suffix(equality1, edit)
            if common_offset:
                common_string = edit[len(edit) - common_offset :]
                equality1 = equality1[: len(equality1) - common_offset]
                edit = common_string + edit[: len(edit) - common_offset]
                equality2 = common_string + equality2

            best_equality1 = equality1
            best_edit = edit
            best_equality2 = equality2
            best_score = _semantic_score(equality1, edit) + _semantic_score(edit, equality2)
            while edit[:1] == equality2[:1]:
                equality1 += edit[:1]
                edit = edit[1:] + equality2[:1]
                equality2 = equality2[1:]
                score = _semantic_score(equality1, edit) + _semantic_score(edit, equality2)
                if score >= best_score:
                    best_score = score
                    best_equality1 = equality1
                    best_edit = edit
                    best_equality2 = equality2

            if diffs[pointer - 1][1] != best_equality1:
                if best_equality1:
                    diffs[pointer - 1][1] = best_equality1
                else:
                    del diffs[pointer - 1]
                    pointer -= 1
                diffs[pointer][1] = best_edit
                if best_equality2:
                    diffs[pointer + 1][1] = best_equality2
                else:
                    del diffs[pointer + 1]
                    pointer -= 1
        pointer += 1


def _cleanup_merge(diffs: list[Diff], fix_unicode: bool = False) -> None:
    diffs.append([EQUAL, ""])
    pointer = 0
    count_delete = 0
    count_insert = 0
    text_delete = ""
    text_insert = ""
    while pointer < len(diffs):
        if pointer < len(diffs) - 1 and not diffs[pointer][1]:
            del diffs[pointer]
            continue
        op = diffs[pointer][0]
        if op == INSERT:
            count_insert += 1
            text_insert += diffs[pointer][1]
            pointer += 1
        elif op == DELETE:
            count_delete += 1
            text_delete += diffs[pointer][1]
            pointer += 1
        elif op == EQUAL:
            previous_equality = pointer - count_insert - count_delete - 1
            if fix_unicode:
                if previous_equality >= 0 and _ends_with_pair_start(diffs[previous_equality][1]):
                    stray = diffs[previous_equality][1][-1:]
                    diffs[previous_equality][1] = diffs[previous_equality][1][:-1]
                    text_delete = stray + text_delete
                    text_insert = stray + text_insert
                    if not diffs[previous_equality][1]:
                        del diffs[previous_equality]
                        pointer -= 1
                        k = previous_equality - 1
                        if k >= 0 and diffs[k][0] == INSERT:
                            count_insert += 1
                            text_insert = diffs[k][1] + text_insert
                            k -= 1
                        if k >= 0 and diffs[k][0] == DELETE:
                            count_delete += 1
                            text_delete = diffs[k][1] + text_delete
                            k -= 1
                        previous_equality = k
                if _starts_with_pair_end(diffs[pointer][1]):
                    stray = diffs[pointer][1][:1]
                    diffs[pointer][1] = diffs[pointer][1][1:]
                    text_delete += stray
                    text_insert += stray
            if pointer < len(diffs) - 1 and not diffs[pointer][1]:
                del diffs[pointer]
                continue
            if text_delete or text_insert:
                if text_delete and text_insert:
                    commonlength = _common_prefix(text_insert, text_delete)
                    if commonlength != 0:
                        if previous_equality >= 0:
                            diffs[previous_equality][1] += text_insert[:commonlength]
                        else:
                            diffs.insert(0, [EQUAL, text_insert[:commonlength]])
                            pointer += 1
                        text_insert = text_insert[commonlength:]
                        text_delete = text_delete[commonlength:]
                    commonlength = _common_suffix(text_insert, text_delete)
                    if commonlength != 0:
                        diffs[pointer][1] = text_insert[len(text_insert) - commonlength :] + diffs[pointer][1]
                        text_insert = text_insert[: len(text_insert) - commonlength]
                        text_delete = text_delete[: len(text_delete) - commonlength]
                n = count_insert + count_delete
                if not text_delete and not text_insert:
                    del diffs[pointer - n : pointer]
                    pointer -= n
                elif not text_delete:
                    diffs[pointer - n : pointer] = [[INSERT, text_insert]]
                    pointer = pointer - n + 1
                elif not text_insert:
                    diffs[pointer - n : pointer] = [[DELETE, text_delete]]
                    pointer = pointer - n + 1
                else:
                    diffs[pointer - n : pointer] = [[DELETE, text_delete], [INSERT, text_insert]]
                    pointer = pointer - n + 2
            if pointer != 0 and diffs[pointer - 1][0] == EQUAL:
                diffs[pointer - 1][1] += diffs[pointer][1]
                del diffs[pointer]
            else:
                pointer += 1
            count_insert = 0
            count_delete = 0
            text_delete = ""
            text_insert = ""
    if diffs[-1][1] == "":
        diffs.pop()

    changes = False
    pointer = 1
    while pointer < len(diffs) - 1:
        if diffs[pointer - 1][0] == EQUAL and diffs[pointer + 1][0] == EQUAL:
            prev = diffs[pointer - 1][1]
            cur = diffs[pointer][1]
            nxt = diffs[pointer + 1][1]
            if _sub(cur, len(cur) - len(prev)) == prev:
                diffs[pointer][1] = prev + _sub(cur, 0, len(cur) - len(prev))
                diffs[pointer + 1][1] = prev + nxt
                del diffs[pointer - 1]
                changes = True
            elif cur[: len(nxt)] == nxt:
                diffs[pointer - 1][1] += nxt
                diffs[pointer][1] = cur[len(nxt) :] + nxt
                del diffs[pointer + 1]
                changes = True
        pointer += 1
    if changes:
        _cleanup_merge(diffs, fix_unicode)


def _make_edit_splice(before: str, old_middle: str, new_middle: str, after: str) -> list[Diff] | None:
    if _ends_with_pair_start(before) or _starts_with_pair_end(after):
        return None
    tuples: list[Diff] = [[EQUAL, before], [DELETE, old_middle], [INSERT, new_middle], [EQUAL, after]]
    return [t for t in tuples if len(t[1]) > 0]


def _range(value: Any, name: str) -> Any:
    if isinstance(value, dict):
        return value.get(name, value.get(_snake(name)))
    return getattr(value, name, getattr(value, _snake(name), None))


def _snake(name: str) -> str:
    return "old_range" if name == "oldRange" else "new_range" if name == "newRange" else name


def _field(r: Any, name: str) -> Any:
    if isinstance(r, dict):
        return r[name]
    return getattr(r, name)


def _js_slice(s: str, start: int, end: int | None = None) -> str:
    """JavaScript's ``slice`` (negative indexes count from the end, like Python)."""
    return s[start:end]


def _find_cursor_edit_diff(old_text: str, new_text: str, cursor_pos: Any) -> list[Diff] | None:
    if isinstance(cursor_pos, (int, float)) and not isinstance(cursor_pos, bool):
        old_range: Any = {"index": int(cursor_pos), "length": 0}
        new_range: Any = None
    else:
        old_range = _range(cursor_pos, "oldRange")
        new_range = _range(cursor_pos, "newRange")
    old_length = len(old_text)
    new_length = len(new_text)
    old_range_length = _field(old_range, "length")
    if old_range_length == 0 and (new_range is None or _field(new_range, "length") == 0):
        old_cursor = int(_field(old_range, "index"))
        old_before = _js_slice(old_text, 0, old_cursor)
        old_after = _js_slice(old_text, old_cursor)
        maybe_new_cursor = int(_field(new_range, "index")) if new_range is not None else None

        # Is this an insert or delete right before old_cursor?
        new_cursor = old_cursor + new_length - old_length
        if (maybe_new_cursor is None or maybe_new_cursor == new_cursor) and 0 <= new_cursor <= new_length:
            new_before = new_text[:new_cursor]
            new_after = new_text[new_cursor:]
            if new_after == old_after:
                prefix_length = min(old_cursor, new_cursor)
                old_prefix = _js_slice(old_before, 0, prefix_length)
                new_prefix = _js_slice(new_before, 0, prefix_length)
                if old_prefix == new_prefix:
                    old_middle = _js_slice(old_before, prefix_length)
                    new_middle = _js_slice(new_before, prefix_length)
                    return _make_edit_splice(old_prefix, old_middle, new_middle, old_after)

        # Is this an insert or delete right after old_cursor?
        if maybe_new_cursor is None or maybe_new_cursor == old_cursor:
            cursor = old_cursor
            new_before = _js_slice(new_text, 0, cursor)
            new_after = _js_slice(new_text, cursor)
            if new_before == old_before:
                suffix_length = min(old_length - cursor, new_length - cursor)
                old_suffix = _js_slice(old_after, len(old_after) - suffix_length)
                new_suffix = _js_slice(new_after, len(new_after) - suffix_length)
                if old_suffix == new_suffix:
                    old_middle = _js_slice(old_after, 0, len(old_after) - suffix_length)
                    new_middle = _js_slice(new_after, 0, len(new_after) - suffix_length)
                    return _make_edit_splice(old_before, old_middle, new_middle, old_suffix)

    if old_range_length > 0 and new_range is not None and _field(new_range, "length") == 0:
        old_index = int(_field(old_range, "index"))
        old_prefix = _js_slice(old_text, 0, old_index)
        old_suffix = _js_slice(old_text, old_index + int(old_range_length))
        prefix_length = len(old_prefix)
        suffix_length = len(old_suffix)
        if new_length >= prefix_length + suffix_length:
            new_prefix = new_text[:prefix_length]
            new_suffix = _js_slice(new_text, new_length - suffix_length)
            if old_prefix == new_prefix and old_suffix == new_suffix:
                old_middle = _js_slice(old_text, prefix_length, old_length - suffix_length)
                new_middle = _js_slice(new_text, prefix_length, new_length - suffix_length)
                return _make_edit_splice(old_prefix, old_middle, new_middle, old_suffix)

    return None


def diff_units(text1: str, text2: str, cursor_pos: Any = None, cleanup: bool = False) -> list[Diff]:
    """fast-diff's ``diff()`` on strings that are already in UTF-16 code units."""
    return diff_main(text1, text2, cursor_pos, cleanup, True)


def diff(text1: str, text2: str, cursor_pos: Any = None, cleanup: bool = False) -> list[tuple[int, str]]:
    """fast-diff's ``diff(text1, text2, cursor_pos, cleanup)``.

    Returns ``(operation, text)`` pairs where operation is ``DELETE`` (-1),
    ``INSERT`` (1) or ``EQUAL`` (0). ``cursor_pos`` is an index into text1 in
    UTF-16 code units, or a dict ``{"oldRange": {"index", "length"},
    "newRange": {"index", "length"}}`` describing the selection before and
    after the edit; it helps pick the most likely edit.
    """
    result = diff_units(to_units(text1), to_units(text2), cursor_pos, cleanup)
    return [(op, from_units(text)) for op, text in result]
