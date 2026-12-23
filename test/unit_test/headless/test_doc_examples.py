"""The documents only show what the program has.

A reader copies an example and it has to work. These tests read every example in
the READMEs, the guides and the manual, without running any, and compare it with
the program: command names and their arguments, imports, public names, keyword
arguments, the signatures of the API reference, the environment variables of the
configuration page, and links between Markdown files.

When a test fails, either the document or the program changed alone. ``PLACEHOLDERS``
is for names an example invents; do not add a name a reader would expect to exist.
"""
import ast
import importlib
import inspect
import json
import re
import textwrap
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Set, Tuple

import pytest

import je_auto_control as ac
from je_auto_control.utils.executor.action_executor import executor

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "docs" / "source"
CONFIGURATION = [SOURCE / language / "doc" / "configuration" / "configuration_doc.rst" for language in ("Eng", "Zh")]

#: Command names that examples make up, or that belong to a design document.
PLACEHOLDERS = re.compile(
    r"AC_(?:x|name|greet|my_command|my_query|increment|windows_click\w*|fixture_\w+|service_(?:start|stop))")
#: Read by the package, but not settings: a child process of ``notify``, a hook for the tests, and the state and
#: control pages a background desktop hands to each program it launches.
NOT_SETTINGS = {"AC_NOTIFY_APP_ID", "AC_NOTIFY_MSG", "AC_NOTIFY_TITLE", "AUTOCONTROL_CONTROL_PAGE",
                "AUTOCONTROL_CONTROL_TOKEN", "AUTOCONTROL_FRAME_HOOK_DIR", "AUTOCONTROL_STATE_PAGE", "AUTOCONTROL_STATE_TOKEN",
                "AUTOCONTROL_SYNC_SECRET"}

_COMMAND = re.compile(r"\bAC_[a-z]\w*(?!\w*\*)")
_STEP = re.compile(r'\[\s*"(AC_\w+)"\s*,\s*(?=\{)')
_MD_BLOCK = re.compile(r"^```(\w+)\n(.*?)^```", re.M | re.S)
_RST_BLOCK = re.compile(
    r"^( *)(?:\.\. code-block:: (\w+)|(?!\.\. ).*::)[ ]*\n(?:[ ]+:\w+:.*\n)*\n((?:\1[ ]+.*\n|[ ]*\n)+)", re.M)
_MD_LINK = re.compile(r"\]\((?!https?:|mailto:)([^)\s]+)\)")
_ENVIRONMENT = re.compile(r"[\"']((?:JE_AUTOCONTROL|AUTOCONTROL|AC)_[A-Z0-9_]{3,})[\"']")
_ROW = re.compile(r"^   \* - ``([A-Z][A-Z0-9_]+)``$", re.M)


class Block(NamedTuple):
    """A piece of code in a document; ``language`` is empty for a plain ``::`` block."""

    where: str
    language: str
    code: str


def _documents() -> List[Path]:
    found = [ROOT / "README.md", ROOT / "docs" / "README.md", ROOT / "examples" / "README.md",
             *(ROOT / "README").glob("README_*.md"), *(ROOT / "docs" / "guides").rglob("*.md"), *SOURCE.rglob("*.rst")]
    return sorted(found)


@lru_cache(maxsize=None)
def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def _where(path: Path, position: int) -> str:
    return f"{path.relative_to(ROOT).as_posix()}:{_text(path).count(chr(10), 0, position) + 1}"


@lru_cache(maxsize=None)
def _blocks() -> Tuple[Block, ...]:
    found = []
    for path in _documents():
        text = _text(path)
        if path.suffix == ".md":
            found += [Block(_where(path, m.start()), m.group(1), m.group(2)) for m in _MD_BLOCK.finditer(text)]
        else:
            found += [Block(_where(path, m.start()), m.group(2) or "", textwrap.dedent(m.group(3)))
                      for m in _RST_BLOCK.finditer(text)]
    return tuple(found)


def _accepted(function: Any) -> Optional[Set[str]]:
    """The names a call may use, or ``None`` where the function takes anything or cannot say."""
    try:
        parameters = inspect.signature(function).parameters
    except (TypeError, ValueError):
        return None
    if any(p.kind is p.VAR_KEYWORD for p in parameters.values()):
        return None
    return set(parameters)


