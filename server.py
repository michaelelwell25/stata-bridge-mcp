"""
Stata Bridge MCP Server
Sends commands to Stata in batch mode, captures log output.
Works with StataBE-64.exe on Windows.
"""

import asyncio
import os
import re
import tempfile
import time
from pathlib import Path

from mcp.server.fastmcp import FastMCP

STATA_EXE = os.environ.get("STATA_EXE", r"D:\Stata19\StataBE-64.exe")
STATA_TIMEOUT = int(os.environ.get("STATA_TIMEOUT", "300"))  # 5 min default
LOG_DIR = Path(os.environ.get("STATA_LOG_DIR", tempfile.gettempdir())) / "stata_bridge"
LOG_DIR.mkdir(parents=True, exist_ok=True)

mcp = FastMCP("stata-bridge", instructions="""
Stata Bridge: Execute Stata commands and read results directly.
Use stata_run for executing code, stata_run_dofile for existing do-files,
stata_describe for dataset metadata, and stata_log for reading log files.
""")


def _parse_log(log_path: Path) -> dict:
    """Parse a Stata log file, extract output and detect errors."""
    if not log_path.exists():
        return {"success": False, "output": "", "error": "Log file not created — Stata may have crashed."}

    text = log_path.read_text(encoding="utf-8", errors="replace")

    # Detect Stata errors
    error_patterns = [
        r"^r\(\d+\);",           # r(111); style errors
        r"^invalid ",             # invalid syntax
        r"^variable .+ not found",
        r"^no observations",
        r"^convergence not achieved",
        r"^matsize too small",
        r"^no; data in memory would be lost",
    ]
    errors = []
    for line in text.splitlines():
        stripped = line.strip()
        for pat in error_patterns:
            if re.match(pat, stripped):
                errors.append(stripped)

    return {
        "success": len(errors) == 0,
        "output": text,
        "errors": errors if errors else None,
    }


async def _run_stata(do_content: str, timeout: int = None) -> dict:
    """Write a temp do-file, run Stata in batch mode, return parsed log."""
    timeout = timeout or STATA_TIMEOUT
    ts = int(time.time() * 1000)
    do_file = LOG_DIR / f"bridge_{ts}.do"
    log_file = LOG_DIR / f"bridge_{ts}.log"

    # Stata /e batch mode auto-creates a .log with the same stem as the .do file
    # so no need for explicit log using — just write the user code + exit
    wrapped = f'{do_content}\nexit, clear STATA\n'
    do_file.write_text(wrapped, encoding="utf-8")

    cmd = f'"{STATA_EXE}" /e do "{do_file}"'

    try:
        proc = await asyncio.create_subprocess_shell(
            cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(LOG_DIR),
        )
        await asyncio.wait_for(proc.wait(), timeout=timeout)
    except asyncio.TimeoutError:
        proc.kill()
        return {"success": False, "output": "", "error": f"Stata timed out after {timeout}s"}

    # Stata /e mode writes to log, not stdout. Small delay for file flush.
    await asyncio.sleep(0.5)
    result = _parse_log(log_file)
    result["do_file"] = str(do_file)
    result["log_file"] = str(log_file)
    return result


@mcp.tool()
async def stata_run(code: str, timeout: int = 300) -> str:
    """Execute Stata code and return the log output.

    Args:
        code: Stata commands to execute (can be multi-line)
        timeout: Max seconds to wait (default 300)
    """
    result = await _run_stata(code, timeout)
    parts = []
    if result.get("success"):
        parts.append("✓ Stata ran successfully")
    else:
        parts.append("✗ Stata encountered errors")
        if result.get("error"):
            parts.append(f"Error: {result['error']}")
        if result.get("errors"):
            parts.append("Errors found:\n" + "\n".join(f"  {e}" for e in result["errors"]))

    if result.get("output"):
        # Truncate massive output but keep it useful
        output = result["output"]
        if len(output) > 50000:
            output = output[:25000] + "\n\n... [truncated] ...\n\n" + output[-25000:]
        parts.append(f"\n--- Stata Output ---\n{output}")

    parts.append(f"\nLog: {result.get('log_file', 'N/A')}")
    return "\n".join(parts)


@mcp.tool()
async def stata_run_dofile(path: str, timeout: int = 300) -> str:
    """Run an existing .do file and return the log output.

    Args:
        path: Full path to the .do file
        timeout: Max seconds to wait (default 300)
    """
    p = Path(path)
    if not p.exists():
        return f"Error: do-file not found: {path}"
    code = p.read_text(encoding="utf-8", errors="replace")
    return await stata_run(code, timeout)


@mcp.tool()
async def stata_describe(dta_path: str) -> str:
    """Load a .dta file and return `describe` output (variable names, types, labels, N).

    Args:
        dta_path: Full path to the .dta dataset
    """
    p = Path(dta_path)
    if not p.exists():
        return f"Error: dataset not found: {dta_path}"
    code = f'use "{dta_path}", clear\ndescribe\ndi _N'
    return await stata_run(code, timeout=60)


@mcp.tool()
async def stata_quick(code: str) -> str:
    """Run a quick Stata command (30s timeout). Good for tabulations, summarize, etc.

    Args:
        code: Short Stata command(s)
    """
    return await stata_run(code, timeout=30)


@mcp.tool()
async def stata_log(log_path: str, search: str = "") -> str:
    """Read a Stata log file, optionally searching for specific content.

    Args:
        log_path: Full path to the .log file
        search: Optional search term to filter output lines
    """
    p = Path(log_path)
    if not p.exists():
        return f"Error: log file not found: {log_path}"

    text = p.read_text(encoding="utf-8", errors="replace")

    if search:
        lines = text.splitlines()
        matched = []
        for i, line in enumerate(lines):
            if search.lower() in line.lower():
                # Include context: 2 lines before and after
                start = max(0, i - 2)
                end = min(len(lines), i + 3)
                chunk = "\n".join(lines[start:end])
                matched.append(f"[line {i+1}]\n{chunk}")
        if matched:
            return f"Found {len(matched)} matches for '{search}':\n\n" + "\n\n---\n\n".join(matched)
        return f"No matches for '{search}' in {log_path}"

    # Full log, truncated if huge
    if len(text) > 80000:
        text = text[:40000] + "\n\n... [truncated — use search parameter] ...\n\n" + text[-40000:]
    return text


if __name__ == "__main__":
    mcp.run(transport="stdio")
