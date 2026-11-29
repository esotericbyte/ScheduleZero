"""The tiers keep their promises about what each test file imports."""
from __future__ import annotations

import ast
from pathlib import Path

TESTS_DIR = Path(__file__).parent

# Top-level modules a tier's test files must not import.
FORBIDDEN = {
    "upstream": {"schedule_zero", "schedule_zero_testbed"},
    "chimes": {"schedule_zero"},
}


def imported_modules(path: Path) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules.add(node.module.split(".")[0])
    return modules


def test_each_tier_imports_only_what_it_may() -> None:
    offenders = [
        f"{path.relative_to(TESTS_DIR)} imports {sorted(imported_modules(path) & forbidden)}"
        for directory, forbidden in FORBIDDEN.items()
        for path in sorted((TESTS_DIR / directory).glob("*.py"))
        if imported_modules(path) & forbidden
    ]
    assert offenders == []


def test_every_test_file_sits_in_a_tier() -> None:
    stray = [
        str(path.relative_to(TESTS_DIR))
        for path in sorted(TESTS_DIR.rglob("test_*.py"))
        if path.parent.name not in {"upstream", "chimes", "schedulezero"} and path != Path(__file__)
    ]
    assert stray == []
