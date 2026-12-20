"""Formatting attributes on ops: the ``AttributeMap`` functions of quill-delta."""

from __future__ import annotations

from typing import Any, Optional

from ._js import UNDEFINED, clone, is_equal, js_keys, js_order, strict_equal

__all__ = ["AttributeMap", "compose", "diff", "invert", "transform"]

AttributeMap = dict[str, Any]
"""Attributes of an op, such as ``{"bold": True, "link": "https://..."}``."""


def _keys(value: Any) -> list[str]:
    if value is None or value is UNDEFINED:
        raise TypeError("Cannot convert undefined or null to object")
    if isinstance(value, dict):
        return js_keys(value)
    if isinstance(value, list):
        return [str(i) for i in range(len(value))]
    return []


def _get(obj: Any, key: str) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, UNDEFINED)
    if obj is None or obj is UNDEFINED:
        raise TypeError(f"Cannot read properties of {'null' if obj is None else 'undefined'} (reading '{key}')")
    return UNDEFINED


def _is_obj(value: Any) -> bool:
    """``typeof value === 'object'`` (true for null too)."""
    return value is None or isinstance(value, (dict, list))


def _result(attributes: dict[str, Any]) -> Optional[dict[str, Any]]:
    return js_order(attributes) if attributes else None


# The functions below work with JavaScript's difference between a missing value
# (UNDEFINED) and null (None). Delta calls them this way; the public functions
# at the end treat None as "no attributes".


def compose_js(a: Any = UNDEFINED, b: Any = UNDEFINED, keep_null: bool = False) -> Optional[dict[str, Any]]:
    if a is UNDEFINED:
        a = {}
    if b is UNDEFINED:
        b = {}
    if not _is_obj(a):
        a = {}
    if not _is_obj(b):
        b = {}
    attributes: Any = clone(b)
    if not keep_null:
        attributes = {key: attributes[key] for key in _keys(attributes) if attributes[key] is not None}
    if isinstance(a, dict):
        for key in js_keys(a):
            if a[key] is not UNDEFINED and _get(b, key) is UNDEFINED:
                if attributes is None:
                    raise TypeError(f"Cannot set properties of null (setting '{key}')")
                attributes[key] = a[key]
    if not isinstance(attributes, dict):
        _keys(attributes)
        return None
    return _result(attributes)


def diff_js(a: Any = UNDEFINED, b: Any = UNDEFINED) -> Optional[dict[str, Any]]:
    if a is UNDEFINED:
        a = {}
    if b is UNDEFINED:
        b = {}
    if not _is_obj(a):
        a = {}
    if not _is_obj(b):
        b = {}
    attributes: dict[str, Any] = {}
    for key in _keys(a) + _keys(b):
        a_value = _get(a, key)
        b_value = _get(b, key)
        if not is_equal(a_value, b_value):
            attributes[key] = None if b_value is UNDEFINED else b_value
    return _result(attributes)


def invert_js(attr: Any = UNDEFINED, base: Any = UNDEFINED) -> dict[str, Any]:
    if attr is UNDEFINED:
        attr = {}
    if base is UNDEFINED:
        base = {}
    if not attr:
        attr = {}
    memo: dict[str, Any] = {}
    for key in _keys(base):
        base_value = _get(base, key)
        attr_value = _get(attr, key)
        if not strict_equal(base_value, attr_value) and attr_value is not UNDEFINED:
            memo[key] = base_value
    for key in _keys(attr):
        attr_value = _get(attr, key)
        if not strict_equal(attr_value, _get(base, key)) and _get(base, key) is UNDEFINED:
            memo[key] = None
    return js_order(memo)


def transform_js(a: Any, b: Any, priority: bool = False) -> Any:
    if not _is_obj(a):
        return b
    if not _is_obj(b):
        return UNDEFINED
    if not priority:
        return b
    attributes: dict[str, Any] = {}
    for key in _keys(b):
        if _get(a, key) is UNDEFINED:
            attributes[key] = _get(b, key)
    return _result(attributes)


def _undef(value: Any) -> Any:
    return UNDEFINED if value is None else value


def compose(
    a: Optional[AttributeMap] = None, b: Optional[AttributeMap] = None, keep_null: bool = False
) -> Optional[AttributeMap]:
    """The attributes of applying ``b`` on top of ``a``.

    A key set to None in ``b`` removes it, unless ``keep_null`` is true (then
    the None stays, as it does for a retain). Returns None when nothing is left.
    """
    return compose_js(_undef(a), _undef(b), keep_null)


def diff(a: Optional[AttributeMap] = None, b: Optional[AttributeMap] = None) -> Optional[AttributeMap]:
    """The attributes that turn ``a`` into ``b`` (None for keys to remove), or None if equal."""
    return diff_js(_undef(a), _undef(b))


def invert(attr: Optional[AttributeMap] = None, base: Optional[AttributeMap] = None) -> AttributeMap:
    """The attributes that undo applying ``attr`` to ``base``."""
    return invert_js(_undef(attr), _undef(base))


def transform(a: Optional[AttributeMap], b: Optional[AttributeMap], priority: bool = False) -> Optional[AttributeMap]:
    """``b`` changed to apply after ``a``. With ``priority``, ``a`` wins where both set a key."""
    result = transform_js(_undef(a), _undef(b), priority)
    return None if result is UNDEFINED else result
