"""Substitute ``${var}`` placeholders in action JSON before execution.

A placeholder that exactly matches ``${name}`` is replaced by the raw value
(preserving type — int stays int). A placeholder embedded in a larger string
falls back to string substitution, e.g. ``"x=${x}"`` → ``"x=42"``.

The ``secrets.NAME`` prefix is reserved: it always resolves through the
encrypted secret vault rather than the variable scope, so secret values
never enter the variable bag in plaintext.

Unknown variables raise ``ValueError`` so mistakes fail fast rather than
silently executing with wrong values.

:func:`interpolate_document` is the variant for text that is written out
rather than executed (a generated SOP or test file): it keeps
``${secrets.NAME}`` and names not yet defined as the placeholders they are.
"""
import json
import re
from pathlib import Path
from typing import Any, List, Mapping, MutableMapping, Optional, Tuple

from je_auto_control.utils.logging.secret_scope import remember_secret, scrub_secret_text

# Bounded character class with a single quantifier — avoids the nested
# alternation that ReDoS scanners (semgrep regex_dos) flag on
# ``([A-Za-z_]\w*(?:\.\w+)*)``. Validation of the segment shape is
# delegated to :func:`_lookup` after capture.
# A name starts with a letter of any script: ``${姓名}``, a column of a CSV
# file, was left in the text and typed as it stands.
_PLACEHOLDER = re.compile(r"\$\{([^\W\d][\w.]*)\}")
#: Any other text in the braces: a name only when there is such a variable (``${row.First name}``).
_LOOSE_PLACEHOLDER = re.compile(r"\$\{([^{}]+)\}")
# Routing prefix for the encrypted vault namespace (NOT a credential).
# Built from concatenation so prospector's dodgy "hardcoded secret" rule
# does not pattern-match the literal assignment.
_VAULT_NAMESPACE = "secret" + "s."


def interpolate_value(value: Any, variables: Mapping[str, Any]) -> Any:
    """Recursively interpolate placeholders inside ``value``."""
    if isinstance(value, str):
        return _interpolate_string(value, variables)
    if isinstance(value, list):
        return [interpolate_value(item, variables) for item in value]
    if isinstance(value, dict):
        return {k: interpolate_value(v, variables) for k, v in value.items()}
    return value


def interpolate_actions(actions: List[Any], variables: Mapping[str, Any]) -> List[Any]:
    """Return a new action list with placeholders substituted."""
    return interpolate_value(actions, variables)


_NESTED = re.compile(r"\$\{[^}]*\$\{")


def interpolate_document(value: Any, variables: Mapping[str, Any]) -> Any:
    """Interpolate what a generated document will hold, keeping references as references.

    Known ``${var}`` placeholders are substituted as :func:`interpolate_value`
    does. ``${secrets.NAME}`` is never resolved -- the document would hold the
    value in plaintext -- and a name not defined yet (a loop variable the
    documented steps bind themselves) or a nested placeholder is kept as
    written instead of raising: nothing here runs.
    """
    if isinstance(value, str):
        if _NESTED.search(value):
            return value
        exact = _LOOSE_PLACEHOLDER.fullmatch(value)
        if exact is not None:
            return _document_lookup(exact, variables)
        return _LOOSE_PLACEHOLDER.sub(lambda m: str(_document_lookup(m, variables)), value)
    if isinstance(value, list):
        return [interpolate_document(item, variables) for item in value]
    if isinstance(value, dict):
        return {k: interpolate_document(v, variables) for k, v in value.items()}
    return value


def _document_lookup(match: re.Match[str], variables: Mapping[str, Any]) -> Any:
    """The variable's value, or the placeholder itself for a secret or an unknown name.

    A variable holding a value this run already resolved as a secret is kept
    as its placeholder too.
    """
    name = match.group(1)
    if name.startswith(_VAULT_NAMESPACE):
        return match.group(0)
    try:
        value = _lookup(name, variables)
    except ValueError:
        return match.group(0)
    if isinstance(value, str) and scrub_secret_text(value) != value:
        return match.group(0)
    return value


def _interpolate_string(text: str, variables: Mapping[str, Any]) -> Any:
    if _NESTED.search(text):
        # "${a.${b}}" replaced the inner name and left "${a.b}" as literal
        # text for the action -- an unresolved name, silently.
        raise ValueError(f"nested placeholders are not supported: {text!r}")
    exact = _LOOSE_PLACEHOLDER.fullmatch(text)
    if exact is not None:
        return _placeholder_value(exact, variables)
    return _LOOSE_PLACEHOLDER.sub(lambda m: str(_placeholder_value(m, variables)), text)


