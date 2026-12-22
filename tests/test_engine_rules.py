"""Guards for PRD 18.2: no floats and no clock reads inside the engine."""

import ast
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent / "engine"
CLOCK_CALLS = {"today", "now", "utcnow"}


def violations(path: Path) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        line = f"{path.name}:{getattr(node, 'lineno', 0)}"
        if isinstance(node, ast.Constant) and isinstance(node.value, float):
            found.append(f"{line} float literal")
        elif isinstance(node, ast.Name) and node.id == "float":
            found.append(f"{line} float")
        elif isinstance(node, ast.Attribute) and node.attr in CLOCK_CALLS:
            found.append(f"{line} reads the clock")
        elif isinstance(node, ast.ExceptHandler) and node.type is None:
            found.append(f"{line} bare except")
    return found


def test_engine_follows_the_money_and_clock_rules() -> None:
    assert [v for path in ENGINE.rglob("*.py") for v in violations(path)] == []
