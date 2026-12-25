"""Build a small C program of the state and control page tests, or skip where there is no compiler."""
import shutil
import subprocess  # nosec B404  # reason: a found compiler and this repository's own sources
import sys
from pathlib import Path

import pytest

from je_auto_control.utils.state_page import publisher

_HEADER_FOLDER = Path(publisher.__file__).parent
_GNU_FLAGS = ["-D_DEFAULT_SOURCE", "-D_DARWIN_C_SOURCE", "-Wall", "-Wextra", "-Werror", "-O2"]


def _windows_build(source: Path, target: Path, language: str) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
    try:
        import build_frame_hook
    finally:
        sys.path.pop(0)
    if not build_frame_hook.VSWHERE.exists() or build_frame_hook._installation() is None:
        pytest.skip("no MSVC toolset here")
    arch = next(item for item in build_frame_hook.ARCHES if item.name == "x64")
    kind = "/TP /EHsc" if language == "c++" else "/TC"
    command = (f'cl /nologo /W4 /WX /O2 {kind} /I"{_HEADER_FOLDER}" "{source}" /Fo"{target.parent.as_posix()}/"'
               f' /Fe"{target}"')
    assert build_frame_hook._run(arch, [command]) == 0


def build_fixture(source: Path, work: Path, language: str = "c") -> Path:
    """The program, built in ``work`` as ``language`` (``c`` or ``c++``) with warnings as errors."""
    target = work / f"{source.stem}.exe"
    if sys.platform == "win32":
        _windows_build(source, target, language)
        return target
    names = ("c++", "g++", "clang++") if language == "c++" else ("cc", "gcc", "clang")
    compiler = next(filter(None, map(shutil.which, names)), None)
    if compiler is None:
        pytest.skip(f"no {language} compiler here")
    standard = ["-x", "c++", "-std=c++11"] if language == "c++" else ["-std=c99"]
    subprocess.run(  # nosec B603  # reason: a found compiler and this repository's own source
        [compiler, *standard, *_GNU_FLAGS, f"-I{_HEADER_FOLDER}", str(source), "-o", str(target)],
        check=True, timeout=60)
    return target
