"""Sprint discipline budget, stdlib-only imports, and Python 3.10 syntax checks."""

import ast
import sys
import unittest

try:
    from tests import helpers
except ImportError:
    import helpers


class TestSprintBudget(unittest.TestCase):
    """CHK-02: stdlib-only imports, <= 300 Sprint line cap, 0 width penalties, Python 3.10."""

    def test_stdlib_only_imports(self) -> None:
        tree = ast.parse(helpers.SOURCE_PATH.read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        self.assertEqual(imported - sys.stdlib_module_names, set())

    def test_line_budget_and_width(self) -> None:
        total, extra = helpers.counted_python_lines(helpers.SOURCE_PATH.read_text(encoding="utf-8"))
        self.assertLessEqual(total, 300, f"counted lines {total} exceed the Sprint limit of 300")
        self.assertEqual(extra, 0, f"found {extra} width-penalty lines (>120 chars)")

    def test_python310_syntax_compatibility(self) -> None:
        files = [helpers.SOURCE_PATH, *sorted((helpers.ROOT / "tests").glob("*.py"))]
        for path in files:
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 10))
