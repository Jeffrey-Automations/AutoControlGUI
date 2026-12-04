"""Build the background desktop's frame hook (``ac_frame_hook_x64.dll``) from its C source with MSVC.

Run on Windows with Visual Studio (or its Build Tools) and the C++ workload installed:

    python scripts/build_frame_hook.py

The library is written next to its source, in ``je_auto_control/utils/background_desktop/native/``,
and shipped with the package from there.
"""
import os
import subprocess  # nosec B404  # reason: runs vswhere and MSVC from fixed argv lists
import sys
import tempfile
from pathlib import Path

NATIVE = Path(__file__).resolve().parents[1] / "je_auto_control" / "utils" / "background_desktop" / "native"
SOURCE = NATIVE / "ac_frame_hook.c"
TARGET = NATIVE / "ac_frame_hook_x64.dll"
VSWHERE = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / \
    "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
MINHOOK = NATIVE / "minhook" / "src"
MINHOOK_SOURCES = [MINHOOK / "buffer.c", MINHOOK / "hook.c", MINHOOK / "trampoline.c", MINHOOK / "hde" / "hde64.c"]
LIBRARIES = ["user32.lib", "gdi32.lib", "opengl32.lib", "d3d11.lib", "dxgi.lib", "dxguid.lib", "kernel32.lib"]


def _vcvars() -> Path:
    """The x64 developer environment script of the newest MSVC installed."""
    if not VSWHERE.exists():
        sys.exit("vswhere.exe not found: install Visual Studio or its Build Tools with the C++ workload")
    found = subprocess.run(  # nosec B603  # reason: fixed argv
        [str(VSWHERE), "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
         "-property", "installationPath"], capture_output=True, text=True, check=True).stdout.strip()
    script = Path(found) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
    if not found or not script.exists():
        sys.exit("no MSVC x64 toolset found")
    return script


def main() -> int:
    """Compile the frame hook; return the compiler's exit code."""
    with tempfile.TemporaryDirectory() as work:
        minhook = " ".join(f'"{source}"' for source in MINHOOK_SOURCES)
        command = (f'call "{_vcvars()}" >nul'
                   # MinHook is built as it comes, at its own warning level.
                   f' && cl /nologo /c /O2 /W3 /GS /guard:cf {minhook} /Fo"{work}\\\\"'
                   f' && cl /nologo /LD /O2 /W4 /WX /wd4201 /GS /guard:cf /DUNICODE /D_UNICODE "{SOURCE}"'
                   f' "{work}\\*.obj" /Fo"{work}\\hook\\\\" /Fe"{TARGET}" /link /DYNAMICBASE /NXCOMPAT /GUARD:CF'
                   f' /IMPLIB:"{work}\\ac_frame_hook.lib" {" ".join(LIBRARIES)}')
        (Path(work) / "hook").mkdir()
        batch = Path(work) / "build.cmd"
        batch.write_text(f"@echo off\r\n{command}\r\n", encoding="utf-8")
        # vcvars runs vswhere by name: let it find the installer's copy.
        environment = {**os.environ, "PATH": f"{os.environ.get('PATH', '')};{VSWHERE.parent}"}
        result = subprocess.run(["cmd.exe", "/d", "/c", str(batch)],  # nosec B603 B607  # reason: our own batch
                                check=False, env=environment)
    if result.returncode == 0:
        print(f"built {TARGET} ({TARGET.stat().st_size} bytes)")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
