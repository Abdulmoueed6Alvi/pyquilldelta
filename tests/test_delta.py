"""Behaviour of pyquilldelta on its own (no Node needed)."""

from __future__ import annotations

import contextlib
import json
import random
from typing import Any

import pytest

from compat import Gen
from pyquilldelta import Delta, DeltaError, OpIterator, attribute_map, op_length
from pyquilldelta._fast_diff import DELETE, EQUAL, INSERT
from pyquilldelta._fast_diff import diff as fast_diff


def test_build_merges_ops() -> None:
    d = Delta().insert("Hello").insert(" world", None).insert("!", {"bold": True}).retain(0).delete(0)
    assert d.ops == [{"insert": "Hello world"}, {"insert": "!", "attributes": {"bold": True}}]
    d = Delta().retain(2).retain(3).delete(1).delete(2)
    assert d.ops == [{"retain": 5}, {"delete": 3}]


def test_insert_goes_before_delete() -> None:
    assert Delta().delete(2).insert("x").ops == [{"insert": "x"}, {"delete": 2}]
    assert Delta().insert("a").delete(1).insert("b").ops == [{"insert": "ab"}, {"delete": 1}]


def test_push_copies_ops() -> None:
    attributes = {"bold": True}
    d = Delta().insert("a", attributes)
    attributes["bold"] = False
    assert d.ops == [{"insert": "a", "attributes": {"bold": True}}]


def test_constructor_shares_the_list() -> None:
    ops = [{"insert": "a"}]
    d = Delta(ops)
    assert d.ops is ops
    assert Delta({"ops": ops}).ops is ops
    assert Delta(d).ops is ops
    assert Delta().ops == []


def test_compose_readme_example() -> None:
    doc = Delta().insert("Gandalf", {"bold": True}).insert(" the ").insert("Grey", {"color": "#ccc"})
    change = Delta().retain(12).delete(4).insert("White", {"color": "#fff"})
    assert doc.compose(change).ops == [
        {"insert": "Gandalf", "attributes": {"bold": True}},
        {"insert": " the "},
        {"insert": "White", "attributes": {"color": "#fff"}},
    ]


def test_compose_removes_null_attributes_on_inserts_only() -> None:
    doc = Delta().insert("ab", {"bold": True, "italic": True})
    assert doc.compose(Delta().retain(2, {"bold": None})).ops == [{"insert": "ab", "attributes": {"italic": True}}]
    change = Delta().retain(2, {"bold": True}).compose(Delta().retain(2, {"bold": None}))
    assert change.ops == [{"retain": 2, "attributes": {"bold": None}}]


def test_transform_convergence() -> None:
    doc = Delta().insert("Hello\n")
    a = Delta().retain(5).insert(" there")
    b = Delta().retain(5).insert(" world").delete(1)
    a2 = b.transform(a, True)
    b2 = a.transform(b, False)
    assert doc.compose(b).compose(a2) == doc.compose(a).compose(b2)


def test_transform_position() -> None:
    change = Delta().retain(5).insert("abc").delete(2)
    assert change.transform_position(3) == 3
    assert change.transform_position(5) == 8
    assert change.transform_position(5, True) == 5
    assert change.transform_position(6) == 8
    assert change.transform(6) == 8


def test_diff_and_back() -> None:
    a = Delta().insert("Hello world\n")
    b = Delta().insert("Hello ").insert("brave", {"bold": True}).insert(" new world\n")
    change = a.diff(b)
    assert change.ops == [{"retain": 6}, {"attributes": {"bold": True}, "insert": "brave"}, {"insert": " new "}]
    assert a.compose(change) == b
    assert a.diff(a).ops == []
    assert a.diff(Delta(a.ops)).ops == []


def test_diff_needs_documents() -> None:
    with pytest.raises(DeltaError, match="diff\\(\\) called with non-document"):
        Delta().retain(1).diff(Delta().insert("a"))
    with pytest.raises(DeltaError, match="diff\\(\\) called on non-document"):
        Delta().insert("a").diff(Delta().delete(1))


def test_invert_undoes() -> None:
    base = Delta().insert("Hello", {"bold": True}).insert(" world\n")
    change = Delta().retain(2).delete(3).insert("y").retain(3, {"italic": True, "bold": None})
    after = base.compose(change)
    assert after.compose(change.invert(base)) == base


