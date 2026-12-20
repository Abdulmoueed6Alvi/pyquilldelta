"""Quill's Delta format for Python: a port of quill-delta 5.1.0.

A Delta describes a rich text document, or a change to one, as a list of ops::

    from pyquilldelta import Delta

    doc = Delta().insert("Hello world\\n")
    change = Delta().retain(6).insert("Quill ", {"bold": True})
    doc = doc.compose(change)   # Hello **Quill **world

Compose, transform, diff and invert give the same results as quill-delta in
the browser, so a Python server can apply and merge the changes that Quill
editors send it.
"""

from . import attribute_map
from .attribute_map import AttributeMap
from .delta import Delta, DeltaError, EmbedHandler
from .op import Op, OpIterator, op_length

__all__ = [
    "QUILL_DELTA_VERSION",
    "AttributeMap",
    "Delta",
    "DeltaError",
    "EmbedHandler",
    "Op",
    "OpIterator",
    "__version__",
    "attribute_map",
    "op_length",
]

__version__ = "0.1.0"
QUILL_DELTA_VERSION = "5.1.0"
"""The quill-delta version whose results this package matches."""