def test_the_examples_are_found():
    """The other tests pass on documents they cannot read, so make sure there is something to read."""
    languages = [block.language for block in _blocks()]
    assert languages.count("python") > 100
    assert languages.count("json") > 40
    assert languages.count("") > 100


def test_every_command_a_document_names_exists():
    known = executor.known_commands()
    unknown = [f"{_where(path, m.start())} {m.group()}" for path in _documents() for m in _COMMAND.finditer(_text(path))
               if m.group() not in known and not m.group().endswith("_") and not PLACEHOLDERS.fullmatch(m.group())]
    assert unknown == []


def test_every_step_uses_arguments_its_command_has():
    decoder, wrong = json.JSONDecoder(), []
    for path in _documents():
        for match in _STEP.finditer(_text(path)):
            accepted = _accepted(executor.event_dict.get(match.group(1)))
            if accepted is None:
                continue
            try:
                arguments, _ = decoder.raw_decode(_text(path), match.end())
            except ValueError:      # a Python literal, or shortened with "..."
                continue
            extra = sorted(set(arguments) - accepted)
            if extra:
                wrong.append(f"{_where(path, match.start())} {match.group(1)} has no {extra}")
    assert wrong == []


def test_every_json_example_is_json():
    broken = []
    for block in _blocks():
        if block.language == "json":
            try:
                json.loads(block.code)
            except ValueError as error:
                broken.append(f"{block.where} {error}")
    assert broken == []


# --- Python examples ------------------------------------------------------

def _python_examples() -> Iterator[Tuple[str, ast.Module]]:
    """Every block that is Python; a plain ``::`` block counts when it parses and mentions the package."""
    for block in _blocks():
        if block.language not in ("python", ""):
            continue
        try:
            tree = ast.parse(block.code)
        except SyntaxError as error:
            if block.language == "python" or re.search(r"^(?:from|import) je_auto_control", block.code, re.M):
                raise AssertionError(f"{block.where} is not Python: {error}") from error
            continue
        yield block.where, tree


def _package_imports(tree: ast.Module) -> Iterator[Tuple[Any, ast.alias]]:
    """``(module, name)`` for each ``from je_auto_control... import name``; ``None`` where an extra is missing."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or (node.module or "").split(".")[0] != "je_auto_control":
            continue
        try:
            module = importlib.import_module(str(node.module))
        except ImportError as error:
            if (getattr(error, "name", None) or "").split(".")[0] == "je_auto_control":
                raise
            continue        # aiortc, PySide6 and the like are not installed everywhere
        for alias in node.names:
            yield module, alias


def _facade_aliases(tree: ast.Module) -> Set[str]:
    """The names the facade has in an example; later examples of a page use ``ac`` without importing it again."""
    return {"ac"} | {alias.asname or alias.name for node in ast.walk(tree) if isinstance(node, ast.Import)
                     for alias in node.names if alias.name == "je_auto_control"}


def _called(node: ast.Call, names: Dict[str, Any], facade: Set[str]) -> Any:
    """The object a call is made on, when it is one of the package's own."""
    target = node.func
    if isinstance(target, ast.Name):
        return names.get(target.id)
    if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id in facade:
        return getattr(ac, target.attr, None)
    return None


