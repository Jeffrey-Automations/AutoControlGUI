"""Build the background desktop's frame hook (``ac_frame_hook_<arch>.dll``) and Vulkan layer
(``ac_vk_layer_<arch>.dll``), 64-bit and 32-bit, from their C sources with MSVC.

Run on Windows with Visual Studio (or its Build Tools) and the C++ workload installed:

    python scripts/build_frame_hook.py

The libraries are written next to their sources, in ``je_auto_control/utils/background_desktop/native/``,
and shipped with the package from there.
"""
import os
import subprocess  # nosec B404  # reason: runs vswhere and MSVC from fixed argv lists
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List

NATIVE = Path(__file__).resolve().parents[1] / "je_auto_control" / "utils" / "background_desktop" / "native"
VSWHERE = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / \
    "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
MINHOOK = NATIVE / "minhook" / "src"
VULKAN_HEADERS = NATIVE / "vulkan" / "include"
HOOK_SOURCES = [NATIVE / "ac_frame_hook.c", NATIVE / "ac_frame_d3d9.c", NATIVE / "ac_frame_d3d9ex.c",
                NATIVE / "ac_frame_convert.c"]
LAYER_SOURCES = [NATIVE / "ac_vk_layer.c", NATIVE / "ac_frame_convert.c"]
#: No GPU library is linked: the frame hook loads into every program a session launches and must bring
#: none of them; it takes their functions from the program's own modules.
LIBRARIES = ["user32.lib", "dxguid.lib", "kernel32.lib"]
LAYER_LIBRARIES = ["user32.lib", "kernel32.lib"]
#: Our own sources: every warning is an error. 4201 (nameless unions) comes from the SDK's D3D headers.
STRICT = "/nologo /O2 /W4 /WX /wd4201 /GS /guard:cf /DUNICODE /D_UNICODE"
LINK = "/link /DYNAMICBASE /NXCOMPAT /GUARD:CF"


@dataclass(frozen=True)
class Arch:
    """One target architecture: its developer environment, MinHook's disassembler and the layer's exports."""

    name: str
    vcvars: str
    disassembler: str
    #: The layer's entry points, exported by name (vk_layer.h declares one of them without dllexport);
    #: 32-bit __stdcall symbols carry their decoration.
    exports: List[str]


ARCHES = [
    Arch("x64", "vcvars64.bat", "hde64.c",
         ["vkNegotiateLoaderLayerInterfaceVersion", "vkGetInstanceProcAddr", "vkGetDeviceProcAddr"]),
    Arch("x86", "vcvars32.bat", "hde32.c",
         ["vkNegotiateLoaderLayerInterfaceVersion=_vkNegotiateLoaderLayerInterfaceVersion@4",
          "vkGetInstanceProcAddr=_vkGetInstanceProcAddr@8", "vkGetDeviceProcAddr=_vkGetDeviceProcAddr@8"]),
]


def hook_library(arch: str) -> Path:
    """Where the frame hook for an architecture is written."""
    return NATIVE / f"ac_frame_hook_{arch}.dll"


def layer_library(arch: str) -> Path:
    """Where the Vulkan layer for an architecture is written."""
    return NATIVE / f"ac_vk_layer_{arch}.dll"


def _tools() -> Path:
    """The developer environment scripts' folder of the newest MSVC installed."""
    if not VSWHERE.exists():
        sys.exit("vswhere.exe not found: install Visual Studio or its Build Tools with the C++ workload")
    found = subprocess.run(  # nosec B603  # reason: fixed argv
        [str(VSWHERE), "-latest", "-products", "*", "-requires", "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
         "-property", "installationPath"], capture_output=True, text=True, check=True).stdout.strip()
    folder = Path(found) / "VC" / "Auxiliary" / "Build"
    if not found or not (folder / "vcvars64.bat").exists():
        sys.exit("no MSVC x64 toolset found")
    return folder


def _vcvars(arch: str = "x64") -> Path:
    """The developer environment script for an architecture."""
    return _tools() / next(item.vcvars for item in ARCHES if item.name == arch)


def _folder(path: Path) -> str:
    """A folder for /Fo, spelled with forward slashes so its closing slash escapes no quote."""
    path.mkdir(parents=True, exist_ok=True)
    return f'"{path.as_posix()}/"'


def _quoted(paths: List[Path]) -> str:
    return " ".join(f'"{path}"' for path in paths)


def _commands(arch: Arch, work: Path) -> List[str]:
    """The compiler and linker steps for one architecture, in order."""
    minhook = [MINHOOK / "buffer.c", MINHOOK / "hook.c", MINHOOK / "trampoline.c", MINHOOK / "hde" / arch.disassembler]
    objects = work / "minhook"
    return [
        # MinHook is built as it comes, at its own warning level.
        f"cl /nologo /c /O2 /W3 /GS /guard:cf {_quoted(minhook)} /Fo{_folder(objects)}",
        f'cl /LD {STRICT} {_quoted(HOOK_SOURCES)} "{objects.as_posix()}/*.obj" /Fo{_folder(work / "hook")}'
        f' /Fe"{hook_library(arch.name)}" {LINK} /IMPLIB:"{(work / "hook.lib").as_posix()}" {" ".join(LIBRARIES)}',
        f'cl /LD {STRICT} /I"{VULKAN_HEADERS.as_posix()}" {_quoted(LAYER_SOURCES)} /Fo{_folder(work / "layer")}'
        f' /Fe"{layer_library(arch.name)}" {LINK} /IMPLIB:"{(work / "layer.lib").as_posix()}"'
        f' {" ".join(f"/EXPORT:{name}" for name in arch.exports)} {" ".join(LAYER_LIBRARIES)}',
    ]


def _build(arch: Arch) -> int:
    with tempfile.TemporaryDirectory() as work:
        steps = " && ".join([f'call "{_vcvars(arch.name)}" >nul', *_commands(arch, Path(work))])
        batch = Path(work) / "build.cmd"
        batch.write_text(f"@echo off\r\n{steps}\r\n", encoding="utf-8")
        # vcvars runs vswhere by name: let it find the installer's copy.
        environment = {**os.environ, "PATH": f"{os.environ.get('PATH', '')};{VSWHERE.parent}"}
        return subprocess.run(["cmd.exe", "/d", "/c", str(batch)],  # nosec B603 B607  # reason: our own batch
                              check=False, env=environment).returncode


def main() -> int:
    """Compile the frame hook and the Vulkan layer for every architecture; the first failing exit code."""
    for arch in ARCHES:
        code = _build(arch)
        if code != 0:
            return code
        for built in (hook_library(arch.name), layer_library(arch.name)):
            print(f"built {built} ({built.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
