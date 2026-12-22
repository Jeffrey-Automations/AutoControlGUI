# Configuration file for the Sphinx documentation builder.
#
# For the full list of built-in configuration values, see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

import re
import tomllib
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]

# -- Project information -----------------------------------------------------

project = 'AutoControl'
copyright = '2020 ~ Now, JE-Chen'  # noqa: A001  # pylint: disable=redefined-builtin  # reason: Sphinx-required name
author = 'JE-Chen'
release = tomllib.loads((REPOSITORY / 'pyproject.toml').read_text(encoding='utf-8'))['project']['version']

# -- General configuration ---------------------------------------------------

extensions = [
    'sphinx.ext.autosectionlabel',
]

autosectionlabel_prefix_document = True

templates_path = ['_templates']
exclude_patterns = []

# -- Options for HTML output -------------------------------------------------

html_theme = 'sphinx_rtd_theme'

html_theme_options = {
    'navigation_depth': 4,
    'collapse_navigation': False,
    'sticky_navigation': True,
    'includehidden': True,
    'titles_only': False,
}

html_static_path = ['_static']
html_css_files = ['tables.css']

# -- Options for language ----------------------------------------------------

language = 'en'
locale_dirs = ['locale/']
gettext_compact = False

# -- Chinese text ------------------------------------------------------------

#: A line break in the source between two Chinese characters or full-width marks.
_CJK = '\u3000-\u303f\u4e00-\u9fff\uff00-\uffef'
_CJK_BREAK = re.compile(f'(?<=[{_CJK}])\n(?=[{_CJK}])')


def _join_chinese_lines(_app, doctree):
    """Drop such a line break: HTML shows it as a space, which Chinese does not have."""
    from docutils import nodes      # Sphinx brings it; reading this file for its settings must not need it
    texts = list(doctree.findall(nodes.Text))       # found first: replacing one ends a search still under way
    for text in texts:
        joined = _CJK_BREAK.sub('', text)
        if joined != text and not isinstance(text.parent, nodes.FixedTextElement):
            text.parent.replace(text, nodes.Text(joined))


def setup(app):
    """Connect the change above."""
    app.connect('doctree-read', _join_chinese_lines)
    return {'parallel_read_safe': True}
