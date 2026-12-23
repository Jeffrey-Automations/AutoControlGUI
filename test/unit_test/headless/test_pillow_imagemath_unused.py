"""Pillow's ``ImageMath`` stays out of the package.

CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9): dividing the smallest 32-bit integer by -1 in ``ImageMath`` ends the
process with a hardware exception, and an image file can carry that value. Every Pillow up to 13.0.0 has it and no
release fixes it yet, so what keeps this project clear of it is that nothing here uses the module (nor does any other
module of Pillow 13.0.0).
"""
import ast
from pathlib import Path

_PACKAGE = Path(__file__).resolve().parents[3] / "je_auto_control"


def _names(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name.rpartition(".")[2] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield (node.module or "").rpartition(".")[2]
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.Attribute):
            yield node.attr
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) < 40:
            yield node.value.rpartition(".")[2]                       # importlib.import_module("PIL.ImageMath")


def test_nothing_in_the_package_uses_imagemath():
    users = [str(path.relative_to(_PACKAGE)) for path in sorted(_PACKAGE.rglob("*.py"))
             if "ImageMath" in (text := path.read_text(encoding="utf-8")) and "ImageMath" in _names(ast.parse(text))]
    assert not users


def test_the_check_sees_every_way_to_reach_it():
    for source in ("from PIL import ImageMath", "import PIL.ImageMath", "PIL.ImageMath.lambda_eval(f)",
                   "from PIL.ImageMath import lambda_eval", "importlib.import_module('PIL.ImageMath')"):
        assert "ImageMath" in set(_names(ast.parse(source))), source
