"""pyquilldelta against quill-delta 5.1.0 itself, run in Node (tests/js)."""

from __future__ import annotations

import os

import pytest

from compat import Gen, node_path, run_js, run_py, same

pytestmark = pytest.mark.skipif(node_path() is None, reason="needs node and `npm ci` in tests/js")


def seeds() -> list[int]:
    """QUILLDELTA_SEEDS: comma-separated seeds or ranges, such as "1-50" (default 1-3)."""
    out: list[int] = []
    for part in os.environ.get("QUILLDELTA_SEEDS", "1-3").split(","):
        first, _, last = part.strip().partition("-")
        out.extend(range(int(first), int(last or first) + 1))
    return out


CALLS = int(os.environ.get("QUILLDELTA_CALLS", "300"))

E = {"insert": {"delta": [{"insert": "cell\n"}]}}

HANDPICKED = [
    # compose
    {"op": "compose", "a": [{"insert": "Hello"}], "b": [{"retain": 5}, {"insert": " world"}]},
    {"op": "compose", "a": [{"insert": "Hello"}], "b": [{"retain": 2, "attributes": {"bold": True}}]},
    {
        "op": "compose",
        "a": [{"insert": "ab", "attributes": {"bold": True}}],
        "b": [{"retain": 1, "attributes": {"bold": None}}],
    },
    {
        "op": "compose",
        "a": [{"retain": 3, "attributes": {"bold": True}}],
        "b": [{"retain": 3, "attributes": {"bold": None}}],
    },
    {"op": "compose", "a": [{"insert": "abc"}], "b": [{"delete": 1}, {"retain": 1}, {"delete": 1}]},
    {"op": "compose", "a": [{"delete": 1}], "b": [{"insert": "x"}]},
    {"op": "compose", "a": [{"insert": {"image": "a.png"}}], "b": [{"retain": 1, "attributes": {"alt": "A"}}]},
    {"op": "compose", "a": [E], "b": [{"retain": {"delta": [{"retain": 4, "attributes": {"bold": True}}]}}]},
    {"op": "compose", "a": [{"retain": {"delta": [{"insert": "x"}]}}], "b": [{"retain": {"delta": [{"delete": 1}]}}]},
    {"op": "compose", "a": [{"insert": "a"}], "b": [{"retain": {"image": [{"insert": "x"}]}}]},
    {"op": "compose", "a": [{"insert": "😀b"}], "b": [{"retain": 1}, {"insert": "x"}]},
    {"op": "compose", "a": [{"insert": "ab", "attributes": None}], "b": [{"retain": 1, "attributes": {"x": 1}}]},
    {"op": "compose", "a": [{"insert": "ab", "attributes": {}}], "b": [{"retain": 1}]},
    # transform
    {"op": "transform", "a": [{"insert": "A"}], "b": [{"insert": "B"}], "priority": True},
    {"op": "transform", "a": [{"insert": "A"}], "b": [{"insert": "B"}], "priority": False},
    {"op": "transform", "a": [{"delete": 3}], "b": [{"retain": 1}, {"insert": "x"}], "priority": False},
    {
        "op": "transform",
        "a": [{"retain": 2, "attributes": {"bold": True}}],
        "b": [{"retain": 2, "attributes": {"bold": None, "i": True}}],
        "priority": True,
    },
    {
        "op": "transform",
        "a": [{"retain": {"delta": [{"insert": "a"}]}}],
        "b": [{"retain": {"delta": [{"insert": "b"}]}}],
        "priority": True,
    },
    {"op": "transform", "a": [{"retain": {}}], "b": [{"retain": {}}], "priority": True},
    {"op": "transformPosition", "a": [{"retain": 5}, {"insert": "x"}], "index": 5, "priority": True},
    {"op": "transformPosition", "a": [{"retain": 5}, {"insert": "x"}], "index": 5, "priority": False},
    {"op": "transformPosition", "a": [{"delete": 10}], "index": 4, "priority": False},
    # diff
    {"op": "diff", "a": [{"insert": "Hello world\n"}], "b": [{"insert": "Hello there world\n"}]},
    {"op": "diff", "a": [{"insert": "abc"}], "b": [{"insert": "abc", "attributes": {"bold": True}}]},
    {
        "op": "diff",
        "a": [{"insert": "a"}, {"insert": {"image": "x"}}],
        "b": [{"insert": "a"}, {"insert": {"image": "y"}}],
    },
    {"op": "diff", "a": [{"insert": "xxx"}], "b": [{"insert": "xx"}], "cursor": 1},
    {"op": "diff", "a": [{"insert": "xxx"}], "b": [{"insert": "xx"}], "cursor": 3},
    {"op": "diff", "a": [{"insert": "abc😀"}], "b": [{"insert": "ab😀"}]},
    {"op": "diff", "a": [{"insert": "😀"}], "b": [{"insert": "😁"}]},
    {"op": "diff", "a": [{"retain": 1}], "b": [{"insert": "a"}]},
    {"op": "diff", "a": [{"insert": "a"}], "b": [{"delete": 1}]},
    {
        "op": "diff",
        "a": [{"insert": "hello world"}],
        "b": [{"insert": "hello wonderful world"}],
        "cursor": {"oldRange": {"index": 8, "length": 0}, "newRange": {"index": 18, "length": 0}},
    },
    {
        "op": "diff",
        "a": [{"insert": "abcdef"}],
        "b": [{"insert": "abXef"}],
        "cursor": {"oldRange": {"index": 2, "length": 2}, "newRange": {"index": 3, "length": 0}},
    },
    # invert
    {
        "op": "invert",
        "a": [{"retain": 1}, {"delete": 2}, {"insert": "z"}],
        "b": [{"insert": "abcd", "attributes": {"b": 1}}],
    },
    {
        "op": "invert",
        "a": [{"retain": 2, "attributes": {"bold": True, "color": None}}],
        "b": [{"insert": "ab", "attributes": {"color": "red"}}],
    },
    {"op": "invert", "a": [{"retain": {"delta": [{"delete": 1}]}}], "b": [E]},
    {"op": "invert", "a": [{"retain": {"delta": [{"delete": 1}]}}], "b": [{"insert": "x"}]},
    # the rest
    {"op": "slice", "a": [{"insert": "😀abc"}, {"insert": {"image": "a"}}], "start": 1, "end": 4},
    {"op": "slice", "a": [{"insert": "abc"}], "start": 2},
    {
        "op": "concat",
        "a": [{"insert": "ab", "attributes": {"b": True}}],
        "b": [{"insert": "c", "attributes": {"b": True}}, {"insert": "d"}],
    },
    {"op": "length", "a": [{"insert": "a😀"}, {"retain": 3}, {"delete": 2}, {"insert": {"x": 1}}]},
    {"op": "chop", "a": [{"insert": "a"}, {"retain": 3}]},
    {"op": "chop", "a": [{"insert": "a"}, {"retain": 3, "attributes": {}}]},
    {
        "op": "eachLine",
        "a": [
            {"insert": "a\nb", "attributes": {"x": 1}},
            {"insert": "\n", "attributes": {"h": 1}},
            {"insert": {"img": 1}},
            {"insert": "c"},
        ],
    },
    {"op": "eachLine", "a": [{"insert": "a\nb\nc\n"}], "stop": 1},
    {"op": "eachLine", "a": [{"insert": "a\n"}, {"retain": 1}, {"insert": "b\n"}]},
    {"op": "eachLine", "a": [{"insert": "a😀b😀"}], "newline": "😀"},
    {
        "op": "build",
        "calls": [["insert", "a"], ["delete", 1], ["insert", "b"], ["delete", 2], ["insert", "c", {"x": 1}]],
    },
    {
        "op": "build",
        "calls": [["retain", 2, {"bold": None}], ["retain", 1, {"bold": None}], ["insert", ""], ["delete", 0]],
    },
    {"op": "build", "calls": [["insert", "\ud83d"], ["insert", "\ude00"]]},
    {"op": "attr", "fn": "compose", "args": [{"a": 1, "b": 2}, {"b": None, "c": 3}, False]},
    {"op": "attr", "fn": "compose", "args": [{"a": 1}, {"b": None}, True]},
    {"op": "attr", "fn": "compose", "args": [{"a": 1}, None, True]},
    {"op": "attr", "fn": "diff", "args": [{"a": 1, "b": {"x": 1}}, {"b": {"x": 1}, "c": 2}]},
    {"op": "attr", "fn": "invert", "args": [{"a": 1, "b": None}, {"b": 2, "c": 3}]},
    {"op": "attr", "fn": "transform", "args": [{"a": 1}, {"a": 2, "b": 3}, True]},
    {"op": "attr", "fn": "transform", "args": ["__undefined__", {"a": 2}, True]},
    {"op": "attr", "fn": "compose", "args": [{"10": 1, "b": 2}, {"2": 3}, False]},
    {"op": "fastDiff", "a": "The cat sat.", "b": "The bat sat on it.", "cleanup": True},
    {"op": "fastDiff", "a": "abc😀", "b": "ab😁", "cleanup": False},
    {"op": "fastDiff", "a": "\ud83d\ude00", "b": "\ud83d \ude00", "cleanup": True},
]


def check(calls: list[dict]) -> None:
    js = run_js(calls)
    py = run_py(calls)
    assert len(js) == len(py)
    bad = [(c, p, j) for c, p, j in zip(calls, py, js, strict=True) if not same(p, j)]
    if bad:
        call, p, j = bad[0]
        pytest.fail(
            f"{len(bad)} of {len(calls)} calls differ from quill-delta; first:\ncall {call}\npy   {p}\njs   {j}"
        )


def test_handpicked_match_quill_delta() -> None:
    check(HANDPICKED)


@pytest.mark.parametrize("seed", seeds())
def test_random_calls_match_quill_delta(seed: int) -> None:
    check(Gen(seed).calls(CALLS))
