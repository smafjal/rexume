"""Drive the real curses picker against an isolated, fake Cursor CLI."""

import fcntl
import json
import os
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time
import unittest
from pathlib import Path


class Terminal(unittest.TestCase):
    def test_resume_from_search(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp).resolve()
            project = home / "project with spaces"
            project.mkdir()
            sid = "01234567-89ab-cdef-0123-456789abcdef"
            folder = home / ".cursor/chats/project" / sid
            folder.mkdir(parents=True)
            (folder / "meta.json").write_text(
                json.dumps(
                    {
                        "hasConversation": True,
                        "updatedAtMs": 1700000000000,
                        "title": "Example",
                        "cwd": str(project),
                    }
                )
            )
            cli = home / "fake-cli"
            cli.write_text('#!/bin/sh\nprintf "%s\\n" "$PWD" "$@" > "$HOME/result"\n')
            cli.chmod(0o700)
            env = {
                "HOME": str(home),
                "TERM": "xterm-256color",
                "LC_ALL": "en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8",
                "PYTHONUTF8": "1",
                "REXUME_CURSOR_AGENT": str(cli),
                "PATH": "/usr/bin:/bin",
            }
            master, slave = pty.openpty()
            self.addCleanup(os.close, master)
            self.addCleanup(os.close, slave)
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))
            script = Path(__file__).resolve().parents[1] / "rexume.py"
            with subprocess.Popen(
                [sys.executable, "-I", str(script)],
                env=env,
                cwd=home,
                stdin=slave,
                stdout=slave,
                stderr=slave,
            ) as proc:
                try:
                    output = b""
                    deadline = time.monotonic() + 5
                    while b"Example" not in output and time.monotonic() < deadline:
                        if select.select([master], [], [], 0.1)[0]:
                            output += os.read(master, 8192)
                        elif proc.poll() is not None:
                            break
                    self.assertIn(b"Example", output)
                    os.write(master, b"\x05\x15Release notes\r")
                    os.write(master, b"\x05\x15Discard\x1b")
                    os.write(master, b"cursor example release\r")
                    deadline = time.monotonic() + 5
                    while proc.poll() is None and time.monotonic() < deadline:
                        if select.select([master], [], [], 0.05)[0]:
                            output += os.read(master, 8192)
                    self.assertEqual(proc.poll(), 0, output[-300:])
                finally:
                    if proc.poll() is None:
                        proc.kill()
            name = home / ".local/state/rexume/names" / ("Cursor-" + sid)
            self.assertEqual(name.read_text(), "Release notes")
            self.assertEqual(json.loads((folder / "meta.json").read_text())["title"], "Example")
            self.assertEqual(
                (home / "result").read_text().splitlines(), [str(project), "--resume", sid]
            )
