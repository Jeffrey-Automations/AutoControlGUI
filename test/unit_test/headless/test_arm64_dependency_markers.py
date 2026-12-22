"""No dependency with a Windows arm64 wheel may be marked off that platform. No Qt.

Windows arm64 lost packages twice for want of a `win_arm64` wheel:
`opencv-python` and `je_open_cv` until opencv-python 5.1.0.95, `cryptography`
until 51.0.0. Each carried a PEP 508 marker meanwhile, and all are unmarked
again. Marking one off now would cost that platform a working feature for
nothing, and pip would say nothing about it: the install succeeds and the
feature is missing. The windows-11-arm smoke square runs both wheels.
"""
import pathlib
import re
from typing import List

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[3]

# Present everywhere, including Windows arm64.
UNMARKED = ("pillow", "mss", "defusedxml", "opencv-python", "je_open_cv", "cryptography")

# A marker that names the platform. A Python-version marker is not one.
_PLATFORM_MARKER = re.compile(r"\b(sys_platform|platform_machine|platform_system|os_name)\b")


def _dependencies() -> List[str]:
    """Return the project's required dependencies, verbatim.

    Read with a small regex rather than `tomllib`: the dependency list is all
    this needs.
    """
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    block = re.search(r"^dependencies = \[(.*?)^\]", text, re.S | re.M)
    assert block is not None, "pyproject.toml has no top-level dependencies array"
    found: List[str] = []
    for line in block.group(1).splitlines():
        quoted = re.match(r'"([^"]+)"', line.strip())
        if quoted is not None:
            found.append(quoted.group(1))
    assert found, "parsed no dependencies; the array format must have changed"
    return found


def _requirements(name: str) -> List[str]:
    """Return every requirement string whose distribution is ``name``."""
    prefix = name.lower()
    return [
        text for text in _dependencies()
        if text.lower().split(";")[0].strip()
        .replace("_", "-").startswith(prefix.replace("_", "-"))
    ]


@pytest.mark.parametrize("name", UNMARKED)
def test_the_available_wheels_are_not_marked_off_anything(name: str) -> None:
    """Each of these installs on Windows arm64 and carries no platform marker.

    A requirement may be split by Python version, but no line may depend on
    the platform.
    """
    requirements = _requirements(name)
    assert requirements, f"{name} is missing from the dependencies"
    for requirement in requirements:
        marker = requirement.split(";", 1)[1] if ";" in requirement else ""
        assert not _PLATFORM_MARKER.search(marker), (
            f"{name} was marked off a platform ({requirement!r}), but it "
            f"publishes a win_arm64 wheel. Marking it "
            f"costs that platform a working feature for nothing."
        )


def test_a_platform_marker_on_an_unmarked_package_is_caught() -> None:
    """The check above sees platform names and lets Python versions through."""
    assert _PLATFORM_MARKER.search("sys_platform != 'win32' or platform_machine != 'ARM64'")
    assert _PLATFORM_MARKER.search("platform_system=='Darwin'")
    assert not _PLATFORM_MARKER.search("python_version >= '3.11'")
