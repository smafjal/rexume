# Contributing to Rexume

Run checks from the repository root with Python 3.10+, Lua 5.4 and Ruff.

```sh
python3 -m unittest discover -s tests -v
lua tests/plugin.lua
ruff check .
ruff format --check .
```

To check the Lua integration without changing your Rex configuration, generate a
temporary config and pass it to the installed Rex CLI.

```sh
config=$(mktemp)
./install.sh --print > "$config"
rex config check "$config"
```

## Adding an agent

1. In `rexume.py`, add a reader yielding session ID, absolute working directory, Unix timestamp in seconds and title. Use read-only local history. Skip incomplete records, subagents and archived conversations where possible.
2. Register the reader in `SOURCES` and its executable in `BINS`. Check the ID validator if the agent uses something other than UUIDs.
3. Verify the CLI’s resume syntax. Pass the ID as a separate argument in `resume()` and keep the original directory.
4. Add synthetic fixtures for valid and malformed history and test the launch arguments. Update the support table and note any unverified behavior.

Never attach real transcripts, databases, tokens, or identifiable session titles to issues or pull requests. Report the OS, CLI versions, expected result and a minimal synthetic example.
