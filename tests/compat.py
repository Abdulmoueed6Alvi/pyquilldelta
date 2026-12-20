"""Random calls for quill-delta, run in Python and in JavaScript (tests/js/compat.mjs)."""

from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
from pathlib import Path
from typing import Any

from pyquilldelta import Delta, DeltaError, attribute_map
from pyquilldelta._fast_diff import diff as fast_diff
from pyquilldelta._js import UNDEFINED, js_dumps

JS_DIR = Path(__file__).parent / "js"


class DeltaEmbed:
    """The same handler as compat.mjs: embed data is a list of ops."""

    def compose(self, a: Any, b: Any, keep_null: bool) -> Any:
        return Delta(a).compose(Delta(b)).ops

    def invert(self, a: Any, b: Any) -> Any:
        return Delta(a).invert(Delta(b)).ops

    def transform(self, a: Any, b: Any, priority: bool) -> Any:
        return Delta(a).transform(Delta(b), priority).ops


Delta.register_embed("delta", DeltaEmbed())


def node_path() -> str | None:
    node = shutil.which("node")
    if node and (JS_DIR / "node_modules" / "quill-delta").is_dir():
        return node
    if os.environ.get("QUILLDELTA_REQUIRE_JS") == "1":
        raise RuntimeError("node and tests/js/node_modules are needed: cd tests/js && npm ci")
    return None


def run_js(calls: list[dict[str, Any]]) -> list[str]:
    node = node_path()
    assert node
    data = "\n".join(js_dumps(c) for c in calls) + "\n"
    proc = subprocess.run(
        [node, str(JS_DIR / "compat.mjs")], input=data.encode(), capture_output=True, check=True, timeout=600
    )
    return proc.stdout.decode().splitlines()


def _build(calls: list[list[Any]]) -> Delta:
    delta = Delta()
    for method, *args in calls:
        getattr(delta, method)(*args)
    return delta


_ATTR = {
    "compose": attribute_map.compose_js,
    "diff": attribute_map.diff_js,
    "invert": attribute_map.invert_js,
    "transform": attribute_map.transform_js,
}


def run_py_one(call: dict[str, Any]) -> Any:
    op = call["op"]
    a = call.get("a")
    b = call.get("b")
    if op == "build":
        return _build(call["calls"])
    if op == "compose":
        return Delta(a).compose(Delta(b))
    if op == "transform":
        return Delta(a).transform(Delta(b), call["priority"])
    if op == "transformPosition":
        return Delta(a).transform_position(call["index"], call["priority"])
    if op == "diff":
        return Delta(a).diff(Delta(b), call.get("cursor"))
    if op == "invert":
        return Delta(a).invert(Delta(b))
    if op == "slice":
        return Delta(a).slice(call["start"], call["end"] if "end" in call else float("inf"))
    if op == "concat":
        return Delta(a).concat(Delta(b))
    if op == "length":
        return {"length": Delta(a).length(), "changeLength": Delta(a).change_length()}
    if op == "chop":
        return Delta(a).chop()
    if op == "eachLine":
        lines: list[Any] = []
        stop = call.get("stop")

        def predicate(line: Delta, attributes: Any, i: int) -> Any:
            lines.append([line, attributes, i])
            if stop is not None and i >= stop:
                return False
            return None

        Delta(a).each_line(predicate, call.get("newline", "\n"))
        return lines
    if op == "attr":
        args = [UNDEFINED if x == "__undefined__" else x for x in call["args"]]
        result = _ATTR[call["fn"]](*args)
        return {"r": "undefined" if result is None or result is UNDEFINED else result}
    if op == "fastDiff":
        return [list(t) for t in fast_diff(call["a"], call["b"], call.get("cursor"), call.get("cleanup", False))]
    if op == "roundtrip":
        doc = Delta(a)
        change = Delta(b)
        after = doc.compose(change)
        inverted = change.invert(doc)
        return {"after": after, "inverted": inverted, "back": after.compose(inverted), "diff": doc.diff(after)}
    raise ValueError("unknown op " + op)


def run_py(calls: list[dict[str, Any]]) -> list[str]:
    out = []
    for call in calls:
        fresh = json.loads(js_dumps(call))
        try:
            out.append(js_dumps({"ok": run_py_one(fresh)}))
        except DeltaError as e:
            if "maximum recursion depth" in str(e):
                out.append(js_dumps({"error": "RangeError", "message": "Maximum call stack size exceeded"}))
            else:
                out.append(js_dumps({"error": "Error", "message": str(e)}))
        except RecursionError:
            out.append(js_dumps({"error": "RangeError", "message": "Maximum call stack size exceeded"}))
        except TypeError as e:
            out.append(js_dumps({"error": "TypeError", "message": str(e)}))
    return out


