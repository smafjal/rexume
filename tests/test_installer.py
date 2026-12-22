import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

INSTALL = Path(__file__).resolve().parents[1] / "install.sh"
BEGIN = "-- >>> rexume >>>"
END = "-- <<< rexume <<<"


class Installer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.config = self.home / "test config" / "rex" / "init.lua"
        self.env = {
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / "test config"),
            "PATH": os.environ["PATH"],
        }

    def invoke(self, *args, ok=True):
        result = subprocess.run(
            [str(INSTALL), *args], cwd=self.home, env=self.env, capture_output=True, text=True
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout

    def test_preview_and_fresh_install(self):
        block = self.invoke("--print")
        self.assertFalse(self.config.exists())
        self.assertIn('key = "cmd+shift+k"', block)
        self.invoke()
        self.assertEqual(self.config.read_text(), block)
        self.invoke()
        self.assertEqual(self.config.read_text(), block)

    def test_update_and_remove_legacy_block(self):
        target = self.home / "dotfiles.lua"
        target.write_bytes(
            b"-- before\r\n-- >>> rexume >>>\r\nold()\r\n-- <<< rexume <<<\r\n-- after\r\n"
        )
        target.chmod(0o640)
        link = self.home / "linked config"
        link.symlink_to(target.name)
        self.env["REX_CONFIG"] = str(link)
        self.invoke("--key", "cmd+j", "--width", ".5", "--height", "1")
        self.assertTrue(link.is_symlink())
        self.assertEqual(target.stat().st_mode & 0o777, 0o640)
        self.assertIn('key = "cmd+j", width = .5, height = 1', target.read_text())
        self.assertNotIn("old()", target.read_text())
        self.invoke("--uninstall")
        self.assertEqual(target.read_bytes(), b"-- before\r\n-- after\r\n")

    def test_invalid_config_is_unchanged(self):
        self.config.parent.mkdir(parents=True)
        for text in [BEGIN, END, END + "\n" + BEGIN, (BEGIN + "\n" + END + "\n") * 2]:
            self.config.write_text(text)
            self.invoke(ok=False)
            self.assertEqual(self.config.read_text(), text)

    def test_bad_flags(self):
        for args in [
            ("--width", "2"),
            ("--height", "0"),
            ("--key", 'a"'),
            ("--key",),
            ("--unknown",),
        ]:
            self.invoke(*args, ok=False)
        self.assertFalse(self.config.exists())

    def test_append_to_unterminated_line(self):
        self.config.parent.mkdir(parents=True)
        self.config.write_text("-- hello")
        self.invoke()
        self.assertTrue(self.config.read_text().startswith("-- hello\n" + BEGIN))

    def test_uninstall_without_python(self):
        self.invoke()
        tools = self.home / "tools"
        tools.mkdir()
        for name in ("dirname", "mkdir", "mktemp", "cp", "cmp", "mv", "rm"):
            (tools / name).symlink_to(shutil.which(name))
        self.env["PATH"] = str(tools)
        self.invoke("--uninstall")
        self.assertEqual(self.config.read_bytes(), b"")
