"""Ops and the iterator that walks them: ``Op`` and ``OpIterator`` of quill-delta."""

from __future__ import annotations

import math
from typing import Any, Union

from ._js import UNDEFINED, is_number, is_object, truthy, u16len, u16slice

__all__ = ["Op", "OpIterator", "op_length"]

Op = dict[str, Any]
"""One operation: ``{"insert": ...}``, ``{"retain": ...}`` or ``{"delete": n}``, maybe with ``"attributes"``.

Lengths count UTF-16 code units, as in JavaScript: ``"😀"`` has length 2.
"""

Number = Union[int, float]


def op_length(op: Op) -> Number:
    """The length of an op: characters inserted, retained or deleted; 1 for an embed."""
    delete: Any = op.get("delete")
    if is_number(delete):
        return delete  # type: ignore[no-any-return]
    retain: Any = op.get("retain")
    if is_number(retain):
        return retain  # type: ignore[no-any-return]
    if is_object(retain):
        return 1
    insert = op.get("insert")
    return u16len(insert) if isinstance(insert, str) else 1


class OpIterator:
    """Walks a list of ops, handing out pieces of a given length."""

    __slots__ = ("index", "offset", "ops")

    def __init__(self, ops: list[Op]) -> None:
        self.ops = ops
        self.index = 0
        self.offset = 0

    def has_next(self) -> bool:
        return self.peek_length() < math.inf

    def next(self, length: Number | None = None) -> Op:
        if not length:
            length = math.inf
        if self.index < len(self.ops):
            next_op = self.ops[self.index]
            offset = self.offset
            op_len = op_length(next_op)
            if length >= op_len - offset:
                length = op_len - offset
                self.index += 1
                self.offset = 0
            else:
                self.offset += length  # type: ignore[assignment]
            if is_number(next_op.get("delete")):
                return {"delete": length}
            ret_op: Op = {}
            attributes = next_op.get("attributes", UNDEFINED)
            if truthy(attributes):
                ret_op["attributes"] = attributes
            retain = next_op.get("retain")
            if is_number(retain):
                ret_op["retain"] = length
            elif is_object(retain):
                ret_op["retain"] = retain
            else:
                insert = next_op.get("insert", UNDEFINED)
                if isinstance(insert, str):
                    ret_op["insert"] = u16slice(insert, offset, int(offset + length))
                else:
                    ret_op["insert"] = insert
            return ret_op
        return {"retain": math.inf}

    def peek(self) -> Op | None:
        if self.index < len(self.ops):
            return self.ops[self.index]
        return None

    def peek_length(self) -> Number:
        if self.index < len(self.ops):
            return op_length(self.ops[self.index]) - self.offset
        return math.inf

    def peek_type(self) -> str:
        if self.index < len(self.ops):
            op = self.ops[self.index]
            if is_number(op.get("delete")):
                return "delete"
            retain = op.get("retain")
            if is_number(retain) or is_object(retain):
                return "retain"
            return "insert"
        return "retain"

    def rest(self) -> list[Op]:
        if not self.has_next():
            return []
        if self.offset == 0:
            return self.ops[self.index :]
        offset = self.offset
        index = self.index
        next_op = self.next()
        rest = self.ops[self.index :]
        self.offset = offset
        self.index = index
        return [next_op, *rest]