def _call_problem(node: ast.Call, function: Any) -> str:
    """Why ``function`` refuses the arguments of this call, or an empty string."""
    unpacked = any(isinstance(a, ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords)
    if _accepted(function) is None or unpacked:
        return ""
    try:
        inspect.signature(function).bind(*[None] * len(node.args), **{str(k.arg): None for k in node.keywords})
    except TypeError as error:
        return f"{getattr(function, '__name__', function)}: {error}"
    return ""


def test_every_import_and_public_name_exists():
    missing = []
    for where, tree in _python_examples():
        missing += [f"{where} {module.__name__} has no {alias.name}" for module, alias in _package_imports(tree)
                    if alias.name != "*" and not hasattr(module, alias.name)]
        facade = _facade_aliases(tree)
        missing += [f"{where} je_auto_control has no {node.attr}" for node in ast.walk(tree)
                    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                    and node.value.id in facade and not hasattr(ac, node.attr)]
    assert missing == []


def test_every_call_fits_the_function():
    wrong = []
    for where, tree in _python_examples():
        names = {alias.asname or alias.name: getattr(module, alias.name, None)
                 for module, alias in _package_imports(tree)}
        facade = _facade_aliases(tree)
        for node in ast.walk(tree):
            function = _called(node, names, facade) if isinstance(node, ast.Call) else None
            problem = _call_problem(node, function) if callable(function) else ""
            if problem:
                wrong.append(f"{where} {problem}")
    assert wrong == []


# --- API reference --------------------------------------------------------

_ENTRY = re.compile(r"^ *\.\. (function|class|method):: ([\w.]+)(?:\((.*)\))?$", re.M)


def _real_parameters(function: Any) -> List[Tuple[str, Any, bool]]:
    """``(name, default, keyword only)`` of each parameter; ``...`` where there is no default."""
    return [(p.name, ... if p.default is p.empty else p.default, p.kind is p.KEYWORD_ONLY)
            for p in inspect.signature(function).parameters.values()
            if p.name != "self" and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)]


def _documented_parameters(arguments: str) -> List[Tuple[str, Any, bool]]:
    given = ast.parse(f"def documented({arguments}): ...").body[0].args  # type: ignore[attr-defined]
    positional = [*given.posonlyargs, *given.args]
    defaults = [...] * (len(positional) - len(given.defaults)) + [ast.literal_eval(d) for d in given.defaults]
    keywords = [... if d is None else ast.literal_eval(d) for d in given.kw_defaults]
    return ([(a.arg, d, False) for a, d in zip(positional, defaults)]
            + [(a.arg, d, True) for a, d in zip(given.kwonlyargs, keywords)])


def _entries() -> Iterator[Any]:
    for path in sorted((SOURCE / "API").rglob("*.rst")):
        owner: Any = None
        for match in _ENTRY.finditer(_text(path)):
            kind, name, arguments = match.groups()
            target: Any = owner if kind == "method" else ac
            for part in name.split("."):
                target = getattr(target, part, None)
            if kind == "class":
                target = target if target is not None else type(ac.package_manager)
                owner = target
            yield pytest.param(target, arguments, id=f"{path.stem}-{name}")


@pytest.mark.parametrize("target, arguments", list(_entries()))
def test_the_api_reference_shows_the_real_signature(target, arguments):
    assert target is not None, "the package has no such name"
    if arguments is not None:
        assert _documented_parameters(arguments) == _real_parameters(target)


# --- Configuration page and links -----------------------------------------

def test_the_configuration_page_lists_every_environment_variable():
    sources = [*(ROOT / "je_auto_control").rglob("*.py"), ROOT / "je_auto_control_pytest.py"]
    read = {name for path in sources
            for name in _ENVIRONMENT.findall(path.read_text(encoding="utf-8"))} - NOT_SETTINGS
    for page in CONFIGURATION:
        listed = _ROW.findall(_text(page))
        assert len(listed) == len(set(listed)), f"{page.parts[-4]}: a variable has two rows"
        assert read - set(listed) == set(), f"{page.parts[-4]}: read by the package and not on the page"
        assert set(listed) - read == {"TESSERACT_CMD"}, f"{page.parts[-4]}: on the page and read by nothing"


def _anchor(heading: str) -> str:
    return re.sub(r"[^\w\- ]", "", heading.replace("`", "").strip().lower()).replace(" ", "-")


def _link_problem(path: Path, link: str) -> str:
    name, _, anchor = link.partition("#")
    target = path.parent / name if name else path
    if not target.exists():
        return "no such file"
    if anchor and target.suffix == ".md":
        headings = re.findall(r"^#+ (.*)$", target.read_text(encoding="utf-8"), re.M)
        return "" if anchor in map(_anchor, headings) else "no such heading"
    return ""


def test_links_between_markdown_files_lead_somewhere():
    broken = []
    for path in _documents():
        if path.suffix != ".md":
            continue
        for match in _MD_LINK.finditer(re.sub(r"```.*?```", "", _text(path), flags=re.S)):
            problem = _link_problem(path, match.group(1))
            if problem:
                broken.append(f"{path.relative_to(ROOT).as_posix()} {match.group(1)}: {problem}")
    assert broken == []
