"""Small helpers that give Python values JavaScript's semantics.

quill-delta measures and cuts strings in UTF-16 code units, compares values
with lodash's ``isEqual`` and JavaScript's ``===``, and tests values for
truthiness the JavaScript way. These helpers do the same, so the results match
quill-delta exactly.
"""

from __future__ import annotations

import json
import math
import re
from array import array
from typing import Any

__all__ = [
    "UNDEFINED",
    "clone",
    "from_units",
    "is_equal",
    "is_number",
    "is_object",
    "js_dumps",
    "js_keys",
    "js_order",
    "js_typeof",
    "strict_equal",
    "to_units",
    "truthy",
    "u16len",
    "u16slice",
]


class _Undefined:
    """JavaScript's ``undefined``: a property that is not there."""

    _instance: _Undefined | None = None

    def __new__(cls) -> _Undefined:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __repr__(self) -> str:
        return "undefined"

    def __bool__(self) -> bool:
        return False


UNDEFINED: Any = _Undefined()


# --- strings in UTF-16 code units ------------------------------------------------


def _has_astral(s: str) -> bool:
    return not s.isascii() and any(ord(c) > 0xFFFF for c in s)


def u16len(s: str) -> int:
    """The string's length in UTF-16 code units, as JavaScript's ``length``."""
    if s.isascii():
        return len(s)
    return len(s.encode("utf-16-le", "surrogatepass")) // 2


def to_units(s: str) -> str:
    """The string with every character above U+FFFF split into its two surrogates.

    The result has one Python character per UTF-16 code unit, so indexes and
    lengths are JavaScript's.
    """
    if not _has_astral(s):
        return s
    return "".join(map(chr, array("H", s.encode("utf-16-le", "surrogatepass"))))


def from_units(u: str) -> str:
    """Join surrogate pairs back into single characters (lone surrogates stay)."""
    if u.isascii():
        return u
    return u.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "surrogatepass")


def u16slice(s: str, start: int, end: int | None = None) -> str:
    """``s.slice(start, end)`` with JavaScript's UTF-16 indexes (non-negative)."""
    if not _has_astral(s):
        return s[start:end]
    return from_units(to_units(s)[start:end])


def concat(a: str, b: str) -> str:
    """``a + b``, joining a high surrogate at the end of a with a low one at the start of b."""
    if a and b and "\ud800" <= a[-1] <= "\udbff" and "\udc00" <= b[0] <= "\udfff":
        return from_units(a + b)
    return a + b


# --- values ------------------------------------------------------------------------


def is_number(x: Any) -> bool:
    """``typeof x === 'number'``."""
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def is_object(x: Any) -> bool:
    """``typeof x === 'object' && x !== null``."""
    return isinstance(x, (dict, list))


def js_typeof(x: Any) -> str:
    if x is UNDEFINED:
        return "undefined"
    if x is None or isinstance(x, (dict, list)):
        return "object"
    if isinstance(x, bool):
        return "boolean"
    if is_number(x):
        return "number"
    if isinstance(x, str):
        return "string"
    if callable(x):
        return "function"
    return "object"


def truthy(x: Any) -> bool:
    """JavaScript truthiness: empty objects and arrays are true, 0, NaN and '' are false."""
    if x is None or x is UNDEFINED:
        return False
    if isinstance(x, (dict, list)):
        return True
    if isinstance(x, float) and x != x:
        return False
    return bool(x)


def strict_equal(a: Any, b: Any) -> bool:
    """``a === b``: objects by identity, numbers by value, no type coercion."""
    if isinstance(a, (dict, list)) or isinstance(b, (dict, list)):
        return a is b
    if a is UNDEFINED or b is UNDEFINED or a is None or b is None:
        return a is b
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if is_number(a) and is_number(b):
        return bool(a == b)
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return a is b


