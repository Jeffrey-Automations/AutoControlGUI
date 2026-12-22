"""Headless read/write for Office documents (Excel / Word / PowerPoint).

A top automation need is reading and writing spreadsheets and documents
without driving the GUI. This module wraps the de-facto libraries
(``openpyxl`` / ``python-docx`` / ``python-pptx``) behind a small,
serialisable API so flows can ingest an ``.xlsx`` row-set or emit a
``.docx`` report headlessly.

Those libraries are an **optional** dependency: install them with
``pip install je_auto_control[office]``. Each function raises a clear
:class:`RuntimeError` when the backing library is missing, so the core
package stays lean and import-time stays Qt-free / dependency-free.
"""
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List

from je_auto_control.utils.exception.exceptions import AutoControlActionException

_HINT = "pip install je_auto_control[office]"


def _openpyxl() -> Any:
    """Import openpyxl (optional Excel backend) or raise a helpful error."""
    try:
        import openpyxl
    except ImportError as error:
        raise RuntimeError(f"Excel I/O requires openpyxl ({_HINT}).") from error
    return openpyxl


def _docx() -> Any:
    """Import python-docx (optional Word backend) or raise a helpful error."""
    try:
        import docx
    except ImportError as error:
        raise RuntimeError(
            f"Word I/O requires python-docx ({_HINT}).") from error
    return docx


def _pptx() -> Any:
    """Import python-pptx (optional PPT backend) or raise a helpful error."""
    try:
        import pptx
    except ImportError as error:
        raise RuntimeError(
            f"PowerPoint I/O requires python-pptx ({_HINT}).") from error
    return pptx


def _existing(path: str) -> Path:
    resolved = Path(path).expanduser()
    if not resolved.is_file():
        raise FileNotFoundError(f"no such file: {resolved}")
    return resolved


def _opened(kind: str, path: str, loader: Any) -> Any:
    """``loader(existing path)``, with the library's errors as the action family.

    A CSV saved as .xlsx, or any file that is not the format, raised
    ``zipfile.BadZipFile`` or python-docx's ``PackageNotFoundError`` --
    ``Exception`` subclasses only -- and aborted the whole script.
    """
    existing = str(_existing(path))
    try:
        return loader(existing)
    except OSError:
        raise
    except Exception as error:  # noqa: BLE001  # reason: openpyxl / python-docx / python-pptx errors derive from Exception only; re-raised as the action family
        raise AutoControlActionException(f"cannot read {kind} {existing}: {error}") from error


# Errors the executor contains as they are (a missing sheet is a KeyError).
_CONTAINED = (OSError, LookupError, RuntimeError, ValueError, TypeError, AttributeError)


@contextmanager
def _as_action_errors(what: str) -> Iterator[None]:
    """Raise the library's own errors as the action family, as :func:`_opened` does.

    A read-only workbook is parsed while its rows are read (an XML
    ``ParseError`` is a ``SyntaxError``), and openpyxl's
    ``IllegalCharacterError`` for a control character is a bare ``Exception``.
    """
    try:
        yield
    except _CONTAINED:
        raise
    except Exception as error:  # noqa: BLE001  # reason: openpyxl / zipfile / XML errors derive from Exception only; re-raised as the action family
        raise AutoControlActionException(f"{what}: {error}") from error


# --- Excel (.xlsx) --------------------------------------------------------

def read_workbook(path: str, sheet: str = "") -> List[Dict[str, Any]]:
    """Read a worksheet into a list of dicts (first row supplies the keys).

    ``sheet`` defaults to the active sheet.
    """
    openpyxl = _openpyxl()
    workbook = _opened("workbook", path, lambda existing: openpyxl.load_workbook(
        filename=existing, read_only=True, data_only=True))
    try:
        with _as_action_errors(f"cannot read workbook {path}"):
            return sheet_rows(workbook[sheet] if sheet else workbook.active)
    finally:
        workbook.close()


