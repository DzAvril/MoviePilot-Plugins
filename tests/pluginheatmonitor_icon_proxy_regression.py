#!/usr/bin/env python3
"""Regression for PluginHeatMonitor issue #69 (backend icon proxy normalization)."""

import ast
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, quote, unquote, urlsplit


REPO_ROOT = Path(__file__).resolve().parents[1]
INIT_PATH = REPO_ROOT / "plugins.v2" / "pluginheatmonitor" / "__init__.py"


def load_methods():
    tree = ast.parse(INIT_PATH.read_text(encoding="utf-8"), filename=str(INIT_PATH))
    cls_node = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PluginHeatMonitor"
    )
    wanted = {
        "_is_image_proxy_url",
        "_to_image_proxy_url",
        "_get_plugin_icon_url",
        "_get_plugin_info",
    }
    methods = [
        n for n in cls_node.body if isinstance(n, ast.FunctionDef) and n.name in wanted
    ]
    ns = {"quote": quote, "urlsplit": urlsplit, "Tuple": tuple}
    class_def = ast.ClassDef(
        name="PluginHeatMonitorIconHelper",
        bases=[],
        keywords=[],
        body=methods,
        decorator_list=[],
    )
    mod = ast.fix_missing_locations(ast.Module(body=[class_def], type_ignores=[]))
    exec(compile(mod, str(INIT_PATH), "exec"), ns)
    return ns["PluginHeatMonitorIconHelper"]


def main():
    Helper = load_methods()
    helper = Helper()

    # 1. External GitHub URL -> host image proxy URL with cache=true.
    ext = "https://raw.githubusercontent.com/DzAvril/MoviePilot-Plugins/main/icons/heatmonitor.png"
    proxied = helper._get_plugin_icon_url(SimpleNamespace(plugin_icon=ext))
    assert proxied.startswith("api/v1/system/img/1?imgurl=") and proxied.endswith("&cache=true"), proxied
    parsed = urlsplit(proxied)
    assert parse_qs(parsed.query)["imgurl"] == [ext]
    assert parse_qs(parsed.query)["cache"] == ["true"]

    # 2. Query params & Chinese characters decode back identically without corruption.
    tricky = "https://example.com/图标/icon.png?v=1&name=测试(1)"
    tricky_proxied = helper._get_plugin_icon_url(SimpleNamespace(plugin_icon=tricky))
    assert parse_qs(urlsplit(tricky_proxied).query)["imgurl"] == [tricky]
    assert unquote(tricky_proxied.split("imgurl=", 1)[1].split("&", 1)[0]) == tricky

    # 3. Already-proxied URL is idempotent (no double-wrapping / double-encoding).
    assert helper._get_plugin_icon_url(SimpleNamespace(plugin_icon=proxied)) == proxied
    assert helper._to_image_proxy_url(proxied) == proxied
    assert helper._to_image_proxy_url("/mp/api/v1/system/img/1?imgurl=abc&cache=true") == "/mp/api/v1/system/img/1?imgurl=abc&cache=true"

    # 4. Local filename & local relative paths preserved.
    assert helper._get_plugin_icon_url(SimpleNamespace(plugin_icon="signin.png")) == "./plugin_icon/signin.png"
    assert helper._get_plugin_icon_url(SimpleNamespace(plugin_icon="./plugin_icon/signin.png")) == "./plugin_icon/signin.png"

    # 5. Missing icon, MDI icon name, or unknown plugin returns empty string (never "mdi-puzzle").
    assert helper._get_plugin_icon_url(SimpleNamespace(plugin_icon="")) == ""
    assert helper._get_plugin_icon_url(SimpleNamespace(plugin_icon=None)) == ""
    assert helper._get_plugin_icon_url(SimpleNamespace(plugin_icon="mdi-puzzle")) == ""
    helper._get_cached_plugins = lambda: [SimpleNamespace(id="Demo", plugin_name="示例", plugin_icon=ext)]
    assert helper._get_plugin_info("Demo") == ("示例", proxied)
    assert helper._get_plugin_info("MissingPlugin") == ("MissingPlugin", "")

    print("PASS: PluginHeatMonitor backend icon proxy normalization (#69)")


if __name__ == "__main__":
    main()
