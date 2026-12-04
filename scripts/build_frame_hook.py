"""Build the background desktop's frame hook (``ac_frame_hook_<arch>.dll``) and Vulkan layer
(``ac_vk_layer_<arch>.dll``) for x64, x86 and ARM64 from their C sources with MSVC.

Run on Windows with Visual Studio (or its Build Tools) and the C++ workload installed (with the ARM64 build
tools for the ARM64 libraries, which are cross-compiled):

    python scripts/build_frame_hook.py
    python scripts/build_frame_hook.py --portable-x64 DIR   # test build, see below

The libraries are written next to their sources, in ``je_auto_control/utils/background_desktop/native/``,
and shipped with the package from there. x64 and x86 hook through MinHook; ARM64, which MinHook does not
support, through virtual tables and import tables (``ac_hook_portable.c``). ``--portable-x64 DIR`` builds
an x64 frame hook on that portable backend into DIR, so the backend ARM64 uses can be run and tested here.
"""
import os
import subprocess  # nosec B404  # reason: runs vswhere and MSVC from fixed argv lists
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

NATIVE = Path(__file__).resolve().parents[1] / "je_auto_control" / "utils" / "background_desktop" / "native"
VSWHERE = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / \
    "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
MINHOOK = NATIVE / "minhook" / "src"
VULKAN_HEADERS = NATIVE / "vulkan" / "include"
HOOK_SOURCES = [NATIVE / "ac_frame_hook.c", NATIVE / "ac_frame_d3d9.c", NATIVE / "ac_frame_d3d9ex.c",
                NATIVE / "ac_frame_convert.c"]
LAYER_SOURCES = [NATIVE / "ac_vk_layer.c", NATIVE / "ac_frame_convert.c"]
#: No GPU library is linked: the frame hook loads into every program a session launches and must bring
#: none of them; it takes their functions from the program's own modules (gdi32 comes with user32).
LIBRARIES = ["user32.lib", "gdi32.lib", "dxguid.lib", "kernel32.lib"]
LAYER_LIBRARIES = ["user32.lib", "kernel32.lib"]
#: Our own sources: every warning is an error. 4201 (nameless unions) comes from the SDK's D3D headers.
STRICT = "/nologo /O2 /W4 /WX /wd4201 /GS /guard:cf /DUNICODE /D_UNICODE"
LINK = "/link /DYNAMICBASE /NXCOMPAT /GUARD:CF"
_X64_EXPORTS = ["vkNegotiateLoaderLayerInterfaceVersion", "vkGetInstanceProcAddr", "vkGetDeviceProcAddr"]


@dataclass(frozen=True)
class Arch:
    """One target architecture: its developer environment, its hook backend and the layer's exports."""

    name: str
    #: vcvarsall.bat's argument: the host and target toolset.
    toolset: str
    #: MinHook's disassembler, or None for the portable backend.
    disassembler: Optional[str]
    #: The layer's entry points, exported by name (vk_layer.h declares one of them without dllexport);
    #: 32-bit __stdcall symbols carry their decoration.
    exports: List[str]
    #: The Visual Studio component whose compiler it needs.
    component: str = "Microsoft.VisualStudio.Component.VC.Tools.x86.x64"


ARCHES = [
    Arch("x64", "x64", "hde64.c", _X64_EXPORTS),
    Arch("x86", "x64_x86", "hde32.c",
         ["vkNegotiateLoaderLayerInterfaceVersion=_vkNegotiateLoaderLayerInterfaceVersion@4",
          "vkGetInstanceProcAddr=_vkGetInstanceProcAddr@8", "vkGetDeviceProcAddr=_vkGetDeviceProcAddr@8"]),
    Arch("arm64", "x64_arm64", None, _X64_EXPORTS, "Microsoft.VisualStudio.Component.VC.Tools.ARM64"),
]


def hook_library(arch: str) -> Path:
    """Where the frame hook for an architecture is written."""
    return NATIVE / f"ac_frame_hook_{arch}.dll"


def layer_library(arch: str) -> Path:
    """Where the Vulkan layer for an architecture is written (ARM64's in a folder of its own, beside its
    manifest: x64 and ARM64 loaders both read library_arch "64")."""
    folder = NATIVE / "arm64" if arch == "arm64" else NATIVE
    return folder / f"ac_vk_layer_{arch}.dll"


def _installation(component: str = Arch.component) -> Optional[Path]:
    """The newest Visual Studio installation with a component, or None."""
    if not VSWHERE.exists():
        sys.exit("vswhere.exe not found: install Visual Studio or its Build Tools with the C++ workload")
    found = subprocess.run(  # nosec B603  # reason: fixed argv
        [str(VSWHERE), "-latest", "-products", "*", "-requires", component, "-property", "installationPath"],
        capture_output=True, text=True, check=True).stdout.strip()
    return Path(found) if found else None


