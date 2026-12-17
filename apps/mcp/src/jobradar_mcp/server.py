"""JobRadar MCP server: lets Claude Desktop / Claude Code use your JobRadar.

Claude calls these tools on your Claude plan; JobRadar itself needs no LLM key for this.
Every tool goes through the JobRadar API (see `client.py`). Ground rules kept here:
- Read tools return compact data: long descriptions are trimmed to keep Claude's context small.
- Writes touch only your own JobRadar data: saving a job to your tracker, and starting and
  grading your practice rounds. Nothing here applies to a job or sends a message for you
  (assisted apply only).

Run: `uv run jobradar-mcp` (stdio). Register it in Claude Desktop / Claude Code; see
apps/mcp/README.md.
"""

from __future__ import annotations

import logging

# Importing the modules registers their tools and shortcuts on `mcp`.
from . import jobs, prep, prompts  # noqa: F401
from .core import DESCRIPTION_LIMIT, INSTRUCTIONS, client, mcp, pay, set_client  # noqa: F401
from .jobs import *  # noqa: F403
from .prep import *  # noqa: F403
from .prompts import *  # noqa: F403


def main() -> None:
    logging.getLogger("httpx").setLevel(logging.WARNING)  # no line per API request
    mcp.run("stdio")


if __name__ == "__main__":
    main()
