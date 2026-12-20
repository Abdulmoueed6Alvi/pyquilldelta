"""The ``Delta`` class: a port of quill-delta 5.1.0's Delta."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Iterator
from typing import Any, Callable, ClassVar, Optional, Protocol, TypeVar, Union, runtime_checkable

from . import attribute_map as _am
from ._fast_diff import DELETE, EQUAL, INSERT, diff_units
from ._js import (
    UNDEFINED,
    clone,
    concat,
    is_equal,
    is_number,
    is_object,
    js_dumps,
    js_keys,
    js_typeof,
    to_units,
    truthy,
)
from .op import Number, Op, OpIterator, op_length

__all__ = ["Delta", "DeltaError", "EmbedHandler"]

NULL_CHARACTER = "\x00"  # stands for an embed in diff()

T = TypeVar("T")


class DeltaError(ValueError):
    """Raised where quill-delta throws an Error (non-document in diff, unknown embed and so on)."""


@runtime_checkable
class EmbedHandler(Protocol):
    """How to compose, invert and transform the data of one kind of embed.

    Register one with ``Delta.register_embed("table", handler)`` to retain
    (change) embeds of that kind, as Quill does for tables.
    """

    def compose(self, a: Any, b: Any, keep_null: bool) -> Any: ...

    def invert(self, a: Any, b: Any) -> Any: ...

    def transform(self, a: Any, b: Any, priority: bool) -> Any: ...


def _first_key(value: Any) -> Any:
    if isinstance(value, dict):
        keys = js_keys(value)
    elif isinstance(value, list):
        keys = [str(i) for i in range(len(value))]
    else:
        keys = []
    return keys[0] if keys else UNDEFINED


def _embed_value(value: Any, key: str) -> Any:
    if isinstance(value, dict):
        return value.get(key, UNDEFINED)
    if isinstance(value, list) and key.isdigit() and int(key) < len(value):
        return value[int(key)]
    return UNDEFINED


def _get_embed_type_and_data(a: Any, b: Any) -> tuple[str, Any, Any]:
    if not is_object(a):
        raise DeltaError(f"cannot retain a {js_typeof(a)}")
    if not is_object(b):
        raise DeltaError(f"cannot retain a {js_typeof(b)}")
    embed_type = _first_key(a)
    if not embed_type or embed_type != _first_key(b):
        raise DeltaError(f"embed types not matched: {embed_type} != {_first_key(b)}")
    return embed_type, _embed_value(a, embed_type), _embed_value(b, embed_type)


def _as_ops(value: Any) -> list[Op]:
    if isinstance(value, Delta):
        return value.ops
    if isinstance(value, list):
        return value
    if isinstance(value, dict) and isinstance(value.get("ops"), list):
        return value["ops"]  # type: ignore[no-any-return]
    ops = getattr(value, "ops", None)
    if isinstance(ops, list):
        return ops
    return []


def _attrs(op: Op) -> Any:
    return op.get("attributes", UNDEFINED)


DeltaLike = Union["Delta", list[Op], dict[str, Any]]


class Delta:
    """A rich text document or a change to one, as a list of ops.

    Works like quill-delta's ``Delta``: build one with :meth:`insert`,
    :meth:`retain` and :meth:`delete`, then :meth:`compose`, :meth:`transform`,
    :meth:`diff` or :meth:`invert` it. The ops are plain dicts and lists, so a
    delta goes to and from JSON unchanged, and the results are the same as
    quill-delta 5.1.0's (lengths are counted in UTF-16 code units, like
    JavaScript's).

    ``Delta(ops)`` takes a list of ops, a dict with an ``"ops"`` list (such as
    parsed JSON) or another Delta. Like quill-delta, it uses that list itself
    rather than a copy.
    """

    __slots__ = ("ops",)

    handlers: ClassVar[dict[str, EmbedHandler]] = {}

    def __init__(self, ops: Optional[DeltaLike] = None) -> None:
        if isinstance(ops, list):
            self.ops: list[Op] = ops
        elif ops is not None:
            self.ops = _as_ops(ops)
        else:
            self.ops = []

    # --- embeds -------------------------------------------------------------------

    @classmethod
    def register_embed(cls, embed_type: str, handler: EmbedHandler) -> None:
        """Register how to compose, invert and transform embeds of one type."""
        cls.handlers[embed_type] = handler

    @classmethod
    def unregister_embed(cls, embed_type: str) -> None:
        cls.handlers.pop(embed_type, None)

    @classmethod
    def get_handler(cls, embed_type: str) -> EmbedHandler:
        handler = cls.handlers.get(embed_type)
        if not handler:
            raise DeltaError(f'no handlers for embed type "{embed_type}"')
        return handler

    # --- building -----------------------------------------------------------------

    def insert(self, arg: Any, attributes: Optional[dict[str, Any]] = None) -> Delta:
        """Insert text (a str) or an embed (a dict such as ``{"image": url}``)."""
        if isinstance(arg, str) and len(arg) == 0:
            return self
        new_op: Op = {"insert": arg}
        if isinstance(attributes, dict) and len(attributes) > 0:
            new_op["attributes"] = attributes
        return self.push(new_op)

    def delete(self, length: Number) -> Delta:
        """Delete ``length`` characters."""
        if length <= 0:
            return self
        return self.push({"delete": length})

    def retain(self, length: Union[Number, dict[str, Any]], attributes: Optional[dict[str, Any]] = None) -> Delta:
        """Keep ``length`` characters, optionally changing their attributes (None removes one)."""
        if is_number(length) and length <= 0:  # type: ignore[operator]
            return self
        new_op: Op = {"retain": length}
        if isinstance(attributes, dict) and len(attributes) > 0:
            new_op["attributes"] = attributes
        return self.push(new_op)

    def push(self, new_op: Op) -> Delta:
        """Add an op at the end, merging it with the last op where possible."""
        index = len(self.ops)
        last_op: Any = self.ops[index - 1] if index > 0 else None
        new_op = clone(new_op)
        if isinstance(last_op, dict):
            if is_number(new_op.get("delete")) and is_number(last_op.get("delete")):
                self.ops[index - 1] = {"delete": last_op["delete"] + new_op["delete"]}
                return self
            # It does not matter whether we insert before or after deleting at
            # the same index, so always insert first.
            if is_number(last_op.get("delete")) and new_op.get("insert") is not None:
                index -= 1
                last_op = self.ops[index - 1] if index > 0 else None
                if not isinstance(last_op, dict):
                    self.ops.insert(0, new_op)
                    return self
            if is_equal(_attrs(new_op), _attrs(last_op)):
                new_insert = new_op.get("insert")
                last_insert = last_op.get("insert")
                if isinstance(new_insert, str) and isinstance(last_insert, str):
                    merged: Op = {"insert": concat(last_insert, new_insert)}
                    if "attributes" in new_op and _am._is_obj(new_op["attributes"]):
                        merged["attributes"] = new_op["attributes"]
                    self.ops[index - 1] = merged
                    return self
                new_retain = new_op.get("retain")
                last_retain = last_op.get("retain")
                if is_number(new_retain) and is_number(last_retain):
                    merged = {"retain": last_retain + new_retain}
                    if "attributes" in new_op and _am._is_obj(new_op["attributes"]):
                        merged["attributes"] = new_op["attributes"]
                    self.ops[index - 1] = merged
                    return self
        if index == len(self.ops):
            self.ops.append(new_op)
        else:
            self.ops.insert(index, new_op)
        return self

    def chop(self) -> Delta:
        """Remove a plain retain at the end (it changes nothing)."""
        if self.ops:
            last_op = self.ops[-1]
            if is_number(last_op.get("retain")) and not truthy(_attrs(last_op)):
                self.ops.pop()
        return self

    # --- list helpers -------------------------------------------------------------

    def filter(self, predicate: Callable[[Op], Any]) -> list[Op]:
        return [op for op in self.ops if predicate(op)]

    def for_each(self, predicate: Callable[[Op], Any]) -> None:
        for op in self.ops:
            predicate(op)

    def map(self, predicate: Callable[[Op], T]) -> list[T]:
        return [predicate(op) for op in self.ops]

    def partition(self, predicate: Callable[[Op], Any]) -> tuple[list[Op], list[Op]]:
        passed: list[Op] = []
        failed: list[Op] = []
        for op in self.ops:
            (passed if predicate(op) else failed).append(op)
        return passed, failed

    def reduce(self, predicate: Callable[[T, Op], T], initial_value: T) -> T:
        value = initial_value
        for op in self.ops:
            value = predicate(value, op)
        return value

    def change_length(self) -> Number:
        """How much the document's length changes: inserted minus deleted."""
        length: Number = 0
        for elem in self.ops:
            if truthy(elem.get("insert")):
                length += op_length(elem)
            elif truthy(elem.get("delete")):
                length -= elem["delete"]
        return length

    def length(self) -> Number:
        """The total length of all ops."""
        length: Number = 0
        for elem in self.ops:
            length += op_length(elem)
        return length

    def slice(self, start: Number = 0, end: Number = math.inf) -> Delta:
        """The ops between two positions."""
        ops: list[Op] = []
        it = OpIterator(self.ops)
        index: Number = 0
        while index < end and it.has_next():
            if index < start:
                next_op = it.next(start - index)
            else:
                next_op = it.next(end - index)
                ops.append(next_op)
            index += op_length(next_op)
        return Delta(ops)

    # --- operations -----------------------------------------------------------------

    def compose(self, other: DeltaLike) -> Delta:
        """This change followed by ``other``, as one change."""
        other_ops = _as_ops(other)
        this_iter = OpIterator(self.ops)
        other_iter = OpIterator(other_ops)
        ops: list[Op] = []
        first_other = other_iter.peek()
        if first_other is not None and is_number(first_other.get("retain")) and first_other.get("attributes") is None:
            first_left = first_other["retain"]
            while this_iter.peek_type() == "insert" and this_iter.peek_length() <= first_left:
                first_left -= this_iter.peek_length()
                ops.append(this_iter.next())
            if first_other["retain"] - first_left > 0:
                other_iter.next(first_other["retain"] - first_left)
        delta = Delta(ops)
        while this_iter.has_next() or other_iter.has_next():
            if other_iter.peek_type() == "insert":
                delta.push(other_iter.next())
            elif this_iter.peek_type() == "delete":
                delta.push(this_iter.next())
            else:
                length = min(this_iter.peek_length(), other_iter.peek_length())
                this_op = this_iter.next(length)
                other_op = other_iter.next(length)
                other_retain = other_op.get("retain", UNDEFINED)
                if truthy(other_retain):
                    new_op: Op = {}
                    this_retain = this_op.get("retain", UNDEFINED)
                    if is_number(this_retain):
                        new_op["retain"] = length if is_number(other_retain) else other_retain
                    elif is_number(other_retain):
                        if this_retain is None or this_retain is UNDEFINED:
                            new_op["insert"] = this_op.get("insert", UNDEFINED)
                        else:
                            new_op["retain"] = this_retain
                    else:
                        action = "insert" if this_retain is None or this_retain is UNDEFINED else "retain"
                        embed_type, this_data, other_data = _get_embed_type_and_data(
                            this_op.get(action, UNDEFINED), other_retain
                        )
                        handler = Delta.get_handler(embed_type)
                        new_op[action] = {embed_type: handler.compose(this_data, other_data, action == "retain")}
                    # Keep null when composing with a retain, drop it for inserts.
                    attributes = _am.compose_js(_attrs(this_op), _attrs(other_op), is_number(this_retain))
                    if attributes:
                        new_op["attributes"] = attributes
                    delta.push(new_op)
                    # Shortcut when the rest of other is just retain.
                    if not other_iter.has_next() and is_equal(delta.ops[-1], new_op):
                        rest = Delta(this_iter.rest())
                        return delta.concat(rest).chop()
                # Other op should be a delete; we could be an insert or a retain.
                # An insert followed by a delete cancels out.
                elif is_number(other_op.get("delete")) and (
                    is_number(this_op.get("retain")) or is_object(this_op.get("retain"))
                ):
                    delta.push(other_op)
        return delta.chop()

    def concat(self, other: DeltaLike) -> Delta:
        """This delta's ops followed by ``other``'s."""
        other_ops = _as_ops(other)
        delta = Delta(self.ops[:])
        if other_ops:
            delta.push(other_ops[0])
            delta.ops = delta.ops + other_ops[1:]
        return delta

    def diff(self, other: DeltaLike, cursor: Any = None) -> Delta:
        """The change that turns this document into ``other`` (both must be inserts only).

        ``cursor`` is an optional hint for the diff, as in quill-delta: the
        cursor index in this document, or ``{"oldRange": {"index", "length"},
        "newRange": {"index", "length"}}`` for the selection before and after.
        """
        other_ops = _as_ops(other)
        if self.ops is other_ops:
            return Delta()

        def text(ops: list[Op], prep: str) -> str:
            parts = []
            for op in ops:
                insert = op.get("insert")
                if insert is None:
                    raise DeltaError("diff() called " + prep + " non-document")
                parts.append(to_units(insert) if isinstance(insert, str) else NULL_CHARACTER)
            return "".join(parts)

        strings = [text(self.ops, "with"), text(other_ops, "on")]
        ret_delta = Delta()
        try:
            diff_result = diff_units(strings[0], strings[1], cursor, True)
        except RecursionError:
            # fast-diff recurses without end on some texts that split a
            # surrogate pair (half an emoji); quill-delta throws a RangeError.
            raise DeltaError("diff() failed: maximum recursion depth exceeded") from None
        this_iter = OpIterator(self.ops)
        other_iter = OpIterator(other_ops)
        for component in diff_result:
            length = len(component[1])
            while length > 0:
                op_len: Number = 0
                kind = component[0]
                if kind == INSERT:
                    op_len = min(other_iter.peek_length(), length)
                    ret_delta.push(other_iter.next(op_len))
                elif kind == DELETE:
                    op_len = min(length, this_iter.peek_length())
                    this_iter.next(op_len)
                    ret_delta.delete(op_len)
                elif kind == EQUAL:
                    op_len = min(this_iter.peek_length(), other_iter.peek_length(), length)
                    this_op = this_iter.next(op_len)
                    other_op = other_iter.next(op_len)
                    if is_equal(this_op.get("insert", UNDEFINED), other_op.get("insert", UNDEFINED)):
                        ret_delta.retain(op_len, _am.diff_js(_attrs(this_op), _attrs(other_op)))
                    else:
                        ret_delta.push(other_op).delete(op_len)
                length -= op_len  # type: ignore[assignment]
        return ret_delta.chop()

    def each_line(
        self,
        predicate: Callable[[Delta, dict[str, Any], int], Any],
        newline: str = "\n",
    ) -> None:
        """Call ``predicate(line, attributes, index)`` for each line of a document.

        ``attributes`` are the line's own (block) attributes, from its newline.
        Return False from the predicate to stop.
        """
        it = OpIterator(self.ops)
        line = Delta()
        i = 0
        unit_newline = to_units(newline)
        while it.has_next():
            if it.peek_type() != "insert":
                return
            this_op = it.peek()
            assert this_op is not None
            start = op_length(this_op) - it.peek_length()
            insert = this_op.get("insert")
            index = to_units(insert).find(unit_newline, int(start)) - start if isinstance(insert, str) else -1
            if index < 0:
                line.push(it.next())
            elif index > 0:
                line.push(it.next(index))
            else:
                attributes: Any = it.next(1).get("attributes")
                if predicate(line, attributes if truthy(attributes) else {}, i) is False:
                    return
                i += 1
                line = Delta()
        if line.length() > 0:
            predicate(line, {}, i)

    def invert(self, base: DeltaLike) -> Delta:
        """The change that undoes this one, given the document it was applied to."""
        base_delta = base if isinstance(base, Delta) else Delta(base)
        inverted = Delta()
        base_index: Number = 0
        for op in self.ops:
            retain = op.get("retain", UNDEFINED)
            if truthy(op.get("insert")):
                inverted.delete(op_length(op))
            elif is_number(retain) and op.get("attributes") is None:
                inverted.retain(retain)
                base_index += retain
            elif truthy(op.get("delete")) or is_number(retain):
                length = op["delete"] if truthy(op.get("delete")) else retain
                for base_op in base_delta.slice(base_index, base_index + length).ops:
                    if truthy(op.get("delete")):
                        inverted.push(base_op)
                    elif truthy(retain) and truthy(op.get("attributes")):
                        inverted.retain(op_length(base_op), _am.invert_js(_attrs(op), _attrs(base_op)))
                base_index += length
            elif is_object(retain):
                sliced = base_delta.slice(base_index, base_index + 1)
                base_op = OpIterator(sliced.ops).next()
                embed_type, op_data, base_op_data = _get_embed_type_and_data(retain, base_op.get("insert", UNDEFINED))
                handler = Delta.get_handler(embed_type)
                inverted.retain(
                    {embed_type: handler.invert(op_data, base_op_data)},
                    _am.invert_js(_attrs(op), _attrs(base_op)),
                )
                base_index += 1
        return inverted.chop()

    def transform(self, other: Any, priority: bool = False) -> Any:
        """Change ``other`` (a Delta, or a position) to apply after this delta.

        Both deltas were made against the same document. With ``priority``,
        this delta is taken to have happened first, so its inserts come
        first and its attributes win.
        """
        priority = bool(priority)
        if is_number(other):
            return self.transform_position(other, priority)
        this_iter = OpIterator(self.ops)
        other_iter = OpIterator(_as_ops(other))
        delta = Delta()
        while this_iter.has_next() or other_iter.has_next():
            if this_iter.peek_type() == "insert" and (priority or other_iter.peek_type() != "insert"):
                delta.retain(op_length(this_iter.next()))
            elif other_iter.peek_type() == "insert":
                delta.push(other_iter.next())
            else:
                length = min(this_iter.peek_length(), other_iter.peek_length())
                this_op = this_iter.next(length)
                other_op = other_iter.next(length)
                if truthy(this_op.get("delete")):
                    # Our delete makes their delete redundant or removes their retain.
                    continue
                if truthy(other_op.get("delete")):
                    delta.push(other_op)
                else:
                    this_data = this_op.get("retain", UNDEFINED)
                    other_data = other_op.get("retain", UNDEFINED)
                    transformed: Any = other_data if is_object(other_data) else length
                    if is_object(this_data) and is_object(other_data):
                        embed_type = _first_key(this_data)
                        if embed_type == _first_key(other_data):
                            handler = Delta.get_handler(embed_type)
                            transformed = {
                                embed_type: handler.transform(
                                    _embed_value(this_data, embed_type),
                                    _embed_value(other_data, embed_type),
                                    priority,
                                )
                            }
                    # We retain either their retain or insert.
                    attributes = _am.transform_js(_attrs(this_op), _attrs(other_op), priority)
                    delta.retain(transformed, attributes if isinstance(attributes, dict) else None)
        return delta.chop()

    def transform_position(self, index: Number, priority: bool = False) -> Number:
        """Where position ``index`` ends up after this change."""
        priority = bool(priority)
        it = OpIterator(self.ops)
        offset: Number = 0
        while it.has_next() and offset <= index:
            length = it.peek_length()
            next_type = it.peek_type()
            it.next()
            if next_type == "delete":
                index -= min(length, index - offset)
                continue
            if next_type == "insert" and (offset < index or not priority):
                index += length
            offset += length
        return index

    # --- Python conveniences ------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """``{"ops": [...]}``, what ``JSON.stringify(delta)`` writes."""
        return {"ops": self.ops}

    def to_json(self) -> str:
        """JSON text, exactly as ``JSON.stringify(delta)`` writes it in JavaScript."""
        return js_dumps(self.to_dict())

    @classmethod
    def from_json(cls, text: Union[str, bytes]) -> Delta:
        """A Delta from JSON text: ``{"ops": [...]}`` or a bare list of ops."""
        return cls(json.loads(text))

    def __iter__(self) -> Iterator[Op]:
        return iter(self.ops)

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Delta):
            return is_equal(self.ops, other.ops)
        return NotImplemented

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return f"Delta({self.ops!r})"


def _ops(items: Iterable[Op]) -> list[Op]:
    return list(items)
