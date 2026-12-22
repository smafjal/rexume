import curses
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import unicodedata
from contextlib import closing
from datetime import date
from pathlib import Path

HOME = Path.home()
STATE = Path(os.getenv("XDG_STATE_HOME") or HOME / ".local/state") / "rexume/hidden"
CODEX_HOME = Path(os.getenv("CODEX_HOME") or HOME / ".codex")


def executable(command):
    override = os.getenv("REXUME_" + command.upper().replace("-", "_"))
    if override:
        return override if os.path.isabs(override) and os.access(override, os.X_OK) else None
    folders = os.get_exec_path() + [str(HOME / ".local/bin"), "/opt/homebrew/bin", "/usr/local/bin"]
    return shutil.which(command, path=os.pathsep.join(p for p in folders if p.startswith("/")))


def codex_sessions():
    databases = sorted(
        CODEX_HOME.glob("state_[0-9]*.sqlite"),
        key=lambda p: int(p.stem[6:]) if p.stem[6:].isdigit() else -1,
        reverse=True,
    )
    for db in databases:
        try:
            return sessions(db)
        except sqlite3.Error:
            continue
    return []


def clean(text):
    return " ".join("".join(ch for ch in text if ch.isprintable() or ch.isspace()).split())


def sessions(db):
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=1)) as conn:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(threads)")}
        title = (
            "coalesce(nullif(trim(name), ''), title, '')"
            if "name" in columns
            else "coalesce(title, '')"
        )
        agent = "AND agent_path IS NULL" if "agent_path" in columns else ""
        rows = conn.execute(f"""
            SELECT id, cwd, updated_at, {title}
            FROM threads WHERE archived = 0 AND source NOT LIKE '%subagent%'
            {agent} ORDER BY updated_at DESC
        """)
        return [
            (sid, path, ts, clean(title) or "Untitled")
            for sid, path, ts, title in rows
            if isinstance(sid, str) and isinstance(title, str)
        ]


def claude_sessions():
    base = Path(os.getenv("CLAUDE_CONFIG_DIR") or HOME / ".claude")
    for file in (base / "projects").glob("*/*.jsonl"):
        cwd = prompt = custom = title = ""
        try:
            with file.open(encoding="utf-8") as stream:
                for line in stream:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(event, dict) or event.get("sessionId") != file.stem:
                        continue
                    kind = event.get("type")
                    if kind == "custom-title":
                        custom = event.get("customTitle")
                    elif kind == "ai-title":
                        title = event.get("aiTitle")
                    elif (
                        kind == "user" and not event.get("isSidechain") and not event.get("isMeta")
                    ):
                        cwd = cwd or event.get("cwd")
                        if not prompt:
                            content = event["message"]["content"]
                            if isinstance(content, list):
                                content = next(
                                    (b["text"] for b in content if b.get("type") == "text"), ""
                                )
                            prompt = content[:300]
            if cwd:
                yield file.stem, cwd, file.stat().st_mtime, custom or title or prompt
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue


def metadata_sessions(agent):
    cursor = agent == "Cursor"
    pattern = ".cursor/chats/*/*/meta.json" if cursor else ".grok/agent-host/sessions/*/meta.json"
    for file in HOME.glob(pattern):
        try:
            data = json.loads(file.read_text())
            if data.get("isArchived") or data.get("isSubagent"):
                continue
            if cursor and not data.get("hasConversation"):
                continue
            path = data["cwd"] if cursor else data["workspacePaths"][0]
            yield file.parent.name, path, data["updatedAtMs"] / 1000, data.get("title")
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            continue


def kiro_sessions():
    db = HOME / "Library/Application Support/kiro-cli/data.sqlite3"
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.3)) as conn:
        for sid, path, ts in conn.execute(
            "SELECT conversation_id, key, updated_at FROM conversations_v2"
        ):
            if isinstance(ts, (int, float)):
                yield sid, path, ts / 1000 if ts > 10**11 else ts, f"Session {str(sid)[:8]}"


def all_sessions():
    rows = []
    for agent, source in SOURCES.items():
        if not BINS[agent]:
            continue
        try:
            for sid, path, ts, title in source():
                if not isinstance(sid, str) or not re.fullmatch(
                    r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}", sid
                ):
                    continue
                if not isinstance(path, str) or not path.startswith("/") or "\0" in path:
                    continue
                if not isinstance(ts, (int, float)) or not 0 < ts < 10**11:
                    continue
                rows.append((sid, path, ts, clean(str(title or "")) or "Untitled", agent))
        except (OSError, sqlite3.Error):
            continue
    return sorted(rows, key=lambda row: row[2], reverse=True)


