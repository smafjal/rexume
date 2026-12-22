import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import rexume as app

ID = "12345678-1234-1234-1234-123456789abc"
NOW = 1700000000


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.folder = self.home / "work space"
        self.folder.mkdir()
        self.bins = {name: "/bin/" + name for name in app.BINS}
        for mock in (
            patch.multiple(
                app,
                HOME=self.home,
                STATE=self.home / "hidden",
                CODEX_HOME=self.home,
                BINS=self.bins,
            ),
            patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.home / ".claude")),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def put(self, name, data):
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
        return path

    def test_codex_schema_and_exclusions(self):
        with sqlite3.connect(self.home / "state_12.sqlite") as conn:
            conn.execute("CREATE TABLE threads(id,cwd,updated_at,title,source,archived)")
            for source, archived in [("cli", 0), ("subagent", 0), ("cli", 1)]:
                conn.execute(
                    "INSERT INTO threads VALUES (?,?,?,?,?,?)",
                    (ID, str(self.folder), NOW, "Test", source, archived),
                )
        self.assertEqual(app.all_sessions(), [(ID, str(self.folder), NOW, "Test", "Codex")])

    def test_claude_title_and_partial_lines(self):
        path = self.put(
            f".claude/projects/project/{ID}.jsonl",
            dict(
                type="user",
                sessionId=ID,
                cwd=str(self.folder),
                message={"content": [dict(type="text", text="Example")]},
            ),
        )
        with path.open("a") as f:
            f.write(
                "\n"
                + json.dumps(dict(type="custom-title", customTitle="New  name", sessionId=ID))
                + "\n{"
            )
        self.assertEqual(app.all_sessions()[0][3:], ("New name", "Claude"))

    def test_mixed_history_and_reversible_hide(self):
        self.put(
            f".cursor/chats/work/{ID}/meta.json",
            dict(
                cwd=str(self.folder),
                updatedAtMs=NOW * 1000,
                hasConversation=True,
                title="Fix tests",
            ),
        )
        self.put(
            f".grok/agent-host/sessions/{ID}/meta.json",
            dict(workspacePaths=[str(self.folder)], updatedAtMs=(NOW - 5) * 1000, title="Other"),
        )
        self.put(".cursor/chats/work/bad/meta.json", [])
        rows = app.all_sessions()
        self.assertEqual([r[4] for r in rows], ["Cursor", "Grok"])
        self.assertEqual(app.visible(rows, set(), 1, "cursor tests", self.home, NOW), rows[:1])
        key = app.marker(rows[0])
        app.toggle(key)
        hidden = {p.name for p in app.STATE.iterdir()}
        self.assertEqual(app.visible(rows, hidden, 1, "", self.home, NOW), rows[1:])
        self.assertEqual(app.visible(rows, hidden, 2, "", self.home, NOW), rows[:1])
        app.toggle(key)
        self.assertFalse(list(app.STATE.iterdir()))

    def test_kiro(self):
        db = self.home / "Library/Application Support/kiro-cli/data.sqlite3"
        db.parent.mkdir(parents=True)
        with sqlite3.connect(db) as conn:
            conn.execute("CREATE TABLE conversations_v2(conversation_id,key,updated_at)")
            conn.execute(
                "INSERT INTO conversations_v2 VALUES(?,?,?)", (ID, str(self.folder), NOW * 1000)
            )
        self.assertEqual(app.all_sessions()[0][:3], (ID, str(self.folder), NOW))

    def test_project_scope(self):
        rows = [(ID, str(self.folder), NOW, "Title", "Claude")] * 25
        old = (ID, str(self.folder), NOW - 31 * 86400, "Old", "Codex")
        other = (ID, str(self.home), NOW, "Other", "Grok")
        self.assertEqual(
            app.visible([old, other] + rows, set(), 0, "", self.folder, NOW), rows[:20]
        )

    def test_launch_arguments(self):
        path = str(self.folder)
        for agent, binary in self.bins.items():
            args = {
                "Codex": ["resume", "--all", "--cd", path, ID],
                "Kiro": ["chat", "--resume-id", ID],
            }.get(agent, ["--resume", ID])
            self.assertEqual(
                app.resume((ID, path, NOW, "$(ignored)", agent)), (path, [binary, *args])
            )

    def test_ignore_invalid_data_and_missing_cli(self):
        rows = [
            ("--help", "/tmp", NOW, "test"),
            (ID, "relative", NOW, "test"),
            (ID, "/tmp", 0, "test"),
        ]
        with patch.object(app, "SOURCES", {"Codex": lambda: rows}):
            self.assertEqual(app.all_sessions(), [])
            rows.append((ID, "/tmp", NOW, "test"))
            self.bins["Codex"] = None
            self.assertEqual(app.all_sessions(), [])

    def test_custom_names(self):
        names = {}
        row = (ID, str(self.folder), NOW, "Original", "Codex")
        other = (*row[:4], "Claude")
        with patch.object(app, "NAMES", self.home / "names"):
            app.save_name(names, row, "  New   title 測試 ")
            saved = app.load_names()
            self.assertEqual(saved, names)
            for query in ["original", "new title", "測試"]:
                result = app.visible([row], set(), 1, query, self.home, NOW, saved)
                self.assertEqual(result[0][3], "New title 測試")
            self.assertEqual(app.visible([other], set(), 1, "", self.home, NOW, saved), [other])
            app.save_name(names, row, "   ")
            self.assertEqual(app.load_names(), {})
            self.assertEqual(app.visible([row], set(), 1, "", self.home, NOW, names), [row])

    def test_layout(self):
        class Screen:
            def getmaxyx(self):
                return self.size

            def erase(self):
                self.text = []

            def addstr(self, y, x, text, style):
                height, width = self.size
                assert 0 <= y < height and x + sum(map(app.cells, text)) < width
                self.text.append((y, x, text))

        screen = Screen()
        for height, width in [(9, 35), (16, 84), (25, 120)]:
            screen.size = height, width
            app.render(
                screen,
                [(ID, str(self.folder), NOW, "測試" * 50, "Cursor")],
                1,
                self.home,
                "",
                0,
                0,
                NOW,
                "",
                1,
                2,
            )
            x = {text: pos for _, pos, text in screen.text}
            self.assertLess(x["Just now"], x["Cursor"])