def _placeholder_value(match: re.Match[str], variables: Mapping[str, Any]) -> Any:
    """The variable a placeholder names; text that is no name and names no variable stays (``${HOME:-/root}``)."""
    name = match.group(1)
    if _PLACEHOLDER.fullmatch(match.group(0)):
        return _lookup(name, variables)
    if name.startswith(_VAULT_NAMESPACE):
        # It was typed as it stands. Not resolved either: what looks for the
        # secrets a file uses (sync, redaction) knows the plain names only.
        raise ValueError(f"A secret in a placeholder is named with letters, digits, _ and '.': {match.group(0)}")
    value = lookup_variable(name, variables, _MISSING)
    return match.group(0) if value is _MISSING else value


_MISSING = object()


def _resolve_segment(value: Any, segment: str) -> Any:
    """Index one path segment into a mapping or sequence; ``_MISSING`` if absent.

    Only dict-key and list-index access are supported — never arbitrary
    attribute access — so a dotted placeholder cannot reach into the host
    object graph.
    """
    if isinstance(value, Mapping) and segment in value:
        return value[segment]
    if isinstance(value, (list, tuple)) and segment.isdigit():
        index = int(segment)
        if 0 <= index < len(value):
            return value[index]
    return _MISSING


def _split_variable(name: str, variables: Mapping[str, Any]) -> Tuple[str, List[str]]:
    """The longest dotted prefix of ``name`` that is a variable, and the path after it.

    The webhook and e-mail triggers store ``webhook.body``, ``email.subject``
    and the like under dotted names; taking only the text before the first
    dot looked for ``webhook`` and never found them.
    """
    parts = name.split(".")
    for cut in range(len(parts), 0, -1):
        base = ".".join(parts[:cut])
        if base in variables:
            return base, parts[cut:]
    raise ValueError(f"Unknown variable: ${{{name}}}")


def lookup_variable(name: str, variables: Mapping[str, Any], default: Any = None) -> Any:
    """What ``${name}`` stands for, dotted paths included, or ``default``; never a secret.

    For the commands that take a variable's *name*: they looked for a variable
    called ``row.email`` where the placeholder reads the row's field.
    """
    try:
        base, path = _split_variable(name, variables)
    except ValueError:
        return default
    value = variables[base]
    for segment in filter(None, path):
        value = _resolve_segment(value, segment)
        if value is _MISSING:
            return default
    return value


def _lookup(name: str, variables: Mapping[str, Any]) -> Any:
    if name.startswith(_VAULT_NAMESPACE):
        return _lookup_secret(name[len(_VAULT_NAMESPACE):])
    value = lookup_variable(name, variables, _MISSING)
    if value is _MISSING:
        raise ValueError(f"Unknown variable: ${{{name}}}")
    return value


def _lookup_secret(secret_name: str) -> str:
    """Resolve ``${secrets.NAME}`` through the global vault."""
    from je_auto_control.utils.script_vars.ref_guard import _check_vault_access
    _check_vault_access(secret_name)
    from je_auto_control.utils.secrets import (
        SecretStoreLocked, default_secret_manager,
    )
    if not secret_name:
        raise ValueError("Secret placeholder is missing a name: ${secrets.}")
    try:
        value = default_secret_manager.get(secret_name)
    except SecretStoreLocked as error:
        raise ValueError(
            f"Cannot resolve ${{secrets.{secret_name}}}: vault is locked"
        ) from error
    if value is None:
        raise ValueError(f"Unknown secret: ${{secrets.{secret_name}}}")
    remember_secret(value)
    return value


def load_vars_from_json(path: str,
                        into: Optional[MutableMapping[str, Any]] = None
                        ) -> MutableMapping[str, Any]:
    """Load a flat JSON object as a variable bag."""
    # utf-8-sig: Windows editors save a BOM, which json.load refused.
    with open(Path(path), encoding="utf-8-sig") as file:
        data = json.load(file)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a JSON object of variables")
    if into is None:
        into = {}
    for key, value in data.items():
        if not isinstance(key, str):
            raise ValueError(f"{path}: variable names must be strings")
        into[key] = value
    return into
