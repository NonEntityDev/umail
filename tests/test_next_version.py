import importlib.util
from pathlib import Path
from types import ModuleType

import pytest


def load() -> ModuleType:
    path = Path(__file__).parent.parent / "scripts" / "next_version.py"
    spec = importlib.util.spec_from_file_location("next_version", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("base", "tags", "expected"),
    [
        ("0.1.0", [], "0.1.0"),
        ("0.1.0", ["v0.1.0"], "0.1.1"),
        ("0.1.0", ["v0.1.0", "v0.1.1", "v0.1.9"], "0.1.10"),
        ("0.1.0", ["v0.1.2", "v0.1.1"], "0.1.3"),
        ("0.2.0", ["v0.1.7"], "0.2.0"),  # a new minor starts a new line
        ("0.2.0", ["v0.1.7", "v0.2.0"], "0.2.1"),
        ("1.0.0", ["v0.9.3"], "1.0.0"),
        ("0.1.0", ["latest", "v0.1", "v0.1.x", "v0.1.0-rc1"], "0.1.0"),
    ],
)
def test_next_version(base: str, tags: list[str], expected: str) -> None:
    assert load().next_version(base, tags) == expected  # pyright: ignore[reportAny]