def sheet_rows(worksheet: Any) -> List[Dict[str, Any]]:
    """A read-only worksheet's rows as dicts; the first row supplies the keys.

    The size a file declares for a sheet is only a hint, and some programs
    leave ``A1`` there: read by it, a full sheet came back empty.
    """
    worksheet.reset_dimensions()
    rows_iter = worksheet.iter_rows(values_only=True)
    header = next(rows_iter, None)
    if header is None:
        return []
    keys = [str(cell) for cell in header]
    # Without a declared size a row ends at its last cell; the rest are empty.
    return [dict(zip(keys, (*values, *([None] * (len(keys) - len(values)))))) for values in rows_iter]


def write_workbook(path: str, rows: List[Dict[str, Any]],
                   sheet: str = "Sheet1") -> str:
    """Write ``rows`` (list of dicts) to an ``.xlsx`` file; return the path.

    The columns are every key, in order of first appearance. Every value is
    written as data: a string starting with ``=`` is stored as text, not as
    a formula Excel would run when the file is opened.
    """
    openpyxl = _openpyxl()
    workbook = openpyxl.Workbook()
    worksheet = workbook.active
    worksheet.title = sheet
    rows = list(rows)
    if rows:
        # Keys missing from the first row were dropped from every row.
        keys = list(dict.fromkeys(key for row in rows for key in row))
        with _as_action_errors(f"cannot write workbook {path}"):
            _append_as_data(worksheet, 1, keys)
            for number, row in enumerate(rows, 2):
                _append_as_data(worksheet, number, [row.get(key) for key in keys])
    target = Path(path).expanduser()
    workbook.save(str(target))
    return str(target.resolve())


def _append_as_data(worksheet: Any, number: int, values: List[Any]) -> None:
    """Append row ``number``, keeping strings that look like formulas as text.

    openpyxl turns any string starting with "=" into a formula, so a scraped
    value such as ``=HYPERLINK(...)`` or ``=cmd|...`` ran in the spreadsheet.
    """
    worksheet.append(values)
    # ``worksheet.max_row`` looks at every cell written so far: per row, that
    # made 4000 rows take 9 s.
    for column, value in enumerate(values, 1):
        if isinstance(value, str) and value.startswith("="):
            worksheet.cell(number, column).data_type = "s"


# --- Word (.docx) ---------------------------------------------------------

def read_document(path: str) -> Dict[str, List[str]]:
    """Read a ``.docx`` file's paragraph texts."""
    docx = _docx()
    document = _opened("document", path, docx.Document)
    return {"paragraphs": [para.text for para in document.paragraphs]}


def write_document(path: str, paragraphs: List[str]) -> str:
    """Write ``paragraphs`` to a ``.docx`` file; return the path."""
    docx = _docx()
    document = docx.Document()
    for paragraph in paragraphs:
        document.add_paragraph(str(paragraph))
    target = Path(path).expanduser()
    document.save(str(target))
    return str(target.resolve())


# --- PowerPoint (.pptx) ---------------------------------------------------

def read_presentation(path: str) -> Dict[str, List[List[str]]]:
    """Read a ``.pptx`` file's per-slide text runs."""
    pptx = _pptx()
    presentation = _opened("presentation", path, pptx.Presentation)
    slides = []
    for slide in presentation.slides:
        slides.append([shape.text for shape in slide.shapes
                       if shape.has_text_frame and shape.text])
    return {"slides": slides}


def _add_slide(presentation: Any, layout: Any, spec: Any) -> None:
    slide = presentation.slides.add_slide(layout)
    title = spec.get("title", "") if isinstance(spec, dict) else str(spec)
    body = spec.get("body", []) if isinstance(spec, dict) else []
    if slide.shapes.title is not None:
        slide.shapes.title.text = str(title)
    if body:
        frame = slide.placeholders[1].text_frame
        frame.text = str(body[0])
        for line in body[1:]:
            frame.add_paragraph().text = str(line)


def write_presentation(path: str, slides: List[Any]) -> str:
    """Write ``slides`` (each ``{title, body:[...]}``) to a ``.pptx`` file."""
    pptx = _pptx()
    presentation = pptx.Presentation()
    layout = presentation.slide_layouts[1]   # "Title and Content"
    for spec in slides:
        _add_slide(presentation, layout, spec)
    target = Path(path).expanduser()
    presentation.save(str(target))
    return str(target.resolve())