def _vcvars(arch: str = "x64") -> str:
    """The command that sets up the developer environment for an architecture."""
    installation = _installation()
    if installation is None:
        sys.exit("no MSVC x64 toolset found")
    toolset = next(item.toolset for item in ARCHES if item.name == arch)
    return f'"{installation / "VC" / "Auxiliary" / "Build" / "vcvarsall.bat"}" {toolset}'


def _folder(path: Path) -> str:
    """A folder for /Fo, spelled with forward slashes so its closing slash escapes no quote."""
    path.mkdir(parents=True, exist_ok=True)
    return f'"{path.as_posix()}/"'


def _quoted(paths: List[Path]) -> str:
    return " ".join(f'"{path}"' for path in paths)


def _hook_steps(arch: Arch, work: Path, target: Path, portable: bool) -> List[str]:
    """Compile the frame hook on MinHook or, for ARM64 or a test build, on the portable backend."""
    if portable or arch.disassembler is None:
        return [f'cl /LD {STRICT} {_quoted([*HOOK_SOURCES, NATIVE / "ac_hook_portable.c"])}'
                f' /Fo{_folder(work / "hook")} /Fe"{target}" {LINK} /IMPLIB:"{(work / "hook.lib").as_posix()}"'
                f' {" ".join(LIBRARIES)}']
    minhook = [MINHOOK / "buffer.c", MINHOOK / "hook.c", MINHOOK / "trampoline.c", MINHOOK / "hde" / arch.disassembler]
    objects = work / "minhook"
    return [
        # MinHook is built as it comes, at its own warning level.
        f"cl /nologo /c /O2 /W3 /GS /guard:cf {_quoted(minhook)} /Fo{_folder(objects)}",
        f'cl /LD {STRICT} {_quoted([*HOOK_SOURCES, NATIVE / "ac_hook_minhook.c"])} "{objects.as_posix()}/*.obj"'
        f' /Fo{_folder(work / "hook")} /Fe"{target}" {LINK} /IMPLIB:"{(work / "hook.lib").as_posix()}"'
        f' {" ".join(LIBRARIES)}',
    ]


def _layer_steps(arch: Arch, work: Path) -> List[str]:
    return [f'cl /LD {STRICT} /I"{VULKAN_HEADERS.as_posix()}" {_quoted(LAYER_SOURCES)} /Fo{_folder(work / "layer")}'
            f' /Fe"{layer_library(arch.name)}" {LINK} /IMPLIB:"{(work / "layer.lib").as_posix()}"'
            f' {" ".join(f"/EXPORT:{name}" for name in arch.exports)} {" ".join(LAYER_LIBRARIES)}']


def _run(arch: Arch, steps: List[str]) -> int:
    with tempfile.TemporaryDirectory() as work:
        batch = Path(work) / "build.cmd"
        batch.write_text(f"@echo off\r\n{' && '.join([f'call {_vcvars(arch.name)} >nul', *steps])}\r\n",
                         encoding="utf-8")
        # vcvars runs vswhere by name: let it find the installer's copy.
        environment = {**os.environ, "PATH": f"{os.environ.get('PATH', '')};{VSWHERE.parent}"}
        return subprocess.run(["cmd.exe", "/d", "/c", str(batch)],  # nosec B603 B607  # reason: our own batch
                              check=False, env=environment).returncode


def _output_folder(text: str) -> Path:
    """A folder named on the command line, taken only inside the temporary folder or this repository."""
    folder = Path(text).resolve()
    roots = (Path(tempfile.gettempdir()).resolve(), NATIVE.parents[3])
    if not any(folder.is_relative_to(root) for root in roots):
        sys.exit(f"{folder} is outside the temporary folder and the repository")
    return folder


def build_portable_x64(folder: Path) -> Path:
    """An x64 frame hook on the portable backend, written into ``folder`` (for tests); its path."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "ac_frame_hook_x64.dll"
    with tempfile.TemporaryDirectory() as work:
        if _run(ARCHES[0], _hook_steps(ARCHES[0], Path(work), target, portable=True)) != 0:
            raise RuntimeError("the portable x64 frame hook did not compile")
    return target


def main(argv: List[str]) -> int:
    """Compile the frame hook and the Vulkan layer for every architecture; the first failing exit code."""
    if argv[:1] == ["--portable-x64"] and len(argv) == 2:
        print(f"built {build_portable_x64(_output_folder(argv[1]))}")
        return 0
    for arch in ARCHES:
        if _installation(arch.component) is None:
            print(f"skipped {arch.name}: the {arch.component} build tools are not installed")
            continue
        with tempfile.TemporaryDirectory() as work:
            code = _run(arch, [*_hook_steps(arch, Path(work), hook_library(arch.name), portable=False),
                               *_layer_steps(arch, Path(work))])
        if code != 0:
            return code
        for built in (hook_library(arch.name), layer_library(arch.name)):
            print(f"built {built} ({built.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