def same(py: str, js: str) -> bool:
    if py == js:
        return True
    # TypeError messages are V8's own wording; only the kind has to match.
    p, j = json.loads(py), json.loads(js)
    return p.get("error") == "TypeError" and j.get("error") == "TypeError"


# --- random documents and changes ----------------------------------------------

WORDS = [
    "a",
    "b",
    "ab",
    "the",
    "cat",
    " ",
    "  ",
    "\n",
    "\n\n",
    "é",
    "😀",
    "x😀y",
    "中文",
    "hello world",
    "\t",
    ".",
    "Ab",
]
ATTR_KEYS = ["bold", "italic", "color", "link", "header", "align", "list"]


class Gen:
    def __init__(self, seed: int) -> None:
        self.r = random.Random(seed)

    def text(self, max_words: int = 6) -> str:
        return "".join(self.r.choice(WORDS) for _ in range(self.r.randint(1, max_words)))

    def value(self, allow_null: bool) -> Any:
        x = self.r.random()
        if allow_null and x < 0.2:
            return None
        if x < 0.45:
            return True
        if x < 0.65:
            return self.r.choice(["red", "blue", "https://a.example", ""])
        if x < 0.8:
            return self.r.choice([1, 2, 3, 0])
        if x < 0.9:
            return False
        return {"v": self.r.choice([1, 2])}

    def attrs(self, allow_null: bool = False, p: float = 0.4) -> dict[str, Any] | None:
        if self.r.random() > p:
            return None
        keys = self.r.sample(ATTR_KEYS, self.r.randint(1, 3))
        return {k: self.value(allow_null) for k in keys}

    def embed(self, depth: int = 0) -> dict[str, Any]:
        if depth < 1 and self.r.random() < 0.4:
            return {"delta": self.document(depth + 1, max_ops=3).ops}
        return {"image": self.r.choice(["a.png", "b.png"])}

    def document(self, depth: int = 0, max_ops: int = 6) -> Delta:
        d = Delta()
        for _ in range(self.r.randint(0, max_ops)):
            if self.r.random() < 0.12:
                d.insert(self.embed(depth), self.attrs())
            else:
                d.insert(self.text(), self.attrs())
        if self.r.random() < 0.8:
            d.insert("\n", self.attrs())
        return d

    def change(self, doc: Delta, depth: int = 0) -> Delta:
        """A change that fits doc (mostly), built from the doc's own ops."""
        r = self.r
        ops: list[dict[str, Any]] = []
        for op in doc.ops:
            length = Delta([op]).length()
            pos = 0
            while pos < length:
                n = r.randint(1, max(1, int(length - pos)))
                kind = r.random()
                if kind < 0.18:
                    ops.append(self._insert_op())
                    continue
                if kind < 0.45:
                    ops.append({"delete": n})
                elif kind < 0.65 and isinstance(op.get("insert"), dict) and "delta" in op["insert"] and depth < 1:
                    inner = Delta(op["insert"]["delta"])
                    retain: dict[str, Any] = {"retain": {"delta": self.change(inner, depth + 1).ops}}
                    a = self.attrs(True)
                    if a:
                        retain["attributes"] = a
                    ops.append(retain)
                    n = 1
                elif 0.65 <= kind < 0.655:
                    # sometimes wrong on purpose: an embed retain on text
                    ops.append({"retain": {"delta": [{"insert": "z"}]}})
                    n = 1
                else:
                    retain = {"retain": n}
                    a = self.attrs(True)
                    if a:
                        retain["attributes"] = a
                    ops.append(retain)
                pos += n
        if r.random() < 0.3:
            ops.append(self._insert_op())
        if r.random() < 0.1:
            ops.append({"retain": r.randint(1, 5)})
        d = Delta()
        for op in ops:
            d.push(op)
        return d

    @staticmethod
    def apply(doc: Delta, change: Delta) -> Delta:
        try:
            return doc.compose(change)
        except DeltaError:
            return doc

    def _insert_op(self) -> dict[str, Any]:
        op: dict[str, Any] = {"insert": self.embed() if self.r.random() < 0.1 else self.text(3)}
        a = self.attrs()
        if a:
            op["attributes"] = a
        return op

    def cursor(self, a: str, b: str) -> Any:
        r = self.r.random()
        n = len(a.encode("utf-16-le")) // 2
        if r < 0.5:
            return None
        if r < 0.75:
            return self.r.randint(-1, n + 1)
        old_len = self.r.choice([0, 0, 1, 2])
        return {
            "oldRange": {"index": self.r.randint(0, n), "length": old_len},
            "newRange": {"index": self.r.randint(0, n + 2), "length": self.r.choice([0, 0, 1])},
        }

    def calls(self, count: int) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        r = self.r
        for _ in range(count):
            # Now and then a longer document, so the text diff takes its slower paths.
            doc = self.document(max_ops=30) if r.random() < 0.15 else self.document()
            x = r.random()
            if x < 0.2:
                out.append({"op": "compose", "a": doc.ops, "b": self.change(doc).ops})
                c1 = self.change(doc)
                out.append({"op": "compose", "a": c1.ops, "b": self.change(self.apply(doc, c1)).ops})
            elif x < 0.38:
                a, b = self.change(doc), self.change(doc)
                out.append({"op": "transform", "a": a.ops, "b": b.ops, "priority": r.random() < 0.5})
                out.append(
                    {
                        "op": "transformPosition",
                        "a": a.ops,
                        "index": r.randint(0, int(doc.length()) + 2),
                        "priority": r.random() < 0.5,
                    }
                )
            elif x < 0.56:
                other = self.document() if r.random() < 0.3 else self.apply(doc, self.change(doc))
                if any(not isinstance(op.get("insert"), (str, dict)) for op in other.ops):
                    other = self.document()
                ta = "".join(op["insert"] if isinstance(op["insert"], str) else "\0" for op in doc.ops)
                tb = "".join(op["insert"] if isinstance(op["insert"], str) else "\0" for op in other.ops)
                call: dict[str, Any] = {"op": "diff", "a": doc.ops, "b": other.ops}
                cursor = self.cursor(ta, tb)
                if cursor is not None:
                    call["cursor"] = cursor
                out.append(call)
            elif x < 0.7:
                out.append({"op": "roundtrip", "a": doc.ops, "b": self.change(doc).ops})
                out.append({"op": "invert", "a": self.change(doc).ops, "b": doc.ops})
            elif x < 0.76:
                n = int(doc.length())
                call = {"op": "slice", "a": doc.ops, "start": r.randint(0, n + 1)}
                if r.random() < 0.7:
                    call["end"] = r.randint(0, n + 2)
                out.append(call)
                out.append({"op": "concat", "a": self.change(doc).ops, "b": self.change(doc).ops})
            elif x < 0.82:
                call = {"op": "eachLine", "a": doc.ops}
                if r.random() < 0.3:
                    call["stop"] = r.randint(0, 3)
                if r.random() < 0.2:
                    call["newline"] = r.choice(["a", " ", "\n\n", "😀"])
                out.append(call)
                out.append({"op": "length", "a": self.change(doc).ops})
                out.append({"op": "chop", "a": self.change(doc).ops})
            elif x < 0.88:
                calls: list[list[Any]] = []
                for _ in range(r.randint(1, 8)):
                    m = r.random()
                    if m < 0.4:
                        a = self.attrs(True)
                        calls.append(["insert", self.text(2)] + ([a] if a else []))
                    elif m < 0.5:
                        calls.append(["insert", self.embed()])
                    elif m < 0.75:
                        a = self.attrs(True)
                        calls.append(["retain", r.randint(-1, 4)] + ([a] if a else []))
                    elif m < 0.8:
                        calls.append(["retain", {"delta": [{"insert": "q"}]}])
                    else:
                        calls.append(["delete", r.randint(-1, 4)])
                out.append({"op": "build", "calls": calls})
            elif x < 0.94:
                fn = r.choice(["compose", "diff", "invert", "transform"])
                args: list[Any] = [self._attr_arg(), self._attr_arg()]
                if fn == "invert":
                    # (JavaScript would read String.prototype methods such as "link" off a string)
                    args = [a if a != "str" else {} for a in args]
                if fn in ("compose", "transform"):
                    args.append(r.random() < 0.5)
                out.append({"op": "attr", "fn": fn, "args": args})
            else:
                size = 40 if r.random() < 0.3 else 8
                ta, tb = self.text(size), self.text(size)
                if r.random() < 0.5:
                    for _ in range(r.randint(1, 4)):
                        i, j = sorted((r.randint(0, len(tb)), r.randint(0, len(tb))))
                        tb = tb[:i] + self.text(2) + tb[j:]
                    tb = ta[: len(ta) // 3] + tb + ta[len(ta) // 3 :] if r.random() < 0.3 else tb
                call = {"op": "fastDiff", "a": ta, "b": tb, "cleanup": r.random() < 0.6}
                cursor = self.cursor(ta, tb)
                if cursor is not None:
                    call["cursor"] = cursor
                out.append(call)
        return out

    def _attr_arg(self) -> Any:
        x = self.r.random()
        if x < 0.08:
            return None
        if x < 0.15:
            return "__undefined__"
        if x < 0.2:
            return "str"
        a = self.attrs(True, p=1.0)
        return a if a is not None else {}
