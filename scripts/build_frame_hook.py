"""Build the background desktop's frame hook (``ac_frame_hook_x64.dll``) and Vulkan layer
(``ac_vk_layer_x64.dll``) from their C sources with MSVC.

Run on Windows with Visual Studio (or its Build Tools) and the C++ workload installed:

    python scripts/build_frame_hook.py

The libraries are written next to their sources, in ``je_auto_control/utils/background_desktop/native/``,
and shipped with the package from there.
"""
import os
import subprocess  # nosec B404  # reason: runs vswhere and MSVC from fixed argv lists
import sys
import tempfile
from pathlib import Path
from typing import List

NATIVE = Path(__file__).resolve().parents[1] / "je_auto_control" / "utils" / "background_desktop" / "native"
SOURCE = NATIVE / "ac_frame_hook.c"
TARGET = NATIVE / "ac_frame_hook_x64.dll"
LAYER_SOURCE = NATIVE / "ac_vk_layer.c"
LAYER_TARGET = NATIVE / "ac_vk_layer_x64.dll"
VSWHERE = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / \
    "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
MINHOOK = NATIVE / "minhook" / "src"
MINHOOK_SOURCES = [MINHOOK / "buffer.c", MINHOOK / "hook.c", MINHOOK / "trampoline.c", MINHOOK / "hde" / "hde64.c"]
LIBRARIES = ["user32.lib", "gdi32.lib", "opengl32.lib", "d3d11.lib", "dxgi.lib", "dxguid.lib", "kernel32.lib"]
LAYER_LIBRARIES = ["user32.lib", "kernel32.lib"]
#: The layer's entry points, exported by name (vk_layer.h declares one of them without dllexport).
LAYER_EXPORTS = ["vkNegotiateLoaderLayerInterfaceVersion", "vkGetInstanceProcAddr", "vkGetDeviceProcAddr"]
VULKAN_HEADERS = NATIVE / "vulkan" / "include"
#: Our own sources: every warning is an error. 4201 (nameless unions) comes from the SDK's D3D headers.
STRICT = "/nologo /O2 /W4 /WX /wd4201 /GS /guard:cf /DUNICODE /D_UNICODE"
LINK = "/link /DYNAMICBASE /NXCOMPAT /GUARD:CF"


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


def _folder(path: Path) -> str:
    """A folder for /Fo, spelled with forward slashes so its closing slash escapes no quote."""
    path.mkdir(parents=True, exist_ok=True)
    return f'"{path.as_posix()}/"'


def _commands(work: Path) -> List[str]:
    """The compiler and linker steps, in order."""
    minhook = " ".join(f'"{source}"' for source in MINHOOK_SOURCES)
    objects = work / "minhook"
    return [
        # MinHook is built as it comes, at its own warning level.
        f"cl /nologo /c /O2 /W3 /GS /guard:cf {minhook} /Fo{_folder(objects)}",
        f'cl /LD {STRICT} "{SOURCE}" "{objects.as_posix()}/*.obj" /Fo{_folder(work / "hook")} /Fe"{TARGET}" {LINK}'
        f' /IMPLIB:"{(work / "ac_frame_hook.lib").as_posix()}" {" ".join(LIBRARIES)}',
        f'cl /LD {STRICT} /I"{VULKAN_HEADERS.as_posix()}" "{LAYER_SOURCE}" /Fo{_folder(work / "layer")}'
        f' /Fe"{LAYER_TARGET}" {LINK} /IMPLIB:"{(work / "ac_vk_layer.lib").as_posix()}"'
        f' {" ".join(f"/EXPORT:{name}" for name in LAYER_EXPORTS)} {" ".join(LAYER_LIBRARIES)}',
    ]


def main() -> int:
    """Compile the frame hook and the Vulkan layer; return the compiler's exit code."""
    with tempfile.TemporaryDirectory() as work:
        steps = " && ".join([f'call "{_vcvars()}" >nul', *_commands(Path(work))])
        batch = Path(work) / "build.cmd"
        batch.write_text(f"@echo off\r\n{steps}\r\n", encoding="utf-8")
        # vcvars runs vswhere by name: let it find the installer's copy.
        environment = {**os.environ, "PATH": f"{os.environ.get('PATH', '')};{VSWHERE.parent}"}
        result = subprocess.run(["cmd.exe", "/d", "/c", str(batch)],  # nosec B603 B607  # reason: our own batch
                                check=False, env=environment)
    if result.returncode == 0:
        for built in (TARGET, LAYER_TARGET):
            print(f"built {built} ({built.stat().st_size} bytes)")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