def is_equal(a: Any, b: Any) -> bool:
    """lodash's ``isEqual`` for JSON-like values (deep, key order does not matter)."""
    if a is b:
        return True
    if isinstance(a, dict):
        if not isinstance(b, dict) or len(a) != len(b):
            return False
        return all(key in b and is_equal(value, b[key]) for key, value in a.items())
    if isinstance(a, list):
        if not isinstance(b, list) or len(a) != len(b):
            return False
        return all(is_equal(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(b, (dict, list)):
        return False
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if is_number(a) and is_number(b):
        if a != a and b != b:
            return True
        return bool(a == b)
    if isinstance(a, str) and isinstance(b, str):
        return a == b
    return False


def clone(x: Any) -> Any:
    """lodash's ``cloneDeep`` for JSON-like values."""
    if isinstance(x, dict):
        return {k: clone(v) for k, v in x.items()}
    if isinstance(x, list):
        return [clone(v) for v in x]
    return x


# --- object keys ---------------------------------------------------------------------


def _is_index(key: str) -> bool:
    return key.isdigit() and key.isascii() and (key == "0" or key[0] != "0") and int(key) < 4294967295


def js_keys(d: dict[str, Any]) -> list[str]:
    """``Object.keys(d)``: integer-like keys first in numeric order, then the rest in order."""
    keys = list(d)
    if not any(_is_index(k) for k in keys):
        return keys
    ints = sorted((k for k in keys if _is_index(k)), key=int)
    return ints + [k for k in keys if not _is_index(k)]


def js_order(d: dict[str, Any]) -> dict[str, Any]:
    """The dict with its keys in JavaScript's order (the same dict when already in it)."""
    keys = js_keys(d)
    if keys == list(d):
        return d
    return {k: d[k] for k in keys}


# --- JSON ----------------------------------------------------------------------------

_LONE_SURROGATE = re.compile("[\ud800-\udfff]")
_encode_string = json.JSONEncoder(ensure_ascii=False).encode


def _js_number(value: float) -> str:
    if value != value or math.isinf(value):
        return "null"
    if value == 0:
        return "0"
    if value.is_integer() and abs(value) < 1e21:
        return str(int(value))
    sign = "-" if value < 0 else ""
    text = repr(abs(value))
    if "e" in text:
        mantissa, exp_text = text.split("e")
        exponent = int(exp_text)
    else:
        mantissa, exponent = text, 0
    whole, _, frac = mantissa.partition(".")
    if frac == "0":
        frac = ""
    digits = whole + frac
    point = len(whole) + exponent
    stripped = digits.lstrip("0")
    point -= len(digits) - len(stripped)
    digits = stripped.rstrip("0") or "0"
    k, n = len(digits), point
    if k <= n <= 21:
        out = digits + "0" * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + digits
    else:
        e = n - 1
        out = digits[0] + ("." + digits[1:] if k > 1 else "") + "e" + ("+" if e > 0 else "-") + str(abs(e))
    return sign + out


def _js_string(value: str) -> str:
    text: str = _encode_string(from_units(value))
    if _LONE_SURROGATE.search(text):
        text = _LONE_SURROGATE.sub(lambda m: f"\\u{ord(m.group()):04x}", text)
    return text


def js_dumps(value: Any) -> str:
    """JSON text exactly as JavaScript's ``JSON.stringify`` writes it."""
    out: list[str] = []
    _write(value, out)
    return "".join(out)


def _write(value: Any, out: list[str]) -> None:
    if value is None:
        out.append("null")
    elif value is True:
        out.append("true")
    elif value is False:
        out.append("false")
    elif isinstance(value, str):
        out.append(_js_string(value))
    elif isinstance(value, int):
        out.append(str(value))
    elif isinstance(value, float):
        out.append(_js_number(value))
    elif isinstance(value, (list, tuple)):
        out.append("[")
        for i, item in enumerate(value):
            if i:
                out.append(",")
            if item is UNDEFINED:
                out.append("null")
            else:
                _write(item, out)
        out.append("]")
    elif isinstance(value, dict):
        out.append("{")
        first = True
        for key in js_keys(value):
            item = value[key]
            if item is UNDEFINED:
                continue
            if not first:
                out.append(",")
            first = False
            out.append(_js_string(str(key)))
            out.append(":")
            _write(item, out)
        out.append("}")
    else:
        to_json = getattr(value, "to_dict", None)
        if to_json is None:
            raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")
        _write(to_json(), out)
