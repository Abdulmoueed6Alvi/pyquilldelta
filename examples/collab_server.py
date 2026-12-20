"""A small collaborative editing server, the way Quill apps usually build one.

Every Quill editor sends its changes as deltas, each made against the version
of the document the editor had. The server transforms a late change over the
changes that got in first, applies it, and sends the transformed change to the
other editors. Run it to see two editors typing at once end up with the same
text:

    python examples/collab_server.py
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pyquilldelta import Delta


@dataclass
class Document:
    content: Delta = field(default_factory=lambda: Delta().insert("\n"))
    history: list[Delta] = field(default_factory=list)  # change i turned version i into i + 1

    @property
    def version(self) -> int:
        return len(self.history)

    def submit(self, change: Delta, base_version: int) -> tuple[Delta, int]:
        """Apply a change made against base_version; return it as applied and the new version."""
        for applied in self.history[base_version:]:
            # applied got here first, so it has priority
            change = applied.transform(change, True)
        self.content = self.content.compose(change)
        self.history.append(change)
        return change, self.version


@dataclass
class Editor:
    name: str
    content: Delta
    version: int
    pending: list[Delta] = field(default_factory=list)

    def type(self, change: Delta) -> None:
        self.content = self.content.compose(change)
        self.pending.append(change)

    def receive(self, change: Delta, version: int) -> None:
        """A change from someone else that the server applied before ours."""
        # Move the incoming change past our own changes the server has not seen
        # yet, and move ours past it, so both sides line up.
        for i, mine in enumerate(self.pending):
            change, self.pending[i] = mine.transform(change, False), change.transform(mine, True)
        self.content = self.content.compose(change)
        self.version = version


def main() -> None:
    server = Document(Delta().insert("Hello world\n"))
    ada = Editor("Ada", server.content, server.version)
    bob = Editor("Bob", server.content, server.version)

    # Both type at the same time, against version 0.
    ada.type(Delta().retain(5).insert(" there"))
    bob.type(Delta().retain(11).insert("!", {"bold": True}))

    # Ada's change reaches the server first.
    applied, version = server.submit(ada.pending.pop(0), ada.version)
    ada.version = version
    bob.receive(applied, version)

    # Then Bob's. Bob has already moved it past Ada's change, so he sends it
    # against version 1. (A change sent against version 0 would work too: the
    # server transforms it over everything newer than its base version.)
    applied, version = server.submit(bob.pending.pop(0), bob.version)
    bob.version = version
    ada.receive(applied, version)

    for who in (ada, bob):
        print(f"{who.name:4} sees {who.content.to_json()}")
    print(f"server has {server.content.to_json()}")
    assert ada.content == bob.content == server.content

    lines: list[str] = []

    def add_line(line: Delta, attributes: dict, index: int) -> None:
        lines.append("".join(op["insert"] for op in line.ops if isinstance(op["insert"], str)))

    server.content.each_line(add_line)
    print("lines:", lines)


if __name__ == "__main__":
    main()