def test_slice_counts_utf16_units() -> None:
    d = Delta().insert("😀ab").insert({"image": "x.png"}).insert("cd")
    assert d.length() == 7
    assert d.slice(2, 5).ops == [{"insert": "ab"}, {"insert": {"image": "x.png"}}]
    # cutting through an emoji leaves half of it, as in JavaScript
    assert d.slice(1, 2).ops == [{"insert": "\ude00"}]
    joined = Delta().insert("\ud83d").insert("\ude00")
    assert joined.ops == [{"insert": "😀"}]


def test_change_length() -> None:
    assert Delta().retain(3).insert("ab").delete(4).insert({"x": 1}).change_length() == -1


def test_each_line() -> None:
    doc = (
        Delta()
        .insert("Title")
        .insert("\n", {"header": 1})
        .insert("Item", {"bold": True})
        .insert("\n", {"list": "bullet"})
        .insert("tail")
    )
    lines: list[Any] = []
    doc.each_line(lambda line, attrs, i: lines.append((line.ops, attrs, i)))
    assert lines == [
        ([{"insert": "Title"}], {"header": 1}, 0),
        ([{"insert": "Item", "attributes": {"bold": True}}], {"list": "bullet"}, 1),
        ([{"insert": "tail"}], {}, 2),
    ]
    seen: list[int] = []
    doc.each_line(lambda line, attrs, i: seen.append(i) or False)
    assert seen == [0]


def test_list_helpers() -> None:
    d = Delta().insert("a").insert({"image": "x"}).insert("b", {"bold": True})
    assert d.filter(lambda op: isinstance(op["insert"], str)) == [d.ops[0], d.ops[2]]
    assert d.map(op_length) == [1, 1, 1]
    passed, failed = d.partition(lambda op: "attributes" in op)
    assert passed == [d.ops[2]] and failed == d.ops[:2]
    assert d.reduce(lambda n, op: n + op_length(op), 0) == 3
    seen: list[Any] = []
    d.for_each(seen.append)
    assert seen == d.ops
    assert list(d) == d.ops


def test_concat_merges_at_the_seam() -> None:
    a = Delta().insert("a", {"bold": True})
    b = Delta().insert("b", {"bold": True}).insert("c")
    assert a.concat(b).ops == [{"insert": "ab", "attributes": {"bold": True}}, {"insert": "c"}]
    assert a.ops == [{"insert": "a", "attributes": {"bold": True}}]


def test_chop() -> None:
    assert Delta().insert("a").retain(3).chop().ops == [{"insert": "a"}]
    assert Delta().insert("a").retain(3, {"b": True}).chop().ops == [
        {"insert": "a"},
        {"retain": 3, "attributes": {"b": True}},
    ]


def test_op_iterator() -> None:
    it = OpIterator([{"insert": "abc", "attributes": {"b": True}}, {"retain": 2}, {"delete": 4}])
    assert it.peek_type() == "insert" and it.peek_length() == 3
    assert it.next(2) == {"attributes": {"b": True}, "insert": "ab"}
    assert it.rest() == [{"attributes": {"b": True}, "insert": "c"}, {"retain": 2}, {"delete": 4}]
    assert it.next() == {"attributes": {"b": True}, "insert": "c"}
    assert it.next(1) == {"retain": 1}
    assert it.next() == {"retain": 1}
    assert it.peek_type() == "delete"
    assert it.next() == {"delete": 4}
    assert not it.has_next()
    assert it.next() == {"retain": float("inf")}
    assert it.peek_type() == "retain"


def test_attribute_map() -> None:
    assert attribute_map.compose({"bold": True, "color": "red"}, {"color": None, "italic": True}) == {
        "italic": True,
        "bold": True,
    }
    assert attribute_map.compose({"bold": True}, {"bold": None}, keep_null=True) == {"bold": None}
    assert attribute_map.compose(None, None) is None
    assert attribute_map.diff({"bold": True, "color": "red"}, {"color": "blue"}) == {"bold": None, "color": "blue"}
    assert attribute_map.diff({"a": 1}, {"a": 1}) is None
    assert attribute_map.invert({"bold": True, "color": None}, {"color": "red"}) == {"color": "red", "bold": None}
    assert attribute_map.transform({"bold": True}, {"bold": False, "italic": True}, priority=True) == {"italic": True}
    assert attribute_map.transform({"bold": True}, {"bold": False}, priority=False) == {"bold": False}
    assert attribute_map.transform(None, {"bold": False}, priority=True) == {"bold": False}


def test_equality_is_strict_about_types() -> None:
    # 1 and True are different in JavaScript, so these do not merge
    d = Delta().insert("a", {"x": 1}).insert("b", {"x": True})
    assert len(d.ops) == 2
    assert Delta().insert("a", {"x": 1}) != Delta().insert("a", {"x": True})
    assert Delta().insert("a", {"x": 1}) == Delta().insert("a", {"x": 1.0})


