"""List every translatable string of Modlist Companion for the translators, and check how the calls are written.

Run from the source folder to rewrite the catalog the translators work from:

    python -B tests/python/i18n_catalog.py

It reads every ``.py`` file under ``python/`` (never imports them) and finds the calls of the translation layer
(``fomod_logger_support/i18n.py``): ``tr``, ``trf``, ``trn`` and ``N_``, called by name or as ``i18n.<name>``.
Each entry of ``python/fomod_logger_support/locale/catalog.json`` has the English ``source`` (and ``plural`` for a
``trn``), the ``context`` that tells apart words like "Open" (part of the key), the placeholders a translation must
keep, and ``where``: every file:line with the function it sits in and the code line, so a translator sees how the
text is used. ``test_i18n.py`` fails when the file is out of date.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2]
PYTHON = SOURCE / "python"
CATALOG = PYTHON / "fomod_logger_support" / "locale" / "catalog.json"
# name -> (positions of the English text, position of the context argument)
CALLS = {"tr": ((0,), 1), "trf": ((0,), 1), "N_": ((0,), 1), "trn": ((1, 2), 3)}
_PLACEHOLDER = re.compile(r"(?<!\{)\{([A-Za-z_][A-Za-z_0-9]*)?(?:[:!][^{}]*)?\}(?!\})")


def _is_i18n_module(name: str | None) -> bool:
    return bool(name) and (name == "i18n" or name.endswith(".i18n"))     # type: ignore[union-attr]


def aliases(tree: ast.AST) -> tuple[dict[str, str], set[str]]:
    """The renamed imports of the layer in a file: ({local name: tr/trf/trn/N_}, {local names of the i18n module}).
    ``from ..i18n import tr as t``, ``from .. import i18n as x`` and ``import pkg.i18n as x`` are all followed, so a
    renamed call is linted like any other."""

    names: dict[str, str] = {}
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if _is_i18n_module(node.module) and alias.name in CALLS:
                    names[alias.asname or alias.name] = alias.name
                elif alias.name == "i18n":
                    modules.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if _is_i18n_module(alias.name) and alias.asname:
                    modules.add(alias.asname)
    return names, modules


def call_name(node: ast.Call, names: dict[str, str] | None = None, modules: set[str] | None = None) -> str | None:
    func = node.func
    if isinstance(func, ast.Name):
        if func.id in CALLS:
            return func.id
        return (names or {}).get(func.id)
    if isinstance(func, ast.Attribute) and func.attr in CALLS and isinstance(func.value, ast.Name) \
            and func.value.id in {"i18n", "_i18n"} | (modules or set()):
        return func.attr
    return None


def _argument(node: ast.Call, position: int, keyword: str) -> ast.expr | None:
    if position < len(node.args):
        return node.args[position]
    return next((item.value for item in node.keywords if item.arg == keyword), None)


def _literal(node: ast.expr | None) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, str)


class _Visitor(ast.NodeVisitor):
    def __init__(self, path: Path, lines: list[str]) -> None:
        self.path, self.lines = path, lines
        self.scope: list[str] = []
        self.calls: list[dict] = []
        self.problems: list[str] = []
        self.names: dict[str, str] = {}
        self.modules: set[str] = set()

    def _scoped(self, node) -> None:
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = _scoped

    def visit_Call(self, node: ast.Call) -> None:
        name = call_name(node, self.names, self.modules)
        if name is not None:
            where = f"{self.path.relative_to(PYTHON).as_posix()}:{node.lineno}"
            texts, context_at = CALLS[name]
            names = ("one", "other") if name == "trn" else ("source",)
            arguments = [_argument(node, position, keyword) for position, keyword in zip(texts, names)]
            context = _argument(node, context_at, "context")
            if not all(_literal(argument) for argument in arguments):
                self.problems.append(f"{where}: {name}() needs a plain string literal for its English text")
            elif context is not None and not _literal(context):
                self.problems.append(f"{where}: {name}() needs a plain string literal for its context")
            else:
                values = [argument.value for argument in arguments]  # type: ignore[union-attr]
                self.calls.append({
                    "source": values[0],
                    "plural": values[1] if name == "trn" else None,
                    "context": context.value if context is not None else "",  # type: ignore[union-attr]
                    "where": f"{where} ({'.'.join(self.scope) or 'module'}): {self.lines[node.lineno - 1].strip()}",
                })
        self.generic_visit(node)


def scan(root: Path = PYTHON) -> tuple[list[dict], list[str]]:
    """(calls, problems) over every .py under ``root``; i18n.py's own definitions are not calls."""

    calls: list[dict] = []
    problems: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if "__pycache__" in path.parts or path.name == "i18n.py":
            continue
        text = path.read_text(encoding="utf-8")
        visitor = _Visitor(path, text.splitlines())
        tree = ast.parse(text, filename=str(path))
        visitor.names, visitor.modules = aliases(tree)
        visitor.visit(tree)
        calls.extend(visitor.calls)
        problems.extend(visitor.problems)
    return calls, problems


def placeholders(text: str) -> list[str]:
    return sorted({match.group(0) for match in _PLACEHOLDER.finditer(text)})


def build() -> dict:
    calls, problems = scan()
    if problems:
        raise SystemExit("\n".join(problems))
    entries: dict[tuple[str, str], dict] = {}
    for call in calls:
        key = (call["context"], call["source"])
        entry = entries.get(key)
        if entry is None:
            entry = {"source": call["source"]}
            if call["plural"] is not None:
                entry["plural"] = call["plural"]
            if call["context"]:
                entry["context"] = call["context"]
            found = placeholders(call["source"] + (call["plural"] or ""))
            if found:
                entry["placeholders"] = found
            entry["where"] = []
            entries[key] = entry
        entry["where"].append(call["where"])
    return {
        "about": ("Every English text of Modlist Companion's window and MO2 messages, for translators. Key: source "
                  "(plus context when given). Keep every {placeholder}; plural entries (with 'plural') need the forms "
                  "one, few and many in Russian. Translations go in locale/<language>.json. Rebuild with "
                  "python -B tests/python/i18n_catalog.py."),
        "count": len(entries),
        "messages": [entries[key] for key in sorted(entries, key=lambda k: (k[1].casefold(), k[0]))],
    }


def render() -> str:
    return json.dumps(build(), ensure_ascii=False, indent=1) + "\n"


def main() -> int:
    text = render()
    CATALOG.parent.mkdir(parents=True, exist_ok=True)
    CATALOG.write_bytes(text.encode("utf-8"))
    print(f"{json.loads(text)['count']} messages -> {CATALOG}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
