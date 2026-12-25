"""Start a virtual environment's Python without its launcher.

On Windows ``Scripts\\python.exe`` of a virtual environment is a small launcher: it starts the base interpreter as
a child and drops how its own first window was to be shown. An off-screen program started through it appeared on
the user's screen for about a tenth of a second, and the process id it was launched under was the launcher's.
``multiprocessing`` starts the base interpreter itself and names the environment in ``__PYVENV_LAUNCHER__``; so
does this.
"""
import ntpath
import os
from typing import Dict, List, Mapping, Optional, Tuple

_CONFIG = "pyvenv.cfg"
_VARIABLE = "__PYVENV_LAUNCHER__"
#: A configuration is a few hundred bytes; no more than this is read of a file by that name.
_CONFIG_LIMIT = 65536


def _settings(program: str) -> Dict[str, str]:
    """The ``pyvenv.cfg`` beside a program or one folder above it, as the launcher looks for it; empty if none."""
    folder = os.path.dirname(os.path.abspath(program))
    for place in (folder, os.path.dirname(folder)):
        try:
            with open(os.path.join(place, _CONFIG), encoding="utf-8", errors="replace") as file:
                lines = file.read(_CONFIG_LIMIT).splitlines()
        except OSError:
            continue
        pairs = (line.partition("=") for line in lines)
        return {name.strip().lower(): value.strip() for name, sign, value in pairs if sign}
    return {}


def _is_an_interpreter(program: str) -> bool:
    name = ntpath.basename(program).lower()
    return name.startswith("python") and name.endswith(".exe") and os.path.isfile(program)


def _named_base(settings: Mapping[str, str]) -> str:
    """The base interpreter a configuration names, else the one in the folder it calls home."""
    named = settings.get("base-executable") or settings.get("executable") or ""
    return named if os.path.isfile(named) else os.path.join(settings["home"], "python.exe")


def _base_interpreter(program: str) -> Optional[str]:
    """The interpreter a virtual environment's ``python.exe`` or ``pythonw.exe`` starts; ``None`` if it is no such."""
    settings = _settings(program) if _is_an_interpreter(program) else {}
    if not settings.get("home") or settings.get("implementation", "cpython").lower() != "cpython":
        return None
    base = _named_base(settings)
    folder, name = os.path.split(base)
    if ntpath.basename(program).lower().startswith("pythonw") and not name.lower().startswith("pythonw"):
        base = os.path.join(folder, name.lower().replace("python", "pythonw", 1))
    return base if os.path.isfile(base) else None


def direct(argv: List[str], extra_env: Mapping[str, str], needed: bool) -> Tuple[List[str], Mapping[str, str]]:
    """``argv`` and its extra environment with a virtual environment's launcher left out, where that is ``needed``.

    Any other program, and an environment whose base interpreter is not where it says, is started as asked for.
    """
    base = _base_interpreter(argv[0]) if needed and argv and os.path.dirname(argv[0]) else None
    if base is None:
        return argv, extra_env
    return [base, *argv[1:]], {**extra_env, _VARIABLE: os.path.abspath(argv[0])}
