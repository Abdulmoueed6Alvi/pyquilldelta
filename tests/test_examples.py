import runpy
from pathlib import Path


def test_collab_server_example(capsys) -> None:  # type: ignore[no-untyped-def]
    runpy.run_path(str(Path(__file__).parent.parent / "examples" / "collab_server.py"), run_name="__main__")
    assert "lines: ['Hello there world!']" in capsys.readouterr().out
