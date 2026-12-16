"""Fail when a test module imports another test module. Shared helpers belong in `*_support` modules."""

import ast
import sys
from pathlib import Path


def imported_modules(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.append(node.module)
    return names


def main() -> int:
    violations = [
        f"{path}: imports {name}"
        for path in sorted(Path("tests").rglob("test_*.py"))
        for name in imported_modules(path)
        if name.rsplit(".", 1)[-1].startswith("test_")
    ]
    for violation in violations:
        print(violation, file=sys.stderr)
    if violations:
        print("Move shared test helpers into a *_support module.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
