"""
Recognise nodes that were compiled by this user (textext-improved addition).

A TexText node carries its LaTeX code with it, so opening an SVG from someone else can bring in
code that the user has never seen. Every node the user compiles is therefore signed with a random
key that never leaves the user's TexText settings folder. A node without a valid signature came
from elsewhere (or was changed elsewhere), and the dialog asks before compiling it.

Pure module: imports nothing from inkex or gi, so it can be unit-tested.
"""

import hashlib
import hmac
import json
import os

KEY_FILENAME = "node_key"
_KEY_BYTES = 32


def load_key(directory):
    """
    Return the user's signing key, creating it on first use.

    :return: the key, or None if it can be neither read nor created. Without a key no node is
             recognised, so the user is asked every time.
    """
    path = os.path.join(directory, KEY_FILENAME)
    try:
        if not os.path.exists(path):
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(os.urandom(_KEY_BYTES))
        with open(path, "rb") as f:
            key = f.read()
    except OSError:
        return None
    return key if len(key) == _KEY_BYTES else None


def sign(key, text, preamble_file, tex_command, math_mode):
    """Return the signature of everything in a node that decides what gets compiled"""
    message = json.dumps([text, preamble_file, tex_command, math_mode]).encode("ascii")
    return hmac.new(key, message, hashlib.sha256).hexdigest()


def is_signed(key, signature, text, preamble_file, tex_command, math_mode):
    """True if the signature was made with this key for exactly these values"""
    if not key or not signature:
        return False
    expected = sign(key, text, preamble_file, tex_command, math_mode)
    return hmac.compare_digest(expected.encode("ascii"), signature.encode("utf-8"))
