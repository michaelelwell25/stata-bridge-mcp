# stata-bridge-mcp

MCP server that bridges Claude (or any MCP client) to a local Stata install. Runs Stata in batch mode, captures the log, and exposes a handful of tools for running code, describing datasets, and reading logs.

Windows-focused (uses `StataBE-64.exe`), but adaptable.

## Tools

- `stata_run(code, timeout=300)` — execute multi-line Stata code, return the log
- `stata_quick(code)` — same but 30s timeout, good for tabs/summarize
- `stata_run_dofile(path, timeout=300)` — run an existing `.do` file
- `stata_describe(dta_path)` — `describe` + `_N` for a dataset
- `stata_log(log_path, search="")` — read/search an existing log file

## Install

```bash
pip install "mcp[cli]"
```

Clone this repo somewhere stable, e.g. `~/.claude/mcp-servers/stata-bridge/`.

## Configure (Claude Code)

```bash
claude mcp add stata-bridge -- python C:\path\to\stata-bridge-mcp\server.py
```

Or edit your MCP config directly:

```json
{
  "mcpServers": {
    "stata-bridge": {
      "command": "python",
      "args": ["C:\\path\\to\\stata-bridge-mcp\\server.py"]
    }
  }
}
```

## Environment variables

| Var | Default | Purpose |
|---|---|---|
| `STATA_EXE` | `D:\Stata19\StataBE-64.exe` | Path to the Stata batch executable |
| `STATA_TIMEOUT` | `300` | Default timeout in seconds |
| `STATA_LOG_DIR` | system temp / `stata_bridge` | Where bridge writes do/log files |

Set these in your shell or in the MCP config `env` block.
