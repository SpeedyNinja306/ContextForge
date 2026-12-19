"""Conservative, one-hop import hints over already eligible repository paths."""

import ast
import posixpath
import re
from collections.abc import Iterator


def _python(path: str, source: str) -> Iterator[str]:
    try:
        tree = ast.parse(source.removeprefix("\ufeff"))
    except (SyntaxError, ValueError, RecursionError):
        return  # A draft may be incomplete. Fall back to normal search.
    parents = path.split("/")[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.replace(".", "/")
        elif isinstance(node, ast.ImportFrom):
            if node.level > len(parents):
                continue
            package = parents[:len(parents) - node.level + 1] if node.level else []
            if node.module:
                package = [*package, *node.module.split(".")]
            # Imported names can be package submodules or ordinary attributes.
            for alias in node.names:
                if alias.name != "*":
                    yield "/".join([*package, alias.name])
            if package:
                yield "/".join(package)


# Skip comments and strings while looking for common literal require calls.
_LUA = re.compile(
    r"""(?:--)?\[(=*)\[.*?(?:\]\1\]|\Z)|--[^\n]*"""
    r"""|(?<![\w.:])require\s*\(\s*(['"])([\w./@ -]+)\2\s*\)"""
    r"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`""",
    re.DOTALL,
)


def _luau(path: str, source: str) -> Iterator[str]:
    for match in _LUA.finditer(source):
        target = match[3]
        if not target:
            continue
        if target.startswith("@game/"):
            base = posixpath.normpath("src/" + target[6:])
            if base.startswith("src/"):
                yield base
        elif target.startswith(("./", "../")):
            base = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
            if base != ".." and not base.startswith("../"):
                yield base


def related(pins: dict[str, str], candidates: set[str]) -> list[str]:
    """Resolve literal imports without loading files, importing packages or following edges."""
    found = {}
    for path, source in pins.items():
        if path.endswith(".py"):
            modules = _python(path, source)
            prefixes, suffixes = ("", "src/"), (".py", "/__init__.py")
        elif path.endswith((".luau", ".lua")):
            modules = _luau(path, source)
            prefixes, suffixes = ("",), ("", ".luau", ".lua", "/init.luau", "/init.lua")
        else:
            continue
        for module in modules:
            matches = (prefix + module + suffix for prefix in prefixes for suffix in suffixes)
            hit = next((item for item in matches if item in candidates), None)
            if hit and hit not in pins:
                found[hit] = None
    return list(found)
