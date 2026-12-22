"""Parse and format numbers, currency, and dates the way a locale writes them.

Text scraped from a localized UI or OCR rarely matches Python's ``float()``:
``"1.234,56"`` is twelve-hundred in ``de_DE`` but malformed to ``float``. These
helpers parse such strings (and format values back) using **Babel**'s CLDR data,
so flows can read and assert on numbers/currency/dates across locales.

``babel`` is an **optional** dependency (``pip install je_auto_control[locale]``);
it is imported lazily, so the package stays importable without it and the
functions raise a clear error only when actually called without Babel installed.
Imports no ``PySide6``.
"""
import datetime
from typing import Any


def _numbers() -> Any:
    try:
        from babel import numbers
    except ImportError as error:  # pragma: no cover - exercised without babel
        raise RuntimeError(
            "locale parsing requires Babel: pip install "
            "je_auto_control[locale]") from error
    return numbers


#: Characters a locale may group digits with that text from a screen or OCR has as another one.
_SPACES, _APOSTROPHES = " \u00a0\u2009\u202f", "'\u2019"


def _grouped(text: str, locale: str) -> str:
    """``text`` with the locale's own grouping character where a look-alike stands.

    CLDR groups French digits with U+202F and Swedish ones with U+00A0; the
    plain space OCR gives for both was refused.
    """
    symbol = _numbers().get_group_symbol(locale)
    text = str(text).strip(_SPACES).replace("\u2212", "-")     # the typographic minus sign
    for alike in (_SPACES, _APOSTROPHES):
        if symbol in alike:
            return "".join(symbol if char in alike else char for char in text)
    return text


def parse_decimal(text: str, locale: str = "en_US") -> float:
    """Parse a locale-formatted decimal string into a ``float``.

    Grouping separators must sit where the locale puts them: "1,5" in
    en_US is refused (ValueError) instead of read as 15. Any kind of space
    is taken for the one the locale groups with.
    """
    return float(_numbers().parse_decimal(_grouped(text, locale), locale=locale, strict=True))


def parse_number(text: str, locale: str = "en_US") -> int:
    """Parse a locale-formatted integer string into an ``int``.

    A fractional value is refused (ValueError) rather than truncated:
    "1.5" used to come back as 1.
    """
    value = _numbers().parse_decimal(_grouped(text, locale), locale=locale, strict=True)
    # "Infinity" parses, and int() of it raised OverflowError.
    if not value.is_finite() or value != value.to_integral_value():
        raise ValueError(f"{text!r} is not an integer")
    return int(value)


def format_decimal(value: int | float, locale: str = "en_US") -> str:
    """Format a number the way ``locale`` writes decimals."""
    return _numbers().format_decimal(value, locale=locale)


def format_currency(value: int | float, currency: str,
                    locale: str = "en_US") -> str:
    """Format ``value`` as ``currency`` (ISO 4217) for ``locale``."""
    return _numbers().format_currency(value, currency, locale=locale)


def format_date(value: str | datetime.date, locale: str = "en_US",
                fmt: str = "medium") -> str:
    """Format a date (or ISO ``YYYY-MM-DD`` string) for ``locale``."""
    try:
        from babel.dates import format_date as _format_date
    except ImportError as error:  # pragma: no cover - exercised without babel
        raise RuntimeError(
            "locale formatting requires Babel: pip install "
            "je_auto_control[locale]") from error
    date_value = (datetime.date.fromisoformat(value)
                  if isinstance(value, str) else value)
    return _format_date(date_value, format=fmt, locale=locale)
