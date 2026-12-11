"""The SDK is a Python library (0.6.0): no MCP server, entry point or dependency.

AI assistants use the hosted Optiply Agent connector instead; see UPDATING.md.
"""

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_package_declares_no_mcp_server_or_dependency():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    dependencies = re.search(r"^dependencies = \[(.*?)\]", pyproject, re.M | re.S).group(1)
    assert not re.search(r'"mcp\b', dependencies)
    assert "optiply-mcp" not in pyproject
    assert not (ROOT / "optiply" / "mcp_server.py").exists()


def test_no_module_imports_mcp():
    for path in (ROOT / "optiply").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else \
                [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any(name == "mcp" or name.startswith("mcp.") for name in names), path.name