SOURCES = {
    "Codex": codex_sessions,
    "Claude": claude_sessions,
    "Cursor": lambda: metadata_sessions("Cursor"),
    "Grok": lambda: metadata_sessions("Grok"),
    "Kiro": kiro_sessions,
}
BINS = {
    "Codex": executable("codex"),
    "Claude": executable("claude"),
    "Cursor": executable("cursor-agent"),
    "Grok": executable("grok"),
    "Kiro": executable("kiro-cli"),
}


def marker(row):
    return row[4] + "-" + row[0]


def resume(row):
    sid, path, _, _, agent = row
    if agent == "Codex":
        args = ["resume", "--all", "--cd", path, sid]
    elif agent == "Kiro":
        args = ["chat", "--resume-id", sid]
    else:
        args = ["--resume", sid]
    return path, [BINS[agent], *args]


def project(path):
    folder = Path(path)
    return next((p for p in (folder, *folder.parents) if (p / ".git").exists()), folder)


def age(ts, now):
    days = (date.fromtimestamp(now) - date.fromtimestamp(ts)).days
    minutes = max(0, int(now - ts) // 60)
    if days <= 0:
        return "Today", "Just now" if not minutes else (
            f"{minutes}m ago" if minutes < 60 else f"{minutes // 60}h ago"
        )
    if days == 1:
        return "Yesterday", "1d ago"
    if days < 7:
        return "Last 7 days", f"{days}d ago"
    return ("Last 30 days" if days < 30 else "Older"), f"{days}d ago"


NAMES = Path(os.getenv("XDG_STATE_HOME") or HOME / ".local/state") / "rexume/names"


def name_key(row):
    return row[4] + "-" + row[0]


def load_names():
    names = {}
    for file in NAMES.glob("*"):
        try:
            title = clean(file.read_text(encoding="utf-8"))
        except (OSError, UnicodeError):
            continue
        if title:
            names[file.name] = title
    return names


def save_name(names, row, value):
    key = name_key(row)
    path = NAMES / key
    title = clean(value)
    if not title:
        path.unlink(missing_ok=True)
        names.pop(key, None)
        return
    NAMES.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=NAMES, mode="w", encoding="utf-8", delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(title)
            f.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    names[key] = title


def visible(rows, hidden, mode, query, root, now, names=None):
    matches = []
    words = query.casefold().split()
    for row in rows:
        _sid, path, ts, title, agent = row
        if (marker(row) in hidden) != (mode == 2):
            continue
        if mode == 0 and (ts < now - 30 * 86400 or not Path(path).is_relative_to(root)):
            continue
        custom = names.get(name_key(row)) if names else None
        text = " ".join((agent, title, path, custom or "")).casefold()
        if all(word in text for word in words):
            matches.append((row[0], path, ts, custom, agent) if custom else row)
            if mode == 0 and len(matches) == 20:
                break
    return matches


def toggle(sid):
    STATE.mkdir(parents=True, exist_ok=True)
    marker = STATE / sid
    if marker.exists():
        marker.unlink()
    else:
        marker.touch(mode=0o600)


def cells(ch):
    if unicodedata.category(ch) in ("Mn", "Me", "Cf"):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def fit(text, width, tail=False):
    if width <= 0:
        return ""
    if tail:
        text = text[::-1]
    used = 0
    for i, ch in enumerate(text):
        used += cells(ch)
        if used > width:
            while i and used - cells(ch) >= width:
                i -= 1
                used -= cells(text[i])
            text = text[:i] + "…"
            break
    return text[::-1] if tail else text


def render(
    win, items, mode, root, query, pos, start, now, message, accent, highlight, edit=None, cursor=0
):
    h, w = win.getmaxyx()
    win.erase()

    def draw(y, x, text, style=0):
        if 0 <= y < h and 0 <= x < w - 1:
            try:
                win.addstr(y, x, fit(text, w - x - 1), style)
            except curses.error:
                pass

    if h < 9 or w < 35:
        draw(0, 0, "Enlarge window or Esc")
        return 0, 1

    roomy = h >= 15
    left = 2 if w >= 60 else 1
    right = w - left
    width = right - left
    muted = curses.A_DIM
    scope = (clean(root.name) or "/", "All projects", "Hidden")[mode]
    count = f"{pos + 1 if items else 0}/{len(items)}"
    label = "Rexume"
    draw(0, left, label, accent)
    draw(0, left + len(label), "  /  " + fit(scope, width - len(label) - len(count) - 7))
    draw(0, right - len(count), count, muted)

    search = 2 if roomy else 1
    if roomy:
        draw(1, left, "╭" + "─" * (width - 2) + "╮", muted)
        draw(3, left, "╰" + "─" * (width - 2) + "╯", muted)
        for x in (left, right - 1):
            draw(2, x, "│", muted)
    draw(search, left + 2, "❯", accent)
    if edit is not None:
        draw(search, left + 2, "Rename", accent)
        before = fit(edit[:cursor], width - 12, tail=True)
        after = fit(edit[cursor:], width - 12 - sum(map(cells, before)))
        draw(search, left + 9, before + "▏" + after)
    elif query:
        draw(search, left + 4, fit(query, width - 7, tail=True) + "▏")
    else:
        draw(search, left + 4, fit("Search agents, titles or projects…", width - 6), muted)

    top = search + (2 if roomy else 1)
    bottom = h - (4 if roomy else 3)
    height = bottom - top
    lines = []
    last = None
    for i, (_, _, ts, _, _) in enumerate(items):
        group, elapsed = age(ts, now)
        if group != last:
            lines.append((None, group))
            last = group
        if i == pos:
            selected = len(lines)
        lines.append((i, elapsed))

    if not items:
        start = 0
        hint = "No matches" if query else ("Nothing hidden" if mode == 2 else "No sessions")
        draw(top + 1, left + 2, hint, curses.A_BOLD)
        draw(top + 2, left + 2, "Ctrl-U clears search" if query else "Tab switches view", muted)
    else:
        start = max(0, min(start, selected - 1, len(lines) - height))
        start = max(start, selected - height + 1)

    project_width = min(24, width // 4) if width >= 70 else 0
    for y, (i, info) in enumerate(lines[start : start + height], top):
        if i is None:
            draw(y, left + 1, info, accent)
            draw(y, left + len(info) + 3, "─" * (width - len(info) - 4), muted)
            continue
        _, path, _, title, agent = items[i]
        active = i == pos
        style = highlight if active else 0
        secondary = highlight if active else muted
        if active:
            draw(y, left, " › " + " " * (width - 3), style)
        folder = clean(Path(path).name) or "/"
        if not Path(path).is_dir():
            if project_width:
                folder = "Missing folder"
            else:
                title = "! " + title
        draw(y, left + 3, fit(title, width - project_width - 23), style)
        if project_width:
            draw(y, right - 19 - project_width, fit(folder, project_width), secondary)
        draw(y, right - 9 - len(info), info, secondary)
        draw(y, right - 7, agent, style if active else accent)

    if roomy:
        draw(bottom, left, "─" * width, muted)
    if message:
        draw(h - 3, left, message, curses.A_BOLD)
    elif items:
        _, path, ts, _, agent = items[pos]
        stamp = time.strftime("%d %b %Y  %H:%M", time.localtime(ts)) if width >= 55 else ""
        if not Path(path).is_dir():
            stamp = "Missing folder"
        folder = clean(str(Path(*Path(path).parts[-2:])))
        draw(h - 3, left, fit(folder, width - len(stamp) - 2, tail=True), accent)
        draw(h - 3, right - len(stamp), stamp, muted)

    switch = "Project" if mode else "All"
    action = "Restore" if mode == 2 else "Hide"
    controls = f"Enter Resume   Tab {switch}   Esc Close"
    more = f"^E Rename  ^X {action}  ^R Hidden"
    if width >= 44 and BINS["Codex"]:
        more += "  ^G Codex"
    if width >= 72:
        controls = "↑↓ Move   " + controls + "   Ctrl-U Clear"
        more = f"Ctrl-E Rename   Ctrl-X {action}   Ctrl-R Hidden"
        if BINS["Codex"]:
            more += "   Ctrl-G Codex"
    if edit is not None:
        controls = "Enter Save   Esc Cancel"
        more = "Ctrl-U Clear · Empty resets name"
    draw(h - 2, left, controls, curses.A_BOLD)
    draw(h - 1, left, more, muted)
    return start, height


def picker(win, rows):
    curses.set_escdelay(40)
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    accent = curses.A_BOLD
    highlight = curses.A_REVERSE
    if curses.has_colors():
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        accent |= curses.color_pair(1)
        if curses.COLORS >= 256:
            curses.init_pair(2, 195, 24)
            highlight = curses.color_pair(2) | curses.A_BOLD
    root = project(Path.cwd())
    names = load_names()
    selected = None
    edit = None
    cursor = 0
    mode = 1
    pos = start = 0
    query = message = ""
    while True:
        now = time.time()
        hidden = {p.name for p in STATE.glob("*")}
        items = visible(rows, hidden, mode, query, root, now, names)
        pos = max(0, min(pos, len(items) - 1))
        h, w = win.getmaxyx()
        start, height = render(
            win, items, mode, root, query, pos, start, now, message, accent, highlight, edit, cursor
        )
        key = win.get_wch()
        message = ""
        if edit is not None:
            if key == "\x1b":
                edit = None
            elif key in ("\n", "\r", curses.KEY_ENTER):
                try:
                    save_name(names, selected, edit)
                    edit = None
                except OSError:
                    message = "Could not save name. Retry or Esc to cancel."
            elif key == "\x15":
                edit = ""
                cursor = 0
            elif key in (curses.KEY_BACKSPACE, "\x7f", "\b") and cursor:
                edit = edit[: cursor - 1] + edit[cursor:]
                cursor -= 1
            elif key == curses.KEY_DC:
                edit = edit[:cursor] + edit[cursor + 1 :]
            elif key == curses.KEY_LEFT:
                cursor = max(0, cursor - 1)
            elif key == curses.KEY_RIGHT:
                cursor = min(len(edit), cursor + 1)
            elif key in (curses.KEY_HOME, "\x01"):
                cursor = 0
            elif key in (curses.KEY_END, "\x05"):
                cursor = len(edit)
            elif isinstance(key, str) and key.isprintable():
                edit = edit[:cursor] + key + edit[cursor:]
                cursor += 1
            continue
        if key == "\x05" and items:
            selected = items[pos]
            edit = selected[3]
            cursor = len(edit)
            continue
        if key in ("\x1b", "\x03"):
            return None
        if key == "\x07":
            if BINS["Codex"]:
                return None, [BINS["Codex"], "resume", "--all"]
            message = "Codex CLI not found"
            continue
        if h < 9 or w < 35:
            continue
        if key in ("\t", "\x12"):
            mode = (0 if mode else 1) if key == "\t" else (1 if mode == 2 else 2)
            pos = start = 0
        elif key in (curses.KEY_UP, curses.KEY_DOWN, curses.KEY_NPAGE, curses.KEY_PPAGE):
            pos += {
                curses.KEY_UP: -1,
                curses.KEY_DOWN: 1,
                curses.KEY_NPAGE: height - 1,
                curses.KEY_PPAGE: 1 - height,
            }[key]
        elif key in ("\n", "\r", curses.KEY_ENTER) and items:
            _sid, path, *_ = items[pos]
            if Path(path).is_dir():
                return resume(items[pos])
            message = "Missing folder. Restore the original directory to resume."
        elif key == "\x18" and items:
            try:
                toggle(marker(items[pos]))
            except OSError:
                message = "Could not update hidden sessions"
        elif key in (curses.KEY_BACKSPACE, "\x7f", "\b", "\x15"):
            query = "" if key == "\x15" else query[:-1]
            pos = start = 0
        elif isinstance(key, str) and key.isprintable():
            query += key
            pos = start = 0


def main():
    rows = all_sessions()
    if sys.argv[1:] == ["--check"]:
        for agent, binary in BINS.items():
            count = sum(row[4] == agent for row in rows)
            print(f"{agent:<8} {count:>4} sessions" if binary else f"{agent:<8} CLI not found")
        return
    if sys.argv[1:]:
        raise SystemExit("Usage: python3 rexume.py [--check]")
    try:
        selection = curses.wrapper(picker, rows)
        if selection:
            directory, args = selection
            if directory:
                os.chdir(directory)
            os.execv(args[0], args)
    except KeyboardInterrupt:
        return
    except (curses.error, OSError) as error:
        raise SystemExit(f"Rexume: {error}") from error


if __name__ == "__main__":
    main()
