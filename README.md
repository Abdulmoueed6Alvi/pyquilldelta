# pyquilldelta

[![CI](https://github.com/Abdulmoueed6Alvi/pyquilldelta/actions/workflows/ci.yml/badge.svg)](https://github.com/Abdulmoueed6Alvi/pyquilldelta/actions/workflows/ci.yml)

[Quill](https://quilljs.com)'s Delta format for Python. Compose, transform, diff and invert the rich text
changes that Quill editors send, with the same results as
[quill-delta](https://github.com/slab/delta) 5.1.0, the library Quill 2 uses in the browser.

Typical use: a Django, FastAPI or Flask backend for a Quill editor that has to apply changes to the stored
document, merge changes from several people typing at once, keep an undo history or find what changed
between two versions.

```python
from pyquilldelta import Delta

doc = Delta().insert("Gandalf", {"bold": True}).insert(" the ").insert("Grey", {"color": "#ccc"})
change = Delta().retain(12).delete(4).insert("White", {"color": "#fff"})

doc = doc.compose(change)
# [{"insert": "Gandalf", "attributes": {"bold": True}}, {"insert": " the "},
#  {"insert": "White", "attributes": {"color": "#fff"}}]
```

- Behaves like **quill-delta 5.1.0**, including its text diff (a port of fast-diff 1.3.0). The test suite
  runs every case through quill-delta itself in Node and through this library, and the JSON results must
  be the same byte for byte. Before the first release, about 80,000 random calls matched.
- Lengths and positions count UTF-16 code units, as JavaScript does, so an index from the browser
  (a cursor, a selection, a `retain`) means the same here. `"😀"` has length 2.
- Ops are plain dicts and lists: `Delta(json.loads(body))` reads what Quill sends, and
  `delta.to_json()` writes what `JSON.stringify(delta)` writes.
- No dependencies. Python 3.10+, fully typed.

The older Python ports (`quill-delta` on PyPI, last released in 2020, and `quilldelta`, 2018) follow
quill-delta 3 and 4. This one follows 5.1, with embed handlers and UTF-16 lengths.

## Install

```sh
pip install pyquilldelta
```

## Working with changes from Quill

In the browser, Quill gives you each change as a Delta:

```js
quill.on("text-change", (delta) => {
  fetch("/doc/1/changes", { method: "POST", body: JSON.stringify({ version, delta }) });
});
```

On the server, apply it to the stored document:

```python
import json
from pyquilldelta import Delta

stored = Delta.from_json(row.content)          # {"ops": [...]}
change = Delta(json.loads(body)["delta"])
stored = stored.compose(change)
row.content = stored.to_json()
```

### Several people typing at once

Two changes made against the same version are merged with `transform`. The change that reached the
server first keeps `priority=True`:

```python
doc = Delta().insert("Hello world\n")
first = Delta().retain(5).insert(" there")               # reached the server first
second = Delta().retain(11).insert("!", {"bold": True})  # made against the same version

second_after = first.transform(second, True)             # [{"retain": 17}, {"insert": "!", ...}]
doc = doc.compose(first).compose(second_after)           # "Hello there world!\n"

first.transform_position(11)                             # 17: where a cursor at 11 moves to
```

[examples/collab_server.py](examples/collab_server.py) is a small server and two editors that type at
the same time and end up with the same document.

### Diff, undo and lines

```python
old = Delta().insert("Hello world\n")
new = Delta().insert("Hello ").insert("brave", {"bold": True}).insert(" new world\n")

change = old.diff(new)        # [{"retain": 6}, {"insert": "brave", ...}, {"insert": " new "}]
undo = change.invert(old)     # old.compose(change).compose(undo) == old

new.each_line(lambda line, attributes, index: print(index, line.ops, attributes))
```

`each_line` gives each line's own attributes (Quill keeps block formats such as headers and lists on the
newline), which helps when you turn a document into HTML, Markdown or plain text.

### Embeds

Images, videos and other embeds are dicts: `Delta().insert({"image": "https://..."})`. To change an
embed's data with `retain` (as Quill does for tables), register a handler for its type:

```python
class TableHandler:
    def compose(self, a, b, keep_null):
        return Delta(a).compose(Delta(b)).ops

    def invert(self, a, b):
        return Delta(a).invert(Delta(b)).ops

    def transform(self, a, b, priority):
        return Delta(a).transform(Delta(b), priority).ops

Delta.register_embed("table", TableHandler())
```

## API

Everything quill-delta has, with Python names:

| quill-delta | pyquilldelta |
| --- | --- |
| `new Delta(ops)` | `Delta(ops)` (a list of ops, `{"ops": [...]}` or a Delta) |
| `insert`, `delete`, `retain`, `push`, `chop` | the same |
| `compose`, `transform`, `transformPosition`, `diff`, `invert` | `compose`, `transform`, `transform_position`, `diff`, `invert` |
| `slice`, `concat`, `eachLine`, `length`, `changeLength` | `slice`, `concat`, `each_line`, `length`, `change_length` |
| `filter`, `forEach`, `map`, `partition`, `reduce` | `filter`, `for_each`, `map`, `partition`, `reduce` (callbacks get the op, and `reduce` the accumulator first) |
| `Delta.registerEmbed`, `unregisterEmbed`, `getHandler` | `register_embed`, `unregister_embed`, `get_handler` |
| `AttributeMap.compose/diff/invert/transform` | `pyquilldelta.attribute_map.compose/diff/invert/transform` |
| `Op.length`, `OpIterator` | `op_length`, `OpIterator` (`has_next`, `next`, `peek`, `peek_length`, `peek_type`, `rest`) |

Python extras: `Delta.from_json`, `to_json`, `to_dict`, iteration over ops, and `==` (deep equality, as
lodash's `isEqual`).

Where quill-delta throws an `Error` (a non-document in `diff`, an embed type with no handler, and so on),
pyquilldelta raises `DeltaError` (a `ValueError`) with the same message. As in JavaScript, mixing up
`1` and `True` makes two values different.

One thing to know from quill-delta itself: its text diff never finishes on some documents where a change
put text between the two halves of an emoji (in JavaScript it ends with a `RangeError`). Here `diff`
raises `DeltaError` in the same cases. Quill itself never splits an emoji, so this only happens with
hand-made deltas.

## How it is tested against quill-delta

`tests/test_compat.py` sends the same calls to quill-delta 5.1.0 in Node (`tests/js/compat.mjs`) and to
this library, and compares the JSON results as text: hand-picked cases, then random documents and
changes with text, emoji, attributes (with nulls), image embeds and embeds that hold their own Delta.
Every function is covered: compose, transform, transformPosition, diff with and without a cursor, invert,
slice, concat, eachLine, the builders, AttributeMap and fast-diff. Errors must match too.

```sh
pip install -e ".[dev]"
cd tests/js && npm ci && cd ../..
pytest
QUILLDELTA_SEEDS=1-100 pytest tests/test_compat.py    # more random calls (300 per seed)
```

Without Node the comparison tests are skipped and the rest still run.

## Speed

On the machine the tests ran on, for a document of about 8,000 characters: composing a small change takes
about 0.5 ms, diffing two versions about 2.4 ms, and transforming two small changes about 40 µs.

## License

MIT. The code ported from quill-delta keeps its BSD 3-Clause license (Copyright 2022, Slab, Inc.), and the
port of fast-diff keeps its Apache 2.0 license (from Google's diff-match-patch). See [NOTICE](NOTICE).
