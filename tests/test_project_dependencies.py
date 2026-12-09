"""Keep local imports resolvable after the neural migration."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ProjectDependencyTests(unittest.TestCase):
    def test_local_imports_resolve(self):
        package = ROOT / "odin_display"
        available = {p.stem for p in package.glob("*.py")}
        sources = [ROOT / "main.py", *package.glob("*.py"), *(ROOT / "tests").glob("*.py")]
        for path in sources:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.ImportFrom):
                    if node.level == 1 and path.parent == package:
                        names = [node.module.split(".")[0]] if node.module else [a.name for a in node.names]
                    elif node.module and node.module.startswith("odin_display."):
                        names = [node.module.split(".")[1]]
                    elif node.module == "odin_display":
                        names = [a.name for a in node.names]
                elif isinstance(node, ast.Import):
                    names = [a.name.split(".")[1] for a in node.names
                             if a.name.startswith("odin_display.")]
                for name in names:
                    with self.subTest(file=path.name, module=name):
                        self.assertIn(name, available)
