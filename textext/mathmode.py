"""
Automatic math-mode wrapping for TexText (textext-improved addition).

Lets the user type a formula without the surrounding ``$...$``. The text the
user typed is what gets stored in the node; the delimiters are added only at
compile time, and only when the text contains no math delimiters of its own.

Pure module: imports nothing from inkex or gi, so it can be unit-tested.
"""

import re

MATH_MODES = ["off", "inline", "display"]
DEFAULT_MATH_MODE = "inline"

# Environments that only work inside math mode, so the text still needs its $...$.
_INNER_MATH = ("array", "subarray", "aligned", "alignedat", "gathered", "multlined",
               "matrix", "pmatrix", "bmatrix", "Bmatrix", "vmatrix", "Vmatrix",
               "smallmatrix", "psmallmatrix", "bsmallmatrix", "Bsmallmatrix", "vsmallmatrix", "Vsmallmatrix",
               "cases", "dcases", "rcases", "drcases")

# Delimiters that mean "the user already chose math/text mode themselves".
# An unescaped $ (covers $...$ and $$...$$), \( \[ , \ensuremath, and any
# \begin{...} environment that starts math itself (align, equation, ...) or is
# text (tabular, itemize, ...). Environments not known here count as those.
_LATEX_DELIMITERS = re.compile(
    r"(?<!\\)\$|\\\(|\\\[|\\begin\s*\{(?!\s*(?:%s)\*?\s*\})|\\ensuremath\b" % "|".join(_INNER_MATH))
_TYPST_DELIMITERS = re.compile(r"(?<!\\)\$")


def normalize_mode(mode):
    """Return a valid mode name, falling back to 'off' for anything unknown."""
    if isinstance(mode, str) and mode.lower() in MATH_MODES:
        return mode.lower()
    return "off"


def has_math_delimiters(text, tex_command="pdflatex"):
    """True if the text already contains its own math (or environment) delimiters."""
    pattern = _TYPST_DELIMITERS if tex_command == "typst" else _LATEX_DELIMITERS
    return pattern.search(text) is not None


def _closing(body, tex_command):
    """The closing $, on a line of its own if it would otherwise end up in a comment"""
    comment = r"//" if tex_command == "typst" else r"(?<!\\)(?:\\\\)*%"
    return "\n$" if re.search(comment, body.splitlines()[-1]) else "$"


def wrap(text, mode, tex_command="pdflatex"):
    """
    Return the text to compile.

    :param text: the text exactly as typed by the user
    :param mode: 'off', 'inline' or 'display'
    :param tex_command: the compiler in use ('typst' or a LaTeX engine)
    :return: the text, wrapped in math delimiters when mode is on and the text
             has none of its own; otherwise the text unchanged
    """
    mode = normalize_mode(mode)
    if mode == "off" or not text or not text.strip():
        return text
    if has_math_delimiters(text, tex_command):
        return text
    body = text.strip()
    end = _closing(body, tex_command)
    if tex_command == "typst":
        # Typst: "$x$" is inline, "$ x $" (spaces inside) is display.
        return "$" + body + end if mode == "inline" else "$ " + body + " " + end
    if mode == "inline":
        return "$" + body + end
    return "$\\displaystyle " + body + end
