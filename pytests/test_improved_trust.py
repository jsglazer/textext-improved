"""textext-improved: tests for asking before compiling a node from elsewhere (textext/trust.py, AskText.approve_compile)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from textext import trust  # noqa: E402
from textext.asktext import AskText  # noqa: E402

NODE = (r"\frac{a}{b} – é", "/home/me/preamble.tex", "pdflatex", "inline")


def test_key_is_created_once_and_private(tmp_path):
    key = trust.load_key(str(tmp_path))
    assert len(key) == 32
    assert trust.load_key(str(tmp_path)) == key
    if os.name != "nt":
        assert (tmp_path / trust.KEY_FILENAME).stat().st_mode & 0o077 == 0


def test_no_key_when_it_cannot_be_stored_or_is_damaged(tmp_path):
    assert trust.load_key(str(tmp_path / "missing")) is None
    (tmp_path / trust.KEY_FILENAME).write_bytes(b"")
    assert trust.load_key(str(tmp_path)) is None


def test_own_node_is_recognised():
    key = b"k" * 32
    assert trust.is_signed(key, trust.sign(key, *NODE), *NODE)


@pytest.mark.parametrize("position", range(len(NODE)))
def test_any_change_breaks_the_signature(position):
    key = b"k" * 32
    changed = list(NODE)
    changed[position] += "x"
    assert not trust.is_signed(key, trust.sign(key, *NODE), *changed)


@pytest.mark.parametrize("key, signature", [
    (b"k" * 32, ""), (b"k" * 32, "é"), (b"k" * 32, trust.sign(b"o" * 32, *NODE)), (None, trust.sign(b"k" * 32, *NODE))])
def test_missing_or_foreign_signature_is_rejected(key, signature):
    assert not trust.is_signed(key, signature, *NODE)


def make_dialog(answers):
    dialog = AskText("1", "x", "", 1.0, 1.0, "middle center", "pdflatex", ["pdflatex"], {})
    dialog._ask_approval = lambda: answers.pop(0)
    return dialog


def test_own_node_is_not_asked_about():
    assert make_dialog([]).approve_compile()


def test_asks_until_the_user_agrees():
    dialog = make_dialog([False, True])
    dialog.needs_approval = True
    assert not dialog.approve_compile()
    assert dialog.approve_compile()
    assert dialog.approve_compile()  # no third question
