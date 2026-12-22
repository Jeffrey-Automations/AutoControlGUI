"""The portable hook backend (what ARM64 ships) while the program loads and frees modules (Windows only).

It used to walk every module's imports from its own thread on every load, and
ended the program it was in: by reading a module just freed, or by writing to
a page the loader had just made read-only again. No Qt, no GPU, no window.
"""
import os
import platform
import subprocess  # nosec B404  # reason: compiles and runs the stress program from fixed arguments
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the frame hook is a Windows feature")

_SOURCE = Path(__file__).resolve().parent / "gpu_targets" / "hook_stress.c"
_NATIVE = "arm64" if platform.machine().upper() == "ARM64" else "x64"
_SECONDS = "3"
_AT_ONCE = 3


@pytest.fixture(scope="module")
def stress_program(tmp_path_factory):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
    try:
        import build_frame_hook as build
    finally:
        sys.path.pop(0)
    if not build.VSWHERE.exists():
        pytest.skip("MSVC is not installed")
    folder = tmp_path_factory.mktemp("hook_stress")
    program = folder / "hook_stress.exe"
    batch = folder / "build.cmd"
    batch.write_text(f'@echo off\r\ncall {build._vcvars(_NATIVE)} >nul && cl /nologo /O2 /W3 /I"{build.NATIVE}" '
                     f'"{_SOURCE}" /Fo"{folder.as_posix()}/" /Fe"{program}" /link user32.lib kernel32.lib\r\n',
                     encoding="utf-8")
    environment = {**os.environ, "PATH": f"{os.environ.get('PATH', '')};{build.VSWHERE.parent}"}
    built = subprocess.run(["cmd.exe", "/d", "/c", str(batch)], capture_output=True,  # nosec B603 B607
                           text=True, errors="replace", env=environment, timeout=300, check=False)
    if built.returncode != 0:
        pytest.skip(f"the stress program did not compile: {(built.stdout + built.stderr)[-600:]}")
    return program


def test_modules_coming_and_going_do_not_crash_the_program(stress_program):
    running = [subprocess.Popen([str(stress_program), _SECONDS],  # nosec B603
                                stdout=subprocess.PIPE, text=True, errors="replace") for _ in range(_AT_ONCE)]
    results = [(process.communicate(timeout=60)[0].strip(), process.returncode) for process in running]
    assert [code for _said, code in results] == [0] * _AT_ONCE, results