def test_json_like_javascript() -> None:
    d = Delta().insert("a\u2028😀\ud800", {"size": 1.5, "n": 2.0, "big": 1e21, "10": 1})
    text = d.to_json()
    assert text == '{"ops":[{"insert":"a\u2028😀\\ud800","attributes":{"10":1,"size":1.5,"n":2,"big":1e+21}}]}'
    assert Delta.from_json(text).ops[0]["insert"] == "a\u2028😀\ud800"
    assert Delta.from_json('[{"insert": "x"}]').ops == [{"insert": "x"}]
    assert json.loads(d.to_json())["ops"][0]["attributes"]["10"] == 1


class TableEmbed:
    def compose(self, a: Any, b: Any, keep_null: bool) -> Any:
        return Delta(a).compose(Delta(b)).ops

    def invert(self, a: Any, b: Any) -> Any:
        return Delta(a).invert(Delta(b)).ops

    def transform(self, a: Any, b: Any, priority: bool) -> Any:
        return Delta(a).transform(Delta(b), priority).ops


def test_embed_handlers() -> None:
    Delta.register_embed("table", TableEmbed())
    try:
        doc = Delta().insert({"table": [{"insert": "cell\n"}]})
        change = Delta().retain({"table": [{"retain": 4, "attributes": {"bold": True}}]})
        after = doc.compose(change)
        assert after.ops == [
            {"insert": {"table": [{"insert": "cell", "attributes": {"bold": True}}, {"insert": "\n"}]}}
        ]
        assert after.compose(change.invert(doc)) == doc
        other = Delta().retain({"table": [{"insert": "x"}]})
        assert change.transform(other, True).ops == [{"retain": {"table": [{"insert": "x"}]}}]
    finally:
        Delta.unregister_embed("table")
    with pytest.raises(DeltaError, match='no handlers for embed type "table"'):
        Delta().insert({"table": []}).compose(Delta().retain({"table": []}))
    with pytest.raises(DeltaError, match="cannot retain a string"):
        Delta().insert("a").compose(Delta().retain({"table": []}))
    with pytest.raises(DeltaError, match="embed types not matched: image != table"):
        Delta().insert({"image": "x"}).compose(Delta().retain({"table": []}))


def test_fast_diff() -> None:
    assert fast_diff("Hello world", "Hello there world", cleanup=True) == [
        (EQUAL, "Hello "),
        (INSERT, "there "),
        (EQUAL, "world"),
    ]
    assert fast_diff("abc😀", "ab😁") == [(EQUAL, "ab"), (DELETE, "c😀"), (INSERT, "😁")]
    assert fast_diff("xxx", "xx", 1) == [(DELETE, "x"), (EQUAL, "xx")]
    assert fast_diff("xxx", "xx", 3) == [(EQUAL, "xx"), (DELETE, "x")]
    assert fast_diff("", "") == []


def test_diff_that_fast_diff_cannot_finish() -> None:
    # quill-delta throws a RangeError here too: the text splits an emoji in half
    with pytest.raises(DeltaError, match="maximum recursion depth"):
        Delta().insert("\ud83d\ude00").diff(Delta().insert("\ud83d \ude00"))


@pytest.mark.parametrize("seed", range(20))
def test_properties(seed: int) -> None:
    """Rules that hold for any document and changes."""
    gen = Gen(seed + 5000)
    r = random.Random(seed)
    for _ in range(40):
        doc = gen.document(max_ops=r.choice([3, 10]))
        a = gen.change(doc)
        b = gen.change(doc)
        try:
            after_a = doc.compose(a)
            after_b = doc.compose(b)
            # transform: both orders reach the same document
            left = after_a.compose(a.transform(b, True))
            right = after_b.compose(b.transform(a, False))
        except DeltaError:
            continue  # the generator makes some invalid changes on purpose
        assert left == right
        # invert undoes
        assert after_a.compose(a.invert(doc)) == doc
        # diff finds a change that gets there (unless a change split an emoji
        # in half, which quill-delta's diff cannot handle either)
        with contextlib.suppress(DeltaError):
            assert doc.compose(doc.diff(after_a)) == after_a
        # compose is associative
        c = gen.change(after_a)
        with contextlib.suppress(DeltaError):
            assert doc.compose(a).compose(c) == doc.compose(a.compose(c))
        # lengths add up
        assert after_a.length() == doc.length() + a.change_length()
