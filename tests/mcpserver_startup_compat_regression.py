#!/usr/bin/env python3
"""Regression for MCPServer issue #57.

1. monitor_plugin_tools / monitor_plugin_prompts in both server.py and
   sse_server.py must not shadow module-level `os` with a later local import.
2. MCPServer dependency config must pin mcp to v1.x (<2.0.0) and auto-repair
   existing venvs whose mcp.server.lowlevel.Server lacks `call_tool`.
"""

import ast
from pathlib import Path
from types import SimpleNamespace


REPO_ROOT = Path(__file__).resolve().parents[1]
MCP_DIR = REPO_ROOT / "plugins.v2" / "mcpserver"


def _assert_no_os_shadowing(path: Path):
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(path))
    checked = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in {
            "monitor_plugin_tools",
            "monitor_plugin_prompts",
        }:
            checked.add(node.name)
            for child in ast.walk(node):
                if isinstance(child, ast.Import):
                    imported = {alias.asname or alias.name for alias in child.names}
                    assert "os" not in imported, f"{path.name}:{node.name} shadows `os` via local import"
                    assert "sys" not in imported, f"{path.name}:{node.name} shadows `sys` via local import"
    assert checked == {"monitor_plugin_tools", "monitor_plugin_prompts"}, f"missing monitor functions in {path.name}"


def _extract_mcpserver_methods(names):
    init_path = MCP_DIR / "__init__.py"
    tree = ast.parse(init_path.read_text(encoding="utf-8"), filename=str(init_path))
    cls_node = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "MCPServer"
    )
    default_deps = None
    for stmt in cls_node.body:
        if isinstance(stmt, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "_config" for t in stmt.targets
        ):
            cfg = ast.literal_eval(stmt.value)
            default_deps = cfg["dependencies"]
    methods = [
        n for n in cls_node.body if isinstance(n, ast.FunctionDef) and n.name in names
    ]
    for method in methods:
        method.decorator_list = []
    ns = {
        "logger": SimpleNamespace(
            info=lambda *a, **kw: None,
            warning=lambda *a, **kw: None,
            error=lambda *a, **kw: None,
        ),
        "traceback": SimpleNamespace(format_exc=lambda: ""),
    }
    exec(compile(ast.Module(body=methods, type_ignores=[]), str(init_path), "exec"), ns)
    return default_deps, ns


def main():
    _assert_no_os_shadowing(MCP_DIR / "server.py")
    _assert_no_os_shadowing(MCP_DIR / "sse_server.py")

    default_deps, ns = _extract_mcpserver_methods(
        {"_normalize_dependencies", "_ensure_venv", "_install_dependencies"}
    )
    assert default_deps == ["mcp[cli]>=1.0.0,<2.0.0"], default_deps

    normalize = ns["_normalize_dependencies"]
    assert normalize(["mcp[cli]"]) == ["mcp[cli]>=1.0.0,<2.0.0"]
    assert normalize(["mcp"]) == ["mcp>=1.0.0,<2.0.0"]
    assert normalize(["mcp[cli]>=1.5.0,<2.0.0", "httpx"]) == [
        "mcp[cli]>=1.5.0,<2.0.0",
        "httpx",
    ]

    # Existing venv with incompatible mcp>=2.0 triggers automatic reinstall.
    reinstalled = []
    fake = SimpleNamespace(
        _venv_path=Path("/tmp/fake-venv"),
        _python_bin=SimpleNamespace(exists=lambda: True),
        _is_mcp_dependency_compatible=lambda: False,
        _install_dependencies=lambda: (reinstalled.append(True) or True),
    )
    assert ns["_ensure_venv"](fake) is True
    assert reinstalled == [True]

    # Compatible existing venv skips reinstall.
    reinstalled.clear()
    fake._is_mcp_dependency_compatible = lambda: True
    assert ns["_ensure_venv"](fake) is True
    assert reinstalled == []

    print("PASS: MCPServer monitor os scoping and mcp v1 dependency pinning (#57)")


if __name__ == "__main__":
    main()
