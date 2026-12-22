# Rexume

Press **⌘ ⇧ K** in [Rex](https://www.superlogical.com/rex/docs) to search local sessions by title, project, or agent. Press **Enter** to resume in the original CLI and working directory.

Supports Codex, Claude Code, Cursor Agent, Grok, and Kiro (experimental).

```text
  Rexume  /  All projects                                  1/3
  ╭──────────────────────────────────────────────────────────╮
  │ ❯ Search agents, titles or projects…                     │
  ╰──────────────────────────────────────────────────────────╯
  › Fix the search shortcut       notes         4m ago  Claude
    Add dark mode                 studio       28m ago  Codex
    Review the import flow        notes         2h ago  Cursor
```

## Install on macOS

Requires Rex with Lua support, Python 3.10+ with `curses` and `sqlite3`, and a supported CLI with local history. No pip packages needed.

Clone or download the repository, then run these commands from its root in Rex.

```sh
./install.sh
rex config check && rex config reload
```

Keep the checkout in place. Rex loads the plugin directly from it. If you move the checkout or Python, rerun the installer.

## Shortcuts

| Key | Action |
| --- | --- |
| ↑ / ↓ | Select a session |
| Tab | Toggle between all projects and the current project’s latest 20 matches from the past 30 days |
| Ctrl-E | Rename locally. Save a blank name to restore the original |
| Ctrl-U | Clear the search or name field |
| Ctrl-X | Hide a session or restore it from the hidden list |
| Ctrl-R | Toggle the hidden list |
| Ctrl-G | Open Codex’s built-in picker |
| Enter | Resume a session or save a name |
| Esc | Close the picker or cancel a rename |

## Configure or remove

The popup defaults to 65% width and 80% height. To change the shortcut or size, rerun the installer with your preferred settings.

```sh
./install.sh --key cmd+shift+j --width 0.75 --height 0.85
rex config check && rex config reload
```

**Missing sessions?** Run `python3 -I rexume.py --check` to see detected CLIs and session counts. Only local CLI history is supported.

**Uninstall** before deleting the checkout.

```sh
./install.sh --uninstall
rex config check && rex config reload
```

## Privacy

Rexume reads local history without making network requests. Unnamed Claude sessions may display the first prompt. Custom names and hidden IDs stay in `~/.local/state/rexume/` by default, survive uninstall, and never change the original conversations.

[Contributing](CONTRIBUTING.md) · [MIT License](LICENSE)
