"""Patch the bundled Graftcode Module Analyzer (GMA) for Python 3.14.

Two GMA bugs break analysis of any freshly generated module:
  1. typing.get_type_hints() raises NameError('OptExcInfo') inside the analyzer,
     because annotations are resolved without the owning module's globals.
  2. inspect.signature() raises on builtin types that appear as members.

Run once after `gg` has extracted .graftcode for the first time, then restart gg.
Idempotent: safe to run repeatedly.
"""
from __future__ import annotations

import sys
from pathlib import Path

OLD_SIG = """        sig = inspect.signature(analyzed_object)
        type_hints = self._get_type_hints(analyzed_object)"""

NEW_SIG = """        try:
            sig = inspect.signature(analyzed_object)
        except (ValueError, TypeError):
            return parameter_array
        type_hints = self._get_type_hints(analyzed_object)"""

OLD_HINTS = '''    def _get_type_hints(self, analyzed_object: Any) -> Dict[str, Any]:
        """Helper function to get type hints for an analyzed object."""
        if hasattr(analyzed_object, "__annotations__"):
            return get_type_hints(analyzed_object)
        return {}'''

NEW_HINTS = '''    def _get_type_hints(self, analyzed_object: Any) -> Dict[str, Any]:
        """Resolve annotations against the owning module globals.

        get_type_hints() raises NameError('OptExcInfo') for these modules, so
        string annotations are evaluated manually and resolved ones pass through.
        """
        annotations = getattr(analyzed_object, "__annotations__", None) or {}
        if not annotations:
            return {}
        globals_ns = getattr(analyzed_object, "__globals__", None)
        if globals_ns is None:
            inner = getattr(analyzed_object, "__func__", None)
            globals_ns = getattr(inner, "__globals__", {}) or {}
        resolved: Dict[str, Any] = {}
        for key, value in annotations.items():
            if isinstance(value, str):
                try:
                    value = eval(value, globals_ns, {})
                except Exception:
                    value = "undefined"
            resolved[key] = value
        return resolved'''


def patch_file(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    if "Resolve annotations against the owning module globals" in text:
        return "already patched"
    if OLD_SIG not in text or OLD_HINTS not in text:
        return "patterns not found (GMA layout changed?)"
    text = text.replace(OLD_SIG, NEW_SIG).replace(OLD_HINTS, NEW_HINTS)
    path.write_text(text, encoding="utf-8")
    return "patched"


def main(roots: list[str]) -> int:
    targets: list[Path] = []
    for root in roots:
        targets.extend(Path(root).rglob("shared_parameters_array_handler.py"))
    if not targets:
        print("no GMA handler found; start gg once so it extracts .graftcode")
        return 1
    for target in targets:
        print(target, "->", patch_file(target))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or ["."]))
