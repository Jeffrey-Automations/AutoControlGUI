"""The manual describes the checkout containing conf.py, wherever the build is started."""
from pathlib import Path
import runpy
import sys
import tomllib


def test_the_manual_takes_its_version_from_the_current_checkout(tmp_path, monkeypatch):
    repository = Path(__file__).resolve().parents[3]
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, "docutils", None)      # the settings can be read without Sphinx
    settings = runpy.run_path(str(repository / "docs" / "source" / "conf.py"))
    declared = tomllib.loads((repository / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert settings["release"] == declared


def test_the_build_imports_nothing_from_the_package():
    """An installed older version would be described instead; ``autodoc`` needs a path entry again."""
    repository = Path(__file__).resolve().parents[3]
    settings = runpy.run_path(str(repository / "docs" / "source" / "conf.py"))
    assert not {"sphinx.ext.autodoc", "sphinx.ext.viewcode"} & set(settings["extensions"])
