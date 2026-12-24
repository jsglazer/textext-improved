"""textext-improved: tests for stopping preview commands (textext/utility.py, CommandLimit)."""
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from textext.errors import TexTextCommandStopped  # noqa: E402
from textext.utility import CommandLimit, exec_command  # noqa: E402

SLEEP = [sys.executable, "-c", "import time; time.sleep(30)"]


def test_a_command_that_takes_too_long_is_stopped():
    start = time.monotonic()
    with pytest.raises(TexTextCommandStopped, match="after 1 seconds"):
        with CommandLimit(1):
            exec_command(SLEEP)
    assert time.monotonic() - start < 10


def test_stop_ends_the_running_command_and_those_after_it():
    limit = CommandLimit(20)
    timer = threading.Timer(0.5, limit.stop)
    timer.start()
    start = time.monotonic()
    with limit:
        for _ in range(2):
            with pytest.raises(TexTextCommandStopped):
                exec_command(SLEEP)
    assert time.monotonic() - start < 10


def test_other_commands_are_not_limited():
    with CommandLimit(20):
        assert b"in" in exec_command([sys.executable, "-c", "print('in')"])
    assert b"out" in exec_command([sys.executable, "-c", "import time; time.sleep(0.2); print('out')"])
